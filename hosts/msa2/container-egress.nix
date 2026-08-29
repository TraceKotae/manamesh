# hosts/msa2/container-egress.nix — a container may not reach private address space.
#
# The estate rule this enforces: a pod's paths are the internet and the mesh ports
# NetBird grants it. The LAN in between is not one of them — and until this file existed
# nothing enforced that. Every pod on msa2 sits on a docker bridge in 172.16/12
# (ADR-0063) behind an ordinary MASQUERADE, so it inherits the host's whole LAN reach for
# free. No container escape is required for any of it. ADR-0068 records the decision.
#
# ⭐⭐⭐ WHY THIS IS A DEFAULT-DENY AND NOT A LIST OF ADDRESSES.
# The first version of this file (#789) enumerated the network gear: the three
# management addresses the Omada controller advertises, plus a u32 rule matching every
# router leg. That list was implemented faithfully, it was live, and it was incomplete
# the day it shipped:
#
#     $ wget -S http://192.168.28.2/          # from inside hub-nginx, #789 ACTIVE
#       HTTP/1.1 200 OK
#       Server: Web Switch
#
# The SG2008P holds a SECOND management leg, on msa2's own subnet. The controller's
# device inventory reports that switch only as `192.168.0.3` and says nothing about
# `.28.2` — so no block list derived from the inventory, which is the only list you can
# build programmatically, could ever have contained it. Same device, confirmed three
# ways: ARP for `.28.2` returns the switch's MAC (`00:00:5e:00:53:07`), its web root is
# byte-identical to `.0.3`'s (sha256 `86a6d5c6…`, 2504 bytes, `Server: Web Switch`), and
# the controller at `.0.2` fingerprints completely differently (`Server: nginx`, 301,
# 178 bytes). One third of the router/controller/switch triangle was reachable from every
# pod on the box while a file named `container-egress.nix` said otherwise.
#
# ⭐⭐ THE TRANSFERABLE LESSON — a boundary derived from an inventory is only as complete
# as the inventory, and network gear does not have to tell you all of its addresses. So
# the gear addresses are GONE from the ruleset; they are not a longer list now, they are
# not rules at all — the gear survives only as prose, here, where a reader looks for it.
# For the record it is `.0.2` (OC200), `.0.3` and `.28.2` (the SAME switch), `.0.4` (AP),
# and every `192.168.X.1` router leg. The deny covers all of them without being told they
# exist, which is exactly the point: so does it cover the next address nobody knows about.
#
# ⭐⭐ THERE IS NO EXCEPTION — AND ONE WAS MEASURED, SO THIS IS A DECISION, NOT AN
# OVERSIGHT. Each sidecar runs its own NetBird, so a WireGuard tunnel to a LAN-LOCAL peer
# leaves the container as 172.16.x -> 192.168.x and this policy denies it. Measured
# 2026-08-03 with `netbird status -d` inside five sidecars (hub, gitlab, nextcloud,
# jellyfin, kestra), exactly one peer was taking that path:
#
#     githubpi   P2P  host/host  172.16.18.2:51820 -> 192.168.0.5:51820   471µs
#     msa2       P2P  host/prflx 172.16.18.2:51820 -> 172.16.18.1:51820   (bridge gw)
#     nixmain, wallpi, kestra, obsidianai, gitlab-runner, phones, iPad    Relayed
#     meglaptop  P2P across the WAN, public addresses — no LAN involvement
#
# Daniel's call, 2026-08-03: **containers get no P2P at all; the msa2-nas-kopia trio is
# the estate's one sanctioned direct lane, and that is the design.** So githubpi's pair
# demotes to Relayed and the LAN keeps no container-shaped hole in it. Three things make
# that cheap rather than merely acceptable:
#
#   1. The resilience argument does not survive the topology. Keeping a P2P LAN path was
#      supposed to protect the wall's estate rollup through a WAN outage — but **wallpi
#      itself reaches the hub pod Relayed** (212 ms, measured the same day). The link
#      this would have protected has an unprotected link in front of it. And the wall's
#      behaviour there is not a loss of information: it goes STALE, with the offline
#      banner and per-card ageing that the panel was built to show. ⭐ Daniel: "the wall
#      doesn't go blind, it goes stale — that's the signal." A fresher estate card behind
#      a dead link would say nothing the staleness does not already say.
#   2. Alerting is push over the WAN (ntfy + Mailgun). A WAN outage means no alerts
#      regardless of how any two peers inside the house are talking.
#   3. The trio is untouched by construction, not by exemption: DOCKER-USER is a FORWARD
#      chain, and msa2 <-> nas <-> kopia is HOST traffic (OUTPUT). Nothing here can reach
#      it — which is also why the host's own omada collector still works.
#
# ⭐ Consequence to expect, so it does not read as a fault later: every pod's pair with
# githubpi becomes Relayed, which includes **Gatus probing the pods** — the monitoring
# plane's transport moves to the relay for container endpoints. Host-level traffic to
# githubpi (the gatus-push timers) is OUTPUT and keeps its direct path. NetBird retries a
# failed host candidate on an hourly backoff, so `manamesh-lan-deny:` lines naming
# `DST=192.168.0.5 DPT=51820` are the EXPECTED background of this policy working, not an
# anomaly. Anything else in that log is worth reading.
#
# ⭐⭐ WHY 172.16/12 IS NOT IN `privateSpaces`, THOUGH IT IS RFC1918. It is the container
# pool itself, and `net.bridge.bridge-nf-call-iptables = 1` (docker's default, verified
# on msa2) means same-bridge traffic traverses FORWARD — so denying it would drop every
# pod's app->db link. `10.0.0.0/8` IS denied: the estate has no 10.x today (verified, no
# route on msa2), which is exactly why it costs nothing to deny it before one exists.
# That is the same reasoning as the deny itself — cover the space, not the inventory.
#
# ⭐⭐ THE SECOND CHAIN — THE SAME RULE, ONE HOP INWARD (amended 2026-08-29, ADR-0068 #2).
# Lane 1 (ADR-0080) put a second kind of workload on this box: nspawn containers on veth
# "cables" (`ve-<name>`, 172.31.25x.0/24) beside the docker streets. Every one of them was
# proven over the mesh; nobody asked the cable side. Measured 2026-08-29 with a throwaway
# container on the CI street and a transient unit inside claudeusage:
#
#     pod   -> pod on another street   closed   (docker's own DOCKER chain: ! -i br-X -o br-X DROP)
#     cable -> pod                     closed   (the same rule)
#     pod   -> cable                   OPEN     claude-usage :8080 and vaultwarden :443 answered
#     cable -> cable                   OPEN     claudeusage reached vaultwarden :443
#
# Two consequences of the two open rows: obsidianai <-> claude-usage had gone P2P host/host
# over that path (the "no container P2P" decision above, silently untrue), and
# vaultwarden's acc_vaultwarden — Daniel's devices ONLY — was bypassed on the cable side.
# Daniel, 2026-08-29: every workload-to-workload path is declarative NetBird policy, and
# relayed traffic between two containers on one machine is the posture, not a cost.
#
# So MANAMESH-VETH sits beside MANAMESH-LAN in DOCKER-USER (which FORWARD jumps to for
# EVERY forwarded packet, cable-to-cable included — measured in the live chain order):
# nothing from container-land (172.16/12) may enter a cable (-o ve-+), and nothing from a
# cable may reach container-land (-i ve-+). Keyed on the INTERFACE PREFIX, not a member
# list — the same lesson as the gear above: a container that does not exist yet is
# covered the day it does. Untouched by construction: the internet and the WireGuard /
# relay return path (public sources), the host's own lanes (OUTPUT and INPUT never traverse
# FORWARD), and docker's streets among themselves (no ve- on either side). Expect
# `manamesh-veth-deny:` lines for DPT=51820 as pod and container peers retry their host
# candidates and settle on the relay — the policy's receipt, like the githubpi trickle.
# A service's inbound consumers are therefore exactly the peers netbird/ grants; a
# host-side consumer with no identity of its own (a CI job) borrows its runner's
# ([[ci-reach-via-runner]]).
#
# LIMITS, stated rather than implied.
#   * FORWARD-path only. `network_mode: host` containers bypass it, as does the host
#     itself: omada-stats is a host timer and is deliberately unaffected — it still
#     reaches the OC200 and the gateway.
#   * `192.168.28.3` is msa2's OWN address, so a packet from a container to it is
#     delivered locally (PREROUTING -> INPUT); FORWARD is never traversed and this chain
#     never sees it. Not worth chasing: a container reaches the host through its bridge
#     gateway regardless, which is inherent to bridged networking.
#   * IPv4 only, and that is currently complete: no docker network on msa2 has IPv6
#     enabled (verified 2026-08-03), so a bridged container has no v6 path off its
#     bridge — its only v6 address is the mesh ULA on wt0. If docker IPv6 is ever turned
#     on, this policy needs an ip6tables twin; the v6 FORWARD policy is ACCEPT today.
#   * Keyed on the SOURCE being a docker pool, which ADR-0063 pins to 172.16/12. An
#     assertion below fails the build if a declared pool escapes `containerSources`, so
#     the two cannot drift apart silently.
#
# OPS.
#   iptables -S MANAMESH-LAN                              # the live policy, in order
#   iptables -S MANAMESH-VETH                             # the cable half (ADR-0068 #2)
#   journalctl -k --since -24h | grep manamesh-lan-deny   # what was denied (sampled)
#   journalctl -k --since -24h | grep manamesh-veth-deny  # local paths denied (sampled)
#   docker exec hub-sidecar netbird status -d             # every peer Relayed or bridge-
#                                                         # local: no container P2P is
#                                                         # the intended steady state
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.containerEgress;

  chain = "MANAMESH-LAN";
  vethChain = "MANAMESH-VETH";

  declaredPools =
    map (p: p.base)
      (config.virtualisation.docker.daemon.settings.default-address-pools or [ ]);

  # ORDER IS THE POLICY, and there is very little of it: a sampled log of what is about
  # to be denied, then the deny. No RETURN, no ACCEPT, no host, no port — a container has
  # no path into private address space at all, which is the property that cannot rot.
  rules =
    let
      forEachSource = f: lib.concatMap f cfg.containerSources;
    in
    lib.optionals cfg.logDenied (forEachSource (src: map (space:
      ''iptables -A ${chain} -s ${src} -d ${space} \
          -m limit --limit 6/hour --limit-burst 3 \
          -m comment --comment "manamesh: sampled record of a denied reach" \
          -j LOG --log-prefix "manamesh-lan-deny: " --log-level 4''
    ) cfg.privateSpaces))
    ++ forEachSource (src: map (space:
      ''iptables -A ${chain} -s ${src} -d ${space} \
          -m comment --comment "manamesh: private space off-limits to containers" -j DROP''
    ) cfg.privateSpaces);

  # The second chain (header: THE SECOND CHAIN). Two matches per container-land space,
  # one per direction, keyed on the veth prefix; a sampled LOG ahead of each DROP, exactly
  # the LAN chain's shape. No port, no protocol, no member list.
  vethMatches = lib.concatMap (space: [
    { m = "-o ve-+ -s ${space}"; why = "container-land may not enter a lane-1 cable"; }
    { m = "-i ve-+ -d ${space}"; why = "a lane-1 cable may not reach container-land"; }
  ]) cfg.containerSources;
  vethRules =
    lib.optionals cfg.logDenied (map (x:
      ''iptables -A ${vethChain} ${x.m} \
          -m limit --limit 6/hour --limit-burst 3 \
          -m comment --comment "manamesh: sampled record of a denied local path" \
          -j LOG --log-prefix "manamesh-veth-deny: " --log-level 4''
    ) vethMatches)
    ++ map (x:
      ''iptables -A ${vethChain} ${x.m} \
          -m comment --comment "manamesh: ${x.why}" -j DROP''
    ) vethMatches;
