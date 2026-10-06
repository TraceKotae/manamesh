#!/usr/bin/env python3
"""recording-stats — the recording pipeline's whole story, session by session.

Measured 2026-08-11 on a live test recording ([[recording-story-wall]]): the CI part
ran 90 seconds while ~13 min sat in the settle/ingest gates and up to 60 min in
obsidianai's hourly scanner — and the wall showed nothing at any point, because the
campaigns repos are not ci-stats' projects and nothing else looks. This collector
emits ONE row per in-flight session, walking the acts the estate actually performs:

    cook -> ingest -> transcribe -> notes -> publish

  * cook       the craig exporter downloading + unpacking (share `.tmp/`)
  * ingest     the cooked folder settling toward the quiescence gate
               (hosts/msa2/recording-ingest.nix: newest mtime + 10 min) — and
               then to the TICK that collects it: nothing acts at the quiet point,
               the timer does (15 min), so `eta` is the first timer fire at/after the
               gate (`systemctl list-timers … .next`); a fire scheduled before the
               gate cannot collect, so the gate itself is shipped until systemd
               schedules the next one (the cell re-anchors once, on purpose —
               [[recording-ingest-eta-honest]]). A marker-bearing cook is poked
               ([[recording-pipeline-pokes]]): deadline == landing.
  * transcribe the CI pipeline on `session/<s>` — with REAL progress: the
               dnd-worker commits `transcribe(<s>): track <stem> [i/total]` per
               track (app/dnd-worker/app/cli.py), so the fill is k/n, not a norm —
               and WITHIN the running track, whisper's own job file says how many
               seconds of its audio are decoded ([[whisper-progress-marker]]):
               the act carries `p` (that track's fraction) and the wall fills
               (k + p) / n. Whisper knows only the file it was handed, so the job
               is attributed to the ONE live session whose track list holds that
               name — and to none when two do (a guess would move the wrong bar).
  * notes      the git-as-queue leg: `recording-jobs/pending/<s>__*.json` waiting,
               then obsidianai's job processing (ADR-0038). The queue lives on the
               CONTENT repo (`queue` in the repo row — for the split campaigns that
               is not the -recordings repo the pipelines run in; measured 2026-08-27,
               the twins carry no recording-jobs tree at all), and `since` is the
               commit that LANDED the job-file, never the tick that noticed it.
               Since [[recording-pipeline-pokes]] that landing pokes obsidianai's
               scanner over ntfy; the scanner publishes its subscription state
               (/var/lib/obsidianai/recording-scan/poke.json) and this collector is
               the DEAD-MAN for the whole hook -> ntfy -> subscriber chain: a job-file
               minutes old that nothing has heard about or enqueued is a named
               `degraded` note, because the hourly fallback would otherwise make a
               dead fast path look like a slow day. And a job-file whose LAST job
               FAILED or completed as a no-op is said so on the strip and in the
               degraded note ([[recording-stats-job-errors]]): on 2026-09-06 four
               sessions sat on "still not enqueued — scan failing?" for an hour while
               obsidianai's jobs table held the real errors, thirty seconds each.
  * publish    the quartz pipeline on `main` after the notes land

The ci-stats/kestra-stats file-contract mold: a 60 s demand-gated timer writes
/var/lib/recording-stats/latest.json and hoststats RELAYS it (`recordings`), so the
hub pod keeps its four-route allowlist. The hub draws each row with the strip/pipe
machinery it already has — stations, fills, notes.

Credential: ONE group access token, `hub-recstats` on gitlab.manamesh.org/campaigns
(read_api, Reporter — recorded in app/gitlab/README.md, value in
secrets/hosts/msa2-recstats.yaml). Read-only telemetry; push verified 403 at mint.
The token never reaches the pod: only this JSON does (pinned by a unit test).

Local sources cost nothing and need no credential: the share tree under
/tank/recordings/craig (the exporter's output = the ingest queue), obsidianai's
queue db at /var/lib/obsidianai/assistant.db, opened read-only, and whisper's job
file at /var/lib/whisper/state/job.json (the pod's bind mount — the same mold: the
msa2 host holds no srv_acc_whisper grant, and needs none).

⭐ HOW A SESSION ENDED ([[recording-finished-work]], ADR-0081's amendment). A session
nothing says is still walking used to be simply not a row, so a finished one and a
failed one left the wall the same way. Now the collector reads how it ended and ships
the row once more with `ended` (epoch seconds), its verdict in its acts, for
FINISHED_KEEP_S — the wall draws it three minutes and owns that length. The end is
never what a tick saw: it is the stamp the work itself left — GitLab's on a finished
pipeline, obsidianai's `completed_at` on a closed job — so a session that ended while
nobody watched still shows its lap to a wall opened inside it. Three records close a
session, and `assemble` says which one counts when (`_publish_verdict`, the ending
block): its publish pipeline, a closed notes or analysis job with nothing left open,
or a transcription that failed after its retries. The transcription's own end rides
the `transcribe` act the same way — `ended`, and every track's last state — so its
track strip holds its lap while the session walks on to its notes.

⭐ Every GitLab read is conditional (the ci_stats.py discipline; helpers copied, not
imported — the unittest suites run standalone per directory; keep them in step). On
304 the per-repo section carries forward from the previous snapshot's `repos` cache —
but only a snapshot written under this SCHEMA: one written by other code was judged
by other code, and a 304 would carry its verdicts past the landing that changed them
(ci-stats lost the gate's first lap that way, 2026-09-29).
⚠ Checkpoint pushes during transcription use `-o ci.skip` and leave "skipped"
pipeline records, NEWER than the pipeline that made them — nine for one session,
measured 2026-10-06. LIVE_PIPELINE excludes them by construction and so does every
read of finished pipelines here; and the page is a hundred rows, because at ten a
session with as many tracks pushed its own running pipeline off it.
⚠ `failed` in the list is not always a failure: a push that publishes nothing leaves
a pipeline GitLab marks failed with no job in it ([[publish-zero-job-pipelines]]),
and a publish the next push overtook is `canceled` without ever starting. A failed
row is a verdict only once its jobs say one of them failed (`_pipeline_ran`).

Failure shape is PER SOURCE: a dead GitLab still ships the share/db acts, each
failure a `degraded` note naming what died. The file is always FRESH — only the
collector itself dying leaves a stale snapshot, which hoststats reports.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# v2 (2026-10-06, [[recording-finished-work]]): a session row may carry `ended`, a
# `transcribe` act its own `ended` and final tracks, and the snapshot says whether every
# pipelines page was read (`pipelines_read`). The bump is also how the change reaches
# what is already cached: snapshot() reuses a previous snapshot only under its own SCHEMA.
SCHEMA = "recording-stats/v2"

TIMEOUT = 20
# GitLab's own scope names for a pipeline that has not finished (skipped is finished).
LIVE_PIPELINE = ("running", "pending", "created", "waiting_for_resource", "preparing",
                 "scheduled")
# One page of a project's newest pipelines is the whole read, running and finished alike
# (the ci-stats mold: no second call). A hundred, because every checkpoint push leaves a
# `skipped` row newer than the pipeline that pushed it: at ten, a session with as many
# tracks — or two sessions at once — pushed its own running pipeline off the page.
PIPELINES_PER_PAGE = 100
TREE_PER_PAGE = 100
# ⭐ How long finished work stays ON THE WIRE — the wall's lap (DONE_LAP_S, three minutes)
# plus room for this collector's 55 s tick and hoststats' relay, never the lap itself:
# the wall owns that. The gate holds this above the page's own constant ($HUB_APP_JS,
# TestFinishedWork): raised there and not here, every lap would end early with nothing red.
FINISHED_KEEP_S = 300
# How far back a finished pipeline still says how one of a session's acts ended. Longer
# than the wire window on purpose: a campaign's analysis job can close long after the
# notes were published, and the session ends THEN — with a publish station that still
# has to read done, from a pipeline that finished well before.
EVIDENCE_WINDOW_S = 24 * 3600
# The transcribe job's own timeout (70 h, ci/recording-transcribe.yml) and some queueing:
# a pipeline older than this cannot still be running, so a page whose oldest row is older
# hides no live one.
LIVE_HORIZON_S = 72 * 3600
# Mirror of hosts/msa2/recording-ingest.nix's quiescence gate: a session folder is
# pushed once its newest mtime is this old (plus up to a 15-min timer tick — the
# fallback since [[recording-pokes-relax-fallbacks]]; cooks are poked).
QUIESCE_S = 600
ACTS = ("cook", "ingest", "transcribe", "notes", "publish")

SESSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_[A-Za-z0-9]+$")
SESSION_ANY_RE = re.compile(r"\d{4}-\d{2}-\d{2}_[A-Za-z0-9]+")
# app/dnd-worker/app/cli.py: "transcribe(<s>): track <stem> [i/total]"
TRACK_RE = re.compile(r"\[(\d+)/(\d+)\]\s*$")
# Mirror of app/dnd-worker/app/main.py AUDIO_EXTENSIONS / find_audio_tracks (name-sorted
# audio files directly in recordings/<s>/): the session's track list, so `n` is known
# before the first checkpoint and a whisper job can be attributed by filename. Keep
# the two in step.
AUDIO_EXTENSIONS = (".flac", ".wav", ".mp3", ".m4a", ".ogg", ".opus")
# A whisper job file that stops moving for this long belongs to a process that died
# mid-job (its clearing `finally` never ran) — the relay's own 600 s stale rule.
WHISPER_STALE_S = 600
# The scanner rewrites its poke state on every ntfy keepalive (~45 s); a file this
# old means the scanner thread is gone, not quiet (same 600 s rule).
POKE_STALE_S = 600
# A landed job-file gets this long to be heard about and enqueued before the chain
# is called out: webhook delivery + a scan (five `git fetch`es) is seconds, so
# three minutes is generous without hiding a miss inside an hour.
POKE_GRACE_S = 180
# A cooked folder carrying the exporter's `.complete` marker should see an ingest
# run within seconds (the path unit, [[recording-pipeline-pokes]]); this long with
# no run is the watch not firing — the shape that looks healthy forever.
INGEST_GRACE_S = 90
INGEST_UNIT = "recording-ingest.service"
INGEST_TIMER = "recording-ingest.timer"
# Mirror of app/obsidianai recording_scan.py: the scanner's fallback is the next
# EPOCH-ALIGNED hour — the honest deadline of a queued job-file while the poke
# path is down. Keep in step with `recording_scan_interval`.
SCAN_GRID_S = 3600


class SourceError(Exception):
    """One source failed; the snapshot still ships whatever the others returned."""


class NotModified(Exception):
    """The server says nothing changed — carry the previous snapshot's section forward."""


