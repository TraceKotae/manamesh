{ config, lib, pkgs, imagePkgs, ... }:
# authentik-declarations — Authentik's declarations, applied and asserted (ADR-0090; app/authentik/).
#
# WHAT IT DOES: builds one bundle from the repo — every blueprint in app/authentik/blueprints/ plus the
# hardware keys akadmin may hold — and runs ./authentik-declarations/declarations.py INSIDE the running
# authentik-worker container, which applies the blueprints and asserts what they cannot say (its header
# lists every verdict). The blueprints are STREAMED, never mounted: a declaration edit changes this unit,
# not the pod, so Authentik never restarts for one (Daniel, 2026-09-27: "1. ok"; the pod's store copy
# leaves blueprints/ out, modules/service-pod.nix).
#
# WHEN: at every switch that changes the bundle or the script (the users contract's posture,
# hosts/msa2/nextcloud-users.nix: RemainAfterExit so a changed unit re-runs), at boot, and hourly on its
# own twin — a oneshot that stays active cannot be re-fired by a timer, and drift inside Authentik (a
# click in the admin UI, a token someone made) is only caught by asking again. The hourly twin alone also
# logs in to Mailgun with the worker's own mail settings, no mail sent (`--mail-login`): the reset mail is
# asked for on the day someone needs it, so its way out is asked every hour — and never at a switch or at
# boot, where an SMTP hiccup would fail activation and roll a landing back (the users contract's rule).
#
# FAILURE POSTURE: a failed declaration or a broken invariant fails the unit -> hosts_msa2 reds through
# the failed-unit sweep and pages; at a LIVE switch it fails activation too, and the deploy loop rolls the
# generation back. That is safe for a declaration change and NOT for one that also moves the image (the
# new image has migrated the database; the old one would run on it) — so a blueprint edit never rides in
# the same MR as a version move. The press stages its version moves and they activate at boot, where
# nothing rolls back. A server that is not ready within the budget is a DEFER (exit 0, said in the
# journal): it is the Gatus row's to report, and the next run converges.
#
# NEVER `wants` THE POD: the backup job stops the pod for its snapshot (modules/backup-jobs.nix), and a
# timer tick that pulled the pod back up would snapshot a live database. Ordering only.
#
# THE FLOW WALK lives here too (`authentik-flow-walk`, app/authentik/tools/flow-walk.py): it signs in at both
# doors with throwaway accounts, in the worker, whenever the pod comes up on something new — at boot, where the
# press's version moves take effect, and at any switch that changes the image, the blueprints or the walk —
# never on a clock (Daniel, 2026-09-28: no recurring load for a pod that only needs to update). Its verdict is
# the Gatus row services_authentik-sign-in, which pages on a red and is app/authentik/image.nix's landing bar.
# It NEVER FAILS ITS UNIT, and is Type=exec so no switch waits on it: a unit failing at a live switch rolls
# the generation back (modules/deploy-pull.nix), and a version move rolled back puts the old image on a
# database the new one migrated. It runs after this check, and both hold one lock while they are inside the
# worker: the walk gives akadmin a stand-in hardware key for a moment, and this check reds any key it does not
# know.
let
  blueprintDir = ../../app/authentik/blueprints;
  blueprints = lib.mapAttrs (name: _: builtins.readFile (blueprintDir + "/${name}"))
    (lib.filterAttrs (name: type: type == "regular" && lib.hasSuffix ".yaml" name)
      (builtins.readDir blueprintDir));

  # The hardware keys akadmin may hold: each key's WebAuthn credential id exactly as Authentik records it —
  # the check's red line prints an undeclared key's id with its name, and these were copied from it.
  # Authentik requests an attestation but never verifies it, so "only Daniel's keys" is these ids and
  # nothing else. Both of Daniel's YubiKeys, registered at the admin door on 2026-09-27 (session 3 of
  # [[authentik-sign-in]]); Authentik names both "YubiKey 5 Series with NFC", and a sign-in stamps "last
  # used" on the key it took (akadmin's MFA devices), which tells them apart.
  # ⚠ AUTHENTIK FIRST, THIS LIST SECOND: register a new key at the admin door before its id lands here, and
  # delete a lost one there before its id leaves. The check runs at the switch, and a key the two disagree
  # on fails it — the landing rolls back (app/authentik/README.md).
  akadminKeys = [
    "QKWHWArGJ3NgIhQ8m_F_7GyzkDOf4NTf171_jZxyjLE12sCMeH21_4bfzRxnlGFUIBEADLTJCidrZV2TfxFNxkoJwEuGVvBE4ktREqASqTYKUqhj6zHQwDsZb5HoQ8_b6FNelUQLUAykvK946W2P-AVfBBG2n4hasmt7AljmrOo" # a YubiKey 5C NFC, registered 2026-09-27
    "TpJ2qNO0wt8bTckvQ428hjDrW8zW8TYfbfRWZvIZs_SCG8B3iqlzTJLzk6kguwSvknsD0DWhKo2-oLIcEnET1nUQ8_m2iQ7eAXuINNU3TC2s9EsuWnB1KPlm2gwjnjPSD54f0VmCut0gyMNUGxJ7jlmUvUX2ajrCvR_UBGXzMSo" # a YubiKey 5C NFC, registered 2026-09-27
  ];

  bundle = pkgs.writeText "authentik-declarations.json"
    (builtins.toJSON { inherit blueprints; akadmin_keys = akadminKeys; });
  script = ./authentik-declarations/declarations.py;
  walk = ../../app/authentik/tools/flow-walk.py;
  # the image the pod runs — the same derivation hosts/msa2/services.nix hands the pod, so a version move
  # changes the walk's unit and re-runs it
  authentikImage = import ../../app/authentik/image.nix { pkgs = imagePkgs; };

  # One lock for everything that runs inside the worker from here: the check (both units) and the walk.
  workerLock = "/run/authentik-worker.lock";
  pi = "100.94.182.150"; # watchpi, Gatus :8080 on wt0; no DNS record on hosts -> by IP (the reporters' precedent)

  # seconds the check waits for the server and for Authentik's own blueprints before it DEFERS; a first
  # start with an empty database was ready in 51 s on msa2 (the rig, 2026-09-27)
  readyBudget = 600;

  # The apps' client secrets the blueprints read with `!Env` — sops name -> the variable a blueprint names.
  # Read here at run time and handed to `docker exec -e NAME` by NAME alone, so no value ever stands on a
  # command line or in the store's bundle; a secret that cannot be read fails the run before anything applies.
  clientSecrets = {
    SILVERBULLET_OIDC_CLIENT_SECRET = config.sops.secrets.silverbullet_oidc_client_secret.path; # 60-silverbullet.yaml
  };

  run = flags: ''
    if [ "$(docker inspect -f '{{.State.Running}}' authentik-worker 2>/dev/null)" != true ]; then
      echo "DEFER authentik-worker is not running — nothing applied or asserted; the next run converges"
      exit 0
    fi
    ${lib.concatStrings (lib.mapAttrsToList (var: file: ''
      [ -s ${file} ] || { echo "FAIL ${var} cannot be read from ${file} — nothing applied or asserted"; exit 1; }
      ${var}=$(cat ${file}); export ${var}
    '') clientSecrets)}
    exec flock ${workerLock} docker exec -i -e AUTHENTIK_LOG_LEVEL=warning \
      ${lib.concatMapStringsSep " " (var: "-e ${var}") (lib.attrNames clientSecrets)} authentik-worker \
      python -c "$(cat ${script})" ${lib.concatStringsSep " " ([ (toString readyBudget) ] ++ flags)} < ${bundle}
  '';
