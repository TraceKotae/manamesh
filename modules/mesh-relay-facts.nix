# modules/mesh-relay-facts.nix — what the row mesh_relays reads of a box msa2's look cannot ask
# ([[own-resolver-nas-kopia]]; ADR-0105's amendment of 2026-12-01).
#
# msa2's look asks its own lookup and its own clients (hosts/msa2/mesh-relay-reporter.nix), but it
# can neither ask nas's or kopia's resolver nor their agents. So each of them asks both of itself
# every five minutes — its lookup, with resolved's cache bypassed, and its agent's relay, with the
# same code and the same probe names as msa2's look (./mesh-relay-check) — and writes what it read,
# with when, where msa2 already reads its facts: the box names `output` (nas onto the tank, kopia
# under its hubstats server's directory). msa2's look judges it as its own reads, under the box's
# name; a document it cannot read, or one older than eleven minutes, is that box's `facts` unread,
# and red after nine minutes more.
#
# A box that runs no pods only: on a box that runs docker, its pods' sidecars would go unread, so
# the module refuses one (an assertion below) until the facts read them too.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.meshRelayFacts;
  shared = import ./mesh-relay-check { inherit pkgs lib; };
  check = shared.package [ config.systemd.package ];
  args = lib.concatStringsSep " " (
    [
      "facts"
      "--box ${config.networking.hostName}"
      "--host-client ${lib.getExe config.services.netbird.clients.mesh.wrapper}"
      "--out ${cfg.output}"
    ]
    ++ map (name: "--probe-name ${name}") shared.probeNames
  );
in
{
  options.manamesh.meshRelayFacts = {
    enable = lib.mkEnableOption "the facts the row mesh_relays reads of this box: its lookup and its agent's relay";
    output = lib.mkOption {
      type = lib.types.str;
      description = ''
        Where the facts are written, whole: a place msa2's look reads with `--remote` — nas's
        tank, kopia's hubstats directory, which its server on wt0:8731 serves.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = !config.virtualisation.docker.enable;
      message = ''
        modules/mesh-relay-facts.nix: ${config.networking.hostName} runs docker, and the facts
        read no pods' sidecars, so their relays would go unread by the row mesh_relays.
      '';
    }];

    systemd.services.mesh-relay-facts = {
      description = "Ask this box's lookup and its agent's relay, for the row mesh_relays";
      after = [ "network-online.target" "${config.services.netbird.clients.mesh.service.name}.service" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        # The lookup's three rounds ten seconds apart and the agent's status, each bounded in the
        # checker (170 s at the worst); the oneshot default would kill a slow look.
        TimeoutStartSec = "4min";
      };
      script = "${check}/bin/mesh-relay-check ${args}";
    };

    systemd.timers.mesh-relay-facts = {
      wantedBy = [ "timers.target" ];
      # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47
      # lesson), the timing of msa2's look.
      timerConfig = {
        OnActiveSec = "1min";
        OnUnitActiveSec = "5min";
        RandomizedDelaySec = "20s";
      };
    };
  };
}
