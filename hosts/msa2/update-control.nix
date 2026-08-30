# hosts/msa2/update-control.nix — the hub's update button ([[update-one-press]] MR 3).
#
# The third control daemon, deliberately the games-control/agenda-control shape: a
# stdlib-python daemon on msa2's wt0 mesh IP, ONE action verb (POST /v1/press = the same
# `systemctl start manamesh-update` a hand-press is), bearer on the verb, tokenless
# /healthz. 409 while a run or its resume tail is in flight, so a double-tap cannot
# stack runs. The card's STATUS half never comes through here — hoststats already
# relays the run's state file to the hub's /api/host (`update_press`).
#
# Root by construction (the games-control precedent): the daemon's whole job is
# `systemctl start`. Containment = the one-verb allowlist + wt0-only bind + bearer +
# the srv_acc_updatectl mesh policy naming exactly its consumer (the hub pod).
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.updateControl;

  # msa2's own stable wt0 mesh IP (the games-control precedent — a host service has no
  # scar_ peer and no DNS name).
  listenIp = "100.94.12.253";

  src = ./update-control;

  daemonConfig = pkgs.writeText "update-control.json" (builtins.toJSON {
    listen = listenIp;
    port = cfg.port;
    token_file = config.sops.secrets."update_control_token".path;
    units = {
      press = "manamesh-update.service";
      resume = "manamesh-update-resume.service";
    };
  });
in
{
  options.manamesh.updateControl = {
    enable = lib.mkEnableOption "update-control (the hub's update button, [[update-one-press]] MR 3)";

    port = lib.mkOption {
      type = lib.types.port;
      default = 8722; # games-control holds 8720, agenda-control 8721
      description = "wt0 port for the press API (mesh policy srv_acc_updatectl).";
    };
  };

  config = lib.mkIf cfg.enable {
    # The hub-side half of this token renders INSIDE the hub container as an nginx
    # include line (app/hub/container.nix — its own envelope, its own age identity), so
    # this host copy and that one are ENCRYPTED TWICE, FOR GOOD: a rotation edits both.
    # Folded into app/hub/secrets.yaml at an attended sops session 2026-08-30 (the
    # separate-file precedent's standing note in .sops.yaml — a new file needs only
    # public keys; the fold needed the YubiKey and got one).
    sops.secrets."update_control_token".sopsFile = ../../app/hub/secrets.yaml;

    # Mesh-side reachability is the NetBird policy; host-side the firewall opens the
    # port on wt0 ONLY (the games-control idiom).
    networking.firewall.interfaces.wt0.allowedTCPPorts = [ cfg.port ];

    systemd.services.update-control = {
      description = "update-control — the hub's update button ([[update-one-press]] MR 3)";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" "netbird-mesh.service" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.systemd ];
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${src}/update_control.py ${daemonConfig}";
        Restart = "on-failure";
        RestartSec = "10s";
        # Root by construction: the daemon's whole job is `systemctl start` (see header).
      };
    };
  };
}
