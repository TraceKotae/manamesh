# hosts/msa2/lan-accept-reporter.nix — read every estate box's LAN-side firewall back, judge it
# with the gate's own walk, and push the answer to Gatus as the row
# `hosts_lan-accept` (ADR-0068 #9; the ADR-0033 host-push pattern).
#
# Every box takes the mesh's port and nothing else from the LAN (ADR-0068 #6, #7) — one
# posture on every estate box, most of them in repos of their own whose gates render no
# firewall, and the shared Wi-Fi of [[lan-topology-rework]] rests on all of them. Until this
# file nothing read them back: a door opened by hand, by a runtime, or by a box repo's change
# would stand unseen. So every five minutes each box's live filter table is read by the road
# only that box offers (./lan-accept-check says which and why), walked with
# modules/base/lan_accept.py — the rule the gate holds the flake hosts' rendered firewalls
# to, never a copy of it — and the row says red on a door, red on a box unread past its
# bound, and nothing while it is held.
#
# THE BOXES, declared once, here. msa2 reads itself; nas writes its table onto the tank msa2
# mounts (hosts/nas/hubstats.nix); kopia, nixci, forgebee and wallbee serve theirs on their mesh
# side (hosts/kopia/hubstats.nix; nixci's, forgebee's and wallbee's repos, modules/lan-facts.nix —
# netbird/policies.tf srv_acc_nixci_facts_tcp, srv_acc_forgebee_facts_tcp and
# srv_acc_wallbee_facts_tcp grant msa2 the read); the Pis already carry theirs in the
# pihealth facts that hoststats fetches. A box dark BY DESIGN is never red for being unread,
# only for a door it was last seen with (Daniel, 2026-10-14, for wallpi, the wall off most
# nights); `dark` is empty since wallpi retired ([[pi-consolidation]] #3).
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2).
{ config, lib, pkgs, ... }:
let
  pi = "100.94.182.150"; # the watch-tower (Gatus :8080, its pod on wallbee on watchpi's identity); no DNS record -> by IP (the whisper-IP precedent)
  # kopia's address as the backup client already declares it (modules/kopia-client.nix),
  # never typed a second time
  kopia = builtins.head (builtins.match "[a-z]+://([^:/]+).*" config.manamesh.kopiaClient.serverAddress);
  nixci = "100.94.167.39"; # nixci's mesh address (NetBird-assigned, stable per peer) — no DNS record on hosts
  # forgebee's mesh address, the same way (enrolled 2026-11-09, [[beelinks-on-mesh]]); it serves
  # nixci's lan-facts module on wt0:8733 (netbird/policies.tf srv_acc_forgebee_facts_tcp).
  forgebee = "100.94.200.1";
  # wallbee's, the same way (enrolled 2026-11-09, [[beelinks-on-mesh]]); the same module on
  # wt0:8733 since [[wallbee-updates-itself]] (netbird/policies.tf srv_acc_wallbee_facts_tcp).
  # Read like every always-on box: it runs through the night, so it is not in `dark` below.
  wallbee = "100.94.218.218";
  # probepi's, the address its pihealth server answers on wt0:8733 (modules/pihealth.nix in its repo;
  # netbird/policies.tf srv_acc_pihealth_tcp) — read below through hoststats' cache, and by
  # mesh-relay-reporter.nix for its resolver's facts, beside them on the same server.
  probepi = "100.94.130.54";
  # hoststats' cache of the Pis' facts (hoststats/hoststats.py PIHEALTH_CACHE): the raw
  # documents, filter tables included, which /api/host's named `pis` keys leave out
  piCache = "/var/lib/hoststats/pihealth-cache.json";

  boxes = [
    "msa2=local"
    "nas=file:/tank/.hubstats/nas-filter.json"
    "kopia=url:http://${kopia}:8731/filter.json"
    "nixci=url:http://${nixci}:8733/filter.json"
    "forgebee=url:http://${forgebee}:8733/filter.json"
    "wallbee=url:http://${wallbee}:8733/filter.json"
    "probepi=pihealth:${piCache}"
  ];
  dark = [ ];

  lan-accept-check = pkgs.runCommand "lan-accept-check"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./lan-accept-check}/lan_accept_check.py $out/bin/lan-accept-check
      install -Dm644 ${../../modules/base/lan_accept.py} $out/lib/lan_accept.py
      # the iptables the firewall itself runs: another one would read a different backend's
      # tables (empty), and the walk reads empty as unread, never as no doors
      wrapProgram $out/bin/lan-accept-check \
        --prefix PYTHONPATH : $out/lib \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 config.networking.firewall.package pkgs.coreutils ]}
    '';

  pushUrl = "http://${pi}:8080/api/v1/endpoints/hosts_lan-accept/external";
  tokenFile = config.sops.secrets.GATUS_PUSH_TOKEN.path;

  args = lib.concatStringsSep " " (
    map (b: "--box ${b}") boxes
    ++ map (d: "--dark ${d}") dark
    ++ [
      "--mesh-port ${toString config.manamesh.netbirdHost.wireguardPort}"
      "--mesh-iface ${config.services.netbird.clients.mesh.interface}"
      "--state /var/lib/lan-accept-check/state.json"
      "--push-url ${pushUrl}"
      "--token-file ${tokenFile}"
    ]
  );
in
{
  # The arguments as rendered, for checks.lan-accept-check-tests: the suite holds them to the
  # estate's boxes it names, so a box this file stops reading is red at the gate.
  options.manamesh.lanAcceptReporter.args = lib.mkOption {
    type = lib.types.str;
    readOnly = true;
    internal = true;
    description = "lan-accept-check's arguments as the reporter's unit runs them.";
  };

  # The mesh addresses this file reads the boxes' facts servers at, for the other documents that
  # read the same servers (lan-gear-doors.nix, mesh-relay-reporter.nix) — one home for each address.
  options.manamesh.lanAcceptReporter.meshAddress = lib.mkOption {
    type = lib.types.attrsOf lib.types.str;
    readOnly = true;
    internal = true;
    description = "The mesh address msa2 reads each box's facts server at.";
  };

  config = {
    manamesh.lanAcceptReporter.args = args;
    manamesh.lanAcceptReporter.meshAddress = { inherit kopia nixci forgebee wallbee probepi; };

    systemd.services.lan-accept-reporter = {
      description = "Read every box's LAN-side firewall back and push the verdict to Gatus (ADR-0068 #9)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "lan-accept-check";
        # A look reads every box: at worst two 20 s iptables calls, two 5 s fetches and the
        # file reads (~52 s); two minutes is above that and below the five between looks.
        TimeoutStartSec = "2min";
      };
      script = import ./lan-accept-report.nix {
        check = "${lan-accept-check}/bin/lan-accept-check";
        curl = "${pkgs.curl}/bin/curl";
        inherit pushUrl tokenFile args;
      };
    };

    systemd.timers.lan-accept-reporter = {
      wantedBy = [ "timers.target" ];
      # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
      timerConfig = {
        OnActiveSec = "4min";
        OnUnitActiveSec = "5min";
        RandomizedDelaySec = "20s";
      };
    };
  };
}