class Conditional:
    """Per-URL ETag memory (the ci_stats.py class, kept in step — see module doc)."""

    def __init__(self, path: str | None, enabled: bool = True):
        self.path = path
        self.enabled = enabled and bool(path)
        self.tags: dict[str, str] = {}
        self.not_modified = 0
        self.fetched = 0
        if self.enabled:
            try:
                with open(path) as fh:                       # type: ignore[arg-type]
                    data = json.load(fh)
                if isinstance(data, dict):
                    self.tags = {k: v for k, v in data.items() if isinstance(v, str)}
            except (OSError, ValueError):
                self.tags = {}

    def headers_for(self, url: str) -> dict:
        tag = self.tags.get(url) if self.enabled else None
        return {"If-None-Match": tag} if tag else {}

    def remember(self, url: str, etag: str | None) -> None:
        if etag:
            self.tags[url] = etag
        else:
            self.tags.pop(url, None)

    def forget(self, url: str) -> None:
        self.tags.pop(url, None)

    def save(self) -> None:
        if not self.path:
            return
        try:
            tmp = f"{self.path}.tmp"
            with open(tmp, "w") as fh:
                json.dump(self.tags, fh)
            os.replace(tmp, self.path)
        except OSError:
            pass    # no state dir (hand-run): conditional reads simply do not persist


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _epoch(value) -> int | None:
    try:
        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    except (ValueError, TypeError):
        return None


def _get_json(url: str, headers: dict, cond: Conditional | None = None):
    hdrs = dict(headers)
    if cond:
        hdrs.update(cond.headers_for(url))
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            payload = json.load(r)
            if cond:
                cond.remember(url, r.headers.get("ETag"))
                cond.fetched += 1
            return payload
    except urllib.error.HTTPError as exc:
        if exc.code == 304 and cond:
            cond.not_modified += 1
            raise NotModified(url) from None
        if cond:
            cond.forget(url)
        detail = exc.read()[:160].decode(errors="replace")
        raise SourceError(f"HTTP {exc.code}: {detail}") from None
    except (urllib.error.URLError, ValueError, OSError) as exc:
        if cond:
            cond.forget(url)
        raise SourceError(str(exc)[:160]) from None


# ---------------------------------------------------------------- share tree

def share_sessions(share_dir: str, now: int, degraded: list[str]) -> list[dict]:
    """The exporter's output = the ingest queue: <guild>/<channel>/<session>/.

    A folder here means cooked-and-settling; `.tmp/<id>` means the exporter is still
    downloading/unpacking (cook act live — the id is the session's tail, the date
    prefix arrives with the atomic rename). The manual door
    (`manual/<channel-hint>/<session>/`) ingests exactly like a cook.
    """
    rows: list[dict] = []
    if not os.path.isdir(share_dir):
        degraded.append("recording share unreadable (tank unmounted?)")
        return rows
    try:
        for tmp in sorted(os.listdir(os.path.join(share_dir, ".tmp"))
                          if os.path.isdir(os.path.join(share_dir, ".tmp")) else []):
            p = os.path.join(share_dir, ".tmp", tmp)
            if os.path.isdir(p):
                rows.append({"session": tmp, "channel": None,
                             "cooking": True, "since": int(os.stat(p).st_mtime)})
        for guild in sorted(os.listdir(share_dir)):
            gdir = os.path.join(share_dir, guild)
            if guild.startswith(".") or not os.path.isdir(gdir):
                continue
            for channel in sorted(os.listdir(gdir)):
                cdir = os.path.join(gdir, channel)
                if not os.path.isdir(cdir):
                    continue
                for sess in sorted(os.listdir(cdir)):
                    sdir = os.path.join(cdir, sess)
                    if not SESSION_RE.match(sess) or not os.path.isdir(sdir):
                        continue
                    newest = os.stat(sdir).st_mtime
                    for root, _dirs, files in os.walk(sdir):
                        for f in files:
                            try:
                                newest = max(newest,
                                             os.stat(os.path.join(root, f)).st_mtime)
                            except OSError:
                                continue
                    # The exporter's marker (arrives with the atomic rename) means
                    # whole-by-construction: ingest needs no settle wait, so the
                    # deadline IS the landing. Manual drops never carry it.
                    complete = os.path.exists(os.path.join(sdir, ".complete"))
                    rows.append({"session": sess, "channel": channel,
                                 "cooking": False, "since": int(newest),
                                 "complete": complete,
                                 "quiesce_at": int(newest) + (0 if complete
                                                              else QUIESCE_S)})
    except OSError as exc:
        degraded.append(f"recording share walk failed ({str(exc)[:60]})")
    return rows


# ---------------------------------------------------------------- obsidianai queue

