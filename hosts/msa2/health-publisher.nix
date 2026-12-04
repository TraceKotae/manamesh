# hosts/msa2/health-publisher.nix — push msa2 host health to Gatus (ADR-0033, Increment 3).
#
# The host computes what only IT can see (root-NVMe usage and the NVMe's own health record, failed
# systemd units and units systemd keeps restarting, the /tank NFS automount the pods depend on,
# docker's verdict on each container) and POSTs success|failure to Gatus's external endpoint
# `hosts_msa2`.
# The Pi only receives — it has no hosts:22 and can't run these checks itself (the role split).
# A success=false push (a real problem) OR a missed heartbeat (host down / publisher wedged) alerts.
#
# ⭐⭐ BEFORE YOU COPY THIS FILE — the rule every publisher obeys:
# **A HEALTH PUBLISHER MUST NOT BE ABLE TO EXIT BEFORE IT PUSHES.** NixOS wraps
# `systemd.services.*.script` in `set -e`, and this script adds `pipefail`. Any command
# substitution that fails — `grep` with no match exits 1, a `systemctl` that cannot reach
# systemd — therefore KILLS the script before the push, and a monitor that dies silently is
# worse than no monitor, because its last green is load-bearing. The nixci port asked GitHub
# whether any runner was online and exited 1 on "none" (caught live 2026-08-04 by the "stop it,
# watch red" test); here the `df` and `systemctl list-units` reads did the same on the day they
# could not answer, until 2026-10-27. Every read carries `|| var=<a value the check after it
# reds on>` — `unread`, never a number that reads as fine, or a count it could not take is
# pushed as none. The gate holds the shape (estate-lib's errexit-lint.py), and ci/errexit-branches.sh fires
# this script and its nas and kopia twins into those failures at build.
#
# READING THE VERDICT BACK (2026-08-09, learned while drilling gitlab-mirror-watch's failure
# path — the same "stop it, watch red" test as above). You do not have to wait for an alert to
# find out whether a push landed red: msa2 can GET Gatus's own status API,
#   ssh root@msa2 'curl -s http://100.94.182.150:8080/api/v1/endpoints/statuses' > /tmp/g.json
# and the `hosts_msa2` entry's last `results[]` element carries `success` and `errors` (e.g.
# `['1-failed-units,']`) with a timestamp. Two things that will otherwise cost time: **msa2 has
# no `python3`**, so parse that JSON on the workstation and not over ssh — and from a
# workstation read it at `https://status.manamesh.org/api/v1/endpoints/statuses`, because the
# Pi's mesh `IP:8080` above (what msa2 pushes to) is policy-blocked from workstations and just
# times out.
#
# ⚠ **THERE IS NO SLACK — `hosts_msa2` PAGES ON THE FIRST RED.** This paragraph used to end
# "Gatus pages ntfy at 2 consecutive misses and email at 4, so a deliberate failure test has
# roughly one push of slack to be observed and undone without paging anyone." That was true
# when it was written (2026-08-09) and was silently falsified four days later by
# `heartbeat-threshold-audit` (6a267ef, 2026-08-13), which set this row's email AND ntfy
# `failure-threshold: 1` (`control/watchpi/gatus/config.yaml`, the `hosts`/`msa2` block).
# Measured 2026-08-28 while drilling the lane-1 sweep: planted failure 19:29:48Z → red push
# 19:34:51Z → **email and ntfy both TRIGGERED at 19:34:52Z**, one second later, read from
# watchpi's own gatus journal → `reset-failed` 19:36:16Z → RESOLVED 19:36:17Z. A drill on this
# endpoint costs Daniel a page and a resolve, every time. Tell him before you run one, keep the
# red as short as this, and read the ALERT DISPATCH from Gatus's log on wallbee rather than inferring
# it from the tile — a threshold that changes elsewhere is invisible from here. Since 2026-11-30
# Gatus logs warnings and errors only, yet still writes `Sending initial <type> alert … endpoint=msa2`
# for each page it sends, the row's name and not its key; the resolve leaves no line there, and
# ntfy's history shows it ([[gatus-log-noise]]).
#
# FIRING THE JOURNAL CHECKS WITHOUT A PAGE ([[force-kill-check-reads-quotes]]). A line that only
# quotes their words is safe while the filters hold, and the row staying green is the proof:
#   printf '%s\n' 'a line quoting the words' | docker exec -i gitlab sh -c 'cat > /proc/1/fd/1'
# It stays in scope at least until the next switch, so the next run must read it. A commit message
# cannot test this: a switch moves the generation about 3 minutes after every merge, and a run may not
# fall in that gap. Docker's own line pages on the first run that reads it and holds the row red until
# the first switch more than 5 minutes after it, or for 25 hours (the force read, below), so read a
# retained one of this boot instead: the deployed check by hand, as root, the window's start handed in,
# prints what the row would say and pushes nothing. It reads this boot alone, as the tick does:
#   env $(systemctl show health-publisher -p Environment --value) force-kill-check @<epoch>
#
# FIRING THE DISK CHECK'S RED ON PURPOSE ([[disk-health]]). A healthy disk cannot be made to report a
# fault, so the drill plants one through the check's seam: one hand run of this unit's own script with
# SMARTCTL naming a stub on /run (memory) that prints the disk's real readout with one field changed
# and exits as smartctl would. It pushes a real red and pages — no slack, above — and the next timer
# run, or `systemctl start health-publisher`, turns the row green; remove the stub after.
# The unit's PATH lives in its environment, not in the script, so the hand run takes both:
#   s=$(systemctl show health-publisher -p ExecStart --value | grep -o 'path=[^ ;]*' | cut -d= -f2)
#   env $(systemctl show health-publisher -p Environment --value) SMARTCTL=/run/<stub> "$s"
{ config, lib, pkgs, estate-lib, ... }:
let
  # The watch-tower's stable mesh IP — it has no DNS record (control node), so target the IP
  # directly (the whisper-IP precedent). Gatus listens here on :8080 (--network=host).
  pi = "100.94.182.150";

  # The lane-1 containers to look inside, BAKED AT EVAL from `config.containers` —
  # ADR-0073 rule 4 as ADR-0080 revives it ("everything that enumerates services speaks
  # both `manamesh-pod-*` and `container@*`"), and the press's stop list is the mold:
  # baked at eval "never a runtime glob" (modules/stop-pods.nix). NixOS names the
  # unit `container@<name>.service` and the machine `<name>`, both from this attr name.
  containers = lib.attrNames config.containers;

  # The one disk, by model and serial: a replaced disk reads `disk-root-unread` until this line
  # names the new one, never another disk's health under the old name ([[disk-health]]). Its limits
  # are estate-lib's defaults, 0 media errors and 80 % worn: raise one here to answer a page that
  # stays, after the disk has been looked at.
  diskCheck = import "${estate-lib}/disk-health-check.nix" {
    inherit pkgs;
    disks.root.path = "/dev/disk/by-id/nvme-CT2000P310SSD8_253151E42F38";
  };
