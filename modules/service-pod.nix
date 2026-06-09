# modules/service-pod.nix — run an app/<svc>/compose.yaml as a managed systemd unit.
#
# ADR-0003/0007/0016/0018:
#   * one systemd unit per pod; WHOLE-STACK lifecycle only (never per-container):
#       up   = `docker compose up -d`     down = `docker compose down`
#   * a changed compose/config triggers `down && up` on `nixos-rebuild switch`
#     via restartTriggers — no watcher, no codegen, NO reconcile timer (ADR-0018);
#     crashes self-heal via the compose `restart:` policy.
#   * declarative `enable` is the canonical on/off; a disabled pod has no unit.
#
# Pod composition lives in the compose file, not here (ADR-0007), so this module
# is identical whether the pod is app+db+nginx+sidecar or just app+sidecar.
{ config, lib, pkgs, ... }:

let
  cfg = config.manamesh;

  # compose v2 (the `docker-compose` binary in nixpkgs is the v2 Go plugin).
  compose = "${pkgs.docker-compose}/bin/docker-compose";

  mkPod = name: pod:
    let
      project = "manamesh-${name}";

      # The pod folder travels into the store — but NEVER a raw .env (secrets).
      # Real services ship only sops-ENCRYPTED files; the live NB_SETUP_KEY
      # arrives at runtime via EnvironmentFile (ADR-0009).
      src = lib.cleanSourceWith {
        name = "manamesh-pod-${name}";
        src = pod.dir;
        filter = path: type:
          (lib.cleanSourceFilter path type)
          && (! lib.hasPrefix ".env" (baseNameOf path))
          # docs (README.md, …) are human-facing, never read by compose — exclude them so a
          # doc edit can't rehash the pod src and trigger a needless stack down/up.
          && (! lib.hasSuffix ".md" (baseNameOf path));
      };
      composeFile = "${src}/compose.yaml";
    in {
      "manamesh-pod-${name}" = {
        description = "manamesh pod: ${name}";
        wantedBy = [ "multi-user.target" ];
        after = [ "docker.service" "network-online.target" ];
        requires = [ "docker.service" ];
        wants = [ "network-online.target" ];
        path = [ pkgs.docker pkgs.docker-compose ];

        # ANY change under the pod folder rehashes `src`, so this single trigger
        # covers compose.yaml + everything in config/ → switch does down && up.
        restartTriggers = [ src ];

        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          WorkingDirectory = "${src}";
          # NB_SETUP_KEY (+ any per-pod env) for the sidecar; a runtime path
          # (sops /run/secrets/… in prod), never a store path.
          EnvironmentFile =
            (lib.optional (pod.netbird.keyFile != null) pod.netbird.keyFile)
            ++ pod.environmentFiles;
          ExecStart = "${compose} -p ${project} -f ${composeFile} up -d --remove-orphans";
          ExecStop = "${compose} -p ${project} -f ${composeFile} down";
          TimeoutStartSec = "300";
        };
      };
    };

  enabledPods = lib.filterAttrs (_: p: p.enable) cfg.pods;
in {
  options.manamesh.pods = lib.mkOption {
    description = "Per-service container pods (ADR-0003/0016). One enable line per service.";
    default = { };
    type = lib.types.attrsOf (lib.types.submodule ({ name, ... }: {
      options = {
        enable = lib.mkEnableOption "the ${name} pod";

        dir = lib.mkOption {
          type = lib.types.path;
          description = ''
            Folder holding compose.yaml (+ optional config/). Copied into the
            Nix store (minus any .env). Relative compose paths resolve here.
          '';
        };

        netbird.keyFile = lib.mkOption {
          type = lib.types.nullOr lib.types.str;
          default = null;
          description = ''
            Path to an EnvironmentFile providing NB_SETUP_KEY (and optional
            NB_MANAGEMENT_URL etc.) for the sidecar. A RUNTIME path — a sops
            secret at /run/secrets/… in production (ADR-0009), not a store path.
          '';
        };

        environmentFiles = lib.mkOption {
          type = lib.types.listOf lib.types.str;
          default = [ ];
          description = ''
            Additional EnvironmentFiles for the pod's compose (app secrets:
            DB/admin passwords, …), appended after netbird.keyFile. RUNTIME
            paths — sops secrets at /run/secrets/… (ADR-0009), never store
            paths. Keeps the mesh-identity key (netbird.keyFile) separate from
            app secrets instead of overloading one file (first used by Nextcloud,
            Phase 6).
          '';
        };

        # NOTE — deliberately not implemented yet (test-first; ADR-0016):
        #   * hostMounts : NAS/NFS bind-mounts into the pod — added in Phase 4
        #                  (Storage), where there is a real mount to test.
        #   * instances  : parametrised copies (Foundry's two worlds) — added in
        #                  Phase 8, where there is a real second instance to test.
        # Each lands with its own gate rather than as untested surface now.
      };
    }));
  };

  config = lib.mkIf (enabledPods != { }) {
    virtualisation.docker.enable = lib.mkDefault true;
    systemd.services = lib.mkMerge (lib.mapAttrsToList mkPod enabledPods);
  };
}
