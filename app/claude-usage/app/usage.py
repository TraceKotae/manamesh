"""Claude subscription-usage fetcher for the claude-usage mesh service.

Reads the user:profile OAuth login at ``$CLAUDE_CONFIG_DIR/.credentials.json``
(seeded once by ``claude auth login --claudeai``), calls Anthropic's
``/api/oauth/usage``, and serves a normalized snapshot. When the access token is
rejected (401/403) a throwaway ``claude -p`` makes the official CLI refresh +
rotate + write the credential back (verified Phase 0); we then re-read and retry
once. An in-memory TTL cache collapses bursts; ``main.py`` drives a slow baseline
refresh so the value never goes stale when idle and a dead credential is detected
proactively (surfaced via ``/healthz`` for the Gatus probe). A read that gets no
answer at all is ``unreachable``, which says nothing of the login: until the meter
holds a reading or a verdict on the login, ``main.py`` asks again every minute, so a
start before the network (2026-11-30) clears by itself once it is there.

Why CLI-owned refresh: the estate setup-token is inference-only (no ``user:profile``
scope ``/api/oauth/usage`` requires), so this service holds a real interactive login.
Its access token lasts ~8h; the rotating refresh token is long-lived. The official
``claude`` CLI owns the refresh/rotation/write-back, so we never hand-roll the OAuth
token endpoint.
"""
import json
import logging
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

USAGE_API_URL = "https://api.anthropic.com/api/oauth/usage"
OAUTH_BETA_HEADER = "oauth-2025-04-20"
CLAUDE_CONFIG_DIR = os.environ.get("CLAUDE_CONFIG_DIR", "/data/usage-claude")
CREDENTIALS_PATH = Path(CLAUDE_CONFIG_DIR) / ".credentials.json"
CLAUDE_BIN = os.environ.get("CLAUDE_CODE_PATH", "claude")
# The usage endpoint sees the CLI's own User-Agent: container.nix derives it from the
# package the meter runs.
USER_AGENT = os.environ.get("CLAUDE_USAGE_USER_AGENT", "claude-code/2.1.232")
CACHE_TTL = int(os.environ.get("USAGE_CACHE_TTL", "300"))            # 5 min on-demand cache
REFRESH_FLOOR = int(os.environ.get("USAGE_REFRESH_FLOOR", "10800"))  # 3 h baseline floor
REFRESH_RETRY = int(os.environ.get("USAGE_REFRESH_RETRY", "60"))     # 1 min while no verdict
HTTP_TIMEOUT = int(os.environ.get("USAGE_HTTP_TIMEOUT", "20"))
REFRESH_CMD_TIMEOUT = int(os.environ.get("USAGE_REFRESH_TIMEOUT", "90"))

NO_CREDENTIAL = "no_credential"
UNREACHABLE = "unreachable"
UNREAD = "unread"


def read_access_token():
    """Return the current access token from the login credential, or None."""
    creds = json.loads(CREDENTIALS_PATH.read_text())
    return (creds.get("claudeAiOauth") or {}).get("accessToken")


