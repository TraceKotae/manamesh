# 45. On-demand game servers: manual-start pods, a games dashboard, and an idle reaper

- Status: Accepted (amended by 0052 — Foundry joins; 0058 — the dashboard is a hand-rolled
  static page now, OliveTin retired)
- Date: 2026-07-02
- Accepted: 2026-07-03 — cycles 1 + 3 built and every gate exercised live (dashboard
  start/join/stop, deny-test, reaper soak, backup both-states + off-mode, the off-mode drill);
  Minecraft remains cycle 2 by design and rides this decision unchanged.
- Amended: 2026-07-23 — ADR-0052: the platform gained **Foundry** (two world tiles) and three
  generic capabilities built for it: an HTTP-status player flavor beside RCON, per-game
  `idle_minutes` overrides in the daemon allowlist (the flow body stays the platform default),
  and runtime start-exclusion (`exclusive_with` → 409; the wake-on-connect alternative note
  gains its Foundry analogue there).
- Amended: 2026-08-30 — **the dashboard pod becomes a lane-1 container** ([[service-shape-migrate-games]],
  ADR-0080): the same peer (identity seeded from the pod's volume), the same door (`acc_games` →
  `scar_games:443`), the same two-route `/api` allow-list to games-control — nginx as `services.nginx`
  inside an nspawn netns instead of an image beside a sidecar. The container hangs off
  `manamesh.games.enable` exactly as the pods do, so the off-mode reclaim keeps its one-line shape
  and its zero-alert property (the dashboard stays unprobed; the daemon's `/healthz` is the probed
  surface). The bearer reaches nginx as a sops template rendered *inside* the container; the daemon
  and the reaper keep their host-side copy — encrypted twice, for good. The pack is served from the
  store and still moves only by deliberate PR.
- Deciders: Daniel
- Anchors: 0003/0007 (the pod + whole-stack lifecycle this leans on), 0016 (whose
  declarative-only-toggles stance and pod-variant table this amends), 0013 (the grants, with one
  deliberate deviation), 0041 (Kestra — the reaper's engine), 0033 (Gatus/ntfy — deliberate
  non-probing + reaper visibility), 0011 (backup wrapper amendment), 0028 (the raw-port precedent),
  0014 (data placement)

## Context

Daniel wants to host game servers for the friend group (~5 players): **Factorio** and **modded
Minecraft** (Create Aeronautics + 2–3 large mods), both built now. Four requirements:

1. A **dashboard** listing the servers, where **friends self-serve** — start (and stop) with a
   click, no Daniel in the loop.
2. An **hourly idle check**: a running server with no players is shut down gracefully.
3. A declarative **"no servers, no dashboard, I need the resources"** mode — one flip reclaims
   everything.
4. **Containment**: nothing escapes a game pod onto msa2 — modded Minecraft in particular runs
   arbitrary third-party JVM bytecode (the mod ecosystem has real supply-chain incident history);
   Factorio mods are sandboxed Lua, a much lower risk class.

Capacity is a non-issue (measured 2026-07-02: msa2 = 16-core Ryzen 9 9955HX, 91 GiB RAM with
~72 GiB available, 1.6 TB NVMe free; modded MC needs ~8 GiB heap). Two estate facts shape the
design instead:

- **ADR-0016 is explicitly declarative-only**: "no runtime start/stop, so git is always the truth"
  (the Foundry world flip is a PR). A dashboard button and an idle reaper are, by definition,
  runtime start/stop. This ADR has to draw that line honestly rather than smuggle it in.
- Games are the estate's first **human-facing raw-protocol** services (UDP 34197 / TCP 25565 — not
  HTTP, nothing for nginx to terminate; the closest precedent is LiveKit's raw UDP-7882 media port,
  ADR-0028). Transport encryption is the mesh itself: game traffic rides WireGuard end-to-end, the
  same argument that admitted NFS-over-mesh (ADR-0014).

## Decision

