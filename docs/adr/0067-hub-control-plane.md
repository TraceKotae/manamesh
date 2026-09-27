# 67. The hub gains a control plane (and it writes to a spoke, not the hub repo)

- Status: Accepted [amended 2026-09-27: a fourth verb, on a unix socket only the hub container
  sees, with no bearer — the amendment at the end]
- Date: 2026-08-02
- Deciders: Daniel
- Anchors: 0062 (wallpi/hub — the panel this serves), 0058 (the hand-rolled dashboard mold),
  0045 (games-control — the shape being reused), 0044 (taskmesh — whose spokes this writes to),
  0041 (Kestra — the flow being rung), 0013 (the `srv_acc_` grant shape), 0006 (defence in
  depth inside WireGuard)

## Context

hub.manamesh.org has been strictly read-only since ADR-0062: "no app container, no tokens,
no privileges", every card a host file-contract bind-mounted read-only. That was the right
starting posture and it is now the limiting one. Daniel's stated direction (2026-08-02):

> tasks are a thing that cannot be read only. a lot of value for the wallpanel comes from
> "I can mark tasks done from here".

…and, explicitly, that this is the thin end of a wedge: **reaper and reboot controls are
coming to the panel later**, with the security model being the mesh ACL — `acc_hub` is
already exactly `[nixmain, wallpi]` (netbird/groups.tf), so the surface is admin-only by
construction rather than by convention.

So the question this ADR answers is not "should the wall be able to close a task" — it is
**what shape the hub's first write takes**, because whatever lands here is the precedent a
power-off verb inherits.

### The design that was rejected, and why

The first sketch had the wall commit into the **taskmesh hub repo** (`taskmesh/tasks`), the
canonical git-markdown copy: elegant on paper, since the reconciler would be the only thing
writing spokes and every wall action would be its own revertible commit.

Reading the design first killed it. ADR-0044 states plainly that **"v1 humans edit in the
SPOKES"**, and the hub repo's own `docs/obsidian-integration.md` parks hub-file human editing
behind two explicitly *unbuilt* rungs — a `capture/` ingester before a task can be created,
and a hardened real-world-YAML parser before a field can be edited. That path costs a rung of
hub-repo work per verb and adds a second writer to files the reconciler owns.

Daniel's counter-proposal (2026-08-02) is the one adopted:

> We either target todoist or clickup directly. Then we just tell kestra "ok sync my tasks".
> Nothing changes but the trigger. […] by going todoist -> sync -> clickup (-> reclaim) we
> have a free validation effect.

It is strictly better: the wall becomes **just another Todoist client**, which is the case
ADR-0044 already designed for and the reconciler is already soaked against. No rung is
un-deferred, no parser is hardened, no second writer appears, and every tap exercises the
whole sync chain end to end.

## Decision

**Add `agenda-control`: a one-verb control daemon on msa2, in the games-control shape, that
closes a task in Todoist and then rings `taskmesh-sync`.**

- **The shape is ADR-0045's, deliberately reused.** A stdlib-python HTTP API bound to msa2's
  wt0 mesh IP (`100.94.12.253:8721`), a STATIC verb allowlist, bearer token on the action
  verb, tokenless `/healthz` for the Pi's Gatus pull, and a pure `route()` function that
  unit-tests without a socket. Proving this on **closing a task** — the cheapest verb in the
  estate — is the point: the pattern gets exercised before anything powers a machine off.
- **The pod gains a capability, not a credential.** hub's nginx holds one bearer that opens
  exactly one verb, injected server-side by envsubst (the app/games `games-token.part`
  precedent — pod era; since 2026-08-30 games renders that line as an in-container sops
  template, the shape hub takes at its own migration) so the browser never sees it. **The Todoist token and the Kestra password never
  leave msa2.** This is the distinction that keeps "no tokens in the pod" substantially true:
  what the pod holds cannot be replayed against any third party.
