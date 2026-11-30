# foundryvtt — two worlds, one folder (Phase 8, ADR-0028)

The first user of the service-pod `instances` mechanism (ADR-0016): instances
`avernus` + `pirates`, each its own systemd unit (`manamesh-pod-foundryvtt-<inst>`),
compose project and NVMe data dir (`/var/lib/foundry/<inst>`) — parametrised
entirely by the per-instance `INSTANCE` env var through ONE compose.yaml. Since
the single-vhost cutover (ADR-0052 amendment, 2026-07-23) both instances share
ONE mesh identity — the persistent peer `foundryvtt` — and ONE vhost,
`foundryvtt.manamesh.org` (the legacy `<inst>.manamesh.org` names hard-redirect
to it); sound because at most one instance ever runs (below).

## The license rule

ONE Foundry license serves both worlds ⇒ at most ONE instance may be RUNNING.
Since ADR-0052 both instances are enabled as **manual-start dashboard tiles**
(`autoStart = false`, games.manamesh.org) and the bound is enforced at
runtime, twice: games-control answers 409 to a start while the sibling runs,
and `exclusiveInstances = true` renders an ExecCondition into both units so
even a manual `systemctl start` refuses. **Switching worlds = stop one tile,
start the other** (runbook-foundry-livekit.md; the idle reaper stops a
world empty ≥ 60 min — the setup screen counts as empty). A second license
some day = drop `exclusiveInstances` (both tiles then start freely).

## Ownership contract (uid 1000)

felddy v13+ runs **non-root as 1000:1000** and **never chowns `/data`**
(`FOUNDRY_UID/GID` are deprecated no-ops): compose pins `user: "1000:1000"`,
the tmpfiles rules assert `/var/lib/foundry/<inst>` as `0750 1000:1000` on
every switch, and the restore chowned the trees to match. On msa2 uid 1000
belonged to the `reaper` login until 2026-11-14 (ADR-0026; forced-command-only —
it ran no processes and could never act on these files) and is no login's since:
a numeric coincidence, documented here so nobody "fixes" it.

## Auto-download + version bumps (ADR-0028 amended 2026-06-19)

The pod carries the foundry.com account creds — `foundryvtt_username` /
`foundryvtt_password` in `secrets.yaml`, rendered into the pod env via the
`foundryvtt-shared.env` sops template (the `FOUNDRY_LICENSE_KEY` pattern). felddy
installs by **downloading the pinned distribution itself** (felddy precedence:
presigned URL → username/password → cache): on a version bump it fetches the zip
matching the image tag (`FOUNDRY_VERSION` defaults to the image's version) and
**caches** it under `/var/lib/foundry/<inst>/container_cache/`, so steady-state
boots re-use the cache and never re-fetch. `CONTAINER_CACHE_SIZE=3` bounds the
cache (keeps the 3 newest zips).

**The pin lives in `image.nix`** since 2026-09-01 ([[service-shape-migrate-foundryvtt]],
ADR-0075/0080): the vendor image is a `pullImage` recipe the pod docker-loads from
the store, and the version felddy installs is baked into the image's own config
(`FOUNDRY_VERSION` in Config.Env — measured on the store tarball; the store tag is a
label, never the mechanism, so nothing but the digest decides what runs). Stay on
the **14.x stream** because a core major is a one-way world migration (backup +
module-compat audit, e.g. avclient-livekit) — always a deliberate move, never casual.

**Version bump within v14:** move `app/foundryvtt/image.nix` in a normal MR — its
header carries the exact prefetch command; the press re-resolves felddy's `release` tag on
every run since 2026-09-03 ([[press-recipe-versions]] part 1), so a hand MR is for a day
nothing presses — and merge; felddy
auto-downloads the new zip on the next start; no manual cache step. Prerequisite:
the creds are populated in sops (empty ⇒ the pod refuses to start, by compose's
`${FOUNDRY_USERNAME:?}` guard — the fail-safe). Then **verify after deploy** (the
loop can't see post-start breakage): open `https://foundryvtt.manamesh.org` and
confirm the world launches. A download failure shows as a felddy "Unable to
install" restart loop on the games dashboard tile — game worlds carry no Gatus row
(expected-down class, ADR-0052), so LOOK, don't wait for a page; the fallback is to
revert the recipe (the 14.364 #237→#241 case, 2026-06-19, when a Gatus row still
existed to red).

> Historical: through 2026-06-18 the pod booted **offline** from a pre-seeded
> `/data/container_cache` zip with NO runtime creds (the original ADR-0028
> contract). That made every bump a manual cache-seeding step, and the 14.364
> bump merged without its zip → restart-loop → Gatus red → revert. Switched to
> creds-based auto-download to remove that toil + fragility.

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
