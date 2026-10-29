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
#   * ONE THING FOLLOWS THE DECLARATION ALL THE SAME: A REPOSITORY THAT MOVED. A space whose `sync` names the
#     address its repository had (`formerly`) has its Git sync moved to the declared one by the Dashboard's own
#     check and apply, and it is that apply which rewrites the clone's origin — the only way the origin may
#     change: SilverBullet keeps a fingerprint of a connection and refuses to sync a clone whose address was
#     changed behind it (ADR-0091 amended 2026-10-13; app/silverbullet/README.md, "When a twin moves"). The
#     line is for one landing and leaves when the move has landed; without it a clone at any address but the
#     declared one is a FAIL, as before. Research's space carried it for one landing on 2026-10-13, when its
#     twin moved to the twins' group ([[silverbullet-twins-own-group]]).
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
  vaultOf = vault:
    let found = lib.filter (v: v.name == vault) syncVaults;
    in if found == [ ] then
      throw "hosts/msa2/silverbullet-users.nix: a space names the vault `${vault}`, and app/silverbullet-sync/vaults.nix has none of that name"
    else lib.head found;
  twinOf = vault: (vaultOf vault).twin;

  # The spaces. `binding` is SilverBullet's own word for where a space answers: `prefix` on the primary name,
  # or `host`, a name of its own — upstream's hardened profile, and ADR-0091 decision 5 for every space but the
  # first. `members` are accounts from `users` above. A space with `sync` is kept equal with its vault's twin
  # by SilverBullet's own Git sync: `folder` is where its clone lives under the data folder, and
  # `pullIntervalSecs` is how often SilverBullet looks at the repo by itself — hourly: its own look is the
  # safety net, never the way a push is meant to arrive (Daniel, 2026-09-29: "I prefer to react instead of
  # poll at an intervall."). What tells it is the `silverbullet-spaces` unit at the foot of this file.
  # `formerly`, beside them for the one landing that moves a repository, is the address the space's clone
  # was made from (the boundary above).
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
        sync =
          assert lib.assertMsg (!(s.sync ? formerly) || s.sync.formerly != (twinOf s.sync.vault).url)
            "hosts/msa2/silverbullet-users.nix: the space `${name}` names its repository's present address as the former one";
          {
            inherit (s.sync) vault pullIntervalSecs;
            url = (twinOf s.sync.vault).url;
            branch = (twinOf s.sync.vault).branch or "main";
          } // lib.optionalAttrs (s.sync ? formerly) { inherit (s.sync) formerly; };
      })
    spaces;

  # Which space shows which vault, for whoever links into one (modules/silverbullet-vault-spaces.nix —
  # obsidianai's answers): each synced space on a hostname of its own, by the address of its vault's own
  # repo, with the folder of that repo that is the space's root. Derived here, so a space's hostname is
  # typed once: in `spaces` above.
  vaultSpaces = lib.listToAttrs (lib.concatMap
    (s: lib.optional (s ? sync && s.binding ? host) (
      lib.nameValuePair (vaultOf s.sync.vault).source.url {
        url = "https://${s.binding.host}";
        subdir = (vaultOf s.sync.vault).source.subdir or "";
      }))
    (lib.attrValues spaces));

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
    # `|| addr=""`: a pod that is down has no sidecar to inspect, and docker's failure must reach the
    # DEFER below — under the unit's errexit a bare assignment ended the run before it (estate-lib's errexit-lint.py)
    addr=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' silverbullet-sidecar 2>/dev/null) || addr=""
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

  # ---- the spaces that are kept equal with a repository, watched (ADR-0091 decision 10) ----------------
  #
  # SilverBullet does not know that its repository has moved until it fetches, and by itself it fetches
  # once an hour. silverbullet-sync pushes the twin whenever Obsidian or obsidianai wrote the vault, and
  # nothing of that worker reaches SilverBullet — no account, no token, no mesh route (Daniel, 2026-10-05:
  # "host as recommended provided the isolation remains as described."). So msa2 itself looks: the
  # `silverbullet-spaces` unit asks GitLab where the twin stands — from inside the server's seat, with the
  # server's own credential — compares that with the space's repository, reads the space's own sync status
  # from the Dashboard as the administrator, and when the two differ or the status says error calls the
  # Dashboard's own sync, which waits and says what it did ([[silverbullet-sync-failed-after-start]]: a
  # start before the pod has its interface leaves that status in error, the space level). What the look
  # finds is the space's failure signal, the Gatus row `services_silverbullet-spaces`. The gate runs the
  # script whole against the server the recipe ships on every pipeline (checks.silverbullet-image).
  #
  # WHEN: every five minutes, the row's heartbeat and the fallback — and at once when silverbullet-sync has
  # finished a pass that did something, through a path unit on the file the worker appends a line to
  # (`records/<vault>.jsonl` under its state folder, which is on msa2's own disk). THE FILE IS NEVER READ:
  # the unit learns from it only that it is time to look, and everything it then acts on it asks for
  # itself (recording-ingest's poke, hosts/msa2/recording-ingest.nix). A worker that wrote the file a
  # thousand times would get a thousand looks, and no say in what any of them does.
  #
  # The path units are ordinary ones (the cert-reload shape in services.nix): the file is on the root
  # disk, behind no mount, so nothing orders them after the mesh and no cycle can close.
  synced = lib.filterAttrs (_: s: s ? sync) rendered;
  watchBundle = pkgs.writeText "silverbullet-spaces.json" (builtins.toJSON {
    # the look asks the declared address and no other: a former one is the accounts unit's alone
    spaces = lib.mapAttrs (_: s: { inherit (s) folder; sync = removeAttrs s.sync [ "formerly" ]; }) synced;
    seat = [ "docker" "exec" "silverbullet-app" ];
    password_file = config.sops.secrets.silverbullet_admin_password.path;
    state_file = "/run/silverbullet-spaces/state.json";
  });
  watchScript = ./silverbullet-users/watch.py;
  # the worker's state folder as msa2 holds it (tmpfiles in services.nix; the pod binds it as /data)
  recordOf = vault: "/var/lib/silverbullet-sync/records/${vault}.jsonl";
  pi = "100.94.182.150"; # the Pi's Gatus on wt0:8080, by address (the reporters' shape)
