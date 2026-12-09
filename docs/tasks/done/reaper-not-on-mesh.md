---
title: The reaper did not reach the mesh on two boots, hours after an armed run that worked
description: "On the evening of 2026-10-11 the reaper was powered on twice, on Wi-Fi and on a cable, and never appeared on the mesh — it had shut msa2 down at 15:04Z the same day; an armed run that cannot reach the mesh finds every host silent, calls them dark and shuts nothing down"
area: estate
type: bug
parent: boxes-stay-on-mesh
status: dropped
priority: next
size: 1
adr: "ADR-0026"
opened: 2026-10-12
sessions: 1
closed: 2026-11-08
---

## What

The reaper is the estate's kill switch: powered on, it shuts every box down in order. On the evening
of 2026-10-11 Daniel powered it on to take the estate down, first on Wi-Fi and then on a cable, and
nothing was shut down either time: the Pi never appeared on the mesh. It had worked eight hours
earlier. The mission reaches the hosts over the mesh and tells a host that does not answer from one
that is already off by nothing at all — so a reaper without a mesh ends its run having concluded that
everything is dark. Why it did not come online is the question; that it then says nothing is the
second.

## Log
- 2026-10-12 — opened by the agent from session 21 of [[research-silverbullet]], which watched for the
  reaper at Daniel's word and took no action on any box (his instruction: *"dont reboot manually, wait
  for the reaper and if it doesnt come online dont take action."*). Priority `next` and no goal: the
  agent's placement, his to move. Everything below was read from NixMain and msa2; the Pi itself was
  never reached, so nothing here is its own word.
  - `[M]` It worked at 15:04:18Z on 2026-10-11: msa2's sshd has *Accepted publickey for reaper from
    100.94.223.50*, and that boot of msa2 ended at 15:05:07Z.
  - `[M]` The first boot that evening, on Wi-Fi (Daniel's, powered on some minutes before 23:20Z): from
    23:24Z to 23:37Z, a look every ten seconds — NixMain's `netbird status -d` never showed the peer
    `reaper` as Connected (it said *Connecting*, last connected about 15:53Z), and msa2's sshd had no
    login from it; `manamesh-safe-poweroff` stayed inactive.
  - `[M]` The second, on a cable (*"rebooting the reaper, this time on lan"*, about 23:34Z): the same
    look from 23:34Z to 00:19Z, the same answer; msa2's own agent (`netbird-mesh status -d`) said
    *Connecting* at 23:37:50Z, with its management and signal connected.
  - `[M]` What was not in its way on the hosts' side, 23:23Z: all eight mesh addresses pinned in
    `control/rpi3-reaper/reaper-mission.sh` match the live ones (`getent ahostsv4` from NixMain), and
    msa2 carries the key (`/etc/ssh/authorized_keys.d/reaper`, two lines).
  - `[R]` `reaper-mission.sh`: the mission waits up to five minutes for NTP and five for *Management:
    Connected*, then goes on "regardless"; a host whose port 22 does not answer twice is logged *already
    dark — skipping*. So a run with no mesh logs eight hosts as dark, runs its update and sits in its
    hour's patch window. `[I]` That is what both runs will have done; its `reaper-log.txt` on the card's
    boot partition says.
  - `[I]` Not known: whether it was armed; whether it had an address and the internet on either link;
    what its own `netbird status` said. One thing that changed between the run that worked and the two
    that did not: the armed run's last step is `apt-get upgrade` on the Pi. A guess until the card is
    read.
  - `[I]` The second question, the agent's: the mission cannot tell "I have no mesh" from "they are all
    off", and it has no way to say either to anyone — a refusal at the first point ("no mesh: nothing
    was shut down") and a line where Daniel reads it would be the failure signal it lacks.
- 2026-10-12 06:06Z — the estate was powered off by hand, at Daniel's word (*"go ahead and poweroff the
  estate (all devices) with the safe shutdown script"*), by the agent from NixMain, in the mission's
  order and with its test: msa2 alone, then the rest at once, each called dark when its port 22 on the
  mesh had been silent for six looks ten seconds apart.
  - `[M]` 05:55Z: the peer `reaper` was still *Connecting* on NixMain's agent, its last change about
    15:53Z the day before — it did not come online overnight either.
  - `[M]` msa2: `manamesh-safe-stop poweroff` sent at 06:02:23Z; its stop unit said *27/27 stopped in
    40.2s · 0 survivor(s) · 0 failed · 0 unread · 0 force-killed*; the command came back after 51 s
    with the expected *Job … canceled*; dark after 106 s. Its `sync` and `prepared … clean` lines were
    not caught — the session ended with the box; `journalctl -b -1 -u manamesh-safe-poweroff` has them.
  - `[M]` Before the rest, nas counted no NFS client in its own table (`/proc/fs/nfsd/clients`; one at
    05:55Z). At 06:04:28–31Z nas and kopia took the same command, and nixci, buildpi, forgepi and
    watchpi `sudo systemctl poweroff` — they have no safe stop, and that is what each one's reaper login
    forces (read on the four at 05:57Z). All six dark after 64 s. nas's and kopia's own lines were not
    caught either: their run is a flush and the verb, over before the follower had a line.
  - `[M]` wallpi was not reached and was sent nothing: its port 22 was silent from NixMain from 05:55Z
    on, the peer *Connecting* since about 05:51Z — while its host report had reached Gatus at 05:51:11Z,
    the first since 23:35Z. `[I]` It was running, and out of this workstation's reach.
  - `[I]` What "dark" means here is silence on the mesh, as in the mission. NixMain reaches no box's LAN
    address — pinged at 05:59Z with all seven up, none answered — so nothing here saw a chassis go off.
- 2026-10-12 06:40Z — the estate is back, powered on by Daniel.
  - `[M]` From NixMain all eight answered on port 22 at 06:20:37Z — the first look after NixMain's own
    agent had its management connection back at 06:20:26Z, so that is not when they came up. By
    `/proc/uptime`: wallpi about 06:10:45Z, nas 06:14:18Z, kopia 06:14:21Z, msa2 06:14:37Z, and
    forgepi, buildpi, nixci and watchpi between 06:14:53Z and 06:14:58Z; none with a failed unit.
  - `[M]` nas had a boot before that one, 06:09:49Z to 06:13:31Z, ended by its power key (*Power key
    pressed short* at 06:13:28Z) — before msa2 was up; msa2 held all its `/tank` mounts at 06:21Z.
  - `[M]` The receipts of the power-off, from each box's journal of the boot it ended: msa2 *sync:
    0.01s … prepared in 43.3s — clean*; nas and kopia *prepared in 0.1s — clean*.
  - `[M]` 06:42Z, NixMain's agent connected again: the peer `reaper` still *Connecting*, its last change
    about 15:53Z on 2026-10-11.
- 2026-11-07 — Daniel's guess: *"my suspicion is a failed update that got stuck."* — the armed run's
  last step is the Pi's `apt-get upgrade` (the 10-12 entry's `[I]`). The card's `reaper-log.txt` is
  read before [[reaper-retired]] wipes it (Daniel: *"yes we can."*).
