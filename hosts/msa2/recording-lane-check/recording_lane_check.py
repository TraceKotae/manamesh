#!/usr/bin/env python3
"""recording-lane-check — the verdict behind the `services_recording-lane` Gatus row
(ADR-0027's 2026-10-07 amendment; the tts-lane-check mold).

Run by hosts/msa2/recording-lane-reporter.nix every ~5 min:

    recording-lane-check --env-file /run/secrets/rendered/recording-stats.env \
        --queue campaigns/avernus-dm-vault=avernus-dm

WHAT IT ANSWERS. Is a recorded session stuck for good — standing at a stage with nothing
running, so that it gets no transcript or no notes until a person acts? The wall draws a
failed transcription red for three minutes, and only while somebody is looking
([[recording-finished-work]]); nothing else on the estate said it. This row is the state
that stays: red, and paging, until the session is re-run or given up.

THREE ANSWERS, NOT TWO — the one way this differs from tts-lane-check:
  exit 0, nothing on stdout   every source was read and no session is stuck
  exit 0, tokens on stdout    what is stuck: the string Gatus shows, mails and pushes
  exit 3                      UNREAD — a source could not be read, so nothing is said
                              about the lane. stderr names the read. The reporter pushes
                              NOTHING and the row's heartbeat bounds the silence.
  any other exit              a crash; the reporter pushes `checker-crashed`.
A probe that could not look reports unread, never fine — and never red
either: GitLab is away for a quarter of an hour at every press, and a row that paged for
that would teach its reader to ignore it. Gatus knows up and down only
([[gatus-verdict-rows-unknown]]), so the third answer is silence with a bound.

IT ASKS THE WORK FOR ITS OWN STATE, not the pipeline list for its history. A session
walks branch -> transcript on main -> job-file -> notes, and each stage leaves a mark of
its own that stays true however old it is:

  T  a `session/*` branch that is NOT MERGED into main, with no pipeline still walking.
     The transcript never landed. Why is read off the branch's newest pipeline that is
     not `skipped` (the checkpoint pushes leave skipped rows newer than the pipeline that
     made them): a job of it failed — after GitLab's own retries, the pipeline is only
     `failed` once they are spent — or it was cancelled and nothing followed, or no
     pipeline ever ran for the push.
  L  a session whose newest real pipeline failed in `land-enqueue` although its branch is
     merged or gone, and that has no job-file anywhere in its queue: the transcript
     landed and the notes were never asked for. land-enqueue makes a push that a moved
     main turned away again on a fresh clone, three times at most, so what fails the job
     is GitLab refusing the push, a GitLab it could not reach, or a main that kept moving.
  N  a job-file in the queue repo's `recording-jobs/failed/`: obsidianai gave up on the
     notes after its attempts and moved the file there (recording_scan._escalate).
  C  a recording Craig's exporter owes: not archived onto the share two hours after it
     ended — given up, still retried, or past Craig's expiry with no mark at all — read
     from the list the exporter writes at every sweep (--craig-owed; app/craig/exporter/
     export-recordings.sh, write_owed — change the two together). A list older than two
     hours is the exporter itself not sweeping: `craig:exporter-stalled`. A recording
     never reaches GitLab without the exporter, so this is the lane's first stage
     ([[craig-exporter-give-up-red]]; Daniel, 2026-11-21: "D2 a)").

CLEARED BY what a person does about it, each read from the same places:
  * a re-run that passes — the pipeline's own Retry, or the runbook's re-ingest: the
    branch merges, the job-file appears;
  * for N, the file leaving `failed/` — moved back to `pending/` is a re-run, deleted is
    giving up;
  * the session branch being deleted (T only): somebody acted, and the audio's fate was
    theirs to decide;
  * a file named for the session in the queue repo's `recording-jobs/given-up/`: the
    session keeps its audio and its branch and stops being announced;
  * for C, the exporter's own two hand acts, read back from its list: the recording
    archived after a `retry`, or a `give-up` (app/craig/README.md, the exporter).

WHAT THE STRING MAY CARRY. It travels to ntfy and through Mailgun. So a token is a
label from the config, a session id (a date and Craig's id) and one of a fixed set of
words — never a channel, a note's path or a job's error text:

    <label>:<session>:transcribe-failed | land-enqueue-failed | pipeline-failed
                      | canceled | no-pipeline | not-landed | notes-failed | analysis-failed
    craig:<session>:<the exporter's word>     craig:malformed-id     craig:exporter-stalled

The exporter's words are its own (cook-failed, cook-refused, rec-missing, errored,
not-archived, skipped — docs/dnd-pipeline/README.md's table, which the suite holds to the
exporter's script); this file checks their shape, never their spelling, so a word is
spelled in one place. A list line of any other shape is unread, never dropped.

WHAT THIS CANNOT SEE, named rather than dressed up:
  * a job-file that sits in `pending/` — obsidianai down, the usage gate, a long queue.
    The wall's poke dead-man names it while it is watched (recording_stats.poke_misses).
  * a pipeline that never leaves `pending` — the runner's own fault, hosts_msa2's
    gitlab-runner-verify. A pending pipeline is walking here, for as long as it likes: a
    session legitimately waits hours behind a long transcribe.
  * an L older than the repo's first page of failed pipelines (FAILED_PAGE rows).
  * a campaign's analysis job that was never queued while its notes job was.
  * the publish leg ([[publish-refusal-unseen]]).
  * for C, a recording the exporter never learns of: one Craig never wrote a row or raw
    files for, and anything the exporter's own list gets wrong — this file only relays it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

TIMEOUT = 20
# All reads of one run together. A steady run is about ten requests of well under a
# second each; the reporter's own `timeout` and the unit's TimeoutStartSec sit above this.
BUDGET_S = 60
# GitLab's names for a pipeline that has not finished — recording_stats.py's tuple, plus
# the state a cancel passes through. Keep the two in step.
LIVE_PIPELINE = ("running", "pending", "created", "waiting_for_resource", "preparing",
                 "scheduled", "canceling")
# A push whose pipeline has not appeared yet is not a session nobody started: GitLab
# creates it within seconds, and this long without one is the trigger not firing.
NO_PIPELINE_GRACE_S = 900
# A pipeline that only just ended is not yet "for good": the read of its branch and the
# read of its rows are two requests, and a retry pressed by hand flips it back to running.
# One tick's patience buys a verdict that does not flap.
SETTLE_S = 120
PER_PAGE = 100
# One page of a repo's failed pipelines is where an L is looked for (the module docstring
# names the limit). The rows are also what the session refs are read from.
FAILED_PAGE = 100
# A branches or tree listing longer than this many pages was not read to its end, and a
# listing not read to its end has not said "none".
MAX_PAGES = 20
# The pipeline's own job names (ci/recording-transcribe.yml, ci/recording-meetings.yml) —
# the suite reads them out of the templates, so a rename there fails here.
JOB_TRANSCRIBE = "transcribe"
JOB_LAND = "land-enqueue"
# The queue's directories (app/obsidianai recording_scan.py PENDING_DIR / FAILED_DIR, the
# recording handler's done/ archive) and the suffix that says which kind of job a file is.
QUEUE_ROOT = "recording-jobs"
QUEUE_DIRS = ("pending", "done", "failed")
GIVEN_UP_DIR = "given-up"
ANALYSIS_SUFFIX = "__analysis.json"
# What one alert can usefully say; the rest is counted, and read on msa2.
MAX_TOKENS = 6
# Rule C, Craig's exporter. Its list's first line says when it was written: at the start and
# the end of every sweep that could look, two minutes apart when nothing is owed. Older than
# this, the exporter is not sweeping — longer than one cook's ceiling (an hour) and a press's
# window, and as long as a recording waits before it is owed.
CRAIG_LABEL = "craig"
CRAIG_STALL_S = 7200
CRAIG_HEAD_RE = re.compile(r"^# owed (\d+)(?: |$)")
CRAIG_LINE_RE = re.compile(
    r"^(?:((?:\d{4}-\d{2}-\d{2}|unknown)_[A-Za-z0-9]+)|-) ([a-z][a-z-]{0,30})$")

SESSION_RE = re.compile(r"\d{4}-\d{2}-\d{2}_[A-Za-z0-9]+")
BRANCH_PREFIX = "session/"

EXIT_UNREAD = 3


class Unread(Exception):
    """A source could not be read: the lane's state is not known."""


