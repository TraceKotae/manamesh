{ config, estate-lib, ... }:
# kopia — weak CPU, ECC RAM, 2×8TB. Backup target: hosts the Kopia repo and runs
# the host-NetBird agent only — no service pods (ADR-0011/0016).
{
  imports = [
    ../../modules/storage-zfs.nix # ZFS module + hostId (ADR-0014)
    ./tank.nix                    # the 2×8TB `tank` mirror + tank/kopia (disko)
    ./kopia.nix                   # Kopia repository server on tank/kopia (ADR-0011)
    "${estate-lib}/reboot-lane.nix" # the press's status/reboot lane, the one copy every box carries (ADR-0101)
    ./hubstats.nix                # tank usage on wt0:8731 for msa2's hoststats (hub storage card)
    ./health-publisher.nix        # failed-units + tank + root -> hosts_kopia (ADR-0033 Increment 3)
    ../../modules/nixcache-consumer.nix # this box's Nix asks msa2's cache first, on cache.nixos.org's key alone (ADR-0102)
  ];

  networking.hostName = "kopia";
  disko.devices.disk.main.device = "/dev/nvme0n1";

  # CPU microcode from the OS ([[microcode-on-press]], 2026-09-02): the AMD blob is
  # prepended to the initrd and loaded early at every boot, so it moves with the press.
  # An initrd change is a reboot-required landing (ADR-0021) — the press's ladder
  # activates it. No unfree gate: the license carries no `free` attribute (measured).
  hardware.cpu.amd.updateMicrocode = true;

  # forge.manamesh.org -> the `forge` peer's mesh IP. LOAD-BEARING as of the flip below;
  # it was landed inert one PR earlier so reachability by NAME could be proven first
  # (2026-08-09: 302 from this host, no -k, so the forgepi wildcard verifies here).
  #
  # This host gets no mesh DNS. The NetBird zone is distributed per-group (netbird/dns.tf),
  # `hosts` among them, but only an agent that may program systemd-resolved applies it: msa2's,
  # unhardened, does; this host's runs hardened, and resolved — this host's lookup too since
  # ADR-0105's amendment of 2026-12-01 — refuses it while polkit is off, as it refuses dhcpcd
  # (estate-lib's own-resolver.nix, «The lease's servers»). curl's
  # --resolve — the estate's usual answer (hosts/msa2/kestra-stats.nix) — is no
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
  # depends on it. ⚠ It does not actually sleep: the idle-shutdown watcher never shipped,
  # and the RTC-wake machinery that pre-armed for it (./power.nix) was removed 2026-08-18
  # ([[update-one-press]] MR 2 — "it does nothing", verified: it armed a wake alarm for a
  # box measured up 24/7). `hosts_kopia`'s 11m dead-man assumes the awake box, correctly.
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

  # root's console password hash (modules/base.nix, ADR-0068 #8) — a file of its own, which
  # this host alone reads. No display here: slot a graphics card to reach the login.
  sops.secrets.root-password-hash.sopsFile = ../../secrets/hosts/kopia-console.yaml;

  # Stagger GitOps switches (ADR-0018). msa2=0, nas=90, kopia=180.
  manamesh.deployPull.splaySeconds = 180;

  # Push the deploy-loop verdict to Gatus (deploy_kopia, the msa2/nas shape). Off-host
  # visibility for the one thing backups_nightly can't see: this host quarantining or
  # staging a deploy. Requires the gatus-push.yaml re-key of 2026-07-22 (.sops.yaml).
  manamesh.deployPull.reportToGatus = true;

  # Storage health gate (ADR-0014): tank + the kopia repo dataset must import/mount.
  manamesh.deployPull.extraHealthChecks = "zpool list -H tank >/dev/null; mountpoint -q /tank/kopia";

  # The press's lane (ADR-0101, ADR-0102): msa2's press may ask `status` or send `reboot`
  # through a forced command, nothing else — estate-lib's reboot-lane.nix, the copy nixci,
  # wallbee and forgebee carry, so all five answer msa2 in one format: a state file that is
  # there and cannot be read says `unread`, never empty ([[press-reads-every-box]]). The mesh
  # grant is netbird/policies.tf `srv_acc_kopia_ssh_tcp` (msa2 -> kopia:22).
  manamesh.rebootTrigger = {
    enable = true;
    authorizedKey =
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGJY7U5Vs2siJxk9xqon7EAV4BRpN/rs5jyrkrNnif0T msa2-reboot-trigger";
    # Where the deploy loop writes what the lane reads: staged, staged_top, applied, quarantined.
    stateDir = "${config.manamesh.deployPull.workDir}/state";
    pool = "tank";
    # The lane's `reboot` takes this box down the estate's one way (modules/safe-stop.nix): it
    # starts the prepared reboot without waiting — here `sync` and the verb, the stop list being
    # empty — and sudo allows that start and no plain reboot. The press's part 3 sends it
    # (hosts/msa2/press/live.py, THE REBOOTS), and checks.safe-stop-invariants holds every flake
    # host's lane to it ([[reboot-trigger-safe-stop]]).
    rebootUnit = "manamesh-safe-reboot.service";
  };
}
