{ config, ... }:
# kopia — weak CPU, ECC RAM, 2×8TB. Backup target: hosts the Kopia repo and runs
# the host-NetBird agent only — no service pods (ADR-0011/0016).
{
  imports = [
    ../../modules/storage-zfs.nix # ZFS module + hostId (ADR-0014)
    ./tank.nix                    # the 2×8TB `tank` mirror + tank/kopia (disko)
    ./kopia.nix                   # Kopia repository server on tank/kopia (ADR-0011)
    ./power.nix                   # declarative RTC wake for the backup window (ADR-0011, no BIOS)
    ./hubstats.nix                # tank usage on wt0:8731 for msa2's hoststats (hub storage card)
  ];

  networking.hostName = "kopia";
  disko.devices.disk.main.device = "/dev/nvme0n1";

  # forge.manamesh.org -> the `forge` peer's mesh IP. LOAD-BEARING as of the flip below;
  # it was landed inert one PR earlier so reachability by NAME could be proven first
  # (2026-08-09: 302 from this host, no -k, so the forgepi wildcard verifies here).
  #
  # This host gets no mesh DNS. The NetBird zone is distributed per-group (netbird/dns.tf)
  # to resolvers that can program systemd-resolved; msa2 can, this host cannot. curl's
  # --resolve — the estate's usual answer (CLAUDE.md; hosts/msa2/kestra-stats.nix) — is no
  # help here because the caller will be **git**, which takes no such flag. So the same
  # whisper-IP precedent (a literal mesh IP at the point of use, with the peer as its
  # truth) lands as an /etc/hosts pin for the one name the deploy loop will need.
  # SNI and TLS are untouched: the wildcard still verifies forge.manamesh.org.
  # If the peer is ever re-enrolled, re-verify with `netbird status -d` and edit here.
  networking.hosts."100.94.117.57" = [ "forge.manamesh.org" ];

  # Forge deploy credential (ADR-0070). `repoUrl` needs no override any more — the forge
  # is the module default as of PR B; this host led the way and now just matches.
  # The token pair lives in its OWN sops file, not beside the github_deploy_key it
  # replaced: a new file is a pure encrypt (public keys only), so the cutover needed no
  # attended YubiKey session to re-key an existing one. The msa2-nixcache-nixci
  # precedent, reasoning recorded in .sops.yaml.
  sops.secrets.forge_deploy_token_user.sopsFile = ../../secrets/hosts/kopia-forge.yaml;
  sops.secrets.forge_deploy_token.sopsFile = ../../secrets/hosts/kopia-forge.yaml;
  manamesh.deployPull.deployTokenUserFile = config.sops.secrets.forge_deploy_token_user.path;
  manamesh.deployPull.deployTokenFile = config.sops.secrets.forge_deploy_token.path;

  # Stagger GitOps switches (ADR-0018). msa2=0, nas=90, kopia=180.
  manamesh.deployPull.splaySeconds = 180;

  # Push the deploy-loop verdict to Gatus (deploy_kopia, the msa2/nas shape). Off-host
  # visibility for the one thing backups_nightly can't see: this host quarantining or
  # staging a deploy. Requires the gatus-push.yaml re-key of 2026-07-22 (.sops.yaml).
  manamesh.deployPull.reportToGatus = true;

  # Storage health gate (ADR-0014): tank + the kopia repo dataset must import/mount.
  # ⚠ QUARANTINE DRILL, 2026-08-09 — REVERTED BY THE VERY NEXT COMMIT.
  # Proves the layer the gate cannot: a commit that BUILDS clean, passes every gate and
  # then fails at runtime. `nix flake check` cannot catch this by construction — the
  # config is valid, the probe just returns non-zero — which is exactly the case the
  # health-check → auto-rollback → quarantine path exists for (ADR-0018).
  # kopia is the subject because it runs no service anything else depends on, and the
  # "failure" is a deliberate `false`, not a real defect: the host stays healthy the
  # whole way through and simply refuses to certify the new generation.
  manamesh.deployPull.extraHealthChecks = ''
    zpool list -H tank >/dev/null; mountpoint -q /tank/kopia
    echo "QUARANTINE DRILL: deliberate health-check failure, forge-manamesh-cutover"
    false
  '';
}
