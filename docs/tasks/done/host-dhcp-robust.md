---
title: Host DHCP gets robust without losing router-agnosticism
description: "Keep dynamic LAN addresses (invariant: any router, any subnet — boxes move); kill the restart-teardown/start-hang class anyway; DNS boot-races get their ordering"
area: estate
type: investigate
parent: boxes-stay-on-mesh
status: done
priority: next
adr: "ADR-0080"
opened: 2026-08-22
closed: 2026-11-15
---

## What

The estate's servers get their LAN addresses from the router's DHCP via dhcpcd, and
their mesh names from NetBird DNS that is only up once the mesh is up. Both keep
biting: the 2026-08-22 outage (75 min, msa2 dark) was dhcpcd being restarted by a
config change and never coming back, and the first deploy-pull tick after every boot
can fail because mesh DNS isn't ready yet. This task decides how to make host
networking boring: addresses declared in the repo instead of leased, and boot-time
DNS consumers that wait or retry instead of failing.

*Old form: the sections below (not the Log) were written under the task format that asked the opening agent for criteria and a route, changed 2026-09-06. Read them as that agent's notes, not as agreed criteria, and pick the task up from its What.*

## Goal

**The invariant this task must not break (Daniel, 2026-08-22): the LAN underlay is
deliberately router-agnostic.** Hosts take DHCP on purpose — a box must come up
behind ANY router serving ANY subnet, because boxes move routers (nas and kopia
will, and more often in the future; the mesh is the estate's stable address layer,
never the LAN). Static LAN addressing is therefore REJECTED by invariant, not an
option. What remains is making dynamic addressing robust:

1. **systemd-networkd with `KeepConfiguration`** — the lead candidate: declarative
   per-interface DHCP, and a daemon restart/reconfigure does not tear down
   addresses or routes the way dhcpcd's exit measurably did. Also the native
   pairing for nspawn veths (ADR-0080 lane 1). Verify the KeepConfiguration
   semantics at the pin before trusting them.
2. **`networking.dhcpcd.persistent`** as an interim belt if staying on dhcpcd —
   dhcpcd deconfigures its interfaces on exit by default (the default-route
   deletion was measured); verify the option exists at the pin and keeps addresses
   across a unit restart. Cheap, ships ahead of the real fix if real.
3. **The restart-footprint guard** regardless of daemon: the CLAUDE.md lesson
   (read dry-activate's would-restart list) — consider machinery: deploy-pull
   refusing/deferring a live switch that would restart the interface manager.
4. **DNS boot-race class**: units needing mesh names right after boot (deploy-pull's
   20:30:12 red today) get ordering (a netbird-online condition) or retry-with-
   backoff instead of one-shot failure. Overlaps [[investigate-host-mesh-dns]] —
   reconcile there, don't duplicate.

## Why now

Measured 2026-08-22 ([[nspawn-first-container]] Log has the receipts): a live switch
restarted dhcpcd because `networking.nat.internalInterfaces` feeds its config; the
old dhcpcd's exit deleted enp3s0's address and THE DEFAULT ROUTE; the new dhcpcd
logged nothing for 3+ minutes while its start job timed out twice — blocked, most
plausibly on the systemd-udevd restart in the same switch transaction (INFERRED —
no dhcpcd output exists to prove more). A server that cannot lose its address to a
unit restart would have shrugged this off.

## Done means

The decision is written here (daemon chosen, per-host order), follow-up change
tasks queued, the router-agnosticism invariant lands in its durable doc home
(placement per docs/README.md — it currently lives only here and in Daniel's
head), and the dhcpcd.persistent / KeepConfiguration verifies have answers.

## Log
- 2026-11-15 — **closed: the restart class is machinery now, and dhcpcd stays** (the triage of the old investigations; Daniel: *"proceed as recommended"*). `[R]` Rung 3 holds:
  `system.switch.inhibitors` names dhcpcd and udevd (`modules/deploy-pull.nix:577-581`), a landing that would restart
  either is staged for the next boot instead (`:182-186`), and `ci/switch-guard.nix` fires seeded changes at the
  pin's own check. What reads mesh names at boot retries instead of failing — deploy-pull's forge reads wait
  16 × 30 s (`modules/deploy-pull/forge-retry.sh`), deploy-poke runs `Restart=always` (`modules/deploy-poke.nix:123`)
  — so rung 4's ordering buys nothing they need. Rungs 1 and 2 (networkd with `KeepConfiguration`,
  `dhcpcd.persistent`) would only spare the reboot rung 3 leaves owed, and were never verified; nothing here uses
  networkd (`git grep useNetworkd` is empty). Two leftovers handed on: the router-agnostic LAN invariant (Daniel,
  2026-08-22), still written nowhere but here, to [[lan-rework-finish]], whose job is the network's written state;
  and why msa2's resolved has no upstream and runs on the compiled-in fallback (2026-09-28), to
  [[investigate-host-mesh-dns]].
- 2026-10-31 — rung 3 shipped ([[landing-restarts-dhcpcd-live]]): a landing that would restart dhcpcd
  or udevd stages on its host, with no marker to remember, so a landing can no longer take a box off
  the network that way. What it costs instead is a reboot owed, which rungs 1 and 2 could spare.
- 2026-10-28 — rung 3, the restart-footprint guard, is its own task now:
  [[landing-restarts-dhcpcd-live]], in [[press-runs-itself]] at Daniel's go. A third feeder of
  dhcpcd's config joins with that task's fix — docker's `veth*`, `modules/base.nix`
  ([[dhcpcd-veth-segfault-loop]]).
- 2026-08-22 (23:30Z) — **second member of the restart class found BEFORE it fired**
  (the nspawn retry session): the first `containers.<name>` on a host flips
  `boot.enableContainers`, which adds `ve-* vb-*` to dhcpcd's deny list
  (nixos-containers.nix:1192 at the pin) — a dhcpcd.conf change, so a live switch
  restarts dhcpcd exactly like `networking.nat.internalInterfaces` did on 08-22.
  Caught by reading the pin pre-build (the CLAUDE.md lesson working as intended); the
  landing reboot-lanes via deploy-pull's stage-only marker. Point for this task's
  design round: dhcpcd's config surface has at least TWO remote feeders
  (nat.internalInterfaces, enableContainers) — rung 3's restart-footprint guard should
  key on the unit, not on any list of options.
- 2026-08-22 (later) — **reframed after Daniel's correction: dynamic LAN addresses
  are an INVARIANT, not a defect.** The estate is router-agnostic by design (boxes
  move routers; the mesh is the stable layer), so the original option 1 (static
  addressing) is rejected-by-invariant and the task retitled: robust DHCP, not no
  DHCP. networkd + KeepConfiguration promoted to lead candidate.
- 2026-08-22 — opened from the msa2 outage post-mortem, same session as ADR-0080's
  spike attempt. Evidence lives in [[nspawn-first-container]]; this task exists so
  the class gets fixed, not just the instance.
