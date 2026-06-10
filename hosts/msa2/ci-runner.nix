{ config, lib, ... }:
# msa2 — self-hosted GitHub Actions runner: the build gate's FAST LANE (ADR-0024).
# 32c + a warm /nix/store vs the 2-vCPU cold cloud runner ≈ minutes → tens of seconds.
# NOT a service pod (no sidecar, no mesh identity, no DNS): nothing dials a runner —
# it long-polls GitHub outbound on 443. The cloud runner stays the guaranteed lane;
# the `pick` job in .github/workflows/flake-check.yml routes between them, so an msa2
# outage degrades to today's cloud-only speed and never blocks `deploy`.
let
  cfg = config.manamesh.ciRunner;
in
{
  # The GitOps maintenance switch, same idiom as the pod toggles and the planned kopia
  # idle-shutdown switch: flipped via PR → gate → deploy → pull, never by hand on the
  # box. OFF stops the unit, which gracefully DEREGISTERS the ephemeral runner
  # (box-verified: the API listing drops to zero) — pick sees no online runner and the
  # gate falls to the cloud floor within one pull tick (≤5 min). Off = the second
  # code-exec agent is GONE from msa2, not merely unrouted; the router needs no
  # knowledge of the switch (registration state IS the interface). Both directions
  # self-apply through the loop: the disabling merge still gates on msa2, the enabling
  # merge gates on cloud and the runner is live for the next one. A runner-probe
  # dispatched while off just queues — cancel it.
  options.manamesh.ciRunner.enable = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = "msa2 fast-lane gate runner (ADR-0024). false = drain to the cloud floor (unit stopped + deregistered on the next pull).";
  };

  config = lib.mkMerge [
    (lib.mkIf cfg.enable {
      # Fine-grained PAT (TraceKotae/manamesh only, Administration RW), used ONLY to mint
      # per-job registration tokens — an ephemeral runner re-registers after every job and
      # raw registration tokens expire hourly. Root-only under /run/secrets; the service's
      # root ExecStartPre copies it into the runner state dir, then InaccessiblePaths masks
      # BOTH copies from the running service — a workflow job can never read it. (The
      # encrypted file stays in the repo while the switch is off — nothing decrypts it.)
      sops.secrets.github_runner_pat = {
        sopsFile = ../../secrets/hosts/msa2-github-runner.yaml;
      };

      # SECRET-LESS + SANDBOXED by construction (ADR-0024's safety condition): the module
      # defaults to DynamicUser + ProtectHome + ProtectSystem=strict — no host age key, no
      # /run/secrets (0400 root), no docker socket (660 root:docker), nix-daemon socket
      # only. The service PATH already carries git + nix (checkout + flake check), and the
      # default nodeRuntimes ships node24 (actions/checkout@v6 declares node24).
      #
      # ONE runner attr ⇒ at most one CI job in flight on msa2, EVER: a GitHub runner takes
      # one job at a time, and the pick router routes here whenever this runner is ONLINE —
      # busy included — so gate runs QUEUE and execute strictly sequentially (Daniel's
      # call: a queue on msa2 beats overflow-to-cloud; cloud is only for offline/absent).
      # Scaling out would mean adding runner attrs — deliberately not done.
      services.github-runners.msa2 = {
        enable = true;
        url = "https://github.com/TraceKotae/manamesh";
        tokenFile = config.sops.secrets.github_runner_pat.path;
        ephemeral = true; # one job per registration (ADR-0024): deregister + wipe state + re-register after EVERY job
        replace = true; # a crash mid-job leaves a stale same-name registration; never let it block the next one
        extraLabels = [ "msa2-nix" ]; # the label the workflow's pick router targets
        serviceOverrides = {
          # The module pins Restart=on-success (the ephemeral cycle). But with queue-on-busy
          # routing a CRASHED listener strands every job already queued on msa2-nix — so
          # restart on ANY exit. NB (box-verified): RestartSec paces the SUCCESS path too —
          # every post-job re-registration. At 30s each job opened a deregistered gap that
          # outlived pick's ~12s retry bridge and spilled back-to-back merges to cloud,
          # defeating the queue. 5s keeps the gap inside the bridge; a broken registration
          # (e.g. a revoked PAT) still retries at a polite one POST per 5s, and 5s spacing
          # never trips the unit's start-limit (burst 5 in 10s — a tripped limit = failed
          # unit = stranded queue, the worst outcome).
          Restart = lib.mkForce "always";
          RestartSec = 5;
        };
      };
    })

    {
      # CI churn now writes into the store and nothing on the estate GCs; bound it. 30d
      # keeps a month of rollback generations, and the warm-store majority survives GC via
      # the system-profile root (msa2's own closure covers most of nas/kopia's too). Weekly,
      # Mon 02:30 Berlin = 00:30/01:30 UTC — inside the deploy quiet window (00:00–06:00,
      # ADR-0018) and clear of the future 03:00 backup window (ADR-0011). OUTSIDE the
      # runner switch on purpose: deploy-pull churn writes into the store regardless.
      nix.gc = {
        automatic = true;
        dates = "Mon 02:30";
        options = "--delete-older-than 30d";
      };
    }
  ];
}
