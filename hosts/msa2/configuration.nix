{ ... }:
# msa2 — Ryzen 9 / 2TB NVMe. Hosts every service pod (ADR-0016).
{
  imports = [
    ./services.nix
    ./storage.nix   # NFS mount of the NAS tank over the mesh (ADR-0014)
    ./tls.nix       # *.manamesh.org wildcard via ACME Cloudflare DNS-01 (ADR-0006)
    ./ci-runner.nix # self-hosted build-gate runner, fast lane w/ cloud fallback (ADR-0024)
  ];

  networking.hostName = "msa2";
  disko.devices.disk.main.device = "/dev/nvme0n1";

  # Storage health gate (ADR-0014): the NAS tank automount must survive a deploy.
  manamesh.deployPull.extraHealthChecks = "systemctl is-active --quiet tank.automount";

  # Split-horizon mesh DNS on the HOST (Phase 7 / ADR-0025): netbird needs a resolver it can
  # program, and with systemd-resolved it pushes ~manamesh.org -> wt0 (the nixmain-proven path).
  # msa2 must resolve registry./gitlab.manamesh.org itself for deploy-time `docker pull` of
  # custom images and the gitlab-mirror push. Containers are unaffected: dockerd detects the
  # 127.0.0.53 stub and hands them the real upstreams (pods never needed mesh DNS).
  services.resolved.enable = true;
}
