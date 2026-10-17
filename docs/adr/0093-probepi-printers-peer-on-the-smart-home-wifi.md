# 93. probepi — the printers' Pi on the smart-home Wi-Fi

- Status: Accepted — decided by Daniel 2026-10-17: the box and its name in session #10 of
  [[lan-topology-rework]] (*"A raspberrypi 3 as a routing peer on the wifi that i can setup
  for my scanning&printing"*, *"probepi is the cleanest in my mind"*), its shape in the
  planning of [[probepi]]'s session #1 (*"1-5 all as recommended"*).
- Date: 2026-10-17
- Deciders: Daniel
- Anchors: [0004](0004-all-mesh-connectivity.md) (the direct lane, which 31 is not on),
  [0068](0068-container-lan-default-deny.md) (#6, #7, #9 and #11 — a box's LAN side, its
  read-back, FORWARD's policy), [0076](0076-watch-tower-watchpi.md) (the mainline Pi 3 mold
  this ports), [0078](0078-pi-lane-prebuilt-systems.md) (the Pi lane),
  [0013](0013-access-control-model.md) (the host class),
  [0070](0070-self-hosted-forge-for-architecture-repos.md) (the repo's home),
  [0026](0026-break-glass-fleet-shutdown-reaper.md) (the reaper's targets)

## Context

Daniel's office printer and his two 3D printers live on the smart-home Wi-Fi,
SmartWiFi (VLAN 31), a network that reaches nothing but the internet. He wants to
print and scan from where he sits without moving a computer between networks, and wants
the 3D printers in their LAN-only mode, so his models never pass through their maker's
cloud. The investigation [[lan-printing-local]] found the narrowest way in: a mesh peer on
31 that routes to the printers. Daniel chose a Raspberry Pi 3 for it and named it probepi;
it will also read the 3D printers' progress for the wall. The printers' operating facts are
[`control/lan/README.md`](../../control/lan/README.md), "The printers".

## Decision

1. **probepi is an estate box**: a Raspberry Pi 3 on mainline NixOS (the estate's stable
   branch) in a repo of its own, `architecture/probepi` on the forge — watchpi's mold
   without the watch-tower's roles. It is the only estate box on 31, on Wi-Fi alone.
2. **It runs from its SD card alone** (Daniel: *"probepi id drive just from the sd
   directly"*). The card holds the standard NixOS SD layout — a FAT firmware partition
   and an ext4 root that carries `/boot` — written whole from an image of probepi's own
   system, built natively on buildpi, with the host key planted on the card before the
   first boot. There is no rescue partition: a broken box is repaired from its card in a
   reader at an admin station, as #7 of ADR-0068 has it for every Pi. The boot fallback
   is watchpi's U-Boot rung; its one-shot line reads `trial.conf` from the root
   partition's `/boot/extlinux/` where watchpi's reads its third partition.
3. **It joins SmartWiFi on that network's shared key for now**, and takes a key of
   its own, bound to its MAC, when 31 moves to one key per device ([[lan-iot-wifi-keys]]).
   The box needs no controller change.
4. **A host-class peer** (`host_probepi` + `hosts`), like every estate box but the
   watch-tower and the reaper: admin and the reaper reach its SSH, it pushes its health to
   Gatus, it gets the mesh's DNS — and as a source, `hosts` reaches nothing else. The
   forge, the cache and the build manifest are granted by name once the peer exists; msa2
   reads its facts on `wt0:8733`.
5. **Its mesh paths relay through NetBird's relay**: 31 is not on the direct lane, and the
   switch rule's group that carries the lane is full. The relay carries ciphertext only.
   Whether 31 earns a lane is a question for printing, measured with printing's traffic.
6. **A Pi-lane consumer** like every Pi: buildpi builds its system, msa2 serves it, the
   box downloads and never evaluates. NetBird comes from stable nixpkgs, as on watchpi:
   the break-glass path still evaluates on the box, where ADR-0076 measured the unstable
   overlay's second nixpkgs at 883 MB against stable's 604 MB.
7. **Its LAN side is the estate's**: the mesh's port and nothing else, FORWARD's policy
   DROP, forwarding off — read back by `hosts_lan-accept` like the other eight boxes.
   The routing this box exists for — which routes, which ports, the masquerade — is an
   amendment to this decision, made with [[probepi-printing]].
8. **It rides the update press** (round 2, merged before forgepi) **and is a reaper
   target**, like every box.

## Consequences

- The first estate box on a network outside the direct lane: every mesh path to it is
  relayed.
- Whoever holds 31's shared key shares a network with probepi; its LAN side takes only the
  mesh's port, which is the premise every box on a shared segment already rests on
  (ADR-0004 #1).
- Nothing reaches the printers through probepi until the routing lands.
- The card is the box. Losing it costs a fresh image, and a new host key — so a re-key of
  probepi's own secrets — because the key's private half exists only on the card.
- probepi's boot fallback differs from watchpi's in that one line, and is proven on
  probepi's first landing.

## Rejected

- **watchpi's card layout** (firmware, a rescue system, a boot partition, the root on a
  USB drive): it is installed from an installer running on the box, which on 31 — a
  network nothing else reaches — means a keyboard and a screen at the Pi. The drive
  Daniel offered protects no state this box keeps.
- **A control-class peer** (`frd_me_*`, watchpi's and the reaper's class): it exists for
  boxes off the deploy and host-SSH path; probepi is an ordinary estate box.
- **buildpi as the printers' peer** — Daniel's fallback, not taken: probepi is *"the
  cleanest"*, and buildpi sits on HouseWiFi, not 31.
