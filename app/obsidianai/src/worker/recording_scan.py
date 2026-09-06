"""The git-as-queue scanner (ADR-0038).

A daemon thread that polls each scan-enabled content repo's
`recording-jobs/pending/` queue on `main` and enqueues a recording job per
pending file via the backend (which owns dedup + escalation). It runs on its
OWN per-repo working clones under config.recording_scan_root — never the
worker's read-write job clones — so it never races the job thread's git.

Per file the backend replies:
  - created   -> a SQLite job now exists; the serial claude lane will run it.
  - exists    -> an active job is already queued/processing; skip.
  - escalated -> it has failed too many times; move the file pending->failed/
                 and notify Daniel (the move stops it being re-scanned).
  - error     -> transport failure; skip, retry next cycle.

Only ENQUEUEING happens here; the usage-gated serial claude lane (ADR-0055)
is what actually RUNS jobs, so the FIFO + usage gate + retry semantics are
honoured.

Since 2026-08-27 ([[recording-pipeline-pokes]], ADR-0038 amendment) the wait
between cycles is a POKE SUBSCRIPTION, not a sleep: a push-to-main webhook on
each queue-carrying content repo publishes to a mesh-only ntfy topic and the
scanner scans on arrival. The grid tick stays as the reconciler, the message is
never read (a poke carries zero capability — modules/deploy-poke.nix), and the
subscription writes its own state to a file msa2 reads host-side, because a
fallback that always works is exactly what hides a dead fast path.
"""
import json
import logging
import os
import threading
import time

import requests

from api_client import Bee1Client
from config import Settings
from vault.git_ops import TOKEN_ENV, commit_and_push, ensure_scan_clone, file_landed_at
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

PENDING_DIR = os.path.join("recording-jobs", "pending")
FAILED_DIR = os.path.join("recording-jobs", "failed")

# job-file suffix (the part after '__', before .json) -> job type.
_JOB_TYPE_BY_SUFFIX = {
    "notes": "recording_notes",
    "analysis": "recording_analysis",
    "meeting": "recording_meeting",
    "email": "email_digest",          # ADR-0046: the briefing's email section
    "briefing": "briefing_assemble",  # ADR-0046: merge + speak + deliver
}

# Initial delay so the worker's startup clones + the backend settle first.
_STARTUP_DELAY = 60

# After a cycle where ANY profile's scan failed (e.g. GitLab 502'd while the pod
# was restarting on a deploy), retry on this SHORT interval instead of the full
# hourly one — so a transient startup outage self-heals in ~a minute rather than
# leaving a freshly-enqueued recording stranded until the next hour.
_RETRY_INTERVAL = 60

# Poke subscription tunables. ntfy sends a keepalive on its JSON stream every ~45 s
# (server default), so a stream silent for twice that is dead, not quiet. A failed
# connect/stream backs off this long before the next attempt — the grid tick still
# bounds the damage at one interval.
_POKE_CONNECT_TIMEOUT = 10
_POKE_READ_TIMEOUT = 90
_POKE_RETRY = 60
_POKE_STATE_SCHEMA = "scan-poke/v1"
_POKE_SEEN_MAX = 64


def recording_scan_loop(
    client: Bee1Client,
    config: Settings,
    profiles: list[VaultProfile],
    shutdown: threading.Event,
) -> None:
    """Poll scan-enabled content repos for pending job-files on an interval.

    This is a long-lived DAEMON thread that is started once and never restarted
    (main.py), so it must NEVER terminate on its own — a single bad scan cycle
    (a GitLab blip at pod startup is the canonical case) silently killing it
    would stop all recording pickup until the next pod restart. The whole cycle
    is therefore guarded: per-profile failures are logged and skipped, and the
    cycle itself is wrapped so nothing unexpected can escape and end the thread.
    A failed cycle retries on the short _RETRY_INTERVAL; a clean one waits the
    configured interval. If the loop ever does exit, it says so loudly.
    """
    scan_profiles = [p for p in profiles if p.scan_recording_jobs]
    if not scan_profiles:
        logger.info("Recording scanner: no scan-enabled profiles; not starting")
        return
    # The poke subscription (module doc). Absent URL = grid only; a subscription
    # that cannot connect keeps retrying inside wait() and never crashes the loop.
    poke_url = getattr(config, "recording_scan_poke_url", "") or ""
    poke = PokeSubscription(
        poke_url, getattr(config, "recording_scan_poke_state", "") or "",
    ) if poke_url else None
    logger.info(
        "Recording scanner started (interval=%ds, profiles=%s, poke=%s)",
        config.recording_scan_interval, [p.id for p in scan_profiles],
        poke_url or "off",
    )
    shutdown.wait(_STARTUP_DELAY)
    while not shutdown.is_set():
        failed = 0
        try:
            for profile in scan_profiles:
                if shutdown.is_set():
                    break
                try:
                    _scan_profile(client, config, profile)
                except Exception:
                    failed += 1
                    logger.exception(
                        "Recording scan failed for %s (continuing)", profile.id
                    )
        except BaseException:  # noqa: BLE001 — the daemon must outlive ANY surprise
            failed = len(scan_profiles)
            logger.exception("Recording scan cycle crashed (continuing)")
        # A clean cycle waits for the next GRID tick (epoch-aligned: interval
        # 3600 -> every full hour) instead of interval-from-now, so pickup times
        # are deterministic regardless of when the pod last restarted — the
        # 06:33 briefing enqueue is scanned at 07:00 sharp (ADR-0046). Failures
        # keep the short retry.
        wait = _RETRY_INTERVAL if failed else _seconds_to_next_grid(
            config.recording_scan_interval
        )
        # A poke ends the wait early; the grid tick ends it regardless. The scan
        # that follows a poke re-reads every queue it already trusted — the poke's
        # content decides nothing (the zero-capability posture).
        if poke is None:
            shutdown.wait(wait)
        elif poke.wait(wait, shutdown):
            logger.info("Recording scanner: poked — scanning now")
    logger.warning("Recording scanner loop exited (shutdown=%s)", shutdown.is_set())


