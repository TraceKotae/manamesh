{ config, lib, pkgs, ... }:
# SilverBullet's accounts, declared (ADR-0091; app/silverbullet/, [[silverbullet-sso]]) — the users contract of
# hosts/msa2/nextcloud-users.nix carried over. Mesh reach is acc_silverbullet (netbird/groups.tf), the right to
# sign in is the Authentik group `silverbullet` (app/authentik/blueprints/60-silverbullet.yaml), and the account
# here — a new writer is all three, in one MR.
#
# Boundaries (the part that keeps this sane):
#   * ENSURE-EXISTS + ASSERT: creates a missing account, converges `disabled` from `enabled`, and the space's
#     members to the enabled accounts, each a writer. Nothing else is written.
#   * NO PASSWORDS: every account signs in through Authentik — its first sign-in binds it to the Authentik
#     account whose address it expects, for good (SilverBullet 2.11.1 compares the part before the @ case for
#     case, so `email` is written exactly as in app/authentik/blueprints/50-accounts.yaml). `admin` — made by the
#     pod's setup seat, for recovery and for this check — is the only account with a password.
#   * NOTHING IS DELETED: `enabled = false` turns an account off, which also ends its SilverBullet sessions (7
#     days by default) — turning someone off at Authentik alone does not.
#   * AN ACCOUNT NO ENTRY DECLARES FAILS THE RUN, one made in the Dashboard included: SilverBullet's write
#     access runs code in the other members' browsers, so who holds it is declared.
#
# WHEN: at every switch that changes it (RemainAfterExit), at boot, and hourly on its own twin — drift made in
# the Dashboard is only caught by asking again. Ordering after the pod, never `wants` it: the backup job stops
# the pod nightly (modules/backup-jobs.nix), and a pod that does not answer is a DEFER.
#
# FAILURE POSTURE: a FAIL fails the unit -> hosts_msa2 reds and pages; at a live switch it fails activation and
# the deploy loop rolls the generation back — safe for a declaration (the authentik-declarations posture). The
# script's header lists every verdict; the forge gate fires them on seeded inputs (`silverbullet-users`).
let
  users = {
    # Daniel — the first writer; the address his Authentik account carries (50-accounts.yaml).
    daniel = {
      fullName = "Daniel";
      email = "daniel@example.org";
      enabled = true;
    };
  };

  bundle = pkgs.writeText "silverbullet-users.json" (builtins.toJSON {
    inherit users;
    space = "Notes";
    # the setup seat writes these into authentication.json (app/silverbullet/compose.yaml) — the same values
    provider_id = "f48b0d4c-10ed-4dc8-a335-a98c36587632";
    issuer = "https://auth.manamesh.org/application/o/silverbullet/";
    password_file = config.sops.secrets.silverbullet_admin_password.path;
  });
  script = ./silverbullet-users/check.py;

  # The pod's nginx is reached as a browser reaches it — by name, over TLS — at the sidecar's docker address,
  # read at run time (the pod's network namespace is the sidecar's).
  run = ''
    addr=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' silverbullet-sidecar 2>/dev/null)
    if [ "$(docker inspect -f '{{.State.Running}}' silverbullet-app 2>/dev/null)" != true ] || [ -z "$addr" ]; then
      echo "DEFER silverbullet-app is not running — nothing applied or asserted; the next run converges"
      exit 0
    fi
    jq --arg address "$addr" '. + {address: $address}' ${bundle} | python3 ${script}
  '';
  common = {
    after = [ "manamesh-pod-silverbullet.service" ];
    path = [ pkgs.docker pkgs.curl pkgs.jq pkgs.python3 ];
    script = run;
  };
in
{
  systemd.services.silverbullet-users = common // {
    description = "SilverBullet's accounts: create the declared, assert that no other exists (ADR-0091)";
    wantedBy = [ "multi-user.target" ];
    restartTriggers = [ bundle script ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # a changed declaration => a changed unit => re-runs at switch
      TimeoutStartSec = 300;
    };
  };

  systemd.services.silverbullet-users-hourly = common // {
    description = "SilverBullet's accounts, asked again (hourly twin of silverbullet-users)";
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = 300;
    };
  };

  systemd.timers.silverbullet-users-hourly = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "20min";
      OnUnitActiveSec = "1h";
      RandomizedDelaySec = "5min";
    };
  };
}
