# 61. Structure-first automerge widening: verification depth buys train freedom

- Status: Accepted
- Date: 2026-07-31
- Deciders: Daniel ("just literally doing that is not good, we need to build structure
  that makes it safe first"; then "lets build all of them 1-5 … if we build it today we
  can watch it work on the existing PRs")

## Context

The 2026-07-31 update session surfaced the question directly: most of the open queue was
labeled `update/t1`, yet the train touched none of it — correctly, because since ADR-0056
the split is by **diff shape**, and every queued t1 was a build-input PR outside the
ADR-0059 trio. Asked about simply widening the automerge gate, the session's analysis
landed on four structural objections, all variants of one invariant:

**A class may automerge only when the post-merge gate can actually see that class's
failure modes.**

The train's landing bar (deploy carried + fresh reporters + 25-min green soak) is
probe-depth verification. The estate's worst incidents were all invisible to exactly that
bar: kestra failing every flow behind a 200 `/ping` (2026-07-20), obsidianai up-healthy
but deaf for 19 h (the un-peered-sidecar race), post-start breakage generally. Build-input
rebuilds add hidden entropy (GitLab re-resolves the transitive pip/apt world at build
time, so the PR diff understates the change), and FROM-digest bumps on moving tags can
smuggle version jumps (the netbird 0.73.2→0.74.7 "digest bump" lesson; live demo the same
day: `node:24-bookworm` digest bump = 24.18.0→24.18.1, invisible in the diff).

Thinking about widening also exposed a hole in what was **already** automerged: when a
build-input landing's GitLab rebuild fails (dep resolution, the 19.2.0 0-jobs regression
class), no `pin/<svc>` ever opens and *nothing alarms* — repo and running image silently
drift. The human lane self-heals (you notice your missing pin); the ADR-0059 trio lane
does not.

## Decision

Build the verification structure first; every widening is then an allowlist entry earned
by a probe, not a policy loosening. Six pieces, one PR, all in the train's decide step:

- **§0 Race hardening.** The merge PUT tolerates 405/409 (a raced hand-merge, a fresh
  push): note 🚂↔️, hold the tick, re-read live state next tick. Attended sessions
  hand-merging pins can never crash the flow.
- **§1 Pin-arrival watchdog.** Every build-input landing — the train's own
  (`inflight.expect_pin`) or a foreign hand-merge (2b's compare files) — arms a debt:
  `pin/<svc>` must appear within 30 min or the train pages 🚂⚠️ (Matrix + ntfy, once per
  debt, 24 h age-out, never a stop). Closes the silent-drift hole for both lanes.
- **§2 Version-invariant base refreshes ride.** A single-file `app/<svc>/Dockerfile` diff
  changing exactly one `FROM …@sha256:` digest pair resolves both digests against
  docker.io (anonymous, linux/amd64, auth-stripping on CDN redirect): identity = every
  `*_VERSION` env var + the OCI version label. Identical identity → the PR is the t0
  security stream in build-input clothing and rides (standard bar; the app version did
  not change). Any miss — foreign registry, multi-stage, no version signal, differing
  identity — stays human. Verdicts cache in KV by digest pair (Hub rate budget is shared
  with the pods' pulls); resolution *failures* are not cached, so hiccups retry.
- **§3 Allowlist widening: trio + tts + whisper.** `AUTO_BUILD` grows to five services.
  The admission ticket is a **function-grade Gatus probe** (`FUNC_PROBE` is the same
  list): tts `worker_alive==true`, whisper `status==ok` post-model-load — both from the
  2026-07-21 "make failure visible" sweep. nextcloud, quartz-builder, craig, dnd-worker,
  exit stay human: no function probe yet. Adding a service later = one PR that adds its
  probe and its allowlist entry.
- **§4 Post-restart probe coupling.** A train-merged `pin/<svc>` for a FUNC_PROBE service
  lands only after ≥2 successful probe results timestamped **after** the merge — the
  restarted pod must re-prove its function, not merely exist (the 19h-deaf class). Fails
  open with a loud ⚠️ if the key is absent (dry-run validates the mapping). claude-api's
  probe counts `pending`/`limited` as green by design, so §4 there asserts "re-probed ≥2×,
  never failed" — still strictly above the ambient estate-green bar.
- **§5 Stop diagnosis.** The 90-min stop message carries its own triage: which bar failed
  (`carried`, stale `deploy_*` reporters), the deploy tip, and the `journalctl -u
  manamesh-deploy-apply` pointer. Cold pickup starts at the verdict.

Plus `DRY_RUN=1` (local harness only): GETs stay real, mutations log to stderr — a dry
tick prints its would-be decisions against the live queue, which is how this PR was
validated before merging (see Consequences).

**Explicitly out of scope, human forever:** version-*moving* anything stateful (NC minors
arrive via FROM digests and auto-run `occ upgrade` — a one-way door probe-grade
verification must never take), `update/t1-manual` (game-server occupancy), flake.lock
(fleet rebuild + reboot staging), majors/t2. A soak-shortening "attended mode" was
considered and rejected: the soak protects the unattended path, and attended sessions
already bypass it legitimately by hand-merging (2b is documented as exactly that).

## Consequences

- Validation day (2026-07-31): the live queue discriminates — and §2's dry run
  **out-checked the session's own hand review**. #657 (tts) and #658 (whisper) ride via
  §3; #670 (node 24.18.0→**24.18.1** hiding in a digest) correctly stays human; and #669,
  hand-reviewed that morning as "34.0.2→34.0.2, pure base refresh", was REFUSED by the
  resolver: the same-version refresh moves **PHP 8.5.8→8.5.9** (the hand check compared
  only NEXTCLOUD_VERSION). Strict identity means secondary-runtime bumps stay human; a
  per-image tolerance list (e.g. "PHP micros may ride for nextcloud") is possible later
  evidence-first, deliberately not now. Watched attended, end to end.
- The trio lane gains protection it never had (§1, §4) — the ADR improves what was
  already automated before widening anything.
- Docker Hub anonymous pulls from the decide sandbox share msa2's WAN IP with pod image
  pulls; §2's KV verdict cache bounds that to ~2 resolutions per new digest pair.
- The morning "waiting on you" list (2c) shrinks to genuinely-human items automatically —
  it derives from `train_ridable()`… minus §2, which 2c does not evaluate (resolving
  registries in the nag path is not worth the rate budget; an invariant refresh nagged as
  "yours" simply gets merged by the train first, and the nag self-corrects).
- Rollback: revert the PR — state keys (`await_pins`, `invariant_cache`, `inflight.svc`,
  `inflight.expect_pin`) are additive and ignored by the old script.
- The probe-admission ratchet is the standing path for future widening: whisper/tts
  precedent, then per-service probe PRs (NC preview render, quartz publish freshness) as
  and when wanted. KNOWN-DEFERRED-TODOS carries that wishlist.
