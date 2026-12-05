# 102. The press in three parts, and msa2's store feeds every box and gate

- Status: Accepted — Daniel's calls of 2026-11-10 and 2026-11-11, in [[pi-consolidation]]'s design
  session (#12): *"1. Download and build 2. Stage on all devices for reboot 3. Stop the services;
  backup and reboot each box"*; *"Part 1 does not touch any other repos, everything stays on msa2"*;
  *"Download while staging is the better model in my mind"*; *"All boxes, every time"*; *"closing
  main would be preferrable"*. The press's three parts are a design, not yet built: no press runs
  until they are ([[press-after-the-pis]]; ADR-0101's amendment of 2026-11-10). Decision 2, the
  store, is built since 2026-11-14 ([[harmonia-store]]; the amendment of that date, below), and
  harmonia compresses what it sends since the same day (the second amendment of that date). Part
  1's first piece — msa2 builds every box's system, started by hand — is built since that day
  too ([[press-builds-every-box]]; the fourth amendment of that date), and its second — each
  box's own view, read, fetched and kept — since 2026-11-15 ([[press-box-view]]; the amendment
  of that date). Since the same day part 1 runs by itself on one schedule line, with a Gatus
  row of its own ([[press-on-its-timer]]; the second amendment of that date). What the wall
  shows of the three parts is designed since that day too, and not built
  ([[press-on-the-wall]]; the third amendment of that date). Of part 2, the first station —
  msa2 takes a prepared update, makes it again on today's `main` and builds it, started by
  hand, nothing pushed — is built since 2026-11-17 ([[press-takes-prepared]]; the second
  amendment of that date), and so is the second: it pushes each repo's commit, opens a merge
  request in each of the four repos, reads their gates and closes the merge requests again,
  with nothing merged ([[press-opens-and-gates]]; the amendment of that date on the merge
  requests and their gates). The third — it merges each repo's commit as it is and closes
  `main` — is built since 2026-11-18 and proven on a drill project on each GitLab
  ([[press-merges-and-closes]]; the amendment of that date). nixci, forgebee and wallbee say
  through the press's lane which apply failed since 2026-11-20
  ([[self-update-failed-receipt]]; the amendment of that date). The last — msa2 reads from
  every box, through that lane, that it staged the system msa2 built, and holds the press at
  one that did not — is built since 2026-11-21 ([[press-reads-every-box]]; the amendment of
  that date). A run on msa2 still stops at its gates, until the part's first real run
  ([[press-stage]]). Part 1 takes a hand's holds since the same day — the whole update, or
  GitLab, by a line of the roster with its reason ([[press-holds-by-hand]]; the second
  amendment of that date).
- Date: 2026-11-11
- Deciders: Daniel
- Amends: [0073](0073-service-shapes-nix-native.md) (the press's routine),
  [0101](0101-one-press-one-order.md) (the order is the x86 boxes'; the forge's snapshot; the freeze),
  [0060](0060-estate-nix-build-cache.md) (who takes from the cache),
  [0074](0074-aarch64-builder-and-cache.md) (decision 1: the estate mirrors)
- Anchors: [0068](0068-container-lan-default-deny.md) (every path between boxes is a mesh policy),
  [0070](0070-self-hosted-forge-for-architecture-repos.md) (no box gates what controls it),
  [0011](0011-backups-kopia.md) (the backups),
  [0021](0021-reboot-required-updates-orchestration.md) (a bad boot, and what gates the timer),
  [0096](0096-estate-lib-shared-code-imported.md) (the Nix settings the repos share)

## Context

The press is rebuilt once the Pis have left it (ADR-0101's amendment of 2026-11-10). Daniel set the
frame for its design: the x86 boxes alone — msa2, nas, kopia, nixci, forgebee, wallbee — *"we ignore
the pis for now, we build the press for the x86, the pis are an afterthought"*; the half of the press
that decides what moves *"is on the table too"*; the network is taken as it stands; and an automatic
cadence is the aim. Read and measured for it, 2026-11-10 and 2026-11-11:

- **The same bytes cross the internet several times in one press.** msa2 fetches the moved images
  when it resolves; nixci's gate fetches them again and builds all three systems into a volume
  nothing is served from ([[gate-heavy-derivations]]); then msa2, nas and kopia each fetch and build
  their own system — msa2 built 2,035 derivations itself while it staged an eleven-day move
  ([[host-nix-scheduler-memory]]). No flake host names a substituter, and nixci's own gate and
  forgebee's start every run on an empty store. On 2026-11-10 one 47.5 MB file took 20 and 25
  minutes from cache.nixos.org ([[harmonia-store]]).
- **msa2 already holds most of every other box's system.** Of nas's running system, 1.69 GiB, its
  store lacks 84 MiB; of kopia's, 1.68 GiB, it lacks 70 MiB; and 767 of the 953 paths of nixci's system
  are in msa2's own. What is missing is each box's own glue: its units, its configuration files and
  the system that ties them together. Daniel: *"all of our x86 boxes should be strong enough to build
  that glue with ease."*
- **harmonia reaches few.** Its group, `srv_acc_nixcache`, holds nixci, the Pis, nixsurfer and
  NixMain, and the press never starts the cache's builder.
- **What a box has to trust.** harmonia serves a package that came from cache.nixos.org with
  cache.nixos.org's signature beside msa2's, and an image or a source tree is named by its own
  content. Tested with a store that trusts cache.nixos.org's key alone: it took an upstream package
  and a source tree from harmonia, and refused a path msa2 had built.
- **The network.** msa2, nas and kopia are wired, and msa2 reads the NAS at 92 to 107 MB/s over the
  mesh (`hosts/msa2/dgpu.md`). nixci, forgebee and wallbee are on Wi-Fi behind a trunk that negotiates
  100 Mbit/s (`control/lan/README.md`): harmonia gave nixci 11 MB/s, and it sends uncompressed.
  ADR-0074 kept the estate from mirroring cache.nixos.org because its peers were relayed; since
  2026-10-15 the direct lane reaches every estate network
  ([ADR-0004](0004-all-mesh-connectivity.md)).
- **Today's press** is one file of 11,154 lines run as three units: one resumes after msa2's own
  reboot, one lands the Pis. It names msa2, nas and kopia in its code, and forgebee and wallbee
  nowhere.

## Decision

1. **A press has three parts** — Daniel's split.

   | Part | Where | What it does | What it leaves behind |
   |---|---|---|---|
   | 1 · Download and build | msa2 alone | decides what moves, downloads it, and builds each box's system once as a rehearsal | a fuller store on msa2 |
   | 2 · Stage | the repos and every box | the merge requests and their gates, the merge, then each box downloads from msa2, builds its own glue and sets the system for its next boot | the update merged, every box staged |
   | 3 · Stop, back up, reboot | every box, in order | msa2's services stop, the snapshots are taken, and the boxes reboot one at a time, each read back on what it staged | every box running the update |

   - **Part 1 reads the other repos and writes to none.** Its product is the packages. To know which
     packages a box needs, msa2 evaluates that box's configuration, and the simplest way to fetch
     exactly those is to build the box's system there once. That rehearsal's glue is never shipped
     (*"just the packages where glue is handled by the boxes"*). It is also the first place a box
     whose system would not build can show, since the gates of the boxes' own repos only evaluate.
     The rehearsal is the agent's proposal; Daniel: *"ok"*.
   - **Part 2 downloads while it stages** (*"Download while staging is the better model in my
     mind"*). A box learns of the merge as it does today, by its poke or its timer; the press does
     not start a box's staging itself. The hosts drop pokes from 03:00 to 06:00 UTC and take no timed
     pull between 02:30 and 06:00, so the press declines to start part 2 when those hours are too
     near (*"we can just decline to start the press"*).
   - **Part 3 means a reboot** (*"a press (Part 3) means a reboot"*): all six boxes, every time
     (*"All boxes, every time"*), whether or not a box's system changed.

   As in ADR-0101, every repo is gated and merged and every box staged before any box reboots.

2. **msa2's store feeds every box and every gate.** Each of the other five boxes, and the Nix of
   every gate, asks harmonia first and cache.nixos.org second.
   - **No box loses its own way to build.** With msa2 away a box fetches from cache.nixos.org as it
     does today, so ADR-0060's first two invariants stand as written. Asked whether a box's update
     may depend on msa2, Daniel: *"yes it may"*; the design does not use it.
   - **No new trust.** No box and no gate needs another key than cache.nixos.org's. That key covers
     every package, image and source msa2 holds, and leaves out what msa2 built itself: each box
     builds its own glue, and a gate's verdict never rests on a build of msa2's (ADR-0073's rule 10).
   - **The estate mirrors.** ADR-0074's decision 1 is replaced: its ground was relayed peers, and a
     mirrored package is still cache.nixos.org's to vouch for.
   - **Each reaches it over the mesh, by policy** (ADR-0068): nas, kopia, forgebee and wallbee join
     the cache's group; nixci's two gate lanes take through nixci's own grant; msa2's own lane takes
     through its runner's forwarder and one policy, as it reaches claude. Every gate lane keeps a
     `/nix` volume beside harmonia. The agent's proposal; Daniel: *"ok"*.

3. **The wall chooses how far a press runs** — to part 1, 2 or 3 (*"on the wall I should also be able
   to select until which stage I want to run the press"*). A run does what is missing up to that part
   and stops, and a later press goes on from where the estate stands.

4. **From the merge until part 3 ends the repos are frozen, and the press closes `main`.** A box
   stages whatever its repo's `main` holds, so a merge after the press's own would be staged on top
   of it and could not go live before the reboot, and one landing during part 3 could change what a
   box boots after the press has read it. The freeze starts at the merge, not at the start of part 2:
   while the gates run, a merge by hand only makes the press rebase and gate again. For that span the
   press closes `main` to merges on the four repos (*"closing main would be preferrable"*), and opens
   it when the last box is back.

5. **The order is the x86 boxes', and the forge is last.** nas, kopia, msa2 — the estate green on
   Gatus — then nixci, wallbee, forgebee: ADR-0101's order without the routers, wallbee being the
   watch-tower once Gatus has moved there ([[watchtower-on-beelink]]). The forge stays up until its
   own turn, and the forge box's own reboot unit stops it and takes its snapshot right before the box
   goes down. The agent's proposal; Daniel: *"ok"*.

6. **Each GitLab has the same door.** Its migrations have finished before its box may stage, and its
   snapshot is taken right before the reboot that migrates: by part 3's backups for msa2's GitLab, by
   the forge box's reboot unit for the forge. The agent's proposal; Daniel: *"ok"*.

7. **A box that falls back, or does not come back, holds the press.** The order stops there, as
   ADR-0101 has it, and no press starts again until Daniel lifts the hold; the next night does not
   try again (*"as recommended"*).

8. **Part 3 takes its own snapshots, and the nightly backups stay** for as long as the press does not
   run every night. If it comes to run every night, the old routine is switched off and the backups
   are the press's (*"once we setup the press to run daily we will disable the old backup routine
   and its a part of the press"*).

9. **The cadence is not set.** *"cadence is not set in stone. "Every night" is just my current
   thinking. Perhaps we settle on every 3 days or every 7 days."* Part 1 runs on a timer from the
   day it is built — daily, in that thinking — since it touches nothing. Parts 2 and 3 are started
   from the wall until a bad boot falls back by itself: boot counting, which gates the timer and not
   the button (ADR-0073, ADR-0021). After that they run on a timer. A row turns red when updates
   existed and three nights passed without one being activated; the number is sized again with the
   cadence. The timers and the row are the agent's proposal; Daniel: *"ok"*.

10. **The first run is proven in steps**, so that a failure says which: part 1 alone by day, as often
    as it takes; then an empty landing, which moves nothing, through parts 2 and 3; then everything
    that moved during the wait, with GitLab held by name; then the GitLab hop. The agent's proposal;
    Daniel: *"ok"*.

11. **What moves keeps its rules.** The resolve half was on the table and keeps what `update-guide.md`
    describes: what the press moves, how far, and that an unreadable input holds one subject by name.
    ADR-0073's rule that every repo takes one nixpkgs revision stands; today's press updates each
    repo's lock by itself, and the rebuilt one holds them to one. Decision 10 needs GitLab held by
    name by hand: a recipe and an image line can be held so today, GitLab's picker cannot.

## Consequences

- **What a press costs.** All six boxes reboot at every press, and msa2's services are down together
  while the snapshots and msa2's reboot run: about a quarter of an hour, by the last presses' ladders
  ([[press-timer]]).
- **After part 2 the estate is in between.** The update is merged and staged: the way back is a
  revert, not a button; `main` is closed; and any reboot, a power cut included, boots the update
  without its backups. Running to part 2 and stopping there is meant to be short.
- **A box that fails to download while it stages leaves the estate half staged**, until part 3 can
  run or the update is reverted. Daniel took that over the boxes downloading in part 1.
- **A held press keeps `main` closed.** Lifting the hold opens it, so a fix can merge only after
  that.
- **The Wi-Fi boxes gain steadiness, not speed.** 11 MB/s of uncompressed data is less than
  cache.nixos.org gives on a good night, and several times what it gave on 2026-11-10.
- **nixci still builds all three systems for its verdict.** It fetches each press's packages from
  msa2 and compiles again what msa2 compiled itself ([[gate-heavy-derivations]]).
- **Replaced:** Daniel's call of 2026-08-08, recorded in nixci's `modules/forge-runners.nix`, that
  left the estate's cache out of the gate; and, once that lane is built, ADR-0096's sentence that
  msa2's forwarder carries claude alone.
- **Unproven, each the build's to prove before anything relies on it:**
  - a gate job on nixci reaching harmonia — the grant covers nixci, and no job has asked;
  - harmonia's speed on the wire to nas and kopia;
  - whether the forge, on GitLab's free tier, lets a token change who may merge to `main`. If it
    does not, a gate job that fails while the press holds its freeze closes `main` on the
    fast-forward repos, which forgebee's is not;
  - whether any box needs a package that only msa2 builds.
- **Not decided here:**
  - the cadence and the hours;
  - what a press that runs every night does about the backups on a night it is held or has nothing
    to activate;
  - whether nixci keeps the trust in msa2's signature it has had since 2026-07-31, and its pre-built
    system with it;
  - the Pi 3 routers, whose footing is open ([[pi3-without-buildpi]]) — answered 2026-11-13 by
    ADR-0078's amendment: NixOS, msa2's cache builder building probepi's systems under emulation,
    the box trusting msa2's key as before and landing itself, outside this press's order (Daniel:
    *"Lets go with A."*); who moves its inputs once round 2 is gone is [[pi-round-retired]]'s
    question — and the laptops' lane, which stays as it is;
  - how the press is built inside, which is the build's. The agent proposed jobs that read where the
    estate stands each time they run, in place of the unit that resumes after msa2's reboot.

## Alternatives considered

- **Two jobs, the second in the backup window** — the agent's first proposal: one job that resolved,
  built, gated, merged and staged in the late evening, and one that rebooted at night. Not taken for
  Daniel's three parts: it staged hours ahead and needed a merge deadline to do so.
- **The boxes downloading in part 1**, each building from the press's branch before anything merged
  — the agent's reading of "download and build". Not taken: *"Download while staging is the better
  model in my mind."*
- **msa2 building each box's whole system, and the boxes trusting its signature** — the agent's
  wording. Not taken: msa2's product is the packages.
- **The merge requests and gates in part 1** — the agent's table. Not taken: *"Part 1 does not touch
  any other repos, everything stays on msa2."*
- **The press asking each box to stage over its lane**, because a poke lost near the quiet hours
  costs the night. Not taken: *"not an issue, we can just decline to start the press."*
- **Part 3 refusing to start while a box's stage is not its repo's `main`, with `main` left open** —
  the agent's pick for holding the freeze. Not taken: *"closing main would be preferrable."*
- **Rebooting only the boxes whose system changed.** Not taken: *"All boxes, every time."*
- **Trying again the next night after a fall-back.** Not taken (decision 7).
- **Pins kept in data files**, which the resolver would write whole instead of editing Nix source —
  the agent's proposal, withdrawn on Daniel's question which gap it would close: none on record,
  since the gate builds every moved recipe and a bad write cannot land.
- **Moving the press to the box that reboots last.** msa2 was chosen as that box on 2026-08-17
  ([[update-one-press]]), and the forge is last now. Weighed by the agent and not proposed: msa2
  holds the store, the services, the backups and the lanes, and the forge's box would hold a way into
  every other.

## Amendment (2026-11-13): probepi goes into the rebuilt press, in a session of its own ([[pi-consolidation]] #11)

The routers' footing, left open above, was answered by ADR-0078's amendment of 2026-11-13, which
left one question to [[pi-round-retired]]: who moves probepi's inputs once round 2 is gone. Asked
with three options — the rebuilt press merging probepi's repo while probepi lands itself outside the
order (the agent's recommendation), moves by hand, or a small round 2 kept for probepi alone —
Daniel answered: *"we can integrate it into the new press design perhaps? It should fit the design
quite neatly without needing much adapting, or rounds since we download, build, then roll out and
reboot. This fits what needs to be done for the pi."* — and on where: *"the actual integration of
the pi should go in the build sessions for the new press - perhaps as its own session."*

- **probepi goes into this press's three parts** (his direction): msa2 builds its system in part 1 —
  the whole system, under emulation, as its cache builder does since ADR-0078's amendment, because a
  Pi 3 cannot evaluate its own — part 2 rolls it out and part 3 reboots it. Whether it fits without
  a round as he expects, how it stages and where it stands in the order (decision 5 left the routers
  out) are the session's to design and his to settle.
- **The integration is a build session of its own** among the press's build sessions in
  [[pi-consolidation]] ([[probepi-in-the-press]]). Until it lands nothing moves probepi's inputs,
  as nothing moves any box's until the press is built.

## Amendment (2026-11-14): decision 2 is built — what its build settled, and what it measured ([[pi-consolidation]] #14)

msa2's store feeds the five other x86 boxes and the three gate lanes ([[harmonia-store]]). The build
brought four questions to Daniel, each with a recommendation, and fired the lines the Consequences
left unproven.

- **nixci trusts cache.nixos.org's key alone** — left under "Not decided here". Since 2026-07-31 it
  had trusted msa2's own signature, so that a system msa2 pre-built arrived whole. Measured: built
  into an empty store on cache.nixos.org's key alone, nixci's system is 374 derivations and 702
  fetched paths (1.7 GiB), and one of the 374 is a compile — sops-nix's `sops-install-secrets`,
  which every box with secrets builds for itself; and nixci ticks before msa2 has built a commit,
  so its landing of that day had built all 26 changed derivations itself in 33 s. Daniel: *"1.
  agree."* msa2's pre-build of nixci's system stays until part 1's rehearsal replaces it
  ([[press-download-and-build]]).
- **msa2's lane is a lane of its own, and the cache's door stands on its network alone.** Decision 2
  said that lane "takes through its runner's forwarder and one policy, as it reaches claude". As it
  reaches claude, the door would stand on the CI street, where every job of msa2's GitLab runs — a
  campaign repo's among them, where a friend is Developer — and harmonia serves msa2's whole store
  to whoever reaches it (ADR-0060: fleet-owned machines only). So nixci's gate gets `nixci-gate`:
  a lane scoped to its project and locked, on a docker network no other lane's jobs are on, its
  only image the loaded gate image handed the cache. The forwarder answers the cache's port for
  that network's subnet and refuses every other source; it carries GitLab for that network too,
  since the lane's jobs have no other way to it. The policy is the one decision 2 named: the
  runner pod's peer joined `srv_acc_nixcache`. Daniel: *"2. as recommended"*. The hand-pinned
  `nixos/nix` image leaves nixci's gate with it ([[nixci-own-gate-loaded-image]]), and ADR-0096's
  sentence that msa2's forwarder carries claude alone is replaced, as the Consequences said.
- **forgebee's gate lane shares the forge lane's volume.** "Every gate lane keeps a `/nix` volume"
  asked one of nixci's `forgepi-gate` lane, which had none. It mounts `forge-gate-nix` with the
  forge lane — one volume and one collector, not a second of each. Daniel: *"3. agree."*
- **msa2's lane keeps no volume.** Decision 2 said "every gate lane keeps a `/nix` volume beside
  harmonia"; for the lane on harmonia's own box Daniel decided on its first cold run's time
  (*"4. ok"*, then, on the number: *"ok, no nix volume."*). That run, nixci's own gate on 2026-11-14: 25.0 s
  on an empty store, 68 paths from the cache and none from cache.nixos.org — against 47.7 s the same
  evening on the untagged lane, and two 30-minute timeouts on 2026-11-10. nixci's two lanes keep
  their one volume; a lane that fills from the cache on its own box needs none, and has no collector
  to run and no store a job could leave something in for the next.
- **"No new trust" is held by the build.** estate-lib's `nix-cache.nix` is what a box imports; it
  refuses a system that trusts a second key, stops checking signatures or names the cache with
  `trusted=`, and the gate image is written with cache.nixos.org's key alone. A box that means to
  trust msa2 — a laptop, probepi — does not import it.
- **Each box names the cache by msa2's host address**, held by value in its own repo: nas and kopia
  resolve no mesh name, a job container on nixci rides public resolvers, and one spelling serves
  all. msa2's own lane names it `nixcache`, the alias its forwarder holds.

What the Consequences left unproven, as measured on 2026-11-14:

- **A gate job on nixci reaching harmonia:** a job-shaped container there — the default bridge, the
  gate image — read the cache's info at msa2:5000, and a port nothing serves timed out.
- **harmonia's speed on the wire**, one 206.8 MB file sent uncompressed: kopia 107 MB/s, nas
  51 MB/s — the first to read it — and the Wi-Fi boxes 11 MB/s (wallbee) and 9.6 MB/s (forgebee).
- **Whether any box needs a package only msa2 builds:** none. nas, kopia, forgebee and wallbee had
  built their own systems on cache.nixos.org's key before, and nixci's dry run is above.
- **Still unproven**, and [[press-stage]]'s: whether the forge, on GitLab's free tier, lets a token
  change who may merge to `main`.

One thing the build found that the design had not: **an absent cache costs a Nix run about half a
minute, not seconds.** Fired on wallbee against a port nothing serves, Nix tried five times, 5 s
each, said `disabling binary cache … for 60 seconds`, and then fetched from cache.nixos.org: 29.8 s.
ADR-0060's first two invariants hold — nothing fails for want of msa2 — and a box that stages or
deploys while msa2 is away is that much slower, once per run.

## Amendment (2026-11-14): harmonia compresses what it sends ([[pi-consolidation]] #29)

The Consequences said the Wi-Fi boxes "gain steadiness, not speed", because harmonia sent every
file at full length. The store's build measured what that cost — on forgebee two libraries msa2
held were a 1.4 GiB download, where cache.nixos.org holds them as 253 MiB — and Daniel asked: *"is
there a way to compress local harmonia packages the way cache.nixos.org does?"*; shown the switch,
*"yes I want the compression."*

- **harmonia sends zstd to a client that asks for it** (`enable_compression`,
  `hosts/msa2/nixcache.nix`), on its own defaults. One server stands behind every consumer, so it
  is on for all of them: the x86 boxes, the gate lanes, the laptops and probepi. Nothing a
  consumer trusts or checks changes — the compression is the transfer's, and a narinfo, a hash
  and a signature are what they were.
- **Its price is the resume, and Daniel took it.** Nix 2.34 picks a broken download up at its
  offset only when it came uncompressed. Fired before the switch went on, on a rig — the same
  harmonia and the same Nix on loopback, a proxy cutting the connection midway: uncompressed, Nix
  went on from the offset; compressed, it did not try again. A box with cache.nixos.org behind
  the cache took the path from the next cache and its run completed. A client with no second
  source for what msa2 built failed that run and fetched the file from zero when it asked again:
  probepi, for the 100 MiB of its system msa2 builds, and a laptop. Both were fired again on the
  live cache once the switch was on, from forgebee and from NixMain, and ended the same way.
  How often a download breaks:
  nixci's journal, the one long history of this cache over Wi-Fi, held one in 3,432 paths between
  2026-08-16 and that day, and the other boxes' none. Asked with those numbers and three ways on
  — on for every consumer, off, or on with a task for an uncompressed door for the clients with
  no second source — Daniel chose the first: *"On, accept it"*.
- **ADR-0060's invariants stand as they stood.** A box that loses a download still has
  cache.nixos.org; probepi was the stated exception before, and a lost download costs it one
  failed run, named on `hosts_probepi`, and a second try a quarter of an hour later.
- **No new signal.** A cache that stops compressing is slower, not broken, and nothing pages for
  it; how to read it from a seat, and what each seat measured before and after, is
  `docs/runbook-nixcache.md`, «What the cache sends».
- **What it bought, the same evening.** A Wi-Fi box took llvm's library with its closure in 16 s
  where it had taken 62 s, 178 MB on the wire in place of 659 MB; the wired boxes, which wait for
  their own disks, gained a second or two. The Consequences' "steadiness, not speed" is replaced
  for the Wi-Fi boxes: they gain both.

## Amendment (2026-11-14): part 1 leaves a prepared update, and each part has a product ([[pi-consolidation]] #15)

The build of part 1 opened with a design sitting: how the agent would build it and where it would
change this ADR, put to Daniel as eight calls with a recommendation each and, from his answer to
the first, six more. His answers are below.

- **Part 1 leaves a prepared update, and part 2 lands exactly that.** Decision 1's table had part 1
  leave "a fuller store on msa2", and the build's open proposal was a part that keeps no position
  of its own. A part 2 that decided again would merge trees nobody had built, and download again
  in the evening, when msa2 got 0.26 to 0.35 MB/s from cache.nixos.org on 2026-11-10. So a run of
  part 1 records, per repo, the commit it built from and, per box, the system it built. Each run
  still starts from the repos' `main` and nothing else. Daniel: *"1. yes. Perhaps we can go further
  and define each stages product."*
- **Each part has a product, which the next part takes** — his direction, in his words: *"1. Its
  clear what the boxes will build. 2. Its clear that builds work and everything is built. We
  explicitly use what part 1 delivered and not more 3. We get live what Part 2 built. 4. This would
  allow us to run stage 1 on monday, stage 2 on tuesday and stage 3 on wednesday -> all based on
  mondays revisions. (it would turn each stage into a deliverable that gets used by the later
  stages)"*. The agent wrote that out as five calls, and he took them: *"1-5 as recommended."*
  - Measured for it on 2026-11-14: the same commit gives the same system path wherever it was
    asked. msa2's build of nixci's system at one commit is the path nixci built for itself; the
    paths NixMain evaluated for nas, wallbee and nixci at their repos' `main` are the paths those
    boxes had built and run — the two that stamp their commit into the system included. A box
    already keeps both names of what it staged: `staged`, the commit, and `staged_top`, the system
    (`modules/deploy-pull.nix`, estate-lib's `self-update.nix`).
  - **The three products:**

    | Part | Its product | Read from |
    |---|---|---|
    | 1 | a prepared update, kept under its day: per repo one commit on top of that repo's `main`; per box the system msa2 built from it, and what the box would build and fetch | msa2's own record |
    | 2 | the staged update: each repo's `main` is that commit and is closed; each box has built that system and set it for its next boot | each box's `staged` and `staged_top`, against part 1's commit and system |
    | 3 | the live update: the snapshots taken, each box booted on that system, `main` open | each box's booted system, against `staged_top` |

  - **Part 2 merges part 1's own commit**: fast-forward, not squashed, the stage marker already
    in its message, so that `main`'s tip is the commit msa2 built from. A squash makes a new
    commit, and on nixci, forgebee and wallbee, which stamp their commit, a new commit is another
    system path. forgebee's project, which makes a merge commit, switches to fast-forward like the
    other three.
  - **msa2 keeps each morning's prepared update for seven days.** A later part takes the newest
    that is ready unless Daniel picks an older one, and the one that is staged is the press. A
    morning that does not end prepared therefore blocks no press.
  - **A `main` that moved since the preparation takes the same moves on its new tip**, and the six
    systems are built again on msa2 before anything merges: the same revisions, no new decision.
    Where a landing changed the very lines the update moves, that prepared update is refused, the
    file named, and a new one is prepared.
  - Decision 4 holds over any gap. `main` is closed from part 2's merge until part 3 ends, so a
    day between them is a day with no landings, and a power cut in it boots the update on the
    night's backups, not on part 3's own snapshots. Daniel was told that price; no call was asked
    of him.
- **The wall has a menu with a button per part, and a button runs its one part** — his note: *"I
  think this design will also call for 3 buttons, or some kind of "popup" menu, similar to how the
  "shutdown" buttons popup displays. There I could then choose which stage I want to run 1 or 2 or
  3. 3 should of course be blocked until 2 has run, and 2 should go disabled once the press
  completed."* Decision 3's "a run does what is missing up to that part" is replaced: no button
  runs an earlier part for him, so the part that takes the services down is always a press of its
  own.
  - A button is live when its input exists and its product does not: the first when nothing runs
    and nothing is staged, the second when a prepared update is ready and not yet landed, the
    third when every box has staged. A button that is not live says why, and a row shows what its
    button would act on. A box that fell back blocks all three until the hold is lifted (decision
    7).
  - The refusal is the part's own, at its start, and the button shows it. A timer or a hand on
    msa2 is refused the same way, and a refusal ends its unit clean. The timers of decision 9
    start the same three parts.
  - The guard: *"lets keep it simple - single tap opens the menu, then I select the stage with a
    doubletap."* Which seats show the menu he did not say; it stays where the update chip is, on
    every hub seat.
- **Each box's own view is part of part 1's product** — *"2. yes"*. That msa2 built a box's system
  does not show that msa2 holds what the box needs: a box passes over whatever msa2 built itself.
  A dry run from an empty store that trusts cache.nixos.org's key alone says what a box would
  build, take from msa2 and take from the internet. On 2026-11-14, each repo at its `main`: wallbee
  would build 390 derivations and fetch 893 paths, 4.9 GiB, 31 of which msa2's store did not hold;
  nas 381 and 490, 1.8 GiB, six missing. Every run ends with that read, fetches what msa2 lacked
  and keeps it from the weekly cleanup; the numbers get no bound until a week of runs gives a
  baseline.
- **Decision 11, sharpened: one revision per input, per release line** — *"3. yes"*. 26.11 moves
  repo by repo behind this press (his call of the same day, [[package-tracks]]), so the repos sit
  on two release lines for a while and "one nixpkgs revision" cannot hold as worded. Repos that
  name the same input at the same ref lock the same revision, decided once and written into each
  lock. estate-lib keeps its own rule: one commit, read from two places.
- **Part 1 has a record and a row of its own** — *"4. yes"*, against his call of 2026-08-18 that
  the press gets no row of its own, which this leaves as it is for parts 2 and 3. `tools/estate-sync.sh` reads a
  press record without a verdict as a press in flight, so a daily run that wrote that record would
  hold every landing; and a run nobody is watching cannot leave its failure to a failed unit that
  pages through `hosts_msa2`. A run that did not end prepared says why, ends its unit clean and
  reds the row, which alerts as `services_nixcache-build` does — nothing is broken that day. A
  crash still fails the unit.
- **The old press's units go when part 1 takes the wall's button** — *"5. ok"*. It cannot land
  forgebee or wallbee, and the rule that no press runs until this one is built was prose. Its file
  stays for now: part 1 is a new program that imports the rules from it unchanged, as the pin lint
  does, and the rules move into a file of their own before the first run — the agent's route,
  taken over moving them first or growing the old file by a mode.
- **Decision 9: part 1's timer is daily at 06:45 UTC** — *"7. agree 6:45 it is"*: after the hosts'
  quiet hours and the backups, before the day.
- **Part 1 reads with tokens that cannot write** — *"8. yes"*: msa2 holds read-only tokens for
  manamesh and nixci already, and gets two more, for forgebee's repo on its own GitLab and
  wallbee's on the forge. "Reads the other repos and writes to none" is then what the credentials
  allow.
- **The part is built in four sessions, and the rules' move is a fifth** — *"6. split as you
  want - i prefer more sessions over crammed sessions."*: msa2 builds every box's system
  ([[press-builds-every-box]]); each box's view ([[press-box-view]]); the timer, the wall and the
  row, with the old press off ([[press-on-its-timer]]); what moves ([[press-download-and-build]]);
  and the rules in a file of their own ([[press-rules-own-file]]).

## Amendment (2026-11-14): part 1's first piece is built — the press's home, and what its build settled ([[pi-consolidation]] #15)

The build of part 1 opened by laying out its route and five places where it would change the
plan, each with a recommendation. Daniel: *"this sounds good. 1-5 as recommended. go."*

- **The press has a home of its own**: `hosts/msa2/press/`, with a README as its front door.
  Part 1's unit is `manamesh-press-prepare` and its runs are kept under
  `/var/lib/manamesh-press/`; parts 2 and 3 land beside it, and the old press's folder is
  untouched until its file is deleted ([[press-rules-own-file]]). One roster in that folder
  names the press's repos and its boxes, in decision 5's order: the program is handed it and
  names none of them, where the old press named three boxes in its code and two nowhere.
- **A prepared update is known by its run and by what it moves, never by a commit.** The
  amendment above has part 2 merge part 1's own commit. Counted on 2026-11-14, manamesh's `main`
  moved 4 to 36 times a day over eight days, so that amendment's rule for a `main` that moved is
  the usual case and not the exception: the same moves go onto the new tip, which is another
  commit and, for every box, another system path. A run's record therefore carries, per repo,
  `base` — the tip of `main` it was built on — beside the commit, and a commit and its system
  paths hold for that `base` alone. What the wall's menu shows, and what part 2 takes, is a run
  and its moves. The stricter way was put beside it and not taken: part 2 refusing a prepared
  update whose `main` has moved, which needs a quiet `main` between the parts.
- **A repo where nothing moved still gets a commit**: empty, with the stage marker in its
  message. Every press, and decision 10's empty landing, then takes one way through parts 2 and
  3 — a merge in each of the four repos, every box staged on the marker and read back as
  staged. On nixci, forgebee and wallbee, which stamp their commit into the system, an empty
  commit is still another system path.
- **The build runs without the estate's download watchdog.** `manamesh-follow` ends a download
  whose unit received under 1 MiB in ten minutes, and that is every compile: it would stop a
  healthy build. So `nix build` runs bare. Nix itself ends a download from a cache that has died
  (300 s, five tries, read on msa2), and the unit's six hours end a build that hangs.
  `manamesh-follow` stays on the prefetches, where it fits. An image that a build fetches and
  that only trickles has no signal of its own; the six hours bound it.
- **Part 1 is built in five sessions, not four.** What moves is two things, each with its own
  proof: the locks — one revision per input per release line, which is new code, since today's
  press runs a plain `nix flake update` in each repo — and the pins, which today's rules decide
  and part 1 takes through their one entry. The locks come first, since a pin is read out of
  the lock that just moved ([[press-one-revision-per-input]], then [[press-download-and-build]]).

Built and read back the same evening ([[press-builds-every-box]]). Started by hand on msa2, the
run read the four repos' `main` with tokens that cannot write — two were minted for it, and each
was refused a push — built the six systems in 1 min 51 s, and each of the six system paths was
the path that box was running: msa2 builds out of a bare copy of the repo at the commit's hash, a
box out of its own checkout, and they arrive at the same system — for all six boxes now, three
of them read for the first time. A repo handed a wrong token was `unread` by name and a box
that does not exist was named as one that will not build, with the other repo and box done
beside them and the unit clean. What a run leaves, how it is read and how its sad paths are
fired is the folder's README, `hosts/msa2/press/README.md`.

## Amendment (2026-11-15): a box's view is asked of cache.nixos.org alone, and a view that is not whole is not a prepared update ([[pi-consolidation]] #30)

The amendment of 2026-11-14 that made each box's view part of part 1's product worded the read
as a dry run from an empty store that trusts cache.nixos.org's key alone, with msa2's cache and
cache.nixos.org both named. The session that built it read that premise again before building,
and it no longer held. What it found was put to Daniel with three calls and a recommendation
each; his answers are below, and what is the agent's own is marked.

- **Nix plans a dry run without checking a signature** — measured on 2026-11-15, nix 2.34.9. A
  store that trusts cache.nixos.org's key alone, asked in a dry run for wallbee's system with
  msa2's cache as its one cache, answered that it would fetch all 1,094 paths of it — the 335
  that msa2 built among them, which the same store refuses when it really fetches. Since part 1
  builds every box's system on msa2 (the fourth amendment of 2026-11-14), msa2's cache offers
  every box's glue. Asked as worded, wallbee would build 307 derivations; the box builds 408.
  The 101 the dry run hides are ones a box builds itself: `sops-install-secrets`, its one real
  compile, `etc` and the initrd among them. The numbers of 2026-11-14, 390 and 893, were taken
  before msa2 had built wallbee's system once, which is why they did not show it.
- **The read is asked the other way** — *"1. ok"*. Nix plans against cache.nixos.org alone,
  which is what a box does with msa2 away; and everything a box accepts from msa2 is something
  cache.nixos.org signed, or something named by its own content. Then msa2's own store is asked
  about each path, with Nix's own checks: is the path held, and would a store that trusts that
  key alone accept it (`nix store verify --sigs-needed 1`, on the store's records). Among what
  Nix lists as a build are fetches at an origin — an image, a vendored source — which no cache
  signs and a box takes from msa2 by content; a fixed-output derivation tells them, and they
  count as fetched. Not taken: the wording kept, whose numbers hide the builds; and a planner of
  the agent's own over the cache's index, more code than the thing it would check.
- **What it reads, each box at the system part 1 had built** (msa2, 2026-11-15):

  | Box | Would build | Would fetch from a cache | Of that, msa2 lacked | Fetches at an origin |
  |---|---|---|---|---|
  | nas | 390 | 489 paths, 2.0 GiB | 2 | 1, lacked |
  | kopia | 349 | 488 paths, 2.0 GiB | 2 | 1, lacked |
  | nixci | 374 | 702 paths, 3.5 GiB | 2 | 1, lacked |
  | wallbee | 408 | 883 paths, 5.7 GiB | 2 | 2: 1 lacked, 1 held |
  | forgebee | 389 | 534 paths, 3.5 GiB | 2 | 2: 1 lacked, 1 held |

  What every box lacked was the same three, each needed only to build a box's own glue: go
  1.26.10 and systemd-boot, which cache.nixos.org holds, and the Go modules of
  `sops-install-secrets`, a fetch at an origin. The two fetches msa2 held by content are
  wallbee's netbird image and forgebee's GitLab image. No path was held by msa2 only as its own
  build while cache.nixos.org held it too — the case the amendment of 2026-11-14 had expected.
- **A view that is not whole is not a prepared update** — asked what a run says when the new
  step fails, the view as a report only put beside it: *"a)"*. `prepared` now means every repo
  read, every system built, every view read with msa2 holding all the box would fetch, and each
  list kept. A view that could not be read, a path msa2 could not fetch and a list that could
  not be kept each make that run `not prepared`, by name. The numbers fail no run, as the
  amendment of 2026-11-14 has it. One thing is named and fails no run, which is the agent's
  reading of his call and not his word: a path msa2 holds only as its own build, which msa2
  cannot fetch over.
- **msa2 has no view** — the agent's, and a change to what it had laid out to Daniel, where
  msa2 was read like the other five. msa2 is the store: it takes nothing from itself, and its
  own glue is built where its tools were fetched. From an empty store its list would be its
  whole system, 122 GiB, with the tools of everything it compiles — fetched and kept each week
  for a box that never stages from another store. Its entry says `own store`.
- **What the build added to keep the read honest**, the agent's:
  - A cache that cannot be asked is `unread`, never a number. Nix passes a cache it cannot
    reach over with a warning, ends well, and plans to build everything from source (fired
    2026-11-15, with and without `fallback`). So anything Nix says beside its two lists ends
    the read, a plan with nothing to fetch ends it, and only Nix's own "retrying" is let through.
    A cache that answers and then fails ends the dry run itself, exit 1, with `fallback` off.
  - msa2 fetches for a view and never builds for one. With its cache away, realising a fetch at
    an origin would have Nix build the fetch's tools from source — asked on msa2 with fetching
    cut off, 930 derivations for the Go modules alone. Each such fetch is asked as a dry run and
    runs only when the fetch itself is all that would be built.
  - One root keeps a box's list: a store file that lists the paths has them as its references,
    which the weekly collection follows. Nix writes it while it evaluates, with no build, and
    refuses a list that names a path the store does not hold.
- **The task closes on the collector's dry answer** — *"3. yes we can close it."* The first real
  weekly cleanup after the build was to be 2026-11-16 01:30 UTC, read at the start of
  [[press-on-its-timer]]'s session. Daniel did not wait for it: *"in order to not wait for monday
  we could run the cleanup manually"*, then *"go"*. Started by hand on msa2 on 2026-11-15 at
  10:29:41Z, the cleanup's own unit deleted 5,606 store paths — every one of the 2,335 the
  collector had named just before — and none of the 1,102 the links kept; the run of part 1
  after it found every box's list on msa2.
- **A view starts at Nix's plan, so what a box evaluates from is on no list** — found by that
  cleanup, the agent's reading, nothing decided: it deleted a 207 MiB nixpkgs tree, an input
  of manamesh's flake, and the next run's first build fetched it again from cache.nixos.org.

Built and read back the same night ([[press-box-view]]; !1646, `c4a5945d`). The first run with
the views was prepared in 43 s: nas lacked the three paths, msa2 fetched them, and the four
boxes after it found everything there; a second run, with nothing to fetch, took 12 s. Read
from the other side, kopia's whole list — 489 paths, 507 with their closure — fetched for real
into an empty store on kopia with kopia's own settings, came from msa2 path by path and none
from cache.nixos.org, the Go modules that no key signs among them; the same command, asked for
a path msa2 had built, was refused msa2's copy in Nix's own words. msa2's collector, asked what
it would delete, named none of the 1,102 paths the five links keep, and had named 89 of them
before the run. Both ways a view fails were fired on msa2: its own fetching cut off, and the
cache an address nothing serves — where Nix ended well and would have had kopia build 5,069
derivations, which the read refused to write down. What a view holds and how it is read is the
folder's README, `hosts/msa2/press/README.md`.

## Amendment (2026-11-15): part 1 runs on one schedule line, and its row reads its lateness from it ([[pi-consolidation]] #31)

The amendment of 2026-11-14 gave part 1 a timer, daily at 06:45 UTC, and a row of its own.
The session that built both put its route to Daniel with three questions and a
recommendation each. His answers are below, and what is the agent's own is marked.

- **The cadence is not fixed, and it is one line.** The agent had offered a row that is
  also red on a morning with no run, worded as 26 hours without one. Daniel: *"Not quite -
  we will run at a cadence. Wether thats daily or weekly is tbd - and should be easily
  changeable."* Daily is therefore a first value and not the design — *"lets start with
  daily."* Part 1's schedule is one line in the press's roster, in systemd's calendar
  words, and the timer runs on it; a change of the cadence is a merge of that line.
- **The row's lateness is read from that line** — the agent's design, shown to him beside
  the trigger. The row's reporter asks systemd for the schedule's first time after the
  newest run, and the row is red when that time has passed by more than a grace with no
  run started. No number says how late is late, so a changed cadence moves the timer and
  the alarm together. "After the newest run" is after its end: a run that was in flight
  when the time came was that time's run. The grace, an hour, is the agent's, said to him
  and not asked. Measured for it: systemd 260.5, which msa2 runs, answers a daily and a
  weekly line alike (`systemd-analyze calendar --base-time`).
- **Kestra was weighed as the trigger and not taken** — his question: *"Perhaps kestra can
  serve as a easy to adapt trigger?"* Read for it on 2026-11-15:
  - a flow changes by a merge and never in Kestra's page, which the next deploy overwrites
    (`app/kestra-flows/README.md`), so a cron there is no nearer to a hand than this line;
  - the scheduled flows keep their cron and their Gatus interval in two places, moved
    together by hand (`media-rescan.yaml`);
  - the route exists as a mold — `games-reaper.yaml` calls a control daemon on msa2 with a
    token — and for the press it needs Kestra's peer in the update button's mesh group and
    that button's token in Kestra's secrets;
  - the press's clock would sit in a pod the press itself updates, held on 1.x until its
    2.0 migration, and once parts 2 and 3 run on a cadence the token that starts them would
    sit beside Daniel's own automation.

  Daniel: *"systemd, no kestra in the path then."* Said to him as possible later, and not
  built: a cadence set at the wall, a stored setting with a control in the menu.
- **The schedule ends in UTC** — the agent's, found in the build. Without a zone systemd
  reads a calendar in the box's own, Europe/Berlin on msa2, and the reporter asks in UTC:
  the timer and the row would be an hour apart. With another zone's name the answer
  depends on whether the asking process finds that zone's file: one that does not reads
  the time as UTC and ends well (07:45 Europe/Berlin answered as 07:45 UTC in a shell
  with no `TZDIR`). The estate's hours are UTC, so the build refuses a line that does not
  end in it, and a line systemd cannot parse.
- **What the row says.** The amendment of 2026-11-14 has a run that did not end prepared
  red the row. Built, the row is red for four things, each named in its error: the newest
  run that ended did not end prepared; a run ended without a word; a run is overdue; the
  reporter could not read part 1's status or the schedule. While a run is in flight the
  row keeps what the last ended run left. The agent's, each from the estate's rule that a
  reader which could not look never reports fine.
- **Part 1 says where it stands in one file**, `status.json` beside its runs: the newest
  run, the newest that ended, the newest prepared, and while a run is in flight the name
  of its process — its boot, its pid and the tick the kernel started it at. A run that
  was killed leaves `running` behind until the next start; a reader tells it from a run
  in flight by that name, which no later process can take. The agent's.
- **A missed time is caught up, and the mute delays the page** — the agent's, said to him
  and not asked. A time that passed while msa2 was off is run when the box is back. 06:45
  UTC lies inside Gatus's nightly mute, 03:00 to 07:00: a morning that is not prepared is
  red on the row at once and pages at the reporter's first push after 07:00, as the
  backups' verdict, pushed at 07:10, does (ADR-0033).
- **The session is two** — *"1. Ok"*. The timer, the row and nixci off the cache builder's
  list are [[pi-consolidation]] #31. The wall's menu is #35, and the old press's units go
  in it: the amendment of 2026-11-14 has them go when part 1 takes the wall's button.

Built and read back the same day ([[press-on-its-timer]]; !1656, `fe0c530e`, and !1660,
`23e5b4fb`). The timer was loaded on msa2 and waiting for Mon 2026-11-16 06:45:00 UTC, and
the landing itself started no run. The row took its first push green. A run in the real state
folder with one repo's token made wrong ended not prepared, the row was red with the forge's
own answer and Gatus paged by mail and ntfy; a second run, killed three seconds in, was red
as one that ended without a word; and the next run by hand recorded it as died, ended
prepared and turned the row green through its unit's own poke of the reporter — one page and
one resolve. Overdue was fired on the box and pushed to nowhere. Before the push, a line with
no zone made msa2's system refuse to evaluate, and words systemd cannot parse made the
package refuse to build. Found on the live row and fixed: a long reason pushed a second fault
out of the row's error. Not seen yet: the timer's own first run, and a red pushed inside
Gatus's mute paging after it. What the row says and how the schedule is changed is the
folder's README, `hosts/msa2/press/README.md`.

## Amendment (2026-11-15): what the wall shows of a press, and what each part writes for it ([[pi-consolidation]] #36)

The wall drew a press as one band, the stations of one run, read from the old press's own
record (ADR-0081). The rebuilt press is three parts on six boxes, started on different days,
and writes nothing that band can draw; the amendment of 2026-11-14 gave the wall a menu and
said nothing of a part in flight. Daniel asked for the display to be designed again — *"not
just the buttons but the actual press progress"* — in a sitting ahead of the menu's build
([[press-on-the-wall]]). The sitting drew before it asked: eleven stills at the wall's size,
drawn by the hub's own page on a scratch copy from made-up feeds, put to him with the calls
below. His answers are quoted, and what is the agent's own is marked.

- **The band stays the press's device, and it draws one part's walk.** *"yes we can keep the
  band. What we do not have to keep is the "dip" that shows when something is down.
  Everything is down once during part three and i already know that. Feel free to make up a
  design and be creative."* And on the stills: *"looks great - just like that."*
  - A part in flight takes the top of the in-flight zone, as the old run did. Its stations
    are that part's own steps with the six boxes among them by name, in the press's order:
    nine or ten stations where the old run had 22, so a node is half again as large and a
    name can be read from the sofa.
  - Above the walk, three teeth in the spine's idiom are the three products of the update
    the part carries — prepared, staged, live — each with the time it was made, the one
    being made lit.
  - There is no valley. The stations that keep the services off are one named span, and
    while the run stands in it the span says when the services are expected back, as a
    clock time — *"keep it."* It is what is left of the station the run is on, by that
    station's usual length, and the usual length of every station after it that keeps them
    off; one station without a usual length, and nothing is said.
  - Under each station is one line: how long it took once it is done, what it is doing
    while it runs, and what it will take away while it is still ahead — the hub at msa2's
    reboot, the wall itself and Gatus at wallbee's, the forge at forgebee's.
  - Boxes that work side by side, as they do while they stage, each fill by themselves,
    and the headline counts them: `3 of 6 staged`.
- **What stays on the wall, and how long.** A part that ended well holds the three minutes
  every finished lane gets and folds (ADR-0081). A part that stopped and left the estate in
  between — half staged, or held at a box — needs a hand, and ADR-0081 gives such a
  failure no lap: its band stays, red at the station, until the hold is lifted. The walk
  that stopped at a box is therefore the picture of the hold. The old band folded three
  minutes after a red and left it to the chip. Two things here are the agent's, said to
  him and not asked by themselves: part 1, which runs unattended and usually ends in
  seconds, joins the band once a run has lasted a minute, the page's own bar for what
  counts as load; and a run of part 1 that did not end prepared, which touches nothing,
  holds its three minutes in red like any failed lane and leaves the rest to the chip and
  to its Gatus row.
- **Between the parts, the shelf's chip says where the press stands** — *"3. as
  recommended"*. One line while the state costs nothing: what is prepared and how many
  moves it holds, with the time since the estate last went live on an update. Staged and
  waiting for part 3, it is yellow and says that `main` is closed. Half staged or held, it
  is red, grows in place and names the box, the reason and the way to lift the hold. Its
  age keeps his 7 days for yellow; the red after 14 comes back once the rebuilt press has
  gone live once — until then no press can run, by his own rule (*"7. sure. not
  important."*).
- **The menu opens at one tap on the chip, on every hub seat** — *"4. ok"*: the hub's
  group holds his two stations and the wall, and no one else's. It has a row per part, and
  a row says three things: whether its part would start now, and why not when it would
  not; what it would act on; and when it last ran and how that ended — his own note on
  the menu: *"shows all 3 stages and whether they are available … all show when they ran
  last."* A row that would start takes two taps: the first arms it for five seconds and
  says so, the second starts the part (*"5. ok"*; shown on the stills beside two taps to
  open the menu, *"4. as drawn"*). That is the double tap of the amendment of 2026-11-14.
- **Part 1 starts whenever no part is running** — his note on the menu: *"stage 1 is
  available always"*. The amendment of 2026-11-14 had the first button live "when nothing
  runs and nothing is staged", and a hold block all three. On the stills he asked back:
  *"Part 1 again would invalidate a prepared part 2 but other than that i dont see a reason
  for it not being able to rerun?"* A newer prepared update invalidates none. msa2 keeps
  each one its seven days: before part 2 the newer is the one part 2 takes, and the older
  can still be staged by hand; after part 2 the staged update is the press, part 3 takes
  exactly that, and a newer one waits for the next press. Part 1 writes to nothing. And a
  start refused for where the press stands would write no run, which part 1's own row reads
  as a time with no run: a page every morning of a gap or a hold — the agent's reading of
  the row as it is built, that refusal never having been built. Asked two things at the
  close with a recommendation each — whether part 1 then starts while an update is staged
  and during a hold too, and what becomes of two parked tasks — he answered in one line,
  *"yes to both as recommended."*, which the agent read as both. So the first row is live
  whenever no part runs, and a hold blocks the second and the third. The agent's, said to
  him beside that and not asked by itself: the menu's start of part 2 names the prepared
  update its row showed, and part 2 stages that one or refuses, so a run of part 1 between
  a look and a tap cannot change what is staged; a hand picks an older one by the same
  name.
- **An older prepared update is picked, and a hold is lifted, by hand on msa2** — *"5. as
  recommended"*. The menu shows the newest prepared update, and a held press prints the
  command that lifts it, as the estate's off sheet prints its own: a hold is lifted by
  someone who has read why it is there.
- **Each part writes what the wall shows, and the page judges none of it** — *"6. as
  recommended"*. One key on the hub's feed, relayed whole:

  | In the key | What it holds | Who writes it |
  |---|---|---|
  | where the press stands | the newest prepared update and what it moves; what is staged, and since when; when the estate last went live on an update; whether `main` is open or closed; a hold, with its box, its reason and the way to lift it | each part, when it starts and when it ends |
  | the part in flight, or the last that ended | which part, the update it carries, its start and its end, and its walk | the part, at every station |
  | each part's answer | whether it would start now, why not, what it would act on, when it last ran and how that ended | each part's own check, the one its start runs |

  A station of the walk is an act of ADR-0081's contract — its name, its state, the second
  it began, a count where it counts something, its usual length where one is known — and
  what the band needs beside: its phase, the words the wall says of it, whether it is a
  box, and what it takes away while it runs. The stations are each part's own list and the
  page keeps no copy, as since 2026-10-31. The menu shows a part's answer before a tap and
  the start gives the same answer after it, so the refusal stays the part's own.
  `tools/estate-sync.sh`, and `tools/merge-watch.sh` through it, read the same key for a
  press in flight and for a closed `main`; the read of the old record goes with the old
  press.
- **What goes with the old band, and what it bought that stays.** The valley and its
  caption go. Three things stay, each resting on what a station says it takes away and no
  longer on a station's place in one ladder: the estate's reds re-captioned as the press's
  own while a station keeps the services off; the calm, bounded line while msa2 reboots
  and takes the hub with it; and the band's read of its own age. The first now holds at
  every station that says so, which is how the two waits [[press-own-waits-read-as-faults]]
  named — a GitLab's snapshot before the span, the minutes of turning green after it —
  come to be covered: each is a station that says what it takes away. New, and not
  designed here: wallbee's turn takes the wall's own box and Gatus's pod with it. The
  kiosk comes back by itself ([[wall-on-watchtower-box]]); what the page says across its
  own box's reboot is [[press-backup-and-reboot]]'s to design with its stations.
- **Not decided here:** each part's list of stations; how a part reads the boxes; the
  names of the commands; and probepi's place on the walk ([[probepi-in-the-press]]).
- **Where it is built.** The menu, its first button and the old press's units are
  [[press-on-its-timer]]'s second session, which also gives the key its first writer,
  part 1. The band and the chip are [[press-on-the-wall]]'s build, a session of its own
  right after it (*"9. ok"*): it draws all three parts from feeds made by the press's own
  lists of stations, so that parts 2 and 3 land as writers alone. The old press's three
  credentials — two tokens that merge and the reboot lane's key — stay declared when its
  units go, since parts 2 and 3 use them (*"8. as recommended"*). The page that drew the
  stills is on the forge as the branch `pi-consolidation-37-wall-draft`, one commit that
  is never merged; that build starts from it.

Nothing is built. Measured for the design on 2026-11-15: the hub's feed carried the old
press's record alone — 22 stations — with what msa2, nas and kopia had applied and staged,
and nothing of nixci, forgebee, wallbee or part 1; and the old walk's stations carried the
moment they began as text, where the contract's fill reads a number, so none of them could
fill by its usual length. The key's stations carry it as the contract does.

## Amendment (2026-11-15): the menu takes the button and the old press's units go — what the build settled ([[pi-consolidation]] #35)

The amendments of 2026-11-14 and of this day's design sitting gave the wall a menu with a
row per part, had the parts write one key on the hub's feed, and had the old press's units
go when part 1 takes the button. The session that built it put its route to Daniel as three
landings and seven calls with a recommendation each: *"1. all in this, i will let you know
if context draws close. 2. lets build now. 3. - 7. all as recommended."* What follows from
his calls and what is the agent's own is marked.

- **The key is a file the press writes, and it has no stations yet.**
  `/var/lib/manamesh-press/feed.json`, which msa2's hoststats relays whole as `press`. It
  holds where the press stands, the part in flight or the last that ended, and each part's
  answer. A part's walk comes with the band that draws it — his call 3,
  [[press-on-the-wall]]. Two more things the design's table names are not in it, the
  agent's: what a prepared update moves, which part 1 does not decide yet, and when the
  estate last went live, which no part writes and nothing reads before the chip is built.
- **A part's answer is the check its start runs, and for part 1 that is the press's one
  lock** — the agent's. The kernel holds it for a run as long as its process lives, so a
  run that died holds nothing, and no record has to be believed. A question about it keeps
  a shared hold for an instant, and a start tries for a second before it says a part is
  running: a question asked in the instant of a start must never turn the timer's run away.
- **Three writers, and every write is made from what is true once the writer holds the
  entry's own lock** — the agent's. A run writes the entry when it starts and when it ends;
  the row's reporter writes it at every pass, which the run's unit starts however it ends,
  so a run that was killed is told to the wall as died within seconds. Without the entry's
  own lock a pass that read just before a run started and wrote just after would paint
  the run over until its end.
- **An entry that is missing is never "no press"** — the agent's, and it has a price. The
  reporter reds part 1's row when it could not write the entry. hoststats relays an entry it
  could not read as null and says why. `tools/estate-sync.sh` answers `UNKNOWN` for it, and
  `tools/merge-watch.sh` merges on its `OK` alone: **while the entry is missing, every
  landing waits and is then held,** and the landing that repairs it goes out with
  `--anyway`. Said to Daniel at the session's close.
- **The button asks the part.** `update-control`'s one verb starts a part by number: it
  runs the part's own check and starts the part's unit, or hands back the part's reason,
  and it keeps no rule of its own. A check that failed, hung or said something that is no
  answer is never a start. The hub's route names the part, one digit of three. The page
  draws the entry and shows what a start answers; it judges nothing, as the design has it.
- **The menu's clocks.** A row is armed five seconds — his. An answer stays on its row
  six, an untouched menu closes after thirty, and a dark wall closes it — the agent's, in
  the off sheet's mold. A part's own no has no hue; a start that could not be asked is
  yellow: the agent's reading of the page's rule that hue is severity.
- **Its times are on the wall's clock.** Read on the wall after the menu had landed: it
  said an update prepared at 18:33 under a clock at 20:00. The wall's box runs in UTC and
  the menu's first cut asked the browser for its local time, which is right on a desk in
  Berlin, where the page's check is run. The page's own zone is used now, and the check
  runs the menu in a browser set fourteen hours away.
- **The old press cannot be started by anything** — his calls of 2026-11-14 and this day's
  4. Its two units and its command are gone from msa2. Its file stays as the home of the
  rules, with its self-test a check of msa2's build; the three credentials stay for parts 2
  and 3, with the reboot lane's two pinned host keys, the agent's addition. Its last record
  stays on msa2 and on the feed until the chip reads the rebuilt press's own.
- **The press's pages keep their door** — his call 5. ntfy's `/manamesh-update` lost its
  only publisher; the address is declared in the press's roster, where the door check reads
  it and parts 2 and 3 will.
- **`tools/estate-sync.sh` reads the entry, and the old record no more.** A `main` the
  press closed, a hold, and part 2 or 3 in flight hold a landing. A run of part 1 holds
  none: it builds on msa2 and touches no box and no repo.
- **The update guide's opening says where the press stands** — his call 6: its rules are
  the rules still, and its sections on the old run are marked as describing units that are
  gone and are rewritten with parts 2 and 3.

Built and read back the same day, in three landings, each read back before the next
([[press-on-its-timer]]; !1682, `a3efd2be`; !1684, `bef07916`; !1686, `797cee2f`). The
entry was on the hub's feed six seconds after its first write, and until then the feed had
said it was not read. A run started by hand was on the feed as running within five seconds
and as prepared two seconds after its end, and a second start during a run was refused in
the words the menu shows, writing nothing. At the wall, tapped by the agent through
wallbee's kiosk session, one tap opened the menu and two on its first row started a run of
part 1 in that second; the row then read `part 1 is running`. The live daemon gave each of
its answers once: a start, `part 1 is running` to a second one with nothing started, `not
built yet` for parts 2 and 3, and a refusal for a caller with no bearer. After the third
landing systemd on msa2 knew neither of the old press's units, its command was on no PATH,
its credentials were still rendered, and no unit had failed. Not fired on msa2: a run that
is killed, whose row would have paged — the suites kill one — and a power cut under a run.
Not seen yet: the timer's own first run. Not built: the band and the chip, which still
draw the old press's last record. How the entry is read, how a tap travels and what was
proven is the folder's README, `hosts/msa2/press/README.md`; the page's side is
`app/hub/README.md`.

## Amendment (2026-11-15): the press writes its walk — where the stations live, and what the entry is made from ([[pi-consolidation]] #37)

The design of this day gave the wall a band that draws one part's walk and had *each part's
own list* of stations make the feeds the band is built against, *so that parts 2 and 3 land
as writers alone*. Where those lists live before parts 2 and 3 exist it left to the build,
as its first question. The session that builds the band and the chip put its route to
Daniel as four landings and four calls with a recommendation each: *"1. yes all of 37
tonight. If I see context coming close I will tell you, dont try to infer context. 2. as
recommended 3. Yes 4. yes"*. This is what the first landing settled; what follows from his
calls and what is the agent's own is marked.

- **The stations of all three parts live in the press's own folder** — his call 2.
  `hosts/msa2/press/walk.py` is the one home of each part's stations, their order and the
  words the wall says of each, and of the few functions that move a walk. Part 1's list is
  real and part 1 walks it: the repos, a station per box in the roster's order, the views.
  Parts 2 and 3's are the stations the design's stills drew, there so that the band is
  checked against lists a part will write; each is its part's own to change when it is
  built ([[press-stage]], [[press-backup-and-reboot]]). The other way was put beside it and
  not taken: made-up lists in the hub's fixtures, which check the page against stations no
  part wrote — the shape in which a station the page's copy lacked once hid the whole band
  (ADR-0081's amendment of 2026-10-31). The boxes are handed to the file; it spells none.
- **A station says what it takes away** — the design's, built here: `down` where it keeps
  the services off, `blind` where it takes the hub and so the wall's own feed, `will` in
  words for a station still ahead. In part 3's list the services are off from the stop
  until the press's own box is back and the estate is green, and that box's reboot is the
  blind one, because the feed is relayed from it. The agent's reading; the part's to change.
- **Each part keeps a status, and the entry is made from them** — the agent's. Part 1's is
  `status.json`, as before; a later part writes `status-<part>.json` in the same shape, and
  a file that is not there is a part that has never run. With them the entry reads
  `stands.json`, where the press stands beyond what is prepared, and the press's one lock.
  Of the runs the statuses name, the entry's `run` is the one in flight, or with none in
  flight the one that ended last. So a part that is built later is one more writer of one
  more file, and nothing that reads the entry — the relay, the wall, `estate-sync.sh` —
  changes with it. It stays a `press-feed/v1`: fields were added and none changed its
  meaning but one, below.
- **A walk rides its status under its run's own name,** and the entry takes it only when
  that name is the run's — the agent's. The old band once opened on another run's record
  ([[hub-press-band-phantom]]); here that is refused where the entry is made.
- **A hold carries the run that stopped** — the agent's. Part 1 starts during a hold
  (his call of this day's design), and its run is then the newest: the entry's `run` alone
  would lose the walk that stopped at a box, which the design calls the picture of the
  hold. `stands.hold.run` keeps it, in the shape of the entry's own `run`.
- **When the estate last went live is seeded once** — the agent's, said to him beside the
  calls. Nothing writes `stands.live` until part 3 exists, and the chip counts its days
  from it. msa2's module seeds `stands.json` with the old press's last ending,
  2026-11-09T00:27:50Z, and no run: tmpfiles copies the seed only where no file is. With
  no run in it, the chip's red after 14 days stays off, as he had it (*"7. sure. not
  important."*).
- **A `main` that could not be read is null, never `open`** — the agent's, and the one
  field whose meaning moved: it was the constant `open`. `tools/estate-sync.sh` answers
  `UNKNOWN` for it in words of its own.
- **A station's usual length is a median** — the agent's: of what the station took in the
  kept runs that ended prepared, where at least three have it. The design draws the time
  the services are expected back only where every station that keeps them off has one.
- **Part 1's walk has no station for what moves.** It decides nothing yet; the station
  comes with [[press-one-revision-per-input]], as one more entry in the list.

Built in the suites this day — `test_walk.py`, and the entry's and part 1's with it — where
forty-three of the rules above were each broken once on purpose and seen red. Nothing on
the wall draws the walk yet: the chip and the band are the next landings of the same
session, and what was read back on msa2 is in the folder's README,
`hosts/msa2/press/README.md`.

## Amendment (2026-11-15): the chip says where the press stands — what its build settled ([[pi-consolidation]] #37)

The design of this day put the state between the parts on the shelf's chip: one line while it
costs nothing, yellow while an update is staged, red and grown in place while the press is
held. The chip is built, the second landing of the session that builds the wall's side. It
draws the press's entry and judges none of it; what each state reads is in the hub's README,
`app/hub/README.md`, «update everything». What the build settled beyond the design, each the
agent's unless marked:

- **The chip no longer reads the old press's record.** It read `update_press` — a run's
  verdict and its age — until this landing; that record stopped moving on 2026-11-09.
- **Its days are counted from `stands.live`,** and the red after fourteen waits on the run
  that went live being named there — his call of this day's design (*"7. sure. not
  important."*), built on the seed of the amendment above, which names none.
- **When an update was prepared is the menu's to say, not the chip's.** The design gives
  the chip what is prepared and how many moves it holds; the hour it was prepared is one tap
  away, and the chip's note has room for one thing beside the words that say it is a
  control. No count of moves is shown until part 1 decides them.
- **`tap for the menu` comes first in the note, in every state but the held one.** A
  neighbouring tile that turns red grows to three tiles' width and squeezes this one from
  289 px to 219 (measured), and an ellipsis eats a line's end. The held tile's two lines are
  the reason and the command that lifts the hold, as the design has it.
- **An entry that is missing, or that says it could not read what it is made from, reads
  `not read` in the warn hue** and still opens the menu, which says why: an entry that
  could not look is never "nothing prepared".
- **It is a control while a part runs too.** The old tile took no tap during a run; the
  menu is where a part's own answer is read, and it opens in every state.

Built against thirteen scenes of the hub's own check, each fed an entry the press's own
programs composed, where twenty rules of the chip were each broken once on purpose and seen
red. The band still draws the old press's record, and so never opens: it is the session's
next landing.

## Amendment (2026-11-15): the band draws one part's walk — what its build settled ([[pi-consolidation]] #37)

The design of this day kept the band as the press's device and gave it one part's walk:
three teeth for the update's products, the part's stations on one level with a line under
each, and no valley ([ADR-0081](0081-estate-job-contract.md)'s amendment of this day with
it). The band is built, the third landing of the session that builds the wall's side. What
it draws, and when, is in the hub's README, `app/hub/README.md`, «the press band». What the
build settled beyond the design, each the agent's unless marked:

- **A hold's walk comes first, and nothing takes its place.** The design has the band of a
  part that stopped stay until the hold is lifted, and lets part 1 run during a hold. So
  the band draws the run a hold carries for as long as the hold stands — also while a part
  1 runs, however long.
- **Whether a run ended well is the press's own word.** The entry says it as `run.ok`: the
  run ended with its part's product — `prepared`, `staged`, `live`. The page spells no
  ending, and a run that ended without saying so is drawn as one that did not end well. A
  run of part 1 can end badly with no station gone bad — a crash between two of them — and
  is red all the same.
- **A run that died draws nothing.** It names no moment it ended at, so there are no three
  minutes to time, which the design's red for a part 1 that did not end prepared needs.
  Part 1's row pages for it and the menu says `died`.
- **A part's own words ride its walk.** `headline` and `detail` in a status's walk are
  relayed as the run's, under the stations' own rule: only under the run's name, and
  dropped when the run died. The band's head and the chip say the headline; with no
  sentence, the line under the walk says what each running station is called, or the
  reasons a run gave for not making its product.
- **The time the services are expected back moves once a station has outrun its usual
  length.** The design has it as what is left of the running station and what lies ahead;
  a station past its usual length has nothing left, so the time is then what lies ahead,
  from now.
- **The reds are explained in the station's own words** — `12 down · expected — the press:
  the kopia reboot` — while a station that says it keeps the services off is running, and
  at no other. What ends it is the run's end as the entry tells it, so a part that keeps
  the services off has to write the entry at every ending of its unit, as part 1 does:
  part 3 owes that ([[press-backup-and-reboot]]).
- **The calm line at a station that takes the hub is the old band's, bounded as it was:**
  ten minutes, then alarm. The band's read of its own age speaks on every band, a hold's
  included.
- **The old band is gone from the page** — its functions, the valley's styles, its fifteen
  scenes of the hub's check, and the fixtures drawn through the old press's own list. The
  page reads the old press's record nowhere any more; hoststats still relays it, until this
  session's last landing.

Built against the scenes of the hub's check named `band…`, each fed an entry the press's own
programs composed — a status per part, a walk moved by `walk.py`, a hold with its run.
Forty-seven rules of the band, and ten of the entry's new fields, were each broken once on
purpose and seen red. No real run has opened the band: part 1 ends in seconds, and parts 2
and 3 are not built. Its first sighting on the wall is a run of part 1 made to end not
prepared, which Daniel allowed for this session (*"3. Yes"*); what was seen is in
[[press-on-the-wall]]'s Log.

## Amendment (2026-11-15): the band's first run on the wall, and the old press's record off the feed ([[pi-consolidation]] #37)

Two things close the wall's side of the rebuilt press, the last landing of the session that
built it.

- **The band was seen on the real wall, once.** A run of part 1 made to end not prepared —
  the press's own drill, wallbee's token wrong, on Daniel's leave for the page it costs —
  was red on the band for three minutes from its end and then folded; while it ran, under a
  minute, the chip alone said so. The row paged once and resolved once. The times are in
  `hosts/msa2/press/README.md`, «Proven on msa2 (2026-11-15): a run that did not end
  prepared, on the wall». Every other state of the band waits for the part that makes it,
  and [[wall-holds-first-live]] lists each with what would show it.
- **The old press's record is on the hub's feed no more.** hoststats relayed
  `update_press`, the old press's last record, for the chip and the band that drew it; both
  draw the rebuilt press's own entry now, so the relay goes and the feed is a
  `hoststats/v10`. The amendment above on what the wall shows had the read of the old
  record go with the old press. The folder the record lies in stays on msa2, read by
  nothing.
- **The page that drew the stills is gone from the forge.** The branch
  `pi-consolidation-37-wall-draft`, one commit, `b51ae3dc`, was kept for the build to start
  from; the band being built, Daniel had it deleted — *"yes the draft can go."*

## Amendment (2026-11-16): part 1 decides the locks — Daniel's calls, and msa2's one build lock ([[pi-consolidation]] #32)

The session that has part 1 decide the repos' locks opened by laying out its route and eight
calls, each with a recommendation. Daniel: *"1-8 as recommended."* The eight, as they were put
to him:

1. **The session is three landings**, each read back on msa2 before the next: the build lock
   below, the locks, the records — with a cut after the second if the session grows heavy.
2. **An input that cannot be read makes the run `not prepared`, by name**, as the old press
   stopped its run on a failed `nix flake update`. The other way was put beside it and not
   taken: holding that one input where it is and preparing the rest, which is what decision
   11 says of a subject. A flake input had no hold before and has none now.
3. **A run of part 1 and the cache builder build one at a time**; the second waits, bounded.
   The other way, smaller caps for both at all times, was not taken.
4. **Part 1 stays daily at 06:45 UTC** once its runs do real work — download and build what
   moved, seven days of systems kept — and the first week's time and disk numbers come back
   to him. The cadence stays one line.
5. **The first real run is started by hand right after the locks land**, whatever the hour,
   and pages once if the update does not build.
6. **The chip's count of moves is drawn with the pins** ([[press-download-and-build]]), when
   the count is whole; this session writes the count into the press's entry.
7. **The kernels in the commit's subject** — `(new line)`, which [[kernel-tracks]] reads —
   come with the pins too, where the rest of the subject is composed.
8. **[[press-keeps-flake-inputs]] stays a task of its own.**

**msa2's one build lock** — call 3, built first, since the task had named it as its own to
settle before a run is long ([[press-one-revision-per-input]]'s Log):

- **Why a lock and not a number.** The cache builder and a run of part 1 each build under
  `MemoryMax` 48 GiB, of msa2's 91, sixteen compilers wide. The caps do not bound what a build
  asks for, only how hard it is punished past them, and a cgroup with nothing left to reclaim
  stalls at full CPU with nothing red (`hosts/msa2/nixcache.nix`, measured 2026-09-20). Two
  builds at once are that stall. Halving both would slow every build to cure a meeting that
  is rare.
- **One lock, the kernel's**, on `/run/lock/msa2-build.lock`: held while the holder's process
  lives, gone with it however it ends. Its path is resolved once, in the cache's module, and
  handed to both. The holder writes one line saying who it is, which a waiter reads to say
  whom it waits for.
- **Each side waits a bounded time, and the three numbers are held in order by the build**:
  a run waits two hours for the builder; a run's unit ends it after six; the builder waits
  seven. So the builder never gives up on a run that is healthy, and a run is never ended by
  its unit while it waits.
- **A wait that runs out is said by name and builds nothing.** A run ends `not prepared` —
  `msa2's build lock was not free after … s — held by …` — with its unit clean, and the row
  says the rest. The builder marks every target failed, so a summon that built nothing does
  not read as green. A lock that could not be asked is treated the same on both sides: never
  as a free one.
- **A run waits at its first station**, which the wall shows as waiting, and the station
  begins anew once the lock is had: a morning that waited does not move what the wall takes
  for the station's usual length.
- **What it does not cover** — the agent's, said here and not asked of him: msa2's own
  landings build their system in the deploy loop's unit, which takes no lock, as they always
  have beside the cache builder.

Each ending of the lock is fired where msa2's system is built: the shell half by a harness of
its own (`hosts/msa2/build-lock/`), the run's half in part 1's suite. A record is a
`press-prepared/v4` with `build_lock`, and the roster a `press-roster/v3`.

**What the locks' build settled** — calls 2 and 6 above, and, where marked, the agent's:

- **An input is decided by asking Nix for its branch's tip, once** (`nix flake prefetch
  --refresh`), and written by Nix into each lock (`nix flake lock --override-input`), which
  keeps the branch each flake asks for. Both were measured on msa2 with nix 2.34.9 before
  anything was built on them ([[press-one-revision-per-input]]'s Log). An input is one
  source at one branch: repos that ask for another branch of the same source are another
  release line and get a revision of their own, which is the amendment of 2026-11-14 as it
  was worded.
- **estate-lib's two addresses are one input, declared as data** (`copies` in the press's
  roster): decided at its home, the forge, and written into a lock that reads the copy only
  once the copy holds that commit with the same content, asked again for ten minutes — the
  old press's rule and its numbers, which compared the repos after each had updated itself.
- **A lock is written in a folder that holds `flake.nix` and `flake.lock` alone**, and the
  commit is made with git's plumbing in the repo's bare copy — the agent's. A lock is made
  from those two files, so no checkout exists that could be dirty or would have to be
  cleaned, which the old press's workspaces were not.
- **The same `main` with the same moves is the same commit** — the agent's, said to Daniel
  with the route and not asked. Nothing of the run or the hour is in a commit: its date is
  its parent's and its message says only what it moves. Three boxes stamp their commit into
  their system, so a commit that named its run would be six new systems every morning with
  nothing new; and a part 2 that finds `main` where part 1 left it can hold its own commit
  against part 1's by its hash.
- **One input that cannot be decided leaves the whole update undecided** — call 2, as built:
  no lock is written and nothing is built, for the repos that never name that input too.
  The agent's, beside it: a repo whose own lock cannot be read or written gets no commit
  and its boxes are passed over, while the other repos are still written and built — the
  rehearsal of the boxes that can be rehearsed is worth having on a morning that is not
  prepared either way.
- **What the run refuses to decide by itself, each by name** — the agent's: a source of a
  kind it cannot write an address for, or one whose lock says more of it than an address
  of its can carry; and a lock Nix changed although none of its inputs moved, which is an
  input the flake asks for and `main`'s lock does not hold. An input its flake pins to one
  commit is left where it is.
- **A count of moves is in the press's entry and on no page** — call 6. It counts inputs,
  each once however many repos name it. Part 1's walk has its `moves` station, between the
  repos and the builds; the page needed no change for it, and the hub's own check draws its
  scenes with it.

Each ending is fired in part 1's suite, with real git and a stand-in that answers in Nix's
own words. A record is a `press-prepared/v5` — `decided`, `moves`, and per repo `lock`,
`moved` and the commit — and the roster a `press-roster/v4`. What the first real run moved
and built on msa2 is the folder's README, `hosts/msa2/press/README.md`.

**Read back on msa2 the same evening** (that README, «Proven on msa2 (2026-11-16)»):

- **The lock.** A run and the cache builder each waited for the other and said whom they
  waited for — the builder for 1,709 s behind the first run that moved anything, then done
  in a second.
- **The first prepared update that moves anything**, started by hand on call 5: five inputs
  decided in 16 s, four commits that no remote holds, and the six systems built from them
  — 28 min 58 s in all, nineteen of those minutes msa2's own system. It levelled
  estate-lib, which three repos had held four commits behind manamesh. wallbee's commit,
  evaluated on NixMain, gave the system path msa2 built.
- **The same `main` and the same moves were the same commit**, three times: the next run
  made the four hashes again in 14 s and built nothing, and so did a drill that cloned the
  four repos afresh into a folder of its own.
- **In that drill's folder**, with repos of its own: a repo asking for `nixos-25.11` got
  that line's revision while five repos got `nixos-26.05`'s; a repo where nothing moved
  got an empty commit with the marker; and one input at an address nothing serves left the
  run `not prepared` with no lock written in any of seven repos and nothing built.
- **Not seen for real:** a copy trailing its home — estate-lib's copy held the commit at
  the first asking — and two release lines in the estate's own repos, `nixos-26.11` being
  no branch yet. What a week of mornings fetches and keeps comes back to Daniel as call 4
  has it ([[press-first-week-read]]): the first update held 19 GiB that no earlier kept run
  did.

## Amendment (2026-11-16): part 1 decides the pins — Daniel's calls, and the program that runs the old rules ([[pi-consolidation]] #34)

The session that has part 1 decide the pins opened by laying out its route and six calls,
each with a recommendation. Daniel: *"1. yes as recommended. I will notify you should context
run too close."*, *"2-6 all as recommended."* The six, as they were put to him:

1. **The session is four landings**, each read back before the next: the pins' program, a
   run that takes the pins, the wall, the records — with a cut after the second if the
   session grows heavy.
2. **The NetBird sidecar is one pin estate-wide.** wallbee's Gatus pod runs the sidecar
   manamesh's pods run, as a recipe in wallbee's repo that no rule moved. It is decided
   once, in manamesh, by the pairing rule as it stands — the host agent's version — and
   written into wallbee's recipe as the same lines, declared in the press's roster as an
   input read from two places is. The other way was put beside it and not taken: leaving it
   by hand, with the record naming it.
3. **A held subject leaves the run `prepared`**: named in the record and counted on the
   wall, with no red row and no page. That includes a download the stall rule stopped,
   which paged under the old press. A pins' program that cannot run is another thing: the
   run is `not prepared`, by name. The other way was put beside it and not taken: a new
   hold reddening the row once.
4. **One count**: inputs and pins together, each subject once, with the holds counted
   beside it. The chip reads `12 moves`, or `nothing to move`; the menu's line reads `the
   update prepared today 07:45 · 12 moves, 4 held`.
5. **The first real run is started by hand right after the second landing**, whatever the
   hour: it downloads every image that moved since the old press last ran, and pages once
   if it does not end prepared.
6. **The holds by hand that decision 10 needs are a task of their own**, built with part
   2, their first consumer ([[press-holds-by-hand]]): GitLab held by hand, and an update
   that moves nothing. The other way was put beside it and not taken: building them with
   the pins.

Said to him beside the six and not asked — the agent's: the old press's file is not edited;
the kernels go into manamesh's subject alone, as the old press's title had them; GitLab
stays held whole, both instances and both runners, by his call of 2026-11-13; and the
requests a walk sends GitHub are counted, with no token.

**The pins' program** — the first landing, and where marked the agent's:

- **Decision 11 as built: the rules run as they are.** `press-pins`
  (`hosts/msa2/press/pins.py`) loads the old press's file unchanged and runs its two
  entries — `prefetch_pins`, five resolvers over the repo the rules call their own, and
  `nixci_runner_write` — over trees it is handed. It restates no rule. What it puts
  itself in the place of is five things that file assumes of the old press: the checkout
  it walks, the old press's record, its page, its exit, and one read of `git` that a
  plain tree cannot answer.
- **It is a program of its own, started as a child and never loaded into a run** — the
  agent's. The rules are ten thousand lines written for another program, with a state of
  their own; whatever they do ends in that process, and a run reads an exit code and a
  file. It refuses a rules file that lacks anything it uses, and a tool its walk calls
  that is not on PATH, before anything is touched.
- **Every subject is in the result once**, as moved, current or held with its reason, and
  a rule that left no word of its subject is held by name — never read as nothing to
  move.
- **Call 2 as built: `same`**, the program's one rule of its own. After the rules have
  walked, a recipe that follows another takes that recipe's three pin lines as the file
  then stands, when the two name one image under one final name. It is never moved
  backwards, nothing is downloaded for it — the hash of a recipe is made of the image, its
  digest and its final name and tag — and it counts with what it follows as one move.
- **Call 3 as built, in the program:** the old press's page is a line in the walk's
  output, and the subject's hold is in the result.
- **What a walk writes into a commit's message is what moved and nothing else** — the
  agent's. The rules' warnings about what else a registry holds are in the result's
  notes: nixci, forgebee and wallbee stamp their commit into their system, so a line that
  could differ between two runs which move the same would be new systems every morning.
- **What a walk asks of whom is counted by host.** Read on NixMain on 2026-11-16, a walk
  that decides and downloads nothing: 133 requests, 20 of them GitHub's API of the sixty
  an hour the whole house has without a login ([[github-api-budget]]).

Each ending is fired in the program's suite, where msa2's system is built: the old
press's own file walking trees made there, with the registries, GitHub, `nix` and
`manamesh-follow` as stand-ins, and the command itself handed a small rules file for what
the real rules cannot be made to do on purpose. Each rule of the program was broken once
on purpose and seen red there. The suite holds the tools a walk calls to the rules' own
list, on the PATH a walk has. That landing put the program on msa2 and into no run.

**A run takes the pins** — the second landing, and where marked the agent's:

- **The pins come after the locks, in one walk over every repo.** A run lays out one tree
  per repo whose lock stands — the repo's files at the `main` it read, out of msa2's bare
  copy, with the lock it just wrote — and starts the program once over them all. The
  sidecar follows the host agent's version, which is read out of that lock.
- **A commit is made from what its tree then holds, and held against what was said** — the
  agent's. Git says which files differ from `main`; each must be the lock or a path the
  walk named. A file that differs and that no rule accounts for leaves that repo without a
  commit, by name, and so does a file the walk left that the repo ignores. The other
  repos are still committed and built.
- **Call 3 as built, in a run.** A held subject is in the record by name and the run is
  `prepared`. **An update is decided whole or not at all** — the agent's, said to Daniel
  with the route as the reading of his call: a program that could not be started, did not
  end well, or left a result the run cannot read has decided nothing, so no commit is made
  in any repo and nothing is built, as with an input that could not be read. What a walk
  that broke left in its trees is never committed.
- **Call 4 as built.** A record's `moves` is inputs and pins together, each subject once,
  a pin in two repos once; `counts` says the two apart and how many pins are held. The
  status and the press's entry carry `moves` and `held`; no page draws them until the
  wall's landing.
- **A commit's subject says what moved in that repo**: the lock's inputs, then the rules'
  own words for the pins — the kernels a moved nixpkgs brings, in manamesh's alone, GitLab,
  the sidecar, the recipes, the image lines, the sources. Past the 255 characters a merge
  request's title may hold, the lists are counted, and what is still too long is cut.

A record is a `press-prepared/v6` — `pins`, `counts`, and per repo `pins`, `changed` and
`commit_reason` — and the roster a `press-roster/v5`, which names the pins' program and
`pins.same`. Each ending is fired in part 1's suite with a stand-in for the program, and
each rule was broken once on purpose and seen red there.

**Measured on msa2 before a run took it** — the walk by hand, for real, in a folder of its
own, started 22:00:15Z on 2026-11-16 over the four repos' `main` as the evening's last run
had read them:

- 16 subjects moved, 15 were current and 2 were held: GitLab, in the rules' own words —
  *the forge's GitLab pin is not read — it lives in forgebee's repo* — and nixci's runner,
  with nothing to pair with. wallbee's sidecar stood where manamesh's stands.
- 13 downloads, each under the stall rule in the walk's own unit and each read as done:
  4 min 4 s in all, 1.7 GiB received, 5.4 GiB of memory at its peak, and msa2's disk 4.7
  GiB fuller.
- 133 requests, 20 of them GitHub's API — as the walk on NixMain that downloaded nothing.
- The 23 files that then differed from `main` were exactly the 23 the walk had named.

**The wall draws the count** — the third landing, call 4 as built on the page (!1711,
`94c699bc`). The tile's note reads the entry's one count — `12 moves`, `1 move`, `nothing
to move` — and the menu's line adds what a rule held, `… · 12 moves, 2 held`. An entry
from before runs counted still reads `prepared`. Every word is the entry's; the page
counts nothing. Daniel was shown a still drawn from a made-up entry before it merged:
*"the tile looks good."*

**Read back the same evening** (the folder's README, «Proven on msa2 (2026-11-16): the
pins»):

- **A drill of a whole run first**, in a state folder of its own where nothing reaches
  the row, then the real run by hand on call 5, started 22:48:08Z: `prepared` in 4 min
  15 s with 21 moves — five inputs and sixteen pins — and two held, GitLab and nixci's
  runner. Nothing paged, and the row was green in the run's last second.
- **The same `main` and the same moves were the same commit, with the pins in it.** The
  drill, cloning the four repos afresh, and the run ten minutes later made the same four
  hashes, changed the same files and built the same six system paths. manamesh's commit
  changes its lock and the 23 files the walk named, and git's own list of them is the
  record's.
- **Built from those commits.** The system built for msa2 holds the ten moved images
  where the one it runs holds the ten they replace, and the three moved sources are among
  its build inputs, built. manamesh's commit, evaluated on NixMain, gave the path msa2
  built. Each repo's `main` at its home stood unmoved, and no home held a ref of the
  press's.
- **On the wall itself**, which took the new page by itself within five minutes of the
  landing: the tile read `tap for the menu · 21 moves`, and the menu, opened with one tap
  through the wall's own session, `the update prepared yesterday 23:52 · 21 moves, 2
  held` — it was past midnight there. The menu closed by itself and nothing was started.
- **What the evening measured that the design had not reckoned with.** A walk fetches
  everything that moved at every run, because the rules learn an image's hash by fetching
  it: 1.7 GiB and four minutes each time while these thirteen are not on `main`
  ([[press-first-week-read]]). And GitHub keeps its count of requests without a login per
  site of its own, the name moving between sites, so the sixty an hour are a worst case
  and one read of the count is not the count ([[github-api-budget]]).
- **Not seen for real**, and fired in the two suites alone: a walk that did not happen, a
  file no rule named, a download the stall rule held, a stop while the pins are walked —
  and a pin that moves in nixci, wallbee or forgebee, GitLab being held and the sidecar
  current.

## Amendment (2026-11-17): a run fetches an image once — Daniel's calls, and how the store is asked ([[pi-consolidation]] #39)

The evening of 2026-11-16 measured what the design had not reckoned with: the rules learn an
image's hash by downloading the image, so a walk downloads every image that moved and is not
on `main` yet, at every run. Told so, Daniel asked *"a mitigation for 1. that we can think
about?"* and, shown four with a recommendation, took the first: *"Option 1 it is. Open it as
you suggested and land it."* — a run remembers what the newest prepared update already
fetched ([[press-fetches-once]]). The three not taken: leaving it, since a part 2 ends it; a
pull-through registry cache on msa2, a new service; and walking the pins dry on ordinary
mornings, which leaves a morning's update without its pins.

The session that built it opened by laying out its route and three calls, each with a
recommendation:

1. **The session is #39 alone, in two landings** — the change, then the records after its
   read-back. *"D1: ok"*.
2. **How msa2's store is asked before a download is skipped**, which the task had left open.
   Three ways were put to him. A, the recommendation: the archive's store path computed by
   Nix's own path tool from a name the program restates — how nixpkgs' `pullImage` names an
   archive — with that one line held to nixpkgs' at the build. B: no question at all, on the
   ground that a prepared run's systems keep its images. C: nixpkgs' own `pullImage`
   evaluated for the path, set aside by the agent as an evaluation of nixpkgs in every walk.
   Daniel: *"Eval should be pretty fast though? -> Leaning towards eval as the most native
   option, any downsides?"* Measured on msa2 before the answer, reading only: all 26 recipes
   of that morning's prepared commit named in 0.47 s, one alone in 0.45 s, about 100 MiB
   allocated; 26 of 26 paths the ones A would have computed, and all 26 in msa2's store;
   nothing written into the store by a read-only evaluation. On those numbers the agent
   changed its recommendation to C and named what stays against it — it needs a nixpkgs
   when the walk asks, the suite cannot run the real expression, a failed evaluation is
   quiet, and it evaluates plain nixpkgs and not msa2's own with the estate's overlays.
   Daniel: *"eval it is."*
3. **The proof**: a walk by hand with a doctored memory, a whole run twice in a state folder
   of its own, then the real run by hand, whatever the hour, which pages once if it does not
   end prepared. *"D3: yes test it, you may start a run - pages are not an issue."*

Said to him beside the three and not asked — the agent's: the memory is the press's own
commit on msa2 and no file of its own; only the newest prepared update is remembered; the
source pins and nixci's runner are fetched as before; and the record becomes a
`press-prepared/v7`.

**As built** — and where marked, the agent's:

- **Decision 11 stands: the rules' file is not edited.** `press-pins` puts itself in the
  place of a sixth thing that file assumes, its one function that downloads an image for
  its hash. The picker, the pairing and the recipe walk all reach it by name, and each
  still decides what it decided.
- **What is remembered is the newest prepared update's commits.** A run lays out each
  repo's commit of the newest kept run that ended `prepared`, out of its bare copy, beside
  the trees it hands the walk. The walk reads every recipe in them with the rules' own
  parser: the image, its digest, its arch, its final name and its final tag — the five
  things an image's hash is made of — and the hash that commit holds for them. One image
  under two hashes is not known — the agent's. A repo whose commit cannot be laid out, and
  a recipe that cannot be read, are named in the record and never passed over.
- **Call 2 as built.** Nixpkgs' own `pullImage` names the archive of every remembered
  recipe in one read-only evaluation (`hosts/msa2/press/image-paths.nix`), with the nixpkgs
  the walk's own tree locks, which is the one the update is built from; that read of the
  lock is held to the rules' own read of it, for the kernels. msa2's store is then asked
  for each path with `nix-store --check-validity`, which asks nobody else. The evaluation
  runs at most once per walk, on the first remembered image the rules ask about — the
  agent's — so a walk in which no remembered image moved pays nothing.
- **The evaluation's text meets the real `pullImage` where msa2's system is evaluated** —
  the agent's, against the second downside. The suite's `nix` is a stand-in, so
  `hosts/msa2/press.nix` evaluates the same file once over a pin that is no image, and
  holds it to one store path per pin: a nixpkgs whose `pullImage` no longer takes those
  arguments fails the gate, and part 1's own build of the update that brings it, and not
  a morning's walk. What the path is is held to nothing: that is nixpkgs' to say.
- **Whatever is not a plain yes is a download, as before**, under the stall rule: an image
  nothing is remembered of, an archive that could not be named, a store that does not hold
  it or could not be asked. A fault in what was built here can cost a download and nothing
  else. The third downside stands as Daniel took it: a memory that fails every morning
  reds nothing and pages nobody, and is one line in the record.
- **The record says how each hash was had.** A `press-prepared/v7` carries, from the walk,
  every image the rules asked for as `known`, with the run it is remembered from, or
  `fetched`, with the reason when it was remembered and downloaded all the same, or
  `failed`, which the rules hold as they held it — and what the memory was made of. The
  plan and the result are a `press-pins-plan/v2` and a `press-pins/v2`.
- **Nothing else changes.** What moves, each commit and its message, the holds, the one
  count and the row are what a walk that downloaded would give: the same `main` and the
  same moves are still the same commit.

Each ending is fired in the two suites, where msa2's system is built, with stand-ins for
`nix` and `nix-store` whose words for a path the store does not hold are Nix's own, read on
msa2 that day; and each rule that was built was broken once on purpose and seen red there.

**Not spared, and not built:** the first run after an image moved; a tag whose digest moves
again, which is another image — kestra-exec's base did so overnight, 264 MB; the three
source pins, whose rule needs the tree it downloads and not a hash alone; and nixci's
runner, once the rules no longer hold it.

**Read back the same day** (the folder's README, «Proven on msa2 (2026-11-17): a run fetches
an image once»), after the landing (!1714, `b6a6b049`; msa2 applied by 09:09:49Z):

- **A walk by hand with a doctored memory first**, in a unit and a folder of its own: 52 s
  where the morning's walk had taken 229. Eight images were answered from the memory; the
  two whose remembered recipes had been changed were downloaded — one because the store
  did not hold the archive that hash names, one because it was another image than the one
  remembered — each said so in the result. The trees it left were, file for file, what
  the morning's downloading walk had written.
- **A whole run twice, in a state folder of its own**: the first remembered nothing and
  downloaded all ten images, 1.85 GB, its walk 229 s; the second downloaded none, its walk
  35 s and the run 1 min 10 s.
- **The real run, by hand on call 3**, started 10:12:10Z: `prepared` in 59 s for the
  morning's 5 min 43 s, its walk 43 s, every one of the ten moved images `known` from the
  morning's run, 21 MB received for 1.86 GB. The same 33 subjects, outcome for outcome,
  21 moves and 2 held; nothing paged, and the row was green in the run's last second.
- **Known or downloaded, the same commit.** That run's manamesh commit and the system
  built for msa2 are the ones the drill's first run had made an hour earlier, on the same
  `main`, by downloading all ten.
- **What the proof ran into.** Three walks inside eight minutes used the house's sixty
  questions at GitHub: the drill's second run was turned away at two source pins and held
  them by name, and the real run waited an hour for the count, so that the estate's newest
  prepared update would not be one a drill had left two pins short ([[github-api-budget]]).
  The folder's README now says what a drill costs there, where the drills are described.
- **Not seen for real**, and fired in the two suites alone: archives that cannot be named,
  a store that cannot be asked, a commit that cannot be laid out, a remembered recipe
  that cannot be read. Seen nowhere yet: the timer's own first run with a memory, Wed
  2026-11-18 ([[press-first-week-read]]).

## Amendment (2026-11-17): part 2 is built along its walk — Daniel's calls on its proof, the freeze and the read of the boxes ([[pi-consolidation]] #45)

Part 2 was one session in the build's plan. A sitting that built nothing laid it out. Asked
which structure the agent would suggest, Daniel was shown one session per station of the
part's walk, with three calls beside it and a recommendation for each, and took them: *"yes
good idea, lets write that up as the future session plan. 1-3 as recommended."*

- **Part 2 is built along its walk, a session a station, and each session ends with a run
  stopped where its station ends.** It takes a prepared update, makes it again on today's
  `main` and builds it, and nothing leaves msa2 ([[press-takes-prepared]]). It opens the four
  merge requests on the real repos and reads their gates, and nothing is merged
  ([[press-opens-and-gates]]). It merges and closes `main`, on a scratch project on each
  GitLab ([[press-merges-and-closes]]). It reads every box's stage
  ([[press-reads-every-box]]). Then part 1 takes its holds by hand
  ([[press-holds-by-hand]]), and the part runs whole for the first time ([[press-stage]]).
  The cut between the gates and the merge is the merge itself: up to it a run on the real
  repos changes no box, and from it on every box stages. Until that last session the wall's
  menu says `not built yet` of part 2, and a run that stops at a station is started by hand.
- **Part 2 is proven before part 3 exists** — the first of the three calls. A real update
  that moves nothing is taken through the whole part from the wall's menu; then the boxes are
  rebooted by hand in the runbook's order (`docs/runbook-reboot-round.md`), each read back,
  and `main` is opened by the part's own lift. Put beside it and not taken: part 2 proven on
  scratch projects alone, its first real run waiting for the first run of the whole press,
  where two unproven parts would meet. Decision 10's steps stand as they are for that first
  run; this is one empty landing more, ahead of them. Said to him with it: about a quarter of
  an hour of services down, and his presence.
  - Read for it on 2026-11-17: a stage ends only in a reboot. A staged box stops at its stage
    at every tick, and a landing on top of a stage stages again (`modules/deploy-pull.nix`;
    estate-lib's `self-update.nix`). So every real run of part 2 leaves reboots owed, and
    until part 3 is built a hand pays them.
  - Read with it: an update that moves nothing does not stage every box. msa2, nas and kopia
    stamp no commit into their system, and deploy-pull does not look for the marker on a box
    that still runs the system it booted: it records the landing applied. nixci, forgebee and
    wallbee stamp their commit, so every commit is another system and they always stage. What
    the part reads as its product on a box that already runs the update is its build's to
    word, and his to settle.
- **`main` is closed twice** — the second call. First in the press's own entry on the hub's
  feed, which `tools/estate-sync.sh` reads and behind which `tools/merge-watch.sh` holds a
  landing; then on the two GitLabs, so that no account can merge. The first alone stops a
  landing through that tool and nothing else: `--anyway` passes it, a merge by hand reads
  nothing, and no box repo's landing asks the press. Decision 4's open point stands as it
  was, unproven: whether a token can close `main` on a GitLab without a licence. The session
  that builds the merge sees that first, on a scratch project; if no token can, the question
  goes back to Daniel — the fallback named in the consequences above, a gate job that fails
  during the freeze, against the entry alone.
  - Measured on 2026-11-17 through the forge's API: `main` on `architecture/manamesh` takes
    pushes from no one and merges from Maintainers, on `architecture/wallbee` both from
    Maintainers, each by role; the forge answers `19.5.3-ee`, and its licence read names no
    plan. Read the same day on GitLab's own page for that API: protecting a branch takes a
    role for who may merge, "no access" among them, and changing that in place is marked
    Premium and Ultimate. Unprotecting and protecting again is the way known to work without
    a licence, and it leaves `main` unprotected in between. Not read: nixci's and forgebee's
    projects on msa2's GitLab.
- **The boxes are read through the press's lane** — the third call: `status`, as the old
  press asked nas, kopia and nixci, and forgebee and wallbee take estate-lib's
  `reboot-lane.nix`, for which the mesh's doors and msa2's pins of their host keys already
  exist. Put beside it and not taken: a feed of its own on each box, new machinery on three
  boxes where part 3 needs the lane for its reboots anyway. Read for it: nas and kopia answer
  through manamesh's own copy of the lane, which prints a state file it cannot read as empty,
  where estate-lib's says `unread`; the lanes come to say it one way in that session.
- **Two tokens are missing.** The old press's two that merge are for manamesh's and nixci's
  repos (the amendment of 2026-11-15 on what the wall shows); for wallbee's and forgebee's
  msa2 holds part 1's read-only tokens alone. Two more are minted and sealed under Daniel's
  key in the session that opens the merge requests.
- **Said to him with the plan, and taken with it:** the holds by hand are a session of their
  own, free to move anywhere ahead of the first real run; part 2's sessions stand ahead of
  the first week's read in the schedule, which keeps its Monday
  ([[press-first-week-read]]); and [[press-keeps-flake-inputs]] is scheduled after part 2,
  before the first run — it is part 1's work, and nothing of part 2 waits on it.
- **Not decided here:** each session's route; the part's stations, which stay provisional in
  `hosts/msa2/press/walk.py`; the names of the lift and of the part's other commands; how
  near the hosts' quiet hours are too near; and in which order the four repos merge. One
  thing was put to him and not answered, so it is the agent's and no call of his: that the
  holds are proven by a drill and not by landing one.

Nothing is built, and no box and no repo but this one was touched.

## Amendment (2026-11-17): part 2 takes a prepared update — Daniel's calls, and what the build of its first station settled ([[pi-consolidation]] #40)

The first of part 2's sessions opened by laying out its route in two landings and six calls,
each with a recommendation. Daniel's answers, in his words: *"D1 yes. I will let you know
when we reach context limits."*, *"D2 lets keep it as simple as possible - git sounds
good."*, *"D3 as recommended"*, *"D4 as recommended"*, *"D5 as recommended"*, *"D6 yes no
issue"*. The agent read the six together as his go for the build.

- **git puts the update onto today's `main`** — D2. Where a repo's `main` has moved since
  the update was prepared, the same moves go onto the new tip by git's own three-way merge
  of the prepared commit, with the commit it was prepared on as the common ancestor, in
  msa2's bare copy and with no checkout (`git merge-tree --write-tree --merge-base`). A
  conflict is the refusal the amendment of 2026-11-14 asks for, and git names the file.
  The new commit carries part 1's message byte for byte, the press's committer and the
  date of the tip it sits on, so the same update on the same `main` is the same commit.
  Where `main` has not moved the commit is part 1's own, hash for hash, and nothing is
  made. Put beside it and not taken: Nix writing each lock again from the decided
  revisions while git merges the pin files alone — two mechanisms, and a clash rule of its
  own for the lock.
  - Tried that day on NixMain with the real prepared commit of run `20261117T101210Z`,
    fetched read-only out of msa2's copy: it merged clean onto a `main` two landings
    further, changing the same 24 files; an unmoved `main` gave part 1's commit back hash
    for hash; a landing made on purpose on a line the update moves was refused with its
    file named, exit 1; and a commit git could not read was exit 128, which is no clash.
  - **The price, said to him with the call: a merged `flake.lock` is not written by Nix.**
    Fifteen landings by hand had touched manamesh's lock in the three weeks before, every
    one of them estate-lib's pin and nothing else (counted in `main`'s history that day).
    It is held three ways. What the new commit
    changes on today's `main` must be, file by file and line by line, what the prepared
    commit changed. The merged lock is read back by what it means: every input the update
    moves stands where the update moves it and every other where today's `main` has it,
    the whole of what the lock says of each. And each system is built with
    `--no-update-lock-file`.
  - Measured with nix 2.34.9, the version msa2 runs, on a rig that day: under that flag
    Nix refuses a lock that lacks an input its flake names, one that names an input its
    flake does not, and one that asks for an input at another branch. It does not refuse
    a node nothing names. And it takes a revision whose content hash is another
    revision's without a word, for as long as its store holds that content — it built
    the newer content under the older revision's name. So the read-back holds an input's
    whole entry, never its revision alone, and the flag is the second net, not the first.
- **A landing that made one of the update's changes itself refuses the update too** — said
  to him with D2. git merges two sides that made the same change without a word, and the
  update would then no longer move what its record says. The record says which of the
  two refusals it was.
- **A run that stops after `take` ends `not staged`, and the wall shows it** — D3. The
  station is built before the stations after it, so a run ends there and never with the
  part's product. Its outcome is `not staged`, with `taken` beside it for whether the
  station made what the next one takes. The wall draws part 2's walk while it runs and
  holds it red for three minutes after, a good run too; nothing pages; and while it runs
  `tools/merge-watch.sh` holds other landings, as for any part 2 in flight. Put beside it
  and not taken: a run that writes nothing for the wall until the part is whole.
- **The hosts' quiet hours are refused with the merge, not here** — D4. Decision 1 has
  the press decline to start part 2 when those hours are too near. What they endanger is
  the poke at the merge, and how near is too near needs the gates' length; the refusal is
  built in [[press-merges-and-closes]]. A run that stops at `take` pokes nothing.
- **A hand names an update as the unit's instance** — D5:
  `systemctl start manamesh-press-stage@newest`, or `@<run>` for the update a run
  prepared. A oneshot takes no argument but its instance, and the journal then says which
  update a run took.
- **The proof** — D6: drills on msa2 in a copy of the press's state folder, with a folder
  on msa2's disk as one repo's home and a landing committed into it, then the real run by
  hand once the build has landed, without asking again; it pages only if it crashes.
- **Said to him beside the calls, and not asked** — the agent's, each built as said: no
  touch of his key, no sops edit and no NetBird change, since the run reads with part 1's
  tokens and "nothing pushed" is what those allow; the wall's menu goes on saying `not
  built yet` of part 2; its runs are kept in a folder of their own for seven days; the
  boxes' views are not read again, so a box may fetch from the internet what a landing
  brought and msa2 lacks; a system built from part 1's own commit must be part 1's path,
  or the run says so by name; part 1's refusal names the part that runs; and part 1's
  program changes only where a function the two parts share needs a parameter.
- **Built other than said, and the agent's to flag.** He was told that a prepared update
  older than seven days is refused by name. It is not built: part 2 has no rule of its own
  for an update's age. What msa2 keeps is what can be taken — seven days of runs, and the
  newest prepared one whatever its age, which part 1 keeps on purpose. An update that old
  exists only when part 1 has left none for a week, its row red throughout; refusing it
  would leave the estate further behind than taking it; and the rule would have needed
  the roster's number in a check that reads none. It is a few lines should he want it.
- **What the build settled.** The program is `hosts/msa2/press/stage.py`, its unit the
  template `manamesh-press-stage@`, its record a `press-stage/v1` under `runs-2/` beside
  part 1's `runs/`, its commits kept by `refs/taken/<run>` in the bare copies, its status
  `status-2.json`. It is handed part 1's roster and nothing of its own. Part 2's check is
  one function beside part 1's (`stage_check`, `feed.py`), which its start runs and the
  menu is given when the part is whole. The press's lock says which part holds it. An
  update is taken whole or not at all: every repo is read and every clash named before
  the first build. A commit without the stage marker is never taken, asked for on every
  commit: without that line the merge would go live on every box at once. And `take` is
  one station for all of it, counted by the systems built.
- **Not decided here:** how a start by hand is kept from walking past what is proven once
  the merge is built ([[press-merges-and-closes]]); and what the menu's start hands the
  part — the update's name, which the daemon's one verb does not carry yet
  ([[press-stage]]).

Built and read back the same evening ([[press-takes-prepared]]; `hosts/msa2/press/README.md`,
«Proven on msa2 (2026-11-17): part 2 takes a prepared update»). The station landed as
`b494fcd4` (!1717) and was on msa2 by 18:27:15Z. Eight drills on a copy of the state folder
came first, each as the README words it: every `main` standing, a landing beside the update,
a landing on the very lines, a lock git merged — estate-lib's pin set back by a landing
where the update moves the four other inputs, which the real `nix build` took — a landing
that made the update's change itself, a repo that cannot be read, a box that will not
build, and seven refusals of a start. Then the real run, started by hand at 18:30:40Z:
manamesh's `main` had moved three landings since the morning, and the update was made again
on it as `49998556`, the same 24 files under part 1's message; the three other repos' commits
were part 1's own; the six systems were built in 139 s, 131 of them msa2's, and five of the
six were the paths part 1 had built. Each repo's `main` at its home was the same commit
before the run and after it. A second run three minutes later took 3 s and made the same
commit. The hub's feed carried the walk, `tools/estate-sync.sh` answered that part 2 was
running — no other landing was in flight for `merge-watch` to hold — and the wall's own
screen showed the band red, `not staged`, inside its three minutes; no unit failed and no
row was red after. Not fired on msa2: a stop or a kill of the real unit, which would page.

What the wall says of such a run was then put right in two more landings, each read back
on the wall's own screen after a run of the real unit (!1718, !1719). The line under a
station is what the station did and how long it took, about 27 characters, so `take` says
only how many systems it built. And the band says a part's own sentence under the walk in
place of a run's reasons, so a run of part 2 ends its sentence with how it ended — taken,
and in which repos the commit was made again; not taken, and why; stopped; crashed. As
first landed, an update refused for a clash would have shown no reason there. A later
part that gives the wall a sentence owes it the same.

## Amendment (2026-11-17): part 2 opens its merge requests and reads their gates — Daniel's calls ([[pi-consolidation]] #41)

The second of part 2's sessions opened by laying out its route in three landings and six
calls, each with a recommendation. Daniel's answers, in his words: *"D1 yes, i will let you
know if context gets too full."*, *"D2 ok as recommended."*, *"D3 as recommended"*, *"D4 as
recommended"*, *"D5 ok as recommended"*, *"D6 ok"*, then *"go"*.

- **The two missing tokens are sealed with no touch of his key** — D2. They are twins of the
  two the old press left: `update-press`, a project access token, Maintainer, `api`, on
  `architecture/wallbee` and on `manamesh/forgebee` — Maintainer because the merge is built
  next and merges with them. The agent mints them over the API as his account. Each goes
  into a sops file of its own, which is a plain encrypt: no YubiKey is asked. Put beside it
  and not taken: the two files the older tokens live in, at three touches, which would also
  have taken forgepi's revoked value out of one of them. Said to him with the call: no touch
  leaves that value where it is, and leaves unproven that his keys open the two new files —
  a token is minted again in a minute, so nothing is recovered from them.
  - Other than he was told, and flagged: he was told the tokens would carry no expiry, as
    manamesh's does. Both GitLabs answer a mint without a date `expires_at is missing`, so
    each carries `2999-12-31`, the date nixci's has carried since 2026-08-19. An expiring
    token is the convention elsewhere; here it is a press that stops one morning on a 401.
- **Between runs the press leaves nothing open on the repos** — D3. It pushes one branch per
  repo, `press/update`, and opens one merge request per run. A run that ends without merging
  closes its merge requests and deletes its branches; a run that was killed cannot, and the
  next start takes over what it finds. Put beside it and not taken: leaving them open, as
  the old press did. The old press merged a green merge request at once, so what it left
  open was red and could not be merged. Until the merge is built every good run of this
  station ends with four green ones, which a hand could merge — squashed, by the projects'
  default — outside the press's own count of what is staged. A red gate stays readable at
  its pipeline's address, which the run's record names.
- **A `main` that moved sends the same run back to `take`** — D4. The update is made again
  on the new tip, built again, pushed again and gated again, by the run itself, three rounds
  at most; then it ends `not staged` by name. `main` is read before the push and at every
  poll of the gates, so a run turns round when `main` moves and not when a gate that can no
  longer count has finished. Put beside it and not taken: the run ending at the first move,
  for a hand to start again. This is what the amendment of 2026-11-14 asks — the same moves
  on the new tip, built again on msa2 before anything merges — done without a hand; the
  rebase on the forge that decision 4 first named stays replaced.
- **A drill project on the forge** — D5: `architecture/press-drill`, private, with a flake
  that builds in a second and a gate whose colour and length a file on its `main` decides.
  The station's sad paths are fired there: a red gate, a `main` that moves under a gate, and
  a merge request for an empty commit — what the first real run of the part opens in all
  four repos, with an update that moves nothing, and what no GitLab of the estate had been
  asked for. The project stays, as the drill the press's README words and for the session
  that builds the merge. Put beside it and not taken: a doctored update against a real repo
  for the red gate, and a real landing in a box repo to move `main`.
- **The real run is a hand's, once the station has landed, without asking again** — D6. It
  opens four merge requests with the real update and waits for the real gates. Said to him
  with it: while it runs every landing through `tools/merge-watch.sh` waits, for as long as
  manamesh's gate takes — 4 to 88 minutes over the old press's last ten merge requests; it
  may end red for a real reason, which is then what the session reports and does not mend;
  it pages nobody unless its unit crashes; and it is started only with four hours to spare
  before part 1's hour, 06:45 UTC, which a part 2 in flight would turn away.
- **Said to him beside the calls, and not asked** — the agent's:
  - a gate's verdict counts only for the commit the run pushed, and a gate is red at its
    first failed job, not when its pipeline's last job has ended;
  - a run in whose gates nothing has run or changed for thirty minutes ends by name, and so
    does one with no verdict after three hours; a GitLab that does not answer is unread and
    waited for, never red. These are the old press's numbers and lessons; none of its code
    is kept;
  - msa2's build lock is given back while a run waits on gates, so the cache builder does
    not wait an hour behind a run that is building nothing;
  - a run still ends `not staged`, now with `gated` beside `taken`, and the wall's menu
    goes on saying `not built yet` of part 2;
  - the hosts' quiet hours stay the merge's session's, which is handed the gates' measured
    lengths;
  - the build holds the roster msa2 renders to the program's own loader, which nothing
    does today: a key the two disagree on would pass the gate and fail the next morning's
    run of part 1;
  - no NetBird change and no new sops recipient; forgebee's project stays on merge commits
    until the merge is built.

The first landing declares the two secrets and changes no program: the roster's second name
for a repo's token comes with the station that reads it.

**What the build of the station settled.** Each is the agent's, within the calls above:

- The station is `gates` in `hosts/msa2/press/stage.py`, and what the press says to a GitLab
  is a file of its own beside it, `gitlab.py`: the few calls, and the one judgment taken
  from their answers. A call ends with what the GitLab said, with `Refused` when it
  answered with an error, or with `Away` when it did not answer — and a caller that got
  `Away` has read nothing. The estate's two GitLabs are spelled by neither file: the module
  reads each repo's off its address and writes the API to ask and the project there into
  the roster, a `press-roster/v6`, beside the file of the token that merges.
- **A gate's verdict is read off the merge request,** and only while its head and its
  pipeline are both at the commit the run pushed. Green is a pipeline that ended `success`;
  red one that ended any other way, or a job that failed while the others run — one that
  may fail and one the runner lost left out; `gone` a merge request that is no longer open.
- **Every run's merge request is its own.** Before a repo's first push whatever is open
  from the press's branch is closed, its pipeline cancelled where it still runs, and the
  branch deleted: that is how the next start takes over what a killed run left, and it
  means no verdict of an earlier run's pipeline is ever read — the same commit pushed again
  gets a pipeline of its own.
- **A pipeline nothing waits for is cancelled.** A run that ends at a red gate, or is
  stopped, leaves the other gates' pipelines running, and `tools/merge-watch.sh` counts a
  running merge-request pipeline as a change in flight: left alone it would hold every
  landing until it had ended.
- **A round is the whole of `take` again.** Every repo is read and every system built once
  more; where a `main` stood that is the same commit and a build that finds everything
  there. A repo whose commit did not change is not pushed again and keeps its verdict. The
  three rounds count every time the update is taken, a move found before the push
  included.
- **A gate whose repo's `main` has moved is not read,** so its red cannot end a run that
  is about to take that repo's commit again. And **with every gate green each `main` is
  read once more** before the update is called gated: the suite's first run of that case
  ended on a read taken before the last verdict.
- **The read before the push has a read's patience** — as many tries, as far apart, as a
  read of a repo — where a read under the gates is one of many and is simply unread.
- **One wait for all of a run's gates,** counted from its first push across every round,
  with the wait for msa2's build lock in a later round cut to what is left of it. The
  module holds the lock's wait, the gates' and an hour for the first builds to the unit's
  six hours, since a run its unit ends is a failed unit, which pages. A stopped run has
  two minutes to close what it opened, and each of its calls six seconds.
- **The record is a `press-stage/v2`:** `gated` beside `taken`, `rounds`, `turned`, and
  per repo what was pushed, its merge request, the pipeline that judged it, its gate and
  whether the run tidied up behind itself. The run's sentence says `gated`, `taken, not
  gated` or `not taken`, with every reason.
- **The roster msa2 renders is loaded where its system is built,** by the program's own
  loader. Read for it that evening: nothing held the two together, so a key the module
  wrote and the loader did not know would have passed the gate and stopped the next
  morning's run of part 1.
- **Not built:** a lock against a hand that merges the press's merge request while a run
  waits on it. The run sees it at its next read and ends; the merge request says whose it
  is; and from its last verdict to its closing are seconds.

**Built and read back, 2026-11-17.** Four landings: the two tokens (!1721), the station
(!1722, on msa2 by 21:45:21Z), three things its drills showed to be said wrongly
(!1724) and the records. What each run did is the press's README, «Proven on msa2
(2026-11-17): part 2 opens its merge requests and reads their gates»; here, what the
decisions above met.

- **The drill project exists and stays:** `architecture/press-drill` on the forge, private.
  Nine runs of the station against it fired an empty commit's merge request and its green
  gate, a red gate, a job that failed while its pipeline still ran, a `main` moved under
  a waiting gate, a killed run taken over by the next start, a stop, a token the forge
  refuses and one missing on the box. Each was read from the forge's own side.
- **What no stand-in could show held on a GitLab:** it opens a merge request for an
  empty commit and makes a pipeline for it; a project's token pushes, opens, reads,
  cancels, closes and deletes; after a push under an open merge request the head and
  its pipeline move to the new commit, and the forge cancels the old head's pipeline
  itself, every gate's jobs being interruptible; and the same commit pushed again in a
  later run gets a pipeline of its own.
- **The real run** opened four merge requests on the four repos and closed them again
  seventy-nine minutes later, with nothing merged and each `main` where it was. Three gates
  were green within three minutes. manamesh's was red after 78, for a fault of the
  update's own that the queue had foretold ([[quartz-51-nested-links]]). So the decision
  that a red gate stops the run with nothing merged was met on the real repos, on its
  first evening.
- **What the run cost was as told:** `estate-sync` warned for its eighty-two minutes, and no
  landing was in flight to be held. Not told beforehand: the wall's *waiting on you*
  counts the press's merge request in manamesh's repo while it is open.
- **Three things were said wrongly, and none changed what a run does:** a run stopped
  at its gates called its update `not taken`; a token missing on the box was called a
  GitLab's refusal; one gate was `1 gates`. Each is mended, with a test its fault turns
  red.

## Amendment (2026-11-18): part 2 merges and closes `main` — Daniel's calls, and what the build of its third station settled ([[pi-consolidation]] #42)

The third of part 2's sessions opened by laying out its route in three landings and seven
calls, each with a recommendation. Daniel's answers, in his words: *"D0 ok - i will let you
know when context reaches ~70%"*, *"D1 ok"*, *"D2 ok"*, *"D3 quiet hours will be removed in
the future. The worst we need to expect is the home internet line dropping at night for a
few minutes - until we get better internet (optic fiber) in february."*, *"D4 as
recommended"*, *"D5 ok as recommended"*, *"D6 ok"*. D3 was put to him once more, three ways
— no refusal, one at the merge alone, both as first proposed — and he took the first; asked
with it whether a task should hold the quiet hours' removal: *"I have opened a new goal for
the quiet hours. It has already landed."* ([[quiet-hours-removed]]).

- **A project's own token closes `main`, and no account that was tried gets past it.**
  This answers decision 4's open point, the item under "Unproven" above, and the question
  the amendment of 2026-11-17 put first. Measured on 2026-11-18 on both GitLabs — the
  forge and msa2's, each `19.5.3-ee` — on a drill project each, with a throwaway token of
  the press's kind (`update-press`, a project access token, Maintainer, `api`):
  - the token adds a rule and removes one (`201`, `204`), takes a merge request out of
    its draft and merges;
  - with `main` closed, a merge is answered `401` for the token and for Daniel's account,
    the project's Owner, and his push to `main` is refused by GitLab's own hook;
  - opened again, the token merges, and `main`'s tip is the commit that was pushed, under
    its own hash — on msa2's GitLab too, where that was unread;
  - a merge of a draft is answered `405` for both accounts.

  So the fallback named in the consequences, a gate job that fails during the freeze, is
  not built. An administrator of a GitLab was not tried.
- **`main` is closed by a covering rule, and is never unprotected** — the agent's, said to
  him beside the calls. The press adds a rule named for the branch with `*` behind it,
  `main*`, with push and merge at `No one`, and only then removes the rule named `main`;
  to open, it puts that rule back and only then removes the covering one. GitLab lets the
  most permissive of the rules that cover a branch decide (its own page; both rules
  standing, the token could still push and merge), so `main` is open with both and closed
  with the covering one alone, and a change that is cut short leaves one of those two.
  Put beside it and not taken: removing `main`'s only rule and adding another, the way
  the amendment of 2026-11-17 knew, which leaves `main` open to every Developer in
  between — and for good when the second call is lost, which is what a line that drops
  for a few minutes makes of it; and a change in place, one call, which GitLab's page
  marks as needing a licence.
- **What an open `main` is is declared, per repo, in the roster** — the agent's, said
  beside the calls: who may push and who may merge, as each GitLab had it that day —
  `architecture/manamesh` takes no push and a Maintainer's merge, the three box repos take
  both from Maintainers. The lift puts back exactly that; a merge is refused beforehand
  where a `main` stands any other way; and the press changes no rule it did not make.
- **The freeze stays at the merge, and the press's merge requests are drafts** — D2.
  Decision 4 stands: closing `main` before the gates would hold all four repos for up to
  three hours and add an opening and a closing around the merge. What the task had asked
  to be weighed — a hand that merges the press's merge request while a run waits, squashed
  by the projects' default — is met by GitLab's own refusal of a draft. The run takes the
  word away right before its own merge, and puts it back when it goes back to its gates.
- **The hosts' quiet hours are not refused** — D3. This replaces decision 1's sentence
  that the press declines to start part 2 when those hours are too near, and Daniel's call
  of 2026-11-17 that the refusal is built with the merge: the quiet hours go
  ([[quiet-hours-removed]], his goal of this day), and a refusal built now would leave
  with them. Until they have gone, a merge whose poke reaches a box between 03:00 and
  06:00 UTC is staged when that box's timer comes round at 06:00, with `main` closed over
  it. Parts 2 and 3 are started from the wall until boot counting (decision 9), so only a
  hand that starts part 2 in the small hours meets it. The station that reads every
  box's stage is told so ([[press-reads-every-box]]'s Log): its wait for the boxes
  outlasts that gap, or the quiet hours go first.
- **One line of the roster keeps a start by hand from merging** — D4. `through` is the
  station a run stops after, `gates` or `merge`. msa2's roster says `gates` until the part
  has run whole; a drill's says `merge`; the program refuses any other word where msa2's
  system is built. The first real run of the part moves that line ([[press-stage]]).
  This answers what the amendment of 2026-11-17 left under "not decided here".
- **The repos merge in the press's order, and the first merge is the point of no return**
  — D5. The order is that of the boxes, so the estate's own repo first: its `main` moves
  most, and a merge its GitLab refuses there is refused while nothing is merged anywhere,
  which costs another round or ends the run with the repos as they were. Each repo's
  `main` is closed on its GitLab right after its own merge. From the first merge on,
  whatever stands in the way is a hold: the run ends `held`, `main` stays closed, and the
  press's entry names where, why and the command that lifts it. Put beside it and not
  proposed: a run that takes the remaining repos again by itself.
- **A twin drill project on msa2's GitLab** — D6: `architecture/press-drill` there, the
  forge's files, private, gated by nixci's runner on that GitLab; it stays.
- **The proof the Quartz session left open** — D1, and Daniel's *"The proove will be with
  a pi consolidation session, not here."* A run of part 1 by hand at 19:30:36Z prepared an
  update of 20 moves, 2 held, which leaves Quartz where `60eb8c17` put it; part 2, started
  at 19:33:34Z with the code msa2 then ran, took it and ended gated at 19:50:32Z — four
  gates green, nixci's and forgebee's in 49 s, wallbee's in 47 s, manamesh's in 16 min 45 s
  — with its four merge requests closed and each `main` unmoved. The morning's prepared
  update could not have been the one: it moved Quartz, which that landing had since moved
  by hand, and `take` refuses an update whose change a landing already made.

**What the build of the station settled.** Each is the agent's, within the calls above:

- **Everything a wait cannot change is read in every repo before anything is merged:**
  that each project merges fast-forward, how each `main` stands on its GitLab, that each
  merge request, out of its draft, is one its GitLab would merge — by GitLab's own word,
  asked again while it is still checking — and one the token that merges may merge, a
  second word of GitLab's (below, "Built and read back"), and that each `main` still
  stands where the run read it.
- **`main` is closed in the press's entry before the first merge is sent,** and opened
  there again only when the run knows that nothing merged. For as long as a run has it
  closed there, an ending that is not the station's own — a stop, a crash — is a hold
  too: what a run could not say is not taken for "nothing".
- **A repo's `main` is closed on its GitLab before its tip is read back** at the repo's
  home, so the tip that is read is the one a box stages. One that is not the merged
  commit — a landing got in beside the merge — is a hold, by name.
- **A GitLab that does not answer is waited for, fifteen minutes in all across the
  station**, and read before anything is sent again: a merge whose answer was lost may
  have landed. A merge request whose merge was sent and never answered for is left alone,
  and the hold says so. The run's ceiling holds the gates' three hours, these fifteen
  minutes and forty-five for the first round's builds, where it held an hour for them.
- **A hold fails part 2's unit,** so `hosts_msa2` is red for as long as it stands; a lift
  that went through clears it. The press writes no page of its own yet.
- **The lift is a command, `manamesh-press lift`,** on root's PATH on msa2 — the line the
  design sitting's stills drew. It opens `main` on every repo's GitLab and then in the
  entry, takes a hold away, undoes no merge, leaves a repo whose rules the press did not
  make as it is and then says nothing is lifted, and does not run beside a part.
- **The record is a `press-stage/v3`** — `merged`, `closed`, `through` and `entry` beside
  `taken` and `gated`, and per repo how its merge and its `main` stand — and the roster a
  `press-roster/v7`. A run that merged everything still ends `not staged`: reading every
  box's stage is the next station.
- **forgebee's project merges fast-forward since 2026-11-18 20:25 UTC** (Daniel,
  2026-11-14, for the session that builds the merge), read back from msa2's GitLab. A
  landing by hand there now needs its branch on `main`'s tip, as nixci's and wallbee's do.

**Other than he was told, each flagged to him:**

- The plan said both GitLabs run without a licence. That is unread: both answer the
  licence question `403` to his account, and the line in [[press-merges-and-closes]]'s Log
  of 2026-11-17 that the forge's read "names no plan" was most likely the same refusal,
  read through a filter that printed empty fields. A change of a rule in place, which
  GitLab's page marks as licensed, went through on the forge's drill project. The press
  builds on neither: only on calls the page gives every tier.
- The twin drill project is `architecture/press-drill` on msa2's GitLab, where he was
  told `manamesh/press-drill`. His account is no member of the `manamesh` group there —
  `root` owns it — and making it there would have been an agent granting access.
- The lift was announced as a unit started by hand. It is a command: a hand that lifts
  reads what it did where it typed it, and its exit.
- The session's route had the quiet hours' refusal in its first landing. It is not built
  (D3).
- The session was laid out in three landings and took four: the third asks GitLab whether
  a token may merge, which the hold's drill had shown missing.
- A lift with nothing closed was run on msa2 against the four real repos, and was not put
  to him first: it reads their rules with their own tokens, and changed none.

**Not seen, each the first real run's to show** ([[press-stage]]): the estate's own four
tokens merging and closing — they have opened and read merge requests, and read their
projects' rules for a lift that found every `main` open, and never merged or changed a
rule; the forge's push mirror of `architecture/manamesh` carrying `main` while the
covering rule alone protects it — msa2's mirror watch is its failure signal; an
administrator of a GitLab against `No one`; and a hold on the real wall.

**Built and read back, 2026-11-18.** Four landings: the station (!1731, `7b450b34`, on
msa2 by 20:59:33Z), what a reading showed (!1732, `417b2dba`, on msa2 by 21:31:49Z), what
the hold's drill showed (!1733, `fd3f92bf`, on msa2 by 22:00:07Z) and the records. What
each run did is the press's README, «Proven on msa2 (2026-11-18): part 2 merges and
closes main»; here, what the decisions above met.

- **The exit was met by the program, on both GitLabs.** On each drill project the commit
  a run pushed became `main`'s tip under its own hash, with no merge commit and no
  squash; `main` was closed by the covering rule alone; Daniel's own merge into it was
  answered `401` and his push refused; and the lift opened both again. A run that had
  merged left the next start refused until that lift.
- **What no stand-in could show held on a GitLab:** of two rules that cover one branch
  the more permissive decides; `No one` holds for a project's Owner; a commit merged
  fast-forward keeps its hash, on msa2's GitLab as on the forge; a draft is not merged.
- **A failure after the first merge was a hold, and a first merge refused was none**
  (D5): with the twin on a token that may not merge, the forge's project merged and
  closed, the run ended `held` with its unit failed, a start was refused with the hold's
  reason, and the lift took the hold away; with the twin first, nothing merged and `main`
  was open again in the entry.
- **That hold showed the station asked too little, and the third landing asks more.** A
  merge request its GitLab calls `mergeable` says nothing of who may merge it: GitLab
  called the twin's so and answered the merge of a token without the right `401`, after
  the forge's project had merged. It says of the asking token whether it may merge
  (`user.can_merge`), and the station now reads that for every repo before `main` is
  closed in the entry: a token that may not merge ends the run by name with nothing
  merged anywhere, and a GitLab that does not say is no answer. The record keeps the
  word per repo, `may_merge`, so the first real run shows what each of the estate's four
  tokens was told before its merge. Drilled on msa2 with the same roster that had held.
- **The four real repos were read and not changed.** A lift with nothing closed read each
  real project's rules with its own token and found each `main` open as the roster
  declares it. So the roster's `open` is the rules as they stand, and the four tokens may
  read them.
- **A reading found what the drills then fired:** a token its GitLab stops taking between
  the merge's checks and a merge was let through as a fault, and such a run would have
  ended `crashed` — with its hold, where nothing had merged too. It is a refusal by name
  now: the station's ending before the first merge, a hold after it. Drilled on msa2
  with a loop that swaps the twin's token the moment the record says the entry is
  closed — the one hold a drill can still bring about on a GitLab.
- **Two things in the drill's recipe were wrong, and none in the station:** the twin's
  box asked for a view of its own, which left part 1 `not prepared`, and the hold was to
  come from a token revoked by hand in the seconds before the merge.
- **The proof Quartz had left open is in:** an update prepared after the Quartz landing
  passed all four real gates, manamesh's in 16 min 45 s, with nothing merged.

## Amendment (2026-11-20): a box in a repo of its own says which apply failed — Daniel's calls, and what the build settled ([[pi-consolidation]] #47)

The sitting laid out part 2's last station, the read of every box's stage, with six calls. One of
them was what a box can say of a stage that failed. msa2, nas and kopia quarantine a commit they
cannot apply, and the press's lane prints it. nixci, forgebee and wallbee try the same commit again
at every tick and leave no word: the press would have found out only when its wait ran out. The
agent recommended leaving that and opening a task. Daniel took the other way — *"D3 I think building
the receipt now is the better option -> accepting the split."* — and put it ahead of the station:
*"Lets first decide if this session should not be the receipt instead, which is my preferrence"*.
Shown the receipt as a session of its own, with four calls and a recommendation each: *"1-4 all as
recommended, pages are not an issue."*

- **The receipt is one file and a statement** — the first call. `failed`, beside `staged` and
  `applied` in the box's state folder, holds one line: the commit whose apply did not go through,
  whether it was a stage or a switch, how many applies of that commit in a row have failed, when
  the last one ended, and how the unit ended, in systemd's own words. It is written when the unit
  ends, however it ends, and the next apply that goes through takes it away. Nothing else about the
  box changes: it tries again at every tick as before, and nothing is quarantined or rolled back.
  The count is there because a download that breaks can fail one tick and pass the next.
- **forgebee and wallbee take the press's lane in the landing that moves their pin** — the second
  call, against the pin alone with the receipt read on the box by hand. So the lane is on all five
  boxes msa2 asks, and what [[press-reads-every-box]] keeps of it is nas's and kopia's move from
  manamesh's own copy to estate-lib's.
- **The proof on a real box is a landing that wallbee's gate passes and the box cannot build, and
  its revert, in one sitting** — the third call, with one page and one resolve. The three box repos'
  gates evaluate the system and do not build it, so such a landing is no trick played on a gate. A
  stage that fails and forgebee's hook that refuses are fired in estate-lib's gate and on no box.
- **wallbee first, then forgebee, nixci last**, each read back before the next — the fourth call.
  The change is in the unit by which these boxes take their own fixes, and every gate runs on
  nixci.

What the build settled, the agent's, each in estate-lib's `self-update.nix`:

- **The tick says what it is about to apply before the hook.** It writes `trying` — the commit, and
  `stage` or `switch` — ahead of the box's own hook, so the refusal of forgebee's GitLab guard is an
  apply that failed. It takes the word back where an apply has gone through: a stage recorded, or
  main's tip applied.
- **The unit's stop step makes the receipt, and decides nothing by how the unit ended.** A `trying`
  that is still there when the unit ends is an apply that did not go through, whatever the tick's
  exit said; systemd's three words for the ending are written down as they come. A line at the
  script's end or a trap would not run for a tick that was killed.
- **A tick that ended before any apply changes no receipt.** A source that is away or a state file
  that cannot be read leaves no `trying`; the unit is failed, and the box's own row says so. So the
  receipt names failed applies and nothing else.
- **The count is of one commit.** It goes on for the commit the receipt names and starts again for
  any other. A count that is no number starts again at 1.
- **The lane prints it as one more line**, `failed=`, absent as empty and unreadable as `unread`.
  nas and kopia print no such line until they take estate-lib's lane.

Measured on 2026-11-20, times in UTC:

- systemd 260.5, a throwaway unit on an admin station: after a reload under a running oneshot, the
  stop step that runs is the new definition's. Seen again on each box: the landing that brought
  the step ran it right after the old tick's text, silent, exit 0.
- estate-lib's suites fire each branch on stubs, and each of the receipt's fourteen rules was
  broken once on purpose on msa2 and turned a test red.
- wallbee took its pin and the lane 7 s after the merge; a switch to it reloaded dbus and restarted
  polkit, and the wall's session was not touched. msa2 read `applied` through the new lane 21 s
  after the merge.
- The drill merged at 09:15:08. wallbee's switch failed at its build at 09:15:17 with nothing
  activated, the receipt read `c5e1f17… switch 1 2026-11-20T09:15:18Z exit-code/exited/1`, and
  msa2 read it through the lane one second later. A second tick, started by hand, made it
  `switch 2`. `hosts_wallbee` was red from 09:15:42 to 09:20:23. The revert was applied at
  09:17:17 and took the receipt with it.
- forgebee took its pin and the lane 5 s after the merge, the guard passing, and the forge's pod
  was not restarted; msa2 read its lane 6 s after the merge.
- nixci, which has no poke, took its pin at its next tick, 09:29, eight and a half minutes after the
  merge, in 17 s; the runner was not restarted. Its lane, which had printed no such line, printed
  `failed=` from then on.

Not seen: a stage that fails, a hook that refuses and a tick that systemd kills, on a real box — the
suite hands the stop step each of those endings — and the receipt on forgebee and nixci, which carry
the mechanism by their pin and have had no apply fail since.

Not decided here: what the press does with a receipt — whether it holds a box at the first failed
try of the update's commit or at the second. That is [[press-reads-every-box]]'s to put to Daniel.
His other calls of that sitting, on what counts as staged, on how long the press waits, on the lift
and on the two reboots, are that station's to build and are in the goal's Briefing until then.

## Amendment (2026-11-21): part 2 reads every box's stage — Daniel's calls, and what the build of its last station settled ([[pi-consolidation]] #43)

Part 2's product is the update merged in the four repos and every box staged on it. Its last
station is the second half: after the merge each box builds its own system and sets it for its
next boot, by itself, and msa2 reads that it did. The station was laid out on 2026-11-20 with
six calls, of which Daniel took four for it that day, *"D1 As recommended"*, *"D2 As
recommended"*, *"D4 as recommended"* and *"D5 as recommended, any time is ok."*, and one more
after the receipt's session, *"the second it is."* Laid out again on 2026-11-21 as the session
that builds it, with six more: *"D0 ok all in one i tell you if context gets full"*, *"D1 ok as
recommended"*, *"D2 as recommended"*, *"D3 as recommended (open main, drop stage and so on)"*,
*"D4 as recommended"*, *"D5 ok as recommended"*.

His calls:

- **A box counts as staged when the system it boots next is the one msa2 built and the box
  itself names the update's commit** — as staged, or as applied with that system booted. The
  second is what a box does that the update changes nothing on: msa2, nas and kopia stamp no
  commit into their system, and a box of theirs that still runs what it booted records such a
  landing applied and stages nothing. The record says which. Put beside it and not taken:
  making those three stage at every press.
- **The wait ends at once on a failure with a name**: a box that quarantined the commit; the
  estate's own gate on `main` gone red, so that its boxes are never handed the merge; a box
  that staged the commit with another system than msa2 built; and, added on 2026-11-21, a box
  that took the commit live with no reboot — it names the commit as applied and booted
  another system. A lane that does not answer is unread and waited for.
- **Otherwise one ceiling, five hours from the merge**, ends it, and every box that has not
  staged by then is where the press holds. Put beside it and not taken: three hours with the
  hosts' quiet hours counted out.
- **The press holds a box at its second failed try of the update's commit, not its first.**
  nixci, forgebee and wallbee try a commit again at every tick and leave a receipt with a
  count (the amendment of 2026-11-20). One failed try is waited on, since a download that
  broke passes at the next tick; the second ends the wait by name, fifteen to thirty minutes
  behind the first.
- **Part 2's unit lives for eleven hours.** He had been told «about nine» on 2026-11-20; the
  sum of the waits it must hold is eleven — two hours for msa2's build lock, 45 minutes of
  builds, three hours of gates, 15 minutes at the merge and five hours for the boxes.
- **With an update staged and no hold, the lift reads the six boxes first.** It marks the
  update live and opens `main` when each has booted what it staged, and otherwise names the
  boxes and opens nothing. A hold is lifted as before. A read-only command beside it says
  what every box booted, staged and applied.
- **`--anyway` opens `main` and marks nothing live.** With a box that has not booted the
  update, the lift told so opens `main`, takes the stage out of the press's entry and names
  the boxes; the days since the estate last took an update go on counting. Put beside it and
  not taken: marking the update live anyway.
- **forgebee and wallbee stage and boot once in this session**, their reboots sent through
  the lane's own word from msa2, wallbee first, both plain; forgebee's own reboot unit, which
  stops the forge first, stays part 3's. The session's closing proof is one real run to the
  gates and drills with throwaway tokens: msa2's roster keeps a run at its gates, and the
  station reading six real boxes after a real merge is the part's first real run
  ([[press-stage]]).

What the build settled, the agent's:

- **The lane is one command per box, made where the roster is rendered.** For the five boxes
  msa2 reaches it is ssh onto the lane's user at the address msa2 pins that box's host key
  for, so no address is typed and none is dialled without a pinned key; the build refuses a
  box with no such pin. For msa2 itself it is the lane's own status script, started with no
  login: estate-lib's module is imported there and not enabled, so msa2 gets no lane's user.
  All six answer in one format, and the program names no box, no address and no key.
- **nas and kopia answer through estate-lib's lane** since this session's first landing, as
  the amendment of 2026-11-17 foresaw; manamesh's own copy is deleted. A state file a box
  cannot read says `unread` on all five, never empty.
- **The estate's own gate on `main` is read by commit and branch**: the newest pipeline
  GitLab made for the merged commit on `main`, red at its first failed job as a merge
  request's gate is. Which repos are so is one word of the roster, true of manamesh alone.
  A gate that could not be read — its GitLab away, or unwilling — is unread, and the boxes
  are asked all the same: the lane is the truth, the gate only a failure heard earlier.
- **Every failure a pass found is named**, not the first alone, and the hold names the boxes
  — or the gate. A box that was not read to its end when the press held waits again on the
  wall; what it stages by itself from then on stays staged.
- **A staged update is named three ways in the press's entry**: the run that prepared it,
  which is an update's name; since when; and the run of part 2 that staged it, whose record
  holds each box's commit and system. The lift and part 3 hold the boxes to that record. An
  entry that will not take it is a hold: an estate that is staged while nothing says so is
  not left behind.
- **A run ends its own builds six hours after its start.** The unit's ceiling no longer
  bounds how long msa2's build lock is held, and the cache builder waits seven hours for
  it; so the program ends the build in flight and starts none after it, and the update is
  then not taken, by name. The lock's three numbers keep their order for both parts.
- **The lift holds a box to "booted", not to "rebooted since".** A box has booted the update
  when the system it booted is msa2's and it names the commit, as applied or still as
  staged. A box the update changed nothing on has that from the start. Part 3 reboots every
  box whatever it runs, and reads the boot id for it; the lift does not.

Not decided here: what part 3 does with a hold while an update is staged — the lift leaves
`staged` as it is under a hold, and part 3 is the first that can leave one there
([[press-backup-and-reboot]]); and whether the press writes a page of its own for a hold,
which is still `hosts_msa2`'s red and nothing else ([[press-stage]]).

What the proof settled, the same day — the agent's, but for the first, which answers a
question of Daniel's:

- **The read-only command tells a stage from a live switch.** A box whose next boot is
  another system than it booted either staged that system or switched to it live since its
  boot. The command had one phrase for both, `boots … next`, and Daniel read a stage where
  there was none — *"so that manual reboot must have applied the stage?"*, of wallbee,
  which he had moved on the wall that morning. It says `staged … a reboot takes it live`
  of the first and `switched live to … since` of the second.
- **A box's word is taken before its gate's.** The station does not wait for a repo's own
  gate on `main` before it believes a box of that repo: such a box is handed the commit by
  the gate's last job, so its `staged` means the gate passed, and a red gate is the same
  failure heard earlier. A drill's lane that said `staged` at once ended a run `staged`
  before the gate had run.
- **Each failed try that is waited on is said once in the journal.** And with `main`
  closed and neither a hold nor a stage named, the command holds the boxes to the update
  of the run that closed it — one still waiting for its boxes, one that ended at the
  merge, or one that died there — where it had said that nothing held the press.
- **By hand the marker needs a merge that is not squashed.** Every repo of the estate
  squashes by default, and a squash commit carries the merge request's title alone: the
  first landing meant to stage wallbee lost its marker so, and the box switched live. The
  press turns its own merge requests' squash off. Whether the box repos should stop
  squashing by default is not decided here.
- **A landing that moves what the day's update moves costs that update.** The session's
  first landing moved manamesh's pin of estate-lib, which the morning's update moved too,
  and part 2 refused that update by name within a second. Part 1 by hand prepared a new
  one.

Measured: the drills, the two boxes' first stage and boot and the real run are in the
press's README, «Proven on msa2 (2026-11-21)»; the two reboots' windows in
`docs/runbook-reboot-round.md`. Other than Daniel was told that day: two throwaway tokens
were minted for the drills, not three; the wall and Gatus were away 52 seconds under
wallbee's reboot, not about three minutes; the forge's row pages at three missed probes
two minutes apart, which a forge away for four to six minutes can reach, not one «away
past six» — forgebee's reboot missed two; and the real run to the gates took 35 minutes,
not about twenty, since manamesh's gate builds its checks under the update's nixpkgs —
and it was four runs before one ended gated: one red for the update's own move of
Quartz, two for the gate's own sake after that head had landed in `main`, and the
fourth green.

## Amendment (2026-11-21): part 1 takes a hand's holds — Daniel's calls, and what the build settled ([[pi-consolidation]] #44)

Decision 10 proves the first run in steps — an empty landing, then what moved during the
wait with GitLab held, then GitLab's hop — and decision 11 names what that lacks: part 1
moved whatever it found, and GitLab's picker held only on what it could not read. Laid out
on 2026-11-21 with six calls and a recommendation each, Daniel took five as they stood —
*"D0 44 alone"*, *"D1 as recommended"*, *"D2 yes as recommended"*, *"D4 ok"*, *"D5 ok"* —
and asked the sixth back: *"D3 I fail to understand your nixci point? There is no gitlab on
nixci, only the runner."* Told that the rules pick GitLab's version and the runners' as a
pair, so that the one open point is what nixci's runner does while a hand holds GitLab —
stay put too, or keep taking the patches of the minor GitLab stands on — he chose the
first: *"a"*.

His calls:

- **A hold is a line of the press's roster, with its reason**: `holds` in
  `hosts/msa2/press/roster.nix`, `update` and `gitlab`, each `null` or the reason. A merge
  of the line is the whole change, every run reads it while it stands, and a hold without
  a reason fails the build. Put beside it and not taken: a flag on one run by hand, which
  the next morning's run would prepare over.
- **A held update asks nobody.** No input's tip, no registry, no GitHub: the run makes an
  empty commit with the stage marker in each repo, builds the six systems and ends
  `prepared` — an update that moves nothing, for part 2 to take. Put beside it and not
  taken: a dry look at what would move, at about twenty of GitHub's sixty requests an hour
  on every morning the hold stands.
- **GitLab held is GitLab whole, as the rules hold it today**: both instances, msa2's
  runner image and nixci's runner stay where they are, and everything else moves. Put
  beside it and not taken: nixci's runner still taking the patches of the minor GitLab
  stands on, which is what the rules do on a day GitLab has nothing newer. That needs
  where GitLab stands, the forge's version with it, which the press cannot read until
  [[forgebee-in-the-press]]. Read that day: both GitLabs and nixci's runner on 19.5.3, the
  newest 19.5 runner published, so the two would have given the same.
- **A hold reds nothing and pages nobody**, as a subject a rule holds does not (the
  amendment of 2026-11-16 on the pins). GitLab's hold stays a count on the wall. A held
  update is said there in place of `nothing to move`: `held by hand` on the chip, `moves
  nothing, held by hand` in the menu.
- **The held update is proven by a drill, and GitLab's hold is landed and left standing**
  until the first run's GitLab step. The held update's own first landing is the first step
  of part 2's first real run ([[press-stage]]). Without a hold that stands, the first
  morning after the press can read the forge's pin would prepare GitLab's hop.

What the build settled, the agent's:

- **The pins' program keeps GitLab's hold, in the picker's place.** The old press's file
  is still not edited. `pins.py` is told of the hold in its plan and puts itself in the
  place of the rules' `resolve_gitlab` — a sixth stand-in, and the one that is there only
  while a hand asks for it. It leaves the rules the two words their own hold leaves, so
  their summary, their titles and `nixci_runner_write` read a hold as they always did,
  and nothing is asked for GitLab.
- **A held update's commit is the commit of a morning with nothing new.** The same `main`
  gives the same commit and the same systems with the hold and without it: the hold is in
  the run's record, `holds`, and never in a commit. Part 2 is unchanged and takes a held
  update as it takes any other.
- **The hold asks nobody; it mends nothing.** An input its flake pins stays `pinned`
  under it, and a lock on `main` that cannot be read still leaves its repo without a
  commit and the run not prepared.
- **A held update is no memory for the images.** It decided no pin, so its commits hold
  `main`'s recipes, and a run that remembered them would download every image that moved
  once more. The run after a hold remembers the newest prepared update whose pins were
  decided. Not laid out to Daniel beforehand.
- **A hold that stands has no alarm of its own.** It is in every run's record, and the
  wall's chip turns yellow after seven days without an update as it does for any reason.

A record is a `press-prepared/v8`, the roster a `press-roster/v9` and the pins' plan a
`press-pins-plan/v3`.

Built in three landings, each read back before the next: the two holds, both `null`; the
wall's word for a held update, which the press's entry carries as
`stands.prepared.by_hand`; and GitLab's hold on, with the reason Daniel was offered and
did not reword — *"GitLab's hop is a step of its own in the rebuilt press's first run
(ADR-0102, decision 10)"*. Measured that day, each in the press's README, «Proven on msa2
(2026-11-21): what a hand holds back»: an update held on a copy of the press's state was
prepared in 73 s while 24 subjects waited, asked GitHub nothing, and built for nas, kopia
and msa2 the very systems those boxes ran; GitLab held by a hand left every other subject
as the run before it had it and asked nothing for GitLab; the run after a held one
remembered the update before it; and a hold without a reason failed msa2's build by
name. And with GitLab's hold landed, a run of the real unit (run `20261121T190742Z`) said
of GitLab and of nixci's runner that a hand holds them, with that reason, asked nothing
for GitLab and left every other subject as the run with both holds off had it.

Other than Daniel was told that day: the session took four landings where three were laid
out, the fourth for its records, since a hold that stands can be read back only after the
landing that sets it; and on the wall as it stood a held update reads `13d` with `held by
hand` in the tile's note, not as the tile's reading — the estate had last gone live
thirteen days before, and a tile that has aged says its age first. The stills he was
shown before the wall's landing were of a tile that had not aged; he was shown the aged
one after it. Found beside the work and not mended: a stop sent to a run of the press can
be lost ([[press-stop-lost-in-finalizer]]).

## Amendment (2026-11-21): the wall starts part 2 — on the update its row shows, where the roster lets it walk whole ([[pi-consolidation]] #16)

The part's first real run, laid out to Daniel that evening as a build tonight and a run the
next day, was taken tonight instead, at his word — *"We will do it today."* — with seven
calls, each his:

- **The wall's second row starts part 2, and only where the roster lets a run walk the part
  whole** — the agent's proposal, *"D2 ok"*. Part 2's answer to the wall is its own check,
  then the roster's `through`: anything but `stage` is a row that says `the roster stops part
  2 at its gates, so the wall does not start it` and takes no tap. A hand's start on msa2 is
  not held to it, which is what the line was for. After the first real run the line goes
  back to `gates` until part 3 is built, so the wall never offers to stage a real update that
  only a hand's reboot round could take live; against leaving `stage`, on his *"Im the only
  one pressing. in prose is enough."* of 2026-11-10.
- **The start names the update the row showed**, as decided on 2026-11-15: the row names it
  by the run that prepared it, the first tap arms the row with that name, and the second
  posts `/api/press/2/start/<run>`. update-control asks `press-feed --answer 2 <run>`, starts
  `manamesh-press-stage@<run>` only when the answer would start that very update, and treats
  a live answer for another update as no answer. The module hands every program of the press
  the roster's `through` as `PRESS_THROUGH`, resolved once where the roster is read.
- **The update that moves nothing is held for minutes, not for the run** — the agent's
  proposal for a run tonight, *"D1 as recommended"*: the landing that builds the row sets
  the roster's `update` hold; a run of part 1 by hand prepares the empty update; the next
  landing takes the hold out with `through` set to `stage`; then part 2 takes that update
  from the wall. No landing has to beat part 1's 06:45 UTC run after the reboot round, and
  a night cut short leaves no hold standing over a morning that [[press-first-week-read]]
  reads. The price: part 2 takes the update made again on a `main` that moved, and not part
  1's own commit.
- **Daniel presses** the second row at the wall (*"D3 I can press yes"*); **the agent runs
  the reboot round** in the runbook's order with him there — msa2's services stopped, kopia,
  nas and msa2 by `manamesh-safe-stop reboot`, then nixci, wallbee and forgebee through the
  press's lane, the forge read before nixci's and forgebee's (*"D4 ok"*); a gate that is red
  with every check passed ([[gate-skips-check-msa2-holds]]) is met as on 2026-11-21, its
  result deleted from msa2's store and the part started again (*"D5 yes"*); he pauses the
  other sessions when told (*"D6 ok"*); and a page of the press's own for a hold is not
  built for an attended run (*"D7 no issue"*), its own task at the close.

Read back that night, each in the press's README, «Proven on msa2 (2026-11-21): part 2's first
real run»: the first landing's gate was red once, at `checks.hub-invariants`, which holds the
hub's route word for word and had not been moved with it; the hold stood twenty minutes, over no
morning; Daniel's two taps started part 2 on the update the row showed, which ended `staged` in
7 min 42 s — four repos merged as the gated commits and closed by the estate's own tokens, six
boxes staged on msa2's systems — and the round by hand and the lift took it live. The forge's
mirror carried `main` while `main*` alone protected it. Found after the lift and not built:
part 2's check does not refuse an update that is live already, so the wall's row offered the
same update again until `through` went back to `gates` ([[press-refuses-live-update]], a session
ahead of #17, Daniel's *"yes we can open these as seperate tasks."*). Raised by Daniel during
the run and opened as a task: the boxes in repos of their own stage while manamesh's gate may
still run on nixci — his direction, *"wait for the main gate, then have the 3 boxes stage their
own closures"* ([[own-repo-boxes-stage-after-main-gate]]); and the press's own page for a hold,
his D7 ([[press-hold-page]]).

## Amendment (2026-11-22): a gate builds every check itself — `nix flake check` counted a check passed when a cache offered its result ([[nixci-improvements]] #4)

Decision 2 says a gate's verdict never rests on a build of msa2's, because a job trusts
cache.nixos.org's key alone. That did not hold for `nix flake check`, which every gate runs: since
nix 2.32 (NixOS/nix#13574) it builds only the checks it finds missing, and it asks the caches
without checking a signature — the same planning the amendment of 2026-11-15 met in a dry run.
msa2's cache offers whatever msa2 has built, so a check built there first counted as passed in a
gate that never ran it. manamesh's gate turned red over it: its last step keeps each check's result
and refused to keep one its store did not hold (pipeline 5285, 2026-11-21,
[[gate-skips-check-msa2-holds]]). The other gates keep nothing, and passed.

- **manamesh's gate builds every check.** Its `flake-check` runs with `--print-out-paths`, which
  makes nix 2.35 build every check: a result msa2 built is refused for its key and built on nixci
  (`ci/forge-gate.yml`). Deleting such a result from msa2's store by hand, the way through on
  2026-11-21 (that day's amendment, D5), is no longer needed there.
- **The other gates followed the same day.** estate-lib's, forgebee's, wallbee's and probepi's on
  nixci, and nixci's own on msa2, ran the gate image's nix 2.34, which has no such flag; each runs
  its flake check on its own repo's `nixVersions.latest` with `--print-out-paths` since then
  (ADR-0070's amendment of 2026-11-22, [[gates-build-every-check]]). nixci's own gate, on an empty
  store each run, had passed its runner pin and its restart check on msa2's builds in every run
  since 2026-11-14.
- **No trust changes.** Every gate still trusts cache.nixos.org's key alone; what changes is what
  nix builds, not what it accepts. `docs/runbook-nixcache.md` says how a gate takes from the cache.

## Amendment (2026-11-22): part 3 is built along its walk — Daniel's calls on its proof and on a hold while an update is staged, and nothing that boot counting brings is built ([[pi-consolidation]] #52)

Part 3 was one session in the build's plan, #17. A sitting that built nothing laid it out, as part
2's was laid out on 2026-11-17. Daniel was shown seven build sessions along the part's walk with
five calls and a recommendation each, and answered: *"D0 52."*, *"D1 7"*, *"D3 B"*, *"D4 split"*, and,
once told that D2 had come through empty, *"D2 as recommended"*. With them he gave an input of his
own — *"26.11 comes out in 8 days and has bootcounting. lets not build something ourselves that will
come from upstream anyhow."* — which the agent read back to him in four points, and he answered
*"go"*.

- **Part 3 is built along its walk, in seven sessions, and its first real run is an eighth.** The
  part's start and the services' stop ([[press-stops-the-services]], #53); its snapshots
  ([[press-takes-its-snapshots]], #54); nas and kopia rebooted through their safe stop
  ([[press-reboots-nas-and-kopia]], with [[reboot-trigger-safe-stop]], #55); msa2's own reboot, the
  part carrying on after msa2's boot and waiting for the estate to turn green
  ([[press-carries-on-after-msa2]], #56); a box that does not boot what it staged holding the part
  ([[press-holds-at-a-box]], #57); forgebee's own unit, which stops the forge and takes its snapshot
  before the box goes down ([[forgebee-in-the-press]], #58); then nixci, wallbee and forgebee in
  their turn, and `main`'s opening ([[press-boxes-after-msa2]], #59). The part's first real run, from
  the wall, is [[press-backup-and-reboot]] (#17). Put beside it and not taken: three larger sessions.
  The stations stay provisional in `hosts/msa2/press/walk.py`.
- **Each build session proves its stations on the live estate** — D2. A run started by hand that
  needs no staged update — a box is rebooted onto what it runs — stops right after the session's own
  station: a staged update closes `main`, which each session's own landing needs. Said to him with
  it: about a minute of services down for the first, up to a quarter of an hour for a whole walk;
  each run pages as a press does, since Gatus mutes only 03:00–07:00, and quieting that stays
  [[press-intended-downtime-quiet]], which he set at later; each session says its cost before
  anything goes down, clear of 03:00–06:00 UTC and of 06:45. Put beside it and not taken: the
  press's suites and VM tests alone, the first live walk at #17.
- **A hold in part 3 is lifted as any hold is, and part 3 then walks again from its start** — D3,
  B. The lift opens `main`, takes the hold away and leaves the stage; the third row offers the same
  update again while every box still names it, and part 3 runs whole once more — the services'
  stop, the snapshots and every box. A landing after the lift stages again on top of the update, and
  part 3 then refuses. The consequence above, that a held press keeps `main` closed and lifting the
  hold opens it, holds for part 3 as written. Put beside it and not taken: a hold that pauses the
  part, the stage and `main` held through the lift and the part going on from the box that held,
  `--anyway` giving the update up — the agent's recommendation; and a hold that ends the update, the
  next press starting at part 1.
- **What boot counting brings is not built here** — his input. 26.11 adds it to systemd-boot
  (`boot.loader.systemd-boot.bootCounting`: a new entry gets three tries, a boot that reaches
  `boot-complete.target` is marked good, an entry with none left is skipped for an older
  generation), due 2026-11-30. It reaches a box only once the press has taken 26.11 live there, so
  part 3's first runs go without it. The agent's reading, answered with his go:
  - no fall-back of the estate's own, built or simulated. Part 3 holds by name at a box that does not
    come back or comes back on another system than it was to boot — the press's own reaction, which no
    upstream gives — and that path is fired by pointing the box's loader at its older generation by
    hand, with no code of the estate's;
  - the fall-back fired on purpose leaves part 3's first real run for [[boot-counting]], after 26.11:
    a deliberately bad generation on nas, taken through part 3, falls back by itself while the press
    holds;
  - nixci's own one try at a new kernel, which its lane's `reboot` runs, retires with 26.11, as its
    header says, and part 3 builds nothing around it;
  - part 3 judges no boot's health of its own beyond the system it booted, a new boot id and its pool;
    once boot counting is on, the box's own blessing of its boot is the verdict to read.
- **[[forgebee-in-the-press]] is split** — D4. It keeps forgebee's own reboot (decisions 5 and 6),
  #58, built in forgebee's repo. Reading and moving the forge's GitLab where forgebee's repo keeps it,
  for x86_64, is a task of its own ([[press-reads-forge-pin]], #60), after the rules' own file (#33),
  since the old press's file is not edited until then, and before the first run (#13), whose last
  step is GitLab's hop.
- **Not decided here:** each session's route; the part's unit, the names of its commands and how a
  run by hand is told where to stop; how near the hosts' quiet hours is too near for part 3; and what
  the wall says across wallbee's own reboot, which #59 designs with a still for him.

Nothing is built, and no box and no repo but this one was touched.

## Amendment (2026-11-22): the press pages a hold — once, by name, from its reporter ([[pi-consolidation]] #51)

The amendment of 2026-11-21 on part 2's last station left open whether the press writes a page
of its own for a hold, which was `hosts_msa2`'s red and nothing else; part 2's first real run went
without one on Daniel's D7, *"no issue"*, since he attended it. Shown the session with six calls
and a recommendation each, he answered *"D0 51 only as recommended"*, *"D1 A"*, *"D2 once as
recommended"*, *"D3 ok"*, *"D4 as recommended"*, *"D5 ok not an issue"* — read by the agent, the
six together, as his go, as on 2026-11-21.

- **The reporter pages a hold, not the part** — D1, A. `manamesh-press-report` already ran after
  every ending of every part's unit, however it ended — part 1's ExecStopPost, which part 2's unit
  inherits — and every thirty minutes, and it read where the press stands for the wall's entry. It
  pages a hold the first time it sees it, on ntfy at the roster's `pages`. So a hold a run left as
  it was stopped or crashed pages too, a page ntfy did not take goes at the next pass, and part 3's
  holds page with no code of their own: msa2's build refuses a unit in `partUnits` that does not
  take the reporter's poke as its ExecStopPost. Put beside it and not taken: part 2 sending the page
  as it writes the hold, which is lost when ntfy is away that second or the run is killed right
  after, and which part 3 would have to send too.
- **Once per hold** — D2. The reporter keeps which hold it paged — the hold's time, its run and
  where — in `hold-page.json` in the press's state folder, and a new hold pages again. Nothing says
  a second time that a hold still stands: the wall's chip and `hosts_msa2` stay red while it does.
  Put beside it and not taken: a reminder each morning while a hold stands.
- **Its words, at priority 4, whatever the hour** — D3. The title is `press held at <where>`; the
  message is the sentence a refused start says, `the press is held at <where> — <why>`, then `lift
  on msa2: <the lift>` and `part <n>, run <id>, since <hh:mm> UTC`. Priority 4 is Gatus's own for
  its alerts; the phone's Do Not Disturb decides at night, and Gatus's mute does not hold the page
  back. Put beside it and not taken: holding the page until 07:00 UTC, as the mute does.
- **A page that did not go reds the reporter's row** — D4. `services_press-prepare` says it by name,
  as it says an entry it could not write, until a pass sends the page: ntfy refused it or was not
  reached, or where the press stands could not be read, so a hold would not be seen. The row says
  how the reporter's page went, not how a part ended, so part 2 still has no row of its own (Daniel,
  2026-08-18). Put beside it and not taken: the journal alone, with `hosts_msa2`'s page the backstop.
- **A hold pages twice** — said to him with D1, not asked by itself. `hosts_msa2`'s page for the
  failed unit, from Gatus by mail and ntfy, stays as it was: the backstop, and the one that arrives
  when ntfy is what is down. The press's own comes by name.
- **The proof** — D5. The reporter's suite fires every way a page can go against a stand-in ntfy on
  the build's loopback. On msa2, after the landing, one real page to Daniel's phone, from a state
  folder of the drill's own holding a hold that says it is a drill, with a push address nothing
  listens on so that the real row is left alone: no real run, `main` never closed, no hold on the
  real press.
- **The agent's, not put to him:** a page counts once ntfy answers with the message it took, so one
  a redirect turned into a read is no page; a memory that cannot be read pages the hold again and
  says so, since twice is better than never; a hold lifted before its page went pages nobody.

Not decided here: a run that is killed outright after its merge, or that msa2 goes down under,
writes no hold, so its closed `main` is paged by nobody by name. Read in the code during the
session, not fired, and a task of its own on his word, *"also yes "what it cannot see" should become a task"*
([[press-died-after-merge]]).

Read back that night, in the press's README, «Proven on msa2 (2026-11-22): a hold's page»: after
the landing (!1814, `35f25dca`) the reporter ran on its new config and found no hold; the drill's
three passes said a door that takes no page refused with 413, paged once — ntfy took it as
`B6b7TtO0KX1N` — and paged nothing for the same hold; and the topic, read from NixMain, held that
one message in his words at priority 4, which reached his phone — *"yes the page arrived on my phone"*. msa2's evaluation
refused part 2's unit without the reporter's poke, by the assertion's message.

## Amendment (2026-11-23): the cadence — Monday and Friday, and daily while the press is built ([[pi-consolidation]] #38)

Decision 9 left the cadence open, and the amendment of 2026-11-16 kept part 1 daily once its runs
did real work, with the first week's numbers to come back to Daniel. They came back on 2026-11-23:
the seven mornings from 2026-11-17 each ended prepared, in 3 min 30 s to 8 min 1 s, with 5.42 GB
downloaded in all, and the press alone keeps 13.4 GiB of msa2's store with 643.6 GiB of its disk
free (the press README, «Proven on msa2 (2026-11-23): the first week»). The agent recommended that
part 1 stay daily: it costs little, and a morning that does not build names one day's moves.

- **Monday and Friday is the cadence** of part 1 and, once it is built, of the whole press. Daniel:
  *"Part one will run every Monday and Friday. This is also the target cadence for the full press.
  During the week i will have way less time to take care of fallouts. …
  If something breaks during an update there I have the time to address it."*
- **Daily while the press is built.** *"Note: During the setup: Lets keep the daily cadence for now
  so we always have up to date data from the press while building it."* `schedule.prepare` in
  `hosts/msa2/press/roster.nix` stays `*-*-* 06:45:00 UTC` until then.

The switch is a task of its own, [[press-on-mondays-and-fridays]], opened by the agent, and the
goal's very last session, after its first run — *"It can be the very last session of the pi
consolidation goal."* (Daniel, the same day). What the whole press on those two days means — its
parts started by themselves, or by him at the wall on those days — is his, in that session.
Nothing on msa2 changed.

## Amendment (2026-11-23): the box repos merge after the estate's own gate on `main` ([[pi-consolidation]] #50)

Decision 4 and the amendment of 2026-11-18 merge the four repos one after another, in the boxes'
order, the moment every gate is green; the amendment of 2026-11-21 then read manamesh's own gate
on `main` while part 2 waited for the boxes. So during part 2's first real run (#16) nixci,
wallbee and forgebee built and staged their own systems while manamesh's gate on `main` — which
runs on nixci, `nix flake check` and all — could still be running there. Daniel, that night: *"i
dont think its good for the simple reason of limited ram on nixci. Perhaps nixci wallbee and
forgebee should wait for nas kopia and msa2, or at least the main gate to finish before building
their own systems."*, then *"For simplicity I would simply wait for the main gate, then have the
3 boxes stage their own closures"* ([[own-repo-boxes-stage-after-main-gate]]). His four calls,
2026-11-23, at the layout of #38:

- **The press holds the merge back, not the boxes** (*"D1 A"*). Part 2 merges the repo whose boxes
  wait for its own gate on `main` — the estate's own, `gated_main` — first, waits for that gate for
  the merged commit, and only then merges nixci's, wallbee's and forgebee's. After a merge each
  box starts by itself and the press only reads it, so the merge is the press's one lever; against
  each box waiting by itself, which would need estate-lib's self-update, the three repos and a
  token on every box that reads manamesh's pipelines.
- **"Finished" means passed** (*"D2 passed as recommended"*). A red gate holds the press at
  `manamesh's gate on main` with the three box repos never merged — their merge requests closed by
  the run's ending, their `main`s untouched — where before the same red held with all four merged
  and those boxes staged.
- **One clock** (*"D3 one clock"*). The boxes' five hours count from the first merge, and the wait
  for the gate comes out of them: part 2's unit keeps its eleven hours, against a bound of the
  gate's own and a unit of fourteen.
- **A real run is the proof** (*"D4 a real run as proof."*), against the agent's recommendation of
  the suites and a drill alone: an update that moves nothing, taken through part 2 and a reboot
  round by hand, with him there. A red gate cannot be fired on the real repos without a real
  hold, so it is fired on the two drill projects beside the suites (*"D1 A"*, 2026-11-23, at #50's
  layout), and Daniel starts the real run at the wall (*"I can tap it -> guaranteeing im present
  for the run."*).

What the build settled, the agent's, each said to him at #50's layout and not asked:

- **While the press waits, the box repos' merge requests are drafts again**, and they are readied
  and read again before their merge — GitLab merges no draft, so no hand merges one squashed,
  which drops the stage marker and switches the box live. A box repo's `main` that moved during the
  wait is a hold by name: a run takes no repo again once it has merged (the amendment of
  2026-11-18).
- **The merges after the wait get fifteen minutes of their own** for a GitLab that does not answer
  (`merge.away_s`), never past the one clock: the one deadline from the station's start would have
  been spent by the wait itself.
- **The boxes' station reads no gate**: the merge has read it. A gate its GitLab will not show is
  unread and asked again until the clock is out, never red and never green.
- **The wall gets no new station**: the band's merge station counts `1 of 4`, and the update tile
  says `waiting for manamesh's gate` in place of the station's name, as it counts the boxes later.
  The record is a `press-stage/v5`, with the clock's start (`clock`) and when the run read the
  gate green (`main_gate_at`). A hold at the gate pages by name, as every hold.
- **Each `main` is closed only once GitLab has made the merged commit's pipeline there** —
  found by the session's drill, not foreseen. GitLab makes that pipeline a moment after the
  merge and only for a pusher who may still update the branch, and the press closed `main` about
  a second after each merge (decision 4, as amended on 2026-11-18): on the forge's drill project
  the pipeline came 0.4 s after one merge and was refused 1.4 s after the next, the closing
  between (*"You do not have sufficient permission to run a pipeline on 'main'"*, its
  CreatePipelineWorker), and wallbee's `main` has no pipeline for #16's merge of 2026-11-21. With
  no pipeline the estate's own gate never runs and `deploy` never moves. The press now waits up
  to a minute for it before each closing; where the boxes wait for that gate, none is a hold at
  once, by name, and for a box repo it is said and the run goes on.
- **nixci gets no poke**: it takes `main` at its quarter hour (read 2026-11-23 in its
  `modules/self-update.nix`), so a real part 2 grows by up to fifteen minutes. The box repos' own
  gates on `main`, which still run on nixci right after their merges beside nixci's own stage, are
  out of scope by his direction.

Proven the same day (the press README, «Proven on msa2 (2026-11-23): the box repos after the
estate's own gate»): on the two drill projects a slow green gate, a red one and a clock that ran
out, and the real run that Daniel started from the wall on an update that moves nothing —
manamesh's gate on `main` passed at 14:38:12Z, nixci, wallbee and forgebee merged 23 to 27 s later,
and by their own journals staged between 14:39:12Z and 14:44:26Z; the round by hand and the lift
took the update live at 15:05:13Z, and `through` is `gates` again until part 3 is built.

## Amendment (2026-11-23): part 3 starts, and stops the services — its unit, where a run stops, and who brings the services back ([[pi-consolidation]] #53)

The amendment of 2026-11-22 left to this session the part's unit, the names of its commands, how
a run by hand is told where to stop, and how near the hosts' quiet hours is too near for part 3.
Shown #53 with seven calls and a recommendation each, Daniel answered *"D0 53 alone"*, *"D1 A"*,
*"D2 A"*, *"D3 A"*, *"D4 ok"*, *"D5 pages and downtime are not an issue. we can go with B."* and
*"D6 no quiet hours. The quiet hours will leave globally once we build the press. (goal exists,
blocked by pi consolidation)"* — read by the agent, the seven together, as his go, as at #16 and
#51.

- **The unit is `manamesh-press-live.service`, a plain one, and its program `press-live`** (D1).
  The name is the part's product, `live`, and the menu's *go live*. Not a template like part 2's:
  part 3 takes the one update that is staged, and there is never a second for a start to name.
  Put beside it: a template naming the staged update.
- **No knob says where a run stops** (D2). A run walks every station that is built and ends there:
  `stop` alone today, so each later session is proven by the first run after its landing. The
  press's entry holds how far the part is built (`LIVE_BUILT` in `hosts/msa2/press/feed.py`), and
  the program refuses a start that would walk a station it has no code for. The wall starts part
  3 only once it is built whole and an update is staged. Put beside it: a roster line like part
  2's `through`, moved by a merge each session; the unit's instance naming the last station.
- **The unit's stop step brings the services back** (D3): its ExecStopPost starts exactly the
  units the stop's receipt says it stopped — the runbook's `systemctl start` on whatever was up —
  at every ending, a run that was stopped, crashed or killed included, and reads each back. A
  unit that does not come back fails the part's unit, which reds hosts_msa2. Put beside it: the
  program at its own endings alone; a hand, always.
- **The third row's words** (D4): its check — a part running, a hold, `main` closed with nothing
  staged — then `no update is staged — part 2 stages one`, then `part 3 is built as far as its
  stop, so the wall does not start it`. A start by hand is held to the check alone, so it walks
  with nothing staged (D2 of the amendment of 2026-11-22).
- **Its proof is two runs on the live estate** (D5, B): one that ends as built, and one killed
  under the stop, so that the stop step is seen bringing the services back with no word from the
  run — each about a minute of msa2's services down, paging as a press does. Put beside it: the
  first run alone, the killed one fired in the suite only.
- **Part 3's start is not refused near the hosts' quiet hours** (D6): they leave the whole estate
  once the press is built ([[quiet-hours-removed]]). Put beside it: the question left to #55, the
  first station that reboots a box; a refusal from 03:00 to 06:00 UTC now.

What the build settled, the agent's:

- **The order of the stop step's two lines is the point.** On msa2's systemd 260.5, measured with
  transient units that day: a failing ExecStopPost line fails the unit and skips every line after
  it, a line with `-` does neither, and a run killed with SIGKILL still has its stop step run,
  told `SERVICE_RESULT=signal`, `EXIT_CODE=killed`, `EXIT_STATUS=KILL`. So the reporter's poke
  comes first, and hears of every ending, and the start-back last with no `-`.
- **The stop is judged from its own receipt**, the progress file `manamesh-stop-pods` writes,
  taken only where it began after the station did: every unit it set out to stop stopped, none
  left running, failed or unread, and both units it keeps up active — by its word and by the
  run's own read. A unit docker had to force is named and no fault here (hosts_msa2 reds
  `container-force-killed`). A stop that did not end within its bound is not known, never fine.
- **The stop step never guesses what was stopped.** It takes the run's own copy of the receipt,
  else the file as fresh as the run's stop, waiting first for a stop the run left going; with
  neither, it starts nothing and fails by name — unless the stop never ran since the run's stop
  began, when there is nothing to start. A run killed with no word of its own is recorded `died`
  by the stop step, with how its unit ended; where none ran, by the next start.
- **A run starts only inside its own unit**, whose stop step is what brings the services back: the
  program refuses one whose cgroup is not `manamesh-press-live.service`.
- **The waits are read off the units, not typed**: a run waits for the stop as long as the stop's
  unit may run and thirty seconds; the stop step waits for the units it starts as long as the
  slowest of them may take to start — a pod's 300 s, a container's three minutes, read off msa2's
  evaluation — and thirty seconds. The part's unit's two timeouts follow from those.
- **A run that ends as built, `not live`, leaves its unit clean**, as part 2's gated runs do; a
  stop, a crash, a death and a stop step that fails each fail it. Part 3 has no Gatus row, as part
  2 has none.

Nothing else of the part is built: its snapshots are #54.

Proven the same day (the press README, «Proven on msa2 (2026-11-23): part 3's start and its
stop»), after !1825 (`1e81e938`): a run by hand stopped 29 of msa2's services in 40.3 s, four
on-demand ones already down, the hub and ntfy up, ended `not live`, and its stop step had all
29 active again 17 s later — nothing paged; a second run, killed with SIGKILL when its stop had
stopped one unit, left the stop to finish by itself in 16.3 s, and its stop step waited 15 s for it, had
all 29 active again 28 s after the kill and recorded the run `died`. The killed run's failed
unit paged once through `hosts_msa2`, resolved after a reset by hand. The wall's own screen
read row 3 as `no update is staged — part 2 stages one`.

## Amendment (2026-11-23): part 3 takes its snapshots — the backup box first, the nightly jobs as they are, and its stop step waits for them ([[pi-consolidation]] #54)

Shown #54 with six calls and a recommendation each, Daniel answered *"D0 54 alone"*, *"D1 A"*,
*"D2 A"*, *"D3 A correct. A failed backup is a red light for the press"*, *"D4 B"* and *"D5 B -
we dont care about downtime"*, then *"go"*.

- **The backup box is asked before anything stops** (D1, A). A run that walks the snapshots
  asks the repository the jobs' own pre-flight question, `kopia-mesh repository status`, as
  patient as theirs — four minutes, every ten seconds — and ends `not live` with nothing
  stopped when it gets no answer: a nightly job asks with its service still up, part 3 with the
  services down already. Put beside it: no check, each job's own pre-flight then waiting with
  the services off.
- **One start every 20 s** (D2, A): his number for the old press's 5.4 (2026-08-22), the one
  spacing the estate has run. Put beside it: all at once, a minute or two shorter, never run.
- **A failed backup is a red light for the press** (D3, A, his words): a job that fails ends the
  run before any reboot, `not live`, as a bad stop does — the services back, the update still
  staged and `main` still closed, the third row offering part 3 again once it is mended. Put
  beside it: named, and the part going on with the night's snapshot standing in.
- **The stop step waits for the snapshots** (D4, B). Before it starts a service it waits while
  any job the station takes runs, or waits to — one a run left when it was stopped, crashed or
  killed in its snapshots, or the night's own — up to the snapshots' bound, so that no
  snapshot reads a service while it starts. Past the bound, or where it cannot ask, it starts
  nothing and fails its unit by name, and a hand starts what the stop stopped once they have
  ended. The agent's recommendation was A, to stop the jobs still running first and start the
  services at once, a snapshot cut short simply missing.
- **Its proof is three runs on the live estate** (D5, B): one whole; one killed with SIGKILL in
  its snapshots, its stop step seen waiting for them; and one with a job failed on purpose by a
  runtime drop-in, seen ending the run before any reboot. Put beside it: two runs, the failed job
  in the suite alone, the agent's recommendation; and one run.

What the build settled, the agent's:

- **The snapshots are the nightly jobs' own units**, started as they are: each starts again
  only what was running when it began (`hosts/msa2/backups.nix`), so after the stop it takes
  its service cold and starts nothing, and the snapshots, the stamps, `backups_nightly` and the
  hub's oldest backup stay one thing. ntfy's job, whose service the stop keeps up, stops and
  restarts the pager itself and goes first and alone, as the old press's 5.3 did.
- **Which jobs is read off the table once, at eval** (`hosts/msa2/press.nix`): every job but
  those resident on forgebee, the forge's, which forgebee's own reboot unit takes in its turn
  (decisions 5 and 6, [[forgebee-in-the-press]]); until that unit is built a run of part 3 takes
  no snapshot of the forge, and the nightly one still does. The jobs' unit name is spelled
  once there and an assertion holds it to what msa2 declares.
- **A job is taken on its own words**: its start, `systemctl start --wait`, returns 0 — it
  returns when the job has ended, the night's own included where one was running — and its
  stamp, which it writes only when every source went through, is newer than that start. Then
  the station reads from the other side that every unit of the stop's list, the ones found
  down included, is still down and each unit the stop keeps up is up.
- **A start queued and not yet begun counts as running** for the stop step: systemd 260.5's
  `systemctl show` prints `Job=` for a unit with none, and a queued start says `inactive`.
- **The bound is the old press's, 90 minutes** — a backstop for a job that hangs; last night
  each job took 1 to 46 s on its own — and part 3's unit's two timeouts grow by it, read off
  the stop's and the units' own as before.

Nothing else of the part is built: nas and kopia's reboots are #55.

Proven the same day (the press README, «Proven on msa2 (2026-11-23): part 3's snapshots»), after
!1827 (`f4ff1e3b`), by three runs by hand: a whole run took 16 of 16 snapshots in 414 s — the
backup box's inventory holding 24 new, msa2's 15 sources, nas's 8 and wallbee's one, and none of
forgebee's — with 29 services stopped in 39.7 s and back 18 s after the run; a run killed 0.4 s
after GitLab's job began left that job to end by itself, and its stop step started the first
service 0.7 s after it did; and a job made to fail ended the run `not live` with `1 failed:
craig`, its failed unit paging through `hosts_msa2`. Two schedules met the third run's outage and
reddened their hosts' rows — forgebee's self-update, which fetches from msa2's GitLab, and
obsidianai's box check: GitLab is away from part 3's stop on, not only at msa2's reboot.

## Amendment (2026-11-23): a red refuses again, and what press-runs-itself held goes elsewhere ([[press-refinements]])

[[press-runs-itself]], the goal that was to let the old press run without a tap, closed on
2026-11-23, superseded by [[press-refinements]] at Daniel's call (*"Im suggesting a goal that
supercedes press runs itself called "press-refinements" blocked on pi consolidation."*). Read for it
that day: the old press's point 0 — the status page, msa2's root disk and NetBird's management read
before anything was touched, a red waited on for up to 30 minutes and then refused by name, and
NetBird asked again before the services stopped, a red row blocking the button too (ADR-0073's
amendment of 2026-11-06) — went with its units on 2026-11-15 and was carried into neither this ADR
nor the rebuilt press: no part reads any of the three (`hosts/msa2/press/`). Part 3's one read
before its stop is the backup box's (the amendment above).

- **A red refuses** — Daniel, asked of a run started against a red row, a nearly full disk or a
  NetBird outage: *"yes a red should refuse in your scenarios."* A run refuses by name with nothing
  stopped, after a bounded wait for a red that may clear. Which parts refuse, the bounds and the
  reads' shape are its build session's: [[press-refuses-on-red]], [[pi-consolidation]] #62, placed by
  the agent before part 3's first real run (#17), so that the first runs that reboot every box read
  first.
- **Decision 9 stands as written.** Whether parts 2 and 3 start by themselves on Mondays and Fridays
  is Daniel's to answer at #61 ([[press-on-mondays-and-fridays]]): *"That is part of the press - the
  question will be answered by me."* Their timers still wait for a bad boot to fall back by itself —
  [[boot-counting]], after 26.11, in [[press-refinements]] — and its row, [[press-age-leash]], goes
  there too, its three nights to be sized again for a press on Monday and Friday.

Nothing is built, and no box was touched.

## Amendment (2026-11-24): part 3 reboots nas and kopia through their safe stop — and msa2's services stay dark while a box it rebooted is not back ([[pi-consolidation]] #55)

Shown #55 with seven calls and a recommendation each, Daniel answered *"D0 55 alone as
recommended"*, *"D1 B as recommended. Services on msa2 stay dark if nas is down."*, *"D2 20m is
ok"*, *"D3 as recommended"*, *"D4 ok"*, *"D5 B - no downtime concerns"*, *"D6 A"*, then *"go"*.

- **#55 alone, in two landings** (D0): the change, then the records with the proof.
- **msa2's services stay dark while a box part 3 rebooted is not back** (D1, B; his words above).
  The stop step that starts them again at every ending (the amendment of 2026-11-23, D3 of #53)
  first waits for every box the run sent a reboot that was not refused, until it answers from a
  new boot with its pool there where it had one — up to the reboots' bound from that box's send,
  or one asking where it has passed — and starts nothing while one is not, failing its unit by
  name so that `hosts_msa2` pages; a hand starts what the stop stopped once the box is back. A box
  that still answers from its boot of before never went down, and is up. Put beside it: the
  services started at every ending as before, which with nas away would start them against
  storage that is not there; and nothing started after any reboot that went wrong, always a
  hand, as the old press's `STOPPED in place` left it.
- **20 minutes for a box to come back, asked every 15 s** (D2): the old press's numbers for its
  nas and kopia reboots (`update-press.py`, `WAVE_MAX_S`, `WAVE_POLL_S`), against about a minute
  dark for each in the hand round of 2026-11-21. Put beside it: twelve, the runbook's budget for
  a watcher.
- **A reboot that goes wrong ends the run `not live`, named; the hold is #57's** (D3,
  [[press-holds-at-a-box]], as #52 laid out the part). Until #57 such a reboot pages nothing of
  the press's own: the band, the record and the journal say it, Gatus's `hosts_<box>` pages a box
  that stays away, and the stop step's failure pages one that is not back. Put beside it: the
  hold written in #55, which pulls #57's work forward.
- **The words** (D4, as offered): the wall's third row `part 3 is built as far as kopia's reboot,
  so the wall does not start it`; under a box `safe stop and reboot`, `away — waiting for its
  boot`, `back in <n> s`; and when it goes wrong `reboot refused`, `never went down`, `not back
  in 20 min`, `booted another system`, `pool DEGRADED`.
- **Its proof is two runs on the live estate** (D5, B; *"no downtime concerns"*): one whole, to
  kopia's reboot, and one killed while nas is away, its stop step seen waiting for nas before it
  starts anything. The station's sad paths are fired in the suite alone; a box that comes back on
  another system, fired live by pointing its loader at an older generation by hand, is #57's. Put
  beside it: one run, the agent's first offer; and the suites alone.
- **[[reboot-trigger-safe-stop]] closes with #55** (D6, A), its Done means narrowed from "every
  scripted reboot on the estate" — only the three flake hosts have a safe stop — to every reboot
  the press sends a flake host going through it, held at eval. msa2's own reboot is #56's, which
  goes through its safe stop by that task's own words; the reboots of nixci, wallbee, forgebee
  and probepi are their repos', each its own way down (nixci's one try, forgebee's own unit at
  #58).

What the build settled, the agent's:

- **The lane's `reboot` is the box's own way down.** nas and kopia name
  `manamesh-safe-reboot.service` as the lane's `rebootUnit` (estate-lib's `reboot-lane.nix`, the
  seam nixci already used), so the word starts their prepared reboot without waiting — on those
  two `sync` and the verb — and sudo allows the lane's user that start and no plain reboot.
  `checks.safe-stop-invariants` refuses a flake host whose lane would reboot any other way, in
  the shape it already held the estate's shutdown to: the class, not the two instances.
- **A box is held to the system it is to boot**: with an update staged, the one msa2 built and
  part 2 read as staged, from that run of part 2's record — read before anything stops, so a
  record that names no system ends the run with nothing stopped; with nothing staged, its own
  next boot, read through its lane right before its reboot. A box that cannot be read, would
  boot another system, or whose pool is not ONLINE is not rebooted.
- **The pool is held to what the box showed before its reboot**: the lane prints `pool=none` for
  a box with no pool and for one whose pool `zpool` did not list, and cannot tell the two apart.
- **Part 3 does not read a box's safe-stop receipt**: the lane has no word for it, and his rule at
  #52 judges a boot by its system, its boot id and its pool. A hand reads it on the box.
- **How far the part is built is a token that names no box**, `BEFORE_OWN` in `feed.py` — the
  reboots of every box the roster has before msa2, whose stations are named after them — and the
  row's words name the box from the roster's boxes, which the module hands every program that
  answers for a part beside `through`: no file of the press spells a box (Context).
- **The roster gives each box a `reboot` command beside its `lane`** — the same ssh saying
  `reboot`, `null` for msa2, whose reboot is part 3's own — and becomes a `press-roster/v10`.
- **The record stays a `press-live/v1`**, a `reboots` key added, as #54 added `backup`: a stop
  step that reads a record from before the change starts the services as it did.

Nothing else of the part is built: msa2's own reboot is #56, the hold at a box #57.

Proven the same day (the press README, «Proven on msa2 (2026-11-24): part 3 reboots nas and
kopia»), after !1849 (`d8c29efc`), by two runs by hand: a whole run stopped 30 services, took 16
snapshots and rebooted nas and kopia, each through its safe stop — `prepared in 0.1s — clean` in
its own journal a second after the send — and back on a new boot, the system it was to boot and
its pool ONLINE, nas in 61 s and kopia in 75 s, the services back 8 minutes after their stop; and a
run killed with SIGKILL while nas was away had its stop step wait 45 s for nas and start msa2's
first service 8 s after nas's NFS server, none before. msa2 did not reboot, and its services came
back over a hard mount whose server had rebooted beneath it. As at #54, the outage met obsidianai's
hourly self-test, the mesh's handshake canary, and the update ticks of nixci and forgebee, which
take their repos from msa2's GitLab.

## Amendment (2026-11-24): part 3 reboots msa2 itself and carries the run on after its boot — and whether the estate is green is asked in one place ([[pi-consolidation]] #56)

Shown #56 with nine calls and a recommendation each, Daniel answered *"D0 56 alone"*, *"D1 as
recommended"*, *"D2 A as recommended"*, *"D3 50min"*, *"D4 ok"*, *"D5 lets keep it simple. A boot
always starts the same services, regardless of what was on."*, *"D6 B"*, *"D7 ok"*, *"D8 A"*, then
*"Go"*.

- **#56 alone, in two landings** (D0): the change, then the records with the proof.
- **One unit, and a trigger at msa2's boot** (D1). Part 3's run sends msa2 its reboot through its
  safe stop and goes down with it; once msa2 is back a timer at the boot — on `OnActiveSec`,
  never `OnBootSec`, which a switch long after the boot would fire inside the switch — starts
  part 3's own unit again where a run waits to be carried on, and does nothing anywhere else.
  Any start of part 3 that finds such a run carries it on — the same run, record, lock and
  stop step — and starts no other. It is the agent's proposal of 2026-11-11 that the
  Consequences above left to the build, with the correction said to him: a trigger at the boot
  is still needed, one that knows nothing of the press. Put beside it: the old press's shape, a
  unit wanted by `multi-user.target` that runs the carry-on itself — a second unit of part 3
  with its own stop step and timeouts, and a boot that systemd does not count finished until
  that unit has ended.
- **Whether the estate is green is one function** (D2, A; Daniel's *"yes"* of 2026-11-14 to the
  one place every caller goes through, so that the day Gatus is replaced only it changes):
  every row's newest result on the watch-tower's Gatus, one a row, read from msa2's host at the
  address its reporter already pushes to — the old press's read — with three answers, green,
  red by the rows' keys, and unread with why, never taken for green. The reboot debt of a box
  part 3 has still to reboot (`reboot_nixci`) is not waited on: only that box's own reboot,
  after `green`, clears it. Put beside it: every row, no exception.
- **The green wait is 50 minutes, asked every 30 s** (D3, his number; offered 30, 45 and 60):
  msa2's GitLab is away from part 3's stop until msa2's boot, nixci and forgebee take their
  repos from it, and a tick of theirs inside the absence keeps its row red until the next —
  forgebee's 27 minutes on 2026-11-23. msa2's services are back at its boot, so the wait costs
  no downtime, only the boxes after msa2 and `main`.
- **Not green by the bound ends the run `not live` at `green`, the red rows named** (D4), as a
  bad reboot does since #55; the hold for it joins [[press-holds-at-a-box]]'s (#57). Put beside
  it: a hold written in #56.
- **After msa2's reboot part 3 starts nothing** (D5, his words above): what runs after it is what
  msa2's boot starts, whatever ran before the run.
  Put beside it: part 3 starting exactly the units its stop stopped once msa2 is back, as its
  stop step does after a run that ends before msa2's reboot.
- **Its proof is two runs on the live estate** (D6, B): one whole run by hand to `green`, nothing
  staged, and a second killed while its carry-on waits for green, its stop step seen after
  msa2's boot; every sad path in the suite, and the trigger seen doing nothing on msa2 after
  the landing itself starts it.
- **The words** (D7, as offered): under msa2 `safe stop and reboot`, the wall's own calm line,
  then `back in <n> s`; when it goes wrong `reboot refused`, `never went down`, `not back in 20
  min`, `booted another system`. Under `green`, `<n> rows red — hosts_forgebee, …`, then
  `green in <n> s`; when it goes wrong `still red at 50 min — <rows>`, `Gatus unread`. The
  wall's third row: `part 3 is built as far as the estate turning green, so the wall does not
  start it`.
- **The press's note of msa2's absence is a task of its own** (D8, A;
  [[press-note-from-the-stop]], unscheduled). estate-lib's `press-note.nix` lets a box skip its
  red while a press has said its source is away; the old press wrote it, the rebuilt one does
  not, and it would have to reach nixci and forgebee at a tick before the stop. Put beside it:
  built in #56, and no task.

What the build settled, the agent's:

- **A run that waits to be carried on is a file in the press's state folder**, `carry-on.json`,
  written right before msa2's send: the run, the box, the boot it was sent from, the send and
  the 20 minutes any box is given to come back. While it stands and its time has not passed, the
  press's lock counts part 3 as running though msa2's reboot took the run's process and its
  lock: every answer and the wall say `part 3 is running`, every other start is refused so,
  part 1's timer catching up after the boot among them, and part 3's own start takes the lock
  past it. Past its time it is no answer, and the run is one that ended without a word.
- **The run stays alive until msa2 goes down**, asking systemd, so that a box that is not on its
  way down the safe stop's own bound and a minute after the send is named `never went down`, and
  its services come back as after any run that ends before msa2's reboot. msa2's shutdown's
  stop of the unit ends the run clean, its record still `running`, and the stop step leaves it
  so: it starts nothing while the box goes down, and does not write the run `died`.
- **msa2 is asked and held as any box**, through its lane — the lane's status script on msa2,
  started with no login — and goes down only through `manamesh-safe-reboot.service`, which the
  module names once and `checks.safe-stop-invariants` now holds the box the press runs on to,
  as it holds every box the lane reboots. Its boot is read in the carry-on as any box's is
  after its reboot: a new boot id, the system it was to boot, its pool where it had one. A box
  first read back past its 20 minutes is `not back in 20 min`, and the run is not carried on.
- **The record stays a `press-live/v1`**, `parked`, `carried` and `green` added; `estate.py` is
  the one file of the press that knows Gatus.

Nothing else of the part is built: the hold at a box is #57, forgebee's own unit #58, the boxes
after msa2 and `main`'s opening #59.

Proven on 2026-11-25 (the press README, «Proven on msa2 (2026-11-25): part 3 reboots msa2 and
carries on after its boot»), after !1860 (`a0c314a9`), by two runs by hand. A whole run stopped
msa2's services, took the snapshots and rebooted nas and kopia, then sent msa2 its safe stop —
`prepared in 4.1s — clean` — and msa2's shutdown ended the run, its record still `running` and
its stop step starting nothing; 45 s after msa2's kernel the trigger started the unit, which
carried the same run on, read msa2 back in 76 s on the system it was to boot, and waited 813 s for
green, the last red `hosts_nixci`, whose tick had failed while msa2's GitLab was away; the run ended
`not live` at `green` and its stop step started nothing. A second run, killed with SIGKILL four
asks into its green wait, was recorded `died` by its stop step, which started nothing. msa2 was
dark 24 s and 20 s from its journal's end to its kernel, and its services were off about 11 minutes
in each run. The pirates world, down before the first run, ran after its boot, started by the
boot's own `foundryvtt-smoke-start`: what runs after msa2's reboot is what its boot starts.

## Amendment (2026-11-25): a box that does not boot what it staged holds part 3, and every box is asked before anything stops ([[pi-consolidation]] #57)

Shown #57 with six calls and a recommendation each, Daniel answered *"D0 #57 alone as
recomended"*, *"D1 - D5 as recommended"*, then *"go"*. His D3 of 2026-11-22 (above: a hold in
part 3 is lifted as any hold is, and part 3 then walks again from its start) and his rule on
26.11's boot counting stand, and are what this builds.

- **#57 alone, in two landings** (D0): the change, then the records with the proof.
- **What holds** (D1, A). Decision 7 for part 3: once a box's reboot went out and was not refused,
  every bad ending holds the press — `not back in 20 min`, `booted another system`, a pool not
  ONLINE or not there, a box unread on its new boot, `never went down`, msa2 read back after its
  own boot among them — and so does an estate that does not turn green after msa2, at its bound.
  Nothing before a box's send holds, nor a send refused, nor the backup box, the stop or the
  snapshots: there the run ends `not live` and the third row offers part 3 again once mended, as
  his D3 of 2026-11-23 said for a failed snapshot. Put beside it: only the three endings the task
  named, a pool that came back degraded then ending `not live` and the row offering another outage
  on it.
- **What a hold is** (D2, A; part 2's hold, but `main`). The run ends `held` and its unit fails,
  so `hosts_msa2` reds — the page that still goes when ntfy is what is down — and the reporter
  pages the hold by name with no code of its own (#51). The hold names the box, or `green`, since
  when, why in the station's own sentence, the lift and the run as it ended. **`main` is left as it
  stands**: part 2's hold writes it closed, and part 3's must not, since a run of it by hand never
  closed it. The services do as they would without a hold — started where every box rebooted is
  back, dark while one is away (his D1 of 2026-11-24), nothing started after msa2's reboot (his D5
  of that day). The lift clears part 3's failed unit as it clears part 2's. Put beside it: the
  unit left clean, the press's own page alone.
- **Every box first** (D3, A — how his *"part 3 then refuses"* after a landing on top is built):
  before anything stops, a run asks every box it will reboot what that box's station asks right
  before its send, and one that cannot be read, does not stand on the staged update, or whose pool
  is not ONLINE ends the run `not live` with nothing stopped, by name, as a backup box that does
  not answer does. It holds nothing, for nothing is broken; a box off the staged update names what
  takes the stale stage out, the lift with `--anyway`. Each station still asks again before its
  send. Put beside it: the box found at its own station, after the stop and the snapshots — an
  outage for nothing; and a task of its own.
- **The words** (D4, as offered): the page in #51's words and the wall in its own; a hold's `box`
  is the box's name or `green`; a box before msa2 that is not back adds `— msa2's services stay
  dark until it is back, and a hand starts them`; a box off the update ends `… does not stand on
  the staged update — <its words>; nothing was stopped. An update that landed after a lift sits on
  top of it: manamesh-press lift --anyway takes the stage out, and part 2 stages the next`.
- **Its proof is three runs by hand on the live estate, nothing staged** (D5, A), each hold lifted
  once read back: nas pointed once at its generation before by its loader (`bootctl set-oneshot`)
  comes back on another system; after that lift, a run from its start, kopia's loader told to wait
  past the reboots' 20 minutes (`bootctl set-timeout-oneshot`), so it is not back; after that lift,
  the hello pod stopped after msa2's boot, so the estate is not green by its bound. msa2 itself not
  back or on another system, and a staged update kept across a lift, are the suite's. Put beside
  it: two runs, or one run and a clean walk after its lift, the rest in the suite.

What the build settled, the agent's:

- **A hold is told from the run's own record**: the estate not green holds at `green`; a box holds
  once its entry says its reboot was sent (`asked`) and not refused (`taken` not false). One
  function asks it for both places a run ends, the run and its carry-on after msa2's boot.
- **It is written after the run's last status**, as part 2's, so the run it carries is the run as
  it ended; one the entry will not take is said in the journal, and the run's record and its failed
  unit say the rest.
- **A run stopped, crashed or killed holds nothing**: it fails its unit, as before. An msa2 that
  never comes back writes no hold, for nothing of the press runs.
- **The first ask of every box is recorded** (`ready` in the run's record) and said under the
  stop's station, which ends red with the boxes' few words where one was not ready.

Proven on 2026-11-25 (the press README, «Proven on msa2 (2026-11-25): part 3 holds where a box does
not come back as it was to, and where the estate does not turn green»), after !1871 (`1955f4c5`), by
three runs by hand, nothing staged. kopia, pointed once at its generation before by its own loader,
came back on it, and the run held at kopia, `booted another system`. After the lift a run walked
again from its start and held at kopia, `not back in 20 min`, while kopia waited 1320 s at its menu —
msa2's services dark until a hand started them from the stop's receipt once kopia was back. After
the second lift a run's carry-on waited out its 50 minutes with the hello pod stopped on purpose and
held at `green`, naming beside hello the Claude usage meter, whose monthly login had passed its
deadline that morning. Each hold was paged once, left `main` open and failed part 3's unit; each
lift took it away and cleared the unit. The route changed before the first run, said to Daniel and
taken with his *"Ok proceed as recommended"*: the box pointed at its older generation was kopia, not
nas, for both boxes' older generations carry the lane from before 2026-11-24, whose `reboot` is a
bare `systemctl reboot`, and kopia's own safe stop could take it back onto its current generation
before the lift — nas would have needed msa2's services stopped first.

## Amendment (2026-11-25): forgebee stops the forge and takes its snapshot in its own reboot unit ([[pi-consolidation]] #58)

Shown #58 with five calls and a recommendation each, Daniel answered *"D0 58 alone"*, *"D1 A"*,
*"D2 A"*, *"D3 B"*, *"D4 C"*, then *"go"*. Decisions 5 and 6 stand as written: the forge stays up
until forgebee's turn, the last in the order, and the box's own reboot unit stops it and takes its
snapshot right before the box goes down. This builds that unit.

- **#58 alone, in two landings** (D0): forgebee's change in its own repo, landed by hand, then the
  records with the proof.
- **A snapshot that fails at forgebee's turn ends the reboot there** (D1, A — his D3 of 2026-11-23:
  a failed backup is a red light for the press). The box does not go down: the forge is started
  again, the unit fails, so `hosts_forgebee` reds on its failed unit, and the press, once #59 walks
  forgebee's station, holds there at `never went down` after its 20 minutes (decision 7, as amended
  this morning). Put beside it: a reboot anyway, the night's snapshot standing in; and a line the lane
  prints, so that part 3 names the failed snapshot at once — estate-lib's and #59's.
- **The forge's row is sized again on forgebee's measured window** (D2, A). The reboot's window grows
  by the forge's stop and snapshot. It is measured in the proof, and where it is over four minutes —
  three probes two minutes apart can then fall inside it — `services_forge`'s ntfy threshold goes from
  3 to 4, eight minutes, and the row's note is written for forgebee. A forge that is really dead then
  pages at eight minutes in place of six; `hosts_forgebee`'s heartbeat is unchanged. Put beside it: 3
  kept, a press paging at forgebee's turn until [[press-intended-downtime-quiet]]; and the number
  decided after the proof.
- **The proof fires both endings on forgebee itself** (D3, B): the lane's `reboot` sent by hand from
  msa2, once on the good path — the forge stopped, its three sources snapshotted, the box rebooted
  and read back on the system it was to boot — and once with a snapshot failed on purpose by a
  runtime drop-in, as craig's job was failed on 2026-11-23, read back with the forge up again and the
  box never gone down; the sad paths are fired in forgebee's gate too, each red first on purpose. Put
  beside it: the good path alone live.
- **Decision 6's other half is a task of its own, before the first run** (D4, C). The forge's
  migrations finished before forgebee may stage, as msa2's GitLab has it — today forgebee's guard
  refuses every move of GitLab, press or not — is [[forge-gitlab-door]], #63, after #60 and before
  #13, whose last step is GitLab's hop. Put beside it: in #60, the agent's recommendation; in #58.

Said to him beside the calls and not asked, so the agent's:

- **The unit is `forgebee-press-reboot.service`, the lane's `rebootUnit` on forgebee** — nixci's shape:
  the lane's `reboot` starts it without waiting, and sudo allows that start and no plain reboot. It
  waits out a self-update tick in flight, 45 minutes at most (nixci's number), refusing past it with
  nothing stopped; takes the forge job's own three sources by the very text the nightly job runs —
  the mesh's Terraform states copied under the applier's lock while the forge still answers, then,
  with the pod stopped, `/var/lib/gitlab` and the forge's mesh identity; and reboots only when all
  three were taken. The nightly job is unchanged.
- **The forge's way back is the unit's `ExecStopPost`, never a trap**: every ending but a reboot that
  systemd took starts the forge again where it ran at the start — a failed snapshot, a reboot refused,
  the unit stopped or killed — keyed on a marker the unit writes right before the reboot verb.
- No check of the loader's one-shot or default entry before the stop: forgebee has no one try of its
  own to guard, and part 3 holds at `booted another system`.
- The forge's stamp on msa2 stays the nightly job's alone: the reboot's snapshot writes none, which
  matters once the press takes the backups ([[press-takes-the-backups]]).
- Nothing changes on msa2: part 3 walks no forgebee station until #59, so until then a run of part 3
  takes no snapshot of the forge, and the nightly job does.

Proven on 2026-11-25, after forgebee !32 (`b92da57`, landed by hand at 18:10:16Z and applied by the
box 20 s later — `dry-activate` had shown a reload of dbus-broker and nothing else), by the lane's
word sent twice by hand from msa2, nothing staged. On the good path, at 18:11:22Z, the unit copied and
took the states, stopped the pod, took `/var/lib/gitlab` in 4 min 20 s and the identity, and rebooted
at 18:16:03; the stop step left the forge stopped as the box went down, and the lane answered from a
new boot on the system it was to boot. kopia holds the three, in the nightly job's series. With kopia
cut off from its server by a runtime drop-in (`IPAddressDeny=any` on the unit alone), at 18:37:08Z,
nothing was taken, the unit refused to reboot and failed, its stop step started the forge again, and
the box never went down; the drop-in was removed and the unit reset at once. The gate fires the same
endings against stubs, and six regressions seeded one at a time each turned a case red.

Other than he was told, each said to him in the session:

- **The window is about twice the estimate.** The forge was dark 9 min 16 s, not the 5 to 6
  inferred from the nightly job: GitLab's snapshot took 4 min 20 s that evening against 56 to 108 s
  at 03:08. `services_forge` failed four probes in a row and paged by ntfy and by mail, and
  `hosts_nixci`, whose runner check asks the forge, paged at its second `forge-unreachable`. D2 was
  put to him again on that number, and **`services_forge` alerts by ntfy and mail at six failures in
  a row** — his *"6 (holds windows <10 min)"* — after the agent corrected its own arithmetic: five
  failures two minutes apart fit into any dark window over eight minutes, so 5, his first answer
  (*"5 (10 min), ntfy and mail"*), pages a window like that evening's more often than not. Six
  never pages under ten minutes; a slower snapshot can still page, and `hosts_nixci` and the
  forge-gate row page through forgebee's turn whatever that row says: the press's own outage stays
  [[press-intended-downtime-quiet]]'s.
- **The sad run waited for the mesh's handshake canary**, red at 18:17:53 and 18:28:37, by its rule
  that no mesh-facing pod restarts while it is red, until two passes in a row.
- **The drill left the kopia client disconnected** after its failed connect, and the wrapper
  connected it again at the next call, as it does whenever its status fails. The failed unit
  paged once through `hosts_forgebee`, whose alerts fire at its first failure.

## Amendment (2026-11-25): part 3 reboots nixci, wallbee and forgebee after msa2 and opens `main` — the part whole ([[pi-consolidation]] #59)

Shown #59 with seven calls and a recommendation each, Daniel answered *"D0 59 alone"*, *"D1 - D6
all as recommended."*, *"proof window is whenever."*, then *"go"*. Decision 5's order stands: after
msa2 and the estate's green, nixci, then wallbee, then forgebee — his hand order of 2026-11-20 and
2026-11-21 — and then `main` opens. This builds those last four stations, and with them the part.

- **#59 alone, in two landings** (D0): the change with its documents, then the records with the
  proof.
- **Every box after msa2 gets the same 20 minutes from the send** (D1, A). Its lane says nothing of
  what the box's own reboot unit does — nixci's lets a CI job finish first, up to 130 minutes;
  forgebee's waits up to 45 for a tick or the nightly snapshot — so a box still on its old boot at
  the bound is `never went down` and holds the press, whether its unit still waits or failed. The
  lane saying what that unit is doing is a task of its own before the first real run
  ([[press-reads-reboot-unit]]). Put beside it: each box given its own unit's bound before the 20
  minutes start — no false hold, and a real failure read that late; and the lane's line in #59.
- **The wall says it goes dark before wallbee's reboot takes it** (D2, B). The box the roster marks
  `wall` waits a beat before its send, thirty seconds, so that the page on the wall draws a calm line
  before the reboot takes the page; on the other screens a Gatus that cannot be reached reads as
  expected while the box the roster marks `watch` reboots, bounded as the blind window is. Put beside
  it: words under the station alone, the wall going dark unannounced; and a line of wallbee's own on
  its boot screen.
- **`main` that does not open holds the press at `open`, and the lift there reads the boxes** (D3,
  A). Every box was back as it was to: lifted, the hold is treated as an update staged with no hold —
  the boxes read, the update marked live, `main` opened — so part 3 is not offered the same update
  again. Put beside it: a hold as any other, the lift leaving the stage and the wall offering a second
  whole outage for an update every box runs; and no hold, `not live` with `main` closed.
- **A run with nothing staged ends `live`** (D4, A): the part made what it makes; its record says it
  carried nothing, and the press's entry keeps the date the estate last took an update. Put beside
  it: `not live`, red on the band.
- **The words** (D5): under a box ahead, `ci away`, `this wall, gatus`, `the forge` — the stills'
  of 2026-11-15; the last station `main opening`, then `main open — live` or `main stood open —
  nothing staged`, or `main not opened: <repo> — <why>`, and the page `press held at open`.
- **The proof is one whole run by hand, nothing staged** (D6, A), to `live`; the new endings are
  fired in the suites, each red first on purpose. Put beside it: a second whole run with forgebee's
  snapshot failed on purpose, held there at its 20 minutes and lifted.

Said to him beside the calls and not asked, so the agent's: nothing needs his key, a sops edit or a
NetBird change, and no box repo changes; a box after msa2 is judged as nas and kopia are — a new
boot id, the system it was to boot, its pool — and the forge's return is read by `open` needing its
GitLab, which the lift's own wait covers; every box after msa2 joins the ask of every box before
anything stops; part 3 starts nothing after msa2's boot; and once built whole the wall's third row
takes a tap on an update every box has staged, which nothing stages until a hand moves the roster's
`through` to `stage`.

What the build settled, beside the calls:

- **`open` is the lift's own work** (`open_doors` in `stage.py`), run under the lock part 3's run
  holds: one way to open `main`, which names who marked an update live — `the lift, by hand`, or
  `part 3, run <id>`.
- **The roster names the wall's box and the watch-tower's** (`press-roster/v11`): `away`, `wall`,
  `watch` on a box, at most one box each and never msa2, refused otherwise where msa2's system is
  built. The walk carries the two flags on the box's station, and the page reads them there.
- **A line under a station holds 25 characters on the wall's panel** (measured by the hub's check),
  so the beat's word under wallbee is `goes dark in a moment`, and the page's calm line carries the
  sentence: `the wallbee reboot — this wall goes dark and comes back by itself in about a minute`. The
  page draws that line only where it was up before the station began, so a kiosk back before the
  press has read wallbee back keeps the station's own line. A box after msa2 says `reboot sent` once
  its word is out: what it does on its way down is its own.
- **With an update staged, what each box is held to is read before anything stops and kept in the
  run's record** (`want`), for the boxes the carry-on reboots after msa2's boot; a record that holds
  one to no system is not guessed at, the box not rebooted.
- **The carried-on run's bound grows** by a turn for each box after msa2, the beat and the lift's
  wait: 10630 s.

Proven on 2026-11-25, after !1896 (`c45f2eb0`, applied on msa2 by 22:10:39Z), by one whole run by
hand with nothing staged, started at 22:31:15Z: all six boxes ready at the first ask; the stop and the
snapshots; nas, kopia and msa2 back in 61, 75 and 76 s; green in 392 s; nixci back in 55 s, its runner
idle; wallbee's beat of 30 s on the feed the wall's page reads, then back in 40 s and its kiosk lit
again; forgebee's own unit taking the forge's three sources and rebooting, back 595 s after its word;
`main` found open on the four repos after the forge's GitLab served again, nothing marked live; `live`
at 23:03:04Z, 31 min 49 s in all, the unit clean and nothing started after msa2's boot.

Other than he was told, each said to him in the session's report:

- **The forge was dark 12 min 42 s, not about ten**: GitLab's snapshot took 8 min 51 s, twice #58's.
  `services_forge` paged at its sixth failure, as any window over ten minutes does.
- **The forge's window reds the boxes that read from it**: wallbee's `gatus-config`, which fetches at
  every boot two minutes in, meets it in every run, wallbee rebooting right before forgebee; and a
  half-hourly tick that falls inside it fails — wallbee's and probepi's did at 23:00, the window having
  crossed the half hour the run's start was chosen to keep it clear of. Started again by hand once the
  forge served; the estate green at 23:10:47Z. A press note for the forge's absence is
  [[press-note-from-the-stop]]'s, the pages [[press-intended-downtime-quiet]]'s.
- **The words**: a line under a station holds 25 characters on the wall's panel, so the beat says `goes
  dark in a moment` and the calm line the sentence; two of #55's words are cut there today, `away —
  waiting for its boot` and `asking it before its reboot`, his to reword.

## Amendment (2026-11-26): part 3 asks whether the estate is green before it touches anything ([[pi-consolidation]] #62)

The amendment of 2026-11-23 (above) took Daniel's *"yes a red should refuse in your scenarios."* and
left which parts refuse, the bounds and the reads' shape to their build session. Shown #62 with seven
calls and a recommendation each, he answered *"D1 62 alone."*, *"D2 part 3 only."*, *"D3 as
recommended"*, *"D4 as recommended."*, *"D5 ok"*, *"D6 ok"* and *"D7 as recommended downtime is not an
issue."*

- **#62 alone, in two landings** (D1): the change, then the records with the proof.
- **Part 3 alone refuses** (D2). Part 2 stops and reboots nothing, and while it runs a landing waits,
  so a wait of its own would hold the fix for the red with it; a red at part 2 is read on the wall
  before the tap. Put beside it: part 2 refusing at once on the same read. Whether the parts start by
  themselves is #61's, where this may come back.
- **Gatus alone, through the one function** (D3). Before any box is asked and before anything stops,
  a run asks `estate.py` — every row's newest result, the read the station `green` makes — and a
  NetBird outage and a full disk on msa2 are red rows there: NetBird's management on
  `mesh_netbird-msa2`, `-nas` and `-kopia`, which ask its API every five minutes on the host every
  client logs in to; its signal on `mesh_handshake-canary`, which the old press's read never saw; and
  msa2's root disk on `hosts_msa2`, red at 90 %. What it gives up against the old press's three reads,
  said with it: an outage younger than one read can pass, a disk at 85 to 89 % passes, and a full
  disk is waited on where the old press refused at once. A refusal that stands on rows goes blind
  where a row goes, so a check fails the gate when Gatus's config no longer declares one of them. The
  task's Done means is worded so: a red row, or a Gatus the run cannot read, refuses by name, each
  fired once. Put beside it: the old press's disk and NetBird reads carried into `estate.py`.
- **Thirty minutes, asked every 30 s, then `not live` by name** (D4): the old press's bound for the
  same wait (ADR-0073's amendment of 2026-11-06). Nothing is down while it waits, and the run goes on
  the moment the estate is green; at the bound it ends with nothing touched, holds nothing, pages
  nothing and leaves its unit clean, as a box or a backup box that is not ready does.
- **What it does not wait on** (D5): the reboot debt of every box the run reboots, which its reboots
  clear, and part 1's own row, `services_press-prepare`, which says where part 1 stands and nothing of
  the estate — part 3 takes what part 2 staged, never part 1's newest. Every other red refuses.
- **The wall's menu is unchanged** (D6): its third row reads the press's own state alone, and a tap on
  a red estate starts a run whose band names the rows while it waits. The part's own start is the one
  place that refuses, whoever starts it.
- **Its proof is two refusals on msa2, nothing staged** (D7): a real red row — the hello pod stopped a
  few minutes, one ntfy page and its resolve — and a Gatus the run cannot reach — a runtime drop-in
  that denies the watch-tower's address to part 3's unit alone — each with the wait shortened by a
  runtime drop-in; the wait is handed as a default for that reason, as the old press's was. A red that
  clears within the wait is the suite's, and the first real run (#17) reads green for real.

What the build settled, the agent's, each said to him in the session's report:

- **The rows' check is the flake's, not msa2's build** (`checks.press-estate-rows`, which reads
  `control/watchpi/gatus/config.yaml` by Gatus's own key rule and fires its own red on a copy with
  each row taken out): in msa2's build, every change to Gatus's config would build a new msa2. It
  holds `hosts_msa2` beside the four NetBird rows, the row the disk stands on.
- **Part 1's row is excused at `green` too**: `estate.py` excuses it for every caller, so the
  question has one answer — a run that crosses part 1's morning would otherwise wait out its 50
  minutes on a row that says nothing of the estate.
- **The start's read waits as `green` does**, one loop for both; its record is the run's `estate`,
  its words under the stop's station, its end `still red at 30 min — <rows>` or `Gatus unread`.
- **Part 3's unit counts the wait in its time**, and the first ask of every box with it, which its
  time had not counted since #57.

Proven on 2026-11-26 (the press README, «Proven on msa2 (2026-11-26): part 3 refuses while the
estate is red»), after !1902 (`3df56d6c`), by two runs by hand, nothing staged, each with the wait
shortened to 120 s by a runtime drop-in. With the hello pod stopped, a run asked five times and
ended `not live` — `still red 2 min after the run began to ask: estate_hello, hosts_forgebee` —
the second row a real red that joined it, forgebee's reconcile having met Cloudflare's API
answering 503. With the watch-tower's address denied to part 3's unit alone, a run asked three
times and ended `not live`, `Gatus was not read … timed out`. Neither asked a box or the backup
box, stopped anything or failed its unit; the stop's station said each in red. A red that clears
inside the wait, and the carry-on asking nothing first, are the suite's; #17's run reads green for
real.

## Amendment (2026-11-26): part 3 reads what a box's own reboot unit is doing — it waits while the unit works, three hours at most, and names its failure at once ([[pi-consolidation]] #64)

The amendment of 2026-11-25 for #59 gave every box after msa2 the same 20 minutes from the send and
left the lane's line to a task of its own (D1, A). Shown #64 with four calls and a recommendation
each, Daniel answered *"D0 alone"*, *"D1 A"*, *"D2 as recommended"* and *"D3 ok as recommended, no
downtime concerns."*, then *"go"*; asked again at the build on D3's mechanism, he chose *"Show it at
kopia (Recommended)"*.

- **#64 alone, in about six landings** (D0): estate-lib's lane, the pins of nixci, forgebee and
  wallbee by hand, manamesh's change, then the records with the proof.
- **While a box's own reboot unit works, part 3 waits for it, up to three hours from the send** (D1,
  A): as long as the unit's own bounds allow — nixci's 45 minutes for a tick and 130 for a CI job's
  drain, forgebee's 90-minute unit — under one bound for every box, which part 3's unit times count;
  past it the station holds by name, `its own reboot past 3 h`. The box's 20 minutes to answer from
  a new boot then count from the last ask that found the unit at work. `main` stays closed while
  nixci drains; a hold there would cost a whole second run of part 3. A run of the unit newer than
  the send that failed, the box not going down, is named at once, in the unit's own words, and holds
  — decision 7, and his D1-A of #58 read at once rather than at 20 minutes. Put beside it: a
  45-minute bound, a longer job at nixci's turn holding the press by name.
- **The wall says part 3's own short words** (D2, A): `its own reboot at work` while the unit works,
  `going down` once the box is on its way; the unit's own line goes into the record and into a
  hold's page, never onto the wall. Put beside it: the unit's newest line on the wall, cut to fit.
- **Its proof is one whole run by hand, nothing staged** (D3, A, and the build's second call):
  waiting past the reboots' bound is shown at kopia — the bound handed as a default, as #62's start
  wait, and cut to five minutes by a runtime drop-in on msa2, which lives until msa2's own reboot
  and so covers nas and kopia, while a runtime drop-in on kopia makes its safe stop wait seven
  minutes before it starts, which kopia's own reboot clears; nixci's real drain of a CI job is read
  at its turn, inside the true 20 minutes; forgebee's snapshot is failed on purpose by cutting kopia
  off, as #58's sad run, so part 3 holds there at once. The cut cannot reach nixci: a runtime
  drop-in lives in `/run`, which msa2's reboot clears, and the run carried on after that boot reads
  its bounds afresh; and the gate's jobs take 85 to 140 s on nixci, none outlasting the true 20
  minutes. Put beside it: real paths only, waiting past the bound the suite's alone.

What the build settled, the agent's, each said to him in the session's report:

- **The lane reads systemd and the journal; the units need not cooperate.** estate-lib's
  `reboot-lane.nix` prints the unit's state — the load state where systemd has no such unit loaded,
  since a name it does not know shows a clean `inactive` — its result, its run's invocation id, and
  the newest line of that run's main process: journald credits each line to the process that wrote
  it (measured on forgebee), so a child's output and the stop step's lines are left out and a failed
  run's line is its reason. And the box's `system_state`. nixci's and forgebee's units say one line
  before each wait, so that the lane has a word for it.
- **A run is the send's when its id differs from before the send.** A clean end is unloaded by
  systemd at once (measured in the lane's VM test), so it reads like a unit not yet started; either
  gives the box its 20 minutes.
- **A box going down is never a failure**, whatever its unit says: a safe stop whose own stop fails
  still reaches its verb.
- **Before the send** a box is refused whose lane says nothing of its unit, whose unit is at work
  already — a send would join that run — or would not run, or that is going down already; the
  run's first ask of every box makes each a refusal before anything stops. `ask` does not require
  the lines, so part 2 reads a box on an older pin as before.
- **The stop step** takes a box whose own reboot failed, and that is not going down, for up at
  once; one whose unit still works at the end of its wait may yet go down, and keeps msa2's
  services dark (his D1 of #55).

Proven on 2026-11-26 (the press README, «Proven on msa2 (2026-11-26): a box's own way down»),
after !1906 (`cc5344f0`), by one whole run by hand, nothing staged, with the reboots' bound cut to
five minutes on msa2 and kopia's safe stop made to wait seven by runtime drop-ins, kopia's start
timeout raised with it for that run, and forgebee's unit kept from kopia's server. kopia's own
unit was read at work for 409 s after its send, past the five minutes, and the box was back in
486 s; nixci's was read at work draining four real gate jobs of a draft merge request, in its own
words, and the box was back in 93 s; forgebee's failed in its snapshots and was named one ask
after its stop step ended, in the unit's own line, the run held there — not twenty minutes after
the send. The hold lifted, every row green and the estate in sync by 20:15Z. The three hours'
bound in a run, a box going down after its unit failed and the stop step keeping msa2's services
dark while a unit still works are the suite's.

## Amendment (2026-11-27): the press runs whole from the wall — decision 10's second step, an empty landing through parts 2 and 3 ([[pi-consolidation]] #17)

Part 3's first real run was taken from the wall on Daniel's five calls (the goal's Briefing, in his
words): #17 alone; *"D1 A"* — the ladder carries an update that moves nothing, decision 10's second
step, an empty landing through parts 2 and 3, where #16's and #50's went through part 2 and were
rebooted by hand; he taps both rows; *"D3 ok"* — the roster's `through` goes back to `gates` between
the part's real runs, so that no tap stages a morning's update with moves before the first run takes
what moved during the wait; and *"D4 we keep the schedule - we have 3d left before 26.11 and we will
use that time to close the goal fully."* — the first update with moves stays the first run's, and
[[press-landing-bar-unread]] gets a session of its own ahead of it, the agent's reading of his answer,
which he confirmed after the run: *"ok"*.

- **Decision 10's steps stand as written**, two of them now taken: part 1 alone by day, since
  2026-11-15; the empty landing through parts 2 and 3, this day. Everything that moved during the
  wait, GitLab held, and then GitLab's hop are the first run's ([[press-after-the-pis]]). No decision
  changes.
- **What the run showed that no run had**: the wall's third row starting part 3 on the update every
  box had staged; each box held to that update before anything stopped and read back on the system
  part 2 staged — `want` against `booted`, all six; the run itself marking the update live, `by part
  3, run 20261127T105233Z`, where #16's and #50's updates were marked by a hand's lift; and the four
  `main`s opened to the rules the roster declares. 48 min 47 s in all (the press's README, «Proven on
  msa2 (2026-11-27): part 3's first real run, from the wall»).
- **Measured, the agent's**: a run started just before the boxes' half-hour ticks waits for green as
  long as the ticks that failed while msa2's GitLab was away take to come round again — 32 minutes
  that day, forgebee's 11:00 tick the last ([[press-note-from-the-stop]]). Started just after a half
  hour, #59's run turned green in 392 s.

## Amendment (2026-11-28): probepi joins the press — it stages a press's landing, takes msa2's build whole, and part 3 boots its trial once, after nixci ([[pi-consolidation]] #28)

The amendment of 2026-11-13 left probepi's footing in the press to a session of its own
([[probepi-in-the-press]]). Daniel's calls (the goal's Briefing, in his words): *"D0 28 alone"*;
*"D1 A"* — probepi on estate-lib's self-update with an option for a box that builds no system of
its own, rather than its own updater growing a stage path; *"D2 A"* — after nixci and before
wallbee, ADR-0101's place for the routers, the wall's word `the printers`; *"D3 B"* — the proof a
whole press on an update that moves nothing, parts 2 and 3 started by hand on msa2; *"D4 ok - place
blockers if needed."* — [[pi-lane-defer-bound]] and [[pi-switch-session-race]] stay open, narrowed
to the landings a hand makes.

- **Decision 5's order is nas, kopia, msa2, nixci, probepi, wallbee, forgebee.** The roster names
  probepi's repo — architecture/probepi on the forge, read with the cache builder's pair and merged
  with an `update-press` token of its own — and its box after nixci, marked `prebuilt`. msa2 reaches
  its lane by `srv_acc_probepi_ssh_tcp` and pins its host key.
- **Part 1 builds probepi's system on msa2 like every box's**, its aarch64 system under the
  emulation the cache builder uses. A `git+file` build of a commit gives the system the cache builder
  serves for that commit (measured on 776eb86: `78krickw…` both), so what part 1 and part 2 build is
  what probepi takes. It has no view: it takes that system whole, msa2-signed (ADR-0078) — its entry
  says `ready-built`, and the views' station counts the boxes that build their own.
- **probepi stages.** Its self-update is estate-lib's, with its new `prebuilt` option: the tick takes
  the commit's system whole from msa2's manifest — one the manifest has not served ends the tick
  clean, a wait with no receipt — fetched with `--max-jobs 0` under msa2's key, refused when its own
  revision is another commit's, and set with `switch-to-configuration boot` for a landing that carries
  the stage marker (its trial written, DEFAULT left on the committed generation) or `switch` for any
  other, which the box then boots once itself, as before. A box that sets no option runs the text it
  always ran (measured: the same tick, stop step and unit).
- **Part 3 boots the stage once.** probepi's lane `reboot` starts `probepi-press-reboot`, which boots
  the system its profile names — the staged trial once, through U-Boot's one-shot flag; the committed
  generation plainly when nothing is staged — and refuses by name when no boot reaches it. A trial
  that falls back comes back on its committed system, and part 3 holds at probepi on `booted another
  system` (decision 7).
- **Unchanged:** the cache builder builds each commit of probepi's repo, summoned by its hook, and
  writes the manifest; a hand's landing on probepi's repo switches and reboots as before.
- **Proven the night of 2026-11-28** (D3 B; the press's README, «Proven on msa2 (2026-11-28): probepi
  in the press»): an update that moves nothing through the three parts started by hand — part 1 built
  the seven systems in 117 s, probepi's in 51 s under emulation; part 2 staged them in 14 min 10 s,
  probepi at its next tick; part 3, started inside Gatus's night mute after the backups, took them live
  in 22 min 57 s, probepi through its trial in 87 s, committed before part 3 read it back. Before the
  run, the lane's `reboot` with nothing staged booted probepi's committed system plainly. Part 3 reads
  probepi back on its trial's boot, not on its commit — [[press-reads-trial-commit]].

## Amendment (2026-11-28): the rules take a file of their own, and the old press's file and module go ([[pi-consolidation]] #33)

Decision 11 kept the rules of what an update moves, and part 1 ran them out of the old press's
file unchanged (the amendment of 2026-11-16). Before the first run they move into a file of their
own ([[press-rules-own-file]]). Daniel's calls (the goal's Briefing, in his words): *"D1 A"* — the
file moved and what was dead deleted, every rule and its checks as they were, against the rules
lifted out and their checks rewritten in the folder's own test style; *"D2 yes"* —
`hosts/msa2/press/rules.py`, GitLab's runner release key beside it; *"D3 as recommended"* — the old
press's module goes too, what it still declared moving into `press.nix`; *"D4 ok i will run by
hand"* — the proof on msa2 is a run of part 1 he starts.

- **The rules live in `hosts/msa2/press/rules.py`**, 4,665 lines of the old file's 9,826: every
  function and constant the pins' program and the declared-pin lint reach — GitLab's picker and
  nixci's runner, the sidecar's pairing, the walker and its riders, the image lines, the source walk,
  the downloads' wait — as they were, 139 definitions compared by their text; and the 294 checks of
  the old self-test that test them, each made by the old file's own run too, by name and verdict.
  What went is the old press's run — its preflight, merge, gates, waves, resume, note and record —
  with its 303 checks.
- **What the rules still name of the old press shrinks to the seams their caller stands in for**
  (`press/pins.py`): `write_state` a line on stdout, `ntfy` a line on stdout — a hold pages nobody —
  and `red`, which no rule calls, an exit by name; `WORK_DIR` names no tree until a caller does.
  `REQUIRED_TOOLS` loses the old press's four, git, systemctl, ssh and journalctl, and the pins'
  program its list of them.
- **Their checks run in the press's build**: `python3 rules.py --self-test`, the file's one command,
  beside the other suites, on the PATH a walk has and with the keyring a run is handed — so a rule an
  edit broke fails the forge's gate. The pins' program, its suite and the declared-pin lint read the
  rules there.
- **The old press's module is deleted.** What it still declared for this press — the two older merge
  tokens, the lane's key, kopia's and nixci's host keys — `press.nix` declares under the same names,
  no ciphertext touched; it dearmors the runner keyring too, and it already held the stage marker's
  assertion.
- **Nothing an update moves changes.** GitLab's forge half still holds the whole hop by name, which
  [[press-reads-forge-pin]] (#60) now changes in the rules' own file.
- **Proven on msa2 the same morning** (the press's README, «Proven on msa2 (2026-11-28): the rules in
  a file of their own»): msa2's switch restarted `update-control` alone and started no unit of the
  press, nas and kopia untouched; a run of part 1 Daniel started from the wall ended `prepared` with
  the morning's 31 pin subjects, each decided as the old file had decided it — 19 moved, 2 held, 10
  current.


## Amendment (2026-11-29): the press reads and moves the forge's GitLab where forgebee keeps it ([[pi-consolidation]] #60)

Decision 10's last step, GitLab's hop, needs both instances read. Since the forge moved to forgebee
the rules read the forge's pin nowhere and held the whole hop by name ([[press-reads-forge-pin]]).
Daniel's calls (the goal's Briefing, in his words): *"D1 B, 60 only"* — this session takes #60 alone,
and [[forge-gitlab-door]] (#63) stays a session of its own; *"D2 A"* — the proof is a dry walk by hand
with GitLab's hold out that reads both pins, a real walk in a scratch folder that downloads the
target image once and moves the forge's recipe there, the failure paths fired there, and a run of
part 1 by hand with the hold on; *"D3 C"* — forgebee's gate gets GitLab's admission ticket in a task
of its own after this goal ([[forgebee-gitlab-ticket]]). And, asked once the build found that the
rebuilt press asks the forge's API for nixci's runner's running version with no token at all: a new
read-only token for that read (*"New read-only token"*), against the token that merges, which the
old press handed it, or deferring the read.

- **The rules read the forge's version in forgebee's tree** — the plan's tree of that repo, which
  part 1 lays out like every other — and write the forge's recipe there when it moves: x86_64, the
  very image msa2's is, so msa2's download serves both. A walk without forgebee's tree, or with a
  forge recipe that breaks the contract, holds GitLab whole by name, as decision 11's rule for an
  input that cannot be read has it.
- **GitLab stays one subject**, in the rules' own repo, counted once whichever instance moves. Each
  repo's commit carries its own instance's move — manamesh's msa2's, forgebee's the forge's — and the
  forge's file is among forgebee's paths, which part 1 holds every changed file to.
- **A dry walk reads both pins**, where it read msa2's alone, and names the target from the lower of
  the two; the runner's floor and the downloads stay a real walk's.
- **The runner's floor is read with a token of the press's own**: `msa2-press-runner-read`,
  `read_api` with Maintainer on architecture/manamesh, expiring 2027-11-29, so part 1 holds no token
  that writes. Measured from msa2 that day: no token, 401; the read-only Reporter token msa2 holds for
  CI statistics, 403 on the project's runners; Maintainer, nixci's runner read at 19.5.3. A token that
  cannot be had, or that the forge refuses, holds GitLab by name and says which.
- **Nothing moves on any box by this change.** The roster's hold keeps GitLab out of every morning's
  update until the first run's GitLab step takes it out, and forgebee's guard refuses every move of
  the forge's GitLab until its door is built (#63).
- **Proven on msa2 the same night** (the press's README, «Proven on msa2 (2026-11-29): the forge's
  pin»): with the hold out in a drill's own plan, a dry walk read both pins and named 19.6.2, and a
  real walk took GitLab 19.5.3 → 19.6.2 on both instances under the runner's floor read with the
  new token, the image downloaded once and the forge's recipe moved in forgebee's tree as amd64;
  no tree of forgebee and a broken forge recipe each held GitLab by name; and a run of part 1 by hand with the
  roster's hold on (`20261129T024448Z`) held GitLab and nixci's runner by hand and decided every other
  pin subject as Daniel's run of 2026-11-28 had, but factorio, which upstream had moved in between.

## Amendment (2026-11-29): the forge's GitLab door — a press's stage moves the forge's GitLab once the running forge has finished its migrations ([[pi-consolidation]] #63)

Decision 6 gives each GitLab the same door: its migrations finished before its box may stage, and its
snapshot taken right before the reboot that migrates. #58 built the forge's snapshot, in forgebee's own
reboot unit; until this session forgebee's guard refused every move of the forge's GitLab, so the
press's GitLab hop could never reach the forge ([[forge-gitlab-door]]). Daniel's calls (the goal's
Briefing, in his words): *"D0 63 alone"*; *"D1 A"*; *"D2 the real stage & move as proof."* and, asked
where, *"At #13's GitLab hop (Recommended)"*; *"D3 ok"*.

- **The door is forgebee's guard, the self-update's hook every apply passes** (D1, A). A move of the
  forge's recipe outside a press stays refused. In a press's stage the guard asks the running forge
  GitLab's own question before an upgrade — batched background migrations neither finished (3) nor
  finalized (6) (docs.gitlab.com/update/background_migrations), the query msa2's preflight asks — through
  `docker exec forge gitlab-psql`, and lets the stage through on none. Unfinished ones, a failed one named
  apart (it never finishes by itself, and GitLab takes no upgrade until a hand has dealt with it), or a
  forge it cannot ask refuse the stage by name in forgebee's journal: the tick fails with nothing applied,
  the receipt counts the try, the next tick asks again, and part 2 holds at forgebee's stage at its second
  failed try, as for any stage that fails. Put beside it: a wait — a "not yet" that estate-lib's
  self-update would take, bounded by part 2's five hours, a change nixci, wallbee and probepi share — for
  a case the cadence all but rules out, one GitLab hop per press and presses days apart.
- **The door buys no backup at the stage**: decision 6's snapshot of the forge is its reboot unit's, taken
  right before the reboot that migrates (#58). The forge is asked for a move in a stage alone; every other
  landing is decided from the repo, as before.
- **Its proof is the real stage and move, at the first run's GitLab step** (D2). The press moves GitLab
  with everything that moved during the wait or not at all — the roster holds the whole update or GitLab —
  so the door's first real stage is #13's last step, and [[forge-gitlab-door]] stays open until it has let
  that stage through on the forge's own answer. Here: every verdict in forgebee's gate and a read-only
  drill of the installed door against the running forge. Put beside it: the real read and two refusals
  fired live by hand through a test seam (the agent's recommendation); and the real move now, with
  everything that moved during the wait, ahead of [[press-landing-bar-unread]] (#65).
- **A hold at forgebee's refusal says the box's failed stage and how its tick ended** (D3): the guard's
  reason stays in forgebee's journal, and no task asks the press to say it.

Said to him beside the calls and not asked, so the agent's:

- GitLab 19.5's `gitlab-rake gitlab:background_migrations:wait` was weighed and not taken: it blocks until
  the migrations finish, with no timeout of its own, and a tick has to end.
- The guard takes docker from the daemon's own package; forgebee's self-update runs as root with no
  sandbox, so the guard's `--drill` by hand reads the forge as the tick does. A test seam, unset on the
  box (msa2's door's `GUP_TEST_*` precedent), stands in for the forge's answer in the gate and says so on
  stderr.

Proven on 2026-11-29 as far as this session goes (D2), after forgebee !38 (`690125d`, merged by hand at
08:40:11Z, fast-forward and unsquashed, and switched to by the box at 08:40:20Z): `checks.gitlab-pin-guard`
runs the box's own hook through every verdict — 18 cases of its self-test, then a fixture repo with the
forge out of reach, its three answers through the seam, a move outside a press, a stage that leaves the
pin asking no forge and the drill both ways — and six regressions seeded one at a time each turned it red,
in forgebee's pipeline 2976 as on NixMain. `switch-to-configuration dry-activate` of the very system the box
then built reloaded `dbus-broker.service` and nothing else, and the forge ran on from its morning start. On
the box the tick's hook and the guard on PATH are one store path, and `--drill` against the running forge,
19.5.3 with 35 batched background migrations finished and 1 finalized, answered that the press's stage may
move GitLab. The door's first real stage is the first run's GitLab step ([[forge-gitlab-door]], part 2).

## Amendment (2026-11-29): part 1 keeps what each flake is evaluated from ([[pi-consolidation]] #46)

A box evaluates its flake before it builds anything, and for that it needs the flake's inputs; a
box's view starts at the plan, after the evaluation, so no list kept them ([[press-keeps-flake-inputs]],
decision 8 of the amendment of 2026-11-16). Read on msa2 that morning: every input of the five repos
held, each a source named by its own content (`fixed:r:sha256`); the nixpkgs tree kept by the systems'
own closures, and `sops-nix`, `disko`, `estate-lib` and manamesh's `nixpkgs-unstable` (207 MiB) by
nothing — and every box collects at the same hour as msa2, so the first evaluation after a cleanup
fetched them from the internet again. Daniel's calls (the goal's Briefing, in his words): *"D1 this
alone"*, *"D2 as recommended"*, *"D3 as recommended"*, *"D4 a as recommended"*, *"D5 as recommended"*,
*"go"*.

- **Part 1 keeps them with the run** (D2). After the views, for every repo with a box that evaluates
  its flake from msa2's store, `nix flake archive` at the `main` the run read — what the boxes evaluate
  today — and at the run's own commit — what they evaluate once the update lands — fetches every input
  its lock holds that msa2 lacked and names them; one link per repo keeps the list, `inputs/<repo>`,
  made as a view's `needs/<box>` is, and goes with the run's folder by the rule that keeps the runs. The
  flake's own source is not kept: a box reads that from its own checkout. A repo whose boxes are all
  msa2 or take their system ready-built — probepi's — has none kept. On the walk it is the views'
  station, whose count and words stay the boxes', so the wall's band is unchanged. Put beside it: every
  input in each system's own closure (`system.extraDependencies`), no code in the press, but every
  box's generations, kept 90 days, would carry every revision of `nixpkgs-unstable`, and all four box
  repos would change.
- **Inputs that cannot be kept leave the run `not prepared`, by name** (D3), as a view that is not
  whole does (Daniel, 2026-11-15). Put beside it: named, the run prepared, a box falling back to the
  internet.
- **The proof is taken by hand in the session** (D4, a): part 1 by hand after the landing, then the
  weekly cleanup — `estate-gc`, the declared unit — started by hand on msa2 and on nas, as on 2026-11-15,
  then one evaluation by hand on nas. Put beside it: that night's cleanup, and the proof read back the
  next morning.
- **What the box's own Nix says, asked by hand, is the box's fetch lines** (D5). A box's apply prints
  no line of what it fetched while it evaluates — nas's first apply after the cleanup of 2026-11-23 took
  52 MB in and named no path — and harmonia logs no request, so the task's Done means is read from an
  evaluation on the box whose Nix is asked to say what it fetches and from where. Put beside it: every
  box's apply made to print its fetches — estate-lib, manamesh and three pin moves, and more journal
  lines, against [[reduce-log-noise]] — a task of its own if wanted.

Said to him beside the calls and not asked, so the agent's: the record is a `press-prepared/v9`, each
repo's `kept_inputs` saying `kept` (the link, how many paths, the commits read), `unkept` or `skipped`
with the reason, or `none` with why; and the archive refuses a lock it would have to write
(`--no-update-lock-file`), as each box's build does.

Proven on 2026-11-29 (D4), after !1974 (`6387d2d5`, on msa2 by 10:22:03Z): part 1 by hand,
`20261129T102842Z`, `prepared`, kept manamesh's inputs — 10 paths, `main`'s and the commit's — and
nixci's, wallbee's and forgebee's — 8 each — and none of probepi's; msa2's `estate-gc`, started by hand,
deleted 9,410 paths and left every kept one held, while the morning's prepared `nixpkgs-unstable`, which
no run kept, went; nas's own cleanup took `disko`, `estate-lib`, `nixpkgs-unstable` and `sops-nix`; and
nas's evaluation by hand at `-vv` took each of the four from msa2's cache by its content, nothing from
GitHub or cache.nixos.org. What the links keep that nothing else does is the run's two
`nixpkgs-unstable` trees, 421 MiB. The proof is the press's README, «Proven on msa2 (2026-11-29): what
each flake is evaluated from».

## Amendment (2026-11-29): part 3 reads a recipe's landing bar at `green` ([[pi-consolidation]] #65)

Authentik's and SilverBullet's recipes name a landing bar — a Gatus row that must go through again
after the landing that moved them (ADR-0065, its amendments of 2026-09-03 and 2026-09-28) — and the
old press waited for it after msa2's reboot. The rebuilt press named every moved recipe's bar in part
1's record and read none: its wait for green took each row's newest result however old, so a check
that never ran again after the boot still read green ([[press-landing-bar-unread]]). Daniel's calls
(the goal's Briefing, in his words): *"D0 65 alone"*, *"D1 A"*, *"D2 A"*, *"D3 A"*.

- **Part 3 reads the bars before anything stops and waits for them at `green`** (D1). A run with an
  update staged reads the bar of every recipe the update moves from the record of the run of part 1
  that prepared it, once the staged update's systems are read, and keeps them in its own record for
  the run carried on after msa2's boot. At `green` each bar's row must have a result stamped after
  msa2 booted into the update — `/proc/stat`'s `btime` — and that result went through, from the same
  read as the estate's rows: the station's own wait, 50 minutes, and its own hold, no station of its
  own. Put beside it: a station of its own after `green`, the old press's `6-bar`, with its own 25
  minutes, the walk and the wall's band changed for it.
- **A bar's own red holds at once, and Gatus's own red is waited past** (D2). A fresh red the row
  pushed holds the press at `green` at once, in the row's own words (ADR-0065, 2026-09-28). Gatus
  writes a red of its own into a push row that has gone quiet for longer than its heartbeat —
  `heartbeat: no update received within 16m0s`, stamped when it looks; read on 2026-11-29 in the source
  of Gatus 5.36.0 and in its binary on wallbee — and SilverBullet's look, its heartbeat 16 minutes, is
  quiet while part 3 has its pod stopped: about 9 minutes from the stop to msa2's boot in the runs of
  2026-11-27 and 11-28, and its first look at least 3 minutes after the boot. Such a red after the boot
  says the pusher was silent, no verdict on the new version, so it is waited past; it is still a red row
  in the estate's own question, and a Gatus that words it otherwise one day holds by name, never
  passes. Put beside it: only a fresh green meets a bar, a red named at the bound — 50 minutes to hold
  on a broken Authentik, and the 2026-09-28 rule reversed; and the old rule as it was, which could hold
  a good SilverBullet landing.
- **A bar the press cannot read at msa2's boot ends the run before anything stops** — a record of
  part 1 that cannot be read or names no pins, a bar that is no Gatus row's key, and the bar of a
  recipe in a repo with a box rebooted after msa2's own, which read at msa2's boot would pass on that
  box's version of before: each ends the run `not live` with nothing touched, by name, as a staged
  update whose systems cannot be read does. The agent's, said with the design.
- **The proof** (D3, A): every branch fired in the build — a bar met, a result from before the boot,
  Gatus's own red, the row's own red, a bar with no green at the bound, the refusals at the start, the
  bars carried across msa2's reboot in the run's record — with eight regressions seeded one at a time,
  each turning its suites red; after the landing, both real rows asked on msa2 through the installed
  code; and the real wait is the first run's step 3 (#13), for which [[press-landing-bar-unread]] stays
  open. Put beside it: a whole part 3 by hand with a drill bar before #13, an outage more; and the
  build alone.

Proven on 2026-11-29 (D3, A), after !1981 (`c0405ca4`, on msa2 by 12:18:06Z): msa2's system built
from the branch on msa2, the suites passing inside the build, and `dry-activate` there would restart
`update-control` and reload `dbus-broker` alone, which the landing did; both real rows asked through the
installed code — each met from just before its newest result and not yet from that result's own moment,
both met counted from msa2's boot — and Authentik's drill red of 2026-09-28, as Gatus serves it, judged
failed in its own words. The real wait is the first run's step 3 (#13). The proof is the press's
README, «Proven on msa2 (2026-11-29): the landing bars».

## Amendment (2026-11-29): decision 10's third step is taken — everything that moved during the wait, live — and GitLab's hold comes out for the last ([[pi-consolidation]] #13)

The first run went live from the wall on Daniel's calls (the goal's Briefing, in his words): #13 whole
that day, with a cut after this step; the empty landing not taken again, #17's from the wall and #28's
by hand standing for decision 10's second step; and `through` at `stage` from then on — the press is
built, and the wall runs it whole. Two subjects were held by name beside GitLab, each a decision of
its own: Kestra's sandbox until Kestra retires, its 6.2.0 image handing every script task the sandbox's
own `/proc` (ADR-0065's amendment of the day), and SilverBullet, whose 3.0 two of the gate's checks
cannot read (ADR-0075's amendment of the day). No decision of this ADR changes.

- **What the step showed** (the press's README, «Proven on msa2 (2026-11-29): the first run's step
  3»): 24 moves through parts 2 and 3 on his three taps; part 3 waiting at `green` for a recipe's
  landing bar, Authentik's, met on a result after msa2's boot; every box booted what part 2 staged, and
  every moved service's row went through after its box's reboot.
- **What it cost that no earlier run had**: a gate that builds every check itself spent 96 minutes on
  a nixpkgs move, and a loaded nixci reds a test that races a 0.4 s window
  ([[press-test-ntfy-window-race]]) — part 2 ended clean and was taken again on what nixci had kept;
  probepi's first try at the stage timed out on msa2's cache while three boxes pulled at once, and its
  second went through inside part 2's one failed try.
- **GitLab's hold comes out**: the roster's `gitlab` is `null` again, so the next run of part 1 prepares
  GitLab's hop — both instances, msa2's runner image and nixci's runner — as the rules pick it, and
  decision 10's last step takes it through parts 2 and 3, forgebee's door asked at its stage
  ([[forge-gitlab-door]]).

## Amendment (2026-11-29): decision 10's last step is taken — GitLab's hop, and the first run is whole ([[pi-consolidation]] #13)

The first run's last step went live from the wall on Daniel's calls (the goal's Briefing, in his
words): the step alone, closing #13 (*"D0 as recommended"*); part 2 at once and part 3 after it (*"D1
part 2 now, part 3 afterwards."*); a gate that [[press-test-ntfy-window-race]] reddens taken again on
the same update, not fixed first (*"D2 as recommended"*); and the front doors made true in the
closing, the update guide's run section a task of its own, [[update-guide-press-run]] (*"D3 as
recommended"*). No decision of this ADR changes.

- **What the step showed** (the press's README, «Proven on msa2 (2026-11-29): the first run's last
  step — GitLab's hop»): part 1 prepared GitLab's hop alone — both instances 19.5.3 → 19.6.2, both
  runners to 19.6.1, and a lock that moved no box's closure; at msa2's stage its door found the
  migrations drained and bought a fresh backup pair; at forgebee's the forge's door asked the running
  forge and let the stage through on its answer ([[forge-gitlab-door]]); part 3 took both GitLabs
  through their migrating boots, each after its snapshot, and every box booted what part 2 staged.
  Decision 10 is whole: part 1 alone, an empty landing, everything that moved during the wait, then
  the GitLab hop.
- **What it cost**: `green` waited 20 minutes, on msa2's GitLab coming up on 19.6.2 and on a tick of
  nixci's that failed while it was away; `main` opened four minutes after forgebee was back, once the
  forge's GitLab answered; wallbee's and probepi's ticks at their boot gave up on the forge during
  forgebee's reboot ([[press-note-from-the-stop]]) and went through when started again by hand.
- **What it found**: msa2's runner lane for nixci's own gate pulls nothing, its runner's helper image
  among it, so with the runner on a new version its first job failed at preparation, and it starts
  none until another lane has fetched the helper ([[nixci-gate-helper-image]]).

## Amendment (2026-11-30): part 1 runs only by hand, and the press starting itself waits for boot counting ([[pi-consolidation]] #61)

The amendment of 2026-11-23 made Monday and Friday the cadence of part 1 and of the whole press,
daily while the press was built, and left to #61 what the whole press on those days means. Asked
there, Daniel first took the whole press by itself on Fridays — *"lets have the press run
automatically on fridays only"*, *"automatically on friday mornings, yes. Then i have enough time to
troubleshoot over te weekend. I say we can build better glue between parts than "timers" though?"*
— then, shown what that would take, set it after boot counting and took part 1 off its timer too.
The cadence of 2026-11-23 is not carried out.

- **Part 1 runs only by hand.** *"Part 1 will NOT run automatically at all for now. If i dont go
  through with the update its just wasted download and disk. This is it. Part 1 does not run
  automatically at all."* `schedule.prepare` in the roster is `null`: msa2 declares no timer, its
  build parses no calendar, and part 1's row counts no run late (`press/report.py`, A SCHEDULE THAT
  IS NULL). A calendar on that line gives the timer and the lateness back, and nothing else is
  edited. Decision 9's "Part 1 runs on a timer from the day it is built" ends here.
- **What upstream has moved** is shown by Renovate's report — *"There is a new goal "renovate" and
  the press."* ([[renovate-before-the-press]]); until that lands, nothing shows it between presses.
- **The press starting itself waits for boot counting, as decision 9 has it** — *"I agree doing it
  after bootcounting makes more sense."* It is a task of its own, [[press-starts-itself]], behind
  [[boot-counting]] in [[press-refinements]], and Daniel's inputs of the day go there as his words,
  not as a design: *"I propose 9:30 as the starting time, past all the other timers."*; *"Perhaps
  what starts the press lives on the dasboard, and can also be interrupted/overridden as in "i dont
  want to update today" in advance."*; the row that turns red when a Friday's press has not gone
  live as its failure signal, *"D3 as recommended"*; its pause *"perhaps just embedded in the "press
  part selector"?"*; and no case of its own for a Friday with nothing to move, *"such a friday will
  not happen, there is always something to update. Without anything to do the press completes fast
  anyhow."* How the parts hand over to each other is that session's to design.
- **What goes, said plainly.** Nothing checks between presses that part 1 can still prepare: a
  token that expired or an input that broke shows at the next run, started by hand at the wall.
  The wall's age tile, yellow after 7 days and red after 14, is the one reminder until
  [[press-age-leash]]'s row pages; and *"everything autoupdates"* rests on Daniel's taps until the
  press starts itself, as parts 2 and 3 already did.

Decision 8 is not touched here: the nightly backups run as they do.

## Amendment (2026-12-05): a gate's flake check gives a connection 60 s — nix 2.36 drops a cache at its first timeout ([[release-2611-upgrade]] #15)

Decision 2 gives every Nix that takes from msa2's cache one list of settings, estate-lib's
`nix-cache-settings.nix`, and the amendment of 2026-11-14 measured what its `connect-timeout = 5`
costs when the cache is away: five tries of 5 s, about half a minute. Nix 2.36, which every gate's
flake check runs from 26.11 on (its repo's `nixVersions.latest`, ADR-0070 §5), tries a timeout once
and switches the cache off for 60 s at the first, whatever `fallback` says (upstream `1a80bcab`,
`dc9281ec`). And curl counts the connect timeout while a download still waits for one of nix's
connections, five downloads in flight for each connection nix allows. So on a busy nixci a 26.11
gate lost both caches on 2026-12-04, and what it asked in that minute it would have built from
source ([[parallel-gates-lose-network]]).

- **A gate's flake check gives a connection 60 s:** each call of that nix passes
  `--option connect-timeout 60` — manamesh's `flake-check` (`ci/forge-gate.yml`) and the five other
  gates' `.gitlab-ci.yml`. Daniel picked a timeout over pinning the gates to nix 2.35, which tries a
  timeout again — *"1. B + D - even a 20s timeout is faster than a full download in most cases"* —
  and then, on the measurement below, *"1. 60s"* ([[gates-lose-cache-on-timeout]]).
- **Measured** on nixci, in a draft that never merged (!2132): three dry runs of msa2's 26.11 system
  into an empty store side by side, each setting at the same moments as others, while a fourth job
  kept the line busy with 12–12.6 MB/s of downloads. 2.36 at 5 s lost both caches in every run, 9
  of 9, about 7 s in, and planned 5,385–10,205 builds where 1,393 is the plan with both caches
  answering; at 20 s, 5 of 9 lost one or both; at 60 s, none of 15, the longest wait 27.9 s.
  2.35 at 5 s lost none of 3, trying 348–596 timeouts again in a run, and 2.36 with no connection
  limit none of 3. A download waits about four times as long as one takes, so a fixed timeout is a
  margin, not a guarantee.
- **What stays.** The boxes and the gate image's own nix keep 5 s: on 26.11 they run nix 2.35, which
  tries a timeout again, and `nix-cache-settings.nix` stays their one list. An absent msa2 costs a
  gate's check on 2.36 one 60 s wait a minute, and on 2.35 — each repo until it moves to 26.11 — five
  of them, where it cost half a minute.
- **Said plainly:** a wait past 60 s still costs a gate a cache for a minute, and nothing but that
  job's log says so (`docs/runbook-nixcache.md`, «Traps»). The cause is upstream, reported with a
  reproduction: NixOS/nix#16961.

## Amendment (2026-12-05): a release made by hand rides the whole-update hold — and part 3 refuses a held update ([[release-2611-upgrade]] #2)

Decision 11, as sharpened on 2026-11-14, keeps every input on the branch its flake names, so a new
NixOS release is a change by hand (`update-guide.md`, «Moved by hand»); neither this ADR nor the
press README said how such a change reaches the boxes through parts 1–3. For msa2's, nas's and
kopia's move to 26.11 ([[release-2611-triangle]]) the agent laid out two routes — H, the release
landed by hand and part 3 started by hand with nothing staged; P, the roster's whole-update hold
first, then the release, then parts 1–3 on an update that moves nothing — and recommended P.
Daniel: *"P"*.

- **The route, as it ran.** The hold landed first and alone (!2140): msa2 must run it before part 1
  reads it, and msa2 stages a release's merge rather than switching to it. Then the release
  (!2141), which msa2, nas and kopia staged, their kernel and initrd differing
  (`modules/deploy-pull.nix`; ADR-0021). Then parts 1 and 2 from the wall on an update that moved
  nothing — every input held by hand, the three systems built as the very ones they had staged, every
  box staged 19 minutes after the tap. What P was for, the agent's proposal: every box held to the
  system msa2 built and part 2 read as staged, `main` closed by the press through the window, and the
  entry naming what the boxes boot.
- **Part 3 refused the held update**, `not live` with nothing touched. Since 2026-11-29 it reads a
  staged update's landing bars from the record of the run of part 1 that prepared it, and ends where
  that record names no pins; a held update decides none. The empty landing of 2026-11-27 went through
  part 3 before the landing bars were built, and no held update had met part 3 since
  ([[press-part3-held-update]], filed). On Daniel's *"a"* the move went on by H's last step:
  `manamesh-press lift --anyway` took the update out of the entry without marking it live, and part 3
  started by hand with nothing staged held each box to the system it had staged — the same three 26.11
  systems, and the four box repos' empty commits — and went live in 29 minutes. The entry's `live`
  still names the update of 2026-12-05 15:18Z.
- **Not decided here:** the route of the next release made by hand. A box repo's self-update stages
  only a landing that carries the press's marker and switches any other (estate-lib's
  `self-update.nix`), so the four box repos' moves design their own ([[release-2611-upgrade]] #3–#6).