in
{
  systemd.services.authentik-declarations = {
    description = "Authentik's declarations: apply the blueprints, assert what they cannot say (ADR-0090)";
    after = [ "manamesh-pod-authentik.service" ];
    wantedBy = [ "multi-user.target" ];
    restartTriggers = [ bundle script ];
    path = [ pkgs.docker pkgs.util-linux ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # changed bundle or script => changed unit => re-runs at switch
      TimeoutStartSec = readyBudget + 300;
    };
    script = run [ ];
  };

  systemd.services.authentik-declarations-hourly = {
    description = "Authentik's declarations, asked again (hourly twin of authentik-declarations)";
    after = [ "manamesh-pod-authentik.service" ];
    path = [ pkgs.docker pkgs.util-linux ];
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = readyBudget + 300;
    };
    script = run [ "--mail-login" ]; # the hourly twin alone logs in to Mailgun (WHEN, above)
  };

  # The flow walk (header above). Exit states, one line each in the journal, never a failed unit:
  #   pushed green — the last line `flow-walk: every door behaves`, exit 0;
  #   pushed red   — `flow-walk: N failure(s)`, exit 1, the first FAIL line as the row's reason; or a walk that
  #                  did not finish (a crash, a refusal, the time bound) while the worker it started in is
  #                  still the one running — the version is not proven;
  #   no push      — the worker not running, the server or Authentik's own blueprints not ready within the
  #                  budget (`flow-walk: DEFER`), or the worker gone or restarted under the walk: it could not
  #                  look, so it says nothing. The row keeps its last result; the press's landing bar, waiting on
  #                  a fresh one, reds at its bound.
  # A push that fails five times is said in the journal and carried by nothing else; the row has no heartbeat,
  # since weeks without a move are normal.
  systemd.services.authentik-flow-walk = {
    description = "Authentik's flow walk, when the pod comes up on something new (ADR-0090)";
    after = [ "manamesh-pod-authentik.service" "authentik-declarations.service" ];
    wantedBy = [ "multi-user.target" ];
    restartTriggers = [ authentikImage bundle walk ];
    path = [ pkgs.docker pkgs.util-linux pkgs.coreutils pkgs.curl pkgs.gnugrep ];
    serviceConfig = {
      Type = "exec"; # started = running: neither a switch nor boot waits for the walk, or fails by it
      RemainAfterExit = true; # a changed unit re-runs at the switch that changes it
    };
    script = ''
      # NixOS starts a unit script with `set -e`. Off, on purpose, and no `-u` either: a failing command or a
      # typo must never end this unit non-zero — every exit below is explicit, and the last one is 0.
      set +e -o pipefail
      push() {
        tok=$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})
        if curl -fsS -m 10 --retry 5 --retry-all-errors --retry-delay 10 -o /dev/null -X POST \
            -H "Authorization: Bearer $tok" --url-query "success=$1" --url-query "error=$2" \
            "http://${pi}:8080/api/v1/endpoints/services_authentik-sign-in/external"; then
          echo "PUSHED success=$1 to services_authentik-sign-in''${2:+ — $2}"
        else
          echo "PUSH FAILED success=$1 — services_authentik-sign-in keeps its last result, and nothing else carries this verdict"
        fi
      }
      if [ "$(docker inspect -f '{{.State.Running}}' authentik-worker 2>/dev/null)" != true ]; then
        echo "DEFER authentik-worker is not running — nothing walked, nothing pushed"
        exit 0
      fi
      was=$(docker inspect -f '{{.State.StartedAt}}' authentik-worker)
      out=$(mktemp)
      timeout ${toString (readyBudget + 600)} flock ${workerLock} \
        docker exec -i -e AUTHENTIK_LOG_LEVEL=warning ''${FLOW_WALK_DRILL:+-e FLOW_WALK_DRILL="$FLOW_WALK_DRILL"} \
          authentik-worker python -c "$(cat ${walk})" ${toString readyBudget} 2>&1 | tee "$out"
      rc=''${PIPESTATUS[0]}
      verdict=$(grep '^flow-walk: ' "$out" | tail -n 1)
      case "$rc|$verdict" in
        "0|flow-walk: every door behaves")
          push true "" ;;
        "1|flow-walk: "*" failure(s)")
          push false "$verdict: $(grep -m 1 '^FAIL ' "$out" | cut -c 6-240)" ;;
        "0|flow-walk: DEFER"*)
          echo "DEFER nothing pushed — $verdict" ;;
        *)
          now=$(docker inspect -f '{{.State.Running}} {{.State.StartedAt}}' authentik-worker 2>/dev/null || echo gone)
          if [ "$now" != "true $was" ]; then
            echo "DEFER the worker went away under the walk (rc=$rc, now: $now) — nothing pushed"
          else
            push false "the walk did not finish (rc=$rc): $(tail -n 1 "$out" | cut -c 1-200)"
          fi ;;
      esac
      rm -f "$out"
      exit 0
    '';
  };

  systemd.timers.authentik-declarations-hourly = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "20min";
      OnUnitActiveSec = "1h";
      RandomizedDelaySec = "5min";
    };
  };
}
