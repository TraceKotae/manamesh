#!/usr/bin/env python3
"""ci-stats — the estate's GitLab instances, for the hub's workload + delivery cards.

The wall already shows what systemd and Kestra are doing. The two things that were
still invisible are the ones that actually gate a change reaching the estate: the
forge pipelines that must go green before the gate fast-forwards `deploy` (ADR-0070),
and the in-house GitLab pipelines that rebuild the custom images (ADR-0017) — the half
of a two-phase update whose silent failure the train's pin watchdog can only page about
30 minutes later. This is the file contract behind both.

⭐ Both are GitLab now (2026-08-09, [[forge-train-and-bots]] step 4). This file spoke
two APIs until the exit: `api.github.com` for the Actions half, GitLab for the image
builds. The Actions half is gone — github.com hosts nothing the estate deploys — and
everything it carried moved onto the forge's own project row, reached with the read_api
token that row already had.

Also here, because it belongs to the same question: **the delivery gap**. `main` is
what is merged, `deploy` is what the gate has build-verified, and the hosts pull
`deploy` — so "how far is my merge from the wall" is `main`..`deploy` plus whatever
hoststats reports as applied. Two refs, one compare, no new machinery. It is a property
of a REPO, not of GitHub, which is why it survived the exit unchanged in meaning: only
the instance it is read from moved.

The omada/kestra-stats file-contract mold: a 60 s timer writes
/var/lib/ci-stats/latest.json and hoststats RELAYS it into its own snapshot (`ci`),
so the hub pod keeps its four-route allowlist and the jobs card keeps ONE source.
Relayed rather than given its own route (the agenda-stats choice) because these rows
belong beside the running jobs at the same 10 s cadence, not on a slower page.

Credentials — one per project, none shared across instances:
  * **GitLab** (msa2's own) gets a `hub-cistats` project access token (read_api,
    Reporter, expires 2027-08-01, secrets/hosts/msa2-cistats.yaml). Not shared with
    Kestra ⇒ stored RAW. It is read-only over a mirror of already-deployed code, so the
    blast radius of the wall holding a view of it is nil — and the pod never sees the
    token at all, only the JSON.
  * **The forge** (ADR-0070) is a SECOND GitLab instance: its project row carries a
    per-project `url` and its own `hub-cistats` twin token (same scope/expiry calendar,
    same sops file, key `cistats_forge_token`). It is the row that replaced the GitHub
    Actions half, and the one that carries the delivery gap.
  * **edgewalk** keeps its existing read_api token, which IS Kestra's ⇒ the sops value
    holds BASE64 and must be decoded (`b64 = true`, see b64_env). A collector that used
    it verbatim would 401 forever.

urllib, not curl (the agenda-stats precedent): both instances are resolvable from msa2
(it is the one host with mesh DNS), and in-process headers keep every token out of argv
entirely — /proc/<pid>/cmdline is world-readable.

⭐⭐ EVERY READ IS CONDITIONAL. The card wants a 60 s beat — "is something in flight"
is the question it exists to answer — and a 60 s beat used to mean ~5,700 GitHub calls
a day out of the 5,000/hour budget the UPDATE TRAIN shared. Measured against the real
APIs on 2026-08-02: an `If-None-Match` request that returns **304 does not decrement
`x-ratelimit-remaining`** (4754 -> 4754 across three endpoints), and GitLab honours the
same header on all of its. The rate-limit argument died with the GitHub half — these are
now our own Rails workers on our own hardware — but the beat and the 304s stay, because
the cost was never only the budget: it is msa2's CPU, and a 304 means "reuse the section
you already parsed". A pipeline changing state changes the payload, hence the ETag,
hence you get the 200 — immediacy is not traded away for this.

⭐ And job-level reads happen ONLY while a pipeline is live: stage detail (v3) is one
conditional read per live pipeline, and an idle project makes none at all. The v2
running-jobs call this replaces was being made 1,440 times a day to be told "none",
against this estate's own Rails workers.


Failure shape is PER PROJECT: a dead project still ships its siblings, each with a
`degraded` note naming which one died, and a dead instance cannot take the other's rows
with it. The file is always FRESH — the wall must never show ghost runs — so only the
collector itself dying leaves a stale snapshot, which hoststats reports.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# v2 (2026-08-09): the `github` section is gone. Its delivery gap, gate median and red
# rows live on the forge's project row.
# v3 (2026-08-11, [[forge-wall-stats]]): the wall's CI display was rebuilt around
# pipelines-with-stages, so a running pipeline row now carries `stages` (one summary per
# stage: status, done/total, the speaking job with its duration norm) instead of the old
# flat per-project `jobs` list; pipeline rows gain `sha` (walk identity) and `source`
# (a `trigger` pipeline is a Renovate session, not a merge). The delivery row finally
# EMITS its `delivery: true` flag — the wall was told to find the row by flag while the
# flag existed only in this collector's config — and carries `mrs`: the open MR count
# plus the train's hopper (lane by BRANCH SHAPE, the step-6 shape: the forge's bot
# author is an opaque project_1_bot_… string, branch prefixes are declared in
# renovate.json/pin-bot and stable).
#
# v4 (2026-08-12, [[hub-ci-done-strips]]): every project row carries `recent` —
# finished pipelines from the last RECENT_WINDOW_S out of the pipelines page already
# fetched (zero extra calls), so the wall can hold a done/failed lap instead of
# despawning a strip the moment it completes. Suppression is the producer's job
# (parse_pipelines docstring): canceled/skipped never ship, a red row buried by a
# newer pipeline on its ref never ships, and the delivery gate ref never ships at
# all — the gate/red-gate strips own it.
SCHEMA = "ci-stats/v4"

TIMEOUT = 20

# A failure older than this is history, not news — the card would otherwise carry a red
# row for a ref that was fixed and force-pushed hours ago.
FAIL_WINDOW_H = 12
# GitLab's own scope names for a pipeline that has not finished.
LIVE_PIPELINE = ("running", "pending", "created", "waiting_for_resource", "preparing",
                 "scheduled")
# One page of recent pipelines is the whole per-project read. 10 covered "what is in
# flight"; 30 is what the delivery row needs on top — the gate median and the red rows
# both look BACK, and on a busy evening ten rows can be ten MR pipelines with not one
# `main` among them. Only `delivery` projects pay for the bigger page.
PIPELINES_PER_PAGE = 10
DELIVERY_PIPELINES_PER_PAGE = 30
# A finished pipeline is news for this long (v4 `recent`); the wall's lap is shorter
# (~3 min) and page-side — this window only bounds what rides the wire, and the cap
# bounds a pathological page (a mass-cancel spree) the same way QUEUE_MRS_CAP does.
RECENT_WINDOW_S = 600
RECENT_CAP = 6
# Under this many green samples the median is a guess from one lucky run, so the wall
# gets None and shows elapsed alone rather than an invented denominator.
GATE_MIN_SAMPLES = 3


# How long a job-duration norm is good for, and the floor between refetches when a
# never-before-seen job name shows up. The norm is what turns "4m" into "4m of ~11m".
NORMS_TTL_S = 6 * 3600
NORMS_FLOOR_S = 300
# One page of finished jobs is plenty to median a handful of build names.
NORMS_PER_PAGE = 100

# Stage detail (v3): one conditional read per LIVE pipeline, none while idle. A
# pipeline flood (auto-cancel racing a push burst) must not turn one tick into a dozen
# job reads — the newest few live pipelines get cells, the rest stay a count. Raised
# 3 -> 6 when the wall started drawing EVERY live pipeline as a strip (2026-08-11):
# a train session runs a Renovate session plus a handful of MR pipelines at once.
STAGE_JOBS_PER_PAGE = 100
MAX_STAGE_PIPELINES = 6

# The delivery row's MR read (v3): one page covers this forge's realistic open set —
# renovate.json's own prConcurrentLimit is far below it — and the hopper cap is the
# wall's, not the API's.
MRS_PER_PAGE = 50
QUEUE_MRS_CAP = 3
RESIDUE_MRS_CAP = 4   # the human lane, oldest first; `residue` counts what the cap hides


class SourceError(Exception):
    """One source failed; the snapshot still ships whatever the others returned."""


class NotModified(Exception):
    """The server says nothing changed — carry the previous snapshot's section forward."""


