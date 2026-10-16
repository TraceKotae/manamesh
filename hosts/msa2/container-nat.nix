# hosts/msa2/container-nat.nix — ONE unit owns the veth egress for EVERY lane-1
# container (ADR-0080), and each `app/<svc>/container.nix` contributes only its own
# member entry.
#
# ⭐⭐ WHY THIS FILE EXISTS AT ALL — the first container could not reveal the bug, and
# the second one would have paid for it silently. dndlog shipped its NAT as a
# per-service unit whose script opens with:
#
#     iptables -t nat -N MANAMESH-CTR-NAT 2>/dev/null || iptables -t nat -F MANAMESH-CTR-NAT
#
# A chain name with no service in it, FLUSHED on every start and `-X`'d on every stop.
# With one container that is correct and reads as tidy. With two it is a live-fire
# footgun: vault's copy of the same unit would wipe dndlog's MASQUERADE rule the moment
# it started, dndlog's in-container NetBird client would lose its path to the control
# plane, and the peer would fall off the mesh — during a landing whose diff mentions
# nothing but vault. Measured on msa2 2026-08-23 before the migration: both chains held
# exactly one rule each, dndlog's.
#
# ⭐ THE FIX IS SHAPE, NOT CARE. Per-service chain names (MANAMESH-CTR-NAT-vault) would
# also work and would keep N units — but it leaves the next author one forgotten suffix
# away from the same outage, which is the definition of a default rather than an
# enforcement (CLAUDE.md: fix the class, not the instance). One unit that renders every
# member cannot collide with itself: adding the third container is one member line, and
# there is no second writer of the chain to race.
#
# WHAT A MEMBER BUYS, and its two halves:
#   * nat  — MASQUERADE the container's /24 out the uplink, so its NetBird client can
#            reach the control plane and the relays. NOT `networking.nat`: that option's
#            internalInterfaces feeds dhcpcd's config, and a live switch then restarts
#            dhcpcd, whose stop deletes msa2's default route (measured 2026-08-22,
#            ~75 min dark — CLAUDE.md's restart-footprint lesson). Own-chain rules in a
#            oneshot touch neither dhcpcd nor the firewall unit.
#   * filter — explicit FORWARD accepts for the veth: the only way a cable's traffic and
#            its replies cross msa2, whose FORWARD policy is DROP (ADR-0068 #11,
#            modules/base.nix) — a new connection from the LAN to a cable meets none.
#            APPENDED (-A), never inserted: DOCKER-USER carries ADR-0068's MANAMESH-LAN
#            fence at the top of FORWARD and must keep denying these /24s their reach
#            into private space BEFORE anything here accepts.
#
# The members' subnets live at the TOP of ADR-0063's 172.16.0.0/12 and grow DOWNWARD
# (dndlog .255, vault .254) while docker's pool allocator grows UP from 172.16.0.0 a /24
# at a time (allocated through 172.16.24.0/24 on 2026-08-23). Same /12 on purpose: the
# fence keys on source 172.16/12, so a lane-1 container is covered by it with no new
# rule — the assertion below is what keeps that true rather than hoped.
#
# dockerd sets ip_forward too, but lane 1 has no docker in it — the sysctl is asserted
# here so a container's egress never silently depends on another runtime's daemon flag.
#
# OPS.
#   iptables -t nat -S MANAMESH-VETH-NAT     # every member's masquerade, in order
#   iptables -S MANAMESH-VETH-FWD            # the veth accepts
#   systemctl status manamesh-container-nat  # one unit, all members
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.containerNat;

  natChain = "MANAMESH-VETH-NAT";
  fwdChain = "MANAMESH-VETH-FWD";

  # The names dndlog's per-service unit owned before this file. Unhooked tolerantly at
  # every start, for the same reason container-egress.nix unhooks MANAMESH-GEAR: a
  # switch installs the new unit's definition before stopping the old one, so the old
  # preStop no longer knows the name it created — without this the stale chain would
  # stay hooked into POSTROUTING until a reboot, masquerading by rules nobody can find
  # in the tree.
  legacyChains = [
    { table = "nat"; parent = "POSTROUTING"; name = "MANAMESH-CTR-NAT"; }
    { table = "filter"; parent = "FORWARD"; name = "MANAMESH-CTR-FWD"; }
  ];

  t = table: lib.optionalString (table == "nat") "-t nat ";

  unhook = c: ''
    iptables ${t c.table}-D ${c.parent} -j ${c.name} 2>/dev/null || true
    iptables ${t c.table}-F ${c.name} 2>/dev/null || true
    iptables ${t c.table}-X ${c.name} 2>/dev/null || true
  '';

  memberRules = m: ''
    iptables -t nat -A ${natChain} -s ${m.subnet} -o ${cfg.uplink} \
      -m comment --comment "manamesh: ${m.name} container egress" -j MASQUERADE
    iptables -A ${fwdChain} -i ve-${m.name} \
      -m comment --comment "manamesh: ${m.name} container egress" -j ACCEPT
    iptables -A ${fwdChain} -o ve-${m.name} -m conntrack --ctstate RELATED,ESTABLISHED \
      -m comment --comment "manamesh: ${m.name} container return path" -j ACCEPT
  '';

  names = map (m: m.name) cfg.members;
  subnets = map (m: m.subnet) cfg.members;

  # 172.16.0.0/12 is 172.16.x.x through 172.31.x.x — two octets decide it, so the check
  # is exact rather than approximate, and it is the SAME space container-egress.nix keys
  # its fence on. A member outside it would masquerade fine and sit outside the LAN deny.
  inFence = subnet:
    let o = lib.splitString "." subnet;
    in lib.length o == 4 && lib.head o == "172"
      && (let b = lib.toInt (lib.elemAt o 1); in b >= 16 && b <= 31);