Build the game platform as **two tiers of state** plus five components: per-game manual-start
pods, a `games-control` host daemon, an OliveTin dashboard pod, an hourly Kestra reaper, and one
`acc_games` grant.

### The two-tier state model (amends ADR-0016)

- **Declarative tier — the capability.** A master switch `manamesh.games.enable` in
  `hosts/msa2/services.nix` gates the dashboard pod and every game pod. Off → the units leave the
  config, the switch downs the stacks (the existing removed-unit semantics), and msa2 reclaims
  everything within one deploy cycle. **Git stays the truth for what is *offered***: which games
  exist, their versions/mods/resources, who may reach them, and whether gaming is currently
  offered at all. This is requirement 3, and it is the one-line PR.
- **Runtime tier — what is running right now.** A new `service-pod.nix` option
  **`autoStart = false`**: the unit exists but is not `wantedBy multi-user.target`; nothing starts
  it but a human (dashboard) or stops it but a human or the reaper. A stopped game server is the
  **desired idle state, not drift** (ADR-0018's posture is untouched: activation never starts
  these units, so the deploy health gate and rollback logic never see them). The class is
  **bounded to game pods** — every other service remains declarative-only.

### Game pods: one pod per game (decided over one-pod-for-all-games)

`app/factorio/` and `app/minecraft/`, each the standard shape minus nginx — **app + sidecar**, a
new row in ADR-0016's variant table: *human-facing raw-protocol* (no nginx, `acc_` grant, DNS
name). Per game:

- **Factorio** — `factoriotools/factorio`, **exact stable version pin**: multiplayer requires
  server == client and friends' Steam clients auto-update, so a Factorio Renovate bump is a
  merge-promptly PR. UDP 34197. Sim auto-pauses when empty; mods sync to joining clients
  automatically (near-zero client friction). ~1–2 GiB.
- **Minecraft** — `itzg/minecraft-server`, the modpack **pinned by env** (Modrinth-hosted
  preferred — keyless; a CurseForge-hosted pack adds `CF_API_KEY` to `app/minecraft/secrets.yaml`),
  loader as the pack dictates. TCP 25565. `MEMORY=8G` heap in a ~12 GiB `mem_limit`;
  `online-mode=true` plus a **declarative whitelist** (five usernames in compose env — non-secret)
  as defense-in-depth behind the mesh ACL. Updates are deliberate everyone-updates-the-pack
  events, never Renovate-driven.
- **Saves on msa2 NVMe** (`/var/lib/games/<svc>`): MC region files and Factorio's save/autosave
  churn are database-class I/O — ADR-0014's no-DB-on-NFS rule prevails (the Foundry-worlds
  precedent), and `/tank` is NFS-over-mesh besides.
- **Graceful stop is the images' SIGTERM path** (Factorio saves on TERM; itzg issues rcon `stop`),
  given room to finish: compose `stop_grace_period` (120 s for MC) + matching unit
  `TimeoutStopSec`. Every stop — click, reaper, off-mode flip, deploy — goes through it.
- **Cold-start correctness**: every start is a friend-initiated cold start, so the app container
  gates on the sidecar's peered-healthy check (the #259 lesson — a game that boots before its
  sidecar peers is deaf exactly when someone is waiting to join).
- **Hardening profile** (containment, part 1 — new only in being systematic): non-root app user,
  `cap_drop: [ALL]`, `no-new-privileges`, read-only rootfs where the image tolerates it with
  scoped writable mounts, `pids_limit`, and the estate-idiom `mem_limit`/`cpus` so a runaway JVM
  GC can never starve GitLab/Nextcloud. The sidecar keeps `NET_ADMIN`+TUN per ADR-0003 — that is
  NetBird's code, identical to every pod on the estate.
