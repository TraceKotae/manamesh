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

urllib, not curl (the agenda-stats precedent): api.github.com is public, GitLab is
resolvable from msa2 (it is the one host with mesh DNS), and in-process headers keep
both tokens out of argv entirely — /proc/<pid>/cmdline is world-readable.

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


class SourceError(Exception):
    """One source failed; the snapshot still ships whatever the others returned."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _epoch(value) -> int | None:
    """ISO-8601 (GitHub's `…Z`, GitLab's `…±HH:MM` with millis) -> epoch s, None on junk."""
    try:
        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    except (ValueError, TypeError):
        return None


def _get_json(url: str, headers: dict):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:160].decode(errors="replace")
        raise SourceError(f"HTTP {exc.code}: {detail}") from None
    except (urllib.error.URLError, ValueError, OSError) as exc:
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
    """
    running, failing, ok = [], [], 0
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
    return {"running": running, "failing": failing, "ok": ok}


def parse_pulls(payload: list) -> dict:
    """open PRs -> the train's queue depth, split by who has to act.

    Deliberately COARSE: real eligibility needs each PR's file list (deploy-spec-only,
    single-service build inputs, …) and that is update-train.yaml's job, not a wall
    card's. Labels answer the only question the card asks — "is anything waiting on
    ME?" — and the answer is exactly the two classes the train never merges alone.
    """
    bot = [p for p in payload if (p.get("user") or {}).get("login") in BOTS]
    waiting = [p for p in bot
               if {l.get("name") for l in p.get("labels", [])} & set(HUMAN_LABELS)]
    return {"open": len(payload), "bot": len(bot), "waiting": len(waiting),
            "waiting_titles": [f"#{p['number']} {p.get('title', '')}"[:80]
                               for p in waiting[:3]]}


def collect_github(repo: str, token: str, now: int, degraded: list[str]) -> dict:
    head = {"Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}
    out: dict = {"repo": repo}
    try:
        out.update(parse_runs(_get_json(
            f"{GITHUB_API}/repos/{repo}/actions/runs?per_page={RUNS_PER_PAGE}", head), now))
    except SourceError as exc:
        degraded.append(f"github runs: {exc}")

    # The delivery gap: main (merged) -> deploy (build-verified, FF'd by CI). Compare
    # only when they actually differ — most of the day they do not, and that keeps the
    # steady-state cost at two cheap ref reads a minute.
    try:
        refs = {}
        for branch in ("main", "deploy"):
            refs[branch] = _get_json(
                f"{GITHUB_API}/repos/{repo}/git/ref/heads/{branch}", head)["object"]["sha"]
        out["main_sha"], out["deploy_sha"] = refs["main"], refs["deploy"]
        if refs["main"] == refs["deploy"]:
            out["unverified"] = 0
        else:
            cmp = _get_json(f"{GITHUB_API}/repos/{repo}/compare/"
                            f"{refs['deploy']}...{refs['main']}", head)
            out["unverified"] = cmp.get("ahead_by", 0)
    except (SourceError, KeyError, TypeError) as exc:
        degraded.append(f"github refs: {exc}")

    try:
        out["prs"] = parse_pulls(
            _get_json(f"{GITHUB_API}/repos/{repo}/pulls?state=open&per_page=100", head))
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


def collect_gitlab(base: str, projects: list[dict], degraded: list[str]) -> list[dict]:
    """One entry per configured project; a project's failure never hides its siblings.

    Each project names the env var holding ITS token: the two in-house projects are
    owned by different access tokens (the monorepo's `hub-cistats`, edgewalk's existing
    read_api token), and a project-scoped token is exactly what keeps a dashboard read
    from being an instance-wide credential.

    `b64: true` marks a token that is SHARED WITH KESTRA and therefore stored base64
    (edgewalk's is; the monorepo's own is not). Declaring it per project keeps that
    encoding an explicit property of the source rather than a house-wide assumption
    that quietly breaks whichever half disagrees.
    """
    out = []
    for proj in projects:
        label = proj.get("label") or str(proj.get("id"))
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
        pid = urllib.parse.quote(str(proj["id"]), safe="")
        try:
            entry.update(parse_pipelines(
                _get_json(f"{base}/api/v4/projects/{pid}/pipelines?per_page=10", head)))
            entry["jobs"] = parse_jobs(_get_json(
                f"{base}/api/v4/projects/{pid}/jobs?scope[]=running&per_page=10", head))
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


def snapshot() -> dict:
    degraded: list[str] = []
    now = int(datetime.now(timezone.utc).timestamp())
    snap: dict = {"schema": SCHEMA, "collected_at": _now(), "degraded": degraded,
                  "github": {}, "gitlab": []}

    try:
        snap["github"] = collect_github(os.environ["GITHUB_REPO"],
                                        b64_env("GITHUB_TOKEN_B64"), now, degraded)
    except (SourceError, KeyError) as exc:
        degraded.append(f"github: {exc}")

    try:
        projects = json.loads(os.environ.get("GITLAB_PROJECTS") or "[]")
    except ValueError as exc:
        projects = []
        degraded.append(f"GITLAB_PROJECTS is not valid JSON ({exc})")
    if projects:
        snap["gitlab"] = collect_gitlab(
            os.environ.get("GITLAB_URL", "").rstrip("/"), projects, degraded)
    return snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", metavar="PATH",
                    help="KEY=VALUE config (GITHUB_REPO/GITHUB_TOKEN_B64/GITLAB_*)")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    args = ap.parse_args(argv)
    if args.env_file:
        load_env_file(args.env_file)
    emit(snapshot(), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
