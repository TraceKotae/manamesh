# 44. taskmesh: bidirectional task sync with a git-markdown hub

- Status: Accepted
- Date: 2026-07-02
- Deciders: Daniel
- Anchors: 0041 (Kestra — the engine, and the sandbox boundary the execution is split across),
  0030/0038 (obsidianai — the "mesh GitLab + public SaaS + push back" precedent and the named
  fallback shape), 0033 (Gatus/ntfy — the heartbeat alarm), 0013 (the grants), 0005 (why polling)

## Context

Daniel wants **edit-anywhere bidirectional task sync**: a task created or closed in any tool shows
up / closes everywhere, without caring which app he happens to be in. The tool set is fixed by use,
not ethos: **Todoist** is the daily driver (the "nice frontend", one-click close), **ClickUp** is
load-bearing twice — it feeds **Reclaim.ai** (which auto-time-blocks Google Calendar off ClickUp's
due date, **start date**, time estimate and priority; Todoist has no start-date concept, which is
why it cannot be the Reclaim feed) and it is the designated **recurrence engine** (see Decision).
Third requirement: a **durable, self-owned, human-readable canonical copy** — "read my files if
every SaaS fails."

The previous incarnation was Notion-as-silent-hub + an n8n two-way sync (ClickUp↔Notion↔Todoist).
It died twice over: the n8n DB wipe took the workflows and the id-mappings (the data in Notion
survived — the *engine and its state* were the mutable, unversioned layer), and its API substrate
is gone anyway — Todoist shut down REST v2 / Sync v9 on **2026-02-10**; the unified v1 API is the
only surface left. This is a greenfield rebuild, and the governing lesson is: **every layer —
logic, schedule, id-mappings, cursors — lives in git or is rebuildable from something that does.**

Two estate facts shape the mechanics. Polling is *forced*, not chosen: the estate has no public
ingress (ADR-0005), so SaaS webhooks can never reach us — and Daniel's stated cadence need (~1 h)
makes that free. And Kestra (ADR-0041) exists precisely to own scheduled jobs, but its exec
sandbox is **deliberately off-mesh** (task containers default `--network none`; with a per-task
override they get public NAT egress only — no mesh DNS, no route to 100.94/16, no estate-registry
pull), while the **worker JVM** shares the sidecar netns and *is* on the mesh. A single "clone from
estate GitLab + call SaaS + push back" container therefore cannot exist under ADR-0041; the job
must be split across that boundary.

Grounding research (2026-07-02, banked in the topic memory) verified the API surfaces: Todoist v1
keeps `sync_token` incremental sync and uuid-idempotent batched commands; ClickUp v2 delta-polls on
`date_updated_gt` and gained a real id-preserving **v3 move-task endpoint**, but exposes **no
recurrence fields at all** and **no delete tombstones**; Reclaim writes back to ClickUp (progress
comments, status flips both ways — it can *un-complete* a task) and requires single-assignee +
time-estimate + the Tags/Time-Estimates/Time-Tracking ClickApps on the synced Space.

## Decision

Build **taskmesh**: a hub-and-spoke sync with a git-markdown hub, Todoist + ClickUp spokes, and a
split Kestra flow as the engine. Reclaim is downstream of ClickUp and is never touched.

- **The hub is a dedicated GitLab project (`taskmesh/tasks`) on gitlab.manamesh.org** (its own
  top-level group — the `manamesh` group is the read-only estate mirror): one markdown file
  per task — YAML frontmatter carries the synced fields plus the spoke ids (`todoist_id`,
  `clickup_id`); the body is free notes. **Folder-per-project**; filenames are slug + short id
  suffix (`mow-the-lawn--x7k2f9.md` — recurrence spawns a same-named task weekly, and ADR-0038
  already taught the collision lesson); completed/deleted tasks move to `archive/YYYY-MM/`, nothing
  is ever hard-deleted. Every sync cycle is **one commit** — git history is the audit log and the
  undo button (a bad cycle is a `git revert`). `.sync/state.json` lives in-repo: per-spoke cursors
  (Todoist `sync_token`, ClickUp watermark) + last-written per-field hashes for echo suppression.
  Disaster recovery is `git clone`; the repo lands in Gitaly under `/var/lib/gitlab`, so the
  existing nightly `gitlab` Kopia job covers it with **zero new backup work** (and no new source,
  per the ADR-0011 isolation rule).