- **Least privilege, unlike its precedent.** games-control runs as root because its job *is*
  `systemctl` + `docker`. This daemon makes two HTTPS calls and needs nothing, so it runs
  `DynamicUser` + `ProtectSystem=strict`, reading its three secrets via systemd
  `LoadCredential` — sops-nix writes root-owned `0400`, which an unprivileged unit cannot
  open, so systemd reads them as root and hands the unit its own copies.
- **Todoist is the write target, not ClickUp** — even though ADR-0044 makes ClickUp the
  Reclaim feed (Todoist has no start-date concept). The write is far cheaper on the Todoist
  side: close is one call, `POST /api/v1/tasks/<id>/close`. ClickUp's close first requires
  `GET /list` to discover that list's exact `type:"closed"` status name, and ClickUp creates
  additionally carry assignee/Space/ClickApp ceremony. The reconciler then propagates
  todoist → hub → clickup → Reclaim, which is also the free validation effect.
- **The doorbell needs no flow change.** msa2 already holds Kestra basicAuth (kestra-stats
  uses it), so the daemon `POST`s `/api/v1/executions/manamesh/taskmesh-sync` directly — the
  recipe already documented in `docs/runbook-briefing.md`. No webhook trigger, no new secret,
  no edit to `taskmesh-sync.yaml`. (The nextcloud/gitlab doorbells needed webhook triggers
  because the caller was a third party that could not authenticate as an operator.) **No
  inputs are sent**, so the flow's own declared default mode stays the approved soak stage.
