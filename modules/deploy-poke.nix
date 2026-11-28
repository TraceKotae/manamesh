{ config, lib, pkgs, ... }:
# modules/deploy-poke.nix — the forge tells hosts a deploy exists; they still pull it.
#
# ADR-0008 amendment (2026-08-09). The GitOps loop is unchanged in every respect that
# matters: hosts remain OUTBOUND-ONLY (no inbound port, nothing listens), the pull unit
# does all the work, and everything after the trigger — FF-only verify, build,
# health-check, auto-rollback — is untouched. (The FF-only verify this line named was not
# there until 2026-11-28: deploy-pull.nix's landing_forward, [[deploy-gate-only]].) What changes is only WHEN the loop starts:
# a `deploy`-push webhook on the forge publishes to a mesh-only ntfy topic, and each host
# holds a long-lived subscription that starts `manamesh-deploy-pull` on arrival. The timer
# stays as the fallback, so a poke that never arrives costs latency and nothing else.
#
# ⭐ WHY THIS IS A POKE AND NOT A PUSH. ADR-0008 forbids anything reaching into a host to
# deploy it; that is the property the pull model exists to protect. A subscription inverts
# nothing — the host dials out and listens, exactly as it dials out to fetch. The poke is
# therefore not a control channel and carries ZERO capability: its message content is
# never read, never parsed, never trusted. Anyone able to publish it can, at worst, cause
# an early pull of a branch that still has to fast-forward and still has to pass the same
# health checks. That is why no authentication is needed on the topic and none exists
# (app/ntfy/compose.yaml: the mesh policy is the sole gate) — the capability being granted
# is "make a host do the safe thing it was going to do anyway, sooner".
#
# Since 2026-10-12 the message is also EMPTY of the push ([[poke-hooks-publish-payload]]): the
# forge's hook is declared with a fixed body — forgebee's modules/forge-users.nix, {"poke":"push"}
# — where it had sent GitLab's whole event, commit texts and authors' addresses, to a topic
# every peer that reaches ntfy can read for twelve hours.
#
# ⭐⭐ QUIET HOURS ARE HONOURED, DELIBERATELY (Daniel, 2026-08-09). `deployPull.onCalendar`
# excludes 03:00–06:00 UTC — clear of kopia's 03:05–03:55 backup window and the nightly WAN
# blips (ADR-0056 am. #8). A poke starts the unit regardless of any calendar, so shipping
# this without a clock check would have SILENTLY REPEALED that decision: a merge at 03:30
# would land mid-backup, and nothing in the diff would say so. The window is enforced here
# instead, and a poke inside it is dropped with a log line — the timer converges at 06:00
# exactly as it does today.
#
# ⭐ THE BOX ALSO POKES ITSELF, ONCE, AFTER A BOOT ([[deploy-staged-reconcile-at-boot]]). A staged
# landing finalizes in the pull, and whether a box has rebooted into it changes at one moment,
# which nothing used to poke: each box read `staged` for 13 to 24 minutes after its reboot, until
# its next half-hour tick (measured 2026-08-30, 2026-10-08, 2026-10-28). It runs the same script
# as a received poke, so a boot inside the quiet hours waits for the timer like any other. The
# press's own poke at 6-finalize, which failed DNS on every press, went with it: a boot answers
# both of its jobs, because the reboot clears a pull that failed mid-ladder and this poke reruns it.
#
# Failure posture: the subscription is a long-running service, so its death is the estate's
# signal that the fast path is gone. `Restart=always` rides out transient blips (the mesh
# flapping, ntfy restarting during a deploy), but a START LIMIT deliberately lets it give
# up after persistent failure so the unit lands in `failed` and is counted by each host's
# health publisher. A poke path that dies must not die quietly — the whole point of the
# fallback timer is that it hides the failure, so something else has to show it.
# ⚠ NOT covered by that: the FORGE end. GitLab auto-disables a project webhook after
# repeated delivery failures, and nothing here can see that happen. Named in
# docs/tasks/deploy-event-poke.md as the remaining gap.
let
  cfg = config.manamesh.deployPoke;
  pull = config.manamesh.deployPull;

  # Runs once per received message, as root, detached from the subscription.
  pokeScript = pkgs.writeShellScript "manamesh-deploy-poke" ''
    set -uo pipefail

    # Quiet hours: %-H (unpadded) so 08/09 can never be read as invalid octal.
    hour=$(${pkgs.coreutils}/bin/date -u +%-H)
    if [ "$hour" -ge ${toString cfg.quietFromHourUtc} ] && [ "$hour" -lt ${toString cfg.quietUntilHourUtc} ]; then
      echo "poke received during quiet hours (${toString cfg.quietFromHourUtc}:00-${toString cfg.quietUntilHourUtc}:00 UTC) — ignored; the timer converges after the window"
      exit 0
    fi

    # --no-block is LOAD-BEARING: the pull unit runs a full nixos-rebuild, and a blocking
    # start would hold this exec open for minutes, stalling the subscription behind it and
    # making a healthy host look hung. Starting an already-running unit is a no-op, so a
    # burst of merges collapses into the run that is already in flight.
    echo "poke received — starting manamesh-deploy-pull.service"
    exec ${pkgs.systemd}/bin/systemctl start --no-block manamesh-deploy-pull.service
  '';
