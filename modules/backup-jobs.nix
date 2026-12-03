{ lib, ... }:
# modules/backup-jobs.nix — the canonical per-service backup job table (ADR-0011 Phase 9).
#
# SINGLE SOURCE OF TRUTH for every side of the orchestration:
#   * hosts/msa2/backups.nix — stop pod -> snapshot msa2Paths -> (if nasPaths) trigger the
#     nas-resident snapshot over SSH and wait -> start pod; one staggered timer per service.
#   * hosts/nas/backups.nix  — one snapshot unit per service that HAS nasPaths, plus the
#     forced-command SSH trigger msa2 calls.
#   * hosts/msa2/press.nix   — the press's part 3 starts msa2's units after its stop: every job
#     but those resident on forgebee, whose own reboot unit takes the forge's snapshot right
#     before that box goes down (ADR-0102 decisions 5, 6 and 8; [[press-takes-its-snapshots]]).
#
# Source-isolation gate (ADR-0011, non-negotiable): every path here is its OWN Kopia
# source (root@<host>:/path). NEVER reuse a path across services — per-source retention
# would let one service's prune evict another's.
#
# Exempt services carry NO entry here (recorded in app/<svc>/README.md): claude, dndlog,
# dnd-worker, gitlab-runner, hello, livekit, obsidianai, silverbullet-sync, vault, whisper.
{
  options.manamesh.backups = {
    enable = lib.mkEnableOption ''
      the nightly Kopia backup TIMERS on msa2. The per-service units always exist (so they
      can be run by hand for the initial population / restore drills); this only ARMS the
      schedule. rtcwake/idle-shutdown of the kopia box stays Phase 10.
    '';

    jobs = lib.mkOption {
      description = ''
        Per-service backup sources + nightly slot (ADR-0011). msa2Paths live on msa2 NVMe
        (root@msa2:); nasPaths live on the NAS tank (root@nas:) and are snapshotted by the
        nas-resident client. A service with BOTH is a restore PAIR captured in one
        pod-stopped window. `at` is the OnCalendar time (UTC) — staggered, concurrent,
        no completion-tracking BETWEEN services (ADR-0011 amendment).
      '';
      type = lib.types.attrsOf (lib.types.submodule ({ name, ... }: {
        options = {
          msa2Paths = lib.mkOption {
            type = lib.types.listOf lib.types.str;
            default = [ ];
            description = "msa2 NVMe source path(s) for ${name} (each a distinct root@msa2: source).";
          };
          nasPaths = lib.mkOption {
            type = lib.types.listOf lib.types.str;
            default = [ ];
            description = "NAS tank source path(s) for ${name} (each a distinct root@nas: source; snapshotted nas-side, no msa2 hop).";
          };
          forgebeePaths = lib.mkOption {
            type = lib.types.listOf lib.types.str;
            default = [ ];
            description = "forgebee source path(s) for ${name} (each a distinct root@forgebee: source; snapshotted forgebee-side over the mesh, no msa2 hop — ADR-0070 §10).";
          };
          wallbeePaths = lib.mkOption {
            type = lib.types.listOf lib.types.str;
            default = [ ];
            description = "wallbee source path(s) for ${name} (each a distinct root@wallbee: source; snapshotted wallbee-side over the mesh, no msa2 hop — the forgebee shape).";
          };
          at = lib.mkOption {
            type = lib.types.str;
            description = "OnCalendar time (UTC, HH:MM) for ${name}'s nightly window slot.";
          };
        };
      }));
      default = {
        # Multi-source (msa2 DB/state + nas bulk = restore pair, same stopped window):
        nextcloud = { msa2Paths = [ "/var/lib/nextcloud" ]; nasPaths = [ "/tank/nextcloud" ]; at = "03:05"; };
        gitlab    = { msa2Paths = [ "/var/lib/gitlab" ];    nasPaths = [ "/tank/gitlab" ];    at = "03:20"; };
        matrix    = { msa2Paths = [ "/var/lib/matrix" ];    nasPaths = [ "/tank/matrix" ];    at = "03:35"; };
        # forgebee-resident (ADR-0070 §10): the architecture forge's GitLab tree — Postgres +
        # Gitaly repos + /etc/gitlab config & gitlab-secrets.json, all local to the box that
        # hosts the forge: forgepi until 2026-11-09, forgebee since ([[forge-on-beelink]]).
        # Snapshotted forgebee-side by its own kopia client as root@forgebee (msa2 only triggers
        # + waits, the nas idiom); the forgebee-resident unit does its own stop -> snapshot ->
        # start. forgepi's snapshots stay in the repo under root@forgepi.
        # The same job takes the mesh's two Terraform states (forgebee applies netbird/ and dns/,
        # ADR-0022) and the forge's mesh identity, the sidecar's nb-state ([[applier-state-backup]]).
        # forgebee's modules/kopia-backup.nix types the three paths and snapshots them; msa2 reads
        # this list only for being non-empty and counting it, so it names them for the reader, in the
        # job's order — the order forgebee numbers its snapshots in, 1 to 3 of 3, for the wall
        # ([[kopia-backup-progress]]).
        # 03:08 UTC — early-window slot beside 03:05/03:12, clear of ~03:30/04:00 WAN drops.
        forge = {
          forgebeePaths = [
            "/run/kopia-backup-forgebee-forge/applier-states"
            "/var/lib/gitlab"
            "/var/lib/docker/volumes/manamesh-forge_nb-state/_data"
          ];
          at = "03:08";
        };
        # wallbee-resident, the forge's shape: the watch-tower's mesh identity — the sidecar's nb-state
        # in Gatus's pod, on watchpi's identity since the cutover of 2026-11-12, the address every box
        # pushes to — taken while the pod runs (Daniel: "identity only"; [[watchtower-identity-backup]]).
        # wallbee's modules/kopia-backup.nix resolves the volume and snapshots it; msa2 reads this list
        # only for being non-empty. 03:10 UTC, beside the forge's 03:08.
        gatus = {
          wallbeePaths = [ "/var/lib/docker/volumes/manamesh-gatus_nb-state/_data" ];
          at = "03:10";
        };
        # msa2-only:
        craig = { msa2Paths = [ "/var/lib/craig" ]; at = "03:50"; };
        # ntfy (the pager): cache.db + user.db under /var/lib/ntfy. Was backup-EXEMPT
        # ("rolling 12h buffer") until the one-press design round (Daniel, 2026-08-18,
        # [[update-one-press]] point 5.3): the press stops every pod for its backup
        # window, and ntfy must be captured then RESTARTED FIRST so pages flow for the
        # rest of the run — which needs this unit to exist. The nightly slot rides along:
        # tiny tree, stop -> snapshot -> start in seconds. 03:24 UTC — a free early-window
        # gap, clear of the ~03:30/04:00 WAN-drop windows (the vaultwarden rationale).
        ntfy = { msa2Paths = [ "/var/lib/ntfy" ]; at = "03:24"; };
        # foundry: two worlds = two distinct sources (per-instance restore); only the
        # ENABLED instance's pod is stopped (computed in hosts/msa2/backups.nix), the
        # disabled world's tree is cold and snapshots trivially.
        foundryvtt = { msa2Paths = [ "/var/lib/foundry/avernus" "/var/lib/foundry/pirates" ]; at = "03:55"; };
        # vaultwarden (the password manager): SQLite db + attachments + the JWT rsa_key, all under
        # /var/lib/vaultwarden. The pod is stopped during the snapshot so SQLite is quiesced
        # (consistent); tiny tree. 03:42 UTC = a clear mid-window gap, deliberately NOT on the hour:
        # a daily ~1-2 min WAN drop at ~04:00 UTC (the line/ISP, not the estate — the idle kopia box
        # sees the same NetBird control-plane storm) failed the old 04:00 slot every night
        # (2026-06-23..25). See docs/runbook-backups.md + the pre-flight wait in hosts/msa2/backups.nix.
        vaultwarden = { msa2Paths = [ "/var/lib/vaultwarden" ]; at = "03:42"; };
        # jellyfin (the media server): SQLite library DB + metadata under /var/lib/jellyfin/config — the
        # /cache dir (transcode scratch + image cache) is regenerable and EXCLUDED, and the bulk media
        # (NAS /tank/media) is NOT here (the ZFS mirror protects it; re-acquirable). The pod is stopped
        # during the snapshot so SQLite is quiesced. 03:48 UTC — a free slot clear of the ~03:30/04:00
        # WAN-drop windows (the vaultwarden 03:42 rationale).
        jellyfin = { msa2Paths = [ "/var/lib/jellyfin/config" ]; at = "03:48"; };
        # factorio (the games platform, ADR-0045): saves + mods + generated config-state under
        # /var/lib/games/factorio. A MANUAL-START pod, so at 03:12 the tree is almost always
        # COLD (the reaper stops empty servers within ~30 min) — the wrapper's restore-PRIOR-
        # state semantics make the stop/start pair a no-op then, restart a live late-night
        # session, and tolerate the unit being ABSENT entirely (off-mode: the frozen tree
        # still snapshots, so backups_nightly stays green in every mode). 03:12 UTC — a free
        # early-window slot clear of the ~03:30/04:00 WAN-drop windows.
        factorio = { msa2Paths = [ "/var/lib/games/factorio" ]; at = "03:12"; };
        # minecraft (ADR-0045 cycle 2): world + itzg state under /var/lib/games/minecraft. The
        # installed mods re-derive from the git-pinned pack manifest, but kopia dedups — whole
        # tree kept (the factorio precedent). Same manual-start/cold-tree semantics: the
        # restore-prior-state wrapper makes the 03:16 pair a no-op on a reaped server and
        # tolerates the off-mode-absent unit. 03:16 UTC — beside factorio, clear of the
        # ~03:30/04:00 WAN-drop windows.
        minecraft = { msa2Paths = [ "/var/lib/games/minecraft" ]; at = "03:16"; };
        # tts (the speech portal, ADR-0085): the VOICE REGISTRY on the tank — a named voice is one
        # clip plus its exact transcript, and Higgs ships no voice of its own, so the registry is the
        # service's identity rather than a cache. NOT reconstructible: pick_de_prose_04 is a voice the
        # model invented on one passage and Daniel's two clone clips are recordings. The pod's own DB
        # and audio stay backup-EXEMPT (ADR-0043: jobs are re-submittable), so this job has no
        # msa2Paths — the `forge` shape. The pod is still stopped for the window (the module's mold);
        # a render in flight is requeued by the portal's reap-on-startup. 03:44 UTC — beside
        # vaultwarden's proven-good 03:42, clear of the ~03:30/04:00 WAN-drop windows.
        tts = { nasPaths = [ "/tank/tts" ]; at = "03:44"; };
        # manyfold (the 3D-model library, ADR-0086): the SQLite database + plugins under
        # /var/lib/manyfold/config and the models on tank/manyfold (the MSLA library) and
        # tank/manyfold-fdm (FDM) — a restore PAIR (one database describes both libraries' files; models
        # are often bought, or gone from where they came from), captured in one pod-stopped window, which
        # is why FDM is a path here and never a job of its own. 03:40 UTC (Daniel, 2026-09-13) — a free
        # gap beside vaultwarden's proven-good 03:42, clear of the ~03:30/04:00 WAN-drop windows.
        manyfold = { msa2Paths = [ "/var/lib/manyfold/config" ]; nasPaths = [ "/tank/manyfold" "/tank/manyfold-fdm" ]; at = "03:40"; };
        # imagegen (ComfyUI on the card, ADR-0088): what Daniel MADE — his saved workflows and settings
        # under ComfyUI's user directory on msa2 NVMe (its SQLite file rides along; a database never
        # goes on NFS), the pictures he keeps (tank/imagegen/library) and the photos he brought to
        # edit (tank/imagegen/input). Deliberately NOT here (Daniel, 2026-09-17): tank/imagegen/work —
        # every iteration ComfyUI writes, reproducible from the workflow inside each picture — and the
        # weights (on tank/models since 2026-10-13, a dataset no job names) and the kernel caches on
        # NVMe, which are downloads and caches (ADR-0083 §6). The pod is stopped for
        # the window (the module's mold), which ends a session running at that hour. 03:46 UTC — a
        # free gap beside tts's 03:44, clear of the ~03:30/04:00 WAN-drop windows.
        imagegen = { msa2Paths = [ "/var/lib/imagegen/base/user" ]; nasPaths = [ "/tank/imagegen/library" "/tank/imagegen/input" ]; at = "03:46"; };
        # authentik (the sign-in service, ADR-0090): PostgreSQL's cluster and Authentik's /data under
        # /var/lib/authentik, one source, the pod stopped for the window. The database holds every account,
        # every phone-code secret and the signing keys, so this backup is as sensitive as the service
        # itself — and it is the ONLY way back across a version move (an older image does not refuse a
        # newer schema, it only warns). 03:38 UTC (Daniel, 2026-09-27: "2. ok") — a free gap between
        # matrix's 03:35 and manyfold's 03:40, clear of the ~03:30/04:00 WAN-drop windows.
        authentik = { msa2Paths = [ "/var/lib/authentik" ]; at = "03:38"; };
        # silverbullet (pages written together, ADR-0091): the whole data folder under /var/lib/silverbullet —
        # users, sessions, the space's pages and its git history (the history is local; this is its
        # off-box copy). The pod is stopped for the window, so no edit lands mid-snapshot; a browser keeps
        # its offline copy and syncs when the pod is back. 03:52 UTC — a free gap between craig's 03:50
        # and foundryvtt's 03:55, clear of the ~03:30/04:00 WAN-drop windows.
        silverbullet = { msa2Paths = [ "/var/lib/silverbullet" ]; at = "03:52"; };
      };
    };
  };
}
