# modules/own-resolver.nix — a box looks names up through a resolver of its own (ADR-0105):
# unbound on the box's loopback, which looks every name up from the root servers itself and
# checks the signatures on the answers; resolved stays the box's lookup and asks unbound, and
# nothing else, for every name the mesh does not hold.
#
# WHY A RESOLVER OF ITS OWN. A NetBird client is handed `rels://relay.netbird.io:443`, and Route
# 53 answers that name by where the asking resolver seems to be: from the house's own address,
# Frankfurt; through a resolver that hides the house, now and then Madrid or Chicago, and the
# client keeps what it drew until it connects again (netbird/README.md, «Relays»). unbound asks
# from the house's own address, and no outside company sees the box's lookups.
#
# THE ROAD, unchanged but for its last step. Whatever on the box looks a name up asks resolved's
# stub, 127.0.0.53: the host's own programs, NetBird's agent — its cache of its own names asks the
# OS resolver whenever NetBird is not the box's resolver (client 0.83.2,
# client/internal/dns/mgmt/mgmt.go) — and every pod, whose lookups dockerd asks the stub for from
# the host's side (`ExtServers: [host(127.0.0.53)]`). resolved sends the mesh's names to NetBird
# on wt0, as before, and every other name to unbound on 127.0.0.1, which no container can reach:
# the loopback is the host's own, and no door opens for this (ADR-0068).
#
# A BOX THAT RAN WITHOUT RESOLVED — nas and kopia, whose glibc asked the public pair their lease
# named (ADR-0105's amendment of 2026-12-01) — gets it from this module, so every box has the one
# shape: the same delegate, health line and row read. Turning resolved on changes dhcpcd's unit
# (resolved swaps the resolvconf NixOS puts on dhcpcd's path), and dhcpcd is one of deploy-pull's
# switch inhibitors, so that landing stages and goes live at the box's next reboot, never at a
# switch. Their agents stay hardened, and resolved refuses them as it refuses dhcpcd (below), so
# they program no mesh zone: the hosts-file pins still carry the mesh names those boxes call.
#
# THE LEASE'S SERVERS. dhcpcd hands the servers its lease names — the router on msa2's network,
# a public pair on nas's and kopia's — to the resolvconf on its path, which with resolved on is
# systemd's: it asks resolved to set them on the LAN link, where they would answer any name beside
# unbound. resolved refuses (`Failed to set DNS configuration: Access denied` in dhcpcd's journal,
# twice in msa2's boot of 2026-11-29), because polkit is off and the rule NixOS ships to let dhcpcd
# through is a polkit rule. That refusal is what keeps unbound alone, so an assertion below holds
# it: a box that turns polkit on turns dhcpcd's hook off (`nohook resolv.conf`, dhcpcd.conf(5) —
# a change to dhcpcd's unit, so it stages and owes the box a reboot).
#
# NETBIRD'S NAMES KEEP A PUBLIC FALLBACK — THE ONE (Daniel, 2026-11-29: "as recommended."). A
# box whose resolver answers nothing loses its relays at their next re-dial and the mesh at its
# next start, and is then reached at its console, since the LAN takes the mesh's port alone. So
# the delegate `netbird` sends `netbird.io` to unbound first and, when unbound does not answer,
# to Google and Quad9's 9.9.9.11, which pass the house's /24 on and so draw Frankfurt too. resolved
# stays on whichever server last answered, so after a blip NetBird's names may sit on the public
# pair until resolved next reloads or the box reboots — by design, for these names alone. An
# assertion below refuses this module without that fallback.
#
# BOOT ORDER. unbound starts before every NetBird client of the box — the host's agent, or a
# container's client — so the client's first lookups find it and the delegate is not moved onto
# the public pair at every boot. Declared on unbound's side, so the client's own unit is
# untouched and no landing restarts it for this. Any other unit that looks a name up as it
# starts orders itself after nss-lookup.target, which unbound starts before (systemd.special(7)):
# with no public server behind it, resolved fails such a lookup at once while unbound is still
# starting — its trust anchor's update alone took 5 s in a container whose cable is not yet in
# (2026-11-30), and claude-usage's meter, after network-online.target alone, found no resolver.
#
# THE DEPLOY HEALTH CHECK asks the stub for a name unbound answers from its own configuration,
# with resolved's cache bypassed: it proves resolved reaches unbound and unbound answers, and it
# needs no internet, so a landing during a WAN outage is not rolled back for it. Its failure is
# fired at build (checks.own-resolver-health-line) and by hand with unbound stopped, on msa2
# (2026-11-30) and on nas (2026-12-01).
# What it cannot see — unbound up but unable to reach the root — is the row `mesh_relays`.
#
# IN A LANE-1 CONTAINER the same module runs, imported into the container's own configuration
# ([[own-resolver-lane1]]). A container reaches its host on the mesh's port alone (ADR-0068 #3),
# so msa2's unbound cannot serve it: it runs one of its own on its own loopback, which asks the
# root servers from the house's address through msa2's NAT, as the host's does. A container has
# no deploy health check of its own, so the host's asks each container that runs the resolver
# the same question from outside — `systemd-run -M`, with `--collect`, so an ask that fails
# leaves no failed unit inside for msa2's health sweep — and a switch that leaves one container
# unable to look names up rolls the host back whole (Daniel, 2026-11-30: "ok"). Each container's
# line fails at build like the host's, and failed on claudeusage by hand with its unbound
# stopped.
{ config, lib, pkgs, options, ... }:
let
  cfg = config.manamesh.ownResolver;
  # The name unbound answers itself. home.arpa is the special-use zone for a home's own names
  # (RFC 8375); resolved sends it to its servers like any other name (measured on msa2,
  # 2026-11-30: one transaction each, where `.invalid` is answered by resolved itself).
  probeName = "probe.resolver.home.arpa";
  # The question the health check asks a stub, resolved's cache bypassed; `systemd` is the
  # package of the system it is asked in.
  query = systemd: "${systemd}/bin/resolvectl query --cache=no --search=no --legend=no -t A ${probeName}";
  # The box's lane-1 containers that run the resolver too.
  containers = lib.filterAttrs (_: c: c.config.manamesh.ownResolver.enable or false) config.containers;
  delegate = config.services.resolved.dnsDelegates.netbird.Delegate or { };
  words = value: lib.concatMap (lib.splitString " ") (lib.toList value);
