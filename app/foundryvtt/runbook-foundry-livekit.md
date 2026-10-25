# Runbook: Foundry worlds + LiveKit A/V (Phase 8, ADR-0028)

Ops manual for the game-table stack: switching worlds, version bumps, the A/V
path, and what the gates proved. Architecture: ADR-0028; pod contracts:
`app/foundryvtt/README.md`, `app/livekit/README.md`.

## Starting a world / switching worlds (ADR-0052: dashboard, not PR)

Foundry is a **manual-start game** (ADR-0045 runtime tier): both worlds are
tiles on `https://games.manamesh.org`, nothing runs until someone starts it,
and the reaper stops a world empty for ≥ 60 min (the setup screen counts as
empty; 15-min startup grace). ONE license ⇒ at most one world RUNNING,
enforced at runtime twice: games-control answers **409** to a start while the
sibling runs (the dashboard shows it as a red failed action — stop the other
world first), and each unit carries an ExecCondition backstop so even a
manual `systemctl start` refuses. The flip is two clicks: **Stop** the
running tile, **Start** the other (~60 s cooldown per tile between actions).

**ONE URL for both worlds** (single-vhost cutover, ADR-0052 amendment
2026-07-23): whichever world runs serves **`https://foundryvtt.manamesh.org`**
— both instance pods share one mesh identity (peer `foundryvtt`, nb-state in
the shared `foundryvtt-nb-state` docker volume), safe because at most one
runs. The `X-Manamesh-Pod` response header tells you which world answered.
The legacy names `pirates.`/`avernus.manamesh.org` are alias records to the
same peer and the pod's nginx 301s them to the primary — old bookmarks keep
working whenever a world is up.

What a start does: `systemctl start manamesh-pod-foundryvtt-<inst>` brings up
the instance's whole stack; the rising world re-enrolls nothing (the shared
identity returns with the SAME mesh IP; the record never flaps). The world
AUTO-LAUNCHES (`FOUNDRY_WORLD` per instance) — open the URL and play. Three
one-time gates can precede auto-launch, all landing at a parked non-active
server (which the reaper treats as idle):

1. **Core-gen bump** → each world's first launch is manual (GM launches from
   `/setup`, migration runs) — felddy logs "not available to auto-launch".
2. **Fresh-restored data dir** → first boot stops at `/license` (EULA
   re-accept; the key is already installed).
3. **`FOUNDRY_HOSTNAME` change** → `license.json` is **HOST-BOUND** (it
   carries a `host` field inside the signature — learned live at this
   cutover: "Software license verification failed" on every boot). Fix per
   world: stop the unit, `mv /var/lib/foundry/<inst>/Config/license.json`
   aside, start (felddy rewrites the bare key from sops), then submit the
   EULA once — `POST /license` with any body (the admin key is NOT required
   on that route) or click Sign in the browser — and restart the unit for
   auto-launch. Done for both worlds 2026-07-23.

Admin key when a gate wants it: `sops decrypt app/foundryvtt/secrets.yaml` →
`foundryvtt_admin_key`.

Break-glass / declarative path (still works): disabling an instance in
`hosts/msa2/services.nix` removes its unit — the switch runs `compose down`
from the old store path; containers gone, nb-state volume and
`/var/lib/foundry/<inst>` stay. Deploys that touch `app/foundryvtt/` also
**smoke-start pirates** (the deploy window proves the compose still starts;
the reaper collects it) — time such merges like any game-pod change: a
RUNNING world gets bounced at switch.

## Player access

Two capabilities, both granted per device in `netbird/groups.tf`:
**`acc_foundryvtt`** is the game client, per SEAT (the machine someone plays
on), and **`acc_livekit`** is the media path, per PERSON (every device they
join A/V from). `acc_foundryvtt` alone is chat-without-A/V, so anyone who
talks at the table holds both.

Who holds them is declarative, so the repo answers it — never this page, which
went stale twice by listing names:

```sh
awk '/resource "netbird_group" "acc_(foundryvtt|livekit)"/,/^}/' netbird/groups.tf
```