def _epoch(value) -> int | None:
    try:
        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


def _q(text: str) -> str:
    return urllib.parse.quote(text, safe="")


def http_fetch(url: str, headers: dict):
    """(status, response headers, body bytes) — a transport failure is status 0."""
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {}, exc.read()[:160]
    except (urllib.error.URLError, OSError) as exc:
        return 0, {}, str(exc)[:160].encode()


class Api:
    """The campaigns GitLab, read-only. Every failure is Unread, with the read's name."""

    def __init__(self, base: str, token: str, fetch=http_fetch, clock=time.monotonic):
        self.base = base.rstrip("/") + "/api/v4"
        self.headers = {"PRIVATE-TOKEN": token}
        self.fetch = fetch
        self.clock = clock
        self.deadline = clock() + BUDGET_S
        self.calls = 0

    def _raw(self, path: str, what: str):
        # The whole run has a budget, so a GitLab that answers slowly ends as unread and
        # the unit never runs into systemd's own timeout — which would fail the unit and
        # red hosts_msa2 for a fault that is not msa2's.
        if self.clock() > self.deadline:
            raise Unread(f"{what}: the run's {BUDGET_S} s were spent before this read")
        self.calls += 1
        status, headers, body = self.fetch(self.base + path, self.headers)
        if status == 404:
            return 404, headers, None
        if status != 200:
            detail = body[:80].decode(errors="replace") if isinstance(body, bytes) else ""
            raise Unread(f"{what}: HTTP {status} {detail}".strip())
        try:
            return 200, headers, json.loads(body)
        except ValueError:
            raise Unread(f"{what}: not JSON") from None

    def get(self, path: str, what: str):
        status, _, payload = self._raw(path, what)
        if status == 404:
            raise Unread(f"{what}: HTTP 404")
        return payload

    def get_or_absent(self, path: str, what: str):
        """None for a 404. Only for a thing this run has already seen its neighbours of —
        a branch from a listing that answered, a directory beside ones that were listed —
        because GitLab also answers 404 for a project the token cannot see."""
        status, _, payload = self._raw(path, what)
        return None if status == 404 else payload

    def pages(self, path: str, what: str) -> list:
        out, page = [], 1
        sep = "&" if "?" in path else "?"
        for _ in range(MAX_PAGES):
            status, headers, payload = self._raw(
                f"{path}{sep}per_page={PER_PAGE}&page={page}", what)
            if status == 404:
                raise Unread(f"{what}: HTTP 404")
            if not isinstance(payload, list):
                raise Unread(f"{what}: not a list")
            out.extend(payload)
            nxt = headers.get("x-next-page") or ""
            if not nxt:
                return out
            try:
                page = int(nxt)
            except ValueError:
                raise Unread(f"{what}: next page {nxt!r}") from None
        raise Unread(f"{what}: more than {MAX_PAGES} pages")


