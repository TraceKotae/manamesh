---
forbids: [gitlab, forge]
adr: [0090]
---

# app/authentik — Authentik, the estate's sign-in service (mesh-only)

**Authentik** gives the people on the estate one account for its apps: their own password and a
six-digit code from their phone. It runs on msa2, reachable only over the mesh, and has **two doors**:
`https://auth.manamesh.org` for people, and `https://auth-admin.manamesh.org:8443` for its
administrator, which only Daniel's two admin stations can reach
([ADR-0090](../../docs/adr/0090-authentik-sign-in-service.md)). Its one app is SilverBullet (§Apps).

## No GitLab server, ever

**No GitLab server may ever take its sign-ins from this service** — not the forge, not msa2's GitLab,
not for anyone's account, not even for other people (Daniel). The reason: the forge holds the repository
every host deploys from, and its box applies the mesh's own rules from that same repository, so
a GitLab that trusted Authentik would hand whoever controls Authentik the whole estate, NetBird
included. OIDC cannot work without a network path between the two, and the gate refuses one: this
file's `forbids: [gitlab, forge]` makes `tools/estate-graph.py` red any mesh rule that joins them,
either way.

## The two doors

- **People — `auth.manamesh.org`.** Username, then password, then the phone code. Nobody without a
  phone code on record gets in; there is no sign-up, no backup codes, no security keys for people, and
  no API tokens or app passwords (a token would skip the code). A session lasts 30 days and belongs to
  the device: any change of the device's mesh address ends it. The administrator is refused here.
  Who can open the page is `acc_authentik` in `netbird/groups.tf`, computed: everyone who may use an app
  that signs in here — the union of those apps' groups (`acc_silverbullet` today). The apps' own servers
  reach this door too, for the server-side half of a sign-in (`srv_acc_authentik`: SilverBullet's).
- **The administrator — `auth-admin.manamesh.org:8443`.** One account, `akadmin`. It has no password:
  it signs in with one of Daniel's hardware keys and the key's PIN, every time, and nothing else gets in
  at this door. It has no mail address either, so the notices Authentik mails its administrators reach
  no inbox (§Mail). A session lasts one hour, bound to the device. Only the admin stations reach this port
  (`acc_authentik_admin`, computed from `admin`), and the keys are registered at this address, so they
  are useless at the people's door. Daniel's own everyday account is a person, not an administrator.
- **Each door runs only its own sign-in.** Any flow can be started by its address, whatever door the
  visitor came through; each sign-in flow carries a policy naming its door, so the people's sign-in
  refuses at the admin door and the admin's at the people's.

## Accounts

**Every account is declared in `app/authentik/blueprints/50-accounts.yaml`**, on the estate's users
contract (`hosts/msa2/nextcloud-users.nix`), carried over: each person is two entries — one sets the display
name once (after that it is theirs to change), the other sets their email and whether the account is active
again on every run. A password is never declared, so no run ever touches one, and nothing is deleted:
`is_active: false` turns an account off. **An account no entry declares turns the check red** — one made by
hand in the admin UI included — because an account here opens every app that trusts Authentik (Daniel,
2026-09-27); a flow walk's throwaway accounts are only a note while it runs.

- **A new person:** add their two entries, and their devices to the app's mesh group, in one MR. When it
  lands, the check's journal says `NOTE account <name> created`. Then Daniel, at the admin door:
  *Directory → Users → the person → Create recovery link*. **The link carries the admin door's address —
  change `auth-admin.manamesh.org:8443` to `auth.manamesh.org` before sending it.** It sets a password,
  then the phone code, then signs them in and ends every other session they hold; it works once, within a
  day.
- **Someone leaves:** `is_active: false` in their second entry. The entries stay: dropping them would leave
  an account no entry declares, and the check would fail the landing that dropped them.
- **A lost phone:** delete the person's old phone-code device (*Directory → Users → the person → MFA
  devices*), then send a new link — using it signs the lost phone out, whatever session it held.
- **A forgotten password:** *Forgot username or password?* on the sign-in page (*Forgot password?* on the
  password page), and the person does the rest. Their name or address → a mail with a link (§Mail) → once
  the link is opened on a device the mesh lets reach the people's door, their **phone code** → a new
  password → signed in, and every other session they held ended. The mail alone resets nothing, and
  neither does the phone. The link works once, within 30 minutes. A name nobody holds is told the mail was
  sent, and nothing is sent. akadmin and a turned-off account are refused before any mail, which tells a
  mesh visitor that the name exists (accepted, ADR-0090). Without a phone code on record the reset stops
  after the mail: that is a lost phone, above. The check asserts the reset's order every run.
