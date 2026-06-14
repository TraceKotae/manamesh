# foundryvtt — two worlds, one folder (Phase 8, ADR-0028)

The first user of the service-pod `instances` mechanism (ADR-0016): instances
`avernus` + `pirates`, each its own systemd unit (`manamesh-pod-foundryvtt-<inst>`),
compose project, sidecar peer (`foundry-<inst>`), vhost (`<inst>.manamesh.org`)
and NVMe data dir (`/var/lib/foundry/<inst>`) — parametrised entirely by the
per-instance `INSTANCE` env var through ONE compose.yaml.

## The license rule

ONE Foundry license serves both worlds ⇒ at most ONE instance may be enabled:
`maxEnabledInstances = 1` (hosts/msa2/services.nix) asserts it at eval time —
a both-worlds-on PR fails `nix flake check`. **Switching worlds = swapping the
two `enable` booleans in one PR** (docs/runbook-foundry-livekit.md). A second
license some day = bump the bound, enable both.

## Ownership contract (uid 1000)

felddy v13+ runs **non-root as 1000:1000** and **never chowns `/data`**
(`FOUNDRY_UID/GID` are deprecated no-ops): compose pins `user: "1000:1000"`,
the tmpfiles rules assert `/var/lib/foundry/<inst>` as `0750 1000:1000` on
every switch, and the restore chowned the trees to match. On msa2 uid 1000
incidentally belongs to the `reaper` login (ADR-0026; forced-command-only — it
runs no processes and can never act on these files): a numeric coincidence,
documented here so nobody "fixes" it.

## Offline boots + version bumps

`/data/container_cache` (restored from ManahelmEnd) holds the release zips —
with the image-matching `foundryvtt-14.363.zip` present and NO credentials
set, the entrypoint installs fully offline. The image tag IS the Foundry
version pin; Renovate is capped to the **14.x stream** (renovate.json) because
a core major is a one-way world migration (backup + module-compat audit, e.g.
avclient-livekit), never a bot bump.

**Version bump within v14:** bump the image tag+digest; the entrypoint then
needs the new zip — either fill `foundryvtt_username`/`foundryvtt_password` in
`secrets.yaml` (sops; currently empty placeholders) AND temporarily forward
them in compose `environment:` for one boot (revert PR after), or pre-place
the zip into `/var/lib/foundry/<inst>/container_cache/` by hand.

## Backup decision (onboarding §10) — LIVE 2026-06-14 (#185, `docs/runbook-backups.md`)

**Stateful — backed up.** Two distinct Kopia sources (per-instance restore
granularity), wired in Phase 9:

- `root@msa2:/var/lib/foundry/avernus`
- `root@msa2:/var/lib/foundry/pirates`

Worlds are LevelDB ⇒ stop → snapshot → start (the standard msa2-orchestrated
nightly); the disabled instance's tree is cold and snapshots trivially.
Restore provenance: ManahelmEnd k8s estate backups
(`Backups/ManahelmEnd/foundry/{avernus,pirate}`, restored 2026-06-12; in-app
`Backups/` snapshot dirs + `Logs/` deliberately left behind).

## In-world A/V (avclient-livekit → the estate SFU)

Per world, as GM: ensure module `avclient-livekit` ≥ 0.6.6 (pirates was
restored at 0.6.5 — update via Setup → Add-on Modules; plain egress), then
Configure Audio/Video → LiveKit Server Type **Custom**, Server Address
**`livekit.manamesh.org`** (no scheme — wss/443 implied), API Key / Secret Key
from `app/livekit/secrets.yaml` (sops). Players need `acc_livekit` membership
for the media path (`acc_foundryvtt` alone is chat-without-A/V).
