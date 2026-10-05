{ config, lib, pkgs, ... }:
# SilverBullet's accounts and spaces, declared (ADR-0091; app/silverbullet/, [[silverbullet-sso]],
# [[silverbullet-research-space]]) — the users contract of hosts/msa2/nextcloud-users.nix carried over. Mesh
# reach is acc_silverbullet (netbird/groups.tf), the right to sign in is the Authentik group `silverbullet`
# (app/authentik/blueprints/60-silverbullet.yaml), and the account here — a new writer is all three, in one MR.
#
# Boundaries (the part that keeps this sane):
#   * ENSURE-EXISTS + ASSERT: creates a missing account, converges `disabled` from `enabled`; creates a missing
#     space, connects its Git sync, and converges each space's members to its declared, enabled accounts, each
#     a writer. Nothing else is written.
#   * NO PASSWORDS: every account signs in through Authentik — its first sign-in binds it to the Authentik
#     account whose address it expects, for good (SilverBullet 2.11.1 compares the part before the @ case for
#     case, so `email` is written exactly as in app/authentik/blueprints/50-accounts.yaml). `admin` — made by the
#     pod's setup seat, for recovery and for this check — is the only account with a password.
#   * NOTHING IS DELETED: `enabled = false` turns an account off, which also ends its SilverBullet sessions (7
#     days by default) — turning someone off at Authentik alone does not.
#   * AN ACCOUNT OR A SPACE NO ENTRY DECLARES FAILS THE RUN, one made in the Dashboard included: SilverBullet's
#     write access runs code in the other members' browsers, so who holds it, and where, is declared.
#   * A SPACE'S HOSTNAME AND FOLDER ARE NEVER REWRITTEN: one that differs from its entry is a FAIL. Which name
#     leads to which pages is decided here, by a person, and a wrong one is not something to converge.
#   * A SYNCED SPACE'S FOLDER IS A CLONE THIS UNIT MAKES, inside the server's seat (`docker exec`): git there
#     has the GitLab token and Git LFS, and neither leaves the seat (ADR-0091 decisions 8 and 9). SilverBullet
#     never clones; it adopts the clone it finds. A folder that is already there is asserted and never changed.
#
# WHEN: at every switch that changes it (RemainAfterExit), at boot, and hourly on its own twin — drift made in
# the Dashboard is only caught by asking again. Ordering after the pod, never `wants` it: the backup job stops
# the pod nightly (modules/backup-jobs.nix), and a pod that does not answer is a DEFER. So is a repository
# whose server is away when a space's folder is first cloned — the one moment this unit needs GitLab.
#
# FAILURE POSTURE: a FAIL fails the unit -> hosts_msa2 reds and pages; at a live switch it fails activation and
# the deploy loop rolls the generation back — safe for a declaration (the authentik-declarations posture). The
# script's header lists every verdict; the forge gate fires them on seeded inputs (`silverbullet-users`), and
# the script was run whole against the pod's own image in a rig before it landed (app/silverbullet/README.md,
# "Trying the image without docker").
let
  users = {
    # Daniel — the first writer; the address his Authentik account carries (50-accounts.yaml).
    daniel = {
      fullName = "Daniel";
      email = "daniel@example.org";
      enabled = true;
    };
  };

  # The vaults silverbullet-sync keeps equal with a twin repo — the one list, app/silverbullet-sync/vaults.nix,
  # read through the worker's own settings, where a repo's path on GitLab becomes its address. A synced space
  # names its vault and its repository is that vault's twin: nothing here spells a repo.
  syncVaults = (import ../../app/silverbullet-sync/config.nix).vaults;
  twinOf = vault:
    let found = lib.filter (v: v.name == vault) syncVaults;
    in if found == [ ] then
      throw "hosts/msa2/silverbullet-users.nix: a space names the vault `${vault}`, and app/silverbullet-sync/vaults.nix has none of that name"
    else (lib.head found).twin;

  # The spaces. `binding` is SilverBullet's own word for where a space answers: `prefix` on the primary name,
  # or `host`, a name of its own — upstream's hardened profile, and ADR-0091 decision 5 for every space but the
  # first. `members` are accounts from `users` above. A space with `sync` is kept equal with its vault's twin
  # by SilverBullet's own Git sync: `folder` is where its clone lives under the data folder, and
  # `pullIntervalSecs` is how often SilverBullet looks at the repo by itself — hourly: its own look is the
  # safety net, never the way a push is meant to arrive (Daniel, 2026-09-29: "I prefer to react instead of
  # poll at an intervall.").
  spaces = {
    # Notes — the space the setup seat made at the first start, at / of silverbullet.manamesh.org. It also
    # answers on every hostname no space is bound to (2.11.1, multi/registry.rs), which is why the check asks
    # each declared name which space answers there.
    Notes = {
      binding = { prefix = ""; };
      members = [ "daniel" ];
    };
    # Research DE — the vault's notes as a space, the proof before every obsidianai vault gets the same
    # ([[research-silverbullet]]; Daniel, 2026-09-29: "lets go with sb-research.manamesh.org", "only me for
    # now"). Its name on the mesh is netbird/dns.tf's record, and app/silverbullet/config/nginx.conf answers it.
    "Research DE" = {
      binding = { host = "sb-research.manamesh.org"; };
      members = [ "daniel" ];
      folder = "spaces/research-de";
      sync = { vault = "research-de"; pullIntervalSecs = 3600; };
    };
  };

  rendered = lib.mapAttrs
    (name: s:
      assert lib.assertMsg (lib.all (m: users ? ${m}) s.members)
        "hosts/msa2/silverbullet-users.nix: the space `${name}` lists a member that is no account in `users`";
      removeAttrs s [ "sync" ] // lib.optionalAttrs (s ? sync) {
        sync = {
          url = (twinOf s.sync.vault).url;
          branch = (twinOf s.sync.vault).branch or "main";
          inherit (s.sync) pullIntervalSecs;
        };
      })
    spaces;

  bundle = pkgs.writeText "silverbullet-users.json" (builtins.toJSON {
    inherit users;
    spaces = rendered;
    # the setup seat writes these into authentication.json (app/silverbullet/compose.yaml) — the same values
    provider_id = "f48b0d4c-10ed-4dc8-a335-a98c36587632";
    issuer = "https://auth.manamesh.org/application/o/silverbullet/";
    password_file = config.sops.secrets.silverbullet_admin_password.path;
    # how a program is run inside the server's seat: its user, its git, its environment
    seat = [ "docker" "exec" "silverbullet-app" ];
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
  # the pod's three minutes to answer, a first clone with its LFS files, and SilverBullet's own connection
  # check, which it allows ten minutes (2.11.1, multi/git_connection.rs) — a run that needs none of them takes
  # seconds
  timeout = 1200;
in
{
  systemd.services.silverbullet-users = common // {
    description = "SilverBullet's accounts and spaces: create the declared, assert that no other exists (ADR-0091)";
    wantedBy = [ "multi-user.target" ];
    restartTriggers = [ bundle script ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # a changed declaration => a changed unit => re-runs at switch
      TimeoutStartSec = timeout;
    };
  };

  systemd.services.silverbullet-users-hourly = common // {
    description = "SilverBullet's accounts and spaces, asked again (hourly twin of silverbullet-users)";
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = timeout;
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
