# hosts/msa2/container-egress.nix — containers may not talk to the network gear.
#
# WHY. Every pod on msa2 sits on a docker bridge in 172.16/12 (ADR-0063) behind an
# ordinary MASQUERADE, which means it inherits the host's whole LAN reach for free.
# Measured from inside `hub-nginx` on 2026-08-03 — a container whose entire job is to
# read three local files and reverse-proxy two mesh peers:
#
#     192.168.0.2:443   REACHABLE   (the OC200 served it a login page)
#     192.168.0.2:8043  REACHABLE
#     192.168.0.1:443   REACHABLE
#     192.168.0.3:443   REACHABLE
#     192.168.28.1:443  REACHABLE   (the router answers on every leg it serves)
#
# No container escape is needed for any of that. It matters because the estate's
# containment story for the router/controller/switch triangle is physical — the
# controller admin password is sealed beside the router with intrusion detection — so
# the gear's *pre-auth web stack* is the remaining remote surface, and consumer network
# firmware is not what you want a compromised container able to reach. The triangle is
# also outside both safety nets: not declarative (no rebuild from git) and not covered
# by the power-cut containment, since it keeps running and is what a restored-clean
# machine trusts on reconnect. See KNOWN-DEFERRED-TODOS.md, "The router/controller/switch
# triangle is outside the containment model".
#
# ⭐⭐⭐ WHY THIS IS NOT `-d 192.168.0.0/16`, OR EVEN `/24`.
# The obvious blanket rule is WRONG here, twice over:
#
#   1. `192.168.0.5` is **githubpi** — a mesh peer living inside the management subnet.
#      A `192.168.0.0/24` drop would cut the pods' direct path to it, and the hub pod
#      proxies /api/estate to that very peer.
#   2. Several mesh peers are LAN-local. Each sidecar runs its own NetBird, so a direct
#      WireGuard tunnel to a LAN peer leaves the container as 172.16.x -> 192.168.x and
#      would be dropped by a /16 rule — pushing that traffic onto a third-party relay.
#      ADR-0063 records exactly this ("NetBird permanently relayed"), and hard-P2P is an
#      estate principle, not a preference.
#
# ⭐⭐ THE REAL SUBNET MAP, read off the controller 2026-08-03 rather than assumed — an
# earlier draft of this file guessed it and got it wrong (it claimed 192.168.8.x was
# "wallpi's wired subnet"; wallpi is on wifi at 192.168.35.5):
#
#     192.168.0.x   management VLAN — OC200 .0.2, switch .0.3, AP .0.4, **githubpi .0.5**
#     192.168.13.x  .13.2 (unidentified wired device)
#     192.168.25.x  nas .25.3
#     192.168.27.x  kopia .27.3
#     192.168.28.x  msa2 .28.3
#     192.168.30.x  wifi — iPad and friends
#     192.168.35.x  wifi — wallpi .35.5, nixci .35.9, phones/PCs
#
# ⭐ NOTE for the storage/backup lanes: **msa2 <-> nas <-> kopia is untouched by this
# file**, on two independent grounds. Those hosts are .3 on their own VLANs, never a
# gear address; and the NFS automount and the kopia client are HOST services, so their
# traffic is never FORWARDed and never reaches DOCKER-USER at all. Verified live: a
# container cannot reach .25.3 or .27.3 today regardless (inter-VLAN ACLs).
#
# ⭐⭐ WHY u32 FOR THE ROUTER RATHER THAN A LIST OF LEGS. The gateway answers on `.1` of
# every subnet it serves, so a hand-list of legs is incomplete the moment a VLAN is
# added — silently, with no symptom. `-m u32 "16&0xff=1"` matches the low byte of the
# destination address, i.e. every `192.168.X.1`, present and future, in one rule. It
# rests on one invariant worth stating: **no host is ever at `.1` — that is the router**.
# True of all thirteen clients the controller currently lists. If that ever stops being
# true, this rule would block that host.
#
# LIMITS, stated rather than implied. This is a FORWARD-path control (DOCKER-USER), so
# it covers bridged containers only: anything on `network_mode: host` bypasses it, as
# does the host itself — omada-stats is a host timer and is deliberately unaffected, it
# still reaches the OC200 and the gateway. The rule keys on the source being 172.16/12,
# which holds because ADR-0063 pins the docker pools there and forbids 192.168.* pools.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.containerEgress;
in
{
  options.manamesh.containerEgress = {
    blockNetworkGear = lib.mkEnableOption ''
      dropping container-originated traffic to the Omada gear's management addresses
    '';

    containerSources = lib.mkOption {
      type = lib.types.str;
      default = "172.16.0.0/12";
      description = ''
        The docker address pool (ADR-0063). Matching on the SOURCE rather than the
        interface keeps this correct as bridges come and go — a pod restart renumbers
        its bridge, and ADR-0063's reboot behaviour recreates networks wholesale.
      '';
    };

    gear = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [
        "192.168.0.2"   # OC200 controller (also answers :8043)
        "192.168.0.3"   # SG2008P switch
        "192.168.0.4"   # EAP650 AP
      ];
      description = ''
        Gear that is NOT at a `.1` — the controller, switch and AP sit at fixed
        management addresses on the management VLAN, so they are named individually.
        The gateway is not listed here; `blockRouterLegs` covers every one of its legs.

        ⭐ `192.168.0.5` is ABSENT ON PURPOSE — that is githubpi, a mesh peer that
        happens to sit in the management subnet. Do not "tidy" this list into
        192.168.0.0/24; see the header.
      '';
    };

    lanSpace = lib.mkOption {
      type = lib.types.str;
      default = "192.168.0.0/16";
      description = "The address space the router's per-subnet legs live in.";
    };

    blockRouterLegs = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Drop container traffic to every `${"\${lanSpace}"}` address ending in `.1` — the
        gateway's leg on each subnet it serves — via a single u32 match on the low byte
        of the destination address.

        A hand-written list of legs was the first attempt and it was both WRONG (it
        guessed 192.168.8.x was wallpi's subnet; wallpi is on wifi at .35.5) and
        incomplete-by-design: the estate has seven subnets, and adding an eighth would
        silently leave its leg reachable. One rule covers them all, now and later.

        Rests on the invariant that no HOST is ever at `.1`. True of every client the
        controller lists; if it stops being true, that host would be blocked.
      '';
    };
  };

  config = lib.mkIf cfg.blockNetworkGear {
    # A named chain rather than rules spliced into DOCKER-USER directly: it makes the
    # whole policy greppable in one place (`iptables -S MANAMESH-GEAR`), and it lets a
    # re-run rebuild the policy atomically without having to know which of its own
    # rules it added last time.
    systemd.services.manamesh-container-egress = {
      description = "Deny container-originated traffic to the Omada network gear";
      after = [ "docker.service" ];
      requires = [ "docker.service" ];
      wantedBy = [ "multi-user.target" ];
      # DOCKER-USER is created by dockerd, and dockerd recreates it on restart — so
      # this must re-run whenever docker does, not just at boot.
      partOf = [ "docker.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      path = [ pkgs.iptables ];
      script = ''
        set -eu

        # Build (or rebuild) our own chain from scratch — idempotent by construction.
        iptables -N MANAMESH-GEAR 2>/dev/null || iptables -F MANAMESH-GEAR
        ${lib.concatMapStringsSep "\n" (ip: ''
          iptables -A MANAMESH-GEAR -s ${cfg.containerSources} -d ${ip} \
            -m comment --comment "manamesh: gear off-limits to containers" -j DROP
        '') cfg.gear}
        ${lib.optionalString cfg.blockRouterLegs ''
          # Every router leg in one rule: u32 loads the 4 bytes at IP-header offset 16
          # (the destination address) and masks the low byte, so this matches
          # ${cfg.lanSpace} hosts ending in .1 — and nothing else. Hosts live at .2+.
          iptables -A MANAMESH-GEAR -s ${cfg.containerSources} -d ${cfg.lanSpace} \
            -m u32 --u32 "16&0x000000ff=1" \
            -m comment --comment "manamesh: router legs off-limits to containers" -j DROP
        ''}

        # DOCKER-USER belongs to dockerd, and `requires`+`after` should mean it exists
        # by now — but "docker.service is active" and "dockerd has finished writing its
        # iptables chains" are not the same instant. Create it tolerantly rather than
        # bet on that: under `set -e` a missing chain would fail this unit, and a failed
        # activation rolls the whole deploy back and can quarantine the host. dockerd
        # is equally tolerant of finding the chain already there.
        iptables -N DOCKER-USER 2>/dev/null || true

        # Hook it in exactly once, at the top. `-C` is the idempotence test; without it
        # a docker restart would stack a second jump every time.
        iptables -C DOCKER-USER -j MANAMESH-GEAR 2>/dev/null \
          || iptables -I DOCKER-USER 1 -j MANAMESH-GEAR
      '';
      # Leaving the rules in place on stop would make a `systemctl stop` look like it
      # did nothing; unhooking makes the switch honest and keeps a rollback clean.
      preStop = ''
        iptables -D DOCKER-USER -j MANAMESH-GEAR 2>/dev/null || true
        iptables -F MANAMESH-GEAR 2>/dev/null || true
        iptables -X MANAMESH-GEAR 2>/dev/null || true
      '';
    };
  };
}
