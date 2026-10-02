# app/quartz-builder — the campaign sites' publish image (no pod)

A **CI-only tool image** (no compose, no sidecar, no unit of its own): Quartz's source tree at
one pinned commit with its `node_modules` baked in at `/opt/quartz`, plus slim node 22, bash,
coreutils, sed, grep, rsync, a CA bundle, git + git-lfs, `lfs-pointer-guard`, `quartz-no-analytics`
and `analytics-guard`. The `publish` jobs of `ci/recording-publish.yml`,
`ci/recording-pipeline.yml` and `ci/recording-meetings.yml` run on it: they copy the tree
(`cp -aL /opt/quartz /tmp/quartz`), overlay the content repo's `quartz.config.ts` /
`quartz.layout.ts` / `quartz-plugins/` exactly as they always did, and build with
`node quartz/bootstrap-cli.mjs build`. Nothing is cloned or npm-installed at publish time any
more (before 2026-09-03 every publish spent ~17 s of its 22 s fetching Quartz from GitHub by
tag name and 581 packages from npmjs).

**It is a nix build** (`image.nix`, ADR-0075 — [[ci-image-quartz-builder]], 2026-09-03), on the
mold `app/dnd-worker/image.nix` proved: `hosts/msa2/ci-images.nix` docker-loads it onto msa2's
daemon as `quartz-builder:ci` at every converge — the daemon the runner creates every job
container on — and the templates name it with `pull_policy: never`. No registry, no Dockerfile.
Rollback is the previous generation's loader. `checks.quartz-builder-fixture` builds a
two-page vault with the same tree in the gate, at a subpath `baseUrl`, and asserts the site it
emits (relative links, the subpath in every absolute URL, no root-absolute `/static/`
reference — the failure shape of the July v5 cut).

## Versions — what moves, what holds

- **Quartz** is `quartzRev` + `quartzHash` in `image.nix`, with `trackedRef = "branch:v4"`
  beside them. "Latest" in Quartz's own practice is the head of the major's branch (upgrading
  is a branch pull; tags are rare snapshots — v4.5.2 sits 46 commits behind the v4 head), so
  the press moves the rev to that branch head (the git-rev walker class, live since
  2026-09-04, [[craig-upstream-on-press]]). `package.json` and
  `package-lock.json` here are the pinned rev's, byte for byte — the build `cmp`s them against
  the source and fails on drift, so a rev move refreshes both files with it.
- **Node** is the package set's `nodejs-slim_22` (upstream's `.node-version` is 22 on every
  branch) and moves with every press.
- **A major holds.** v5 is a hold with a reason, not a pending bump, and the reason was
  re-checked on 2026-10-01 ([[quartz-v5]]). The absolute `/static/contentIndex.json` fetch
  that reverted the 2026-07-16 cut (404 under `vault.manamesh.org/<slug>`) was a fault of the
  `v5.0.0` tag that cut pinned: upstream fixed it two days after the tag, and v5's branch head
  serves under a subpath without it. The plugin lockfile left v5's tree in July; its config is
  still YAML. What holds the pin is the move itself: every content repo speaks v4's config
  dialect, one carries a v4 plugin, and the fixture check asserts v4's shape. A major flips by
  a session that migrates the content repos and passes the fixture check, like a postgres
  major — that work is queued as [[quartz-v5]].

## LFS files under `vault/`

The jobs check out with `GIT_LFS_SKIP_SMUDGE=1` — an unguarded checkout would smudge every
historical recording — so a vault's images and PDFs arrive as Git LFS pointer text unless the job
fetches them. The image carries what that fetch needs: git, git-lfs, and the `[filter "lfs"]` block
in `/etc/gitconfig` (the `dnd-worker` mold; without the block `git lfs pull` fetches nothing and
exits 0). The pull is `git lfs pull --include="vault/**"`, through origin — the runner's
job-token URL — so recordings outside `vault/` are never fetched.

`lfs-pointer-guard <dir>` is the failure signal: exit 0 when no file under `<dir>` is an LFS
pointer, 1 when some are (it names them), 2 when it could not look (missing or empty directory,
grep failure). The jobs run it on `public/` before `rsync`, so a pointer that survives any route
fails the job and the served site stays as it was. `checks.quartz-builder-fixture` fires all
three exits and asserts the gitconfig against git-lfs itself (an empty config must fail).

## No analytics

