# 96. The code the repos share lives once, in estate-lib, and each repo imports it

- Status: Accepted — Daniel's calls of 2026-10-28, in session #31 of [[press-runs-itself]], on the
  agent's proposals (the goal's Log carries each with its question): a shared source over copies —
  *"b is preferrable. If this is already the 2nd time we do this as an "antipattern" its time to go
  down the "proper" route."*; the repo public on the forge — *"6. A as recommended"*; forgepi reading
  it from the forge — *"7. A"*; and, when GitLab would not hold a public project in a private group,
  the `architecture` group made public — *"Group public (Recommended)"*.
- Date: 2026-10-28
- Deciders: Daniel
- Amends: [0079](0079-estate-garbage-collection.md) (the GC script's verbatim copies — they move
  here), [0070](0070-self-hosted-forge-for-architecture-repos.md) (§4: forgepi takes one input from
  the forge it hosts)
- Anchors: [0020](0020-gitops-engine-decoupled-deploy-path.md) (no part of the loop depends on a box
  it deploys), [0068](0068-container-lan-default-deny.md) (policy = reachability),
  [0073](0073-service-shapes-nix-native.md) and [0075](0075-store-built-images.md) (the press moves
  everything), [0033](0033-observability-gatus-ntfy.md) (the restart check's rule)

## Context

Six repos besides manamesh build a box each — nixci and forgepi on msa2's GitLab; wallpi, buildpi,
watchpi and probepi on the forge — and some code runs in several of them. Until now such code was
copied into each repo that runs it: ADR-0079 put the GC script into six repos as verbatim copies,
*"drift is the price of standalone-by-design"*, and the tryboot, Wi-Fi rejoin and kopia-client
modules followed the same way. The copies drifted. The GC script's change of 2026-09-03 reached none
of the five box copies ([[estate-gc-fanout-sync]]). wallpi's Wi-Fi fix of 2026-09-10 reached no
other repo, and forgepi's trial reverted four days later on the same failure. forgepi's kopia-client
missed the canonical's patience and stayed red after the power cut of 2026-09-25
([[forgepi-kopia-connect-patience]]). Session #31 was about to make a seventh copy: the restart
check of ADR-0033's 2026-10-27 amendment, into six repos.

Read before the call (2026-10-28): no repo took a flake input from the estate's own GitLabs —
every input came from GitHub. Every machine that builds a repo already reaches the forge: msa2,
nas, kopia, watchpi, nixci, wallpi, buildpi and probepi (`srv_acc_forge`), the three admin seats
(`acc_forge`), and the gate jobs on nixci, whose job containers have both GitLabs' names pinned and
the mesh open past the container fence. The press runs a bare `nix flake update` in every repo, so a
new input moves with every press. Measured: a pinned git input whose files are already in the store
evaluates with `--offline` (nix 2.34.9).

## Decision

1. **One repo, `architecture/estate-lib` on the forge, holds the code the repos share.** Each repo
   that runs a piece imports it as a flake input of files only —
   `git+https://forge.manamesh.org/architecture/estate-lib?ref=main`, `flake = false` — and hands
   each file its own `pkgs`. No copy is kept: a file that two repos run moves there.
2. **It is public, and holds code only.** Anyone the mesh lets reach the forge reads it without a
   login — the admin seats and the fleet's boxes, nobody else — so no machine that builds a repo
   needs a credential for it: not the press or the cache builder on msa2, not deploy-pull on three
   hosts, not buildpi, nixci or either GitLab's gate jobs. It never holds an address, a host name,
   a token or a secret; what a piece needs to know about a box, the box's repo hands it. GitLab caps
   a project's visibility at its group's, so the `architecture` group is public as well: its other
   projects stay private, and the group's page and its members' names are readable by the same
   audience.
3. **The press moves it like any input.** Every repo's pin moves with every press, and each repo's
   gate builds the new files with that repo's own pins before the merge. A repo that needs a change
   sooner takes it by hand, `nix flake update estate-lib` in a merge request of its own. estate-lib's
   own gate builds its checks against the newest `nixos-26.05`: no lock is committed there, since
   nothing would move one.
4. **forgepi reads it from the forge too — the one exception to ADR-0070 §4.** A build of forgepi
   needs the forge only when its pin of estate-lib moves, which happens only while the forge is up —
   a press, or a hand bump that fetched it. Otherwise the files are already in the builder's store.
   If the forge is dark and a builder has lost them to garbage collection, the way back is a clone:
   `--override-input estate-lib git+file://<clone>`, written in forgepi's README.
5. **What moves first:** the restart check (`restart-loop-check.nix`, 2026-10-28, its code
   unchanged), with the harness the box repos' gates run their health publishers through
   (`unit-script-cases.nix`). The copies that exist move one set per session
   ([[estate-lib-copies]]), each set's boot or network path weighed in its own session.

## Consequences

- The estate's first flake input from its own GitLab: a build that moves the pin needs the forge,
  as manamesh's three hosts already need it to fetch manamesh.
- The forge's first public project, and the `architecture` group public.
- A change to a shared file reaches every box at the next press, and breaks every consumer's gate at
  once if it is wrong: estate-lib's own gate is the first line, each consumer's gate the second.
- [[estate-gc-fanout-sync]]'s drift check is not wanted any more: the copies leave instead.
- Taken on 2026-10-28 by manamesh (msa2, nas, kopia) and by probepi, wallpi, buildpi and watchpi
  ([[press-runs-itself]] #31); nixci and forgepi take it in #35.

## Alternatives considered

- **Copies kept equal by a check** (ADR-0079, [[estate-gc-fanout-sync]]): drift becomes visible,
  not impossible, and every change is still one change per repo.
- **manamesh itself as the input:** no new repo, and its mirror on msa2's GitLab would serve
  forgepi — but every box would fetch the 30 MB estate tree per pin, every machine that builds a box
  would need read access to the whole private estate repo, and a change to manamesh's layout could
  break a box's build.
- **estate-lib private, with a read token on every builder:** the same repo, at the price of a
  credential in sops for each machine that builds a repo and both GitLabs' job tokens — several
  YubiKey sessions now, and a token for each new builder after.
- **A push-mirror on msa2's GitLab for forgepi:** §4 to the letter, but one more mirror to watch,
  and a token for each of its readers — it could not be public there, where friends' dev peers read.
