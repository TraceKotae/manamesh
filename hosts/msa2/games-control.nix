# hosts/msa2/games-control.nix — the games platform's control plane (ADR-0045).
#
# Two things live here:
#   1. `manamesh.games.enable` — the DECLARATIVE master switch ("no servers, no dashboard,
#      I need the resources"): services.nix gates every game pod + the dashboard pod on it,
#      so flipping it false is the one-line reclaim PR. Git owns what is OFFERED; whether an
#      offered server is UP right now is runtime state (dashboard clicks + the cycle-3 reaper).
#   2. The games-control daemon — the runtime tier's ONE privileged surface: a stdlib-python
#      HTTP API on msa2's wt0 mesh IP (:8720) exposing list/status/players/start/stop over a
#      STATIC allowlist of game units. Player counts are read host-locally against the pod's
#      docker-bridge IP — Source RCON (factorio/minecraft) or Foundry's /api/status over
#      plain HTTP (ADR-0052) — RCON never appears in any mesh policy. Reachable
#      only by srv_acc_gamesctl (the dashboard sidecar + the Pi; kestra joins in cycle 3),
#      bearer-token on the action verbs, tokenless /healthz for the Gatus pull probe.
#
# The daemon deliberately stays UP in off-mode (a few MB): /healthz keeps Gatus green (zero
# alert churn on a reclaim flip) and /v1/servers just lists nothing, so the reaper no-ops.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.games;

  # msa2's own stable wt0 mesh IP (the health-publisher/whisper IP-pinning precedent —
  # the daemon is a host service, not a pod, so it has no scar_ peer or DNS name).
  listenIp = "100.94.12.253";
  port = 8720;

  gamesDir = ./games-control;

  # The unit allowlist — rendered from the SAME switch that enables the pods, so the daemon
  # can never start/stop anything the declarative tier hasn't offered.
  #
  # Two container names per game, because they answer different questions:
  #   container      the SIDECAR — the netns owner, whose docker-bridge IP answers RCON/HTTP
  #   app_container  the GAME ITSELF — what the dashboard's cpu/memory dials measure, and
  #                  where the compose file declares the ceilings those dials divide by
  #                  (factorio mem_limit 4g; minecraft mem_limit 12g + cpus 8.0; foundry
  #                  declares none, so its dials read against the whole box and say so).
  games = lib.optionalAttrs cfg.enable {
    factorio = {
      unit = "manamesh-pod-factorio.service";
      container = "factorio-sidecar"; # the netns owner — its bridge IP answers RCON
      app_container = "factorio-app";
      rcon_port = 27015;
      rcon_password_file = config.sops.secrets."factorio_rcon_password".path;
      flavor = "factorio";
    };
    # minecraft (ADR-0045 cycle 2): the flavor + parser shipped (unit-tested) in cycle 1 —
    # this entry is the whole daemon-side change. The dashboard tile and the reaper's coverage
    # follow automatically (entities/reap iterate this allowlist).
    minecraft = {
      unit = "manamesh-pod-minecraft.service";
      container = "minecraft-sidecar"; # the netns owner — its bridge IP answers RCON
      app_container = "minecraft-app";
      rcon_port = 25575;
      rcon_password_file = config.sops.secrets."minecraft_rcon_password".path;
      flavor = "minecraft";
    };
    # foundry worlds (ADR-0052): two tiles, ONE license — `exclusive_with` makes the daemon
    # 409 a start while the sibling runs (the ExecCondition on the units is the backstop).
    # flavor=foundry probes the built-in unauthenticated /api/status over plain HTTP on the
    # pod bridge IP (no RCON, no secret; all three states verified live 2026-07-23); the
    # setup screen (`active:false`) counts as IDLE by decision. idle_minutes=60 overrides
    # the flow's 20-min default — a D&D table takes breaks.
    # Key = the dashboard tile name (Daniel 2026-07-23): the "foundryvtt-" prefix makes the
    # two worlds sort adjacent on the dashboard (the daemon lists alphabetically).
    foundryvtt-pirates = {
      unit = "manamesh-pod-foundryvtt-pirates.service";
      container = "foundryvtt-pirates-sidecar"; # the netns owner — its bridge IP answers HTTP
      app_container = "foundryvtt-pirates-app";
      status_port = 30000;
      flavor = "foundry";
      idle_minutes = 60;
      exclusive_with = [ "foundryvtt-avernus" ];
    };
    foundryvtt-avernus = {
      unit = "manamesh-pod-foundryvtt-avernus.service";
      container = "foundryvtt-avernus-sidecar";
      app_container = "foundryvtt-avernus-app";
      status_port = 30000;
      flavor = "foundry";
      idle_minutes = 60;
      exclusive_with = [ "foundryvtt-pirates" ];
    };
  };

  daemonConfig = pkgs.writeText "games-control.json" (builtins.toJSON {
    listen = listenIp;
    inherit port games;
    token_file = config.sops.secrets."games_control_token".path;
  });
