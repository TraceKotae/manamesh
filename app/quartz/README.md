# app/quartz — the published sites' Quartz v5 image (no pod)

The estate's notes and campaign wikis are published as websites by **Quartz**, which turns a vault of
Markdown notes into pages. This folder is the image a site's publish job runs in when it is built
with Quartz v5: Quartz itself, the site's fonts and the libraries its pages use, the estate's own
Quartz plugins — BPMN process diagrams, maps, and link text ("BPMN diagrams", "Maps" and "Link text",
below) — and one script, `quartz-publish`, that builds a content repo's `vault/` and writes it where
the site is served. A reader's browser asks the site for everything — nothing on a page comes from a
third party.

It builds all seven sites, and it is the estate's one Quartz image: the image that built them with Quartz v4
left with [[quartz-v4-leaves]], the last session of [[quartz-v5]].

## Which sites it builds

- **The meetings site** (`vault.manamesh.org/meetings/`), whose publish job in
  `ci/recording-meetings.yml` names `quartz:ci` ([[quartz-v5-pilot]]); that template is included by
  meeting-minutes alone. It moved in the change after the one that loaded this image — a job that
  names something new in an image lands after the image, never with it. Its pages are dated by git, as
  upstream's defaults date them ("Dates by git", below).
- **The four vault sites** — obsidianbuddy (`vault.manamesh.org/buddy/`), manamesh-vault (`/infra/`),
  research-de (`/research-de/`) and avernus-dm-vault (`/avernus-dm/`), whose publish job is in
  `ci/recording-pipeline.yml`, the template the four share. Each carries a `quartz.config.yaml` at its root,
  a copy of [`quartz.config.vault.yaml`](quartz.config.vault.yaml) ("The vault sites' look", below). All
  four moved on 2026-10-03, each in one commit — the YAML in, `quartz.config.ts` and `quartz.layout.ts`
  out ([[quartz-v5-vault-sites]]).
- **The two campaign wikis** — descent-into-avernus (`dndlog.manamesh.org/avernus/`) and pirate-campaign
  (`/pirates/`), whose publish job is in `ci/recording-publish.yml`. Each carries a `quartz.config.yaml`, a
  copy of [`quartz.config.campaign.yaml`](quartz.config.campaign.yaml) ("The campaign wikis' look",
  below). Both moved on 2026-11-21, each in one commit: the YAML in, `quartz.config.ts` (and avernus's
  `quartz-plugins/`) out, and the repo's `.gitignore` — which keeps out every file it does not name —
  naming `quartz.config.yaml` where it named `quartz.config.ts` ([[quartz-v5-campaign-sites]]).

A repo's settings are its own `quartz.config.yaml`; one without the file is built on upstream's defaults
with its title, as the meetings site is. Reverting a move commit no longer takes a site back anywhere: the
publish refuses a repo that carries v4's settings, and the served site stays as it was ("How a site is
published", step 1). Whether a repo carries the file:
`glab api --hostname gitlab.manamesh.org "projects/campaigns%2F<repo>/repository/files/quartz.config.yaml?ref=main" | jq -r .file_path`.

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
2. copies the image's Quartz tree — the estate's plugins in it, under `plugins/` — and lays the
   repo's `quartz.config.yaml` over it — or, for a repo with none, upstream's own defaults with the
   repo's title. Never no file at all: Quartz v5 answers that by building its defaults silently,
   with upstream's address and analytics on;
3. runs the settings step (below), refuses a shallow checkout where the settings date pages by git
   ("Dates by git", below), builds, and refuses a build in which Quartz reported a fault but
   exited 0 (below);
4. adds the site's own fonts and libraries and points the pages at them (below);
5. gives every old folder address a redirect page to its folder's page (`folder-redirects`, "Old
   addresses", below);
6. runs three guards on what it built — `lfs-pointer-guard` (a file that is still a Git LFS pointer),
   `analytics-guard` (an analytics loader in the site's script files) and `outside-guard` (an address
   outside the site), each described in `image.nix` or its own file — and only then
   `rsync --delete`s the site into `/var/lib/sites/<SITE>/<SLUG>/`.

Every refusal comes before the rsync, so the served site stays as it was. The job log is the
receipt: the settings step's line, Quartz's `Emitted N files`, the plugins' `bpmn:` and `leaflet:`
lines, `folder-redirects`' count, each guard's line and `quartz-publish: published …`. Exit 2 means it could not run (an argument, `SITE`, `SLUG`, no
`vault/`, v4 settings, a shallow checkout where the settings date by git), 1 that it refused what it built.