in
{
  options.manamesh.ownResolver = {
    enable = lib.mkEnableOption "a resolver of the box's own: unbound behind resolved (ADR-0105)";

    healthCheck = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "${query config.systemd.package} >/dev/null";
      description = ''
        The deploy health check's line for the resolver (modules/deploy-pull/health.nix): the
        stub answers a name unbound holds itself. Read by checks.own-resolver-health-line, which
        fires its failure at build.
      '';
    };

    containerHealthChecks = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      readOnly = true;
      default = lib.mapAttrs
        (name: c: "${config.systemd.package}/bin/systemd-run --machine=${name} --wait --pipe --quiet --collect -- ${query c.config.systemd.package} >/dev/null")
        containers;
      description = ''
        The deploy health check's line for each of the box's lane-1 containers that run the
        resolver, by container: the container's own stub answers the name its unbound holds
        itself, asked from the host. Read by checks.own-resolver-health-line, which fires each
        one's failure at build.
      '';
    };
  };

  config = lib.mkIf cfg.enable (lib.mkMerge [{
    services.unbound = {
      enable = true;
      # resolved stays the box's lookup (below); this only stops the module from naming unbound
      # to resolvconf, which resolved switches off.
      resolveLocalQueries = false;
      settings.server = {
        interface = [ "127.0.0.1" ];
        access-control = [ "127.0.0.0/8 allow" ];
        # The box has no IPv6 route (msa2, 2026-11-30; nas and kopia, 2026-12-01); a resolver
        # that tried the root's IPv6 addresses would wait on each before falling back.
        do-ip6 = false;
        local-zone = [ ''"resolver.home.arpa." static'' ];
        local-data = [ ''"${probeName}. A 127.0.0.1"'' ];
      };
    };
    systemd.services.unbound.before =
      map (client: "${client.service.name}.service") (lib.attrValues config.services.netbird.clients);

    # resolved is the box's lookup, and asks unbound (above). msa2 and the lane-1 containers ran it
    # already; on nas and kopia this turns it on («A box that ran without resolved», above).
    services.resolved.enable = true;
    services.resolved.settings.Resolve = {
      DNS = [ "127.0.0.1" ];
      # No public server stands in when unbound does not answer (Daniel, 2026-11-29) — but for
      # NetBird's own names, below.
      FallbackDNS = [ ];
    };
    # One line each, as resolved documents them (systemd.dns-delegate(5)).
    services.resolved.dnsDelegates.netbird.Delegate = {
      DNS = "127.0.0.1 8.8.8.8 9.9.9.11";
      Domains = "~netbird.io";
    };

    assertions = [
      {
        assertion = builtins.elem "~netbird.io" (words (delegate.Domains or [ ]))
          && lib.any (server: server != "" && !(lib.hasPrefix "127." server)) (words (delegate.DNS or [ ]));
        message = ''
          modules/own-resolver.nix: NetBird's names have no public fallback. A box whose own
          resolver answers nothing must still find NetBird's relays and management, or it falls
          off the mesh and is reached only at its console (ADR-0105) — the delegate `netbird`
          sends ~netbird.io to at least one server outside the box.
        '';
      }
      # «The lease's servers», above: resolved refuses dhcpcd only while polkit is off.
      {
        assertion = !(config.systemd.services ? dhcpcd && config.security.polkit.enable)
          || lib.hasInfix "nohook resolv.conf" config.networking.dhcpcd.extraConfig;
        message = ''
          modules/own-resolver.nix: polkit is on, so the rule NixOS ships lets dhcpcd hand
          resolved the servers its lease names, and they would answer any name beside unbound —
          the box would ask the router or a public resolver after all (ADR-0105). Turn dhcpcd's
          hook off: networking.dhcpcd.extraConfig = "nohook resolv.conf"; — a change to
          dhcpcd's unit, so the landing stages and owes the box a reboot.
        '';
      }
    ]
    # Every lane-1 container on the box that runs a NetBird client runs a resolver of its own
    # too, so no new lane-1 service draws its relays through the public servers systemd's list
    # walks to — the rule kept where a build cannot skip it ([[own-resolver-lane1]]).
    ++ lib.mapAttrsToList (name: c: {
      assertion = c.config.services.netbird.clients == { } || (c.config.manamesh.ownResolver.enable or false);
      message = ''
        modules/own-resolver.nix: the lane-1 container ${name} runs a NetBird client but no
        resolver of its own, so its client would draw its relay through public servers that
        hide the house (ADR-0105's amendment of 2026-11-30) — import
        ../../modules/own-resolver.nix into its configuration and set
        manamesh.ownResolver.enable (new-service-onboarding.md, lane 1).
      '';
    }) config.containers;
  }
    # Only a box that deploys itself has a deploy health check: a container has none, and its
    # host asks it from outside (containerHealthChecks, above).
    (lib.optionalAttrs (options.manamesh ? deployPull) {
      manamesh.deployPull.extraHealthChecks =
        lib.concatStringsSep "\n" ([ cfg.healthCheck ] ++ lib.attrValues cfg.containerHealthChecks);
    })]);
}