def _session_of(name: str) -> str:
    """The session a branch or a job-file is named for. A name that carries no
    <date>_<id> is still said — cut down to characters that are safe in an alert."""
    m = SESSION_RE.search(name)
    if m:
        return m.group(0)
    return re.sub(r"[^A-Za-z0-9_.-]", "-", name)[:40] or "unnamed"


def _newest_real(rows: list) -> dict | None:
    for p in rows:                          # GitLab lists newest first
        if isinstance(p, dict) and p.get("status") != "skipped":
            return p
    return None


def _failed_jobs(api: Api, pid: str, pipeline: dict, what: str) -> list[str]:
    jobs = api.get(f"/projects/{pid}/pipelines/{pipeline.get('id')}/jobs?per_page={PER_PAGE}",
                   f"{what} jobs")
    if not isinstance(jobs, list):
        raise Unread(f"{what} jobs: not a list")
    return [str(j.get("name")) for j in jobs
            if isinstance(j, dict) and j.get("status") == "failed"]


def _why_failed(names: list[str]) -> str:
    if JOB_TRANSCRIBE in names:
        return "transcribe-failed"
    if JOB_LAND in names:
        return "land-enqueue-failed"
    return "pipeline-failed"


def _settled(pipeline: dict, now: int) -> bool:
    at = _epoch(pipeline.get("updated_at"))
    # No stamp to read is not "just now": a verdict that waits on a field GitLab stopped
    # sending would wait for ever.
    return at is None or now - at >= SETTLE_S


