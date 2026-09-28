# 90. Authentik: one sign-in for the estate's apps, behind two doors, and no GitLab ever

- Status: Accepted — decided by Daniel across the design sessions of 2026-09-27 (Authentik chosen in
  [[investigate-oidc]], its shape answered fork by fork in [[authentik-setup]]'s Log) and his go on the
  build the same day (*"1. ok 2. ok 3. 30d   you can begin"*); the build is session 2 of
  [[authentik-sign-in]].
- Date: 2026-09-27
- Deciders: Daniel
- Amended: 2026-09-27 — **people are declared on the estate's users contract, and only declared accounts
  may exist** (Daniel, session 3 of [[authentik-sign-in]]: *"1. ok"*, *"3. ok"*). Each person is two
  entries in `app/authentik/blueprints/50-accounts.yaml`: one sets the display name once, the other sets
  the email and whether the account is active again on every run; a password is never declared and
  nothing is deleted — `is_active: false` turns an account off (`hosts/msa2/nextcloud-users.nix`, carried
  over). The declarations check (decision 6) reds any account no blueprint declares, one made by hand in
  the admin UI included, because an account here opens every app that trusts Authentik — a departure
  from the users contract elsewhere, which leaves undeclared accounts alone. The check's key and account
  verdicts are pure and fire on seeded inputs in the forge gate on every pipeline.
- Amended: 2026-09-27 — **the seats carry a user name** (decision 7). uid 1600 has none inside the image,
  and the way in without a key — `ak create_recovery_key` — stamps the key with its caller's name
  (`getpass.getuser()`), so the break-glass failed the first time it was run, before making anything. Both
  seats get `USER=authentik`, and the declarations check asserts every run that the break-glass can name
  its caller: a way in nobody uses until it is needed is otherwise found broken on that day.
- Amended: 2026-09-28 — **the instance's base URL names the people's door** (decisions 3 and 6; session 4
  of [[authentik-sign-in]]). A restart had filled the unset setting from the embedded outpost's host, the
  admin door, which people cannot reach (measured 2026-09-28). Nothing reads it at 2026.8.3, but upstream
  will require it, and a release that builds links from it — a reset mail's, an app's issuer — must find
  `https://auth.manamesh.org`; the declarations check converges and asserts it every run.
- Amended: 2026-09-28 — **the press moves Authentik to its next release line itself** (decision 8; session 4
  of [[authentik-sign-in]], [[press-release-lines]]). From the newest patch of the current line only, to the
  smallest line listed above it, one step per press; a target labelled as a pre-release or older than the
  running version is never taken; the receipt names the move `line hop <from> → <to>`. The rule lives in the
  press's walker beside nextcloud's (ADR-0075's path-ruled services).
- Amended: 2026-09-28 — **Authentik mails through Mailgun, reset links and nothing else** (decisions 5, 7
  and 10; session 5 of [[authentik-sign-in]], Daniel: *"all as recommended."*). Both seats carry Mailgun
  EU's settings as `authentik@mg.manamesh.org` — a dedicated credential, revocable alone, the estate's
  mail shape — the pod's one way out on purpose. The notices Authentik mails its administrators would
  leave the same way: upstream's rules name no recipient at 2026.8.3 (its blueprint writes a renamed
  field — measured), and a release that fixes that would mail akadmin's bootstrap address, so the
  declarations check keeps akadmin's address empty. The check's hourly run also logs in to Mailgun with
  the worker's own settings, no mail sent, and fails when it cannot: a reset is asked for on the day
  someone needs it, and a dead credential would otherwise be found by the person locked out (decision 7's
  break-glass reason). Never at a switch or at boot, where an SMTP hiccup would roll a landing back.
- Amended: 2026-09-28 — **a forgotten password resets by mail, and the phone code before the new password**
  (decisions 4 and 5; session 5 of [[authentik-sign-in]], Daniel: *"all as recommended."*). The reset runs
  at the people's door only: name or address → a mail with a link, valid 30 minutes and spent by its
  confirm click → the phone code, refusing a person with none on record → a new password → signed in. The
  mail alone resets nothing, nor does the phone. A name nobody holds is told the mail was sent and nothing
  is sent; akadmin and a turned-off account are refused before any mail — which tells a mesh visitor that
  the name exists, a departure from the usual never-reveal rule, accepted rather than rewriting the flow's
  context from inside a policy. A password set by the reset or by a link now ends every other session the
  person holds (upstream's login keeps them unless told — measured), so a lost phone's session ends with the
  new link. The declarations check asserts the reset's order, unskippable, every run; the flow walk walks
  it with the mail captured in its own process.
- Amended: 2026-09-28 — **every version move is walked, and the press waits for the walk** (decisions 8 and 10;
  session 6 of [[authentik-sign-in]]; Daniel: *"1. both 2. ok 3. yes, free to reboot 4. authentik-sign-in"*).
  The flow walk runs on msa2 whenever the pod comes up on something new — at boot, where the press's version
  moves take effect, and at any switch that changes the image, the blueprints or the walk — and never on a clock
  (Daniel: no recurring timer for a pod that only needs to update). It pushes its verdict to the Gatus row
  `services_authentik-sign-in`, which pages at the first red and has no heartbeat, and it never fails its unit:
  a unit failing at a live switch rolls the generation back, and a version move rolled back puts the old image
  on a database the new one migrated. The recipe names the row as its landing bar, so the press calls no move
  green until the walk has passed on it (ADR-0065's 2026-09-28 amendment made the bar count from the landing's
  boot and fail at once on a red). The same walk in the forge gate, before a move merges, is its own session.
- Amended: 2026-09-28 — **SilverBullet is the first app, and its mapping sends the address as verified**
  (decisions 3 and 4; session 2 of [[silverbullet-together]], Daniel: *"2. ok"*). Its provider, application,
  group and binding are one blueprint; its server reaches the issuer at the people's door by name
  (`srv_acc_authentik`, one-way), and `acc_authentik` is computed from the apps' audiences. SilverBullet
  refuses an unverified address and Authentik's own mapping marks every address unverified, so the app's
  mapping sends `email_verified: true` — honest because every address is declared and people cannot change
  their own, which the declarations check now converges and asserts (`default_user_change_email` off). The
  app's client secret reaches the blueprint by variable name from sops, never through the bundle.
- Amended: 2026-09-28 — **every version move is walked in the forge gate before it merges** (decisions 8 and 10;
  session 7 of [[authentik-sign-in]]; Daniel: *"1. all 5 2. lets accept the convention"*, and on the build as
  proposed, *"1. ok"*). A merge request that changes the recipe, the blueprints, the walk, the declarations
  check or the gate file runs `authentik-walk`: the new image — the recipe's one registry copy in
  `ci/forge-gate.yml`, moved by the press in the recipe's commit (`lockstep`) — started with upstream's `ak
  allinone` against a scratch PostgreSQL, on a secret key and a stand-in for every app's client secret the job
  makes; then the declarations check with the repo's blueprints and no hardware key; then the walk. It is
  green only on a clean check and every door behaving, and a red cannot merge; on a press MR a red stops the
  whole press before its ladder with nothing touched, until the version is fixed or Authentik is held (the
  kestra convention, ADR-0065's 2026-09-03 amendment). A scratch database proves the new version's flows,
  stages and policies under our blueprints; the upgrade of the real accounts shows only on msa2, after the
  landing, which is why both walks exist.
- Anchors: [0080](0080-two-lane-service-shapes.md) (lane 2),
  [0075](0075-store-built-images.md) (the store-built image),
  [0013](0013-access-control-model.md) (capability groups; the first computed one),
  [0089](0089-nixsurfer-second-admin-station.md) (the admin stations),
  [0068](0068-container-lan-default-deny.md) (policy = reachability),
  [0033](0033-observability-gatus-ntfy.md) (the failure signals),
  [0011](0011-backups-kopia.md) (backup-by-default),
  [0023](0023-public-dns-transactional-email.md) (mail through Mailgun),
  [0009](0009-secrets-sops-nix.md) (secrets)

## Context

Every app on the estate keeps its own accounts, and people cannot set their own passwords in all of
them — SilverBullet has no way to at all. One sign-in service (OpenID Connect) gives each person one
account they manage themselves, at a price: a hacked sign-in service opens every app that trusts it.
[[investigate-oidc]] weighed which apps should trust one and which service to run; Daniel's answer:
*"authentik it is."*, SilverBullet its only consumer for now, and *"no gitlab server should ever join at
all. (not even for other users.)"*

Authentik 2026.8.3 (read at the source, tag `version/2026.8.3`): one image runs both the `server` and
the `worker`; PostgreSQL is its only store; declarations are blueprints; a release line comes about
every three months and lines must be taken in order. Neither nixpkgs pin has a NixOS module, and 26.05's
package (2025.12.6) sits outside the lines upstream still fixes — so ADR-0080's ladder puts it in lane 2,
which was also Daniel's lean ("nix pulls, docker runs").

## Decision

1. **A lane-2 pod on msa2** — the NetBird sidecar (peer `authentik`), PostgreSQL 18 on loopback, the
   `server` and `worker` seats of one vendor image, nginx — rolled out in four landings, each verified
   before the next: the mesh identity, the pod, the names, the Gatus row one reconcile after the names.
2. **No GitLab server ever trusts it** — not the forge, not msa2's GitLab, for nobody's account (Daniel).
   The forge holds the repository every host deploys from, and the watch-tower applies the mesh's rules
   from that same repository; a GitLab that trusted Authentik would hand whoever controls Authentik the
   estate, NetBird included. OIDC needs a network path between an app's server and the issuer, so the
   rule is enforced where it can be: the service's front door declares `forbids: [gitlab, forge]` and the
   gate's estate graph reds any mesh policy that joins them, either way, through computed groups too.
3. **Two doors.** People use `auth.manamesh.org` on :443 (`acc_authentik` — Daniel's four devices until
   the first app's audience exists, then the union of the apps' audiences). The administrator uses
   `auth-admin.manamesh.org` on :8443, reachable only from the admin stations (`acc_authentik_admin`,
   computed from `admin` — the first group in `netbird/` whose members another group decides). nginx pins
   each door's host upstream, and Authentik picks the brand, and with it the sign-in flow, by host and
   port — so the door decides what a visitor meets. Because any flow can also be started by its address,
   each sign-in flow carries a policy naming its door, and nginx refuses the break-glass recovery path at
   the people's door: akadmin can hold a session at the admin door only.
4. **Credentials.** People: a password and a six-digit phone code, the only second factor (*"regular
   phone 2FA is ok"*); a session lasts 30 days and ends when the device's address changes. The
   administrator, `akadmin`, has no password at all: one of Daniel's hardware keys with its PIN, every
   time (*"admin needs ubikeys or similar"*); a session lasts one hour, bound the same way. akadmin is
   the only administrator; Daniel's everyday account is a person. Which keys akadmin holds is declared in
   the repo by credential id — Authentik requests an attestation but never verifies it.
5. **Joining and recovery through links Daniel creates** at the admin door (a link carries that door's
   address — changed to the people's door before sending, the accepted cost of the second door). Resets by
   mail through Mailgun follow (*"yes to mailgun pw resets."*, [[authentik-password-reset-mail]]):
   Mailgun and the person's mail provider can read a reset link, which the no-third-party line would
   refuse, but the link works only from a device on the mesh and the phone code is asked before the new
   password, so a read link resets nothing.
6. **Declarations are blueprints, applied by the estate, not by Authentik.** `app/authentik/blueprints/`
   holds brands, flows, stages, policies and people; `authentik-declarations` on msa2 streams them into
   the running worker at every switch that changes them and hourly — never mounted into the pod, so a
   declaration never restarts the sign-in service (a departure from upstream's mount, Daniel: *"1. ok"*). It
   reports what Authentik does not: a blueprint that fails to validate OR to apply fails the unit. The
   same run converges what blueprints cannot say (avatars, impersonation, apps closed until bound) and
   asserts the invariants of decisions 3–5, including that every sign-in, sign-up or recovery flow that
   is not the estate's refuses a visitor — upstream ships one whose code stage skips a person without a
   device, and its code stage accepts a code from any device a person holds, so upstream's own doors are
   closed and the class is checked by planning each one as a visitor would.
7. **Hardened defaults.** The seats run as uid 1600 (the image's 1000 is msa2's `reaper`); every
   Authentik listener is on loopback and forwarded headers are trusted from loopback alone; the worker has
   no docker socket; nothing phones home — the update check, the startup analytics and error reporting
   off, avatars never from Gravatar, the password rule never asking a breach database. The first start
   closes the setup page with the hash of a password nobody keeps, and the check makes it unusable.
8. **Updates follow the release line's floating tag** through the press; the move to the next line is
   taken in order from the newest patch ([[press-release-lines]]; by hand until then). An older image
   only warns on a newer database, so the check reds a downgrade and the way back is a restore.
9. **One backup source**, `/var/lib/authentik`, at 03:38 UTC with the pod stopped — as sensitive as the
   service: every account, every phone-code secret, the signing keys.
10. **Failure signals:** a Gatus row on the people's door's readiness (server, database, web app); docker's
    health mark on the worker, which reds `hosts_msa2` like any container's (0033's 2026-09-27
    amendment); the declarations check as a failed unit; and, since 2026-09-28, the flow walk's row
    `services_authentik-sign-in`, pushed whenever the pod comes up on something new — and, before a
    merge, the forge gate's `authentik-walk`, red on the merge request.

## Consequences

- A compromised Authentik opens the apps that trust it — SilverBullet first — and nothing else: its pod
  has no outbound mesh rule, and no GitLab can ever be among its apps.
- A blueprint change never lands in the same MR as a version move: a failed check at a live switch rolls
  the generation back, which is safe for a declaration and not for an image that has migrated the
  database. The press stages version moves, and nothing rolls back at boot.
- The declarations do not show under *Admin → Blueprints*; a click in the admin UI that contradicts them
  is reverted within the hour or reds.
- Upstream's own flows stay in the database, closed; a release that adds a new door reds the check until
  it is closed too.
- A device that re-enrolls on the mesh gets a new address, which ends its sessions — sign in again.
- `netbird/` has its first computed group, and the estate graph follows computed membership.
- Agents never see a way in: the recovery key that registers the first hardware key is created by Daniel
  on msa2 himself.

## Alternatives considered

- **Keycloak, Kanidm, Authelia, Zitadel** — weighed in [[investigate-oidc]]; Daniel chose Authentik.
- **Lane 1** — no NixOS module, and the packaged version is outside the supported lines.
- **The undocumented all-in-one mode** — one container, but its health check ignores the worker.
- **Upstream's blueprint mount** — the worker would find and apply them, but a mount from the pod's folder
  restarts the pod on every edit, and nothing reports a failed apply; `ak apply_blueprint` exits 0 on one.
- **The Terraform provider for what blueprints cannot say** — it needs an administrator's API token, and
  akadmin holds none by design.
- **Passkeys for people now** — the phone code is the only second factor for now (Daniel: *"3. ok"* to
  that proposal); passkeys could join later.
