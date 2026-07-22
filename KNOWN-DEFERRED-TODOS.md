# Known Deferred TODOs

Intentionally-deferred work — known issues we've **decided not to fix yet**, captured with
enough context to pick up cold in a fresh session. This is not a tracker for unknowns;
every entry is a deliberate deferral. Remove an entry once it's fixed (fold the detail
into the PR / runbook).

---

## dnd-worker's python base image has no single-service refresh vehicle

- **Logged:** 2026-07-20
- **Severity:** low — image drift only; no functional issue. dnd-worker runs, just on an older
  python base than the other pipeline services that got refreshed.

**Why deferred.** Its base only refreshes when *something* touches `app/dnd-worker`'s build
inputs to trigger the GitLab rebuild + pin. There's no pending honest change to ride, and
manufacturing a filler commit to force the rebuild was **explicitly declined** (Daniel, no
scaffolding — memory `daniel-working-style`). Renovate can't propose it either: the running
image is a mesh-registry digest (pin-bot territory, not Renovate — ADR-0031), and the base
`FROM` bump needs a Dockerfile-touching change that isn't currently warranted on its own.

**The fix.** Fold the base refresh into the **next legitimate dnd-worker change** (any
Dockerfile/`app/**` edit rebuilds it and the pin-bot carries the new digest), or raise a
deliberate base-bump PR if/when the drift becomes worth a standalone rebuild. Do **not** create
a no-op commit purely to trigger it.

**Pointers.** `app/dnd-worker/Dockerfile` (the `FROM`) · ADR-0031 (rebuild/pin cadence) ·
memory `image-pinbot-and-opus`, `daniel-working-style`.

---

## Mullvad IPv6 exit fix (#514) is applied but not empirically verified

- **Logged:** 2026-07-20
- **Severity:** verification-pending, not a deferred fix. The change is **merged and applied**
  (`netbird/routes.tf`, `network_id … -v6` suffix so `::/0` counts as an independent exit node
  per netbird 0.74.2 `SetExclusiveExitNode` / PR #6640). What's outstanding is confirming it
  actually stops the leak.

**Why it needs Daniel, not a session.** Route *selection* is client-side and keyed to the old
network id, so each exit consumer must toggle the exit node **off then on once** to pick up the
renamed route: on the **phone** and on **nixsurfer** (the two `acc_exit` peers). ⚠️ not on the
phone *while* relying on that tunnel. Then `netbird status -d` on each should show the IPv6
default route going through the exit, with no clearnet IPv6 leak.

**Pointers.** `netbird/routes.tf` (the `-v6` route) · #514 · memory `mullvad-exit-node`
(⭐⭐ mesh pushes NO DNS; IPv6 exit is the open verification).

---

## Staged reboots have no off-host visibility (reboot-round Increment A)

- **Logged:** 2026-07-21 (ADR-0049 session; design agreed, deliberately deferred)
- **Severity:** low-and-dormant — the 2026-07-21 reaper drill cleared all staged debt, so
  nothing is staged *today*; the next flake.lock kernel-triad bump (t2) re-creates it.

**Gap.** An ADR-0021-staged host reports `success` to `deploy_<host>` (staged IS healthy),
so a "reboot pending for N days" state is invisible off-host and can silently age. Agreed
design, not yet built: track `staged_since` (the staged file's mtime resets on every
restage — needs a first-staged marker), push a `reboot_<host>` Gatus signal with a ~24h
grace window, and write the reboot-round runbook (whole-estate event: stop ALL pods —
Daniel's simplification; t0/t1 structurally cannot stage a reboot; the reaper is the
proven vehicle, drill-validated 2026-07-21 including the msa2→nas→kopia NFS ordering).

**Pointers.** ADR-0021 · ADR-0049 · `control/rpi3-reaper/reaper-mission.sh` · memory
`update-automation-adr-0049` (drill timeline).