def _seconds_to_next_grid(interval: int, now: float | None = None) -> float:
    """Seconds until the next epoch-aligned multiple of `interval` (whole-hour
    grids land on :00 in any whole-hour-offset timezone). Exactly on the grid
    -> a full interval, never a zero-wait spin."""
    now = time.time() if now is None else now
    return interval - (now % interval) or float(interval)


class PokeSubscription:
    """A long-lived `GET <topic>/json?since=…` on the mesh-only ntfy topic.

    `wait(timeout)` blocks until a message arrives (True) or the deadline passes
    (False). Transport failures mark the subscription disconnected, back off
    `_POKE_RETRY`, and reconnect — never raise, never end the loop. `since` is the
    last message ID seen (ntfy replays what was published after it from its cache),
    so a poke that lands inside a reconnect gap is still delivered; message IDs are
    remembered so a replay never triggers twice. The first connect asks for
    messages since NOW — the grid scan that just ran covers everything older.

    Every state change and every keepalive rewrites the state file (atomically), so
    its `updated` doubles as a liveness stamp for the host-side reader.
    """

    def __init__(self, url: str, state_path: str, http=requests, clock=time.time):
        self.url = url.rstrip("/")
        self.state_path = state_path
        self._http = http
        self._clock = clock
        self.connected = False
        self.connected_since: int | None = None
        self.last_poke: int | None = None
        self.pokes = 0
        self.failures = 0
        self.last_error: str | None = None
        self._since: str = str(int(clock()))
        self._seen: list[str] = []

    # -- state file (the whisper job-file mold: tmp + rename, best-effort) --------
    def state(self) -> dict:
        return {
            "schema": _POKE_STATE_SCHEMA,
            "updated": int(self._clock()),
            "url": self.url,
            "connected": self.connected,
            "connected_since": self.connected_since,
            "last_poke": self.last_poke,
            "pokes": self.pokes,
            "failures": self.failures,
            "last_error": self.last_error,
        }

    def publish(self) -> None:
        if not self.state_path:
            return
        try:
            os.makedirs(os.path.dirname(self.state_path) or ".", exist_ok=True)
            tmp = f"{self.state_path}.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.state(), fh)
            os.replace(tmp, self.state_path)
        except OSError:
            logger.warning("poke: could not write state file %s", self.state_path,
                           exc_info=True)

    def _mark(self, connected: bool, error: str | None = None) -> None:
        if connected and not self.connected:
            self.connected_since = int(self._clock())
        if not connected:
            self.failures += 1
            self.last_error = error
        self.connected = connected
        self.publish()

    # -- the wait ---------------------------------------------------------------
    def wait(self, timeout: float, shutdown: threading.Event) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        while not shutdown.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            try:
                if self._stream(deadline, shutdown):
                    return True
                # The server closed a healthy stream (or the deadline passed): loop.
                continue
            except requests.exceptions.ReadTimeout:
                if time.monotonic() >= deadline - 1:
                    return False            # the deadline itself, not a fault
                err = f"stream silent for {_POKE_READ_TIMEOUT}s"
            except (requests.RequestException, ValueError, OSError) as exc:
                err = f"{type(exc).__name__}: {str(exc)[:120]}"
            logger.warning("poke: subscription to %s lost (%s); retrying in %ds",
                           self.url, err, _POKE_RETRY)
            self._mark(False, err)
            shutdown.wait(min(_POKE_RETRY, max(0.0, deadline - time.monotonic())))
        return False

    def _stream(self, deadline: float, shutdown: threading.Event) -> bool:
        """One connection: True on a fresh message, False when the stream ends or
        the deadline passes. Raises on transport trouble (the caller backs off)."""
        read_timeout = max(1.0, min(_POKE_READ_TIMEOUT, deadline - time.monotonic() + 1))
        with self._http.get(f"{self.url}/json", params={"since": self._since},
                            stream=True,
                            timeout=(_POKE_CONNECT_TIMEOUT, read_timeout)) as resp:
            resp.raise_for_status()
            self._mark(True)
            for line in resp.iter_lines():
                if shutdown.is_set() or time.monotonic() >= deadline:
                    return False
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue                # noise on the stream, never a verdict
                if not isinstance(ev, dict):
                    continue
                mid = str(ev.get("id") or "")
                # Only MESSAGE ids advance `since`: ntfy replays from an id it holds in
                # its message cache, and open/keepalive ids are never cached — a
                # `since` pointing at one would replay nothing across a gap.
                if ev.get("event") == "message" and mid and mid not in self._seen:
                    self._since = mid
                    self._seen.append(mid)
                    del self._seen[:-_POKE_SEEN_MAX]
                    self.last_poke = int(self._clock())
                    self.pokes += 1
                    self.publish()
                    return True
                self.publish()              # open/keepalive: freshen `updated`
        return False


