# ci/gate-roots.nix — the forge gate's flake-check roots every check it built, read from the check's
# own log (ci/gate-roots.sh, [[gate-keeps-check-results]]). Its way of failing is quiet: a log it
# reads nothing from would root nothing, and nixci's Monday collection would delete the systems'
# closures. So the script runs here on a log cut from pipeline 5021 and on that log broken each way
# it refuses, under busybox's tools as in the gate image, against a stand-in nix-store that answers
# from ci/gate-roots-fixture/outputs.map (its header says what is real and what is added). Its
# inputs are the script and the fixture alone, so a landing that touches neither does not rerun it.
{ pkgs }:
let
  # `--query --outputs <drv>…` from the map; `--check-validity <path>…` fails on $STUB_INVALID.
  nixStore = pkgs.writeShellScript "nix-store" ''
    case "$1" in
      --query)
        [ "$2" = --outputs ] || { echo "stand-in nix-store: unexpected $*" >&2; exit 2; }
        shift 2
        for d in "$@"; do
          awk -v d="$d" '$1 == d { for (i = 2; i <= NF; i++) print $i; found = 1 } END { exit !found }' \
            "$FIXTURE/outputs.map" || { echo "error: path '$d' is not valid" >&2; exit 1; }
        done ;;
      --check-validity)
        shift
        for p in "$@"; do
          [ "$p" != "''${STUB_INVALID:-}" ] || { echo "error: path '$p' is not valid" >&2; exit 1; }
        done ;;
      *) echo "stand-in nix-store: unexpected $*" >&2; exit 2 ;;
    esac
  '';
in
pkgs.runCommand "gate-roots"
{
  nativeBuildInputs = [ pkgs.busybox pkgs.shellcheck ];
  FIXTURE = ./gate-roots-fixture;
} ''
  fail() { echo "FAIL: $*" >&2; exit 1; }
  shellcheck ${./gate-roots.sh} ${nixStore}
  mkdir bin && ln -s ${nixStore} bin/nix-store && export PATH="$PWD/bin:$PATH"
  # the gate image's tools are busybox's: the script's awk and grep must be the ones it runs with
  for t in awk grep; do
    [ "$(readlink -f "$(command -v "$t")")" = "$(readlink -f ${pkgs.busybox}/bin/busybox)" ] \
      || fail "$t here is $(readlink -f "$(command -v "$t")"), not busybox's"
  done
  script=${./gate-roots.sh}
  log=$FIXTURE/ok.log

  # run CASE LOG — the script on LOG into a fresh ./roots; its words in $said, its exit in $rc
  run() {
    rm -rf roots; rc=0
    said=$(bash "$script" "$2" roots 2>&1) || rc=$?
    echo "[$1] exit $rc: $said"
  }
  # refused CASE WORDS — exit 1, the reason said, and nothing linked
  refused() {
    [ "$rc" -eq 1 ] || fail "$1: exit $rc, not a refusal"
    case "$said" in *REFUSED*"$2"*) ;; *) fail "$1: refused without saying '$2'" ;; esac
    [ ! -e roots ] || fail "$1: refused, yet left roots behind"
  }

  # Every check rooted under its name, and the devShell and the build log's look-alike left out:
  # seven links for six checks, docs-site's second output under its output's name.
  run ok "$log"
  [ "$rc" -eq 0 ] || fail "ok: exit $rc"
  [ "$(ls roots | tr '\n' ' ')" = "docs-site docs-site-doc errexit-lint kopia msa2 nas silverbullet-code " ] \
    || fail "ok: the roots are $(ls roots | tr '\n' ' ')"
  [ "$(readlink roots/msa2)" = /nix/store/zmx5b9krbsm2fyldrh13s4bby2qwyc9w-nixos-system-msa2-26.05.20261105.c56a87d ] \
    || fail "ok: msa2 points at $(readlink roots/msa2)"
  [ "$(readlink roots/docs-site-doc)" = /nix/store/7k2d9qv0x3w5s1n8m4c6b0f2a9zhgr3j-docs-site-doc ] \
    || fail "ok: docs-site-doc points at $(readlink roots/docs-site-doc)"
  case "$said" in *"gc roots: 6 checks, 7 outputs"*) ;; *) fail "ok: said '$said'" ;; esac

  # nix words the pair differently: every check named, none with its derivation
  grep -v '^derivation evaluated to' "$log" > reworded.log
  run reworded reworded.log; refused reworded "6 checks named, 0 with their derivation"
  # nix words the check line differently: no check named at all
  sed 's/^checking derivation checks\./checking check /' "$log" > unnamed.log
  run unnamed unnamed.log; refused unnamed "names no check"
  # one check without its derivation line
  grep -v 'silverbullet-code\.drv$' "$log" > unpaired.log
  run unpaired unpaired.log; refused unpaired "6 checks named, 5 with their derivation"
  # a host's system missing, and a host's check that is not its system
  grep -v -e 'checks\.x86_64-linux\.nas\.\.\.$' -e 'nixos-system-nas-' "$log" > nonas.log
  run nonas nonas.log; refused nonas "no system for nas"
  sed 's|pbq-nixos-system-kopia-26.05.20261105.c56a87d.drv|pbq-kopia-0.21.drv|' "$log" > notsystem.log
  run notsystem notsystem.log; refused notsystem "no system for kopia"
  # a name nix had to quote
  sed 's/checks\.x86_64-linux\.errexit-lint\.\.\./checks.x86_64-linux."errexit lint".../' "$log" > quoted.log
  run quoted quoted.log; refused quoted "a check name this reading does not take"
  # a derivation the store cannot answer for, and an output it does not hold
  sed 's/d73qq569xib0rwf02d4f0sznynzl1wbv-errexit-lint/00000000000000000000000000000000-errexit-lint/' "$log" > unknown.log
  run unknown unknown.log; refused unknown "the store cannot say what"
  export STUB_INVALID=/nix/store/zyx4jxmnn49fhy8zxwwla8s35i1vpghv-silverbullet-code
  run invalid "$log"; refused invalid "not in the store"
  unset STUB_INVALID
  # a log it cannot read, and arguments it does not take
  run absent ./no-such.log; refused absent "cannot read"
  rc=0; said=$(bash "$script" 2>&1) || rc=$?
  [ "$rc" -eq 2 ] || fail "no arguments: exit $rc, not 2"
  touch $out
''
