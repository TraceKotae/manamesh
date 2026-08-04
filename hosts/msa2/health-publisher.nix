# hosts/msa2/health-publisher.nix — push msa2 host health to Gatus on the Pi (ADR-0033, Increment 3).
#
# The host computes what only IT can see (root-NVMe usage, failed systemd units, the /tank NFS
# automount the pods depend on) and POSTs success|failure to Gatus's external endpoint `hosts_msa2`.
# The Pi only receives — it has no hosts:22 and can't run these checks itself (the role split).
# A success=false push (a real problem) OR a missed heartbeat (host down / publisher wedged) alerts.
#
# ⭐⭐ BEFORE YOU COPY THIS FILE — the rule it obeys by luck, and the next one must obey on purpose:
# **A HEALTH PUBLISHER MUST NOT BE ABLE TO EXIT BEFORE IT PUSHES.** NixOS wraps
# `systemd.services.*.script` in `set -e`, and this script adds `pipefail`. Any command
# substitution whose pipeline can legitimately report "nothing found" — `grep` with no match
# exits 1 — therefore KILLS the script before the push, and a monitor that dies silently is
# worse than no monitor, because its last green is load-bearing.
# Nothing here trips it: `df`, `systemctl list-units` and `mountpoint -q` (in a conditional)
# all succeed when the answer is "fine". That is luck, not design. The nixci port
# (TraceKotae/nixci, modules/health-publisher.nix) asks GitHub whether any runner is online —
# a question whose answer is sometimes "none" — and it exited 1 instead of reporting
# `no-runner-online`, caught live 2026-08-04 by actually running the "stop it, watch red" test.
# It now guards every gathering step with `|| var=default`. Do the same in any new publisher:
# only the push is mandatory, everything it gathers is best-effort.
{ config, pkgs, ... }:
let
  # The rpi5 control node's stable mesh IP — it has no DNS record (control node), so target the IP
  # directly (the whisper-IP precedent). Gatus listens here on :8080 (--network=host).
  pi = "100.94.131.135";
in
{
  sops.secrets."GATUS_PUSH_TOKEN".sopsFile = ../../secrets/gatus-push.yaml;

  systemd.services.health-publisher = {
    description = "Push msa2 host health to Gatus on the Pi (ADR-0033, Increment 3)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils pkgs.util-linux pkgs.systemd ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      err=""
      pct=$(df --output=pcent / | tail -1 | tr -dc '0-9')
      [ "''${pct:-0}" -ge 90 ] && err="''${err}root-disk-''${pct}pct,"
      nf=$(systemctl list-units --state=failed --no-legend --plain --no-pager | wc -l)
      [ "''${nf:-0}" -gt 0 ] && err="''${err}''${nf}-failed-units,"
      mountpoint -q /tank || err="''${err}tank-not-mounted,"
      if [ -z "$err" ]; then ok=true; else ok=false; fi
      # Best-effort: a FAILED push (curl error / Pi unreachable) is itself caught by Gatus's
      # heartbeat (the dead-man's-switch), so swallow curl errors here.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/hosts_msa2/external?success=''${ok}&error=''${err}" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.health-publisher = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "3min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
