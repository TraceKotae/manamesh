# app/games — the games dashboard (ADR-0045, reshaped by ADR-0058)

A hand-rolled static page behind nginx at [games.manamesh.org](https://games.manamesh.org) —
the friend-facing self-serve surface of the games platform: live per-server status + player
names, Start/Stop buttons. OliveTin was retired by ADR-0058 (`site/` is the whole UI: four
static files, no build step, no upstream, no update lane).

- **Zero privileges here**: the page's `/api/*` calls hit an explicit two-route nginx
  allowlist that proxies to the games-control daemon (msa2 wt0 `:8720`) — the status list
  and the start/stop verbs, nothing else (`/v1/reap` and `/v1/entities` are unreachable from
  browsers). nginx injects the bearer `GAMES_TOKEN` server-side
  (`config/games-token.part.template`, envsubst-rendered by the stock image entrypoint), so
  the browser never holds a credential. No docker socket, no host mounts; the pod's sidecar
  carries `srv_acc_gamesctl` for that one hop.
- **Auth = the mesh** (`acc_games`, posture-checked): no app-level users. Anyone in the group
  can start *and* stop — stops are always graceful saves; misuse is a social problem in a
  five-person friend group (ADR-0045).
- **Status is live**: the page polls `/api/servers` every 6 s and patches the DOM in place —
  a click flips the tile to `starting`/`stopping` optimistically and the next poll confirms.
  The daemon's **60 s per-server action cooldown** (429) still backstops spam-clicks, but the
  page mirrors it client-side (disabled button + countdown), so a well-behaved tab never
  even sends the doomed request. Same for the one-Foundry-license rule: the daemon 409s, the
  page pre-blocks with a "stop the other world first" note.
- **Deliberately unprobed by Gatus** (the daemon is probed instead): keeps the off-mode flip
  (`manamesh.games.enable = false`) a one-line PR with zero alert churn (ADR-0045).
- **Secrets**: `app/games/secrets.yaml` — `games_nb_setup_key` (sidecar) + `games_control_token`
  raw (daemon + the nginx header render) and `games_control_token_b64` (the reaper flow's
  Kestra copy). The token must stay free of literal `$` (nginx would expand it).
- Backup-exempt: fully git-reconstructible (config-only, no state).
