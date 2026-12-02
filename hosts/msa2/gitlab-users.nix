{ config, lib, pkgs, ... }:
# Declarative GitLab ACCOUNTS + ACCESS (Phase 8) — the nextcloud-users.nix / matrix-users.nix
# contract ported to GitLab. Mesh reach lives in netbird/groups.tf (acc_gitlab.peers), account
# existence + project access live here — one PR answers both halves of the access matrix
# (new-user-onboarding.md §5, which this unit supersedes: GitLab is no longer "create the user
# in-app").
#
# GitLab's EXTRA dimension over NC/Matrix — account != access:
#   * MEMBERSHIPS: each user carries a declared list [{group|project, access}] asserted to the
#     declared level every run. ADDITIVE — undeclared memberships are left alone (pruning is a
#     human act, like deletion). Membership revocation = drop the level here AND remove by hand,
#     or block the whole account (below).
#   * one-time INSTANCE asserts (signups off, private default visibility, no personal projects,
#     Auto DevOps off, nothing sent to GitLab Inc.) — the surface where imperative GitLab quietly
#     rots between rebuilds.
#   * INSTANCE-WIDE OAUTH APPS (public/PKCE clients, e.g. the glab CLI) — asserted with a STABLE
#     uid so a from-scratch rebuild reproduces the same client_id (glab's local config stays valid).
#
#   * DECLARED GROUPS (`groups` below; the twins' group is the first, 2026-10-13): a group this
#     unit MAKES when it is missing and whose settings it asserts every run — private, and closed
#     to sharing with other groups. Every other group and every project on this instance is made
#     by hand through the API and recorded in app/gitlab/README.md's table; a project is never
#     made or moved here (GitLab's create and transfer are services, see the driver note below).
#
# Boundaries (deliberate — the verbatim NC/Matrix contract):
#   * ENSURE-EXISTS + ASSERT: creates missing users and declared groups; re-asserts email / admin
#     flag / lockdown / state / memberships / a declared group's settings every run. Nothing else.
#   * PASSWORDS ARE NEVER MANAGED. Creation sets a random throwaway + fires
#     `send_reset_password_instructions` ONCE — the human sets their own from the invite link.
#     A `bot = true` entry gets no mail at all: nobody signs in as it, so nobody holds its password.
#     No account secret ever lives in git or sops. Display name is set at creation and then
#     USER-OWNED — never re-asserted (so `root`'s "Administrator" and the existing "Daniel
#     Moron" are left untouched).
#   * NO AUTO-DELETE. Dropping a list entry does nothing; `enabled = false` flips the account to
#     `state: blocked` — the NON-destructive, reversible kill switch (mirrors NC enabled=false /
#     matrix locked). `User#destroy` deletes data and stays a deliberate human act.
#   * ADR-0013 role split: humans stay `admin = false` (app use only); box/infra admin is the
#     separate admin -> hosts:22 grant. `root` (the omnibus installer admin) is ADOPTED in place:
#     asserted admin + active, never recreated, never welcomed, email/name left untouched.
#
# Driver = `docker exec -i gitlab gitlab-rails runner -` — ZERO new credentials (the runner has
# full model access; no admin PAT, no expiry; the ~40s spawn is fine for a rarely-changing list).
# Stay on PLAIN User/Member/ApplicationSetting model calls: the Phase-5.2b lesson is that *service
# objects* flake in the rails runner while plain model code works (REST only if unavoidable —
# which would reintroduce a credential, so it is avoided here entirely).
#
# Failure posture: any instance/account/membership assert failure is FATAL (Ruby raises -> the
# runner exits non-zero -> the unit fails -> the deploy loop rolls back). The welcome mail is the
# ONLY non-fatal step — an SMTP hiccup must never quarantine a deploy. Pod down / not yet healthy
# => SKIP (converge next switch — a failed unit at switch time would trip the rollback for a
# perfectly good slow first boot; the NC/Matrix lesson).
let
  # silverbullet-sync's vaults (ADR-0092) — the one list, in the worker's own folder. Read here
  # twice, so a vault's repos are spelled nowhere in this file: the worker's account below is
  # Maintainer on both repos of every entry, and each of those repos gets a push webhook to the
  # worker's topic (the `sync pokes` block in the driver). The topic is the worker's own setting,
  # read from where it is set.
  syncSides = lib.concatMap (v: [ v.source v.twin ]) (import ../../app/silverbullet-sync/vaults.nix);
  # The twins alone, from the same list: the repos SilverBullet's own server pushes, as the
  # `silverbullet` account below.
  # Every one of them lives in the twins' group (`twinsGroup` below) or the build fails: a twin
  # made beside its vault would be pushed by that group's tokens past the worker, with nothing red.
  syncTwins =
    let twins = map (v: v.twin) (import ../../app/silverbullet-sync/vaults.nix);
    in assert lib.assertMsg (lib.all (t: lib.hasPrefix "${twinsGroup}/" t.project) twins)
      "hosts/msa2/gitlab-users.nix: a twin in app/silverbullet-sync/vaults.nix lives outside the group `${twinsGroup}` — the access tokens of the group it sits in would push its main past silverbullet-sync (ADR-0092)";
    twins;
  syncPokes = {
    url = (import ../../app/silverbullet-sync/config.nix).poke_url;
    # What the hook sends INSTEAD of GitLab's payload. A push event carries the whole push —
    # every commit's text, the names of the files it touched, its author's address — and an ntfy
    # topic keeps a message for hours, readable by every workload that reaches ntfy
    # (auth-default-access: read-write, app/ntfy/config/server.yml). The worker never reads the
    # message, so it gets one that says nothing: measured 2026-10-04 on a scratch topic, a
    # subscriber sees these 15 bytes and no more.
    body = builtins.toJSON { poke = "push"; };
    repos = map (side: { path = side.project; branch = side.branch or "main"; }) syncSides;
  };

  # This GitLab's other poke webhooks ([[poke-hooks-publish-payload]]; the ADR-0008 amendment's
  # poke): a pipeline or a push tells a mesh ntfy topic that something happened, and a subscriber
  # starts the work its timer would have started anyway. One list and one loop in the driver (the
  # `pokes` block): the project, the topic, the events, the branch — and `body`, what the hook
  # sends INSTEAD of GitLab's event, for the reason written at `syncPokes.body` above. Until
  # 2026-10-12 these sent the whole event, 2 to 15 KB a message on the topics that day. A poke
  # carries ZERO capability: its content is never read, so its address is a plain literal with
  # no key to rotate (unlike the Kestra doorbell in the driver). A new poke is an entry here,
  # never a hook made in the UI — one made by hand sends the whole event, which ntfy's front door
  # answers 413 since 2026-10-12 (app/ntfy/config/nginx.conf, the door rule; [[poke-topics-fixed-body-row]])
  # — a body here stays under its 128 bytes. The forge's own pokes are declared the same way
  # in forgebee's repo (modules/forge-users.nix, [[forge-poke-hooks-declared]]).
  pokes =
    let
      push = builtins.toJSON { poke = "push"; };
      ci = builtins.toJSON { poke = "ci"; };
      # [[hub-ci-poke]]: pipeline + job events -> msa2's ci-poke subscription, which just starts
      # the ci-stats collector; that reads back over its own read_api tokens. job_events IS wanted
      # here, in deliberate contrast to the doorbell's job_events:false: per-stage granularity
      # out-of-band is the whole point, and the ~6x delivery multiplication lands on ntfy + the
      # subscriber's 5s debounce — never inside a pipeline.
      ciPoke = project: { inherit project; url = "https://ntfy.manamesh.org/manamesh-ci-poke"; events = [ "pipeline" "job" ]; branch = null; body = ci; };
      # [[recording-pipeline-pokes]] (ADR-0038 amendment 2026-08-27): push-to-main on the
      # queue-carrying CONTENT repos -> the topic obsidianai's scanner subscribes to. Without it the
      # scanner sleeps to the next full hour. The queue lives on main; session/* pushes are noise.
      scanPoke = project: { inherit project; url = "https://ntfy.manamesh.org/obsidianai-scan"; events = [ "push" ]; branch = "main"; body = push; };
    in
    [ (ciPoke "manamesh/manamesh") (ciPoke "edgewalk/edgewalk") ]
    # ONLY the repos whose main carries recording-jobs/pending (verified 2026-08-27: the
    # -recordings twins have no queue at all), and NOT campaigns/obsidianbuddy — the morning
    # briefing's 07:00 pickup is a decision (ADR-0046 "every full hour"), not a wait to shorten.
    ++ map scanPoke [
      "campaigns/descent-into-avernus"
      "campaigns/pirate-campaign"
      "campaigns/meeting-minutes"
      "campaigns/avernus-dm-vault"
    ]
    # forgebee's repo lives on THIS GitLab — the box that hosts the forge since 2026-11-09 — so its
    # poke is this file's: it wakes the box's self-update the moment `main` moves
    # ([[forgebee-updates-itself]]). One hook, where forgepi's repo had two until the box retired
    # ([[forgepi-retired]]): no builder is told — forgebee builds its own system, and msa2 does not build it
    # ahead: it takes its packages from harmonia with every box once [[harmonia-store]] is built
    # (ADR-0102).
    ++ [
      { project = "manamesh/forgebee"; url = "https://ntfy.manamesh.org/forgebee-deploy"; events = [ "push" ]; branch = "main"; body = push; }
    ];

  # The twins' group ([[silverbullet-twins-own-group]]; ADR-0092 amended 2026-10-13): where the
  # SilverBullet twin of every vault lives. A twin is the repo a space runs code from — a
  # `space-lua` block in it runs in every member's browser — and silverbullet-sync turns code,
  # links and nested repositories away before they reach one. A push straight to a twin passes
  # that worker by, so a twin lives where only the two SilverBullet accounts write: NOT in
  # `campaigns`, whose group tokens — obsidianai's among them, readable to its agent — hold
  # Maintainer on everything in it. The group's one member is Daniel, its Owner (his membership
  # below); the two bots stay direct members of each twin, from the vault list. Named once here,
  # and `syncTwins` above holds the vault list to it.
  twinsGroup = "silverbullet-twins";

  # Groups this unit makes when missing and asserts (the `groups` block in the driver). Each is
  # private; `closed` adds the two sharing locks — no project in it can be shared with another
  # group, and no outside group can be invited into it — so the way back in for another group's
  # tokens is a setting this unit puts back at its next run. What is NOT asserted is that nobody
  # else was added as a member: memberships stay additive, as for every group here (Daniel,
  # 2026-10-13: this GitLab's users are few and trusted). The create path is plain model calls,
  # run on this instance in a rolled-back transaction first (2026-10-13, 19.4.2): a group made
  # so differed from one GitLab's own service made only in the settings set on purpose and in
  # two fields no repository-only group uses.
  groups = {
    ${twinsGroup} = { name = twinsGroup; closed = true; };
  };

  # access-level names map to Gitlab::Access in the driver (guest 10 .. owner 50).
  users = {
    # root — the omnibus installer admin (GITLAB_ROOT_PASSWORD, app/gitlab/compose.yaml).
    # ADOPTED in place: asserted admin + active, never recreated/welcomed. Email is the install
    # placeholder and is LEFT UNTOUCHED (recovery is the sops root password, not a reset mail).
    root = {
      name = null; # pre-existing; never asserted
      email = null; # null => not asserted (keep the installer placeholder)
      admin = true;
      enabled = true;
      memberships = [ ]; # an admin reaches every project already
    };
    # Daniel — personal account, ADOPTED in place (2026-06-13: it pre-existed imperatively with
    # live access — Owner of the campaigns group + Reporter on the monorepo mirror — so it is
    # adopted, not recreated). Deliberately NON-admin (the role split); box admin is hosts:22.
    # The existing username is "Daniel" — find_by_username is case-insensitive, so this adopts it.
    daniel = {
      name = "Daniel"; # only used IF ever recreated; the live account's name is user-owned
      email = "daniel@example.org";
      admin = false;
      # Exempt from the non-admin lockdown below (Daniel's call 2026-06-13): keeps personal
      # projects + top-level group creation. Friends OMIT this field, so they get the lockdown.
      # Does NOT grant admin and does not touch group-Owner rights.
      unrestricted = true;
      enabled = true;
      memberships = [
        { group = "campaigns"; access = "owner"; } # the DM owns the campaign repos
        { group = twinsGroup; access = "owner"; } # the twins' group has one member (`groups` above)
        { project = "manamesh/manamesh"; access = "reporter"; } # reads the deployed monorepo mirror
        # The box repos that live on THIS GitLab (ADR-0070 §4): a box the forge depends on cannot
        # keep its config on the forge. Maintainer, and PROJECT-level on purpose: daniel must stay
        # Reporter on the mirror (one-way by design; a `manamesh` GROUP grant would inherit
        # write access past it). Each project is created BEFORE its line merges — the DB-side
        # provisioning class, app/gitlab/README.md: the reconciler below raises on a
        # declared-but-missing project and would roll the deploy back. forgepi's repo was the
        # first (2026-08-07, id 21); its line left with the box, and the project stays, archived
        # ([[forgepi-retired]]).
        # nixci's box config (ADR-0070 §4 as revised 2026-08-08; forge-nixci-repo): the
        # CI box runs every OTHER architecture repo's gate, so its own config is the one
        # deliberate exception to nixci-gates-all — hosted here and
        # gated by msa2's untagged lane (self-gating circularity). Maintainer,
        # PROJECT-level for the one-way reason above. Project created
        # 2026-08-08 by the README's short-lived-PAT one-shot (id 23, private, ff-only
        # merges, squash default, merges need a green pipeline) — BEFORE this line
        # merges, for the same reconciler-raises reason.
        { project = "manamesh/nixci"; access = "maintainer"; }
        # forgebee's box config (ADR-0070 §4; [[beelinks-on-mesh]]): the Beelink that takes the forge
        # over from forgepi, so its config can never live on the forge either — hosted here beside
        # nixci's, gated on nixci's runner. Maintainer, PROJECT-level for the
        # one-way reason above. Project created 2026-11-09 by rails one-shot (id 30,
        # private, merges need a green pipeline, squash default), and this membership granted by the
        # same kind of one-shot at Daniel's word, before this line merged — the reconciler adopts it,
        # and raises on a declared-but-missing project.
        { project = "manamesh/forgebee"; access = "maintainer"; }
      ];
    };
    # Roberta (Robin) — first FRIEND with GitLab access (2026-06-13; mainpc only, acc_gitlab.peers).
    # Developer on exactly two campaign repos via PROJECT-level memberships — deliberately NOT a
    # `campaigns` group member, so meeting-minutes + avernus-dm-vault stay INVISIBLE (private, no
    # membership = no access). Non-admin, locked down (no `unrestricted`): no personal projects,
    # no top-level groups. The unit CREATES this account on first switch + sends the welcome invite.
    roberta = {
      name = "Roberta";
      email = "roberta@example.org";
      admin = false;
      enabled = true;
      memberships = [
        { project = "campaigns/pirate-campaign"; access = "developer"; }
        { project = "campaigns/descent-into-avernus"; access = "developer"; }
      ];
    };
    # renovate — the forge pair's RETIRED bot (ADR-0071 lane; retired 2026-08-18 with
    # the train, ADR-0073). enabled=false => state:blocked, this module's designed
    # kill switch: the account and its authored MRs stay for history, its PAT
    # (`renovate-pair-lane`, id 40) is revoked and the CI-variable copies on
    # manamesh/forgepi are deleted — [[update-one-press]]'s remnant sweep, 2026-08-22
    # (app/gitlab/README.md's DB-side table holds the receipts). Deletion stays a
    # deliberate human act; the dormant memberships are harmless on a blocked account.
    renovate = {
      name = "Renovate (forge pair)";
      email = "renovate-bot@manamesh.org";
      admin = false;
      enabled = false; # blocked — retired identity, kept for MR-history attribution
      memberships = [
        { project = "manamesh/nixci"; access = "maintainer"; }
      ];
    };
    # silverbullet-sync — the worker that keeps a vault repo and its SilverBullet twin equal
    # ([[silverbullet-sync]]; its pod is app/silverbullet-sync/). A service account nobody signs
    # in as: `bot = true` sends no welcome mail, so the random password it is created with is
    # held by no one, and its one credential is a personal access token — a DB-side object like
    # every token on this instance, minted once and recorded in app/gitlab/README.md's table,
    # its value in the pod's sops file. Maintainer, because a vault's `main` is protected and
    # takes a push from nothing less; PROJECT-level on purpose — the repos of the worker's own
    # list (`syncSides` above) and no other, never the whole `campaigns` group, which the group
    # tokens of obsidianai and the recording pipeline reach. A twin repo is created BEFORE its
    # entry lands in that list: the reconciler raises on a declared-but-missing project and
    # would roll the deploy back.
    "silverbullet-sync" = {
      name = "silverbullet-sync";
      email = "silverbullet-sync@manamesh.org";
      admin = false;
      enabled = true;
      bot = true;
      memberships =
        map (side: { project = side.project; access = "maintainer"; }) syncSides
        ++ [
          # Reporter on the monorepo mirror, so a commit the worker pushes to a vault's `main`
          # is PUBLISHED: a vault repo's pipeline is one `include:` of ci/recording-pipeline.yml
          # from this project, and GitLab resolves an include as the user who pushed
          # (docs/runbook-phase8-campaigns.md, step 5 — the campaigns bots hold the same level
          # through the group's share). Without it the pipeline of every edit that came from a
          # twin fails before any job, and the site stays as it was. What it opens: the worker's
          # token can read this mirror, the code the estate already deploys; Reporter cannot push.
          { project = "manamesh/manamesh"; access = "reporter"; }
        ];
    };
    # silverbullet — SilverBullet's own server ([[silverbullet-gitlab-route]]; its pod is
    # app/silverbullet/). A space whose folder is a clone of a twin is committed and pushed by
    # SilverBullet itself, and this is the account it pushes as (ADR-0091 decision 9): a bot
    # nobody signs in as, the `silverbullet-sync` mold above. Maintainer, because a twin's
    # `main` is protected and takes a push from nothing less — on the TWINS of the worker's
    # list (`syncTwins` above) and on nothing else: never a vault's own repo, which only the
    # sync worker carries a twin's edits into, and never the monorepo mirror, since a twin has
    # no pipeline. So a vault added to that list gives SilverBullet its access with no new
    # credential. Its one credential is a personal access token, a DB-side object minted once
    # and recorded in app/gitlab/README.md's table. Unlike the worker's account, which was made
    # by hand and adopted, the unit CREATES this one at the switch that first declares it — the
    # create path, run on this instance in a rolled-back transaction first (2026-10-05).
    silverbullet = {
      name = "silverbullet";
      email = "silverbullet@manamesh.org";
      admin = false;
      # `false` blocks the account and GitLab then refuses its token: fired on purpose for one landing on
      # 2026-10-05, when the row services_silverbullet-spaces turned red within the minute as
      # `route-refused` ([[silverbullet-route-failure-signal]]).
      enabled = true;
      bot = true;
      memberships = map (twin: { project = twin.project; access = "maintainer"; }) syncTwins;
    };
  };

  # Instance-wide OAuth applications (public/PKCE clients). The glab CLI needs a registered
  # client_id to run `glab auth login` (web) against a self-managed instance; codified here so a
  # from-scratch rebuild reproduces it with a STABLE uid — glab's local config stays valid (the
  # uid is NOT a secret for a public client). Keyed on uid (find-or-initialize). Set locally once:
  #   glab config set client_id <uid> -g --host gitlab.manamesh.org
  oauthApps = [
    {
      name = "manamesh glab CLI";
      uid = "44a591bb7a29545a3f8fcf34bd93387438bfe5cd58f007d43f2763bd0c78e69a";
      redirect_uri = "http://localhost:7171/auth/redirect";
      scopes = "openid profile read_user write_repository api";
      confidential = false; # glab is a public client (PKCE) — confidential=true => invalid_client
    }
  ];

  docker = "${pkgs.docker}/bin/docker";
