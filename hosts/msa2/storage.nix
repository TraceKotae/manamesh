{ ... }:
# msa2 mounts the NAS `tank` over the mesh (ADR-0014). NFSv4.2; `nconnect` opens
# several TCP flows so storage isn't bottlenecked on a single WireGuard-pinned
# crypto core. The mount is an automount gated on the NetBird client: boot never
# blocks on the mesh, and the first access (a pod bind-mount, a backup run) brings
# it up. nas is the v4 pseudo-root (fsid=0), so the device is `nas:/`.
#
# ⭐ Two options were retuned 2026-08-31 when the first UNIT started requiring this
# mount — container@jellyfin, whose /media bind auto-generates Requires=tank.mount
# ([[service-shape-migrate-jellyfin]]; both behaviors measured on the jfspike spike):
#   * NO idle-timeout any more. The old 600 s expiry never fired in production
#     (ActiveExitTimestamp empty across days — hoststats and the ingest watchers pin
#     the mount), and if it EVER had, the umount would now propagate a CLEAN stop to
#     the media server, which nothing restarts — a permanent quiet outage as designed
#     behavior. An expiry that can only ever do harm is dropped; the automount keeps
#     its real job (boot never blocks on the mesh).
#   * mount-timeout 30 -> 120 s. Measured at the 2026-08-30 boot: the first mount
#     attempt was killed at 30 s mid NFS-retry while the mesh warmed, and succeeded
#     0 s later on the next trigger. Pod-era docker retried through that; a systemd
#     start job killed by a failed dependency does NOT retry, so the mount's own
#     retry loop gets room to ride out mesh warm-up instead. A genuinely dead nas
#     now holds a tank consumer's start for 120 s before failing it — same failure
#     shape as before, later and rarer.
#   * ⭐ mount-timeout 120 -> 600 s AND retry=10, TOGETHER (2026-09-01, the proof
#     boot for the ordering-cycle fix). 120 s lost the same race one layer deeper:
#     netbird-mesh was ACTIVE at boot+30 s but the mesh path to nas kept settling,
#     and the mount completed THE SAME SECOND the 120 s deadline killed the job —
#     both Requires-consumers (container@jellyfin, recording-ingest.path) canceled,
#     this time with honest "Dependency failed" journal lines (the cycle fix's
#     dividend). And systemd's patience alone is HALF a knob: mount.nfs gives up on
#     its own at `retry=` minutes — foreground DEFAULT 2 min (nfs(5)) — so any
#     mount-timeout past ~120 s is dead letter without retry= raised beside it.
#     Now every boot where the mesh settles inside 10 min mounts on attempt #1; a
#     nas dead longer than that cancels the consumers loudly (named journal lines,
#     the jellyfin Gatus row) and they are started by hand after storage returns —
#     the same runbook step as any deliberate tank stop.
# Deliberate tank.mount stops (nas maintenance) still stop jellyfin with the mount — since
# 2026-11-22 its pod, manamesh-pod-jellyfin, whose unit declares RequiresMountsFor=/tank/media
# (hosts/msa2/services.nix) where the container's bind generated it — the storage-reboot rule
# enforced by systemd; the runbook's start-consumers step (or the Gatus red) is what brings it back.
{
  fileSystems."/tank" = {
    device = "100.94.1.94:/"; # nas mesh IP, NFSv4 pseudo-root
    fsType = "nfs";
    options = [
      "nfsvers=4.2"
      "nconnect=8"        # parallel TCP flows across crypto cores (ADR-0014)
      "hard"              # never silently drop writes; retry until the server returns
      "retry=10"          # mount.nfs's OWN horizon (fg default 2 min) — the half of the
                          # timeout knob nfs(5) hides; see the ⭐ note above
      "noatime"
      "_netdev"
      "x-systemd.automount"
      "x-systemd.mount-timeout=600"
      "x-systemd.requires=netbird-mesh.service"
      "x-systemd.after=netbird-mesh.service"
    ];
  };
}
