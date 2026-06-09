# 22. Mesh control plane auto-reconciles from git

- Status: Accepted
- Date: 2026-06-09
- Deciders: Daniel

## Context

After Phase 5.0 the whole estate is GitOps-driven except one step: NetBird (the mesh
control plane) changes are applied by a human running `manamesh-tofu apply` on the Pi
after a merge (ADR-0018: *"mesh = plan-daily-alert, apply on merge"*; ADR-0020 placed
the applier on the Pi with the admin token + in-house state). That manual
`ssh pi … apply` is the last non-GitOps action in the estate.

ADR-0018 kept it manual because a `tofu apply` has no per-host health-check +
auto-rollback like the host deploy-pull loop, and mesh changes (ACLs, DNS,
default-deny) were judged to "need judgment". We now want full GitOps **including**
NetBird — a merge to `deploy` should converge the mesh exactly as it converges hosts.

## Decision

The Pi runs **`manamesh-tofu-reconcile`** on a **5-minute timer**, mirroring the host
deploy-pull loop for the control plane:

1. `git pull --ff-only origin deploy`
2. `tofu plan -detailed-exitcode -out=<plan>` — exit 0 (in sync) ⇒ no-op; exit 2
   (diff) ⇒ `tofu apply <plan>` (the **exact** saved plan — no re-plan, no TOCTOU);
   exit 1 ⇒ fail (alert).

`apply` is now automatic. The manual `manamesh-tofu apply` becomes **break-glass**,
and the NetBird **dashboard** is enforced break-glass: because `plan` refreshes live
state, an out-of-band dashboard edit to a tofu-managed resource is seen as drift and
**reverted on the next tick** — git is the sole source of truth.

This **amends ADR-0018** (mesh moves from "alert-only" to "auto") and **ADR-0020**
(the Pi applier becomes autonomous). The daily drift `plan` (ADR-0018) is retained as
a redundant out-of-band-drift detector and Phase-9 alert source.

## Why this is safe despite no mesh-state rollback

A `tofu apply` cannot self-heal a bad change the way an atomic `nixos-rebuild switch`
can. Three properties make auto-apply acceptable anyway:

1. **Broken HCL can't reach `deploy`.** CI gains a secret-less `tofu` gate
   (`fmt -check` + `init -backend=false` + `validate`) that `advance-deploy` now
   depends on. An invalid config never fast-forwards onto `deploy`.
2. **The applier can't lock itself out.** The Pi reaches the NetBird API at
   `api.netbird.io` over the **internet** (token-auth, TCP 443) and GitHub over
   `ssh.github.com:443` — neither path traverses the mesh data plane or is gated by
   any mesh ACL. And the reconcile script runs from `/usr/local/bin` (hand-installed),
   not from the repo checkout, so no merged change can break the loop itself. A
   valid-but-wrong change (e.g. an over-broad ACL) is therefore always recoverable by
   `git revert` — which the loop then auto-applies within ~5 min.
3. **Bounded, observable blast radius.** Worst case is degraded mesh reachability for
   one ~5-min window until a revert merges; every plan is logged before apply and the
   reconciled SHA is recorded for Phase-9 observability.

## Consequences

- Full GitOps **including** NetBird; the mesh converges ≤5 min after merge, matching
  the host loop. No human in the apply path.
- The dashboard is truly break-glass (auto-reverted), strengthening ADR-0020.
- The Pi's **own tooling** (the reconcile script + units) remains hand-provisioned via
  `control/rpi5/setup.sh` — the deliberate non-NixOS exception (ADR-0020); bumping it
  is a manual `setup.sh` re-run, not a GitOps action.
- A bad-but-valid mesh change auto-propagates (recoverable by revert). Accepted, given
  the recovery story above.

## Alternatives considered

- **Event-driven (webhook on merge).** Rejected: the Pi has no inbound reachability and
  GitHub-hosted Actions are off-mesh, so they cannot reach it; a poll loop is the
  architecturally-consistent fit (identical to host convergence).
- **Self-hosted GitHub runner on the Pi.** Rejected: re-introduces a runner into the
  deploy path that ADR-0020 deliberately removed; the poll loop needs no inbound
  exposure and no runner.
- **Keep apply manual (status quo).** Rejected: it is the last non-GitOps step, and the
  recovery story above makes automation safe.
