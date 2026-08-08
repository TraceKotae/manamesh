#!/usr/bin/env python3
"""ci-stats — the estate's two CI systems, for the hub's workload + delivery cards.

The wall already shows what systemd and Kestra are doing. The two things that were
still invisible are the ones that actually gate a change reaching the estate: the
GitHub Actions runs that must go green before CI fast-forwards `deploy`, and the
in-house GitLab pipelines that rebuild the custom images (ADR-0017) — the half of a
two-phase update whose silent failure the train's pin watchdog can only page about
30 minutes later. This is the file contract behind both.

Also here, because it belongs to the same question: **the delivery gap**. `main` is
what is merged, `deploy` is what CI has build-verified, and the hosts pull `deploy`
every five minutes — so "how far is my merge from the wall" is `main`..`deploy` plus
whatever hoststats reports as applied. Two refs, one compare, no new machinery.

The omada/kestra-stats file-contract mold: a 60 s timer writes
/var/lib/ci-stats/latest.json and hoststats RELAYS it into its own snapshot (`ci`),
so the hub pod keeps its four-route allowlist and the jobs card keeps ONE source.
Relayed rather than given its own route (the agenda-stats choice) because these rows
belong beside the running jobs at the same 10 s cadence, not on a slower page.

Credentials, and why there is only one new one:
  * **GitHub** reuses the update train's existing PAT (`kestra_train_github_token`,
    Actions RO among its scopes). Minting a second read-only PAT would have meant two
    tokens to rotate for one repo. ⭐ It is SHARED WITH KESTRA, so — like every such
    key on this host — the sops value holds BASE64 and must be decoded (`_B64`
    suffix). A collector that used it verbatim would 401 forever.
  * **GitLab** gets its own `hub-cistats` project access token (read_api, Reporter,
    expires 2027-08-01, secrets/hosts/msa2-cistats.yaml). Not shared with Kestra ⇒
    stored RAW. It is read-only over a mirror of already-deployed code, so the blast
    radius of the wall holding a view of it is nil — and the pod never sees the token
    at all, only the JSON.
  * **The forge** (ADR-0070) is a SECOND GitLab instance: its project rows carry a
    per-project `url` and their own `hub-cistats` twin token (same scope/expiry
    calendar, same sops file, key `cistats_forge_token`). During the soak this is the
    gate-verdict wall view; post-cutover it is the half that replaces the GitHub rows.

urllib, not curl (the agenda-stats precedent): api.github.com is public, GitLab is
resolvable from msa2 (it is the one host with mesh DNS), and in-process headers keep
both tokens out of argv entirely — /proc/<pid>/cmdline is world-readable.

⭐⭐ EVERY READ IS CONDITIONAL. The card wants a 60 s beat — "is something in flight"
is the question it exists to answer — and a 60 s beat used to mean ~5,700 GitHub calls
a day out of the 5,000/hour budget the UPDATE TRAIN shares. Measured against the real
APIs on 2026-08-02: an `If-None-Match` request that returns **304 does not decrement
`x-ratelimit-remaining`** (4754 -> 4754 across three endpoints), and GitLab honours the
same header on both of its. So the beat stays and the steady-state cost goes to nothing:
a 304 means "reuse the section you already parsed". A run changing state changes the
payload, hence the ETag, hence you get the 200 — immediacy is not traded away for this.

⭐ And GitLab's running-jobs call is SKIPPED whenever no pipeline is live: if nothing is
running, there are no running jobs by definition. That call was being made 1,440 times a
day to be told "none", against this estate's own Rails workers.


Failure shape is PER SOURCE and per project: GitHub down still ships GitLab, a dead
project still ships its sibling, each with a `degraded` note naming which half died.
The file is always FRESH — the wall must never show ghost runs — so only the collector
itself dying leaves a stale snapshot, which hoststats reports.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SCHEMA = "ci-stats/v1"

GITHUB_API = "https://api.github.com"
TIMEOUT = 20

# One page of recent runs is the whole GitHub read. 30 covers a busy evening (the train
# alone can push a dozen an hour) and answers both questions the card asks: what is
# in flight now, and what went red recently. `?status=in_progress` would need a second
# call and still miss `queued`/`waiting`, so classify client-side from one response.
RUNS_PER_PAGE = 30
# A failure older than this is history, not news — the card would otherwise carry a red
# row for a branch that was fixed and force-pushed hours ago.
FAIL_WINDOW_H = 12
# GitHub calls a run in flight one of these; everything else is `completed`.
LIVE_STATUS = ("queued", "in_progress", "waiting", "pending", "requested")
# The two bot authors whose PRs are the train's queue (update-train.yaml `BOTS`).
BOTS = ("manamesh-renovate[bot]", "manamesh-pinbot[bot]")
# Labels that mean "the train will never take this on its own" (ADR-0056/0065): t2 is
# an absolute veto, t1-manual needs every game server stopped. Anything else the train
# either rides today or is waiting on a rebuild for.
HUMAN_LABELS = ("update/t2", "update/t1-manual")
# Display-grade mirror of update-train.yaml's AUTO_BUILD (ADR-0059/0061 §3): the only
# services whose build-input PRs the train merges end-to-end. Any other
# renovate/<svc>-build-inputs head is Daniel's two-phase class whatever its label says —
# the label half alone filed those under the hopper, and the wall showed a full queue
# beside an idle 30-min feeder (2026-08-07, the first attended session's tail). Coarse
# like everything here, and coarse in the right direction: a version-invariant base
# refresh (§2) may still ride one of these — the train surprising the hopper beats the
# hopper promising the train.
FUNC_PROBE_SVCS = ("claude", "claude-usage", "obsidianai", "tts", "whisper")


# How long a job-duration norm is good for, and the floor between refetches when a
# never-before-seen job name shows up. The norm is what turns "4m" into "4m of ~11m".
NORMS_TTL_S = 6 * 3600
NORMS_FLOOR_S = 300
# One page of finished jobs is plenty to median a handful of build names.
NORMS_PER_PAGE = 100


class SourceError(Exception):
    """One source failed; the snapshot still ships whatever the others returned."""


class NotModified(Exception):
    """The server says nothing changed — carry the previous snapshot's section forward."""


