# hosts/msa2/press.nix — the rebuilt press (ADR-0102), as far as it is built: the first piece of
# part 1. `manamesh-press-prepare.service` reads each repo's `main` with a token that cannot
# write, builds every box's system from it on msa2, and keeps the run under
# /var/lib/manamesh-press — per repo the commit, per box the system. Nothing starts it but a
# hand: its timer, its Gatus row and the wall's menu come with [[press-on-its-timer]], what an
# update moves with [[press-one-revision-per-input]] and [[press-download-and-build]]. How to
# start a run, read its record and fire its sad paths: press/README.md.
#
# The old press (update-press.nix) is untouched and shares nothing with this file.
#
# Why this shape:
#   * The roster (press/roster.nix) is the one list of the press's repos and boxes. The program
#     is handed it as a file and names none of them, and the later parts read the same list.
#   * The build runs as root in THIS unit's cgroup — root's `nix build` opens the store itself,
#     with no daemon in between — so the cache builder's containment binds here as it does
#     there, and is taken from that unit by reference: the memory caps and the cores are sized
#     together (hosts/msa2/nixcache.nix, `localBuildCores`), and one home keeps them together.
#   * The suite runs HERE, at the build, on the unit's own PATH (update-press.nix's rule: a
#     tool the unit lacks must fail the build, not the first run). msa2's system holds this
#     package, so the forge gate's flake-check runs the suite on every pipeline.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.press;
  roster = import ./press/roster.nix;

  # A read of a repo waits out a dark forge, bounded — the estate's bound, which lives in
  # modules/deploy-pull/forge-retry.sh as its two defaults. They are spelled once more here
  # because that file is bash; the assertion below holds the two spellings together.
  fetchRetries = 16;
  fetchWaitS = 30;
  retrySrc = builtins.readFile ../../modules/deploy-pull/forge-retry.sh;

  secretPath = name: config.sops.secrets.${name}.path;

  rosterFile = pkgs.writeText "press-roster.json" (builtins.toJSON {
    schema = "press-roster/v1";
    state_dir = "/var/lib/manamesh-press";
    # A prepared update is kept seven days (Daniel, 2026-11-14; ADR-0102's amendment).
    keep_days = 7;
    cores = config.manamesh.nixcache.localBuildCores;
    fetch_retries = fetchRetries;
    fetch_wait_s = fetchWaitS;
    repos = lib.mapAttrs
      (_: r: {
        inherit (r) url;
        branch = r.branch or "main";
        token_user_file = secretPath "${r.token}_user";
        token_file = secretPath r.token;
      })
      roster.repos;
    boxes = map
      (b: {
        inherit (b) name repo;
        attr = b.attr or "nixosConfigurations.${b.name}.config.system.build.toplevel";
      })
      roster.boxes;
  });

  # The nix this box itself runs: the same commit gives the same system path on msa2 and on the
  # box (measured 2026-11-14), and that was measured with the hosts' own nix.
  pressTools = [ pkgs.git config.nix.package pkgs.coreutils ];

  # What a NixOS service's PATH holds before a wrapper adds anything (update-press.nix,
  # `unitPath`): the suite runs on the tools above and these, and nothing else.
  unitPath = lib.makeBinPath (pressTools ++ [ pkgs.coreutils pkgs.findutils pkgs.gnugrep
    pkgs.gnused config.systemd.package ]);

  # The interpreter is named, not found (modules/follow's rule). The two files are copied one
  # by one, so an edit to the folder's README builds nothing.
  press-prepare = pkgs.runCommand "press-prepare"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      mkdir suite
      cp ${./press/prepare.py} suite/prepare.py
      cp ${./press/test_prepare.py} suite/test_prepare.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_prepare.py
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/press-prepare \
        --add-flags ${./press/prepare.py} \
        --prefix PATH : ${lib.makeBinPath pressTools}
    '';
in
{
  options.manamesh.press.enable = lib.mkEnableOption ''
    the rebuilt press (ADR-0102), as far as it is built: part 1's hand-started run, which builds
    every box's system on msa2 and keeps each run under /var/lib/manamesh-press
  '';

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = lib.all (b: roster.repos ? ${b.repo}) roster.boxes;
        message = "hosts/msa2/press/roster.nix: a box names a repo the roster does not hold.";
      }
      {
        assertion = lib.allUnique (map (b: b.name) roster.boxes);
        message = "hosts/msa2/press/roster.nix: a box is named twice.";
      }
      {
        assertion = lib.hasInfix "\${FORGE_RETRY_MAX:-${toString fetchRetries}}" retrySrc
          && lib.hasInfix "\${FORGE_RETRY_SLEEP:-${toString fetchWaitS}}" retrySrc;
        message = ''
          hosts/msa2/press.nix: the press waits out a dark forge ${toString fetchRetries} × ${toString fetchWaitS} s, and
          modules/deploy-pull/forge-retry.sh no longer has those two defaults. They are one
          bound: move both, or say here why the press's differs.
        '';
      }
    ];

    # The two repos msa2 had no token for (Daniel, 2026-11-14: *"8. yes"*): `msa2-press-read`,
    # a read_repository deploy token on each, no expiry. A file each, so that adding one was a
    # plain encrypt and the next repo's will be too (.sops.yaml). manamesh and nixci are read
    # with the pairs msa2 already holds (press/roster.nix), whose secrets their own modules
    # declare.
    sops.secrets.press_token_forgebee_user.sopsFile = ../../secrets/hosts/msa2-press-forgebee.yaml;
    sops.secrets.press_token_forgebee.sopsFile = ../../secrets/hosts/msa2-press-forgebee.yaml;
    sops.secrets.press_token_wallbee_user.sopsFile = ../../secrets/hosts/msa2-press-wallbee.yaml;
    sops.secrets.press_token_wallbee.sopsFile = ../../secrets/hosts/msa2-press-wallbee.yaml;

    # On root's PATH for a drill, which is this program with a doctored roster (press/README.md).
    environment.systemPackages = [ press-prepare ];

    systemd.services.manamesh-press-prepare = {
      description = "The press's part 1: build every box's system from its repo's main and keep the run (ADR-0102)";
      # A landing that changes this unit must not end a run that is building: the change
      # takes effect at the next start (the cache builder's rule).
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      # nix keeps its git and evaluation caches under ~/.cache; the cache builder's are there.
      environment.HOME = "/root";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${press-prepare}/bin/press-prepare --roster ${rosterFile}";
        StateDirectory = "manamesh-press";
        # The backstop for a build that hangs, and the one bound on an image that a build
        # fetches and that trickles (prepare.py's header says why no watchdog sits on the
        # build). Six hours: msa2's own stage of an eleven-day move took 21 minutes
        # ([[host-nix-scheduler-memory]]), and a run must be over before the next day's.
        TimeoutStartSec = "6h";
        inherit (config.systemd.services.nixcache-build.serviceConfig)
          CPUWeight IOSchedulingClass MemoryHigh MemoryMax;
      };
    };
  };
}