- 2026-11-08 — answered from the card, read on nixsurfer before the wipe ([[reaper-retired]],
  session 1 of [[pi-consolidation]]); Daniel's guess holds.
  - `[R]` `reaper-log.txt`: the armed run that started 15:38:38Z sent its poweroffs (nas, buildpi
    confirmed dark 15:51:26Z), then its self-update's `apt-get upgrade` at 15:51:37Z unpacked
    xz-utils, libpcre2, libpng, **netbird 0.80.0 over 0.79.0**, openssl, raspi-config and rpi-eeprom —
    and the log stops there. Its next line is a new boot (15:52:04Z on the clock it kept, NTP at
    15:53:55Z). apt's history has no record of that upgrade, so dpkg never configured what it had
    unpacked. NetBird's own `client.log` stops at 15:52Z; the mesh saw the peer last at 15:52:55Z
    (`last_seen` on the API, read before its delete).
  - `[R]` Every run after it — 16:09Z, then Daniel's two boots of that evening (23:18Z on Wi-Fi,
    23:32Z on a cable) and the morning's 05:38Z — waited about 15 minutes after NTP, logged an
    empty `netbird:` status, called all eight hosts *already dark*, and ran an upgrade that found
    nothing to do (`0 upgraded`): `apt-get upgrade` does not finish what dpkg left half done.
  - `[I]` What ended the 15:52Z boot is not on the card — the journal was volatile. The card
    carried one Wi-Fi profile, SpareWiFi (35), whose SSID went on 2026-10-16.
  - Not fixed: the reaper retires instead. The second question — a run that cannot reach the mesh
    calls everything dark and says nothing to anyone — goes to its replacement
    ([[fleet-off-button]]).
