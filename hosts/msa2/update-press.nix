# hosts/msa2/update-press.nix — manamesh-update.service: the one-press update job
# ([[update-one-press]], ADR-0073/0075).
#
# MR 1 shipped points 0-4 (press -> one MR -> gate -> sha-pinned squash merge -> deploy
# advanced). MR 2 adds the orchestration ladder: the squash commit carries the stage-only
# marker (modules/deploy-pull.nix stages the landing on every host — nothing activates),
# then points 5.1-5.8 run serially (pods stop, ntfy + everything else backed up, reboot
# waves nas -> kopia -> msa2) and manamesh-update-resume.service finishes point 6 after
# msa2's own reboot. The hub button (point 1's front half) is MR 3 — until then the press
# is `systemctl start manamesh-update` by hand.
#
# The Pis' round 2 — manamesh-update-pi-round.service, point 7, which merged the Pi repos
# after round 1's verdict ([[press-arch-round-split]], 2026-08-25) — was deleted on
# 2026-11-13 with the Pis' retirement ([[pi-round-retired]], ADR-0078's amendment): the
# press lands no Pi. probepi's inputs wait for the rebuilt press (ADR-0102's amendment).
#
# Failure visibility (Daniel, 2026-08-18 — no dedicated dead-man row): every phase is a
# real unit whose failure is fatal — the press unit for points 0-5.8, the resume unit for
# the post-reboot tail — so a death lands in `systemctl --failed`, which the health
# publisher relays as a red `hosts_msa2`; the state file names WHICH point died and why,
# and hoststats relays it to the hub. Gatus already covers the host-death case.
#
# The credential is a project access token on architecture/manamesh — Maintainer, `api`
# scope, name `update-press` — because this unit IS the merger by design; the
# pipeline-must-succeed FF gate stays the safety boundary
# (secrets/hosts/msa2-forge-update.yaml, key `forge_update_token`). The reboot lane's
# ssh key is secrets/hosts/msa2-reboot.yaml (public halves on nas/kopia,
# modules/reboot-trigger.nix).
#
# MR 4 (the sibling resolve): the press also moves the standalone boxes' repos — each
# sibling gets its own MR on its own GitLab, gated by that repo's pipeline and merged
# sha-pinned; nixci, the one sibling left, merges with the stage marker since ADR-0101.
# Its credential is the manamesh token's shape (`update-press`, Maintainer, `api`, expires
# 2999-12-31): a project token on manamesh/nixci (msa2's GitLab), key
# `gitlab_nixci_update_token` in secrets/hosts/msa2-gitlab-update.yaml. A single GROUP token
# on manamesh/ was the intended shape and is NOT possible with the current account:
# group-token creation needs group OWNER, and the admin identity there is project-level
# Maintainer (measured 403, 2026-08-19). The Pi siblings' five tokens left with round 2 and
# were revoked ([[pi-round-retired]]); forgepi's key still sits beside nixci's in that file,
# a revoked value, until the file is next edited under a YubiKey.
#
# Session 4 of [[estate-safe-shutdown]] (2026-09-06, [[press-stop-pods-batch]]): 5.2 and
# 5.8 stopped carrying mechanisms of their own. 5.2 is `systemctl start --wait` on the
# estate's ONE stop unit (modules/stop-pods.nix), reading its receipt while it runs;
# 5.8 is `systemctl start --no-block` on the ONE shutdown unit (modules/safe-stop.nix),
# whose receipt the resume tail reads back out of the journal by boot id. The unit
# names and both bounds are in `pressEnv` below, from eval.
{ config, lib, pkgs, estate-lib, ... }:
let
  cfg = config.manamesh.updatePress;

  # The press's note ([[forgepi-self-update-round-retry]], ADR-0073's amendment of 2026-11-04): the
  # ladder stops msa2's GitLab, and the boxes whose config lives there (`press_note` in SIBLINGS)
  # read a note the press leaves on their repo instead of failing while it is away. estate-lib's
  # press-note.nix spells the branch and the file once, for those readers and for this writer, and
  # caps how far ahead a reader believes one. The numbers are the press's: the note lives 90 min,
  # the ladder waits 16 for every reader's tick (they poll every 15) and their fetch, and starts
  # only with 60 of it left — the ladder and the restart took 11 and about 15 on 2026-10-31.
  pressNote = import "${estate-lib}/press-note.nix" { inherit pkgs; };
  # The boxes the press reboots after msa2, one wave each at `6-boxes` (ADR-0101).
  stagedBoxes = lib.count (r: r.stage or false) (builtins.fromJSON pressEnv.SIBLINGS);
  noteLifeS = 90 * 60;
  noteDeliveryS = 16 * 60;
  noteMinLeftS = 60 * 60;

  src = ./update-press;

  # The downloads' wait (modules/follow, [[press-one-run]] session 2): every prefetch runs
  # under it.
  follow = import ../../modules/follow { inherit pkgs; };

  # The press's own tools. The wrapper prefixes them onto the unit's PATH, and the build's
  # self-test runs on exactly that PATH — see `unitPath`.
  pressTools = [ pkgs.python3 pkgs.git pkgs.nix pkgs.coreutils pkgs.openssh
    # every download's wait ([[press-one-run]] session 2)
    follow
    # the path-ruled picker's prefetch ([[gitlab-update-path]] MR 4)
    pkgs.nix-prefetch-docker
    # the SOURCE-pin walk's two prefetchers (session 33,
    # [[craig-upstream-on-press]]): the tree's NAR hash, and — for a pin that
    # declares `yarnHashAttr` — the yarn offline cache's, computed from the
    # yarn.lock inside the tree the rev just produced.
    pkgs.nix-prefetch-git
    pkgs.prefetch-yarn-deps
    # `prefetch-yarn-deps` is not its own dependency closure: its wrapper
    # prefixes only nix-prefetch-git + coreutils, so the tools its RARER
    # branches shell out to come from whatever PATH runs it — `tar` for a
    # lock entry that resolves to a GIT dep (downloadGit packs the fetched
    # repo), `nix-hash` for the hashing step (already here via pkgs.nix).
    # craig's yarn.lock has such an entry and this PATH had no tar, so the
    # walk's first real run held craig — behind the WRONG error, because the
    # tool's cleanup masks its own cause (see prefetch_yarn's _yarn_err).
    # Measured 2026-09-04 on msa2, three runs for three, one variable held:
    # same lock, same tool store path, tar on PATH → rc=0 and the known-good
    # hash; tar off it → rc=1 ([[craig-upstream-on-press]]).
    pkgs.gnutar
    # nixci's runner ([[gitlab-runner-floor]] part 2): gpgv checks GitLab's signature on a
    # release's release.sha256 before the press takes a hash from it.
    pkgs.gnupg
    config.systemd.package
  ];

  # GitLab's release key for nixci's runner: the armored key as GitLab publishes it ships in
  # the repo, reviewable (update-press/gitlab-runner-release-key.asc); gpgv reads only a
  # binary keyring, so it is dearmored here once. update-press.py pins the fingerprint
  # (RUNNER_KEY_FPR) and its self-test reads this keyring for exactly that key.
  runnerKeyring = pkgs.runCommand "gitlab-runner-release-keyring"
    { nativeBuildInputs = [ pkgs.gnupg ]; } ''
      gpg --homedir "$TMPDIR" --dearmor < ${src}/gitlab-runner-release-key.asc > $out
    '';

  # What a NixOS service's PATH already holds before the wrapper adds anything (measured on
  # msa2 2026-09-14: `systemctl show -p Environment manamesh-update-resume` — coreutils,
  # findutils, gnugrep, gnused, systemd). The build's self-test runs on pressTools ++ this
  # and NOTHING else, because the sandbox's own PATH is richer than the unit's: f54169b's
  # self-test called `sh`, passed the build, and failed the resume unit at msa2's
  # activation (`FileNotFoundError: 'sh'`), which rolled the landing back. A tool the
  # press needs and the unit lacks now fails the BUILD.
  unitPath = lib.makeBinPath (pressTools ++ [ pkgs.coreutils pkgs.findutils pkgs.gnugrep
    pkgs.gnused config.systemd.package ]);

  # The self-test runs HERE, at build: the script proves its own teeth before every
  # run on msa2 (always-on in _press), but a check broken by an edit used to ship
  # green through the gate and red the ROUND's unit at the next press — the first
  # place it executed. Building msa2 (`nix flake check` on the forge gate, the box's
  # own converge) now fails instead ([[press-pi-round-reboot-stages]], the
  # gitlab-preflight convention).
  update-press = pkgs.runCommand "update-press"
    { nativeBuildInputs = [ pkgs.makeWrapper pkgs.python3 ]; } ''
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} \
        RUNNER_KEYRING=${runnerKeyring} \
        PRESS_NOTE_BRANCH=${pressNote.branch} PRESS_NOTE_FILE=${pressNote.file} \
        ${pkgs.python3}/bin/python3 ${src}/update-press.py --self-test
      install -Dm755 ${src}/update-press.py $out/bin/update-press
      wrapProgram $out/bin/update-press --prefix PATH : ${lib.makeBinPath pressTools}
    '';

  # 5.2's stop list and the two services it never stops now live in
  # modules/stop-pods.nix, with the unit that all three callers share
  # ([[msa2-stop-pods-unit]]). The press READS them — it does not re-derive them: two
  # enumerators that must agree is the shape of a bug this repo has had twice, and the
  # keep-up pair in particular is a name that lives in two dialects (the three literals
  # that red-lined two presses with the estate stopped — CLAUDE.md). `keepUp` itself is
  # declared beside the option, below.
  #
  # Point 0 still cross-checks this bake against the box's ACTIVE containers, and 5-config
  # still re-asserts KEEP_UP ∩ STOP = ∅ at runtime: a lane-1 service declared without
  # teaching the module refuses the press instead of running live through the backup
  # window (5.2→5.4) with its state snapshotted mid-write.
  stopUnits = config.manamesh.stopPods.units;
  keepUpUnits = config.manamesh.stopPods.keepUpUnits;

  # 5.2 and 5.8 are CALLERS since 2026-09-06 ([[press-stop-pods-batch]], session 4 of
  # [[estate-safe-shutdown]]): the stop is modules/stop-pods.nix's unit and the reboot is
  # modules/safe-stop.nix's — the same two units the estate's shutdown and a hand
  # `manamesh-safe-stop` go through — and the press reads each one's receipt. The unit
  # names are spelled HERE, once, guarded the way estate-lib's estate-off.nix guards the
  # unit its `off` starts (the assertion below: a name this generation does not declare fails
  # the BUILD, never a 5.x red after the merge with the estate half-stopped). Every wait
  # bound is the unit's OWN TimeoutStartSec, read rather than copied — the number that
  # would drift is exactly the one the wait rests on (the safe-stop.nix idiom).
  stopUnit = "manamesh-stop-pods.service";
  safeRebootUnit = "manamesh-safe-reboot.service";
  unitBoundSec = u:
    let
      svc = config.systemd.services.${lib.removeSuffix ".service" u} or null;
      v = if svc == null then null else (svc.serviceConfig.TimeoutStartSec or null);
      s = toString v;
    in
    if v == null
    then throw ("update-press: ${u} is missing or declares no TimeoutStartSec — the press "
      + "cannot bound a wait on a unit with no bound of its own")
    else if builtins.match "[0-9]+" s != null then lib.toInt s
    else throw ("update-press: ${u} declares TimeoutStartSec=${s}, which this module "
      + "cannot parse — write it as plain seconds");

  # 5.4's job list: every kopia job except ntfy (point 5.3's own step).
  backupJobs = lib.filter (n: n != "ntfy")
    (lib.attrNames config.manamesh.backups.jobs);

  # One environment for both units — the resume tail is the same script (--resume)
  # continuing the same state file, so the contract must be identical.
  pressEnv = {
    HOME = "/root";
    FORGE_URL = "https://forge.manamesh.org";
    FORGE_PROJECT = "architecture/manamesh";
    FORGE_REPO_URL = "https://forge.manamesh.org/architecture/manamesh.git";
    TOKEN_FILE = config.sops.secrets.forge_update_token.path;
    STATE_FILE = "/var/lib/manamesh-update/state.json";
    RUNNER_KEYRING = "${runnerKeyring}";
    WORK_DIR = "/var/lib/manamesh-update/repo";
    NTFY_TOPIC = "https://ntfy.manamesh.org/manamesh-update";
    # Point 0's kopia probe: TCP reach of the repo server (ADR-0073 rule 12's v1
    # form). Same mesh-IP pin as modules/kopia-client.nix — the script also parses
    # the reboot lane's kopia address out of this URL (one pin, two uses).
    KOPIA_SERVER = config.manamesh.kopiaClient.serverAddress;
    # The stage-only marker — read from the SAME option deploy-pull greps, so the
    # writer (this job's squash message) and the reader cannot drift.
    PRESS_MARKER = config.manamesh.deployPull.pressStageMarker;
    STOP_UNITS = lib.concatStringsSep " " stopUnits;
    KEEP_UP_UNITS = lib.concatStringsSep " " keepUpUnits;
    # 5.2's and 5.8's callers (stopUnit / safeRebootUnit above): the units, the stop's
    # live receipt (the stop module's own path option), and each unit's own bound.
    STOP_UNIT = stopUnit;
    STOP_PROGRESS_FILE = config.manamesh.stopPods.progressFile;
    STOP_BUDGET = toString (unitBoundSec stopUnit);
    SAFE_REBOOT_UNIT = safeRebootUnit;
    SAFE_REBOOT_BOUND = toString (unitBoundSec safeRebootUnit);
    BACKUP_JOBS = lib.concatStringsSep " " backupJobs;
    # The reboot lane (points 5.6-5.7): forced-command `status`/`reboot` on nas and
    # kopia (modules/reboot-trigger.nix). nas mesh IP = the backups.nix pin; re-pin
    # both together if nas re-enrolls.
    REBOOT_KEY_FILE = config.sops.secrets.reboot_trigger_key.path;
    NAS_ADDR = "100.94.1.94";
    DEPLOY_STATE_DIR = "${config.manamesh.deployPull.workDir}/state";
    # Point 6's estate-green read: the same Pi IP:port the push side uses
    # (modules/deploy-pull.nix reportScript). GET measured from msa2 2026-08-18.
    GATUS_API = "http://100.94.182.150:8080/api/v1";
    # Point 0 and the ladder's door ask NetBird's management whether a client the ladder restarts
    # could log in again ([[press-preflight-reads]]): the address the host agent itself is given
    # (modules/netbird-host.nix), NetBird's hosted default while that is unset.
    NETBIRD_MANAGEMENT = if config.manamesh.netbirdHost.managementUrl != null
      then config.manamesh.netbirdHost.managementUrl else "https://api.netbird.io";
    # The press's note (pressNote above): its names from estate-lib, its timings from here.
    PRESS_NOTE_BRANCH = pressNote.branch;
    PRESS_NOTE_FILE = pressNote.file;
    PRESS_NOTE_LIFE = toString noteLifeS;
    PRESS_NOTE_DELIVERY = toString noteDeliveryS;
    PRESS_NOTE_MIN_LEFT = toString noteMinLeftS;
    # Lazy credential helper (the deploy-pull idiom): git reads the helper's
    # stdout, so the token never enters argv or the environment — only the path
    # does. Any non-blank username works for a project access token over HTTPS.
    # PATH-scoped since MR 4: helpers are tried in order and the FIRST credential
    # wins, so an unscoped (or host-scoped) helper here would answer for
    # architecture/wallpi on the same forge with the manamesh token and 403 the
    # fetch. useHttpPath makes the forge host's credential context carry the repo
    # path; the helper key then matches ONLY the manamesh repo, and every sibling
    # authenticates per-invocation with its own `git -c` helper (the Pi
    # self-update idiom, built in the script from that repo's token_file).
    GIT_CONFIG_COUNT = "2";
    GIT_CONFIG_KEY_0 = "credential.https://forge.manamesh.org.useHttpPath";
    GIT_CONFIG_VALUE_0 = "true";
    GIT_CONFIG_KEY_1 =
      "credential.https://forge.manamesh.org/architecture/manamesh.git.helper";
    GIT_CONFIG_VALUE_1 =
      "!f() { echo \"username=update-press\"; echo \"password=$(cat ${config.sops.secrets.forge_update_token.path})\"; }; f";

    # The sibling resolve's contract. A sibling takes a FULL lock refresh — `[]` means all
    # inputs ([[pi-repos-resolve-all-inputs]]). nixci is the one sibling since the Pis left
    # the press on 2026-11-13 ([[pi-round-retired]]); the Pi repos rode a lane ("prebuilt",
    # ADR-0078) and a round (round 2) of their own until then.
    SIBLINGS = builtins.toJSON [
      {
        name = "nixci";
        api = "https://gitlab.manamesh.org";
        project = "manamesh/nixci";
        repo_url = "https://gitlab.manamesh.org/manamesh/nixci.git";
        token_file = config.sops.secrets.gitlab_nixci_update_token.path;
        workdir = "/var/lib/manamesh-update/repos/nixci";
        update_inputs = [ ];
        # Its box pulls this repo from msa2's GitLab, which the ladder stops: the press leaves its
        # note here, and nixci's self-update reads it (estate-lib's press-note.nix).
        press_note = true;
        # It joins the press's one order (ADR-0101, [[press-one-order]]): its merge carries the stage
        # marker, so its self-update stages and waits, and the press reboots it right after msa2 —
        # `6-boxes`, through its reboot lane at `addr` (netbird `srv_acc_nixci_ssh_tcp`; its host key
        # pinned below), where its own reboot unit gives a moved kernel one try.
        stage = true;
        addr = "100.94.167.39";
        mr_note = "Full lock refresh (x86_64, Hydra-cached; nixci's own gate evals the toplevel). The merge carries the stage marker: nixci stages, and the press reboots it right after msa2 (ADR-0101).";
      }
    ];
  };
