# hosts/msa2/update-press.nix — what is left of the old press on msa2 ([[update-one-press]],
# ADR-0073/0075), since its units went on 2026-11-15 ([[pi-consolidation]] #35; ADR-0102's
# amendments of 2026-11-14 and 2026-11-15).
#
# The old press was `manamesh-update.service` and its post-reboot tail,
# `manamesh-update-resume.service`: one press resolved every input, merged under the stage
# marker, backed everything up and rebooted nas, kopia, msa2 and nixci. It could not land
# forgebee or wallbee, and from 2026-11-10 only a rule in prose kept it from being pressed.
# The rebuilt press (press.nix, press/README.md) takes its place part by part, and the wall's
# menu starts that one. So this file declares NO unit and puts NO command on root's PATH: the
# old press cannot be started from the wall, by a timer, or by its name from a shell. (Run by
# hand, `update-press` paged as a real run would — [[press-dry-run-pages]].)
#
# What stays, and why:
#   * The program's file, update-press/update-press.py, is still the home of the rules that
#     decide what an update moves: ci/declared-pin-lint.py imports them, and the rebuilt
#     press's part 1 runs them unchanged, as a program of its own (press/pins.py, packaged
#     by press.nix), until they move into a file of their own ([[press-rules-own-file]]).
#     Its SELF-TEST therefore still runs where msa2's system is built — `system.checks`,
#     below — so a rule broken by an edit fails the forge's gate. The file is in msa2's
#     system as that program's rules and as nothing that can be started by itself.
#   * The three credentials the rebuilt press's parts 2 and 3 will use (Daniel, 2026-11-15):
#     the two tokens that merge — `update-press`, Maintainer, `api`, on architecture/manamesh
#     (secrets/hosts/msa2-forge-update.yaml, `forge_update_token`) and on manamesh/nixci
#     (secrets/hosts/msa2-gitlab-update.yaml, `gitlab_nixci_update_token`; forgepi's key sits
#     beside it, a revoked value, until that file is next edited under a YubiKey) — and the
#     reboot lane's ssh key (secrets/hosts/msa2-reboot.yaml; its public half is on each of the
#     five boxes msa2 asks — nas, kopia, nixci, wallbee, forgebee — which all carry estate-lib's
#     reboot-lane.nix). The tokens are read by part 2 (press.nix, the roster's `merge_token`),
#     and the lane's key by its last station and by `manamesh-press boxes`, which ask every
#     box what it staged (press.nix, `laneOf`).
#   * The reboot lane's two pinned host keys, kopia's and nixci's, which belong with that key.
#   * The stage marker's one text, held equal between deploy-pull, which the triangle reads,
#     and estate-lib, which nixci's self-update reads: part 2 writes it next.
#
# What went with the units: the ladder's environment, its callers' names for the estate's
# stop and shutdown units (modules/stop-pods.nix and modules/safe-stop.nix declare both, as
# before, for the estate's shutdown and a hand), the press's note and its timings, and the
# sibling list. The old state folder, /var/lib/manamesh-update, is left on msa2 as it is.
# Nothing reads its last record any more: the chip and the band draw the rebuilt press's own
# entry, and hoststats stopped relaying the record, on 2026-11-15 ([[press-on-the-wall]]).
{ config, lib, pkgs, estate-lib, ... }:
let
  cfg = config.manamesh.updatePress;

  # estate-lib's press-note.nix: the branch and file of the note the old ladder left for the
  # boxes whose repo it stopped — the self-test is handed both — and the stage marker's text.
  pressNote = import "${estate-lib}/press-note.nix" { inherit pkgs; };

  src = ./update-press;

  # The downloads' wait (modules/follow, [[press-one-run]] session 2): every prefetch runs
  # under it.
  follow = import ../../modules/follow { inherit pkgs; };

  # The old press's own tools: what its wrapper put on its unit's PATH. No unit runs it now, and
  # the self-test still runs on exactly that PATH — see `unitPath` — so it proves what it
  # proved: that every tool a rule calls is one the list names.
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

  # What a NixOS service's PATH already holds before a wrapper adds anything (measured on
  # msa2 2026-09-14, on the resume unit this file declared then: coreutils, findutils,
  # gnugrep, gnused, systemd). The build's self-test runs on pressTools ++ this and NOTHING
  # else, because the sandbox's own PATH is richer than a unit's: f54169b's self-test called
  # `sh`, passed the build, and failed the resume unit at msa2's activation
  # (`FileNotFoundError: 'sh'`), which rolled the landing back. Part 1 of the rebuilt press
  # holds its suites to the same rule (press.nix).
  unitPath = lib.makeBinPath (pressTools ++ [ pkgs.coreutils pkgs.findutils pkgs.gnugrep
    pkgs.gnused config.systemd.package ]);

  # The self-test runs HERE, at build, on the PATH the old unit had: the program proves its own
  # teeth, and a check broken by an edit fails msa2's build — `nix flake check` on the forge's
  # gate, and the box's own converge. The output is a marker and nothing else: no wrapper and
  # no program, so this file puts no way to start the old press into the system it builds.
  update-press-selftest = pkgs.runCommand "update-press-selftest" { } ''
    env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} \
      RUNNER_KEYRING=${runnerKeyring} \
      PRESS_NOTE_BRANCH=${pressNote.branch} PRESS_NOTE_FILE=${pressNote.file} \
      ${pkgs.python3}/bin/python3 ${src}/update-press.py --self-test
    touch $out
  '';
in
{
  options.manamesh.updatePress = {
    enable = lib.mkEnableOption ''
      what is left of the old press ([[update-one-press]]): its rules' self-test in this host's
      build, and the credentials the rebuilt press's parts 2 and 3 will use. It declares no unit
    '';

    # GitLab's release key as the keyring gpgv reads (`runnerKeyring`, above), for the rebuilt
    # press's part 1, which runs these rules as they are (press.nix, press/pins.py): one
    # keyring, made here once, beside the fingerprint the rules pin and the self-test that
    # reads it.
    runnerKeyring = lib.mkOption {
      type = lib.types.package;
      readOnly = true;
      default = runnerKeyring;
      description = "GitLab's runner release key, dearmored: what the rules' RUNNER_KEYRING names.";
    };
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

    # A dependency of the build and no part of the built system (NixOS's own option for a check
    # that validates a configuration).
    system.checks = [ update-press-selftest ];

    assertions = [{
      # The stage marker has one text: deploy-pull's, which msa2, nas and kopia read, and
      # estate-lib's, which nixci's self-update reads — the two cannot part. The old press wrote
      # it and part 2 of the rebuilt one will ([[press-stage]]).
      assertion = config.manamesh.deployPull.pressStageMarker == pressNote.stageMarker;
      message = "update-press: deploy-pull's stage marker (${config.manamesh.deployPull.pressStageMarker}) "
        + "is not estate-lib's (${pressNote.stageMarker}), which nixci's self-update reads — a press "
        + "merge would go live there.";
    }];
  };
}
