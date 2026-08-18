# hosts/msa2/update-press.nix — manamesh-update.service: the one-press update job,
# points 0-4 of the sequence ([[update-one-press]], ADR-0073/0075).
#
# MR 1 scope: press -> `nix flake update` -> one MR -> gate-watched -> sha-pinned squash
# merge -> deploy advanced -> receipt. The landing rides the NORMAL deploy machinery
# (no downtime, no reboot); the orchestration ladder (points 5-6: stop/backup/waves) is
# MR 2, and the hub button (point 1's front half) is MR 3 — until then the press is
# `systemctl start manamesh-update` by hand.
#
# Failure visibility (Daniel, 2026-08-18 — no dedicated dead-man row): a failed run
# lands in `systemctl --failed`, which the health publisher relays as a red
# `hosts_msa2`; the state file under /var/lib/manamesh-update names WHICH point died
# and why, and hoststats relays it to the hub. Gatus already covers the host-death case.
#
# The credential is a project access token on architecture/manamesh — Maintainer, `api`
# scope, name `update-press` — because this unit IS the merger by design; the
# pipeline-must-succeed FF gate stays the safety boundary. Mint it on the forge and
# sops it into secrets/hosts/msa2-forge-update.yaml (key `forge_update_token`). Until
# the real token replaces the placeholder, every press cancels at point 0 with the
# reason named — inert, not broken.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.updatePress;

  src = ./update-press;

  update-press = pkgs.runCommand "update-press"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/update-press.py $out/bin/update-press
      wrapProgram $out/bin/update-press \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.git pkgs.nix pkgs.coreutils ]}
    '';
in
{
  options.manamesh.updatePress = {
    enable = lib.mkEnableOption "the one-press update job (points 0-4, [[update-one-press]])";
  };

  config = lib.mkIf cfg.enable {
    sops.secrets.forge_update_token.sopsFile = ../../secrets/hosts/msa2-forge-update.yaml;

    environment.systemPackages = [ update-press ];

    systemd.services.manamesh-update = {
      description = "manamesh one-press update: resolve, gate, merge, land (points 0-4)";
      # Never let a switch restart this unit mid-run (the deploy-pull lesson): the
      # press's own landing changes this very module, and switch-to-configuration
      # would otherwise kill the run between merge and receipt.
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      environment = {
        HOME = "/root";
        FORGE_URL = "https://forge.manamesh.org";
        FORGE_PROJECT = "architecture/manamesh";
        FORGE_REPO_URL = "https://forge.manamesh.org/architecture/manamesh.git";
        TOKEN_FILE = config.sops.secrets.forge_update_token.path;
        STATE_FILE = "/var/lib/manamesh-update/state.json";
        WORK_DIR = "/var/lib/manamesh-update/repo";
        NTFY_TOPIC = "https://ntfy.manamesh.org/manamesh-update";
        # Point 0's kopia probe: TCP reach of the repo server (ADR-0073 rule 12's v1
        # form — "is kopia online"). Same mesh-IP pin as modules/kopia-client.nix.
        KOPIA_SERVER = config.manamesh.kopiaClient.serverAddress;
        # Lazy credential helper (the deploy-pull idiom): git reads the helper's
        # stdout, so the token never enters argv or the environment — only the path
        # does. Any non-blank username works for a project access token over HTTPS.
        GIT_CONFIG_COUNT = "1";
        GIT_CONFIG_KEY_0 = "credential.helper";
        GIT_CONFIG_VALUE_0 =
          "!f() { echo \"username=update-press\"; echo \"password=$(cat ${config.sops.secrets.forge_update_token.path})\"; }; f";
      };
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "manamesh-update";
        # resolve + gate + merge + deploy-advance, with the gate's cold-eval worst
        # case inside it. The script bounds each phase tighter than this ceiling.
        TimeoutStartSec = "2h";
        ExecStart = "${update-press}/bin/update-press";
      };
      # No wantedBy, no timer: started by the press alone. The timer arrives only
      # behind [[boot-counting]] (ADR-0073 — it gates the timer, not the button).
    };
  };
}
