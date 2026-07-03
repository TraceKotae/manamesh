# app/games — the games dashboard (ADR-0045)

OliveTin behind nginx at [games.manamesh.org](https://games.manamesh.org) — the friend-facing
self-serve surface of the games platform: per-server status + player counts, Start/Stop buttons.

- **Zero privileges here**: every button curls the games-control daemon (msa2 wt0 `:8720`,
  bearer `GAMES_TOKEN`) which accepts exactly five verbs over a static unit allowlist. No docker
  socket, no host mounts. The pod's sidecar carries `srv_acc_gamesctl` for that one hop.
- **Auth = the mesh** (`acc_games`, posture-checked): no app-level users. Anyone in the group can
  start *and* stop — stops are always graceful saves; misuse is a social problem in a
  five-person friend group (ADR-0045).
- **Status**: a 1-min OliveTin cron action polls `/v1/entities` (one JSON object per line — the
  OliveTin entity-file format; an array parses to zero entities) into the host-seeded entity file (in-place writes — a rename would kill the fsnotify watch), and
  every Start/Stop click re-triggers it, so the tile flips to `starting`/`stopping` immediately.
  `/v1/servers` stays the plain-array API (the cycle-3 reaper's surface).
- **Deliberately unprobed by Gatus** (the daemon is probed instead): keeps the off-mode flip
  (`manamesh.games.enable = false`) a one-line PR with zero alert churn (ADR-0045).
- **UI staleness stopgaps** (OliveTin #316 — entity changes don't push to open tabs): nginx
  injects a 30 s meta-refresh into the page, and the daemon enforces a **60 s per-server action
  cooldown** (429 → a red failed action reading "cooldown, retry in ~Ns") so impatient re-clicks
  get visible pushback instead of silent no-ops. Both removable when upstream live-updates.
- **Secrets**: `app/games/secrets.yaml` — `games_nb_setup_key` (sidecar) + `games_control_token`
  raw (daemon + dashboard) and `games_control_token_b64` (the reaper flow's Kestra copy).
- Backup-exempt: fully git-reconstructible (config-only; the entity file is a disposable cache).
