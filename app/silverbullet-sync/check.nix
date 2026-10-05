# checks.silverbullet-sync — the worker's suite, run in the forge gate against what the image ships.
#
# The sync is tested on throwaway repositories with real git and real git-lfs (src/tests/): two
# bare repos, two other writers with clones of their own, no network. Three things this check
# adds to "the tests pass":
#
#   * the package under test is app.nix's `package` — the path the image carries — never the
#     source folder, so a module the image leaves out fails here;
#   * git-lfs must be on PATH and no test may be skipped: the suite's LFS cases are the proof
#     that an object crosses with its pointer, and a skipped proof is a green that proves nothing;
#   * the settings file msa2's unit hands the pod is read through the worker's own command, and a
#     file that is off must be refused by it;
#   * a vault's tree page is named twice — here, where it is committed, and in obsidianai's
#     profiles, where it is drawn for a run and never committed — and the suite holds the two to
#     each other: a page obsidianai draws that this worker does not commit is nobody's on `main`.
#
# The suite takes about five minutes, most of it `test_crash.py` — a pass killed at each of its
# eight steps and run again, for every flow — and `test_fuzz.py`'s seeded random writers. It is
# rebuilt only when the worker, its tests or the packages under them change.
#
# The body takes that file as an argument (app/silverbullet/git-lfs-check.nix's shape): flake.nix
# hands it the value from msa2's own unit, and a workstation that may not evaluate a host builds
# the same body with app.nix's `configFile`.
{ pkgs, shippedConfig }:
let
  app = import ./app.nix { inherit pkgs; };
  # named below so the recipe is built here, with the plain package set, whether or not a pod
  # loads it yet: a recipe that does not build must not wait for the landing that enables it
  image = import ./image.nix { inherit pkgs; };
in
pkgs.runCommand "silverbullet-sync-tests"
{
  env.PYTHONDONTWRITEBYTECODE = "1";
  nativeBuildInputs = [ app.testEnv ] ++ app.tools;
  inherit shippedConfig;
} ''
  set -o pipefail
  fail() { echo "silverbullet-sync check: $*" >&2; exit 1; }
  export HOME=$TMPDIR

  git lfs version > /dev/null || fail "no git-lfs on PATH: the LFS cases would not run"

  export PYTHONPATH=${app.package}/lib
  export SILVERBULLET_SYNC_SHIPPED_CONFIG=$shippedConfig
  export SILVERBULLET_SYNC_OBSIDIANAI_PROFILES=${../obsidianai/config/vault-profiles.yaml}
  ( cd ${./src/tests} && python3 -m pytest -q -p no:cacheprovider -rs . ) | tee $TMPDIR/pytest.log
  if grep -q -E '[0-9]+ skipped' $TMPDIR/pytest.log; then
    fail "a test was skipped here, where every one must run"
  fi

  # the command as the image runs it, from the store: it reads the shipped settings (the suite
  # above has already held them to what the estate expects), and refuses a file that is off
  sync=${app.appRoot}/bin/silverbullet-sync
  $sync --config $shippedConfig config

  printf '{"state_dir": "/data", "identity": {"name": "n", "email": "e"}, "vualts": []}' > $TMPDIR/off.json
  rc=0; $sync --config $TMPDIR/off.json config > /dev/null 2> $TMPDIR/off.err || rc=$?
  [ "$rc" = 2 ] || fail "settings with an unknown key were not refused (exit $rc)"
  grep -q 'unknown key(s) vualts' $TMPDIR/off.err || fail "the refusal does not name the key"

  test -x ${image} || fail "the image recipe gave no stream script"

  # the worker's seat runs under docker's init. Without one the worker is the seat's first
  # process and inherits every helper git leaves behind, which it never collects: 149 defunct
  # processes in 18.5 hours on msa2 (2026-10-05), against the seat's limit of 256. The effect
  # needs hours to show, so what is held here is that the mechanism is declared.
  python3 - ${./compose.yaml} <<'PY' || fail "compose.yaml: the worker's seat does not set 'init: true'"
import sys, yaml
seat = yaml.safe_load(open(sys.argv[1]))["services"]["worker"]
sys.exit(0 if seat.get("init") is True else 1)
PY

  touch $out
''
