# modules/identity-carry.nix — a pod that took over a lane-1 container's mesh peer starts on the
# container's NetBird identity, never on a new enrolment ([[docker-lane-migration]]; ADR-0040's and
# ADR-0033's amendments). One line per pod in `manamesh.identityCarry` declares what each move needs:
#
#   * `<pod>-identity-carry`, a oneshot the pod's unit requires and runs after: it copies the container's
#     `config.json` into the volume compose names for the sidecar's state (`manamesh-<pod>_nb-state`) as
#     `default.json`, once — identity-carry/identity-carry.sh says how, and every way out of it is fired
#     in `checks.identity-carry`;
#   * the placeholder setup key on the pod's unit: compose insists the variable is set (the mold's
#     `${NB_SETUP_KEY:?}`), and a value no key ever had means a sidecar that found its volume empty
#     enrols nobody — wallbee's guard for the watch-tower's carried identity;
#   * and refuses at eval what would run one peer twice or enrol a second: the container still
#     declared beside the pod, the pod without its unit, or a setup key handed to it.
#
# The source is the container's own copy, left where it was so a revert finds it. The line goes with
# the container's tree, in its leftovers' session at Daniel's go (Jellyfin's: [[jellyfin-container-retire]]).
{ config, lib, pkgs, ... }:

let
  cfg = config.manamesh.identityCarry;
  pods = config.manamesh.pods or { };
in
{
  options.manamesh.identityCarry = lib.mkOption {
    default = { };
    description = ''
      Pods that run a lane-1 container's mesh peer, by pod name: each starts on the container's
      NetBird identity, carried into its state volume before its first start.
    '';
    type = lib.types.attrsOf (lib.types.submodule ({ name, ... }: {
      options.container = lib.mkOption {
        type = lib.types.str;
        default = name;
        description = ''
          The lane-1 container the identity comes from. Its NetBird client kept its state in
          /var/lib/netbird-<container> inside the container (`dir.baseName`, every lane-1 member).
        '';
      };
    }));
  };

  config = lib.mkIf (cfg != { }) {
    assertions = lib.concatLists (lib.mapAttrsToList
      (pod: c: [
        {
          assertion = (pods.${pod}.enable or false);
          message = "manamesh.identityCarry.${pod}: no enabled pod of that name — the carry would fill a volume no sidecar reads (modules/identity-carry.nix).";
        }
        {
          assertion = (pods.${pod}.netbird.keyFile or null) == null;
          message = "manamesh.identityCarry.${pod}: the pod is handed a setup key — its identity is carried, and a key could enrol a second peer (modules/identity-carry.nix).";
        }
        {
          assertion = !(config.containers ? ${c.container});
          message = "manamesh.identityCarry.${pod}: the lane-1 container `${c.container}` is still declared — container and pod would run one peer twice (modules/identity-carry.nix).";
        }
      ])
      cfg);

    systemd.services = lib.mkMerge (lib.mapAttrsToList
      (pod: c: {
        "manamesh-pod-${pod}".environment.NB_SETUP_KEY = "none-the-identity-is-carried";

        "${pod}-identity-carry" = {
          description = "Carry ${pod}'s NetBird identity from its lane-1 container into the pod's volume";
          requiredBy = [ "manamesh-pod-${pod}.service" ];
          before = [ "manamesh-pod-${pod}.service" ];
          requires = [ "docker.service" ];
          after = [ "docker.service" "container@${c.container}.service" ];
          path = [ pkgs.docker pkgs.coreutils pkgs.diffutils pkgs.gnugrep pkgs.systemd ];
          serviceConfig = {
            Type = "oneshot";
            ExecStart = "${pkgs.bash}/bin/bash ${./identity-carry/identity-carry.sh} "
              + "/var/lib/nixos-containers/${c.container}/var/lib/netbird-${c.container}/config.json "
              + "manamesh-${pod}_nb-state manamesh-${pod} nb-state container@${c.container}.service";
          };
        };
      })
      cfg);
  };
}