- **gVisor probe gate** (containment, part 2): the Minecraft pod — the one actually-untrusted
  workload — targets **`runtime: runsc`** (per-container; no estate-wide change). The MC cycle
  benchmarks the pack under gVisor's syscall interception; an unacceptable tax drops that pod to
  the hardened-runc profile above — a settings change within this decision, not an amendment.
  Factorio ships on runc from the start (sandboxed-Lua risk class).

What containment gets **free from the existing architecture** (worth stating because it is most
of the win): mesh lateral movement is already zero — default-deny plus `scar_*` groups being
destination-only means a compromised game pod cannot *initiate* to any mesh peer: not another
service, not the hosts, not even `games-control` (only the dashboard and Kestra sidecars hold
that grant). RCON is never a mesh listener (see the daemon). Compose-project bridge networks are
mutually isolated by Docker; game pods mount nothing but their own save dir; no docker socket
comes anywhere near them. The honest residual is a kernel 0-day from an unprivileged, cap-dropped,
seccomp'd process — the floor for root-docker containers, and what the gVisor gate addresses for
the pod that warrants it.

### `games-control`: the one privileged surface (new host daemon)

`hosts/msa2/games-control.nix` (the `health-publisher.nix`/`recording-ingest.nix` idiom): a small
daemon bound to msa2's **wt0 mesh IP only** (tcp/8720; final port confirmed free at build),
bearer-token-authed (sops), exposing exactly five verbs over an **allowlist of the declared game
units**: `list / status / players / start / stop` — `systemctl start|stop manamesh-pod-<game>`
plus player counts via **local `docker exec` RCON**, so RCON credentials and ports never touch
the mesh. Both runtime-tier actors consume it: the dashboard's buttons and the reaper. Grant:
`srv_acc_gamesctl → host_msa2 tcp [8720]`, sources = the dashboard and kestra sidecars — nothing
else, and no pod ever holds `hosts:22` or a docker socket for this.

The daemon **stays up in off-mode** (a few MB), answering `list` with "disabled/empty" — which is
what keeps off-mode a zero-churn one-liner (see observability).

### The dashboard: an OliveTin pod

`app/games/` — **OliveTin** (upstream image; actions and status are YAML — declarative,
estate-native) + nginx (TLS) + sidecar, at **`games.manamesh.org`**, granted to `acc_games`. Its
actions call the daemon's verbs; OliveTin entities poll `list`/`players` to render per-server
state and player counts (fallback if entities disappoint in practice: status as a button's command
output — cosmetic, not architectural). No app-level auth: the mesh ACL is the gate (the
dndlog/status precedent). Friends can start **and stop** — a stop is always a graceful save, and
misuse is a social problem in a five-person group, not a technical one.

### The idle reaper: an hourly Kestra flow

The estate's second `Schedule` trigger (ADR-0041/0044): hourly, `list` the running servers via the
daemon, fetch `players`, and **stop a server on its second consecutive empty check** (one check is
a dinner break; two is idle — effective window 1–2 h), skipping anything with uptime under 15
minutes (freshly started, friends still launching). The consecutive-empty state lives in Kestra KV
or daemon-side idle timestamps (picked at build). Every auto-stop posts one **ntfy** line
("factorio stopped after ~1 h empty" — ADR-0033). The reaper **fails open**: Kestra down means
servers idle until stopped by hand, and Gatus already watches Kestra itself.

### Access, DNS, secrets, backups, observability

- **One `acc_games` group** — a deliberate, recorded deviation from ADR-0013's per-target
  convention: gaming is one audience and one grant, and friends' peers get re-keyed once, not per
  game. Policies per the convention: `acc_games_tcp` (dashboard 443 + minecraft 25565),
  `acc_games_udp` (factorio 34197). Port/destination bundling within a policy means e.g. 25565
  is nominally open toward the dashboard sidecar, which doesn't listen there — harmless,
  commented in the tofu. DNS: `games.` / `factorio.` / `minecraft.manamesh.org` → the sidecars.
