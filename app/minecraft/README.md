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
chosen mods, tiers, pins, and supply-chain rules live in `docs/minecraft-mod-wishlist.md`
(v1 final + the 2026-07-03 verification sweep + the 2026-07-05 post-launch sweep).

- **Server**: itzg runs packwiz-installer against the bind-mounted manifest at every start —
  hash-verified downloads from official sources (Modrinth CDN; CurseForge API for Twilight
  Forest), no-op when unchanged. A merged pack PR = the server updates on next start.
- **Clients**: friends' launchers run the same installer as a Prism pre-launch hook against
  `https://games.manamesh.org/pack/` (the games pod's nginx serving this same directory) — every
  launch self-syncs, so server/client version skew is structurally impossible. The full ritual
  (mesh grant → Prism → whitelist → join): **`docs/minecraft-onboarding.md`**.
- **Star pins are exact and coupled** (from the jars' own dependency ranges): Create **6.0.10**,
  Sable **2.0.3**, Aeronautics **1.3.0** — don't bump one alone. All three are `pin = true` so a
  stray `packwiz update all` can't move them. **Worldgen mods (Terralith/Tectonic) are pinned for
  the world's lifetime** — updating them after world creation seams chunk borders.
- Caveat: itzg's container-local `PACKWIZ_URL` is code-supported but **undocumented** (verified
  at first start). Fallback if an image bump breaks it: `packwiz modrinth export` →
  `MODRINTH_MODPACK=/pack-dist/manamesh.mrpack` + Twilight Forest via a pinned `MODS` url.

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
  tree still snapshots.
- **Graceful stop**: itzg issues rcon `stop` on SIGTERM → world save + clean exit;
  `stop_grace_period: 120s`. Every stop path (click, reaper, off-mode, deploy) goes through it.
- **RCON password**: sops `app/minecraft/secrets.yaml` (`minecraft_rcon_password`, group-read
  gid 846), mounted at `/run/rconpw`; games-control reads the same secret host-side.
- **Player counts / reaping**: games-control's `minecraft` flavor (`list` over RCON at the
  sidecar's docker-bridge IP) — shipped and unit-tested in cycle 1.
- **World recipe**: worldgen is locked at world creation (Terralith/Tectonic/structure mods
  present BEFORE the first real world — the assembly ladder in the wishlist doc). Regenerating =
  stop, move `/var/lib/games/minecraft/world` aside, start.
- **Version bumps**: the MC/NeoForge/pack trio and the image tag move by deliberate PR only —
  server and every friend's client must move together (itzg's `java21` variant matters: MC
  1.21.1 needs Java 21, and the image's `latest` is already Java 25).