- **Spokes: Todoist unified v1 + ClickUp v2 (plus the v3 `home_list` move).** Each spoke is an
  isolated adapter module (Doist has flagged `/sync` for future refactoring — containment is
  deliberate). Todoist: `POST /api/v1/sync` deltas; writes as uuid-idempotent batched commands with
  `temp_id`s (project + its first task materialize in one request); `/close`, `/reopen`, `/move`.
  ClickUp: workspace-wide `GET /team/{id}/task?date_updated_gt=…` with **`include_closed=true` +
  `subtasks=true`** + an overlap window, plus a **nightly full-ID sweep** (deletes have no
  tombstones); close = echo the list's exact `type:"closed"` status from `GET /list`; every task we
  create sets **assignee = Daniel** (Reclaim syncs single-assignee tasks only) and lands in one
  designated **anchor Space** with the Tags/Time-Estimates/Time-Tracking ClickApps enabled (Reclaim
  scopes by Space+Tag).
- **The engine is a Kestra scheduled flow — the estate's first** (`Schedule` trigger, hourly, the
  pod's `TZ=Europe/Berlin`; manual runs stay available via the UI/API). **Execution splits across
  the ADR-0041 boundary**: the mesh half (git clone of the hub, commit/push back) runs
  **worker-side** — native git tasks or a Process-runner shell task; the cycle-0 smoke flow pins
  the mechanism — which needs the `kestra` peer added to `srv_acc_gitlab.peers` (the
  `srv_acc_matrix` peers-list precedent, ADR-0013/0041) and the sidecar `extra_hosts` GitLab pin
  (the obsidianai precedent). The SaaS half — **the reconciler itself, one tested Python program —
  runs in the exec sandbox on a pinned public `python` base image** with a per-task `networkMode`
  override (public egress only; exactly the override ADR-0041 anticipated), receiving the working
  directory via Kestra's file handoff. **The reconciler code lives in the hub repo itself**: no
  estate image, no pin-bot entry, no GitLab-CI build job — deploying logic is a git push to the hub
  repo, whose own CI runs the tests. Privilege split falls out for free: the **GitLab write token
  is consumed worker-side only and never enters the internet-facing sandbox**; the SaaS tokens
  enter the sandbox task's `env:` only.
- **Merge semantics**: record-level last-write-wins on update timestamps, with two rails —
  **completion is sticky** within a cycle (a close from anywhere beats concurrent field edits; that
  is the one-click-Todoist habit), and **the losing side of a conflict is never destroyed** (it is
  in git history; notable conflicts get a matrix-notify line). **Reopen is first-class data, not an
  error** — Reclaim documentedly un-completes a ClickUp task when the user reschedules it, and that
  must propagate like any edit. Pushes are **partial-field only**; a Reclaim-load-bearing field
  (due/start/estimate) is never blanked because the other spoke can't represent it (start date and
  estimate sync hub↔ClickUp; estimate additionally maps to Todoist `duration`). The **priority
  scales are inverted** (Todoist API `4` = ClickUp `1` = urgent — and the Todoist docs
  self-contradict here); the hub schema is the explicit middle. Hub status is **open/done only**;
  ClickUp's custom statuses pass through untouched. Echo suppression is per-field hashes of what we
  last wrote — task-level `date_updated` is *never* treated as "the user edited this" (Reclaim
  rewrites a progress comment on every scheduled task, churning it constantly).
