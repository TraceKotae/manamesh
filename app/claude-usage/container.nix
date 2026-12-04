# app/claude-usage — the Claude subscription-usage METER, as the estate's THIRD lane-1
# service and the FIRST one running code the estate wrote (ADR-0080,
# [[service-shape-migrate-claude-usage]]): an nspawn NixOS container, no image, no sidecar
# container, no registry, no CI lane. Inside ONE netns live three ordinary systemd units —
# the meter (a FastAPI app from app.nix + the official `claude` CLI from nixpkgs, used ONLY
# to refresh the OAuth login: this container does no reasoning; the pods that RUN Claude
# are app/claude and app/obsidianai), the NetBird client (the SAME mesh peer `claude-usage`
# the docker pod carried — identity seeded once from the pod's nb-state volume at the
# migration, because obsidianai and Gatus both hold its IP by value), and resolved.
# Inbound stays srv_acc_claude_usage -> scar_claude_usage:8080 (netbird/policies.tf) — the
# ACL is the boundary, unchanged. No nginx, no TLS, no DNS: consumers hit the mesh IP on
# :8080 and WireGuard is the encryption, exactly as the pod did (the whisper S2S class).
#
# What this member adds to the lane-1 mold (dndlog/vault are static nginx; this is the
# application form the next two Claude-CLI pods copy):
#   * the CONTAINER NAME is not the PEER NAME. NixOS asserts container names <= 11 chars
#     under privateNetwork (the veth is `ve-<name>`), and `claude-usage` is 12. The
#     container is `claudeusage`; the inner networking.hostName is `claude-usage`, and
#     since the netbird client reports the system hostname, the peer, its DNS label and
#     the Gatus row keep the name they had. The two static containers never had to split
#     these because their names fit.
#   * estate code runs from the store: app.nix is the one definition of the Python env and
#     the app root, shared with the flake check, so the gate tests what the unit runs.
#   * a READ-WRITE state bind. /data is the host's /var/lib/claude-usage (0700 1000 1000,
#     hosts/msa2/services.nix tmpfiles) holding the user:profile OAuth login the CLI
#     rewrites in place. uid 1000 inside == uid 1000 outside — no privateUsers shift here,
#     same as the static twins — so the file the pod era wrote is the file this reads,
#     and a rollback to the pod generation reads what this wrote.
#   * the CLI is `pkgs.claude-code` from the unstable overlay (flake.nix, ADR-0019 amended
#     2026-08-26): unfree, hence the allowUnfreePredicate in hosts/msa2/configuration.nix.
#     The meter's User-Agent mirrors the CLI version — DERIVED from the package now, where
#     the Dockerfile era kept two hand-typed copies in lockstep by comment.
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.253.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12
#     (dndlog .255, vault .254), while docker's pool grows UP from 172.16.0.0. Same /12 on
#     purpose: container-egress's MANAMESH-LAN fence keys on source 172.16/12 and covers
#     this container with no new rule. The shared NAT is a plain MASQUERADE of the /24
#     out the uplink, so the meter's egress to api.anthropic.com works as it did through
#     the pod's default network.
#   * an ORDINARY live-switch landing (vault measured it) — one that would restart dhcpcd or udevd
#     stages by itself and owes the host a reboot (modules/deploy-pull.nix, its switch refusal).
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark
#     sysctl mirror the docker sidecar's requirements 1:1.
#   * nixpkgs.pkgs = host pkgs — mandatory from container one (the nested-eval RAM tax).
#   * per-container stateVersion is mandatory (nixpkgs data-loss trap).
{ config, lib, pkgs, estate-lib, ... }:
let
  app = import ./app.nix { inherit pkgs; };
  # From the unstable overlay in flake.nix; a bun-compiled binary nixpkgs wraps with
  # DISABLE_AUTOUPDATER=1 and its runtime PATH (procps, ripgrep) — no node, no npm.
  claudeCode = pkgs.claude-code;
