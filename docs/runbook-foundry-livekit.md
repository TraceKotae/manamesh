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

## Foundry version bumps (within v14)

1. PR: bump the image tag+digest in `app/foundryvtt/compose.yaml`.
2. The new zip must be obtainable: either fill `foundryvtt_username/_password`
   in sops AND temporarily forward both in the compose `environment:` (revert
   PR once cached), or pre-place `foundryvtt-14.xxx.zip` into
   `/var/lib/foundry/<inst>/container_cache/`.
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

## Gate evidence (the Phase-8 line items)

- LiveKit (#114): split-horizon + browser-trusted TLS + `lk load-test`
  cross-peer 1.2mbps/0% loss + udp-7882-mux tcpdump INSIDE the pod netns +
  nas denial. Estate green.
- Foundry (#118–#121): offline-from-cache boot as uid 1000; toggle BOTH
  directions (unit removed + compose down + containers gone + nb-state kept +
  same mesh IP on re-enable); browser world login over TLS; in-world two-
  device A/V on the SFU; negative assertion test (both-on → flake check
  FAILS); out-group denial; estate green after every switch.
