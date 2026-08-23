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
#
# READING THE VERDICT BACK (2026-08-09, learned while drilling gitlab-mirror-watch's failure
# path — the same "stop it, watch red" test as above). You do not have to wait for an alert to
# find out whether a push landed red: msa2 can GET Gatus's own status API,
#   ssh root@msa2 'curl -s http://100.94.182.150:8080/api/v1/endpoints/statuses' > /tmp/g.json
# and the `hosts_msa2` entry's last `results[]` element carries `success` and `errors` (e.g.
# `['1-failed-units,']`) with a timestamp. Two things that will otherwise cost time: **msa2 has
# no `python3`**, so parse that JSON on the workstation and not over ssh; and pushes are ~5 min
# apart while Gatus pages ntfy at 2 consecutive misses and email at 4 — so a deliberate
# failure test has roughly one push of slack to be observed and undone without paging anyone.
{ config, pkgs, ... }:
let
  # The rpi5 control node's stable mesh IP — it has no DNS record (control node), so target the IP
  # directly (the whisper-IP precedent). Gatus listens here on :8080 (--network=host).
  pi = "100.94.182.150";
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
      # Lane-1 containers (ADR-0080): a container@ unit stays ACTIVE while units INSIDE
      # it fail — the host's failed-count above cannot see them, so ask each running
      # machine. Best-effort per the ⭐⭐ rule: an empty machine list, a mid-restart
      # container, or a machinectl error must not kill the push (every substitution
      # guarded; machinectl's first column is the machine name). NB machinectl has NO
      # --plain — that flag is systemctl's. The first sweep shipped with it, the 2>
      # swallowed the usage error, and the push stayed GREEN past a genuinely failed
      # inner nginx (measured 2026-08-23, dndlog cutover) — the never-executed sad
      # path, again. awk, not cut: column alignment padding is not a stable delimiter.
      machines=$(machinectl list --no-legend 2>/dev/null | awk '{print $1}') || machines=""
      for m in $machines; do
        cf=$(systemctl -M "$m" list-units --state=failed --no-legend --plain --no-pager 2>/dev/null | wc -l) || cf=0
        [ "''${cf:-0}" -gt 0 ] && err="''${err}''${m}-inner-''${cf}-failed,"
      done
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
