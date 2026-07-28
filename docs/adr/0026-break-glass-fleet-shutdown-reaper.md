# 26. Break-glass fleet shutdown: the reaper Pi

- Status: Accepted
- Date: 2026-06-11
- Deciders: Daniel
- Amended: 2026-06-12 — armed missions end with a **1-hour online patch window** after the self-update (mesh-reachable, `admin → reaper:22`) before the final poweroff, so the reaper itself can be fixed/disarmed while the estate is down; skippable via `reaper-no-linger` on the boot partition. The ends-powered-off invariant stands, shifted by the window (unit ceiling raised accordingly).
- Amended: 2026-07-28 — **nixci joins the targets** (the anticipated fourth host: ADR-0057's dedicated CI runner). Killed **last** — fully independent and stateless (an interrupted CI job just re-queues), so the estate-critical msa2 → nas → kopia order is untouched; deadline 300 s, mesh IP pinned 100.94.167.39, policy path free via the `hosts` aggregate. nixci accepts the identity through its own repo's copy of `modules/reaper-target.nix` (standalone flake — a reaper key rotation must update both copies). Revival is order-independent: a power press, unattended recovery. The card must be refreshed to pick up the new target (patch-window copy or `flash.sh --bake-only` — the mission script is baked, not pulled).

## Context

There is no out-of-band way to bring the estate down gracefully. The cases that want one — leaving for an extended period, a developing power/heat problem, "everything off, now, without touching three boxes" — are exactly the cases where depending on the estate itself (or on a human SSHing three hosts in the right order) is wrong. Two hard constraints shape any solution:

- **Shutdown order is load-bearing.** nas's own clean shutdown hangs while msa2 still holds the `hard` NFS automount (observed live during the 26.05 migration — ADR-0021's drain-first lesson). msa2 must be *fully* down before nas goes down.
- **The mesh is the only path.** The LAN runs default-deny microsegmentation with single-port router rules (ADR-0004); there is no inter-subnet SSH. Any kill path is a NetBird policy, which means it is Terraform (ADR-0002/0013/0022) — an out-of-band identity would be reverted by the reconcile loop within ~5 minutes.

The trigger should be usable remotely, survive months of disuse, and be hard to fire accidentally.

## Decision

A Raspberry Pi 3 (**"reaper"**, hostname `reaper`) that is normally **powered off** on a controlled power source. **Power-on is the trigger.** It is the estate's second sanctioned non-NixOS box, on the `control/rpi5` precedent (ADR-0020/0022): Raspberry Pi OS, with all on-device tooling repo-tracked in `control/rpi3-reaper/` and the SD card fully reproducible via `flash.sh`. Everything off the Pi is declarative.

