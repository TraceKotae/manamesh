# 24. Self-hosted GitHub runner on msa2 for a fast build gate (with cloud fallback)

- Status: Proposed
- Date: 2026-06-09
- Deciders: Daniel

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
job queries the API for whether the msa2 runner is `online && !busy`, emits a label, and the
build job consumes it via `runs-on: ${{ needs.pick.outputs.runner }}`, with a
`timeout-minutes` so a runner that dies mid-job fails fast (a re-run, not an auto-reroute —
accepted). *Implementation specifics — the exact API query, JIT registration, and the
rootless sandbox mechanism — are validated on the box at Phase 6.5 and may amend this ADR.*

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