in
{
  containers.claudeusage = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.253.1";
    localAddress = "172.31.253.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      # The OAuth login + the CLI's state, on the host's NVMe hot tier (the pod's
      # `/var/lib/claude-usage:/data` line, verbatim). The ONLY writable mount.
      "/data" = { hostPath = "/var/lib/claude-usage"; isReadOnly = false; };
    };

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
    # first boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { lib, ... }: {
      imports = [
        "${estate-lib}/own-resolver.nix" ../../modules/own-resolver.nix
        # the CLI's managed settings: no nonessential traffic, Datadog's intakes among it ([[claude-code-telemetry]])
        ../../modules/claude-code-settings.nix
      ];
      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
      # naive container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches dndlog, vault and the host (modules/base.nix), deliberately and not by
      # copy: this container inherits state written in the 25.11 era (the pod's netbird
      # identity, the OAuth login), and nothing it runs has a stateful default that
      # differs at 26.05. Never change it after first boot.
      system.stateVersion = "25.11";

      # The peer name (see the header): the netbird client reports the system hostname.
      networking.hostName = "claude-usage";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS
      # integration wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;
      # ...and resolved asks a resolver of the container's own, unbound on its loopback, with
      # NetBird's names alone keeping a public fallback (estate-lib's own-resolver.nix, ADR-0105):
      # the relay its client draws is drawn from the house's address.
      manamesh.ownResolver.enable = true;

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the migrate
      # unit on the host and this module can never drift apart on the path. No setup key
      # here: the identity was SEEDED once (config.json) — the epitaph at the bottom of
      # this file has the receipt and the fallback.
      services.netbird.clients.claude-usage = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-claude-usage";
        logLevel = "warn"; # modules/netbird-host.nix, "The level"
      };

      # uid 1000, the host dir's owner (hosts/msa2/services.nix tmpfiles) and the
      # Dockerfile's `adduser -D -u 1000 claude`. A real home: the CLI wants a writable
      # $HOME beside CLAUDE_CONFIG_DIR.
      users.groups.claude.gid = 1000;
      users.users.claude = {
        isNormalUser = true;
        uid = 1000;
        group = "claude";
        home = "/home/claude";
        description = "claude-usage meter (runs the CLI for OAuth refresh only)";
      };

      # The CLI on the container's PATH as well as the unit's: the runbook's re-seed is
      # `machinectl shell claude@claudeusage` + `claude auth login --claudeai`.
      environment.systemPackages = [ claudeCode ];

      # The meter. Mirror of the retired Dockerfile's runtime, 1:1: single uvicorn worker
      # (load-bearing — the in-process usage cache + refresh lock; more workers would race
      # the CLI-owned token refresh), CLAUDE_CONFIG_DIR on the bind, the CLI on PATH and
      # named by CLAUDE_CODE_PATH, mem cap = the pod's mem_limit.
      systemd.services.claude-usage = {
        description = "claude-usage — the Claude subscription-usage meter (mesh service)";
        wantedBy = [ "multi-user.target" ];
        # nss-lookup.target, as systemd.special(7) has a service that needs name lookups at its
        # start: the container's lookups go to its own unbound, which answers only once it has
        # started, and resolved has no public server to try meanwhile (ADR-0105). Without it,
        # the first refresh at a container start found no resolver (2026-11-30, 20:58:16Z).
        after = [ "network-online.target" "nss-lookup.target" ];
        wants = [ "network-online.target" ];
        path = [ claudeCode ];
        environment = {
          HOME = "/home/claude";
          CLAUDE_CONFIG_DIR = "/data/usage-claude";
          CLAUDE_CODE_PATH = "${claudeCode}/bin/claude";
          # app/usage.py mirrors the CLI's own request to the usage endpoint; derived
          # from the package so the two can never disagree again.
          CLAUDE_USAGE_USER_AGENT = "claude-code/${claudeCode.version}";
          # No telemetry or error reports to Datadog, nor any other nonessential traffic: the refresh hands the CLI
          # this unit's environment (app/usage.py `cli_refresh`), and the container's managed settings say the same,
          # so either alone holds (modules/claude-code-settings.nix, [[claude-code-telemetry]]).
          CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
          PYTHONDONTWRITEBYTECODE = "1";
        };
        serviceConfig = {
          User = "claude";
          Group = "claude";
          WorkingDirectory = "${app.appRoot}";
          ExecStart = "${app.pyEnv}/bin/uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1";
          Restart = "always";
          RestartSec = "5s";
          MemoryMax = "1G";
        };
      };

      # The mesh ACL is the real boundary (ADR-0004/0013); this is just the inner
      # firewall not getting in the way of wt0 inbound.
      networking.firewall.allowedTCPPorts = [ 8080 ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "claudeusage"; subnet = "172.31.253.0/24"; }];

  # The one-time migration shim (seeded config.json from the pod volume's default.json —
  # the dndlog/vault procedure, verbatim) did its job on 2026-08-26 21:58:59 CEST — journal:
  # "seeded netbird identity from manamesh-claude-usage_nb-state" — and is removed with the
  # task's close. The identity's live home is
  # /var/lib/nixos-containers/claudeusage/var/lib/netbird-claude-usage/config.json.
  #
  # The pod's `manamesh-claude-usage_nb-state` docker volume is GONE too (Daniel's call,
  # 2026-08-26) — it held a byte-identical duplicate of that key and nothing read it once
  # the shim had run. Proven in that order, per the credential-move rule: `cmp` identical
  # immediately before the delete, the container had run purely off its own state dir
  # since the seed (the volume was never mounted in), and after the delete a full
  # `systemctl restart container@claudeusage` brought wt0 back at the SAME 100.94.234.125
  # in ~15 s with no fallback copy in existence (obsidianai's mesh call 200 straight
  # after). If this dir is ever lost, the fallback is a fresh enrollment (taint the one-off
  # key in netbird/setup-keys.tf, apply, hand the container the new key once; the A-record
  # follows the new peer via tofu, and obsidianai's + Gatus's pinned IPs move by hand —
  # README).
}