- **Secrets** (ADR-0009): RCON passwords in `app/<svc>/secrets.yaml` (the existing rule;
  encrypt-only, no YubiKey touch); the daemon token in `secrets/games-control.yaml`, rendered to
  the daemon, the dashboard pod env, and a Kestra `SECRET_*` (the taskmesh path).
- **Backups** (amends ADR-0011's wrapper): nightly Kopia of `/var/lib/games/<svc>` — with the
  per-service wrapper taught to **restore prior state** (stop → snapshot → start-only-if-it-was
  -running). Game servers are usually already stopped at 03:xx thanks to the reaper, so the
  common path is a cold snapshot; the fix prevents the backup window from resurrecting servers
  the reaper or off-mode deliberately stopped.
- **Observability** (ADR-0033): Gatus probes **the daemon only**. The dashboard and game pods are
  **deliberately unprobed** — game pods are an expected-down class, and not probing the dashboard
  is what makes the off-mode flip a single `services.nix` line with zero alert churn and no
  `control/rpi5/gatus/config.yaml` edit. Accepted blind spot: a crashed dashboard is discovered
  by a friend, not an alert — it is a low-criticality convenience UI whose backing daemon *is*
  monitored. The reaper's ntfy lines are the visibility for autonomous stops.

### Rollout

- **Cycle 1 — substrate + Factorio**: `autoStart` module option, `games.enable` master switch,
  `games-control`, tofu (groups/policies/DNS), the dashboard, the hardened Factorio pod.
  **Gate**: a friend-tier peer opens `games.manamesh.org`, starts Factorio, joins over the mesh,
  stops it.
- **Cycle 2 — Minecraft**: the pack pinned and sized, whitelist, the gVisor probe + verdict,
  client-side onboarding note. **Gate**: 2+ players on the pack over the mesh.
- **Cycle 3 — lifecycle automation**: the reaper flow + ntfy, the Kopia job + wrapper fix, an
  off-mode drill. **Gate**: one observed real idle auto-stop, plus the off-mode round-trip
  (flip off → everything down, zero alerts → flip on).

Cycles 2 and 3 ride cycle 1's substrate and can land in either order.

## Consequences

- The estate gains a **bounded runtime-state class**: git tells you a game is *offered*, not
  whether it is *up right now* — that is the feature, and the boundary (only `autoStart = false`
  pods, only games) is explicit. The corollary: the deploy health gate never validates that a
  manual-start pod can actually start — a broken compose surfaces at click time, not deploy time.
  Mitigated by the cycle gates and by `restartTriggers` still applying (a changed game pod that is
  *running* gets bounced at switch — which also means a mid-session deploy of that game's folder
  interrupts play; merges are deliberate and timeable).
- **`games-control` is a new privileged host surface** (systemctl + docker exec by construction).
  Contained by: five verbs, a static unit allowlist, wt0-only binding, a sops token, and a mesh
  policy naming exactly two source sidecars.
- The one-`acc_games` choice trades ADR-0013's per-target granularity for one-grant simplicity;
  splitting later (per-game groups) is additive tofu, not a rename.
- Friends' game traffic may ride NetBird relays (per-peer; both games are co-op latency-tolerant)
  — check `netbird status` before blaming a game for lag.
- Minecraft's real friction is client-side: friends need the matching modpack in a launcher;
  Factorio's is zero (server-driven mod sync). The MC cycle ships an onboarding note.
- The reaper fails open (resources burn until a manual stop), never closed — it can stop servers,
  never start them.
- Marginal estate cost: two upstream-image pods + one dashboard pod (three sidecars/peers), one
  host daemon, one flow, one group + three policies, no custom images, no pin-bot entries.
- On acceptance, ADR-0016 gets its amendment notes (the variant-table row; the runtime-tier
  carve-out to "declarative-only toggles") and ADR-0011's wrapper section the restore-prior-state
  note.

## Alternatives considered

- **Game-panel software (Pterodactyl/Pelican, PufferPanel, Crafty)** — purpose-built dashboards,
  but each is an imperative control plane with its own users/DB that provisions and manages
  containers itself: servers would be born in a panel UI, not in git, fighting ADR-0016/0018
  head-on. OliveTin is dumb on purpose — buttons over an API we control, config in YAML.
- **One pod, all games inside** ("serving games" as the service) — floated and rejected, with
  containment as the deciding argument: one pod = one netns = one mesh identity, putting modded-MC
  bytecode on localhost next to Factorio's RCON, and making a compromise of one game a compromise
  of "games". It also collides with ADR-0003's whole-stack-only lifecycle (per-game start/stop
  would be exactly the forbidden per-container surgery; as separate pods it is a clean
  whole-stack `systemctl` op), couples `restartTriggers` (a Factorio bump bounces the MC world),
  and kills per-game reaping. The "games is one thing" feeling lives in the shared layers instead:
  one master switch, one grant, one dashboard, one daemon.
