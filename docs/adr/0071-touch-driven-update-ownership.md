# 71. Touch-driven updates: one press opens every lane, and the forge pair gets an owner

- Status: Superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — the update machinery retired; see [[retire-renovate-and-train]])
- Date: 2026-08-10
- Deciders: Daniel — target: "I want one manual update mechanic — that's the train. […]
  Train touch → all PRs open, including for other repositories (requires ticked dash
  right now) → automerge per train rules, attend gitlab etc."
- Amends: [0049](0049-tiered-update-automation.md) (the t2 propose-time tick retires —
  the `update/t2` label + the train's veto + a deliberate merge are the whole gate) /
  [0070](0070-self-hosted-forge-for-architecture-repos.md) (the forge pair — `forgepi` +
  `nixci` — gains the update owner that ADR left open)
- Anchors: [0069](0069-attended-update-sessions.md) (press-only discovery — unchanged,
  and now the one igniter for *both* GitLab instances), 0057/0070 (self-control
  invariant: the new lane is hosted and gated off the forge)
- Amended 2026-08-11 — **flow control** (Daniel, watching the first post-flip press
  open 7 MRs whose every train merge would re-gate the other 6): `prConcurrentLimit`
  on all three lanes — set to 3 at first, **raised to 5 the same day** (Daniel's second
  look after watching the first drain: more queue lookahead per press, still ~4 rebase
  waves per landing instead of 6+). "One press opens every lane" becomes "one press
  opens the *queue*, five MRs at a time" — the in-flow pump refills a slot the moment the train
  lands an item, `prPriority` stacks the conveyor t0 > t1 > t2/majors so automation
  food always opens first, the dashboard's rate-limited section is the visible
  overflow, and the limit never closes an existing MR. The tick stays dead: this is
  flow, not a gate — distinct from the #513 rationing pathology (cron-time, no risk
  signal, nobody present) because every press has a human by definition. Known
  residual, accepted: attend-class MRs left sitting can hold slots between sittings,
  delaying new arrivals until the next attended action clears one. On the forgepi
  lane the cap also naturally sequences the gitlab-ee stop-walk.
- Amended 2026-08-13 — **the attend line moves through `app/forge/`** (Daniel,
  [[gitlab-lane]] — the third t2 promotion, after kestra and netbird on ADR-0065):
  decision point 4 said gitlab-ee version moves wait for a human because a server
  upgrade is a deliberate window with stop-walking rules in force. Every line of that
  walk is now machine-enforced fail-closed, so **stop-safe gitlab-ee minors/patches
  automerge on a green gate**: admissibility by the `upgrade-ticket` gate job (no
  downgrade, no unvisited required stop — computed live against upstream's
  authoritative `config/upgrade_path.yml`, unfetchable = red — and runner pairing
  within 2 minors; drilled red on a fictional 19.99.0 naming stop 19.5), and the
  one-way door by `forgepi-upgrade-preflight` inside the self-update switch (batched
  background migrations = 0 plus a fresh `kopia-backup-forgepi-forge` snapshot bought
  immediately before the pod recreates; refusal fails the unit → red `hosts_forgepi`,
  the current generation keeps serving; drilled both directions 2026-08-13).
  Concurrent minor-stream MRs serialize themselves — all edit the same image line, so
  after one merges the rest sit in conflict until the next press's rebase: one walked
  step per press, in order, which is the runbook's "never cross two stops" as a
  mechanical property. **Attended remains**: gitlab-ee majors, digest-only refreshes
  of either pod image (no version path for the ticket to judge), and the netbird
  sidecar. Promotion evidence: recreated forgepi !33 (gitlab-ee 19.2.1 → 19.2.2).

## Context

The GitHub exit left exactly two repos outside every update mechanism: `manamesh/forgepi`
(the forge's own box — its `gitlab-ee` pin is the **birth pin**, never bumped, and its
`flake.lock` has never moved since init) and `manamesh/nixci` (whose `gitlab-runner`
rides the nixpkgs module default with no override — the sole runner gating **both**
GitLab instances). Measured 2026-08-10:

- Both servers run **19.2.1-ee in lockstep**; msa2's own runners match at 19.2.1 (that
  pin is Renovate-t2 in this repo). The nixci runner is **18.11.3 — a full major behind**
  the servers it gates, outside GitLab's "runner major.minor should stay in sync" policy.
- The skew is not fixable from stable: **nixpkgs `nixos-26.05` carries gitlab-runner
  18.11.3; only unstable has 19.1.1.**
- GitLab requires upgrade stops at x.2/x.5/x.8/x.11 (never cross two at once —
  `update-guide.md`), and security backports cover only the **current + two previous
  minors**: quarterly is the hard floor for the server pin.
- The server↔runner pairing constraint was stated **nowhere durable** — a task file and
  one commit message ("follows the server"), not an ADR, not machinery.
- Estate posture (ADR-0069): **zero clock-driven proposers.** Every Renovate run fires
  from a press; the pin-bot fires from merges. Meanwhile the t2 dashboard tick meant a
  press opened t0/t1 MRs but t2 items waited for a *second* human action before even
  existing as MRs — three gates (press, tick, merge-veto) where two carry the safety.

Two shapes were considered for the forge pair and rejected: **full train integration**
(teach `decide()` a second instance — rejected: the pair's surface is t2-dominated, so
the train would merge almost nothing there, at the cost of widening a freshly rebuilt and
soaked flow) and **daily scheduled discovery with attended merges** (rejected by Daniel
as incoherent: "attended or daily discovery are two things — if we discover daily →
unattended"; it would also be the estate's first clock proposer, buying freshness the
press already provides).

## Decision

**One press opens every lane, on both instances; labels — not ticks — are the gate; the
forge pair automerges below an attend line that keeps `gitlab-ee` human.**

1. **`dependencyDashboardApproval` retires estate-wide.** At a press, every pending
   update becomes a real MR — majors, the t2 risk list, `lockFileMaintenance` included.
   The merge gate is unchanged and verified independent: the train merges only labeled
   `update/t0` / clean `update/t1` (`update-train.yaml` label-allowlist), `update/t2` is
   its absolute veto, and an unlabeled MR matches no lane and sits. `lockFileMaintenance`
   gains an explicit `update/t2` label — before this it carried none and the global tick
   was its only gate. The dashboard issue remains as overview and the
   closed-PR/recreate-branch machinery; its Pending-Approval section is empty forever by
   design.
2. **The forge pair's owner is a second, press-fired Renovate lane against msa2's
   instance.** `RENOVATE_REPOSITORIES` lists exactly `manamesh/forgepi` +
   `manamesh/nixci` — no autodiscovery, no schedule; the estate keeps zero clock
   proposers. Venue: a `renovate` job in the forgepi repo's CI, `tags: [nix]`, so it runs
   on nixci's fenced runner (`allowed_images` already admits `renovate/renovate*`) —
   hosted and gated off the forge, per the self-control invariant. Ignition: the train's
   session opener fires it as a second pipeline-trigger call beside the forge one.
3. **Automerge below the attend line** (msa2 lane only): lock-file maintenance, digest
   refreshes, patches, and `gitlab-runner` bumps merge on a green gate
   (merge-when-pipeline-succeeds). The msa2 bot therefore holds merge rights on exactly
   those two projects — a deliberate, recorded contrast to the forge bot's
   Developer-cannot-merge posture. Safety floor: forgepi's self-update refuses any
   switch that would build heavyweight derivations locally and **fails loudly** into the
   `hosts_forgepi` tile (chain drilled 2026-08-10); nixci MRs are gated by msa2's
   untagged lane before merge.
4. **The attend line is `gitlab-ee` version moves.** They open at the press and wait for
   Daniel — a server upgrade is a deliberate window (forge briefly down, estate deploys
   paused, tiles red, stop-walking rules in force). The upgrade runbook ships with the
   forgepi machinery PR.