No published site loads analytics. Quartz's stock settings switch Plausible on, and the meetings
site — the one repo with no settings of its own — made every reader's browser load
`plausible.io`'s script ([[meetings-site-analytics]]). The image carries two tools against that.
The switch is made in the settings and not in Quartz's code (Daniel, 2026-10-02), so the same
step carries to v5, whose settings are YAML: the image that bakes v5 ships the same name for its
own dialect.

- `quartz-no-analytics <quartz tree>` appends one line to the tree's `quartz.config.ts` that sets
  `analytics` to null after whatever the file said, so a repo's own value never reaches the
  build. Exit 0 when it did; exit 2, with nothing written, when there is no settings file or it
  does not end in the single `export default config` line every v4 config has.
- `analytics-guard <dir>` reads a built site's script files, which is where Quartz writes every
  provider's loader, for the strings in `analyticsMarkers` (`image.nix`). Seven of Quartz's
  eleven providers take a host from the settings, so each provider is named by its default host
  and by a string its loader carries on any host. Exit 0 when none is there, 1 when one is (it
  names the file and the marker), 2 when it could not look — no such directory, no script file
  in it, or a failed grep.

**What the guard cannot see:** a loader that other code puts on a page — a repo's own plugin, a
script written into a note as HTML. It reads script files only, so a note that mentions
plausible.io in its text passes.

`checks.quartz-builder-fixture` builds its site the way a publish job does — the settings step,
Quartz, the guard — and then fires every other exit: the stock settings without the step are
refused by name (`plausible.io`); one site per provider in the tree's own list, each on a host
of its own, is refused, so a provider upstream adds fails the gate until the markers know it; a
provider on its own host followed by the settings step builds clean of that host; and both
tools' refusals answer 2.

All three publish jobs run `quartz-no-analytics /tmp/quartz` after the repo's settings are laid
over the tree, and `analytics-guard /tmp/quartz/public` before `rsync`, beside
`lfs-pointer-guard` — so a settings file the tool does not know, or a built site that still
carries a loader, fails the job and the served site stays as it was.

## Re-publishing a site

A site is rebuilt by a push to its repo's `main` that touches `vault/**` or the settings files —
or by a pipeline made on `main` by hand, which needs no commit, because `rules: changes` counts
as true for a pipeline that no push made:

```sh
glab api --hostname gitlab.manamesh.org -X POST "projects/campaigns%2F<repo>/pipeline?ref=main"
```

The job log is the receipt: the image line with `pull policy of [never]`,
`quartz-no-analytics: analytics switched off`, Quartz's `Emitted N files`, and both guards'
lines. The served files under `/var/lib/sites/<site>/<slug>/` on msa2 then carry the job's
time. A change to the image or to a publish template reaches a site only at its next publish,
so a session that changes either re-publishes every site and reads each log (2026-09-24,
2026-10-02). The publishing repos are the `campaigns/` projects whose `.gitlab-ci.yml` includes
one of the three templates; `SITE` and `SLUG` there say where each one lands.

## What the job still reaches

Every job reaches the content repo's own GitLab for the `vault/` LFS pull (above) — the
checkout's origin, nothing new. Beyond that, the repos that ship their own `quartz.config.ts`
publish with **no network at all**.
meeting-minutes builds on the stock config, whose `CustomOgImages` emitter fetches two Google
fonts at build time (`quartz/util/og.tsx`, cached only within the job) — pre-existing, unchanged
here, and the same class as every site's `fontOrigin: googleFonts` for readers. That fetch is
the reason the image carries a CA bundle: the first landing left it out and meeting-minutes'
publish failed in `fetchTtf` (2026-09-03, before rsync — nothing served changed).

## What "the same site" means

A re-publish of unchanged content does not reproduce the served tree byte for byte, and that
is Quartz's doing, not the image's: two builds from the same tree and inputs, offline, differ
in pages where the Explorer component's per-page element ids (`explorer-N`) were numbered in
a different emit order (measured 2026-09-03: 2 of 124 avernus pages between two runs; 97
against the June build). Assets, `static/contentIndex.json` and the page bodies are
identical. So the witness for this image is the job log (the image line, `pull policy
[never]`, the emit summary) and a served page — never a tree checksum.

## Backup — EXEMPT
No durable state: the image is a pure derivation, rebuildable from git. No Kopia source — a
conscious skip, recorded here.

<!-- graph:begin -->
## Estate graph

- Related: [dnd-pipeline](../../docs/dnd-pipeline/README.md)
<!-- graph:end -->
