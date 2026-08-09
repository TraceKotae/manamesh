# Runbook: the reboot round (activating ADR-0021-staged generations)

A **t2 kernel-triad bump** (flake.lock: kernel / initrd / kernel-modules) does not live-switch:
the deploy loop stages it with `nixos-rebuild boot` and waits for an **orchestrated reboot**
(ADR-0021 Increment 1 — no auto-reboot; a human runs the round). t0/t1 updates structurally
cannot stage a reboot, so a round is rare and, by Daniel's simplification, **estate-wide**:
when one host has the debt the others typically share the same lock bump — stop everything,
reboot everything, verify everything once.

## Signals (Increment A, 2026-07-22)

- **Gatus `reboot` group** (`reboot_msa2` / `reboot_nas` / `reboot_kopia`): pushed only while a
  reboot is staged — green while the debt is **<24h** old, **red + email/ntfy once overdue**
  (error text carries the age in hours), one resolving green when the round completes. No
  heartbeat: stale green between rounds is normal. `deploy_<host>` stays green throughout
  (staged IS healthy — deliberate).
- On-host: `journalctl -u manamesh-deploy-apply` shows `reboot-required change STAGED`;
  state files `/var/lib/manamesh/state/{staged,staged_top,staged_since}` (`staged_since` =
  epoch when the debt began; survives restages).

## The round (~15 min, one sitting)

Do it **outside 03:00–06:00 UTC** — the deploy loop's quiet hours, where the post-reboot
finalize and the resolving Gatus push would wait for the 06:00 tick. That window already
contains the 03:05–03:55 backup window, so avoiding it covers both.

> Corrected 2026-08-09 (it read `00:00–06:00`, and a round was run at 01:50 UTC against the
> real cadence). ADR-0056 amendment #8 widened the loop's night window to **00:00–02:55** in
> lockstep with the train's merge window, so the small hours before 03:00 are a fine time to
> run a round — the loop is ticking every 5 min and finalizes promptly. Verified against the
> live timer, which is the authority here: `OnCalendar=00..02,06..23:00/5:00 UTC`.

1. **Stop all pods on msa2** — frees nas's NFS hard mount (nas's shutdown otherwise hangs
   while msa2 holds it — the reaper-mission ordering lesson):
   `ssh root@msa2 'systemctl stop "manamesh-pod-*"'`
2. **Reboot kopia** (independent): `ssh root@kopia systemctl reboot` — wait for ssh back.
3. **Reboot nas**: `ssh root@nas systemctl reboot` — wait for ssh back and
   `zpool list tank` healthy. Storage must be up **before** msa2 boots.
4. **Reboot msa2**: `ssh root@msa2 systemctl reboot` — pods start on boot with `/tank`
   available. (If msa2 ever boots while nas is down, tank-backed pods strand with partial
   stacks: remedy = `ls /tank` to re-trigger the automount, then restart the affected pods.)
5. **Verify** (merged ≠ landed): on each host the next loop tick logs
   `rebooted into staged <sha> — finalizing` then `switched to <sha> and healthy`;
   `deploy` group 3× green; `reboot_*` shows the resolving green; spot-check services
   from a client peer (never a hairpin curl from msa2 itself).

**Alternative vehicle — the reaper (drill-proven 2026-07-21):** powering on the reaper Pi
halts the whole estate in dependency order (msa2 → nas → kopia, ~3 min) and powers itself
off; then power the hosts back on **storage-first (kopia/nas, then msa2)** and the staged
generations activate at boot. Use it when a full power cycle is wanted anyway. Never
auth-test the reaper key (memory: `reaper-pi`).

## Bad-boot caveat (unchanged from ADR-0021)

A staged generation has **no pre-activation check**, and a post-reboot rollback is a no-op —
a kernel that fails to boot is **console recovery** until systemd-boot boot-counting lands
(the Increment 2 prerequisite). This is why the round is attended, never scheduled.
