{ config, lib, pkgs, ... }:
# hosts/msa2/ci-stats.nix — the forge gate + in-house GitLab pipelines for the hub's
# workload/delivery cards (Daniel 2026-08-02: "include github and gitlab ci runs in the
# jobs category… the next gitops deploy timers as well as the merge trains tasks").
#
# The kestra-stats mold: a 1-min timer refreshes /var/lib/ci-stats/latest.json (schema
# ci-stats/v3) and hoststats RELAYS it into its own snapshot as `ci` — the hub pod keeps
# its four-route allowlist and the jobs card keeps ONE source at ONE cadence.
#
# ⭐ The GitHub half is gone (2026-08-09, [[forge-train-and-bots]] step 4). What it
# carried did not die with it: the delivery gap, the gate's red rows and its median green
# duration all moved onto the FORGE's project row, which already had a read_api token and
# was already being read every tick. v3 (2026-08-11, [[forge-wall-stats]]) rebuilt the
# PR-queue half HERE as `mrs` on the delivery row — [[forge-train-and-bots]] step 6
# closed without it, so this collector is the hopper's one producer, keyed on branch
# shape + labels rather than a bot author (the forge's bot is an opaque
# project_1_bot_… string) — and added per-stage detail on every live pipeline.
#
# Three project tokens, none shared across instances:
#   * GitLab — a `hub-cistats` project access token on manamesh/manamesh (read_api,
#     Reporter, expires 2027-08-01; a DB-side object, so it is recorded in
#     app/gitlab/README.md alongside the mirror token). Not shared with Kestra ⇒ raw.
#   * edgewalk keeps its own existing read_api token, which IS Kestra's ⇒ b64 = true.
#   * The FORGE (ADR-0070) — the `hub-cistats` twin on architecture/manamesh (read_api,
#     Reporter, expires 2027-08-01; forge DB object), key `cistats_forge_token` in the
#     same sops file. The project row carries its own `url`: the forge is a second
#     instance, reached over msa2's native mesh DNS on the same srv_acc_forge grant. It
#     is the row marked `delivery`, because its green pipeline is what fast-forwards
#     `deploy` — so it is the one that knows how far a merge is from the wall.
#
# Read-only by construction: read_api cannot push, and the snapshot carries
# pipeline/ref metadata only — never a token (pinned by a unit test).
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

  # Runs once per received ntfy message, detached from the subscription ([[hub-ci-poke]]).
  # The DEBOUNCE lives here, not in a StartLimit on ci-stats: a 7-stage gate emits a job
  # event per stage transition and a burst must collapse into one refresh — a rate-limited
  # unit would land in `failed` and page for perfectly ordinary load. ~5s is enough: any
  # event arriving later than that deserves its own refresh.
  pokeScript = pkgs.writeShellScript "ci-poke" ''
    set -uo pipefail
    stamp=/run/ci-poke/last
    now=$(${pkgs.coreutils}/bin/date +%s)
    if [ -f "$stamp" ] && [ $(( now - $(${pkgs.coreutils}/bin/stat -c %Y "$stamp") )) -lt 5 ]; then
      exit 0
    fi
    ${pkgs.coreutils}/bin/touch "$stamp"
    # --no-block is LOAD-BEARING (the deploy-poke lesson): never hold the subscription
    # open behind a run. An already-running ci-stats absorbs the start as a no-op join.
    exec ${pkgs.systemd}/bin/systemctl start --no-block ci-stats.service
  '';
