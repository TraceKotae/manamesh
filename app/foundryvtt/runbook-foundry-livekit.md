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

- `acc_foundryvtt` (game client, per SEAT): nixmain, daniel-pixel6, RobinsPC.
- `acc_livekit` (A/V, per PERSON — all devices): + Robin's iPad/Pixel6.
New players: the Robin two-PR onboarding flow; append peers to both groups as
appropriate (`netbird/groups.tf`).

## A/V inside a world

avclient-livekit (≥ 0.6.6) → LiveKit Server Type **Custom**, address
`livekit.manamesh.org`, API key/secret from `app/livekit/secrets.yaml`.
Configured per world (module settings live in the world DB) — done once for
each world at restore (2026-06-12 train). Debug order when "connected but no
media": `docker logs livekit-config-render` on msa2 (must print the wt0 IP),
then `tcpdump` INSIDE the pod netns (`nsenter -t $(docker inspect -f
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

The ADMIN key (sops `foundryvtt_admin_key`) unlocks /setup and /license — it
is NOT a world user's password. v14 stores user passwords as
**pbkdf2Sync(password, salt, 1000, 64, "sha512") hex** with a per-user 64-hex
salt (`resources/app/dist/core/auth.mjs createPassword()`); blanking the
stored hash can NEVER match (empty ≠ 64-byte digest — learned live), so
recovery means writing a real hash:

1. `systemctl stop manamesh-pod-foundryvtt-<inst>` (NEVER edit LevelDB under a
   running world) + tar-backup the world's `data/` to /root first.
2. One-off node container (uid 1000, `npm i classic-level`) against
   `/var/lib/foundry/<inst>/Data/worlds/<world>/data/users`: find the doc by
   `name`, set `password` = the pbkdf2 hex of the new password and
   `passwordSalt` = the fresh 64-hex salt (exactly createPassword's shape).
3. `systemctl start …` — performed live 2026-06-12 (pirates/Gamemaster).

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
