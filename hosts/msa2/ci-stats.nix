{ config, lib, pkgs, ... }:
# hosts/msa2/ci-stats.nix — GitHub Actions + in-house GitLab pipelines for the hub's
# workload/delivery cards (Daniel 2026-08-02: "include github and gitlab ci runs in the
# jobs category… the next gitops deploy timers as well as the merge trains tasks").
#
# The kestra-stats mold: a 1-min timer refreshes /var/lib/ci-stats/latest.json (schema
# ci-stats/v1) and hoststats RELAYS it into its own snapshot as `ci` — the hub pod keeps
# its four-route allowlist and the jobs card keeps ONE source at ONE cadence.
#
# Three credentials:
#   * GitHub — REUSES the update train's PAT (kestra_train_github_token; its scope set
#     already includes Actions RO, which is exactly this read). Minting a second PAT for
#     the same repo would have doubled the rotation surface for nothing. ⭐ Shared with
#     Kestra ⇒ the sops value is BASE64; the collector decodes it and the env var says so.
#   * GitLab — a NEW `hub-cistats` project access token on manamesh/manamesh (read_api,
#     Reporter, expires 2027-08-01; a DB-side object, so it is recorded in
#     app/gitlab/README.md alongside the mirror token). Not shared with Kestra ⇒ raw.
#     edgewalk keeps its own existing read_api token, which IS Kestra's ⇒ b64 = true.
#   * The FORGE (ADR-0070, forge-manamesh-gate pre-staging) — the `hub-cistats` twin on
#     architecture/manamesh (read_api, Reporter, expires 2027-08-01; forge DB object),
#     key `cistats_forge_token` in the same sops file. The project row carries its own
#     `url`: the forge is a second instance, reached over msa2's native mesh DNS on the
#     same srv_acc_forge grant the soak mirror already uses. Soak = gate-verdict wall
#     view; post-cutover = the half that replaces the GitHub Actions rows.
#
# Read-only by construction: read_api cannot push, Actions RO cannot dispatch, and the
# snapshot carries run/pipeline metadata only — never a token (pinned by a unit test).
let
  cfg = config.manamesh.ciStats;
  demand = config.manamesh.hubDemand;

  src = ./ci-stats;

  ci-stats = pkgs.runCommand "ci-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/ci_stats.py $out/bin/ci-stats
      wrapProgram $out/bin/ci-stats --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';

  projectsJson = builtins.toJSON cfg.gitlabProjects;
in
{
  options.manamesh.ciStats = {
    enable = lib.mkEnableOption "GitHub Actions + GitLab CI export (hub workload/delivery cards)";

    githubRepo = lib.mkOption {
      type = lib.types.str;
      default = "TraceKotae/manamesh";
      description = "owner/repo whose workflow runs, refs and open PRs the card shows.";
    };

    gitlabUrl = lib.mkOption {
      type = lib.types.str;
      default = "https://gitlab.manamesh.org";
      description = ''
        Base URL of the in-house GitLab. msa2 is the ONE estate host with working mesh
        DNS (services.resolved + an unhardened netbird agent, see configuration.nix), so
        this resolves here without the --resolve pin kestra-stats needs.
      '';
    };

    gitlabProjects = lib.mkOption {
      type = lib.types.listOf (lib.types.attrsOf lib.types.anything);
      default = [
        # The monorepo mirror — the custom-image pipelines (ADR-0017). This is the half
        # of every two-phase update that was invisible: a silently failed rebuild only
        # surfaced 30 min later when the train's pin watchdog paged.
        { id = "manamesh/manamesh"; label = "manamesh"; token_env = "GL_TOKEN_MONOREPO"; }
        # Daniel's own project, on the same instance and the same wall.
        { id = "edgewalk/edgewalk"; label = "edgewalk"; token_env = "GL_TOKEN_EDGEWALK"; b64 = true; }
        # The architecture forge (ADR-0070) — a SECOND instance, hence the per-project
        # `url`. The manamesh gate pipelines: soak verdicts now, the deploy gate after
        # the cutover.
        { id = "architecture/manamesh"; label = "forge"; token_env = "GL_TOKEN_FORGE"; url = "https://forge.manamesh.org"; }
      ];
      description = ''
        Projects to report, each naming the env var holding ITS OWN token — a
        project-scoped token is what keeps a dashboard read from being an
        instance-wide credential. `b64 = true` marks a token shared with Kestra
        (stored base64). `url` points a project at a different GitLab instance
        than gitlabUrl (the forge, ADR-0070). A project whose token env is empty
        ships an explicit "no token" row rather than disappearing.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    # The train's PAT (base64, shared with Kestra) and the hub's own read_api GitLab
    # token. msa2 already decrypts both files; no new recipient, no re-key.
    sops.secrets."kestra_train_github_token".sopsFile = ../../app/kestra/secrets.yaml;
    sops.secrets."cistats_gitlab_token".sopsFile = ../../secrets/hosts/msa2-cistats.yaml;
    sops.secrets."cistats_forge_token".sopsFile = ../../secrets/hosts/msa2-cistats.yaml;
    sops.secrets."edgewalk_gitlab_token".sopsFile = ../../app/edgewalk-ci/secrets.yaml;

    sops.templates."ci-stats.env".content = ''
      GITHUB_REPO=${cfg.githubRepo}
      GITHUB_TOKEN_B64=${config.sops.placeholder."kestra_train_github_token"}
      GITLAB_URL=${cfg.gitlabUrl}
      GITLAB_PROJECTS=${projectsJson}
      GL_TOKEN_MONOREPO=${config.sops.placeholder."cistats_gitlab_token"}
      GL_TOKEN_EDGEWALK=${config.sops.placeholder."edgewalk_gitlab_token"}
      GL_TOKEN_FORGE=${config.sops.placeholder."cistats_forge_token"}
    '';

    environment.systemPackages = [ ci-stats ];

    systemd.services.ci-stats = {
      description = "Refresh the CI snapshot (hub workload/delivery cards)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "ci-stats";
        TimeoutStartSec = "90s";
        # This feed is RELAYED into /api/host, so `host` is its demand — it is wanted
        # exactly when the workload card is being looked at, and never otherwise.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due host --demand-ttl ${toString demand.ttl.host}";
        # --state-dir holds the ETag memory (so a poll that finds nothing new costs no
        # rate limit) and the job-duration norms behind the wall's "of ~11m". Neither
        # is a secret: this StateDirectory is NOT bind-mounted anywhere — ci-stats
        # reaches the pod by way of the hoststats relay, never as a mount.
        ExecStart = "${ci-stats}/bin/ci-stats --env-file ${config.sops.templates."ci-stats.env".path} --output /var/lib/ci-stats/latest.json --state-dir /var/lib/ci-stats";
      };
    };

    systemd.timers.ci-stats = {
      description = "Periodic CI snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # 60 s, and it stays 60 s: "is something in flight" is the question this card
        # exists to answer. What changed (2026-08-02) is the price. Every read is now
        # CONDITIONAL, and a 304 does not decrement `x-ratelimit-remaining` — measured
        # against the live API, 4754 -> 4754 across three endpoints. So the four GitHub
        # reads a tick cost the update train's shared 5000/h budget nothing at all
        # while the repo is quiet, and go back to full 200s the moment a run moves.
        # (The old note here said ~3 calls a tick; it was four, or five when main and
        # deploy differ.)
        # OnUnitInactiveSec: a skipped run never enters `active` (see hoststats.nix).
        OnUnitInactiveSec = "55s";
        AccuracySec = "10s";
      };
    };
  };
}
