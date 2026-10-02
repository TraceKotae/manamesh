# app/quartz — the published sites' Quartz v5 image (no pod)

The estate's notes and campaign wikis are published as websites by **Quartz**, which turns a vault of
Markdown notes into pages. This folder is the image a site's publish job runs in when it is built
with Quartz v5: Quartz itself, the site's fonts and the libraries its pages use, and one script,
`quartz-publish`, that builds a content repo's `vault/` and writes it where the site is served. A
reader's browser asks the site for everything — nothing on a page comes from a third party.

Quartz v4 still builds the sites that have not moved yet, from [`app/quartz-builder/`](../quartz-builder/README.md);
the move is [[quartz-v5]], one group of sites at a time.

## Which sites it builds

The meetings site (`vault.manamesh.org/meetings/`), whose publish job in `ci/recording-meetings.yml`
names `quartz:ci` ([[quartz-v5-pilot]]); that template is included by meeting-minutes alone. It moved
in the change after the one that loaded this image — a job that names something new in an image
lands after the image, never with it. The other six sites stay on v4 until their sessions move them.

## How a site is published

A publish job is the vault's LFS pull and one line:

```yaml
image: { name: quartz:ci, pull_policy: never }   # loaded: app/quartz/image.nix
script:
  - git lfs pull --include="vault/**"
  - quartz-publish
```

with `SITE` (`vault` or `dndlog`), `SLUG` (the path under that site) and `CAMPAIGN` (the title, for a
repo with no settings) set by the content repo's `.gitlab-ci.yml`. `quartz-publish` then:

1. refuses a repo that still carries v4's settings (`quartz.config.ts`, `quartz.layout.ts`,
   `quartz-plugins/`) — a repo moves to `quartz.config.yaml` in its own change;
2. copies the image's Quartz tree, and lays the repo's `quartz.config.yaml` over it — or, for a repo
   with none, upstream's own defaults with the repo's title. Never no file at all: Quartz v5 answers
   that by building its defaults silently, with upstream's address and analytics on;
3. runs the settings step (below), builds, and refuses a build in which Quartz reported a fault but
   exited 0 (below);
4. adds the site's own fonts and libraries and points the pages at them (below);
5. runs three guards on what it built — `lfs-pointer-guard`, `analytics-guard` (shared with v4, whose
   [README](../quartz-builder/README.md) describes them) and `outside-guard` — and only then
   `rsync --delete`s the site into `/var/lib/sites/<SITE>/<SLUG>/`.

Every refusal comes before the rsync, so the served site stays as it was. The job log is the
receipt: the settings step's line, Quartz's `Emitted N files`, each guard's line and
`quartz-publish: published …`. Exit 2 means it could not run (an argument, `SITE`, `SLUG`, no
`vault/`, v4 settings), 1 that it refused what it built.

## Settings

A repo's look lives in its `quartz.config.yaml`, Quartz v5's own format (upstream's
`quartz.config.default.yaml` is the reference). The settings step (`settings.mjs`) changes only what
the estate owns, as a YAML document so the file's comments survive:

- **the address** — `baseUrl` is `<host>/<SLUG>`, whatever the repo says;
- **the title** — only for a repo with no settings, from `CAMPAIGN`;
- **fonts from the site** — the theme's `fontOrigin` and the fonts plugin's own `fontOrigin` are
  set to `local`, and settings that name a font family the image does not carry are refused, because
  the page would fall back to the reader's system font without a word. The image carries Quartz's
  own three: Schibsted Grotesk, Source Sans Pro and IBM Plex Mono;
- **no analytics** — `configuration.analytics` is set to null whatever the settings say (Daniel,
  2026-10-02: *"yes lets do it in settings - v5 proof."*). The same step is installed as
  `quartz-no-analytics <tree>`, the name v4's switch has.

## What Quartz reports and the publish refuses

Quartz v5 exits 0 on several faults (the goal's Briefing, measured 2026-10-01): a plugin that throws
while loading, one that is not installed or is not a plugin, an emitter that fails, two notes that
land on one address. `quartz-publish` reads Quartz's log for those words and refuses the build — it
reads Quartz's own wording, which is why the gate fires three of them on every rebuild of the image.
Quartz's warnings that it could not fetch the fonts for the link-preview images (the OG-image
plugin, which fetches them from Google at build time) stay warnings: the images are left out and the
site is published.

## Served from the site

Daniel, 2026-10-02: *"i actually prefer of having the dependancies loaded from inside the mesh"* —
*"we host the stuff fetched in-mesh (font/graph etc.)"*. Quartz and its plugins make a reader's
browser fetch from three outside hosts. Measured on the pinned tree with a headless browser:

