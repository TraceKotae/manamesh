{ lib, pkgs, ... }:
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

  # seconds the check waits for the server and for Authentik's own blueprints before it DEFERS; a first
  # start with an empty database was ready in 51 s on msa2 (the rig, 2026-09-27)
  readyBudget = 600;

  run = flags: ''
    if [ "$(docker inspect -f '{{.State.Running}}' authentik-worker 2>/dev/null)" != true ]; then
      echo "DEFER authentik-worker is not running — nothing applied or asserted; the next run converges"
      exit 0
    fi
    exec docker exec -i -e AUTHENTIK_LOG_LEVEL=warning authentik-worker \
      python -c "$(cat ${script})" ${lib.concatStringsSep " " ([ (toString readyBudget) ] ++ flags)} < ${bundle}
  '';
in
{
  systemd.services.authentik-declarations = {
    description = "Authentik's declarations: apply the blueprints, assert what they cannot say (ADR-0090)";
    after = [ "manamesh-pod-authentik.service" ];
    wantedBy = [ "multi-user.target" ];
    restartTriggers = [ bundle script ];
    path = [ pkgs.docker ];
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
    path = [ pkgs.docker ];
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = readyBudget + 300;
    };
    script = run [ "--mail-login" ]; # the hourly twin alone logs in to Mailgun (WHEN, above)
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