class Conditional:
    """Per-URL ETag memory, so a poll that finds nothing new costs nothing.

    Verified against the live APIs 2026-08-02: GitHub returns 304 with
    `x-ratelimit-remaining` UNCHANGED, and GitLab honours If-None-Match on both
    `/pipelines` and `/jobs?scope[]=running`.

    `enabled` is False whenever there is no previous snapshot to fall back on (first
    run, deleted or corrupt latest.json, a hand-run to stdout). A 304 would otherwise
    mean "reuse" with nothing to reuse — one unconditional pass is the honest answer.
    """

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
    """ISO-8601 (GitHub's `…Z`, GitLab's `…±HH:MM` with millis) -> epoch s, None on junk."""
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
        # Any other error drops the ETag: holding one for a resource we could not read
        # would keep answering "unchanged" about a state we never actually saw.
        if cond:
            cond.forget(url)
        detail = exc.read()[:160].decode(errors="replace")
        raise SourceError(f"HTTP {exc.code}: {detail}") from None
    except (urllib.error.URLError, ValueError, OSError) as exc:
        if cond:
            cond.forget(url)
        raise SourceError(str(exc)[:160]) from None


def b64_env(name: str) -> str:
    """Decode a base64 sops value, failing loudly about WHY it is encoded.

    ⭐ The GitHub PAT is SHARED WITH KESTRA, and Kestra mandates base64-encoded secret
    values — so the sops key holds base64, not the raw credential. The `_B64` suffix
    keeps that contract visible at both ends (agenda-stats learned this the hard way:
    v1 used the value verbatim and every call 401'd on the wall).
    """
    raw = os.environ[name]
    try:
        return base64.b64decode(raw, validate=True).decode().strip()
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise SourceError(f"{name} is not valid base64 ({exc}); this sops key is shared "
                          "with Kestra and is stored base64-encoded") from None


# ---------------------------------------------------------------- github