in
{
  options.manamesh.containerNat = {
    uplink = lib.mkOption {
      type = lib.types.str;
      default = "enp3s0";
      description = ''
        The interface members masquerade out of — msa2's WAN NIC. Named rather than
        derived: a rule that silently follows the default route would follow it into a
        rebuild too.
      '';
    };

    members = lib.mkOption {
      default = [ ];
      description = ''
        The lane-1 containers that need a way out. Each `app/<svc>/container.nix`
        appends its own entry, nix merges the list, and this module renders one unit
        from all of them — so a service's own file stays the home of its own facts
        (ADR-0073 rule 6) without a second writer of the shared chain existing.
      '';
      type = lib.types.listOf (lib.types.submodule {
        options = {
          name = lib.mkOption {
            type = lib.types.str;
            description = "The container's name — `containers.<name>`, so the veth is ve-<name>.";
          };
          subnet = lib.mkOption {
            type = lib.types.str;
            example = "172.31.254.0/24";
            description = ''
              The container's veth /24, inside ADR-0063's 172.16.0.0/12 and allocated
              DOWNWARD from the top so docker's upward-growing pool cannot reach it.
            '';
          };
        };
      });
    };
  };

  config = lib.mkIf (cfg.members != [ ]) {
    assertions = [
      {
        assertion = lib.length (lib.unique subnets) == lib.length subnets;
        message = ''
          manamesh.containerNat: two containers declare the same veth subnet
          (${lib.concatStringsSep ", " subnets}). They would masquerade as each other and
          the second container's traffic would return to the first.
        '';
      }
      {
        assertion = lib.length (lib.unique names) == lib.length names;
        message = ''
          manamesh.containerNat: duplicate member name in
          ${lib.concatStringsSep ", " names} — one veth cannot serve two members.
        '';
      }
      {
        assertion = lib.all inFence subnets;
        message = ''
          manamesh.containerNat: a member subnet is outside ADR-0063's 172.16.0.0/12
          (declared: ${lib.concatStringsSep ", " subnets}). ADR-0068's MANAMESH-LAN fence
          keys on that source range, so the container would masquerade to the internet
          AND keep an unfenced path into the LAN. Renumber the container, or extend
          manamesh.containerEgress.containerSources deliberately and say why.
        '';
      }
      {
        assertion = lib.all (n: config.containers ? ${n}) names;
        message = ''
          manamesh.containerNat: a member names a container that does not exist
          (members: ${lib.concatStringsSep ", " names}; declared: ${
            lib.concatStringsSep ", " (lib.attrNames config.containers)}). The rules would
          reference a veth nothing ever creates — egress that looks configured and is not.
        '';
      }
      {
        # ve-<name> and vb-<name> must fit IFNAMSIZ (16 incl. NUL); the container module
        # itself truncates silently, which turns into rules matching an interface name
        # that never appears. ADR-0080's lane-1 hygiene rule, enforced where the
        # interface name is actually written down.
        assertion = lib.all (n: lib.stringLength n <= 11) names;
        message = ''
          manamesh.containerNat: container name longer than 11 characters
          (${lib.concatStringsSep ", " names}). `ve-<name>` would exceed IFNAMSIZ and the
          kernel's truncated name would not match these rules.
        '';
      }
    ];

    boot.kernel.sysctl."net.ipv4.ip_forward" = true;

    systemd.services.manamesh-container-nat = {
      description = "veth egress for every lane-1 container (own-chain NAT, never networking.nat)";
      wantedBy = [ "multi-user.target" ];
      before = map (m: "container@${m.name}.service") cfg.members;
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      path = [ pkgs.iptables ];
      script = ''
        set -eu

        # Pre-this-file per-service chains, unhooked wherever they survive a switch. The
        # `|| true`s guard cleanup of objects whose expected state is "already gone" —
        # not a read whose failure could be mistaken for success (CLAUDE.md's bare-|| true
        # lesson); the rebuild below is what establishes the policy, and it cannot pass
        # while failing.
        ${lib.concatMapStringsSep "\n" unhook legacyChains}

        # Rebuilt from scratch, atomically, every start — idempotent by construction, and
        # no member's rules can outlive its member.
        iptables -t nat -N ${natChain} 2>/dev/null || iptables -t nat -F ${natChain}
        iptables -N ${fwdChain} 2>/dev/null || iptables -F ${fwdChain}

        ${lib.concatMapStringsSep "\n" memberRules cfg.members}

        # Hooked exactly once — `-C` is the idempotence test. POSTROUTING and FORWARD are
        # built-in chains docker does not flush, so no partOf coupling to docker.service
        # is needed here (unlike DOCKER-USER, which dockerd recreates).
        iptables -t nat -C POSTROUTING -j ${natChain} 2>/dev/null \
          || iptables -t nat -A POSTROUTING -j ${natChain}
        iptables -C FORWARD -j ${fwdChain} 2>/dev/null \
          || iptables -A FORWARD -j ${fwdChain}
      '';
      # Unhook on stop so a rollback generation without this unit leaves no orphaned
      # rules — the container-egress honesty pattern.
      preStop = ''
        iptables -t nat -D POSTROUTING -j ${natChain} 2>/dev/null || true
        iptables -t nat -F ${natChain} 2>/dev/null || true
        iptables -t nat -X ${natChain} 2>/dev/null || true
        iptables -D FORWARD -j ${fwdChain} 2>/dev/null || true
        iptables -F ${fwdChain} 2>/dev/null || true
        iptables -X ${fwdChain} 2>/dev/null || true
      '';
    };
  };
}