| what | asked of | on which pages |
|---|---|---|
| the fonts | `fonts.googleapis.com` | every page |
| KaTeX's stylesheet and copy script | `cdn.jsdelivr.net` | every page |
| d3 and pixi.js, for the graph | `cdn.jsdelivr.net` | every page that shows the graph |
| Mermaid | `cdnjs.cloudflare.com` | pages with a diagram |

The image carries all of it ([`site-libs.nix`](site-libs.nix)): the libraries below `static/lib/`
at the path their CDN serves them from, the fonts below `static/fonts/` with their `@font-face` rules
added to the stylesheet Quartz offers for exactly that (`quartz/styles/custom.scss`). The publish then
rewrites the two CDN prefixes in the pages and scripts it built to `/<SLUG>/static/lib/…` and drops
Quartz's preconnect to cdnjs. That is a change to what Quartz emitted, not to Quartz's code; the
fonts alone switch in the settings.

`outside-guard <site> /<SLUG>` refuses a site whose pages, stylesheets or scripts still name a CDN
host from its list (`cdnHosts` in `image.nix`), or name a library address the site does not carry —
which is what a Quartz move that makes a plugin ask for a different library looks like. Exit 0 clean,
1 refused (each hit named), 2 could not look.

`site-probe.mjs` is the measurement behind it: it opens pages in headless Chromium and reports every
request a page made to anybody but the site, read from Chromium's own net log (Chromium's background
traffic carries no page as its initiator and is not counted), and whether the math, the diagram, the
graph, the search and the explorer were drawn. The gate runs it on every rebuild; by hand, against a
live site from an admin station:

```sh
node app/quartz/site-probe.mjs --chromium "$(command -v chromium)" \
  --url https://vault.manamesh.org/meetings --page "" --page <a note> --expect "":graph --expect "":search
```

**What none of this can see:** something a note itself embeds from outside — an image linked by its
web address, a video embed — which is the note's content and is published as written; a preconnect,
which the probe does not see in a sandbox with no network (the guard's host list does); and a host
that is not on the guard's list, which only the browser run finds, on the pages it opens.

## Versions — what moves, what does not

- **Quartz** is `quartzRev` + `quartzHash` in `image.nix`, `trackedRef = "branch:v5"`: the press moves
  it to the head of v5's branch and refreshes the vendored `package.json` and `package-lock.json` from
  that tree in the same write (the version rule in v4's recipe header holds for v5). The plugins are
  npm packages in that lockfile and move with it. v5's branch moves; a head that breaks the build or
  the gate's test stops that press at its gate.
- **The site's libraries and fonts** are seven npm files in `site-libs.nix`, each checked against
  the integrity npm publishes for it: KaTeX 0.16.11 and Mermaid 11.4.0 — the versions the plugins name
  — d3 7.9.0 and pixi.js 8.22.0 for the majors the graph plugin names, and the three Fontsource font
  packages. The press has no route for an npm file, so these move by hand (Daniel, 2026-10-03) until
  it learns one ([[press-npm-pins]]); the gate's test turns red when a Quartz move makes a plugin ask
  for an address they do not answer.
- **Node** is the package set's `nodejs-slim_22` and moves with every press.

## Re-publishing a site

A site is rebuilt by a push to its repo's `main` that touches `vault/**` or `quartz.config.yaml`, or
by a pipeline made on `main` by hand — `rules: changes` counts as true for a pipeline no push made:

```sh
glab api --hostname gitlab.manamesh.org -X POST "projects/campaigns%2F<repo>/pipeline?ref=main"
```

A change to this image or to a publish template reaches a site only at its next publish, so the
session that changes either re-publishes the sites it touches and reads each log.

## The gate's test

`checks.quartz-fixture` (`flake.nix`) runs this image's `quartz-publish` on fixture repos in the build
sandbox, with no network, and opens what it wrote in headless Chromium. It asserts the addresses
(lowercase, a redirect page at each old one, the sub-path in every absolute address and never
upstream's), that every page asks only the site and draws what it should, and fires every refusal
once: the stock defaults and each analytics provider of the tree's own list, v4 settings, a plugin
that is not installed, one that throws, two notes on one address, a font the site cannot serve, and
the guards' own exits. It is rebuilt when the image or the test changes.

## Backup — EXEMPT

No durable state: the image is a pure derivation, rebuildable from git. No Kopia source — a conscious
skip, recorded here.
