# 58. Hand-rolled games dashboard: OliveTin retired

- Status: Accepted
- Amended: 2026-08-30 — the pod became a lane-1 container ([[service-shape-migrate-games]], ADR-0080):
  `site/` is unchanged and now served straight from the store; the envsubst-rendered
  `games-token.part.template` below is history — the same one line is a sops template rendered inside
  the container and `include`d by `app/games/container.nix`, owned by nginx's user, with no substitution
  ever touching the main config.
- Date: 2026-07-28
- Deciders: Daniel
- Anchors: 0045 (the platform whose dashboard this replaces; amended), 0052 (the Foundry
  tiles + one-license UX this re-implements; amended), 0049/0056 (the update lanes OliveTin
  exits), 0006/0012 (the nginx/TLS posture, unchanged), 0003 (H2S pod shape, unchanged)

## Context

The games dashboard's job is small and stable: render one tile per server from data
games-control produces, offer Start/Stop buttons that call games-control's verbs, and stay
fresh enough that friends trust it. Every hard problem — status probing, player counts, the
start/stop allowlist, bearer auth, the one-Foundry-license 409, the 60 s cooldown, the idle
reaper — already lives in the games-control daemon (ADR-0045/0052). OliveTin was only ever
the skin.

The skin was expensive. Its entity-file pipeline stacked three documented traps (NDJSON
one-object-per-line, must-exist-at-startup for the fsnotify watch, in-place-writes-only).
Its UI cannot live-update entity tiles (upstream #316), which forced the nginx 30 s
meta-refresh stopgap and made the daemon's cooldown UX ("the status tile lags ~30s")
necessary in the first place. Its release hygiene produced two phantom-tag incidents
(#539/#615 — Docker tags with no matching GitHub release) and a dedicated update-lane
debate (ADR-0056: t1-manual vs the train). And on 2026-07-28 — its first day riding the
update train — the 3000.16 → 3000.17 *minor* turned out to be a full Vue-SPA/ConnectRPC
rewrite that broke the old API paths and triggered an "empty dashboard" incident
investigation. The forensics concluded nothing server-side had broken, but hours went into
someone else's minified bundle, and the meta-refresh hack was CDP-proven to still be
load-bearing. Daniel's question that evening: do we need OliveTin at all?

We use none of OliveTin's generic capabilities (arguments, logs, ACLs, action templating
beyond two buttons). The one thing it "solved" — a UI — needed an nginx hack to behave.

## Decision

Replace OliveTin with a **hand-rolled static page in this repo** (`app/games/site/`:
`index.html` + `app.css` + `app.js` + `favicon.svg`, ~900 lines incl. comments — vanilla
JS, no framework, no build step, no external assets), served by the nginx the pod already
carried. The pod shrinks to sidecar + nginx.

**Token stays server-side.** The page calls same-origin `/api/*`; nginx proxies an
EXPLICIT two-route allowlist to games-control (`GET /api/servers`,
`POST /api/servers/<name>/<start|stop>`) and injects `Authorization: Bearer` there —
`config/games-token.part.template` is envsubst-rendered by the stock nginx image
entrypoint at container start (only that one-liner goes through envsubst, never the main
config). Browsers never hold a credential; `/v1/reap` and `/v1/entities` are unreachable
from browsers; the daemon remains the sole authority on allowlist, license exclusivity
and cooldown. Auth remains the mesh ACL (`acc_games`) — trust model unchanged.

**The UI gets better, not just cheaper.** The page polls `/api/servers` every 6 s and
patches the DOM: no more 30 s full-page reload, no meta-refresh, tiles flip
optimistically on click and confirm on the next poll. It shows `player_names` (the daemon
always served them; OliveTin's template never displayed them), humanized uptime, connect
addresses with copy buttons, a client-side mirror of the 60 s cooldown (countdown on the
button — the doomed 429 request is never sent), a pre-block note for the one-Foundry-
license conflict, an offline banner with stale-greying when the daemon is unreachable,
dark/light themes, and a strict same-origin CSP.

**Deleted with OliveTin**: the olivetin container + image (and its renovate/update-train
presence), `config/config.yaml`, the `/var/lib/games/dashboard` tmpfiles seed + bind
mount and the whole entity-file pipeline, the nginx meta-refresh/sub_filter stopgap, and
the Accept-Encoding strip.

## Consequences

- The dashboard exits the update economy: the page is repo content with no upstream. The
  pod keeps only shared-estate t0 surfaces (nginx:alpine + netbird digests). The
  ADR-0056 "olivetin rides the train" amendment is moot; the t1-manual carve-out stays
  for the actual game servers (occupancy judgment).
- We own ~900 lines of frontend. The surface is a status list and two buttons; failure
  modes are visible in view-source, not a minified bundle. Verified pre-merge against a
  mock daemon in headless Chromium: dark/light/mobile renders, start flow, cooldown
  countdown, license pre-block, offline banner + recovery, zero console errors.
- games-control is UNTOUCHED in this change. Follow-up (deliberate, separate PR):
  `/v1/entities` has lost its only consumer and can be retired ("exactly five verbs"
  shrinks to four); the 429 message's "(the status tile lags ~30s)" tail is now stale.
  Deferred so the daemon doesn't restart in the same landing as the pod swap.
  **Both done 2026-08-02**, alongside the redesign that gave the daemon its per-pod
  resource sampler — the same file was being opened anyway, so the deferral had run out
  of reason. `/v1/servers` now has two consumers (this page and the ADR-0065 offline
  gate), which is recorded in the daemon docstring: its fields are additive from here.
- The `/var/lib/games/dashboard` dir lingers on msa2 until removed by hand (tmpfiles rule
  deletion doesn't delete state) — one `rm -rf` noted for the landing verification.
- Rollback = revert the PR: the previous OliveTin pod definition is fully declarative.
- The daemon-side cooldown keeps protecting against stale tabs and non-page callers even
  though the page mirrors it client-side.