- **Recurrence lives ONLY in ClickUp**, mode "when closed → **create new task**". The engine ships
  **zero recurrence logic**: closing "mow the lawn" anywhere propagates a close to ClickUp; ClickUp
  spawns a fresh task; the next cycle imports it as an ordinary new task everywhere. That the
  ClickUp API cannot read, set, or even detect recurrence (staff-confirmed) is *acceptable because
  nothing needs to*. The one guard: a Todoist task arriving with `due.is_recurring=true` triggers a
  notify-warning (recurrence crept onto the wrong side — warn, don't fight; Todoist's roll-forward
  mutation model is exactly what this design avoids). **Probe gate:** "an API status-change to a
  closed-type status fires the spawn like a UI close" is medium-confidence-unconfirmed — cycle 0
  runs a ten-minute live probe; if it fails, the recurrence mode flips to **"On schedule"**
  (server-time-triggered, independent of how the previous occurrence was closed) — a ClickUp
  settings change within this decision, not an amendment.
- **Projects sync, materialized on demand** (new scope vs. the old system): folder-per-project in
  the hub; `.sync/projects.json` maps hub slug ↔ `todoist_project_id` ↔ `clickup_list_id`; the
  first task referencing a project the other spoke lacks creates it there (a Todoist project / a
  ClickUp List in the anchor Space, inheriting Space statuses). Renames propagate by id; projects
  are **never auto-deleted** (an emptied project just sits). Cross-project moves are one call per
  spoke: Todoist `/move`, ClickUp v3 `home_list` (id-preserving; `status_mappings` supplied when
  the target list lacks the current status).
- **Secrets** (ADR-0009, via the ADR-0041 flow-secret path): `taskmesh_todoist_token`,
  `taskmesh_clickup_token`, `taskmesh_gitlab_token`, plus `taskmesh_gatus_push_token` (a base64
  copy of the Gatus push token for the heartbeat; the raw original stays in
  `secrets/gatus-push.yaml` for the host reporters) — in their **own** `app/taskmesh/secrets.yaml`
  (the existing `app/*/secrets.yaml` sops rule; created encrypt-only with no YubiKey touch, removed
  wholesale on offboarding), rendered as `SECRET_TASKMESH_*` into the kestra pod env
  (`services.nix` → compose passthrough) → `{{ secret('TASKMESH_…') }}` in flows. The hub project
  + its project access token (`write_repository`, access level 40) are minted by the existing
  manual admin-PAT recipe (`app/gitlab/README.md`); clone/push uses the estate's canonical
  `https://oauth2:<token>@gitlab.manamesh.org/…` pattern (`app/dnd-worker/app/gitrepo.py`).
- **Observability (ADR-0033)**: the flow gets the estate's **first `errors:` → matrix-notify
  wiring** (the building block exists, nothing calls it yet), and a Gatus `external-endpoints`
  heartbeat **`services_taskmesh`** (~3 h interval) armed by a success-push from the flow's final
  task — one dead-man's-switch covering kestra-down, flow-broken, and gitlab-unreachable alike.
  Needs a kestra→Pi:8080 ACL and `GATUS_PUSH_TOKEN` as a kestra secret.
- **Rollout** (the reusable cycle shape, egress class — no DNS cycle, nothing is served):
  **cycle 0 = probes** (the ClickUp recurrence×API-close probe; the Todoist
  incremental-tombstone check; a Kestra smoke flow proving clone → sandbox handoff → push),
  **cycle 1 = tofu + mint** (the two grants; the hub project + token; the three secrets),
  **cycle 2 = the engine** (hub layout, reconciler test-first, the scheduled flow, alerting).
  A supervised soak with gated write-backs replaces the DNS cycle.

## Consequences

- The canonical task list becomes a self-owned, plain-text, versioned artifact: readable with no
  software, auditable per-cycle, revertible per-cycle, backed up nightly for free — and the
  engine's *state* can never again die with an engine database (flows in git per ADR-0041, logic +
  state + mappings in the hub repo, Kestra's DB stays disposable).
- The estate's marginal footprint is unusually small: **no new pod, no new peer, no new image, no
  pin-bot entry, no new backup source** — two tofu lines, three secrets, one flow file, one Gatus
  entry, one GitLab project.