class Conditional:
    """Per-URL ETag memory, so a poll that finds nothing new costs nothing.

    Verified against the live APIs 2026-08-02: GitHub returned 304 with
    `x-ratelimit-remaining` UNCHANGED, and GitLab honours If-None-Match on both
    `/pipelines` and `/jobs?scope[]=running`. Re-measured on the forge 2026-08-09 for
    the endpoints that replaced the GitHub half: `/repository/branches/:b` carries a
    weak ETag and answers **304 Not Modified** to If-None-Match, so the delivery gap's
    two ref reads a minute cost nothing while the estate is quiet. (The compare call
    deliberately does NOT use this: it only fires when the two tips already differ, and
    an ETag keyed on a from/to pair that just changed can never be a hit.)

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

    ⭐ A token SHARED WITH KESTRA is stored base64: Kestra mandates base64-encoded
    secret values, so the sops key holds base64, not the raw credential. edgewalk's
    read_api token is the one left in that class (`b64 = true` on its project row) now
    that the train's GitHub PAT is no longer read here. The flag keeps the contract
    visible at both ends — agenda-stats learned this the hard way: v1 used the value
    verbatim and every call 401'd on the wall.
    """
    raw = os.environ[name]
    try:
        return base64.b64decode(raw, validate=True).decode().strip()
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise SourceError(f"{name} is not valid base64 ({exc}); this sops key is shared "
                          "with Kestra and is stored base64-encoded") from None


