# 24. Self-hosted GitHub runner on msa2 for a fast build gate (with cloud fallback)

- Status: Superseded by ADR-0057 (2026-07-28; was: Accepted 2026-06-10 — Phase 6.5
  implemented, gate passed)
- Date: 2026-06-09
- Deciders: Daniel
- Amended: 2026-08-08 (ADR-0070 accepted) — the break-glass cloud runner override this
  ADR bequeathed to flake-check retires with the GitHub exit: no third-party compute
  remains in any lane (ADR-0070 §7); recovery is the manual path. The lane was never
  exercised (0 dispatch runs in 300).
- **Superseded 2026-07-28 (ADR-0057):** every workflow job moved to the dedicated CI
  host `nixci` — the msa2 runner, the `pick` router, and the billable cloud floor all
  retire (the floor's replacement is a break-glass `workflow_dispatch` runner
  override). The sandbox idiom this ADR proved (ephemeral + DynamicUser + masked PAT
  + queue-on-busy serialization) carries over to nixci verbatim; the docker-less
  safety condition inverts there deliberately — see ADR-0057.
- **Amended 2026-06-10 (Phase 6.5, implemented):** router semantics are **queue-on-busy**
  (Daniel's call) — `pick` routes to msa2 whenever an **online** `msa2-nix` runner exists,
  busy included, so gate runs queue and execute **strictly sequentially** on the single
  runner; cloud is reserved for **offline/absent** (plus fail-open on any API/secret
  error). This supersedes the `online && !busy` sketch under Decision. See
  *Implementation notes* for the validated mechanism and evidence.

## Context

The build gate (ADR-0020) runs `nix flake check`, which **builds all three host
toplevels** (`checks.x86_64-linux.{msa2,nas,kopia}` = `system.build.toplevel`) on a
**GitHub-hosted** runner (2 vCPU / 7 GiB, cold Nix store every run). That is the slow
step in every `deploy`-advancing merge. msa2 is 32 cores / 91 GiB with a **warm Nix
store** from prior builds — the same `nix flake check` there is the difference between
minutes and tens of seconds.

Phase 7 (custom services) and Phase 8 are the **high-merge-frequency, finnicky-edit**
stretch (Dockerfile/config churn, build retries), so a fast gate compounds there. We want
that speed **without** weakening the two load-bearing properties of the engine: the gate
stays **secret-less** (ADR-0020 — sops decrypts at *activation*, never at eval/build) and
the deploy path stays **decoupled from the deployed estate** (no part of the deploy path
lives on a box the loop deploys, or in a way that couples advancing `deploy` to that box's
health).

## Decision

Add a **self-hosted GitHub Actions runner on msa2** as a **fast path** for the build gate,
with the **GitHub-hosted runner kept as an always-available floor** via an explicit
fallback. msa2 is the fast lane; the cloud is the guaranteed lane.

**The runner:**
- **Secret-less and sandboxed.** Dedicated unprivileged / rootless; **no host age key, no
  sops, no docker socket** — nix-daemon access only. This is safe *solely because* the gate
  is secret-less (ADR-0020); the runner must never be handed host secrets, and any future
  workflow that reads one off the box breaks the property. If CI ever legitimately needs a
  secret it comes from a **GitHub-encrypted secret** scoped to that job, never msa2's store.
- **Ephemeral / JIT** — one job per registration. A long-lived runner accumulates state
  between jobs and is a persistence target; per-job registration kills that.
- **No sidecar, no mesh identity.** Nothing dials a CI runner — it makes **outbound** long-
  poll connections to GitHub on 443 (which msa2 already has via NAT). No setup key, no
  `scar_*`/`acc_*` group, no ACL, no DNS record. It is *simpler* than a pod, not one.

**The fallback (the load-bearing piece):** GitHub does **not** auto-reroute a `self-hosted`
job to a hosted runner — an offline self-hosted runner makes the job **queue until it times
out and fails**. So fallback is engineered, not assumed: a tiny `ubuntu-latest` **`pick`**
job queries the API for whether the msa2 runner is `online && !busy` *(amended at
implementation: `online` only — busy queues on msa2, strictly sequential; see header +
Implementation notes)*, emits a label, and the build job consumes it via
`runs-on: ${{ needs.pick.outputs.runner }}`, with a `timeout-minutes` so a runner that dies
mid-job fails fast (a re-run, not an auto-reroute — accepted). *Implementation specifics —
the exact API query, JIT registration, and the rootless sandbox mechanism — are validated
on the box at Phase 6.5 and may amend this ADR.*

## Why this is safe — and doesn't re-couple the deploy path

1. **The secret-less invariant is preserved**, and it is the *reason* a sandboxed runner is
   acceptable at all. The gate builds; it never decrypts. The sandbox enforces that no host
   secret is reachable even if a workflow tried.

2. **The fallback severs the soft circular dependency** the local runner would otherwise
   introduce (*msa2 validates changes to msa2*). Walk the failure modes of "we ship
   something that breaks msa2":
   - **Won't build** → the gate fails (on msa2 *or* cloud) → `deploy` never advances → it
     never ships. Caught.
   - **Builds but breaks msa2 at activation** → the host deploy-pull loop's own
     health-check **auto-rolls-back**; msa2 stays on the prior generation, runner survives.
     Caught by a *different* mechanism than the gate.
   - **Slips through both and takes the runner/box down** → the `pick` job sees the msa2
     runner offline → the gate runs on `ubuntu-latest` → `deploy` advances → msa2's
     **pull loop** (a service independent of the runner) pulls and applies the fix.
   At no step does msa2's recovery depend on msa2's runner being alive: **the runner gates
   `deploy`-advancement (with a cloud floor); the pull loop heals msa2 (and never touched
   the runner).** They are decoupled. The worst case is **degrade to today's cloud-only,
   slower behaviour — never worse than the status quo.** A box that won't POST is a hardware
   recovery the gate never owned and no runner location changes.

3. **Failure directions are all safe.** "Runner online but broken" (disk full, corrupt
   store — reports `online`, then the build fails) → the gate **fails**, which *blocks*
   `deploy`; it never ships anything bad (a false-negative, manual re-run / deregister). The
   `pick` job is the one new buggable surface, and its failure mode is also "block /
   queue," not "false-positive." There is no path where the local runner ships an
   unvalidated change.

4. **Code-execution surface.** This is a second always-listening code-exec agent on msa2
   (the first is the GitLab runner's control-plane docker socket, ADR-0017). Same trust
   model — trusted, first-party only — so it is logged under the **ADR-0017 revisit
   trigger**: revisit before the contributor circle widens beyond fully-trusted, or any
   pipeline runs non-first-party/untrusted code. Unlike that socket, this runner holds **no**
   host privilege (secret-less, no socket), so it is the smaller of the two surfaces.

## Relationship to ADR-0022

ADR-0022 lists *"self-hosted GitHub runner on the Pi — rejected"* — but that rejection is
about the **Pi's terraform poll loop** (don't reintroduce a runner into the *apply* path
ADR-0020 removed). This ADR is about the **build gate**, a different concern, and the
**outbound-poll** shape is in fact the *same* architecturally-consistent answer to "msa2 has
no inbound" that makes the Pi poll instead of receive webhooks. No contradiction: 0022 keeps
runners out of the *apply* path; 0024 adds one to the *build* path with a cloud floor.

## Consequences

- The build gate runs in tens of seconds on a warm store instead of minutes; Phase 7/8's
  many merges reap it.
- New moving part to maintain: the `pick`/`runs-on` fallback router. It is the piece that
  carries the safety argument, so it is the gated, must-prove item (see Phase 6.5).
- One more code-exec agent co-resident on msa2; mitigated by secret-less + ephemeral +
  no-socket, and tracked under the ADR-0017 trigger.
- When implemented and validated, this flips to **Accepted** (amending its own
  implementation notes if the box reveals surprises).

## Implementation notes (Phase 6.5, 2026-06-10 — the validation that flipped this to Accepted)

- **Mechanism:** nixpkgs `services.github-runners.msa2` (`hosts/msa2/ci-runner.nix`),
  `ephemeral = true` + `replace = true`. The unit exchanges a fine-grained PAT (this repo
  only, Administration **RW**, sops `secrets/hosts/msa2-github-runner.yaml`, host_msa2 +
  admin set) for a fresh registration token at every service start: register → one job →
  deregister → wipe state → re-register. A root-only `ExecStartPre` copies the PAT and
  `InaccessiblePaths` masks both copies from the running service. Sandbox = module
  defaults: `DynamicUser` + `ProtectHome` + `ProtectSystem=strict`, no capabilities, no
  docker group — nix-daemon socket only. Service PATH carries git + nix; the default
  `nodeRuntimes = [node24]` matches `actions/checkout@v6`.
- **Routing (amended — queue-on-busy):** one runner attr ⇒ at most one CI job in flight on
  msa2, ever; `pick` routes to msa2 whenever an **online** `msa2-nix` runner exists, so
  overflow **queues** there (strictly sequential pipeline) instead of spilling to cloud.
  Cloud handles **offline/absent** + fail-open (API error, missing/expired secret). A
  one-retry bridge in `pick` covers the ephemeral re-registration gap (runner deregisters
  for seconds after each job); a residual miss fails open to cloud — the safe direction.
  `Restart = always` (mkForce over the module's `on-success`) + `RestartSec = 5`: with
  queue-on-busy a crashed listener would strand every queued job; now only hard host
  failures can, and those leave the gate on the cloud floor. A runner dying *after* a job
  queued on it strands that job until a manual re-run (fresh pick → cloud) — accepted.
  *(Box finding, post-gate: RestartSec also paces the success-path re-registration after
  EVERY job — at 30 s each job opened a deregistered gap that outlived pick's ~12 s retry
  bridge and spilled back-to-back merges to cloud, defeating the queue; 5 s sits inside
  the bridge, remains a polite crash-retry pace, and never trips the start-limit — a
  failed unit would strand the queue.)*
- **Exact API query** (`pick`): `gh api repos/$GITHUB_REPOSITORY/actions/runners` filtered
  with `jq '[.runners[] | select(.status=="online") | .labels[].name] | index("msa2-nix")'`.
  The workflow `GITHUB_TOKEN` **cannot** list runners (no `administration` scope exists in
  workflow `permissions:`), so `pick` holds `MSA2_RUNNER_LIST_TOKEN` — a **read-only**
  fine-grained PAT (Administration:read, this repo only), live-verified **403** on
  registration-token mint: a status oracle, nothing more. Both PATs expire ≤366 d (GitHub
  cap); rotation = re-mint then sops re-encrypt (RW) / `gh secret set` (RO). Both
  expiry-failure directions are safe: dead RW ⇒ registration fails, gate degrades to cloud
  (unit retries politely every 30 s); dead RO ⇒ pick fails open to cloud.
- **Secret-less, proven by attempt:** `.github/workflows/runner-secretless-probe.yml`
  (manual dispatch, re-runnable audit) runs ON the runner and asserts unreadable: host age
  key (`/etc/ssh/ssh_host_ed25519_key`), the runner's own PAT, the deploy key, the CF
  token, the rendered gitlab-runner config, and the docker socket (write-perm connect
  test). Green on first run post-merge.
- **Evidence:** cloud baseline 230–290 s (12-run sample) → **20 s** (PR) / **11 s** (merge)
  on msa2; pick adds 3–5 s; merge→`deploy` ≈ 30 s end-to-end. Fail-open proven live before
  cycle 1 deployed (no runner registered → `picked: ubuntu-latest`); forced-offline proven
  by merging the Phase 6.5 close-out itself with the runner deliberately stopped (gate ran
  on cloud, `deploy` advanced hands-off). Ephemeral cycle observed: job → deregister →
  fresh registration "Listening for Jobs".
- **Maintenance switch:** `manamesh.ciRunner.enable` (default `true`) — the house GitOps
  toggle idiom (pods, deploy-pull, the planned kopia idle-shutdown). OFF stops the unit,
  which gracefully **deregisters** the ephemeral runner (box-verified: API listing drops
  to zero), so `pick` falls to the cloud floor within one pull tick — registration state
  IS the router interface, no second flag to keep coherent. Off also means the second
  code-exec agent is *gone* from msa2, not merely unrouted. Both flip directions
  self-apply through the loop (disable gates on msa2, enable gates on cloud).
- **Housekeeping:** bounded weekly `nix.gc` on msa2 (`--delete-older-than 30d`, Mon 02:30
  Berlin = deploy quiet window) — CI churn writes into the store and nothing on the estate
  GC'd before; 30 d keeps a month of rollback generations while the system-profile root
  keeps the warm majority. Deliberately outside the runner switch (deploy-pull churn
  exists regardless).

## Alternatives considered

- **Keep cloud-only (status quo).** Rejected: it is the slow step on every merge, worst
  precisely during the heavy build-out phases.
- **Remote Nix builder — keep the hosted runner as orchestrator, offload realization to
  msa2 (`nix.buildMachines`).** Rejected: it needs the cloud runner to reach *into* msa2
  (SSH), and msa2 has **no inbound** reachability (mesh-only) — the same wall that killed
  webhooks in ADR-0022. The outbound-poll self-hosted runner is the consistent inversion.
- **Self-hosted runner on the Pi.** Rejected: aarch64 (can't natively build the x86_64
  toplevels without slow emulation) and it is the terraform control node — don't pile on.
- **Self-hosted runner on nixmain.** Rejected: nixmain is off most of the time, so the
  fallback would fire constantly and the "fast path" would rarely be available.
- **A Nix binary cache to speed the hosted runner.** Partial: it cuts dependency rebuilds
  but the system-specific toplevel paths still build, and it adds a cache to host — it does
  not capture msa2's 32-core parallelism + already-warm store.
- **A long-lived (non-ephemeral) self-hosted runner.** Rejected: accumulates state between
  jobs and is a persistence target; JIT per-job registration is the safer default.
