# 102. The press in three parts, and msa2's store feeds every box and gate

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0102-the-press-in-three-parts.md)
> adds what each build session settled and measured, some 49,000 words, and the calls as they were
> made.

- Status: Accepted — Daniel's calls of 2026-11-10 and 2026-11-11; built from 2026-11-14 to
  2026-11-29, when the first run was whole; amended fifty times, from 2026-11-13 to 2026-12-05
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

The press is the estate's update mechanism: it moves every flake input and image recipe together and
activates the estate under one backup and reboot ladder. It is rebuilt once the Pis have left it
(ADR-0101's amendment of 2026-11-10), in the frame Daniel set: the x86 boxes alone — msa2, nas, kopia,
nixci, forgebee, wallbee — the half that decides what moves on the table too, the network as it
stands, and an automatic cadence as the aim. Measured for it:

- **The same bytes crossed the internet several times in one press.** msa2 fetched the moved images,
  nixci's gate fetched them again, and then msa2, nas and kopia each fetched and built their own
  system; on 2026-11-10
  one 47.5 MB file took 20 and 25 minutes from cache.nixos.org.
- **msa2 already held most of every other box's system** — of nas's 1.69 GiB it lacked 84 MiB. What
  was missing was each box's own glue: its units, its configuration, the system that ties them.
- **No new trust is needed.** harmonia, msa2's cache, serves a package from cache.nixos.org with that
  cache's own signature, so a store that trusts cache.nixos.org's key alone takes it — and refuses a
  path msa2 built itself.
- **The old press** was one file of 11,154 lines run as three units; it named msa2, nas and kopia in
  its code, and forgebee and wallbee nowhere.

## Decision

1. **A press has three parts** — Daniel's split. **1 · Download and build**, on msa2 alone: it decides
   what moves, downloads it, and builds each box's system once as a rehearsal, writing to no repo
   (*"Part 1 does not touch any other repos, everything stays on msa2"*). **2 · Stage**: the merge
   requests, their gates and the merge; then each box downloads from msa2, builds its own glue and
   sets the system for its next boot (*"Download while staging is the better model in my mind"*).
   **3 · Stop, back up, reboot**: msa2's services stop, the snapshots are taken, and the boxes reboot
   one at a time, each read back on what it staged — all of them, every time (*"All boxes, every
   time"*). Every repo is gated and merged and every box staged before any box reboots.
2. **msa2's store feeds every box and every gate.** Each of the other five boxes, and every gate's Nix,
   asks harmonia first and cache.nixos.org second. No box loses its own way to build, and none trusts
   a key but cache.nixos.org's: each builds its own glue, and no gate's verdict rests on a build of
   msa2's. ADR-0074's decision 1 is replaced — the estate mirrors. Each reaches the cache over the
   mesh, by policy.
3. **The wall chooses how far a press runs** — to part 1, 2 or 3. Replaced on 2026-11-14: the wall's
   menu runs one part per button.
4. **From the merge until part 3 ends the repos are frozen, and the press closes `main`** on the four
   repos (*"closing main would be preferrable"*), opening it when the last box is back.
5. **The order is the x86 boxes', and the forge is last**: nas, kopia, msa2 — the estate green — then
   nixci, wallbee, forgebee, whose own reboot unit stops the forge and takes its snapshot right before
   the box goes down. Changed on 2026-11-28: probepi reboots after nixci.
6. **Each GitLab has the same door**: its migrations have finished before its box may stage, and its
   snapshot is taken right before the reboot that migrates it.
7. **A box that falls back, or does not come back, holds the press** until Daniel lifts the hold; the
   next night does not try again.
8. **Part 3 takes its own snapshots**, and the nightly backups stay for as long as the press does not
   run every night.
9. **The cadence is not set** (*"Perhaps we settle on every 3 days or every 7 days"*): part 1 on a timer
   from the day it is built, parts 2 and 3 from the wall until a bad boot falls back by itself, and on a
   timer after that, with a row red when updates waited three nights unactivated. Changed on 2026-11-30:
   part 1 runs only by hand, and the press starting itself waits for boot counting.
10. **The first run is proven in steps**, so that a failure says which: part 1 alone; an empty landing
    through parts 2 and 3; everything that moved during the wait, with GitLab held by name; then
    GitLab's hop. Taken from 2026-11-15 to 2026-11-29: part 1 alone from 2026-11-15, the empty landing
    on 2026-11-27, the last two on 2026-11-29.
11. **What moves keeps its rules** — what the press moves, how far, and that an unreadable input holds
    one subject by name (`update-guide.md`) — and every repo takes one nixpkgs revision. Sharpened on
    2026-11-14: one revision per input, per release line.

## Consequences

- Every box reboots at every press — seven since probepi joined — and msa2's services are down
  together for about a quarter of an hour.
- After part 2 the estate is in between: the update merged and staged, `main` closed, and any reboot,
  a power cut included, boots the update without its backups — so running to part 2 and stopping
  there is meant to be short. A held press keeps `main` closed, and lifting the hold opens it.
- A box that fails to download while it stages leaves the estate half staged until part 3 runs or the
  update is reverted — taken over the boxes downloading in part 1.
- The Wi-Fi boxes were to gain steadiness, not speed; since harmonia compresses what it sends
  (2026-11-14) they gain both. nixci still builds all three systems for its verdict.

## Alternatives considered

Two jobs, the second in the backup window (it staged hours ahead); the boxes downloading in part 1;
msa2 building each box's whole system, the boxes trusting its signature; the merge requests in part 1;
the press asking each box to stage over its lane; part 3 refusing while a box's stage is not `main`,
with `main` left open; rebooting only the boxes whose system changed; trying again the night after a
fall-back; and moving the press to the box that reboots last.

## Amendments

How the design was built, a day at a time.

- **2026-11-13** — probepi goes into the rebuilt press, in a build session of its own.
- **2026-11-14** — Decision 2 is built: msa2's store feeds the five boxes and the three gate lanes,
  nixci on cache.nixos.org's key alone. harmonia compresses what it sends, and a broken download is no
  longer resumed. Part 1 leaves a *prepared update*, and each part has a product — part 1's read from msa2's own
  record, parts 2 and 3's from the boxes; the wall's menu runs one part per button, replacing decision 3; one revision per input per
  release line. Part 1's first piece is built: msa2 builds every box's system, from the press's one
  roster in its home, `hosts/msa2/press/`.
- **2026-11-15** — A box's view of what it needs is asked of cache.nixos.org alone, since a dry run
  checks no signature, and a view that is not whole is no prepared update. Part 1 runs on one schedule
  line, and its row reads its lateness from it (Kestra weighed as the trigger, not taken). What the
  wall shows of a press — one part's walk in a band, where it stands on a chip, a menu row per part — is
  designed and built, and the old press's units and record go: the press's entry on the hub's feed
  says where it stands, and part 1's answer is the press's one lock.
- **2026-11-16** — Part 1 decides the locks — every flake input once per source and branch, an input
  that cannot be read leaving the whole update undecided — and the pins, by the old press's rules run
  as a program of their own: an update is decided whole or not at all. A run of part 1 and msa2's cache
  builder build one at a time, under one lock.
- **2026-11-17** — A run fetches an image once, answering its hash from the last prepared update while
  msa2's store holds it: 59 s for a run that had taken 5 min 43 s. Part 2 is built a station a
  session: it takes a prepared update onto each repo's `main` by a three-way merge — a conflict the
  refusal, its file named — and builds the systems again; it pushes one branch per repo, opens a merge
  request and reads its gate.
- **2026-11-18** — Part 2 merges and closes `main`: a project's own token closes `main` on both GitLabs
  by a covering rule, so `main` is never unprotected; the press's merge requests are drafts; the repos
  merge in the press's order, and from the first merge a failure is a hold, lifted by hand with
  `manamesh-press lift`.
- **2026-11-20** — nixci, forgebee and wallbee leave a receipt that says which apply failed, printed by
  the press's lane.
- **2026-11-21** — Part 2 reads every box's stage through the press's lane, holds each to the commit and
  the system msa2 built, and holds the press at a box that did not stage. Part 1 takes a hand's holds —
  the whole update, or GitLab with both runners — by a line of the roster with its reason. The wall
  starts part 2 on the update its row shows.
- **2026-11-22** — A gate builds every check itself: `nix flake check` had counted a check passed when a
  cache merely offered its result. Part 3 is planned along its walk, each build session proven on the
  live estate, and nothing that boot counting brings is built yet. A hold pages once, by name, with its
  lift.
- **2026-11-23** — A cadence is set — Monday and Friday, Daniel's days to deal with what an update
  breaks, and part 1 daily while the press is built — and never carried out (2026-11-30). The
  box repos merge only once the estate's own gate on `main` has passed. Part 3 starts: one plain unit
  walks every station built, and its stop step starts again exactly what it stopped; it takes its
  snapshots, the backup box asked first and a failed backup a red light before any reboot. A run
  started against a red row, a nearly full disk or a NetBird outage refuses by name before it stops
  anything.
- **2026-11-24** — Part 3 reboots nas and kopia through their safe stop, each read back on a new boot
  with the system it was to boot, and keeps msa2's services dark while a box it rebooted is not back;
  it reboots msa2 itself, and carries the run on after msa2's boot. Whether the estate is green is
  asked in one place.
- **2026-11-25** — A box that does not come back as it was to, or an estate not green after msa2, holds
  part 3. forgebee's own reboot unit stops the forge and snapshots it right before the box goes down.
  Part 3 is whole: nixci, wallbee and forgebee reboot after msa2, then `main` opens and the update is
  marked live.
- **2026-11-26** — Part 3 asks whether the estate is green before it touches anything — every Gatus row but the reboot debt of the boxes it reboots and part 1's own row — and after 30
  minutes of red ends `not live`, having
  touched nothing. It reads what a box's own reboot unit is doing, waiting up to three hours while it
  works.
- **2026-11-27** — The press ran whole from the wall on an update that moved nothing: decision 10's
  second step.
- **2026-11-28** — probepi joins the press after nixci: it stages a landing whose system msa2 built
  and signed whole (ADR-0078), and boots its trial once; decision 5's order is nas, kopia, msa2,
  nixci, probepi, wallbee, forgebee. The rules of what an update moves take a file of their own,
  `hosts/msa2/press/rules.py`, and the old press's file goes.
- **2026-11-29** — The rules read and move the forge's GitLab in forgebee's repository, and a stage
  moves it only once the running forge has finished its background migrations — decision 6's door.
  Part 1 keeps every input each flake is evaluated from, and part 3 reads each recipe's landing bar at
  `green`. Decision 10's last two steps are taken — everything that moved during the wait, then
  GitLab's hop: the first run is whole.
- **2026-11-30** — Part 1 runs only by hand, and the press starting itself waits for boot counting.
- **2026-12-05** — A gate's flake check gives a connection 60 s: nix 2.36 drops a cache at its first
  timeout, which curl counts while a download still waits for a connection.
