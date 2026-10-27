{ config, lib, pkgs, ... }:
# Declarative Nextcloud WEBHOOKS (ADR-0064) — file events on the "Media" external storage ring the
# media-rescan doorbell (app/kestra-flows/media-rescan-hook.yaml), so a Nextcloud upload reaches
# Jellyfin in minutes instead of waiting for the daily backstop. Third declarative reconciler on this
# pod, after nextcloud-users.nix (accounts); the CONVERGENCE shape is lifted verbatim from the
# gitlab-users.nix project-hook assert (ADR-0047):
#
#   * MATCH BY URL PREFIX (everything before the webhook key), so rotating the sops key UPDATES the
#     row in place instead of leaving a stale one POSTing with a dead key.
#   * ADDITIVE + PRUNING WITHIN OUR PREFIX: rows we own that are no longer declared get DELETED (an
#     event class dropped from the list below actually disappears). Rows pointing anywhere else are
#     never touched — this unit owns exactly the media-rescan doorbell registrations.
#
# ⭐ The OCS API does NOT validate the event class (WebhooksController::create takes `string $event`
# as-is), so a typo or an upstream class removal yields a row that silently NEVER fires. That is not
# hypothetical: this build's first draft carried `NodeRestoredEvent`, which does not exist in NC 34
# (its only Restored events are Calendar ones). Hence classProbe below — a declared class whose file
# is missing is FATAL, not a quiet dead row.
#
# ⭐⭐ NEVER log a webhook URL — it carries the key. In particular do NOT "verify" this unit with
# `occ webhook_listeners:list`, which prints the uri column straight into the journal. Log counts and
# event names only; the recipes in app/media-rescan/README.md redact.
let
  docker = "${pkgs.docker}/bin/docker";
  occ = "${docker} exec -u 33 nextcloud-app php occ";
  waitReady = import ./nextcloud-ready.nix { inherit pkgs occ; unit = "nextcloud-webhooks"; };

  # The doorbell flow's webhook path. The KEY is appended at runtime from sops (never in the store).
  hookPath = "/api/v1/executions/webhook/manamesh/media-rescan-hook/";
  hookPrefix = "https://kestra.manamesh.org${hookPath}";

  # The one line the custom image's before-starting hook patches into webhook_listeners' delivery
  # job (app/nextcloud/hooks/, ADR-0064). Without it every delivery dies inside Nextcloud's HTTP
  # client — 100.64/10 (the mesh) classifies as a local address — so registering rows before the
  # patched image is live would only produce a log full of LocalServerExceptions.
  patchMarker = "'nextcloud' => ['allow_local_address' => true],";
  webhookCallPhp = "/var/www/html/apps/webhook_listeners/lib/BackgroundJobs/WebhookCall.php";
  # Present iff the RUNNING image ships the hook — the discriminator that separates "the patched
  # image hasn't been deployed yet" (expected, quiet) from "the hook ran and gave up" (alarm).
  hookScript = "/docker-entrypoint-hooks.d/before-starting/10-webhook-local-address.sh";
  gatusPi = "100.94.182.150"; # the observability node (raw IP: estate hosts get no mesh DNS for it)

  # WHICH EVENTS, and why these four:
  #   * NodeWritten  — the upload path (new file AND overwrite). NodeCreated is deliberately NOT
  #     registered: for files it is redundant with Written (both fire, doubling deliveries), and the
  #     creations it uniquely covers are empty folders, which need no scan.
  #   * NodeDeleted  — Jellyfin must drop the item; the old `find -newer` poll was structurally
  #     blind to deletions (it only ever saw things get NEWER), which is one reason it is going away.
  #   * NodeRenamed / NodeCopied — a move or copy INTO the media tree is a new file to Jellyfin, and
  #     one OUT of it is a removal. Two-node events, so both endpoints are matched (below).
  # NOT covered: restore-from-trash — Nextcloud 34 ships no webhook-compatible node Restored event
  # (verified against every IWebhookCompatibleEvent in core). The daily backstop is what picks those
  # up, which is exactly the job it exists for.
  #
  # Path scoping is server-side, in the eventFilter, so the doorbell only rings for the media tree:
  # every other file event in the instance is dropped by Nextcloud before a job is ever queued.
  singleNodeEvents = [
    "OCP\\Files\\Events\\Node\\NodeWrittenEvent"
    "OCP\\Files\\Events\\Node\\NodeDeletedEvent"
  ];
  twoNodeEvents = [
    "OCP\\Files\\Events\\Node\\NodeRenamedEvent"
    "OCP\\Files\\Events\\Node\\NodeCopiedEvent"
  ];
  allEvents = singleNodeEvents ++ twoNodeEvents;

  # `OCP\Files\Events\Node\NodeWrittenEvent` -> the shipped file that must exist for it to ever fire.
  classProbe = c:
    "/var/www/html/lib/public/"
    + lib.replaceStrings [ "\\" ] [ "/" ] (lib.removePrefix "OCP\\" c)
    + ".php";