**Armed mission** (`reaper-mission.service`, gated on a flag — see *Arming*): wait for NTP (fake-hwclock is months stale after long power-off; NetBird's management TLS needs real time) → ensure the mesh agent is connected → for each of **msa2, then nas, then kopia**: probe `tcp/22` (the one granted port — default-deny means no ICMP), skip if already dark, otherwise authenticate as `reaper` (which *is* the poweroff — see below), then **wait until probe-silent** with a per-host deadline, proceeding (and logging) on timeout → time-boxed, noninteractive, within-release **apt self-update** → poweroff. Every armed boot **terminates in poweroff** (EXIT trap + a unit-level backstop), success or failure. The mission is idempotent: re-powering re-runs it; dark hosts are skipped.

- **The dark-probe is correct by construction:** msa2's `/tank` automount carries `x-systemd.requires=netbird-mesh.service`, so the mount is released before the mesh agent stops — mesh-dark implies storage released; a hung unmount keeps the mesh up and the probe truthfully reports "not yet". "Graceful" is plain systemd shutdown semantics (pods `compose down`, ordered unmounts).
- **Mesh identity (ADR-0013):** identity group `frd_me_reaper`; capability group `srv_acc_hosts_ssh` → `hosts:22` (one-way, no posture — machine class). The capability group deliberately has **no `peers` attribute**: membership comes solely from setup-key `auto_groups` at enrollment, so reconcile never fights the seed (the srv_acc_whisper lesson). One-off setup key `control-reaper`, `ephemeral = false` (a peer that is off for months must not be auto-removed). `admin_tcp` gains `frd_me_reaper` as a destination (the rpi5 precedent) so the admin can SSH the Pi for commissioning, drills, and maintenance.
- **Least privilege on the hosts** (`modules/reaper-target.nix`, all hosts via the flake's `mkHost`): user `reaper` whose `authorized_keys` entry is `restrict,command="sudo systemctl poweroff"`, with a sudo rule scoped to exactly that command. Theft of the Pi or its SD yields a poweroff lever — no data, no shell, no pivot. Corollary: **any successful authentication with the reaper key powers the host off** — never auth-test it; verification is static inspection or a deliberate drill.
- **Arming:** the mission unit is condition-gated on `/boot/firmware/reaper-armed` — a file on the FAT boot partition, creatable/removable from any machine (or over SSH). The card ships **disarmed**; a disarmed boot provisions (first boot: install NetBird, enroll with the staged setup key, full update) and stays up for maintenance. Arming is a deliberate, separate act.
- **Updates = drills.** The mission's self-update at run N exists for run N+1, bounding staleness to one activation interval. Deliberate periodic drills (a real armed run, supervised) are the test *and* the freshness mechanism — devices like this die of rot, not load.
- **Pinned mesh IPs.** The reaper is not in the DNS zone's distribution groups; the mission script pins the hosts' stable mesh IPs (re-pin if a host ever re-enrolls). A future fourth host is reachable via the `hosts` aggregate automatically but must be added to the script's ordered list.

## Consequences

- **Zero new secret material in the repo.** The Pi's SSH public key lives in git; the private half is born for the SD and exists nowhere else; the setup key is one-off and spent at enrollment. No sops file, no `.sops.yaml` change. The reaper is the lowest-credential peer on the mesh.
- **The kill path depends on the NetBird control plane at trigger time** (management reachable, relay/STUN up). Accepted: the remote trigger (a controlled power source) has the same dependency envelope — no internet means it couldn't have been fired anyway. Reaper↔host connections may be **relayed** (no 51820 underlay rules for the Pi's subnet — the ADR-0004 friends precedent); fine for probes and one SSH command.
- **kopia resurrects daily (accepted — "let-wake").** Once Phase 10 lands, kopia arms its 03:00 UTC RTC alarm on every poweroff, reaper-initiated included; post-mission it wakes each day, idles its window, and sleeps again. Deliberately accepted: the mostly-off backup box keeps itself patched (it pulls `deploy` while awake) and stays air-gapped-by-schedule while the fleet is down. A keep-down hook (skip arming when a reaper flag is present) is a noted option for kopia's power module if this ever annoys.
- **Plug-restore semantics are the operator's job (accepted risk — Daniel, 2026-06-11):** the controlled power source must restore to OFF after a grid outage, or the Pi boots alongside the freshly-restored fleet and executes it.
- A mission mid-backup-window is safe by Phase-9 design (the orchestrator is resumable; a partial night continues next window). Phase-9 observability will see a mission as hosts-down — mission-awareness/suppression is an input to that design, not built here.
- Recovery/rebuild: re-flash via `flash.sh`; a wiped Pi re-enrolls via `tofu taint netbird_setup_key.reaper && apply` (the standard DR re-mint). Power-up of the fleet stays manual, reverse order: nas before msa2.

## Alternatives considered

- **NixOS on the Pi** — most consistent with the estate, rejected: 1 GiB RAM rules out on-device evaluation, a CI-built closure path needs an external binary cache (the in-house one is down by update time, by definition), and the rpi5 settles the imperative-control-device precedent.
- **LAN fallback SSH** — rejected: ADR-0004's microsegmentation would need per-subnet router holes and a second access model for one command's worth of traffic; the mesh dependency is accepted instead.
- **Reusing the `admin` group** — rejected: `admin` is the human class (posture-bound, full intent); the reaper is a machine with one verb. Identical L4 reach, different meaning — and the real privilege boundary is the forced command on the hosts, not the policy.
- **A GPIO maintenance jumper** — superseded by the armed-flag-on-FAT design: same determinism, editable from any machine, no hardware fiddling.
- **Time/network-based mode detection** — rejected: no RTC; a months-stale clock must not be able to pick the wrong mode.
