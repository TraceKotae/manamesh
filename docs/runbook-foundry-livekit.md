# Runbook: Foundry worlds + LiveKit A/V (Phase 8, ADR-0028)

Ops manual for the game-table stack: switching worlds, version bumps, the A/V
path, and what the gates proved. Architecture: ADR-0028; pod contracts:
`app/foundryvtt/README.md`, `app/livekit/README.md`.

## Switching the active world

ONE license ⇒ one running world (`maxEnabledInstances = 1` asserts it — a
both-on PR fails `nix flake check`). The flip is a two-line PR in
`hosts/msa2/services.nix`:

```nix
instances.avernus.enable = true;   # was false
instances.pirates.enable = false;  # was true
```

What the merge does (≤ ~10 min): deploy FF → msa2 pulls → switch REMOVES the
disabled instance's unit (its ExecStop runs `compose down` from the old store
path — containers gone, the `manamesh-foundryvtt-<inst>_nb-state` volume and
`/var/lib/foundry/<inst>` stay) and starts the enabled one. The rising world
re-enrolls nothing: its peer identity lives in its own nb-state volume, so it
returns with the SAME mesh IP and its A-record (`<inst>.manamesh.org`) is
already correct. The offline world's record stays valid (persistent peer).

Post-flip: the world AUTO-LAUNCHES (`FOUNDRY_WORLD` per instance) — open
`https://<inst>.manamesh.org` and play. Two one-time gates can precede it:
a fresh-restored data dir's first boot stops at `/license` (EULA re-accept —
the key is already installed; admin key: `sops decrypt
app/foundryvtt/secrets.yaml` → `foundryvtt_admin_key`), and a core-gen bump
prompts a world migration. Verify the estate after every switch (the
standing lesson — the loop can't see post-start breakage).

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

1. Merge the Renovate PR that bumps the image tag+digest in
   `app/foundryvtt/compose.yaml`. felddy **auto-downloads** the matching zip on
   the next boot using the sopsed foundry.com creds (`foundryvtt_username/_password`,
   rendered via the `foundryvtt-shared.env` template) — no manual cache step — then
   caches it. Prerequisite: those creds are populated in sops (empty ⇒ the pod
   refuses to start, the `${FOUNDRY_USERNAME:?}` guard).
2. **Verify after deploy** (the loop can't see post-start breakage — the standing
   lesson): open `https://<inst>.manamesh.org` and confirm the world launches. A
   download failure shows as a felddy "Unable to install" restart loop → Gatus red;
   the fallback is to revert the tag (the 14.364 #237→#241 case, 2026-06-19).
3. Core MAJORS (v15+) are blocked from Renovate (renovate.json): one-way world
   migration — take a Kopia snapshot first, audit module compat (avclient-
   livekit!), bump deliberately, launch each world once to migrate.

## Provisioning record (2026-06-12)

- Data: `Backups/ManahelmEnd/foundry/{avernus,pirate}` → rsync →
  `/var/lib/foundry/{avernus,pirates}` (`Config` + `Data` + `container_cache`
  only; in-app `Backups/` + `Logs/` left behind), `chown -R 1000:1000`
  (avernus 3.6G, pirates 725M; cache holds 13.351/14.361/14.363 zips).
- Keys: `scar-foundryvtt-{avernus,pirates}` minted on the rpi5 applier →
  sops. License key carried over from the backup `license.json` (same key
  both worlds — the ONE license, ADR-0028); fresh random admin key.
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