# ---------------------------------------------------------------- gitlab


def parse_pipelines(payload: list, now: int | None = None,
                    exclude_ref: str | None = None) -> dict:
    """pipelines -> {running: [...], last: {...}, recent: [...]}.

    `running` covers everything not finished (LIVE_PIPELINE). `last` is the newest
    FINISHED pipeline, which is what "did the last image build pass" means; a pipeline
    still running must not overwrite that answer with a blank one.

    v3: every row carries `id` (the instance-global id — the per-pipeline jobs route
    needs it, and `iid` cannot reconstruct it), `sha` (the wall keys a walk on the
    commit, not the pipeline) and `source` (a `trigger`/`web` pipeline on `main` is a
    Renovate session, not a merge being verified — the wall must not read it as one).

    v4: `recent` — finished pipelines from the last RECENT_WINDOW_S, the wall's
    done/failed laps ([[hub-ci-done-strips]]). Emitted only when `now` is given (the
    collect site's clock); to a reader, an absent key is simply "no laps". Judgments,
    parse_gate's precedents re-applied:

    * `canceled`/`skipped` never ship — a human changing their mind is not news.
    * only the NEWEST finished row per ref ships — two greens on one ref are one fact
      (the page is newest-first, so "newer" == already walked).
    * a NON-green row is additionally buried by a newer pipeline of ANY status on its
      ref, live rows included — the Renovate-rebase respawn guard: GitLab spells an
      auto-canceled rebase `failed` (Daniel's sighting, 2026-08-12), and the respawned
      pipeline is the same intent, so the corpse must not draw a red lap beside it.
    * `exclude_ref` (the delivery gate ref) never ships — the gate/red-gate strips own
      that ref's whole story, and a `recent` twin would double-render.
    """
    running, last, recent = [], None, []
    seen_any, seen_done = set(), set()
    for p in payload:
        ref = p.get("ref")
        status = p.get("status")
        row = {"iid": p.get("iid"), "id": p.get("id"), "ref": ref,
               "sha": p.get("sha"), "source": p.get("source"),
               "status": status, "url": p.get("web_url")}
        if status in LIVE_PIPELINE:
            running.append({**row, "since": _epoch(p.get("created_at"))})
            seen_any.add(ref)
            continue
        if last is None and status != "skipped":
            last = {**row, "at": _epoch(p.get("updated_at") or p.get("created_at"))}
        at = _epoch(p.get("updated_at") or p.get("created_at"))
        if (now is not None and at is not None and now - at <= RECENT_WINDOW_S
                and len(recent) < RECENT_CAP
                and status not in ("canceled", "skipped")
                and ref != exclude_ref
                and ref not in seen_done
                and not (status != "success" and ref in seen_any)):
            recent.append({**row, "at": at})
        seen_any.add(ref)
        seen_done.add(ref)
    out = {"running": running, "last": last}
    if now is not None:
        out["recent"] = recent
    return out


