{ config, pkgs, lib, ... }:
# Kopia repository server on the kopia host (ADR-0011). Clients (msa2, and later the
# NAS-resident client for Nextcloud bulk) connect over the mesh and push
# client-side-encrypted, deduplicated blobs — this box only ever stores opaque data.
# Clients authenticate as repo user accounts (username@hostname) over a self-signed
# TLS endpoint (kopia's client mandates https; the cert is pinned by fingerprint, not a
# CA — ADR-0006 untouched); one port (51515) open on wt0 only, gated again by the
# NetBird policy srv_acc_kopia→host_kopia:51515. The repo lives on tank/kopia (ECC +
# scrubbed ZFS).
#
# Scope: this stands the repo + server up and proves reachability. Backup
# ORCHESTRATION (stop/start windows, retention, verify, restore) is Phase 9.
let
  repoPath = "/tank/kopia";
  port = 51515;
  stateDir = "/var/lib/kopia";
  kopia = "${pkgs.kopia}/bin/kopia";
in {
  sops.secrets = {
    "kopia/repo_password" = { sopsFile = ../../secrets/kopia.yaml; key = "repo_password"; };
    "kopia/server_password" = { sopsFile = ../../secrets/kopia.yaml; key = "server_password"; };
    "kopia/server_control_password" = { sopsFile = ../../secrets/kopia.yaml; key = "server_control_password"; };
  };

  # Mesh-only: 51515 on wt0, nowhere else (ADR-0004).
  networking.firewall.interfaces.wt0.allowedTCPPorts = [ port ];

  systemd.services.kopia-server = {
    description = "Kopia repository server (ADR-0011)";
    after = [ "tank-kopia.mount" "network-online.target" ];
    requires = [ "tank-kopia.mount" ];
    wants = [ "network-online.target" ];
    wantedBy = [ "multi-user.target" ];
    environment = {
      KOPIA_CONFIG_PATH = "${stateDir}/repository.config";
      KOPIA_CACHE_DIRECTORY = "${stateDir}/cache";
      KOPIA_LOG_DIR = "${stateDir}/logs";
    };
    serviceConfig = {
      Type = "simple";
      StateDirectory = "kopia";
      Restart = "on-failure";
      RestartSec = 5;
    };
    # Connect to the repo (create it on first boot), then serve it. Binds 0.0.0.0 so
    # the listen socket never races wt0's address assignment; the firewall above is
    # what restricts reachability to the mesh.
    script = ''
      set -euo pipefail
      repo_pw="$(cat ${config.sops.secrets."kopia/repo_password".path})"
      if ! ${kopia} repository connect filesystem --path=${repoPath} --password="$repo_pw" 2>/dev/null; then
        ${kopia} repository create filesystem --path=${repoPath} --password="$repo_pw"
      fi
      # Declarative GFS retention (ADR-0011 Phase 9): set on the repo as the global default
      # every source inherits; idempotent on each restart. keep-annual=4 guarantees a
      # ~3-year-old restore point survives the calendar-year boundary (Daniel 2026-06-14);
      # hourly=0 (we snapshot nightly). Maintenance (hourly quick / daily full) GCs the
      # expired snapshots' unreferenced blobs.
      ${kopia} policy set --global \
        --keep-latest=10 --keep-hourly=0 --keep-daily=7 \
        --keep-weekly=4 --keep-monthly=24 --keep-annual=4
      # Server-side Distant Horizons (MC pack 0.10.0): the per-dimension LOD databases are
      # regenerable cache (re-run `/dh pregen`), WAL-mode SQLite that a hot file-level copy
      # can't capture crash-consistently (db/-wal/-shm read at different instants), and
      # multi-GB page churn that defeats dedup — excluded per-source, gitignore semantics
      # (basename match at any depth covers world/data, DIM-1, DIM1, dimensions/*). The rest
      # of the minecraft tree stays whole (modules/backup-jobs.nix). add-ignore is a set-union,
      # idempotent across restarts like the retention block above.
      ${kopia} policy set root@msa2:/var/lib/games/minecraft \
        --add-ignore 'DistantHorizons.sqlite*'
      # Nextcloud preview cache (ADR-0036): pure regenerable cache (previews re-render on
      # demand), yet it dominated the nightly's cost — the ~8-9 min nas snapshot is TREE-WALK
      # bound, stat-ing millions of small preview files (ADR-0011 measured-outage note). The
      # leading slash anchors at the source root (vs the any-depth basename match above):
      # /tank/nextcloud/appdata_<instanceid>/preview. Zero restore risk — Nextcloud re-renders.
      # Nextcloud's TRASH BIN, on the same source (Daniel, 2026-09-18). A file deleted in
      # Nextcloud is not unlinked — it MOVES to /tank/nextcloud/<uid>/files_trashbin and stays
      # there for `trashbin_retention_obligation` ('auto, 180', app/nextcloud/config/
      # manamesh.config.php). External storages are trashed like anything else: only federated
      # shares are exempt (files_trashbin/lib/Storage.php shouldMoveToTrash), so tidying the
      # imagegen pictures — a storage deliberately kept OUT of every backup — copied them
      # straight into a backed-up path. Measured the day this landed: 70 G of standing trash.
      # What a restore loses: a file created AND deleted between two nightlies, which no
      # snapshot ever saw live. Anything older than a day is still in the snapshots taken
      # while it lived in files/, which is where a restore looks anyway.
      ${kopia} policy set root@nas:/tank/nextcloud \
        --add-ignore '/appdata_*/preview' \
        --add-ignore '/*/files_trashbin'
      # GitLab's log tree, on BOTH omnibus instances (Daniel, 2026-08-09). Logs help you
      # TROUBLESHOOT, not RESTORE — and a restored log is 24 h stale by construction, so it
      # could never tell the story of the incident you are restoring from. The live tree on
      # the box is what forensics actually reads, and it is untouched: this excludes the
      # logs from the BACKUP only, never from disk, where omnibus keeps its normal rotations.
      #
      # Measured 2026-08-09, the reason this stopped being theoretical: msa2's log tree is
      # 2.3 GB of a 4.3 GB source — sidekiq 1.3 GB, gitlab-workhorse 686 MB. Those two are
      # written by svlogd, which rotates into TAI64N-named files (@400000006a73fdd4….u) of
      # ~150 MB, UNCOMPRESSED. A rotation is therefore not "a changed file" to a
      # content-addressed store — it is ~150 MB of wholly new content that cannot dedup.
      # Worse, the backup causes the rotation it later pays for: stopping the pod closes
      # svlogd's current file (hence the .u "unclean" suffix on every one) and opens a new
      # one, so each window uploads the previous window's rotation in full.
      #
      # That cost ~200 MB per backup before Postgres churn, which msa2 absorbs in 53 s and
      # forgepi — relayed, on a saturated uplink at ~80 KiB/s — could not: its 2026-08-09
      # run passed 558 MiB over an hour without finishing, against a 477 MB whole-tree
      # snapshot the day before. Cancelled and re-run behind this exclusion.
      #
      # `/logs` anchors at the source root (the nextcloud precedent above), so it matches
      # /var/lib/gitlab/logs and nothing deeper-named. config/ (omnibus config +
      # gitlab-secrets.json) and data/ (Postgres + Gitaly + Redis) — everything a restore
      # actually needs — are untouched.
      # forgebee holds the forge from 2026-11 ([[forge-on-beelink]]); forgepi's snapshots stay.
      for src in root@msa2:/var/lib/gitlab root@forgepi:/var/lib/gitlab root@forgebee:/var/lib/gitlab; do
        ${kopia} policy set "$src" --add-ignore '/logs'
      done
      # Client accounts are username@hostname; clients connect with this password.
      # add-or-set keeps it idempotent across restarts. nas is pre-provisioned for the
      # Phase-9 NAS-resident Nextcloud client; msa2 is the orchestrator/client; forgebee is the
      # forge's box from 2026-11 ([[forge-on-beelink]]); wallbee snapshots the watch-tower's mesh
      # identity, which Gatus's pod there carries ([[watchtower-identity-backup]]). forgepi's
      # account (ADR-0070 §10, joined 2026-08-07) left with the box and was deleted by hand — this
      # loop only ever adds — while its snapshots stay as the forge's history ([[forgepi-retired]]).
      client_pw="$(cat ${config.sops.secrets."kopia/server_password".path})"
      for u in root@msa2 root@nas root@forgebee root@wallbee; do
        ${kopia} server user add "$u" --user-password="$client_pw" 2>/dev/null \
          || ${kopia} server user set "$u" --user-password="$client_pw"
      done
      control_pw="$(cat ${config.sops.secrets."kopia/server_control_password".path})"
      # Kopia's client (`repository connect server`) refuses plain http, so the server
      # must speak TLS. WireGuard already encrypts the mesh (ADR-0004), so this is just
      # a self-signed cert — generated once, persisted, and pinned by the client via its
      # SHA-256 fingerprint. No third-party CA, so ADR-0006 is untouched. Reachability
      # stays gated by the wt0 firewall + NetBird policy srv_acc_kopia→host_kopia:51515.
      tls_args="--tls-cert-file=${stateDir}/tls.cert --tls-key-file=${stateDir}/tls.key"
      if [ ! -e ${stateDir}/tls.cert ]; then
        tls_args="--tls-generate-cert $tls_args"
      fi
      exec ${kopia} server start \
        --address=https://0.0.0.0:${toString port} \
        $tls_args \
        --server-control-username=control \
        --server-control-password="$control_pw" \
        --no-ui
    '';
  };
}
