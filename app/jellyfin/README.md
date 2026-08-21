---
consumes: [ytqueue (files)]
---

# app/jellyfin — Jellyfin media server (mesh-only, iGPU transcode)

Jellyfin (movies/TV) served mesh-only over the in-house wildcard TLS. H2S pod (sidecar + app + nginx,
the vaultwarden shape): only `nginx` is inbound on `wt0:443` (`acc_jellyfin -> :443`); the app binds
`127.0.0.1:8096` in the shared netns. SQLite backend — no DB container, no DB secret.

## Storage
- **Config / metadata / cache** — msa2 NVMe at `/var/lib/jellyfin` (`/config` + `/cache`): SQLite library
  DB, settings, artwork, transcode scratch. Backed up nightly — **config only** (`modules/backup-jobs.nix`,
  `/var/lib/jellyfin/config`); `/cache` is regenerable and excluded.
- **Media library** — the NAS `tank/media` dataset, bind-mounted **read-only** at `/media`. Jellyfin reads
  it; metadata/artwork land in `/config`, never the library. **Not** Kopia-backed (bulk + re-acquirable —
  the 2-disk ZFS mirror is its protection).

## Getting media in (Nextcloud "Media" external storage)
`tank/media` is also bind-mounted **read-write** into the nextcloud pod (`/mnt/media`) and surfaced as the
**"Media"** external storage (the `tank/recordings` pattern) — so you upload via Nextcloud (web / mobile /
WebDAV, as `daniel`) and Jellyfin sees it on its next library scan. Dataset is `33:33 2775` (Nextcloud writes
as uid 33; Jellyfin reads via the world-read bits, as uid 1200 over the `:ro` mount). One-time `occ` setup
after the compose deploy, scoped to `daniel` + `admin` (mirrors the recordings mount, also `daniel` + `admin`):
```sh
occ files_external:create "/Media" local null::null -c datadir=/mnt/media
occ files_external:option <id> filesystem_check_changes 1
occ files_external:applicable <id> --add-user admin --add-user daniel
```
A large initial bulk import would be faster over SMB — a separate future add.

## Hardware transcode (ADR-0039)
The app container gets the host iGPU render node via `devices: /dev/dri` and runs **non-root** as dedicated
uid `1200` with membership of the host `render` group (`group_add: "303"` — the ADR-0039 per-pod opt-in
contract; hardened 2026-07-23, ADR-0040 amendment). Enable in **Dashboard → Playback → Transcoding**:
Hardware acceleration = **VAAPI**, device `/dev/dri/renderD128`, enable the HEVC/H.264 codecs
(+ tone-mapping). Capability (RDNA2 / VCN 3.1.2): H.264 + HEVC decode **and** encode; VP9 + AV1 decode
only (no AV1 encode).

## First-run setup (in-app, not declarative — like Foundry worlds)
1. Reach it (mesh IP until the cycle-3 DNS record, then `https://jellyfin.manamesh.org`) and run the setup
   wizard — create the admin account.
2. Add a library pointing at `/media`.
3. Enable VAAPI (above) and verify a forced transcode uses the GPU (low CPU; the jellyfin log shows VAAPI).
4. **Dashboard → Networking**: confirm the published server URL and add `127.0.0.1` as a known proxy (so
   forwarded headers / real client IPs work behind the nginx sibling).

## Access
`acc_jellyfin → scar_jellyfin:443` (`netbird/policies.tf`), `acc_baseline` posture-gated — Jellyfin's entire
inbound mesh surface. **Daniel-only** at birth; friends get a reviewed peer-append (`netbird/groups.tf`)
**plus** a Jellyfin user account each. The playback device must run NetBird (phones / laptops / Android-TV
boxes work; Apple-TV / native smart-TV apps can't join the mesh).

## Secrets
`secrets.yaml` holds only `jellyfin_nb_setup_key` (the NB setup key; sops, decrypted by msa2 + the admin
set). Source-of-truth is `netbird/` (cycle 1): `sudo manamesh-tofu output -raw setup_key_jellyfin` on the
Pi → `nix develop --command sops app/jellyfin/secrets.yaml`.

## Image
Upstream `jellyfin/jellyfin` (digest-pinned; manual bumps until the one-press update job
lands — ADR-0073), not pipeline-built — no DOCKER_CONFIG.

<!-- graph:begin -->
## Estate graph

- Consumed by: [kestra](../kestra/README.md)
- Related: [media-rescan](../media-rescan/README.md)
<!-- graph:end -->
