# 65. Per-target update machinery: every manual lane earns automation or detection

- Status: Accepted — but its Renovate/train mechanisms retired 2026-08-18 with [ADR-0073](0073-service-shapes-nix-native.md); the standing per-target policies (games never update a live server; kestra/gitlab attended) carry into the one-press design (amended 2026-08-13: kestra promotes; 2026-09-03: kestra majors auto-land and its landing bar is press machinery; 2026-09-13: kestra holds on 1.x until its 2.0 migration; 2026-09-28: the landing bar counts from the landing's boot, and a red fails it at once; 2026-08-13 second: the netbird
  fleet; 2026-08-15 third: msa2's gitlab pair; 2026-08-16 fourth: flake.lock — see the
  amendments at the end)
- Date: 2026-08-02
- Deciders: Daniel ("in an effort to reduce manual update efforts — I would prefer to
  build machinery for each of our manual targets"; amended: "for the games — lets make it
  simpler — never update a online server"; "if kestra + gitlab are the only manual things
  left thats fine — lets keep them manual. Better detection mechanisms are always welcome")
- Amends: [0049](0049-tiered-update-automation.md) (kokoro leaves the t2 risk list),
  [0056](0056-daily-update-cadence-safe-t1.md) (the t1-manual "never train-merged"
  clause becomes conditional), [0061](0061-structure-first-automerge-widening.md)
  (§4 probe coupling widens from pin landings to compose landings)

## Context

After ADR-0061 the manual surface is: the t2 dashboard (majors, gitlab, kestra, the
netbird sidecar, kokoro, flake.lock), t1-manual (game servers), and the non-trio
build-input t1 groups. A target-by-target review against ADR-0049's promotion rule —
*promotion is a one-rule PR, earned by observability coverage, never a silent drift* —
found the targets in very different states:

- **kokoro** was gated on one blocker: the 5.4 GB pull vs the 5-minute pod-start timeout
  (the #527 quarantine). #582's deploy pre-pull killed that blocker and its
  KNOWN-DEFERRED-TODOS entry — but renovate.json still cites the deferral. The promotion
  is **earned and unexecuted**. Remaining risk (a version jump hiding in a `:latest`
  digest) has a one-pod blast radius, and that pod carries a function-grade probe
  (`services_tts`, worker_alive) already inside the train's estate-green soak.
- **games** were t1-manual because "occupancy is human knowledge the train doesn't have"
  — false since ADR-0045 cycle 3 / ADR-0058: games-control (`/v1/servers`, msa2 wt0
  :8720) serves per-server `status` + `players_count`, and the kestra reaper already
  trusts it enough to stop servers autonomously.
- **netbird** promotion is pre-sketched in renovate.json itself ("retag to real version
  tags + split a hello canary group") and stays a follow-up PR (see Roadmap).
- **kestra and gitlab** stay genuine judgment: kestra hosts the train itself (a bad bump
  kills the supervisor mid-supervision — the safety net degrades to the dead-man pair),
  and gitlab carries required-stop chains + stateful migrations. Daniel's decision:
  **keep both manual permanently; invest in detection instead.**

## Decision

Two mechanizations in this PR, the rest of the program as a serial roadmap.

### 1. Kokoro digest refreshes ride the train — on a solo lane

A new renovate rule labels kokoro digest updates `update/t1`, ungrouped, no dashboard
tick. Kokoro stays **excluded from the t0 batch** deliberately: a 5.4 GB engine swap
keeps per-item attribution (one PR, one landing, one verdict — update-guide.md's serial
argument). The final "fully dashboard-gated" t2 rule shrinks to netbird only.

The landing bar is not just ambient estate green: **§4 probe coupling widens** (this
ADR's amendment to 0061). The train now sets its probe-coupling key for *any*
train-merged, deploy-spec-only diff confined to one `app/<svc>/` whose service is in
FUNC_PROBE — previously only `pin/<svc>` landings were coupled. Kokoro's compose line
lives in `app/tts/`, so a kokoro landing verifies only after ≥2 fresh `services_tts`
greens post-merge: the restarted engine must re-prove synthesis, not just process-up.

### 2. Games: never update an online server

`update/t1-manual` PRs become train-ridable under one blunt condition: games-control's
`/v1/servers` reports **every** server `stopped`. No occupancy judgment, no PR→server
name mapping — a running minecraft blocks a factorio merge, and that bluntness is the
point (Daniel: "should be easier detection, no interruptions by design"). A stopped
server is uninterruptible by definition, and the reaper keeps "stopped" the normal state.

Mechanics:

- The train's worker JVM fetches `/v1/servers` each tick (bearer `GAMES_CONTROL_TOKEN`,
  the games-reaper's own path) with `allowFailure` — a games-control blip must not park
  the tick. decide fails **closed** for this lane only: unreachable/unparseable = the
  lane stays shut, everything else proceeds (a down games-control already pages through
  the reaper's dead-man; the train adds no duplicate alarm).
- t1-manual ranks **last** (pins → t0 → t1 → t1-manual), and the 2c "waiting on you"
  list drops game PRs while the lane is open — they only read as yours when a server is
  actually online (or games state is unknown).
- The check is merge-time. A server started inside the ~5–15 min merge→apply lag still
  catches one bounce; starts are deliberate dashboard clicks and bumps are occasional,
  so the window is accepted rather than engineered away.
- Hand-merges stay available anytime; the human lane is unchanged. minecraft never
  appears here at all (Renovate-disabled, the version-locked trio).

### 3. Kestra + gitlab: manual by decision, detection by roadmap

Neither promotes, ever, absent a new decision. *(That decision arrived for kestra:
[[one-press-estate-update]], 2026-08-12 — executed by the amendment below on 2026-08-13.
gitlab remains manual; [[gitlab-lane]] is its open successor.)* The genuinely uncovered failure classes
get watchers instead (see Roadmap): kestra's exec sandbox (the 1.3.28 uid saga — script
tasks broke while HTTP tasks and `/ping` stayed green; today's `exec-smoke` flow is
manual-only) and gitlab's pipeline function (the 19.2.0 0-jobs class — a green sign_in
says nothing about CI actually creating jobs).

## Roadmap (serial PRs, one landing at a time)

1. **netbird lane** — retag all sidecars `:latest@digest` → `<version>@digest` (same
   digest, no image change, but the compose string change recreates every sidecar: the
   PR lands alone, in-window). Renovate splits a **hello canary group** (train-ridable
   t1) from the **fleet group** (one PR, dashboard-gated in v1). Plus a digest→version
   resolver posting PR comments (the train's §2 `version_identity` logic, reused) so no
   moving-tag bump is ever opaque again. Open #708 dies with the retag; renovate
   re-proposes as version PRs.
2. **kestra exec-sandbox heartbeat** — schedule the existing exec-sandbox smoke (~10
   min) with a Gatus external endpoint + dead-man, closing the "/ping lies about flows"
   class at real resolution. The reaper (10-min HTTP-task ticks, 25-min dead-man) and
   the train (30-min Script-task ticks) already cover the other engine classes.
3. **gitlab pipeline smoke** — a kestra flow triggers a trivial pipeline in a dedicated
   smoke project, polls to completion, asserts jobs > 0 + success, pushes the verdict to
   Gatus. Function-grade coverage of runner + pipeline creation between real pushes, and
   the empirical answer to "did this gitlab bump reintroduce the 0-jobs regression"
   during manual updates. Needs a one-time bootstrap (smoke project + scoped token).

## Consequences

- The t2 dashboard shrinks to majors, gitlab, kestra, netbird (until roadmap 1), and
  flake.lock — every remaining item is a judgment call, which is what the dashboard is
  for. Game PRs mostly self-serve overnight.
- The invariants survive unchanged: one in flight, landed means verified, one service
  per push, the t1-manual veto (now conditional, never removed), and ADR-0061's "the
  gate widens only on proof" — both widenings here are backed by an existing probe
  (services_tts) or an existing daemon truth (games-control), not by policy optimism.
- The train's decide step gains its first non-Gatus, non-GitHub input (games-control).
  Its failure mode is scoped by construction: fail-closed for the one lane it gates,
  invisible to every other lane.

## Amendment (2026-08-13): kestra promotes — §3's "new decision", executed

Decider: Daniel — the [[one-press-estate-update]] arc (2026-08-12) reversed §3's
keep-manual for kestra ("every risk class earns its own lane the kokoro way");
[[kestra-lane]] is the executing child. gitlab's half of §3 stands untouched.

The promotion criterion renovate.json had carried since this ADR — *promote to t1 only
after its flow-outcome heartbeats have soaked* — is met: roadmap item 2's
`services_exec-heartbeat` has probed the script-task sandbox at 10-minute resolution
since 2026-08-02, exactly the class `/ping` lied about in the 1.3.28 uid saga.

What ships:

- **Tier**: kestra/kestra minors/patches label `update/t1` (carve-outs removed from the
  t1/t2 rules); digest refreshes keep their additive `update/t0` and fold into the same
  grouped branch; majors match no label rule and stay human. The podman sandbox base
  stays t2 — digest-pinned moving image, the opaque-bump class netbird had before its
  retag.
- **Admission**: the grouped MR touches exactly three files (server compose, the
  flow-sync CLI pin in `hosts/msa2/services.nix`, the gate's kestra-validate image) and
  fails `deploy_spec_only` on the hosts/ path — the train admits it by **exact file-set
  equality** (`KESTRA_LOCKSTEP`), fail-closed on any partial or wider diff. Version
  agreement is proven where it always was: the gate's in-job lockstep assert plus
  Renovate's grouping.
- **Landing bar**: kestra joins FUNC_PROBE keyed to `services_exec-heartbeat` — §4
  demands ≥2 fresh probe greens after per-host convergence, so the restarted engine
  re-proves script tasks, not process-up (~+20 min at the probe's cadence).
- **The self-reference, made explicit**: a kestra landing kills the execution chasing
  it. KV-persisted state and the drain trigger resume the chase on the next tick; a
  kestra that never returns cannot be paged by the train — the net is the dead-man pair
  (`services_exec-heartbeat`, interval 25m; `services_update-train`, interval 3h15m),
  fired once on purpose as part of this promotion. The drill (2026-08-13) found the pair
  was fiction as configured: Gatus evaluates a heartbeat once per interval (worst-case
  detection 2× interval, phase reset at restart), and the endpoints inherited alert
  thresholds sized for 2-minute active probes — silence would have paged hours late, or
  never (a heartbeat-inserted failure can satisfy the next tick's freshness check, making
  consecutive-failure counting a race). Fixed in the same change: dead-man endpoints pin
  `failure-threshold: 1` — on a heartbeat, tolerance lives in the interval, never the
  threshold. The estate-wide sweep of the class is [[heartbeat-threshold-audit]].

## Amendment (2026-08-13, second): the netbird fleet promotes — the canary ritual becomes machinery

> **⚠ Superseded 2026-08-28 by [[netbird-sidecar-drv]] — read this section as history.** Its
> mechanisms (Renovate, the update train, the fleet MR, the `update/t1` label) retired
> 2026-08-18 with ADR-0073, as the header says. What outlived them on paper was the
> **canary-ahead rule** below — hello carrying the target ≥ 24 h before the fleet — and that
> is now *structurally* impossible, not merely unbuilt: all 24 sidecars read one
> `pullImage` recipe (`modules/netbird-sidecar-image.nix`), so a bump moves the fleet
> together or not at all. The trade was made deliberately: the 25-file edit that
> canary-first required is precisely why this pin sat frozen while the host agent moved on
> every press. The soak did not vanish — it became one reviewed MR watched across the whole
> fleet, with `estate/hello` and `mesh/handshake-canary` still the probes that red first.

Decider: Daniel — the [[one-press-estate-update]] arc continues; [[netbird-lane]] is the
executing child. This reverses the fleet rule's own "v1 keeps the fleet human;
promoting it to train-after-canary is a later, separate decision" — that later decision
is this one.

The promotion criterion, in the arc's terms (a machine can answer "did this land
correctly?" without a human): `mesh_handshake-canary` (ADR-0072) proves the mesh can
still **broker new connections** — the exact capability a netbird bump breaks while
every established-tunnel probe stays green (the 2026-08-11/12 outage's lesson) — and
its dead-man was threshold-proven live on 2026-08-13 ([[heartbeat-threshold-audit]]:
page 18m28s into deliberate silence, resolve on first green push).

What ships:

- **Tier**: the fleet MR (26 sidecars, one grouped branch, hello excluded) labels
  `update/t1`. Majors match no label rule and stay human, as everywhere.
- **Admission**: by **diff content**, not file-set (the fleet's set varies as pods come
  and go): every changed line must be a `netbirdio/netbird` image line in an
  `app/*/compose.yaml`, all agreeing on one target `version@digest`; `app/hello` in the
  diff, any foreign line, or mixed targets = not machine-safe, the human's — never the
  generic t1 lane's (a pure fleet diff is deploy-spec-only, so without the carve-out it
  would ride canary-unchecked; the carve-out is judged *before* the generic test).
- **Canary-ahead, machine-checked**: main's `app/hello/compose.yaml` must already carry
  the MR's exact target `version@digest`, aged ≥ 24 h (last commit touching the file —
  an unrelated hello edit resets the clock, which only ever parks). The #542
  canary-then-fleet ritual stops being merge order a human remembers. "Green through
  the soak" rides §1's every-tick estate gate plus Gatus paging on `estate/hello` and
  `mesh/handshake-canary`.
- **Image-ident as a hard stop**: a same-tag digest refresh needs a non-❓ sticky
  verdict; ❓ or a missing note on a digest-only diff **pages and parks** — the manual
  lane's "resolution is back on you" is not a verdict a lane can accept. An explicit
  tag move produces no note by design (image-ident compares same-ref digest pairs); a
  present ❓ still stops it.
- **Landing bar**: `netbird-fleet` joins FUNC_PROBE keyed to `mesh_handshake-canary` —
  §4 demands ≥2 fresh canary greens after per-host convergence (~+10–15 min at the
  reporter's 5-min cadence). The landing recreates **every** sidecar including
  kestra's own, so the kestra self-bounce semantics of the first amendment apply whole:
  the chasing execution dies, KV state resumes it, and a kestra that never returns
  pages through the dead-man pair.
- **Proof status**: the brokering-red page fired on purpose at ADR-0072's build
  (network-disconnect drill) and the dead-man on 2026-08-13. The canary-not-ahead park
  is exercised **in-flow on every future netbird release by construction** (the fleet
  MR opens beside the canary's and parks until hello lands + 24 h); at promotion time it
  was proven at function level against the live forge with a synthetic target version.

## Amendment (2026-08-15, third): msa2's gitlab pair promotes — §3's other half, executed

Decider: Daniel — the [[one-press-estate-update]] arc continues; [[gitlab-pod-lane]] is
the executing child, and this closes §3's keep-manual for gitlab entirely (the forge
pair left the manual lane 2026-08-13 on its own venue, ADR-0071's lane; this is the
msa2 instance — `app/gitlab` + `app/gitlab-runner`, the registry/mirror/rebuild engine).

The promotion criterion, in the arc's terms (a machine can answer "did this land
correctly?" without a human): both edges of every signal were proven on purpose rather
than soaked on a calendar — the ticket gate red (named an unvisited required stop on a
live MR) and green; the switch-side preflight refused, deferred and passed in its real
seat, including two real no-door deploys; the on-demand canary green end to end
(trigger → runner → BuildKit → registry blob push), with its red edge owed as a
deliberate drill immediately after this change lands (the `drill` knob ships in it —
the forgepi `--drill` precedent; the recreated pair MR's unattended ride then
discharges the across-a-real-pod-restart edge); and the read-side dead-men live
(`services_gitlab-registry`'s credential-free 401, runner-verify's three lanes with
two-tick persistence).

What ships:

- **Tier**: gitlab-ee + gitlab-runner minors/patches label `update/t1` (carve-outs
  removed from the t1/t2 rules) and open as **one grouped branch per minor**
  (`gitlab server + runner` + the pre-existing `separateMultipleMinor` sibling).
  Unlike kestra's group, digest refreshes are deliberately NOT folded in — they stay
  in the t0 batch (a same-tag rebuild is the security stream, not a version decision).
  Majors match no label rule and stay human, as everywhere.
- **Admission**: by **diff content**, the fleet's precedent with the opposite venue
  logic from kestra's: KESTRA_LOCKSTEP is an *admission* carve-out because its set
  fails `deploy_spec_only` on the hosts/ path, while the gitlab pair *passes* the
  generic test — so the load-bearing direction is **exclusion**. A VERSION move on
  either gitlab image (the tag encodes it; digest-only same-tag lines don't trip
  this) demands exactly the two compose files, each moving — `GITLAB_LOCKSTEP`,
  whole pair or nothing; any partial or wider version move is the human's, never the
  generic t1 lane's.
- **Safety stays layered where it was built**: the `gitlab-ticket` gate job (PR 2 —
  stop walk against live `upgrade_path.yml`, downgrade refusal, runner pairing on the
  resulting pair, 9-case seeded matrix every run) makes an inadmissible MR unmergeable
  under ff + pipeline-must-succeed, so the train needs no precondition block; msa2's
  switch-side preflight (PR 3, ADR-0008 amendment — migrations drained, fresh
  `kopia-backup-gitlab` restore pair bought at the recreate, ~33 s, defer on
  transients with the third deferral quarantining) holds the one-way door at the box.
- **Landing bar, bespoke — NOT a FUNC_PROBE entry**: that dict expresses the periodic
  bar (≥2 fresh greens), and an on-demand probe has no cadence — one summoned green is
  strictly stronger evidence. After per-host convergence the train summons **one**
  `gitlab-canary` subflow run (`wait: false`, once per landing) and lands only on a
  fresh `services_gitlab-canary` success after `converged_at`. Fail-closed by
  construction: a red canary result reds the train's own estate gate (step 1 parks and
  pages), a canary that never reports holds the slot into the landing-timeout stop,
  and an absent Gatus key holds and pages — unlike FUNC_PROBE's fail-open, because
  here the canary IS the landing evidence, not an extra above the standard bar.
- **The blast-radius asymmetry, recorded**: a down msa2-GitLab strands rebuilds, pins,
  the mirror and the pair repos — but **not deploys**; the forge on forgepi is the
  gate. That is why this lane could promote behind the forge pair rather than before
  it, and why its preflight defers instead of refusing (the compute-host contract,
  ADR-0008 amendment).

## Amendment (2026-08-16, fourth): flake.lock promotes — the creator moved first, the merger follows

Decider: Daniel — the [[one-press-estate-update]] arc continues; [[nixpkgs-lane]] is the
executing child. This is the fifth class to leave the manual lane and the first whose
*creator* had already moved: [[flake-lock-press-job]] replaced Renovate's
`lockFileMaintenance` with a press-only gate job on 2026-08-15, and this amendment moves
the *merger*.

The promotion criterion, in the arc's terms (a machine can answer "did this land
correctly?" without a human): unlike the four before it, this lane built no new landing
evidence — it inherited it. [[train-landing-evidence]] already computes a per-host bar
where an **ADR-0021-staged** host counts as accounted, which is exactly what a lockfile
landing needs, and the 2026-08-15 lock bump measured the whole path end to end (merge →
all three hosts staged in 4.5 min → reboot round → converged, ~17 min including the
round). What this lane owed was therefore an **admission** rule, not a landing one.

What ships:

- **Tier**: the lockfile MR labels `update/t1` instead of `update/t2`. The promotion moves
  the **label**, not the veto — `update/t2` stays absolute in both `eligible()` and
  `train_class()`, as it has since 2026-08-02, and every promoted class before this one
  left t2 the same way. The label is set by the creator
  (`ci/flake-lock/open-lock-mr.py`), which is the only thing that opens this MR.
- **Cadence — a 24h COOLDOWN, and the mesh worry moved to the landing** (settled the same
  day, before the lane ever rode, after one wrong answer worth recording).

  The worry is real: `nixpkgs-unstable`'s only consumer is the netbird overlay
  (`flake.nix`), so a lockfile moving it is a **mesh-agent bump on all three hosts**, and
  the fleet's canary-ahead precondition cannot see it — that check reads
  `app/*/compose.yaml` image lines and a lockfile has none. Found by measuring what the
  day's press would actually produce rather than by waiting for it: only
  `nixpkgs-unstable` had moved, taking netbird 0.76.3 → 0.77.0 on every host, kernel
  unchanged, while the hello canary was *still open at that same version* in `!208`. The
  deploy loop's health check (`systemctl is-active netbird-mesh.service`) catches a dead
  agent and rolls back per host, but not a live-but-degraded mesh — ADR-0072's whole point
  — and the 0/90/180 s splay gives no real "one host first" window.

  **The first answer was wrong and is kept here as the lesson.** An input allowlist
  (`LOCK_INPUTS_OK` = {nixpkgs, sops-nix, disko}) shipped and was replaced within the hour,
  on Daniel's objection and a measurement that should have preceded it: `nixpkgs-unstable`
  moved in **10 of the last 11** lockfile commits, so the allowlist would have parked ~91%
  of lockfiles and the lane would have automated nothing. It also keyed on *which inputs
  happened to move at press time*, which is a fact about **when you pressed**, not about
  risk — and it broke what a press means ("get everything up to date"). Generalisable:
  when a gate's input is incidental rather than causal, check its base rate before shipping
  it; one measured instance is not a distribution.

  What ships instead: the train merges a lockfile MR once it has been **open ≥24h**
  (`LOCK_COOLDOWN_H`) **and there has been a press today**. Both halves are load-bearing, and
  the second was a second correction from Daniel: **anchors fire every 30 min and merge
  whatever is open**, so an age test alone is not "rides at the next press" — it is "rides at
  the first anchor past 24h", unattended, on a day nobody pressed. The press evidence is
  `update-train-last-session`, the UTC date stamped by train-start and by nothing else (the
  pump never writes it), read into the tick as `LAST_PRESS`; a missing or blank stamp parks,
  because no evidence of a press is not a press. Net effect: it opens at one press and rides
  at the next, and a same-day double press cannot land it because 24h has not passed. The age
  half is sound only because the creator *refreshes* the open MR rather than reopening it —
  `created_at` is a stable clock while the head keeps moving, so what lands is always the
  **newest** lock, and the branch's deletion on merge restarts the clock (cadence ≈ one lock
  landing per day, which is about how fast nixpkgs moves). The verdict has **three** answers,
  per the defer doctrine: `ride`, `cooldown` (do not act, do not quarantine, announce the wait once with
  its reason, retry next tick — self-bounding, since a clock only runs one way), and
  `stuck` for an unreadable `created_at`, which is a human's. A cooling-down lockfile is
  never listed as waiting on Daniel; only `stuck` is. And the mesh worry is answered at the
  **landing**: a lockfile that moved `nixpkgs-unstable` sets the `netbird-fleet` probe key,
  so it lands only on fresh `mesh_handshake-canary` greens — the fleet's own bar, reused.
  Deliberately coarse: a moved input *rev* does not prove the netbird package version moved,
  so this sometimes buys ~10–15 min of canary wait for a no-op, which is the cheap direction
  of that error.
- **Admission**: by **exact file set** — `FLAKE_LOCK = {"flake.lock"}`, kestra's precedent
  rather than gitlab's, because `flake.lock` sits outside `ALLOWED` and so fails
  `deploy_spec_only`; without a carve-out the class could never ride. Fail-closed on
  anything wider: a `flake.nix` input ref moving beside the lock, or a hand-added file on
  the branch, is a diff nobody designed this lane around and stays the human's.
- **Ordering — the lockfile ranks LAST**, behind even t1-manual (`4-lock`). It is the
  broadest change the estate makes, every host rebuilds on it, and a red after it is
  attributable to it only when nothing else is still soaking behind it. Ranked by branch
  rather than label deliberately: it rides as plain t1, and the press job opens it *before*
  Renovate opens anything, so a `created_at` tiebreak inside t1 would have landed it first —
  the exact inversion of the intent.
- **The train rebases `flake-lock/` itself**, on the pin lane. This is the amendment's one
  genuinely new mechanism and it exists because of a trap found while building it: the
  train's merge path declines to rebase a stranded non-pin branch on the written assumption
  that a Renovate pump will, and for this branch that is false — `lockFileMaintenance` is
  disabled and Renovate manages nothing named `flake-lock/`. Until the promotion the t2
  label made the MR human-lane, so the **residue sweep** rebased it (observed on `!213`,
  2026-08-15 20:10:06); promotion moves it out of that sweep. Without the new clause the
  class would have stalled *silently* — `pending_work` every tick, drain up, nothing merged,
  and no red anywhere, because holding the lane is indistinguishable from the train working.
  The force-push justification transfers verbatim from pins (one writer, no readers,
  identical content after the rewrite), and no `gitIgnoredAuthors` entry is owed: that list
  exists so Renovate keeps managing a branch it owns, and it owns neither this branch nor a
  pin.
- **Landing bar: §4's own, with NO probe coupling and no synthetic svc.** The diff names no
  app directory, so the svc derivation yields `None` by construction and the item lands on
  per-host convergence plus the standard estate-green soak. That is not a weaker bar than
  the other lanes' — it is the *whole fleet's* bar rather than one service's, which is what
  a lockfile change actually is.
- **A lock bump stages a reboot; this lane ends at staged-and-accounted.** A kernel move
  produces `nixos-rebuild boot` plus staged debt on every host, which §4 already counts.
  Activating that reboot from the press remains [[reboot-lane]], whose prerequisite is
  confirmed to be a bootloader-builder patch rather than a flag: the pinned nixpkgs
  (26.05, rev `02e0898`) has no `bootCounting` option and its `systemd-boot-builder.py`
  emits no `+tries` entries. All three flake hosts are systemd-boot (`modules/base.nix`),
  so whatever ships there ships once for the whole round.
- **No `$PRESS` guard in the train, deliberately.** The open question was whether the train
  should merge the lockfile once per press or on any tick; the creator's cadence answers it.
  Only a press can create the MR, so merging on any tick already *is* once per press. The
  reopen treadmill that motivated [[flake-lock-press-job]] cannot return through the merge
  half.

Named debt, not smuggled: the train's inline python still has **no unit harness** in the
repo — `kestra-validate` validates flow schema, not logic. This amendment's three changed
functions were exercised against the real source text in a scratchpad harness (17 checks,
proven able to fail by three seeded mutants), and the creator's own `--self-test` grew from
four cases to seven to cover the label. That is a build-time proof, not a standing one; a
future regression in `train_ridable`, `train_class` or the rank expression would still ship
green. Making it standing is a candidate for the conveyor's own machinery, not for this
lane.

## Amendment (2026-09-03): kestra majors auto-land, and the landing bar becomes press machinery

Decider: Daniel, at [[estate-nix-native]] session 32's alignment — *"autoupdate everything but
minecraft"* — closing the last per-target carve-out the 2026-08-13 amendment left: "majors
match no label rule and stay human" no longer holds for kestra. What ships
([[press-recipe-versions]] part 2; `update-guide.md` §Vendor recipes):

- **The pick**: `app/kestra/image.nix` declares the tag shape `v*.*.*`; the press takes the
  highest release tag, majors included (Kestra 2.0 stood at rc14 when this was written — its
  GA lands on the first press after it ships). Pre-releases never match the shape.
- **The admission**: `lockstep = "ci/forge-gate.yml"` — the walker moves the gate job's copy in
  the same commit or holds kestra by name; the declared-pin lint stays the tooth. The gate's
  flow validation runs against the NEW engine before merge (`kestra-validate` lists the recipe
  in its `changes`), so a flow the new major rejects reds the press MR, never the estate.
- **The landing bar, now machinery**: `landingBar = "services_exec-heartbeat"` — after msa2's
  reboot and the pods' return, the press waits for a GREEN heartbeat result stamped after the
  pods came up (one result per push, every 10 min; the bound is the row's own 25 m interval)
  before 6-done, and reds `6-bar` naming the work otherwise. The retired train's FUNC_PROBE
  coupling asked the same question; this is its one-press form.
- Kopia's backups precede the switch as on every press; kestra holds no kopia source by
  decision (ADR-0041 — flows are in git, the DB is history), so the net for a bad major stays
  redeploy + re-push.

## Amendment (2026-09-13): kestra holds on 1.x until its 2.0 migration

Decider: Daniel, at the 2026-09-13 press — shown that Kestra 2.0 broke the gate, he chose to
*hold on 1.x and queue the migration* over migrating first or teaching the walker a
major-bounded shape. What happened: the first press after 2.0 shipped (MR !776, pipeline 2632)
moved the recipe to v2.0.1, and `kestra-validate` died on its own command line — 2.0's CLI has
no `flow validate --local` ("Unmatched arguments from index 1: 'validate', '--local',
'app/kestra-flows' … Did you mean: flow test or flow delete?", job 20546) — so the gate
validated no flow. The 2026-09-03 amendment's promise held in the letter (the MR went red,
never the estate) but not in its intent: the red was the CLI, not a flow. The flow sync's
`flow namespace update` (already deprecated in 1.3, `hosts/msa2/services.nix`) is the same
class, and that unit fails non-fatally by design, so a 2.0 landing would have stopped syncing
flows with nothing red.

What ships: `app/kestra/image.nix` declares no tracked tag — the walker's opt-out — so the
press never moves the engine, 1.3.x patches included (a `v1.*.*` shape was tested and
rejected: the walker's pick drops the leading `1` from the version it reports and stops
warning about 2.x). The gate job's copy stays enforced by the declared-pin lint, and the exec
sandbox recipe keeps moving by press. [[kestra-2-migration]] moves the gate's validation, the
flow sync and the flows to 2.0 and restores the contract lines (`v*.*.*`, `lockstep`,
`landingBar`) — and with them the 2026-09-03 posture.

## Amendment (2026-09-28): the landing bar counts from the landing's boot, and a red fails it at once

Decider: Daniel, at session 6 of [[authentik-sign-in]] (*"2. ok"*), on the agent's proposal — made
when he asked that Authentik's flow walk run only when the pod comes up on something new, never on
a recurring timer. The 2026-09-03 bar counted a green only if it was stamped after the press saw
every pod back up. That fits a row pushed on a clock (the exec heartbeat, every 10 min), not one
pushed once: Authentik's walk runs once at msa2's boot into the landing and can finish before the
last pod is up, and then no second result comes — the press would red a good landing after 25 min.
What changes (`hosts/msa2/update-press/update-press.py`, `update-guide.md` §Vendor recipes):

- **Fresh counts from msa2's boot into the landing** (`/proc/stat`'s `btime`). Nothing on the new
  system can push before it booted, so this holds for the periodic kind too. A boot time the press
  cannot read falls back to the old, stricter moment, which can hold a good landing but never pass
  one on the previous state's result.
- **A fresh red fails `6-bar` at once**, in the row's own words — every wait reads the failure it
  waits on ([[press-one-run]]). Before, a red was ignored until the bound and a later green met the
  bar; for a periodic row it is now a red whenever the press reads the red first.
- The bound is unchanged: 25 min, the periodic row's heartbeat.

Proof: the press's build self-test, 535 → 537 checks (the boot's start parsed; a fresh red ending
the wait at the first read), each new branch broken on purpose once and the build red by name. The
first row the rule serves is Authentik's flow walk ([[authentik-walk-after-move]]).

## Amendment (2026-11-29): the rebuilt press reads the landing bar at part 3's `green`, and Gatus's own heartbeat red is no verdict

Decider: Daniel, at [[pi-consolidation]] #65 (*"D1 A"*, *"D2 A"*), on the agent's proposals. The
rebuilt press (ADR-0102) read no landing bar until this day ([[press-landing-bar-unread]]). What holds
now (`hosts/msa2/press/live.py` and `estate.py`, THE LANDING BARS; ADR-0102's amendment of this day):

- **Where**: part 3's station `green`, once msa2 is back from its reboot and before the boxes after it
  reboot, from the same read as every other row; the bars themselves are read from part 1's record of
  the update before anything stops.
- **Fresh** still counts from msa2's boot into the landing (`btime`). A boot time that cannot be read
  falls back to the moment the run was carried on after the boot — later, so it can hold a good landing,
  never pass one on the version before.
- **A fresh red of the row's own still fails at once**: the press holds at `green`, in the row's words.
  **Gatus's own red is no verdict**: for a push row that missed its heartbeat Gatus writes
  `heartbeat: no update received within <interval>`, stamped when it looks, and SilverBullet's look is
  silent while part 3 has its pod stopped, so such a red can land just after the boot — it is waited
  past, and holds by name at the bound if the row's own push never comes.
- **The bound** is the station's own, 50 minutes (ADR-0102, D3 of [[pi-consolidation]] #56), where it
  was 25.

## Amendment (2026-11-29): kestra's sandbox image holds too, until Kestra retires

Decider: Daniel, D2 of [[pi-consolidation]] #13 — shown that the press's prepared update moved the
sandbox, `quay.io/podman/stable`'s `latest`, from podman 5.8.9 to 6.2.0, and what the 6.2.0 image
brings: *"we can hold kestra. we already decided it will be decomissioned - keeping it updated is not
something id like to spend time on."* What was read that day, on msa2: the live sandbox already runs
on SQLite, netavark and pasta, so 6.0's removals miss it; but the 6.2.0 build of 2026-11-27 carries
`/etc/containers/containers.rootless.conf.d/20-image_build.conf`, `volumes = ["/proc:/proc"]`, which
applies to every rootless uid, the sandbox's 1100 among them, where 5.8.9 kept that line in
`/home/podman/.config`, which uid 1100 neither looks in nor may read — so every script task would
have been handed the sandbox's own `/proc`, where `app/kestra/config/exec/containers.conf` keeps it
masked. The recipe declares no tracked tag, the walker's opt-out, as the engine's has since this ADR's
2026-09-13 amendment; it stays on 5.8.9 until Kestra retires ([[kestra-retire]]), and is in
`update-guide.md`'s «Moved by hand» list beside the engine.
