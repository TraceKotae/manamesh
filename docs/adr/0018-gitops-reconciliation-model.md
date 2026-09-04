# 18. GitOps reconciliation model

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-08-20 — **the mesh apply cadence is 30 min (watchpi), and the
  "terraform apply normally lands before a host's next pull" ordering claim is
  retired**: it silently stopped holding when hosts gained the deploy-FF poke
  (seconds) while the tofu applier stayed timer-only. The working mitigation is
  the pre-stage pattern (mesh grants land in their own MR before the consumer
  flips — the srv_acc_forge precedent), plus the manual reconcile kick.
- Amended: 2026-07-22 — the host pull loop **pre-pulls the new closure's pod images before any activation** (#582), closing the >~4 GB digest-bump trap where a cold pull ate the pod's 5-min compose-up window and self-quarantined a good deploy (kokoro 5.4 GB, #527). Best-effort (a failed pull falls through to pull-at-start), per-pod registry auth from the rendered unit's `DOCKER_CONFIG`, no-op on podless hosts. **Retired 2026-09-04** ([[registry-machinery-retire]]): every pod image is store-built and docker-loaded by its pod unit at start (ADR-0075), so a deploy pulls nothing — the step, dead by construction since the last compose pin left on 2026-09-02, went with the registry pull path.
- Amended: 2026-08-08 (ADR-0070 accepted) — the "in-house GitLab must never be in the host pull path" category ban is **replaced by ADR-0070 §1's relationship invariant**: *no component hosts or gates the architecture that controls it.* A forge the deploy loop does not deploy is a legitimate origin: `wallpi` already pulls from forgepi (2026-08-08), msa2/nas/kopia follow at the manamesh cutover, and forgepi's own config is hosted + gated on msa2's GitLab — no instance self-hosts.

## Context

The repo is the source of truth (ADR-0002/0008), but *how* state converges to git was under-specified. The system has several independent control planes (host OS, mesh, containers, secrets, images) with different reconciliation properties. We want **convergence-on-cadence** — not a continuous controller (Argo-style) — appropriate for three hosts, with low idle overhead and a clear drift posture.

## Decision

### What git drives — and what it doesn't

Git **drives**: host OS + systemd (via the flake), the mesh (via Terraform), running containers (via digest-pinned compose), image versions (pins + Renovate), and what secrets apps use (sops). Git does **not** drive: data/DB content (from backup — ADR-0011/0014), NetBird peer registrations + group membership (runtime via setup-key `auto_groups`), secret *values* in external systems (rotation is a procedure), or the registry's image bytes.

### Three convergence loops

**1. Hosts — pull-only.** Each host runs `nixos-rebuild switch` against a **`deploy` branch** every **5 minutes during 06:00–24:00 UTC** (quiet 00:00–06:00). An idle tick is a near-no-op (fetch + cached eval + no build + no-op switch — no service disruption); it can be `git ls-remote`-gated to be near-zero. The `deploy` branch tracks the **committed `flake.lock`** (never auto-bumps inputs) and is **fast-forwarded by the runner only after `nix flake check` passes** on `main` — so hosts only ever deploy a build-verified commit. A changed `compose.yaml`/config arrives this way, and `restartTriggers` then does `down && up` for that pod.

> *Amends ADR-0008/0017:* a 5-minute pull makes a separate runner→host push redundant, so **it is dropped** — host convergence is 100% pull. The runner therefore **never needs `hosts:22` or a deploy key**, shrinking its blast radius (no host root). Its job narrows to: build images (ADR-0017), `terraform apply` the mesh, and fast-forward `deploy` after `nix flake check`. (The human `admin` group still has `hosts:22` per ADR-0013.)

**2. Mesh — alert-only.** A scheduled `terraform plan` (**daily**) detects out-of-band NetBird changes and **alerts**; a human chooses to codify-into-git or `terraform apply` to revert. `apply` runs on merge (the runner), never on a timer — so an emergency dashboard action is never silently reverted.

**3. Containers — no standalone timer.** Convergence is covered by: docker `restart: unless-stopped` (crashes self-heal), `restartTriggers` (a changed compose → `down && up` on the next rebuild), and the host pull loop (carries the change). A container *unexpectedly* down with no git change is **surfaced by observability as an alert** (ADR-0015), not auto-reverted — matching the mesh's alert-only posture, and leaving a manual `docker stop` to stick for debugging. The declarative `enable` flag (ADR-0016) is the canonical on/off.

### Drift posture

Convergence is **periodic + push-triggered, not continuous.** Where re-imposing git is safe and deterministic, it's **automatic** (host rebuild, crash restart-policy, `restartTriggers`). Where it's genuine runtime drift, it's **alerted, human-decides** (mesh `plan`; container-down via observability). That is what *enforces* "git is the only control surface" — drift is reverted on the next loop or surfaced — without a controller silently undoing an intentional emergency action.

### Safety

- The `deploy`-branch gate (`nix flake check` before fast-forward) keeps a broken `main` off the hosts.
- Hosts pull `deploy` from the **external remote** (GitHub), never from in-house GitLab — a GitLab outage must not break the ability to deploy its own fix (no circular dependency).
- NixOS atomic generations give instant rollback; optionally enable `autoUpgrade` health-check + auto-rollback per host.
- Optional: stagger per-host pull offsets so a check-passing-but-runtime-broken deploy doesn't hit all three at once.

### Bootstrap

The runner (build + `deploy`-branch advancer) arrives with **GitLab** — the GitOps-engine phase, and the last thing hand-deployed (the engine can't deploy itself). Until then, advance `deploy` manually (`nix flake check` locally, fast-forward) and run Terraform by hand. The 5-minute host pull works from Phase 2 on; from the first app (Nextcloud) onward, everything flows through the loop.

## Consequences

- **Low idle overhead:** a 5-min pull is a near-no-op (optionally `ls-remote`-gated); the mesh `plan` is a daily read-only API compare; no container timer.
- **Pull-only deploy removes the runner's host root** — a real blast-radius cut for the crown-jewel runner (ADR-0017).
- Reconciliation is convergence-on-cadence: drift is corrected within one loop (auto where safe) or alerted (where judgment is needed); out-of-band changes don't persist.
- Cross-plane changes (a new service) are eventually-consistent: `terraform apply` (on merge) normally lands before a host's next pull (≤5 min) starts the pod, so policy/DNS precede reachability.

## Alternatives considered

- **Continuous reconciliation** (a per-host agent watching the repo) — rejected: overkill for three hosts; cadence suffices.
- **Runner pushes to hosts** (deploy-rs/colmena — ADR-0008's original) — superseded by the 5-min pull, which subsumes it and avoids giving the runner host root.
- **Per-pod container reconcile timer** — dropped: restart-policy + `restartTriggers` + the pull cover real needs; the timer only added auto-reverting a manual stop (a debugging anti-feature) plus an enable-gating complication.
- **Mesh auto-apply** — rejected: would silently revert a legitimate emergency dashboard action; alert-only keeps the human in the loop.
