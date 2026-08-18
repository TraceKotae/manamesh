# 56. Daily update cadence + safe-t1 handover (the train's second dial)

- Status: Superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — the update machinery retired; see [[retire-renovate-and-train]])
- Date: 2026-07-28
- Deciders: Daniel
- Amends: ADR-0049 (the weekend shape — Friday t0 batches; exercises its "a later phase
  hands the train t1 merges" clause)
- Amended by: [0069](0069-attended-update-sessions.md) (2026-08-06 — the discovery crons
  and the push-to-main rebase pump are gone: discovery happens at the button, the pump
  rides in-flow in the train; every tier/gate rule here survives)

## Context

Three findings from the first full ADR-0049 week (2026-07-21 → 07-27):

1. **The train never merged anything — a config/design mismatch, not a malfunction.** Its
   eligibility gate skips any PR behind current `main` ("stale base — renovate re-push
   soon"), but `renovate.json` set no `rebaseWhen`, and Renovate's default rebases only on
   *conflict* (this repo deliberately has no branch protection and no Renovate automerge,
   so `auto` degrades to `conflicted`). The Friday t0 batches (#608, #611) went behind
   `main` the moment unrelated work merged and stayed permanently ineligible; two daily
   discovery runs rebased nothing. `update-guide.md`'s "Renovate force-pushes each branch
   in place, so PRs never go stale" described an intent the config never implemented. The
   failure is structural: any batch strands as soon as anything else lands first —
   including the train's own first merge stranding the second batch item.
2. **Friday batching concentrates risk and restarts where they hurt.** The weekend-shape
   rationale ("a batch's fallout should land when there is time to care") predates the
   verification depth built the same week — deploy-reporter, function-level probes,
   flow-outcome heartbeats. Breakage now pages within minutes and a bad commit quarantines
   itself; weekday fallout is an evening non-event. Meanwhile the batch delays the digest
   *security* stream by up to 7 days, restarts many pods in one morning, and parks any
   fallout at the weekend's doorstep.
3. **GitHub cron drift is 3–4 h, not ~2.5 h.** Post-#605 actuals on the 03:23 slot:
   06:17–07:19. Any design that needs a cron to hit a window is fragile — the before-10am
   Friday windows survived on drift magnitude, and "the queue materializes before the
   06:37-Berlin briefing" is unreachable by cron placement at all.

Separately: t0 was never the human load. The accumulating weekly labor is **t1**, and
ADR-0049 explicitly reserved the dial: "a later phase hands the train t1 merges."

## Decision

**Updates flow daily; the train merges everything whose failure modes are machine-visible
AND whose diff is deploy-spec-only. The dashboard (t2), the rebuild→pin two-phase class,
and judgment-requiring packages stay human.**

1. **t0 goes daily.** The Friday schedules on both t0 batch rules are dropped; digest
   refreshes and CI-action pins arrive whenever discovery finds them, and the train merges
   them the same morning. The rolling batch branches stay (a day's batch is small).
   `lockFileMaintenance` stays weekly Friday — it is t2 and benefits from weekend review.
2. **`rebaseWhen: behind-base-branch` (global).** Renovate re-pushes any bot branch behind
   `main` on its next run; the train's stale-base skip becomes a wait, not a deadlock.
3. **Discovery cron 03:23 → 04:05 *and* 12:05 UTC.** Nominally after the kopia window
   (03:05–03:55) — but cron order is documentation, not enforcement, under drift. The
   *enforced* updates-after-backups coupling stays estate-side, where it already lives:
   the train's merge floor is 07:00 UTC (hours past the backup window) and its preflight
   requires every Gatus endpoint green, `backups/nightly` included — a failed backup night
   parks the train on its own. *(Amended same day: originally the 12:05 run also existed to
   un-strand the queue's second item — a ~2-merges/day cap Daniel rejected on sight. The
   cap's real cause was rebase scarcity, so renovate.yml now additionally runs on every
   push to `main` — the rebase pump: each merge immediately re-bases the stranded
   remainder and the train lands one item per hourly tick, ~10/day in-window. Renovate
   remains the only writer of its branches; GitHub's update-branch API from the train was
   rejected because a foreign commit marks the branch human-modified and wedges Renovate.
   The crons are pure discovery cadence now.)*
4. **Safe-t1 handover.** The train's eligible set widens from {t0, `pin/*`} to
   {t0, `pin/*`, t1} — under the *unchanged* path gate: deploy-spec-only diffs (`app/`,
   `.github/workflows/`, `ci/`), zero image-input paths. That gate is exactly what splits
   t1: compose-only version bumps ride the train; build-input groups
   (Dockerfile/app-src → GitLab rebuild → `pin/<svc>`) remain the human two-phase class.
   Merge order per tick: pins first (they complete an in-flight two-phase update), then t0
   (the security stream), then t1; oldest first within a class.
5. **`update/t1-manual` — auto-created, never train-merged:** `factoriotools/factorio` and
   `ghcr.io/felddy/foundryvtt` (a version bump bounces a game pod; occupancy is human
   knowledge the train does not have — ADR-0049's "game-server special rules" carried
   forward). These PRs still auto-create post-soak and are merged at leisure, exactly like
   t1 before this ADR. The train treats the label as a veto even if `update/t1` is also
   present. *(Amended same day: `jamesread/olivetin` was initially in this set for its
   phantom-tag history — #539/#615, Docker tags without a matching GitHub release. Daniel
   returned it to the train lane on 2026-07-28: a phantom is a broken-build risk, not a
   stateful one, and the games-control probe plus the train's landing soak are the
   accepted detection.)*
6. **The daily nag and the briefing follow the split.** The train's once-daily "waiting on
   you" list and the briefing's "yours" bucket now mean: t2, build-input t1, and
   t1-manual. Safe t1s are counted and spoken as the train's own queue.

*(Amended same day #2 — the cadence dials, set after watching the maiden morning crawl:
ticks go 30-minute (`:15/:45`, still offset from taskmesh's `:00`, still skipping 03–04
UTC) and the merge window widens to **07:00–19:00 UTC**. Receipts alternate with merges,
so 30-minute ticks ≈ one merge per hour; across the 12-hour window that is an ~11/day
ceiling, up from ~4–5. The 19:00 cutoff trades the original "clear of friends' evenings"
margin down to 21:00 Berlin — accepted; game-server versions were already human-gated via
`update/t1-manual`, though t0 digest batches can still bounce a game pod inside the wider
window.)*

*(Amended same day #3 — receipt-to-merge fall-through + the literal landing bar, Daniel's
call after watching foreign receipts eat alternate ticks: a tick that has just VERIFIED a
landing — the train's own, a foreign one, or the once-daily nag — now falls through to
merge the next eligible PR in the same tick. Throughput becomes one merge per 30-minute
tick with the serial invariant untouched: a merge still only ever follows a
fully-verified landing, one item in flight, ever. The landing bar is simultaneously
strengthened to what this ADR's parent always claimed: "deploy carries the sha" now
additionally requires **every `deploy_<host>` reporter to have pushed after the merge** —
the ref moving is not the hosts applying. A landing slower than a tick (large image
pulls, wide pod-restart fan-outs) simply keeps its slot for another tick; the 90-minute
stop-flag timeout remains the loud backstop.)*

*(Amended same day #4 — stranded-pin recovery, designed with ADR-0057's first live
two-phase cycle: a `pin/<svc>` PR is cut from the **deployed** sha at build time, and the
merge→gate→deploy→mirror→build transit is ~30–60 min — one to two ticks — so any other
merge in that window strands the pin behind main. Nothing repaired that on its own: the
rebase pump touches only renovate's branches, and pin-bot re-pushes only on that service's
next build, which silently stalled phase 2 of the two-phase flow until a human noticed.
Now the tick that finds a stale pin calls GitHub's **update-branch in merge mode** — an
additive merge commit, deliberately never a force-push (Daniel's call) — and then HOLDS
instead of merging other work (which would re-strand it); the re-greened pin merges at
the next tick, pins-first. A pin that cannot update (a genuine conflict) or fails its
checks never parks the train: it is receipted for the human and the queue rides on.
Renovate branches are structurally excluded — update-branch would mark them
human-modified and wedge Renovate's rebase management, the long-documented rejection.)*

*(Amended same day #5 — the cadence dial, turned the same afternoon am. #4 landed
(Daniel's call, explicitly also a stress test of it): ticks go **15-minute**
(`:05/:20/:35/:50` — quarter-hours shifted +5 to keep am. #2's offset from taskmesh's
`:00` hourly sync). The serial invariant never depended on the clock — a tick with an
unverified landing chases and exits, so faster ticks only shrink the idle gap between a
verified landing and the next merge (~15 → ~7.5 min average) and throughput becomes
landing-bound rather than tick-bound. The enabling condition is am. #4: with main now
able to move every 15 minutes against a 30–60-minute pin transit, stranding is the
NORMAL two-phase path — strand → 🚂🔧 update-branch → merge next tick — instead of a
silent stall. ADR-0057's free self-hosted minutes absorb the extra pump re-greens this
cadence provokes; on the old metered satellites this dial would have been unaffordable.)*

*(Amended same day #6 — `SOAK_MIN` 15 → 25, closing the day: live observation — the
silent 13:35Z tick — showed the T+15 receipt structurally misses the soak boundary,
because the merge happens seconds after tick start, so the following tick computes
~14 min 53 s < 15 and every landing verified at T+30 anyway, boundary left to jitter.
25 makes the two-tick landing deterministic and widens the verified-green window from
~15 to ~25+ minutes, buying back the attribution margin the 15-minute cadence had
thinned: a bad change now gets ~25 minutes of estate-green scrutiny — several probe
cycles — before the next train merge can stack on top. Same landing wall-clock as the
observed de-facto behavior, so zero throughput cost. This also corrects am. #5's
"landing-bound at ~15 min" expectation: the soak, not the tick, paces a merge chain —
the train self-chains at one merge per 30 minutes; 15-minute ticks still buy fast
foreign receipts, pin recovery, and scheduling granularity.)*

*(Amended same day #7 — ticks return to **30 minutes** (`:15/:45`, am. #2's offsets),
closing the cadence story: once am. #6 made the soak 25 minutes, every mid-chase
quarter-hour tick was structurally silent — the soak, not the clock, paces a merge
chain — so the 15-minute cadence was buying only earlier foreign-advance noticing and
faster pin recovery, at double the tick/pump traffic on the serial nixci runner. 30/25
is the harmonic pair: every tick can verify a landing with ~5 minutes of boundary margin
and fall through to the next merge in the same pass. Steady state: one merge per 30
minutes, deterministic receipts, zero structurally-silent ticks; pin recovery (am. #4)
widens to at most +30 minutes per phase, still receipted.)*

## Consequences

- The human loop shrinks to: t2 dashboard decisions, build-input two-phase passes,
  game-server/olivetin versions, and reading receipts. Fridays keep only the lockfile
  review; there is no batch day anymore.
- The digest security stream lands within ~a day of upstream instead of within a week.
- The serial invariant is untouched: one merge per tick, one item in flight, a 25-minute
  green soak (am. #6; was 15), estate-green preflight. Daily cadence just gives the walker
  more chances to walk.
- Renovate now force-pushes rebases whenever `main` moves, so open bot PRs re-run
  flake-check a few extra times a day. Accepted.
- The train remains exactly as blind as Gatus (ADR-0049): services with coverage gaps keep
  their build-input updates human via the path gate — nothing widens for them.
- The maiden train merge is still an unexercised code path (PUT `/merge`, Workflows-RW
  token). First live proof expected the morning after this lands: rebased #608, then #611.

## Alternatives considered

- **Event-driven "Renovate after backups"** (estate fires `workflow_dispatch` when kopia
  finishes) — rejected: deploy hosts stay read-only toward GitHub (ADR-0031/0049 posture),
  and the merge-side gates already enforce the ordering that matters. A cron nudge plus
  the existing preflight is the whole requirement.
- **Ungrouping t0 into per-image PRs** for perfect attribution — rejected for now: the
  batch is the long-sanctioned digest class, and a daily batch is small enough that
  attribution is rarely ambiguous.
- **Full t1 handover including rebuild→pin cycles** — deferred, per ADR-0049's own
  promotion rule (proven operation buys automation): the train should land safe t1s for a
  while first, and driving GitLab rebuilds + pin-chasing is its own design (the GitLab
  19.2.0 one-service-per-push regression lives exactly there).
- **Keeping Friday t0 but fixing only the rebase** — rejected: it repairs the deadlock but
  keeps the concentrated restarts, the delayed security stream, and the window-vs-drift
  fragility for no benefit the estate still needs.

---

*(Amended #8, 2026-07-31 evening — **the night window**: Daniel's call after the first
full ADR-0061 day: "lets adapt the times the train is running. 7am utc - 2am utc (next
day)". `MERGE_WINDOW_UTC` 07-19 → **07-02**, wrapping midnight (`in_merge_window()` is
wrap-aware; 2c's daily nag still keys on W_LO alone). The hosts' deploy-pull window
widened in LOCKSTEP (`modules/deploy-pull.nix` onCalendar → `00..02,06..23:00/5:00
UTC`): without pulls past midnight, any 00:xx merge would starve into the 90-min stop —
landings need the estate to APPLY, not just the ref to move. Quiet hours are now
03:00–06:00, still clear of the kopia backup window (03:05–03:55) and the nightly WAN
blips (03:30/04:00); the train's tick cron keeps skipping 03/04 UTC. The 19:00
"friends'-evenings" cutoff is superseded: evening/night pod bounces from t0/t1 landings
are an accepted trade; games alone remain human via the `update/t1-manual` veto.
Boundary case accepted deliberately: a merge at 01:45 whose landing outlives the 02:55
last pull waits for 06:00 and may trip the 90-min stop at the 05:15 tick — loud,
self-diagnosing (ADR-0061 §5), cleared in the morning; the alternative (pulls through
the backup window) was rejected.)*
