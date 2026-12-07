# 22. Mesh control plane auto-reconciles from git

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0022-mesh-auto-reconcile.md)
> adds the evidence, the moves between boxes and the calls as they were made.

- Status: Accepted; amended 2026-08-20 and 2026-11-11 (twice)
- Date: 2026-06-09
- Deciders: Daniel
- Amends: ADR-0018 (the mesh moves from alert-only to automatic apply), ADR-0020 (the applier
  becomes autonomous)

## Context

Once the hosts converged from git by themselves, one step was still manual: NetBird's configuration
was applied by a person running `manamesh-tofu apply` after a merge, on the applier — a Pi that
ADR-0020 had given the admin token and the in-house state. ADR-0018 kept that step manual because a
`tofu apply` has no health check and rollback like the hosts' deploy loop, and mesh changes —
policies, DNS, default-deny — were judged to need judgment. The aim now: a merge to `deploy`
converges the mesh exactly as it converges the hosts.

## Decision

The applier runs **`manamesh-tofu-reconcile` on a timer**, mirroring the hosts' deploy loop:

1. `git pull --ff-only origin deploy`;
2. `tofu plan -detailed-exitcode -out=<plan>` — in sync, nothing to do; a diff, `tofu apply <plan>`,
   the exact saved plan with no second plan in between; an error, a failed tick that alerts.

Apply is automatic, and the NetBird dashboard becomes break-glass: `plan` refreshes live state, so an
out-of-band edit to a managed resource is drift, reverted on the next tick. Git is the only source of
truth. The daily drift plan (ADR-0018) stays, as a second detector.

**Break-glass means stopping the applier first.** Otherwise an emergency change — a dashboard edit,
or a hand `manamesh-tofu apply` of an unmerged change — is undone on the next tick. So: stop the
applier; make the change; codify it into git and land it on `deploy` before the applier runs again,
or it is reverted. With the applier running, git is authoritative; the dashboard is only while it is
stopped.

### Why this is safe without a rollback of mesh state

A `tofu apply` cannot heal itself the way an atomic NixOS switch can. Three properties make automatic
apply acceptable anyway:

1. **Broken HCL cannot reach `deploy`.** The gate runs a secret-less `tofu fmt -check`,
   `init -backend=false` and `validate` before `deploy` moves.
2. **The applier cannot lock itself out.** It reaches NetBird's API over the internet, never through
   the mesh or a mesh policy, and its own code lives outside the repository it applies, so no merged
   change can break the loop itself. A valid but wrong change — an over-broad policy, say — is always
   recoverable by `git revert`, which the loop then applies.
3. **A bounded, visible blast radius.** At worst, reachability degrades for one tick's window until a
   revert merges; every plan is logged before it is applied, with the commit it reconciled.

## Consequences

- Full GitOps including NetBird: no human in the apply path, and the mesh converges within a tick of
  a merge, as the hosts do.
- The dashboard is truly break-glass: what is changed there is reverted.
- The applier's own tooling is never deployed by the loop it runs — on the Pi it was a
  hand-provisioned exception (ADR-0020), and on forgebee it lives in that box's own repository.
- A bad but valid mesh change propagates by itself, and is recovered by a revert. Accepted, given
  the safety above.

## Alternatives considered

- **Event-driven, a webhook on merge** — rejected: the Pi had no inbound reachability, and
  GitHub-hosted Actions were off the mesh; a poll loop is the same shape as host convergence.
- **A CI runner on the applier** — rejected: it would put a runner back into the deploy path that
  ADR-0020 removed.
- **Keeping apply manual** — rejected: it was the last non-GitOps step, and the safety above makes
  automation acceptable.

## Amendments

### 2026-08-20 — the cadence is 30 minutes, not 5

With the applier on watchpi (ADR-0076), a tick cost a measured 20 s of wall time, 40 s of CPU and
~100 MB on the 1 GB box, plus a refresh of NetBird's state through its API, and the 5-minute cadence
bought properties that no longer held at full strength (ADR-0018's amendment of the same date). The
dashboard-revert window is therefore about 30 minutes, and a mesh change that must not wait is applied
at once with `sudo systemctl start manamesh-reconcile` on the applier.

### 2026-11-11 — the applier is forgebee, and break-glass is a hold

The applier moved to forgebee, the box that hosts the forge (Daniel: *"netbird Terraform could go onto
the forge, which fits its role."*). It plans and applies `netbird/` and `dns/` every 30 minutes and
runs the daily drift plan, from `modules/manamesh-reconcile.nix` in forgebee's own repository — still
outside the repository it applies. It reads `deploy` from the forge over the mesh, through
`srv_acc_forge`: a merged change that took that grant away would stop the revert's pull too, and the
way back is one dashboard edit, after which the applier pulls the revert by itself.

The box that hosts the forge cannot be powered off for break-glass, so the applier is stopped by a
flag: `manamesh-applier hold <why>`, as root. It waits for a tick in flight; every tick then logs
`HELD` and does nothing — no pull, no plan, no apply — until `manamesh-applier release`. The flag
survives a reboot, so "before the applier runs again" means before the release. A hand
`manamesh-tofu` is not held: it is the operator's own tool. A hold left standing would stop the mesh
following the repo with nothing to show it, so `hosts_forgebee` reds on one older than six hours.
And a box with no state refuses: against no state a plan reads as "create everything", so there
`manamesh-tofu` runs only the commands that read none, and an enabled applier fails its tick by name.

Weighed and not taken: reading `deploy` from the forge's repository on the box's own disk (Gitaly's
storage is not an interface, and ADR-0068 would have to record a local path for it); stopping the
timers by hand (it does not survive a reboot, and nothing shows it).

### 2026-11-11 — the two states are backed up, as they are

Both Terraform states go into kopia every night as they are, in the forge's own job: forgebee's backup
unit copies them whole under the applier's lock and snapshots the copy before the forge's pod stops.
A state that is missing, empty or unreadable, a copy that differs from its original, or a lock still
held after five minutes fails the job, and no copy is kept that night. The same job takes the forge's
mesh identity, its sidecar's NetBird state, with the pod stopped. The states hold every setup
key in the clear, so in kopia they are open to root on kopia, msa2 and nas as well as on forgebee:
every kopia client shares one password. A lost disk is then a restore, not every object imported
again by hand.

Weighed and not taken: a copy encrypted to forgebee's key and the admin set, as closed as before at
the price of machinery that can fail quietly and a YubiKey touch at a restore; a backup job of its
own beside the forge's.
