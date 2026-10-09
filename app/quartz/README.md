# app/quartz — the published sites' Quartz v5 image (no pod)

The estate's notes and campaign wikis are published as websites by **Quartz**, which turns a vault of
Markdown notes into pages. This folder is the image a site's publish job runs in when it is built
with Quartz v5: Quartz itself, the site's fonts and the libraries its pages use, and one script,
`quartz-publish`, that builds a content repo's `vault/` and writes it where the site is served. A
reader's browser asks the site for everything — nothing on a page comes from a third party.

Quartz v4 still builds the sites that have not moved yet, from [`app/quartz-builder/`](../quartz-builder/README.md);
the move is [[quartz-v5]], one group of sites at a time.

## Which sites it builds

- **The meetings site** (`vault.manamesh.org/meetings/`), whose publish job in
  `ci/recording-meetings.yml` names `quartz:ci` ([[quartz-v5-pilot]]); that template is included by
  meeting-minutes alone. It moved in the change after the one that loaded this image — a job that
  names something new in an image lands after the image, never with it.
- **A repo of `ci/recording-pipeline.yml` that carries a `quartz.config.yaml`.** That template is
  shared by the four vault repos — obsidianbuddy, manamesh-vault, research-de and avernus-dm-vault —
  so it carries two publish jobs and the repo's own file decides which one runs: with a
  `quartz.config.yaml` at its root the repo is built here (`publish`), without one by v4
  (`publish-v4`). A repo moves in one commit — the YAML in, `quartz.config.ts` and
  `quartz.layout.ts` out — and goes back with that commit's revert; no repo carries a switch that
  outlives v4 ([[quartz-v5-vault-sites]]). All four moved on 2026-10-03, and the way back was fired
  once, on manamesh-vault: its revert put the v4 site back word for word, and the move was made
  again. Whether a repo carries the file:
  `glab api --hostname gitlab.manamesh.org "projects/campaigns%2F<repo>/repository/files/quartz.config.yaml?ref=main" | jq -r .file_path`.

The two campaign wikis (`ci/recording-publish.yml`) stay on v4 until their session moves them.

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

### The vault sites' look

[`quartz.config.vault.yaml`](quartz.config.vault.yaml) is the look of Daniel's vault sites: upstream's
defaults with the differences that make a v5 site look as these sites did under v4, each marked
`# vault:` in the file. A vault repo carries a copy as its `quartz.config.yaml`, with its own title,
colours and footer link, and a new vault repo starts from it
([`app/obsidianai/seed/`](../obsidianai/seed/README.md)). What it changes: every link is a full
page load; breadcrumbs are on every page, the index too; the search and the dark-mode button each
have a line of their own; the explorer and the table of contents show on a desktop only, and no
explorer on a folder or a tag page; a note's tags sit under its title; a note is dated by its
frontmatter or its file, never by git; no `#word` in a note's text is a tag (below); and what
Quartz's defaults switch on that these sites never
showed is off or hidden — the reader-mode button, the properties panel, the favicon, the
link-preview images and the CNAME file. Only the properties panel is new in v5: stock v4 had the
reader-mode button, the favicon and the link-preview images too, and these repos' own settings left
them out.
`layout.byPageType.<type>.exclude` is compared with a plugin's whole source, so it names
`"@quartz-community/explorer"`; the bare name upstream's default uses there excludes nothing.

**Inline tags are off** (`parseTags: false` on the Obsidian plugin; Daniel, 2026-10-03: *"yes lets
set it"*). Under v5's defaults a `#number` that ends a bold or italic span became a tag and the
span lost its bold — `**… do #2**` showed its asterisks and a tag "2" with a tag page — where v4
left it text. With the setting the bold stays and no such tag page is made; the cost is that no
`#word` in a note's text is a tag. A tag in a note's frontmatter still is. None of the four vaults
carried a real one: the tag pages their v4 sites had came from references like `#3/4` too. The
fault is reported upstream by someone else (`quartz-community/obsidian-flavored-markdown#11`); the
setting can come out again when it is fixed, if `#word` tags are wanted.

What a vault site does differently under v5, measured on the four vaults on 2026-10-03 — each built
with this image's `quartz-publish` and opened beside the live v4 site in headless Chromium (a desktop
and a phone, light and dark), and after the move every page's text compared with the v4 page saved
before it. The boxes sit where they sat and the colours are the same. The differences are Quartz
v5's and its plugins' own, and no setting was found for them; the folder in a link's text, the
arrows and the tilde were reported to their plugins on 2026-10-03 ([[quartz-v5-upstream-reports]]
holds the three reports and what to do here when one is fixed):

