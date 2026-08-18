# 66. Fast-follow train: drain sessions, serial merges, per-class soak

- Status: Superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — the update machinery retired; see [[retire-renovate-and-train]]). Was: Accepted (design reviewed with Daniel before implementation)
- Date: 2026-08-02
- Deciders: Daniel — target: "Updates one by one not everything at once, but without
  waiting for ages. Important updates can get an extra soak"; adaptation: "once all PRs for
  the day are drained → stop the poll. This way a day's updates flow in at a determined
  window and there is no churn afterwards"
- Amends: [0049](0049-tiered-update-automation.md) /
  [0056](0056-daily-update-cadence-safe-t1.md) (cadence + soak dials only — every serial
  invariant survives)
- Amended by: [0069](0069-attended-update-sessions.md) (2026-08-06 — a drain session now
  starts at the button (train-start raises the flag after discovery), the per-class soak
  table flattens to 5 with `extra` 25 surviving, and a young pin debt also holds the
  flag; anchors, the drain trigger and every serial invariant survive)

## Context

The train moved one item per 30-minute tick through a flat 25-minute soak — ~2
landings/hour, so a burst day took most of the merge window, worse when hand-merges
interleaved. An everything-at-once convoy draft was **rejected in design review**: merging
item B without re-validation on main+A weakens the merge-on-validated-main property, and
"today something failed" batching was broader than wanted. Daniel's target keeps merges
strictly serial and attacks the *waiting* instead.

The key observation making serial cheap: after item N merges, the rebase pump re-bases and
re-validates item N+1 **during N's soak** (~3–4 min on nixci vs a ≥10-min soak), so N+1 is
mergeable the moment N verifies. The half-hour tick was the bottleneck — never the
serialization.

## Decision

Three moves, all in the train flow; nothing about eligibility, ranking, §1–§5, or the
ADR-0065 gates changes.

1. **Drain sessions instead of a flat clock.** Two Schedule triggers. **Anchors** at
   :05/:35 always run — discovery, foreign-merge chasing, the 2c list, the dead-man
   heartbeat; the anchor baseline *is* the pre-0066 train. A **drain** trigger every 5
   minutes runs only while the `update-train-draining` KV flag is up (an Expression
   condition on `kv()`, verified against the v1.3.29 source; a missing key reads as
   false). The brain emits the flag on every exit: up while a landing is in flight, a
   foreign merge is soaking, or a queue item is minutes from mergeable (pump rebase, CI
   pending, a repaired pin); down when the queue is drained, the estate is red, the stop
   flag is set, or the token is missing — and the errors handler force-drops it, so a
   crashing train degrades to anchor cadence instead of a 5-minute crash loop. Net effect:
   a day's updates flow in one contiguous session, then the poll goes silent.
2. **Serial merges, unchanged semantics, faster follow.** Still one merge per tick, still
   `behind_by == 0` + checks green **on the current main**, pins first, all holds intact.
   Item cadence becomes its soak + ≤5 min instead of + ≤30.
3. **Per-class soak, chosen at merge time.** A `SOAK_TABLE` env (one-line PR to tune)
   replaces the flat SOAK_MIN; the class is computed from the item itself and stored on
   the inflight record, so a table edit never moves a live goalpost:

   | class | soak | members |
   |---|---|---|
   | t0 | 10 min | t0 batches, CI-only, version-invariant refreshes (pod image unchanged until the pin) |
   | t1 | 13 min | t1 compose bumps, kokoro's solo lane, the netbird canary, games — and the foreign-merge default |
   | pin | 13 min | pin/<svc> landings (§4 probes ride on top) |
   | build | 20 min | build-input phase-1 (trio + tts + whisper) — the rebuild chain's hidden entropy |
   | extra | 25 min | any PR Daniel hand-labels `update/extra-soak` |

   The §4 probe bar extends any soak until the probes re-prove function; the 90-minute
   timeout stays the loud stop.

## Consequences

- Throughput ≈ 4 items/hour at the standard class (a 12-item day ≈ 3 h), each item still
  individually merged, individually soaked, individually receipted and attributed.
- Idle and parked states cost ≤2 executions/hour (anchors) — no churn after the drain.
  Resume-from-idle latency is ≤30 min (the next anchor); mid-drain latency is ≤5 min.
- The `services_update-train` dead-man keeps its ≥2-pushes-per-hour diet from anchors
  alone; drain ticks only add beats.
- Degradation story: any drain-trigger surprise (kv() semantics, condition failure)
  reverts behavior to exactly the pre-0066 train. The flag is observable and overridable
  in the KV store (`update-train-draining`).
- Hand-merge timing vs tick minutes stops mattering in practice: a raced merge costs the
  train one §0 skip and the race resolves within a drain tick.
