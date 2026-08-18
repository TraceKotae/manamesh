# 59. claude-code CLI discovery + AI-trio build-input automerge (the train's third dial)

- Status: Superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — the update machinery retired; see [[retire-renovate-and-train]])
- Date: 2026-07-30
- Deciders: Daniel ("have claude updates picked up by renovate and PR-merged by the
  train; no new machinery; no longer soak")
- Amends: ADR-0056 (lifts its deferred "full t1 handover" alternative — scoped to the AI
  trio, not generally), ADR-0049 (exercises the promotion rule; renovate.json gains a
  custom manager)

## Context

**The `@anthropic-ai/claude-code` CLI pin never had an update path.** All three AI-pod
Dockerfiles pin it via `RUN npm install -g @anthropic-ai/claude-code@2.1.170` — a value
chosen once for `app/claude` on 2026-06-11 (#78), copied by `app/obsidianai` (#144) and
`app/claude-usage` (#217), and never moved since: `git log -G 'claude-code@'` shows only
the three file-creation commits. Upstream was ≥50 patch releases ahead at discovery
(2026-07-30). All three Dockerfile comments claim "Renovate's npm manager bumps this" —
false twice over: `enabledManagers` never included `npm`, and the npm manager reads
`package.json` files, not `RUN` lines. The gap was undocumented (not in
KNOWN-DEFERRED-TODOS) and invisible by construction: the per-service build-input groups
DO bump these images' other inputs (base digests, fastapi — #548/#626), so the pipeline
looked covered while its actual payload was frozen.

Why it bites: `claude-usage`'s CLI owns the OAuth refresh dance the whole usage meter —
and with it the ADR-0050/0051 Fable gating — rides on; a frozen CLI ages against a
moving auth surface and fails *silently* until it fails *terminally*. The security/bugfix
stream for the binary that runs with `bypassPermissions` over Daniel's vaults was
likewise dead.

ADR-0056 had deliberately deferred automating build-input t1 ("the train should land
safe t1s for a while first, and driving GitLab rebuilds + pin-chasing is its own
design"). Both preconditions have since been met: the train has operated since 07-21 and
runs the daily shape since 07-28, and amendments #4/#6/#7 built precisely the
pin-chasing machinery the deferral was waiting on — pins merge first-priority, stranded
pins self-recover via update-branch, landings verify against reporter freshness through
a 25-minute green soak.

## Decision

**Renovate discovers the CLI pin via a `custom.regex` manager; the three AI-pod
build-input groups become the train's own queue, end-to-end.** No new machinery: one
config block, one tuple + predicate in the existing train brain, standard 3-day soak
(Daniel declined a longer one).

1. **Discovery** (`renovate.json`): a `customManagers` regex entry matches
   `claude-code@<ver>` in `app/*/Dockerfile` (wide on purpose — any future image
   embedding the CLI is auto-discovered) and the `claude-code/<ver>` User-Agent mirror
   in `app/claude-usage/app/usage.py` (the meter impersonates the CLI against the
   undocumented usage endpoint; same PR = the two can never skew). `enabledManagers`
   gains `custom.regex`; the three per-service group rules match it, so CLI bumps land
   in the existing "claude / claude-usage / obsidianai build inputs" t1 PRs — atomic
   with whatever pip/base bumps are pending.
2. **The trio carve-out** (`update-train.yaml`): the merge gate widens from
   `deploy_spec_only(diff)` to `train_ridable(diff)` = deploy-spec-only **or** a diff
   whose every path lies under exactly ONE of `app/claude/`, `app/claude-usage/`,
   `app/obsidianai/`. Single-service is enforced by the predicate itself
   (`len(owners) == 1`), not assumed from grouping — the one-service-per-push rule the
   GitLab 19.2.0 regression demands holds mechanically even against a hand-labeled or
   regrouped PR. The once-daily "waiting on you" nag uses the same predicate, so trio
   build-input PRs stop appearing in it. Phase 2 needed nothing: `pin/<svc>` PRs already
   ride pins-first with stranded-pin self-recovery (ADR-0056 am. #4).
3. **Scope is per-service, not per-dependency.** The gate sees paths, not packages —
   so the trio's fastapi/uvicorn/base-image bumps now automerge too. Deliberate: those
   are the *lower*-risk half of what these groups carry, and a per-dep gate (inspecting
   patch hunks for the claude-code pattern) would make the same group PR flip between
   train-owned and human depending on what else Renovate had pending — flappy, and
   bespoke in exactly the way the estate avoids.
4. **Majors stay human.** No trio rule matches `major`, so a claude-code 3.x falls
   through to the dashboard (t2 label, approval tick) — and arrives as **one PR spanning
   all three Dockerfiles**, the same shape as any shared-dep major (python-alpine).
   Hand-split per service before merging; never merge it as-is.

## Why automerge is right here (the argued case)

The estate's own bar (ADR-0056): the train merges what is *machine-visible in failure*.
Per pod:

- **app/claude** — the loop is fully closed: the pin landing restarts the pod, the
  startup selftest does a real pinned-model generation through the new CLI, Gatus
  asserts `selftest.status != fail` every 2 min, and a red endpoint both blocks further
  merges and fails the in-flight landing into the 90-min stop-flag + ntfy. A CLI bump
  that breaks print-mode JSON stops the train loudly, ~minutes after deploy.
- **app/claude-usage** — `/healthz` (the Gatus `claude-usage-credential` probe) proves
  the CLI-owned refresh path against the live credential; breakage pages on the next
  refresh cycle. This pod is also where *not* updating hurts most — the status-quo
  failure mode this ADR removes.
- **app/obsidianai** — the honest residual. Start failures quarantine + page via the
  deploy reporter; post-start CLI breakage is behavioral only: failed jobs error-reply
  in the Matrix room, and the 07:00 briefing is a de-facto daily E2E. Accepted: blast
  radius is Daniel-only convenience, its runner exercises different CLI flags
  (stream-json) than app/claude's selftest, and recovery is a one-click pin revert.
  The alternative — keeping just obsidianai human — would leave the shared-pin trio
  updating on two different clocks for a marginal detection gain.

Residual accepted for all three: a failed GitLab rebuild (pytest red, registry hiccup)
means phase 1 merges but no pin ever arrives — the Dockerfile runs ahead of the deployed
image. Benign direction (stale, not broken), visible in GitLab's pipeline mail, and
self-healing: the next CLI release re-bumps and re-builds. The train deliberately gains
no pin-expectation tracker — that would be new machinery for a rare, self-correcting,
low-harm stall.

## Consequences

- The human loop shrinks again: t2 decisions, non-trio build-input passes, t1-manual.
  The trio's ~weekly CLI patches land unattended, three single-service chains of
  merge → rebuild → pin → deploy → verified receipt, ~90 min each.
- The three Dockerfile comments still say "Renovate's npm manager bumps this" — now
  merely imprecise (Renovate does bump it; the manager is custom.regex). Deliberately
  NOT fixed in the arming PR: a triple-Dockerfile comment push is the exact
  multi-service shape the GitLab regression punishes, for zero functional gain. Correct
  each opportunistically with that service's next functional Dockerfile change.
- First live exercise expected immediately: the arming merge triggers the rebase-pump
  Renovate run, which discovers ~7 weeks of CLI releases and opens the trio PRs against
  the 3-day-soaked newest version.
- Promotion of further services into `AUTO_BUILD` stays the ADR-0049 one-rule-PR
  pattern, earned by that service's observability depth — nextcloud (friend-facing,
  stateful) is explicitly not a candidate until it has a claude-api-grade post-deploy
  probe.

## Alternatives considered

- **Argue against automerge / keep the human two-phase** — rejected: the human pass is
  what produced a 7-week freeze; for this dependency the loud failure mode (a bad bump,
  caught by selftest/probes within minutes) is strictly preferable to the quiet one (no
  bump, discovered at credential death).
- **Per-dependency gate** (train inspects patch content for claude-code-only hunks) —
  rejected: flappy for mixed group PRs, bespoke pattern-matching in the merge path, and
  it re-derives what the per-service path scope already guarantees.
- **Generalize to all build-input groups** — deferred, unchanged from ADR-0056: the
  trio is where the post-deploy nets are; wider automerge is bought per-service by
  observability, not granted by precedent.
- **A longer soak / dedicated cadence rule for the CLI** — proposed, declined by Daniel
  ("no longer soak period needed"): the standard 3-day release soak plus the train's
  serial landing bar is the whole gate.
