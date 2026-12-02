{ config, lib, pkgs, ... }:
# modules/kopia-client.nix — the Kopia repository CLIENT (ADR-0011 Phase 9).
#
# Connects this host to the repo server on the kopia box over the mesh and provides a
# `kopia-mesh` wrapper that ALL snapshot units (and hand-runs) use, and `kopia-snapshot`
# (./kopia-snapshot.sh), through which every snapshot unit takes its snapshots and says how far
# they are ([[kopia-backup-progress]], ADR-0011's amendment of 2026-12-02). Two hosts enable it:
#   * msa2  — the orchestrator + most sources (DBs/app state on NVMe);
#   * nas   — the nas-resident client for the big bulk (Nextcloud/GitLab/Matrix on /tank),
#             snapshotted DIRECTLY nas -> kopia, never hopping through msa2 (the data is
#             far too large — ADR-0011).
#
# Pinned by NON-SECRET constants: the server's mesh IP and its self-signed TLS cert
# SHA-256 fingerprint (kopia's client mandates https; the cert is pinned by fingerprint,
# not a CA — ADR-0006 untouched). IP-pinned (NOT kopia.manamesh.org) on purpose: the
# backup path then has zero DNS dependency and the hardened nas (no host-side mesh DNS)
# works unchanged — the same idiom as the IP-pinned nas<->msa2 NFS link (hosts/nas/nfs.nix).
# Re-pin if the kopia peer ever re-enrolls.
#
# Repo identity is the OS root@<hostname> (-> root@msa2 / root@nas), matching the server
# accounts pre-provisioned in hosts/kopia/kopia.nix — so each path is a distinct, isolated
# Kopia source root@<host>:/path (the source-isolation gate). No --override needed
# (Phase-4 gate proved the natural identity connects).
let
  cfg = config.manamesh.kopiaClient;
  kopia = "${pkgs.kopia}/bin/kopia";
  stateDir = "/var/lib/kopia-client";
  # sops-nix renders the secret named "kopia/server_password" at this deterministic path;
  # hardcoded (not config.sops.secrets…path) so the wrapper package never depends on the
  # secret being declared — keeps `package` readable even where the client is disabled.
  serverPasswordPath = "/run/secrets/kopia/server_password";

  # The single entrypoint: set the persistent config/cache env, ensure we're connected
  # (idempotent — a no-op once connected; reconnects after reboot / cache wipe / cert
  # rotation), then exec kopia. Used by the boot connect unit, every snapshot unit on
  # both hosts, and by hand over SSH.
  kopiaMesh = pkgs.writeShellScriptBin "kopia-mesh" ''
    export KOPIA_CONFIG_PATH=${stateDir}/repository.config
    export KOPIA_CACHE_DIRECTORY=${stateDir}/cache
    export KOPIA_LOG_DIR=${stateDir}/logs
    if ! ${kopia} repository status >/dev/null 2>&1; then
      ${kopia} repository connect server \
        --url=${cfg.serverAddress} \
        --server-cert-fingerprint=${cfg.serverCertFingerprint} \
        --password="$(cat ${serverPasswordPath})" >/dev/null
    fi
    exec ${kopia} "$@"
  '';

  # One snapshot that says how far it is while it runs, and the steps around it
  # ([[kopia-backup-progress]], ADR-0011's amendment of 2026-12-02): every backup unit on both
  # hosts snapshots through it, and hoststats reads what it writes. The text is a file so the
  # gate's kopia-progress check runs exactly what the boxes run, against a repository of its own,
  # by setting the two variables below itself (the gitlab-preflight shape).
  kopiaSnapshot = pkgs.writeShellApplication {
    name = "kopia-snapshot";
    runtimeInputs = [ pkgs.coreutils pkgs.jq ];
    text = ''
      : "''${KOPIA_SNAPSHOT_HOST:=${config.networking.hostName}}"
      : "''${KOPIA_SNAPSHOT_KOPIA:=${kopiaMesh}/bin/kopia-mesh}"
    '' + builtins.readFile ./kopia-snapshot.sh;
  };
in {
  options.manamesh.kopiaClient = {
    enable = lib.mkEnableOption "the Kopia repository client (connects to the kopia server over the mesh)";

    serverAddress = lib.mkOption {
      type = lib.types.str;
      default = "https://100.94.4.51:51515";
      description = "Kopia repo server URL — mesh IP-pinned (ADR-0011/0004). Re-pin if kopia re-enrolls (cf. hosts/nas/nfs.nix).";
    };

    serverCertFingerprint = lib.mkOption {
      type = lib.types.str;
      default = "fccee06959eacc36999347858a12cefebe3bf576a4aed1eabf22da936d8a9866";
      description = "SHA-256 of the server's self-signed TLS cert (NON-secret; pinned, no CA — ADR-0006). Re-pin if the server cert is regenerated.";
    };

    package = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = kopiaMesh;
      description = "The `kopia-mesh` wrapper (connect-if-needed + persistent config). Consumed by the msa2/nas snapshot units.";
    };

    snapshot = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = kopiaSnapshot;
      description = "`kopia-snapshot`: one snapshot through `kopia-mesh` that writes how far it is, and the backup's steps around it (modules/kopia-snapshot.sh). Consumed by the msa2/nas snapshot units.";
    };
  };

  config = lib.mkIf cfg.enable {
    # Client repo password (the server account pw for root@<host>); already readable by
    # host_msa2 + host_nas in secrets/kopia.yaml (.sops.yaml). Decrypted unattended.
    sops.secrets."kopia/server_password" = {
      sopsFile = ../secrets/kopia.yaml;
      key = "server_password";
    };

    # `kopia-mesh` on PATH for hand-runs; raw `kopia` too (for status/restore/verify).
    environment.systemPackages = [ kopiaMesh pkgs.kopia ];

    # Persistent client state (config + the metadata cache that makes incrementals fast).
    # 0700 root: holds the connection config; nothing else reads it.
    systemd.tmpfiles.rules = [ "d ${stateDir} 0700 root root -" ];

    # Eager connect at boot (+ the unit monitoring watches). RemainAfterExit so it stays
    # "active" once connected; a few retries cover the mesh not being up yet at boot.
    systemd.services.kopia-connect = {
      description = "Connect to the Kopia repository server (ADR-0011)";
      after = [ "network-online.target" "netbird-mesh.service" ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        # The press's reboot wave restarts nas (5.6) and kopia (5.7) back to
        # back, so a freshly-booted client retries against a server that is
        # itself going down — the in-script 6×10 s window loses that race every
        # round (measured 2026-08-22, first six-repo round). Unit-level patience
        # turns it into a delay: a failed attempt (~1 min of in-script tries) is
        # retried 2 min later, so every ~3 min until the server answers — at that
        # cadence the start limit (15 per 30 min) never trips; it only stops a
        # loop that fails fast. forgepi's copy of this module missed it until
        # 2026-09-25 ([[forgepi-kopia-connect-patience]]) — a change here updates both.
        Restart = "on-failure";
        RestartSec = "2min";
      };
      unitConfig = {
        StartLimitIntervalSec = 1800;
        StartLimitBurst = 15;
      };
      script = ''
        set -uo pipefail
        for i in 1 2 3 4 5 6; do
          if ${kopiaMesh}/bin/kopia-mesh repository status; then exit 0; fi
          echo "kopia-connect: attempt $i failed (mesh/server not ready?), retrying in 10s"
          sleep 10
        done
        echo "kopia-connect: could not connect after retries" >&2
        exit 1
      '';
    };
  };
}
