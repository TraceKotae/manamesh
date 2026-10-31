# 21. Reboot-required updates: staged boot + storage-aware orchestration

- Status: Proposed (design captured; implemented incrementally — see Decision)
- Date: 2026-06-09
- Deciders: Daniel
- Amends: ADR-0011 (backup stop/start), ADR-0018/0020 (reconciliation / the pull loop)
- Amended: 2026-07-22 — **Increment A (visibility)** built, between Increment 1 (staging, live) and the still-gated Increment 2 (auto-reboot): a `staged_since` first-staged marker (survives restages — the staged files' mtimes reset on every restage), a `reboot_<host>` Gatus push signal (green <24h of debt, red + alert once overdue, resolving green on finalize; `deploy_<host>` deliberately stays green while staged), and `docs/runbook-reboot-round.md` (the attended whole-estate round: stop msa2 pods → kopia → nas → msa2, storage-first power-up; the reaper is the drilled full-power-cycle alternative).
- Amended: 2026-09-14 — the post-reboot finalize is a switch onto the generation already booted, so it no longer rolls back or quarantines: a nonzero switch or failed health-check there is logged and the sha recorded applied (ADR-0020's 2026-09-14 amendment, [[msa2-fstrim-activation-quarantine]]). A bad boot is still console recovery.
- Amended: 2026-10-30 — a landing the switch itself would refuse stages too, on the host it changes and no other (Daniel's call, [[landing-restarts-dhcpcd-live]]). `modules/deploy-pull.nix` lists dhcpcd's and udevd's units as NixOS's `system.switch.inhibitors` and the apply asks the switch's own `check` before any live switch; any answer but yes takes the `boot` lane. So a change that would restart a host's network programs needs neither the press's marker nor its author's memory, and the bare dbus flip below stages instead of being quarantined. The refusal binds a switch by hand too, which `NIXOS_NO_CHECK=1` forces. Daniel chose this over parsing `dry-activate`'s plan, which is the switch's own answer but prose on stderr, guards the apply alone and writes a secrets generation at every landing.
- Amended: 2026-10-31 — the staged→applied reconcile runs at boot (Daniel's call, [[deploy-staged-reconcile-at-boot]], [[press-deploy-poke-dns]]). Each host pokes its own pull two minutes after a boot, through the forge poke's own script so the quiet hours hold (`modules/deploy-poke.nix`), so a box that booted into its staged generation finalizes then and not at its next half-hour tick. The press's estate-wide poke at `6-finalize`, which failed DNS on every press read, is gone.

## Context

The pull loop (ADR-0020) applies changes with a live `nixos-rebuild switch`. Some changes **cannot** be applied live and need a reboot:

- **Kernel / initrd / kernel-modules** — the new kernel only runs after a reboot.
- **dbus implementation** — NixOS 26.05 makes `dbus-broker` the default. A live switch across a dbus-implementation change is *deliberately refused* ("changes to critical components… Switching into this system is not recommended"); the sanctioned fix is `nixos-rebuild boot` + reboot. We hit exactly this on 25.11→26.05: the live switch failed with **status 4 "Failed to reload dbus-broker.service"**; the loop correctly *quarantined* it; manual reboots finalized 26.05 (and the boot itself was clean — the failure was purely the live D-Bus swap).

Rebooting **nas is not standalone.** nas is msa2's NFS storage provider (`/tank`, a `hard` mount). An autonomous nas reboot makes msa2 pods doing `/tank` I/O block in uninterruptible sleep → starved / crash-looping services. And the *clean shutdown of nas itself* hangs when `nfs-server` / `umount /tank` can't stop — observed live: nas hung in shutdown during the 26.05 reboot (no disk-LED activity) and needed a hard power-off (ZFS rode it out — copy-on-write + ZIL replay, no data loss).

## Decision

### Detect reboot-required; stage with `boot`, never live-switch it
The loop builds the new toplevel and compares the **booted** vs **new** `kernel`/`initrd`/`kernel-modules`. (A bare **dbus**-implementation change is *not* in this triad: it is caught **transitively**, via the kernel bump that accompanies it in practice — as 25.11→26.05 did. A dbus-only swap with an *unchanged* kernel would fall through to the live switch, hit the status-4 refusal, and be **rolled back best-effort + quarantined** (ADR-0020 amendment 2026-06-10; the rollback's own activation may hit the same refusal — logged, no worse than the previous stall, and the profile pointer stays truthfully on the prior generation) — never bricked. Explicit dbus detection is a listed pre-Increment-2 refinement, not present in Increment 1.) For a reboot-required change it runs **`nixos-rebuild boot`** (stage the bootloader, no live activation → no D-Bus/critical-component false-fail) and records a `staged` state; it does **not** live-`switch` and does **not** auto-reboot. The change activates on the next orchestrated reboot, after which the loop finalizes (records `applied`, health-checks) and clears `staged`.

### Orchestrate the reboot in the maintenance window, storage-aware
The reboot runs in the nightly maintenance window (ADR-0011 already stops pods for snapshots), driven by **msa2** (it owns pod lifecycle + backup orchestration):

- **nas — drain first.** Stop msa2's `/tank`-consuming pods **and** nas's `nfs-server` → reboot nas → **wait until `/tank` is healthy again** (poll, not a blind `sleep`), with a timeout → alert → restart pods. The drain prevents *both* the consumer-starve **and** the clean-shutdown hang we hit.
- **kopia** — reboot freely (no live dependents; just not mid-backup).
- **msa2** — reboot affects only its own pods (`restart: unless-stopped` + they return on boot); a brief in-window blip.

### Never restart a consumer onto dead storage
Pod restart after a nas reboot is **gated on `/tank` actually mounted + reachable**. If nas does not return within the timeout, pods stay down and an alert fires — never restart onto a dead `hard` mount (a blind `sleep` would do exactly that if nas is slow/stuck).

### The auto-rollback guarantee does NOT extend to the reboot class
The loop's health-check + **auto-rollback** (ADR-0020) protects **live switches only**. A reboot-staged change sits outside it in both directions:

- **No pre-activation check.** `boot` stages the bootloader without activating, so there is nothing to health-check until the reboot happens.
- **Post-reboot rollback is a no-op.** When the loop finalizes *after* the reboot, it captures `old_gen` from the **already-booted** system — which is the new (possibly-bad) generation, because `boot` made it the system profile. A failed health-check there reverted the box *to itself* — and quarantined the sha it was running, until the 2026-09-14 amendment made that pass log and record applied instead. The finalize switch can still roll back a bad **userland** layer, but **not the booted kernel**. Real recovery for a bad boot is the **systemd-boot generation menu** — console / physical access; on headless nas/kopia with microseg blocking LAN-SSH, a physical visit.

So the **highest-risk** class (a bad kernel) is currently the **least** protected. **Until systemd-boot boot-counting + a `boot-complete.target` health gate land, a bad reboot is console-recovery only.** Boot-counting (auto-revert to the previous entry if the new one fails to reach `boot-complete.target` N times) is therefore a **hard prerequisite for Increment 2**: once reboots are unattended in the 03:00 window, a bad kernel boot on nas takes the whole estate's storage down until someone physically attends it — exactly the failure this orchestration exists to prevent. It is tolerable for **Increment 1** only because there is no auto-reboot — a human is already at the machine when the staged change activates.

## Consequences

- Reboot-required updates (kernel, dbus) flow through the loop safely: staged with `boot` (no live-switch false-fail), then activated in a controlled, storage-aware reboot — no consumer starvation, no clean-shutdown hangs.
- Requires a small **host-dependency model** in the orchestrator (`nas ⟵ msa2`) and a `staged` loop state alongside `applied`/`quarantined`.
- Reboot-required updates are **deferred to the next maintenance window** (accepted — kernels aren't urgent; the security-relevant fast path is still the live switch for everything else).
- **Auto-rollback gap (reboot class).** The health-check/auto-rollback covers live switches only; a reboot-staged change has no pre-activation check and a post-reboot rollback is a no-op (`old_gen` == the booted bad gen). A bad **boot** is **console-recovery until boot-counting lands** — acceptable for Increment 1 (no auto-reboot; a human is present), a **blocker for Increment 2** (see the subsection above).
- **`kernel-modules` in the triad is mildly over-conservative.** A pure `boot.kernelModules`/`modulePackages` change with an *unchanged* kernel is technically live-switchable, but the comparison forces a (deferred) reboot for it. Kept deliberately — a module/kernel ABI mismatch is nasty and the only cost is an occasional unnecessary reboot. Documented, not fixed.
- **The reboot path is brand-new and unexercised.** The 26.05 migration ran the *old* quarantine path; this detection/staging code first executes against the **next** kernel bump. Increment 1's no-auto-reboot scope keeps that first-run blast radius small (a human is in the loop).
- **Increment 1 (now, `modules/deploy-pull.nix`):** detection + `boot`-staging + the `staged` state, with **no auto-reboot** — a human performs the reboot (draining nas by hand). This already removes the live-switch false-fail / quarantine churn for kernel & dbus bumps.
- **Increment 2 (with backup orchestration, Phase 9):** the automated in-window reboot + nas drain + wait-until-healthy gate. **Prerequisite: systemd-boot boot-counting + a `boot-complete.target` health gate** (above) — an unattended reboot must be able to auto-revert a bad boot without a console.

## Alternatives considered

- **Live `switch` for everything** — false-fails on dbus and cannot activate a new kernel; rejected.
- **Fixed `sleep` around a nas reboot** — wasteful when nas is fast (~4 min), and *races* (restarts pods onto dead NFS) when nas is slow/stuck; rejected for wait-until-healthy.
- **Auto-reboot each host independently on a reboot-required change** — starves msa2 (the nas dependency) and can hang nas's own shutdown; rejected for the orchestrated drain.
- **systemd-boot boot-counting / boot auto-assessment** — guards a bad *boot* (auto-revert to the prior entry if the new one fails to reach `boot-complete.target`). Orthogonal to the storage dependency, but it closes the reboot-class rollback gap above — **promoted from "revisit separately" to a hard prerequisite for Increment 2** (see Consequences).
