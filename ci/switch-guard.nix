# ci/switch-guard.nix — the switch refusal (modules/deploy-pull.nix's header) asked of the pin's
# own pre-switch check, on seeded changes to a real host ([[landing-restarts-dhcpcd-live]]).
#
# The inhibitors are a declared model of what makes the switch restart a unit, so what can go
# wrong is that a value stops following its unit, or that a nixpkgs move changes what the check
# does with it. Each would leave the guard green and gone; this reds both at the gate, the
# press's merge request included. The check itself only ever reads the running system from
# /run/current-system, so the real script runs here with that one path pointed at a fixture.
# The values are plain text: nothing seeded is built, only its paths compared.
{ pkgs, lib, nixosConfigurations }:
let
  hosts = [ "msa2" "nas" "kopia" ];
  guarded = [ "dhcpcd.service" "systemd-udevd.service" ];

  base = nixosConfigurations.kopia;
  seeded = module: base.extendModules { modules = [ module ]; };
  values = cfg: lib.mapAttrs (_: builtins.unsafeDiscardStringContext) cfg.config.system.switch.inhibitors;
  json = cfg: builtins.toJSON (values cfg);

  undeclared = lib.concatMap
    (h: map (u: "${h}:${u}") (lib.filter (u: !(nixosConfigurations.${h}.config.system.switch.inhibitors ? ${u})) guarded))
    hosts;
in
pkgs.runCommand "deploy-switch-guard"
{
  nativeBuildInputs = [ pkgs.gnused pkgs.gnugrep ];
  UNDECLARED = lib.concatStringsSep " " undeclared;
  SYSTEMD_NAMED = lib.boolToString (lib.hasInfix
    (builtins.unsafeDiscardStringContext "${base.config.systemd.package}")
    ((values base)."systemd-udevd.service" or ""));
  BASE = json base;
  BEFORE = builtins.toJSON (builtins.removeAttrs (values base) guarded);
  DHCPCD = json (seeded { networking.dhcpcd.denyInterfaces = [ "manamesh-seed*" ]; });
  UDEV = json (seeded { services.udev.extraRules = "# manamesh-seed"; });
  OTHER = json (seeded { environment.etc."manamesh-seed".text = "seed"; });
} ''
  fail() { echo "FAIL: $*" >&2; exit 1; }

  [ -z "$UNDECLARED" ] || fail "a flake host lost a guarded unit: $UNDECLARED"
  [ "$SYSTEMD_NAMED" = true ] || fail "udevd's value no longer names the systemd package its unit comes from"

  sed "s#/run/current-system/switch-inhibitors#$PWD/running#" ${base.config.system.preSwitchChecksScript} > check.sh
  grep -qF "$PWD/running" check.sh || fail "the pin's check no longer reads /run/current-system/switch-inhibitors"

  # ask RUNNING INCOMING ACTION — the pin's check, its exit in $rc and its words in $said.
  mkdir incoming
  ask() {
    printf '%s' "$1" > running
    printf '%s' "$2" > incoming/switch-inhibitors
    rc=0
    said=$(bash ./check.sh "$PWD/incoming" "$3" 2>&1) || rc=$?
    echo "--- $3: exit $rc"; echo "$said" | grep -F -e ' : ' || true
  }
  says() { echo "$said" | grep -qF -- "$1"; }

  ask "$BASE" "$BASE" check
  [ "$rc" = 0 ] || fail "the running system refused itself: $said"

  ask "$BASE" "$DHCPCD" check
  [ "$rc" = 1 ] || fail "a change to dhcpcd's deny list passed the check: $said"
  says 'dhcpcd.service :' || fail "the refusal does not name dhcpcd: $said"
  says 'systemd-udevd.service :' && fail "a change to dhcpcd's deny list moved udevd's value: $said"

  ask "$BASE" "$DHCPCD" switch
  [ "$rc" = 1 ] || fail "the switch itself would take a change to dhcpcd's deny list: $said"

  ask "$BASE" "$DHCPCD" boot
  [ "$rc" = 0 ] || fail "a stage is refused too, so the landing has nowhere to go: $said"
  says 'Not checking switch inhibitors' || fail "boot did not skip the check: $said"

  ask "$BASE" "$UDEV" check
  [ "$rc" = 1 ] || fail "a udev rule passed the check: $said"
  says 'systemd-udevd.service :' || fail "the refusal does not name udevd: $said"
  says 'dhcpcd.service :' && fail "a udev rule moved dhcpcd's value: $said"

  ask "$BASE" "$OTHER" check
  [ "$rc" = 0 ] || fail "a change to neither unit was refused: $said"

  ask "$BEFORE" "$BASE" check
  [ "$rc" = 0 ] || fail "the landing that adds the keys was refused: $said"

  echo "ok: the pin's check refuses dhcpcd's and udevd's own changes, each by name, and nothing else"
  touch $out
''
