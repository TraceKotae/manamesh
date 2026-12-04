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
#   * msa2's lane-1 containers that run a resolver of their own (estate-lib's own-resolver.nix,
#     [[own-resolver-lane1]]), taken from the containers' own configuration so a container that
#     gets one is read from its landing on: each one's lookup and its client's relay, asked
#     from inside it — `nsenter` into its leader's namespaces, a shell there saying the command's
#     status — with no unit started in it, so the look writes no line in its journal;
#   * nas and kopia ([[own-resolver-nas-kopia]]), nixci, wallbee and forgebee
#     ([[own-resolver-box-repos]]), and probepi ([[own-resolver-probepi]]), which msa2 can neither
#     ask nor enter: each asks its own lookup
#     and its agent — and, on a box that runs pods, each running pod's sidecar: Gatus's on
#     wallbee, the forge's on forgebee — every five minutes and writes what it read where msa2
#     reads its facts (estate-lib's mesh-relay-facts.nix) — nas's on the tank msa2 mounts, kopia's
#     from its facts server on wt0:8731, nixci's, wallbee's and forgebee's from their lan-facts
#     servers on wt0:8733, the roads ./lan-accept-reporter.nix reads, and probepi's from its
#     pihealth server on wt0:8733, beside the facts hoststats reads there — and the look judges
#     them as its own.
# What each answer means, and the third one — a read that could not be made is neither — is
# estate-lib's mesh-relay-check/, with a suite that fires every one of them, run when msa2 builds
# the checker (ADR-0096); this file's own shell is ./mesh-relay-report.nix. The mesh's zone, which
# no probe name may be in, is this repo's to hand it (`--mesh-zone`).
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2).
{ config, lib, pkgs, estate-lib, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent)
  # The one city a relay may be in: Frankfurt, which Route 53 answers for the house's own
  # address — Daniel, 2026-11-30: "only frankfurt." A draw anywhere else is the resolver path
  # failing, Madrid as much as Chicago.
  near = "de-fra";
  shared = import "${estate-lib}/mesh-relay-check" { inherit pkgs lib; };
  # The lane-1 containers that run a resolver of their own, each with its one client's CLI —
  # a path in the store, which the container sees as the host does.
  lane1 = lib.filterAttrs (_: c: c.config.manamesh.ownResolver.enable or false) config.containers;
  clientsOf = c: lib.attrValues c.config.services.netbird.clients;
  # The boxes msa2 cannot ask, and the road to the facts each writes (estate-lib's mesh-relay-facts.nix,
  # each box's `output` there): nas's on the tank, the others' from their facts servers, at the
  # addresses ./lan-accept-reporter.nix keeps for them.
  remotes = [
    "nas=file:/tank/.hubstats/nas-mesh-relays.json"
    "kopia=url:http://${config.manamesh.lanAcceptReporter.meshAddress.kopia}:8731/mesh-relays.json"
    "nixci=url:http://${config.manamesh.lanAcceptReporter.meshAddress.nixci}:8733/mesh-relays.json"
    "wallbee=url:http://${config.manamesh.lanAcceptReporter.meshAddress.wallbee}:8733/mesh-relays.json"
    "forgebee=url:http://${config.manamesh.lanAcceptReporter.meshAddress.forgebee}:8733/mesh-relays.json"
    "probepi=url:http://${config.manamesh.lanAcceptReporter.meshAddress.probepi}:8733/mesh-relays.json"
  ];
  # nsenter (util-linux) enters a container, and the bash it starts there is found on this
  # PATH, in the store, inside the container too.
  mesh-relay-check = shared.package
    [ config.virtualisation.docker.package config.systemd.package pkgs.util-linux pkgs.bash ];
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
    ++ map (zone: "--mesh-zone ${zone}") config.manamesh.meshRelayFacts.meshZones
    ++ map (name: "--probe-name ${name}") shared.probeNames
    ++ lib.mapAttrsToList (name: c: "--container ${name}=${lib.getExe (lib.head (clientsOf c)).wrapper}") lane1
    ++ map (road: "--remote ${road}") remotes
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
      # inside the same bounds, and the other boxes' facts after them, 2 s and 5 s); the oneshot
      # default would kill a slow look and call it a failed unit.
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
