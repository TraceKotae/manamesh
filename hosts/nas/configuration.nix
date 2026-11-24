{ config, estate-lib, ... }:
# nas — weak-but-1G-capable CPU, 2×8TB Ironwolf. Storage box: serves NFS over the
# overlay and runs the host-NetBird agent only — no service pods (ADR-0014/0016).
{
  imports = [
    ../../modules/storage-zfs.nix # ZFS module + hostId (ADR-0014)
    ./tank.nix                    # the 2×8TB `tank` mirror (disko) → mounts /tank
    ./nfs.nix                     # NFSv4.2 export of /tank to msa2 (ADR-0014)
    ./backups.nix                 # nas-resident Kopia snapshot units + msa2 forced-command trigger (ADR-0011)
    "${estate-lib}/reboot-lane.nix" # the press's status/reboot lane, the one copy every box carries (ADR-0101)
    ./health-publisher.nix        # push host health (ZFS) to Gatus on the Pi (ADR-0033 Phase 9, Increment 3)
    ./hubstats.nix                # tank pool truth → /tank/.hubstats/nas.json (hub storage card)
    ./pi-watchdog.nix             # reverse dead-man: ntfy-alert if the Pi's Gatus goes dark (ADR-0033 follow-up)
    ../../modules/nixcache-consumer.nix # this box's Nix asks msa2's cache first, on cache.nixos.org's key alone (ADR-0102)
  ];

  networking.hostName = "nas";
  disko.devices.disk.main.device = "/dev/nvme0n1";

  # CPU microcode from the OS ([[microcode-on-press]], 2026-09-02): Intel's blob (~15 MB —
  # every Intel CPU in one image) is prepended to the initrd and loaded early at every
  # boot, so it moves with the press. An initrd change is a reboot-required landing
  # (ADR-0021) — the press's ladder activates it. systemd-boot keeps one copy per unique
  # initrd on the 511 MB ESP under the 20-entry limit: read `df /boot` when it grows.
  # No unfree gate: the license carries no `free` attribute (measured 2026-09-02).
  hardware.cpu.intel.updateMicrocode = true;

  # nas-resident Kopia client (ADR-0011 Phase 9): snapshots the Nextcloud/GitLab/Matrix
  # bulk on /tank DIRECTLY nas -> kopia (too large to hop through msa2). The snapshot
  # units + msa2 forced-command trigger live in ./backups.nix.
  manamesh.kopiaClient.enable = true;

  # forge.manamesh.org -> the `forge` peer's mesh IP — the kopia twin; that host's
  # configuration.nix carries the full rationale. Short version: no mesh DNS here, and
  # the caller is **git**, which takes no curl --resolve. LOAD-BEARING since PR B.
  networking.hosts."100.94.117.57" = [ "forge.manamesh.org" ];

  # ntfy.manamesh.org -> the `ntfy` pod's mesh IP. Same reason as the forge pin above:
  # no mesh DNS here, and the caller is the `ntfy` CLI holding the deploy-poke
  # subscription (modules/deploy-poke.nix), which takes no --resolve either. TLS is
  # untouched — msa2's wildcard still verifies the name.
  networking.hosts."100.94.40.26" = [ "ntfy.manamesh.org" ];

  # Forge deploy credential (ADR-0070) — its own sops file, the kopia twin. `repoUrl`
  # is the module default now, so there is nothing to override here.
  sops.secrets.forge_deploy_token_user.sopsFile = ../../secrets/hosts/nas-forge.yaml;
  sops.secrets.forge_deploy_token.sopsFile = ../../secrets/hosts/nas-forge.yaml;
  manamesh.deployPull.deployTokenUserFile = config.sops.secrets.forge_deploy_token_user.path;
  manamesh.deployPull.deployTokenFile = config.sops.secrets.forge_deploy_token.path;

  # root's console password hash (modules/base.nix, ADR-0068 #8) — a file of its own, which
  # this host alone reads.
  sops.secrets.root-password-hash.sopsFile = ../../secrets/hosts/nas-console.yaml;

  # Stagger GitOps switches so a build-passing-but-runtime-broken deploy can't take
  # all three hosts down at once (ADR-0018). msa2=0, nas=90, kopia=180.
  manamesh.deployPull.splaySeconds = 90;

  # Storage health gate (ADR-0014): if a deploy fails to import/mount the tank mirror,
  # roll back rather than leave the NFS server brain-dead.
  manamesh.deployPull.extraHealthChecks = "zpool list -H tank >/dev/null; mountpoint -q /tank";

  # The press's lane (ADR-0101, ADR-0102): msa2's press may ask `status` or send `reboot`
  # through a forced command, nothing else — estate-lib's reboot-lane.nix, the copy nixci,
  # wallbee and forgebee carry, so all five answer msa2 in one format: a state file that is
  # there and cannot be read says `unread`, never empty ([[press-reads-every-box]]). It rides
  # the msa2 -> nas:22 grant (netbird/policies.tf `srv_acc_nas_ssh_tcp`).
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

  # Push the deploy loop's verdict (converged / staged / QUARANTINED) to Gatus `deploy_nas` —
  # quarantine visibility + the landing signal for update verification (ADR-0033 push pattern).
  manamesh.deployPull.reportToGatus = true;

  # Auto-heal the Craig dataset ownership on every switch (the msa2 tmpfiles pattern,
  # ported to the NAS). Nothing else re-asserts these dataset roots, so a silent drift
  # of /tank/recordings to root:root stalled the uid-33 exporter on 2026-06-14
  # ("/recordings/.tmp: Permission denied"). 33:33 2775 = the exporter + Nextcloud
  # co-own the share, setgid so the cooked <guild>/<channel>/<session> subfolders
  # inherit gid 33 (NC read). /tank/craig stays root:root 0755 (bot writes as root, the
  # exporter reads ro). tmpfiles runs after local-fs.target, i.e. after the zfs mounts —
  # it adjusts the mounted datasets, never a pre-mount shadow dir.
  # /tank/manyfold and /tank/manyfold-fdm (ADR-0086) are the model libraries, written only by Manyfold
  # as uid/gid 33 — Daniel's call, so a later Nextcloud view needs no chown. Declared here rather than
  # chowned once by hand, so a rebuilt pool cannot hand the app a root-owned library it cannot write.
  # /tank/imagegen (ADR-0088) holds ComfyUI's pictures: work/ and input/ are the imagegen pod's
  # output and input directories (written as uid/gid 33), library/ is what Daniel keeps. 2775 = setgid,
  # the /tank/recordings stance: whatever lands there stays group 33, so the Nextcloud view the
  # library task adds needs no chown. The folders are made here, not by hand — a bind of a missing
  # folder is an empty root-owned directory the pod cannot write (app/tts/README.md's lesson).
  # /tank/models (ADR-0083 §6 as amended 2026-10-13) holds model weights, a folder per service;
  # imagegen/ is bound read-only into the imagegen pod as its /models. root:root 0755 — the engine
  # (uid 33) reads through the world bits, and the only writer is the hand-run downloader, as root.
  systemd.tmpfiles.rules = [
    "d /tank/recordings 2775 33 33 -"
    "d /tank/craig 0755 root root -"
    "d /tank/manyfold 0755 33 33 -"
    "d /tank/manyfold-fdm 0755 33 33 -"
    "d /tank/imagegen 2775 33 33 -"
    "d /tank/imagegen/work 2775 33 33 -"
    "d /tank/imagegen/input 2775 33 33 -"
    "d /tank/imagegen/library 2775 33 33 -"
    "d /tank/models 0755 root root -"
    "d /tank/models/imagegen 0755 root root -"
    # The spoken morning briefings the speech portal writes (its `briefing` target, app/tts) age
    # out here, by modification time — tank/media keeps no access times — after the retention the
    # portal's registry declares (ADR-0043 as amended 2026-11-15); tts-tests refuses this age when
    # it disagrees. `e` creates nothing and changes no owner or mode: it only ages. Jellyfin drops
    # a briefing that went at its daily rescan (07:20, app/kestra-flows/media-rescan.yaml).
    "e /tank/media/briefings - - - m:30d"
  ];
}
