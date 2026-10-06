{ config, lib, pkgs, ... }:
# hosts/msa2/recording-stats.nix — the recording pipeline's story for the hub's
# in-flight zone ([[recording-story-wall]], Daniel 2026-08-11: one visual for the
# transcription pipeline, cook to published site).
#
# The ci-stats mold exactly: a 60 s demand-gated oneshot writes
# /var/lib/recording-stats/latest.json (schema recording-stats/v2) and hoststats
# RELAYS it into its own snapshot as `recordings` — the hub pod keeps its four-route
# allowlist and the zone keeps ONE source at ONE cadence.
#
# Since [[recording-finished-work]] it also says how a session ENDED: the row stays on
# the feed five minutes with `ended` and its verdict, read from GitLab's own record of
# the finished pipeline and obsidianai's of the closed job, so the wall holds every
# recording three minutes, green or red (app/hub/README.md, "A recording ends where
# its last part does").
#
# Sources: the share tree (/tank/recordings/craig — the exporter's output = the
# ingest queue), the campaigns GitLab group (ONE `hub-recstats` group token,
# read_api/Reporter, app/gitlab/README.md; push verified 403 at mint) — each repo's
# pipelines, and for a split campaign its CONTENT repo's too, where its notes are
# published (`queue` below) — the git-as-
# queue dirs (recording-jobs/{pending,failed} on main), obsidianai's queue db
# read host-side read-only (/var/lib/obsidianai — the tts-lane-reporter precedent)
# and whisper's running-job file (/var/lib/whisper/state — the same mold; it carries
# how far into the CURRENT track the decode is, [[whisper-progress-marker]]), and
# obsidianai's poke-subscription state (/var/lib/obsidianai/recording-scan/poke.json,
# [[recording-pipeline-pokes]]): this collector is the dead-man for the enqueue poke
# chain — a landed job-file nobody heard about or enqueued becomes a named note — and
# the same db's CLOSED jobs per pending job-file are the verdict the strip names when a
# job ran and failed or no-op'd ([[recording-stats-job-errors]], 2026-09-06).
#
# Read-only by construction: read_api cannot push, the db opens mode=ro, and the
# snapshot carries session/act metadata only — never a token (pinned by a unit test).
let
  cfg = config.manamesh.recordingStats;
  demand = config.manamesh.hubDemand;

  src = ./recording-stats;

  recording-stats = pkgs.runCommand "recording-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/recording_stats.py $out/bin/recording-stats
      wrapProgram $out/bin/recording-stats --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';

  reposJson = builtins.toJSON cfg.repos;
in
{
  options.manamesh.recordingStats = {
    enable = lib.mkEnableOption "recording-story export (hub in-flight zone)";

    gitlabUrl = lib.mkOption {
      type = lib.types.str;
      default = "https://gitlab.manamesh.org";
      description = "The in-house GitLab hosting the campaigns group (msa2 resolves mesh DNS natively).";
    };

    shareDir = lib.mkOption {
      type = lib.types.str;
      default = "/tank/recordings/craig";
      description = "The exporter's output tree = recording-ingest's queue (ADR-0027).";
    };

    obsidianaiDb = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/obsidianai/assistant.db";
      description = "obsidianai's job queue, read host-side read-only (ADR-0038 notes leg).";
    };

    whisperState = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/whisper/state/job.json";
      description = ''
        whisper's running-job file (schema whisper-job/v1, written by the pod over its
        bind mount — app/whisper/compose.yaml). Seconds of audio reached against the
        track's duration; absent = the old track-grained fill.
      '';
    };

    scanPokeState = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/obsidianai/recording-scan/poke.json";
      description = ''
        obsidianai's poke-subscription state (schema scan-poke/v1, written by the
        scanner thread over the pod's /data bind mount — app/obsidianai
        recording_scan.py). Absent = subscriber not deployed, silent; stale/down =
        a degraded note; connected = the dead-man over pending job-files is armed.
      '';
    };

    repos = lib.mkOption {
      type = lib.types.listOf (lib.types.attrsOf lib.types.anything);
      default = [
        # `match` mirrors recording-ingest.nix's channel-substring routing, so a
        # session still on the share already knows which repo it will land in;
        # `default = true` is the anything-else row (meetings). Keep the two in step.
        # `queue` = the CONTENT repo whose main carries recording-jobs/ (ADR-0038
        # split): the -recordings twins have no queue at all (measured 2026-08-27),
        # so without it the notes act was blind for both D&D campaigns. It is also
        # where the campaign's notes are PUBLISHED, so its `main` pipelines are read
        # for the publish act and the session's end (measured 2026-10-06: the twins'
        # own `main` only ever gets skipped rows). Unset = same repo (meetings is
        # content == recordings == itself).
        { id = "campaigns/descent-into-avernus-recordings"; label = "avernus"; match = [ "avernus" ]; queue = "campaigns/descent-into-avernus"; }
        { id = "campaigns/pirate-campaign-recordings"; label = "pirates"; match = [ "pirate" ]; queue = "campaigns/pirate-campaign"; }
        { id = "campaigns/meeting-minutes"; label = "meetings"; default = true; }
      ];
      description = ''
        Campaign repos to walk. All three ride ONE group access token
        (`hub-recstats` on `campaigns` — the per-project-token rule bends here
        because the group IS the trust boundary: three same-shaped content repos,
        one read-only consumer).
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    sops.secrets."recstats_campaigns_token".sopsFile = ../../secrets/hosts/msa2-recstats.yaml;

    sops.templates."recording-stats.env".content = ''
      GITLAB_URL=${cfg.gitlabUrl}
      RECORDING_REPOS=${reposJson}
      SHARE_DIR=${cfg.shareDir}
      OBSIDIANAI_DB=${cfg.obsidianaiDb}
      WHISPER_STATE=${cfg.whisperState}
      SCAN_POKE_STATE=${cfg.scanPokeState}
      GL_TOKEN_CAMPAIGNS=${config.sops.placeholder."recstats_campaigns_token"}
    '';

    environment.systemPackages = [ recording-stats ];

    systemd.services.recording-stats = {
      description = "Refresh the recording-story snapshot (hub in-flight zone)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "recording-stats";
        TimeoutStartSec = "90s";
        # Relayed into /api/host, so `host` is its demand — wanted exactly when the
        # zone is being looked at, never otherwise (app/hub/README.md §demand).
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due host --demand-ttl ${toString demand.ttl.host}";
        ExecStart = "${recording-stats}/bin/recording-stats --env-file ${config.sops.templates."recording-stats.env".path} --output /var/lib/recording-stats/latest.json --state-dir /var/lib/recording-stats";
      };
    };

    systemd.timers.recording-stats = {
      description = "Periodic recording-story snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # OnUnitInactiveSec, not OnUnitActiveSec: a condition-skipped run never
        # enters `active` (see hoststats.nix / hub README §demand).
        OnUnitInactiveSec = "55s";
        AccuracySec = "10s";
      };
    };
  };
}