in
{
  systemd.services.nextcloud-webhooks = {
    description = "Declarative Nextcloud webhooks: Media file events -> the media-rescan doorbell (ADR-0064)";
    wantedBy = [ "multi-user.target" ];
    after = [ "docker.service" "manamesh-pod-nextcloud.service" ];
    path = [ pkgs.jq pkgs.coreutils pkgs.gnugrep pkgs.curl pkgs.gnused ];
    # ⭐ Re-run whenever the images the pod RUNS change — which is exactly what a version move is.
    # Without this, `RemainAfterExit = true` means a Nextcloud move could swap the image underneath
    # us and this unit would never re-run, so a drifted hook would go unnoticed: the one moment the
    # alarm above exists for is the one it would sleep through. The trigger is the pod's own
    # DECLARED image list (the same list modules/service-pod.nix restarts the pod unit on), not a
    # file path: the compose file was the trigger from 2026-08-02 and quietly stopped carrying
    # the version on 2026-09-01, when the image became app/nextcloud/image.nix interpolated as
    # ${NEXTCLOUD_IMAGE} — a path rots, a declaration cannot ([[nextcloud-webhook-readiness-defer]],
    # defect 3). The compose file stays a trigger beside it: its structure (mounts, the hook dir)
    # is still this unit's business.
    restartTriggers = [ "${../../app/nextcloud/compose.yaml}" ]
      ++ config.manamesh.pods.nextcloud.images;
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # changed list => changed unit => re-runs on switch
      # Bounds the wait-for-installed loop below (600s) with headroom, so a DR rebuild's slow first
      # boot is never killed mid-convergence.
      TimeoutStartSec = 900;
      # The webhook key (base64) + the NC admin password. ONE sops value builds the URL here and
      # declares the trigger in the kestra pod, so the two ends can never drift apart.
      EnvironmentFile = config.sops.templates."nextcloud-hooks.env".path;
    };
    script = ''
      # The patch verdict -> Gatus `services_nextcloud-webhook-patch`, which fans out to email + ntfy
      # from the Pi. It has to be Gatus: msa2's HOST cannot reach ntfy directly (measured — only pods
      # hold that grant), and the Pi is the off-estate observer that can. The endpoint carries NO
      # heartbeat (this unit only speaks on a switch, so a dead-man's-switch there would page forever)
      # and alerts at failure-threshold 1, because one push is all it ever gets. Best-effort by
      # design: a Pi that is down must not fail this unit — that is what the estate's own monitoring
      # of the Pi is for.
      gatus_verdict() { # gatus_verdict true|false <detail>
        tok="$(cat ${config.sops.secrets."GATUS_PUSH_TOKEN".path})"
        q=""
        [ -n "$2" ] && q="&error=$(printf %s "$2" | jq -sRr @uri)"
        curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
          "http://${gatusPi}:8080/api/v1/endpoints/services_nextcloud-webhook-patch/external?success=$1$q" \
          >/dev/null 2>&1 \
          || echo "WARN: could not push the patch verdict to Gatus (Pi unreachable?)" >&2
      }

      # Pod disabled or down: converge on the next activation instead of failing this one (a failed
      # unit at switch time would trip the deploy loop's rollback) — the nextcloud-users posture.
      if ! ${docker} inspect -f '{{.State.Running}}' nextcloud-app 2>/dev/null | grep -q true; then
        echo "nextcloud-app not running; skipping (re-runs on next switch/boot)"
        exit 0
      fi
      # Wait for a READY Nextcloud — the shared predicate + defer posture of every nextcloud
      # reconciler (hosts/msa2/nextcloud-ready.nix: installed AND out of maintenance AND no DB
      # upgrade pending; past 600 s it DEFERS with exit 0 instead of failing the switch). ⚠ This
      # unit's own copy of the old `installed == true` loop is what opened the 2026-08-17 door:
      # `installed` is true DURING `occ upgrade`, the loop broke at once, `app:enable` was refused
      # mid-upgrade, the curls hit fpm's 502, exit 22, switch status 4, rollback onto migrated data
      # ([[nextcloud-upgrade-rollback-door]]). classProbe below stays FATAL on purpose.
${waitReady}

      # The delivery mechanism itself. Shipped+enabled since NC 30, but assert it: a disabled app
      # accepts registrations through the API and then never fires them.
      ${occ} app:enable webhook_listeners >/dev/null

      # ⭐⭐ THE PATCH GATE — and the estate's ONLY alarm for a drifted hook.
      #
      # The hook (app/nextcloud/hooks/, ADR-0064) is deliberately NON-FATAL: if upstream reshapes
      # webhook_listeners' delivery call it logs and exits 0, so Nextcloud keeps serving. Nothing
      # else would then notice — deliveries would just start dying in Nextcloud's HTTP client while
      # the daily backstop kept the media-rescan heartbeat green. Broken AND invisible. So this unit
      # is where that gets caught, and it distinguishes three states:
      #
      #   patched            -> converge as normal, and push a GREEN verdict.
      #   no hook in image   -> the patched image simply isn't deployed yet. Expected on the first
      #                         merge (the nix side lands before the pin-bot's pin/nextcloud does),
      #                         so stay QUIET and leave the tile alone — pushing red here would cry
      #                         wolf on every ADR-0064-shaped rollout.
      #   hook present, no patch -> the hook RAN and gave up. That is real drift. ALARM.
      #
      # Registration is skipped in both un-patched cases: rows whose deliveries all fail would only
      # fill nextcloud.log with LocalServerExceptions. Exit 0 either way — failing this unit would
      # fail activation and roll the generation back, which after an NC MAJOR is actively harmful
      # (the entrypoint already migrated the database before the hook ever ran).
      if ${docker} exec nextcloud-app grep -qF "${patchMarker}" ${webhookCallPhp} 2>/dev/null; then
        gatus_verdict true ""
      elif ! ${docker} exec nextcloud-app test -f ${lib.escapeShellArg hookScript} 2>/dev/null; then
        echo "the running Nextcloud image does not ship the mesh-delivery hook yet (ADR-0064) —"
        echo "expected until pin/nextcloud lands; skipping registration, re-runs on the next switch"
        exit 0
      else
        # Quote the hook's OWN last words into the alert: it says exactly which anchor moved.
        # errexit-ok: no pipefail in this unit, so the pipe's status is sed's — no FAILED line reads as empty, said below
        why=$(${docker} logs nextcloud-app 2>&1 \
                | ${pkgs.gnugrep}/bin/grep -F '[adr0064-webhook-local-address] FAILED:' \
                | tail -1 | sed 's/.*FAILED: //')
        [ -n "$why" ] || why="the hook produced no FAILED line — inspect: docker logs nextcloud-app | grep adr0064"
        ncver=$(${occ} status --output=json 2>/dev/null | jq -r '.versionstring // "unknown"')
        gatus_verdict false "Nextcloud $ncver: the ADR-0064 webhook mesh-delivery patch did NOT apply. $why. Effect: the media-rescan doorbell is DEAD (Nextcloud uploads reach Jellyfin only via the daily 07:20 backstop); Nextcloud itself is healthy. Fix app/nextcloud/hooks/before-starting/10-webhook-local-address.sh, rebuild the image, merge the pin."
        echo "ALARM: mesh-delivery patch missing though the image ships the hook — $why" >&2
        echo "pushed a red verdict to Gatus services_nextcloud-webhook-patch; skipping registration"
        exit 0
      fi

      # A declared event class whose shipped file is gone would register a row that never fires.
      ${lib.concatMapStrings (c: ''
        ${docker} exec nextcloud-app test -f ${lib.escapeShellArg (classProbe c)} \
          || { echo "FATAL: event class ${c} is not shipped by this Nextcloud (${classProbe c} missing) — a row for it would silently never fire; re-derive the event list (ADR-0064)" >&2; exit 1; }
      '') allEvents}

      # The key rides sops as base64 (Kestra's SECRET_* transport convention); decode it into the URL
      # here. Kept in the environment and passed to the container as a request BODY over stdin — never
      # as an argv — so it appears in no process list on either side.
      HOOK_URL="${hookPrefix}$(printf %s "$MEDIA_WEBHOOK_KEY_B64" | base64 -d)"
      export NC_ADMIN_PASSWORD HOOK_URL

      OCS_BASE="https://nextcloud.manamesh.org/ocs/v2.php/apps/webhook_listeners/api/v1/webhooks"
      # ⭐ :80 only 301s and OCS needs its header — this must be https + --resolve to the pod's own
      # loopback nginx. Verified live 2026-08-02. The OCS base carries no secret, so it may ride argv;
      # the hook URL never does (it travels as a request BODY over stdin, and jq reads it from $ENV).
      ocs() { # ocs GET|DELETE <path-suffix>  |  ocs POST <path-suffix> <body on stdin>
        if [ "$1" = POST ]; then
          ${docker} exec -i -e NC_ADMIN_PASSWORD -e OCS_URL="$OCS_BASE$2" nextcloud-app sh -c '
            curl -fsS -u "admin:$NC_ADMIN_PASSWORD" --resolve nextcloud.manamesh.org:443:127.0.0.1 \
              -H "OCS-APIRequest: true" -H "Accept: application/json" -H "Content-Type: application/json" \
              -X POST --data-binary @- "$OCS_URL"'
        else
          ${docker} exec -e NC_ADMIN_PASSWORD -e OCS_URL="$OCS_BASE$2" -e M="$1" nextcloud-app sh -c '
            curl -fsS -u "admin:$NC_ADMIN_PASSWORD" --resolve nextcloud.manamesh.org:443:127.0.0.1 \
              -H "OCS-APIRequest: true" -H "Accept: application/json" -X "$M" "$OCS_URL"'
        fi
      }

      # The path scope, as PHPMongoQuery reads it: a slash-DELIMITED regex string (the engine strips
      # the outer slashes and re-wraps, so inner slashes stay backslash-escaped). Anchored at the
      # user root and closed with a trailing slash, so "/<uid>/files/Media/…" matches while a
      # sibling like "/<uid>/files/MediaBackup/…" does not.
      RE='/^\/[^\/]+\/files\/Media\//'
      # Single-node events carry `node`; two-node events carry `source` + `target`, and EITHER end
      # being in the media tree is a change Jellyfin must see (a move in, or a move out).
      FILTER_SINGLE=$(jq -cn --arg re "$RE" '{"event.node.path": $re}')
      FILTER_DOUBLE=$(jq -cn --arg re "$RE" '{"$or": [{"event.source.path": $re}, {"event.target.path": $re}]}')

      existing=$(ocs GET "" | jq -c '.ocs.data')
      created=0; updated=0; unchanged=0; removed=0

      converge() { # converge <event-class> <filter-json>
        ev="$1"; filter="$2"
        # $ENV.HOOK_URL, never --arg: a jq argv would put the key in msa2's process list.
        want=$(jq -cn --arg e "$ev" --argjson f "$filter" \
                 '{httpMethod: "POST", uri: $ENV.HOOK_URL, event: $e, eventFilter: $f}')
        # Ours = same event AND our URL prefix (so a key rotation still matches its own row).
        # errexit-ok: a list jq cannot read should fail the unit; empty is "no row of ours yet", the case below
        row=$(printf '%s' "$existing" | jq -c --arg e "$ev" --arg p "${hookPrefix}" \
                'map(select(.event == $e and (.uri | startswith($p)))) | first // empty')
        if [ -z "$row" ]; then
          printf '%s' "$want" | ocs POST "" >/dev/null
          created=$((created + 1))
          echo "+ registered $ev"
          return
        fi
        id=$(printf '%s' "$row" | jq -r '.id')
        if printf '%s' "$row" | jq -e --argjson f "$filter" \
             '(.uri == $ENV.HOOK_URL) and ((.eventFilter // {}) == $f)' >/dev/null; then
          unchanged=$((unchanged + 1))
          return
        fi
        printf '%s' "$want" | ocs POST "/$id" >/dev/null
        updated=$((updated + 1))
        echo "~ updated $ev (url or filter drifted)"
      }

      ${lib.concatMapStrings (c: ''
        converge ${lib.escapeShellArg c} "$FILTER_SINGLE"
      '') singleNodeEvents}
      ${lib.concatMapStrings (c: ''
        converge ${lib.escapeShellArg c} "$FILTER_DOUBLE"
      '') twoNodeEvents}

      # Prune rows we own that are no longer declared (an event dropped from the list above, or a
      # class that turned out never to fire). Scoped to OUR url prefix — every other webhook in the
      # instance is none of this unit's business.
      declared=$(jq -cn '$ARGS.positional' --args ${lib.concatMapStringsSep " " lib.escapeShellArg allEvents})
      for id in $(printf '%s' "$existing" | jq -r --arg p "${hookPrefix}" --argjson d "$declared" \
                    '.[] | select((.uri | startswith($p)) and (.event as $e | $d | index($e) | not)) | .id'); do
        ocs DELETE "/$id" >/dev/null
        removed=$((removed + 1))
        echo "- removed an undeclared media-rescan webhook (id $id)"
      done

      echo "media-rescan webhooks converged: $created created, $updated updated, $unchanged unchanged, $removed removed"
    '';
  };
}