def parse_runs(payload: dict, now: int) -> dict:
    """actions/runs -> {running: [...], failing: [...], ok: n}.

    `running` is anything not yet `completed` — queued counts, because a run waiting
    for the single serial nixci runner is exactly the "CI is the bottleneck right now"
    signal the card exists to show.

    `failing` keeps only the LATEST run per (workflow, branch): a red flake-check that
    was re-run green must vanish, and the runs list is newest-first, so first-seen wins.
    Successes are counted, never listed — a green estate shows nothing (README §design).

    `gate_typical_s` is the median wall time of recent green flake-check runs on main —
    what turns the gate wagon's "3m" into "3m of ~9m". Measured from the same page
    (started -> updated), BEFORE the latest-per-branch dedup, and None under three
    samples rather than a guess from one lucky run.
    """
    running, failing, ok = [], [], 0
    gate_durs: list[int] = []
    seen: set[tuple] = set()
    for r in payload.get("workflow_runs", []):
        name = r.get("name") or r.get("display_title") or "?"
        branch = r.get("head_branch") or "?"
        row = {"name": name, "number": r.get("run_number"), "branch": branch,
               "event": r.get("event"), "url": r.get("html_url")}
        status = r.get("status")
        if status in LIVE_STATUS:
            running.append({**row, "since": _epoch(r.get("run_started_at")
                                                   or r.get("created_at")),
                            "queued": status != "in_progress"})
            continue
        if (name, branch) == ("flake-check", "main") and r.get("conclusion") == "success":
            s0 = _epoch(r.get("run_started_at"))
            s1 = _epoch(r.get("updated_at"))
            if s0 is not None and s1 is not None and s1 > s0:
                gate_durs.append(s1 - s0)
        key = (name, branch)
        if key in seen:
            continue
        seen.add(key)
        conclusion = r.get("conclusion")
        if conclusion in ("success", "skipped", "neutral"):
            ok += 1
        elif conclusion in ("cancelled", None):
            pass          # a cancelled run is a human changing their mind, not a failure
        else:
            at = _epoch(r.get("updated_at") or r.get("created_at"))
            if at is not None and now - at <= FAIL_WINDOW_H * 3600:
                failing.append({**row, "at": at, "conclusion": conclusion})
    return {"running": running, "failing": failing, "ok": ok,
            "gate_typical_s": median(gate_durs[:10]) if len(gate_durs) >= 3 else None}


def parse_pulls(payload: list) -> dict:
    """open PRs -> the train's queue depth, split by who has to act.

    Deliberately COARSE: real eligibility needs each PR's live state (behind-main,
    checks green, deploy-spec-only diff, …) and that is update-train.yaml's job, not
    a wall card's. Labels — plus the one branch-suffix fact that is just as cheap —
    answer the card's two questions: "is anything waiting on ME?" (`waiting`: the
    classes the train never merges alone, build-input two-phase included) and "how
    many will the train take on its own?" (`queue`: the hopper at the strip's entry).
    """
    bot = [p for p in payload if (p.get("user") or {}).get("login") in BOTS]

    def human_build_input(p) -> bool:
        # renovate groups build inputs as renovate/<svc>-build-inputs (the same
        # prose-grade heuristic updates-briefing and train-start use). Outside the
        # FUNC_PROBE allowlist that is the rebuild -> pin two-phase class: yours.
        ref = (p.get("head") or {}).get("ref") or ""
        return (ref.startswith("renovate/") and ref.endswith("-build-inputs")
                and ref[len("renovate/"):-len("-build-inputs")] not in FUNC_PROBE_SVCS)

    waiting = [p for p in bot
               if {l.get("name") for l in p.get("labels", [])} & set(HUMAN_LABELS)
               or human_build_input(p)]

    def lane(p) -> str | None:
        # The label half of eligible() (BOTS above mirrors the same file): lanes are
        # pin/* heads, t0, and t1 unless t1-manual re-routes it to Daniel. t2 vetoes
        # ABSOLUTELY, even a pin — labels are additive (the #709 accident), so t1+t2
        # means t2. The t1-manual lane itself opens on live games state, not a label,
        # so from here those PRs stay `waiting`, never `queue` — and a non-FUNC_PROBE
        # build-input group is `waiting` by branch shape however it is labelled.
        names = {l.get("name") for l in p.get("labels", [])}
        if "update/t2" in names:
            return None
        if human_build_input(p):
            return None
        if ((p.get("head") or {}).get("ref") or "").startswith("pin/"):
            return "pin"
        if "update/t0" in names:
            return "t0"
        if "update/t1" in names and "update/t1-manual" not in names:
            return "t1"
        return None

    # eligible()'s own rank — pins complete an in-flight two-phase update, then the
    # security stream, then safe t1; oldest first within a class (ADR-0056) — so the
    # first row of `queue_prs` is the PR the next tick will actually take.
    rank = {"pin": 0, "t0": 1, "t1": 2}
    queued = sorted(((p, ln) for p in bot if (ln := lane(p))),
                    key=lambda pl: (rank[pl[1]], pl[0].get("created_at") or ""))
    return {"open": len(payload), "bot": len(bot), "waiting": len(waiting),
            "queue": len(queued),
            "queue_prs": [{"n": p["number"], "title": (p.get("title") or "")[:80],
                           "lane": ln} for p, ln in queued[:3]],
            "waiting_titles": [f"#{p['number']} {p.get('title', '')}"[:80]
                               for p in waiting[:3]]}


