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
# WHAT `power` ACTUALLY DOES — A/B'd on the live box, 2026-08-23, after the table above
# failed to reproduce. Read this before trusting the numbers higher up.
#
#   axis                    balance_performance      power            method
#   mean effective clock    3553 MHz                 ~1678 MHz        cpuinfo_avg_freq, 30 s samples
#   Tctl                    59.8 C mean, 63.9 max    58.3 C           k10temp, same cadence
#   package                 13.82 / 13.70 W          12.94 W          RAPL, integrated
#   WALL                    30.68 W                  30.68 W          plug energy counter, 12 min each
#
# The mechanism is real and it is large on the CLOCK axis: idle cores run about twice the
# effective frequency under the driver default, which is exactly the "5 GHz for a shell
# script" story. It is a BIAS, not a cap — a 1 Hz sample of `scaling_cur_freq` still caught
# 5.094 GHz under `power`, on the very shell loop doing the sampling.
#
# But the WALL claim does not survive. A 12-minute paired integration read 30.68 W both
# ways (0.005 W apart); four alternating 4-minute blocks put the package 0.76 W lower under
# `power` and the wall inside its own drift (one block read 33.67 W, three read ~30.6 W on
# both settings). The table above says -3.3 W wall mean and -6.7 W off the ceiling; nothing
# measured on 2026-08-23 reproduces that, and the likeliest reason is in the task's own
# record — the same evening disabled the unused X710 and WiFi in BIOS, which that record
# credits with the real power and thermal win, and the EPP before/after was 9 vs 15
# instantaneous samples at 1/min straddling it.
#
# Why a large clock delta buys so little energy: at idle the cores are mostly in C-states,
# so the awake fraction is tiny. The frequency they reach WHILE awake changes a lot; the
# energy that costs does not. Tctl responds to the spikes (hence the mean and the max), the
# wall meter integrates them away.
#
# What this module is therefore worth: cooler peaks and calmer clocks for no measured cost,
# NOT the 10% power saving it was sold on. It stays on that revised basis — the knob is
# free, persists across a reboot and moves the die a couple of degrees; the disposition
# and its evidence live in docs/tasks/done/msa2-idle-power.md.
#
# ⚠ WHICH TEMPERATURE MOVES, AND WHICH DOES NOT — this replaces a flat "not a thermal
# change" claim that the 2026-08-23 A/B contradicted. The DIE does move: Tctl runs 59.8 C
# mean / 63.9 C peak under `balance_performance` against 58.3 C under `power`, because Tctl
# tracks the boost spikes this setting suppresses. Daniel reads the difference on the hub
# (~60 C before, ~55 C after) and that observation is what forced the A/B. The CASE does
# NOT move: the DIMM proxy sat at 45.9 C before and after over 15 minutes on 2026-08-17 and
# 43.8 C throughout on 2026-08-23 — the same sensor that fell 4 C within minutes when the
# unused X710 and WiFi were disabled in BIOS. So: expect a couple of degrees off the die
# and its peaks, expect nothing for case air, and do not reach for this knob to fix a hot
# case. The thermal win that evening came from deleting watts distributed through the
# case, not from tuning the governor.
#
# FAILURE SIGNAL (the thing this deletes if written carelessly): a cpufreq write that
# silently no-ops leaves the box on the driver default with nothing to see. So the unit
# verifies by READBACK and exits non-zero on mismatch or on finding no EPP files at all —
# which lands as a failed unit, which `health-publisher.nix` already counts into Gatus
# `hosts_msa2`. There is no new signal to build; there is only the discipline of failing
# loudly enough to reach the one that exists.
#
# HOW TO RE-MEASURE THIS, because the method decides the number. The wall meter was a
# Shelly Plug M Gen3 on msa2's mains, answering Gen2+ RPC at
# `http://192.168.8.134/rpc/Switch.GetStatus?id=0` in 2026-08. That address is gone: since
# 2026-10-16 the estate's Shelly plugs sit on HouseWiFi behind a password, reachable from
# that network only, each feeding a whole side (`control/lan/README.md`, "The power plugs").
# Integrate the ENERGY COUNTER
# (`aenergy.total`, Wh) across the window — instantaneous `apower` means depend on how
# often you poll: measured 2026-08-23 over the same 5 idle minutes, integration said
# 29.2 W while 5 s samples of the same window averaged 32.0 W (median 29.8, max 58.7).
# That 32.0 W happens to equal the figure this header quotes for `balance_performance`,
# which is exactly the trap: the table above compares two 1/min instantaneous runs and is
# sound as a BEFORE/AFTER, but its absolute watts are not a band another method reproduces.
#
# Persistence is proven, not assumed: msa2 was rebooted 2026-08-23 07:01Z and the unit ran
# 10 s into the new boot with all 32 CPUs reading `power` (36 s dark, pods stopped first).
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
