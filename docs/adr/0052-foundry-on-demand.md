# 52. Foundry joins the on-demand game platform: dashboard worlds, runtime license exclusion

- Status: Accepted (amended by 0058 — the dashboard tiles are a hand-rolled static page now,
  OliveTin retired; the one-license 409 UX gained a client-side pre-block)
- Date: 2026-07-23
- Accepted: 2026-07-23 — built (#590) and every gate exercised live the same day:
  deploy converged healthy (pirates bounced + smoke-started, avernus tile appeared);
  daemon rows read real Foundry counts; start-while-sibling-runs → 409 with the
  stop-first message; a direct `systemctl start` skipped on the ExecCondition
  ("refusing start: …pirates… is active"); full flip both ways through the daemon
  (graceful stops ~10 s, starts ~20 s, the weeks-dormant avernus peer answered over
  the mesh first try); Gatus quiet throughout; and the reaper stopped the
  live-but-empty pirates world at the predicted 13:30 tick (~74 min after start =
  15-min grace + 60-min idle) with the ntfy line. Bonus finding: a core version
  bump blocks per-world AUTO-launch until a GM launches/migrates each world once
  (felddy: "not available to auto-launch" — avernus 14.363 vs server 14.365); under
  this design that state is benign — it reads as idle and reaps.
- Deciders: Daniel
- Anchors: 0045 (the platform this extends — pods, daemon, dashboard, reaper), 0028 (the
  world-instance mechanism + the one-license bound this re-homes; amended), 0016 (whose
  runtime-tier carve-out widens from "game pods" to Foundry; amended), 0033 (Gatus posture
  change), 0041 (Kestra — the reaper's scheduler), 0011 (backups — verified unchanged),
  0013 (the audience-mismatch acceptance recorded here)

## Context

FoundryVTT runs 24/7 but is played at most fortnightly, and the world flip (pirates ⇄
avernus) is a PR only Daniel can merge — the two ADR-0016 postures ADR-0045 was built to
carve exceptions from, applied to the one service that is literally a game. The wins are
exactly the platform's founding pair:

1. **Self-serve**: players start the server — and switch worlds — from the games dashboard
   themselves, no Daniel in the loop.
2. **Not running 24/7**: an idle Foundry is reclaimed like an idle Factorio.

Two Foundry-specific constraints shape the design:

- **ONE license.** Today "at most one running world" is enforced at eval time:
  `maxEnabledInstances = 1`, a disabled instance has *no unit*. Dashboard-started worlds need
  BOTH units to exist (`enable = true` twice), so the guarantee must move to runtime without
  weakening: never two worlds up, and never a click that silently kills the running one.
- **No RCON.** Foundry's player signal is its built-in unauthenticated `GET /api/status` —
  **all three detection states verified live 2026-07-23** against the running pirates
  instance: setup screen → `{"active":false,"version":"14.365"}`; world live + Daniel
  connected → `{"active":true,"world":"pirate-campaign","system":"dnd5e","users":1,...}`;
  world live, logged out → same shape with `users:0`. `users` counts connected sessions —
  exactly the reaper's signal. (`uptime`'s semantics proved opaque across observations —
  unused; the daemon reads systemd unit uptime for the grace window.)

Access stays as-is (Daniel, 2026-07-23): `acc_games` ∌ some Foundry players (daniel-pixel6)
and ∋ some non-players (sven, nixsurfer). Accepted — someone from the group presses the
button; misuse is the ADR-0045 social-problem posture; phones can't reach Foundry anyway. If
player self-serve ever needs their own devices on the dashboard, that is a peers-append in
its own session, not this decision.

## Decision

Foundry becomes **a game like any other** — same master switch, same daemon, same dashboard,
same reaper — as **two tiles** (`pirates`, `avernus`) whose mutual exclusion is enforced by
design.

### 1. The pod joins the runtime tier

- `manamesh.pods.foundryvtt`: `autoStart = false` (pod-level — the option already flows into
  instance units), **both instances `enable = true`**, `maxEnabledInstances` dropped (its
  eval-time meaning is void once both worlds are deliberately enabled; the option itself
  stays in the module for future licensees).
- The pod and its two allowlist entries gate on **`manamesh.games.enable`** like
  factorio/minecraft: the off-mode flip reclaims Foundry too, and never strands enabled
  units without their control verbs.
- ACLs, DNS, vhosts, per-world sidecars/peers: untouched. `pirates.manamesh.org` works when
  that world runs, exactly as bookmarked; a stopped world's peer is offline (today's
  disabled-world behavior).

