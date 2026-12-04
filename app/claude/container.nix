# app/claude — Claude-as-a-service, as the estate's FIFTH lane-1 service and the second one
# running estate code (ADR-0080, [[service-shape-migrate-claude]]): an nspawn NixOS container —
# no image, no sidecar container, no registry, no CI lane, and NO npm pin. Inside ONE netns live
# three ordinary systemd units: claude-api (the FastAPI queue from app.nix around the official
# `claude` CLI from nixpkgs-unstable), the NetBird client (the SAME mesh peer `claude` the pod
# carried — identity seeded once from the pod's nb-state volume, because Gatus and the runner's
# forwarder both hold its IP by value), and resolved. Inbound is EXACTLY the two mesh grants:
# srv_acc_monitor -> scar_claude:8200 (Gatus, /health) and srv_acc_claude -> scar_claude:8200
# (the CI runner's forwarder, [[ci-reach-via-runner]]). No docker street, no local door
# (ADR-0068 #2): :8200 is open on wt0 ONLY.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD (claude-usage is the application mold, vaultwarden
# the secret's — both copied, not re-derived):
#   ⭐ 1. THE PIN IS GONE. `pkgs.claude-code` from the unstable overlay (ADR-0019) moves on every
#      press. The Dockerfile's `@anthropic-ai/claude-code@2.1.232` was the most-edited version
#      in this repo's history (seven bumps in eleven days, three MRs each); at cutover the CLI
#      moves 2.1.232 -> 2.1.245 (measured at the 2026-08-29 lock). The CLI's print-mode flags ARE
#      the API contract (`-p --output-format json --model --effort --permission-mode`,
#      app/main.py `_build_cmd`), and two things prove them on every start and on demand: the
#      startup selftest (a real opus round-trip, read by Gatus as /health.selftest) and the
#      manual `claude:gate` job (ci/diagnostics.yml) from a real CI job over the real path.
#   ⭐ 2. THE SECRET is vaultwarden's shape verbatim: sops INSIDE the container with its own age
#      identity (staged by claude-age-seed below), decrypting exactly one file
#      (app/claude/secrets-container.yaml), rendered as a template the unit reads as a plain
#      EnvironmentFile. host_msa2 is NOT a recipient of that file. ⚠ The SAME token is still
#      decrypted on the host for obsidianai's pod template (hosts/msa2/services.nix) until
#      obsidianai's own migration — one token, two encryptions, deliberately.
#   ⭐ 3. NO STATE BIND. ~/.claude is the CLI's session leftovers (1.5 MB measured 2026-08-29:
#      projects/, sessions/, backups/, two json files — reconstructible, backup-exempt). It lives
#      in the container's own persistent tree (/var/lib/nixos-containers/claude/home/claude) and
#      nothing crosses a mount, so no uid has to agree with the host (the bind-mount rule does
#      not apply where there is no bind). The pod's `claude-state` docker volume is deleted
#      after cutover (Daniel's call, the nb-state procedure).
#   ⭐ 4. THE DOOR OPENS ON wt0 ONLY (ADR-0080 hygiene, 2026-08-29): interfaces.wt0, never the
#      all-interfaces list — belt to MANAMESH-VETH's braces on the host.
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.251.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12 (dndlog
#     .255, vault .254, claudeusage .253, vaultwarden .252); the shared NAT masquerades it out
#     the uplink for the NetBird control plane, the relays and the Anthropic API.
#   * container name == peer name: `claude` is 6 characters, so no split (claude-usage needed one).
#   * an ORDINARY live-switch landing — one that would restart dhcpcd or udevd
#     stages by itself and owes the host a reboot (modules/deploy-pull.nix, its switch refusal).
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark sysctl.
#   * nixpkgs.pkgs = host pkgs — mandatory (the nested-eval RAM tax); per-container stateVersion.
#   * hand-run commands inside: `systemd-run -M claude --collect …` with ABSOLUTE paths, or the
#     failed transient unit pages hosts_msa2 ([[health-publisher-transient-units]]).
{ config, lib, pkgs, sops-nix, estate-lib, ... }:
let
  app = import ./app.nix { inherit pkgs; };
  # From the unstable overlay in flake.nix (ADR-0019); a bun-compiled binary nixpkgs wraps with
  # DISABLE_AUTOUPDATER=1 and its runtime PATH — no node, no npm.
  claudeCode = pkgs.claude-code;
in
{
  containers.claude = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.251.1";
    localAddress = "172.31.251.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      # The container's own age identity (see claude-age-seed below). A long-lived KEY, not a
      # rotating secret — which is why a file bind is right here and wrong for the token.
      "/var/lib/sops-age" = { hostPath = "/var/lib/claude-age"; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but first
    # boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { config, lib, ... }: {
      imports = [
        sops-nix.nixosModules.sops "${estate-lib}/own-resolver.nix" ../../modules/own-resolver.nix
        # the CLI's managed settings: no nonessential traffic, Datadog's intakes among it ([[claude-code-telemetry]])
        ../../modules/claude-code-settings.nix
      ];

      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per naive
      # container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches the other four containers and the host (modules/base.nix): this container
      # inherits the pod's netbird identity, written in the 25.11 era. Never change it after
      # first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its mesh
      # IP, the Gatus row and the runner forwarder's upstream all keep the address they had.
      networking.hostName = "claude";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS integration
      # wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;
      # ...and resolved asks a resolver of the container's own, unbound on its loopback, with
      # NetBird's names alone keeping a public fallback (estate-lib's own-resolver.nix, ADR-0105):
      # the relay its client draws is drawn from the house's address.
      manamesh.ownResolver.enable = true;

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the seed unit on the
      # host and this module can never drift apart on the path. No setup key: the identity is
      # SEEDED from the pod's volume once (the epitaph at the bottom of this file has the receipt), which is why
      # sops.secrets."claude_nb_setup_key" retires with the pod.
      services.netbird.clients.claude = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-claude";
        logLevel = "warn"; # modules/netbird-host.nix, "The level"
      };

      # uid 1000 as the Dockerfile's `adduser -D -u 1000 claude` — a NUMBER only for parity with
      # the pod era and its twin; nothing crosses a bind here, so nothing on the host has to
      # agree with it. A real home: the CLI writes ~/.claude on every generation.
      users.groups.claude.gid = 1000;
      users.users.claude = {
        isNormalUser = true;
        uid = 1000;
        group = "claude";
        home = "/home/claude";
        description = "claude-api (runs the claude CLI for every generation)";
      };

      # The CLI on the container's PATH as well as the unit's: `machinectl shell claude@claude`
      # + `claude --version` is the one-line drift check.
      environment.systemPackages = [ claudeCode ];

      # ⭐ sops INSIDE the container, with the container's own age identity. The rendered
      # template never exists on msa2. restartUnits is sops-nix's own content-change trigger,
      # so a re-minted token (the ~2027-06 renewal) restarts the service that reads it with no
      # watcher of our own.
      sops = {
        age.keyFile = "/var/lib/sops-age/keys.txt";
        defaultSopsFile = ./secrets-container.yaml;
        secrets.claude_code_oauth_token = { };
        templates."claude-app.env" = {
          content = "CLAUDE_CODE_OAUTH_TOKEN=${config.sops.placeholder.claude_code_oauth_token}";
          restartUnits = [ "claude-api.service" ];
        };
      };

      # The pod's `claude` service, 1:1 with compose.yaml + the Dockerfile's CMD: single uvicorn
      # worker (LOAD-BEARING — the FIFO queue that serializes generations and carries the usage
      # gate lives in-process), the policy defaults, the CLI named by CLAUDE_CLI (app/main.py),
      # the token from the in-container template, mem cap = the pod's mem_limit.
      systemd.services.claude-api = {
        description = "claude-api — Claude-as-a-service: the FIFO queue around the claude CLI (mesh service)";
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
          CLAUDE_CLI = "${claudeCode}/bin/claude";
          # Policy defaults (main.py): opus/max default, sonnet floor at high — overridable per
          # request within the server-enforced floor.
          CLAUDE_MODEL_DEFAULT = "claude-opus-4-8";
          CLAUDE_EFFORT_DEFAULT = "max";
          # No telemetry or error reports to Datadog, nor any other nonessential traffic: the CLI inherits this
          # unit's environment (app/main.py), and the container's managed settings say the same, so either alone
          # holds (modules/claude-code-settings.nix, [[claude-code-telemetry]]).
          CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
          PYTHONDONTWRITEBYTECODE = "1";
        };
        serviceConfig = {
          User = "claude";
          Group = "claude";
          WorkingDirectory = "${app.appRoot}";
          # The token, decrypted in-container. A plain path — the whole reason the
          # systemd-credential route was rejected (EnvironmentFile cannot read one).
          EnvironmentFile = config.sops.templates."claude-app.env".path;
          ExecStart = "${app.pyEnv}/bin/uvicorn app.main:app --host 0.0.0.0 --port 8200 --workers 1";
          Restart = "always";
          RestartSec = "5s";
          MemoryMax = "4G";
        };
      };

      # ⭐ wt0 ONLY. The mesh ACL is the real boundary (ADR-0004/0013) and MANAMESH-VETH on the
      # host already denies the cable to container-land; this keeps the container's own
      # firewall from ever answering :8200 on eth0 even if that host rule were gone.
      networking.firewall.interfaces.wt0.allowedTCPPorts = [ 8200 ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "claude"; subnet = "172.31.251.0/24"; }];

  # The container's age identity, staged from msa2's sops into the tree the container
  # bind-mounts. IDEMPOTENT and permanent rather than a one-shot shim: if this key is ever lost
  # the container cannot decrypt and the service will not start, so it self-heals on every boot
  # instead of needing a human to remember a procedure. A copy of a LONG-LIVED KEY, not of a
  # rotating secret. Home of record: secrets/hosts/msa2-claude-ctr.yaml; it decrypts exactly
  # ONE secret (app/claude/secrets-container.yaml), so its blast radius is that file alone.
  sops.secrets."claude_ctr_age_key" = {
    sopsFile = ../../secrets/hosts/msa2-claude-ctr.yaml;
    key = "age_key";
    mode = "0400";
  };
  systemd.services.claude-age-seed = {
    description = "Stage claude's container age identity (sops -> container tree)";
    wantedBy = [ "multi-user.target" ];
    before = [ "container@claude.service" ];
    serviceConfig.Type = "oneshot";
    serviceConfig.RemainAfterExit = true;
    script = ''
      set -euo pipefail
      install -d -m 0700 -o root -g root /var/lib/claude-age
      install -m 0400 -o root -g root \
        ${config.sops.secrets."claude_ctr_age_key".path} \
        /var/lib/claude-age/keys.txt.new
      mv -f /var/lib/claude-age/keys.txt.new /var/lib/claude-age/keys.txt
    '';
  };

  # The one-time migration shim (seeded config.json from the pod volume's default.json —
  # the dndlog/vault/claude-usage/vaultwarden procedure, verbatim) did its job on 2026-08-29 23:38:01 UTC
  # — journal: "seeded netbird identity from manamesh-claude_nb-state" — and is removed with the
  # task's close. The identity's live home is
  # /var/lib/nixos-containers/claude/var/lib/netbird-claude/config.json.
  #
  # The pod's manamesh-claude_nb-state and manamesh-claude_claude-state docker volumes are GONE
  # too (Daniel's call, 2026-08-30). Proven in that order, per the credential-move rule: cmp
  # reported the volume's default.json BYTE-IDENTICAL to the container's config.json (2002 B)
  # and no container had either volume mounted; then, after the delete, a full systemctl restart
  # container@claude brought wt0 back at the SAME 100.94.54.159 within 4 s with no fallback copy
  # in existence, all three inner units active and the seed shim's condition false.
  #
  # If that dir is ever lost, the fallback is a fresh enrolment (taint the one-off key in
  # netbird/setup-keys.tf, apply, hand the container the new key once); the peer's NEW mesh IP
  # must then be re-pinned by hand in the two places that hold it by value —
  # control/watchpi/gatus/config.yaml and app/gitlab-runner/config/ci-forward.conf.
}
