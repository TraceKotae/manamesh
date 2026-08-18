# 49. Tiered update automation (the update train)

- Status: Superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — the update machinery retired; see [[retire-renovate-and-train]])
- Date: 2026-07-21
- Deciders: Daniel
- Amends: ADR-0010 (image pinning + Renovate — the "applied deliberately" clause), ADR-0031 (pin-bot — the "nothing auto-merges" consequence)
- Amended by: ADR-0056 (daily cadence replaces the Friday t0 batches; the train additionally merges deploy-spec-only t1); ADR-0071 (2026-08-10 — the t2 propose-time tick retires: a press opens every lane, and the t2 gate is the `update/t2` label + the train's absolute veto + a deliberate human merge. The t2 table row's "Dashboard Pending-Approval" reads accordingly; `lockFileMaintenance` carries an explicit `update/t2` label, having ridden the global tick unlabelled before. The dashboard issue remains for overview and the closed-PR/recreate machinery)
- Amended 2026-08-12 — **the landing bar reads convergence evidence, and the soak anchors
  at confirmed switch** (see the amendment at the end; [[train-landing-evidence]])
- Extends: ADR-0033 (observability — the push/DMS pattern becomes the update-verification substrate), ADR-0041 (Kestra hosts the train)

## Context

The estate applies ~15–20 dependency updates a week. Until now every one of them cost a
human-attended serial pass (merge → watch the ~10-min deploy → verify by hand; build inputs
cost a second pass for the `pin/<svc>` PR), and arrivals came in weekly bursts. 2026-07-20
cleared a rate-limit-era backlog: ~24 passes in one day, most of the wall-clock spent
*waiting*, plus one avoidable quarantine (kokoro's 5.4 GB pull) and one silent breakage
(kestra uid flip) caught late.

Two structural gaps forced the babysitting:

1. **The landing signal lived only on-host.** `state/applied` / `state/quarantined` were
   invisible off-host; a quarantine surfaced only when someone SSHed in. (Closed by the
   deploy-reporter, #551 — Gatus `deploy_<host>` external endpoints, ADR-0033 push pattern.)
2. **CI green is hollow for the most common change class.** nix never opens `compose.yaml`
   (`modules/service-pod.nix` treats it as an opaque store path), so a green flake-check
   means "the repo still builds", never "this digest is good". Real validation happens only
   post-deploy — and the post-deploy verifier was a human. (Closed progressively by
   function-level probes #553 and flow-outcome heartbeats #554.)

`renovate.json`'s 2026-07-20 human-gating (#513) fixed rate-limiting's rationing pathology
but put trivial digest refreshes behind the same tick as a GitLab security stop.

## Decision

**Updates are tiered; the tier decides the gate. Serial landing stays inviolate — one
change in flight, verified landed before the next — but a machine walks the loop for the
tiers whose failure modes are machine-visible.**

| Tier | What | Gate |
|---|---|---|
| **t0** | Same-tag digest refreshes of runtime images (weekly Friday batch PR — the weekend-shaped amendment), CI-action digest pins | No tick. The **train** merges when the estate is healthy and verifies the landing |
| **t1** | Version minors/patches; per-service build-input groups; `pin/<svc>` PRs | PR auto-creates after a 3-day release soak. Human merges at leisure; the train chases and reports every landing. (A later phase hands the train t1 merges; the tier label is the dial) |
| **t2** | Majors, gitlab-ee/runner, kestra+podman versions, netbird sidecar, kokoro, flake.lock, anything stateful | Dashboard Pending-Approval — unchanged `update-guide.md` human loop. **The dashboard is now purely the t2 risk queue** |

Mechanics, in the order they landed:

- **Landing signal (#551):** every pull tick / apply verdict pushes converged-or-staged =
  success, quarantined = failure to Gatus `deploy_<host>` (7h DMS spans the 00–06 UTC
  calendar-quiet window). Quarantines page within minutes instead of being invisible.
- **Verification depth (#553, #554):** function-level pull probes where a 200 could lie;
  outcome heartbeats + end-state assertions for every scheduled Kestra flow (taskmesh
  ADR-0044 pattern generalized).
- **Renovate re-tiering (this ADR's PR):** per-service build-input groups (one PR = one
  service = one rebuild+pin cycle = the one-service-per-push the GitLab 19.2.0 regression
  demands), weekly t0 batches, `minimumReleaseAge: 3 days`, daily 05:00 UTC discovery,
  approval scoped to t2 only.
- **The update-train (Kestra flow `update-train`, scaffolded next):** hourly at :30 inside
  a **07:00–17:00 UTC merge window** (inside the hosts' 06–24 pull window; clear of the
  backup/mute/WAN-blip night and of friends' evenings). Each tick: *preflight* (all Gatus
  green, `deploy_*` converged, no stop flag) → *chase the in-flight item* (deploy tip
  contains the merge SHA → fresh converged push → affected endpoints green through a soak →
  Matrix receipt; failure ⇒ stop flag + ntfy) → *else merge the next eligible PR* (author ∈
  {renovate, pinbot}, label ∈ {t0} or a `pin/*` branch, checks green, on the current main,
  diff inside the tier's path allowlist, ≤1 service's image inputs). One item in flight,
  ever. The train pushes its own DMS heartbeat and its pause is a one-line trigger PR
  (approval-as-code, the gmail-sort precedent).
- **Merge authority:** a dedicated **manamesh-train GitHub App** (Contents + PR write, this
  repo only — the pinbot posture exactly), key in Kestra's sops. Deploy hosts stay
  read-only toward GitHub (ADR-0031's rejection of host-held write credentials stands).
- **The morning voice (updates-briefing, 2026-07-21 evening):** briefing source #3
  (ADR-0046 contract) speaks the queue back every morning at 06:37 Berlin — outstanding
  t1/t2 PRs as plain sentences ("gitlab ee has a major version bump, 19.2.0 to 19.3.0"),
  the still-unticked dashboard items, the train's own queue and stop state, yesterday's
  landings. Pure code; versions only from Renovate's own text.

**The promotion rule (the governance core):** a package moves to a more automated tier
only when its failure modes are machine-visible — kestra after its flow heartbeats soak;
netbird after real version tags + a hello canary group; kokoro after the deploy pre-pull
(KNOWN-DEFERRED-TODOS) removes the timeout trap. Every promotion is a one-rule
`renovate.json` PR citing its evidence. Monitoring depth is the currency that buys
automation.

## Consequences

- The human role collapses to: read the morning briefing / Matrix receipts, merge t1 when
  convenient, and give t2 the full deliberate treatment. A 2026-07-20-sized day becomes
  roughly an hour of genuine engineering.
- ADR-0010's "applied deliberately" is reinterpreted: deliberateness lives in the **tier
  policy** (reviewed, versioned, one-rule PRs), per-PR deliberation reserved for t2.
  ADR-0031's "the bot never merges" still holds for the pin-bot itself; merge authority is
  a separately-credentialed train with a preflighted, labeled, path-checked scope.
- One new credential (the train App). The train never SSHes — the `user@0` teardown
  false-quarantine class cannot recur in automated operation.
- The train is exactly as blind as Gatus: coverage gaps (craig's Discord-side health,
  obsidianai's in-pod API) hold their services at conservative tiers until closed — by
  design, that pressure points at the next observability investment.
- What deliberately does not change: the FF-gate as the safety boundary, host self-pull +
  rollback/quarantine, ADR-0021 staged reboots, majors-as-projects (the pg/Nextcloud
  runbooks), minecraft/foundry/factorio special rules, no branch protection.

## Alternatives considered

- **Plain Renovate automerge** — rejected: keys on CI green, which is hollow for digests;
  no landing/verification concept; tramples serial landing.
- **GitHub merge queue** — rejected: needs branch protection (403 on Free, and deliberately
  unused anyway) and still can't see the estate.
- **On-mesh Renovate replacing the pin-bot** — rejected: the pin-bot's build-triggered
  timing is right; this only relocates a write credential.
- **An agentic updater on cron** — rejected for the loop itself (determinism preference,
  ADR-0041 spirit); agents remain the t2 assistant.

## Amendment 2026-08-12 — landed means convergence evidence; the soak starts at confirmed switch ([[train-landing-evidence]])

The Decision's landing clause read "deploy tip contains the merge SHA → fresh converged
push → green soak", and "fresh converged push" was implemented as a **timestamp** test:
every `deploy_<host>` Gatus reporter must have pushed after the merge. That never proved
what it claimed. The reporter (`modules/deploy-pull.nix`) pushes a green heartbeat on
every idle pull tick while the host sits on the **old** tip, pushes nothing at the
deploy-moved handoff, and delivers the true verdict only at the apply's EXIT trap — so all
three "fresh" pushes could be stale-tip greens stamped after the merge while a host was
still mid-apply. A receipt could fire mid-apply, and the flat soak could elapse entirely
*during* an apply ("soaked" covering zero seconds of the new config running). It usually
looked right only because the gate takes ≥ ~8 min and applies are fast — a timing
coincidence, not a checked property (caught live by Daniel, 2026-08-12).

The bar is now **per-host convergence evidence**: the decide step reads each host's
`applied`/`staged`/`quarantined` shas (msa2's hoststats snapshot — its own state on the
fast lane, nas/kopia relayed from their [[hub-fleet-convergence]] producers with their own
stamps and kopia's sleep-cache flag) and a landing verifies only when every **rostered**
host carries the item's sha. The roster is learned from the evidence and **remembered in
KV state**: once a host has published deploy evidence it stays rostered, so a dead
producer reads unknown rather than silently shrinking the fleet (host retirement is
deliberate state surgery — the runbook has it). It is deliberately *not* the `deploy_*`
Gatus namespace: that also carries the forge-gate probes (`deploy_forge-gate-*`), which
are checks, not hosts — the first cut rostered them, read them as evidence-less hosts,
and parked its own landing (caught live within two ticks, 2026-08-12).
Accounted-not-blocking: ADR-0021-staged-at-sha and asleep-on-cache count as
converged. The soak clock anchors at `converged_at` — the tick that proves the last host —
and the §4 probe bar counts only greens after it (a green between merge and pod swap
proved the *old* pod). Foreign landings hold the same bar, which retires the
sighting-anchored foreign wait ([[train-foreign-freshness-anchor]] absorbed).

The evidence file is demand-gated (hub-demand) and the flow's sandbox cannot poke, so
hoststats carries a `--stale-floor 120`: the collector runs regardless of viewers once
its payload is 2 minutes old — without it the bar starved the moment nobody watched the
wall (caught live on the first unattended evening, 2026-08-12).

The replacement-signal rule: the one thing the timestamp bar genuinely caught — a host
whose reporter went silent mid-landing — survives as the explicit **unknown** verdict.
Evidence that is unreadable, stale (> 15 min), or missing for a rostered host never fires
a receipt: it holds the slot and pages once per episode, and the 90-min stop still
hard-stops with per-host triage. The `deploy_<host>` red veto (§1) and the estate-green
preflight are unchanged. Accepted cost: the item cadence grows from ~10 to ~13–15 min
(convergence ~8–10 min + a soak that now measures real running time) — the soak finally
measures what it always claimed to.
