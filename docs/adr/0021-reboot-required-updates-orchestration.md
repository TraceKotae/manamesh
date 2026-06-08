# 21. Reboot-required updates: staged boot + storage-aware orchestration

- Status: Proposed (design captured; implemented incrementally — see Decision)
- Date: 2026-06-09
- Deciders: Daniel
- Amends: ADR-0011 (backup stop/start), ADR-0018/0020 (reconciliation / the pull loop)

## Context

The pull loop (ADR-0020) applies changes with a live `nixos-rebuild switch`. Some changes **cannot** be applied live and need a reboot:

- **Kernel / initrd / kernel-modules** — the new kernel only runs after a reboot.
- **dbus implementation** — NixOS 26.05 makes `dbus-broker` the default. A live switch across a dbus-implementation change is *deliberately refused* ("changes to critical components… Switching into this system is not recommended"); the sanctioned fix is `nixos-rebuild boot` + reboot. We hit exactly this on 25.11→26.05: the live switch failed with **status 4 "Failed to reload dbus-broker.service"**; the loop correctly *quarantined* it; manual reboots finalized 26.05 (and the boot itself was clean — the failure was purely the live D-Bus swap).

Rebooting **nas is not standalone.** nas is msa2's NFS storage provider (`/tank`, a `hard` mount). An autonomous nas reboot makes msa2 pods doing `/tank` I/O block in uninterruptible sleep → starved / crash-looping services. And the *clean shutdown of nas itself* hangs when `nfs-server` / `umount /tank` can't stop — observed live: nas hung in shutdown during the 26.05 reboot (no disk-LED activity) and needed a hard power-off (ZFS rode it out — copy-on-write + ZIL replay, no data loss).

## Decision

### Detect reboot-required; stage with `boot`, never live-switch it
The loop builds the new toplevel and compares the **booted** vs **new** `kernel`/`initrd`/`kernel-modules` (a dbus-implementation change is likewise reboot-required). For a reboot-required change it runs **`nixos-rebuild boot`** (stage the bootloader, no live activation → no D-Bus/critical-component false-fail) and records a `staged` state; it does **not** live-`switch` and does **not** auto-reboot. The change activates on the next orchestrated reboot, after which the loop finalizes (records `applied`, health-checks) and clears `staged`.

### Orchestrate the reboot in the maintenance window, storage-aware
The reboot runs in the nightly maintenance window (ADR-0011 already stops pods for snapshots), driven by **msa2** (it owns pod lifecycle + backup orchestration):

- **nas — drain first.** Stop msa2's `/tank`-consuming pods **and** nas's `nfs-server` → reboot nas → **wait until `/tank` is healthy again** (poll, not a blind `sleep`), with a timeout → alert → restart pods. The drain prevents *both* the consumer-starve **and** the clean-shutdown hang we hit.
- **kopia** — reboot freely (no live dependents; just not mid-backup).
- **msa2** — reboot affects only its own pods (`restart: unless-stopped` + they return on boot); a brief in-window blip.

### Never restart a consumer onto dead storage
Pod restart after a nas reboot is **gated on `/tank` actually mounted + reachable**. If nas does not return within the timeout, pods stay down and an alert fires — never restart onto a dead `hard` mount (a blind `sleep` would do exactly that if nas is slow/stuck).

## Consequences

- Reboot-required updates (kernel, dbus) flow through the loop safely: staged with `boot` (no live-switch false-fail), then activated in a controlled, storage-aware reboot — no consumer starvation, no clean-shutdown hangs.
- Requires a small **host-dependency model** in the orchestrator (`nas ⟵ msa2`) and a `staged` loop state alongside `applied`/`quarantined`.
- Reboot-required updates are **deferred to the next maintenance window** (accepted — kernels aren't urgent; the security-relevant fast path is still the live switch for everything else).
- **Increment 1 (now, `modules/deploy-pull.nix`):** detection + `boot`-staging + the `staged` state, with **no auto-reboot** — a human performs the reboot (draining nas by hand). This already removes the live-switch false-fail / quarantine churn for kernel & dbus bumps.
- **Increment 2 (with backup orchestration, Phase 9):** the automated in-window reboot + nas drain + wait-until-healthy gate.

## Alternatives considered

- **Live `switch` for everything** — false-fails on dbus and cannot activate a new kernel; rejected.
- **Fixed `sleep` around a nas reboot** — wasteful when nas is fast (~4 min), and *races* (restarts pods onto dead NFS) when nas is slow/stuck; rejected for wait-until-healthy.
- **Auto-reboot each host independently on a reboot-required change** — starves msa2 (the nas dependency) and can hang nas's own shutdown; rejected for the orchestrated drain.
- **Enable systemd-boot boot-counting / auto-rollback** — complementary (guards a bad *boot*), but doesn't address the storage dependency; revisit separately.