- **Don't use the admin door's *Email recovery link*.** The mailed link carries the admin door's address,
  which people cannot reach. Create the link and send it yourself, as above.

## The administrator's keys, and the way in without one

akadmin may hold exactly the hardware keys declared in `hosts/msa2/authentik-declarations.nix`
(`akadminKeys` — each key's WebAuthn credential id). Authentik asks keys for an attestation but never
checks it, so "only Daniel's keys" means only those ids, and the declarations check reds any other.

The way in without a key — the first registration, or both keys lost — is a one-time recovery key,
which **Daniel creates himself on msa2** (it is a login; it never goes into an agent's session):

    docker exec -it -e USER=daniel authentik-worker ak create_recovery_key 10 akadmin

(`USER` names who made the key in its record. The seats run as uid 1600, which has no name inside the
image, so the pod gives them `USER=authentik` and upstream's own command works too; the declarations check
asserts every run that the break-glass can name its caller — as first written, it could not.) It prints a path `/recovery/use-token/<key>/`: open it **at the admin
door** (the people's door refuses the path), `https://auth-admin.manamesh.org:8443/recovery/use-token/<key>/`,
within ten minutes; it signs in without a second factor, so sign out when done. Then *Settings → MFA devices →
Enroll → Hardware key*, PIN and touch, once per key; add each key's credential id to `akadminKeys` (the
check's red line names each undeclared key by its id and its name) and land it.

**Both of Daniel's YubiKeys are registered (2026-09-27).** Authentik names both "YubiKey 5 Series with NFC";
a sign-in stamps *last used* on the key it took (akadmin's MFA devices), which tells them apart. **Changing
them: Authentik first, the repo second.** A new key is registered at the admin door before its id lands in
`akadminKeys`; a lost one is deleted there — sign in with the other, and the row whose *last used* did not
move is the lost key — before its id leaves. In between, the check is red and names the difference, which is
expected. The other order fails the landing's switch: the check runs at it, finds a key the two disagree on,
and the deploy rolls the landing back.

## Apps

An app that takes its sign-ins from here is one blueprint of its own — SilverBullet's is
`app/authentik/blueprints/60-silverbullet.yaml`: the provider, the application, a group of the people who
may sign in and the group's binding. Apps are closed until a binding opens them, and the group's members
are the whole list — each run writes the set, so a member added at the admin door is dropped.

- **The issuer** is `https://auth.manamesh.org/application/o/<slug>/`. Authentik builds it from the host a
  request came in on, so the app's server reaches the people's door by that name — its peer is in
  `srv_acc_authentik` (`netbird/groups.tf`) — and never by an address or the admin door.
- **The client secret** is the app's, in sops (SilverBullet's: `app/silverbullet/secrets-oidc.yaml`). The
  blueprint names a variable (`!Env`), and `authentik-declarations` reads the secret on msa2 and hands the
  variable to the worker by name (`clientSecrets` in `hosts/msa2/authentik-declarations.nix`); a secret it
  cannot read fails the run before anything applies.
- **A verified address.** Authentik's own email mapping says every address is unverified, and SilverBullet
  refuses a sign-in without a verified one, so SilverBullet's provider sends its own mapping instead. That is
  honest because every address is declared in `50-accounts.yaml` and people cannot change their own — the
  check converges and asserts that setting every run.
- **Tokens** are signed RS256 with Authentik's own key; the code flow only (`grant_types:
  [authorization_code]` — left empty, as the model defaults, every sign-in is refused), no refresh tokens.
- **A new person for an app:** their account here (§Accounts), their name in the app's group, their devices in
  the app's mesh group, and whatever the app declares on its side — in one MR.

## What declares it

Brands, flows, stages, policies and people are blueprints in `app/authentik/blueprints/`.
`authentik-declarations` on msa2 applies them at every switch that changes them and every hour, **streamed
from the repo into the running worker — never mounted into the pod**, so a declaration change never
restarts Authentik (they do not show under *Admin → Blueprints*). The same run sets what blueprints
cannot say — avatars from initials only (the default asks Gravatar), impersonation off, the instance's
base URL naming the people's door (upstream will require one, and a link built from it must be one people
can reach), apps closed until a binding opens them — and checks what must stay true: the setup page closed, akadmin without a password
or a mail address and with exactly its declared keys, no token on anyone, every person's second factor a phone code,
akadmin the only administrator, every account declared, the break-glass able to run, every upstream sign-in
flow closed, no downgrade — and, in the hourly run only, that Mailgun still takes the mail login (§Mail).
Its verdicts are in `journalctl -u authentik-declarations -u authentik-declarations-hourly`; a failed run
fails the unit and turns `hosts_msa2` red. The script's header lists every verdict
(`hosts/msa2/authentik-declarations/declarations.py`); the forge gate fires its key, account, break-glass
and mail verdicts on seeded inputs every pipeline (`--self-test`, the `authentik-declarations` job).

⚠ **A blueprint change never lands in the same MR as a version move.** At a live switch a failed check
rolls the generation back — safe for a declaration, not for an image that has just migrated the
database. The press stages its version moves for a reboot, where nothing rolls back.

## Shape

One pod on the Manyfold mold: the NetBird sidecar (peer `authentik`), PostgreSQL 18 on loopback,
Authentik's `server` and `worker` from one image, and nginx on the two doors, each pinning its own host
so the door — not a client — decides which sign-in page a visitor gets. Server and worker run as uid
**1600**, not the image's 1000 (on msa2 that number owns other services' data — it was the `reaper`
login's until 2026-11-14); every Authentik listener is on loopback;
forwarded headers are trusted from loopback alone; the worker has no docker socket. Nothing phones
home: the update check, the startup analytics and error reporting are off, avatars never ask Gravatar,
and the password rule never asks a breach database. The pod reaches nothing on the mesh — no outbound
rule exists for it. Its one way out on purpose is mail (below).

## Mail

Authentik sends mail through **Mailgun EU** as `authentik@mg.manamesh.org` — the estate's shape
(`app/nextcloud/README.md` §Mail): `smtp.eu.mailgun.org:587` with STARTTLS, a **dedicated SMTP
credential** that can be revoked in Mailgun without touching any other service's mail, its password
sops-carried as `authentik_smtp_password` (`secrets.yaml` → the `authentik-app.env` template in
`hosts/msa2/services.nix` → compose's `AUTHENTIK_EMAIL__*` block, on both seats: the server builds a
message, the worker sends it). Mailgun and the recipient's mail provider can read what is sent, so
**Authentik mails reset links and nothing else** (ADR-0090): the notices it mails its administrators go
to akadmin's address, which the declarations check keeps empty. Every mail sent is kept in Authentik's
event log (*Events → Logs*, `email_sent`), body and link included.

Smoke test, from msa2 (sends one mail through the worker and waits for it):
`docker exec authentik-worker ak test_email <address>`.

## Failure signals

- **Gatus** `services_authentik` probes the people's door's `/-/health/ready/` every two minutes — the
  server, its database and the web app behind it — and pages by email and ntfy. The admin door has no
  probe: only the admin stations may reach it.
- **The worker** has no probe of its own; docker's health mark on it turns `hosts_msa2` red
  (`authentik-worker-unhealthy`), as it does for every container ([ADR-0033](../../docs/adr/0033-observability-gatus-ntfy.md)).
- **The declarations check** failing turns `hosts_msa2` red (`1-failed-units`); a server not ready
  within ten minutes is a `DEFER` line, and the next run tries again.
- **The forge gate** `authentik-walk` red on a merge request: it cannot merge. On a press MR that stops the
  press at `3-gate` with nothing touched, until the new version is fixed or Authentik is held (its recipe's
  opt-out); the job's last line names the step that failed (§Checking the doors after a change).
- **Gatus** `services_authentik-sign-in` is the flow walk's verdict (§Checking the doors after a change):
  one push per walk, red when a door misbehaves, paging by email and ntfy at the first red. It has no
  heartbeat — weeks without a walk are normal — so it shows the last walk's result until the next.
- **The mail login**: the check's hourly run logs in to Mailgun with the worker's own mail settings — no
  mail sent — and fails when it cannot (a revoked or wrong credential, Mailgun unreachable). A reset is
  asked for on the day someone needs it, so its way out is asked every hour instead. Never at a switch or
  at boot: an SMTP hiccup must not roll a landing back. While it is red, a link from the admin door still
  works (§Accounts).

## Backup and restore

`/var/lib/authentik` — the database and Authentik's files — is one Kopia source, backed up at 03:38 UTC
with the pod stopped (`modules/backup-jobs.nix`). It holds every account, every phone-code secret and the
signing keys: **as sensitive as the service**. It is also the only way back across a version move — an
older image does not refuse a newer database, it only warns. Restore: stop the pod, restore the source,
start the pod, and let `authentik-declarations` run.

## Image and updates

`app/authentik/image.nix` tracks the release line's floating tag (`2026.8` today), so the press brings
every patch of the line, and it moves to the next line by itself (`majors = "line"`). **Held on 2026.8
since 2026-12-05**, the rider off: 2026.11 dropped the tenants the declarations read, and its server
exited seconds after the check's own Django started in its container, so the line moves again once
[[authentik-line-2026-11]] makes that hop safe (update-guide.md, «Moved by hand»). Lines must be taken
in order, from the newest patch of the current one — the image refuses to start on a skipped line — so
the press hops only from the line's newest patch, to the next line listed, one step per press; when a new
line is out but a patch comes first, its receipt says `line <next> is out — the newest <line> patch comes
first`, and the hop follows on the next press as `(line hop <line> → <next>)`
([update-guide.md](../../update-guide.md) §Vendor recipes). A pre-release or a move backwards is never
taken. Before a move can merge, the forge gate walks the new version (§Checking the doors after a
change) — the gate job runs this recipe's copy of the image, which the press moves with it (`lockstep`).
Every move is staged for the press's reboot, after the press's Kopia snapshot — the way back.
The flow walk runs at that reboot, and the press calls no Authentik move green until the walk has passed
on it (the recipe's `landingBar`); a walk that fails holds the press at once, at part 3's `green` and
before the boxes after msa2 reboot, naming the door (`hosts/msa2/press/live.py`, THE LANDING BARS).

**Never revert a version move** — an older Authentik only warns on a newer database and runs on it. The
way back is a restore (§Backup and restore). The forge gate enforces it: `ci/authentik-upgrade-ticket.sh` refuses an MR
that moves this recipe backwards, or moves its `trackedTag` line and its pin apart.

## Checking the doors after a change

`app/authentik/tools/flow-walk.py` walks both doors' flows inside the worker with throwaway accounts and
deletes everything it made (its header lists what it proves). It walks the reset too, with the mail
captured in its own process, so it never sends one. It fails if any policy raises while it runs.

**It runs by itself whenever the pod comes up on something new**: at msa2's boot, where the press's version
moves take effect, and at any switch that changes the image, the blueprints or the walk — never on a clock
(Daniel, 2026-09-28: no recurring load for a pod that only needs to update). The unit is
`authentik-flow-walk` on msa2, beside the declarations check (`hosts/msa2/authentik-declarations.nix`); it
runs after the check and never beside it. It pushes its verdict to `services_authentik-sign-in` and
**never fails its unit**: a unit failing at a live switch rolls the generation back, and a version move
rolled back would put the old image on a migrated database. A walk that could not look — the worker down,
not ready within ten minutes, or restarted under it — pushes nothing. By hand, from msa2 as root:
`systemctl restart authentik-flow-walk` walks and pushes; the command in the walk's header walks and pushes
nothing. A walk leaves no trace in Authentik's event log: the instance deletes a user's events with the user
(`gdpr_compliance`), and the walk's accounts are deleted when it ends. **Red drill:** a runtime drop-in with
`Environment=FLOW_WALK_DRILL=1` on the unit, then a restart, fails one line on purpose and pages; remove it
and restart to resolve.

**And in the forge gate, before anything merges**: a merge request that changes `image.nix`, the blueprints,
the walk, the declarations check or `ci/forge-gate.yml` runs `authentik-walk` there. It starts the MR's
image with upstream's `ak allinone` (server and worker in one process) against a scratch PostgreSQL, on a
secret key made in the job; runs the declarations check with the repo's blueprints and no hardware key
(a scratch instance holds none) — each app's client secret a blueprint reads (`!Env`, §Apps) given a
stand-in made in the job, since nothing hands it one there; then this walk. It is green only on a clean check and `every door
behaves` — a DEFER is red there, since nothing was proven — and a red cannot merge. It proves the new
version's flows, stages and policies under our blueprints, not the migration of the real accounts: only
msa2's walk after the landing shows that. **Its drill:** `FLOW_WALK_DRILL` in the job's `variables:` on a
merge request that is never merged.

**Rehearse a blueprint change on the live database** before it lands — the gate walks it on a scratch
one, this on the real accounts: inside the worker, open one
transaction, apply the branch's blueprints (`Importer.from_string(…).apply()`, file-name order), run the
walk's source in it, then raise to roll everything back. Nothing persists — Authentik's cache lives in the
same database — and the walk mails nothing. It holds its rows for the walk's two minutes, so a sign-in in
that window waits. Session 5 of [[authentik-sign-in]] found three faults this way before its MR existed.

<!-- graph:begin -->
## Estate graph

- Consumed by: [silverbullet](../silverbullet/README.md)
<!-- graph:end -->