- **The ring is coalesced at 60 s from the last interaction** (Daniel: "speed isnt the
  objective"). A burst of closes becomes one execution rather than six.

### Why this is safe, precisely

**Ordering is the safety property.** The close is made durable in Todoist *before* the bell
rings, and taskmesh pulls deltas by `sync_token`. So a ring that is cancelled — or fails
outright — costs propagation **latency and never the tap**; the next hourly cycle sweeps it
up. The doorbell is best-effort *by design*, not by tolerance.

`taskmesh-sync` is `concurrency: limit 1, behavior: CANCEL`, and this is the reassuring part
rather than the worrying one: CANCEL discards the **incoming** execution at admission, so a
ring during a live cycle never enters the reconciler at all. There is no half-sync to fear —
a point Daniel raised and the flow's own comment confirms ("an overlapping run is skipped").

## Consequences

- The hub is no longer read-only, and `app/hub/README.md` no longer claims it is. The blast
  radius of the pod being compromised is now "can close Todoist tasks", not "can read
  dashboards" — bounded by the one-verb allowlist and by `acc_hub` being two devices.
- **A dead daemon would otherwise be invisible** — the page's staleness marker covers only
  the READ feed, so a broken button would just silently do nothing. Hence the Gatus probe
  (`services_agenda-control`, tokenless `/healthz`, email + ntfy).
- **Audit attribution is lost, reversibility is not** (Daniel: "Its less about attribution,
  more about reversibility"). A wall close appears in the next cycle's commit attributed to
  the sync rather than to the wall, so "closed from the wall" and "closed on the phone" are
  indistinguishable — but the commit, and therefore the revert, still exists.
- **Reclaim can un-complete a task** (ADR-0044 documents it doing so when the user
  reschedules), so a closed task can reappear. That is absorbed by taskmesh's reopen-as-data
  rail; the wall must not be read as broken when it happens.
- The UI is **optimistic** and must stay so: the truth takes minutes to return through
  taskmesh → ClickUp → Reclaim, so the row strikes at once — and un-strikes loudly if the
  POST failed, because silently keeping a failed close is worse than having no button.
- `create` and `edit` are **NOT** in scope. Both are cheap against the Todoist API and can
  follow this pattern later; they are held back only so the first write path lands small.

## Alternatives considered

- **Commit into the taskmesh hub repo** — the rejected first sketch, above: un-defers a named
  ADR-0044 decision and costs an unbuilt rung per verb, for a git audit trail the reconciler's
  own cycle-commit already provides.
- **Write to ClickUp instead** (it is the Reclaim feed, so the calendar would settle sooner) —
  rejected on API cost: a close needs a prior `GET /list`, and creates carry Space/ClickApp
  ceremony the reconciler already knows how to do and a wall daemon would have to duplicate.
- **A webhook trigger on `taskmesh-sync`** — unnecessary: msa2 can authenticate as an operator
  and call the executions API directly, so a webhook would add a key and a flow edit for
  nothing. (Also avoids the estate's documented trap that Kestra answers 409, not 204, on
  unmet trigger conditions.)
- **No bearer, relying only on the mesh policy** — the `srv_acc_agendactl` grant already limits
  callers to the hub sidecar and the Pi. Rejected: ADR-0006 is explicit that defence in depth
  applies *inside* WireGuard, and dropping auth on the estate's first write path would set
  exactly the wrong precedent for the reboot verb that inherits this shape.
- **nginx calling Todoist directly, no daemon** — would put a live SaaS credential in the pod
  and give it unrestricted reach into the Todoist API. The daemon exists precisely so the pod
  holds a one-verb capability instead.

## Amendment (2026-09-27): a fourth verb, and the first off the mesh — imagegen's release on a socket

[[imagegen-wall-release]]. Daniel's calls: the socket rather than a mesh port — *"B"*, after asking
*"Explain why B exposes less? I thought A sounds like the one with minimal exposure"* — two taps
(*"Two"*), and what the verb does: *"I think the simplest implementation wins, button pressed -
shutdown imagegen."*

**`imagegen-control`** ends imagegen's session for a button in the wall's gpu area. Its one verb,
`POST /v1/release`, is `POST /_session/stop {"force": true}` on imagegen's supervisor — the end
`hosts/msa2/dgpu.md` already documented from the host (ADR-0088 §2). It keeps what this ADR decided
— one daemon per verb, a capability rather than a credential, least privilege — and changes the
transport:

- **A unix socket, not a port on wt0.** The daemons above listen on msa2's mesh address because the
  hub reached msa2 as a mesh peer when they were built (games-control's shape, reused). Since
  2026-08-30 the hub is a lane-1 container on msa2 itself (ADR-0080), so a socket in a directory
  mounted into that container, read-only, and into nothing else reaches it with nothing on the
  network. systemd owns the socket (`imagegen-control.socket`, `root:nginx 0660`); the hub's nginx
  (gid 60) is the only thing besides root that can connect, and msa2 runs no nginx of its own.
- **No bearer.** The Alternatives above reject "no bearer, relying only on the mesh policy" because
  ADR-0006 wants defence in depth inside WireGuard. That is about a door on the network, and this
  verb has none: what can reach it shrinks from every peer a policy names, stopped by a token, to
  the one container given the path — no policy edit, token leak or peer compromise widens it.
- **What it gives up:** Gatus on the Pi cannot probe a local socket. Its failure signals are local —
  a daemon that dies is a failed unit, which `hosts_msa2` reds, and a verb that fails says so on
  the button.
- **The route takes a POST only from the hub's own origin**, compared exactly. A browser sends
  `Origin` on every POST, same-origin included, and the page is the route's only client — so another
  site, a sibling `*.manamesh.org` page (same-site to a browser) and a missing Origin are all
  refused. The two routes above lacked it until the same day, when [[hub-write-origin-guard]] gave
  it to them: nginx staples their bearers on, so any page open in a seat's browser could press or
  close by POSTing to them. `checks.hub-invariants` now finds every POST-only route and reds one
  without the guard.

The daemon runs as a DynamicUser whose one extra group is 101, imagegen nginx's gid and the group
of the supervisor's socket directory, so it reaches that socket and nothing else of imagegen's. The
host names that gid `imagegen-nginx`: systemd resolves a supplementary group through the group
database even when given a number, and the first landing crash-looped for want of the name — unseen,
because its restarts never reached systemd's start limit, which is now three in a minute.
`checks.hub-invariants` pins the route and its guard, the read-only bind, the socket's owner, mode
and order before the container, and the daemon's one borrowed group; gixy, which the config's build
runs, refuses an origin regex that matches the empty origin, which is why the comparison is exact.