in
{
  sops.secrets."GATUS_PUSH_TOKEN".sopsFile = ../../secrets/gatus-push.yaml;

  systemd.services.health-publisher = {
    description = "Push msa2 host health to Gatus (ADR-0033, Increment 3)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils pkgs.util-linux pkgs.systemd
             (import ./ytqueue-pair-check.nix { inherit pkgs; })
             (import ./container-health-check.nix { inherit pkgs; })
             (import "${estate-lib}/restart-loop-check.nix" { inherit pkgs; })
             (import "${estate-lib}/force-kill-check.nix" { inherit pkgs; })
             diskCheck ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      err=""
      # Every read keeps its status out of errexit's reach and leaves a value the check after it
      # reds on — a read that fails is said on the row, never pushed as "none" and never the end
      # of the run before the push (estate-lib's errexit-lint.py; unit-script-set-e-lint, 2026-10-08).
      pct=$(df --output=pcent / | tail -1 | tr -dc '0-9') || pct=unread
      case "$pct" in
        "" | *[!0-9]*) err="''${err}root-disk-unread," ;;
        *) if [ "$pct" -ge 90 ]; then err="''${err}root-disk-''${pct}pct,"; fi ;;
      esac
      # The disk's own health record (estate-lib's disk-health-check, [[disk-health]]): its critical
      # warning, media errors past the declared count and wear past the limit, each by name, and a
      # disk it could not read; its numbers, data written among them, go to this unit's journal.
      dk=$(disk-health-check) || dk="disks-unread,"
      err="''${err}''${dk}"
      nf=$(systemctl list-units --state=failed --no-legend --plain --no-pager | wc -l) || nf=unread
      case "$nf" in
        0) ;;
        "" | *[!0-9]*) err="''${err}failed-units-unread," ;;
        *) err="''${err}''${nf}-failed-units," ;;
      esac
      # A unit systemd keeps restarting is never failed, so the count above cannot see a crash
      # loop — dhcpcd's 295 dumps in two days went by green. estate-lib's restart-loop-check.nix
      # reads systemd's own record of each automatic restart and names every unit at 3 in 30
      # minutes (ADR-0033 amendment 2026-10-27); the same question goes into each container below.
      rl=$(restart-loop-check) || rl="restarts-unread,"
      err="''${err}''${rl}"
      # Lane-1 containers (ADR-0080): a container@ unit stays ACTIVE while units INSIDE
      # it fail — the host's failed-count above cannot see them, so ask each machine.
      #
      # ⭐⭐ THE MACHINE LIST IS BAKED AT EVAL (see `containers` above), NOT read at
      # runtime. Two shipped versions parsed `machinectl list` and BOTH silently swept
      # ZERO containers for the whole life of the check (2026-08-22 → 2026-08-28): the
      # first passed `--plain`, which is systemctl's flag and not machinectl's, so the
      # usage error went into `2>/dev/null`; the second replaced it with awk — never
      # added to `path` above — so every 5-minute run logged `awk: command not found`.
      # Both times the guarded assignment turned "the tool failed" into "there are no
      # containers", which reads exactly like "nothing is wrong". A declared list cannot
      # fail to parse, needs no tool on `path`, and is the same truth the forge gate
      # builds. Do not replace it with a listing to "see" undeclared machines: on this
      # estate an undeclared container is not a thing to report, it is a thing to remove.
      #
      # Only ACTIVE containers are looked into. A stopped or failed `container@` unit is
      # already inside the host failed-count above, and the press deliberately stops
      # every container for its backup window (update-press 5.2, ~13 min) — calling that
      # a fault would red hosts_msa2 on every press, the false-page class the board
      # already carries twice ([[forgepi-self-update-round-retry]],
      # [[pibuilder-fetch-buildpi-reboot]]).
      #
      # `unreadable` is its own verdict, not a zero: an ACTIVE container systemd cannot
      # answer for is a state we learned nothing about, and the rollup rule says what a
      # probe could not look at must stay visible rather than silently pass. No
      # `2>/dev/null` here on purpose — that stderr is the diagnostic the last two
      # versions of this block threw away.
      for m in ${lib.concatStringsSep " " containers}; do
        systemctl is-active --quiet "container@$m.service" || continue
        cf=$(systemctl -M "$m" list-units --state=failed --no-legend --plain --no-pager | wc -l) \
          || cf="unreadable"
        case "''${cf}" in
          0)           ;;
          ""|*[!0-9]*) err="''${err}''${m}-inner-unreadable," ;;
          *)           err="''${err}''${m}-inner-''${cf}-failed," ;;
        esac
        rl=$(restart-loop-check "$m") || rl="''${m}-inner-restarts-unread,"
        err="''${err}''${rl}"
      done
      # Lane-2 containers (ADR-0080's docker lane) — the sweep above's twin: docker's own
      # verdict, a container it calls `unhealthy` or one stuck `restarting` in a crash loop
      # (never `unhealthy`: every start resets the mark), through ./container-health-check.nix,
      # which proves each of its verdicts in its own build ([[container-unhealthy-red]]).
      # Nothing else acts on the mark: a restart policy fires on EXIT, so a process hung
      # inside a running container stays up, unhealthy, until someone looks.
      #
      # Asked only while docker.service is ACTIVE — the rule the lane-1 sweep keeps, for the
      # same reason: a failed docker is already in the host failed-count, a stopped one takes
      # every pod's own row red, and one mid-restart (a live switch that changes its unit) is
      # neither a fault nor readable. A check that crashes is `docker-unread`, never an empty
      # answer, and its stderr stays in the journal.
      if systemctl is-active --quiet docker.service; then
        dh=$(container-health-check) || dh="docker-unread,"
        err="''${err}''${dh}"
      fi
      mountpoint -q /tank || err="''${err}tank-not-mounted,"
      # The ytqueue pair's failure signal ([[press-recipe-versions]] part 2, 2026-09-03):
      # the press moves ytptube and bgutil to their newest tags and cannot read the plugin
      # bundled in the ytptube image, so the plugin's own "major versions are mismatched"
      # log line is the invariant's only witness — ./ytqueue-pair-check.nix reads it since
      # the container's start, prints the red token or nothing, and proves both in its own
      # build. Nothing else reds on a mismatch: downloads keep working token-free while the
      # PO-token backstop silently degrades.
      err="''${err}$(ytqueue-pair-check 2>/dev/null || true)"
      # ⭐ systemd breaks a boot ordering cycle by DELETING an arbitrary start job —
      # silently: the victim's unit ends inactive, never failed, so the failed-units
      # sweep above cannot see it (measured 2026-09-01: netbird-mesh's start deleted,
      # tank.mount dropped with it, container@jellyfin + recording-ingest.path down
      # with nothing red but jellyfin's own Gatus row). Scoped to lines NEWER than the
      # running generation, so a cycle logged by an OLDER config stops alarming once a
      # fix has switched in; the price is that a still-broken config reds only from
      # boot until its first converge (~<=30 min) — a bounded, repeating red each
      # boot, where a whole-boot scan would be an unclearable one. `-t systemd`, PID 1's own
      # lines: every container's log reaches this journal too, so a line that only quotes the
      # words would count ([[force-kill-check-reads-quotes]], and the check below). This filter
      # has no failure signal: if PID 1 ever logged under another name, nothing would say so.
      # `-n 1` because one line answers the question, and the answer is the substitution, never a
      # pipe into `grep -q`: that leaves at the first match, journalctl dies writing the rest, and
      # pipefail reads that 141 as no match ([[grep-q-under-pipefail]]; estate-lib's errexit lint
      # refuses the pipe).
      # Past about 4 KB of matches the red never fired, so the worst day read as none (measured
      # 2026-11-01: 3980 bytes answered 0, 4424 bytes 141).
      gen=$(stat -c %Y /run/current-system 2>/dev/null) || gen=0
      [ -n "$(journalctl -q -b -t systemd -n 1 --grep "ordering cycle" --since "@''${gen}" 2>/dev/null)" ] \
        && err="''${err}boot-ordering-cycle,"
      # ⭐ A container docker had to FORCE — the failure signal for the stop leash
      # (2026-09-05, [[msa2-shutdown-no-dataloss]]). Before the leash, 4–7 containers were
      # SIGKILLed on every stop pass and on three nightly backups, for eight consecutive
      # boots, and NOTHING reddened: the pod unit still exits 0, the backup still stamps
      # success, and the only witness is one dockerd line. This is the read-side that makes
      # a regression loud — a new service whose PID 1 ignores signals, or a vendor image
      # that changes its shutdown path under us, now reds instead of quietly burning the
      # leash.
      # The read is estate-lib's force-kill-check, the boxes' own (ADR-0033's amendments of
      # 2026-12-04): docker's line under `-t dockerd` — a container's log reaches this journal
      # too, and on 2026-11-01 a commit message quoted in GitLab's paged this row with nothing
      # killed ([[force-kill-check-reads-quotes]]) — over the later of 25 hours ago and 5 minutes
      # before the running system was switched in. Not from the switch itself, as this read was
      # until 2026-12-04: NixOS stops a changed pod by its old unit before it moves
      # /run/current-system, so a kill in a landing's own stop is logged just before the link
      # moves, and went unseen ([[msa2-force-kill-read-misses-landing-stop]]). msa2 moves that
      # link at every landing, a docs-only one too, so a kill holds the row until the first
      # landing more than 5 minutes after it, or for 25 hours when none comes, and the daily
      # backup window fires a stop that is still broken again. A landing that fixes a slow stop
      # reds once, for its own stop by the old unit. It prints `container-force-killed,`, nothing,
      # or `force-kills-unread,` when it could not look, and a check that could not run says so too.
      # ⚠ WHAT IT DOES NOT SEE: a force-kill during the box's OWN shutdown is the last thing
      # before this boot ends, so it lands in the previous boot's journal and no tick reads
      # it. The backup windows (03:05/03:20/03:50) and the press's 5.2 are inside a boot and
      # are the paths that actually recur — which is why this scope is the useful one.
      fk=$(force-kill-check) || fk="force-kills-unread,"
      err="''${err}''${fk}"
      # That check calls its read blind only when this boot holds no line of docker's, because on
      # the boxes dockerd is quiet for a day at a time. Here it never is: the longest silence in a
      # day was 312 s (measured 2026-11-01). So an hour of nothing while it runs — a tag renamed by
      # a docker restarted mid-boot, or a journal that cannot answer — means the read is blind, and
      # is said.
      if systemctl is-active --quiet docker.service; then
        [ -n "$(journalctl -q -t dockerd -n 1 --since "-1h" 2>/dev/null)" ] \
          || err="''${err}docker-journal-unread,"
      fi
      # The edgewalk lane's cache collector (./edgewalk-nix-cache.nix): a failed run is in the count
      # above; its module says what nothing else would catch, a timer that stopped firing and a
      # receipt too old, absent or unread.
      ${config.manamesh.nixCacheVolume.publisherCheck}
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
