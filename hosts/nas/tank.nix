{
  # nas `tank` — 2×8TB IronWolf mirror for bulk / NFS data (ADR-0014). Disks pinned
  # by stable by-id (never /dev/sdX, which can renumber). This file is imported by the
  # nas nixosConfiguration (→ generates the fileSystems that mount /tank) AND exposed
  # as flake diskoConfigurations.tank-nas, so `disko --mode … --flake .#tank-nas`
  # creates ONLY these two disks — the boot NVMe is untouched.
  #
  # recordsize=1M suits large bulk files; DBs are NEVER here (they live on msa2 NVMe).
  # lz4 is near-free on this weak CPU and auto-skips already-compressed media.
  disko.devices = {
    disk = {
      tank0 = {
        type = "disk";
        device = "/dev/disk/by-id/ata-ST8000VN004-3CP101_WP02TH74";
        content = {
          type = "gpt";
          partitions.zfs = {
            size = "100%";
            content = { type = "zfs"; pool = "tank"; };
          };
        };
      };
      tank1 = {
        type = "disk";
        device = "/dev/disk/by-id/ata-ST8000VN004-3CP101_WWZB2WSN";
        content = {
          type = "gpt";
          partitions.zfs = {
            size = "100%";
            content = { type = "zfs"; pool = "tank"; };
          };
        };
      };
    };
    zpool.tank = {
      type = "zpool";
      mode = "mirror";
      options.ashift = "12";
      rootFsOptions = {
        compression = "lz4";
        recordsize = "1M";
        atime = "off";
        xattr = "sa";
        acltype = "posixacl";
        "com.sun:auto-snapshot" = "false";
      };
      mountpoint = "/tank";
      # Phase 5.2 — GitLab bulk blobs (registry/artifacts/LFS/packages/uploads) served to
      # msa2 over NFS; DB + git repos stay on msa2 NVMe, never here (ADR-0014/0017). The
      # dataset inherits recordsize=1M from the pool; set explicitly to match tank/kopia.
      # Create live first (`zfs create -o recordsize=1M tank/gitlab` on nas), then this
      # declaration reproduces it on a rebuild; `/tank` is crossmnt so msa2 needs no mount
      # change (new-service-onboarding.md §3).
      datasets.gitlab = {
        type = "zfs_fs";
        mountpoint = "/tank/gitlab";
        options.recordsize = "1M";
      };
      # Phase 6 — Nextcloud bulk user data (the pod's NEXTCLOUD_DATA_DIR), served to msa2 over NFS
      # and bind-mounted into the pod; DB + config stay on msa2 NVMe (ADR-0014). Create live first
      # (`zfs create -o recordsize=1M tank/nextcloud` + `chown 33:33 /tank/nextcloud` on nas), then
      # this declaration reproduces it on a rebuild; /tank is crossmnt so msa2 needs no mount change.
      datasets.nextcloud = {
        type = "zfs_fs";
        mountpoint = "/tank/nextcloud";
        options.recordsize = "1M";
      };
      # Phase 8 — Matrix media store (synapse media_store_path, ADR-0029), served to
      # msa2 over NFS and bind-mounted into the pod (/tank/matrix -> /media); DB +
      # synapse state stay on msa2 NVMe (ADR-0014). Create live first
      # (`zfs create -o recordsize=1M tank/matrix` + `chown 991:991 /tank/matrix` on
      # nas — synapse runs as 991), then this declaration reproduces it on a rebuild;
      # /tank is crossmnt so msa2 needs no mount change (new-service-onboarding.md §3).
      datasets.matrix = {
        type = "zfs_fs";
        mountpoint = "/tank/matrix";
        options.recordsize = "1M";
      };
      # Phase 8 — Craig recording archive (ADR-0027): the universal exporter's cooked
      # output, a Nextcloud external storage; recording-ingest stages it into the
      # campaign repos. Served to msa2 over NFS. Create live first
      # (`zfs create -o recordsize=1M tank/recordings` on nas), then this declaration
      # reproduces it on a rebuild. Ownership is 33:33 2775 (uid 33 = the exporter +
      # Nextcloud php-fpm co-own the share) — RE-ASSERTED every switch by the tmpfiles
      # rule in configuration.nix so it can't silently drift to root: that drift stalled
      # the exporter on 2026-06-14 ("/recordings/.tmp: Permission denied", uid 33 on a
      # root:root share). /tank is crossmnt so msa2 needs no mount change.
      datasets.recordings = {
        type = "zfs_fs";
        mountpoint = "/tank/recordings";
        options.recordsize = "1M";
      };
      # Phase 8 — Craig's transient rec dir (ADR-0014 / app/craig): the bot writes .ogg
      # cooks as ROOT, the exporter reads it read-only as uid 33 (other-read), an expiry
      # task prunes. root:root 0755 (the zfs default) is correct and reproduced here.
      # Create live first (`zfs create -o recordsize=1M tank/craig` on nas).
      datasets.craig = {
        type = "zfs_fs";
        mountpoint = "/tank/craig";
        options.recordsize = "1M";
      };
      # Jellyfin media library (ADR-0040) — the movie/TV library. Bind-mounted READ-ONLY into the
      # jellyfin pod (/tank/media -> /media:ro) AND read-WRITE into the nextcloud pod (/tank/media ->
      # /mnt/media), surfaced there as the "Media" EXTERNAL STORAGE so Daniel uploads media via Nextcloud
      # (the easy ingest path; jellyfin then reads it). config/metadata stay on msa2 NVMe (ADR-0014).
      # The most space-hungry dataset by far; protected by the mirror, NOT Kopia (re-acquirable bulk).
      # Ownership 33:33 2775 (uid 33 = nextcloud php-fpm WRITES; jellyfin READS as root via :ro) — the
      # tank/recordings pattern. Create live first (`zfs create -o recordsize=1M tank/media` +
      # `chown 33:33 /tank/media` + `chmod 2775 /tank/media` on nas), then this declaration reproduces it
      # on a rebuild; /tank is crossmnt so msa2 needs no mount change.
      # The speech portal's VOICE REGISTRY (ADR-0085) — one `<name>.wav` + `<name>.txt` per named
      # voice under voices/, the recordings the cuts came from under voices/src/. Small (megabytes)
      # and read once per residence by the engine, so the 92 MB/s tank read ADR-0083 §6 rejected for
      # model WEIGHTS is irrelevant here; what made the call is that this is the one part of the
      # service that no rebuild reproduces. Backed up (modules/backup-jobs.nix `tts`), unlike
      # tank/media beside it. root:root 0755/0644 — the engine only ever READS it.
      # Create live first (`zfs create -o recordsize=1M tank/tts` on nas, done 2026-09-12).
      datasets.tts = {
        type = "zfs_fs";
        mountpoint = "/tank/tts";
        options.recordsize = "1M";
      };
      datasets.media = {
        type = "zfs_fs";
        mountpoint = "/tank/media";
        options.recordsize = "1M";
      };
      # The 3D-model library (ADR-0086) — Manyfold's models, bind-mounted read-write into the manyfold pod
      # at /libraries; its SQLite database stays on msa2 NVMe (ADR-0014). Manyfold is the only writer, as
      # uid/gid 33 — held by the tmpfiles rule in configuration.nix. Backed up with the database as one pair
      # (modules/backup-jobs.nix `manyfold`). Create live first (`zfs create -o recordsize=1M
      # tank/manyfold` on nas, done 2026-09-13); /tank is crossmnt, so msa2 needs no mount change.
      # DEDUPLICATED (Daniel, 2026-09-13; ADR-0086 §4 amended): models share byte-identical parts (the
      # busts), so identical blocks are stored once. It and manyfold-fdm below are the only datasets here
      # that do. disko applies `options` only when it creates a dataset, so on the running pool the
      # property was set live (`zfs set dedup=blake3 tank/manyfold`), and this line reproduces it on a
      # rebuild. Only blocks written after that deduplicate. At 1M records the table stays tiny — about
      # 10,000 entries per 10 GB — and the pool has OpenZFS 2.4's fast_dedup; writes and deletes consult
      # it, reads never.
      datasets.manyfold = {
        type = "zfs_fs";
        mountpoint = "/tank/manyfold";
        options.recordsize = "1M";
        options.dedup = "blake3";
      };
      # Manyfold's second library, FDM prints (ADR-0086 §4 as amended 2026-10-30), bound at /libraries-fdm
      # beside the first: Manyfold refuses a library inside another, and /libraries is one. The same terms
      # as above — Manyfold the only writer as uid/gid 33 (configuration.nix), backed up in the same job
      # and window — and deduplicated too (Daniel, 2026-10-30): the table is the pool's, so a file in both
      # libraries is stored once. Created live with both options (`zfs create -o recordsize=1M -o
      # dedup=blake3 tank/manyfold-fdm` on nas, done 2026-10-30).
      datasets.manyfold-fdm = {
        type = "zfs_fs";
        mountpoint = "/tank/manyfold-fdm";
        options.recordsize = "1M";
        options.dedup = "blake3";
      };
      # The pictures ComfyUI makes on msa2's card (ADR-0088) — a dataset of their own (Daniel,
      # 2026-09-16: "seperate dataset"), never tank/media, which jellyfin binds whole. Three folders,
      # held by the tmpfiles rules in configuration.nix: work/ (everything ComfyUI writes — its output
      # directory in the imagegen pod), input/ (photos to edit — its input directory) and library/
      # (what Daniel keeps; the library task shows it and input/ in Nextcloud, and work/ never).
      # Written as uid/gid 33, the engine container's and Nextcloud's. Backed up: library/ and input/
      # (modules/backup-jobs.nix `imagegen`); work/ is exempt — iterations, each reproducible from
      # the workflow inside the picture. Create live first (`zfs create -o recordsize=1M
      # tank/imagegen` on nas, done 2026-09-17); /tank is crossmnt, so msa2 needs no mount change.
      datasets.imagegen = {
        type = "zfs_fs";
        mountpoint = "/tank/imagegen";
        options.recordsize = "1M";
      };
      # Model weights (ADR-0083 §6 as amended 2026-10-13) — the dataset that section named for them, one
      # folder per service. The first is imagegen/: ComfyUI's weights, which the imagegen pod on msa2
      # READS AT RUNTIME (/tank/models/imagegen -> /models, read-only) and only its hand-run downloader
      # writes. They came off msa2's root disk by Daniel's call ("move the imagegen weights onto the nas
      # storage tank, and off the msa2" — 561 GiB that held that disk at 89 %), a load at the mesh
      # link's ~100 MB/s accepted for it. root:root 0755/0644, held by the tmpfiles rules in
      # configuration.nix: the engine (uid 33) only reads. In NO backup (modules/backup-jobs.nix) —
      # downloads, each with its source and hash in the downloader's lists. A dataset of its own and
      # never a folder of tank/imagegen: Nextcloud shows that one whole, as a writable file manager.
      # Create live first (`zfs create -o recordsize=1M tank/models` on nas, done 2026-10-13); /tank
      # is crossmnt, so msa2 needs no mount change.
      datasets.models = {
        type = "zfs_fs";
        mountpoint = "/tank/models";
        options.recordsize = "1M";
      };
    };
  };
}