def obsidianai_jobs(db_path: str, degraded: list[str]) -> list[dict]:
    """Recording jobs still open in obsidianai's queue (`pending`/`processing`).

    Read-only over the host path the pod bind-mounts (/var/lib/obsidianai) — the
    tts-lane-reporter precedent: msa2 reads the db, no new grant, no API change.
    """
    rows: list[dict] = []
    if not os.path.exists(db_path):
        return rows    # not deployed / first boot: silent, the kestra_jobs contract
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2)
        try:
            cur = con.execute(
                "SELECT type, status, payload, created_at, picked_up_at FROM jobs "
                "WHERE status IN ('pending', 'processing') AND type LIKE 'recording_%'")
            for jtype, status, payload, created, picked in cur:
                try:
                    body = json.loads(payload or "{}")
                except ValueError:
                    body = {}
                m = SESSION_ANY_RE.search(str(body.get("job_file", "")))
                rows.append({
                    "session": m.group(0) if m else None,
                    "type": jtype, "status": status,
                    "since": _epoch(picked if status == "processing" else created)})
        finally:
            con.close()
    except sqlite3.Error as exc:
        degraded.append(f"obsidianai queue unreadable ({str(exc)[:60]})")
    return rows


# A closed job older than this says nothing about a job-file still pending now.
VERDICT_WINDOW_S = 7 * 24 * 3600


def obsidianai_verdicts(db_path: str, now: int, degraded: list[str]) -> dict[str, dict]:
    """The newest CLOSED recording job per job-file name, from obsidianai's queue:
    `{name: {"st": "failed"|"noop"|"done", "at": epoch, "n": failures, "error": str}}`.

    A job-file still in `recording-jobs/pending/` with a closed job newer than its
    landing is the wall's contradiction to name: the job ran and FAILED (the error
    column; the scanner re-enqueues until it escalates), or it completed as a NO-OP
    (`result.status == already_done` on a tree that could not see the file — the
    2026-09-06 stale-clone shape) — either way not "waiting for the scanner".
    Read-only, the obsidianai_jobs() mold; absent db = silent; unreadable = degraded.
    """
    out: dict[str, dict] = {}
    if not os.path.exists(db_path):
        return out
    since = datetime.fromtimestamp(now - VERDICT_WINDOW_S, tz=timezone.utc).isoformat()
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2)
        try:
            cur = con.execute(
                "SELECT status, payload, error, result, completed_at FROM jobs "
                "WHERE status IN ('failed', 'done') AND type LIKE 'recording_%' "
                "AND completed_at >= ? ORDER BY completed_at", (since,))
            for status, payload, error, result, completed in cur:
                try:
                    body = json.loads(payload or "{}")
                except ValueError:
                    body = {}
                name = os.path.basename(str(body.get("job_file", "")))
                if not name:
                    continue
                if status == "failed":
                    st = "failed"
                else:
                    try:
                        st = ("noop" if json.loads(result or "{}").get("status") == "already_done"
                              else "done")
                    except ValueError:
                        st = "done"
                prev = out.get(name, {})
                last_line = (error or "").strip().splitlines()[-1][:120] if error else ""
                out[name] = {"st": st, "at": _epoch(completed),
                             "n": prev.get("n", 0) + (1 if st == "failed" else 0),
                             "error": last_line}
        finally:
            con.close()
    except sqlite3.Error as exc:
        degraded.append(f"obsidianai queue verdicts unreadable ({str(exc)[:60]})")
    return out


def _speaker(filename: str) -> str:
    """Mirror of app/dnd-worker/app/transcribe.py parse_speaker_from_filename —
    Craig's `{track}-{username}_{segment}.flac` → username (underscores survive)."""
    name = os.path.splitext(filename)[0]
    parts = name.split("-", 1)
    if len(parts) < 2:
        return name
    return parts[1].rsplit("_", 1)[0]


# ---------------------------------------------------------------- whisper job file

def whisper_job(path: str, now: int, degraded: list[str]) -> dict | None:
    """The transcription whisper is decoding RIGHT NOW, from its own job file
    (app/whisper/app/main.py, schema whisper-job/v1) read over the pod's bind mount.

    Only whisper knows how far into a track it is — segment timestamps against the
    file's duration. This returns that one job's facts UNATTRIBUTED: which session
    it belongs to is `assemble`'s question. Absent = whisper not deployed with the
    file yet, or never started: silent, the old track-grained fill stands. Stale =
    whisper died mid-job: a note, and NOT a job (a probe that could not look learned
    nothing — never a fill).
    """
    try:
        with open(path) as fh:
            data = json.load(fh)
    except OSError:
        return None
    except ValueError:
        degraded.append("whisper job file unparseable")
        return None
    job = data.get("job") if isinstance(data, dict) else None
    if not isinstance(job, dict) or not job.get("file"):
        return None
    updated = data.get("updated")
    if not isinstance(updated, int) or now - updated > WHISPER_STALE_S:
        degraded.append("whisper job state stale (whisper died mid-job?)")
        return None
    return job


# ---------------------------------------------------------------- scanner poke state

def _hhmm(epoch) -> str:
    try:
        return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%H:%MZ")
    except (TypeError, ValueError, OSError, OverflowError):
        return "?"


def scan_poke(path: str, now: int, degraded: list[str]) -> dict | None:
    """obsidianai's poke-subscription state (app/obsidianai recording_scan.py, schema
    scan-poke/v1), read over the pod's bind mount. Absent = the subscriber is not
    deployed: silent, the grid scan is the whole story. Stale = the scanner thread
    died: a note, and None (nothing it says is current). Down = a note naming since
    when and why, and the dict (so the dead-man knows not to double-report).
    """
    try:
        with open(path) as fh:
            data = json.load(fh)
    except OSError:
        return None
    except ValueError:
        degraded.append("obsidianai poke state unparseable")
        return None
    if not isinstance(data, dict):
        degraded.append("obsidianai poke state unparseable")
        return None
    updated = data.get("updated")
    if not isinstance(updated, int) or now - updated > POKE_STALE_S:
        degraded.append("obsidianai poke state stale (scanner thread dead?) — "
                        "hourly scan is the fallback")
        return None
    if not data.get("connected"):
        err = data.get("last_error") or "no error recorded"
        degraded.append(f"obsidianai poke subscriber down ({err}) — "
                        "hourly scan is the fallback")
    return data


def _verdict_text(v: dict) -> str:
    """One clause for a job-file's last closed job (poke_misses + the strip note)."""
    if v["st"] == "failed":
        return f"job failed x{v['n']} at {_hhmm(v['at'])} — {v['error'] or 'no error text'}"
    if v["st"] == "noop":
        return (f"job completed as a no-op at {_hhmm(v['at'])} (a tree that could not "
                "see the file) — re-enqueued each scan")
    return f"job done at {_hhmm(v['at'])} yet the file is still pending"


def poke_misses(repos: dict[str, dict], jobs: list[dict], poke: dict | None,
                now: int, verdicts: dict[str, dict] | None = None) -> list[str]:
    """The dead-man over the enqueue chain: every pending job-file older than
    POKE_GRACE_S that obsidianai has NOT turned into a queue job is a miss — and the
    text says WHICH leg missed. `last_poke` before the landing = the hook -> ntfy ->
    subscriber leg dropped it (auto-disabled hook, ntfy 429, a reconnect gap: the
    hook's own alert_status stays green through all three, measured 2026-08-16);
    `last_poke` after it = the poke arrived and the scan still enqueued nothing.
    No verdict when the subscriber is absent, stale or down (scan_poke already
    said so), or when the landing time is unknown (a probe that could not look).
    """
    if not poke or not poke.get("connected"):
        return []
    queued = {j["session"] for j in jobs if j.get("session")}
    last_poke = poke.get("last_poke")
    notes = []
    for label, cache in repos.items():
        for entry in _pending_rows(cache):
            since = entry.get("since")
            if not isinstance(since, int) or now - since < POKE_GRACE_S:
                continue
            m = SESSION_ANY_RE.search(entry["name"])
            if m and m.group(0) in queued:
                continue    # collected — the queue job exists, whoever noticed it
            v = (verdicts or {}).get(entry["name"])
            if v and isinstance(v.get("at"), int) and v["at"] >= since:
                # The job RAN: the scanner did its part, the failure is the job's.
                notes.append(f"{label}: {entry['name']} landed {_hhmm(since)}, "
                             f"{_verdict_text(v)}")
                continue
            if isinstance(last_poke, int) and last_poke >= since:
                notes.append(f"{label}: {entry['name']} landed {_hhmm(since)}, poke "
                             f"heard {_hhmm(last_poke)}, still not enqueued — scan "
                             "failing? (hourly fallback stands)")
            else:
                notes.append(f"{label}: enqueue poke MISSED for {entry['name']} "
                             f"(landed {_hhmm(since)}, subscriber heard nothing) — "
                             "hourly scan will collect it")
    return notes


