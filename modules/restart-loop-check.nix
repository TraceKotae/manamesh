# modules/restart-loop-check.nix — systemd's own record of each automatic restart, as a checked
# script ([[restart-loops-unseen]], ADR-0033 amendment 2026-10-27): the health publishers'
# twin of the failed-units count, for the units that never reach it. A unit systemd restarts is
# `activating (auto-restart)` between a crash and its next start and `active` after it — never
# `failed` — so a service could crash hundreds of times a day under green rows: msa2's dhcpcd 295
# times in two days (2026-10-07/08), imagegen-control 121 times in one evening (2026-09-27).
#
# ⭐ THE WITNESS IS THE JOURNAL'S RESTART RECORD, not the unit's counter. systemd writes one entry
# per automatic restart (catalog 5eb03494…, "Automatic restarting of a unit has been scheduled",
# with UNIT= and N_RESTARTS=), from PID 1 — a user manager's carry USER_UNIT instead, hence
# `_PID=1`. A deliberate restart writes none: msa2's journal across the presses of 2026-10-26
# and 2026-10-27, which stop and start every pod and container, holds only real ones. Rejected:
# `NRestarts` — something zeroes it (msa2's dhcpcd read 0 two hours after two automatic restarts
# with no start between, 2026-10-27; a throwaway unit counts normally); systemd's start limit
# as the detector — it turns a self-healing loop into an outage, and the default 5 starts in
# 10 s never trips on a crash minutes apart; coredumps — they miss a loop of plain exits.
#
# The rule (Daniel, 2026-10-27): a unit restarted BURST or more times within WINDOW of this boot
# is a loop, and every unit counts — no exemptions. 30 minutes lets a loop that has ended clear
# inside the press's 6-gatus wait (30 min); the boot's own stragglers (agenda-control and
# update-control restart once at each msa2 boot, dhcpcd twice right after it on 2026-10-27)
# stay under 3.
#
# Prints `<unit>-restarted-<n>x-in-30min,` per looping unit — `<machine>-inner-` in front for a
# lane-1 container, whose journal `-M` reads — nothing when none loops, and `restarts-unread,`
# when the journal could not be read: refused, failed, silent past the bound, or a boot with
# not one line, because journalctl says nothing and exits 0 for a journal it finds nothing in,
# and an empty window is unread until a line proves the window itself (CLAUDE.md).
#
# The test seam is the journalctl binary (JOURNALCTL, and BOUND_S to keep the hang short): the
# build runs the lines the live tick runs against a stub that also checks the call it gets, so
# every verdict — names, the bar itself, none, a failing, empty, hanging or late journal, a
# container's names and its failure — is proven here. A check whose red never ran is unshipped
# code (CLAUDE.md).
{ pkgs }:
let
  burst = 3;
  window = "30min";
  restartScheduled = "5eb03494b6584870a536b337290809b3";
  script = pkgs.writeShellApplication {
    name = "restart-loop-check";
    runtimeInputs = [ pkgs.coreutils ];
    text = ''
      journalctl=''${JOURNALCTL:-${pkgs.systemd}/bin/journalctl}
      if [ $# -gt 1 ]; then echo "usage: restart-loop-check [MACHINE]" >&2; exit 2; fi
      m=''${1:-}
      pre=""
      if [ -n "$m" ]; then pre="$m-inner-"; fi
      ask() {
        if [ -n "$m" ]; then set -- -M "$m" "$@"; fi
        timeout "''${BOUND_S:-20}" "$journalctl" "$@"
      }
      unread() { printf '%srestarts-unread,' "$pre"; exit 0; }
      seen=$(ask -q -b -n 1 -o short-unix) || unread
      [ -n "$seen" ] || unread
      units=$(ask -q -b --since -${window} MESSAGE_ID=${restartScheduled} _PID=1 -o cat --output-fields=UNIT) \
        || unread
      [ -n "$units" ] || exit 0
      sort <<<"$units" | uniq -c | while read -r n u; do
        if [ -n "$u" ] && [ "$n" -ge ${toString burst} ]; then
          printf '%s%s-restarted-%sx-in-${window},' "$pre" "''${u%.service}" "$n"
        fi
      done
    '';
  };
  # Answers the two questions the way journalctl does, per $STUB: loop | below | none | fail |
  # empty (a boot with no line) | hang (a loop's answers, each after 5 s: only the bound makes
  # it unread) | late (the first answers, the second fails); a machine other than `claude` is
  # refused, the way `-M` refuses one machined does not know. A call the stub does not know
  # fails, so a typo in the live call reds here.
  stub = pkgs.writeShellScript "journalctl-stub" ''
    case "$STUB" in
      hang) sleep 5 ;;
      fail) echo "Failed to open journal: Input/output error" >&2; exit 1 ;;
    esac
    case "$*" in
      "-M "*) [ "$2" = claude ] || { echo "No machine '$2' known" >&2; exit 1; }; shift 2 ;;
    esac
    case "$*" in
      "-q -b -n 1 -o short-unix")
        [ "$STUB" = empty ] || echo "1793128976.509339 msa2 systemd[1]: Started Session 18 of User daniel." ;;
      "-q -b --since -${window} MESSAGE_ID=${restartScheduled} _PID=1 -o cat --output-fields=UNIT")
        case "$STUB" in
          late) echo "Failed to iterate through journal: Bad message" >&2; exit 1 ;;
          loop | hang)
            printf 'dhcpcd.service\nupdate-control.service\ndhcpcd.service\ngetty@tty1.service\n'
            printf 'dhcpcd.service\ngetty@tty1.service\ndhcpcd.service\ngetty@tty1.service\n' ;;
          below) printf 'dhcpcd.service\nagenda-control.service\ndhcpcd.service\n' ;;
        esac ;;
      *) echo "journalctl-stub: unexpected call: $*" >&2; exit 2 ;;
    esac
  '';
in
pkgs.runCommand "restart-loop-check" { } ''
  run() { STUB=$1 JOURNALCTL=${stub} BOUND_S=1 ${script}/bin/restart-loop-check "''${@:2}"; }
  want() { [ "$got" = "$2" ] || { echo "$1: '$got', want '$2'"; exit 1; }; }
  got=$(run loop);              want "a loop, and the bar itself" "dhcpcd-restarted-4x-in-${window},getty@tty1-restarted-3x-in-${window},"
  got=$(run below);             want "under the bar" ""
  got=$(run none);              want "no restart at all" ""
  got=$(run fail);              want "a failing journal" "restarts-unread,"
  got=$(run empty);             want "a boot with no line" "restarts-unread,"
  got=$(run hang);              want "a hanging journal" "restarts-unread,"
  got=$(run late);              want "a journal failing the second question" "restarts-unread,"
  got=$(run loop claude);       want "a container's loop" "claude-inner-dhcpcd-restarted-4x-in-${window},claude-inner-getty@tty1-restarted-3x-in-${window},"
  got=$(run loop ghost);        want "a container -M cannot open" "ghost-inner-restarts-unread,"
  rc=0; run none a b 2>/dev/null || rc=$?
  [ "$rc" = 2 ] || { echo "two arguments: exit $rc, want 2"; exit 1; }
  mkdir -p $out/bin
  ln -s ${script}/bin/restart-loop-check $out/bin/restart-loop-check
''
