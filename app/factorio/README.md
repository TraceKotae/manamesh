---
part-of: [games]
---

# app/factorio — Factorio dedicated server (ADR-0045)

The games platform's PoC game: **Space Age from day one** (joining players need the DLC),
**vanilla** (mods later by PR into `/var/lib/games/factorio/mods/`), **mesh-only** (never
announced; `acc_games` is the door — no game password, no factorio.com verification).

- **Manual-start** (`autoStart = false`): start/stop from [games.manamesh.org](https://games.manamesh.org)
  (OliveTin → games-control → systemctl); the reaper (`games-reaper.yaml`, 10-min ticks) stops it
  once it has been empty ≥ 20 min — you get an ntfy push when it does.
  The master switch `manamesh.games.enable = false` reclaims everything (ADR-0045 off-mode).
- **Version pin is exact** (`2.0.77`): multiplayer requires server == client and friends' Steam
  clients auto-update → **bump the pinned `stable-*` tag promptly** when stable moves (manual
  until the one-press update job lands — ADR-0073).
- **Admins**: `config/server-adminlist.json` — declarative. Currently empty pending Daniel's
  factorio username (admin can also be granted live via games-control-less console, but the
  file is the truth; put the name in and redeploy).
- **RCON** (tcp 27015): pod-netns only, in **no** mesh policy; games-control reads player counts
  host-locally via the docker-bridge IP. Password: sops `app/factorio/secrets.yaml`
  (`factorio_rcon_password`), mounted as the image's `/factorio/config/rconpw`.
- **State**: `/var/lib/games/factorio` on msa2 NVMe (saves are DB-class churn — ADR-0014), owned
  `845:845` (the image's `factorio` user; the app container runs non-root with all caps dropped).
- **Backup**: nightly Kopia snapshot of the whole tree at 03:12 UTC (`modules/backup-jobs.nix`).
  The wrapper restores PRIOR state — usually the tree is cold (the reaper emptied the evening)
  and nothing stops or starts; a live late-night session is briefly stopped and restarted; a
  deliberately-stopped or off-mode-absent server is never resurrected.
- **Graceful stop**: SIGTERM saves and exits; `stop_grace_period: 90s`. Every stop path (click,
  reaper, off-mode flip, deploy restart) goes through it.

First boot generates a fresh Space Age map with default map-gen settings. Regenerating the world
= stop, move `/var/lib/games/factorio/saves/` aside, start.
