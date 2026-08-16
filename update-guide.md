# Applying Updates

**Operating the train itself** — reading its state, stopping it, restarting it, what its
receipts mean — is [`docs/runbook-update-train.md`](docs/runbook-update-train.md). This file
is the policy: who merges what, and why.

**Read this before applying any dependency update.** Renovate proposes; you apply, one at a time. This is the repeatable loop and the reasoning behind it. It exists because a session on 2026-07-20 that batched merges and moved fast caused a quarantine, a silent kestra breakage, and several hours of untangling — none of which would have happened one-update-at-a-time.

## The loop

```
Renovate PR  →  double-check  →  merge  →  wait for the deploy to land  →  verify it works  →  repeat
```

One update per pass. **Never start the next until the previous has fully landed** — and "landed" means verified working, not merged (see the checklist below).

## How Renovate works now (tiered since 2026-07-21, ADR-0049; safe-t1 since 2026-07-28, ADR-0056; attended sessions since 2026-08-06, ADR-0069; one press opens every lane since 2026-08-10, ADR-0071)

**Discovery happens at the button, nowhere else.** The `renovate` job in `ci/forge-gate.yml` has no schedule and no push trigger — it is admitted by a web-started pipeline or a pipeline-trigger call, and nothing else: no press → no Renovate run → no new bot MR, ever. That property is ADR-0069's and it survived the forge move unchanged; only the door moved.

Pressing — the hub dashboard's control, or Execute on `train-start` — triggers one discovery run, waits for it, then raises the train's drain flag: the day's batch opens and lands as **one contiguous session**, then silence. The rebase pump rides *in-flow*: the train triggers a fresh Renovate run after every merge it performs (which re-bases the next MR *during* the previous item's soak — mid-session discoveries ride along by design), and after a foreign merge only while a train-class bot MR is stranded behind it — judged by label **and branch shape** since 2026-08-12: a build-input t1 outside the FUNC_PROBE allowlist is the human two-phase class and never pumps discovery. Human-lane MRs (t2, non-allowlist build inputs, t1-manual) don't go stale between presses either: the train's **residue sweep** re-bases them platform-side as its own `train-merge` bot within a tick or two of `main` moving — no Renovate run — made invisible to Renovate's edited-branch detection by `gitIgnoredAuthors` and fail-closed behind a live identity check (ADR-0069 amendment 2026-08-12). A conflict or refused rebase says so in Matrix (🚂🖐️/🚂⚠️) — hand-merging one t2 no longer strands the rest of the queue. Every update still carries a tier label, and the tier plus the **shape of the diff** decide who does what:

| You see | Tier | Who acts |
|---|---|---|
| PR labeled `update/t0` (rolling digest/action batches, daily) | t0 | **The train** merges it when the estate is healthy, verifies the landing, posts a Matrix receipt |
| PR from `manamesh-pinbot[bot]` (`pin/<svc>`) | — | **The train** (completes the two-PR cadence; no second human pass) |
| PR labeled `update/t1` with a compose-only diff (service version minors/patches) | t1 | **The train**, same as t0 (ADR-0056). The deploy-spec-only path gate is what qualifies it |
| PR labeled `update/t1` touching build inputs (`renovate/*-build-inputs` branches) | t1 | **You merge whenever** — it starts the two-pass rebuild+pin cycle the train doesn't drive; the train chases the landing and reports the verdict. **Exceptions (ADR-0059 + ADR-0061):** the FUNC_PROBE allowlist — `claude`, `claude-usage`, `obsidianai`, `tts`, `whisper` — is the train's own queue, both phases (admission ticket = a function-grade Gatus probe); and a **version-invariant FROM-digest refresh** (old+new digest resolve to the same `*_VERSION`/OCI-label identity) rides for *any* service. Leave those alone; everything else in this row is yours |
| PR labeled `update/t1-manual` (factorio, foundry) | t1 | **You merge whenever** — and since ADR-0065 the train also merges one itself while games-control reports **every game server stopped** (never update an online server; a running server or unknown games state keeps it yours). Ranks last, behind pins/t0/t1 |
| PR for the kokoro engine digest (solo `update/t1`, never batched) | t1 | **The train** (ADR-0065 — promotion earned by #582's pre-pull). The landing must additionally show ≥2 fresh `services_tts` probe greens post-merge, the §4 bar |
| PR for the kestra three-pin group (server + flow-sync CLI + gate image, one MR) | t1/t0 | **The train** (ADR-0065 amendment 2026-08-13, [[kestra-lane]] — criterion met: exec-heartbeat soaked since 2026-08-02). Admitted by exact three-file match; the landing must show ≥2 fresh `services_exec-heartbeat` greens post-convergence. Majors and the podman sandbox base stay yours |
| PR for the netbird **fleet** (26 sidecars, one grouped MR) | t1 | **The train** (ADR-0065 second amendment 2026-08-13, [[netbird-lane]]). Admitted by pure fleet diff shape (only netbird image lines in `app/*/compose.yaml`); merges only once hello's canary carries the exact target `version@digest` aged ≥24h — the #542 canary-then-fleet ritual as a machine precondition, fail-closed on anything unreadable. A ❓ or missing image-ident verdict on a digest-only refresh pages and parks. Landing bar: ≥2 fresh `mesh_handshake-canary` greens post-convergence (the mesh must still broker NEW connections, ADR-0072). Majors stay yours |
| PR for msa2's **gitlab pair** (gitlab-ee + gitlab-runner, one grouped MR per minor) | t1 | **The train** (ADR-0065 third amendment 2026-08-15, [[gitlab-pod-lane]]). Admitted by exact two-file pair match on a version move (`GITLAB_LOCKSTEP` — whole pair or nothing; a partial move stays yours). Safety is layered: the `gitlab-ticket` gate job (stop walk vs live `upgrade_path.yml`, downgrade refusal, runner pairing) makes an inadmissible MR unmergeable, and msa2's switch-side preflight buys migrations-drained + a fresh `kopia-backup-gitlab` pair at the pod recreate (defers on transients, ADR-0008). Landing bar: **one** `services_gitlab-canary` green summoned after convergence (trigger → build → registry push — the bespoke on-demand bar, not §4's two periodic greens). Majors and digest-only refreshes stay where they were (t2 yours / t0 batch) |
| PR for **flake.lock** (`flake-lock/nixpkgs`, one file, opened by the press job) | t1 | **The train** (ADR-0065 fourth amendment 2026-08-16, [[nixpkgs-lane]]). Admitted by exact one-file match (`FLAKE_LOCK` — `flake.lock` alone or nothing) **on a 24h cooldown AND a press**: the train merges it only once the MR has been open ≥24h *and* there has been a press today (`update-train-last-session`, which train-start stamps and the pump never does). Both halves are needed — anchors merge open MRs every 30 min, so the age test alone would land it unattended on a day you never pressed. Net effect: it opens at one press and rides at the next, and a same-day double press cannot land it. The creator *refreshes* the open MR rather than reopening it, so `created_at` is a stable clock while the head keeps moving — what lands is always the newest lock. A lockfile that moves `nixpkgs-unstable` (whose only consumer is the netbird overlay, so it may move the **mesh agent** on every host) additionally lands under the fleet's own bar: fresh `mesh_handshake-canary` greens after convergence. An unreadable `created_at` is the hard verdict and comes to you; cooling down is the train's business, not yours, and is never listed as waiting on you. **Ranks last of everything**, behind t1-manual, because every host rebuilds on it and a red after it should be attributable to it. Landing bar is §4's own, no probe: every rostered host carrying the sha as `applied` **or ADR-0021-staged**. A kernel move stages a reboot instead of switching — accounted, and the round stays attended ([[reboot-lane]]). ⚠ The train also **rebases** this branch itself: Renovate does not manage it, so nothing else can |
| PR labeled `update/t2` — opens at the press like everything else (ADR-0071: no ticks) | t2 | **You**, with this guide's full loop below. The t2 set — majors and kestra's podman sandbox base (kokoro left it 2026-08-02, ADR-0065; kestra itself left it 2026-08-13, ADR-0065 amendment / [[kestra-lane]]; the netbird fleet left it 2026-08-13 too, second amendment / [[netbird-lane]]; msa2's gitlab pair left it 2026-08-15, third amendment / [[gitlab-pod-lane]] — the ticket gate, switch-side preflight and summoned-canary landing bar are machinery now; flake.lock left it 2026-08-16, fourth amendment / [[nixpkgs-lane]] — its creator had already moved on 2026-08-15, and the promotion moved the LABEL rather than carving a hole in the veto, exactly as the four before it did). Nothing t2 ever automerges: since 2026-08-02 `update/t2` is an **absolute veto** in the train, outranking any other label the PR carries. [Forge issue #1](https://forge.manamesh.org/architecture/manamesh/-/issues/1) remains the overview + closed-PR/recreate machinery |

- Since ADR-0066 the train runs **drain sessions** (started at the button since ADR-0069): anchors at :05/:35 are the always-on baseline — chasing, receipting foreign merges, watchdogs, heartbeat, and merging anything already open, like a late pin — and while there is work a 5-minute fast-follow poll takes over, still **strictly one merge at a time on current main**. Landings soak a **flat 5 minutes** (hand-label `update/extra-soak` for 25) — the landing bar is the real clock: **per-host convergence evidence** (every rostered host's `applied`/`staged` sha carries the item — [[train-landing-evidence]], ADR-0049 amendment 2026-08-12; ~8–10 min physical) plus the §4 probe bar, with the soak anchored at confirmed switch, so expect ~13–15 min/item and a 12-item session in ~2.5 hours. Once red the train stops, so a fault catches at most the faulty item plus one. When the queue drains, the poll goes silent. Merge your own PRs whenever — a raced tick costs the train one skipped evaluation, nothing more.
- The **morning briefing speaks this queue** every day (~07:15, the `Updates` section — ADR-0046 source #3): your outstanding PRs (t2 included, since ADR-0071 they exist as MRs from the press on — its "still unticked" sentence is quiet forever by design), what the train handles alone, whether the train is stopped — and, since ADR-0069, **how old the last session is**: with discovery at the button, the digest security stream waits for a press, and its age must be audible instead of silently growing.
- Version updates soak `minimumReleaseAge: 3 days` before a PR appears (yanked releases usually never arrive at all; the age is evaluated at press time). Digest refreshes are exempt — they're the base-security stream.
- **flake.lock is no longer Renovate's** (2026-08-15, ADR-0071 amendment, [[flake-lock-press-job]]). `lockFileMaintenance` is disabled; the lockfile MR is opened by the `flake-lock` job in `ci/forge-gate.yml`, admitted at **the press and nowhere else** — never the pump. Both press doors work (the hub control / `train-start`, and Run pipeline on the forge UI), because train-start now sends `variables[PRESS]=1` and the in-flow pump does not: the two are otherwise the *same* trigger call, so `$PRESS` rather than `CI_PIPELINE_SOURCE` is what distinguishes once-per-session from once-per-merge. That variable is available to any future lane needing the same split. So its reopen cadence *equals* press cadence by construction: merge it mid-session and nothing recreates it until you press again. It arrives as one branch `flake-lock/nixpkgs`, one MR labelled `update/t1` (`update/t2` until the 2026-08-16 promotion), **the train's to merge** since [[nixpkgs-lane]], and its body carries `nix flake update`'s per-input old→new summary instead of the words "Lock file maintenance". The Friday window is gone and was never what it looked like: a Renovate schedule is an *instantaneous* check, so "the first session on/after a Friday" — which this guide claimed for months — was never the behaviour. Two operational notes: the job is `allow_failure: true` (a hard red on a `web` pipeline would flip Gatus's `forge-gate-manamesh` probe, which filters on `ref=main` only, and page "deploys are PAUSED" falsely), so **its failure signal is the red job in front of whoever pressed**; and `flake-lock/` is a declared bot-branch prefix in all three kestra flows, which is what makes the MR swept and visible in the morning briefing at all. ⚠ **Who rebases that branch changed with the promotion** (2026-08-16): until then the residue sweep did it, because the t2 label made the MR human-lane; now the MR is train-class and the sweep steps off it, so **the train rebases `flake-lock/` itself** on the pin lane in §4. Renovate cannot — it does not manage this branch — so if that clause is ever removed the MR simply stops being rebased, silently, and no pump will cover for it. The reopen cadence also answers the once-per-press question for the merge half: only a press can *create* the MR, so merging it on any tick already means once per press — no `$PRESS` check is needed in the train.
- Build inputs group **per service, not per dependency** — a fastapi release = one PR per service, each a single rebuild+pin cycle with clean per-service attribution (once also credited with dodging "the 19.2.0 regression" — see the CI caveat below for the 2026-08-05 correction).
- A press opens every pending lane, t2 included — since ADR-0071 there is nothing to tick first, and since its flow-control amendment (2026-08-11) MRs open **three at a time** (`prConcurrentLimit`, corrected 2026-08-13 — this line read "five" while the config has said 3; renovate.json is the truth, Daniel), t0 → t1 → t2 by priority; the pump refills a slot after each train landing, and the dashboard's rate-limited section is the rest of the queue. The door is **Run pipeline** on `architecture/manamesh` on the forge (replaced `gh workflow run renovate.yml` on 2026-08-09) or the train's own pump; there is no scheduled run to wait for. **The forge pair (`forgepi` + `nixci`, on msa2's GitLab) gets its own press-fired lane** per ADR-0071 — since its 2026-08-13 amendment ([[gitlab-lane]]), stop-safe gitlab-ee minors/patches automerge there behind the upgrade-ticket gate job and the switch-side preflight (migrations drained + fresh backup at the pod recreate); yours on that venue: gitlab-ee majors, digest-only refreshes of either forge-pod image, and the netbird sidecar. Machinery landed via [[forge-self-update-owner]] + [[gitlab-lane]].
- Renovate force-pushes each branch in place, so **PRs never go stale for long** — an out-of-date PR is rebased onto current `main` on the next run (`rebaseWhen: behind-base-branch`, explicit since ADR-0056: the default only rebased on *conflict*, which left behind-main PRs permanently ineligible for the train and starved it its entire first week). Since ADR-0069 "the next run" means: the next in-flow pump, or the next press — and since 2026-08-12 a human-lane MR doesn't wait for either: the residue sweep re-bases it directly (no discovery) as soon as a tick sees it behind `main`.
- ⭐ **Closing a bot MR retires that update for good.** It moves to the dashboard's (forge issue #1) *PR Closed (Blocked)* list, which no Renovate run — pressed or pumped — ever revisits. That matters because **rules and labels do not retro-apply to open PRs**, so promoting a dependency to a new tier (kokoro → the solo t1 lane, ADR-0065) means the *existing* PR has to go and come back: close it, then tick its `<!-- recreate-branch=… -->` box so the next run reopens it under the current config. Skip the tick and the dependency silently leaves the update stream — the promotion looks done and nothing ever rides it (2026-08-02, #738 → #752).

Everything below this line is the **t2 loop** (and what the train does, mechanized, for t0): it is unchanged in substance — one at a time, landed means verified.

## The five steps in detail

### 1. Renovate PR — pick ONE open t2 MR
Since ADR-0071 there is nothing to tick: the press already opened every pending MR, `update/t2` included. Pick ONE and give it this loop. Choose deliberately: a required security stop before a cosmetic digest refresh — the MR list no longer orders itself by risk. (The dashboard issue remains the overview and the closed-PR/recreate-branch machinery.)

### 2. Double-check — before merging
The PR title can hide what the change really is. Check:

- **Moving tags lie about scope.** A `:latest@sha256:…` bump shows only a new digest, but that digest can be anything from a same-version rebuild to a major jump. Resolve it against the registry. (netbird's `:latest` "digest bump" on 2026-07-20 was really 0.73.2 → 0.74.7, eight releases; #708 repeated the class as 0.75.0 → 0.76.1.) Since ADR-0065 the **image-ident bot** posts this resolution on every image-touching PR (`ci/image-ident.py`, sticky comment), and netbird carries real version tags — a ❓ *unresolvable* verdict in that comment means the resolving is back on you.
- **Is upstream real?** A Docker tag can exist without a matching GitHub release — i.e. a build upstream never actually shipped. Check the release exists before trusting the version. (olivetin `3000.17.2` had an image but no release; we held at `3000.17.1`. olivetin itself is gone since ADR-0058, but the lesson generalizes.)
- **Does it touch a build input?** A change under `app/<svc>/Dockerfile` or `app/<svc>/app/**` triggers a GitLab rebuild → a `pin/<svc>` PR (see step 4). A `compose.yaml`-only change does not (ADR-0031 §Churn).
- **Does one PR span multiple services?** Renovate groups by *dependency*, not service — `fastapi` touches four services, `python:3.14-slim` three, `nginx:alpine` fifteen. See the CI caveat below.

### 3. Merge — one PR, alone
Merge it. Do **not** merge the next one yet, even a trivial one.

Why serial: the flake-check workflow **cancels superseded runs**, so several merges in quick succession collapse to one CI run and one deploy for the tip commit — the intermediate commits are never individually validated or deployed. Per-change attribution is also the only debugging handle you have, because the deploy health gate can't see post-start breakage (see step 5).

### 4. Wait for the deploy to land
Merging is not landing. The full chain:

1. CI goes green → GitHub fast-forwards the `deploy` branch.
2. The forge pokes each NixOS host on the `deploy` FF (seconds; a 30-min fallback timer
   covers a dead poke path — ADR-0008 amendment 2026-08-09), which runs
   `manamesh-deploy-apply`.
3. Convergence = `/var/lib/manamesh/state/applied` shows your SHA **and** `/var/lib/manamesh/state/quarantined` is empty.

**Since 2026-07-21 the loop pushes its own verdict** — Gatus's `deploy` group (`deploy_msa2` / `deploy_nas` / `deploy_kopia` on the status page) is green while the host is converged on the tip (or ADR-0021-staged), and goes RED with an ntfy/email alert the moment a sha quarantines. Watch that instead of SSHing; the journal below remains the place to read *why*. Since 2026-07-22 the `reboot` group additionally ages any ADR-0021-staged debt: red + alert once a pending reboot is >24h old (`docs/runbook-reboot-round.md` is the round).

**Let the poke/fallback loop converge on its own — do not SSH-nudge it.** If you watch, use **one held-open SSH session** running a remote wait-loop, never a loop of short `ssh root@msa2` polls: each short session starts and tears down root's `user@0` manager, and if `switch-to-configuration` lands in that teardown window it fails with exit 4 → rollback → a **quarantined healthy commit**. (This is why `applied`/`quarantined` are the source of truth, and why the diagnostic is `journalctl -u manamesh-deploy-apply`, not `-pull`.)

**For a build-input change, you are only half done here.** The GitLab rebuild produces a `pin/<svc>` PR (the pin-bot, ADR-0031). That PR is a second full pass through this loop: merge it, wait for *it* to land, and only then is the pod on the new image. Since ADR-0061 the train watchdogs this seam for *every* build-input landing (yours included): if no `pin/<svc>` appears within 30 min of the landing, it pages 🚂⚠️ — a silently-failed GitLab rebuild no longer drifts unnoticed.

### 5. Verify it actually works
A green deploy means "sshd + netbird-mesh + tank.automount are up" — nothing more. It does **not** assert any pod is healthy, let alone doing its job. So:

- Check the pod: `docker ps`, `systemctl status manamesh-pod-<svc>`.
- Check the **function**, not just the process. A green `/ping` is not a working service — on 2026-07-20 every kestra flow was failing behind a healthy pod and a 200 `/ping`. Hit the real endpoint, run the real flow, curl the real vhost **from a mesh client** (a server-side curl to its own vhost fails by design).
- Watch Gatus (25 endpoints, probed from the Pi — a genuinely remote peer). Restart blips of 1–2s are expected; sustained red is not.

Only when this passes do you go back to step 1.

## Batching — the one exception

Batching is acceptable **only** for same-tag digest refreshes of runtime images (postgres/redis/nginx-class) that trigger no rebuild — and even then, verify once at the end. Anything with a version change, a build input, or stateful data goes one at a time. kokoro's engine digest deliberately never joins the batch: its 5.4 GB swap rides a solo t1 lane (ADR-0065) so the landing keeps per-item attribution.

## CI caveat: pipeline-creation failures (the "0 jobs" class)

A mirror push can produce a **failed pipeline with zero jobs** — created and finished the same second, nothing for the pin-bot to run from, so the rebuild silently doesn't happen and the pin debt ages until ADR-0061's watchdog pages. Diagnosis gotcha: REST shows `failure_reason: null`, `yaml_errors: null`; the verdict lives only in the pipeline page's banner or GraphQL `errorMessages`.

**Corrected 2026-08-05.** This class was misread on 2026-07-20 as a GitLab 19.2.0 platform regression triggered by multi-service pushes, with single-service pushes "proven safe". All three instances ever recorded (pipelines 674, 871, 876) were one config bug of ours: `tts-app:test` gated on `app/tts/app/**/*` while `tts-app:build` also gated on the Dockerfile and hard-`needs` the test — so a Dockerfile-only push selected build without its needs target, which GitLab rejects at pipeline creation, killing **every** job in the push. That poisoned #522's three-service push whole (the "multi-service" reading), and the two single-service tts bumps of 2026-08-05 (#869/#876) disproved the "safe" half. The invariant that actually holds, now structural in the tts mold and enforced at merge time by the `needs-lint` gate job (`ci/needs-lint.py` on both gates, red on the archived pre-fix mold in `ci/needs-lint-fixture/` — [[gitlab-ci-needs-lint]], closed 2026-08-08): **a `needs` target must be selected by a superset of the needer's `rules:changes` paths, or be `needs:optional`.** Per-service Renovate grouping stays on its own merits (attribution, blast radius, the train's single-service gate), a claude-code major still gets hand-split per service (ADR-0059), and compose-only bumps still create no pipeline by design.

## CI caveat: a non-push pipeline used to select EVERYTHING (fixed 2026-08-13)

`rules:changes` has no diff to compute off the push path, so GitLab evaluates it as **true**
— documented for scheduled and tag pipelines, and equally true for `web`, `api` and
`trigger`, which compute no changed-file set either. On the mirror that meant any non-push
pipeline on `main` selected every service's `:test`/`:build`/`:pin` job at once. Measured on
the live instance with the CI Lint API before the fix: **33 jobs, including all 12 pin
jobs** — one *Run pipeline* click would have rebuilt the whole monorepo and opened a pin MR
per service, straight into the update queue. Nothing had fired it yet only because
`ci/diagnostics.yml`'s `web|api` probes are rarely run. The fix is structural, in the root
`.gitlab-ci.yml`: every service include is gated `if: $CI_PIPELINE_SOURCE == "push"`, which
takes the same lint from 33 jobs to 2. **A new `app/<svc>/.gitlab-ci.yml` needs that guard
too** — without it, its jobs come back on every gitlab-canary summon.

## Large images: the deploy pre-pulls them (since #582)

`docker compose up` pulls a changed image **during** pod start, inside a 5-minute `TimeoutStartSec`. A digest bump to a large image (roughly >4 GB — kokoro is 5.4 GB) couldn't finish the pull in time: the pod-start timed out, activation failed with exit 4, and the deploy rolled back and quarantined a perfectly good image (kokoro `:latest` digest bump #527, 2026-07-20; TTS stayed up on the old image throughout). Since #582 the apply script **pre-pulls every image of the new closure before any activation** — best-effort, with each pod unit's own `DOCKER_CONFIG`, no unit timeout over the pull — so a large-image bump needs no manual step. (Killing this timeout class is also what earned kokoro's digest refreshes their train lane — ADR-0065.)

If a pull-timeout quarantine still happens (a registry failure mid-pre-pull can reproduce it), the same-SHA recovery still applies: pre-pull by hand, then clear:

```
ssh root@msa2 docker pull ghcr.io/…@sha256:<newdigest>
# then: rm /var/lib/manamesh/state/quarantined && systemctl start manamesh-deploy-pull
```

It re-applies the same SHA against cached layers and lands. Distinguish this from the `user@0` false-positive (see below) by the verdict in `journalctl -u manamesh-deploy-apply`: here it names the pod and `start operation timed out`.

## When msa2 declines to switch: `preflight-deferred-…`

Since 2026-08-13 msa2's deploy-apply runs a **one-way-door preflight** before any switch
that moves the `gitlab-ee` image (ADR-0008 amendment, `hosts/msa2/gitlab-upgrade-preflight.sh`):
batched migrations must read 0 and the preflight **buys a fresh `kopia-backup-gitlab` pair
itself** (pod stopped ~33 s on an incremental pair, measured 2026-08-13) before the pod is
recreated on the new image. Nothing else on
the estate is affected — every other sha is waved through untouched.

If it cannot prove those, it **defers**: the sha is *not* quarantined, deploy-pull retries
on the next poke/tick, and `deploy_msa2` goes RED with the reason in the error string —
`preflight-deferred-migrations-not-drained`, `-backup-failed`, or `-image-unreadable`. That
red pages and parks the train's merging, which is intended: the estate genuinely is not
converged. What to do:

- **migrations-not-drained** — nothing. They finish and the next tick switches by itself.
- **backup-failed** — read `journalctl -u kopia-backup-gitlab`; the usual cause is the kopia
  repo unreachable. Fix that and the next tick proceeds.
- **image-unreadable** — the gitlab pod was down or mid-restart *and* the pin moves; bring
  the pod up.

**The third deferral of the same sha quarantines it** (three is not transient) — from there
it is the ordinary quarantine recovery below. A hard refusal, quarantined on the first pass,
means either an unparsable pin or a gitlab image move riding a **reboot-required** sha: that
door would open at the reboot, hours after any backup this switch could buy, so split the
change into two shas.

## When a *healthy* commit quarantines

Two known false/transient quarantines, both leaving every service actually fine:

- **Slow large-image pull** — now rare (the deploy pre-pulls since #582; only a registry failure mid-pull reproduces it). Verdict names the pod + `timed out`.
- **root `user@0` teardown** — short repeated `ssh root@msa2` polls during a switch can tear down root's user manager mid-activation → `user activation for root failed` → exit 4. The commit is fine. This is why you wait with **one held-open SSH session**, never a poll loop.

Recovery for both: confirm the cause in `journalctl -u manamesh-deploy-apply`, `rm /var/lib/manamesh/state/quarantined`, `systemctl start manamesh-deploy-pull`, let it converge. Do **not** blindly clear a quarantine without reading the verdict first — a genuinely broken commit quarantines the same way, and it must be fixed with a new SHA, not re-applied.

## Version-upgrade corollary

For a multi-step version upgrade (e.g. a GitLab required-stop chain), land the current stream's patch first, then cross to the next stop, so each step has its own verified, healthy resting point. Never bump across two stops at once.

## Quick reference

| Change kind | Rebuild? | Passes through the loop |
|---|---|---|
| CI action (`.github/**`) | no | once; no pod restart |
| `compose.yaml` digest/tag, single service | no | once |
| `compose.yaml` shared image (nginx:alpine = 15 pods) | no | once; many pods restart |
| Build input (`Dockerfile`, `app/<svc>/app/**`) | **yes** | **twice** — the bump, then the `pin/<svc>` PR |
| Stateful major (postgres, nextcloud) | maybe | once + a written migration plan (never blind-merge) |

## See also

- `docs/craig-update-mechanism.md` — the two-PR rebuild/pin cadence in depth (ADR-0031)
- `docs/declarative-services.md` — how a service is defined
- `new-service-onboarding.md` / `service-offboarding.md` — the bookend recipes
