# 22. Mesh control plane auto-reconciles from git

- Status: Accepted
- Date: 2026-06-09
- Deciders: Daniel
- Amended: 2026-08-20 (ADR-0076: the applier is now `watchpi`) — **the reconcile
  cadence is 30 minutes, not 5** (Daniel). A tick costs a measured 20 s wall /
  40 s CPU / ~100 MB on the 1 GB box plus a NetBird API state refresh; the 5-min
  cadence bought properties that no longer hold at full strength (see the
  ADR-0018 amendment of the same date). Consequence: the dashboard-revert
  window below reads "within ~30 min"; the instant kick for a mesh change that
  must not wait is `sudo systemctl start manamesh-reconcile` on watchpi, and the
  break-glass procedure is unchanged in kind.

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

### Break-glass: making an out-of-band change *hold*

The loop reverts any un-codified change within ~5 min, so a genuine emergency action —
a NetBird dashboard edit, or a manual `manamesh-tofu apply` of an un-merged change —
is undone on the next tick unless the applier is **stopped first**. "Break-glass"
therefore means *break-glass while the applier is off*, and the procedure is:

1. **Power off the Pi** (its physical power button) — the simplest, unambiguous kill of
   the applier. `systemctl stop manamesh-tofu-reconcile.timer` is the soft equivalent
   when the Pi is reachable.
2. Make the out-of-band change (dashboard, or local `manamesh-tofu apply`).
3. **Codify the equivalent change into git and land it on `deploy` BEFORE the Pi comes
   back up.** On boot the loop reconciles after `OnBootSec=2min`; if the change isn't in
   `deploy` by then, it is reverted (power-on-before-codify = your fix is undone ~2 min
   later). The fast forward path is `git revert`/edit → merge → the loop applies it; the
   faster path is to also `manamesh-tofu apply` locally once the Pi is back.

So with the Pi **running**, git is the sole source of truth and all drift is reverted;
the dashboard is authoritative **only while the Pi is off**.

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