in
{
  options.manamesh.deployPoke = {
    enable = lib.mkEnableOption "event-driven deploy pulls — subscribe to the forge's deploy poke (ADR-0008 amendment)";

    topic = lib.mkOption {
      type = lib.types.str;
      default = "https://ntfy.manamesh.org/manamesh-deploy";
      description = ''
        Full ntfy topic URL the forge's `deploy`-push webhook publishes to. Mesh-only:
        reach comes from `srv_acc_ntfy -> scar_ntfy:443` (netbird/groups.tf), which is
        also the ONLY gate — ntfy runs without app-level auth by design.

        Hosts without mesh DNS (nas, kopia) need this name pinned in `networking.hosts`;
        msa2 programs systemd-resolved and resolves it natively.
      '';
    };

    quietFromHourUtc = lib.mkOption {
      type = lib.types.int;
      default = 3;
      description = "Start of the window (UTC hour, inclusive) in which a poke is dropped — keep aligned with the gap in `deployPull.onCalendar`.";
    };

    quietUntilHourUtc = lib.mkOption {
      type = lib.types.int;
      default = 6;
      description = "End of the quiet window (UTC hour, exclusive). Inside it the fallback timer is the only trigger, as it is today.";
    };
  };

  config = lib.mkIf (cfg.enable && pull.enable) {
    systemd.services.manamesh-deploy-poke = {
      description = "Subscribe to the forge deploy poke and start the pull loop (ADR-0008 amendment)";
      after = [ "network-online.target" "netbird-mesh.service" ];
      wants = [ "network-online.target" ];
      wantedBy = [ "multi-user.target" ];

      unitConfig = {
        # Give up after 5 failures in 5 min so persistent breakage becomes a FAILED unit
        # the health publisher counts. Without a limit, Restart=always would retry forever
        # and the dead fast path would look identical to a quiet estate.
        StartLimitIntervalSec = 300;
        StartLimitBurst = 5;
      };

      serviceConfig = {
        Type = "simple";
        ExecStart = "${pkgs.ntfy-sh}/bin/ntfy subscribe ${cfg.topic} ${pokeScript}";
        Restart = "always";
        RestartSec = "20s";
        # Root: the exec starts a system unit. No credential of any kind is read here —
        # the subscription is unauthenticated by design (see the header).
        User = "root";
      };
    };

    # The boot's own poke (the header). ci/boot-poke.nix holds both units and fires the script.
    systemd.services.manamesh-deploy-boot-poke = {
      description = "Poke this host's own pull once after a boot, so a staged landing finalizes now";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = pokeScript;
      };
    };
    systemd.timers.manamesh-deploy-boot-poke = {
      description = "Poke this host's own pull once after a boot";
      wantedBy = [ "timers.target" ];
      # OnActiveSec, NOT OnBootSec — the mold's #42 lesson: an OnBootSec long past fires at once
      # when a switch starts the timer, inside that switch. Two minutes clears the boot's own name
      # race (msa2's first mesh name answered at +55 s on 2026-10-08), and the pull's dark-forge
      # wait covers the rest. A switch that changes this timer re-arms it: one idle ls-remote.
      timerConfig.OnActiveSec = "2min";
    };
  };
}