def parse_gate(payload: list, ref: str, now: int) -> dict:
    """The SAME pipelines payload, read a second way: what went red, and how long green takes.

    Both answers are about the gate branch specifically (`ref`), and both come out of
    the page parse_pipelines already walked — no extra call. This is what replaced the
    Actions half: `failing` was `parse_runs`' red rows, `gate_typical_s` its median of
    recent green `flake-check` runs on main.

    ⭐ `failing` must not be inferred from `last`. `last` is the newest finished pipeline
    on ANY ref, so one green MR pipeline would hide a red `main` behind it — the exact
    quiet failure the GitHub half did NOT have, because it kept an explicit red list.

    `failing` holds at most the NEWEST finished pipeline on `ref`, and only if it is
    red: on GitLab the pipeline is the unit of a push, so "the latest one" IS the gate's
    current verdict — a re-run green must make the red row vanish, which it does because
    the list is newest-first and only the first finished row is judged. (parse_runs
    deduped by (workflow, branch) for the same reason; GitHub just had several workflows
    per push where the forge has one pipeline.) Green shows nothing at all — a green
    estate is a blank card (README §design).

    ⭐ `canceled` is GitLab's spelling, one L — `cancelled` is rejected by the API with
    HTTP 400 (measured 2026-08-09). Spelling it the GitHub way here would fall through
    to the red branch and paint the wall on every cancel.

    `gate_typical_s` is the median wall time of recent GREEN pipelines on `ref` — what
    turns the gate wagon's "1m" into "1m of ~1m". GitLab's pipelines LIST omits
    `duration` (only /pipelines/:id carries it), so it is measured created -> updated
    from this same page, the way parse_runs measured started -> updated. Every green
    pipeline is a sample, not just the newest. None under GATE_MIN_SAMPLES rather than a
    guess from one lucky run.

    ⭐ That is WALL time, deliberately: it includes the wait for a free runner, where
    /pipelines/:id `duration` counts only execution (67 s vs 55 s on the forge,
    2026-08-09). The wagon is answering "how long until this lands", which is what a
    human waits through — and fetching the honest-but-wrong number would cost one extra
    call per pipeline.

    ⭐ Only `push` pipelines are the gate (v3). Renovate sessions arrive by the `web`
    and `trigger` doors and land on ref `main` too (ci/forge-gate.yml) — a 20-minute
    green session would have skewed the median the wagon fills against, and a canceled
    one is a human changing their mind about DISCOVERY, not a gate verdict. A row
    without `source` (an old fixture, a carried v2 snapshot) still counts: the field is
    a filter for the known-other doors, never a requirement.
    """
    failing, durs, verdict_seen = [], [], False
    for p in payload:
        status = p.get("status")
        if p.get("ref") != ref or status in LIVE_PIPELINE:
            continue
        if p.get("source") in ("web", "trigger"):
            continue        # a Renovate session on main is not the gate
        started, ended = _epoch(p.get("created_at")), _epoch(p.get("updated_at"))
        if status == "success" and started is not None and ended is not None \
                and ended > started:
            durs.append(ended - started)
        if verdict_seen:
            continue        # older rows are history; the newest finished one is the verdict
        verdict_seen = True
        if status in ("success", "skipped", "manual", "canceled"):
            continue        # green, not-run, or a human changing their mind
        at = ended or started
        if at is not None and now - at <= FAIL_WINDOW_H * 3600:
            failing.append({"iid": p.get("iid"), "ref": p.get("ref"), "sha": p.get("sha"),
                            "url": p.get("web_url"), "at": at, "status": status})
    return {"failing": failing,
            "gate_typical_s": median(durs[:10]) if len(durs) >= GATE_MIN_SAMPLES else None}


