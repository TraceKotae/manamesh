# 40. Jellyfin: a self-hosted media server on the mesh

- Status: Accepted
- Date: 2026-06-26
- Deciders: Daniel
- Amended by [0064](0064-media-rescan-doorbell.md) (2026-08-02) — how the library learns it changed: the host-side 5-minute NFS poll is replaced by a Kestra doorbell (Nextcloud + YTPTube ring it) plus a daily full-reconcile backstop. Jellyfin's own inotify monitor still cannot see NFS writes; only the compensator's shape changed.
- Amended: 2026-07-23 — the Alternatives' "clean follow-up" landed: the app container is **non-root**
  (dedicated uid 1200 + host `render`-group membership via `group_add: 303`, ADR-0039's per-pod opt-in
  contract; `/var/lib/jellyfin` tmpfiles-owned 1200 with a `Z` re-own of the pre-hardening tree). The
  "runs as root" statements below record the launch state.
- Amended: 2026-08-31 ([[service-shape-migrate-jellyfin]], ADR-0080) — **lane 1**: the pod,
  its sidecar, its nginx seat and its setup-key secret retired for an nspawn container
  (`app/jellyfin/container.nix`, same peer, same tree, same uid 1200); the version is now
  `pkgs.jellyfin` and moves with the press. Two corrections of record: **"VAAPI is enabled
  in the admin UI" never happened** — the live `encoding.xml` read
  `HardwareAccelerationType=none` at pickup, so the pod software-transcoded its whole
  life — and the transcode config is now **declared and forced** in nix
  (`forceEncodingConfig`; capability set per VCN 3.1.2, no AV1 encode, tone-mapping off
  pending an OpenCL proof). The `/media` bind is now a unit-level relationship
  (`Requires=tank.mount`, both directions measured): nas maintenance stops jellyfin with
  the mount, and starting jellyfin mounts the tank.
