# hosts/msa2/jfspike.nix — THROWAWAY. The jellyfin lane-1 spike
# ([[service-shape-migrate-jellyfin]], ADR-0080): proves the migration's two unproven
# mechanisms on the live box before the real container is written, and is DELETED by the
# migration MR that consumes its receipts. It lives HERE and not in app/jellyfin/ because
# that dir is the running pod's `dir =` — the pod unit hashes it into restartTriggers, so
# a file added there bounces the live pod for nothing (measured on this MR's first
# dry-activate). No mesh identity, no veth, no service — this container exists to answer
# two questions and nothing else:
#
#   1. /tank is an NFS AUTOMOUNT (hosts/msa2/storage.nix, idle-timeout 600 s): does an
#      nspawn bind of /tank/media (a) trigger the mount at container start, (b) stay
#      readable across a host-side expiry (the container's mount ns holds its own
#      reference to the NFS superblock — hypothesis, to be measured), and (c) survive a
#      container restart while the host side is unmounted?
#   2. /dev/dri into nspawn: container@ runs DevicePolicy=closed, so the render node
#      needs allowedDevices + a bind — and VAAPI needs the Mesa userspace INSIDE
#      (hardware.graphics.enable; a bare device node gives "no VA display"). Proof is a
#      real NFS-read -> h264_vaapi encode as uid 1200 + render membership, not an ls.
#
# The probes are fired from msa2 via `systemd-run -M jfspike --collect` (--collect so a
# failed probe leaves no failed transient unit for the health publisher's inner sweep —
# the [[health-publisher-transient-units]] class, measured at the hub migration).
{ pkgs, ... }:

{
  containers.jfspike = {
    autoStart = true;
    # No privateNetwork: the mold's mesh half is proven ten times over; these probes need
    # no network of their own, so the spike skips the veth/NAT machinery entirely.
    bindMounts = {
      # Through the automount trigger, read-only — exactly the real container's mount.
      "/media" = {
        hostPath = "/tank/media";
        isReadOnly = true;
      };
      # The nodes must exist inside; access is granted by the DeviceAllow below.
      "/dev/dri" = {
        hostPath = "/dev/dri";
        isReadOnly = false;
      };
    };
    # container@ is DevicePolicy=closed — this is the outer half of the device door
    # (ADR-0039's opt-in contract, lane-1 form). The render node only; card0 stays out.
    allowedDevices = [
      {
        node = "/dev/dri/renderD128";
        modifier = "rw";
      }
    ];

    config = _: {
      nixpkgs.pkgs = pkgs; # the nested-eval RAM tax rule — mandatory in every container
      system.stateVersion = "25.11";

      # Mesa + the radeonsi VAAPI driver behind /run/opengl-driver — the inner half of
      # the device door. All store paths shared with the host's own graphics stack.
      hardware.graphics.enable = true;

      # Mirrors the real container's identity shape: jellyfin's estate uid 1200 plus
      # render-group membership (gid 303 — the NixOS static id, declared unconditionally
      # by users-groups.nix on both sides of the boundary, so membership is the whole
      # contract). The group grant is declared even though renderD128 sits 0666 today —
      # the udev default could tighten (the compose file's own reasoning, kept).
      users.groups.probe.gid = 1200;
      users.users.probe = {
        uid = 1200;
        group = "probe";
        extraGroups = [ "render" ];
        isSystemUser = true;
        description = "jfspike probe (jellyfin's uid + render membership, no state)";
      };

      environment.systemPackages = [
        pkgs.libva-utils # vainfo — enumerate the VAAPI entrypoints
        pkgs.jellyfin-ffmpeg # the exact ffmpeg the jellyfin package transcodes with
      ];
    };
  };
}
