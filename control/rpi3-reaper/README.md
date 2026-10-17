# control/rpi3-reaper — the break-glass fleet kill switch (ADR-0026)

A Raspberry Pi 3 ("**reaper**") that is normally **powered off** on a controlled power
source. **Power-on is the trigger**: an armed boot gracefully powers off **msa2 first,
alone, and waits until it is dark** — nas exports its storage to msa2 alone, and nas's
own shutdown hangs while msa2 still holds the mount (ADR-0021) — **then every other box
at once**: nas, kopia, nixci, wallpi, buildpi, forgepi, watchpi and probepi, each confirmed dark
in one shared loop (none of them needs another to stop; the watch-tower, ADR-0076, goes
with the wave, total blindness accepted). Then it self-updates and powers itself off.
A disarmed boot provisions/updates and stays up. This is a sanctioned imperative island
(ADR-0020/0022): Raspberry Pi OS, everything here repo-tracked, the SD fully
reproducible via `flash.sh`. Everything off the Pi (mesh identity, the hosts' poweroff-only user) is
declarative — `netbird/*.tf` + `modules/reaper-target.nix`.

## How it works

- **Arming flag:** `reaper-armed` on the **FAT boot partition** (editable from any
  machine, or `touch /boot/firmware/reaper-armed` over SSH). Present → power-on runs
  the mission. Absent → maintenance boot (enroll/update, stays up). The card is
  produced **disarmed**.
- **Mission invariant:** an armed boot always ends powered off (script EXIT trap +
  unit `ExecStopPost`), success or failure. Idempotent — already-dark hosts are
  skipped; re-powering re-runs it.
- **Kill mechanism:** SSH as user `reaper` to each host's mesh IP. On the hosts, a
  forced command + scoped sudo make **any successful auth exactly ONE command**
  (`modules/reaper-target.nix`). Probes are tcp/22 connects (default-deny mesh: no
  ICMP).
  ⭐ **Since 2026-09-06 that one command is a PREPARED shutdown, not a bare
  `systemctl poweroff`** ([[msa2-safe-reboot]]): it starts
  `manamesh-safe-poweroff.service`, which stops every service, drops the wall and the
  pager, flushes, and only then powers the box off (`modules/safe-stop.nix`). The
  capability is unchanged — one command, no arguments honored, no shell — only what
  "poweroff" means on the host. Why it moved: the 2026-09-05 drill hit msa2's 30 s
  shutdown `sync` timeout and then spent ~4.5 further minutes flushing per unmount with
  journald already dead. It is `--no-block`, so a dropped ssh session cannot kill the
  stop, and the unit's `ExecStopPost` carries the poweroff, so a stop that fails, hangs
  or is SIGKILLed **still powers the box off** — a kill that could be blocked is not a
  kill switch. The three NixOS hosts (msa2, nas, kopia) carry it; nixci's own repo copy
  and the raspios twin in `control/rpi5/setup.sh` are unchanged and still bare.
- **Patch window:** after the shutdowns + self-update, an armed run stays **online for
  1 hour** (mesh-reachable via `admin → reaper:22`) before powering off — time to fix
  the reaper itself, read logs, or disarm while the estate is down.
- **Armed-run timeline:** first kill ~30 s after power-on (2026-08-21: 10:03:57Z, ~5 min
  after power-on — a months-stale clock spends the NTP gate first). Until 2026-09-25 the
  kills ran one host at a time, each confirmed dark in 55–70 s before the next: the
  8-host fleet took **7m22s** (2026-08-21) and 8m49s on 2026-09-25. msa2 alone and then
  the wave costs msa2's own stop plus two ~60 s confirmations: **2m59s** at its first
  drill the same night — msa2 confirmed dark in 106 s, then all seven others killed in
  the same second and confirmed 57–68 s later ([[reaper-msa2-then-wave]]). Chassis-off lags mesh-dark by a few minutes — that's
  local halt work and dependency-safe ("confirmed dark" = mesh death = storage provably released, which is
  what the ordering needs). Then the self-update and the 1 h window: total ≈ 75 min
  plus whatever apt has pending.
- **Bench flags** (boot partition): `reaper-no-poweroff` (don't power the Pi off at
  the end — bench tests), `reaper-no-update` (skip the apt step), `reaper-no-linger`
  (skip the 1h patch window — fast drills).
- **Feedback:** `reaper-log.txt` + `reaper-status.txt` on the boot partition;
  journal on the card.

## ⚠ Never auth-test the reaper key

Any successful authentication with `reaper_ed25519` against a host **shuts that host
down** — that is the entire point of the forced command. Verify membership statically
and test end-to-end only as a deliberate drill:

```
ssh root@<host> cat /etc/ssh/authorized_keys.d/reaper
```

⚠ **Not `~reaper/.ssh/authorized_keys`** — that path does not exist and this file said
otherwise from 2026-06-11 to 2026-09-06 (measured on msa2). NixOS writes
`openssh.authorizedKeys.keys` to `/etc/ssh/authorized_keys.d/<user>`; both are in sshd's
`AuthorizedKeysFile`, so the documented read returned `No such file` — a false negative
on the **only** check this key is allowed to have. The eval-side half is
`checks.safe-stop-invariants`, which pins that the forced command and the sudo rule
still agree byte for byte on all three hosts: if they ever drift, sudo refuses, any auth
does nothing, and a mission logs `poweroff sent` over a host that stays up.

## Commissioning (one-time)

1. Land the PR (mesh identity + host user). The watch-tower's reconcile loop (watchpi
   since the 2026-08-20 retire) applies the mesh
   ~30 min after `deploy` advances; the hosts pull the `reaper` user on their next tick.