- **Addresses are lowercase.** A page whose path had a capital keeps a redirect page at its old
  address; an old folder address (`/Briefing/`), tag address or file address answers 403 or 404
  (Daniel, 2026-10-03, asked whether that may break on these four sites, which only he reads: *"ok"*).
  The links obsidianai posts into these sites are computed by the same rule, in its own code
  ([`app/obsidianai/README.md`](../obsidianai/README.md), "Links to notes are built in code") —
  the gate's test below holds that copy to Quartz.
- **`->`, `=>` and `<-` stay as typed.** v4 drew them as arrows.
- **Two `~` can strike through what lies between them**: `about ~20 W here and (~€120) there`
  strikes "20 W here and (". v4 left such tildes alone.
- **A link written with a folder and a space shows the folder.** `[[Location/Cloud Peaks]]` reads
  "Location/Cloud Peaks" where v4 wrote "Cloud Peaks": the links plugin shortens a link's text only
  when it equals the link's address, and a space makes the two differ. Count them in a repo:
  `grep -rhoE '\[\[[^]|]*/[^]|]* [^]|]*\]\]' --include='*.md' vault | wc -l`.
- **`**## text**` shows its `##`.** v4 dropped it.
- **A folder page is titled by its name**, without v4's "Folder: " in front.
- **The last breadcrumb is the note's name as written**; v4 put spaces for its dashes. A long one
  wraps onto a second line on a phone.
- **A character the site's fonts lack** — an arrow, a star — is drawn in the browser's default font:
  the fonts plugin sets the font variables to the family's name alone, without v4's list of fallbacks.
- Two that are better: a closing quote after `?` or `…` points the right way, and a link written in
  another case than its note opens the note, so a page can list backlinks it did not have.

**Dates.** A note with no date in its frontmatter is dated by its file's time — under both versions
the time in the runner's checkout, which the runner keeps between jobs. The move kept every page's
date; a build from a fresh clone dates every such note that day.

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
the guards' own exits. Last it publishes a site with the vault sites' settings
(`quartz.config.vault.yaml`) and reads each of that file's differences back from the pages, against
the same vault on upstream's defaults — a mark upstream renames fails on that control, never passes
for want of looking.

Its last step is for obsidianai, which computes a note's address in Python
(`app/obsidianai/src/note_links.py`) — Quartz's own rule, written a second time — and finds the note a
`[[wikilink]]` names by Obsidian's rule, with Quartz's reading where Obsidian finds nothing
([`app/obsidianai/README.md`](../obsidianai/README.md), "Links to notes are built in code"). The test
publishes a vault of awkward names (capitals, spaces, `&`, `%`, `?`, `#`, an umlaut, notes named like
their folder, notes that share a name) and [`links-check.py`](links-check.py) compares: every file is
served at the address that code gives it, as that note's own page and never a redirect page; and each
`[[wikilink]]` on the vault's index page stands to Quartz's own link as it is declared to — the same
page or none (every line not listed), a page only Obsidian's rule finds, one only Quartz links, or
another page. The declarations are the `relations` file the test writes beside the vault. A link
whose relation is not the declared one is a difference in either direction, so a Quartz that starts
to resolve a name it left without a page reds here too. Exit 0 as declared, 1 a difference (each
named), 2 it could not look. The same step runs it on a copy of the Python file that does not
lowercase, on a copy whose lookup is the site's alone, with no relation declared, with a declared
link the index lacks, and on a vault with nothing in it, and wants 1, 1, 1, 2 and 2.

The test is rebuilt when the image, the vault settings file, obsidianai's `note_links.py` or the
test itself changes.

## Backup — EXEMPT

No durable state: the image is a pure derivation, rebuildable from git. No Kopia source — a conscious
skip, recorded here.