5. **`gitlab-runner` comes from a `nixpkgs-unstable` input in nixci** — the only way to
   close the major skew (stable's ceiling is 18.11.3). If unstable proves unreliable,
   pivot then; the skew watcher is the failure signal.
   → **Pivoted 2026-10-27**: unstable stood on 19.2.1 for eleven weeks and held both GitLabs
   on 19.4; nixci's runner is GitLab's own release binary since, moved by the press as GitLab's
   pair ([ADR-0075](0075-store-built-images.md)'s amendment of that date). The watcher never
   got a runner arm.
6. **The pairing becomes an invariant with a tooth**: a skew watcher on msa2 (the
   `gitlab-mirror-watch` mold — timer → state file → failed unit → health publisher →
   Gatus → ntfy) with three arms: forge↔msa2 server-version divergence, runner↔server
   major skew, and forge-behind-upstream (public tag read, consuming-never-hosting §9
   posture — the arm that still fires when *both* instances rot). Thresholds set at
   build.

## Consequences

- The t2 decision point moves from "tick to propose" to "merge or don't" — one surface
  (open MRs) instead of two. The briefing's "still unticked" sentence goes quiet
  permanently (its parse is fail-soft, measured); pending t2 decisions surface in its
  open-PR listing instead.
- The netbird canary-then-fleet interlock degrades from tick-order to **merge-order
  procedure**: the fleet MR now opens beside the canary's, the train's veto still keeps
  the machine out of it, and the rule text carries the order. Accepted for one-semantic
  simplicity.
- Open t2 MRs rebase on every pump (`rebaseWhen: behind-base-branch`) — accepted cost.
- The forge pair advances only at presses, like the rest of the estate; the watcher's
  upstream arm is the guard against silent rot, and the runner override means routine
  lock bumps now move a gate-critical binary — gated, automerged, watched.
- Machinery ships as three follow-up changes, each its own PR: **nixci** (unstable
  override + `renovate.json`), **forgepi** (`renovate.json` + the `renovate` CI job +
  upgrade runbook + the bot user; the PAT mint on msa2 is Daniel's), **manamesh** (the
  session opener's second trigger + the skew watcher). Until they land the forge pair's
  owner remains Daniel by hand — now written down, with this ADR as the plan of record.

## Alternatives considered

- **Full train integration** and **daily scheduled discovery** — rejected above.
- **Manual cadence + slip signal only** — rejected: "drifting is not an answer" was this
  decision's opening premise, and prose cadences are how the pair got to never-bumped.
- **Keeping the tick only for the netbird fleet** (as the ordering interlock) —
  considered, dropped: one proposal semantic beats a special case; the veto still blocks
  machine merges, so the interlock's loss is order, not safety.

## Amendment (2026-08-15): flake.lock leaves Renovate — the press itself opens the lockfile MR

Decider: Daniel — the [[one-press-estate-update]] arc continues; [[flake-lock-press-job]]
is the executing child. This ADR's premise was *one press opens every lane*; flake.lock
was the one lane a press could not reliably open, and the reason turned out to be a
property of Renovate's config surface rather than of the lockfile.

**The finding.** `renovate.json` cannot see `CI_PIPELINE_SOURCE`, so Renovate cannot tell
a press from the train's in-flow pump. Its two cadence primitives both fail the lockfile
under this ADR's model:

- A **schedule window** is an *instantaneous* check — an update happens iff a run lands
  inside the window, with no missed-window tracking. nixpkgs moves daily, so a windowless
  `lockFileMaintenance` MR reopened at the next pump after every merge, and the Friday
  window existed only to hide that treadmill. It also never had the behaviour the docs
  claimed for it ("the lockfile PR appears at the first session on/after a Friday"):
  press on a Tuesday and the window simply is not open.
- **`minimumReleaseAge`** cannot substitute. For versions the candidate set is a growing
  list of immutable timestamped releases, so an age gate costs lag. For a lockfile there
  is ONE mutable candidate whose timestamp resets on every upstream movement — indefinite
  starvation, structurally. Not to be re-proposed for anything digest-shaped.

**The decision.** `lockFileMaintenance` is disabled. `ci/flake-lock/open-lock-mr.py`, a
gate job admitted at **the press and nowhere else**, runs `nix flake update` at a press and
force-pushes one branch `flake-lock/nixpkgs` carrying one MR labelled `update/t2`. The
pin-bot (ADR-0031) is the mold: CI job + token + branch + MR, idempotent, no-op opens
nothing. **Reopen cadence now equals press cadence by construction** — the pump cannot fire
the job — which is the property the Friday window was faking.

**"The press" needed defining before it could be a door, and this is the amendment's
second finding.** The obvious rule, `CI_PIPELINE_SOURCE == "web"`, is wrong: train-start's
press and update-train §2b's in-flow pump issue the **same** trigger call with the same
token on the same ref, so `trigger` means "press OR pump" and `web` means "the forge UI
button only". Web-only would have excluded the pump correctly and *also* excluded the hub
button — shipping a lane that this ADR's own primary press never fires, which is the
#738→#752 class (looks promoted, nothing rides it). So the distinction is made explicit
where it actually exists: **train-start sends `variables[PRESS]=1`, the pump does not**,
and the job admits `web` or `trigger && $PRESS == "1"`. The variable, not the source, is
what says *once per session* rather than *once per merge* — and it is now available to
every future lane that needs the same distinction. `renovate` itself is unchanged and
still takes the whole `trigger` door, because re-basing the queue IS the pump's job.

Unchanged on purpose: the tier and the merger. flake.lock stays `update/t2`, an absolute
veto in the train, merged by a human with `update-guide.md`'s loop. Only the *creator*
moved. Teaching the train to merge it is [[nixpkgs-lane]], and it is sequenced second
deliberately — building the merge half against a creator about to be replaced would mean
building it twice.

**Three things this cost, recorded because they generalise:**

- **A bot branch's NAME is machinery.** Three kestra flows declare a `BOT_BRANCHES` prefix
  tuple (`train-start`, `update-train`, `updates-briefing`); a branch outside it is never
  rebased by the residue sweep and never appears in the morning briefing — it rots
  silently between presses. The obvious economy, naming it `pin/flake-lock` to ride the
  existing tuple, was rejected on measurement: ~12 pin-specific paths in `update-train`
  (§0c's stranded-pin collector, §1's `pin_shape`, the debt watchdog) key on that prefix,
  and **both** bucket tests read `pin/` *before* they read `update/t2` — so the MR would
  have been announced every morning as the train's while waiting on a human forever.
  A new prefix in all three tuples, in the same change, is the shape.
- **The replacement failure signal is weaker than the one it retires, and that is stated
  rather than papered over.** Renovate's Awaiting-Schedule visibility goes away with the
  window. The job cannot take its place with a hard red: Gatus's `forge-gate-manamesh`
  probe reads `/pipelines?ref=main&scope=finished&per_page=1` and filters on **ref only**,
  and a `web` pipeline lands on ref `main` — so a hard-failing press job would become the
  latest finished main pipeline and page *"deploys are PAUSED"* when deploys are fine.
  (The task's own handover asserted the opposite; the measurement corrected it.) The job
  is therefore `allow_failure: true` like its `renovate` sibling, and the signal is the
  red job in front of whoever pressed — sound only because `web` is a human-only door.
  Making a hard red available by narrowing that probe to `source=push` is filed as
  [[forge-gate-probe-source-filter]], not smuggled in here.
- **A second consumer of an existing credential is a coupling, not a saving, unless it is
  written where the rotation happens.** The job authenticates as `RENOVATE_TOKEN` rather
  than a fourth bot token — one propose-only Developer identity, two programs, which is
  honest about the role. The cost is that rotating it now breaks two jobs, so the warning
  sits at both of them in `ci/forge-gate.yml`, not only here.