def ingest_unit_state() -> tuple[int | None, bool]:
    """(last start epoch, running?) of recording-ingest.service, or (None, False)
    when systemctl could not be asked — a probe that could not look learns
    nothing, and the dead-man below then says nothing."""
    try:
        out = subprocess.run(
            ["systemctl", "show", "--timestamp=unix", "-p", "ExecMainStartTimestamp",
             "-p", "ActiveState", INGEST_UNIT],
            capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, False
    props = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    start = props.get("ExecMainStartTimestamp", "").strip()
    try:
        epoch = int(start.lstrip("@")) if start.startswith("@") else None
    except ValueError:
        epoch = None
    return epoch, props.get("ActiveState", "").strip() in ("active", "activating")


def ingest_timer_next() -> int | None:
    """The wall-clock epoch of recording-ingest.timer's next fire, or None when
    systemctl could not say. `list-timers --output=json` is the ONE place systemd
    publishes a monotonic (`OnUnitActiveSec`) timer's next fire on the wall clock —
    `NextElapseUSecRealtime` is empty for such timers (measured 2026-08-27)."""
    try:
        out = subprocess.run(
            ["systemctl", "list-timers", INGEST_TIMER, "--all", "--output=json"],
            capture_output=True, text=True, timeout=5, check=False)
        rows = json.loads(out.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    for r in rows:
        if isinstance(r, dict) and r.get("unit") == INGEST_TIMER:
            nxt = r.get("next")
            if isinstance(nxt, (int, float)) and nxt > 0:
                return int(nxt // 1_000_000)
    return None


def ingest_eta(settle_at: int, timer_next: int | None) -> int:
    """The tick that collects a settling folder: the timer's next fire if it is at or
    after the quiet point; otherwise the quiet point itself — the FOLLOWING fire is
    not knowable until systemd schedules it, and the cell re-anchors then."""
    if isinstance(timer_next, int) and timer_next >= settle_at:
        return timer_next
    return settle_at


def next_grid(now: int, interval: int = SCAN_GRID_S) -> int:
    """The next epoch-aligned grid tick strictly after `now` (recording_scan.py's
    _seconds_to_next_grid, from the other side)."""
    return (now // interval + 1) * interval


def ingest_misses(share: list[dict], last_start: int | None, running: bool,
                  now: int) -> list[str]:
    """The dead-man over the exporter -> path unit -> ingest leg: a folder that
    carries `.complete`, has sat INGEST_GRACE_S, and saw no ingest start since it
    landed is a poke that never fired. A run in progress, an unknown last start,
    or a run that DID follow the landing (a lingering folder is then the existing
    stuck-state alarm, not this one) all say nothing."""
    if last_start is None or running:
        return []
    notes = []
    for s in share:
        if s.get("cooking") or not s.get("complete"):
            continue
        since = s.get("since")
        if not isinstance(since, int) or now - since < INGEST_GRACE_S:
            continue
        if last_start < since:
            notes.append(f"ingest poke MISSED for {s['session']} (cooked "
                         f"{_hhmm(since)}, no ingest run since) — the 15-min timer "
                         "collects it")
    return notes


def _pending_rows(cache: dict) -> list[dict]:
    """`pending` entries as dicts. A previous snapshot written before 2026-08-27
    carried bare names; they read as landing-time-unknown until the next fetch."""
    rows = []
    for e in cache.get("pending", []) or []:
        if isinstance(e, dict) and e.get("name"):
            rows.append(e)
        elif isinstance(e, str):
            rows.append({"name": e, "since": None})
    return rows


# ---------------------------------------------------------------- gitlab (campaigns)

def _stamp(epoch) -> str:
    """`_hhmm` with its date: a note about a page that reaches back days needs the day."""
    try:
        return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%m-%d %H:%MZ")
    except (TypeError, ValueError, OSError, OverflowError):
        return "?"


def _audio_names(tree: list) -> list[str]:
    """A session folder's track list: the audio blobs, name-sorted (find_audio_tracks)."""
    return sorted(t["name"] for t in tree if t.get("type") == "blob"
                  and os.path.splitext(t.get("name", ""))[1].lower() in AUDIO_EXTENSIONS)


def _tracks_url(base: str, pid: str, sess: str, ref: str) -> str:
    return (f"{base}/api/v4/projects/{pid}/repository/tree"
            f"?path={urllib.parse.quote('recordings/' + sess, safe='')}"
            f"&ref={urllib.parse.quote(ref, safe='')}&per_page={TREE_PER_PAGE}")


def _pipeline_ran(base: str, pid: str, pipeline_id, headers: dict) -> bool:
    """Whether a `failed` pipeline is a failure of WORK: one of its jobs failed.

    GitLab also says `failed` of a pipeline it created with no job in it — a push to main
    that touches nothing the publish job watches ([[publish-zero-job-pipelines]]; measured
    2026-10-06 in meeting-minutes and both campaign content repos, `started_at` null,
    jobs []). That is nobody's failure and must never red a session. Retried attempts are
    left out by the API's default, so a transcribe that failed twice and then passed
    reads as it ended."""
    jobs = _get_json(f"{base}/api/v4/projects/{pid}/pipelines/{pipeline_id}/jobs"
                     f"?per_page={TREE_PER_PAGE}", headers)
    return any(isinstance(j, dict) and j.get("status") == "failed" for j in jobs)


def _commit_session(base: str, pid: str, sha: str, headers: dict) -> str | None:
    """The session a commit's title names, or None when it names none. The notes handler
    writes `notes: session <s> (agentic, ADR-0038)` (app/obsidianai recording.py)."""
    c = _get_json(f"{base}/api/v4/projects/{pid}/repository/commits/{sha}", headers)
    m = SESSION_ANY_RE.search(str(c.get("title", "")))
    return m.group(0) if m else None


def _tracks_done(base: str, pid: str, ref: str, headers: dict, total: int) -> int:
    """How many tracks a transcription that has STOPPED got through, from the newest commit
    on its branch: the dnd-worker's own checkpoint subject (`track <stem> [i/total]`), all
    of them once it committed the merged transcript, none before the first checkpoint."""
    commits = _get_json(f"{base}/api/v4/projects/{pid}/repository/commits"
                        f"?ref_name={urllib.parse.quote(ref, safe='')}&per_page=1", headers)
    title = str(commits[0].get("title", "")) if commits else ""
    m = TRACK_RE.search(title)
    if m:
        return int(m.group(1))
    return total if "merged transcript" in title else 0


def _judge_page(payload: list, base: str, pid: str, headers: dict, cond: Conditional,
                prev_live: list, prev_finished: list, now: int, content: bool,
                label: str, degraded: list[str]) -> tuple[list, list, bool]:
    """One pipelines page (newest first) -> (live rows, finished rows, retry?).

    `content` is the content repo of a split campaign: only its `main` is read — that is
    where a session's notes are published — and only for pipelines a session's own commit
    started; any other push to a vault is not a recording.

    A FINISHED row is evidence of how an act ended, kept EVIDENCE_WINDOW_S:
      * `skipped` is never one — a checkpoint push's residue, no work and no verdict;
      * on a session branch only the NEWEST pipeline that is not `skipped` counts, and
        only as `success` or `failed`: a re-run buries the run before it, and a run
        somebody cancelled is a mind changed, not a verdict (the ci-stats judgments);
      * on `main` every one counts, `canceled` included — a publish the next push
        overtook was published by that next pipeline, and `_publish_verdict` needs to
        know where the session's own stood in the line.
    ⭐ A `main` pipeline is a session's OWN publish only when a PUSH started it. One
    started by hand (`api`, `web` — a re-publish, the press) runs on main's tip, and the
    tip's commit is the last session's notes for as long as nothing else is pushed: read
    by its title, #1881 on meeting-minutes (2026-10-03, the day the site was rebuilt by
    hand) was the publish of a session from 2026-09-09, and that session would have ended
    a second time, three weeks late. Such a pipeline names no session — it still counts
    in the line, as one that published whatever main held.
    What the list does not say is read ONCE per row and kept with it (`real` — a job of
    it failed; `session` — whose publish it is; `tracks` and `k` — the track strip's
    ending), from the previous snapshot when the row was already there. These reads are
    unconditional on purpose: their answers never change, and a 304 for a row this
    snapshot has no answer for would leave nothing to carry forward. `retry` is true when
    one of them failed: the caller forgets the page's ETag, so the next tick asks again
    instead of living with a row nobody finished reading.
    """
    was_live = {r.get("id"): r for r in prev_live or []}
    was_finished = {r.get("id"): r for r in prev_finished or []}
    live, finished, retry = [], [], False
    seen: set[str] = set()      # session branches that already showed a pipeline that ran
    for p in payload:
        ref, status = str(p.get("ref", "")), p.get("status")
        is_session = ref.startswith("session/") and not content
        if not is_session and ref != "main":
            continue
        # GitLab names how a pipeline was started; a list without the column (an older
        # one) reads as a push, the gate strip's own rule in the page.
        pushed = p.get("source") in (None, "push")
        if status in LIVE_PIPELINE:
            row = {"ref": p.get("ref"), "status": status, "id": p.get("id"),
                   "sha": p.get("sha"), "url": p.get("web_url"),
                   "since": _epoch(p.get("created_at"))}
            old = was_live.get(p.get("id")) or {}
            if is_session:
                seen.add(ref)
                # The transcribe act's REAL numerator: the newest commit subject on the
                # session branch is "transcribe(<s>): track <stem> [i/total]" while the
                # dnd-worker checkpoints. One conditional read per LIVE session pipeline.
                bref = urllib.parse.quote(ref, safe="")
                try:
                    commits = _get_json(
                        f"{base}/api/v4/projects/{pid}/repository/commits"
                        f"?ref_name={bref}&per_page=1", headers, cond)
                    m = TRACK_RE.search(commits[0]["title"]) if commits else None
                    if m:
                        row["k"], row["n"] = int(m.group(1)), int(m.group(2))
                except NotModified:
                    row["k"], row["n"] = old.get("k"), old.get("n")
                except SourceError:
                    pass    # progress is garnish; the act itself still shows
                # The session's track NAMES (LFS pointers list like files), so a
                # whisper job — which knows only the file it was handed — can be
                # attributed to this session, and `n` exists before the first
                # checkpoint commit. One conditional read per live session.
                try:
                    row["tracks"] = _audio_names(_get_json(
                        _tracks_url(base, pid, ref.removeprefix("session/"), ref),
                        headers, cond))
                except NotModified:
                    if old.get("tracks") is not None:
                        row["tracks"] = old["tracks"]
                except SourceError:
                    pass    # same: garnish
            elif p.get("sha") and pushed:
                # A live main pipeline is the publish act; its commit title names the
                # session when the notes handler pushed it. No match -> repo-wide row.
                try:
                    c = _get_json(
                        f"{base}/api/v4/projects/{pid}/repository/commits/{p['sha']}",
                        headers, cond)
                    m = SESSION_ANY_RE.search(str(c.get("title", "")))
                    if m:
                        row["session"] = m.group(0)
                except NotModified:
                    if old.get("session"):
                        row["session"] = old["session"]
                except SourceError:
                    pass
            if content and not row.get("session"):
                continue    # a push to the vault that is no session's publish
            live.append(row)
            continue
        if status == "skipped":
            continue
        if is_session:
            newest = ref not in seen
            seen.add(ref)
            if not newest or status not in ("success", "failed"):
                continue
        elif status not in ("success", "failed", "canceled"):
            continue
        at = _epoch(p.get("updated_at") or p.get("created_at"))
        if at is None or now - at > EVIDENCE_WINDOW_S:
            continue
        was = was_finished.get(p.get("id")) or {}
        if was.get("status") != status:
            was = {}
        row = {**was, "ref": p.get("ref"), "status": status, "id": p.get("id"),
               "sha": p.get("sha"), "url": p.get("web_url"), "at": at}
        try:
            if status == "failed" and "real" not in row:
                row["real"] = _pipeline_ran(base, pid, p.get("id"), headers)
            if not is_session and "session" not in row:
                row["session"] = (_commit_session(base, pid, p["sha"], headers)
                                  if p.get("sha") and pushed else None)
            # The track strip's ending, only while the transcription's own lap can run.
            if is_session and now - at < FINISHED_KEEP_S and "tracks" not in row:
                seen_live = (was_live.get(p.get("id")) or {}).get("tracks")
                row["tracks"] = list(seen_live) if seen_live is not None else _audio_names(
                    _get_json(_tracks_url(base, pid, ref.removeprefix("session/"),
                                          p.get("sha") or ref), headers))
        except SourceError as exc:
            retry = True
            degraded.append(f"{label} pipeline #{p.get('id')} unread ({exc}) — "
                            "its ending is not drawn until it is")
        if is_session and row.get("real") and "tracks" in row and "k" not in row:
            try:
                row["k"] = _tracks_done(base, pid, ref, headers, len(row["tracks"]))
            except SourceError:
                row["k"] = None     # the branch is gone: where it stopped is unread
        finished.append(row)
    return live, finished, retry


def _page_floor(payload: list) -> int | None:
    """When the page is FULL, the creation time of its oldest row — everything older was
    not read. None when the page holds every pipeline the project has."""
    if len(payload) < PIPELINES_PER_PAGE:
        return None
    return _epoch((payload[-1] or {}).get("created_at"))


def collect_repo(base: str, repo: dict, token: str, cond: Conditional,
                 prev: dict | None, degraded: list[str], now: int | None = None) -> dict:
    """One campaign repo -> its cache section: `pipelines` and `finished` (the repo the
    session branches run in), `content_pipelines` and `content_finished` (the content
    repo's `main`, when that is another repo), `pending`, `failed`, and `pipelines_ok`.

    Each section carries forward from the previous snapshot on 304; a failed read
    degrades THIS repo's section and ships the siblings (the ci_stats failure shape).
    """
    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())
    prev = prev or {}
    pid = urllib.parse.quote(str(repo["id"]), safe="")
    # The git-as-queue lives on the CONTENT repo (`queue`), which for the split
    # campaigns is not the repo the pipelines run in; unset = the same repo.
    qid = urllib.parse.quote(str(repo.get("queue") or repo["id"]), safe="")
    headers = {"PRIVATE-TOKEN": token}
    out = {"pipelines": prev.get("pipelines", []),
           "finished": prev.get("finished", []),
           "floor": prev.get("floor"),
           "content_pipelines": prev.get("content_pipelines", []),
           "content_finished": prev.get("content_finished", []),
           "content_floor": prev.get("content_floor"),
           "pending": _pending_rows(prev),
           "failed": prev.get("failed", []),
           "pipelines_ok": True}
    label = repo.get("label", repo["id"])

    # The publish of a split campaign runs in its CONTENT repo: the -recordings twin's
    # `main` only ever gets `skipped` rows (measured 2026-10-06), so reading it alone left
    # the publish station of avernus and pirates dark and their end unreadable.
    pages = [(pid, "", False)]
    if qid != pid:
        pages.append((qid, "content_", True))
    for project, key, content in pages:
        url = f"{base}/api/v4/projects/{project}/pipelines?per_page={PIPELINES_PER_PAGE}"
        try:
            payload = _get_json(url, headers, cond)
            live, finished, retry = _judge_page(
                payload, base, project, headers, cond, out[f"{key}pipelines"],
                out[f"{key}finished"], now, content, label, degraded)
            out[f"{key}pipelines"], out[f"{key}finished"] = live, finished
            out[f"{key}floor"] = _page_floor(payload)
            if retry:
                cond.forget(url)
        except NotModified:
            pass
        except SourceError as exc:
            out["pipelines_ok"] = False
            degraded.append(f"{label} {'content ' if content else ''}pipelines: {exc}")
        # A full page reaches back only so far, and a pipeline can run for three days: one
        # older than the page's oldest row could still be running, unseen. Said rather
        # than assumed away — in ordinary weeks a hundred rows go back far longer.
        floor = out[f"{key}floor"]
        if isinstance(floor, int) and now - floor < LIVE_HORIZON_S:
            degraded.append(f"{label}: {PIPELINES_PER_PAGE} pipelines since {_stamp(floor)} "
                            "— one still running from before then would be unread")

    for section, path in (("pending", "recording-jobs/pending"),
                          ("failed", "recording-jobs/failed")):
        try:
            tree = _get_json(
                f"{base}/api/v4/projects/{qid}/repository/tree"
                f"?path={urllib.parse.quote(path, safe='')}"
                f"&ref=main&per_page={TREE_PER_PAGE}", headers, cond)
            names = [t["name"] for t in tree
                     if t.get("type") == "blob"
                     and SESSION_ANY_RE.search(t.get("name", ""))]
            if section == "failed":
                out[section] = names
                continue
            # A pending file's `since` is the commit that landed it — one conditional
            # read per file (the track-list discipline). The dead-man and the wall's
            # "queued for" both hang off it; unknown stays None, never `now`.
            known = {e["name"]: e.get("since") for e in out["pending"]}
            rows = []
            for name in names:
                since = known.get(name)
                try:
                    commits = _get_json(
                        f"{base}/api/v4/projects/{qid}/repository/commits"
                        f"?path={urllib.parse.quote(path + '/' + name, safe='')}"
                        f"&ref_name=main&per_page=1", headers, cond)
                    if commits:
                        since = _epoch(commits[0].get("committed_date")
                                       or commits[0].get("created_at"))
                except NotModified:
                    pass    # carried from `known`
                except SourceError:
                    pass    # landing time unknown this tick; the act still shows
                rows.append({"name": name, "since": since})
            out[section] = rows
        except NotModified:
            pass
        except SourceError as exc:
            # An empty dir can 404 once its last file leaves — that is "none", not a
            # fault (GitLab prunes empty trees).
            if "HTTP 404" in str(exc):
                out[section] = []
            else:
                degraded.append(f"{label} {section}: {exc}")
    return out


# ---------------------------------------------------------------- assembly

def _publish_verdict(rows: list[dict], sess: str) -> tuple[str, int] | None:
    """How a session's notes were published — `("done" | "bad", when)` — from its repo's
    finished `main` pipelines, or None when none of them says.

    Its OWN pipeline is the one its notes commit's PUSH started (the commit's title
    names the session; the newest such, when the notes ran twice — collect_repo gives
    `session` to pushed pipelines only). That one is not always the one
    that published it: when a second push lands while it still waits, GitLab cancels it
    for the newer pipeline, which builds a `main` that holds both commits — six meeting
    notes landing in ten minutes on 2026-09-06 left five publishes `canceled` and one
    that ran. `main` only moves forward, so every pipeline at or after the session's own
    built its notes too, and the verdict is the first of those that PASSED: from then on
    they are on the site, whatever a later push did. With none passed yet it is the
    newest that failed — a job of it failed (`real`), never a pipeline GitLab made with
    no job in it. With neither, nothing has published them yet and nothing says so here.
    """
    own = [r["id"] for r in rows if r.get("session") == sess]
    if not own:
        return None
    line = sorted((r for r in rows if r["id"] >= max(own)), key=lambda r: r["id"])
    passed = next((r for r in line if r.get("status") == "success"), None)
    if passed is not None:
        return "done", passed["at"]
    failed = [r for r in line if r.get("status") == "failed" and r.get("real") is True]
    return ("bad", failed[-1]["at"]) if failed else None


def assemble(share: list[dict], repos: dict[str, dict], jobs: list[dict],
             repo_rows: list[dict], now: int,
             whisper: dict | None = None, poke: dict | None = None,
             timer_next: int | None = None,
             ingest_last_start: int | None = None,
             verdicts: dict[str, dict] | None = None) -> list[dict]:
    """Merge every source into one row per session, acts in story order.

    An act with any live signal is `on` (or `bad`); everything left of the
    furthest signal is `done`, everything right is `wait` — the pipe device's
    monotonic walk. A session no source says is still walking is a row once more
    when a record says how it ENDED, with `ended` and the verdict in its acts (the
    ending block below); with no such record it is not a row at all.
    `whisper` is the running job from whisper_job(), attributed here by filename.
    `poke` is scan_poke()'s state (None = absent or stale), `timer_next` the
    ingest timer's next fire and `ingest_last_start` the ingest unit's last start:
    the two wait acts' honest deadlines hang off them — including the case where
    a poke was evidently MISSED (the dead-men's own rule, applied to the deadline).
    """
    by_channel = {}
    for r in repo_rows:
        for sub in r.get("match", []):
            by_channel[sub] = r.get("label", r["id"])
    default_label = next((r.get("label", r["id"]) for r in repo_rows
                          if r.get("default")), None)

    def repo_for(channel: str | None) -> str | None:
        for sub, label in by_channel.items():
            if channel and sub in channel.lower():
                return label
        return default_label

    sessions: dict[str, dict] = {}

    def row(sess: str) -> dict:
        return sessions.setdefault(sess, {"session": sess, "channel": None,
                                          "repo": None, "acts": {}, "tracks": None})

    for s in share:
        r = row(s["session"])
        r["channel"] = s["channel"] or r["channel"]
        r["repo"] = repo_for(s["channel"]) or r["repo"]
        if s.get("cooking"):
            r["acts"]["cook"] = {"st": "on", "since": s["since"]}
        else:
            # `settle_at` is the quiet point (== `since` for a marked cook, which
            # skips the wait); `eta` is the tick that collects it. The wall glides
            # to `eta` and prints both moments.
            settle = s["quiesce_at"]
            # A marked cook's deadline is its landing — unless the poke evidently
            # failed (no ingest start since the landing, grace elapsed: the drill of
            # 2026-08-27 showed `->13:19:01` while the timer was the real collector),
            # in which case the timer tick is the honest target, like any settler.
            poked = bool(s.get("complete"))
            if poked and isinstance(ingest_last_start, int) \
                    and ingest_last_start < s["since"] \
                    and now - s["since"] >= INGEST_GRACE_S:
                poked = False
            r["acts"]["ingest"] = {"st": "on", "since": s["since"],
                                   "settle_at": settle,
                                   "eta": settle if poked
                                   else ingest_eta(settle, timer_next)}

    for label, cache in repos.items():
        # A split campaign's publish runs on its content repo's `main`: the same walk,
        # read from the second page (collect_repo).
        for p in [*(cache.get("pipelines") or []), *(cache.get("content_pipelines") or [])]:
            ref = str(p.get("ref", ""))
            if ref.startswith("session/"):
                sess = ref.removeprefix("session/")
                r = row(sess)
                r["repo"] = label
                act = {"st": "on", "since": p.get("since"), "url": p.get("url")}
                if p.get("k") is not None and p.get("n"):
                    act["k"], act["n"] = p["k"], p["n"]
                r["acts"]["transcribe"] = act
                if p.get("tracks") is not None:
                    r["tracks"] = list(p["tracks"])
            elif ref == "main":
                sess = p.get("session") or f"{label} publish"
                r = row(sess)
                r["repo"] = label
                r["acts"]["publish"] = {"st": "on", "since": p.get("since"),
                                        "url": p.get("url")}
        for entry in _pending_rows(cache):
            m = SESSION_ANY_RE.search(entry["name"])
            if m:
                r = row(m.group(0))
                r["repo"] = r["repo"] or label
                # `since` = the landing commit; unknown is unknown (no key), never
                # `now` — that restarted the wall's "queued for" every 55 s tick
                # (measured 2026-08-26: 58 min read as "queued 8s").
                act = {"st": "wait"}
                if isinstance(entry.get("since"), int):
                    act["since"] = entry["since"]
                # The honest deadline while the poke path is NOT live (absent, stale
                # or down) — or when THIS file's poke was evidently missed (grace
                # elapsed, nothing heard since it landed: a muted hook, an ntfy 429):
                # the next grid hour. Live and heard, the pickup is seconds away and
                # a deadline would only lie long.
                live = bool(poke and poke.get("connected"))
                missed = (live and isinstance(entry.get("since"), int)
                          and now - entry["since"] >= POKE_GRACE_S
                          and not (isinstance(poke.get("last_poke"), int)
                                   and poke["last_poke"] >= entry["since"]))
                if not live or missed:
                    act["eta"] = next_grid(now)
                # The last closed job for THIS file, newer than its landing: the strip
                # prints it ("notes · failed x3 · …") instead of a bare "queued 47m"
                # ([[recording-stats-job-errors]]).
                v = (verdicts or {}).get(entry["name"])
                if v and isinstance(entry.get("since"), int) and isinstance(v.get("at"), int) \
                        and v["at"] >= entry["since"]:
                    act["last"] = {"st": v["st"], "at": v["at"], "n": v.get("n", 0),
                                   "error": v.get("error", "")}
                r["acts"].setdefault("notes", act)
        for name in cache.get("failed", []):
            m = SESSION_ANY_RE.search(name)
            if m:
                r = row(m.group(0))
                r["repo"] = r["repo"] or label
                r["acts"]["notes"] = {"st": "bad"}

    for j in jobs:
        if not j["session"]:
            continue
        r = row(j["session"])
        if j["status"] == "processing":
            r["acts"]["notes"] = {"st": "on", "since": j["since"]}
        elif r["acts"].get("notes", {}).get("st") != "on":
            r["acts"].setdefault("notes", {"st": "wait", "since": j["since"]})
            # obsidianai holds the job already: the scanner's grid is no longer the
            # thing it waits for (the usage gate or the FIFO is), so no deadline.
            r["acts"]["notes"].pop("eta", None)

    # Within-track progress ([[whisper-progress-marker]]). whisper knows only the FILE
    # it is decoding, so the job goes to the one live session whose track list holds
    # that name — and to none when two do (the same player names recur across
    # campaigns; a guess would move the wrong bar). obsidianai's voice messages
    # upload as `audio.wav`, never a Craig track name, so they never match. `k` stays
    # "tracks done" (the int the note prints), `p` is the running track's own
    # fraction, `cur` names it — the wall fills (k + p) / n, every part counted.
    if whisper and whisper.get("file"):
        hits = [r for r in sessions.values()
                if r["acts"].get("transcribe", {}).get("st") == "on"
                and whisper["file"] in (r.get("tracks") or ())]
        if len(hits) == 1:
            hit = hits[0]
            act = hit["acts"]["transcribe"]
            if not act.get("n"):
                act["k"], act["n"] = 0, len(hit["tracks"])
            dur = whisper.get("duration_s")
            done = whisper.get("processed_s") or 0
            if isinstance(dur, (int, float)) and dur > 0:
                act["p"] = round(min(1.0, max(0.0, float(done) / float(dur))), 4)
            act["cur"] = {"file": whisper["file"], "processed_s": done,
                          "duration_s": dur, "since": whisper.get("started")}
            # whisper has this track and is WAITING for the card ([[gpu-work-on-the-wall]]) —
            # one job on the card at a time, and a wait behind a long render is accepted. The
            # wait's own start and the depth ride along so the wall says "waiting", not
            # "decoding", and the lit track waits instead of pulsing.
            if whisper.get("waiting_for_card"):
                act["cur"].update({"waiting_since": whisper.get("waiting_since"),
                                   "ahead": whisper.get("card_queue_ahead")})

    # The transcription as a JOB with one station per track (Daniel 2026-08-26: "spawn
    # one job with 7 checkpoints" over "whisper 5/7 on one bar"). dnd-worker walks the
    # tracks in name order and skips checkpointed ones (app/dnd-worker/app/cli.py), so
    # position IS state: the first k are done, the (k+1)th is the one being decoded,
    # the rest wait. The lit track carries whisper's own `p` when the job was
    # attributed above, and pulses "active, progress unknown" when it was not.
    for r in sessions.values():
        act = r["acts"].get("transcribe")
        if not act or act.get("st") != "on" or not r.get("tracks"):
            continue
        k = act.get("k") or 0
        lit_waits = "waiting_since" in (act.get("cur") or {})
        walk = []
        for i, f in enumerate(r["tracks"]):
            t = {"name": _speaker(f), "file": f,
                 "st": "done" if i < k else ("wait" if lit_waits else "on") if i == k else "wait"}
            if i == k and act.get("p") is not None:
                t["p"] = act["p"]
            walk.append(t)
        act["tracks"] = walk

    # ⭐ How a session ENDED ([[recording-finished-work]]). Everything above is what is
    # still walking; a session none of it names has stopped, and these are the records
    # that say how — each the work's own, with its own stamp:
    #   T  its session pipeline, finished: `success`, or `failed` with a job that failed
    #   N  its recording jobs obsidianai has closed (`verdicts`: the newest per job-file)
    #   P  the publish of its notes (`_publish_verdict`)
    transcriptions: dict[str, tuple[str, dict]] = {}
    publishes: dict[str, list[dict]] = {}
    for label, cache in repos.items():
        for f in [*(cache.get("finished") or []), *(cache.get("content_finished") or [])]:
            ref = str(f.get("ref", ""))
            if not isinstance(f.get("at"), int) or not isinstance(f.get("id"), int):
                continue
            if ref == "main":
                publishes.setdefault(label, []).append(f)
            elif ref.startswith("session/") and (f.get("status") == "success"
                                                 or f.get("real") is True):
                # A `failed` row nobody could read the jobs of is no verdict yet, and one
                # with no failed job never ran (collect_repo's `real`).
                transcriptions[ref.removeprefix("session/")] = (label, f)
    closed: dict[str, list[dict]] = {}
    for name, v in (verdicts or {}).items():
        m = SESSION_ANY_RE.search(name)
        if m and isinstance(v.get("at"), int):
            closed.setdefault(m.group(0), []).append(v)
    named = {f.get("session") for rows in publishes.values() for f in rows} - {None}

    for sess in sorted((set(transcriptions) | set(closed) | named) - set(sessions)):
        label, t = transcriptions.get(sess, (None, None))
        # A session is re-run under its own name, so a record older than its newest
        # transcription belongs to an earlier run and says nothing about this one.
        since = t["at"] if t else None
        known: dict[str, dict] = {}
        stamps: list[int] = []
        if t is not None:
            known["transcribe"] = {"st": "bad" if t["status"] == "failed" else "done"}
            if t["status"] == "failed":
                # The one pipeline that ends a session by itself: nothing follows a
                # transcription that failed. A success never does — its own last job
                # queued the notes, so the story goes on.
                stamps.append(t["at"])
        jobs_closed = [v for v in closed.get(sess, []) if since is None or v["at"] >= since]
        if jobs_closed:
            # The worker's own word. A notes job that failed leaves its file in pending/,
            # which is still walking and never reaches here; what does is a job whose
            # file this collector does not read — a campaign's analysis, in the DM vault.
            known["notes"] = {"st": "bad" if any(v.get("st") == "failed" for v in jobs_closed)
                              else "done"}
            stamps.append(max(v["at"] for v in jobs_closed))
        for lab, rows in publishes.items():
            pub = _publish_verdict(rows, sess)
            if pub and (since is None or pub[1] >= since):
                known["publish"] = {"st": pub[0]}
                stamps.append(pub[1])
                label = label or lab
        # No stamp, no end: a record that does not close anything draws nothing. No repo
        # either — the end came from a job alone, with no pipeline left to say where the
        # session lived — and a lane with no home is not drawn rather than drawn as `?`.
        if not stamps or label is None or now - max(stamps) >= FINISHED_KEEP_S:
            continue
        r = row(sess)
        r["repo"] = label
        r["acts"].update(known)
        r["ended"] = max(stamps)

    # The TRANSCRIPTION's own ending, on the act: the track strip is a lane of its own and
    # holds its lap from the pipeline's end while the session walks on to its notes — or
    # ended above. Only on a walk that is past the act, so the act stays where the walk
    # put it; a run that failed crosses the track it stopped on and leaves the rest unlit,
    # and one that failed after its last track (the landing job) leaves every track done.
    for sess, (_label, t) in transcriptions.items():
        r = sessions.get(sess)
        if r is None or now - t["at"] >= FINISHED_KEEP_S:
            continue
        act = r["acts"].get("transcribe")
        if act is None and ("notes" in r["acts"] or "publish" in r["acts"]):
            act = r["acts"]["transcribe"] = {"st": "done"}
        if act is None or act.get("st") not in ("done", "bad"):
            continue
        act["ended"] = t["at"]
        if t.get("url"):
            act["url"] = t["url"]
        files = t.get("tracks")
        stopped = len(files or []) if t["status"] == "success" else t.get("k")
        if files and isinstance(stopped, int):
            act["tracks"] = [{"name": _speaker(f), "file": f,
                              "st": "done" if i < stopped else "bad" if i == stopped else "wait"}
                             for i, f in enumerate(files)]

    out = []
    for sess in sorted(sessions, reverse=True):
        r = sessions[sess]
        marked = [i for i, a in enumerate(ACTS) if a in r["acts"]]
        furthest = max(marked) if marked else 0
        acts = []
        for i, name in enumerate(ACTS):
            a = r["acts"].get(name)
            if a:
                acts.append({"name": name, **a})
            else:
                acts.append({"name": name, "st": "done" if i < furthest else "wait"})
        o = {"session": r["session"], "channel": r["channel"],
             "repo": r["repo"], "acts": acts}
        if r.get("ended") is not None:
            o["ended"] = r["ended"]
        out.append(o)
    return out


# ---------------------------------------------------------------- plumbing

def load_env_file(path: str) -> None:
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ[key] = value


def emit(payload: dict, output: str | None) -> None:
    text = json.dumps(payload, indent=2)
    if not output:
        print(text)
        return
    tmp = f"{output}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, output)


def read_snapshot(path: str | None) -> dict | None:
    if not path:
        return None
    try:
        with open(path) as fh:
            prev = json.load(fh)
    except (OSError, ValueError):
        return None
    return prev if isinstance(prev, dict) else None


def snapshot(output: str | None = None, state_dir: str | None = None) -> dict:
    degraded: list[str] = []
    now = int(datetime.now(timezone.utc).timestamp())
    snap: dict = {"schema": SCHEMA, "collected_at": _now(), "degraded": degraded,
                  "sessions": [], "repos": {}, "pipelines_read": False}

    prev = read_snapshot(output)
    # ⭐ A previous snapshot is reused only under its own SCHEMA. Its `repos` cache holds
    # rows this code's predecessor judged, and with the ETags still remembered every page
    # would answer 304 and carry those verdicts on — the first run after a landing has to
    # read and judge everything again (ci-stats' lost first lap, 2026-09-29).
    if prev is not None and prev.get("schema") != SCHEMA:
        prev = None
    cond = Conditional(f"{state_dir}/etags.json" if state_dir else None,
                       enabled=prev is not None)

    share = share_sessions(os.environ.get("SHARE_DIR", "/tank/recordings/craig"),
                           now, degraded)
    jobs = obsidianai_jobs(
        os.environ.get("OBSIDIANAI_DB", "/var/lib/obsidianai/assistant.db"), degraded)
    verdicts = obsidianai_verdicts(
        os.environ.get("OBSIDIANAI_DB", "/var/lib/obsidianai/assistant.db"), now, degraded)
    whisper = whisper_job(
        os.environ.get("WHISPER_STATE", "/var/lib/whisper/state/job.json"), now, degraded)
    poke = scan_poke(
        os.environ.get("SCAN_POKE_STATE", "/var/lib/obsidianai/recording-scan/poke.json"),
        now, degraded)

    try:
        repo_rows = json.loads(os.environ.get("RECORDING_REPOS") or "[]")
    except ValueError as exc:
        repo_rows = []
        degraded.append(f"RECORDING_REPOS is not valid JSON ({exc})")
    token = os.environ.get("GL_TOKEN_CAMPAIGNS", "")
    base = os.environ.get("GITLAB_URL", "https://gitlab.manamesh.org").rstrip("/")
    # A missing token or repo list is a MISCONFIGURED collector, not a quiet estate
    # (the ci_stats GITLAB_PROJECTS lesson): say so, and still ship the local acts.
    if not repo_rows:
        degraded.append("RECORDING_REPOS is empty — campaign repos unread")
    elif not token:
        degraded.append("GL_TOKEN_CAMPAIGNS is empty — campaign repos unread")
    else:
        for r in repo_rows:
            label = r.get("label", r["id"])
            snap["repos"][label] = collect_repo(
                base, r, token, cond, (prev or {}).get("repos", {}).get(label),
                degraded, now)
        # Whether THIS tick read every pipelines page (a 304 is a read). hoststats asks it
        # before it calls a finished whisper job nobody's: a session the collector could
        # not look for is not a session that is absent.
        snap["pipelines_read"] = all(c.get("pipelines_ok") for c in snap["repos"].values())

    settling = [s for s in share if not s.get("cooking")]
    timer_next = ingest_timer_next() if settling else None
    last_start, running = ingest_unit_state() if any(
        s.get("complete") for s in settling) else (None, False)
    snap["sessions"] = assemble(share, snap["repos"], jobs, repo_rows, now, whisper,
                                poke, timer_next, last_start, verdicts=verdicts)
    degraded.extend(poke_misses(snap["repos"], jobs, poke, now, verdicts))
    degraded.extend(ingest_misses(share, last_start, running, now))
    cond.save()
    snap["timing"] = {"requests": cond.fetched + cond.not_modified,
                      "fetched": cond.fetched, "not_modified": cond.not_modified}
    return snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", metavar="PATH",
                    help="KEY=VALUE config (GITLAB_URL/RECORDING_REPOS/"
                         "GL_TOKEN_CAMPAIGNS/SHARE_DIR/OBSIDIANAI_DB/WHISPER_STATE/"
                         "SCAN_POKE_STATE)")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    ap.add_argument("--state-dir", metavar="DIR",
                    help="where the ETag memory lives (the unit's StateDirectory)")
    args = ap.parse_args(argv)
    if args.env_file:
        load_env_file(args.env_file)
    emit(snapshot(args.output, args.state_dir), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