in
{
  options.manamesh.containerEgress = {
    enable = lib.mkEnableOption ''
      denying container-originated traffic to private address space, with no exception.
      Internet egress and mesh traffic are untouched; a LAN-local mesh peer simply
      becomes Relayed like every other peer
    '';

    containerSources = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ "172.16.0.0/12" ];
      description = ''
        The docker address pools (ADR-0063). Matching on the SOURCE rather than the
        interface keeps this correct as bridges come and go — a pod restart renumbers its
        bridge, and ADR-0063's reboot behaviour recreates networks wholesale. An
        assertion fails the build if dockerd is told to use a pool that is not covered
        here, so a pool change cannot silently shrink the policy.
      '';
    };

    privateSpaces = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ "192.168.0.0/16" "10.0.0.0/8" ];
      description = ''
        The address space containers are denied. `192.168.0.0/16` is the estate's LAN;
        `10.0.0.0/8` is empty here and is denied precisely because it is empty — a VLAN
        added there later is covered the day it appears, with no edit and no symptom to
        notice.

        ⭐ `172.16.0.0/12` is deliberately absent even though it is RFC1918: it is the
        container pool itself, and same-bridge traffic traverses FORWARD, so denying it
        would cut every pod's app-to-database link. See the header.
      '';
    };

    vethIsolation = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Deny every local path between container-land and a lane-1 container's veth cable,
        in both directions (the MANAMESH-VETH chain; header: THE SECOND CHAIN). A lane-1
        service is then reachable over the mesh only, so its inbound consumers are exactly
        the peers `netbird/` grants. Off is the rollback lever, not a mode.
      '';
    };

    logDenied = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Log a sampled line (6/hour) for traffic the deny is about to drop — the only
        visibility there is into what containers reach for, since nothing here can be
        reached. It turns "a pod tried to talk to the controller" into an event rather
        than a non-event.

        ⭐ Expect a steady trickle of `DST=192.168.0.5 DPT=51820`: that is NetBird
        retrying githubpi's LAN host candidate on its hourly backoff and being denied,
        which is this policy working as designed. Anything else in the log is worth
        reading.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = lib.all (pool: lib.elem pool cfg.containerSources) declaredPools;
        message = ''
          manamesh.containerEgress: dockerd is configured with an address pool that
          containerSources does not cover (declared: ${lib.concatStringsSep ", " declaredPools};
          covered: ${lib.concatStringsSep ", " cfg.containerSources}). Containers in the
          uncovered pool would reach the LAN unfiltered. Add the pool to
          containerSources, or keep ADR-0063's 172.16.0.0/12.
        '';
      }
    ];

    # A named chain rather than rules spliced into DOCKER-USER directly: it makes the
    # whole policy greppable in one place (`iptables -S MANAMESH-LAN`), and it lets a
    # re-run rebuild the policy atomically without having to know which of its own rules
    # it added last time.
    systemd.services.manamesh-container-egress = {
      description = "Deny container-originated traffic to private address space";
      after = [ "docker.service" ];
      requires = [ "docker.service" ];
      wantedBy = [ "multi-user.target" ];
      # DOCKER-USER is created by dockerd, and dockerd recreates it on restart — so this
      # must re-run whenever docker does, not just at boot.
      partOf = [ "docker.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      path = [ pkgs.iptables ];
      script = ''
        set -eu

        # MIGRATION (#789 -> ADR-0068): the chain used to be called MANAMESH-GEAR. A
        # switch installs this unit's new definition before stopping the old one, so the
        # old preStop no longer knows that name — without this, the previous chain would
        # stay hooked into DOCKER-USER until a reboot, enforcing a stale policy nobody
        # can see in this file. Tolerant of every state, including "already gone".
        iptables -D DOCKER-USER -j MANAMESH-GEAR 2>/dev/null || true
        iptables -F MANAMESH-GEAR 2>/dev/null || true
        iptables -X MANAMESH-GEAR 2>/dev/null || true

        # Build (or rebuild) our own chain from scratch — idempotent by construction.
        iptables -N ${chain} 2>/dev/null || iptables -F ${chain}

        ${lib.concatStringsSep "\n" rules}

        # DOCKER-USER belongs to dockerd, and `requires`+`after` should mean it exists by
        # now — but "docker.service is active" and "dockerd has finished writing its
        # iptables chains" are not the same instant. Create it tolerantly rather than bet
        # on that: under `set -e` a missing chain would fail this unit, and a failed
        # activation rolls the whole deploy back and can quarantine the host. dockerd is
        # equally tolerant of finding the chain already there.
        iptables -N DOCKER-USER 2>/dev/null || true

        # Hook it in exactly once, at the top. `-C` is the idempotence test; without it a
        # docker restart would stack a second jump every time.
        iptables -C DOCKER-USER -j ${chain} 2>/dev/null \
          || iptables -I DOCKER-USER 1 -j ${chain}

        # The second chain, rebuilt the same way and hooked right behind the first. Both
        # chains only ever DROP, so their order decides nothing but the log line's name.
        ${lib.optionalString cfg.vethIsolation ''
          iptables -N ${vethChain} 2>/dev/null || iptables -F ${vethChain}
          ${lib.concatStringsSep "\n" vethRules}
          iptables -C DOCKER-USER -j ${vethChain} 2>/dev/null \
            || iptables -I DOCKER-USER 2 -j ${vethChain}
        ''}
        ${lib.optionalString (!cfg.vethIsolation) ''
          # vethIsolation is off: leave no stale copy of the chain behind.
          iptables -D DOCKER-USER -j ${vethChain} 2>/dev/null || true
          iptables -F ${vethChain} 2>/dev/null || true
          iptables -X ${vethChain} 2>/dev/null || true
        ''}
      '';
      # Leaving the rules in place on stop would make a `systemctl stop` look like it did
      # nothing; unhooking makes the switch honest and keeps a rollback clean.
      preStop = ''
        iptables -D DOCKER-USER -j ${chain} 2>/dev/null || true
        iptables -F ${chain} 2>/dev/null || true
        iptables -X ${chain} 2>/dev/null || true
        iptables -D DOCKER-USER -j ${vethChain} 2>/dev/null || true
        iptables -F ${vethChain} 2>/dev/null || true
        iptables -X ${vethChain} 2>/dev/null || true
      '';
    };
  };
}
