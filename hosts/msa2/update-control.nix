# hosts/msa2/update-control.nix — the wall's start of a part of the press (ADR-0102's
# amendments of 2026-11-14 and 2026-11-15; built as [[update-one-press]] MR 3's button).
#
# The third control daemon, deliberately the games-control/agenda-control shape: a
# stdlib-python daemon on msa2's wt0 mesh IP, ONE action verb — POST /v1/parts/<n>/start —
# bearer on the verb, tokenless /healthz. It asks the part for its own answer, the check the
# part's start runs (hosts/msa2/press/feed.py), and starts the part's unit when the answer is
# that it would start; a part that would not is a 409 in the part's own words, which the
# wall's menu shows. The daemon keeps no rule about when a part may run. What the menu's rows
# say before a tap never comes through here — hoststats relays the press's entry to the hub's
# /api/host (`press`).
#
# Until 2026-11-15 its one verb was POST /v1/press, which started the old press
# (`manamesh-update`); that verb is gone, and the path answers 404.
#
# Root by construction (the games-control precedent): the daemon's whole job is
# `systemctl start`. Containment = the one-verb allowlist + wt0-only bind + bearer +
# the srv_acc_updatectl mesh policy naming exactly its consumer (the hub pod).
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.updateControl;
  press = config.manamesh.press;

  # msa2's own stable wt0 mesh IP (the games-control precedent — a host service has no
  # scar_ peer and no DNS name).
  listenIp = "100.94.12.253";

  src = ./update-control;

  # The command that asks a part and the unit each built part starts are the press's own
  # declarations (press.nix, `answerCommand` and `partUnits`): a name that lives in the press
  # and in its button is resolved there, once, and spelled nowhere here.
  daemonConfig = pkgs.writeText "update-control.json" (builtins.toJSON {
    listen = listenIp;
    port = cfg.port;
    token_file = config.sops.secrets."update_control_token".path;
    answer_cmd = press.answerCommand;
    units = press.partUnits;
  });
in
{
  options.manamesh.updateControl = {
    enable = lib.mkEnableOption "update-control (the wall's start of a part of the press, ADR-0102)";

    port = lib.mkOption {
      type = lib.types.port;
      default = 8722; # games-control holds 8720, agenda-control 8721
      description = "wt0 port for the press API (mesh policy srv_acc_updatectl).";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = press.enable;
      message = "hosts/msa2/update-control.nix: the button starts the parts of the press, and this host does not enable the press (manamesh.press.enable).";
    }];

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
      description = "update-control — the wall's start of a part of the press (ADR-0102)";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" "netbird-mesh.service" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.systemd ];
      # The daemon reads its token once, as it starts (update_control.py, main), and the hub's copy
      # restarts with its container, so a new value in app/hub/secrets.yaml restarts this too, or
      # the wall's button would be refused with nothing red ([[lane2-sops-binds]]).
      restartTriggers = [ config.sops.secrets."update_control_token".sopsFile ];
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${src}/update_control.py ${daemonConfig}";
        Restart = "on-failure";
        RestartSec = "10s";
        # Root by construction: the daemon's whole job is `systemctl start` (see header).
      };
    };
  };
}
