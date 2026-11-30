# hosts/msa2/mesh-relay-reporter.nix — ask msa2's lookup for a public name, and every NetBird
# client on msa2 which relay it holds, and push the answer to Gatus on the Pi as the row
# `mesh_relays` ([[mesh-relay-row]]; the ADR-0033 host-push pattern).
#
# Which relay server a NetBird client draws depends on the resolver the box asks
# (netbird/README.md, «Relays»), and a client keeps what it drew until it connects again; so a
# resolver that stops answering, or a client handed a relay far from the house, is read here
# every five minutes:
#   * the lookup: msa2's resolved is asked for each probe name with its cache bypassed — never
#     one of NetBird's names, which keep a public fallback, nor a mesh name, which resolved
#     sends to NetBird (the checker refuses both);
#   * the relays: the host's own agent, through its CLI, and every running pod's sidecar,
#     through `docker exec`, each read with `netbird status --json`; a relay outside NEAR, the
#     one city a relay may be in, is red by client and zone;
#   * msa2's lane-1 containers that run a resolver of their own (modules/own-resolver.nix,
#     [[own-resolver-lane1]]), taken from the containers' own configuration so a container that
#     gets one is read from its landing on: each one's lookup and its client's relay, asked
#     from inside it — `nsenter` into its leader's namespaces, a shell there saying the command's
#     status — with no unit started in it, so the look writes no line in its journal.
# What each answer means, and the third one — a read that could not be made is neither — is
# ./mesh-relay-check, with a suite that fires every one of them
# (checks.mesh-relay-check-tests); this file's own shell is ./mesh-relay-report.nix.
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2).
{ config, lib, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent)
  # The one city a relay may be in: Frankfurt, which Route 53 answers for the house's own
  # address — Daniel, 2026-11-30: "only frankfurt." A draw anywhere else is the resolver path
  # failing, Madrid as much as Chicago.
  near = "de-fra";
  # Two names from operators apart, so one zone's outage is not read as the box's lookup.
  probeNames = [ "cache.nixos.org" "github.com" ];
  # The lane-1 containers that run a resolver of their own, each with its one client's CLI —
  # a path in the store, which the container sees as the host does.
  lane1 = lib.filterAttrs (_: c: c.config.manamesh.ownResolver.enable or false) config.containers;
  clientsOf = c: lib.attrValues c.config.services.netbird.clients;
  # nsenter (util-linux) enters a container, and the bash it starts there is found on this
  # PATH, in the store, inside the container too.
  mesh-relay-check = pkgs.runCommand "mesh-relay-check"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./mesh-relay-check}/mesh_relay_check.py $out/bin/mesh-relay-check
      wrapProgram $out/bin/mesh-relay-check \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 config.virtualisation.docker.package config.systemd.package pkgs.util-linux pkgs.bash ]}
    '';
  pushUrl = "http://${pi}:8080/api/v1/endpoints/mesh_relays/external";
  tokenFile = config.sops.secrets.GATUS_PUSH_TOKEN.path;
  args = lib.concatStringsSep " " (
    [
      "--box ${config.networking.hostName}"
      "--near ${near}"
      "--host-client ${lib.getExe config.services.netbird.clients.mesh.wrapper}"
      "--state /var/lib/mesh-relay-check/state.json"
      "--push-url ${pushUrl}"
      "--token-file ${tokenFile}"
    ]
    ++ map (name: "--probe-name ${name}") probeNames
    ++ lib.mapAttrsToList (name: c: "--container ${name}=${lib.getExe (lib.head (clientsOf c)).wrapper}") lane1
  );
in
{
  # The look reads one client per container, by the container's name.
  assertions = lib.mapAttrsToList (name: c: {
    assertion = lib.length (clientsOf c) == 1;
    message = "hosts/msa2/mesh-relay-reporter.nix: the lane-1 container ${name} runs ${toString (lib.length (clientsOf c))} NetBird clients, and the row reads one per container, by its name.";
  }) lane1;

  systemd.services.mesh-relay-reporter = {
    description = "Ask msa2's lookups and its NetBird clients' relays, and push the answer to Gatus";
    after = [ "network-online.target" "docker.service" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "mesh-relay-check";
      # The lookup's three rounds and a docker that does not answer are each bounded in the
      # checker (about four minutes at the worst — the containers are read side by side, each
      # inside the same bounds); the oneshot default would kill a slow look and call it a failed
      # unit.
      TimeoutStartSec = "5min";
    };
    script = import ./mesh-relay-report.nix {
      check = "${mesh-relay-check}/bin/mesh-relay-check";
      curl = "${pkgs.curl}/bin/curl";
      inherit pushUrl tokenFile args;
    };
  };

  systemd.timers.mesh-relay-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
