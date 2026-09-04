# craig — build & update mechanism (deepdive)

> ⚠ **2026-09-01: both images are STORE-BUILT** (ADR-0075 lane 2, decided per
> ADR-0080's least-nix-native-member rule — [[service-shape-migrate-craig]]).
> `app/craig/image.nix` + `app/craig/exporter/image.nix` replace both
> Dockerfiles, the `:build` CI lane, the registry pull and craig's
> `DOCKER_CONFIG` line; the forge gate now builds both images **pre-merge**
> inside msa2's toplevel (the old `:build` ran only on `main`, after). **§0
> below is the live mechanism; §§1–6 are the registry-era record** — their
> pinning *discipline* (every input pinned, majors deliberate) carried over
> intact, their machinery did not. §8 (the pg-major runbook) stays live.
>
> Earlier banners, kept for the trail: 2026-08-18 retired Renovate/pin-bot
> (ADR-0073); 2026-06-19 actioned base digests + both datastore majors;
> 2026-06-26 actioned ubuntu 24.04 + the pin decouple.

## 0. The mechanism today (store-built, 2026-09-01)

Every build input is a pinned value in `image.nix` (or nixpkgs at the
flake.lock); the network-touching steps are fixed-output derivations, the build
itself is offline and sandboxed, and the tag is content-derived — **content
addressing is the pin**, so there is no digest to refresh and no rebuild
detection. Per layer:

| Layer | Pinned where | How it updates |
|---|---|---|
| **Upstream Craig** (`craigRev`) | `image.nix`'s `craigSource` contract + `craigRev` / `craigHash` / `craigYarnHash` | **Moves on every press since 2026-09-04** ([[craig-upstream-on-press]], §10): the source-pin walk resolves `trackedRef = "branch:v2"`, prefetches by sha and rewrites the rev, the tree hash and the yarn offline cache's hash together. The flock-patch grep guards still carry: an idiom drift under a new rev **fails the build**, pre-merge. `successorRef = "branch:master"` is REPORTED in every receipt and never taken — master is **v3** since 2026-08-30 and that hop is a migration with its own session ([[craig-v3-hop]]). |
| **fdkaac CLI** (`fdkaacVersion`) | `image.nix`'s `fdkaacSource` contract | **Moves on every press since 2026-09-04**: `trackedRef = "tags:v*.*.*"` — nu774 publishes tags and no releases, so the walker's shape picker takes the highest full match (1.0.6 → **1.0.9** at the session that shipped this). |
| **Node 18.18.2 / yarn 1.22.22 / pm2 5.4.3** | `image.nix` (official dist tarball; nixpkgs' yarn — equal at this pin; `pm2/yarn.lock`) | **Lockstep with the SHA** (upstream's toolchain pins), unchanged from §5. nixpkgs dropped `nodejs_18` at EOL, so the SAME official binary the Dockerfile fetched is patchelf'd instead. |
| **prisma engines** (`5.12.0-21.473ed312…`) | `image.nix` `prismaEnginesCommit` | **Lockstep with the SHA**: must equal `@prisma/engines-version` in upstream's `yarn.lock` at the pinned rev — read it there at every bump. |
| **Audio toolchain** (ffmpeg-headless, flac, vorbis-tools, opus-tools, lame, zip/unzip, curl) + shell/coreutils | nixpkgs at flake.lock | **Moves on every press** with the package set. The apt/ubuntu security-refresh stream this doc once celebrated is replaced by nixpkgs' — ffmpeg went 6.1 → 8.x at the migration (named, and proven by a real cook e2e). |
| **Base images** (`ubuntu:24.04` ×2, `debian:bookworm-slim`) | — | **RETIRED** — there is no base image; the closure is nixpkgs'. |
| **`craig` / `craig-export` digests + pin-bot** | — | **RETIRED** — the drv output IS the artifact; rollback rides generations. |
| **postgres / redis / nginx / sidecar** | shared recipes under `modules/` | Unchanged (ADR-0075 vendor-image sweep; the version-bump mechanism attaches there). |
| **Exporter tools** (bash/curl/unzip/jq/psql/tzdata) | nixpkgs via `exporter/image.nix` | **Move on every press** — the toolbox rule: the container runs one estate script over stock tools. |

What this shape deliberately does **not** buy: the post-deploy
**bot-ONLINE-in-Discord** check remains manual (the bot has no HTTP surface; §6's caveat
stands). The upstream SHA moving only by hand — the gap this table used to record — closed
on 2026-09-04 (§10). What it does buy beyond the registry era: the
whole build gates pre-merge, the toolchain autoupdates with the estate, and the
two registry-built images — the estate's last — are gone, unblocking
[[registry-machinery-retire]].
>
> **Update 2026-06-19 (later):** craig's datastore majors were actioned too —
> **redis 7→8** (#253) and **postgres 15→18** (#254, hand-run dump/restore). The
> "follow upstream" framing for the DB/cache below was **corrected**: upstream
> `CraigChat/craig` pins *neither* postgres nor redis (bare floating images), so
> these were always *our own* explicit pins. Full record + the reusable pg-major
> runbook = **§8**.
>
> **Update 2026-06-26:** the **ubuntu base-major was actioned — 22.04 → 24.04**
> (deliberate migration; CI proved the Node 18.18.2 toolchain + apt deps build, `fdkaac`
> being multiverse). The *next* major (26.04) stays held in `renovate.json`. Same change
> **decoupled the pin-bot**: `craig` and `craig-export` are now **independent** pin
> services (each bumps only its own line in `app/craig/compose.yaml`), which **closes
> #344 Bug 2** (the coupled `craig:pin` could strand a single-image change) and fixes the
> exporter's `exporter/**/*` → `exporter/**` trigger glob. Full record = **§9**.

## TL;DR

craig is, in almost every respect, the estate's most *carefully* built custom
image — a baked multi-stage build, cook helpers compiled from source (not the
upstream blob download), substrate patches guarded by `grep` so a silent
upstream drift fails the build, postgres on NVMe, both custom images covered by
the pin-bot. It had **one real defect**: its base images (`ubuntu:22.04` ×2,
`debian:bookworm-slim`) were the *only* un-digest-pinned container images in the
whole repo — so craig was the lone image outside ADR-0010's "pin every image by
tag+digest," and the only one receiving **no base-OS security-refresh stream**.

That defect is now fixed: the three `FROM` lines carry digests, and
`docker:pinDigests` is in `renovate.json` `extends` to **enforce** the discipline
estate-wide forever (a no-op today — craig's were the last bare tags). craig's
bases now refresh on Renovate's **normal cadence**, exactly like every other
image. We deliberately do **not** throttle that to "save" rebuilds — see §6.

## 1. How craig is built today (and what is deliberately correct)

`app/craig/Dockerfile` is a two-stage build:

- **builder** (`ubuntu:24.04`): clones `CraigChat/craig` at a pinned git SHA
  (`b03e1f51`, upstream HEAD at onboarding), applies two NFS-`flock` substrate
  patches, installs Node 18.18.2 (official dist tarball) + yarn 1.22.22, runs
  `yarn install --frozen-lockfile && yarn run build`, and compiles the `cook/*.c`
  helpers **from source** (deliberately *not* `downloadCookBuilds.sh`, which
  fetches non-deterministic prebuilt blobs).
- **runtime** (`ubuntu:24.04`): audio toolchain (ffmpeg/flac/opus/…) + pm2 5.4.3
  + the baked `/app` tree copied from the builder. Boot is config-render +
  `prisma migrate deploy` + pm2 — *seconds*, because the heavy work is baked.

`app/craig/exporter/Dockerfile` is a thin `debian:bookworm-slim` + bash/curl/jq/
`postgresql-client`; the `export-recordings.sh` poll loop **is** the service.

Things craig gets **right** (do not "fix" these):

| Decision | Why it's correct |
|---|---|
| Baked multi-stage build | The bee1/talos shape re-ran the full `yarn build` on every container start (minutes). Baking makes boot seconds. |
| Cook helpers built from source | `downloadCookBuilds.sh` pulls unauditable prebuilt binaries from an external blob host. Local `gcc` build is deterministic. |
| `grep`-guarded substrate patches | The two `exec 9< → 9<>` flock patches (NFS read-only-fd `EBADF` fix) are guarded so that if upstream changes the idiom under the pin, the **build fails** — forcing re-review, never a silent no-op. craig's one genuine build-time test. |
| postgres on NVMe (`/var/lib/craig/postgres`) | ADR-0014: DBs never on NFS (locking/fsync). |
| postgres bound to `127.0.0.1` | Shared-netns pod; loopback bind removes the surface entirely. |
| exporter runs as uid 33 | Nextcloud php-fpm co-owns the archive share (`33:33` setgid). |
| Both custom images in the pin-bot `PIN_MAP` | `craig` + `craig-export` digests in `app/craig/compose.yaml` are bumped **independently** by the on-mesh pin-bot (ADR-0031; decoupled — closes #344 Bug 2). |

## 2. Two digest layers — the distinction that makes this subtle

craig is a *custom* image, so there are **two** independent digest contracts that
do different jobs. Conflating them is the easy mistake:

| | **Deploy contract** | **Build-input contract** |
|---|---|---|
| **What** | `registry.manamesh.org/.../craig:<sha>@sha256:…` in `compose.yaml` | `FROM ubuntu:24.04@sha256:…` in the `Dockerfile` |
| **Pins** | the *built artifact* the hosts pull | the *base* craig is built **from** |
| **Maintained by** | the **pin-bot** (ADR-0031), on rebuild | **Renovate** (digest refresh) |
| **Purpose** | build once in CI, store in the registry, **pull by digest — never rebuild on a host** | reproducible builds + a base-OS security-refresh signal |

The pin-bot/registry path (the deploy contract) is *why craig isn't rebuilt
constantly* — hosts pull the stored artifact, they don't build. Pinning the
**base** images does **not** change that: the base digest is a *build input*. Its
only effects are (a) `docker build` is now reproducible, and (b) when Renovate
refreshes the base digest it edits the `Dockerfile`, which re-triggers
`craig:build` → a new artifact → a `pin/craig` PR. That is a **legitimate,
non-circular** rebuild (a real input changed), and it is welcome — see §6.

> **Net:** the deploy path stays "build once, pull by digest." Base pinning adds
> a reproducibility guarantee and a real base-patch rebuild stream. It does **not**
> turn craig into a rebuilt-on-every-deploy image.

## 3. What craig received vs. lacked (update streams)

| Layer | Before | After (this change) |
|---|---|---|
| Custom image digests (`craig`, `craig-export`) | ✅ pin-bot | ✅ pin-bot (unchanged) |
| Base images (`ubuntu`, `debian`) | ❌ bare tags → **no** refresh, no CVE signal, ADR-0010 violation | ✅ tag+digest, Renovate-refreshed on the normal cadence + `docker:pinDigests` enforces it |
| Upstream Craig (git SHA) | ⚙️ manual, by design | ⚙️ manual, by design (Renovate can't track a git checkout) |
| Node/yarn/pm2 | ⚙️ manual, locked to upstream | ⚙️ manual, locked to upstream |
| `postgres`, `redis` (digest+major) | ✅ pinned; majors held | ✅ **postgres 18 / redis 8** — majors actioned 2026-06-19 (§8); digests Renovate-refreshed |
| `nginx` / `netbird` sidecar | ✅ Renovate (shared estate digests) | ✅ unchanged |

## 4. How craig should have been implemented from the start

Short list — craig is otherwise exemplary:

1. **Base images digest-pinned from day one.** Every `FROM` should have been
   `…@sha256:…`. Root cause: the `FROM` lines were authored as bare tags and the
   initial digest was never added; Renovate's `dockerfile` manager only
   *refreshes* an existing digest (the `docker:pinDigests` preset is what *adds*
   one to a bare tag), so nothing ever pinned them. The python-based siblings
   (whisper/dnd-worker/claude/…) were pinned at onboarding and got the refresh
   stream for free; craig slipped through. **`docker:pinDigests` is now in
   `extends`** so this class of miss cannot recur silently.
2. **A minimal test/smoke gate.** craig is the *only* custom image with **no
   `:test` job** (ADR-0031 addendum flags this — its `:build` change-list is the
   sole guard against under-trigger). The `grep` guards catch *one* upstream
   drift (the flock idiom); nothing checks the entrypoint's config rendering or
   the exporter's `psql`/cook flow. At minimum `shellcheck`/`bash -n` on
   `entrypoint.sh` + `export-recordings.sh` (free, catches quoting/syntax
   regressions); ideally a boot-smoke that runs the image against a throwaway
   postgres and asserts `prisma migrate deploy` succeeds and the download
   `/health` answers. This is the single highest-value craig improvement.
3. **Upstream-SHA drift visibility.** The git-SHA pin is correct (manual by
   design) but *invisible* — nothing signals when `CraigChat/craig` has moved
   ahead. A Renovate **custom-regex manager** (or a tiny scheduled check) could
   watch the pinned SHA against upstream and post drift to the dependency
   dashboard (visibility, no auto-PR).
4. **A recorded postgres-major path.** `postgres:15` is pinned on a persistent
   NVMe volume; postgres refuses to start across a major on an older data dir, so
   15→16/17/18 is a `pg_upgrade`/dump-restore migration, not a Renovate merge.
   That expectation should be written down (it now is — §5).

## 5. The way forward — per-layer update policy *(superseded by §0's table, 2026-09-01 — the POLICY per layer carried over, the mechanisms did not)*

| Layer | Pin | How it updates | Cadence / decision |
|---|---|---|---|
| **Base images** `ubuntu:24.04` ×2, `debian:bookworm-slim` | tag+digest ✅ + `docker:pinDigests` enforced | Renovate refreshes the digest → `craig:build` re-triggers → pin-bot opens `pin/craig` → you merge | **Routine, normal cadence** — *not* throttled; the rebuild is legitimate (§6) |
| **Base MAJOR** (next = ubuntu 26.04, debian trixie) | — | ubuntu-major **held in `renovate.json`** (no PR/noise); debian-major still surfaces | **Deliberate, reviewed migration** — 22.04→**24.04 done 2026-06-26** (§9); the next LTS (26.04) is adopted deliberately (CI gates the build), not auto |
| **Upstream Craig** (git SHA) | raw SHA | Manual bump: re-run the Dockerfile `grep` patch-guards, then **verify the bot is ONLINE in Discord** after deploy | **Deliberate, reviewed event** — when a Discord-API compat break forces it; optional dashboard drift-nudge for visibility |
| **Node 18.18.2 / yarn 1.22.22 / pm2 5.4.3** | ENV/RUN pins | Manual, in lockstep with the upstream-Craig bump (matched to its `install.config`) | **Deliberate** — moves only when the SHA moves |
| **`postgres:18`** (was 15) | tag+digest | Renovate refreshes the 18-line digest | Digest = routine; **major = a backup-first dump/restore migration** (ADR-0032 pattern). 15→18 done 2026-06-19 (§8 = the runbook); a future 18→19 follows it |
| **`redis:8`** (was 7) | tag+digest | Renovate refreshes the 8-line digest | Digest = routine; major is **our own call** (upstream floats a bare `redis`, no major to track) — 7→8 done 2026-06-19 (§8); ephemeral ⇒ a recreate, estate-consistent with nextcloud |
| **`nginx` / `netbird` sidecar** | tag+digest | Renovate (shared estate digests) | Routine |
| **`craig` / `craig-export`** (custom) | tag+digest | pin-bot on rebuild (ADR-0031), **independent pins** | Merge the `pin/craig` **or** `pin/craig-export` PR (independent since #344; terminal since #224) |

## 6. On rebuilds — circular vs. legitimate

A fair question when pinning the bases: *doesn't the pin-bot/registry exist so
craig **isn't** rebuilt constantly?* Yes — but that targets **circular** rebuilds,
not legitimate ones. Two kinds were eliminated:

1. **Rebuild-per-deploy** — solved by the registry: hosts pull the stored
   artifact by digest, they never `docker build`.
2. **The pin-churn loop** (#224) — merging a `pin/craig` PR used to re-trigger
   `craig:build`, producing another pin PR, forever. Fixed by scoping
   `:build`/`:pin` to *image inputs* only (Dockerfile + COPYed code, **not**
   `compose.yaml`), so a pin merge changes only `compose.yaml` → no rebuild.

A base-digest refresh is **neither**. It's a real change to a real build input
(the OS layer craig compiles on), and rebuilding is the correct, desired response
— that *is* the security stream. So the policy is deliberate: **prefer the clean,
standard process (pin → normal Renovate refresh → rebuild → pin) over contriving
to avoid a non-circular rebuild.** We do not group/throttle craig's base refreshes
to shave rebuilds; an extra honest rebuild beats a bespoke exception to the
estate's standard update flow.

The one caveat is craig's missing test net (§4.2): every `pin/craig` merge still
needs the manual **bot-ONLINE-in-Discord** check, because the deploy loop can't
see Discord-side health. That argues for *building the smoke test*, not for
*throttling the rebuilds*.

## 7. Open follow-ups (not in this change)

1. **craig smoke/test gate** — *largely superseded 2026-09-01*: the store build
   gates pre-merge (full compile + the grep guards fail `flake check`), and a
   process-level boot smoke — migrate + pm2 + /health against a throwaway
   postgres — ran at the migration ([[service-shape-migrate-craig]] Log). Still
   open: no PERMANENT boot-smoke gate (the forge runner cannot carry VM tests —
   3 GiB cap), so a boot-only regression still lands before it reds.
2. ~~**Upstream-Craig SHA drift nudge**~~ — **DONE 2026-09-04** (§10). It landed as
   more than a nudge: the press *moves* the rev on its tracked branch and reports the
   v3 line's drift in the same receipt clause.
3. ~~**postgres-major migration runbook**~~ — **DONE 2026-06-19** (§8): the
   15→18 migration is recorded as the reusable runbook (pause deploy + kopia
   timers, hot dump, out-of-band restore into a fresh pgN volume, verify).

## 8. Datastore-major migration record (2026-06-19)

Both craig datastore majors were actioned in the Renovate non-routine sweep.

**Premise correction.** Upstream `CraigChat/craig` (our pinned SHA `b03e1f51`)
pins *neither* postgres nor redis — its `docker-compose.yml` uses bare
`image: postgres` / `image: redis` (float to `:latest`). So craig's `postgres:15`
/ `redis:7` were always **our own explicit pins** (ADR-0010), not an upstream
contract (the old "bee1/upstream contract" compose comment was wrong). The only
hard upstream pin to actually mirror is **Node `18.18.2`** — the ubuntu base is *our*
choice (24.04 since 2026-06-26, §9; the next major stays held in renovate.json).

**redis 7→8 (#253)** — a plain digest-pinned tag bump. craig-redis is ephemeral
(no volume, not backed up, reconstructible — `docs/runbook-backups.md`), so a
major is just a container recreate; redis 8 is estate-consistent (nextcloud).
Loop-driven, verified by the bot reconnecting cleanly (no manual steps).

**postgres 15→18 (#254)** — a hand-run **out-of-band dump/restore** (a newer
major refuses to open an old-major data dir, so a bare tag-bump PR would crash
the pod → rollback). **18 (Debian)** chosen: estate-consistent (n8n runs pg18);
Debian keeps **uid 999** (matches the tmpfiles rule + restored ownership) and
ships glibc **`en_US.utf8`** (the DB locale) — **never alpine** (uid 70, musl, no
`en_US.utf8`). pg18's version-scoped `PGDATA` (`/var/lib/postgresql/18/docker`) +
relocated `VOLUME` is why the compose mount became the **parent**
`/var/lib/postgresql`, not `…/data`.

### The reusable pg-major runbook (closes §7.3)

1. **Author** the compose PR (Debian `postgres:N@digest` + parent mount) — don't merge yet.
2. **Pause both** timers on msa2: `manamesh-deploy-pull.timer` *and*
   `kopia-backup-craig.timer` (the kopia job also stop→snapshots→starts the pod, so
   pausing only the deploy loop is **not** enough). Confirm neither has a next-elapse.
3. **Hot `pg_dumpall`** from the running `craig-db` → `/root/*.sql`; record per-table
   row counts as the reference (`information_schema.tables` + `query_to_xml` count).
   **Also capture the live pw** (`docker exec craig-db printenv POSTGRES_PASSWORD`
   → a root-only file, `shred` after) for the step-6 auth test — no sops/YubiKey.
4. **Stop the pod** (`systemctl stop manamesh-pod-craig.service`); confirm no craig
   containers remain *before* touching the data dir.
5. **Move** `/var/lib/craig/postgres` → `…postgres.pg15.bak`; recreate the dir empty
   `0700 999:999`.
6. **Restore out of band** into a standalone `postgres:N` (throwaway bootstrap pw —
   note `openssl` is absent on msa2, use `/dev/urandom`+`sha256sum`), mounting the
   **parent** `…/postgres:/var/lib/postgresql`. Restore with
   `psql -U postgres -v ON_ERROR_STOP=1` (else a failed `CREATE DATABASE` silently
   exits 0). Verify: uid 999, `en_US.utf8`, table count, per-table counts ==
   reference, craig role superuser, and **SCRAM auth as craig over TCP** with the
   step-3 pw. Stop+rm the standalone (data persists in the bind-mount).
7. **Merge** the PR → gate → `deploy` FF.
8. **One-shot manual deploy** (timer still paused): `systemctl start
   manamesh-deploy-pull.service`; the switch starts the pod on the populated pgN
   dir → `prisma migrate deploy` is a **no-op** (`_prisma_migrations` restored).
9. **Verify** — the deploy loop's health-check does **not** probe the craig pod (msa2
   `extraHealthChecks` = `tank.automount` only), so *you* are the health check:
   `craig-db` healthy on pgN, bot ONLINE in Discord, prisma "no pending migrations",
   exporter writes, `craig.manamesh.org` serves, Gatus green.
10. **Resume** both timers. Keep `postgres.pg15.bak` + the dump (+ Kopia) a few days
    as rollback, then remove. **Rollback is manual** — move `.bak` back and `git revert`
    the PR on `deploy` *before* resuming the loop, or the next tick re-applies pgN.

## 9. ubuntu base-major migration + pin decouple (2026-06-26)

Two coupled changes in one PR — actioning the long-held ubuntu major surfaced (and required
fixing) the pin-bot's craig/craig-export coupling.

**ubuntu 22.04 → 24.04** (both `FROM`s). A *deliberate, reviewed* OS-major migration — unlike a
digest refresh, a major moves the whole build toolchain (apt deps, gcc that compiles `cook/*.c`,
the glibc the prebuilt Node 18.18.2 tarball links against). De-risked before merge: verified the
24.04 packages exist (`fdkaac` 1.0.0 in **multiverse** — enabled by default in the `ubuntu` image,
exactly as on 22.04; `dbus-x11` real), and that craig's main container runs as **root** (no clash
with 24.04's new default `ubuntu:1000` user — only the *exporter* runs `user: 33:33`, a separate
debian image). The Node 18.18.2 / yarn / pm2 pins are **unchanged** (still mirroring upstream's
`install.config`). The build itself is the gate: a failed `craig:build` on 24.04 (a missing apt
pkg, a `cook/*.c` compile break) ships **nothing** (the image is never pushed/pinned), so the
runtime risk is bounded to the post-deploy manual E2E. The **next** major (26.04) stays held in
`renovate.json` — adopted the same deliberate way, not auto.

**pin-bot decouple (closes #344 Bug 2).** Previously `PIN_MAP["craig"]` mapped *both* images and
`craig:pin` `needs: [craig:build, craig-export:build]`, bumping both compose lines in one
`pin/craig` PR. That coupling meant a craig-only change (like this ubuntu bump) couldn't pin —
`craig:pin` couldn't resolve `craig-export:<newsha>` (the exporter didn't rebuild), and the
exporter's own `exporter/**/*` trigger glob matched nothing directly in `exporter/` (GitLab's
`dir/**/*` skips them). Now `craig` and `craig-export` are **independent** `PIN_MAP` entries with
independent `:build`/`:pin` jobs; `repin()`'s trailing-colon regex already kept the two compose
lines separate, so each pins only its own. The exporter glob is fixed to `exporter/**` (matching
ADR-0031 §Scope, which already specified it). A craig-only or exporter-only change now opens a
single-image pin PR; a change touching both opens two.

> **Note:** the exporter image's pending #298 debian-base rebuild was **not** landed here (debian
> digest unchanged → no trigger). With the glob fixed it's now a trivial one-touch follow-up
> (edit any `app/craig/exporter/` file → `craig-export:build`+`pin` fire on their own).

## 10. What "the latest version of craig" actually is (surveyed 2026-09-04)

Session 33 of [[estate-nix-native]] set out to make the upstream pin move with the press and
found the premise it had been carrying was gone. Recorded here because every future bump
starts by asking this question again, and the answer is not the one anybody expects.

**Upstream publishes no version. Not a stale one — none.** Measured against GitHub and ghcr
on 2026-09-04:

| signal | what is actually there |
|---|---|
| GitHub releases | **0** — `/releases/latest` → 404, none ever published |
| GitHub tags | **0**, on any line |
| `package.json` `version` | absent on the v2 line; `0.0.0` on `master` and `next` |
| image identity | `ghcr.io/craigchat/craig:master`'s config carries **no OCI labels at all**; the only version is the build-arg `CRAIG_VERSION=<github.sha>` |
| published tags | branch names — `master`, `next`, `next-dockerfiles`, one dependabot branch. `.github/workflows/docker.yml` tags `sanitizeTag(refName)`, reserving `latest` for a manual dispatch and a version tag for a release; **neither has ever fired** (`:latest` → 404) |
| what upstream tells self-hosters | `docker-compose.yml`: `image: ghcr.io/craigchat/craig:${CRAIG_IMAGE_TAG:-latest}` — a tag that does not exist in their own registry |

So craig's "version" is a commit, and the only question is which line it sits on. The estate
tracks **`v2`** — the branch our build is written for, frozen by upstream at `1bad4848`
(2026-08-03) when v3 took `master`. The v2 branch has no docker workflow at all; the ghcr
images are a v3-line artefact.

**What changed on master, and why it is a migration rather than a bump.** `feat!: v3` (#328)
merged 2026-08-30: **650 files, +63262 −41306**. yarn → pnpm + turbo + tsdown; new apps
(`ferret`, `kitchen`, `botctl`, `ennuizel-streamer`); node 24; changed docker mount paths;
`patches/`; a rewritten `Dockerfile`. **Both** of our grep-guarded flock patches lose their
target — `cook.sh` and `apps/download/` are gone — so the guards would fail the build, which
is exactly what they are for. Master's own README is titled `# craig-next` and calls itself
*"an intermediary repository… eventually this will be moved to the main repo once all apps
are migrated"*, and the line has been hot-fixed daily since the merge.

**The trigger to revisit is upstream naming a version** — a published release, a tag, or a
real `:latest` on ghcr. Until then the press reports `master`'s head and its distance in
every receipt, and the hop is [[craig-v3-hop]].

**The 3-commit v2 hop this session took, as a worked example of the class:**
`b03e1f51` → `1bad4848` touched `apps/bot/package.json`, `recording.ts` (+39 −4),
`refreshPatrons.ts` and `yarn.lock` (+107 −1). `@prisma/engines-version`
(`5.12.0-21.473ed312…`) and `install.config.example`'s `NODE_VERSION=18.18.2` are
byte-identical at both revs, so the two lockstep layers did not move; the yarn.lock change is
why `craigYarnHash` must be recomputed **from the fetched tree** in the same write. The rev
was built before the press ever saw it — a source move is a rebuild, and its failure mode is
a red gate rather than a held line.

## 11. The one lock entry that decides the press's PATH (measured 2026-09-04)

The v2 hop above did **not** land on the press that followed it: craig was held at point 2
with `prefetch-yarn-deps rc=1`, and the reason the receipt printed was a lie of omission —
`rm: cannot remove '/tmp/tmp.kMyzVLpQRP': Directory not empty`, which points a reader at
`/tmp` for a fault that has nothing to do with it. The real error, recovered by re-running
the tool as `prefetch-yarn-deps <lock> --builder` (that mode has no cleanup, so nothing is
masked):

```
Error: spawn tar ENOENT
  cmd: 'tar --owner=0 --group=0 --numeric-owner --format=gnu --sort=name --mtime=@1
        --mode u+w -C cd792c8e….tmp -cf cd792c8e… .'
```

**One entry in 1039 sends the prefetcher down a branch that needs `tar`:**

```
"eris@github:CraigChat/dysnomia#cd792c8ee75970bb44d33baafb6c6ff7123e86f9":
  resolved "https://codeload.github.com/CraigChat/dysnomia/tar.gz/cd792c8e…"
```

craig's own fork of its Discord library. Every other line is a registry tarball, which
`downloadFileHttps` streams straight to disk; a `codeload…/tar.gz/` URL instead takes
`downloadGit`, which runs `nix-prefetch-git` and then **packs the fetched repo with `tar`** —
and `prefetch-yarn-deps`' own wrapper prefixes only `nix-prefetch-git` and coreutils, so
`tar` (and `nix-hash`, for its hashing step) come from whatever PATH invokes it. A developer
shell has both; the press's systemd unit had neither declared. Measured three runs for three
on msa2, one variable held — same lock, same tool store path, `tar` on the PATH → rc=0 and
the known-good `sha256-Vwyfj…Fz1M=`; off it → rc=1.

Two mechanisms shipped with the fix ([[craig-upstream-on-press]]): `pkgs.gnutar` in the
press's wrapper, and `REQUIRED_TOOLS` in `update-press.py` — every binary the press shells
out to *plus the two it inherits through this tool* — refused **by name at point 0**, before
anything is touched. The masking itself is upstream's and is now named in the receipt rather
than diagnosed from scratch: `prefetch-yarn-deps` runs four download workers under one
`Promise.all` and cleans up in a `finally`, so when a worker throws the other three keep
writing into the temp dir the `finally` is deleting (`Directory not empty`) — and a throw
inside `finally` **replaces** the pending exception, destroying the cause.

**What this means for craig specifically:** the `eris` line is the estate's only lock entry
on that branch, so craig is the only pin whose prefetch can notice such a gap. If the v3 hop
([[craig-v3-hop]]) lands, it moves to pnpm and this entire path is replaced — re-ask then
which binaries the new prefetcher inherits rather than assuming the answer carries over.