2. Mint nothing — the key already exists. Pull it **on the applier** (watchpi, the
   only state holder): `sudo manamesh-tofu output -raw setup_key_reaper`.
3. Flash: `sudo WIFI_SSID=… WIFI_PSK=… ./flash.sh /dev/sdX <raspios-lite-arm64.img.xz> <reaper_ed25519> [key-file]`
   (the setup key can also be staged later: drop it on the boot partition as
   `reaper-setup-key`). Wi-Fi credentials land only on the card (NM keyfile, WPA2-PSK,
   regdom DE + rfkill unblock for headless) — never in the repo. Ethernet works with
   no extra config.
4. First boot (Wi-Fi or ethernet): provisioning installs netbird, enrolls (peer `reaper`,
   groups `frd_me_reaper` + `srv_acc_hosts_ssh` via the key's auto_groups), runs a
   full update, writes `reaper-status.txt`. NetBird **peer approval** may need a
   one-time dashboard approval (enrollment provisioning, not config — nothing for
   tofu to revert).
5. Verify: peer `reaper` connected; `ssh root@reaper-mesh-ip` works from nixmain
   (admin policy); hosts show the user (static check above).
6. Read + delete `reaper-console-password.txt` (console fallback login `daniel`).
7. **Arm it** (`touch reaper-armed` on the boot partition), power off, place it on the
   controlled power source. Confirm the power source restores to **OFF** after an
   outage (accepted-risk boundary, ADR-0026).

## Drills (the update mechanism)

Once or twice a year, deliberately power it on while present: a real mission is the
test, the package refresh, and the rot check in one. The mission's own apt step at run
N covers run N+1. After a drill/mission, power the fleet back up **in reverse order:
nas before msa2** (kopia wakes itself at 03:00 once Phase 10 lands — accepted
"let-wake", ADR-0026). nixci is order-independent: press its power button whenever —
it recovers unattended (ephemeral runner re-registers, missed CI jobs simply re-queue).

⚠ The mission script is **baked on the card**, not pulled from the repo: after editing
`reaper-mission.sh` here, refresh the card — either `flash.sh --bake-only` with the
card pulled, or during an armed run's patch window copy the repo version over
`/usr/local/bin/reaper-mission` on the Pi (mode 755). The repo is the source of
truth; the card lags until one of those happens.

To make the **next** power-on a maintenance boot instead of a mission, disarm during
the patch window (`ssh root@<mesh-ip> rm /boot/firmware/reaper-armed`) — or pull the
card and delete the flag from any machine. Re-arm with `touch` when done.

## Recovery

- **Re-pin mesh IPs** in `reaper-mission.sh` if a host ever re-enrolls (currently
  msa2 100.94.12.253, nas 100.94.1.94, kopia 100.94.4.51, nixci 100.94.167.39,
  wallpi 100.94.250.63, buildpi 100.94.82.208, forgepi 100.94.239.217,
  watchpi 100.94.182.150 — all verified against the live NetBird API 2026-08-21; probepi
  100.94.130.54, the address it enrolled with 2026-10-17).
- **Wiped/lost Pi:** `tofu taint netbird_setup_key.reaper && sudo manamesh-tofu apply`
  on watchpi (standard DR re-mint), generate a fresh keypair, update
  `manamesh.reaperTarget.publicKey`, re-run `flash.sh`.
- **Re-bake without re-flashing:** `sudo ./flash.sh --bake-only /dev/sdX - -` skips the
  wipe/dd and refreshes configs/units/Wi-Fi on an already-flashed card, keeping its
  existing key — the path after editing the scripts here.
- **A new host:** reachable automatically via the `hosts` aggregate policy — add it to
  the mission script's `TARGETS` anywhere after msa2 (the first entry is the one that
  goes alone; every other entry is the wave).