- Amended: 2026-11-22 ([[jellyfin-docker]], ADR-0080's 2026-11-14 amendment) — **lane 2 again,
  on the official image**: a pod (`app/jellyfin/compose.yaml`) running Docker Hub's
  `jellyfin/jellyfin` at the version the container ran, 10.11.11 — the digest the pod ran until
  2026-08-31 — pinned by recipe (`app/jellyfin/image.nix`, ADR-0075) and moved by the press
  inside 10.11 only. 12, whose database change only a full restore undoes, is a move by hand
  behind its backup ([[jellyfin-12]]). What the container held came over unchanged: the same
  peer (its identity carried into the sidecar's volume, so the pod has no setup key), the same
  tree **at the same paths** (`jellyfin.db` stores absolute paths under
  `/var/lib/jellyfin/config`, so the image's `/config` and `/cache` are not used), uid 1200 with
  the render group, the iGPU alone by PCI address, and the unit's tie to the tank
  (`RequiresMountsFor=/tank/media`). The transcode config stays **declared and forced** — the
  module's file, field for field, now in the repo and installed by the pod's unit before each
  start, without a copy of the file it replaces: Jellyfin's rewrite at every start made that an
  identical new copy every time (Daniel, 2026-11-22: *"lets skip it"*). VAAPI runs in the image's
  own stack (Mesa 25.0.7 radeonsi), measured on the iGPU before the move; the node goes into the
  pod under its by-path name and under its kernel name, because libdrm takes a node for a render
  node only by the latter (ADR-0039's amendment of this date).
- Amended: 2026-11-28 ([[robin-media-exit-optin]]) — **the first friend viewer**: Robin's phone,
  iPad and PC join `acc_jellyfin` (Daniel: *"Robins phone and pc gets access to jellyfin and
  ytqueue"*, *"Robins ipad joins ytqueue and jellyfin"*) — the Decision's reviewed peer-append —
  but not the account of her own it names: she signs in as the existing `root` user (Daniel:
  *"robin will just use the root user on jellyfin"*), so the two share that account's watch
  history and its rights. The library is mounted read-only, so no account deletes a file
  through Jellyfin.
- Amended: 2026-11-30 ([[jellyfin-known-proxies]]) — **the viewer's address, declared**. A
  correction of record first: the trusted-proxy and published-URL settings the Consequences put
  in the dashboard were never set. Every sign-in since 2026-06-26 is recorded from `127.0.0.1`,
  the live `network.xml` listed no known proxy, and Jellyfin advertised `http://127.0.0.1:8096`
  (measured). Jellyfin 12.4 takes no forwarded header while that list is empty, so it counted
  every viewer as the server's own machine. Now `app/jellyfin/config/network.xml` is declared and
  installed before each start, as the encoding file is: its one known proxy is the pod's nginx at
  `127.0.0.1`, the setting Jellyfin's reverse-proxy guide requires, and nginx sets all three
  forwarded headers itself. Compose's `JELLYFIN_PublishedServerUrl` is the address it advertises,
  `https://jellyfin.manamesh.org`. **Every viewer is remote to Jellyfin** (Daniel): the mesh's
  addresses are outside its local networks, so apps size a stream from their own speed test, and
  an account needs remote access, a new account's default. And the library saves no metadata
  beside the media: its NFO saver is off, set in the app and recorded in
  `app/ytqueue/README.md`, because on a read-only mount its every write failed. The `.nfo` beside
  each video is ytqueue's, which Jellyfin reads.
- Amended: 2026-12-01 ([[jellyfin-own-accounts]]) — **an account for each person, and root
  administers alone**. Daniel and Robin sign in as `daniel` and `roberta`, made in the dashboard with
  the defaults Jellyfin gives a new account — not administrator, every library (the one, `Youtube`,
  stays shared), remote access, no deletion — and root is the only administrator (Daniel: *"root is
  admin, noone else."*), signed in to administer and to nothing else, so no device either of them
  watches on holds the server's controls, which include installing plugins: code in this pod. This
  replaces the 2026-11-28 amendment's shared root account, which Robin never used — she had never
  signed in — and root's watch history stays with root. The accounts are made in the app and not
  declared: Jellyfin keeps no address to invite a person by. Nobody can reset their own password,
  since Jellyfin hands its reset PIN only to a request from its local network and every viewer is
  remote (the 2026-11-30 amendment): root sets a forgotten one in the dashboard.

## Context

The estate's purpose is sharing self-hosted services with friends (ADR-0002); media is a natural
fit. The decision that usually dominates a media server — transcoding — is already resolved: msa2's
Radeon 610M iGPU is live for VAAPI hardware transcode (ADR-0039), so Jellyfin can do HEVC/H.264
encode and HDR tone-mapping cheaply, and shrink a stream to fit msa2's home upload for a remote
viewer. What remains is a standard mesh service.

## Decision

Add **Jellyfin** as a per-service pod on msa2 (ADR-0003), mirroring **vaultwarden** (the closest
analog: app + netbird sidecar + nginx, SQLite, no DB container), via the canonical **3-cycle
mesh-service rollout** (tofu identity → nix pod → tofu DNS):

- **Image** — upstream `jellyfin/jellyfin`, Renovate-pinned digest (not pipeline-built, no
  DOCKER_CONFIG). Runs as **root** (the image + vaultwarden default) so it reaches the iGPU render
  node natively.
- **Hardware transcode** — the app container gets `devices: /dev/dri` (ADR-0039). VAAPI is enabled in
  the admin UI, not declaratively. Capability (RDNA2 / VCN 3.1.2): H.264 + HEVC decode **and** encode;
  VP9 + AV1 decode only.
- **Storage** — config / metadata / cache (SQLite library DB) on msa2 NVMe at `/var/lib/jellyfin`
  (ADR-0014). The media library is a new NAS `tank/media` ZFS dataset, bind-mounted **read-only** at
  `/media`: Jellyfin reads it and writes artwork/metadata to its own `/config`, never the library.
- **Exposure** — mesh-only `acc_jellyfin → scar_jellyfin:443` (nginx terminates the wildcard,
  ADR-0006/0012), `acc_baseline` posture-gated. **Daniel-only** at birth (the n8n / vaultwarden
  launch-then-share posture); friends are a later reviewed peer-append **plus** a Jellyfin user
  account each.
- **Backups** — config only (`/var/lib/jellyfin/config`), a stop → snapshot → start window (ADR-0011).
  The bulk media (`tank/media`) is **not** Kopia-backed.

## Consequences

- **No reboot** — a normal pod deploy (the iGPU groundwork, ADR-0039, was the reboot-required part).
- **In-app setup is not declarative** (like Foundry worlds): the admin account, the `/media` library,
  VAAPI enablement, and the published-URL / trusted-proxy settings are done once in the dashboard and
  persist in `/config`. Recorded in `app/jellyfin/README.md`.
- **Media is protected by the ZFS mirror, not Kopia** — a 2-disk mirror tolerates a disk loss, and the
  library is bulk + re-acquirable. Offsite media backup is a deliberate later call (the cost of Kopia'ing
  TBs of video is not paid by default).
- **Client reach is mesh-gated** — a playback device must run NetBird. Phones, laptops, and Android-TV
  boxes (Shield / Fire TV) work; Apple-TV and native smart-TV apps (Tizen / webOS) cannot join the mesh
  and would need a NetBird-capable box in front. This shapes who can be a viewer.
- **Ingestion is manual** for now — media is copied to `tank/media` (NFS / scp / Nextcloud). The `:ro`
  mount is the safe default; an automated *arr stack would require `:rw` and is out of scope.
- Adds one always-on pod, one mesh peer (`jellyfin`), one DNS record, and one Gatus probe.

## Alternatives considered

- **The `lscr.io/linuxserver/jellyfin` image** (PUID/PGID + HW-accel docs) — rejected for the upstream
  official image, which matches the estate convention (direct upstream + Renovate digest pin, like
  `vaultwarden/server`) and bundles `jellyfin-ffmpeg` with VAAPI.
- **Run the app non-root** (a fixed uid + `group_add` the render GID) — deferred: vaultwarden (a
  password manager) runs as root in its pod netns (the isolation boundary is the container + netns,
  ADR-0003), so root + `/dev/dri` is the simpler, estate-consistent first cut. Hardening to non-root is
  a clean follow-up if wanted. **Amended 2026-07-23: done** — uid 1200 + `group_add: 303` (see header);
  the deferral is closed.
- **Read-write media mount / an *arr auto-ingest stack** (Sonarr/Radarr) — out of scope: the `:ro`
  mount protects the library, and automated acquisition is a separate, policy-sensitive decision.
- **A discrete GPU (Intel Arc)** — unnecessary now (ADR-0039): the iGPU's VCN covers HEVC/H.264 encode;
  the only gap is AV1 encode, revisited only if it is ever wanted.
- **Kopia-backing the media** — rejected by default (bulk + re-acquirable; the mirror is the protection);
  revisit if a specific irreplaceable collection warrants offsite copies.