- Both spokes stay evacuable (a few hundred tasks, hub is canonical), and the hub is
  vault-shaped — **Obsidian/obsidianai as a third participant later is nearly free** (point it at
  the repo; deliberately deferred, as is any hub-file human-editing workflow — v1 humans edit in
  the spokes).
- taskmesh is the first Schedule trigger and the first failure-wiring on Kestra — new platform
  surface. A Kestra DB wipe can duplicate or skip one hourly run (trigger watermarks are the only
  loss), so the engine is idempotent end-to-end: uuid-keyed spoke commands, hash-gated pushes,
  cycle-commits that tolerate re-running.
- The ClickUp adapter carries the two documented blind spots: deletions surface only via the
  nightly sweep (an hourly delta cannot see them), and the date-only-vs-datetime flag is write-only
  (reads infer via the 04:00-local heuristic). The Todoist `/sync` refactor risk is contained to
  one adapter. Reclaim fighting a close (its documented un-complete-on-reschedule) is absorbed by
  reopen-as-data.
- The per-task `networkMode` override is a narrow, deliberate departure from the sandbox's
  network-none default: public egress only, no mesh, and the sandbox never holds a mesh credential.

## Alternatives considered

- **Notion as the hub again** — proven shape, but a third SaaS whose only job is plumbing Daniel
  never looks at (confirmed: it was pure plumbing), with a slow rate-limited API; every hub job
  (neutral schema, durable copy, arbitration point) is served better by a repo the estate already
  backs up.
- **No hub — direct Todoist↔ClickUp** — genuinely the least code for exactly two spokes; rejected
  for losing the self-owned copy and for the rework the day a third participant (Obsidian) arrives.
- **SQLite / a self-hosted task app (e.g. Vikunja) as the hub** — machine-friendly but opaque, and
  it reintroduces exactly the mutable-state-in-a-volume layer that died last time; Vikunja as a
  frontend was already rejected on habit grounds (2026-06-19).