def _scan_profile(
    client: Bee1Client, config: Settings, profile: VaultProfile
) -> None:
    """Refresh the profile's scan clone and enqueue each pending job-file."""
    token_env = profile.git_token_env or TOKEN_ENV
    scan_path = os.path.join(config.recording_scan_root, profile.id)
    ensure_scan_clone(scan_path, profile.git_url, token_env=token_env)

    pending_dir = os.path.join(scan_path, PENDING_DIR)
    if not os.path.isdir(pending_dir):
        return
    for name in sorted(os.listdir(pending_dir)):
        if not name.endswith(".json"):
            continue
        job_type = _job_type_for_file(name)
        if job_type is None:
            logger.warning(
                "scan: unrecognized job-file %s in %s (skipping)",
                name, profile.id,
            )
            continue
        payload = _read_job_file(os.path.join(pending_dir, name))
        if payload is None:
            continue
        payload["job_file"] = os.path.join(PENDING_DIR, name)
        # The file's CURRENT landing: the backend counts failures only from here, so a
        # re-ingested session starts a fresh attempt budget (the transcribe stage's own
        # ingest-commit window). Measured 2026-09-06: two sessions whose three failures
        # were a wedged clone's, not the agent's, were refused forever by an all-time
        # count ([[meetings-retranscribe]]). None = not a repo: all-time, as before.
        landed = file_landed_at(scan_path, payload["job_file"])
        if landed:
            payload["landed_at"] = landed
        resp = client.create_recording_job(profile.id, job_type, payload)
        status = resp.get("status")
        if status == "created":
            logger.info(
                "scan: enqueued %s (%s) for %s", name, job_type, profile.id
            )
        elif status == "escalated":
            _escalate(
                client, profile, scan_path, name, token_env,
                resp.get("failed_attempts", 0),
            )
        # exists / error: nothing to do this cycle


def _job_type_for_file(name: str) -> str | None:
    """Map `<session>__<suffix>.json` to a recording job type, or None."""
    stem = name[:-5] if name.endswith(".json") else name
    if "__" not in stem:
        return None
    suffix = stem.rsplit("__", 1)[1]
    return _JOB_TYPE_BY_SUFFIX.get(suffix)


def _read_job_file(path: str) -> dict | None:
    """Parse a job-file's JSON; None (logged) on read/parse error."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("job-file is not a JSON object")
        return data
    except (OSError, ValueError, json.JSONDecodeError):
        logger.exception("scan: bad job-file %s", path)
        return None


def _escalate(
    client: Bee1Client,
    profile: VaultProfile,
    scan_path: str,
    name: str,
    token_env: str,
    attempts: int,
) -> None:
    """A job-file failed too many times: move it pending->failed/ (committed +
    pushed on the scan clone) so it stops being re-scanned, and notify Daniel.

    The notification is tied to the SUCCESSFUL move+push: if the push fails the
    file is restored by the next cycle's hard-reset and we retry (so the alert
    is at-least-once, not lost). Once moved, the file no longer appears in
    pending/, so it is neither re-enqueued nor re-alerted."""
    src = os.path.join(scan_path, PENDING_DIR, name)
    dst_dir = os.path.join(scan_path, FAILED_DIR)
    try:
        os.makedirs(dst_dir, exist_ok=True)
        os.replace(src, os.path.join(dst_dir, name))
    except OSError:
        logger.exception("scan: failed to move %s to failed/", name)
        return
    push = commit_and_push(
        scan_path,
        f"recording: escalate {name} after {attempts} failed attempts (ADR-0038)",
        token_env=token_env,
        force_paths=("recording-jobs",),  # the failed/ archive must commit even
                                          # if recording-jobs/ isn't whitelisted
    )
    if not push.success:
        logger.warning(
            "scan: couldn't push escalation move for %s (%s); will retry",
            name, push.message,
        )
        return
    logger.warning(
        "scan: escalated %s for %s after %d failures", name, profile.id, attempts
    )
    client.send_notification(
        f"⚠️ Recording job **{name}** ({profile.display_name}) failed "
        f"{attempts}× and was moved to recording-jobs/failed/. It won't be "
        "retried automatically — check the worker logs."
    )