in
{
  systemd.services.gitlab-users = {
    description = "Declarative GitLab accounts + access (ensure-exists + assert; passwords never managed)";
    wantedBy = [ "multi-user.target" ];
    after = [ "docker.service" "manamesh-pod-gitlab.service" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # changed list => changed unit => re-runs on switch
      # GitLab is the estate's slowest boot (compose start_period 600s; a DR rebuild reconfigures
      # + migrates for minutes). The wait loop below bounds at 1200s, so the unit timeout must
      # clear it — else systemd would kill a perfectly good slow first deploy and trip rollback.
      TimeoutStartSec = 1500;
      # The edgewalk archive webhook key (sops edgewalk_webhook_key, base64) — the ONLY secret this
      # unit consumes. It is base64 -d'd below into the project hook's URL, so GitLab and Kestra read
      # ONE sops value and can never drift apart. Rendered in services.nix ("gitlab-hooks.env").
      EnvironmentFile = config.sops.templates."gitlab-hooks.env".path;
    };
    script = ''
      # Pod disabled or down: converge on the next activation instead of failing this one.
      if [ "$(${docker} inspect -f '{{.State.Running}}' gitlab 2>/dev/null)" != true ]; then
        echo "gitlab not running; skipping (re-runs on next switch/boot)"
        exit 0
      fi
      # Wait for a HEALTHY gitlab (the compose healthcheck = `gitlab-ctl status`). Generous bound
      # so a DR rebuild's first reconfigure isn't rolled back; running-but-unhealthy after it IS
      # fatal (the runner would fail to boot anyway).
      for i in $(seq 1 240); do
        [ "$(${docker} inspect -f '{{.State.Health.Status}}' gitlab 2>/dev/null)" = healthy ] && break
        [ "$i" = 240 ] && { echo "gitlab not healthy after 1200s" >&2; exit 1; }
        sleep 5
      done
      # Container health (gitlab-ctl status) flips `healthy` once runit SUPERVISES the services —
      # BEFORE postgres actually accepts connections. The runner then dies on "could not connect to
      # server", and a gitlab-pod RESTART (e.g. a sidecar-digest bump) trips the deploy rollback
      # (2026-06-26: #299 hit exactly this — gitlab pod recreated, runner ran 17s later, DB refused).
      # Gate on a real DB round-trip; SKIP (exit 0, not fail) on the bound so a genuinely-slow boot
      # converges next switch instead of rolling back — the same posture as the health wait's intent.
      for i in $(seq 1 60); do
        ${docker} exec gitlab gitlab-psql -t -c 'SELECT 1' >/dev/null 2>&1 && break
        [ "$i" = 60 ] && { echo "gitlab DB not accepting connections after 300s; skipping (re-runs next switch)"; exit 0; }
        sleep 5
      done
      # …and a fresh DB answers `SELECT 1` long before the SCHEMA lands (the forge's
      # maiden boot, 2026-08-08: the runner raised PG::UndefinedTable on
      # application_settings — omnibus loads schema + data migrations during the first
      # reconfigure, AFTER postgres is up and AFTER health flips). On msa2 this gate
      # passes instantly in normal life; only a DR/from-scratch rebuild exercises it.
      # Poll the DEFAULT ORGANIZATION row — present only once schema + data migrations
      # are in, and the exact row the create path dereferences. SKIP on the bound.
      for i in $(seq 1 120); do
        n=$(${docker} exec gitlab gitlab-psql -t -c 'SELECT COUNT(*) FROM organizations' 2>/dev/null | tr -d '[:space:]')
        [ -n "$n" ] && [ "$n" -ge 1 ] && break
        [ "$i" = 120 ] && { echo "schema/seeds not ready after 1800s (first reconfigure still running?); skipping (re-runs next switch)"; exit 0; }
        sleep 15
      done
      # The declared list travels as a shell-escaped env var (quote-safe for any name/email) and
      # is read from ENV inside the runner — the Ruby source never embeds it.
      # The archive webhook URL. The key rides sops as base64 (Kestra's SECRET_* transport convention),
      # so decode it here — ONE value feeds both ends. Exported, NOT passed as `-e VAR=value`: a bare
      # `-e VAR` makes docker read it from THIS process's environment, keeping a URL-path secret out of
      # the msa2 process list.
      export EDGEWALK_HOOK_URL="https://kestra.manamesh.org/api/v1/executions/webhook/manamesh/edgewalk-artifacts-hook/$(printf %s "$EDGEWALK_WEBHOOK_KEY_B64" | ${pkgs.coreutils}/bin/base64 -d)"
      ${docker} exec -i \
        -e USERS_JSON=${lib.escapeShellArg (builtins.toJSON users)} \
        -e GROUPS_JSON=${lib.escapeShellArg (builtins.toJSON groups)} \
        -e OAUTH_APPS_JSON=${lib.escapeShellArg (builtins.toJSON oauthApps)} \
        -e SYNC_POKES_JSON=${lib.escapeShellArg (builtins.toJSON syncPokes)} \
        -e POKES_JSON=${lib.escapeShellArg (builtins.toJSON pokes)} \
        -e EDGEWALK_HOOK_URL \
        gitlab gitlab-rails runner - <<'RUBY'
      require "json"
      require "securerandom"

      LEVELS = {
        "guest" => Gitlab::Access::GUEST, "reporter" => Gitlab::Access::REPORTER,
        "developer" => Gitlab::Access::DEVELOPER, "maintainer" => Gitlab::Access::MAINTAINER,
        "owner" => Gitlab::Access::OWNER
      }.freeze

      USERS = JSON.parse(ENV.fetch("USERS_JSON"))
      OAUTH_APPS = JSON.parse(ENV.fetch("OAUTH_APPS_JSON"))

      # --- one-time INSTANCE asserts (idempotent; only writes on drift) ---
      s = ApplicationSetting.current
      priv = Gitlab::VisibilityLevel::PRIVATE
      want = {
        signup_enabled: false,                # friends-only: the public sign-up page stays shut
        default_project_visibility: priv,
        default_group_visibility: priv,
        default_snippet_visibility: priv,
        default_projects_limit: 0,            # new users get no personal-namespace projects
        auto_devops_enabled: false,           # explicit pipelines only (kills a manual rebuild step)
        # ADR-0047: GitLab refuses webhooks to "local" addresses by default, and the mesh
        # (100.94.0.0/16, inside CGNAT 100.64/10) counts as local — the edgewalk archive hook would be
        # silently rejected. ALLOWLIST the one destination rather than flipping
        # allow_local_requests_from_web_hooks_and_services, which would open EVERY local address to
        # every hook and integration. Default-deny plus a narrow grant — the estate's ACL posture,
        # applied inside the app. Asserted as the whole array, so this is also the declared ceiling.
        # ntfy joined 2026-08-12 ([[hub-ci-poke]] — the RFC-6598 UrlBlocker lesson, third instance):
        # the ci-poke hooks below POST there, and without this line they fail silently forever.
        outbound_local_requests_whitelist: ["kestra.manamesh.org", "ntfy.manamesh.org"],
        # Bot/lane tokens are non-expiring by Daniel's call (2026-08-11, ADR-0071
        # arming): with this true, GitLab enforces a hard 365-day ceiling ("Expiration
        # date must be before …", measured on the pair-lane PAT mint) and every lane
        # credential becomes an annual re-mint chore. Rotation stays a deliberate act,
        # recorded per token in app/gitlab/README.md's DB-side table. Asserted so a
        # from-scratch rebuild cannot quietly re-cap the mints. Flipped live via the
        # admin API the same day; this line makes it survive.
        require_personal_access_token_expiry: false,
        # GitLab Inc. hears nothing from this GitLab: the estate admits no third party that no
        # ADR named ([[gitlab-sends-no-usage-data]]). app/gitlab/compose.yaml's
        # `usage_ping_enabled = false` stops Service Ping's weekly report from being SENT; these
        # three are what it leaves on, each a setting in GitLab's database with no gitlab.rb line
        # in 19.6 (the docs' `gitlab_rails['usage_ping_generation_enabled']` is read by nothing):
        #   version_check_enabled — a daily call to version.gitlab.com asking for the newest
        #     release (32 in the 31 days of logs to 2026-12-02); the press moves GitLab, never
        #     that answer.
        #   usage_ping_generation_enabled — the report's weekly BUILD, which runs even when
        #     nothing sends it.
        #   gitlab_product_usage_data_enabled — an event to events.gitlab.net for every push,
        #     pipeline and build, 645 on 2026-12-01. A GITLAB_PRODUCT_USAGE_DATA_ENABLED in the
        #     rails env would override it; none is set.
        # How to read it back: app/gitlab/README.md.
        version_check_enabled: false,
        usage_ping_generation_enabled: false,
        gitlab_product_usage_data_enabled: false
      }
      drift = want.reject { |k, v| s.public_send(k) == v }
      if drift.empty?
        puts "instance settings already converged"
      else
        drift.each { |k, v| s.public_send("#{k}=", v) }
        s.save!
        # save! alone leaves GitLab's settings cache stale, and Sidekiq serving the old values:
        # the forge measured it on 2026-08-09 (forgebee's modules/forge-users.nix). Expired
        # here too, so a setting this writes takes hold without a restart.
        Gitlab::CurrentSettings.expire_current_application_settings
        puts "instance settings asserted: #{drift.keys.join(", ")} (settings cache expired)"
      end

      # --- edgewalk archive webhook (ADR-0047): pipeline events -> the Kestra doorbell flow ---
      # Matched on the URL PREFIX (everything before the key), so rotating the sops key UPDATES this
      # hook in place instead of leaving a stale duplicate POSTing with a dead key.
      hook_url = ENV.fetch("EDGEWALK_HOOK_URL", "")
      raise "EDGEWALK_HOOK_URL missing (gitlab-hooks.env not rendered?)" if hook_url.empty?
      hook_prefix = hook_url.sub(%r{/[^/]*\z}, "/")
      proj = Project.find_by_full_path("edgewalk/edgewalk")
      if proj.nil?
        # NOT fatal: this reconciler is the estate's, and edgewalk is Daniel's own project — it may
        # legitimately not exist yet on a from-scratch rebuild. Converges on the next switch.
        puts "edgewalk/edgewalk not found; skipping webhook assert"
      else
        hook = proj.hooks.find { |h| h.url.to_s.start_with?(hook_prefix) } || proj.hooks.new
        want_hook = {
          url: hook_url,
          pipeline_events: true,          # the ONLY event this needs; everything else stays off
          push_events: false,             # (a hook defaults to push_events: true — assert it OFF)
          tag_push_events: false,
          merge_requests_events: false,
          issues_events: false,
          confidential_issues_events: false,
          note_events: false,
          job_events: false,              # per-JOB events would multiply deliveries ~6x per pipeline
          wiki_page_events: false,
          deployment_events: false,
          releases_events: false,
          enable_ssl_verification: true   # real ACME cert on kestra-nginx; never disable this
        }
        drift_hook = want_hook.reject { |k, v| hook.persisted? && hook.public_send(k) == v }
        if drift_hook.empty?
          puts "edgewalk pipeline webhook already converged"
        else
          drift_hook.each { |k, v| hook.public_send("#{k}=", v) }
          hook.save!
          # NEVER print hook.url — it carries the webhook key.
          puts "edgewalk pipeline webhook asserted: #{drift_hook.keys.join(", ")}"
        end
        # A hook GitLab auto-disabled (repeated non-2xx) stays disabled until cleared, and would
        # silently never fire again. Re-arm it here so a transient Kestra outage self-heals on the
        # next switch — this is why the doorbell flow answers 200 to every delivery.
        if hook.persisted? && (hook.recent_failures.to_i > 0 || !hook.disabled_until.nil?)
          hook.update!(recent_failures: 0, disabled_until: nil)
          puts "edgewalk pipeline webhook re-armed (was backing off after delivery failures)"
        end
      end

      # --- poke webhooks: ensure-exists + assert (the `pokes` list in nix: ci-poke, enqueue-poke
      #     and forgebee's; forgebee's own driver runs the same loop for the forge's) ---
      # Found by ADDRESS, so a hook made by hand is adopted in place and never doubled. Every
      # event flag is asserted, the ones a poke must NOT have included (a hook defaults to
      # push_events: true). custom_webhook_template makes the message EMPTY of the event, not
      # merely unread. The address is a plain topic with no key in it, so naming the topic in the
      # log is safe — unlike the doorbell's above.
      POKE_EVENTS = %w[push tag_push merge_requests issues confidential_issues note wiki_page
                       pipeline job deployment releases].freeze
      JSON.parse(ENV.fetch("POKES_JSON")).each do |poke|
        label = "#{poke["project"]} -> #{poke["url"].split("/").last}"
        proj = Project.find_by_full_path(poke["project"])
        if proj.nil?
          # Doorbell posture: a from-scratch rebuild may not have the project yet (the mirror
          # push creates manamesh/manamesh). Converges on a later switch.
          puts "#{label}: project not found; skipping poke webhook assert"
          next
        end
        hook = proj.hooks.find { |h| h.url.to_s == poke["url"] } || proj.hooks.new
        want_hook = {
          url: poke["url"],
          custom_webhook_template: poke["body"],
          enable_ssl_verification: true   # real ACME wildcard on ntfy-nginx; never disable this
        }
        want_hook[:push_events_branch_filter] = poke["branch"] if poke["branch"]
        POKE_EVENTS.each { |e| want_hook[:"#{e}_events"] = poke["events"].include?(e) }
        drift_hook = want_hook.reject { |k, v| hook.persisted? && hook.public_send(k) == v }
        if drift_hook.empty?
          puts "#{label}: poke webhook already converged"
        else
          drift_hook.each { |k, v| hook.public_send("#{k}=", v) }
          hook.save!
          puts "#{label}: poke webhook asserted: #{drift_hook.keys.join(", ")}"
        end
        # Re-arm an auto-disabled hook on switch (the doorbell precedent). Between switches the
        # auto-disable gap stays NAMED, not covered — shared with deploy-event-poke — and a hook's
        # own alert_status is not the signal: it was measured to stay green through dropped
        # deliveries ([[deploy-event-poke]] 2026-08-16). The enqueue chain watches ITSELF instead:
        # recording-stats compares a queued job-file's landing time with what the subscriber heard.
        if hook.persisted? && (hook.recent_failures.to_i > 0 || !hook.disabled_until.nil?)
          hook.update!(recent_failures: 0, disabled_until: nil)
          puts "#{label}: poke webhook re-armed (was backing off after delivery failures)"
        end
      end

      # --- sync pokes ([[silverbullet-sync]], ADR-0092 decision 2): a push to a vault's repo or
      #     to its SilverBullet twin -> the topic the silverbullet-sync worker holds open. ---
      # The repos, their branch, the topic and the body all arrive from nix (SYNC_POKES_JSON: the
      # worker's own list of vaults and its own setting), so nothing of a vault is spelled here.
      # The enqueue-poke's posture — the subscriber never reads the message — with one thing
      # more: custom_webhook_template makes the message EMPTY of the push, not merely unread.
      # A push the worker never hears is its own row's red (the hourly look counts it): a hook's
      # alert_status is not the signal here either.
      SYNC_POKES = JSON.parse(ENV.fetch("SYNC_POKES_JSON"))
      SYNC_POKES["repos"].each do |repo|
        path = repo["path"]
        proj = Project.find_by_full_path(path)
        if proj.nil?
          puts "#{path} not found; skipping sync-poke webhook assert"
          next
        end
        hook = proj.hooks.find { |h| h.url.to_s == SYNC_POKES["url"] } || proj.hooks.new
        sync_want = {
          url: SYNC_POKES["url"],
          push_events: true,
          push_events_branch_filter: repo["branch"],   # the vault lives on one branch; ai/conflict-* is noise
          custom_webhook_template: SYNC_POKES["body"],
          pipeline_events: false,
          job_events: false,
          tag_push_events: false,
          merge_requests_events: false,
          issues_events: false,
          confidential_issues_events: false,
          note_events: false,
          wiki_page_events: false,
          deployment_events: false,
          releases_events: false,
          enable_ssl_verification: true   # real ACME wildcard on ntfy-nginx; never disable this
        }
        sync_drift = sync_want.reject { |k, v| hook.persisted? && hook.public_send(k) == v }
        if sync_drift.empty?
          puts "#{path} sync-poke webhook already converged"
        else
          sync_drift.each { |k, v| hook.public_send("#{k}=", v) }
          hook.save!
          puts "#{path} sync-poke webhook asserted: #{sync_drift.keys.join(", ")}"
        end
        # Re-arm on switch (the doorbell precedent).
        if hook.persisted? && (hook.recent_failures.to_i > 0 || !hook.disabled_until.nil?)
          hook.update!(recent_failures: 0, disabled_until: nil)
          puts "#{path} sync-poke webhook re-armed (was backing off after delivery failures)"
        end
      end

      # --- instance-wide OAuth applications (public/PKCE clients; e.g. the glab CLI) ---
      OAUTH_APPS.each do |a|
        app = Doorkeeper::Application.find_or_initialize_by(uid: a["uid"])  # stable uid => stable client_id
        app.name         = a["name"]
        app.redirect_uri = a["redirect_uri"]
        app.scopes       = a["scopes"]
        app.confidential = a["confidential"]
        app.owner = nil if app.respond_to?(:owner=)                                                                  # instance-wide
        app.organization_id = Organizations::Organization.default_organization.id if app.respond_to?(:organization_id=) # GitLab 19: NOT NULL
        if app.new_record? || app.changed?
          app.save!
          puts "oauth app asserted: #{a["name"]}"
        end
      end

      # --- GROUPS: ensure-exists + assert (the `groups` list in nix) ---
      # BEFORE the accounts: a membership below names a group, and raises on one that is not
      # there. Plain model calls, as everywhere in this driver: what Groups::CreateService does
      # beyond them for a top-level group is the creator's membership (declared, below), an
      # audit entry, default integrations (this instance has none) and a seeding of work-item
      # defaults that a repository-only group does not use. A path a USER already holds —
      # `silverbullet` is the bot's — fails validation, and that is fatal like every assert here.
      JSON.parse(ENV.fetch("GROUPS_JSON")).each do |path, g|
        group = Group.find_by_full_path(path)
        if group.nil?
          group = Group.new(name: g["name"], path: path, visibility_level: priv,
                            organization: Organizations::Organization.default_organization)
          group.build_namespace_settings
          group.save!
          puts "+ group #{path}: created"
        end
        raise "declared group #{path} is not a top-level group" unless group.parent_id.nil?
        want_group = { visibility_level: priv }
        want_group[:share_with_group_lock] = true if g["closed"]
        drift_group = want_group.reject { |k, v| group.public_send(k) == v }
        unless drift_group.empty?
          drift_group.each { |k, v| group.public_send("#{k}=", v) }
          group.save!
        end
        settings = group.namespace_settings || group.build_namespace_settings
        if g["closed"] && !settings.prevent_sharing_groups_outside_hierarchy
          settings.prevent_sharing_groups_outside_hierarchy = true
          settings.save!
          drift_group[:prevent_sharing_groups_outside_hierarchy] = true
        end
        if drift_group.empty?
          puts "group #{path} already converged"
        else
          puts "group #{path} asserted: #{drift_group.keys.join(", ")}"
        end
      end

      # --- ACCOUNTS: ensure-exists + assert ---
      USERS.each do |uid, u|
        user = User.find_by_username(uid)   # case-insensitive: adopts a differently-cased name
        if user.nil?
          # CREATE path — future friends only (root + daniel already exist, so it did NOT run on
          # the first deploy). Verified end-to-end via a transaction-rollback probe (2026-06-13).
          puts "+ #{uid}: creating (throwaway password; the reset-password invite sets the real one)"
          user = User.new(username: uid, email: u["email"], name: (u["name"] || uid),
                          password: SecureRandom.hex(32))
          # GitLab 19 (Organizations): the personal namespace must be assigned before save, or
          # plain User.new+save! raises "Namespace can't be blank" (verified). Default org = id 1.
          user.assign_personal_namespace(Organizations::Organization.default_organization)
          user.skip_confirmation!            # the invite link is the welcome; mark the email confirmed
          user.save!
          created = true
        else
          puts "~ #{uid} exists (asserting)"
          created = false
        end

        # email — only when declared (root keeps its installer placeholder) and only on drift
        if u["email"] && user.email != u["email"]
          user.skip_reconfirmation!
          user.email = u["email"]
          user.save!
        end

        # admin flag (the ADR-0013 role split)
        if user.admin? != u["admin"]
          user.admin = u["admin"]
          user.save!
        end

        # non-admin lockdown: no personal projects, no new top-level groups. Skipped for admins
        # and for `unrestricted` users (daniel). It touches ONLY personal-namespace project
        # creation + top-level group creation — never group-Owner rights (verified live).
        if !u["admin"] && !u["unrestricted"] && (user.projects_limit != 0 || user.can_create_group != false)
          user.projects_limit = 0
          user.can_create_group = false
          user.save!
        end

        # enabled => state. `block` is the declarative KILL SWITCH (reversible); DELETION stays a
        # deliberate human act.
        if u["enabled"]
          user.activate if user.blocked?
        else
          user.block unless user.blocked?
        end

        # memberships — account != access. Asserted to the declared level; ADDITIVE (undeclared
        # memberships left alone — pruning is a human act).
        (u["memberships"] || []).each do |e|
          path = e["project"] || e["group"]
          level = LEVELS.fetch(e["access"])
          src = e["project"] ? Project.find_by_full_path(e["project"]) : Group.find_by_full_path(e["group"])
          raise "membership source not found: #{path}" if src.nil?
          m = src.members.find_or_initialize_by(user_id: user.id)
          if m.access_level != level
            m.access_level = level
            m.save!
            puts "  membership: #{uid} -> #{path} = #{e["access"]}"
          end
        end

        # welcome invite (set-your-own-password mail) — CREATE only, and NON-fatal. Never for a
        # `bot`: nobody signs in as it, and a reset link mailed to an address no one reads would
        # be the one way anyone could.
        if created && u["bot"]
          puts "  #{uid} is a bot: no welcome mail, and its password is held by no one"
        elsif created
          begin
            user.send_reset_password_instructions
            puts "  welcome mail sent to #{uid}"
          rescue => e
            warn "WARN: welcome mail for #{uid} failed (#{e.class}: #{e.message}) — resend by hand"
          end
        end
      end

      puts "declared users converged"
      RUBY
    '';
  };
}
