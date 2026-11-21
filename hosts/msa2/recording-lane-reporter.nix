# hosts/msa2/recording-lane-reporter.nix — push "is a recorded session stuck for good?" to Gatus on
# the Pi (ADR-0027's 2026-10-07 amendment; the ADR-0033 host-push pattern, the tts-lane-reporter mold).
#
# A recorded session whose transcription fails after its retries, whose transcript lands with no
# notes asked for, or whose notes obsidianai gave up on, gets nothing more until a person acts. The
# wall says so for three minutes and only while it is watched ([[recording-finished-work]]); this
# unit is the state that stays. Every ~5 min it runs ./recording-lane-check against the campaigns
# GitLab and POSTs success|false to Gatus's `services_recording-lane` external endpoint, one token
# per stuck session — a campaign and a session id, never a channel or a note, because the string
# travels on to ntfy and mail. What each token means and what clears it:
# docs/dnd-pipeline/README.md, "When the recording lane is red".
#
# ⭐ THREE ANSWERS, AND THE THIRD IS SILENCE. The checker exits 0 with nothing (clear), 0 with
# tokens (stuck), or 3: UNREAD — GitLab could not be read, so nothing is known. On 3 this unit
# pushes NOTHING. A red push would page at every press, which takes GitLab away for a quarter of
# an hour; a green one would say fine without having looked. The row's heartbeat
# (control/watchpi/gatus/config.yaml) is therefore the bound on "could not look", and it is longer
# than the other lanes' for that reason. Any other exit is a broken checker and pushes
# `checker-crashed`: the status is read, not just the output (the gpu-hold-reporter rule), so a
# crash can never push green.
#
# NOT recording-stats, though it reads the same GitLab with the same token: that collector runs
# only while the wall is watched (hub-demand), and a failure at midnight has no viewer. This unit
# runs on its own timer whether or not anyone is looking.
#
# CRAIG'S EXPORTER IS THE LANE'S FIRST STAGE ([[craig-exporter-give-up-red]]; Daniel, 2026-11-21:
# "D2 a)"). A recording that never reaches the share never reaches GitLab either, so the checker
# also reads the list the exporter writes of the recordings it owes (app/craig/exporter/
# export-recordings.sh, write_owed): `craig:<session>:<why>`, and `craig:exporter-stalled` for a
# list two hours old. Read from the exporter's state folder on this disk, as root; the path is
# compose's bind for it, held to compose.yaml at eval below.
#
# FIRING THE CRAIG RED ON PURPOSE (Daniel, 2026-11-21: "D4 ok"). A recording cannot be made to
# go undelivered cheaply, so the drill plants the list instead, through the seam CRAIG_OWED: one
# hand run of this unit's own script, the health-publisher drill's form, with CRAIG_OWED naming a
# list on /run (memory) in the exporter's shape. It pushes a real red and pages — this row's alerts
# fire on the first red — and the next timer run, within five minutes, turns it green from the real
# list; remove the planted one after. The unit's PATH lives in its environment, not its script:
#   s=$(systemctl show recording-lane-reporter -p ExecStart --value | grep -o 'path=[^ ;]*' | cut -d= -f2)
#   env $(systemctl show recording-lane-reporter -p Environment --value) CRAIG_OWED=/run/<list> "$s"
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2 — NOT redeclared
# here; sopsFile is single-value).
{ config, lib, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).

  # The campaigns GitLab's address, the repos to walk and the read-only group token are
  # recording-stats' own rendered env — each declared once, in ./recording-stats.nix. This unit
  # adds no secret and no second list of repos.
  envFile = config.sops.templates."recording-stats.env".path;

  # A queue no recordings repo names: avernus' analysis jobs are dropped into the DM vault
  # (ADR-0038; app/dnd-worker/app/config.py DM_VAULT_PROJECT), and a job obsidianai gives up on
  # there is moved to THAT repo's recording-jobs/failed/. PROJECT=LABEL, the label being what the
  # alert says.
  extraQueues = [ "campaigns/avernus-dm-vault=avernus-dm" ];

  # Craig's exporter's state folder, as compose binds it (/state in the container); its list is
  # read only where the craig pod is declared. CRAIG_OWED is the drill's seam (the header).
  craigState = "/var/lib/craig/exporter";
  hasCraig = config.manamesh.pods ? craig;
  craigArg = lib.optionalString hasCraig "--craig-owed \"\${CRAIG_OWED:-${craigState}/owed.txt}\"";

  recording-lane-check = pkgs.runCommand "recording-lane-check"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
    install -Dm755 ${./recording-lane-check}/recording_lane_check.py $out/bin/recording-lane-check
    wrapProgram $out/bin/recording-lane-check \
      --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
  '';
in
{
  assertions = [
    {
      assertion = config.manamesh.recordingStats.enable;
      message = "recording-lane-reporter reads recording-stats' rendered env (its GitLab address, repos and token): enable manamesh.recordingStats on this host, or give the reporter an env of its own.";
    }
    {
      # the folder the reporter reads is the one the exporter writes: a path that drifted from the
      # bind would leave the list absent, which is unread, and the row silent until its heartbeat
      assertion = !hasCraig || lib.hasInfix "- ${craigState}:/state" (builtins.readFile ../../app/craig/compose.yaml);
      message = "recording-lane-reporter reads Craig's owed list from ${craigState}, which app/craig/compose.yaml no longer binds to the exporter's /state: move the two together.";
    }
  ];

  systemd.services.recording-lane-reporter = {
    description = "Push whether a recorded session is stuck for good to Gatus on the Pi (ADR-0027)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig = {
      Type = "oneshot";
      # Far above the checker's own budget (60 s of reads) and the `timeout` below: this is the
      # backstop for a hang, and it must never be what ends an ordinary slow run — a unit that
      # times out is a FAILED unit, and hosts_msa2 would red for GitLab's slowness.
      TimeoutStartSec = "5min";
    };
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      why="$(mktemp)"
      # The status is kept beside the assignment: under the unit's errexit a bare `err="$(…)"` ended
      # the run at a checker that said 3 or crashed, before the case below could say which
      # (estate-lib's errexit-lint.py; unit-script-set-e-lint).
      rc=0
      err="$(timeout 150 ${recording-lane-check}/bin/recording-lane-check \
        --env-file ${envFile} ${lib.concatMapStringsSep " " (q: "--queue ${lib.escapeShellArg q}") extraQueues} \
        ${craigArg} 2>"$why")" || rc=$?
      # Which of its exits the run took is said in the journal, with what the checker gave as
      # the reason — the row itself can only say up or down.
      case "$rc" in
        0)
          if [ -z "$err" ]; then ok=true; echo "clear — no session is stuck"; else ok=false; echo "stuck: $err"; fi
          ;;
        3)
          echo "unread — nothing pushed, the row's heartbeat bounds this: $(head -c 300 "$why")"
          rm -f "$why"
          exit 0
          ;;
        *)
          echo "the checker ended $rc — pushing checker-crashed: $(tail -c 300 "$why")"
          ok=false; err="checker-crashed"
          ;;
      esac
      rm -f "$why"
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat (the
      # dead-man's-switch), so swallow curl errors and NEVER fail this unit. The tokens are handed
      # over url-encoded: each carries colons.
      curl -fsS -m 10 -X POST -G -H "Authorization: Bearer $tok" \
        --data-urlencode "success=$ok" --data-urlencode "error=$err" \
        "http://${pi}:8080/api/v1/endpoints/services_recording-lane/external" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.recording-lane-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
