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

  # ── THE CUTOVER, host 1 of 3 (ADR-0070, [[forge-manamesh-cutover]] PR A) ────────────
  # This host stops converging on github.com and converges on the estate's own forge.
  # kopia goes first deliberately: it runs no service anyone else depends on, so a
  # transport that silently stops delivering costs backups-of-the-day, not the estate.
  # msa2 and nas follow in PR B once this has converged on a real change.
  #
  # Note the splay makes "kopia first" impossible to express inside ONE PR — msa2=0,
  # nas=90, kopia=180 would switch this host LAST. Hence the two-PR shape.
  #
  # Reachability, TLS and read-only-ness were all proven before this line landed: a full
  # `deploy` clone over :443 took 4 s / 12 MB from a mesh peer, and the same credential
  # is refused on push (403, "You are not allowed to upload code").
  manamesh.deployPull.repoUrl = "https://forge.manamesh.org/architecture/manamesh.git";

  # The token pair lives in its OWN sops file, not beside the github_deploy_key it
  # replaces: a new file is a pure encrypt (public keys only), so the cutover needed no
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
  manamesh.deployPull.extraHealthChecks = "zpool list -H tank >/dev/null; mountpoint -q /tank/kopia";
}