def parse_stages(payload: list) -> list[dict]:
    """ONE pipeline's jobs -> ordered stage summaries, the wall's cells (v3).

    [{name, st: done|on|wait|bad, done, total, job: {name, since} | None}, …]

    Order is job-creation order — GitLab materialises every job stage by stage at
    pipeline creation, and job ids are the only place the pipeline's stage ORDER is
    visible at all (`stages:` itself never reaches the API). ⭐ The route pages them
    id-DESCENDING (newest first), so the payload is sorted here before grouping: the
    first version trusted payload order, every strip ran right-to-left on the wall,
    and Daniel caught it on the serialized gate's maiden run (2026-08-11).

    st is the wagon vocabulary on purpose — the wall draws both with one ink:
      * `bad` only on a REAL failure. An allow_failure job cannot redden a stage its
        own pipeline would keep green — image-ident is allow_failure BY DESIGN
        (ci/forge-gate.yml: a soft-failed note-poster must never read as a red gate).
      * `on` while any job runs, `wait` while queued work remains, `done` after.
      * `manual` jobs are doors, not work: excluded from the totals entirely, or a
        stage holding one would read n-1/n forever and never complete.

    `job` is the stage's speaking job — the running one (its elapsed becomes
    "2m of ~5m" once the norms land), or the failed one on a bad stage, so the wall
    names the culprit and not just the stage.
    """
    order: list[str] = []
    by_stage: dict[str, list[dict]] = {}
    for j in sorted(payload, key=lambda j: j.get("id") or 0):
        if j.get("status") == "manual":
            continue
        stage = j.get("stage") or "?"
        if stage not in by_stage:
            order.append(stage)
            by_stage[stage] = []
        by_stage[stage].append(j)
    out = []
    for name in order:
        jobs = by_stage[name]
        bad = [j for j in jobs if j.get("status") in ("failed", "canceled")
               and not j.get("allow_failure")]
        running = [j for j in jobs if j.get("status") in ("running", "preparing")]
        done = [j for j in jobs
                if j.get("status") in ("success", "failed", "canceled", "skipped")]
        st = ("bad" if bad else "on" if running
              else "wait" if len(done) < len(jobs) else "done")
        speak = running[0] if running else (bad[0] if bad else None)
        out.append({"name": name, "st": st, "done": len(done), "total": len(jobs),
                    "job": {"name": speak.get("name"),
                            "since": _epoch(speak.get("started_at")
                                            or speak.get("created_at"))}
                    if speak else None})
    return out


# KEEP IN LOCKSTEP with update-train.yaml's FUNC_PROBE/AUTO_BUILD: the services whose
# build-input MRs the train merges end-to-end (ADR-0059 trio + ADR-0061 §3). Everything
# else's `renovate/<svc>-build-inputs` branch is the human two-phase class.
FUNC_PROBE_SVCS = ("claude", "claude-usage", "obsidianai", "tts", "whisper")


def lane_for(mr: dict) -> str | None:
    """train_class (update-train.yaml), the hopper's lane — or None.

    Keyed on BRANCH SHAPE plus labels, never on the author: the forge's bot is an
    opaque `project_1_bot_…` string, while `pin/*` and the update/t* labels are
    declared in this repo (ci/pin-bot, renovate.json) and stable. The two stated
    edges carry over from the GitHub hopper verbatim: `update/t2` is an absolute
    veto even beside a t1 label, and t1-manual rides only on live games-state this
    collector cannot see — both count as NOT feedable. Since 2026-08-12 the branch
    shape splits t1 the same way the train's own train_class does: a build-input
    branch outside FUNC_PROBE_SVCS is the human two-phase class step 4 always hands
    back — counting it as cargo was the hopper's copy of the pump's over-fire
    (done/train-pump-class-gate.md).
    """
    labels = set(mr.get("labels") or [])
    if "update/t2" in labels:
        return None
    if str(mr.get("source_branch") or "").startswith("pin/"):
        return "pin"
    if "update/t0" in labels:
        return "t0"
    if "update/t1" in labels and "update/t1-manual" not in labels:
        m = re.fullmatch(r"renovate/(.+)-build-inputs",
                         str(mr.get("source_branch") or ""))
        if m and m.group(1) not in FUNC_PROBE_SVCS:
            return None
        return "t1"
    return None