- **An obsidianai-pattern dedicated pod** (sidecar + timer; the proven "mesh GitLab + public SaaS +
  push back" shape) — the **named fallback** if the cycle-0 Kestra smoke flow fails; rejected as
  first choice because it spends an always-on pod + peer + image + pin on an hourly batch job that
  Kestra exists to own.
- **A custom estate image run by Kestra** — impossible as designed: the exec podman is off-mesh
  with no registry auth (ADR-0041), and publishing estate images to a public registry to work
  around it inverts the custody posture for zero gain over code-in-the-hub-repo.
- **Todoist-owned recurrence** — its roll-forward-same-id mutation model is precisely the
  resurrection-semantics mess a sync engine has to fight; ClickUp's spawn-a-new-task model needs
  zero engine logic and matches the behavior Daniel already liked.
- **Webhooks / real-time sync** — no public ingress by design (ADR-0005), and the actual need is
  hourly; polling is both forced and sufficient.

## Amendment (2026-07-02): the write-back mechanism is the GitLab commits API

The Decision left the worker-side git mechanism to be "pinned by the cycle-0 smoke flow" between
native git tasks and a Process-runner shell. The live smoke eliminated both and pinned a third:
**reads stay `io.kestra.plugin.git.Clone` (JGit, proven), writes go through the GitLab commits API**
(`POST /projects/:id/repository/commits`) from the worker via `io.kestra.plugin.core.http.Request`
— the estate's most-proven Kestra pattern.

Why both named options died: the kestra image ships **no git binary** (Process-runner shell is
out), and `io.kestra.plugin.git.Push` is a deprecated **flow-backup** task — it self-clones,
force-creates the target branch (`Ref main already exists` when composed onto a Clone), requires
`url`+`branch`, and even defaults to exporting the namespace's flows into a `_flows/` directory of
the target repo. It cannot commit onto an existing checkout, and an inputFiles-overlay could never
express **deletions**, which the engine's archive moves require. The commits API gives atomic
multi-action commits (create/update/delete) — proven live with a create+delete pair.

Consequences: the `taskmesh-bot` token carries **`api` + `write_repository`** scopes (the
campaigns-bot precedent; reminted 2026-07-02), and the reconciler emits an **actions manifest**
(sandbox → worker via Kestra output vars / output files) that the worker turns into one commit
per sync cycle — which also preserves the one-commit-per-cycle audit property by construction.

Found by the same gate: the exec sandbox's rootless podman crash-loops after any host reboot or
container recreate that follows one (`current system boot ID differs from cached boot ID`) because
`XDG_RUNTIME_DIR` sat on the persistent graphroot volume; the entrypoint now clears it on every
start (per-boot state is disposable by definition).

## Amendment (2026-07-02): Reclaim housekeeping pass

Reclaim.ai only shows a ClickUp task that has **Daniel assigned AND a start date AND a due date
AND a time estimate** — the sync alone never guaranteed any of those (a Todoist quick-capture has
none; a manual ClickUp edit can strip the assignee). The Decision's create-time assignee rule
therefore extends to a **housekeeping pass after each full-mode apply**: one cheap open-tasks
listing of the anchor Space, then per open linked task the invariants are enforced with Daniel's
defaults (policy v2, same day) — missing assignee → assign Daniel; missing due → **today + 2
days**; missing start → **due − 1 day** (derived from a freshly-defaulted due when both were
absent); missing estimate → **60 minutes**. All repairs for a task travel in one ClickUp update.
A user-set start is never touched, even when a defaulted due lands before it.

The old n8n system re-ran the entire sync whenever its post-sync housekeeping changed anything.
Here that loop collapses: repairs fold into the same cycle's in-memory hub state and merge bases,
so the cycle still emits exactly one commit and the next cycle's echo finds the bases already
correct. The logic (like all engine logic) lives in the hub repo — this amendment records the
policy, not new estate surface.

Policy v3 (2026-07-03): Reclaim groups tasks by **tag**, not List — and in Daniel's model tags
and Lists are the same thing. Housekeeping therefore also enforces **tags == lists**: every open
task carries exactly its own List's name as a ClickUp tag (list "Arbeit" → tag "Arbeit"); a
list-name tag left over from a cross-List move is removed; matching is case-blind (ClickUp
mangles tag case). These list-name tags are **reserved plumbing, not user data**: the sync
strips them at the ClickUp read boundary and ignores them in comparisons, so they never appear
in hub files or as Todoist labels, the echo machinery cannot fight over a user label that
happens to collide with a List name, and a tag-only repair produces no hub commit. One known
cost: renaming a ClickUp List orphans its old tag (no longer recognized as reserved) — it leaks
as an ordinary tag until deleted by hand.

*(Amended 2026-10-05 — **the per-task network override was wider than this ADR says, and since
that day it is what it says.** "Public NAT egress only … no route to 100.94/16" was never true of
a task with `networkMode: bridge`: such a task leaves from the exec sandbox's street address, and
msa2 forwarded and masqueraded a request for a mesh address out of msa2's own mesh interface, so
it arrived as msa2. Measured 2026-08-09 ([[kestra-sandbox-mesh-fence]]: the forge and Gatus
answered) and again on 2026-10-05 before the cure, from a task nested in `kestra-exec` exactly as
a flow runs one: Gatus, the NAS's ssh port, GitLab, ntfy, the forge and Kestra's own door all
answered. No flow needed it — the four tasks that carry the override call Google, Todoist and
ClickUp, read from the flows and from taskmesh's code that day — but every one of them held it.
ADR-0068 amendment #4 closes it for every container on msa2 at once: a request from
container-land for the mesh is dropped unless it leaves by the container's own mesh interface,
and a sandbox task has none. What stays as it was: a bridge task still RESOLVES mesh names,
through msa2's resolver ([[investigate-host-mesh-dns]]) — it can find what it can no longer
reach. Daniel, 2026-10-05, on closing that task with the fence: *"yes we can close it."*)*