### 2. License exclusion moves eval → runtime (two layers)

- **Daemon (the friendly gate)**: the allowlist entries carry `exclusive_with` — a `start`
  while the sibling unit is `active`/`activating` returns **409** ("stop pirates first"),
  which OliveTin renders as the familiar red failed action (the 429-cooldown pattern). The
  world flip = two clicks: stop one tile, start the other.
- **systemd backstop (belt and braces)**: a new pod option `exclusiveInstances = true`
  renders an `ExecCondition` (`sh -c '! systemctl is-active --quiet <sibling>'`) into every
  instance unit — even a manual `systemctl start` cannot double-run the license. Refuse-to-
  start, deliberately NOT `Conflicts=`: auto-swap would let one click silently kill a live
  session.

### 3. Player detection: the `foundry` flavor (HTTP, not RCON)

games-control gains a third flavor: `GET http://<sidecar-bridge-IP>:30000/api/status` —
host-local against the pod's own listener (bypassing in-pod nginx/TLS), the exact locality
pattern of the RCON reads; **no new secrets**. Parsing (Daniel's rules, 2026-07-23):

- `active: false` → **0 players — the setup screen counts as idle.** A DM parked at /setup
  (or a world that failed to auto-launch) is reclaimable, not sacred. Accepted consequence:
  a >1 h module-maintenance session at /setup gets reaped mid-admin — restart from the
  dashboard.
- `active: true` → `users` is the count; a missing/unreadable field or a failed probe →
  `-1` (unknown = occupied, the ADR-0045 fail-safe).
- Config schema: `rcon_*` fields become flavor-dependent (foundry entries carry
  `container` + `status_port` instead; the loader tolerates absent RCON fields).

**Build gate: PASSED pre-build (2026-07-23)** — `users` verified as a live connected-session
count in all three states (see Context), so the reaper wires to it directly.
**Fallback (recorded, not expected)**: should detection ever break (e.g. a core major
changes the endpoint), Foundry drops player probing and gets a flat **12 h max uptime from
start** (`max_uptime_minutes = 720`, evaluated in the same daemon `/v1/reap` pass) — a
session never runs that long, and the cost of the blunt rule is one wasted half-day of RAM
per start.

### 4. Reaper: per-game idle threshold

The allowlist entry may carry **`idle_minutes` (foundry: 60)** — the daemon prefers the
per-game value over the request-body default; the Kestra flow keeps the platform defaults
(20/15) and its schedule, unchanged. The ntfy line drops its hardcoded ">=20 min" wording
for the per-reap actual. Rationale for 60 over the platform 20: a D&D table takes breaks;
during play everyone is connected, so the only cost of the longer window is reclaim latency.

### 5. Gatus: Foundry becomes deliberately unprobed

The `foundry-pirates` endpoint is **removed** from `control/rpi5/gatus/config.yaml` — an
expected-down service on a 2-min 200-check is a false-alarm machine. Foundry joins the
game-pod unprobed class (ADR-0045/0033): the monitored surface is the daemon's `/healthz`
+ the reaper's ntfy lines; a dead world at session time is discovered by the person holding
the dashboard, which is now the designed path to start it anyway.

### 6. Deploy-gate mitigation: the smoke-start

autoStart=false means activation never proves a changed Foundry compose can still start —
and a broken world surfaces at click time on session day. Mitigation (Daniel's, 2026-07-23):
a `RemainAfterExit` oneshot with `restartTriggers = [ <foundryvtt src> ]` whose ExecStart
`systemctl start --no-block`s the **designated smoke instance (pirates — the active
campaign)`; any merge touching `app/foundryvtt/` thus starts the world, the deploy window
sees it come up, and the reaper collects it within ~1 h (setup-counts-as-idle guarantees
collection even if auto-launch regresses). Side effect: the unit also fires at msa2 boot —
rare (ADR-0021 staged reboots), and the reaper collects that too.

### 7. Verified no-ops

- **Backups**: `backups.nix` already enumerates enabled instances and restores
  prior-state generically (was_active + trap) — both-enabled + manual-start needs zero
  change; stopped worlds get cold snapshots.
- **cert-reload watchers**: already per-instance `|| true` no-ops when a world is down.
- **restartTriggers**: a merged Foundry change bounces only a RUNNING world (unchanged
  posture; merges are deliberate and timeable — and now also smoke-started).

## Consequences

- **Git stops recording which world is active.** Git offers both worlds; runtime picks one.
  The ADR-0028 "world flip = PR" line and the ADR-0016 runtime carve-out ("only game pods")
  are both amended on acceptance — Foundry IS a game pod now, so the carve-out's boundary
  sentence survives intact.
- The dashboard gains two tiles whose start buttons are mutually exclusive — the first
  entities with a 409 path; the tile UX (red failed action + message) is the existing
  cooldown pattern, no OliveTin changes.
- `docs/runbook-foundry-livekit.md`'s world-flip section rewrites to "two clicks on
  games.manamesh.org" (PR-flip remains documented as the break-glass path — it still works:
  disabling an instance removes its unit).
- The one-license guarantee now rests on tested daemon logic + an ExecCondition instead of
  an eval assertion — weaker in theory (runtime, not flake-check), two-layered in practice,
  and the failure mode of a bug is a refused start, not a double start, as long as the
  ExecCondition layer stands.
- Reclaim math: Foundry idles out 60–70 min after the last disconnect (or the setup screen
  appears); a fortnightly-played service stops burning ~14 days of RAM per session.
- Accepted rough edges, recorded: sven/nixsurfer see D&D tiles they can't use; pixel6
  can't press the button; a long /setup admin session gets reaped under the DM.

## Alternatives considered

- **Keep the declarative flip** (status quo) — friction kills self-serve (players can't
  merge PRs), and Foundry keeps running 24/7 between fortnightly sessions.
- **`Conflicts=` between the world units** — systemd-native exclusion, but its semantic is
  stop-the-other: a curious click on the avernus tile would kill a live pirates session
  with no warning. Refusal (409 + ExecCondition) is the right default for humans.
- **A Foundry presence module** (world-side script reporting players) — needs code inside
  every world and breaks on core majors; `/api/status` is built-in, world-agnostic and
  already verified live.
- **Probing through in-pod nginx (:443)** — needs TLS + SNI games-control has no business
  speaking host-locally; :30000 on the bridge IP is the established RCON-locality pattern.
- **Flat 12 h TTL unconditionally** (skip player detection) — simpler, but reclaims a
  finished session ~10 h late and reaps nothing that detection would catch early; kept as
  the pre-decided pivot, not the primary.
- **Auto-start on player connect (wake-on-connect proxy)** — no mature Foundry equivalent
  (the ADR-0045 finding, unchanged), and it hides state the dashboard exists to show.

## Amendment (2026-07-23): adjacent tile names + the single vhost

Two follow-ups, Daniel's asks the day the platform went live; built and verified same day
(#592, #593/#594 + the cleanup PR).

- **Tile names** (#592): the allowlist keys became `foundryvtt-avernus` / `foundryvtt-pirates`
  so the two worlds sort adjacent on the dashboard (the daemon lists alphabetically; keys ARE
  the tile names, nothing else keyed on them).
- **Single vhost**: both worlds now serve **`foundryvtt.manamesh.org`** from ONE shared mesh
  identity — peer `foundryvtt`, nb-state in one explicitly-named docker volume
  (`foundryvtt-nb-state`) mounted by both instance projects, never concurrently because
  `exclusiveInstances` already guarantees at most one running world. This supersedes the
  Decision's (and ADR-0028's) per-world peers/vhosts: one A-record from the shared peer, one
  `scar_foundryvtt` group/key (per-world scars/keys/records/peers deleted after the enrolled
  peer verified serving BOTH worlds — the two-phase-cutover lesson). Friends keep one bookmark
  forever; which world answered shows in the `X-Manamesh-Pod` header and on the dashboard.
  The legacy names survive as alias A-records to the same peer, 301'd by the pod's nginx to
  the primary (Daniel's follow-up, same day) — pre-cutover bookmarks keep working whenever a
  world is up. Costs accepted: a one-time re-login per player (new origin), and a second
  license someday re-adds per-world names (additive). The URL no longer says which world is
  up — the tiles do.
- **Discovery — Foundry's license signature is HOST-BOUND**: `license.json` carries a `host`
  field inside its signature, so the hostname change broke license verification on every boot
  ("Software license verification failed"; egress ruled out, reproduced across restarts). Fix
  per world: move `license.json` aside → felddy rewrites the bare key from sops → one
  unauthenticated `POST /license` signs online (the v14 route accepts any body without
  `decline` when a key is present — read from `dist/server/views/license.mjs`) → restart →
  auto-launch. The runbook's one-time-gates list now carries all three parked-server causes
  (core bump, fresh restore, hostname change); every one reads as idle to the reaper, so a
  missed gate costs RAM for ≤ ~75 min, never a stuck estate.
