# ci/boot-poke.nix — a box pokes its own pull once after a boot (modules/deploy-poke.nix's header,
# [[deploy-staged-reconcile-at-boot]]), so a staged landing finalizes then and not at the next tick.
#
# What can go wrong is quiet: the timer lost, an OnBootSec that fires inside a switch, a script that
# stopped honouring the quiet hours or stopped reaching the pull. None of them reds a unit, and the
# box only reads `staged` for longer. So every host's two units are read here, and the script runs
# at a time inside the quiet hours and at one outside them. Outside them it reaches systemctl, which
# has no manager to talk to in a build; its words before that are the witness.
{ pkgs, lib, nixosConfigurations }:
let
  hosts = [ "msa2" "nas" "kopia" ];
  units = h: nixosConfigurations.${h}.config.systemd;
  plain = v: builtins.unsafeDiscardStringContext (toString v);

  # Each host's two units against the rule; every word here is a fault, named by host.
  faults = h:
    let
      t = (units h).timers.manamesh-deploy-boot-poke or null;
      s = (units h).services.manamesh-deploy-boot-poke or null;
      sub = (units h).services.manamesh-deploy-poke or null;
    in
    if t == null || s == null || sub == null then [ "${h}: a unit is not declared" ]
    else
      lib.optional (!(lib.elem "timers.target" t.wantedBy)) "${h}: the timer is not wanted by timers.target"
      ++ lib.optional ((t.timerConfig.OnActiveSec or null) == null) "${h}: the timer has no OnActiveSec"
      ++ lib.optional (t.timerConfig ? OnBootSec) "${h}: the timer uses OnBootSec, which fires inside a switch"
      ++ lib.optional (!(lib.hasInfix (plain s.serviceConfig.ExecStart) (plain sub.serviceConfig.ExecStart)))
        "${h}: the boot poke runs another script than the subscription";

  script = (units "kopia").services.manamesh-deploy-boot-poke.serviceConfig.ExecStart;
in
pkgs.runCommand "deploy-boot-poke"
{
  FAULTS = lib.concatStringsSep "; " (lib.concatMap faults hosts);
} ''
  fail() { echo "FAIL: $*" >&2; exit 1; }
  [ -z "$FAULTS" ] || fail "$FAULTS"

  # at TIME — the real script under a fake clock; its words in $said.
  at() {
    said=$(LD_PRELOAD=${pkgs.libfaketime}/lib/libfaketime.so.1 FAKETIME="$1" FAKETIME_DONT_FAKE_MONOTONIC=1 \
      ${script} 2>&1) || true
    echo "at $1: $said"
  }

  at "2026-01-01 04:30:00"
  case "$said" in *"quiet hours"*ignored*) ;; *) fail "inside the quiet hours the script did not stand down" ;; esac
  case "$said" in *"starting manamesh-deploy-pull"*) fail "inside the quiet hours the script went on to the pull" ;; esac

  at "2026-01-01 12:30:00"
  case "$said" in *"starting manamesh-deploy-pull.service"*) ;; *) fail "outside the quiet hours the script did not reach the pull" ;; esac
  case "$said" in *ignored*) fail "outside the quiet hours the script stood down" ;; esac

  touch $out
''