New players: the two-PR flow in `new-user-onboarding.md` — PR-1 mints the
identity group and a one-off key, PR-2 appends the enrolled peer to both lists
(that merge is the approval gate). An already-enrolled peer needs PR-2 only (§7).

## A/V inside a world

avclient-livekit (≥ 0.6.6) → LiveKit Server Type **Custom**, address
`livekit.manamesh.org`, API key/secret from `app/livekit/secrets.yaml`.
Configured per world (module settings live in the world DB) — done once for
each world at restore (2026-06-12 train). Debug order when A/V fails to
connect or carries no media: the SFU's own record of the join first — how to
read it is in `app/livekit/README.md` ("A join that fails") — then `tcpdump`
INSIDE the pod netns (`nsenter -t $(docker inspect -f
'{{.State.Pid}}' livekit-sidecar) -n tcpdump -ni wt0 udp port 7882`) — the
HOST's wt0 is a different peer and sees nothing (gate lesson).

## Foundry version bumps (within v14) — ADR-0028 amended 2026-06-19

1. Merge an MR that moves `app/foundryvtt/image.nix` (the `pullImage` recipe —
   its header carries the exact prefetch command; manual until
   [[press-recipe-versions]] lands). felddy **auto-downloads** the matching zip on
   the next start using the sopsed foundry.com creds (`foundryvtt_username/_password`,
   rendered via the `foundryvtt-shared.env` template) — no manual cache step — then
   caches it. Prerequisite: those creds are populated in sops (empty ⇒ the pod
   refuses to start, the `${FOUNDRY_USERNAME:?}` guard).
