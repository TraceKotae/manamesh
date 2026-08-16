{ config, lib, pkgs, ... }:
# hosts/kopia/power.nix — declarative RTC wake for the kopia box (ADR-0011 amendment, the
# "RTC-wake" half of Phase 10; the idle-shutdown WATCHER stays deferred).
#
# ⚠ IF YOU SHIP THE IDLE-SHUTDOWN WATCHER, READ THIS FIRST (2026-08-16, [[nixpkgs-lane]] PR 2).
# This box now publishes host health to Gatus `hosts_kopia` against an **11-minute dead-man**
# (hosts/kopia/health-publisher.nix). That endpoint is correct only because the box is up 24/7
# today — measured the same day: 11h51m up, 6d15h before that, no routine power-down. A watcher
# that powers the box off makes it go silent ON PURPOSE, and the dead-man cannot tell that from
# a wedged box: it will red and page every single sleep. Closing that is part of the watcher's
# work, not a follow-up — either the watcher pushes a final verdict and Gatus gets a maintenance
# window for the sleep, or `hosts_kopia`'s heartbeat goes and the endpoint keeps only its
# push-side verdicts. Do not ship the watcher and leave this endpoint as it stands.
#
# Arms the hardware RTC alarm from LINUX so the box reliably powers on for the nightly
# backup window WITHOUT touching the BIOS (the box has no GPU → BIOS access is impractical).
# A pre-existing BIOS 6am-UTC alarm stays as a backstop; the RTC has a single alarm
# register, so this Linux-armed alarm (re-armed on boot + daily mid-window) takes
# precedence (last write wins).
#
# Verified live 2026-06-14: rtc0 = rtc_cmos · /sys/class/rtc/rtc0/wakealarm writable · RTC
# kept in UTC (RTC in local TZ: no) · rtcwake present · rtc wakeup = enabled. The register
# was EMPTY (the BIOS 6am only arms at POST), i.e. an already-running box had NO standing
# wake — this fills that gap.
let
  cfg = config.manamesh.kopia.rtcWake;
  coreutils = pkgs.coreutils;
  arm = pkgs.writeShellScript "kopia-rtcwake-arm" ''
    set -euo pipefail
    # Next occurrence of HH:MM UTC strictly in the future (RTC is UTC, so plain epoch math).
    target=$(${coreutils}/bin/date -u -d "today ${cfg.atUTC}" +%s)
    now=$(${coreutils}/bin/date -u +%s)
    if [ "$target" -le "$now" ]; then
      target=$(${coreutils}/bin/date -u -d "tomorrow ${cfg.atUTC}" +%s)
    fi
    # Clear any pending alarm (incl. a stale BIOS one), then arm. -u = RTC is in UTC.
    echo 0 > /sys/class/rtc/rtc0/wakealarm 2>/dev/null || true
    ${pkgs.util-linux}/bin/rtcwake -m no -u -t "$target"
    echo "kopia-rtcwake: armed wake for $(${coreutils}/bin/date -u -d @"$target") UTC (now $(${coreutils}/bin/date -u))"
  '';
in
{
  options.manamesh.kopia.rtcWake = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Arm the hardware RTC wake alarm from Linux so the kopia box powers on for the
        nightly backup window (ADR-0011) — no BIOS access needed. Independent of the
        (deferred) idle-shutdown watcher.
      '';
    };
    atUTC = lib.mkOption {
      type = lib.types.str;
      default = "02:55";
      description = ''
        HH:MM (UTC) to wake — a few minutes before the 03:05 UTC first backup, for cold-boot
        + ZFS-import + mesh-rejoin headroom before msa2's orchestrator connects.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    # The arm action. Run on boot (just after a wake) AND daily at 03:02 UTC (mid-window,
    # box guaranteed on) so a long-uptime box always keeps a standing future alarm and the
    # eventual idle-shutdown already has tomorrow's wake set before it powers off.
    systemd.services.kopia-rtcwake = {
      description = "Arm the RTC wake alarm for the backup window (declarative; no BIOS) — ADR-0011";
      after = [ "time-sync.target" ];
      wants = [ "time-sync.target" ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = arm;
      };
    };
    systemd.timers.kopia-rtcwake = {
      description = "Arm/refresh the RTC wake alarm on boot + daily (ADR-0011)";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        OnCalendar = "*-*-* 03:02:00 UTC";
        Persistent = false; # a missed daily refresh just waits — boot-arm covers the gap
      };
    };
  };
}
