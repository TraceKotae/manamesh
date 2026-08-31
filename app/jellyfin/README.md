---
consumes: [ytqueue (files)]
---

# app/jellyfin — Jellyfin media server (lane 1, iGPU transcode declared)

Jellyfin (movies/TV) served mesh-only over the in-house wildcard TLS — since 2026-08-31 a
**lane-1 nspawn container** (`container.nix`, ADR-0080): jellyfin, nginx, the NetBird client
and resolved as four ordinary systemd units in one netns; no image, no sidecar, no digest.
The version is the package set's (`pkgs.jellyfin`) and **moves with the press**. Only nginx
is inbound on `wt0:443`; jellyfin binds `:8096` reachable from loopback only.

## Storage

- **Config / metadata / cache** — msa2 NVMe at `/var/lib/jellyfin`, bind-mounted at the
  SAME path (`/config`-era layout preserved: `dataDir=/var/lib/jellyfin/config`,
  `cacheDir=/var/lib/jellyfin/cache` — the pod's image env mapped 1:1, nothing ever
  copied). Owner uid 1200 on both sides (pinned in `container.nix` and
  `hosts/msa2/services.nix` tmpfiles — the lockstep rule). Config backed up nightly
  (`modules/backup-jobs.nix`; `hosts/msa2/backups.nix` stops/starts `container@jellyfin`
  around the snapshot); `/cache` is regenerable and excluded.
- **Media library** — the NAS `tank/media` dataset, bind-mounted **read-only** at `/media`
  through msa2's `/tank` automount. ⭐ The bind makes `container@jellyfin`
  **Requires=tank.mount** (auto-generated): starting the container mounts the tank; a
  deliberate `tank.mount` stop (nas maintenance) cleanly stops jellyfin with it and
  **nothing restarts it** — start it again after the maintenance (the storage-reboot
  rule, enforced by systemd; `services_jellyfin` on Gatus reds until then). The
  automount's idle-expiry was removed for exactly this reason
  (`hosts/msa2/storage.nix`). Not Kopia-backed (bulk + re-acquirable — the 2-disk ZFS
  mirror is its protection).

## Getting media in (Nextcloud "Media" external storage)

`tank/media` is also bind-mounted **read-write** into the nextcloud pod (`/mnt/media`) and
surfaced as the **"Media"** external storage — upload via Nextcloud (web / mobile / WebDAV,
as `daniel`) and the media-rescan doorbell (ADR-0064) tells Jellyfin. Dataset is `33:33
2775` (Nextcloud writes as uid 33; Jellyfin reads via the world-read bits, as uid 1200 over
the `:ro` mount). A large initial bulk import would be faster over SMB — a separate future
add.

## Hardware transcode (ADR-0039, ADR-0040 — declared, not clicked)

The container gets the host render node (`allowedDevices` renderD128 + the `/dev/dri`
bind — `container@` is DevicePolicy=closed) and the Mesa/VAAPI userspace inside
(`hardware.graphics.enable`); jellyfin runs non-root as uid 1200 with `render` (gid 303,
the static id on both sides). **The encoding config is nix-authored and forced**
(`forceEncodingConfig = true`): VAAPI on `/dev/dri/renderD128`, H.264 + HEVC (+10bit) +
VP9 + AV1 hardware decode, H.264 + HEVC hardware encode — the RDNA2 / VCN 3.1.2 capability
set, no AV1 encode (the silicon has none). Dashboard → Playback edits to encoding **do not
survive a restart** — change `container.nix` instead.

⚠ The pod era's "enable VAAPI in the admin UI" step was measured NEVER DONE (the live
`encoding.xml` said `HardwareAccelerationType=none` at the 2026-08-31 pickup) — the pod
software-transcoded its whole life. The declared block closed that class.

⚠ Tone-mapping is **off, deliberately** (HDR→SDR transcodes stay washed out, as they
always were): on AMD VAAPI it needs an OpenCL stack the estate has never proven. Its own
task when wanted — flip `enableToneMapping` only with that proof.

## Access

`acc_jellyfin → scar_jellyfin:443` (Daniel's devices, posture-gated), plus
`srv_acc_monitor` (the Pi's Gatus `/health` probe) and `srv_acc_jellyfin` (msa2's
ytqueue-prune poke + kestra's media-rescan flow — both authenticate above L4 with their
own Jellyfin API keys, which are DB rows in `/config`, not sops values here). Friends get
a reviewed peer-append **plus** a Jellyfin user account each. The playback device must run
NetBird.

## Secrets

**None.** The pod's one sops value (the NB setup key) retired with the pod — the mesh
identity was seeded once from the pod's volume (`jellyfin-nb-migrate` in
`container.nix`) and lives at
`/var/lib/nixos-containers/jellyfin/var/lib/netbird-jellyfin/`. If that identity is ever
lost: taint the one-off key in `netbird/setup-keys.tf`, apply, hand the container the new
key once — the A-record and Gatus row key on the peer NAME and follow.

<!-- graph:begin -->
## Estate graph

- Consumed by: [kestra](../kestra/README.md)
- Related: [media-rescan](../media-rescan/README.md)
<!-- graph:end -->