def queue_state(api: Api, qid: str, label: str) -> dict:
    """What the queue repo's recording-jobs/ holds: the names in failed/, the sessions in
    given-up/, and a way to ask whether a session has a job-file at all. `recording-jobs/`
    itself must answer — every queue repo has one — so a directory missing from ITS
    listing is absent, read from the place that also says "there"."""
    root = api.pages(f"/projects/{qid}/repository/tree?path={_q(QUEUE_ROOT)}",
                     f"{label} {QUEUE_ROOT}/")
    present = {str(t.get("name")) for t in root
               if isinstance(t, dict) and t.get("type") == "tree"}

    def names(sub: str) -> list[str]:
        if sub not in present:
            return []
        tree = api.pages(f"/projects/{qid}/repository/tree?path={_q(f'{QUEUE_ROOT}/{sub}')}",
                         f"{label} {QUEUE_ROOT}/{sub}/")
        return [str(t.get("name")) for t in tree if isinstance(t, dict)]

    failed = [n for n in names("failed") if n.endswith(".json")]
    given_up = {_session_of(n) for n in names(GIVEN_UP_DIR) if not n.startswith(".")}
    cache: dict[str, list[str]] = {"failed": failed}

    def has_job_file(session: str) -> bool:
        for sub in QUEUE_DIRS:
            if sub not in cache:
                cache[sub] = [n for n in names(sub) if n.endswith(".json")]
            if any(n.startswith(session + "__") for n in cache[sub]):
                return True
        return False

    return {"failed": failed, "given_up": given_up, "has_job_file": has_job_file}


def repo_findings(api: Api, repo: dict, queue: dict, now: int) -> list[tuple[str, str]]:
    """(session, what) for the T and L rules of one recordings repo."""
    pid, label = _q(str(repo["id"])), str(repo.get("label") or repo["id"])
    found: list[tuple[str, str]] = []

    branches = api.pages(
        f"/projects/{pid}/repository/branches?search={_q('^' + BRANCH_PREFIX)}",
        f"{label} branches")
    by_name = {str(b.get("name")): b for b in branches
               if isinstance(b, dict) and str(b.get("name", "")).startswith(BRANCH_PREFIX)}

    for name, branch in sorted(by_name.items()):
        if branch.get("merged") is not False:
            continue
        session = _session_of(name[len(BRANCH_PREFIX):])
        what = f"{label} {session}"
        rows = api.get(f"/projects/{pid}/pipelines?ref={_q(name)}&per_page={PER_PAGE}",
                       f"{what} pipelines")
        if not isinstance(rows, list):
            raise Unread(f"{what} pipelines: not a list")
        if any(isinstance(p, dict) and p.get("status") in LIVE_PIPELINE for p in rows):
            continue
        newest = _newest_real(rows)
        if newest is not None and not _settled(newest, now):
            continue
        # ⭐ The listing above is older than the rows just read: a pipeline that passed
        # in between merged its branch first. Ask the branch itself, after its rows.
        fresh = api.get_or_absent(f"/projects/{pid}/repository/branches/{_q(name)}",
                                  f"{what} branch")
        if fresh is None or fresh.get("merged") is not False:
            continue
        tip = _epoch((fresh.get("commit") or {}).get("committed_date"))
        ended = _epoch(newest.get("updated_at")) if newest is not None else None
        if newest is None or (tip is not None and ended is not None and tip > ended):
            # This push has no pipeline of its own: none ran at all, or the newest one
            # ended before the push — a session re-ingested under its old name, in the
            # seconds before GitLab creates the new pipeline. The old run's verdict says
            # nothing about the new push.
            if tip is not None and now - tip < NO_PIPELINE_GRACE_S:
                continue
            why = "no-pipeline"
        elif newest.get("status") == "failed":
            why = _why_failed(_failed_jobs(api, pid, newest, what))
        elif newest.get("status") == "canceled":
            why = "canceled"
        else:
            # `success` with a branch that is not merged, or a status this file does not
            # know: said, never guessed fine.
            why = "not-landed"
        found.append((session, why))

    failed_rows = api.get(f"/projects/{pid}/pipelines?status=failed&per_page={FAILED_PAGE}",
                          f"{label} failed pipelines")
    if not isinstance(failed_rows, list):
        raise Unread(f"{label} failed pipelines: not a list")
    refs = sorted({str(p.get("ref")) for p in failed_rows
                   if isinstance(p, dict) and str(p.get("ref", "")).startswith(BRANCH_PREFIX)})
    for ref in refs:
        session = _session_of(ref[len(BRANCH_PREFIX):])
        branch = by_name.get(ref)
        if branch is not None and branch.get("merged") is False:
            continue                        # T's: said above, or found walking there
        what = f"{label} {session}"
        rows = api.get(f"/projects/{pid}/pipelines?ref={_q(ref)}&per_page={PER_PAGE}",
                       f"{what} pipelines")
        if not isinstance(rows, list):
            raise Unread(f"{what} pipelines: not a list")
        newest = _newest_real(rows)
        if newest is None or newest.get("status") != "failed" or not _settled(newest, now):
            continue
        if JOB_LAND not in _failed_jobs(api, pid, newest, what):
            continue                        # a transcription that failed on a branch that is gone
        if queue["has_job_file"](session):
            continue
        found.append((session, "land-enqueue-failed"))
    return found


