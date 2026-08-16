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
    ./health-publisher.nix        # failed-units + tank + root -> hosts_kopia (ADR-0033 Increment 3)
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

  # ntfy.manamesh.org -> the `ntfy` pod's mesh IP, for the same reason and by the same
  # rule as the forge pin above: no mesh DNS on this host, and the caller is the `ntfy`
  # CLI holding the deploy-poke subscription (modules/deploy-poke.nix). ⭐ This box is
  # DESIGNED to sleep (ADR-0011 Phase 10), so it would miss pokes and converge on the
  # fallback tick when it wakes — the pin matters for the awake case only, and nothing here
  # depends on it. ⚠ It does not actually sleep yet: the idle-shutdown watcher is still
  # deferred (hosts/kopia/power.nix), and measurement on 2026-08-16 found the box up 11h51m
  # with 6d15h before that. Read in the present tense this comment was wrong, which matters
  # now that `hosts_kopia` carries an 11m dead-man that assumes the awake box.
  networking.hosts."100.94.40.26" = [ "ntfy.manamesh.org" ];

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
  manamesh.deployPull.extraHealthChecks = "zpool list -H tank >/dev/null; mountpoint -q /tank/kopia";
}
