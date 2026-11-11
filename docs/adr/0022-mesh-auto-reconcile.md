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
- Amended: 2026-11-11 ([[applier-on-forge]], Daniel) — **the applier is `forgebee`, the box
  that hosts the forge, and break-glass stops it with a hold instead of powering a Pi off**
  (the Amendment at the end). Where the text below says "the Pi", read "the applier"; the
  kick is `sudo systemctl start manamesh-reconcile` on forgebee.
- Amended: 2026-11-11 ([[applier-state-backup]], Daniel) — **the two states are backed up every
  night with the forge's kopia job, as they are**, so root on kopia, msa2 and nas can read their
  setup keys too, and a disk that loses them is a restore (the last Amendment).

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

## Amendment 2026-11-11 — the applier is forgebee, and break-glass is a hold

Decided in [[pi-consolidation]] #2 on Daniel's calls: the applier moves to the forge's box —
*"netbird Terraform could go onto the forge, which fits its role."* (2026-11-07) — and, to the
agent's proposal of how it is stopped there, *"2. ok"* (2026-11-11).

- **Where it runs.** `forgebee`, the Beelink that hosts the forge, plans and applies `netbird/` and
  `dns/` every 30 minutes and runs the daily drift plan (its repo, `modules/manamesh-reconcile.nix`).
  watchpi keeps Gatus and still pulls `deploy`, for Gatus's config alone. The move followed ADR-0076
  decision 7: watchpi's applier off, the two states carried over once with their hashes equal on both
  ends, forgebee's applier on, and one real write read back from NetBird's API.
- **What stays true of "Why this is safe".** Broken HCL still cannot reach `deploy`. The applier still
  reaches NetBird's and Cloudflare's APIs over the internet, and its own code still lives outside the
  repository it applies — in forgebee's repo, on msa2's GitLab. It reads `deploy` from the forge's own
  door over the mesh, through `srv_acc_forge`, as watchpi has since ADR-0070: a merged change that
  takes that grant away stops the applier's pull, and so the revert's too. The way back is then one
  edit on the dashboard — the peer put back into the group — after which the applier pulls the
  revert by itself; no hold is needed, because a tick that cannot pull plans nothing. The forge and
  its reader are one box now, and the path between them stays on it (0.9 ms to connect, measured).
- **Break-glass: the hold.** Step 1 above, "power off the Pi", cannot be taken on the box that hosts
  the forge. The applier is stopped by a flag instead: `manamesh-applier hold <why>`, as root at
  forgebee's console or over ssh. It waits for a tick in flight; from then on every tick says `HELD`
  in the journal and does nothing — no pull, no plan, no apply — until `manamesh-applier release`.
  The flag survives a reboot, so "codify before the Pi comes back up" becomes "codify before the
  release": steps 2 and 3 stand as written, and a change that is not on `deploy` at the release is
  reverted by the next tick. `manamesh-tofu` by hand is not held: it is the operator's own tool.
- **A hold nobody released is seen.** A Pi that was powered off was conspicuous; a flag is not, and a
  hold left standing stops the mesh from following the repo. `hosts_forgebee` reds on one older than
  six hours (`applier-held-<N>h`) — the agent's proposal, Daniel the same day: *"6h ok"*. It is a
  setting of the module (`manamesh.applier.holdBoundHours`), and the signal was fired once on purpose:
  red on Gatus at 14:08:38Z on a flag aged to seven hours, green five seconds later on its release.
- **A box with no state refuses.** Against no state a plan reads as "create everything". So on a box
  whose state is missing `manamesh-tofu` runs only the commands that read none, and an enabled applier
  fails its tick by name. That is watchpi since the states left it, and forgebee should they be lost.

Weighed and not taken: reading `deploy` from the forge's repository on the box's own disk, with no
mesh policy and no token in the path (Gitaly's storage is not an interface, and ADR-0068 would have to
record a local path for it); stopping the timers by hand with `systemctl`, as the procedures did on
watchpi (it does not survive a reboot, and nothing shows it); powering the applier's box off, as before
(it is the forge).

## Amendment 2026-11-11 — the two states are backed up, as they are

Decided in [[pi-consolidation]] #18 ([[applier-state-backup]]) on Daniel's calls: a copy goes into
kopia as it is, like every service's data — *"as is."* — and it rides the forge's own nightly job —
*"everything in the forge job"*.

- **What is taken.** forgebee's `kopia-backup-forgebee-forge`, which msa2's `forge` job starts at
  03:08 UTC, copies both states whole under the applier's lock (`manamesh-applier copy-states`) into
  its own folder under `/run` and snapshots that as `root@forgebee` before the forge's pod stops. A
  state that is missing, empty or unreadable, a copy that differs from its original, or a lock still
  held after five minutes fails the job, and no copy is kept that night. The same job takes the forge's
  mesh identity, the sidecar's NetBird state, with the pod stopped.
- **Who can read it.** The states hold every setup key in the clear. In kopia they are open to root
  on kopia, msa2 and nas as well as to root on forgebee: every kopia client shares one password, and
  root on kopia reads every snapshot (`docs/runbook-backups.md`).
- **What a lost disk costs.** "A box with no state refuses" stands; what follows the refusal is a
  restore — forgebee's README, «Restoring the states from kopia» — instead of every object imported
  again by hand. Drilled on 2026-11-11: both states restored from that evening's snapshot equalled
  the live ones byte for byte, and a plan from each said no changes.

Weighed and not taken: a copy encrypted to forgebee's key and the admin set, which keeps the keys as
closed as before at the price of machinery that can fail quietly and a YubiKey touch at a restore
after a lost disk; a job of its own beside the forge's, with its own name in the morning's verdict
and a drill that never stops GitLab.