def collect_github(repo: str, token: str, now: int, degraded: list[str],
                   cond: Conditional | None = None, prev: dict | None = None) -> dict:
    head = {"Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}
    prev = prev or {}
    out: dict = {"repo": repo}
    try:
        out.update(parse_runs(_get_json(
            f"{GITHUB_API}/repos/{repo}/actions/runs?per_page={RUNS_PER_PAGE}",
            head, cond), now))
    except NotModified:
        out["running"] = prev.get("running", [])
        out["ok"] = prev.get("ok")
        out["gate_typical_s"] = prev.get("gate_typical_s")
        # ⭐ The window is re-applied to carried rows rather than copied. `failing` is
        # "red in the last 12 h", and a repo quiet for thirteen hours would otherwise
        # keep a fixed branch on the wall forever — the ETag never changes, so nothing
        # would ever age the row out.
        out["failing"] = [f for f in prev.get("failing", [])
                          if now - (f.get("at") or 0) <= FAIL_WINDOW_H * 3600]
    except SourceError as exc:
        degraded.append(f"github runs: {exc}")

    # The delivery gap: main (merged) -> deploy (build-verified, FF'd by CI). Compare
    # only when they actually differ — most of the day they do not, and that keeps the
    # steady-state cost at two cheap ref reads a minute (both usually 304s).
    try:
        refs, moved = {}, False
        for branch in ("main", "deploy"):
            try:
                refs[branch] = _get_json(
                    f"{GITHUB_API}/repos/{repo}/git/ref/heads/{branch}",
                    head, cond)["object"]["sha"]
                moved = True
            except NotModified:
                refs[branch] = prev.get(f"{branch}_sha")
        if any(sha is None for sha in refs.values()):
            # 304 with nothing remembered: the ETag file outlived the snapshot.
            raise SourceError("ref cache out of step with the snapshot")
        out["main_sha"], out["deploy_sha"] = refs["main"], refs["deploy"]
        if refs["main"] == refs["deploy"]:
            out["unverified"] = 0
        elif not moved and prev.get("unverified") is not None:
            out["unverified"] = prev["unverified"]      # neither ref moved: same gap
        else:
            cmp = _get_json(f"{GITHUB_API}/repos/{repo}/compare/"
                            f"{refs['deploy']}...{refs['main']}", head)
            out["unverified"] = cmp.get("ahead_by", 0)
    except (SourceError, KeyError, TypeError) as exc:
        if cond:    # a half-read comparison must re-read both refs next time
            for branch in ("main", "deploy"):
                cond.forget(f"{GITHUB_API}/repos/{repo}/git/ref/heads/{branch}")
        degraded.append(f"github refs: {exc}")

    try:
        out["prs"] = parse_pulls(_get_json(
            f"{GITHUB_API}/repos/{repo}/pulls?state=open&per_page=100", head, cond))
    except NotModified:
        if prev.get("prs") is not None:
            out["prs"] = prev["prs"]
    except SourceError as exc:
        degraded.append(f"github pulls: {exc}")
    return out


# ---------------------------------------------------------------- gitlab


def parse_pipelines(payload: list) -> dict:
    """pipelines -> {running: [...], last: {...}}.

    `running` covers everything not finished — GitLab's own scope names for that are
    running/pending/created/waiting_for_resource/preparing. `last` is the newest
    FINISHED pipeline, which is what "did the last image build pass" means; a pipeline
    still running must not overwrite that answer with a blank one.
    """
    live = ("running", "pending", "created", "waiting_for_resource", "preparing",
            "scheduled")
    running, last = [], None
    for p in payload:
        row = {"iid": p.get("iid"), "ref": p.get("ref"), "status": p.get("status"),
               "url": p.get("web_url")}
        if p.get("status") in live:
            running.append({**row, "since": _epoch(p.get("created_at"))})
        elif last is None and p.get("status") != "skipped":
            last = {**row, "at": _epoch(p.get("updated_at") or p.get("created_at"))}
    return {"running": running, "last": last}


def parse_jobs(payload: list) -> list[dict]:
    """running jobs -> the NAMES the wall shows ("build-whisper"), newest first.

    A pipeline id says nothing from three metres; the job name says which service is
    rebuilding, which is the whole point of putting GitLab on this card.
    """
    return [{"name": j.get("name"), "stage": j.get("stage"), "ref": j.get("ref"),
             "since": _epoch(j.get("started_at") or j.get("created_at"))}
            for j in payload]


def median(values: list[float]) -> int:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return int(ordered[mid])
    return int((ordered[mid - 1] + ordered[mid]) / 2)


def parse_norms(payload: list) -> dict:
    """Finished jobs -> {name: {median_s, samples}}.

    The median, not the mean: one job that once took 40 minutes because the runner was
    contended should not tell the wall that is normal.
    """
    by_name: dict[str, list[float]] = {}
    for j in payload:
        name, dur = j.get("name"), j.get("duration")
        if name and isinstance(dur, (int, float)) and dur > 0:
            by_name.setdefault(name, []).append(float(dur))
    return {name: {"median_s": median(durs[:10]), "samples": len(durs[:10])}
            for name, durs in by_name.items()}


def load_norms(path: str | None) -> dict:
    try:
        with open(path) as fh:                               # type: ignore[arg-type]
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_norms(path: str | None, norms: dict) -> None:
    if not path:
        return
    try:
        tmp = f"{path}.tmp"
        with open(tmp, "w") as fh:
            json.dump(norms, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def norms_due(entry: dict, running_names: set[str], now: int) -> bool:
    """Refetch the duration norms only when they would actually change an answer.

    Never while the estate is idle — an ETA is meaningless with nothing running — and
    then at most every NORMS_FLOOR_S, so a job name that has never once succeeded
    cannot turn "unknown" into a call every single minute.
    """
    if not running_names:
        return False
    age = now - int(entry.get("fetched_at") or 0)
    if age < NORMS_FLOOR_S:
        return False
    return age > NORMS_TTL_S or bool(running_names - set(entry.get("by_name", {})))


def collect_gitlab(base: str, projects: list[dict], degraded: list[str],
                   cond: Conditional | None = None, prev: list | None = None,
                   norms: dict | None = None, now: int = 0) -> list[dict]:
    """One entry per configured project; a project's failure never hides its siblings.

    Each project names the env var holding ITS token: the two in-house projects are
    owned by different access tokens (the monorepo's `hub-cistats`, edgewalk's existing
    read_api token), and a project-scoped token is exactly what keeps a dashboard read
    from being an instance-wide credential.

    `b64: true` marks a token that is SHARED WITH KESTRA and therefore stored base64
    (edgewalk's is; the monorepo's own is not). Declaring it per project keeps that
    encoding an explicit property of the source rather than a house-wide assumption
    that quietly breaks whichever half disagrees.

    `url` (optional) points a project at a DIFFERENT GitLab instance than `base` —
    the architecture forge (ADR-0070) is the second one this estate runs.
    """
    out = []
    norms = norms if norms is not None else {}
    by_label = {p.get("project"): p for p in (prev or []) if isinstance(p, dict)}
    for proj in projects:
        label = proj.get("label") or str(proj.get("id"))
        was = by_label.get(label, {})
        entry: dict = {"project": label, "id": proj.get("id"), "running": [], "last": None}
        env_name = proj.get("token_env", "")
        token = os.environ.get(env_name, "").strip()
        if not token:
            # Wired but unarmed — the omada "ships dark until creds land" precedent.
            entry["degraded"] = "no token"
            out.append(entry)
            continue
        if proj.get("b64"):
            try:
                token = b64_env(env_name)
            except SourceError as exc:
                entry["degraded"] = str(exc)
                degraded.append(f"gitlab {label}: {exc}")
                out.append(entry)
                continue
        head = {"PRIVATE-TOKEN": token}
        # ADR-0070: the architecture forge is a SECOND GitLab instance, so a project
        # may carry its own base `url`, falling back to GITLAB_URL. Everything
        # downstream — ETag memory, failure isolation, norms — is already per-URL and
        # per-project, so a second instance costs exactly this one line.
        pbase = (proj.get("url") or base).rstrip("/")
        pid = urllib.parse.quote(str(proj["id"]), safe="")
        jobs_url = f"{pbase}/api/v4/projects/{pid}/jobs?scope[]=running&per_page=10"
        try:
            try:
                entry.update(parse_pipelines(_get_json(
                    f"{pbase}/api/v4/projects/{pid}/pipelines?per_page=10", head, cond)))
            except NotModified:
                entry["running"] = was.get("running", [])
                entry["last"] = was.get("last")

            # ⭐ No live pipeline means no running jobs, by definition — so this call is
            # simply not made. It was being asked 1,440 times a day to be told "none",
            # and it is the more expensive of the two against our own Rails workers.
            if entry["running"]:
                try:
                    entry["jobs"] = parse_jobs(_get_json(jobs_url, head, cond))
                except NotModified:
                    entry["jobs"] = was.get("jobs", [])
            else:
                entry["jobs"] = []
                # Drop the ETag with it: the next live pipeline must read jobs for
                # real, not be told "unchanged" against a list from an hour ago.
                if cond:
                    cond.forget(jobs_url)

            # The ETA context ("4m of ~11m"). Fetched only while something runs, so an
            # idle estate pays nothing for it; see norms_due.
            running_names = {j.get("name") for j in entry["jobs"] if j.get("name")}
            entry_norms = norms.get(label, {})
            if norms_due(entry_norms, running_names, now):
                try:
                    entry_norms = {
                        "fetched_at": now,
                        "by_name": parse_norms(_get_json(
                            f"{pbase}/api/v4/projects/{pid}/jobs"
                            f"?scope[]=success&per_page={NORMS_PER_PAGE}", head)),
                    }
                    norms[label] = entry_norms
                except SourceError as exc:
                    degraded.append(f"gitlab {label} norms: {exc}")
            for job in entry["jobs"]:
                norm = entry_norms.get("by_name", {}).get(job.get("name"))
                if norm:
                    job["typical_s"] = norm["median_s"]
        except SourceError as exc:
            entry["degraded"] = str(exc)
            degraded.append(f"gitlab {label}: {exc}")
        out.append(entry)
    return out


# ---------------------------------------------------------------- snapshot


def load_env_file(path: str) -> None:
    """KEY=VALUE lines -> os.environ (parsed, never `source`d — the omada-stats rule)."""
    with open(path) as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ[key] = value


def emit(payload: dict, output: str | None) -> None:
    """stdout, or an atomic replace so a reader never sees a half-written file."""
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
    """Our own previous output — what a 304 means "reuse"."""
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
                  "github": {}, "gitlab": []}

    prev = read_snapshot(output)
    # No previous snapshot ⇒ no conditional reads: a 304 would mean "reuse" with
    # nothing to reuse. One full pass, then back to 304s.
    cond = Conditional(f"{state_dir}/etags.json" if state_dir else None,
                       enabled=prev is not None)
    norms_path = f"{state_dir}/job-norms.json" if state_dir else None
    norms = load_norms(norms_path)

    try:
        snap["github"] = collect_github(os.environ["GITHUB_REPO"],
                                        b64_env("GITHUB_TOKEN_B64"), now, degraded,
                                        cond, (prev or {}).get("github"))
    except (SourceError, KeyError) as exc:
        degraded.append(f"github: {exc}")

    try:
        projects = json.loads(os.environ.get("GITLAB_PROJECTS") or "[]")
    except ValueError as exc:
        projects = []
        degraded.append(f"GITLAB_PROJECTS is not valid JSON ({exc})")
    if projects:
        snap["gitlab"] = collect_gitlab(
            os.environ.get("GITLAB_URL", "").rstrip("/"), projects, degraded,
            cond, (prev or {}).get("gitlab"), norms, now)

    cond.save()
    save_norms(norms_path, norms)
    # The claim this file makes about itself, in the file: `not_modified` should be
    # most of `requests` on a quiet estate, and `fetched` should be near zero.
    snap["timing"] = {"requests": cond.fetched + cond.not_modified,
                      "fetched": cond.fetched, "not_modified": cond.not_modified}
    return snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", metavar="PATH",
                    help="KEY=VALUE config (GITHUB_REPO/GITHUB_TOKEN_B64/GITLAB_*)")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    ap.add_argument("--state-dir", metavar="DIR",
                    help="where the ETag memory and the job-duration norms live "
                         "(the unit's StateDirectory). Without it every read is "
                         "unconditional — correct, just not free.")
    args = ap.parse_args(argv)
    if args.env_file:
        load_env_file(args.env_file)
    emit(snapshot(args.output, args.state_dir), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
