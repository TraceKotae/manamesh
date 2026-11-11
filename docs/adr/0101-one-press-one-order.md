# 101. One press, one order: every box stages, then the press reboots them one at a time

- Status: Accepted — Daniel's calls of 2026-11-07, in [[pi-consolidation]]'s design session:
  *"yes thats the way."*; *"yes nixci joins the order. Id like one mechanism for every box, not a
  "mess" as we have today. Taking out the pis is also a part of that."*; *"yes that order is
  correct."*
- Date: 2026-11-07
- Deciders: Daniel
- Amends: [0073](0073-service-shapes-nix-native.md) (the press),
  [0078](0078-pi-lane-prebuilt-systems.md) (its 2026-08-25 split into two rounds, kept for the Pis
  until they retire), [0057](0057-dedicated-ci-host-nixci.md) (the press now reboots nixci)
- Anchors: [0021](0021-reboot-required-updates-orchestration.md) (the staged boot),
  [0070](0070-self-hosted-forge-for-architecture-repos.md) (where each box's repo lives),
  [0096](0096-estate-lib-shared-code-imported.md) (the code the repos share)
- Amended by: [0102](0102-the-press-in-three-parts.md) (2026-11-11) — the press is designed in
  three parts for the x86 boxes alone: the order is nas, kopia, msa2, nixci, wallbee, forgebee,
  the routers left out; the forge box's own reboot unit takes its snapshot at its turn; and the
  repos are frozen from the merge until the last box is back.

## Context

The press lands the estate's boxes in four ways (read 2026-11-07):

- **msa2, nas and kopia stage.** The press's merge tells them to build their next system and set it
  for the next boot without activating it; the press reboots them in its ladder and checks that each
  came back on it (`hosts/msa2/update-press/update-press.py`, points 4 and 5).
- **nixci switches live.** Every 15 minutes it pulls its repo and switches to what `main` holds; once
  a new kernel is installed and no job runs, it reboots into it, one try (manamesh/nixci
  `modules/self-update.nix`, `modules/kernel-reboot.nix`).
- **The five Pis switch by themselves** as soon as buildpi has built their system and msa2 serves
  it, then reboot into it, falling back if the boot fails (ADR-0078).
- **Round 2 holds the Pis back.** A Pi lands the moment its merge does, and two of the press's judges
  ran on Pis: the forge, which merges and serves every repo, and Gatus, which certifies the estate
  green. So the press holds the Pis' merges until the estate is certified, and picks which repos to
  hold by processor (ADR-0078's 2026-08-25 amendment).

The forge moves to an x86 Beelink and Gatus to a second one, and the Pis retire
([[pi-consolidation]]); picking by processor, the press would land the new forge inside the round
it judges. Asked why two rounds and not one order, Daniel: *"I would honestly aim for a simplistic
approach to the press, as i think that clarity and simplicity make any amount of debuggin way
easier. … Im thinking about a build staged for reboot on each box, meaning build failures surface
before we even activate, then a reboot, just making sure the new stuff boots up."*

## Decision

1. **One mechanism for every box.** When the press merges, every box it updates stages its next
   system — builds or fetches it and sets it for the next boot, activating nothing. Then the press
   reboots it and checks that it booted what it staged. A failed build or fetch stops the press
   before any box activates.
2. **One order, no rounds.** The press resolves and gates every repo, merges them all, waits until
   every box has staged, stops msa2's pods and takes the backups, then reboots one box at a time,
   each checked before the next: nas, kopia, msa2 — the estate green on Gatus — then nixci, the
   routers, the watch-tower, and the forge last. If a box does not come back right, the order stops
   there and the verdict names it.
3. **Why this order.** nas and kopia reboot while msa2's pods are stopped, because msa2 holds nas's
   `/tank` as a hard NFS mount. Gatus moves only after it has certified the boxes before it. The
   forge goes last, because every box updates from it and the press merges through it. Staging
   first means every box fetches while msa2 still serves, and no merge waits for a later round.
4. **nixci joins the order:** it stages like every box, and the press reboots it right after msa2 —
   nothing needs the gate once every repo has merged.
5. **The repos stay as they are.** Daniel: *"We will keep msa2-nas-kopia as the estate triangle.
   Every other box gets its own repository, with a shared flake we already have for shared code."*
   The order runs across the repos; estate-lib carries what they share.
6. **The move into the order:** the forge's Beelink first, last in the order from its first day,
   then the routers and the watch-tower as they arrive. Until buildpi retires the Pis keep round 2's
   held-back merge, run before the forge; it is deleted with them.

## Consequences

- Each box needs three things msa2, nas and kopia already have: a stage-only landing, a reboot the
  press can trigger, and a way for the press to read that it booted what it staged. nixci gets them
  first ([[press-one-order]]), the Beelinks from their first day ([[forge-on-beelink]],
  [[watchtower-on-beelink]]), the routers if they stay on NixOS ([[pi3-without-buildpi]]).
- ADR-0078's round split holds for the Pis alone and is deleted with buildpi ([[buildpi-retired]]).
  ADR-0057's rule that the estate's reboots stay away from CI ends for presses.
- One box at a time costs a few minutes per box, against today's Pis landing side by side. Every
  press already reboots every box but nixci (ADR-0078's 2026-08-27 amendment, Daniel: *"Always
  reboot on update press. Always."*).
- Not decided here: how the press triggers each box's reboot and reads its boot, and whether
  nixci's own one-try kernel reboot stays for what lands outside a press. Each is designed in the
  session that builds it.

## Alternatives considered

- **Two rounds, with each repo declaring its own** — the agent's first proposal
  ([[press-round-certifiers]], dropped). Not chosen: a round is a held-back merge, which exists only
  because a Pi lands when it merges. Once every box stages, a merge lands nothing, and an order says
  the same thing more simply.
- **Three repos split along the update path** — the triangle and the routers in manamesh; nixci, the
  forge and the watch-tower in one repo on msa2's GitLab; estate-lib — the agent's proposal, to cut
  the press's merge requests from six to two. Not chosen: decision 5.

## Amendment 2026-11-08 — how the press reboots a box beyond the triangle

Decided in [[press-one-order]]'s build, on Daniel's call for the one point the decision left open
for him: *"b"* — the box's own one try, not a plain reboot.

- **The lane.** The press reaches each box after msa2 the way it reaches nas and kopia: a user whose
  key can only ask `status` or `reboot` — estate-lib's `reboot-lane.nix` now, one copy for every box,
  with the box's state directory, its pool (none for the boxes beyond the triangle) and its own reboot
  unit as options. Each box needs a policy from msa2 (`srv_acc_<box>_ssh_tcp`) and msa2's pin of its
  host key.
- **The stage.** A sibling marked `stage` merges with the stage marker, whose one text is estate-lib's
  `press-note.nix` `stageMarker` (manamesh asserts deploy-pull's equals it); the box's self-update
  stages on it and waits. Point 4 reads the stage through the lane before any pod stops.
- **The reboot.** `6-boxes`, after `6-gatus`, reboots each such box in order and reads that it booted
  what it staged. `reboot` starts the box's own unit: on nixci, the one try of ADR-0097 when kernel,
  initrd or modules moved, and a plain reboot when they did not, since a one try then guards nothing.
  It retires with the one try at 26.11's boot counting.
- **Still open, for the boxes that join next:** the forge's Beelink goes last, after round 2, which
  runs in a unit of its own — a station there, built in [[forge-on-beelink]].


## Amendment 2026-11-10 — the move into the order, re-planned

Daniel's call in [[forge-beelink]] #4's session, on the agent's proposals for how forgebee joins:
*"1. Retire the pis by migrating their services to the beelinks like we did for the forge. 2. Remove
the pis from the press 3. Design the press 4. Build the press"* — accepting that no press runs until
then: *"provided i dont care about updates arriving a bit later, even if its 14d for example"*.

- **Decision 6 is replaced.** The forge's Beelink does not join the order from its first day, and round
  2 is not kept for the Pis until buildpi retires: the Pis' jobs move to the Beelinks and the Pis leave
  the press ([[pi-round-retired]]), then the press is designed again for the boxes that remain and built
  ([[press-after-the-pis]]), forgebee in it ([[forgebee-in-the-press]]).
- **No press runs meanwhile.** The rule is Daniel's, in prose: *"Im the only one pressing. in prose is
  enough."*
- **The station the 2026-11-08 amendment left open — the forge after round 2 — is not built.** Where the
  forge goes in the order is the design session's (Daniel: *"lets queue a proper design session for the
  press of the future"*).
- Until then forgebee takes every merge to its own repo by itself, woken through ntfy as msa2 is, and
  refuses a merge that moves its GitLab ([[forgebee-updates-itself]]).
