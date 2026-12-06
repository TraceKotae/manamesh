# Applying Updates

**Where the press stands (2026-11-30).** The estate updates by **the press**, built again in
three parts ([ADR-0102](docs/adr/0102-the-press-in-three-parts.md);
[`hosts/msa2/press/README.md`](hosts/msa2/press/README.md) says what it is and how to run and
read it). Part 1 decides what an update moves in every repo — its lock and its pins — and builds
every box's system from it on msa2, changing no repo and no box: only when a hand starts it,
from the first row of the press's menu on the wall or on msa2 — no timer since 2026-11-30
(Daniel: *"Part 1 does not run automatically at all."*; ADR-0102's amendment of that day). The
press starting itself waits for boot counting ([[press-starts-itself]], [[press-refinements]]). Part 2 takes a prepared update to every repo's gate, merges it, closes `main` and reads from
every box that it staged; part 3 stops msa2's services through the estate's one stop, takes the
snapshots, reboots every box in the press's order, each read back on what it staged, and opens
`main`, marking the update live — and a run of part 3 that finds the estate red waits up to 30
minutes for green and otherwise ends with nothing touched ([[press-refuses-on-red]]). Both are
started from the menu's second and third rows. **The old press can no longer run:** its units,
`manamesh-update` and `manamesh-update-resume`, and its command left msa2 on 2026-11-15
([[pi-consolidation]] #35). **The rebuilt press's first run was whole on 2026-11-29**, in
ADR-0102's decision 10's steps ([[press-after-the-pis]]): an empty landing from the wall on
2026-11-27, then everything that moved during the wait — the estate's inputs, unmoved since the old
press's last run on 2026-11-09 — and then GitLab's hop, the same evening.

**This guide still describes the old press throughout,** and it is two things. Its
**rules** — what an update moves, and what it holds back and why — are live: they are the
file the pin lint reads and part 1 runs, as a program of its own (`hosts/msa2/press/rules.py`,
their own file since 2026-11-28, every rule as it was — [[press-rules-own-file]];
`hosts/msa2/press/README.md`, «What moves: the pins»), so the sections on GitLab, the
recipes, the kernels and the coverage checklist say what the next press will move. Two
things differ in part 1, both Daniel's calls of 2026-11-16: a subject the rules hold pages
nobody — a download the stall rule stopped included, which the old press paged for — and
the NetBird sidecar is one pin estate-wide, so wallbee's recipe takes the lines manamesh's
holds, in the same update. Its **run** — «During a press», at the end, with everything under it —
describes units that no longer exist: it is kept as a record, says so at its head, and is
rewritten in [[update-guide-press-run]]; how the rebuilt press runs is
`hosts/msa2/press/README.md`.

**What a hand holds back** ([[press-holds-by-hand]]; ADR-0102, decisions 10 and 11). Part 1
moves whatever the rules let move, and four things can be held by a line in a repo, each
with its reason: **the whole update** and **GitLab** — both instances and both runners —
by `holds` in the press's roster (`hosts/msa2/press/roster.nix`; the first makes part 1
prepare an update that moves nothing, the empty landing the rebuilt press's first runs
are proven on); **an image line** by `# held: <reason>`; and **a recipe** by dropping its
`trackedTag` — the last two as before, below. A flake input has no hold of its own
(Daniel, 2026-11-16). A hold reds nothing and pages nobody; what stands today is the
roster's own answer, and how to read it is `hosts/msa2/press/README.md`, «What a hand
holds back».

**The old press, as it ran from 2026-08-18 to its last run on 2026-11-09:**
`manamesh-update.service` on msa2, fired by the hub's wall button (its timer waited on
[[boot-counting]] and never came). One press resolves `nix flake
update` across manamesh and nixci — every input in both, since 2026-09-02; the Pi repos left the
press on 2026-11-13 (the two-repo section below) — plus the **path-ruled picker** (below) over the
declared `pullImage` recipes, into one MR per repo that moved; gates them, sha-merges
manamesh under the **stage-only marker** (hosts `boot`, nothing activates) — rebasing and
re-gating first if a foreign sha landed while the gate ran ([[press-merge-rebase]], the
rebase paragraph below) — backs up everything, then activates by reboot waves nas → kopia
→ msa2, drains Gatus green, and then reboots the boxes after msa2 in ADR-0101's one order —
nixci first (`6-boxes`, below).
From 2026-08-25 to 2026-11-13 the press had a **second round** for the Pi repos, merged only
after this one had certified green ([[press-arch-round-split]]); it was deleted with the Pis'
retirement ([[pi-round-retired]], ADR-0078's amendment), so `6-done` ends the run. probepi, the Pi
that stays, took no input moves until the rebuilt press took it in on 2026-11-28, in a build session
of its own ([[probepi-in-the-press]]; ADR-0102's amendments of 2026-11-13 and of that day). The mechanism is [[update-one-press]] (its Log holds every press's receipt); the arc
is [[estate-nix-native]]; the machinery it replaced (Renovate, the train, the
pin-bot) retired 2026-08-18 per ADR-0073. Being days behind between presses is a
**tradeoff the estate is paying down, not the state it wants**: the goal is that
**everything autoupdates** (Daniel, 2026-08-29 — ADR-0075's posture amendment), with
gitlab-class path-ruled services needing more care rather than less. Read every "days
behind" number below as a gap, not as a settled choice.

**No press ran from 2026-11-09 until the press was built again (Daniel, 2026-11-10).** The forge
moved to forgebee on 2026-11-09, and Daniel's order was to move the Pis' jobs to the Beelinks, take
the Pis out of the press, then design and build it again for the boxes that remain
([[press-after-the-pis]], ADR-0101's 2026-11-10 amendment); updates waited meanwhile — *"even if its
14d for example"* — by a rule in prose, not machinery: *"Im the only one pressing."* forgebee and
wallbee took merges to their own repos by themselves meanwhile ([[forgebee-updates-itself]],
[[wallbee-updates-itself]]). The rebuilt press is designed in
[ADR-0102](docs/adr/0102-the-press-in-three-parts.md) — three parts, msa2 downloading and building,
every box staging, then each backed up and rebooted, with msa2's store feeding every box and gate —
and was built from 2026-11-14 to 2026-11-29, each session in an amendment of its own; what it is and
how to run and read it is [`hosts/msa2/press/README.md`](hosts/msa2/press/README.md).
Since the same day its first row on the wall's menu starts a run, and the old press's units
are gone. Everything below describes the old press: its rules, which are still the rules,
and its run, which no longer exists.

**Moved by hand, each by decision**:

- **minecraft** — no automated bumps of any kind
  ([`app/minecraft/README.md`](app/minecraft/README.md); the minecraft entry below).
- **The Higgs speech engine's image** — updates that don't break the setup or are needed
  for security (ADR-0085 §3; the tts entry below).
- **The imagegen engine's image**, with ComfyUI's source and its wheel tree (ADR-0088 §3;
  the imagegen entry below).
- **The Kestra engine**, held on 1.x until Kestra retires ([[kestra-retire]]; ADR-0065's
  2026-09-13 amendment; the kestra entry below), **and its sandbox image**, held on podman
  5.8 since 2026-11-29 for the same end: podman 6's image mounts its own /proc into every
  script task, and Kestra is not kept current (Daniel, D2 of [[pi-consolidation]] #13;
  `app/kestra/exec-image.nix`, its header).
- **SilverBullet's image**, held on 2.12.1 since 2026-11-29 until [[silverbullet-3]] teaches the
  gate's checks 3.0 (Daniel, at [[pi-consolidation]] #13: *"Hold it entirely"*; ADR-0075's
  amendment of that day): 3.0 runs scripts, styles and plugs only from pages under `Library/`, and
  `checks.silverbullet-code` and `checks.silverbullet-fetch` went red on it, built on msa2
  (`app/silverbullet/image.nix`, its header).
- **Quartz**, which builds the published sites (`app/quartz/image.nix`), pinned to one commit
  since 2026-11-21: three heads of its branch in thirteen days each stopped a press at its gate
  (Daniel, 2026-11-21: *"lets pin quartz -> in its own session and making sure it gets added to
  the list in update-guide.md"*; ADR-0075's amendment of that day; [[quartz-pinned]]). How a move
  is made and read back is [`app/quartz/README.md`](app/quartz/README.md), «Versions».
- **Craig's image**, upstream's `ghcr.io/craigchat/craig` (`app/craig/image.nix`), pinned by
  digest since Craig v3 (2026-11-21): its makers tag images by branch name only and name no
  version anywhere, and `master` changed its own settings twice in November 2026, so a move is
  read against what upstream changed first (Daniel, 2026-11-21: *"D5 a)"*; ADR-0075's amendment
  of that day; [[craig-image-updates]]). How a move is made: the recipe's TO BUMP BY HAND block
  and [`app/craig/README.md`](app/craig/README.md), «How the image moves».
- **Jellyfin's major** (`app/jellyfin/image.nix`): the press moves its image inside 12 (the tag
  `12`) and never past it, and its receipt says when a `13` tag exists; 13, and every major after
  it, is a move by hand behind a backup taken for it, because a major's first start changes the
  database in a way only a full restore undoes (Daniel, 2026-11-14: *"We move on its own; its own
  session."*; 2026-11-22: *"this means a version jump to 13 is still manual - we should therefore
  add it to the list of manually updated images"*; [[jellyfin-12]]). How a move is made and undone:
  [`app/jellyfin/README.md`](app/jellyfin/README.md), «Version — and how it moves».
- **Authentik's next line** (`app/authentik/image.nix`), held since 2026-12-05: the press moves its
  image inside 2026.8 (the tag `2026.8`) and never past it, until [[authentik-line-2026-11]] makes the
  hop safe and gives the recipe its `majors = "line"` rider back. The press of that day carried
  2026.8.7 → 2026.11.0 and its gate's walk went red: 2026.11 dropped the tenants the declarations
  read, and its server exited seconds after a second Django process started in its container — how
  msa2 runs the declarations (Daniel, 2026-12-05: *"a"*, the hold, at [[release-2611-last-2605-press]];
  ADR-0075's amendment of that day).
- **The published sites' libraries and fonts** — KaTeX, Mermaid, d3, pixi.js and three web
  fonts, npm files the Quartz v5 image serves from the sites instead of a CDN
  ([`app/quartz/site-libs.nix`](app/quartz/site-libs.nix)); the press has no route for an npm
  file, and the gate reds when a Quartz move makes a plugin ask for one the image does not carry
  (Daniel, 2026-10-03: *"yes, move them by hand and open the press task"* — [[press-npm-pins]];
  ADR-0075's 2026-10-02 amendment). Since 2026-11-20 an eighth, Leaflet 1.9.4, which the campaign
  wikis' map plugin serves — the last of its 1.x line, so it has nothing to move to until 2.0, a hop
  of its own (Daniel, 2026-11-20: *"as recommended"*; [[quartz-v5-campaign-sites]]).
- **The NixOS release line** — the branch a flake names for nixpkgs: `nixos-26.11` for msa2, nas and
  kopia since 2026-12-05 ([[release-2611-triangle]]) and for the images' own package set since the same
  day, at the hosts' revision ([[images-follow-release]]), and for nixci since 2026-12-06
  ([[release-2611-nixci]]); `nixos-26.05` still in forgebee's, wallbee's and probepi's repos, each until
  its own session of [[release-2611-upgrade]]. How a release made by hand can ride the roster's
  whole-update hold on the flake hosts, and why a box repo's cannot: `hosts/msa2/press/README.md`,
  «What a hand holds back». The press moves
  an input only within the branch its flake names, never onto another (ADR-0102's amendment of
  2026-11-16), so a new release is a change by hand: the hosts' own, a session per repo (Daniel,
  2026-11-14: *"yes - given the press doesnt already move them."*; [[release-2611-upgrade]]), and the
  images' own package set ([[images-own-pin]]) in one change after the hosts have landed on the new
  release, carrying the fixes the images need there (Daniel, 2026-11-23: *"yes we have to move the
  "pin" to nix 26.11 -> afterwards everything moves again. Am I wrong here? But its one change."*;
  ADR-0080's amendment of that day; [[images-follow-release]]). After that change both name one
  branch again, and the press moves them together. That change restarts every pod with an nginx seat,
  not only those whose images move: each pod's unit names the page rule and the ambiguous-path rule by
  store path, and both are built from the images' set — on 2026-12-05 every pod on msa2 but GitLab's
  two ([[images-follow-release]]). Before any of it, the new release is read against
  every repo of the estate at one commit of its branch: each repo's own gate builds that commit as a
  draft that never merges — a gate rehearsal (below, «A press red at its gate»), flake check kept
  going, each box repo building its whole system — while NixMain only evaluates and reads source
  (26.11's read, [[release-2611-branch-read]]). estate-lib's own checks name the line too — its
  flake, with no lock, takes the newest commit of that branch at every gate run — and move by hand
  once the boxes that import it have ([[release-2611-estate-lib]]); nixsurfer's, NixMain's (zaneyos)
  and megbook's repos, outside the press, move their own ([[release-2611-nixsurfer]],
  [[release-2611-nixmain]], [[release-2611-megbook]]), and nextcloud-ondemand's checks follow the two
  stations that build its module ([[release-2611-nextcloud-ondemand]]). No repo of the estate is to
  keep anything on a release that has lost support (Daniel, 2026-11-28: *"every box and repo should
  not have any 05 dependancyies"*).

## GitLab — both instances update by press ([[gitlab-update-path]], ADR-0075 amendment)

Two GitLab EE omnibus pods: `gitlab.manamesh.org` on msa2 and the forge
(`forge.manamesh.org`) on forgebee — on forgepi until 2026-11-09 ([[forge-on-beelink]]). The press
reads the forge's pin in forgebee's repo and writes the forge's recipe there, x86_64 as msa2's,
since 2026-11-29 ([[press-reads-forge-pin]]); from 2026-11-13 until then that read raised a named
hold, holding the **whole** GitLab hop so msa2's half never moved without the forge's. forgebee's
own guard is the forge's door since 2026-11-29, as msa2's preflight is msa2's: a press's stage
moves the forge's GitLab only once the running forge has finished its batched background
migrations, and every other move is refused by name ([[forge-gitlab-door]]; its first real stage
is the first run's GitLab step). **Since 2026-11-21 a hand holds GitLab as well** — `holds.gitlab` in
the press's roster, both instances and both runners (Daniel; [[press-holds-by-hand]]): the
rebuilt press's first run takes GitLab's hop as a step of its own, last (ADR-0102, decision 10),
and that step is the merge that takes the line out. Until then nothing moves GitLab, whatever
the rules can read.
Since 2026-08-21 their pins live as **pullImage
recipes** — `app/gitlab/image.nix` + `app/gitlab-runner/image.nix` here,
`app/forge/image.nix` in forgebee's repo (`manamesh/forgebee` on msa2's GitLab), where the
forge runs since 2026-11-09 — not in compose; the pod loads the
image from the nix store (`modules/service-pod.nix` `images`). The recipe's
`finalImageTag` is *vendor tag + digest's first 12 hex* — the tag IS the pin.

- **GitLab and nixci's runner move as a pair** (`press/rules.py` `resolve_gitlab`,
  Daniel 2026-10-27, [[gitlab-runner-floor]]). The picker reads BOTH instances' current
  pins (the forge's in forgebee's repo, at the `main` part 1 read) and the running
  runner's version (through the forge's API, with a read-only token of the press's own,
  `msa2-press-runner-read`, since 2026-11-29), and takes the highest version reachable in
  **one legal hop** (never past an unvisited required stop; landing on one is legal)
  **among the versions whose runner GitLab has published and that the running runner
  allows** (the floor: same major, the runner ≤2 minors behind, ahead OK). In the same
  press nixci's runner moves to the newest runner patch of that minor, and msa2's own
  runner too. A version kept out is named in the receipt — *"19.5.1 waits until
  nixci's runner (19.2.1) reaches 19.3"*, or *"…waits for GitLab's 19.6 runner, not
  published yet"* — beside the hop, or as the hold when nothing inside is newer.
  Anything unreadable **holds gitlab by name** — the rest of the press proceeds.
  Instances behind the target move independently, so a held side heals on the next
  unheld press. Each instance's move is in the commit of the repo that carries it: msa2's
  in manamesh's, the forge's in forgebee's ([[press-reads-forge-pin]]).
- **nixci's runner is GitLab's own release binary**, pinned in nixci's
  `modules/gitlab-runner-release.nix` (`version` + GitLab's `hash`) and written by the
  press into nixci's press MR, beside its lock. nixpkgs' source build, its home until
  2026-10-27, stood on 19.2.1 from 2026-08-11 while GitLab shipped 19.5 (a required
  stop) and held both GitLabs on 19.4. The runner never moves down, and it moves only
  when GitLab's `release.sha256` for that version carries a good signature from
  GitLab's release key (`hosts/msa2/press/gitlab-runner-release-key.asc`,
  fingerprint pinned as `RUNNER_KEY_FPR`) and the downloaded bytes hash to it — else it
  holds by name (*"nixci's runner HELD — …"*) while GitLab's own hop goes on, the pair
  split and said so. **At a GitLab major the runner goes first**: the floor lets no
  20.x GitLab pass a 19.x runner, so the press that finds the next step in a new major
  moves the runner alone (*"crosses to 20.0 ahead of GitLab …"*) and GitLab follows on
  the next press. nixci's gate builds the pin and runs it, so a pin that does not run
  cannot merge. **The key expires 2027-02-26**: once GitLab extends or replaces it,
  refresh the key file by hand MR (fetch it from the URL its docs name and check the
  fingerprint they print); until then every runner move holds by name, never unchecked.
- **A hand move of nixci's runner** writes `version` and the hash GitLab lists for
  `binaries/gitlab-runner-linux-amd64` in that release's `release.sha256` (SRI form),
  after `gpgv --keyring <the dearmored key> release.sha256.asc release.sha256` says
  `Good signature` from that fingerprint — the same steps the press takes.
- **Enforcement stays three-layered**: the picker proposes only legal hops; the
  admission tickets (`ci/gitlab-upgrade-ticket.sh` here, forgepi's
  `ci/upgrade-ticket.sh`) gate every MR — press-made or hand-made — and parse BOTH
  pin homes; the one-way doors (msa2's deploy preflight, forgepi's self-update
  preflight) prove migrations-drained + a fresh backup pair at the switch. Inside a
  press stage-only landing the msa2 door runs its checks but lifts only the
  reboot-required refusal (`press_stage`, deploy-pull's 5th hook arg) — the ladder's
  backups cover the reboot.
- **Measured, the first hop under the round split (2026-08-26, 19.3.0 → 19.3.1,
  [[press-pi-round-proofs]])**: msa2's door snapshot took its GitLab away 94 s at
  `4-staged`; forgepi's door + pod recreate in round 2 took the forge away **7m07s**
  (snapshot 55 s, image copy 43 s, switch, GitLab boot); buildpi's build of the moved
  forge closure took 18 min; the press ran 1h14m end to end and both instances served
  the new version. The two self-healing red classes such a press produces are
  [[forgepi-self-update-round-retry]] (msa2's GitLab away ~13.5 min per press) and
  [[forge-away-puller-reds]] (every puller of the forge fails one tick).
- **Hand MRs stay first-class**: write any legal version into the recipes (keep the
  tag's digest suffix in step — the ticket REDs a stale one); the picker continues
  from wherever your hand put it.
- **A skewed pair has a leash**: `forge-version-watch` on msa2 tolerates
  forge-vs-pin skew for 7 days, then reds — the watchdog for a parked forge hop.

## Vendor recipes — every recipe but the hand-moved ones (the list at the top) moves by press ([[press-recipe-versions]] parts 1 and 2, 2026-09-03)

Every `pullImage` recipe that declares a **tracked tag** is moved by the press's **walker**
(`press/rules.py` `resolve_recipes`), in the same MR the press already opens:

- **The contract** is a few regex-parsed lines in a `let` above the `pullImage` call (its
  argument set is closed, so nothing extra fits inside), and a file may hold several calls,
  each with its own `let` (the ytqueue pair — the walker cuts a file at every call).
  `trackedTag` is either a NAME (`alpine`, `18-alpine`, `stable` — the floating class) with
  `versionFrom = "env:NGINX_VERSION"` / `"label:org.opencontainers.image.version"` naming
  where the image's own config spells the version, or a SHAPE (`v*.*.*`, `*.*.*` — the
  version-tag class, part 2) with `versionFrom = "tag"`: the version IS the tag. Optional,
  each exactly once: `lockstep = "<file>"` (a literal `image:label@digest` copy moved in the
  same commit, or the recipe holds — the gate jobs that run a recipe's own image: authentik's
  walk, and kestra's validation until its hold; a flake check that takes the recipe's own
  derivation as its input needs no lockstep — silverbullet's four, `checks.silverbullet-image`,
  `checks.silverbullet-addresses`, `checks.silverbullet-code` and `checks.silverbullet-fetch`,
  rerun in the press's MR
  because the input moved, with nothing copied), `landingBar = "<gatus key>"` (a row
  whose newest result since msa2 booted into the landing must be green before part 3's
  station `green` lets the boxes after msa2 reboot, a fresh red of the row's own holding the
  press there at once in its words and Gatus's own heartbeat red waited past — ADR-0065's
  amendments of 2026-09-28 and 2026-11-29, `hosts/msa2/press/live.py`, THE LANDING BARS;
  authentik's flow walk, pushed once at that boot, silverbullet's look at its synced spaces,
  pushed every five minutes, and kestra's exec heartbeat until its hold), `baseConfig = "restated"` (hold on any non-Env drift of the base's config —
  nextcloud), `majors = "hop"` (a major-bounded name tag takes `<N+1>-fpm` the press it
  exists — nextcloud, [[nextcloud-major-picker]], session 26) or `majors = "line"` (a
  release-line tag moves to the next listed line from its own newest patch — authentik,
  [[press-release-lines]]). No `trackedTag` = never
  touched — minecraft, the Higgs engine image and the imagegen engine image, each by decision
  (`app/minecraft/README.md`; ADR-0085 §3 — the tts entry below; ADR-0088 §3 — the imagegen
  entry below), and, held since 2026-09-13 until Kestra
  retires, the Kestra engine ([[kestra-retire]] — the kestra entry below),
  and since 2026-11-21 Craig's image (ADR-0075's amendment of that day — the craig entry below),
  and since 2026-11-29, until Kestra retires too, its sandbox image (the kestra / exec sandbox entry below),
  and SilverBullet's image, until [[silverbullet-3]] (the list at the top).
- **The walk**: ask the registry which digest the tracked tag points to now (a manifest HEAD
  on the plain OCI API — the index digest, which is what the recipes hold); same digest →
  current; a new one IS the version move: read the version from the config blob, prefetch by
  digest with the final name:tag, rewrite the three pin lines. The new label keeps the old
  label's suffix (`1.31.5-alpine`, `2.0.78-stable`). Anything unreadable **holds that recipe
  by name**; the rest of the press proceeds. In the rebuilt press's part 1 the prefetch is
  a download only the first time: after that the hash is answered from the newest
  prepared update, for as long as msa2's store holds the image
  ([`hosts/msa2/press/README.md`](hosts/msa2/press/README.md), «What moves: the pins»).
- **The version-tag walk** (the exact-tag class, part 2): the walker lists the registry's
  tags — every page of the plain OCI `tags/list`, or it holds — keeps the FULL matches of
  the shape (one `*` per numeric run: `v2.0.0-rc14`, `v1.3.37-no-plugins`, `v2.7.2-amd64`,
  `v1.161.0rc1` all fail it by construction), takes the highest by number and HEADs it for
  the digest; same digest = current. The same list always gives the same answer and page
  order is irrelevant. **A tag's version is the shape's one dotted run of numbers, its fixed
  numbers in it** (since 2026-12-01, [[press-shape-literal-runs]]): `v*.*.*` reads `1.3.37`,
  a shape held to a major reads the major too (`6.*.*` reads 6.7.2, where the stars alone made
  it `7.2`), a pre-release line reads the one run its star stands in (`v2.0.0-alpha.*` reads
  `2`), and a shape whose stars sit in two runs (`*.*-r*`) is refused. The label keeps its
  prefix too (`v1.3.33` → `v1.3.37`). Zero matches
  is a hold; a newer-looking tag OUTSIDE the shape with the same number of parts as that
  version (pre-release words excluded) is a warning — a vendor that dropped the `v` or added
  a suffix would otherwise read "current" forever, and a major past a shape's fixed one
  (Font Awesome's 7.x beside `6.*.*`) would never be named; a different arity is a second scheme
  living beside ours (mautrix's `v26.08` aliases `v0.2608.0`, same digest) and stays quiet.
  Why not `latest`: measured 2026-09-03, dock.mau.dev's `latest` is a moving commit build
  with no labels and ghcr's synapse `latest` is a second build of the release with a
  different digest — a channel tag is the vendor's interpretation; a shape is ours, and it
  is declared in the file.
- **The customers today** — count them, never trust a list here:
  `grep -c '^\s*trackedTag = ' app/*/*.nix modules/*.nix | grep -v ':0$'` (2026-09-03: 16
  files, 17 recipes — the ytqueue file holds two). The floating class: nginx `alpine`
  (mainline, minors cross — Daniel 2026-08-29); postgres `18-alpine` / `18` (bounded by
  MECHANISM — a major is a dump-and-restore — so the walker refreshes inside 18 and REPORTS
  `postgres:19… exists` in the receipt the day it does; never a hold, which would freeze
  patches — Daniel 2026-09-03); jellyfin `12` (bounded the same way since 2026-11-22 — a major
  is a one-way database migration — so the walker refreshes inside 12 and REPORTS
  `jellyfin/jellyfin:13 exists` the day it does; the major is a hand move, the list at the top —
  [[jellyfin-12]]); redis `alpine` / `latest` (majors too: both instances are
  ephemeral); the kestra sandbox quay `latest` until its hold of 2026-11-29; factorio `stable` (the channel tag IS the pin
  rule, ADR-0045); foundryvtt felddy's `release` (majors too — kopia is the net, Daniel
  2026-09-02, superseding the 14.x hold); nextcloud `<major>-fpm` (bounded like postgres
  INSIDE the major, and across it by the `majors = "hop"` rider — [[nextcloud-major-picker]],
  2026-09-03: the press takes the successor tag the moment it exists, one major per press by
  construction (`pick_major` asks for N+1 only), the trackedTag line moved with the pins, the
  receipt saying `major hop 34 → 35`; an unreadable successor probe holds by name, and so
  does the `baseConfig` drift a major often brings — restate by hand, the next press hops;
  a hand MR's backstop is `ci/nextcloud-upgrade-ticket.sh`, no switch-side door by
  [[nextcloud-upgrade-rollback-door]]'s answer; Daniel's call: hop the day the tag exists,
  no `.0.1` wait); authentik's release LINE (`2026.8` on 2026-09-28; upstream moves it to
  the line's newest patch) walks inside the line and across it by the `majors = "line"`
  rider ([[press-release-lines]], 2026-09-28) — the rider off and the line held on 2026.8
  since 2026-12-05 («Moved by hand», [[authentik-line-2026-11]]): lines are taken in order, from the newest
  patch of the current one, and the image refuses a skipped one, so `pick_line` READS the
  lines from the tag list — they are not arithmetic (2025.12 → 2026.2 → 2026.5 → 2026.8) —
  and hops to the smallest listed line above only when the recipe holds its line tag's
  digest and no newer patch of the line is tagged; otherwise the press takes the patch and
  the receipt warns `line <next> is out — the newest <line> patch comes first`. The hop
  lands on the next line's tag (its newest patch), rewrites the `trackedTag` line with the
  pins and reads `(line hop 2026.8 → 2026.11)`; one step per press. A target labelled as a
  pre-release or older than the running version is never taken (an older image only warns
  on a newer database — ADR-0090), and an unreadable tag list or label holds by name —
  upstream labelled its images `refs/tags/version/<v>` up to 2026.5.7 and plain `<v>` from
  2026.8.1, so only the current format is readable, measured 2026-09-28. A hand MR's backstop
  is `ci/authentik-upgrade-ticket.sh` — no downgrade (the revert of a press MR after its move
  above all), trackedTag line = pin line, tag = digest; it reads no registry, so the skip and
  the newest-patch rule stay the walker's, and the image refuses a skipped line at start. Its
  `landingBar` is `services_authentik-sign-in`, the flow walk msa2 runs when the pod comes up on something
  new — never on a clock — so no Authentik move is green until the walk has passed on it (ADR-0090's
  2026-09-28 amendment; `app/authentik/README.md` §Checking the doors after a change) — and
  before the merge the gate walks the new version: its `lockstep` is `ci/forge-gate.yml`, whose
  `authentik-walk` runs in the recipe's copy against a scratch PostgreSQL, the declarations check
  and the walk inside, so a move that breaks signing in reds the press MR and stops the press at
  `3-gate` with nothing touched ([[authentik-walk-in-gate]]; holding Authentik is its opt-out). The
  version-tag class, majors included (Daniel 2026-09-03, kestra too — ADR-0065 amended):
  synapse, whatsapp, livekit, ytptube, kokoro (`v*.*.*`), lk-jwt, bgutil and manyfold-solo (`*.*.*`
  — their vendors' tags carry no `v`), and silverbullet until its hold of 2026-11-29 ([[silverbullet-3]]; `*.*.*-slim` — the full match leaves out
  `latest-slim`, `edge-slim` and the Chromium variant; the git-lfs its pod binds in is not in the image
  and has no pin — one static file built from the package set, so it moves with nixpkgs,
  `app/silverbullet/git-lfs.nix`; since 2026-10-11 its `landingBar` is `services_silverbullet-spaces`,
  msa2's look at the synced spaces on the new release, and before the merge the gate runs the new
  image itself — `checks.silverbullet-image`, `checks.silverbullet-addresses`,
  `checks.silverbullet-code` and `checks.silverbullet-fetch` take the recipe's
  derivation as their input, so the press's own MR reruns them, no lockstep line — and a release the
  accounts check, the look or obsidianai's addresses cannot work with, or one whose client runs a
  file, or fetches for a note, that silverbullet-sync would carry into a twin, reds the press at `3-gate`
  with nothing touched, [[silverbullet-image-in-gate]], [[silverbullet-sync-space-lua-fence]]). kestra was one (`v*.*.*`, adding `lockstep` — the gate
  job's copy — and `landingBar` — `services_exec-heartbeat`) until its 2026-09-13 hold; the
  riders stay in the walker for the migration to restore; the ytqueue pair moves both-newest, and its
  invariant — the provider's major equals the plugin bundled in ytptube, unreadable from
  image metadata — is watched by msa2's health publisher (`ytqueue-pair-mismatch` reds
  `hosts_msa2` on the plugin's own log line, `hosts/msa2/ytqueue-pair-check.nix`).
- **The sidecar is PAIRED, not walked** (`resolve_netbird`,
  [[netbird-sidecar-version-picker]], ADR-0075's 2026-08-29 amendment): its target is
  `pkgs.netbird.version` from the lock the press has just moved — the host agent's version —
  and the registry is asked only for that version's digest. A host agent OLDER than the
  sidecar holds; the press never moves it backwards.
- **The image-line homes — part 3, live 2026-09-04** (`resolve_images`, the fourth
  resolver): the CI job images (`ci/*.yml`, `sites/*/.gitlab-ci.yml`), the runner config's
  floor images (`app/gitlab-runner/config.toml`) and the Kestra flows' task images
  (`app/kestra-flows/*.yaml`) are digests the walk rewrites IN PLACE — no recipe, no
  prefetch (nothing is hashed: the runner and the exec sandbox pull by digest). A line opts
  in with a **marker** in its trailing comment, one of three words, each naming where that
  line's version lives: `# tracked: <tag|shape>` (the registry — the same two classes as
  the recipes: a name tag re-resolved, `3.12-alpine`, or the highest full match of a shape,
  `*.*.*` on the gate's `nixos/nix`), `# lockstep: <recipe>` (a recipe's literal copy —
  the gate's kestra and authentik jobs — moved with the recipe), `# loaded: <recipe>` (a store-built
  image's FIXED tag the loader re-points — `dnd-worker:ci`, `quartz:ci`, and the
  Kestra flows' `localhost/kestra-task:exec` — moves with nixpkgs, never here),
  `# held: <reason>` (a digest a NAMED mechanism limit stops from moving — never resolved,
  but named HELD with its reason in every receipt so the gap stays visible). **No line
  wears `held` today**, and both lines that ever did left it the same way: the mechanism
  limit was FIXED, not tolerated — the gate's own image after one day
  ([[gate-image-nix-cache]]), the eight Kestra task-image lines after a day and a half
  ([[kestra-task-images-loaded]]). A hold is a receipt, not a home. Tracked lines are
  grouped by image and tag (the four `python:3.12-alpine` lines are ONE pin), each group
  resolved once and rewritten on every line in one commit, or HELD by name: a bare tag (a
  marker is not a pin — pin it), lines that disagree (align them by hand), an unreadable
  registry. In a CI file a job's `services:` list is a home too, in ONE form: `- name:
  <image>:<tag>@<digest>` with its marker on that line (the scratch PostgreSQL beside the gate's
  `authentik-walk`, `# tracked: 18-alpine`); a bare string, a map opening with another key, an
  empty name or an inline list is refused by line, so no service sits where the lint does not
  look (`CI_HOMES` in press/rules.py, [[authentik-walk-in-gate]]). The declared-pin lint (`ci/declared-pin-lint.py`) imports
  the walk's own parser and scan set, so "every image line is declared" (the lint reds a
  bare tag and an unmarked digest alike; its waiver list is EMPTY since 2026-09-04) and
  "every declared line moves" (the walk) are one enumeration. **Count the customers**:
  `grep -rhoE '# (tracked|lockstep|loaded): \S+' ci sites app --include='*.yml' --include='*.yaml' --include='*.toml' | sort | uniq -c`
  (2026-09-04, after session 36: 7 tracked lines in two groups — `3.12-alpine` ×4,
  `rootless` ×3 — 1 lockstep, 14 loaded, 0 held). What the
  gate does NOT prove: a floating group's new digest is exercised only by its consumers —
  diagnostics when played, the landing render on the next `sites/` change, the buildkit
  floor never (no job uses it) — the same coverage a hand bump had. The Kestra lines are
  no longer in that sentence at all: they are `loaded`, so their bytes move with
  `flake.lock` and `services_exec-heartbeat` exercises them within 25 min of every
  converge, not only of a digest bump. **The
  gate's own image is not a line at all since 2026-09-04** ([[gate-image-nix-cache]]):
  every forge gate job runs in nixci's runner default, `forge-gate:nix`, a nix build of
  NIXCI's nixpkgs (static tools outside `/nix`, no store layers) docker-loaded on that box
  at every converge — so its nix version rides nixci's `flake.lock`, moved by the press's
  sibling resolve and named in the receipt's `siblings:` clause, and the press MR's own
  pipeline is still the proof (it runs on whatever image nixci serves). Each gate's flake
  check builds with another nix: its own repo's `nixVersions.latest` — manamesh's
  `flake-check` since 2026-09-14, the other repos' gates since 2026-11-22 — so the press's
  nixpkgs move moves it ([[gate-realisation-memory]], [[gates-build-every-check]], ADR-0070
  §5). The hosts' own nix stays the release's default, by decision (Daniel,
  2026-11-21): no host's build came near a limit — nas and kopia peak at 6–7 GB, msa2 at
  33.6 of its 96 GB — and the press builds one system per nix call
  ([[host-nix-scheduler-memory]]). msa2 loads the same recipe for edgewalk's jobs, estate-lib's `gate-image.nix`, built from
  THIS repo's nixpkgs, so its image moves with this `flake.lock` and between presses the two boxes' copies
  can differ ([[edgewalk-nix-volume-seed]]). The day before,
  the walk moved the pinned line once and eleven jobs died with `shell not found`: nixci's
  `/nix` volume was a snapshot of the first image that mounted it and hid the moved image's
  store; now the volume is a cache the box creates non-empty, roots per pipeline and
  collects weekly, and an image that keeps nothing under the mount cannot be hidden by it.
- **The receipt names every surface**: the MR body, the no-op line, the `6-done` state and
  the ntfy receipt each carry a `recipes:` clause and, since 2026-09-04, an `images:`
  clause (each tracked group as moved — `nixos/nix 2.34.8 → 2.35.2 (1 line in
  ci/forge-gate.yml)`, `python 3.12-alpine digest refresh (4 lines in …)` — current, or
  HELD with its reason; the title lists the moved groups by name) — the sidecar and every walked recipe as
  moved, current, or HELD with its reason, a bounded tag's successor and a shape's outsider
  warning beside it, a major hop as `(major hop 34 → 35)`, a line hop as
  `(line hop 2026.8 → 2026.11)` and a waiting one as its `⚠ line … is out` warning, a lockstep file as
  `+ci/forge-gate.yml`, a landing bar as `pending` in
  the MR body and `met <stamp>` at 6-done, and a file's two recipes as one
  `pair(ytqueue): …` clause. The MR title names only what moved (`; kernels: latest 7.3 → 7.3.1,
  default 6.18.59 → 6.18.60; sidecar 0.77.0 → 0.77.1; recipes: nginx, redis`, with `(new line)` when a
  kernel changes line, ADR-0097), inside GitLab's 255-character limit: past it each list is
  counted (`recipes: 13 moved`) while the body keeps every name, the door every MR passes
  cuts anything still longer, and an MR GitLab refuses stops the run red at `2-resolve` in
  GitLab's own words — on 2026-09-23 a nine-day press's 305-character title crashed the run
  there ([[press-mr-title-length]]).
- **Proof**: the self-test runs in the build against a stubbed registry, every hold fired —
  part 2 (260 checks) walks a version-tag customer with a lockstep file across two tag pages,
  a pair file, a restated base config agreeing and drifted, and the landing bar met, at its
  bound and with Gatus dark; the pair's health check proves both its verdicts against
  fixture logs in its own build; the landed binary's `--dry-run` on msa2 named all 17
  recipes in 19 s on 2026-09-03 (eight moves, nine current). **First press with part 2,
  2026-09-03 18:01–18:49Z**: the eight moves landed in one run — kestra with the gate
  job's copy and the first `6-bar` wait (met at 18:40:03Z by the first post-landing
  heartbeat, 6.5 min after the pods came up), synapse, lk-jwt, livekit, kokoro, the
  ytqueue pair, nextcloud's base refresh under the drift hold — Gatus green after, no
  Pi round; a first attempt that evening red-lined at 3-gate because `kestra-validate`'s
  10 m budget was spent on the cold pull of the new engine image (9 m 42 s) — the job's
  timeout is now sized to the pull ([[press-recipe-versions]]'s Log has the timeline);
  `update-press --dry-run` resolved and printed every recipe's target or "current" without
  downloading anything (dry never prefetched). **That command is no longer on msa2:** it left
  with the old press's units on 2026-11-15, and what an update would move is part 1's to say
  once it decides the pins ([[press-download-and-build]]). The program's file went on
  2026-11-28, and the rules' own file runs nothing but its self-test
  ([[press-rules-own-file]]) — until then it could still be started by hand out of a checkout,
  where dry mode took the shell's directory for its work tree and a red paged
  `manamesh-update` as a real run's would, two false reds from a dry run started in `/root`
  on 2026-10-11 ([[press-dry-run-pages]]); the hold branch was fired once for real on
  2026-09-03 with a bogus tag (the task's Log). **First press receipt 2026-09-03 15:47Z**: seven moves
  landed in one run (the sidecar, nginx, glibc postgres' digest, both redis, the sandbox,
  foundryvtt), two current, none held — 44 minutes end to end; [[press-recipe-versions]]'s
  Log has the timeline.
- **Hand MRs stay first-class**: write any digest into a recipe (each header's `TO BUMP BY
  HAND` block); the walker continues from wherever your hand put it. A moved recipe is gated
  as a derivation by the forge — a digest whose prefetch hash does not build cannot merge —
  and lands under the ladder like every other pin: backups first, then the reboot waves.
- **Source pins move too, since 2026-09-04** ([[craig-upstream-on-press]], session 33 — the
  fifth resolver, `resolve_sources`). Quartz's image is compiled from somebody else's SOURCE at
  a pinned rev (`app/quartz/`, moved by the press from 2026-10-02 until its pin of 2026-11-21 —
  by hand since, the list at the top — as v4's recipe was until it left, [[quartz-v4-leaves]]) — craig
  was the first, its upstream tree and its fdkaac helper, until Craig v3 took upstream's own
  image ([[craig-v3-hop]]) — and so, since 2026-10-26, are the agent
  box's two BPMN tools, bpmn.io's linter and layout command (`app/obsidianai-box/bpmn/`,
  [[obsidianai-bpmn-layout]]), and since 2026-11-14 the BPMN viewer the published sites serve,
  bpmn.io's bpmn-js, its browser module joined by esbuild from the release's `lib/`
  (`app/quartz/bpmn-js/`, [[bpmn-on-the-sites]]), and since 2026-11-20 the markers' icons on the
  campaign wikis' maps, Font Awesome Free 6, whose tag carries its built files, so nothing is built
  (`app/quartz/font-awesome.nix`, `tags:6.*.*`, [[quartz-v5-campaign-sites]]). Each
  declares a contract in its own `let` attrset — `trackedSource = "github:<owner>/<repo>"`,
  `trackedRef`, the names of the attrs the press rewrites (`revAttr`, `hashAttr`,
  `versionAttr`, `yarnHashAttr`), optional `coupledFiles`, `successorRef` and `submodules` —
  and the press resolves the ref, prefetches by SHA (`nix-prefetch-git`; a branch or tag is
  resolved through the forge API first, so the fetch is pinned to a commit and the echoed rev
  is asserted exactly), then rewrites the pin lines. **The route is declared per pin because
  "latest" means three different things here**: craig published no release, no tag and no
  version at all (branch, while it was here), quartz's own upgrade path is a branch pull and its newest GitHub
  *release* is from 2023 (branch), fdkaac publishes tags and no releases (tags, using the
  walker's own shape picker), and the three bpmn.io packages tag every release and keep their
  `package-lock.json` at the tag (tags: bpmnlint on its major's line `v12.*.*`, bpmn-js on its
  `v18.*.*`, bpmn-auto-layout on the 2.0.0 pre-releases that alone carry its command,
  `v2.0.0-alpha.*`). What rides along in the same write: `yarnHashAttr` recomputed from the
  `yarn.lock` INSIDE the fetched tree, and `coupledFiles` copied out of it (the BPMN
  tools' and the BPMN viewer's vendored
  `package.json`/`package-lock.json`, whose builds refuse to differ from the rev's) — npm's lock
  moves this way when its upstream keeps one in git, and a file from npm alone has no route yet
  ([[press-npm-pins]]). A `successorRef` is reported in every receipt and NEVER taken — craig's
  `master` (v3 since 2026-08-30) was one until Craig v3 ([[craig-v3-hop]]), and Quartz v4's `v5`
  until v4's recipe left ([[quartz-v4-leaves]]) — v5 had a recipe of its own, which the sites moved to one by one ([[quartz-v5]]).
  A `tags:` successor that no tag matches yet reads `not published yet`, without the ⚠: the
  tag list was read, and nobody has published one — bpmn-auto-layout's final 2.0.0 until it is
  out (2026-10-26). **A `tags:` route's version is the tag's whole version**, as the walk reads it —
  the press writes nothing else — so a line held to a major by its shape writes the major too:
  bpmnlint's `v12.*.*` keeps `bpmnlintVersion = "12.2.0"` and `version = bpmnlintVersion`, and a
  newer major shows as a tag outside the shape. Until 2026-12-01 the press wrote the stars' numbers
  alone, and those pins spelled their version around them (`12.${…}`, [[press-shape-literal-runs]]);
  bpmn-auto-layout's `v2.0.0-alpha.*` still does, since its one run is the pre-release's number. The
  declared-pin lint refuses a version attr the press would not read back from a tag the shape
  matches.
  **Count the customers**:
  `grep -rc 'trackedSource = ' app modules --include='*.nix' | grep -v ':0'`
  (2026-09-04: `app/quartz-builder/image.nix:1`, `app/craig/image.nix:2`).
  ⚠ **A source move is a REBUILD, not a pull** — its failure mode is a red gate that stops
  the whole press, where a bad digest holds one line. Build a moved rev before the press sees
  it (session 33 built all three), and keep a branch-routed pin on a line whose SHAPE the
  build is written for.
  ⚠ **The walk's prefetchers bring binaries the press never names.** `prefetch-yarn-deps`
  shells out to `tar` when a `yarn.lock` entry resolves to a git repo (it packs the fetched
  repo itself) and to `nix-hash` for its hashing step, and its own wrapper carries neither —
  it inherits both from whatever PATH runs it. craig's lock has such an entry and the press's
  wrapper had no tar, so the walk's first real run held craig at rc=1 (2026-09-04). The
  requirement lives in one place, `REQUIRED_TOOLS` in the rules (`hosts/msa2/press/rules.py`),
  and **part 1's pins walk refuses by name** if any of it is off the PATH (`press/pins.py`) — a
  config error is a refuse, never a wait. Teach `pinsTools` in `hosts/msa2/press.nix` and the
  table together: the pins' suite holds the two to each other where msa2's system is built.

## The press moves two repos — manamesh and nixci (since 2026-11-13)

One press resolves manamesh and its one sibling, nixci; each sibling gets its own gated,
sha-pinned MR on its own GitLab, and the receipt names every repo's outcome. From 2026-08-22
([[press-six-repo-resolve]]) until 2026-11-13 it resolved six siblings — nixci and the five Pi
repos (wallpi, forgepi, watchpi and probepi on the prebuilt lane, buildpi on its own); the Pis'
four left with their boxes and probepi's with round 2 ([[pi-round-retired]]). probepi joined the
rebuilt press on 2026-11-28 ([[probepi-in-the-press]]; ADR-0102's amendment of that day): its repo
is one of the press's five, and its box the seventh, after nixci.

**One estate-lib in every repo** ([[press-runs-itself]] #35, ADR-0096's amendment): every repo
the press moves imports estate-lib, the code the repos share — the forge's repos from the forge,
nixci and forgebee from its read-only copy on msa2's GitLab, which the forge's push mirror writes.
At `2-resolve` each sibling's pin is held to manamesh's: a copy that trails is waited for (up
to ten minutes, the wait named in the state line) and its input updated again; then every lock
is compared, and a press whose repos would lock different commits — or one commit with two
contents — stops red at `2-resolve` before anything merges, each repo's pin named. The receipt
carries `estate_lib`: the commit, the repos that import it, and those that do not. Such a red
means the copy's push mirror is broken (the forge's `architecture/estate-lib` → Settings →
Repository → Mirroring repositories; msa2's `gitlab-mirror-watch` reds `hosts_msa2` for it
between presses) or that estate-lib took a merge during the press — the next press takes it.

**The boxes after msa2** (ADR-0101, [[press-one-order]], since 2026-11-08): a sibling marked
`stage` in `hosts/msa2/update-press.nix` — nixci today, the forge's Beelink and the others as they
join — merges at `4-siblings` with the stage marker, so its box stages (`nixos-rebuild boot`) and
waits; once the note has been out, point 4 reads through the box's reboot lane (estate-lib's
`reboot-lane.nix`, the one nas and kopia have) that it staged — a box that went live or never
stages stops the press before any pod stops. After `6-gatus` is green, `6-boxes` reboots each such
box in order through its lane and reads it back on what it staged, a new boot id and `booted =
staged_top`, as the nas and kopia waves do, its pool unasked; a box that staged nothing this run is
rebooted all the same, into a stage an earlier run left or into the system it runs. nixci's own
unit does the reboot: one try for a moved kernel, a plain reboot otherwise (its README, *The press's
reboot*). A sibling-only press stages and reboots such a box with no ladder. The resume unit's
start limit grows by one wave per box.

**Round 2 is gone** ([[pi-round-retired]], 2026-11-13). From 2026-08-25 the five aarch64 repos
were held `gated` and merged after `6-done` by `manamesh-update-pi-round.service`, which followed
each Pi to a verdict of its own under `pi_round` in the state file ([[press-arch-round-split]],
[[press-pi-round-reboot-stages]]). The unit, the `--pi-round` mode — an argument the press now
refuses by name — the `pi_round` record, its two drills and the two Pi stations (`5.1-wallpi`,
`5.5-forgepi`) are deleted; the ladder's ids keep their numbers. A press refuses to start while the
resume tail is still active (one change in flight).

## Kernels — nobody bumps them by hand (Daniel, 2026-08-22)

**Which kernel each box runs is [ADR-0097](docs/adr/0097-which-kernel-each-box-runs.md).** msa2 runs
nixpkgs' newest line (`linuxPackages_latest`), and a press can carry a new line to it a day or two after
its release. nas, kopia, nixci, forgebee, wallbee and probepi run nixpkgs' default (forgebee and wallbee
named on it 2026-11-22, ADR-0097's amendment of that day); the Pi 5s ran their vendor's `main`
until the last of them, buildpi, retired on 2026-11-13 ([[pi-consolidation]] #8). A press
moves all of these with no hand. nixci also boots an installed kernel by itself, with one try at it,
at the first self-update tick after a landing outside a press that finds no container running, and
`reboot_nixci` says when it could not (ADR-0097's amendment; `modules/kernel-reboot.nix` and the README
in nixci's repo); in a press its own unit gives the press's reboot the same one try (ADR-0101's
amendment).

The standing posture: **manual kernel bumps do not happen.** probepi (mainline)
got kernel moves with every nixpkgs press until round 2 left on 2026-11-13 — it takes none until
the rebuilt press takes it in — and runs the old kernel until a reboot;
the vendor Pis' kernels sat at the pinned vendor input until they retired.
Both lags are EXPECTED and must become visible, not silent — the queued tree:
[[pi-kernel-lag-visibility]] (booted≠current on the hub, display-only) →
[[pi-tryboot-fallback]] (firmware A/B; a failed boot self-reverts) →
[[pi-reboot-round]] (a tryboot-guarded self-reboot after every landing — round 2 sees
it since [[press-pi-round-reboot-stages]]; the boxes fire it from
[[pi-self-reboot-on-kernel]] on — **live on all four boxes since 2026-08-28**: every
landing boots its trial once, tryboot-guarded, marker `/var/lib/tryboot/tried`; the
per-landing cost is ~1 min of wall, ~40 s of manifest, ~4 min of forge, and every Pi's
self-update waits a dark forge out for 6 min — then the vendor input joins the press,
[[pi-vendor-input-on-press]]). **Since 2026-08-28 that last step is in: the three Pi 5s
track the vendor's `main` and the press moves `nixos-raspberrypi` with the estate nixpkgs
(session 7 on wallpi proved the move — the first Pi 5 kernel-path delta, substituted from
the vendor cachix, booted through tryboot and committed in 37 s; session 8 wired the press, and
the press of 2026-08-28 12:53Z moved it on forgepi and buildpi: round 2 green with all four Pis
`committed`, the three Pi 5s booted on the vendor `main` kernel through tryboot).
The resolve HOLDS a vendor move by name when the vendor's own nixpkgs sits on another
NixOS release than the estate's (ADR-0078 §Amendment 2026-08-28 — ADR-0074's rule with a
tooth); the kernel *version* moves when nvmd bumps it on `main`. probepi's mainline kernel
takes effect on the press that moves it.

**Tryboot was live on the Pi 5s from 2026-08-25 until the last of them, buildpi, retired on 2026-11-13
(ADR-0078 §Amendment "tryboot"); probepi's fallback is its own, on U-Boot ([[probepi-fallback-fired]]).**
What follows is the Pi 5s' firmware scheme. On a box with it, `FIRMWARE:/nixos/default/` is the *committed* generation — the last one that
booted and passed `boot-complete.target` — and a switch writes `tryboot.txt` for the
new one instead of making it the default. So: a plain `reboot` or a power cycle boots
the committed generation, never an untried kernel/initrd; **`reboot-tryboot`** (on the
box) boots the new one exactly once, and it commits itself when healthy or falls back
by itself when not (revert unit, `panic=10`, hardware watchdog). That is the spelling
the reboot round will use; a hand reboot after a kernel-moving press uses it too.
Drilled on wallpi (D1 commit, D2 panic → reset → committed, D3 unhealthy → 10-min
revert → committed); buildpi/forgepi carry a byte-identical copy of the module, no
drill. **The Pi 3s have the same net — watchpi from 2026-08-26 until it retired ([[watchpi-bootcount]]),
probepi since its commissioning** — rebuilt in U-Boot because the mainline kernel cannot set the
firmware flag: the loader on FIRMWARE is the box repo's own U-Boot build (`sysboot` + a one-shot bootcmd, kept
in sync by `uboot-sync`), `extlinux.conf`'s DEFAULT is the committed generation, a
switch writes `trial.conf`, and `reboot-tryboot` plants a flag *file* U-Boot deletes
before booting the trial once. Same spelling, same `pihealth` fields, same health
vocabulary (sshd, netbird, gatus, pihealth-server). probepi carries watchpi's U-Boot shape
since 2026-10-17 (ADR-0093). All five Pis: a plain reboot boots the committed generation.

## The Pi lane — a builder builds, the box downloads (ADR-0078, live estate-wide since 2026-08-22)

**Since 2026-11-13 the lane's one consumer, probepi, takes its system from msa2's cache builder**
— built under emulation, published in the same manifest shape on msa2:8732
(`docs/runbook-nixcache.md`, «The Pi manifest»; ADR-0078's amendment of that date) — and buildpi,
which built only itself after that, retired the same day ([[pi-consolidation]] #8). What follows is
the lane as buildpi ran it; the press's round 2, which merged the Pi repos, was deleted on
2026-11-13 ([[pi-round-retired]]), so nothing moves probepi's inputs until the rebuilt press takes
it in (ADR-0102's amendment).

Since 2026-08-21/22 every aarch64 host rides the **prebuilt
lane**: `buildpi` clones, **evals and builds** each Pi repo's complete system natively
(its `pibuilder` module; triggered by the `manamesh-builders` poke every Pi repo's
merge fires, plus a fallback tick), msa2 pulls the closure over the ssh-ng
dispatch lane and GC-roots it (`hosts/msa2/pibuilder-fetch.nix` — in msa2's store =
served by harmonia, msa2-signed; ADR-0060's one-signer rule unchanged), and the box's
self-update just **looks its rev up in buildpi's manifest (`:8732`), downloads with
`--max-jobs 0` and switches** — no on-box eval, no on-box build, no vendor-cachix
wait, no alignment hold.

- **The press neither probes nor holds any Pi** (every Pi `SIBLINGS` entry carries
  `lane = "prebuilt"` since 2026-08-22): resolve → gate → merge, and the lane lands
  it afterwards. Since 2026-08-25 that merge is **round 2**, after the x86 round has
  certified green, and the press's own Pi round follows the lane to a verdict — red when
  nothing in it moved for 45 min, never "hours later at worst" unwatched
  ([[press-arch-round-split]], [[press-one-run]]). The
  ADR-0074 alignment probe is DELETED — release-proven 2026-08-22 03:04Z when wallpi
  landed 5880666, the rev the probe had held on, without compiling anything on-box.
- **A prebuilt converge costs the box ~25 s and ~67 MB *for a small delta*** (watchpi's
  maiden run, 2026-08-22: 24.6 s wall / 67.1 MB peak / no swap, vs 7m38s / 509 MB /
  219 MB swap on-box — the 1 GB motivation, measured closed).
  ⚠ **That is a maiden-run figure, not the lane's cost.** The download is proportional to
  the closure delta: on 2026-08-25 a three-day `nixpkgs` move (5880666 → a3b9886) had
  watchpi pulling **~131 MB over ~35 min** on WiFi, and its own mesh probes timed out for
  the duration. Quote 25 s/67 MB as the *floor*, never as the expectation.
- **Transfer speed is relay-speed and that is normal**: buildpi's mesh legs run via
  NetBird relay by posture (only nas/kopia/msa2 are P2P-direct today), so a
  full-closure msa2 fetch takes ~25 min (~3.4 MB/s single-stream, ~30 ms per-path
  round-trips). Do not diagnose it as a bottleneck; the lane is asynchronous by
  design and nothing user-facing waits on it.
  ⚠ **~25 min is the FULL-CLOSURE maiden figure; deltas are minutes** — msa2 fetched all
  three Pi systems in under three on 2026-08-25. Reading the maiden number as the steady
  state predicted "most of an hour" for a run that took ~3 min. And 3.4 MB/s is the
  *relay's* ceiling, not a box's: watchpi on WiFi managed **0.08 MB/s with 28k
  out-of-order packets** the same morning. A slow consumer is its own link, not the lane.
- **Watched by Gatus, not the wall**: the wall's *pi builder* card and buildpi's rows left
  with buildpi ([[pi-consolidation]] #8). Paging: `nixcache-build` (a failed build of
  probepi's system), `nixcache-manifest` (msa2's door no longer naming it as served) and
  `nixcache` (harmonia serving).
- **An unserved rev is a visible defer, never a red on the Pi** — the box logs the
  awaited rev and retries on its tick; the red belongs to the builder.
- **A merge is built on its poke, and a poked box lands on its poke** (2026-10-23). Every
  Pi repo's webhook pokes `manamesh-builders` — declared in the forge box's repo, forgebee's
  `modules/forge-users.nix`; until that day
  watchpi's, buildpi's and probepi's merges waited for buildpi's 15-min tick
  ([[pi-repos-builder-poke]]). A poke that lands while buildpi is mid-pass, or msa2's fetch
  mid-run, gets a pass of its own right after — each listener drops a flag that a systemd
  path unit (`PathExists=`) acts on — where it used to join the run already going and wait
  for the next tick: every press's Pi round lost forgepi's poke that way
  ([[pi-lane-poke-absorbed]]). wallpi's own poke (`wallpi-deploy`) came from buildpi, in the
  pass that first said its system was served, until wallpi retired; msa2's fetch used to send it
  seconds earlier, and the box deferred a whole tick ([[pi-lane-poke-before-served]]).
  probepi and buildpi have no topic and land on their own quarter-hour ticks.
- **Break-glass (the narrowed ADR-0060 invariant)**: a dead msa2 pauses probepi's
  *updates* only. Any Pi can still take an update by hand the old way — clone its
  repo on the box, `nixos-rebuild switch --flake` — or via the msa2-side `nix copy` lane
  (watchpi's runbook, which probepi's follows; drilled post-cutover 2026-08-22). The aarch64
  hosts were all consumers — four since 2026-08-22 ([[buildpi-prebuilt-systems]], closed),
  probepi from its first landing on 2026-10-17; forgepi, wallpi and watchpi have retired since.

## Still manual until their own migrations land

- **No vendor recipe** — since 2026-09-03 every recipe but the hand-moved ones (the list at
  the top; craig's among them since 2026-11-21) declares a tracked tag and moves by press (§Vendor recipes above: the floating-tag class and the sidecar with
  part 1, the exact-tag class with part 2). Since 2026-09-02 no compose file carries a
  hand-typed pin — the migration half is complete (count it: the goal's Briefing block) — so
  "unmigrated" is no longer a set. The two lanes (ADR-0080): services with a nix path are
  nspawn NixOS containers — no pin at all, `nix flake update` moves them; vendor-image
  services are `pullImage` recipes, the lane described throughout this guide. The residue
  OUTSIDE recipes — the CI job images, the runner config, the Kestra flow images — moves by
  the same press since 2026-09-04 (§Vendor recipes, the image-line homes: a marker on every
  line, the declared-pin lint's waiver list EMPTY). The last hand-typed rev, craig's
  upstream tree — the one version class that is neither a lock entry nor a tag — moved by
  the source-pin walk from session 33 of [[estate-nix-native]] ([[craig-upstream-on-press]])
  until Craig v3 took upstream's image ([[craig-v3-hop]]).
- **Kestra's engine pin, in its one source + one copy** (recipe-fed 2026-09-01,
  [[service-shape-migrate-kestra]]): `app/kestra/image.nix` is the source — compose
  interpolates it and the flows-sync CLI derives from the same import, so the old
  server↔CLI hand-lockstep is structural now — and `ci/forge-gate.yml`'s
  kestra-validate image is the one registry copy the runner needs, lint-enforced
  against the recipe. A hand bump is two files in one MR — and the press moves both
  (`lockstep`, §Vendor recipes) behind the exec-heartbeat landing bar.
- **Pi sops-nix bumps** stopped being manual on 2026-09-02: the press resolves every input
  of every Pi repo (§7 below, [[pi-repos-resolve-all-inputs]]).

## The coverage checklist — what nothing updates (surveyed 2026-08-23)

**Re-measured 2026-09-06 at the proof press** ([[autoupdate-proof-press]], the close of
[[estate-nix-native]]): that morning's press (MR !672, 00:35Z → `6-done` green 01:47Z) carried
a receipt naming every surface below as moved, current, or held with a reason; the recipe at
the end (§Re-measuring this) was run in full and every number it produced is in that task's
Log, not here. The open boxes — count them, never read a number — are six decided-out
surfaces and one named follow-up ([[nixci-own-gate-loaded-image]]). From here on "is it
current" was read from the old press's receipt — the MR body, and `update_press.detail` on the
hub until that record left the hub's feed on 2026-11-15; this
list stays the walk-list a new service adds its boxes to.

Plain version: **the press moves the NixOS half of the estate and the two GitLabs.**
Everything that arrives as a vendor container image, and everything that lives outside a
nix derivation, is a version somebody typed once and nothing has offered to change since.
Closing that is the GOAL (ADR-0075's 2026-08-29 posture amendment: everything autoupdates,
minecraft excepted) — this list is the work, not a description of a settled arrangement.
It had never been written down as one list. This is that list, as a checklist, so the estate's update
surface can be *walked* rather than remembered.

**How to use it.** One box per surface, grouped by the thing it belongs to. Walk a box,
decide, and either move the pin or record why not — an item ticked with a reason is worth
as much as an item bumped. A ticked box is a **decision**, not a bump: `[x]` here means
*settled, do not re-litigate*, and the decision's home is named on the line. **Count them, never read a number here:
`grep -c '^- \[ \]' update-guide.md` open, `grep -c '^- \[x\]' update-guide.md` settled.**

**Two kinds of fact are mixed in, deliberately.** *Nothing moves this* is durable — it is
why the box exists, and it changes only when a migration lands. *Behind* is a 2026-08-23
snapshot of drift; it rots by the day, so re-measure before acting on any number here (the
recipe is at the end). **Nothing on this list is on fire** — it is a walk-list, not a
backlog.

**⚠ Renovate did not cover all of this either** — that was one reason it retired. Its
`enabledManagers` were `nix`, `docker-compose`, `dockerfile`, `pip_requirements` and four
custom regexes (claude-code's npm pin; the kestra CLI pin in `services.nix`; the kestra and
renovate pins in `ci/forge-gate.yml`) — recovered from the retirement commit
`0275c69^:renovate.json`. Boxes marked **⊘ never covered** were outside that set *before*
2026-08-18 as well, so their clock started long before the press existed.

### What DOES move on a press — the contrast (nothing to walk here)

- Every package and kernel on **msa2 / nas / kopia** and on **nixci** (full `nix flake
  update`, all inputs).
- The **nixpkgs userland** of wallpi / forgepi / watchpi / buildpi (those repos resolve
  `nixpkgs` only — see §7).
- The **netbird host agent**, via the unstable overlay (ADR-0019). Measured on msa2:
  `netbird-client-0.77.0`.
- **whisper** — `dockerTools.streamLayeredImage`, so its versions are nixpkgs' at the lock
  rev (`app/whisper/image.nix`).
- **dndlog / vault** — lane 1, nspawn NixOS containers with no image at all
  (`app/dndlog/container.nix`, `app/vault/container.nix`).
- **claude-usage** — lane 1 since 2026-08-26, the first container running ESTATE code
  (`app/claude-usage/container.nix`): its Python and deps are nixpkgs' at the lock rev
  and its `claude` CLI is **unstable's** `claude-code` via the ADR-0019 overlay — both
  move on every press.
- **claude** — lane 1 since 2026-08-30 (`app/claude/container.nix`), the same shape: the
  LLM door's CLI and Python env move on every press. obsidianai followed the same day —
  no Claude-CLI npm pin remains anywhere (§4).
- **gitlab / gitlab-runner / forge** — `pullImage` recipes moved by the path-ruled picker,
  and **nixci's runner**, GitLab's release binary, moved with them as a pair (§GitLab).
- **yt-dlp inside ytptube** — the one thing that updates *itself*
  (`YTP_YTDLP_AUTO_UPDATE: "true"`), outside the repo and outside any gate.

⚠ **Lane 2 buys a service updates only through a TRACKED TAG.** `prefetch_pins()` in
`press/rules.py` runs four resolvers of images over one seat — the gitlab picker, the
sidecar's pairing, (since 2026-09-03) the walker over every recipe that declares `trackedTag`,
and (since 2026-09-04) the image-line walk over every `# tracked:` line in the CI, runner and
Kestra homes (§Vendor recipes above) — and a fifth, the source walk, which moves builds and no
image. A recipe with no tracked tag is a readable version nothing moves:
today that is minecraft, the Higgs engine image, the imagegen engine image and Craig's image (each by decision), and the Kestra engine and its sandbox image held until Kestra retires ([[kestra-retire]]), and since 2026-11-29 SilverBullet's image ([[silverbullet-3]]). Discovery in the gitlab sense is needed only
where a path rule exists — gitlab's picker, and nextcloud majors as the walker's
`majors = "hop"` rider ([[nextcloud-major-picker]], live 2026-09-03); for everything else
re-resolving the tracked tag IS the version move. **Walk this list by how badly a thing rots, not by how easy its body is to
migrate.**

### 1 · The fleet images every pod carries — 2 boxes

The two pins that are not one service's problem but the estate's. Highest leverage on the
list.

- [x] **netbird sidecar** — **SETTLED 2026-09-03 by the pairing resolver** ([[netbird-sidecar-version-picker]]; §Vendor recipes above): the press derives the sidecar's target from the host agent's version on every run — the box closes by pairing; first receipt 2026-09-03 15:47Z — `sidecar 0.77.0 → 0.77.1 (host agent)`, 13 running sidecars on `netbird:0.77.1-66f408b0c423` after the ladder. History: `netbirdio/netbird:0.77.0`. **The 25-file edit is GONE as of
      2026-08-28** ([[netbird-sidecar-drv]]): one shared `pullImage` recipe,
      `modules/netbird-sidecar-image.nix`, appended to every pod by
      `modules/service-pod.nix`, so a fleet bump is now **one file** and 24 pods converge.
      The literal pin survives in exactly one place — `app/dnd-worker/compose.yaml`, a
      retired pod with no unit and therefore no env var to interpolate into.
      **The box stays OPEN, and the distinction is the point of this list**: the shape
      changed, the *coverage* did not. `prefetch_pins()` still resolves the gitlab pair and
      nothing else, so nothing yet PROPOSES a netbird version — the pin is a readable
      number a human moves, not a stream. Behind: upstream **0.77.1** (2026-08-21);
      the version was deliberately NOT moved in the migration MR so any behaviour change at
      cutover was a migration bug, never a version surprise (the gitlab/kokoro precedent).
      The **host** agent still moves every press via the ADR-0019 overlay, so agent-vs-sidecar
      skew remains structural until something proposes the sidecar's version — which is
      **[[netbird-sidecar-version-picker]]**, and the shape is now DECIDED (Daniel,
      2026-08-29): the sidecar's version is **derived from `pkgs.netbird.version`** — the
      number nixpkgs already chose for the host agent — so the press discovers nothing and
      this box closes by *pairing*, not by a version stream. ADR-0075 carries the amendment
      and the rejected alternatives. Measured the same day: host **0.77.1**, recipe
      **0.77.0** — the skew this closes, live. The older reading below stands as the reason
      an amendment was needed at all: ADR-0075's picker licence today covers only
      PATH-RULED services, and netbird has no path rules.
      *Check:* bump one file, or land the press picker that proposes it.
- [x] **`nginx:alpine`** — **SETTLED 2026-09-03 by the walker** (§Vendor recipes above): tracked `alpine`, version from `NGINX_VERSION`; 1.31.5 rides the next press. History: the TLS edge. **The 14-file edit is GONE as of 2026-08-29**
      ([[nginx-alpine-drv]], the vendor-image sweep): one shared `pullImage` recipe,
      `modules/nginx-alpine-image.nix`, named in the `images = [ … ]` of all 14 pods, so a
      fleet bump is **one file**. Unlike the sidecar it is NOT appended to every pod — 14
      seats, not 24 — so each is an explicit `images` line. `[M]` **7 of the 14 seats are
      permanent** (craig, foundryvtt, hello, kestra, livekit, nextcloud, ytqueue); the
      other 7 die with their service's lane-1 migration.
      **The box stays OPEN, and the distinction is the point of this list**: the shape
      changed, the *coverage* did not. The version deliberately did **not** move in the
      migration MR (the gitlab/kokoro/sidecar precedent), so the estate still runs the
      2026-07-20 digest. What the sweep DID buy here is that "behind" is now legible at
      all: `[M] 2026-08-29` the running version is **nginx 1.31.3** (measured off hello,
      status and hub — all three agreed), and it is in the recipe's `finalImageTag`, where
      before a floating tag frozen by digest carried no version number whatsoever. Behind:
      tag re-pushed 2026-08-20, our digest is **not** the current one.
      *Check:* re-resolve the tag and bump the one file — or land
      [[press-recipe-versions]], which makes the run offer it.

### 2 · Shared datastores — 2 boxes

- [x] **postgres** — **SETTLED 2026-09-03 by the walker**: tracked `18-alpine` INSIDE the major; the receipt reports `postgres:19…` the day it exists and the major stays the dump/restore runbook. **One recipe since Craig v3**: `modules/postgres-alpine-image.nix`, every seat (`grep -n POSTGRES_ALPINE_IMAGE app/*/compose.yaml`).
      History: store-fed as of 2026-08-29 (the vendor-image sweep), with a glibc twin,
      `modules/postgres-image.nix`, for craig's cluster alone — a PGDATA initialised under
      one libc has silently wrong collation-dependent indexes if served by the other. Craig
      v3 began on an empty database on the alpine recipe and the twin went
      ([[craig-v3-hop]]). A **major**, and any move of a live cluster between libcs, is the
      dump/restore ([`docs/runbook-postgres-major.md`](docs/runbook-postgres-major.md)),
      never an image swap.
      *Check:* confirm still current — [[press-recipe-versions]] is the task that stops this
      being a hand bump.
- [x] **redis** — **SETTLED 2026-09-03 by the walker**: tracked `alpine` (majors too — ephemeral). **One recipe since Craig v3**: `modules/redis-alpine-image.nix`, nextcloud's cache and craig's (`grep -n REDIS_ALPINE_IMAGE app/*/compose.yaml`).
      History: store-fed as of 2026-08-29, with craig on a glibc twin,
      `modules/redis-image.nix`, at the same version for no recorded reason; both instances
      are ephemeral (`docs/runbook-backups.md`), so craig moved to the alpine recipe with v3
      and the twin went ([[craig-v3-hop]]).
      *Check:* re-resolve and bump — [[press-recipe-versions]] covers the resolving half.

### 3 · Vendor application images — 16 boxes

One per service image. Every unticked box means **nothing moves this**; "behind" is the
2026-08-23 snapshot.

- [x] **vaultwarden** — **a recipe again since 2026-11-25** ([[vaultwarden-docker]], ADR-0035's
      amendment of that day): `app/vaultwarden/image.nix`, Docker Hub's `vaultwarden/server` by
      digest — 1.37.4 at the move, the version the container ran, and 1.37.5 by hand the same day for
      its two security fixes — moved by the walker in the version-tag class, shape `*.*.*` (its tags carry no `v`; the full match leaves out `-alpine`), majors
      included. A new minor can migrate the database (1.37.5 adds one), which the deploy loop's
      rollback cannot undo: the way back past one is a Kopia restore (`app/vaultwarden/README.md`).
      From 2026-08-29 to 2026-11-25 it was `services.vaultwarden` in an nspawn NixOS container,
      its version the hosts' package set's ([[service-shape-migrate-vaultwarden]]); before that a
      digest typed by hand in the pod's compose.
- [x] **matrix / synapse** — **SETTLED 2026-09-03 by the walker (part 2)**: shape `v*.*.*` (v1.160.0 rides the next press). History: **recipe-fed as of 2026-09-01** (lane 2 by decision, ADR-0080 /
      [[service-shape-migrate-matrix]]): `app/matrix/synapse-image.nix`, tag
      `v1.158.0-5f868df1f577`. **The box stays OPEN — the shape changed, the coverage did
      not** (the nginx-box distinction): the digest moved into a recipe byte-identical, so
      the estate still runs v1.158.0 against upstream **v1.159.0** (2026-08-18). *Check:*
      bump the one recipe — or land [[press-recipe-versions]], whose customer list now
      names all three matrix recipes (tracked tag `latest`, version from the OCI label).
- [x] **matrix / whatsapp bridge** — **SETTLED 2026-09-03 by the walker (part 2)**: shape `v*.*.*` — the version tags are dock.mau.dev's only versioned channel (`latest` is a commit build). History: **recipe-fed as of 2026-09-01**:
      `app/matrix/whatsapp-image.nix`, tag `v0.2608.0-86237c4d0d33` — current (mautrix
      calver = 2026-08). Coverage unchanged: nothing proposes the next calver until
      [[press-recipe-versions]]; the bridge chases WhatsApp's protocol, so this is the
      matrix box where "behind" eventually means broken.
- [x] **matrix / call auth** — **SETTLED 2026-09-03 by the walker (part 2)**: shape `*.*.*` (0.6.0 rides the next press). History: **recipe-fed as of 2026-09-01, and the ⭐ worst-shape
      complaint is CLOSED**: `app/matrix/lk-jwt-image.nix`, tag `v0.5.0-29918567e6b7` —
      the version entered the reference for the first time, resolved from the running
      image's own OCI label (the kokoro precedent; the `latest@sha256:` pin of 2026-06-12
      carried no version at all). Still behind: upstream **v0.6.0** (2026-08-19), now
      readable as such. Coverage unchanged until [[press-recipe-versions]].
- [ ] **kestra** — **HELD on v1.3.37, moved by hand, since 2026-09-13** until Kestra retires ([[kestra-retire]]; Daniel's call; ADR-0065's 2026-09-13 amendment): the first press after Kestra 2.0 shipped proposed v2.0.1, and 2.0's CLI has no `flow validate` — the gate job validated no flow — while the flow sync's `flow namespace update` would have failed non-fatally; nothing moves this box before Kestra leaves the estate, which replaced its 2.0 migration on 2026-11-26 ([[kestra-2-migration]]). Before the hold, **SETTLED 2026-09-03 by the walker (part 2)**: shape `v*.*.*` with the gate job's copy in `lockstep` and the exec heartbeat as `landingBar`, majors too. History: **recipe-fed as of 2026-09-01** ([[service-shape-migrate-kestra]]):
      `app/kestra/image.nix`, tag `v1.3.33-293f7f788509`. The three homes are now **one
      source + one copy** — compose and the flows-sync CLI read the recipe; the gate job's
      registry ref is lint-enforced against it — so a bump is two files in one MR instead of
      three hand-synced literals. Behind: **v1.3.34** (2026-08-18 snapshot; re-measure).
      Coverage unchanged until [[press-recipe-versions]] (a named exact-tag customer) — and
      a kestra landing stays **attended** either way (ADR-0065's standing policy).
- [x] **kestra / exec sandbox** — **HELD on podman 5.8.9 since 2026-11-29** until Kestra retires
  ([[kestra-retire]]; Daniel, D2 of [[pi-consolidation]] #13): its recipe dropped the tracked
  tag when 6.2.0's image put `volumes = ["/proc:/proc"]` in a drop-in every rootless uid
  reads (`app/kestra/exec-image.nix`, its header). Before that, **SETTLED 2026-09-03 by the walker**: tracked quay `latest`, version from the OCI label (5.8.4 rides the next press). History: **recipe-fed as of 2026-09-01**:
      `app/kestra/exec-image.nix`, tag `5.8.2-663e0dbf4079` — the version entered the
      reference for the first time, resolved from the image's OCI label (the lk-jwt
      precedent; the digest-only pin of 2026-06-27 carried no version at all). The runtime
      every sandboxed flow task runs in. Behind, now legibly: pinned **5.8.2** (built
      2026-05-31); `stable` was **5.8.4** (2026-08-21). `stable` floats, so under
      [[press-recipe-versions]] this joins the cheapest class: re-resolving the digest IS
      the version move.
- [x] **ytqueue / ytptube** — **SETTLED 2026-09-03 by the walker (part 2)**: shape `v*.*.*`, moved as a pair with bgutil (v2.7.2 rides the next press). History: **recipe-fed as of 2026-09-01**
      ([[service-shape-migrate-ytqueue]]): `app/ytqueue/image.nix` (the `ytptube` attr),
      tag `v2.6.7-148f0231445f`. Behind: **v2.7.2** (2026-09-01 snapshot; re-measure).
      Its bundled yt-dlp self-updates (`YTP_YTDLP_AUTO_UPDATE`, kept by decision at the
      migration); the app around it does not. Coverage unchanged until
      [[press-recipe-versions]] (a named exact-tag customer).
- [x] **ytqueue / PO-token provider** — **SETTLED 2026-09-03 by the walker (part 2)**: shape `*.*.*`, moved as a pair with ytptube; the mismatch warning reds `hosts_msa2` (`ytqueue-pair-mismatch`). History: **recipe-fed as of 2026-09-01**:
      `app/ytqueue/image.nix` (the `bgutil` attr), tag `1.3.1-1aaa43a0ca72`. Behind:
      **1.3.2** (2026-09-01 snapshot). ⭐ Must **major-match** ytptube's bundled bgutil
      plugin — the PAIR lives in ONE recipe file for exactly this reason: bump both there
      together, then re-check the live log for the mismatch warning (it fails nothing —
      the file's header carries the procedure).
- [x] **foundryvtt** — **SETTLED 2026-09-03 by the walker**: tracked felddy `release` — majors too by Daniel's 2026-09-02 call, which supersedes the 14.x hold (kopia is the net; the world-migration audit becomes a post-landing check). History: **recipe-fed as of 2026-09-01** ([[service-shape-migrate-foundryvtt]]):
      `app/foundryvtt/image.nix`, tag `14.365.0-bb8402d7098d`. Held to the 14.x stream on
      purpose (a core major is a one-way world migration — the hold now sits in the recipe
      header, where a bump edits); the *patch* stream is what nothing moves. Behind:
      **v14.367.0** (2026-08-19 snapshot; re-measure). Coverage unchanged until
      [[press-recipe-versions]] — where this joins the cheapest class: felddy publishes a
      floating major tag `14`, so tracking it makes the hold the resolver's own bound.
- [x] **minecraft** — **recipe-fed as of 2026-09-02 and STILL settled: this one does not
      update, on purpose** ([[service-shape-migrate-minecraft]]): `app/minecraft/image.nix`,
      tag `2026.6.1-java21-968e3cd018fe` — the byte-identical digest compose carried, i.e.
      shape only. `itzg/minecraft-server` gets **no automated bumps of any kind** — no tag
      moves, no digest refreshes — decided 2026-07-05, restated 2026-09-02, recorded in
      [`app/minecraft/README.md`](app/minecraft/README.md) §Operations and in the recipe
      header a bump PR must scroll past. The MC/NeoForge/pack trio and the image move only
      by deliberate PR, because the server and every friend's client must move together,
      and the `java21` variant is load-bearing (MC 1.21.1 needs Java 21; the image's
      `latest` is already Java 25). Renovate's disable-by-name rule was this decision, not
      an oversight, and [[press-recipe-versions]] must never list this recipe as a customer
      — its OCI version label IS readable (measured on the store tarball), so "out" is by
      decision, not by capability.
- [x] **tts / kokoro engine** — **SETTLED 2026-09-03 by the walker (part 2)**: shape `v*.*.*` (v0.8.1 rides the next press). History: **SETTLED 2026-08-23** by the lane-2 migration
      ([[service-shape-migrate-tts]]): now a declared `pullImage` recipe
      (`app/tts/kokoro-image.nix`) tagged **`v0.8.0-d32322c61254`** — the version is IN the
      reference, which is what the `:latest`-frozen complaint was actually about. ⚠ Two
      honest riders: it was **never behind** (the pinned digest was verified against ghcr.io
      to BE the current `:latest`, newest of 54 tags — a prior "severely outdated" claim was
      checked and is false), and the press does **not** refresh it (`prefetch_pins()`
      resolves the gitlab pair only), so bumps stay deliberate MRs — against a readable
      number. The recipe carries the exact prefetch command.
- [x] **tts / Higgs engine image** — **SETTLED 2026-09-13: this one moves by hand, on
      purpose** (ADR-0085 §3, amended): `app/tts/engine-image.nix`, AMD's
      `rocm/vllm` verbatim. Daniel's rule for it — *"Updates that dont break the setup or are
      needed for security."* — which an automatic move meets neither half of: a new runtime
      can break the engine with no gate noticing (the model port leans on transformers
      internals) or change how it sounds, and its surface (text in, a localhost door, no
      capabilities) rarely needs one for security. So the recipe declares **no tracked tag**
      and nothing watches AMD for it; it moves when a security fix reaches its text path or
      its local server, or when Daniel picks a newer runtime after listening to it. The
      model's own files never moved by press (read-only on msa2's NVMe, offline). A hand
      move costs about an hour of prefetch and the same again at the forge gate, and **the
      converge's load of a new image has never been timed** against the pod's 300 s start —
      the recipe header says what the first hand move must decide. What was measured on the
      way is [[press-large-image-budget]]'s Log.
- [x] **imagegen engine image** — **moves by hand, on purpose** (ADR-0088 §3, 2026-09-17):
      `app/imagegen/image.nix`, AMD's `rocm/pytorch` 7.2.4 verbatim, and with it the two things
      bound into it — ComfyUI's source (`comfyui.nix`, pinned by commit) and the tree of 66
      wheels (`pydeps.nix`, its list written by pip's resolver inside the image). Daniel's rule,
      the Higgs one — *"Updates that dont break the setup or are needed for security."* — and
      here a measured reason on top: ROCm 10 / torch 2.13 rendered black and differing pictures
      on this card where 7.2.4 was byte-identical 58 times, and no gate would have noticed. The
      engine container has no network at all, so security rarely asks for a move. No tracked
      tag; nothing watches AMD or ComfyUI for it. A move is a procedure with the self-test in it
      (`app/imagegen/README.md`). **Its cold `docker load` IS timed: 1 m 53 s** for the 29.5 GB
      store tar against the pod's 300 s start — no pre-load owed at this size. The pod's nginx
      and sidecar are the shared recipes and move with every press.
- [x] **jellyfin** — **a recipe again since 2026-11-22** ([[jellyfin-docker]], ADR-0040's
      amendment of that day): `app/jellyfin/image.nix`, Docker Hub's `jellyfin/jellyfin` by
      digest, **on 12 since the same day** — moved by hand from 10.11.11 behind a backup taken
      for it ([[jellyfin-12]]). Tracked tag `12`, its version from the image's label: the walker
      refreshes inside 12 and reports a `13` tag the day it exists; a major is a hand move (the
      list at the top), since its first start changes the database in a way only a full restore
      undoes. 12's point releases have changed the database too (12.2's indexes), so a press move
      lands behind part 3's snapshot. Until 12 it was the shape `10.11.*`, which never moved —
      nothing shipped on 10.11 after 10.11.11 (2026-06-06) — and a shape with fixed numbers is
      labelled by its last one ([[press-shape-literal-runs]]). From 2026-08-31 to 2026-11-22 it
      was `pkgs.jellyfin` in an nspawn container that moved with the press
      ([[service-shape-migrate-jellyfin]]).
- [x] **ntfy** — **a recipe again since 2026-11-23** ([[ntfy-docker]], ADR-0033's amendment of
      that day): `app/ntfy/image.nix`, Docker Hub's `binwiederhier/ntfy` by digest, at 2.37.1 —
      the version the container ran — moved by the walker in the version-tag class, shape
      `v*.*.*`, majors included (the tree a major meets is a 12-hour cache and an auth db with
      ntfy's anonymous user alone). `checks.ntfy-door` runs the ntfy binary out of the recipe's
      own tarball, so a press move proves the door again in the press's own MR. The subscribe
      CLI on msa2/nas/kopia stays on the ADR-0019 unstable overlay. From 2026-08-31 to
      2026-11-23 it was `services.ntfy-sh` in an nspawn NixOS container whose `pkgs.ntfy-sh`
      rode that overlay ([[service-shape-migrate-ntfy]]).
- [x] **livekit** — **SETTLED 2026-09-03 by the walker (part 2)**: `app/livekit/image.nix`, shape `v*.*.*` (v1.13.6 rides the next press; the v1.13.5 pin measured one patch behind that day).
- [x] **factorio** — **SETTLED 2026-09-03 by the walker**: tracked `stable`, version from `VERSION` in Config.Env. History: **recipe-fed as of 2026-09-02** ([[service-shape-migrate-factorio]]):
      `app/factorio/image.nix`, tag `2.0.77-stable-c6092b912bd1` — the exact release
      factorio.com serves as stable today (re-measured 2026-09-02: stable 2.0.77, experimental
      2.1.17) at Docker Hub's current `stable` digest (the 2026-08-26 rebuild, taken by the
      first hand bump the same day the recipe landed; delta measured: the Debian base snapshot
      only). Unlike minecraft, factorio *wants* prompt stable-channel bumps (Steam moves
      friends' clients externally), so this box is a real one. Coverage unchanged until
      [[press-recipe-versions]], where this joins the cheapest class: tracked tag `stable`
      (the channel tag IS the pin rule — never `latest`), version from `VERSION` in Config.Env
      or the vendor label `factorio.version` (the OCI version label is absent).

- [x] **config-render toolbox** — **SETTLED 2026-08-29, and it needs no bump mechanism
      ever.** `app/livekit` and `app/matrix` each ran an `alpine:3.24` container whose
      entire job was `command: ["sh", "/render.sh"]`. Both are now the store-BUILT
      `modules/busybox-image.nix`, so their version is nixpkgs' at the flake.lock rev and
      **moves on every press** with the package set — the only image in this whole list
      that does. `[M]` the swap was busybox 1.37.0 → busybox 1.37.0 (alpine's core
      userspace IS busybox at the same version this flake pins), so it changed the build,
      not the userspace. ⚠ **Recorded because it is the gap this list had**: these two
      seats appeared in NO box before today — an image the estate ran and nothing tracked.
      When adding a service, box its toolbox members too, not only its application.

### 4 · Our own images — the layers under our code — 8 boxes

Our code moves on merge (CI rebuilds, digest re-pinned by hand since the pin-bot retired).
What does **not** move is everything the code is built *on*.

- [x] **~~obsidianai~~ (was claude / claude-usage / obsidianai) — this box is CLOSED
      2026-08-30.** ⊘ A custom regex once covered the `RUN npm install -g
      @anthropic-ai/claude-code@x.y.z` pin precisely because no manager could see it; it went
      with Renovate. claude-usage left the box 2026-08-26 ([[service-shape-migrate-claude-usage]]),
      claude 2026-08-30 ([[service-shape-migrate-claude]]) and obsidianai — the last Dockerfile
      — 2026-08-30 ([[service-shape-migrate-obsidianai]]): no Dockerfile anywhere bakes the CLI,
      all three run unstable's `claude-code` (2.1.245 at the 2026-08-29 lock), moved by the
      press. *Check:* `grep -l "claude-code@" app/*/Dockerfile` → nothing.
- [x] **~~dnd-worker~~ — SETTLED 2026-09-03 by [[ci-tool-images-nix]]**: the Dockerfile is
      gone; `app/dnd-worker/image.nix` is a `streamLayeredImage` (python, requests, git,
      git-lfs — nixpkgs' at the flake pin, moved by `nix flake update`), docker-loaded onto
      msa2's daemon as `dnd-worker:ci` by `hosts/msa2/ci-images.nix` and
      named by the three recording templates with `pull_policy: never` — the first CI image
      with no registry in its path. History: base `python:3.14-slim`, frozen since 2026-08.
      *Check:* `ls app/dnd-worker/Dockerfile` → nothing.
      (tts-app left this box 2026-08-23: its Dockerfile is gone, and its interpreter and deps
      are now nixpkgs' at the flake pin, so it moves with `nix flake update` like whisper.)
- [x] **~~exit~~ — this box is CLOSED 2026-08-30.** The Dockerfile is gone: exit is a lane-1
      container ([[service-shape-migrate-exit]]) — wireguard-tools, iproute2 and nftables are
      nixpkgs' at the flake pin and move with `nix flake update`. *Check:* `ls app/exit/Dockerfile`
      → nothing.
- [x] **craig** — **moves by hand, on purpose** (Daniel, 2026-11-21: *"D5 a)"*; ADR-0075's
      amendment of that day; [[craig-image-updates]]): upstream's own image since Craig v3
      ([[craig-v3-hop]]), `app/craig/image.nix` pinning `ghcr.io/craigchat/craig` by digest with
      no tracked tag. Upstream tags its images by branch name only and names no version
      anywhere the walker reads, and its `master` changed its own settings twice in November
      2026, which an image that pulls fine carries into a pod that does not start. A move is
      the recipe's TO BUMP BY HAND block, read with what upstream changed since the pin; nothing
      tells anyone when upstream has moved past it yet ([[press-hand-moved-upstream]]). *Check:*
      `grep -c trackedTag app/craig/image.nix` → 0. History: SETTLED 2026-09-04 by the
      source-pin walk ([[craig-upstream-on-press]], session 33) — v2's store-built image, its
      upstream tree on `branch:v2` and its fdkaac helper on `tags:v*.*.*`; both contracts
      left with v2.
- [x] **craig-export** — **SETTLED 2026-09-01 by the store build**: there is no debian base
      any more (`app/craig/exporter/image.nix` is bash/curl/jq/psql/tzdata from nixpkgs — the
      toolbox rule), so its tools move on every press with the package set. *Check:*
      `ls app/craig/exporter/Dockerfile` → nothing.
- [x] **nextcloud** — **SETTLED 2026-09-01 by the lane-2 migration**
      ([[service-shape-migrate-nextcloud]]): the Dockerfile + CI lane are gone; the image is
      `app/nextcloud/image.nix` — vendor `nextcloud:<major>-fpm` base (pinned digest, tracked
      tag in the recipe) + a nix layer whose ffmpeg (`ffmpeg-headless`) moves with every
      press. Moved by the walker since 2026-09-03 — the first press took the 34.0.3 rebuild
      (`34-fpm → 34.0.3-fpm`, 18:49Z) — WITHIN the major (the version from
      `NEXTCLOUD_VERSION`, a hold by name if the base's non-Env config drifts from the
      restated one) and ACROSS it (`majors = "hop"`: the successor tag the press it exists,
      one major per press, [[nextcloud-major-picker]]; the ticket parks a hand skip). No `35`
      tag existed on 2026-09-03; the first real hop is recorded in that task when it lands.
- [x] **quartz-builder** — **SETTLED 2026-09-03 by the nix build**
      ([[ci-image-quartz-builder]]): the Dockerfile, its CI lane and the parked v5 template are
      gone; the image was `app/quartz-builder/image.nix` — Quartz at a pinned `rev` + `hash`
      with `trackedBranch = "v4"` beside them (the press moves the rev to the v4 branch head
      once session 33's git-rev class lands; the vendored `package-lock.json` moves with it),
      node from the package set. The three publish templates' in-job `git clone -b v4.5.2` +
      `npm ci` (a version nothing saw, fetched by tag name every publish) went with it. Since
      2026-10-02 the next major builds beside it in its own recipe — `app/quartz/image.nix`,
      `quartz:ci`, which tracked `branch:v5` until its pin of 2026-11-21 (moved by hand since,
      the list at the top) — and the sites moved to it one group at a time, the last two on
      2026-11-21 ([[quartz-v5]]); v4's recipe left after them, and this box closed with it
      ([[quartz-v4-leaves]]).
- [x] **the Python app pins** — **SETTLED 2026-09-05, the box migrated itself away.**
      Its own check command now returns exactly ONE file, `app/dnd-worker/app/requirements.txt`,
      and that one is not a pin: `app/dnd-worker/image.nix` deliberately does not ship it
      ("test_*.py and requirements.txt are deliberately not shipped") — the dependency the
      image actually installs is `pkgs.python3.withPackages (ps: [ ps.requests ])`, the
      package set's at the lock rev, moved by every press. The file is a comment naming what
      the recipe packages. History below, kept because it is the pattern:
      `app/tts/app/requirements.txt` was DELETED 2026-08-23 at tts's migration,
      `app/claude-usage/app/requirements.txt` 2026-08-26 at claude-usage's,
      `app/claude/app/requirements.txt` 2026-08-30 at claude's, and obsidianai's TWO
      (`src/requirements.txt`, `src/worker/requirements.txt` — which the old check command
      below never saw) 2026-08-30 at obsidianai's — the confirmation that a migration retires
      this box's entries rather than fixing their comments (claude's carried the false
      *"Renovate's pip_requirements manager bumps these"* line to the end).
      *Check:* `find app -name 'requirements*.txt' -not -path '*/node_modules/*'` — count,
      do not trust a number here.

### 5 · The CI lanes that build everything — ⊘ never covered — 6 boxes

Renovate's `gitlabci` manager was **not** enabled, and `ci/*.yml` is not a `.gitlab-ci.yml`
path anyway. These pins have had no updater at any point, and they are the oldest cluster in
the estate. All of them die with the per-service CI lanes that
[[estate-nix-native]]'s sessions delete — which makes that deletion a
coverage win, not only a tidy-up. The per-service lanes died with their services'
migrations — dnd-worker's on 2026-09-03 ([[ci-tool-images-nix]]) and quartz-builder's the
same day ([[ci-image-quartz-builder]]), the last one; [[registry-machinery-retire]] is the
chore that follows in session 25.

- [x] **~~`moby/buildkit:rootless`~~ — `app/gitlab-runner/config.toml` (all three lanes) —
      CLOSED 2026-09-04**: the three floor lines carry `# tracked: rootless` and the press's
      image-line walk re-resolves them (§Vendor recipes); the lint fixture is seeded input
      the lint skips as a class (`ci/*-fixture/`). The record below stands as history —
      COUNT it:
      `grep -rl moby/buildkit app ci --include='*.yml' --include='*.toml'` (2026-09-03, evening:
      `app/gitlab-runner/config.toml`, `ci/needs-lint-fixture/app/tts/.gitlab-ci.yml` — dnd-worker's and quartz-builder's lanes AND the canary left that day,
      after tts's 2026-08-23, claude-usage's 2026-08-26, claude's 2026-08-30). Last touched
      **2026-06-09**; tag moved 2026-08-04. ⭐ **Every custom image in the estate is built by
      a buildkit from 2026-06-09.**
- [x] **~~`python:3.11-slim`~~ — the lint fixture only — CLOSED 2026-09-04**: a fixture is
      seeded input, never a customer (the lint skips `ci/*-fixture/` as a class); it was the
      lint fixture only since dnd-worker's lane left on
      2026-09-03 (its pytest gate is `checks.dnd-worker-tests` now, on the shipped env);
      obsidianai's lane left 2026-08-30, tts's 2026-08-23, claude-usage's 2026-08-26.
      *Check:* `grep -rl python:3.11-slim app ci` (2026-09-03:
      `ci/needs-lint-fixture/app/tts/.gitlab-ci.yml`). 2026-06-13; tag moved 2026-08-16.
- [x] **~~`python:3.12-alpine`~~ — `ci/diagnostics.yml` ×3, `sites/landing` CI — CLOSED
      2026-09-04**: one tracked group (`# tracked: 3.12-alpine`), four lines moved as one by
      the image-line walk (§Vendor recipes). Was 2026-06-11's digest; the tag had moved
      2026-08-16 and again to 3.12.14 by the close.
- [x] **~~`node:22-bookworm`~~ — `ci/recording-{pipeline,publish,meetings}.yml` — CLOSED
      2026-09-03**: the three publish jobs run on a store-built image — `quartz-builder:ci` then
      ([[ci-image-quartz-builder]]), `quartz:ci` since [[quartz-v5]] — `# loaded:` on the line; the pin
      left with the lane.
- [x] **~~`alpine:3.21`~~ — `app/exit/.gitlab-ci.yml` — CLOSED 2026-08-30**: the lane died with
      exit's lane-1 migration ([[service-shape-migrate-exit]]); it was three minors behind its own
      product and was deleted rather than fixed. *Check:* `ls app/exit/.gitlab-ci.yml` → nothing.
- [x] **~~`nixos/nix:2.34.8`~~ — `ci/forge-gate.yml` — CLOSED 2026-09-04
      ([[gate-image-nix-cache]], session 35)**: the line left the file. Every forge gate
      job runs in nixci's runner default `forge-gate:nix`, a nix build of nixci's own
      nixpkgs loaded on that box at every converge; the nix version's one home is nixci's
      `flake.lock`, moved by the press's sibling resolve (`siblings: nixci merged …` in the
      receipt) — except each gate's flake check, which builds with its own repo's
      `nixVersions.latest`: manamesh's `flake-check` since 2026-09-14
      ([[gate-realisation-memory]]), the other repos' gates since 2026-11-22
      ([[gates-build-every-check]]). On 2026-09-04 the three Pi repos' gates (wallpi, watchpi, buildpi — the same
      `2.34.8` pin, the same volume) and forgepi's dropped their image lines too. The
      record: `# held:` for one day, after the walk moved the pin once and the press MR's
      own pipeline died on eleven jobs with `shell not found` — the volume was a snapshot
      of the first image that mounted it. *Check:*
      `grep -cE '^\s+image:' ci/forge-gate.yml` → 2 (kestra-validate's and authentik-walk's,
      each `# lockstep:` with its recipe — the kestra box in §3, Authentik in §Vendor recipes)
      and, per sibling repo, `git grep -c nixos/nix -- .gitlab-ci.yml` → 0.
- [x] **~~nixci's OWN gate image~~ — CLOSED 2026-11-14 ([[nixci-own-gate-loaded-image]],
      [[harmonia-store]])**: `nixos/nix:2.35.2@sha256:…` in nixci's `.gitlab-ci.yml` was the last
      hand-typed nix version in the estate's gates. That repo is gated on msa2 (a runner must never gate
      its own fix), since that day on a lane of its own, `nixci-gate`, whose image is
      `forge-gate:nixci-gate` — estate-lib's recipe, built from this repo's nixpkgs and loaded by
      `hosts/msa2/ci-images.nix`, so it moves with every press like the other loaded images
      (`app/gitlab-runner/README.md`, «nixci-gate»). nixci's CI file names no image.
      *Check:* `git -C <nixci clone> grep -c nixos/nix -- .gitlab-ci.yml` → 0.
- [x] **~~edgewalk's flake lane~~ — CLOSED 2026-10-30 ([[edgewalk-nix-volume-seed]])**: held for an afternoon on
      `nixos/nix@sha256:377d…`, because a moved image could not start on the lane's seeded volume. It runs
      `forge-gate:nix` now, built from this repo's nixpkgs and moved by this repo's `flake.lock`, though edgewalk
      itself is outside the press, and the lane refuses any other image.
      *Check:* `git -C <edgewalk clone> grep -c nixos/nix -- .gitlab-ci.yml` → 0.

### 6 · Kestra flow task images — 2 boxes

- [x] **~~The eight task-image lines~~ — SETTLED 2026-09-04 by the loader**
      ([[kestra-task-images-loaded]]): all eight name one store-built image,
      `localhost/kestra-task:exec  # loaded: app/kestra/task-images.nix`, which
      `manamesh-kestra-task-images.service` streams into the exec sandbox's podman over its
      compat socket at every converge (1.5 s warm). No digest, no registry, no pull: the
      version rides `flake.lock` like any nix build, and `services_exec-heartbeat` — a
      script task every 10 min behind a 25-minute dead-man, and kestra's press
      `landingBar` — is both the image's and the loader's failure signal. ⊘ Never
      Renovate-visible; declared line by line now, not named in a waiver.
      **History, and the limit it hit:** the lines became `# tracked: 3.13-alpine` digests
      on 2026-09-04 and moved as one group on that morning's press — and every script task
      died. Kestra's Docker task runner cannot PULL a `tag@digest` reference (docker-java
      sends `…@sha256:latest`, which podman rejects), so the digests had only ever worked
      because the sandbox already held them; the seven lines went back to the cached digest,
      all eight wore `# held:` for a day and a half, and the fix was to stop pulling at all.
      *A `tracked` line asserts its consumer can FETCH by digest — measure that, not only
      that it can run.*
- [x] **~~The two bare-tag flows — and the lint hole under them~~ — CLOSED 2026-09-04**
      ([[declared-pin-bare-tags]]): the lint reds a bare tag in every home — unmarked or
      marked ("pin it") — with the fixture proving it on every gate run. (The two files
      themselves, `taskmesh-smoke.yaml` and `exec-isolation-probe.yaml`, were pinned that
      day and are `# loaded:` lines now, with the box above.) The defect was the guard's,
      not theirs: `ci/declared-pin-lint.py` matched `@sha256:<64 hex>`, so a bare tag
      **produced no hit, needed no waiver and passed green** — the lint's own promise had a
      floor it could not see. Fixed as a class, not as two files.

### 7 · The sibling repos' non-nixpkgs inputs — 4 boxes

Since 2026-09-02 the press resolves EVERY input in the Pi repos, probepi's too since 2026-10-17 (`update_inputs = [ ]`
in `hosts/msa2/update-press.nix` — [[pi-repos-resolve-all-inputs]]), as it always did for
nixci; before that the Pi lists named nixpkgs (and, from 2026-08-28, the vendor input) and
nothing else moved. Measured from each repo's `flake.lock` on `main`, 2026-08-23;
re-measured 2026-09-02 with a full `nix flake update` in scratch clones: nixpkgs and
sops-nix moved on all four repos, nothing else did.

- [x] **`estate-lib`** — the code the repos share, one copy on the forge (ADR-0096): manamesh,
      probepi, wallpi, buildpi and watchpi import it since 2026-10-28, nixci and forgepi from
      [[press-runs-itself]] #35. Every repo's resolve is a bare `nix flake update`, so the press
      moves each pin by construction; nothing is held.
- [x] **`nixos-raspberrypi`** (wallpi, forgepi, buildpi) — locked 2026-07-07, which **is**
      the `nixos-26.05` branch tip today. Frozen mechanism, zero debt right now — that is
      luck, not coverage: nothing would move it if it advanced, and the ADR-0074 rule returns
      in full at a release-branch change (26.05 → 26.11). *Check:* re-compare to the branch
      tip; this box's value is the re-check, not a bump. **Re-checked 2026-08-28: the
      branch is a one-day cut and will never advance; all three track `main` since
      [[pi-reboot-round]] sessions 7–8 and the press moves the input, release-guarded
      (ADR-0078 §Amendment 2026-08-28) — this box is covered.**
- [x] **`sops-nix`** — wallpi and forgepi are at 2026-07-04 vs upstream 2026-08-13,
      **40 days behind**. buildpi and watchpi are at tip only because those repos are young;
      the freeze applies to them equally. ⭐ On the three Pi-5 repos sops-nix `follows` the
      *vendor's* nixpkgs (2026-07-04) while the system's userland rides a 3-day-old rev — a
      split worth knowing before debugging a secrets activation. **Covered 2026-09-02:**
      the press resolves it ([[pi-repos-resolve-all-inputs]]); ticks at the first press
      whose sibling MRs carry it.
- [x] **The vendor's transitive inputs** — `argononed` (2024-10-22), `nixos-images`
      (2025-05-20), `flake-compat` (2025-12-29). They are the vendor's OWN lock: a full
      `nix flake update` in a Pi repo does not move them (measured 2026-09-02), they move
      exactly when the vendor's `main` re-locks them. *Check:* nothing to do independently —
      tick with the vendor box.

### 8 · Kernels, firmware, and the boxes outside nix — 7 boxes

- [x] **Kernels** — **SETTLED as posture** (§Kernels above, Daniel 2026-08-22): manual kernel
      bumps do not happen; the lag is expected and must become *visible*, not silent. The
      queued tree is [[pi-kernel-lag-visibility]] → [[pi-tryboot-fallback]] →
      [[pi-reboot-round]]. Measured state at survey: Pi 5s on vendor **6.18.34** (build
      `20260604`); watchpi booted **6.18.44** vs current **6.18.45**; forgepi and buildpi had
      `/run/current-system` ≠ `/run/booted-system` (a live switch happened, a reboot is owed
      for the boot-path components — same kernel version either side, so no kernel delta;
      buildpi's booted system dated 2026-07-04 is the on-box lane's visible defer, ADR-0078
      decision 5).
- [ ] **Pi bootloader EEPROM** — measured: **no `rpi-eeprom-update` present on any Pi**.
      Whatever was flashed at commissioning, with no mechanism and no visibility. *Check:*
      decide whether the estate wants one at all.
- [ ] **Pi VideoCore firmware** — ships with `nixos-raspberrypi`, so it rides the frozen
      vendor input. *Check:* tick with the vendor box in §7.
- [x] **x86 CPU microcode** — measured: **no microcode derivation in any host's system
      closure**. msa2 `0xb404024`, nas `0x3a`, kopia `0x8701030` — whatever the BIOS carries.
      *Check:* one NixOS option per host would move this into the press; decide whether that
      is wanted. **Decided and landed 2026-09-02** ([[microcode-on-press]]): one option per
      host, the blob prepended to the initrd, so it rides every press; the landing stages
      (initrd = reboot-required) and the press's ladder loads it. **Read after the 2026-09-03
      ladder:** nas `0x3a → 0x3e`, kopia `0x8701030 → 0x8701034` (both "Updated early" in the
      kernel log), msa2 unchanged at `0xb404024` — the BIOS blob is already the newest AMD
      ships for family 0x1a. The blob moves with `nix flake update` from here on.
- [ ] **BIOS / UEFI** — msa2 **1.02** (2025-06-16), nas **1820** (2025-05-15), kopia **P3.40**
      (2024-01-18). No mechanism, and each is an attended reboot.
- [x] **rpi3-reaper** — retired 2026-11-08 ([[reaper-retired]]); nothing left to update.
- [x] **Router, switch and access point firmware** — the controller moves it: its Periodic
      Upgrade checks each device every day and installs a newer Stable release by itself,
      outside the press — Daniel's schedule, read back on 2026-11-21
      ([[lan-gear-firmware-schedule]]). Its hours, why they sit there and what watches a move:
      `control/lan/README.md`, «Changing it».
- [ ] **OC200 (the controller)** — in no schedule: upgraded by hand, and every upgrade changes
      its certificate, which `omada-stats` must be re-pinned to
      (`docs/runbook-omada-stats.md`, «After a controller firmware upgrade»). The gear's
      settings are not declarative in any form — [[triangle-containment]] and its three
      children are the queued answer.

### 9 · Infrastructure-as-code providers — ⊘ never covered — 2 boxes

Renovate's `terraform` manager was not enabled. OpenTofu itself is a nixpkgs package on
forgebee, the applier since 2026-11-11, and moves with forgebee's lock, which part 1 decides with
every repo's since forgebee joined the press on 2026-11-25 ([[forgebee-in-the-press]]).

- [ ] **`netbirdio/netbird`** — locked **0.0.9** exactly (`netbird/provider.tf` +
      `.terraform.lock.hcl`, 2026-08-09) → **v0.0.10**. The mesh's entire declarative surface
      rides this provider. **Bumped 2026-09-02** ([[tofu-providers-attended]]): 0.0.10 under
      the full-object diff rule, the procedure now in `netbird/README.md` §How the provider
      moves — attended by decision (ADR-0075 §Amendment 2026-09-02), never by the press.
      Proven the same night: the first 0.0.10 apply wrote exactly the two deliberate fields
      and every other object read back byte-identical (the task Log).
- [x] **`cloudflare/cloudflare`** — locked **4.52.7** under constraint `~> 4.0` → upstream
      **v5.23.0** (2026-08-05). The constraint holds a whole major back and nothing revisits
      it. *Check:* decide whether the 4.x line is still where the estate wants to be.
      **Decided 2026-09-02**: the 4.x line stays (lock → 4.52.9, the line's 2026-09-01 patch);
      the 5.x hop is a rewrite of the root, held with its reason in `dns/README.md` and its
      own task, [[cloudflare-provider-v5]].

### 10 · Application content — mods, worlds, models, apps — 7 boxes

- [x] **Minecraft modpack** — **SETTLED with the server image above**: 61 mods, sha512-pinned
      by packwiz, last moved 2026-07-05; updates by PR only, and the star pins carry
      `pin = true` so a stray `packwiz update all` cannot move them. Worldgen mods are pinned
      for the world's lifetime by design ([`app/minecraft/`](app/minecraft/README.md)).
- [x] **Factorio mods** — **SETTLED**: `UPDATE_MODS_ON_START: "false"`, vanilla, nothing
      installed to update.
- [ ] **Foundry systems / modules** — updated in-app by a human, entirely outside the repo.
      ⊘ Nothing in the repo tracks them (the felddy image auto-downloads only the pinned
      **core** distribution). *Check:* decide whether that stays acceptable or gets a record.
- [x] **whisper model** — **SETTLED**: `large-v3` in the HF cache, frozen by design.
- [x] **kokoro voices** — **SETTLED 2026-08-23**, with the engine box in §3: still bundled
      in the image, so they still move only when it does — but "when it does" is now a
      version you can read in `app/tts/kokoro-image.nix` rather than a digest behind
      `:latest`.
- [x] **Nextcloud apps** — **SETTLED, measured**: all bundled, `occ app:update --showonly`
      reported none, NC is 34.0.3 = current. No separate surface today; re-check if a
      third-party appstore app is ever installed.
- [x] **Jellyfin plugins** — **SETTLED, measured**: none installed (only MusicBrainz/Tmdb
      configurations). No surface today.

### Re-measuring this

The boxes are stable; the numbers are not. To refresh them:

1. **Last-touched per pin** — `git blame` each line carrying `@sha256:` under `app/`, `ci/`,
   `hosts/`, `sites/`. That is the honest "when did a human last move this".
2. **Digest drift for floating tags** — resolve the tag through the registry and compare to
   the pinned digest; a match means current, a mismatch means behind with no version to show
   for it.
3. **Version drift** — the vendor's tag list or GitHub releases, per box in §3.
4. **Flake inputs** — read `lastModified` out of each repo's `flake.lock` and compare with
   the upstream branch tip; the sibling locks are readable over the API without cloning.
5. **The boxes** — `/sys/class/dmi/id/bios_{version,date}`, `grep microcode /proc/cpuinfo`,
   `nix-store -q --requisites /run/current-system | grep -i microcode`, and
   `readlink /run/{booted,current}-system` on each host.

⚠ Run the repo-wide lints from a clean export (`git archive HEAD | tar -x -C …`), not the
working tree: `ci/declared-pin-lint.py` and `tools/estate-graph.py` walk every directory,
and a local `.claude/worktrees/` checkout trips both.

## During a press — reading the board (measured 2026-08-20/21, Daniel's option-4 call)

> **The old press's run — no unit runs it since 2026-11-15.** Everything from here to the
> end of this guide is how a run of `manamesh-update` was read, recovered and drilled. Its
> units and its command are gone ([[pi-consolidation]] #35), so none of it can be done
> today. It is kept as what parts 2 and 3 of the rebuilt press are built from
> ([[press-stage]], [[press-backup-and-reboot]]) — the waits and what each one read, the
> quarantine cleared by hand, the drills — and is rewritten with them.

**Point 0 reads what a person used to read before the button** (Daniel, 2026-11-06,
[[press-preflight-reads]]). `6-gatus` waits 30 minutes for *every* row to be green, whatever made
it red, so a row already red at the button ended the run red there — after the estate had been
stopped and rebooted, and without the Pi round: on 2026-10-09 `hosts_msa2` had read
`root-disk-90pct` for twenty hours when the button was pressed. After its config checks, point 0
now reads three things:

- **The status page.** Every row must be green. The reboot debt of msa2, nas and kopia passes,
  because the press's own reboots clear it; nixci's does not, since red there is a kernel it tried
  and is not running. A page point 0 cannot read is a wait, never a pass. A red row blocks the
  button too — Daniel: *"2. A"* — so a row that is known to be red is fixed, or made to tell the
  truth, before the press.
- **msa2's root disk**, as `hosts_msa2` reads it (`df --output=pcent /`, rounded up): at **85 % or
  more the press refuses at once**, since waiting frees nothing. The row turns red at 90, and on
  2026-10-12 a landing took msa2 from 89 to 89.5 and the Pi round fetched 5.3 G more after it
  ([[msa2-root-disk-at-the-press]]). The space is made first: `systemctl start estate-gc.service`
  frees what has become garbage since its own last run, and what it cannot free is looked for by
  hand.
- **NetBird's management.** Asked without a token it answers 401 while it is up; through the
  outage of 2026-10-12 it answered 503, and a container restarted then got no mesh interface back
  for 14½ minutes ([[landing-restarts-peer-in-netbird-outage]]).

A red row or a NetBird that does not answer is **waited on**: point 0 reads again every 30 s for up
to 30 minutes, with the reason on the wall's band, and then refuses with what is still wrong. A
refusal pages `CANCELLED` on `manamesh-update` with nothing touched — and fails the unit, so
`hosts_msa2` reads `1-failed-units` until the press is started again or `systemctl reset-failed
manamesh-update` clears it; a press started right after waits that row out like any other. The
ladder asks NetBird once more at its door, **`4-mesh`**, just before 5.2 stops the services, because
the gate alone took 89 minutes on 2026-10-31. A NetBird still silent there after 30 minutes stops
the run red with nothing stopped, the landing staged on all three hosts for the next press's
ladder; a wait that used up the press's note sends it again through `4-note` first. A station
that waited says so in the receipt: `Waited on the estate: …`.

**A push row the press's own downtime turns red can outlive the wait.** `6-gatus` gives every
row 30 minutes, but a row fed by a push changes only at its producer's next push. On 2026-10-26
`services_taskmesh` took a failure at 21:12 from the hourly taskmesh-sync run, which could not
clone from msa2's GitLab while it came back from the press's reboot; the next push was at 22:00,
and the press ended red at 21:42 with the landing complete and the Pi round never started. A
re-press finished the work ([[press-gatus-push-rows]]).

**The press tells forgepi and nixci it is taking msa2's GitLab away** (ADR-0073's amendment of
2026-11-04, [[forgepi-self-update-round-retry]]). Both pull their own config from msa2's GitLab every
15 minutes, and the ladder stops it for about 14. When the merge lands the press leaves a note on
each box's repo — the branch `press-note/away`, written as estate-lib's `press-note.nix` reads it —
and the station `4-note` holds the ladder until every box has had a tick to fetch it: 16 minutes
after the note, mostly inside the staging. The press deletes it at `6-gatus`, once GitLab answers.
Meanwhile a box whose fetch fails defers only while gitlab.manamesh.org does not answer and that
note holds — 90 minutes at most — and its journal says `DEFER: … the press (…) said it is away until
…`; any other failure reds `hosts_forgepi` or `hosts_nixci` at once, as before. The receipt names
whom the note reached and when it was deleted; a box it did not reach fails during the ladder as it
always did. Since 2026-12-02 a box also waits, note or not, for a source that does not answer in its
first 15 minutes after its own boot (ADR-0073's amendment of that day,
[[self-update-gives-up-at-estate-start]]).

Converge-window reds are **load, not outage**: a box switching its own generation
starves its publisher (watchpi's measured worst case: 7m38s converge on 1 GB, Gatus
starved, multi-row red storm, self-cleared), and heartbeat rows lapse during the
deploy-poke churn, then clear on the next 5-min push. Rule: reds that appear while a
box is converging/rebooting and clear within ~2 heartbeat leashes are noise — verify
by timestamps after the run, never by colors during it. A red that OUTLIVES its box's
converge is real (2026-08-21's example: nas's boot-time `kopia-connect` losing the
5.6/5.7 wave race and staying `failed` — see [[update-one-press]] Log). watchpi-specific:
its own converge is the estate's blind window — when its repo joins the press resolve,
order it so that window overlaps no other box's apply. The structural fix (no on-box
assemble at all) is the Pi lane above (ADR-0078, [[buildpi-prebuilt-systems]]).
⚠ **That caution did NOT dissolve at watchpi's cutover — it changed shape** (measured
2026-08-25, the first unattended press). The on-box build is gone, but the box still
DOWNLOADS its system over the mesh, and while it does, its own Gatus probes fail at their
10 s timeout: the estate showed 7 → 15 → 2 red in minutes while every "broken" service
answered a workstation in under a second. **A red storm concentrated on rows watchpi must
cross the mesh to reach, during or after a press, is the watch-tower and not the estate** —
verify from a second vantage before believing it. The remaining fix is a Pi that is not
also the observer, or a faster path for the observer's own updates.
**From the round split (2026-08-25) that storm could no longer land inside `6-gatus`:**
watchpi downloaded its system in round 2, after the press had certified green.
**Since 2026-11-12 the watch-tower is Gatus's pod on wallbee, which no press updates** — the box
takes merges to its own repo by itself ([[watchtower-on-beelink]]) — so neither storm comes from
the observer now; the caution returns with wallbee's place in the rebuilt press (ADR-0102).

### The long waits follow progress, not a clock ([[press-one-run]] session 2, 2026-09-14)

The press's long waits end on their own result, on a **stall**, or on a **ceiling** that is
only a backstop for hangs — never on a time sized for an internet line.

| wait | follows | stalled when | ceiling |
|---|---|---|---|
| a download at `2-resolve` (image, source tree, yarn cache) | the press unit's own received bytes, through `manamesh-follow` (`modules/follow/`) | under 1 MiB arrived in the last 10 min | 2 h per download |
| the gate at `3-gate`, and a rebased head's re-gate | the pipeline's jobs | for 30 min nothing ran or changed state in any watched pipeline, and no job runs anywhere in the watched projects | 3 h |

- **A stopped download holds its update; the press goes on.** The fetch's whole process
  group is stopped, ntfy says so, and the hold's reason leads with the verdict:
  `download STALLED — 0.2 MiB in the last 10 min (1.10 GiB over 24 min); stopped its process
  group (nix-prefetch-docker …)`. The receipt's `Downloads:` clause counts every download,
  names any stopped one, and gives the longest quiet stretch any download had beside the
  600-s window — the number that tells whether the window is ever cut close. msa2's journal
  carries one `[follow]` line per download.
- **A failed gate job reds the press at once**, by job name and failure reason, while the
  pipeline still runs its other jobs. `allow_failure` jobs never red it, and a
  `runner_system_failure` waits for the retry the gate gives that class. A running job is
  bounded by the forge's own `timeout:` in `ci/forge-gate.yml`; the press keeps no copy of
  that number.
- **What cannot be read is never a stall and never progress**: the gate's line says
  `(jobs unread)`, or `MR unread` while its GitLab is not answering, a download's says
  `stall unread`, and only the ceiling applies.
- The press unit's own `TimeoutStartSec`, 12 h, is the backstop for a call no wait follows.

### Every wait reads the failure it waits on ([[press-one-run]] session 3, 2026-09-14)

A wait that can only see success turns a fault into a timeout that names the wrong reason.
Each of these reds the moment its failure is readable, and names what it could not read:

| wait | reds at once on | while it cannot read |
|---|---|---|
| `4-merge`, for `deploy` to carry the landing | a failed job in main's pipeline for the landing (or in the newer main pipeline that superseded it): deploys are paused, nothing will advance; main green while `deploy` still lacks the landing after a minute | `main's pipeline … unread` — the gate's 30-min stall and 3-h ceiling apply, as at `3-gate` |
| `4-staged`, each wave host holding the landing | a quarantine or a live switch, by host | the line names the host `UNREAD since the wait began (ssh rc=255: …)` or `for N min`, and the 60-min bound repeats it |
| `6-finalize`, msa2 applying what it rebooted into | msa2's `quarantined` naming the landing | the line shows `applied … staged …` and `deploy-pull <state>`; the pull is started without blocking whenever idle (once a minute at most), so the 25-min bound holds |

**nas and kopia finalize by themselves.** Each pokes its own pull two minutes after its boot
(`modules/deploy-poke.nix`), so it reads `applied` a few minutes after `5.6` and `5.7` bring it back,
and a boot inside the quiet hours waits for the 06:00 tick. The press waits on msa2 alone at
`6-finalize`, and until 2026-10-31 it poked the estate there, a POST that failed DNS on every press
read ([[deploy-staged-reconcile-at-boot]], [[press-deploy-poke-dns]]).

**One record, two writers.** `/var/lib/manamesh-update/state.json` is written by the press and the
resume tail (every boot and every activation), and each writes it only once the run in it is its
own: a new press after its one-change-in-flight check, the tail on a run parked at 5.8 (the Pi
round, its third writer, left on 2026-11-13). Before that its lines reach the journal
only (`state not written: this process does not hold the run record`). A crash is marked on
the record it belongs to — the parked run or a new press's own fresh record — and otherwise leaves the record as it was: the unit's failure and its journal
(`CRASH onto the record: none — left as it is`) are the crash's voice. A press refused because
the previous run is still landing pages and writes nothing. Until 2026-09-14 a resume-tail
crash at an activation replaced the last run's receipt with a blank CRASH record
([[press-crash-overwrites-record]]).

### 5.2 and 5.8 are the estate's own stop and shutdown ([[press-stop-pods-batch]], 2026-09-06)

The stop station no longer loops `systemctl stop` one unit at a time (2m38s / 2m24s measured
2026-08-30, silent for its whole span). **5.2** is `systemctl start --wait` on
`manamesh-stop-pods.service` (`modules/stop-pods.nix`, session 2 of [[estate-safe-shutdown]])
— one transaction, both dialects, ~40 s and bounded by gitlab alone — and the press reads the
unit's receipt (`/run/manamesh-stop-pods.json`, schema `stop-pods/v1`) WHILE it runs, so the
station's line on the wall reads `12/23 stopped · 18 s · still stopping: gitlab, kestra` instead
of one line on entry and silence. Afterwards it reds BY UNIT on whatever the receipt names —
survivors with the leash they burned, failed units, units whose state could not be read (its
own sentence, never "it would not stop"), a keep-up unit down — and keeps its own independent
read of the pair. A force-kill is named in the line and is not a 5.2 red: `hosts_msa2`'s
`container-force-killed` row is the alarm, and that red holds `6-gatus`. **5.8** is
`systemctl start --no-block manamesh-safe-reboot.service` (`modules/safe-stop.nix`, session 3):
the stop unit again (a no-op there — every backup's trap restarts only what it found active),
then the wall and the pager, then `sync` while the box is still fully up, then the reboot from
the unit's own `ExecStopPost`. `--no-block` because the reboot cancels the very job a waiting
client sits on. The resume tail reads that unit's journal back by boot id at point 6, and the
receipt gains a `Reboot:` clause — prepared time and sync time when clean, every problem line
verbatim when not, `UNREAD` when the journal holds nothing (a different sentence from "not
clean"). A reboot that never comes is a red at 5.8 with the unit named, where a 600 s sleep
used to run out silently and park the run there with no verdict. The measured numbers are in
the task's Log. Same landing: every Python unit on every host narrates unbuffered
(`modules/base.nix`) — until then the press journal lost every line after its last 8 KB flush
to the 5.8 reboot, which is why no full press's ladder had ever reached `journalctl`.

### A press red at its gate — the fix, and a rehearsal of the gate ([[whisper-decoder-release-set]])

A red at `3-gate` has touched nothing: no merge, no staging, no reboot, and every merge request
stays open for the next press to refresh. The press unit has failed, so `hosts_msa2` reads
`1-failed-units` until the next press starts or a landing's switch resets the unit (the fix's own
landing did, 2026-10-07). The fix lands on `main` like any change, and the next press resolves
from `main` again.

The failed job stops at its first error, so whatever stood behind it in the build is unread. To
read it before pressing again, rehearse the gate — `main` with the press's own commit on top, as
a draft merge request that merges nothing:

```sh
git fetch origin && git switch -c rehearsal/<name> origin/main
git cherry-pick -x origin/press/update      # the lock, the moved recipes and image lines
tools/merge-watch.sh mr rehearsal/<name> --title "Draft: rehearsal, not to be merged — …"
```

Its verdict is the gate the press met, on top of the fix, and nixci's cache then holds that lock's
closure. The rehearsal takes its turn like any landing ([[merge-watch-takes-turns]]): it waits for
the gates in flight, every landing started after it waits for the whole of its gate, and the tool's
ceiling does not count a gate it runs in its turn, however long. A draft cannot merge, so once
green it holds no turn. Close the merge request and delete the branch afterwards. It is not a
press: nothing is staged, and the next press resolves anew. Measured 2026-10-07: the press's gate
ran 40 min 48 s before it failed at
whisper's binding, the rehearsal 37 min 16 s to green ([[gate-heavy-derivations]]).

### A landing quarantined mid-press — clearing it by hand, when the cause is known to be gone

A press reds `4-staged` or `6-finalize` when msa2 quarantines the landing
(`/var/lib/manamesh/state/quarantined` holds its sha), and deploy-pull then skips that sha
until a newer one stages over it — so with upstream unchanged, no press can finish the job.
Measured 2026-09-13/14, twice: a transient build failure ([[deploy-apply-build-error-discarded]])
and a same-generation finalize switch exiting 4 on reconcilers that raced Nextcloud's cold start
([[msa2-fstrim-activation-quarantine]]). Since 2026-09-14 neither quarantines (ADR-0020's
amendment): the apply retries a failed build three times, five minutes apart, and a switch onto the
generation already running is logged and recorded applied, never rolled back — so what is left
for this section is a sha whose build failed on every attempt, or whose NEW generation failed to
activate or to pass its health check. Clearing it is a hand action on msa2 and Daniel's call,
and only after the cause is shown gone (a rebuild that passes, a unit that now starts):
read the record and refuse unless it names the landed sha; refuse while
`manamesh-deploy-apply`/`-pull` is active, or while any failed unit remains that would fail the
switch again; `rm` the record; `systemctl reset-failed` the deploy and press units; `systemctl
start --no-block manamesh-deploy-pull`; watch `/api/host.deploy` (no login) to `staged` or
`applied`. A staged landing then needs a press to run the ladder — the standing-debt check finds
it on every wave host; a boot-time finalize that clears reads `applied` with nothing more to do.

Done so on 2026-10-12 for a landing outside a press ([[silverbullet-sync-space-lua-fence]]: msa2 had
rolled `a738bb11` back for a collector that was failing before the switch): with two finished runs of
the collector in its journal the record was removed and the pull started, and msa2 said *switched …
and healthy* 25 s later. ⚠ `tools/merge-watch.sh watch <sha>`, started beside the pull, ended `RED`
four seconds in — on the `deploy_msa2` row's last red, pushed before the record was removed — and
said `LANDED` when run again after the box's next push
([[merge-watch-red-from-before-the-clearing]]). Until that is fixed, watch `/api/host.deploy` as
above and run the watcher once the row has moved.

### A rebase in the state file is normal — it means someone else landed ([[press-merge-rebase]])

`4-merge: manamesh: main moved under the gate — rebasing (1/2) and re-gating` is the press
handling a sha that landed on `main` while its own MR was gating. Four of the seven repos it
merges into are fast-forward-only (`architecture/manamesh`, `manamesh/nixci`,
`architecture/wallpi` — read 2026-09-03; `architecture/probepi` — read 2026-10-18), so a foreign landing leaves the press's branch
behind and GitLab refuses the merge with 405 and `detailed_merge_status: need_rebase`. The
press rebases server-side, waits for the NEW head's own pipeline, and merges that — twice
at most, then it stops and says so, leaving the MR open. Cost: one extra gate (~2 min).
⚠ Read `detailed_merge_status`, never `merge_status`: measured 2026-09-03 on the MR that
proved this path, the coarse field said `can_be_merged` while the MR was refusing to merge.
The run's receipt names it: *"Rebased under the gate: manamesh abc12345→def67890 (main
moved)."* A rebase that CONFLICTS is a red by name at `4-merge`, not a retry — the press
never resolves someone else's edit to the files it just wrote; the next press re-resolves
against the new main.

**Drilling it** (the in-press proof, deliberately a hand action — no seam, because the
trigger is a human landing something): while a press sits at `3-gate`, merge any small MR
of your own to `main`. Expect the two `4-merge` lines above, a second pipeline on
`press/update`, then the ordinary ladder. Out of press, the same path is proven end to end
in `_self_test` (it runs at build) and was measured once on a real MR on 2026-09-03 — see
the task's Log. **Proven in press the same day (15:05–15:10Z):** !596 merged at `3-gate`,
`rebasing (1/2) and re-gating`, the new head 8da4ec82 re-gated and landed as `1d118ae5`,
the ladder ran green and the receipt read `Rebased under the gate: manamesh
d501c038→8da4ec82 (main moved)` — one extra gate, two minutes.

### A merge waits for a GitLab that is not answering ([[press-merge-forge-restarting]])

When an update moves GitLab, msa2's upgrade door stops msa2's GitLab for a fresh backup and
starts it again while msa2 stages (`hosts/msa2/gitlab-upgrade-preflight.sh`), and the press
merges nixci on that same GitLab moments later, at `4-siblings`. The door's GitLab took 76 s
to answer again on 2026-09-23; the merge met `Connection refused` 12 s in and the run
crashed. Every press merge — `4-merge` and `4-siblings` — now **waits** for a
GitLab that is not answering (no connection, a dropped or timed-out one, or its front's
502/503/504 while the app boots; any other status is an answer): it reads the MR every 15 s,
up to **30 min** for the whole merge (Daniel, 2026-09-24), and names the wait on the wall
(`nixci's GitLab (https://gitlab.manamesh.org, MR !42) is not answering (…) — waiting for
it`). Once GitLab answers, the MR is read **before anything is sent again**: a merge whose
reply was lost may have landed, and it counts only at the head the press pinned — a merge at
any other head is refused by name. Past the bound the merge refuses by name, the MR left
open. The receipt names every wait: *"Waited for a GitLab to answer: nixci 64 s for
https://gitlab.manamesh.org ([Errno 111] Connection refused)."* The gate reads the same
silence as `unread` (`MR unread — its GitLab is not answering (…)`): no stall judgment,
only its ceiling — its MR read used to crash the run instead. `deploy`'s wait already read an
unreadable forge as `unread`.

### Drilling the press — its seams ([[press-preflight-reads]])

A failure branch that has never executed is unshipped code, so the press carries seams that
make it take a named exit on purpose. `PRESS_DRILL` is read from the environment and armed as
a **runtime drop-in on the unit that takes the exit** — `/run/systemd/system/<unit>.service.d/override.conf`
with `[Service] Environment=PRESS_DRILL=<name>`, `daemon-reload`, then read it back with
`systemctl show -p Environment <unit>` before pressing. `/run` is the only variant: on a NixOS
box `/etc/systemd/system` is a store symlink, so there is no persistent form.

| drill | arm on | exit at | what the run does |
|---|---|---|---|
| `wave-reject` | `manamesh-update` | `5.6-nas` | nas gets a deliberately-unknown reboot request, the lane's real allowlist rejects it — **the ladder stops red**, nothing reboots |
| `preflight-red` | `manamesh-update` | `0-preflight` | the status page meets one red row more, `drill_preflight-red`, on every read — **point 0 waits, then refuses** naming it; nothing is touched |
| `preflight-disk` | `manamesh-update` | `0-preflight` | msa2's real root disk is held to a limit of 1 % — **point 0 refuses at once** on the real reading |
| `preflight-netbird` | `manamesh-update` | `0-preflight` | NetBird's management is asked at `127.0.0.1:9`, where nothing listens — **point 0 waits, then refuses** in the socket's words |
| `ladder-netbird` | `manamesh-update` | `4-mesh` | the ladder's door asks that dead address on its first two reads and NetBird after — **the ladder waits a minute, then runs** as in any press |

**The gate is at point 0** (`announce_drill`, moved there 2026-09-05): an unknown name refuses
the press at `0-preflight` where nothing has been touched, and an armed known one is announced
in the state file and on ntfy *before* the resolve. Each drill's announcement is its own line,
so a walk-past is never announced as a red. (`vendor-hold` and the round's `pi-merge-reject`, with
its three bound drills, left with the Pis on 2026-11-13, [[pi-round-retired]].) The drills go on
before the button. Point 0's two wait drills
take `Environment=ESTATE_WAIT_S=120` in the same drop-in, or each holds the unit for the full 30
minutes before its refusal; the refusals touch nothing and do not reboot msa2, so their drop-in is
taken down by hand like a sibling-only press's (below).

**Teardown is part of the drill, and it is not optional.** A `/run` drop-in on
`manamesh-update` dies with msa2's 5.8 reboot, so a full press cleans up after itself — but a
**sibling-only press does not reboot msa2**, and the drop-in survives it armed for whoever
presses next. Measured 2026-09-05: a drill's own press was sibling-only, and the override was
still in place when it went green. Remove it by hand there — `rm` the override,
`daemon-reload`, and confirm `PRESS_DRILL` is gone from `systemctl show -p Environment` (read
the UNIT, never the file). A drill that reddened its unit also needs `systemctl reset-failed`,
or `hosts_*`'s failed-unit row stays red past the heal.

**Where a held sibling is READABLE** — not on the wall.
hoststats relayed the old press's `point/points/verdict/detail/mr` until 2026-11-15, when the
record left the feed, and deliberately dropped `siblings` (it carries token FILE paths); `points` is keyed by point, so
later `2-resolve` writes overwrite the per-sibling lines. What survives is the `siblings:`
clause inside the `4-siblings` (or `6-done`) state line and the matching ntfy message — plus
`/var/lib/manamesh-update/state.json`'s own `siblings` object on the box.