2. **Verify after deploy** (the loop can't see post-start breakage — the standing
   lesson): open `https://foundryvtt.manamesh.org` and confirm the world launches.
   A download failure shows as a felddy "Unable to install" restart loop on the
   games dashboard tile — game worlds carry no Gatus row (expected-down class,
   ADR-0052), so look; the fallback is to revert the recipe (the 14.364
   #237→#241 case, 2026-06-19).
3. Core MAJORS (v15+) are a one-way world migration and never ride an ordinary
   bump — take a Kopia snapshot first, audit module compat (avclient-livekit!),
   move the recipe deliberately, launch each world once to migrate.

## Provisioning record (2026-06-12)

- Data: `Backups/ManahelmEnd/foundry/{avernus,pirate}` → rsync →
  `/var/lib/foundry/{avernus,pirates}` (`Config` + `Data` + `container_cache`
  only; in-app `Backups/` + `Logs/` left behind), `chown -R 1000:1000`
  (avernus 3.6G, pirates 725M; cache holds 13.351/14.361/14.363 zips).
- Keys: `scar-foundryvtt-{avernus,pirates}` minted on the rpi5 applier →
  sops (superseded 2026-07-23 by the single shared `scar-foundryvtt` key —
  ADR-0052 amendment). License key carried over from the backup
  `license.json` (same key both worlds — the ONE license, ADR-0028); fresh
  random admin key.
- LiveKit: API keypair minted fresh at the SFU's birth (#113); both worlds'
  module settings re-pointed from the dead manahelm URL to
  `livekit.manamesh.org` in the train's in-world steps.

## Recovering a forgotten world-user password

The ADMIN key (sops `foundryvtt_admin_key`) unlocks /setup and /license — it is
NOT a world user's password, and **it cannot reset one from the web UI**. The
native User Management page (`/players` — users, roles, passwords, *Login as
User*) admits only a session already logged in as a user with `isGM` (role ≥ 3:
`isGM` is `hasRole(ASSISTANT)`), a world with no role-4 user, or a world just
created; an admin-only session is redirected to /join. The password-less *Login
as User* button sits INSIDE that page, so it cannot bootstrap the session that
opens it — and an admin session can only be minted at all by the join screen's
*Return to Setup*, which deactivates the world. Net: one Gamemaster, nobody else
at role ≥ 3, password forgotten ⇒ **no browser path exists**, and the DB edit
below is the only way in. (Source paths in this section are relative to
`resources/app/` inside the pod, where two different `user.mjs` live; the gate
just described is `dist/server/views/players.mjs handleGet`.)

Who may reset whom once someone IS in (`common/documents/user.mjs #canUpdate`):
a full GM (4) anything; an **Assistant (3) a player's password but never a
Gamemaster's** (`doc.role === GAMEMASTER` restricts `password`). The insurance
against ever needing this procedure is therefore a SECOND role-4 account — an
Assistant is not enough.

**"No password" is the hash of the empty string, not an empty field.** v14
stores passwords as **pbkdf2Sync(password, salt, 1000, 64, "sha512") hex** with
a per-user 64-hex salt (`dist/core/auth.mjs createPassword()`), and
`authenticateUser` always calls `testPassword` — no short-circuit for an unset
password, so a blanked hash can NEVER match (empty ≠ 64-byte digest — learned
live). Clearing the box in User Management is not a blank field either: the
client sends `password: ""` and the server re-hashes it. Writing
`pbkdf2("", freshSalt)` by hand is the same shape the GUI would have written,
and hands the user a passwordless login to replace from Game Settings →
**User Management**. (felddy's own `/home/node/set_password.js` is NOT this tool
despite the name: it hashes stdin against the GLOBAL salt for the admin key, not
a per-user one.)

1. **Borrow the tool before stopping anything**: the pinned image ships
   `classic-level` (what Foundry writes the world with), but felddy installs the
   app at RUNTIME — a container started from the image alone has none. So
   `docker cp foundryvtt-<inst>-app:/home/node/resources/app/node_modules <workdir>/`
   while the world still runs: no `npm i`, no egress, exact version match.
2. Confirm `/api/status` reports `users: 0` (nobody mid-session), then
   `systemctl stop manamesh-pod-foundryvtt-<inst>` — NEVER edit LevelDB under a
   running world — and tar the world's `data/` to /root (pirates: 11 MB). That
   tarball is the rollback.
3. Throwaway container from the same image, **as uid 1000** (the ownership
   contract — `README.md`), mounting the work dir and
   `/var/lib/foundry/<inst>/Data/worlds/<world>/data/users`: find the doc by
   `name`, set `password` = the pbkdf2 hex and `passwordSalt` = a fresh 64-hex
   salt (exactly createPassword's shape), then read back through a FRESH handle
   — the witness is what is on disk, not what the write returned. Refuse on
   anything unexpected (no match, id mismatch, wrong role), and fire those
   refusals once against a copy of the store before the real run.
4. `systemctl start …`, then prove it through the server's own auth path:
   `POST /join {"action":"join","userId":…,"password":""}` on the pod's bridge
   IP:30000 must answer `{"status":"success"}` — **with a wrong-password control
   answering 401**, or a permissive build would read as a pass. Then GET /join on
   the same cookie jar to log the test session out; otherwise that user stays
   "active" and the reaper never collects the world.

Performed live 2026-06-12 (a new password) and 2026-09-12 (cleared to empty,
verified by the login test above) — both pirates/Gamemaster.

## Gate evidence (the Phase-8 line items — both ✅ PASSED 2026-06-12)

- LiveKit (#112–#114): split-horizon + browser-trusted TLS; `lk load-test`
  cross-peer 1.2mbps / 0% loss ×2; udp-7882-mux tcpdump INSIDE the pod netns
  (nsenter — the host wt0 is a different peer and sees nothing); nas denial;
  in-world A/V from both worlds. Estate green.
- Foundry (#115/#117/#118/#121/#124/#125/#128): offline-from-cache boots as
  uid 1000; toggle BOTH directions through the loop (unit removed + compose
  down from the old store path + containers gone + nb-state kept + identical
  mesh IP on return — records never flapped); browser GM login over TLS on
  both worlds; in-world two-device A/V on the SFU from both worlds; negative
  assertion test (both-on → `nix flake check` FAILS with the license
  message); cert-reload fire test clean ×3; out-group denial; estate green
  after every switch — including the #125 quarantine recovery (matrix
  lk-jwt extra_hosts on a netns guest; the pin block belongs on the SIDECAR),
  which proved rollback+quarantine live on a real failure.