def craig_findings(path: str, now: int) -> list[str]:
    """Rule C: a token for each recording Craig's exporter says it owes, and one for a list
    gone stale. Raises Unread for a list it cannot read, or that holds a line it does not."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        raise Unread(f"craig's owed list {path}: absent — no sweep has written one") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise Unread(f"craig's owed list {path}: {exc}") from None
    head = CRAIG_HEAD_RE.match(lines[0]) if lines else None
    if head is None:
        raise Unread(f"craig's owed list {path}: no `# owed <epoch>` first line")
    tokens = []
    if now - int(head.group(1)) > CRAIG_STALL_S:
        tokens.append(f"{CRAIG_LABEL}:exporter-stalled")
    for line in lines[1:]:
        if not line.strip():
            continue
        m = CRAIG_LINE_RE.match(line)
        if m is None:
            raise Unread(f"craig's owed list {path}: a line this checker does not read: {line[:60]!r}")
        session, why = m.groups()
        tokens.append(f"{CRAIG_LABEL}:{session}:{why}" if session else f"{CRAIG_LABEL}:{why}")
    return tokens


def verdict(api: Api, repos: list[dict], extra_queues: list[tuple[str, str]],
            now: int | None = None, craig_owed: str | None = None) -> list[str]:
    """Every stuck session as a sorted list of tokens. Raises Unread."""
    now = int(time.time()) if now is None else now
    tokens: set[str] = set()
    queues: dict[str, dict] = {}
    if craig_owed is not None:
        # first: a local file, and an unreadable one makes the GitLab walk pointless
        tokens.update(craig_findings(craig_owed, now))

    def queue_for(qid_raw: str, label: str) -> dict:
        if qid_raw not in queues:
            queues[qid_raw] = queue_state(api, _q(qid_raw), label)
        return queues[qid_raw]

    def add(label: str, queue: dict, session: str, what: str) -> None:
        if session not in queue["given_up"]:
            tokens.add(f"{label}:{session}:{what}")

    def notes(label: str, queue: dict) -> None:
        for name in queue["failed"]:
            add(label, queue, _session_of(name),
                "analysis-failed" if name.endswith(ANALYSIS_SUFFIX) else "notes-failed")

    for repo in repos:
        label = str(repo.get("label") or repo["id"])
        queue = queue_for(str(repo.get("queue") or repo["id"]), label)
        for session, what in repo_findings(api, repo, queue, now):
            add(label, queue, session, what)
        notes(label, queue)
    for qid_raw, label in extra_queues:
        notes(label, queue_for(qid_raw, label))
    return sorted(tokens)


def render(tokens: list[str]) -> str:
    if len(tokens) <= MAX_TOKENS:
        return ",".join(tokens)
    return ",".join(tokens[:MAX_TOKENS]) + f",+{len(tokens) - MAX_TOKENS}-more"


def load_env_file(path: str) -> dict:
    env: dict[str, str] = {}
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env[key] = value
    return env


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--env-file", required=True,
                    help="recording-stats' rendered env: GITLAB_URL, RECORDING_REPOS, "
                         "GL_TOKEN_CAMPAIGNS")
    ap.add_argument("--queue", action="append", default=[], metavar="PROJECT=LABEL",
                    help="a queue repo no recordings repo names (the DM vault's analysis jobs)")
    ap.add_argument("--craig-owed", metavar="PATH",
                    help="the list of recordings Craig's exporter owes (rule C)")
    args = ap.parse_args(argv)

    # A reporter that was handed nothing to read is broken, not unread: these raise, the
    # exit is not 3, and the row turns red as `checker-crashed`.
    env = load_env_file(args.env_file)
    repos = json.loads(env["RECORDING_REPOS"])
    base, token = env["GITLAB_URL"], env["GL_TOKEN_CAMPAIGNS"]
    if not repos or not token:
        raise SystemExit("recording-lane-check: no repos or no token in the env file")
    extra = []
    for item in args.queue:
        project, sep, label = item.partition("=")
        if not sep or not project or not label:
            raise SystemExit(f"recording-lane-check: --queue wants PROJECT=LABEL, got {item!r}")
        extra.append((project, label))

    try:
        tokens = verdict(Api(base, token, fetch=http_fetch), repos, extra,
                         craig_owed=args.craig_owed)
    except Unread as exc:
        print(f"unread: {exc}", file=sys.stderr)
        return EXIT_UNREAD
    print(render(tokens))
    return 0


if __name__ == "__main__":
    sys.exit(main())
