---
part-of: [games]
---

# app/minecraft — modded Minecraft server (ADR-0045 cycle 2)

The games platform's second game: **Create Aeronautics** on MC 1.21.1 / NeoForge, **mesh-only**
(`acc_games` is the door — `minecraft.manamesh.org:25565`), **manual-start** from
[games.manamesh.org](https://games.manamesh.org), reaped when empty ≥ 20 min, reclaimed by the
`manamesh.games.enable = false` off-mode flip.

This pod is the estate's **one actually-untrusted workload**: the pack is third-party JVM
bytecode, and the mod ecosystem has real supply-chain incident history (fractureiser, 2023 —
malware shipped through legitimate hosting). Factorio's mods are sandboxed Lua; these are not.
Hence the layer table below — the deepest hardening on the estate, per ADR-0045's containment
requirement ("nothing escapes a game pod onto msa2").

## The pack (pack-as-code)

`./pack/` is a **packwiz manifest**: `pack.toml` (MC 1.21.1 + NeoForge 21.1.235) plus one small
TOML per mod pinning its source project, **exact version, and sha512**. No jars in git. The
chosen mods, tiers, pins, and supply-chain rules live in `mod-wishlist.md`
(v1 final + the 2026-07-03 verification sweep + the 2026-07-05 post-launch sweep).

- **Server**: itzg runs packwiz-installer against the bind-mounted manifest at every start —
  hash-verified downloads from official sources (Modrinth CDN; CurseForge API for Twilight
  Forest), no-op when unchanged. A merged pack PR = the server updates on next start.
- **Clients**: friends' launchers run the same installer as a Prism pre-launch hook against
  `https://games.manamesh.org/pack/` (the games pod's nginx serving this same directory) — every
  launch self-syncs, so server/client version skew is structurally impossible. The full ritual
  (mesh grant → Prism → whitelist → join): **`onboarding.md`**.
- **Star pins are exact and coupled** (from the jars' own dependency ranges): Create **6.0.10**,
  Sable **2.0.3**, Aeronautics **1.3.0** — don't bump one alone. All three are `pin = true` so a
  stray `packwiz update all` can't move them. **Worldgen mods (Terralith/Tectonic) are pinned for
  the world's lifetime** — updating them after world creation seams chunk borders.
- Caveat: itzg's container-local `PACKWIZ_URL` is code-supported but **undocumented** (verified
  at first start). Fallback if an image bump breaks it: `packwiz modrinth export` →
  `MODRINTH_MODPACK=/pack-dist/manamesh.mrpack` + Twilight Forest via a pinned `MODS` url.
- **Shaders (pack 0.13.0) are pure client-side opt-in**: Sodium + Iris as `side=client`
  optionals (default OFF — installer checkbox per player) + three DH-aware shaderpacks in
  `shaderpacks/`. The server never installs any of it. Sodium/Iris are `pin = true` and
  **coupled to Sable** (Sable 2.0.3 hard-requires Sodium ≥ 0.8.12-alpha.2 → beta channel is
  forced; move in lockstep, wishlist "Shaders tier" has the full record + off-switch ladder).

## Hardening layers

| Layer | What | Why it holds |
|---|---|---|
| **L0 supply chain** | official-author uploads only (enforced: Steam 'n' Rails, Destroy, the horror tier all rejected on it); every mod sha512-pinned in git; updates by PR only; the never-add list (ScalableLux/Radium/Palladium) | the actual first line — verified live 2026-07-03, re-verified by packwiz at every install |
| **L1 runtime** | non-root `846:846` (compose `user:` — itzg's root-side setup never runs), `cap_drop: ALL`, `no-new-privileges`, `pids_limit 512`, `mem_limit 12g`, `cpus 8` | a compromised mod is an unprivileged, cap-less process that can't starve the estate |
| **L2 gVisor** | `runtime: runsc` with **hostinet** (`--network=host` runtimeArgs, registered by #432) — **ADOPTED 2026-07-03, bench PASSED**: loaded avg mspt 2.4 ms vs runc 2.0 ms (1.2×; criteria ≤ 25 ms absolute and ≤ 1.3×), 256-chunk forceload 4 s both (1.0×; ≤ 1.5×), boot 3.04 s vs 2.89 s, save flush 1 s both, runsc P99 tick 6.3 ms vs runc 9.7 ms | syscall interception above the shared-kernel floor. ⭐ default runsc netstack is INCOMPATIBLE with the sidecar pattern: it *steals* the netns's IPs at sandbox boot and scrapes interfaces exactly once (wt0 arrives later) — hostinet keeps the netns's kernel stack. Fallback: revert the one `runtime:` line in compose → the hardened-runc floor (a settings change within ADR-0045, recorded here). |
| **L3 network** | 25565 mesh-only (`acc_games`); RCON 25575 in **no** mesh policy (host-local reads); mesh lateral movement zero by construction (`scar_*` destination-only); egress accepted for exactly three purposes: mod CDN at install, Mojang session auth (`online-mode`), BlueMap's one-time vanilla-texture fetch (piston-meta.mojang.com) | the pod can serve friends and verify logins, and initiate nothing else on the mesh |
| **L4 game** | `online-mode=true` + declarative whitelist + `enforce-whitelist`; ops = TraceKotae only; `spawn-protection 0`; `allow-flight` (Aeronautics needs it); hard difficulty | real UUIDs behind the mesh ACL; a leaked username still isn't a login |
| **L5 blast radius** | own uid/gid (846), own data dir, own Kopia source (03:16), `autoStart=false` + reaper (offline-by-default = the smallest exposure window on the estate), off-mode master switch | even a full pod compromise is bounded to `/var/lib/games/minecraft` and usually isn't running |

## Operations

- **State**: `/var/lib/games/minecraft` on msa2 NVMe (region files are DB-class churn —
  ADR-0014), owned `846:846`.
- **Backup**: nightly Kopia at **03:16 UTC** (`modules/backup-jobs.nix`), restore-prior-state
  wrapper — a reaped/stopped server is never resurrected by the backup window; off-mode's frozen
  tree still snapshots. `DistantHorizons.sqlite*` (per-dimension LOD dbs — regenerable WAL-mode
  sqlite, multi-GB churn) is kopia-excluded per-source (`hosts/kopia/kopia.nix`).
- **Graceful stop**: itzg issues rcon `stop` on SIGTERM → world save + clean exit;
  `stop_grace_period: 120s`. Every stop path (click, reaper, off-mode, deploy) goes through it.
- **RCON password**: sops `app/minecraft/secrets.yaml` (`minecraft_rcon_password`, group-read
  gid 846), mounted at `/run/rconpw`; games-control reads the same secret host-side.
- **Player counts / reaping**: games-control's `minecraft` flavor (`list` over RCON at the
  sidecar's docker-bridge IP) — shipped and unit-tested in cycle 1.
- **World recipe**: worldgen is locked at world creation (Terralith/Tectonic/structure mods
  present BEFORE the first real world — the assembly ladder in the wishlist doc). Regenerating =
  stop, move `/var/lib/games/minecraft/world` aside, start.
- **Server-side Distant Horizons (pack 0.10.0)**: DH runs on BOTH sides — the server generates
  and streams LODs, so friends see real terrain nobody has explored. Same jar/pin both sides
  (protocol 15); **bump DH client+server atomically** (DH broke protocol 13→15 between minor
  lines); a missing/mismatched client degrades gracefully to vanilla view distance (chat
  notice). No new ports or mesh policy — LOD traffic rides the existing 25565 session's plugin
  channel. packwiz-installer's server (CLI) mode force-accepts `side=both` optionals, so DH's
  `[option]` block still only gates clients (audited: DH is the pack's only optional mod).
  - **Config** `/data/config/DistantHorizons.toml` (generated on first boot with the mod,
    846-owned, live-tunable via `/dh config` over rcon): `[common.worldGenerator]`
    `enableDistantGeneration=true`, `distantGeneratorMode="FEATURES"` (LOD-only — never persists
    vanilla chunks), `showGenerationProgress="LOG"`, `generationMaxChunkRadius=384` (~6.1k-block
    clamp — bounds DB size to single-digit GB); `[server]` `maxGenerationRequestDistance=512`,
    `maxSyncOnLoadRequestDistance=1024`, `playerBandwidthLimit=500` KB/s,
    `globalBandwidthLimit=2000` KB/s (protects the home line's upload).
  - **Pregen ritual** (once; repeat after big exploration pushes): (1) bump
    `app/kestra-flows/games-reaper.yaml` `idle_minutes` by PR for the window (the 2026-07-03
    Chunky-pregen precedent) — pregen has NO auto-resume and an empty server is reaped in
    20 min; (2) pre-set `mixin.bugfix.paper_chunk_patches=false` in
    `/data/config/modernfix-mixins.properties` (ModernFix #448, open, crashes DH pregen; the
    same fastutil NPE WITHOUT ModernFix = a corrupt LOD db → delete that dimension's
    `DistantHorizons.sqlite`, it regenerates); (3) start the server, then over rcon:
    `dh config common.threadPreset AGGRESSIVE` → `dh pregen start minecraft:overworld 0 0 384`
    (est. 1–4 h; progress via `dh pregen status` + the LOG lines) → same for
    `twilightforest:twilight_forest`; (4) the 03:16 backup stop interrupts a running pregen —
    re-issue after, finished LODs fast-forward; (5) revert the reaper PR,
    `dh config common.threadPreset BALANCED`.
  - **Status: overworld pregen DONE 2026-07-05** (radius 384, ~5.3 h at LOW_IMPACT on the live
    server, final LOD db 2.0 GB). **Twilight Forest deliberately skipped** (Daniel): DH's
    distant generator is per-dimension and fills LODs on demand around players — no ritual
    needed for secondary dimensions. Re-run the ritual only after huge exploration pushes.
  - **Chunky is NOT part of this** — FEATURES-mode pregen self-generates LODs, and the DH wiki
    discourages Chunky-driven LOD building (hole risk); disable DH if Chunky ever runs.
  - gVisor: no known sqlite blockers (single-process WAL; the shaded sqlite-jdbc extracts its
    native lib to /tmp, exec-capable in itzg — fine). Canary: DH's "slow WAL flush" warning in
    the server log.
- **Server datapack (recipes-as-code)**: `./datapacks/manamesh` is ro-mounted into
  `world/datapacks/` — Create-native recipe gap fills, currently ONE recipe: milling
  limestone → calcite (base Create makes limestone renewably: flowing lava + honey, verified
  in Create 1.21.1 `AllFluids.java`; the dead createzac mod's mechanic without the mod).
  Recipes live-sync to clients at login (zero client downloads; JEI lists them). ⚠ Any
  app/minecraft file change — datapack, README, compose, pack — is a pod-unit input
  (`dir = ../../app/minecraft` is one store path): a merged PR **bounces a RUNNING server**
  at deploy-apply; warn players / time the merge.
- **Day/night cycle (pack 0.14.0)**: Better Days stretches days to 2x vanilla, nights untouched.
  Config = `/var/lib/games/minecraft/config/betterdays-common.toml` (846-owned, **boot-time read
  — no hot reload**): `[time]` `speedMethod="RATIO"`, `daySpeed=0.5` (lower = longer; 0.333 = 3x),
  `nightSpeed=1.0`; `[sleep]` `enableSleepFeature=false` keeps vanilla bed-skip (the mod's own
  sleep system would replace it with acceleration voting). ⭐ NeoForge persists the day-speed in
  level data — if the mod is ever REMOVED, run `/neoforge day speed set default` once.
- **Version bumps**: the MC/NeoForge/pack trio and the image move by deliberate PR only —
  server and every friend's client must move together (itzg's `java21` variant matters: MC
  1.21.1 needs Java 21, and the image's `latest` is already Java 25). **`itzg/minecraft-server`
  gets no automated bumps of any kind** (decided 2026-07-05, restated 2026-09-02 — *"minecraft
  should NOT receive any automatic updates"*; the bot machinery itself was retired 2026-08-18 —
  ADR-0073) — no tag moves, no digest refreshes except by deliberate PR, and the press's recipe
  resolver ([[press-recipe-versions]]) lists this server as OUT, never as a customer. The
  sidecar image moves with the estate-wide netbird fleet; factorio, unlike minecraft, wants
  prompt stable-channel bumps (Steam moves its clients externally; ours are pack-pinned).
- **Where the image pin lives — `image.nix` beside this file** (since 2026-09-02,
  [[service-shape-migrate-minecraft]]; lane 2 as ADR-0080 designated): a `pullImage` recipe
  the pod docker-loads from the store at every start — compose reads `${MINECRAFT_IMAGE}`,
  `hosts/msa2/services.nix` puts the recipe on the pod's `images`. The migration changed the
  SHAPE only: the digest is the byte-identical one compose carried (every layer diff-ID and
  the whole config proven equal against msa2's pulled image before cutover), so it buys a
  declared, readable pin — not updates. The recipe header carries the decision above and the
  attended bump procedure (prefetch WITH the final name/tag, paste digest + hash, start from
  the dashboard, join with the matching pack — and snapshot the world BEFORE: a world a newer
  MC has already written does not open on the older one, so the generation rolls back and the
  world does not).