**Dates by git** ([[campaign-page-dates]]). Where the settings date a note by git — upstream's defaults, so
the meetings site, and the campaign settings; never the vault settings — a note with no modified date of
its own shows its last commit, which Quartz reads from the repo the vault sits in. So those sites' publish
jobs fetch the whole history (`GIT_DEPTH: "0"`), and the publish refuses a shallow checkout: in one, a note
older than the checkout's oldest commit shows that commit's date, and every push moves it on. Until
2026-11-21 those jobs fetched 20 commits (the campaign wikis) or 50 (the meetings site), and 80 of avernus's
107 such pages, 32 of pirates' 55 and 16 of the meetings site's 19 showed a date their note never had. A
note's own date in its frontmatter — `modified` or its aliases, or `created` or `date`, which Quartz takes
for it — wins over git: the campaign wikis' session notes show their session's day. A
folder that is no git checkout — the gate's fixture repos — has no history to read: Quartz dates its notes
by their files and says so in a plain `Warning:` line, which does not refuse.

## Settings

A repo's look lives in its `quartz.config.yaml`, Quartz v5's own format (upstream's
`quartz.config.default.yaml` is the reference). The settings step (`settings.mjs`) changes only what
the estate owns, as a YAML document so the file's comments survive:

- **the address** — `baseUrl` is `<host>/<SLUG>`, whatever the repo says;
- **the title** — only for a repo with no settings, from `CAMPAIGN`;
- **fonts from the site** — the theme's `fontOrigin` and that of Quartz's built-in fonts,
  `configuration.fonts` (the fonts plugin until Quartz's head of 2026-11-21), are set to `local`.
  Quartz reads `fonts: true` and no `fonts` at all as the built-in on with its defaults, which load
  from Google, so the step writes a map that says `local`; `fonts: false` turns the built-in off and is
  left; any other value is refused, because Quartz reads it as its defaults too. Settings that name a
  font family the image does not carry, in the theme or in `configuration.fonts`, are refused, because
  the page would fall back to the reader's system font without a word. The image carries Quartz's
  own three: Schibsted Grotesk, Source Sans Pro and IBM Plex Mono;
- **no analytics** — `configuration.analytics` is set to null whatever the settings say (Daniel,
  2026-10-02: *"yes lets do it in settings - v5 proof."*). The same switch is installed as a tool of its
  own, `quartz-no-analytics <tree>`, which the publish runs after the settings step.

### The vault sites' look

[`quartz.config.vault.yaml`](quartz.config.vault.yaml) is the look of Daniel's vault sites: upstream's
defaults with the differences that make a v5 site look as these sites did under v4, each marked
`# vault:` in the file. A vault repo carries a copy as its `quartz.config.yaml`, with its own title,
colours and footer link, and a new vault repo starts from it
([`app/obsidianai/seed/`](../obsidianai/seed/README.md)). What it changes: every link is a full
page load; breadcrumbs are on every page, the index too; the search and the dark-mode button each
have a line of their own; the explorer and the table of contents show on a desktop only, and no
explorer on a folder or a tag page; a note's tags sit under its title; a note is dated by its
frontmatter or its file, never by git; no `#word` in a note's text is a tag, and quotes, dashes
and dots stay as typed (both below); a note's `bpmn` block draws its diagram ("BPMN diagrams",
below); a folder link reads as its note's name ("Link text", below); and what
Quartz's defaults switch on that these sites never
showed is off or hidden — the reader-mode button, the properties panel, the favicon, the
link-preview images and the CNAME file. Only the properties panel is new in v5: stock v4 had the
reader-mode button, the favicon and the link-preview images too, and these repos' own settings left
them out.
`layout.byPageType.<type>.exclude` is compared with a plugin's whole source, so it names
`"@quartz-community/explorer"`; the bare name upstream's default uses there excludes nothing.

**Links, drafts and the content index are Quartz's own** since its commit of 2026-11-08: the file
sets them under `configuration` (`links`, `contentIndex`) and names no plugin for them, and a note
whose frontmatter says `draft: true` stays off the site. Settings that still name the old plugins —
`crawl-links`, `remove-draft`, `content-index` — build the same site, but Quartz warns about each and
the publish refuses a warning ("What Quartz reports", below), so a repo's copy names none of them.

**Markdown renders as Obsidian renders it** since 2026-11-08 (Daniel: *"As in Obsidian"*): the
Obsidian plugin's 2.x parses with Obsidian's own rules. Measured that day on every page of the four
sites against the live one, 374 pages:

- **A single line break in a paragraph is a line break** — as in Obsidian with "Strict line breaks"
  off, which all four vaults leave it; before, it was a space (85 pages).
- **A table needs an empty line above it.** Glued to the line before, it shows as text, as in
  Obsidian (1 page). A `\|` inside code in a table cell keeps its backslash (1 page).
- **`$` is math only where Obsidian reads it so:** `$0.10–0.50/review at … prices` stays text,
  where it became garbled math (12 pages).
- **A single `~` strikes nothing**; `~~text~~` strikes through. Before, the text between two single
  `~` was struck (5 pages).
- **Quotes, dashes and dots stay as typed** (`enableSmartyPants: false`; Daniel: *"As typed, like
  Obsidian"*): with upstream's smart quotes the new parser curled 76 of them the wrong way on 40
  pages, so 308 pages now show the straight quotes that were typed.
- An italic span across a paragraph break shows its `*`, and a long run of `_` is drawn shorter.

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
v5's and its plugins' own, and no setting was found for them; the folder in a link's text and the
arrows were reported to their plugins on 2026-10-03 ([[quartz-v5-upstream-reports]] holds the
reports and what to do here when one is fixed):

- **Addresses are lowercase.** A page whose path had a capital keeps a redirect page at its old
  address, and since 2026-11-20 so does an old folder address (`/Briefing/`, "Old addresses",
  below); an old tag or file address answers 404 (Daniel, 2026-10-03, asked whether that may break on
  these four sites, which only he reads: *"ok"*).
  The links obsidianai posts into these sites are computed by the same rule, in its own code
  ([`app/obsidianai/README.md`](../obsidianai/README.md), "Links to notes are built in code") —
  the gate's test below holds that copy to Quartz.
- **`->`, `=>` and `<-` stay as typed.** v4 drew them as arrows.
- **A link written with a folder and a space showed the folder** — `[[Location/Cloud Peaks]]` read
  "Location/Cloud Peaks" where v4 wrote "Cloud Peaks": Quartz shortens a link's text only when it
  equals the link's address, which is percent-encoded by then, so a space or an umlaut makes the two
  differ. Reported upstream with a fix as
  [jackyzha0/quartz#2643](https://github.com/jackyzha0/quartz/issues/2643), and fixed in Quartz on
  2026-11-21: since that day such a link reads as its note's name on the vault sites, as on the
  campaign wikis ("Link text", below). Count the links with a space in a repo:
  `grep -rhoE '\[\[[^]|]*/[^]|]* [^]|]*\]\]' --include='*.md' vault | wc -l` — it also counts what only looks
  like one: a Mermaid node drawn `[["…"]]` with a `/` in it, and a link to a heading that has one (buddy's four
  on 2026-11-21, none of them a folder link).
- **`**## text**` shows its `##`.** v4 dropped it.
- **A folder page is titled by its name**, without v4's "Folder: " in front.
- **The last breadcrumb is the note's name as written**; v4 put spaces for its dashes. A long one
  wraps onto a second line on a phone.
- **A character the site's fonts lack** — an arrow, a star — is drawn in the browser's default font:
  Quartz's built-in fonts set the font variables to the family's name alone, without v4's list of
  fallbacks.
- One that is better: a link written in another case than its note opens the note, so a page can
  list backlinks it did not have.

**Quartz 5.1** (2026-11-18, [[quartz-51-nested-links]]) changed nothing a page says. The meetings
site and the four vault sites were each built twice from one checkout, by the Quartz before and by
5.1: all 659 pages have the same text, links, heading ids, titles and addresses, and Quartz reports
the same dead links. What a reader gets that is new:

- **A page fetches the pages it links before they are followed**, so they open at once
  (`configuration.prefetch`, upstream's default `viewport`: the links on screen while the browser is
  idle, and a link pointed at first). Every such request goes to the site. The sites set nothing
  (Daniel, 2026-11-18, to leaving upstream's default: *"1-2 ok as recommended"*); `hover` or `off`
  would be a line in the settings file and in each repo's copy.
- **An embedded image carries its file's name as its alt text** — `![[Mountain Pass.jpeg]]` — where
  the Quartz before wrote an empty one: 31 images on 12 pages that day. It shows only where an image
  does not load.
- **A bare link to a note named like its folder opens it wherever the folder sits** —
  `[[Nested]]` for `Sub/Nested/Nested.md`; before, only at the vault's root. No vault had such a note
  that day: `git -c core.quotePath=false ls-files vault | awk -F/ 'NF>=4 && tolower($NF)==tolower($(NF-1)) ".md"' | wc -l`.
- **An address is the name in NFC**: a name written with a letter and a combining accent, as macOS
  spells `é`, is served where the same name written with the one letter is. No vault had a name
  that is not NFC that day:
  `git ls-files -z vault | python3 -c 'import sys, unicodedata as u; print(sum(u.normalize("NFC", p) != p for p in sys.stdin.read().split("\0")))'`.

**Dates.** A note with no date in its frontmatter is dated by its file's time — under both versions
the time in the runner's checkout, which the runner keeps between jobs. The move kept every page's
date; a build from a fresh clone dates every such note that day.

### The campaign wikis' look

[`quartz.config.campaign.yaml`](quartz.config.campaign.yaml) is the look of the two campaign wikis, the
sites the players read: upstream's defaults — what they showed under v4, whose repos named no layout of
their own — with each difference marked `# campaign:` in the file. A campaign repo carries a copy as its
`quartz.config.yaml`, with its own title and colours. What it changes: every link is a full page load;
the title carries " | D&D Notes"; the table of contents shows on a desktop only; a note's tags sit under
its title; the properties panel, the link-preview images and the CNAME file are off, the favicon and the
reader-mode button stay, as on the v4 sites; a `leaflet` block draws its map ("Maps") and a folder link
reads as its note's name ("Link text"). Where v5 renders worse than v4 the vault sites' choice is taken
— quotes, dashes and dots as typed, no `#word` in a note's text a tag — the session's default, which
Daniel did not overrule (2026-11-20).

Measured on 2026-11-20 by publishing both repos with this image from a checkout like the runner's and
reading every page against its live v4 page ([[quartz-v5-campaign-sites]]'s Log): every page has the
same text and date but for its quotes — 92 of avernus's 115 pages and 51 of pirates' 63 show the
straight quotes typed where v4 curled them. v5's own smart quotes were measured too: 77 of avernus's
pages still differed from v4, an apostrophe after a link curled the wrong way ("Zariel ‘s") and the
quotes in link texts left straight — so as typed is the one that is never wrong. Read again live on
2026-11-21, after each repo's move, against every v4 page saved before it: the same, and every old page
and folder address opened its page.

**Dates.** A note with no date in its frontmatter is dated by git: its last commit, read from the job's
whole history ("Dates by git", above). A date in the frontmatter without a time is midnight in the image's time zone, UTC — as v4 read it; a build in Europe/Berlin put each such note
an hour early, on the day before.

## What Quartz reports and the publish refuses

Quartz v5 exits 0 on several faults (the goal's Briefing, measured 2026-10-01, and again on the
Quartz of 2026-11-08): a plugin that throws while loading, one that is not installed or is not a
plugin, an emitter that fails, two notes that land on one address. Quartz marks what it reports —
✗ before an error, ⚠ before a warning — and `quartz-publish` refuses a build whose log carries
either. A warning is not always a broken page: Quartz also warns when the settings still name a
plugin it has taken into its core (below), and that refuses all the same, so the settings move
with Quartz. Two notes on one address and an emitter that fails are printed without a mark, so for
those the publish reads Quartz's words. A plugin's own plain `Warning:` lines stay warnings — the
link-preview images' font fetch from Google among them (the OG-image plugin, off on the vault
sites): the images are left out and the site is published.

## Old addresses

Quartz v5 writes every address in lowercase (`NPC/Mad Maggie.md` → `npc/mad-maggie`). Where a page's old
address had a capital, Quartz itself writes a redirect page there — upstream's alias-redirects plugin,
on by default — so a link saved to a page still opens it. A folder gets none, and the sites' nginx
answered an old folder address (`/buddy/Briefing/`) 403. `folder-redirects <site> /<SLUG>`
([`folder-redirects.mjs`](folder-redirects.mjs), run by `quartz-publish` before its guards) writes one
in every old folder of the built site — a page of the same shape, pointing at the folder's page with the
site's sub-path (Daniel, 2026-11-20, to a redirect page in every old folder, on every v5 site: *"as
recommended"*). An old folder's address in Quartz's form is its name in NFC, without `<>:"|*`, in
lowercase, which the script reckons as Quartz does — a shell outside a UTF-8 locale would leave an
`Ä` as it is. An old tag or file address still answers 404: the campaign wikis have no tag, and the one
file either serves, the avernus map's image, is named at its new address by the map page. Exit 0 with
a line saying how many it wrote, 2 when it could not run.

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
graph, the search, the explorer and a map with its icons' font were drawn. A diagram or map it does not
find drawn is reported with how far its block got and each of the page's requests to the site that
failed, with Chromium's reason. Its Chromium needs a font of its own, as every reader's browser has: a
web font still loading when the page is laid out is stood in for by one, and with none at all Chromium
fails the web font — a font the site serves, missed at random; in the build sandbox, which has no font, a
map's icons missed theirs in a quarter of the gate's runs. The gate's test gives Chromium DejaVu
(`FONTCONFIG_FILE`), and the probe reads nothing where Chromium says it found no font (exit 2). The gate
runs it on every rebuild; by hand, against a live site from an admin station:

```sh
env -u LD_LIBRARY_PATH nix shell --inputs-from . nixpkgs#chromium nixpkgs#nodejs_22 --command sh -c \
  'node app/quartz/site-probe.mjs --chromium "$(command -v chromium)" --url https://vault.manamesh.org/meetings --page "" --page <a note> --expect "":graph --expect "":search'
```

The Chromium is the flake's own. `env -u LD_LIBRARY_PATH` is for NixMain, whose session exports
its system's `alsa-lib`, built against a newer glibc than the flake's Chromium, which then does not
start (`GLIBC_2.43 not found`); the probe reports that as "not read", exit 2.

**What none of this can see:** something a note itself embeds from outside — an image linked by its
web address, a video embed — which is the note's content and is published as written; a preconnect,
which the probe does not see in a sandbox with no network (the guard's host list does); and a host
that is not on the guard's list, which only the browser run finds, on the pages it opens.

## BPMN diagrams

Daniel maps processes as BPMN 2.0 diagrams: one `.bpmn` file per diagram in the vault, shown by a
note with the block that Obsidian's BPMN plugin (joleaf's `bpmn-plugin`) draws:

````markdown
```bpmn
url: [[example-process.bpmn]]
```
````

A site whose settings name the estate's plugin — `source: ./plugins/bpmn`, in the vault sites'
settings since 2026-11-14 ([[bpmn-on-the-sites]]) — draws the same block. The reader's browser draws
the diagram with bpmn.io's viewer, which the site serves itself (`static/plugins/bpmn/`) and loads
only on a page that has a diagram. The canvas fits the diagram in, pans and zooms, has Fit, − and +
buttons and the file's link under it, and stays white in dark mode: bpmn-js's licence keeps the
bpmn.io mark in its corner visible. On a phone the buttons zoom; dragging with a finger is not built
(bpmn-js dropped its touch support in 17.0.0).

The block takes the Obsidian plugin's own keys, and each means what it means there (the list is at
the top of [`plugins/bpmn/index.js`](plugins/bpmn/index.js)): `url` — a `[[link]]` found as Obsidian
finds one from the vault's root, a `./path` from the note's folder, or a path from the root;
`height` (400); `opendiagram`; `showzoom`; `enablepanzoom`; `zoom`, `x` and `y`; and
`forcewhitebackground`, which the site allows either way because its canvas is always white.

**A fault in a block is shown on the page, and the site still publishes** (Daniel, 2026-11-14:
*"3. a"*). A key the plugin does not know, a value of the wrong kind, a link that finds no file, or
finds two on paths of one length (only a running Obsidian tells those apart), or a file that is not
a `.bpmn`: each shows "BPMN diagram: …" where the diagram would be, as Obsidian shows its own, and
the publish job's log names it on a line beginning `bpmn:`. A file the viewer cannot read, or a
viewer the page cannot load, says so in the same place in the browser. **A broken plugin refuses the
publish**: one that cannot load — its viewer missing, say — is one of Quartz's ✗ faults (below). A
lone `![[x.bpmn]]` is not drawn (*"4. a"*): the block is the one form.

How it is made: [`plugins/bpmn/`](plugins/bpmn/) is a Quartz plugin in plain JavaScript —
`index.js` turns each block into a container that carries the file's XML and a link to the file,
`loader.js` draws it in the browser, `bpmn.css` lays it out. It sits in the image's Quartz tree
because a local plugin must, to import Quartz's own packages; the content repos carry no code. Its
viewer is bpmn-js, built from its release tag ([`bpmn-js/default.nix`](bpmn-js/default.nix)), which
the press moves ("Versions", below).

**What it cannot see:** whether a diagram says the right thing — the site draws what the file says;
and a diagram the viewer draws wrongly: the gate draws two diagrams with each new viewer, not every
diagram on the sites.

## Maps

The avernus wiki shows the Sword Coast with the block of Obsidian's Leaflet plugin (valentine195's
`obsidian-leaflet-plugin`):

````markdown
```leaflet
id: sword-coast-map
image: [[Sword-Coast-Map_HighRes.jpg]]
```
````

A site whose settings name the estate's plugin — `source: ./plugins/leaflet`, in the campaign settings —
draws the same block ([[quartz-v5-campaign-sites]]): the image laid out as the Obsidian plugin lays it
out, its markers placed and its lines drawn. Markers, their types and lines are where the Obsidian plugin
keeps them, in the vault's `.obsidian/plugins/obsidian-leaflet-plugin/data.json` under the block's `id`;
a marker shows its type's Font Awesome icon in its colour and opens its note from its popup. Leaflet and
Font Awesome come from the site (`static/plugins/leaflet/`), loaded only on a page with a map. It is a
port of the v4 plugin the avernus repo carried (`quartz-plugins/leaflet.ts`) and draws what that drew.

The block is read as the Obsidian plugin reads it, and the keys the site draws are listed at the top of
[`plugins/leaflet/index.js`](plugins/leaflet/index.js): `id` (required, as there), `image`, `height`,
`width`, `minZoom`, `maxZoom`, `defaultZoom`, `zoomDelta`, `bounds` and `darkMode`. What it does not draw
is named in the publish job's log on a line beginning `leaflet:`, and the map is drawn without it: any
other key — the avernus block's `unit` and `scale`, as under v4 — layers and overlays, a marker whose
note the vault does not have (it shows its text), a marker type `data.json` does not define (drawn as the
default).

**A map that cannot be drawn says why on the page, and the site still publishes**, as a BPMN block does:
no `id`, no image, an image the vault does not have — or a web address, a note, or a name two files
share — or a value of the wrong kind each show "Map: …" where the map would be, and a `leaflet:` line in
the log. An image the browser cannot load, or a Leaflet the page cannot load, says so in the same place.
**A broken plugin refuses the publish**: one without its Leaflet is one of Quartz's ✗ faults.

How it is made: [`plugins/leaflet/`](plugins/leaflet/) — `index.js` turns each block into a container
that carries the map's settings, markers and lines, with the image as an `<img>` and each marker's note
as an `<a>`, so Quartz's own link pass gives both their addresses; `loader.js` draws the map in the
browser; `map.css` lays it out. A marker's note is a real link, so the note lists the map page among its
backlinks. Leaflet is an npm file in [`site-libs.nix`](site-libs.nix), Font Awesome a source pin of its
own ([`font-awesome.nix`](font-awesome.nix)) — "Versions", below.

**What it cannot see:** whether a marker stands where it should — the site draws where `data.json` says;
and an icon name Font Awesome 6 does not have, which draws an empty marker (Obsidian's plugin refuses
such a name when it is chosen). The image is served as the vault holds it: the avernus one is 27 MB,
which a reader's browser loads whole.

## Link text

Quartz shortens a link to its note's name — `[[NPC/Bob]]` reads "Bob", `[[NPC/Mad Maggie]]` "Mad Maggie" —
when the link has no text of its own. Until 2026-11-21 it counted every link whose text differed from its
address as having one, and by then the address is percent-encoded, so a name with a space or an umlaut kept
its folder: `[[NPC/Mad Maggie]]` read "NPC/Mad Maggie" where v4 wrote "Mad Maggie". The campaign wikis link
nearly every entity that way: on 2026-11-20, 267 such links on avernus's entity pages and 221 on pirates'
(their session notes carry their text since the dnd pipeline's pass of 2026-11-14,
`app/obsidianai/src/mention_links.py`).

Reported upstream with a fix as [jackyzha0/quartz#2643](https://github.com/jackyzha0/quartz/issues/2643),
it is fixed in Quartz since `5b863b07` (2026-11-21): a link whose text is its address decoded has no text
of its own. Meanwhile the estate's own plugin, `./plugins/link-text`, made the same cut on the campaign
wikis from 2026-11-20 and on the vault sites from 2026-11-21; it left with Quartz's first hand move onto
the fix, the same day ([[quartz-pinned]]), and the settings files name no plugin for it. Nothing a reader
sees changed with the swap — the gate's test reads the names on a page, and fails if a Quartz loses the
fix (step 9).

## Versions — what moves, what does not

- **Quartz** is `quartzRev`, `quartzHash` and `quartzVersion` in `image.nix`, with the vendored
  `package.json` and `package-lock.json` beside it: **pinned, and moved by hand** (Daniel, 2026-11-21: *"lets
  pin quartz"*; ADR-0075's amendment of that day; [[quartz-pinned]]). The press walks nothing in that file,
  and `update-guide.md`'s list of what is moved by hand names it. The plugins are npm packages in that
  lockfile, so they stand still with it. Until that day the press took the head of v5's branch, and three
  heads in thirteen days stopped a press at the gate's test: 2026-11-08's took three plugins into Quartz's
  core, 5.1 changed how a link finds its note and how an address is written, and 2026-11-21's took the
  fonts plugin into its core ([[quartz-fixture-upstream-wording]], [[quartz-51-nested-links]],
  [[quartz-fonts-in-core]]).

  **What prompts a move** is a decision: a fix or a feature the sites wait for, or a security release.
  Nothing watches upstream for one ([[press-hand-moved-upstream]] would have the press's receipt say it);
  what upstream has done since the pin is `gh api repos/jackyzha0/quartz/compare/<quartzRev>...v5`.

  **A move** is a change of its own, made in a session:
  1. the rev's hash and tree, made as the press made them:
     `nix shell --inputs-from . nixpkgs#nix-prefetch-git --command nix-prefetch-git --url
     https://github.com/jackyzha0/quartz --rev <full sha> --quiet` — its `hash` is `quartzHash`, and
     `package.json` and `package-lock.json` are copied from its `path` over the pair beside `image.nix` (the
     build refuses a pair that differs from the rev's);
  2. `quartzRev` the full sha, and `quartzVersion` `<the newest tag's version>-unstable-<the commit's date>`,
     nixpkgs' shape;
  3. `nix build .#checks.x86_64-linux.quartz-fixture`. A head that changes what the sites' settings must say
     moves the settings step (`settings.mjs`) and the two settings files here in the same change; one that
     changes how a link finds its note or how an address is written moves obsidianai's copy of those rules
     (`app/obsidianai/src/note_links.py`) and the test's declarations with it;
  4. every page of the seven sites saved before the merge, by each site's `static/contentIndex.json`;
  5. the merge, through `tools/merge-watch.sh`. Once msa2 has loaded the image — its loader's receipt names
     the new store path — the six repos' copies of the settings follow if they must, never before: a publish
     whose copy names what the image no longer reads is refused, and its site stays as it was. Every site is
     re-published ("Re-publishing a site", below) and each log read;
  6. every page read against its saved copy — title, text and links — old addresses opened, and the map and
     the diagrams drawn in a browser (`site-probe.mjs --url`).
- **The site's libraries and fonts** are seven npm files in `site-libs.nix`, each checked against
  the integrity npm publishes for it: KaTeX 0.16.11 and Mermaid 11.4.0 — the versions the plugins name
  — d3 7.9.0 and pixi.js 8.22.0 for the majors the graph plugin names, and the three Fontsource font
  packages. The press has no route for an npm file, so these move by hand (Daniel, 2026-10-03) until
  it learns one ([[press-npm-pins]]); the gate's test turns red when a Quartz move makes a plugin ask
  for an address they do not answer.
- **Leaflet**, which draws the maps, is an eighth npm file in `site-libs.nix`: 1.9.4, the line the map
  plugin is written for and the last of 1.x (2.0 is a hop of its own), moved by hand like the seven
  until the press learns that route (Daniel, 2026-11-20: *"as recommended"* — [[press-npm-pins]]).
- **Font Awesome**, the markers' icons, is a source pin of its own ([`font-awesome.nix`](font-awesome.nix),
  `tags:6.*.*`): the press moves it to the newest 6.x release — the tag carries the built stylesheet
  and fonts, so nothing is built — and a 7.x shows in the press's receipt, a change of its own (Daniel,
  2026-11-20: *"as recommended"*). The gate draws a map's markers with it on every rebuild.
- **The BPMN viewer** is bpmn-js, a source pin of its own ([`bpmn-js/default.nix`](bpmn-js/default.nix),
  `tags:v18.*.*`): the press moves it to the newest v18 release and refreshes its vendored
  `package.json` and `package-lock.json` from that tag in the same write — nothing by hand (Daniel,
  2026-11-14: *"2. a"*). The tag carries no built bundle, so the image joins one with esbuild from
  the release's `lib/` — upstream's own distro is the same join made by rollup — and the gate draws
  diagrams with it. A newer major shows in the press's receipt and is a change of its own.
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
once: the stock defaults and each analytics provider of the tree's own list, v4 settings, a shallow
checkout where the settings date pages by git (and a whole clone, whose pages each show their own note's
last commit), a plugin that is not installed, one that throws, two notes on one address, a font the site cannot serve —
named in the theme or in Quartz's built-in fonts — settings that still name a plugin Quartz has taken
into its core, and the guards' own exits; and it runs the settings step on each form
`configuration.fonts` can take, reading back what the step left. A
refusal must say why in the words of the step that refused and name what its case planted — the
plugin, the thrown message, the font — never Quartz's sentence about it, which upstream rewords.
Last it publishes a site with the vault sites' settings (`quartz.config.vault.yaml`) and reads each
of that file's differences back from the pages, against the same vault on upstream's defaults — a
mark upstream renames fails on that control, never passes for want of looking — and a note marked
`draft: true` must stay off that site. A miss is named and counted and the run goes on, so one gate
run lists every miss; it fails at its end.

For the BPMN plugin it publishes, with the vault settings, a vault whose notes use every key of the
block and every fault a block can carry: each key is read back from the page, each fault must show on
its page and in the log while the site publishes, the diagrams must be drawn in the browser, a file
the viewer cannot read and a site that does not serve the viewer must each say so where the diagram
would be, and a plugin whose viewer is missing must be refused, naming the file.

Its last step is for obsidianai, which computes a note's address in Python
(`app/obsidianai/src/note_links.py`) — Quartz's own rule, written a second time — and finds the note a
`[[wikilink]]` names by Obsidian's rule, with Quartz's reading where Obsidian finds nothing
([`app/obsidianai/README.md`](../obsidianai/README.md), "Links to notes are built in code"). The test
publishes a vault of awkward names (capitals, spaces, `&`, `%`, `?`, `#`, an umlaut, a name written
with a combining accent, notes named like their folder, notes that share a name) and
[`links-check.py`](links-check.py) compares: every file is
served at the address that code gives it, as that note's own page and never a redirect page; and each
`[[wikilink]]` on the vault's index page stands to Quartz's own link as it is declared to — the same
page or none (every line not listed), a page only Obsidian's rule finds, one only Quartz links, or
another page. The declarations are the `relations` file the test writes beside the vault. A link
whose relation is not the declared one is a difference in either direction, so a Quartz that starts
to resolve a name it left without a page reds here too — Quartz 5.1 did, for a nested note named
like its folder, and those lines lost their declaration. Where Obsidian's rule answers first, a
drift in the copy of Quartz's reading would stay unseen, so the two rules 5.1 brought are held by
lines of their own: a note named like its folder, one folder down, linked with a dash typed for its
space, which only that reading answers; and the note with the combining accent, at its address and
linked in both spellings (each fired red on 2026-11-18 with its rule taken out of the Python file).
Exit 0 as declared, 1 a difference (each named), 2 it could not look. The same step runs it on a copy of the Python file that does not
lowercase, on a copy whose lookup is the site's alone, with no relation declared, with a declared
link the index lacks, and on a vault with nothing in it, and wants 1, 1, 1, 2 and 2.

For the campaign wikis it grows the fixture vault into one shaped like theirs — entities in folders, a
map whose markers and lines sit in `data.json` — publishes it with the campaign settings and reads each
of that file's differences back against upstream's defaults. Then the map plugin: the block's keys and
the markers read back from the page, every fault a block can carry shown on its page and in the log
while the site publishes, the map drawn in the browser with its marker's icon font, and an image the
browser cannot load, a site that does not serve Leaflet and one that does not serve the icons' font each
caught; a plugin without its Leaflet refused. Then a folder link read as its note's name — Quartz's own
since jackyzha0/quartz#2643 — on upstream's defaults and with the campaign settings, and every old
folder address of the site given its redirect page — an umlaut's folder lowercased as Quartz lowercases
it.

The test is rebuilt when the image (its plugins, the BPMN viewer, Leaflet and Font Awesome among it),
the vault or campaign settings file, obsidianai's `note_links.py` or the test itself changes.

## Backup — EXEMPT

No durable state: the image is a pure derivation, rebuildable from git. No Kopia source — a conscious
skip, recorded here.

<!-- graph:begin -->
## Estate graph

- Related: [dnd-pipeline](../../docs/dnd-pipeline/README.md)
<!-- graph:end -->