in
{
  options.manamesh.games.enable = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = ''
      The games platform master switch (ADR-0045). true = the game pods + the games
      dashboard are offered (each game still starts only on demand — autoStart=false);
      false = the one-line reclaim: every game pod and the dashboard leave the config
      (the switch downs them), only this daemon's /healthz stays up so Gatus stays green.
    '';
  };

  config = {
    # Shared secrets of the platform (the app/<svc> sops rule covers the host-side readers):
    # the daemon token is read HERE as token_file and by kestra (cycle 3, base64 copy); the
    # games dashboard — a lane-1 container since 2026-08-30 — decrypts ITS OWN copy inside
    # (app/games/secrets-container.yaml), so the token is encrypted twice for good and a
    # rotation edits both envelopes (app/games/container.nix); the RCON password is ALSO bind-mounted
    # into the factorio pod as the image's /factorio/config/rconpw (app/factorio/compose.yaml), where
    # the game reads it as the non-root factorio user (uid 845) — hence gid-845
    # group-read (root 0400 would be unreadable after the container's privilege drop).
    users.groups.games-factorio.gid = 845;
    users.groups.games-minecraft.gid = 846; # the MC app user (compose `user: 846:846`) — same shape
    sops.secrets."games_control_token".sopsFile = ../../app/games/secrets.yaml;
    sops.secrets."factorio_rcon_password" = {
      sopsFile = ../../app/factorio/secrets.yaml;
      group = "games-factorio";
      mode = "0440";
    };
    sops.secrets."minecraft_rcon_password" = {
      sopsFile = ../../app/minecraft/secrets.yaml;
      group = "games-minecraft";
      mode = "0440";
    };

    # Mesh-side reachability is the NetBird policy (srv_acc_gamesctl_tcp); host-side the
    # NixOS firewall must open the port on wt0 ONLY (the nas-nfs/kopia idiom).
    networking.firewall.interfaces.wt0.allowedTCPPorts = [ port ];

    # gVisor runtime registration + docker live-restore (ADR-0045 cycle 2) — deliberately
    # OUTSIDE the cfg.enable gate: a daemon.json change restarts dockerd at switch, and without
    # live-restore that bounces EVERY pod on the box — it must never ride the off-mode flip.
    # ⭐ live-restore=true makes the deploy that lands this block the LAST daemon-settings
    # change that bounces the estate: future dockerd restarts keep containers running (it only
    # protects restarts AFTER it is active). The `runsc` runtime is INERT until a compose sets
    # `runtime: runsc` (the MC pod — gated on the ADR-0045 probe bench). runtimeArgs
    # --network=host = hostinet: default runsc netstack STEALS the shared netns's IPs at sandbox
    # boot and scrapes interfaces exactly once (the NetBird sidecar's wt0 arrives later) —
    # hostinet keeps the netns's kernel stack, which is what makes runsc compatible with the
    # ADR-0003 sidecar pattern at all.
    virtualisation.docker.daemon.settings = {
      "live-restore" = true;
      runtimes.runsc = {
        path = "${pkgs.gvisor}/bin/runsc";
        runtimeArgs = [ "--network=host" ];
      };
    };

    systemd.services.games-control = {
      description = "games-control — game-pod start/stop/status API (ADR-0045)";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" "netbird-mesh.service" "docker.service" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.systemd pkgs.docker ];
      # The daemon reads its token and both RCON passwords once, as it starts (games_control.py,
      # main), so a new value in any of their files restarts it. Without that, a rotated RCON
      # password reads as -1 players, which the reaper counts as occupied, so that server would
      # never stop, with nothing red ([[lane2-sops-binds]]; modules/service-pod.nix says why a
      # trigger and not sops-nix's restartUnits).
      restartTriggers = map (s: config.sops.secrets.${s}.sopsFile)
        [ "games_control_token" "factorio_rcon_password" "minecraft_rcon_password" ];
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${gamesDir}/games_control.py ${daemonConfig}";
        Restart = "on-failure";
        RestartSec = "10s";
        # Root by construction: the daemon's whole job is systemctl + docker inspect.
        # Containment = the 5-verb static allowlist + wt0-only bind + bearer token +
        # the srv_acc_gamesctl mesh policy naming exactly its consumers.
      };
    };
  };
}