def parse_mrs(payload: list) -> dict:
    """Opened MRs -> {open, queue, queue_mrs} — the MR count and the train's hopper (v3).

    `open` is EVERY opened MR, drafts and human branches included: "how many MRs are
    open" is a fact about the forge, not about the train. `queue` is the label half of
    eligible() — what the train could feed itself — deliberately ignoring the live
    gates (merge status, head pipeline, games): the hopper answers "what is the train
    fed", never "what merges this tick". A red-checked MR still counts, exactly as the
    GitHub hopper stated; a draft does not (the train's own list skips WIP).

    `queue_mrs` is the shelf's named cargo: eligible()'s own rank order — pins first,
    then t0, then plain t1, oldest first within a lane — capped at QUEUE_MRS_CAP.

    `residue`/`residue_mrs` ([[update-manual-residue]] item 1) are the complement:
    open BOT MRs the train will never touch — update/t2, build-input t1 outside the
    allowlist, t1-manual, unlabelled (renovate's own image) — each with its age in
    days, OLDEST first, because silent aging is this lane's one failure mode and the
    wall is where Daniel already looks. Human feature branches are neither cargo nor
    residue: the bot-branch prefixes are the boundary, exactly the train's own test.
    """
    now = datetime.now(timezone.utc).timestamp()
    rows, residue = [], []
    for mr in payload:
        if mr.get("draft"):
            continue
        lane = lane_for(mr)
        branch = str(mr.get("source_branch") or "")
        if lane:
            rows.append({"n": mr.get("iid"), "lane": lane, "title": mr.get("title"),
                         "rank": {"pin": 0, "t0": 1, "t1": 2}[lane],
                         "at": _epoch(mr.get("created_at")) or 0})
        elif branch.startswith(("renovate/", "pin/")):
            labels = set(mr.get("labels") or [])
            kind = ("t2" if "update/t2" in labels
                    else "manual" if "update/t1-manual" in labels
                    else "build" if "update/t1" in labels else "")
            opened = _epoch(mr.get("created_at"))
            residue.append({"n": mr.get("iid"), "title": mr.get("title"),
                            "kind": kind,
                            "days": int(max(0.0, now - opened) // 86400)
                                    if opened else None})
    rows.sort(key=lambda r: (r["rank"], r["at"]))
    residue.sort(key=lambda r: -(r["days"] or 0))
    return {"open": len(payload), "queue": len(rows),
            "queue_mrs": [{"n": r["n"], "lane": r["lane"], "title": r["title"]}
                          for r in rows[:QUEUE_MRS_CAP]],
            "residue": len(residue),
            "residue_mrs": residue[:RESIDUE_MRS_CAP]}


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


def collect_delivery(pbase: str, pid: str, head: dict, refs: tuple[str, str],
                     degraded: list[str], label: str,
                     cond: Conditional | None = None, was: dict | None = None) -> dict:
    """The delivery gap on ONE project: merged tip, build-verified tip, and the distance.

    `main` is what is merged, `deploy` is what the gate fast-forwarded after a green
    pipeline, and the hosts pull `deploy` — so `deploy`..`main` is "merged but not yet
    build-verified", which the wall renders as the gate wagon's cargo count.

    Ported from the GitHub half unchanged in meaning (2026-08-09): git refs and a
    compare are a property of a REPO, so only the endpoints moved —
    /repos/:r/git/ref/heads/:b -> /projects/:id/repository/branches/:b, and
    /repos/:r/compare/A...B -> /projects/:id/repository/compare?from=A&to=B. GitLab's
    compare is merge-base by default, the same three-dot semantics the old call used.

    Compare only when the two tips actually DIFFER — most of the day they do not, and
    that keeps the steady-state cost at two cheap ref reads a minute, both usually 304s.
    """
    out: dict = {}
    was = was or {}
    main_ref, deploy_ref = refs
    url = {b: f"{pbase}/api/v4/projects/{pid}/repository/branches/"
              f"{urllib.parse.quote(b, safe='')}" for b in refs}
    try:
        tips, moved = {}, False
        for branch in refs:
            try:
                tips[branch] = _get_json(url[branch], head, cond)["commit"]["id"]
                moved = True
            except NotModified:
                tips[branch] = was.get(f"{branch}_sha")
        if any(sha is None for sha in tips.values()):
            # 304 with nothing remembered: the ETag file outlived the snapshot.
            raise SourceError("ref cache out of step with the snapshot")
        out["main_sha"], out["deploy_sha"] = tips[main_ref], tips[deploy_ref]
        if tips[main_ref] == tips[deploy_ref]:
            out["unverified"] = 0
        elif not moved and was.get("unverified") is not None:
            out["unverified"] = was["unverified"]       # neither ref moved: same gap
        else:
            cmp = _get_json(f"{pbase}/api/v4/projects/{pid}/repository/compare"
                            f"?from={urllib.parse.quote(deploy_ref, safe='')}"
                            f"&to={urllib.parse.quote(main_ref, safe='')}", head)
            out["unverified"] = len(cmp.get("commits") or [])
    except (SourceError, KeyError, TypeError) as exc:
        if cond:    # a half-read comparison must re-read both refs next time
            for branch in refs:
                cond.forget(url[branch])
        degraded.append(f"gitlab {label} refs: {exc}")
    return out


def collect_gitlab(base: str, projects: list[dict], degraded: list[str],
                   cond: Conditional | None = None, prev: list | None = None,
                   norms: dict | None = None, now: int = 0) -> list[dict]:
    """One entry per configured project; a project's failure never hides its siblings.

    Each project names the env var holding ITS token: the in-house projects are owned by
    different access tokens (the monorepo's `hub-cistats`, edgewalk's existing read_api
    token, the forge's own twin), and a project-scoped token is exactly what keeps a
    dashboard read from being an instance-wide credential.

    `b64: true` marks a token that is SHARED WITH KESTRA and therefore stored base64
    (edgewalk's is; the others are not). Declaring it per project keeps that encoding an
    explicit property of the source rather than a house-wide assumption that quietly
    breaks whichever half disagrees.

    `url` (optional) points a project at a DIFFERENT GitLab instance than `base` —
    the architecture forge (ADR-0070) is the second one this estate runs.

    `delivery: true` marks the project that IS the estate's delivery path (the forge,
    ADR-0070 §7): it additionally carries the main/deploy gap, the red gate rows and the
    gate's median green duration. One project has it — the one whose green pipeline
    fast-forwards `deploy` — and declaring it per project rather than hard-coding the
    label keeps a second forge, or a moved one, a config change (2026-08-09, when this
    replaced the GitHub Actions half).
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
        delivery = bool(proj.get("delivery"))
        if delivery:
            # v3: the flag reaches the wire. The wall is told to find the delivery row
            # BY flag (docs/tasks/forge-wall-stats.md) — until now the flag lived only
            # in this config, and every consumer quietly keyed on the label instead.
            entry["delivery"] = True
        gate_ref = proj.get("gate_ref", "main")
        per_page = DELIVERY_PIPELINES_PER_PAGE if delivery else PIPELINES_PER_PAGE
        stages_base = f"{pbase}/api/v4/projects/{pid}/pipelines/"
        try:
            try:
                pipelines = _get_json(
                    f"{pbase}/api/v4/projects/{pid}/pipelines?per_page={per_page}",
                    head, cond)
                entry.update(parse_pipelines(
                    pipelines, now, gate_ref if delivery else None))
                if delivery:
                    entry.update(parse_gate(pipelines, gate_ref, now))
            except NotModified:
                entry["running"] = was.get("running", [])
                entry["last"] = was.get("last")
                # v4: like `failing` below, the window is re-applied to carried rows —
                # a quiet project's ETag never changes, so nothing else would age a
                # lap out and the wall would hold a "✓ passed" forever.
                entry["recent"] = [r for r in was.get("recent", [])
                                   if now - (r.get("at") or 0) <= RECENT_WINDOW_S]
                if delivery:
                    # ⭐ The window is re-applied to carried rows rather than copied.
                    # `failing` is "red in the last 12 h", and a project quiet for
                    # thirteen hours would otherwise keep a fixed ref on the wall
                    # forever — the ETag never changes, so nothing would age the row out.
                    entry["failing"] = [f for f in was.get("failing", [])
                                        if now - (f.get("at") or 0)
                                        <= FAIL_WINDOW_H * 3600]
                    entry["gate_typical_s"] = was.get("gate_typical_s")

            if delivery:
                entry.update(collect_delivery(pbase, pid, head,
                                              (gate_ref, proj.get("deploy_ref", "deploy")),
                                              degraded, label, cond, was))
                # The MR count and the train's hopper (v3) ride the delivery row: one
                # conditional page of opened MRs, parsed into open/queue/queue_mrs.
                # A failure leaves the key ABSENT (the delivery-keys style), with the
                # why in degraded — never a plausible 0 on the wall.
                mrs_url = (f"{pbase}/api/v4/projects/{pid}"
                           f"/merge_requests?state=opened&per_page={MRS_PER_PAGE}")
                try:
                    entry["mrs"] = parse_mrs(_get_json(mrs_url, head, cond))
                except NotModified:
                    if was.get("mrs") is not None:
                        entry["mrs"] = was["mrs"]
                    elif cond:
                        # A 304 with nothing remembered (the ETag file outlived the
                        # snapshot): drop the tag so the next tick reads for real.
                        cond.forget(mrs_url)
                except SourceError as exc:
                    degraded.append(f"gitlab {label} mrs: {exc}")

            # ⭐ Stage detail (v3) is read per LIVE pipeline and not at all while the
            # project is idle — the same skip that retired the old running-jobs call
            # (it was asked 1,440 times a day to be told "none"). Carried rows keep
            # their ids, so a 304 on the pipelines list still refreshes the cells
            # underneath it — job progress moves faster than the list's ETag.
            prev_rows = {r.get("id"): r for r in was.get("running", [])
                         if isinstance(r, dict)}
            stage_urls = []
            for row in entry["running"][:MAX_STAGE_PIPELINES]:
                if not row.get("id"):
                    continue        # a carried v2 row: no id, no cells, next 200 heals it
                surl = f"{stages_base}{row['id']}/jobs?per_page={STAGE_JOBS_PER_PAGE}"
                stage_urls.append(surl)
                try:
                    row["stages"] = parse_stages(_get_json(surl, head, cond))
                except NotModified:
                    row["stages"] = (prev_rows.get(row["id"]) or {}).get("stages", [])
                except SourceError as exc:
                    degraded.append(f"gitlab {label} stages: {exc}")
            if cond:
                # Stage ETags are keyed by per-pipeline URL and a finished pipeline's
                # id never recurs — prune what this run stopped reading, or the memory
                # grows one dead key per pipeline forever. The v2 running-jobs URL is
                # the same kind of leftover, once.
                for url in list(cond.tags):
                    if url.startswith(stages_base) and "/jobs?" in url \
                            and url not in stage_urls:
                        cond.forget(url)
                cond.forget(f"{pbase}/api/v4/projects/{pid}/jobs"
                            "?scope[]=running&per_page=10")

            # The ETA context ("2m of ~5m"). Fetched only while something runs, so an
            # idle estate pays nothing for it; see norms_due. The speaking jobs are the
            # per-stage ones now — same norms store, new riders.
            speaking = [s["job"] for r in entry["running"]
                        for s in r.get("stages", []) if s.get("job")]
            running_names = {j["name"] for j in speaking if j.get("name")}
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
            for job in speaking:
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
                  "gitlab": []}

    prev = read_snapshot(output)
    # No previous snapshot ⇒ no conditional reads: a 304 would mean "reuse" with
    # nothing to reuse. One full pass, then back to 304s.
    cond = Conditional(f"{state_dir}/etags.json" if state_dir else None,
                       enabled=prev is not None)
    norms_path = f"{state_dir}/job-norms.json" if state_dir else None
    norms = load_norms(norms_path)

    try:
        projects = json.loads(os.environ.get("GITLAB_PROJECTS") or "[]")
    except ValueError as exc:
        projects = []
        degraded.append(f"GITLAB_PROJECTS is not valid JSON ({exc})")
    # ⭐ No projects at all is a MISCONFIGURED collector, not a quiet estate, and it must
    # say so. Until 2026-08-09 this signal came free: an unreadable env file also lost
    # GITHUB_REPO, and the github half degraded loudly about it. Retiring that half took
    # the signal with it — the unit would have gone on exiting 0 and writing a
    # well-formed empty snapshot, and the wall would have shown a plausible idle estate.
    # Caught by test_missing_config_degrades_but_still_emits, which is why it is here.
    if not projects:
        degraded.append("GITLAB_PROJECTS is empty — nothing to collect")
    else:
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
                    help="KEY=VALUE config (GITLAB_URL/GITLAB_PROJECTS/GL_TOKEN_*)")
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