in
{
  options.manamesh.updatePress = {
    enable = lib.mkEnableOption "the one-press update job ([[update-one-press]])";
  };

  config = lib.mkIf cfg.enable {
    sops.secrets.forge_update_token.sopsFile = ../../secrets/hosts/msa2-forge-update.yaml;
    # MR 4's sibling credential (see the header).
    sops.secrets.gitlab_nixci_update_token.sopsFile =
      ../../secrets/hosts/msa2-gitlab-update.yaml;
    sops.secrets.reboot_trigger_key = {
      sopsFile = ../../secrets/hosts/msa2-reboot.yaml;
      key = "ssh_key";
      mode = "0400";
    };

    # kopia's host key, read live 2026-08-18 (root@kopia:/etc/ssh/ssh_host_ed25519_key.pub)
    # — pinned for the reboot lane's StrictHostKeyChecking=yes; nas + forgebee are already
    # pinned in hosts/msa2/backups.nix. Re-read + re-pin if kopia is ever reinstalled.
    programs.ssh.knownHosts.kopia-mesh = {
      hostNames = [ "100.94.4.51" ];
      publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFsrPzBQ9rwIC4+YFIXA+DXn4ZZ9tsM04puFquQMhAeT";
    };
    # nixci's host key, read live 2026-11-08 (ssh-keyscan over the mesh) and matched against its
    # sops identity (ssh-to-age gives the nixci repo's `host_nixci` recipient) — pinned for the
    # reboot lane onto nixci ([[press-one-order]], netbird `srv_acc_nixci_ssh_tcp`). The address
    # is lan-accept-reporter.nix's; re-read and re-pin both if nixci is ever reinstalled.
    programs.ssh.knownHosts.nixci-mesh = {
      hostNames = [ "100.94.167.39" ];
      publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHak6YT33alwS2l24IdyvlO8QBJxcslxZ9D4j01DzO71";
    };

    environment.systemPackages = [ update-press ];

    # The ladder's two callers name units. A name this generation does not declare would
    # only be found at 5.2 or 5.8 — after the merge, with the estate half-stopped — so it
    # refuses here, at eval (as estate-lib's estate-off.nix refuses its own). Point 0 re-checks the running
    # generation with `systemctl cat` for the same reason at the runtime end.
    # The note's numbers hold together: a reader refuses one further ahead than estate-lib's cap,
    # and a freshly written note must outlast the delivery wait with the ladder's share left —
    # what lets 4-note write it again at most once (update-press.py's note_wait).
    assertions = [{
      # The stage marker has one text: the press writes deploy-pull's, and the boxes beyond the
      # triangle read estate-lib's (nixci's self-update) — the two cannot part.
      assertion = config.manamesh.deployPull.pressStageMarker == pressNote.stageMarker;
      message = "update-press: deploy-pull's stage marker (${config.manamesh.deployPull.pressStageMarker}) "
        + "is not estate-lib's (${pressNote.stageMarker}), which nixci's self-update reads — a press "
        + "merge would go live there.";
    } {
      assertion = noteLifeS <= pressNote.maxAheadS && noteDeliveryS + noteMinLeftS <= noteLifeS;
      message = "update-press: the press's note lives ${toString noteLifeS} s — no more than "
        + "estate-lib's cap of ${toString pressNote.maxAheadS} s, and at least the delivery wait "
        + "(${toString noteDeliveryS} s) plus what the ladder needs left (${toString noteMinLeftS} s).";
    }] ++ map (u: {
      assertion = config.systemd.services ? ${lib.removeSuffix ".service" u};
      message = "update-press: the ladder calls ${u}, which this host does not declare — "
        + "import modules/stop-pods.nix and modules/safe-stop.nix (5.2 and 5.8 are callers "
        + "of the estate's one stop and one shutdown, [[press-stop-pods-batch]]).";
    }) [ stopUnit safeRebootUnit ];

    systemd.services.manamesh-update = {
      description = "manamesh one-press update: resolve, gate, merge, ladder (points 0-5.8)";
      # Never let a switch restart this unit mid-run (the deploy-pull lesson): the
      # press's own landing changes this very module, and switch-to-configuration
      # would otherwise kill the run between merge and receipt.
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      environment = pressEnv;
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "manamesh-update";
        # The hang backstop for a call no wait follows (a `git push` carries no timeout).
        # Every wait inside ends on its verdict, a stall or its own ceiling
        # ([[press-one-run]] session 2), so this is no longer a sum of expected times — it
        # holds a heavy honest run with margin: two downloads at their 2-h ceiling, the
        # gate at its 3-h, deploy 20 min, stage 60, backups 90, and the stop, waves and
        # reboot ≈ 45 min — ≈ 10.5 h. (The 4 h it replaces was already under the script's
        # named bounds, 255 min.) Since session 3 the deploy wait follows main's gate with the
        # gate's own stall and 3-h ceiling; main's gate runs warm behind the MR's, so its
        # honest share stays minutes and the ceiling is a hang backstop, not a budget.
        TimeoutStartSec = "12h";
        ExecStart = "${update-press}/bin/update-press";
      };
      # No wantedBy, no timer: started by the press alone. The timer arrives only
      # behind [[boot-counting]] (ADR-0073 — it gates the timer, not the button).
      # Drill seams (update-guide.md, "Drilling the press"): `systemctl edit --runtime
      # manamesh-update` -> Environment=PRESS_DRILL=<name> — wave-reject, and point
      # 0's preflight-red, preflight-disk and preflight-netbird (refused, nothing touched) and the
      # ladder's door's ladder-netbird — with Environment=ESTATE_WAIT_S=120 to shorten point 0's
      # and the door's wait. Tear the drop-in down afterwards.
    };

    # The post-reboot resume tail (point 6): runs at EVERY boot; a boot with no run
    # parked at 5.8-reboot is a silent no-op (self-tested routing). This unit failing
    # IS the decided failure channel for "died after the reboot" — a real failing
    # unit, never a fire-and-forget script (the task file's condition).
    systemd.services.manamesh-update-resume = {
      description = "manamesh one-press update: post-reboot resume tail (point 6)";
      restartIfChanged = false;
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      environment = pressEnv;
      serviceConfig = {
        Type = "oneshot";
        # The tail's own bounds (update-press.py): finalize 25 + pods 20 + the moved services'
        # bars 25 + the Gatus drain 30 min, then one wave of up to 20 min per box the press reboots
        # after msa2 (`6-boxes`, the siblings marked `stage`), and 30 min to spare for the reads
        # between — so a box joining the order cannot outgrow it.
        TimeoutStartSec = "${toString (25 + 20 + 25 + 30 + 20 * stagedBoxes + 30)}min";
        ExecStart = "${update-press}/bin/update-press --resume";
      };
    };
  };
}
