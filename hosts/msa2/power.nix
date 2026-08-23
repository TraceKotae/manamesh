{ config, lib, pkgs, ... }:
# hosts/msa2/power.nix — msa2's idle power posture: amd-pstate's energy/performance
# preference, pinned to `power` instead of the driver default `balance_performance`.
#
# WHY, measured 2026-08-17 with a Shelly Plug M Gen3 on msa2's mains and a 1/min sampler
# (wall watts + k10temp), 24 °C room, box otherwise idle (72 containers, no build):
#
#   |                | balance_performance | power  | delta          |
#   |----------------|---------------------|--------|----------------|
#   | wall mean      | 31.9 W              | 28.6 W | −3.3 W (−10 %) |
#   | wall CEILING   | 38.1 W              | 31.4 W | **−6.7 W**     |
#   | Tctl mean      | 59.1 °C             | 57.9 °C| −1.2 °C        |
#
# The ceiling is the point. msa2 never truly idles — `hoststats` alone beats every ~5 s,
# plus 22 container healthchecks and the reporter timers — and on `balance_performance`
# the SMU answered each of those millisecond wakeups by slamming a core to **5.09 GHz**
# at full voltage. Caught in the act at load 1.5: one core at 5.09 GHz, package 25.1 W,
# against 13.8 W when genuinely quiet. Nothing msa2 runs in the background wants 5 GHz,
# and its aarch64 builds are all-core power-limited at ~3.87 GHz — well under any ceiling
# this changes.
#
# WHAT `power` ACTUALLY DOES, measured on the live box after landing (2026-08-23): it is
# a BIAS, not a cap. Over 30 idle seconds the cores' average effective clock
# (`cpuinfo_avg_freq`) sat at the pinned 1.494 GHz floor — median 1494 MHz, mean 1678,
# busiest core 3058 — and the package averaged 12.9 W over a minute. But a 1 Hz sample of
# `scaling_cur_freq` still caught a core at 5.094 GHz, on the very shell loop doing the
# sampling. Boost is not abolished and this option cannot abolish it; what collapses is
# how much of the time it gets bought, which is exactly what the wall meter's mean and
# ceiling measured. Do not read this module as a frequency cap — there is none here.
#
# ⚠ THIS IS A POWER OPTIMISATION, NOT A THERMAL ONE — do not re-open it expecting cooler
# idle. The same run measured DIMM temps (the case-air proxy) as **unchanged, 45.9 °C
# before and after**, over 15 minutes; that sensor moved 4 °C within minutes when the
# unused X710 and WiFi were disabled the same evening, so it is neither slow nor blunt.
# 3.3 W is simply too small to shift this case's thermal state. Idle Tctl on this box is
# set by ~28 W of TOTAL system power in a compact case, of which the CPU package is about
# half; no governor setting reaches the rest. The measured thermal win that evening came
# from deleting watts distributed through the case, not from tuning.
#
# FAILURE SIGNAL (the thing this deletes if written carelessly): a cpufreq write that
# silently no-ops leaves the box on the driver default with nothing to see. So the unit
# verifies by READBACK and exits non-zero on mismatch or on finding no EPP files at all —
# which lands as a failed unit, which `health-publisher.nix` already counts into Gatus
# `hosts_msa2`. There is no new signal to build; there is only the discipline of failing
# loudly enough to reach the one that exists.
#
# Deliberately NOT included, because they were not measured: `scaling_min_freq` is pinned
# at 1.494 GHz against a 1.220 GHz hardware floor, and a `scaling_max_freq` cap is the
# obvious next lever. Both are testable the same way; neither ships on a hunch. The
# 2026-08-23 readings above sharpen which one to try first: idle cores now sit AT that
# 1.494 GHz floor essentially all the time, so the floor is where the remaining idle
# headroom is — a max cap would only touch peaks the wall meter says already collapsed.
let
  cfg = config.manamesh.cpuPower;
  coreutils = pkgs.coreutils;

  apply = pkgs.writeShellScript "msa2-cpu-power-apply" ''
    set -euo pipefail
    want="${cfg.epp}"
    n=0
    for f in /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference; do
      [ -w "$f" ] || continue
      echo "$want" > "$f"
      n=$((n + 1))
    done

    # No files at all means amd-pstate is not in active mode (or the driver changed) —
    # a silent success here would be a lie about the box's power posture.
    if [ "$n" -eq 0 ]; then
      echo "cpu-power: no energy_performance_preference files found — amd-pstate not active?" >&2
      exit 1
    fi

    # Verify the property we care about (what sysfs HOLDS), not that the write returned 0.
    # The `|| got=` fallback is load-bearing TWICE, and both were measured against a
    # fixture sysfs before shipping. Under `set -euo pipefail` a failing read aborts the
    # ASSIGNMENT one line before the guard written to report it (the unit dies with cat's
    # error, not this one's) — and a bare `|| true` is worse than that, because an
    # unreadable CPU is also an unwritten one: the surviving files all read `power`, the
    # comparison passes, and the unit exits 0 with that CPU still on the driver default.
    # The sentinel keeps the read failure INSIDE the mismatch guard, so it stays red.
    got=$(${coreutils}/bin/cat /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference \
          | ${coreutils}/bin/sort -u | ${coreutils}/bin/tr '\n' ' ') || got="<unreadable>"
    if [ "$got" != "$want " ]; then
      echo "cpu-power: readback mismatch — wanted '$want' on all CPUs, sysfs holds: $got" >&2
      exit 1
    fi

    echo "cpu-power: energy_performance_preference=$want on $n CPUs"
  '';
in
{
  options.manamesh.cpuPower = {
    enable = lib.mkEnableOption "amd-pstate energy/performance preference posture";

    epp = lib.mkOption {
      type = lib.types.enum [ "default" "performance" "balance_performance" "balance_power" "power" ];
      default = "power";
      description = ''
        Value written to every CPU's `energy_performance_preference`. `power` is msa2's
        measured setting (see the module header): it stops the SMU answering millisecond
        background wakeups with a full 5.09 GHz boost, for −10 % idle draw and no cost to
        anything this host actually runs.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.services.cpu-power-posture = {
      description = "Pin amd-pstate energy/performance preference to ${cfg.epp} (measured; see hosts/msa2/power.nix)";
      after = [ "sysinit.target" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = apply;
      };
    };
  };
}