def _iso(ts):
    """Epoch seconds -> UTC ISO8601 (second precision), or None."""
    if not ts:
        return None
    return (
        datetime.fromtimestamp(ts, timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def credential_state():
    """Describe the credential ON DISK without ever returning a secret.

    Two facts the in-memory verdict cannot supply:

    ``refresh_token`` — ``present`` | ``blank`` | ``unreadable``. The 2026-07-18
    expiry BLANKED it (the CLI rewrote ``.credentials.json`` with
    ``refreshToken: ""``) rather than merely expiring the ~8h access token, so a
    blank one means "cannot self-heal, a re-seed is the only fix" — a materially
    different operator instruction from "a refresh was rejected once".

    ``written_at`` — the file mtime, i.e. when the CLI last rotated (or blanked)
    the credential. Unlike the cache's in-memory ``dead_since`` this SURVIVES a
    pod restart, so it stays the forensic anchor for *when* the login died.
    """
    state = {"refresh_token": "unreadable", "written_at": None}
    try:
        state["written_at"] = _iso(CREDENTIALS_PATH.stat().st_mtime)
        creds = json.loads(CREDENTIALS_PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return state
    oauth = creds.get("claudeAiOauth") or {}
    state["refresh_token"] = "present" if oauth.get("refreshToken") else "blank"
    return state


def _refresh_failure_reason(stdout, stderr):
    """The CLI's own words for a refresh run that failed, held to one sentence.

    ``--output-format json`` reports a failure in the result object on stdout:
    ``is_error`` set and the words in ``result`` — a dead login reads "Failed to
    authenticate: OAuth session expired and could not be refreshed", its deadline
    passed or its refresh token revoked alike (measured 2026-11-25 on 2.1.318).
    stderr is then empty, or holds a diagnostic the CLI prints on a success too
    (that day's ``[claude-code:unrecognized_model]`` line), so it speaks only when
    stdout holds no result.
    """
    try:
        res = json.loads(stdout or "")
    except ValueError:
        res = None
    if isinstance(res, dict):
        said = (res.get("result") if res.get("is_error") else None) or (
            res.get("terminal_reason") or res.get("subtype")
        )
        if said:
            status = res.get("api_error_status")
            return (f"{said} (API status {status})" if status else str(said))[:200]
    return ((stderr or "").strip() or (stdout or "").strip() or "no output")[:200]


def cli_refresh():
    """Force the claude CLI to refresh the access token.

    The CLI 401s on the stale token, exchanges the rotating refresh token, writes
    the new credential back into ``CLAUDE_CONFIG_DIR`` (verified Phase 0), and the
    cheap ``-p`` generation completes. ``CLAUDE_CODE_OAUTH_TOKEN`` is unset so the
    estate setup-token can't override the user:profile login. Returns True on rc 0;
    a failure is logged in the CLI's own words (``_refresh_failure_reason``), which
    is why the output stays ``json``.
    """
    env = dict(os.environ)
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    env["CLAUDE_CONFIG_DIR"] = CLAUDE_CONFIG_DIR
    try:
        r = subprocess.run(
            [CLAUDE_BIN, "-p", "ping", "--output-format", "json"],
            env=env, capture_output=True, text=True, timeout=REFRESH_CMD_TIMEOUT,
        )
        if r.returncode != 0:
            logger.warning(
                "claude refresh exited %s: %s",
                r.returncode, _refresh_failure_reason(r.stdout, r.stderr),
            )
        return r.returncode == 0
    except (subprocess.SubprocessError, OSError):
        logger.warning("claude refresh subprocess failed", exc_info=True)
        return False


def fetch_raw():
    """GET /api/oauth/usage, refreshing + retrying once on 401/403.

    Returns ``(status, data)`` where ``status`` is the HTTP code (int) or a sentinel —
    ``NO_CREDENTIAL``, or ``UNREACHABLE`` when Anthropic gave no answer at all (a name
    lookup, a connection or a timeout failed; the journal gets which, in one line) —
    and ``data`` is the parsed JSON on 200 else None.
    """
    try:
        token = read_access_token()
    except (FileNotFoundError, json.JSONDecodeError):
        return (NO_CREDENTIAL, None)
    if not token:
        return (NO_CREDENTIAL, None)

    def _get(tok):
        return requests.get(
            USAGE_API_URL,
            headers={
                "Authorization": f"Bearer {tok}",
                "Content-Type": "application/json",
                "anthropic-beta": OAUTH_BETA_HEADER,
                "User-Agent": USER_AGENT,
            },
            timeout=HTTP_TIMEOUT,
        )

    try:
        resp = _get(token)
        if resp.status_code in (401, 403):
            # Access token expired -> CLI-owned refresh -> re-read -> retry once.
            if cli_refresh():
                try:
                    token = read_access_token()
                except (FileNotFoundError, json.JSONDecodeError):
                    token = None
                if token:
                    resp = _get(token)
    except (requests.ConnectionError, requests.Timeout) as exc:
        # No answer, so nothing said about the login: on 2026-11-30 a start before its
        # resolver answered raised this out of refresh(), and /healthz read it as a dead login.
        logger.warning("usage read could not reach Anthropic: %s: %s", type(exc).__name__, exc)
        return (UNREACHABLE, None)
    if resp.status_code == 200:
        return (200, resp.json())
    return (resp.status_code, None)


def _window(d, key):
    w = d.get(key)
    if isinstance(w, dict) and w.get("utilization") is not None:
        return {"utilization": float(w["utilization"]), "resets_at": w.get("resets_at")}
    return None


def _fable_window(d):
    """The Fable weekly window (the 2026-07 plan addition), ADR-0050.

    Live shape 2026-07-21: there is NO flat ``seven_day_fable`` key (the
    per-model flat keys ``seven_day_opus``/``seven_day_sonnet`` are null now);
    Fable reports only as a scoped entry in ``limits``::

        {"kind": "weekly_scoped", "group": "weekly", "percent": 19,
         "resets_at": "...", "is_active": true,
         "scope": {"model": {"id": null, "display_name": "Fable"}}}

    ``scope.model.id`` is null, so ``display_name`` is the identifier; match it
    case-insensitively and also accept a ``claude-fable*`` id in case Anthropic
    fills it in later. A flat ``seven_day_fable`` key, should one ever appear,
    takes precedence over the scan.
    """
    flat = _window(d, "seven_day_fable")
    if flat is not None:
        return flat
    limits = d.get("limits")
    if not isinstance(limits, list):
        return None
    for lim in limits:
        if not isinstance(lim, dict) or lim.get("kind") != "weekly_scoped":
            continue
        model = (lim.get("scope") or {}).get("model") or {}
        name = (model.get("display_name") or "").lower()
        model_id = model.get("id") or ""
        if name != "fable" and not model_id.startswith("claude-fable"):
            continue
        if lim.get("percent") is None:
            return None
        return {
            "utilization": float(lim["percent"]),
            "resets_at": lim.get("resets_at"),
        }
    return None


def normalize(d):
    """Project the raw usage response onto the stable flat-key shape (Phase 0).

    five_hour / seven_day / seven_day_opus / seven_day_sonnet / seven_day_fable
    + extra_usage are what consumers gate on; the raw ``limits``/``spend`` are
    passed through for richer use.
    """
    out = {
        "five_hour": _window(d, "five_hour"),
        "seven_day": _window(d, "seven_day"),
        "seven_day_opus": _window(d, "seven_day_opus"),
        "seven_day_sonnet": _window(d, "seven_day_sonnet"),
        "seven_day_fable": _fable_window(d),
    }
    extra = d.get("extra_usage")
    if isinstance(extra, dict) and extra.get("is_enabled"):
        out["extra_usage"] = {
            "utilization": extra.get("utilization"),
            "used_credits": extra.get("used_credits"),
            "monthly_limit": extra.get("monthly_limit"),
            "currency": extra.get("currency"),
        }
    if isinstance(d.get("limits"), list):
        out["raw_limits"] = d["limits"]
    if isinstance(d.get("spend"), dict):
        out["spend"] = d["spend"]
    return out


class UsageCache:
    """Thread-safe last-good cache of the normalized snapshot + credential health."""

    def __init__(self):
        self._lock = threading.Lock()
        self._snapshot = None
        self._fetched_at = 0.0
        self._auth_dead = False
        self._auth_dead_since = None
        self._failing_since = None
        self._last_error = None

    def _fresh(self, now):
        return (
            self._snapshot is not None
            and not self._auth_dead
            and (now - self._fetched_at) < CACHE_TTL
        )

    def get(self):
        """Cached read; refreshes on a TTL miss."""
        if self._fresh(time.time()):
            return self._payload(stale=False)
        return self.refresh()

    def refresh(self):
        with self._lock:
            if self._fresh(time.time()):
                return self._payload(stale=False)  # another thread just refreshed
            status, data = fetch_raw()
            if status == 200 and data is not None:
                self._snapshot = normalize(data)
                self._fetched_at = time.time()
                self._auth_dead = False
                self._auth_dead_since = None
                self._failing_since = None
                self._last_error = None
                return self._payload(stale=False)
            if status in (401, 403, NO_CREDENTIAL):
                # Stamp the FIRST transition into dead only — re-stamping on every
                # subsequent failed poll would reset the clock and destroy the one
                # thing /healthz exists to report: when the login actually died.
                if not self._auth_dead:
                    self._auth_dead_since = time.time()
                self._auth_dead = True
                self._last_error = (
                    NO_CREDENTIAL if status == NO_CREDENTIAL else "reauth_required"
                )
            else:
                # No answer (UNREACHABLE), or an answer that is no reading (http_<status>):
                # transient, and silent about the login — the last good reading is kept and
                # served stale, and a login verdict stands until a reading clears it. `since`
                # is the first such failure in a row, the same never-re-stamp rule as above.
                if self._failing_since is None:
                    self._failing_since = time.time()
                if not self._auth_dead:
                    self._last_error = UNREACHABLE if status == UNREACHABLE else f"http_{status}"
            return self._payload(stale=True)

    def awaiting_verdict(self):
        """True while the meter holds no reading and no verdict on its login — from its start
        until Anthropic first answers with one or the other. ``main.py`` asks every
        REFRESH_RETRY s meanwhile, and on the REFRESH_FLOOR once there is a verdict: a dead
        login is not put to the CLI every minute."""
        return self._snapshot is None and not self._auth_dead

    def _payload(self, stale):
        ok = self._snapshot is not None and not self._auth_dead
        body = {
            "ok": ok,
            "fetched_at": self._fetched_at or None,
            "age_s": int(time.time() - self._fetched_at) if self._fetched_at else None,
            "stale": stale,
            "error": self._last_error,
        }
        if self._snapshot:
            body.update(self._snapshot)
        return body

    def healthy(self):
        """True (200) when the meter holds a reading and its login is not known dead;
        False (503) otherwise — ``health`` says which, and only a dead login asks for a
        re-seed."""
        return self._snapshot is not None and not self._auth_dead

    def health(self):
        """Structured verdict — the /healthz body (the Gatus signal).

        A bare ``503 reauth_required`` said only "broken", which read to an
        operator as "the Claude pod died" (2026-07-18). Every field here answers
        a question that cost real diagnosis time that day:

        ``status``      what Gatus asserts. ``ok``: a reading in hand, the login not
                        known dead. A dead login, which only a re-seed mends:
                        ``reauth_required`` | ``no_credential``. No reading yet and
                        nothing known of the login, which the meter retries every
                        REFRESH_RETRY s by itself: ``unreachable`` (no answer — a name
                        lookup, a connection or a timeout failed), ``http_<code>`` (an
                        answer that is no reading), ``unread`` (a failure it does not
                        name; the journal has its traceback). Never a login verdict for
                        a read that did not reach Anthropic (2026-11-30).
        ``since``       when THIS process first saw it so — the login dead, or the
                        reads failing (null for ``unread``). Resets on a pod restart;
                        ``credential.written_at`` is the durable anchor, which is why
                        both are reported.
        ``for_s``       how long since then, so the alert can state duration.
        ``credential``  on-disk facts — see ``credential_state``.
        ``detail``      one operator-facing sentence: what broke, what it costs,
                        what to do.
        """
        cred = credential_state()
        if self.healthy():
            return {
                "status": "ok",
                "since": None,
                "for_s": None,
                "credential": cred,
                "detail": "OAuth login valid; usage readable.",
            }
        status = self._last_error or UNREAD
        if self._auth_dead:
            since = self._auth_dead_since
            if status == NO_CREDENTIAL:
                what = "No credential on disk"
            elif cred["refresh_token"] == "blank":
                what = "Refresh token is BLANK — it cannot self-heal, only a re-seed fixes it"
            else:
                what = "Refresh token rejected"
            detail = (
                f"{what}. The usage METER is blind — Claude itself (the claude-api "
                f"pod) is unaffected and obsidianai's gate fails open, so this is a "
                f"credential chore, not an outage. Re-seed: app/claude-usage/README.md"
            )
        else:
            since = self._failing_since
            if status == UNREACHABLE:
                what = ("Anthropic could not be reached — no answer: a name lookup, a "
                        "connection or a timeout failed, and the journal says which")
            elif status.startswith("http_"):
                what = f"Anthropic answered HTTP {status[len('http_'):]}, not usage"
            else:
                what = ("The usage read failed in a way the meter does not name — its "
                        "traceback is in the journal")
            detail = (
                f"{what}; the meter holds no reading yet. The login is not known to be "
                f"bad, so there is nothing to re-seed — the meter asks again every "
                f"{REFRESH_RETRY} s and clears by itself. Claude itself (the claude-api "
                f"pod) is unaffected and obsidianai's gate fails open, so this is not an "
                f"outage."
            )
        return {
            "status": status,
            "since": _iso(since),
            "for_s": int(time.time() - since) if since else None,
            "credential": cred,
            "detail": detail,
        }
