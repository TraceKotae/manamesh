{ pkgs, ... }:
# hosts/msa2/nixcache-poke.nix — anything on the mesh can summon the nix builder
# (ADR-0060 §Revision 2026-08-18; the modules/deploy-poke.nix mold).
#
# The builder has no timer: revs are produced by the update press (which summons
# directly) or by hand-landed commits. This subscription is the path for the second kind —
# a Pi repo's CI, or Daniel from anywhere on the mesh, publishes to the topic and msa2
# runs a build. Same posture as the deploy poke: msa2 dials OUT and listens, the message
# content is never read or parsed, and anyone able to publish can at worst make msa2 do
# the safe thing it would do at the next press anyway, sooner. Mesh policy is the only
# gate, by design (msa2 already subscribes to manamesh-deploy via modules/base.nix, so
# this second topic needs no new grant).
#
# ⚠ TWO DELIBERATE DEPARTURES from the deploy-poke mold, both consequences of "no timer":
#   1. NO quiet-hours check. deploy-poke drops a quiet-hours poke because "the timer
#      converges at 06:00" — here nothing converges after a dropped poke, so a drop would
#      be a silent never-built (post-decouple: a Pi holding at its old rev with a refusal
#      red and no builder run coming). Politeness at night is the build unit's cgroup caps
#      (CPUWeight 20, idle IO), which bind at any hour; pods always win contention.
#   2. It starts nixcache-summon, not nixcache-build. `start` on an active oneshot is a
#      silent no-op, and a poke racing a running build must queue behind it and then run
#      fresh — the summon's wait loop is that queue. (Residual micro-race, accepted: a
#      poke landing while an already-queued summon is mid-ls-remote can be absorbed by a
#      run that misses its rev; the next summon — or the press — picks it up.)
#
# Publish (mesh, no auth): curl -d go https://ntfy.manamesh.org/manamesh-builders
let
  topic = "https://ntfy.manamesh.org/manamesh-builders";

  # Runs once per received message, as root, detached from the subscription.
  # --no-block is load-bearing (deploy-poke lesson): a summoned build can run for hours,
  # and a blocking start would stall the subscription behind it.
  pokeScript = pkgs.writeShellScript "nixcache-poke" ''
    set -uo pipefail
    echo "poke received — starting nixcache-summon.service"
    exec ${pkgs.systemd}/bin/systemctl start --no-block nixcache-summon.service
  '';
in
{
  systemd.services.nixcache-poke = {
    description = "Subscribe to the manamesh-builders poke and summon the nix builder (ADR-0060)";
    after = [ "network-online.target" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    wantedBy = [ "multi-user.target" ];

    unitConfig = {
      # Give up after 5 failures in 5 min so persistent breakage becomes a FAILED unit
      # the host health publisher counts — a dead poke path must not die quietly
      # (deploy-poke posture). The cost of its death is bounded anyway: hand-landings
      # fall back to a hand summon, and the press never rides this path.
      StartLimitIntervalSec = 300;
      StartLimitBurst = 5;
    };

    serviceConfig = {
      Type = "simple";
      ExecStart = "${pkgs.ntfy-sh}/bin/ntfy subscribe ${topic} ${pokeScript}";
      Restart = "always";
      RestartSec = "20s";
      # Root: the exec starts a system unit. No credential is read — the subscription is
      # unauthenticated by design (see the header).
      User = "root";
    };
  };
}