- **OliveTin as a host service instead of a pod** — fewer moving parts (sudo instead of a daemon
  hop), but it puts a friend-facing UI on msa2's host peer identity, outside the TLS-in-pod and
  per-service-peer conventions; and the daemon is needed for the reaper regardless.
- **Wake-on-connect (lazymc-style proxy)** — elegant for Minecraft, but MC-only (Factorio has no
  mature equivalent), and it hides server state where a dashboard displays it. Could be added in
  front of MC later without touching this design.
- **Image-native idle stop (itzg `AUTOSTOP`/`AUTOPAUSE`)** — per-image, non-uniform, invisible to
  the estate (no ntfy, no shared policy), and Factorio has no equivalent; one observable Kestra
  mechanism covers every current and future game.
- **Kestra's UI as the dashboard** — friends in Kestra means friends in the estate's whole
  orchestration surface; rejected outright.
- **Docker socket mounted into the dashboard pod** — root-equivalent on msa2 inside a
  friend-facing pod; rejected outright (hence the daemon).
- **gVisor unconditionally / not at all** — unconditional runsc taxes a heavy modded JVM before
  knowing the cost and adds machinery Factorio doesn't warrant; skipping it entirely leaves the
  actually-untrusted workload on the shared-kernel floor. The probe gate buys the decision with
  data.
- **Staying fully declarative (a PR per play session)** — the status-quo answer; friction kills
  self-serve (friends can't merge PRs) and an idle reaper committing to git hourly is noise, not
  truth.

## Amendment (2026-07-03): reaper cadence — 10-minute flat, 20-minute idle threshold

Built in cycle 3 with two deltas from the Decision, both Daniel's (faster shutdowns) with one
simplification (Claude's):

- **Cadence**: Daniel proposed hourly-while-offline / 10-min-while-running. Implemented as **one
  flat 10-minute tick** (`games-reaper.yaml`, `*/10 * * * *`) — probing a *stopped* server costs
  a single `systemctl is-active` (no RCON, no game process), so the dual cadence bought nothing
  but a state machine. Effective shutdown latency: a server empty for **≥ 20 minutes** is stopped
  (20–30 min after the last player leaves, vs the Decision's 1–2 h). The 15-minute startup grace
  and the fail-safe rules stand (unknown player count = occupied; the reaper only ever stops).
- **Where the logic lives**: the Decision said "daemon dumb, policy in Kestra" — amended to
  **thresholds in the flow, evaluation in the daemon** (`POST /v1/reap`, unit-tested; idle timers
  in daemon memory, so a daemon restart costs one extra cycle). Reason: the ADR-0041 exec sandbox
  is off-mesh, so Kestra-side logic means worker-Pebble YAML — untestable — while the daemon's
  suite gates via `games-control-tests`. The flow keeps the schedule, the thresholds
  (`idle_minutes`/`grace_minutes` in its request body) and the ntfy announcement — one push per
  reap that actually stopped something (`srv_acc_ntfy`, the machine-publish analogue of the Pi's
  monitor grant).