in
{
  options.manamesh.ciStats = {
    enable = lib.mkEnableOption "GitLab CI export (hub workload/delivery cards)";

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
        # `url`, and THE delivery path: its green pipeline is what fast-forwards
        # `deploy`, so `delivery = true` puts the main..deploy gap, the gate's red rows
        # and its median green duration on this row. Exactly one project carries it.
        { id = "architecture/manamesh"; label = "forge"; token_env = "GL_TOKEN_FORGE"; url = "https://forge.manamesh.org"; delivery = true; }
      ];
      description = ''
        Projects to report, each naming the env var holding ITS OWN token — a
        project-scoped token is what keeps a dashboard read from being an
        instance-wide credential. `b64 = true` marks a token shared with Kestra
        (stored base64). `url` points a project at a different GitLab instance
        than gitlabUrl (the forge, ADR-0070). `delivery = true` marks the project
        that IS the estate's delivery path: it additionally reports main/deploy
        and the distance between them, plus the gate's red rows and its median
        green duration — the half that replaced the GitHub Actions rows. Its refs
        default to main/deploy (`gate_ref`/`deploy_ref` to override). A project
        whose token env is empty ships an explicit "no token" row rather than
        disappearing.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    # One read_api token per project. The train's GitHub PAT
    # (kestra_train_github_token) was read here until 2026-08-09, then stopped being
    # this module's business; it retired estate-wide at [[forge-cut-github]].
    sops.secrets."cistats_gitlab_token".sopsFile = ../../secrets/hosts/msa2-cistats.yaml;
    sops.secrets."cistats_forge_token".sopsFile = ../../secrets/hosts/msa2-cistats.yaml;
    sops.secrets."edgewalk_gitlab_token".sopsFile = ../../app/edgewalk-ci/secrets.yaml;

    sops.templates."ci-stats.env".content = ''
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
      unitConfig = {
        # Close the relay hop ([[hub-ci-poke]]): a fresh snapshot is invisible until
        # hoststats folds it into /api/host, and the v4 fast lane made that a ~1.1s tick —
        # cheap enough to chain on every success, poked or timered. A demand-gate skip also
        # counts as success and chains a tick that then skips on the same gate: harmless.
        OnSuccess = lib.optional config.manamesh.hostStats.enable "hoststats.service";
      };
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

    # The poke lane ([[hub-ci-poke]], the modules/deploy-poke.nix shape): pipeline/job
    # webhooks on both GitLab instances publish to a mesh-only topic; this subscription
    # turns each arrival into an immediate refresh, and ci-stats' OnSuccess= closes the
    # relay hop. The 60s timer below stays as the fallback lane. NO quiet-hours guard,
    # deliberately (contrast deploy-poke): ci-stats' ExecCondition demand gate already
    # makes a nobody-watching poke a clean skip, and a refresh is five conditional reads,
    # not a rebuild — there is no backup window to protect. Death is visible the
    # deploy-poke way: Restart=always rides out blips (mesh flap, ntfy restarting), the
    # start limit lands persistent failure in `failed`, and the health publisher counts it.
    # The topic is a full URL: msa2 resolves mesh names natively (see gitlabUrl above).
    systemd.services.ci-poke = {
      description = "Subscribe to the CI poke and refresh the CI snapshot ([[hub-ci-poke]])";
      after = [ "network-online.target" "netbird-mesh.service" ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];
      unitConfig = {
        StartLimitIntervalSec = 300;
        StartLimitBurst = 5;
      };
      serviceConfig = {
        Type = "simple";
        RuntimeDirectory = "ci-poke"; # the debounce stamp lives (and dies) with the subscription
        ExecStart = "${pkgs.ntfy-sh}/bin/ntfy subscribe https://ntfy.manamesh.org/manamesh-ci-poke ${pokeScript}";
        Restart = "always";
        RestartSec = "20s";
        # Root: the exec starts a system unit. No credential is read — the topic is
        # unauthenticated by design (srv_acc_ntfy is the entire gate, netbird/groups.tf).
        User = "root";
      };
    };

    systemd.timers.ci-stats = {
      description = "Periodic CI snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # 60 s, and it stays 60 s: "is something in flight" is the question this card
        # exists to answer. What changed (2026-08-02) is the price. Every read is
        # CONDITIONAL, and both instances answer 304 to If-None-Match — re-measured on
        # the forge 2026-08-09 for the two ref reads that replaced the GitHub half. The
        # rate-limit argument retired with api.github.com; the 304s did not, because the
        # cost is now msa2's own Rails workers. A quiet estate is five cheap conditional
        # reads a tick (three pipeline lists, two forge refs), all 304, and goes to full
        # 200s the moment a pipeline moves. The compare fires only when main and deploy
        # actually differ.
        # OnUnitInactiveSec: a skipped run never enters `active` (see hoststats.nix).
        OnUnitInactiveSec = "55s";
        AccuracySec = "10s";
      };
    };
  };
}
