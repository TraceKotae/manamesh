# app/games — the games dashboard (ADR-0045, reshaped by ADR-0058)

A hand-rolled static page behind nginx at [games.manamesh.org](https://games.manamesh.org) —
the friend-facing self-serve surface of the games platform: live per-server status, player
names, per-pod load, Start/Stop buttons. OliveTin was retired by ADR-0058 (`site/` is the
whole UI: a handful of static files, no build step, no upstream, no update lane).

- **Zero privileges here**: the page's `/api/*` calls hit an explicit two-route nginx
  allowlist that proxies to the games-control daemon (msa2 wt0 `:8720`) — the status list
  and the start/stop verbs, nothing else (`/v1/reap` is unreachable from browsers). nginx
  injects the bearer `GAMES_TOKEN` server-side (`config/games-token.part.template`,
  envsubst-rendered by the stock image entrypoint), so the browser never holds a
  credential. No docker socket, no host mounts; the pod's sidecar carries
  `srv_acc_gamesctl` for that one hop.
- **Auth = the mesh** (`acc_games`, posture-checked): no app-level users. Anyone in the group
  can start *and* stop — stops are always graceful saves; misuse is a social problem in a
  five-person friend group (ADR-0045).
- **Status is live**: the page polls `/api/servers` every 6 s and patches the DOM in place —
  a click flips the tile to `starting`/`stopping` optimistically and the next poll confirms.
  The daemon's **60 s per-server action cooldown** (429) still backstops spam-clicks, but the
  page mirrors it client-side (disabled button + countdown), so a well-behaved tab never
  even sends the doomed request. Same for the one-Foundry-license rule: the daemon 409s, the
  page pre-blocks with a "stop the other world first" note.
- **Per-pod load**: each row carries a `resources` block — the game's **app** container's
  cpu and memory measured against **its own cgroup ceiling** (`docker stats` + the
  `HostConfig` limits, sampled by a background thread in the daemon so the 6 s poll never
  pays the ~2 s that `docker stats --no-stream` costs). See §design for why the ceiling is
  the denominator and what `uncapped` means.
- **Deliberately unprobed by Gatus** (the daemon is probed instead): keeps the off-mode flip
  (`manamesh.games.enable = false`) a one-line PR with zero alert churn (ADR-0045).
- **Secrets**: `app/games/secrets.yaml` — `games_nb_setup_key` (sidecar) + `games_control_token`
  raw (daemon + the nginx header render) and `games_control_token_b64` (the reaper flow's
  Kestra copy). The token must stay free of literal `$` (nginx would expand it).
- Backup-exempt: fully git-reconstructible (config-only, no state).

## §design — the same instrument as the wall panel

This page is framed inside the hub at `hub.manamesh.org/games.html` **and** opened
standalone by friends on their own machines, so it belongs to the panel's language while
carrying none of its chrome. `app/hub/README.md` §design is the canon; the three rules that
bind here:

| rule | how it lands on this page |
| --- | --- |
| **ring = a fraction of capacity**, and a full ring is always bad | the only rings are a pod's cpu and memory against **its own cgroup ceiling**. Players are numerals, never a ring — a busy server is not an alarm. |
| **hue = severity** | ink → `--warn` ≥ 70 % → `--alarm` ≥ 90 % → full + red ≥ 100 %. Nothing else is coloured: the four per-game accent hues the old build carried are gone, and so is the browser-default blue on links. |
| **motion = activity** | a running server's dot pulses. Nothing else moves — the shimmer skeleton went with the redesign, because a loading animation is decoration. |

**A server's state is not a colour.** "Running" is not healthier than "stopped" — every
server here is on-demand and the reaper puts them back — so state reads as brightness plus
that pulse, and the only hue on the page comes from a pod pressing against its ceiling.

**The band is the load read, the cards are the control read.** Only *running* servers get a
dialset in the band, so the ordinary all-stopped estate shows a calm verdict line instead of
eight empty rings; the cards below list every *offered* server, always, because that is
where you press Start. A stopped card carries **last played** rather than a column of
em-dashes.

⭐⭐ That date comes from the **journal**, not from systemd, and the reason is a trap worth
remembering. `systemctl show -p InactiveEnterTimestamp` is the obvious source and returns
**empty** for these units: the game pods are `Type=oneshot` + `RemainAfterExit=yes` on the
default `CollectMode=inactive`, so once one goes inactive systemd garbage-collects its
*runtime* state — `InvocationID` and every timestamp come back blank while `LoadState`
still says `loaded`. A unit that a `.timer` holds a reference to keeps its timestamps,
which is exactly why the systemd idiom verifies fine against `hoststats.service` and then
ships a permanently empty field for the units that needed it. `journalctl -u <unit> -n 1
-o json` costs ~5 ms, is bounded with `--since` so a never-run server does not walk 4 GB of
journal, and — because journald is persistent here — survives a reboot, which the systemd
read never could have.

**Why the cgroup ceiling is the denominator.** `docker stats` reports CPU in cores, not as a
fraction of anything. Dividing by the pod's declared `cpus:`/`mem_limit:` is what makes a
closed ring mean *throttled* or *about to be OOM-killed* — the only thing a closed ring is
allowed to mean. Where a compose file declares no limit, the box itself is the real ceiling
and the caption says **`uncapped`**, because a 1 %-of-32-cores sliver would otherwise imply
a budget the container never had. Today only minecraft is capped on both axes (`cpus: "8.0"`,
`mem_limit: 12g`) and factorio on memory (`4g`); adding a limit to any pod sharpens its dial
automatically, with no change here.

**Typography is duplicated on purpose.** `site/fonts/` carries the same five IBM Plex
subsets as the hub (~86 KB, OFL 1.1 — `fonts/LICENSE.txt`), and `site/app.css` its own copy
of the tokens and the dial. The ADR-0058 mold has no build step and no shared asset
pipeline, so these are *siblings to keep in step by hand*, not one file included twice.
⭐ The pod CSP must carry **`font-src 'self'`** or `default-src 'none'` blocks all five
silently and the page falls back to DejaVu — it still renders, it just stops looking like
the instrument it belongs to.

⭐ The page runs its own **ETag self-reload**. The wall renders it in an iframe nobody ever
reloads, and the hub only reloads itself when *its* `index.html` changes — which a
games-only PR does not touch. It also hides the parked cursor for itself, for the same
reason: an iframe is a separate document and the hub's rule cannot reach into it.

### rebuilding the preview

Verify the way production runs it — real API shapes, real CSP. A tiny python server over
`site/` with fixture `/api/servers` payloads and the CSP **lifted verbatim out of
`config/nginx.conf`** (never retyped: a preview more permissive than the pod is how the hub
shipped two broken pages), then headless `brave --headless=new --screenshot` at 1770×930
(the wall's framed viewport) and at phone width. Scenarios worth keeping: *quiet* (the
normal state), *live*, and *stress* — a pod over its quota, one near its memory limit, a
server whose RCON has not answered yet, and the Foundry license pre-block.

<!-- graph:begin -->
## Estate graph

- Components: [factorio](../factorio/README.md), [minecraft](../minecraft/README.md)
<!-- graph:end -->