in
{
  imports = [ ../../modules/silverbullet-vault-spaces.nix ];
  manamesh.silverbullet.vaultSpaces = vaultSpaces;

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

  systemd.services.silverbullet-spaces = {
    description = "SilverBullet's synced spaces: level with their repositories? tell SilverBullet, tell Gatus (ADR-0091)";
    after = [ "network-online.target" "manamesh-pod-silverbullet.service" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.docker pkgs.curl pkgs.jq pkgs.python3 pkgs.coreutils ];
    serviceConfig = {
      Type = "oneshot";
      # a look takes seconds; one that tells SilverBullet to sync waits for it, and the server ends each
      # git command of a sync after a minute
      TimeoutStartSec = 900;
      # since when each space has not been level: kept between looks, gone with a reboot — after which
      # every condition's twenty minutes start again
      RuntimeDirectory = "silverbullet-spaces";
      RuntimeDirectoryPreserve = true;
    };
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # `|| addr=""`, as in `run` above: the stopped pod's failure must reach the unread line below
      addr=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' silverbullet-sidecar 2>/dev/null) || addr=""
      if [ "$(docker inspect -f '{{.State.Running}}' silverbullet-app 2>/dev/null)" != true ] || [ -z "$addr" ]; then
        # The backup job stops the pod nightly, and every landing that changes it restarts it. A pod that
        # is down is `services_silverbullet`'s to report; this row is pushed nothing, and its heartbeat
        # is the bound on how long that may last.
        echo "unread: silverbullet-app is not running — nothing pushed"
        exit 0
      fi
      # The exit status is read, not just the output (the gpu-hold-reporter rule): a look that crashes
      # must never push green, and neither must one whose last line is none of its three.
      if out="$(jq --arg address "$addr" '. + {address: $address}' ${watchBundle} | python3 ${watchScript})"; then
        last="$(printf '%s\n' "$out" | tail -n 1)"
      else
        last="red checker-crashed"
      fi
      printf '%s\n' "$out"
      case "$last" in
        green) ok=true; err="" ;;
        "red "*) ok=false; err="''${last#red }" ;;
        "unread "*) echo "nothing pushed: $last"; exit 0 ;;
        *) ok=false; err="checker-said-nothing" ;;
      esac
      # Best-effort, the reporters' shape: a push that fails is caught by the row's heartbeat, so curl's
      # errors are swallowed and this unit never fails for them.
      curl -fsS -m 10 -X POST -G -H "Authorization: Bearer $tok" \
        --data-urlencode "success=$ok" --data-urlencode "error=$err" \
        "http://${pi}:8080/api/v1/endpoints/services_silverbullet-spaces/external" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.silverbullet-spaces = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "3min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };

  # One watch for every synced space's vault: the worker appends a line to that vault's record after each
  # pass that did or found something, and closing the file is what starts the look. A path unit reads
  # `active (waiting)` whether or not it can ever fire, so this one was fired on purpose after it landed
  # ([[silverbullet-research-space]]'s Log).
  systemd.paths.silverbullet-spaces = {
    description = "Look at SilverBullet's synced spaces the moment silverbullet-sync has written a pass";
    wantedBy = [ "multi-user.target" ];
    pathConfig = {
      PathChanged = lib.mapAttrsToList (_: s: recordOf s.sync.vault) synced;
      Unit = "silverbullet-spaces.service";
    };
  };
}
