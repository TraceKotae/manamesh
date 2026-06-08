{ ... }:
# NFS server on nas — exports the ZFS `tank` to msa2 over the NetBird overlay
# (ADR-0014/0004). NFSv4.2-only on purpose: a single well-known port (TCP 2049),
# so the firewall surface is one port on the mesh interface and there is no
# rpcbind/statd/lockd to pin. Encryption is WireGuard's (ADR-0004) — no krb5p.
#
# `no_root_squash` (ADR-0014): pods on msa2 run as root and must own files they
# write under /tank. The export is pinned to msa2's stable mesh IP AND gated by the
# NetBird policy srv_acc_nas_nfs→host_nas:2049 — two independent locks.
let
  msa2Mesh = "100.94.12.253"; # msa2's NetBird IP (stable per peer); re-pin if msa2 re-enrolls
in {
  services.nfs.server = {
    enable = true;
    # fsid=0 makes /tank the NFSv4 pseudo-root → client mounts `nas:/`.
    # crossmnt lets the client traverse into future child datasets (tank/<svc>).
    exports = ''
      /tank ${msa2Mesh}(rw,sync,no_subtree_check,no_root_squash,fsid=0,crossmnt)
    '';
  };

  # /etc/nfs.conf (ADR-0014): 32 nfsd threads so one WireGuard-pinned flow can't
  # starve the server; v4-only over TCP.
  services.nfs.settings.nfsd = {
    threads = 32;
    tcp = true;
    udp = false;
    vers2 = false;
    vers3 = false;
    vers4 = true;
    "vers4.0" = false;
    "vers4.1" = true;
    "vers4.2" = true;
  };

  # Only TCP 2049, only on the mesh — never the LAN/WAN side (ADR-0004).
  networking.firewall.interfaces.wt0.allowedTCPPorts = [ 2049 ];
}
