# Box Offboarding

**Read this before retiring a box.** A box that leaves the estate has to stop being watched, built,
reachable and trusted — in that order, because the things that watch it page when it goes quiet and
the things that read it fail when it is gone. This is the order, with the reason for each step and
the read that proves it. It was walked on forgepi on 2026-11-11 ([[forgepi-retired]]), the first box
retired this way; its service counterpart is [`service-offboarding.md`](service-offboarding.md).

## 0. Before you start

- **The way back is Daniel's to close.** Until he does, the old box is the fallback for whatever
  moved off it, and it stays as it is. Say what closing gives up: what only its disk still holds.
- **Read that the job really lives elsewhere** — the new box's row green, and its data in a backup
  the estate takes (`kopia snapshot list --all` on the server, `docs/runbook-backups.md`).
- **Map the footprint** in this repo and in every box repo: `git grep -i <box>`. Task files and ADR
  bodies are history and stay. Some names stay on purpose — the last section.

## 1. Out of the watchers — one merge request, no `netbird/`

Everything that would page on the box's silence or fail on its absence stops reading it **before**
it is switched off: a host row with a heartbeat pages after its interval, and msa2's LAN read-back
turns red on a box it cannot read.

- `control/watchpi/gatus/config.yaml`: its rows (`hosts_<box>`, `gc_<box>-gc`, any other), and the
  comments of other rows that lean on them.
- `hosts/msa2/lan-accept-reporter.nix`, with the test that pins the set of boxes
  (`lan-accept-check/test_lan_accept_check.py`); a box listed in `dark` leaves that list in the same
  edit — the checker refuses a dark box it does not read.
- `hosts/msa2/hoststats/hoststats.py`, `PIHEALTH_URLS`: the hub's `pis` are built from it.
- `hosts/msa2/nixcache.nix`: its target and the two secrets, the secrets file, and its name in the
  `.sops.yaml` rule for those files — together, or the catch-all rule claims the file.
- `hosts/msa2/gitlab-users.nix`, when the box's repo is on msa2's GitLab: its hooks and memberships.
  The reconciler deletes nothing, and must not be left declaring writes to a project about to be
  archived.
- `hosts/kopia/kopia.nix`: its name in the account loop.

**Read back:** Gatus takes its config by wallbee's `gatus-config`, a 30-minute fetch of `deploy`
that no landing tool watches; `sudo systemctl start gatus-config` there takes it at once. The proof
is Gatus's API: every removed row answers 404 — a reload drops the history of each row its new
config lacks — and no row is red. Gatus's journal says only that a reload happened, a `Canceling
current execution` line for each row of the config it left, never what it loaded: it logs
warnings and errors only since 2026-11-30 (wallbee's `app/gatus/README.md`, «Reading it»).

**By hand, once it has landed:** `kopia server user delete root@<box>` on kopia — the loop only ever
adds; whether its snapshots stay is an explicit choice, recorded. The cache's leftovers on msa2,
`/var/lib/nixcache/{state,roots,src}/<box>*`, go by themselves at the builder's next run, which
removes what no target names and says so in its journal — a `.failed` marker left behind would
page forever. To have them gone at once: `systemctl start nixcache-summon` on msa2.

## 2. Out of the Pi lane — none left

buildpi's lane retired with buildpi on 2026-11-13 ([[pi-consolidation]] #8), the last box it had
to be left first. probepi, the one Pi left, is a target of msa2's cache builder, which step 1
covers; its manifest entry goes with the target.

## 3. Power off

`sudo systemctl poweroff` as `daniel@<box>` — the boxes outside the flake have no safe stop. Read
back: its ssh port on the mesh silent, a mesh peer showing it disconnected. Then it is unplugged.

## 4. Off the mesh — one merge request, `netbird/` alone, one commit

Its group, its setup key and the key's output, the `data "netbird_peer"` lookup and every seat that
lookup feeds, the policies that exist for it, and its line in shared ones (`srv_acc_pihealth_tcp`).
One commit, so no reference dangles in the plan.

- **Before the merge**, on the applier: a plan from a scratch copy of its state, and a dump of
  NetBird's objects — `netbird/README.md`, «How the provider moves», steps 2 and 3. The plan must be
  exactly the writes the change makes. Both live in `/run` and are deleted once read; a state is
  never printed.
- **After forgebee's next tick:** the counts its journal applied are the plan's, and a second dump
  differs from the first in those objects alone. A policy whose source group lost a member differs
  in the member count the API embeds there, and in nothing else.

## 5. The peer — last

A peer is no tofu resource, and its key-seeded seat in `hosts` stays until it is deleted. Through
the guarded API on the applier ([`service-offboarding.md`](service-offboarding.md) §4): read it,
confirm its name and that it is disconnected, delete, read again. Never before step 4 has been
applied — a lookup of a peer that is gone fails every plan. Then `sudo manamesh-tofu plan` says no
changes.

## 6. Its repo

Each deploy token is revoked once its reader is gone — the box's own pull and the cache's —
and its hooks are deleted. Then the project is **archived, never deleted** while anything still
reads it: an archived project still answers `ls-remote` and the files API. On msa2's GitLab the
archive is an owner's act, done as `root` in `gitlab-rails runner` with `Projects::ArchiveService`
and a guard on the project's path (`app/gitlab/README.md`); the receipts go into that file's
table.

## 7. The records — one merge request

The estate map's row (`README.md`), the shutdown order (`control/estate-off/order.json` —
flake hosts' deadlines are read from it at eval), the runbooks that list boxes, and the update guide.
`control/lan/members.nix` and the box's Wi-Fi key on the controller leave in **one** controller
write: a write to HouseWiFi's keys drops its devices for some seconds, so boxes are batched.

## 8. The disk

Wiped and read back empty, as its own sitting: it holds the box's host key — the identity that
opens its repo's secrets — and its NetBird state. Walked on the retired Pis on 2026-11-15
([[retired-drives-wiped]]):

- **Read who it is before anything changes.** The drive's model, serial and size, and its own
  system mounted read-only — a NixOS root names its box in its system profile
  (`nix/var/nix/profiles/system` → `…-nixos-system-<box>-…`). A mismatch stops that drive.
- **A Pi 5's NVMe stays in the box.** A plain Raspberry Pi OS Lite card boots it on the GL.iNet's own
  Wi-Fi, BenchWiFi, where a station on the same network reaches it by ssh. The card is set up by
  cloud-init on its boot partition — hostname, one user with a key made for the sitting, the Wi-Fi with
  the key read from the station's own NetworkManager profile into the scratchpad, `nvme-cli` — plus an
  empty `ssh` file, which turns sshd on, and `dtparam=pciex1` in `config.txt`, so the NVMe shows behind
  any adapter. No Ethernet: a box that boots its own drive instead then has no network. The card moves
  from box to box, so each run writes a log of its own name — a fixed one shows the last box's verdict.
- **The EEPROM's boot order decides whether the card boots.** `0xf461` tries the card first. `0xf416`
  (wallpi) tries the NVMe first: the card then carries `recovery.bin`, a `pieeprom.upd` with
  `BOOT_ORDER=0xf461` and its `pieeprom.sig`, built on a booted card with `rpi-eeprom-config` and
  `rpi-eeprom-digest` from the image's own bootloader files. The boot ROM runs `recovery.bin` before the
  EEPROM, flashes, renames it and reboots into the card; `rpi-eeprom-config` on the card reads the new
  order back.
- **Erase with the drive's own command, then read everything back.** `nvme sanitize` (block or crypto
  erase), else `nvme format --ses`, whichever `nvme id-ctrl` offers in `sanicap` or `fna`; then
  `blkdiscard`; then the whole device read and compared with zeros — about 400 MB/s on a Pi 5, eleven
  minutes for 256 GB.
- **USB SSDs and SD cards go into a station**, named only by their `/dev/disk/by-id/usb-…` path, never
  the station's own disk. A Samsung T7 advertises UNMAP but reports `lbpme=0`, so the kernel leaves
  discard off until its `provisioning_mode` is set to `unmap`, which holds until it is unplugged;
  discard, then read back. A USB card reader passes no discard: a card is overwritten with zeros and
  read back — about 65 MB/s written and 85 MB/s read, an hour for 128 GB.

## Names that stay on purpose

A grep finds these too, and they are not the box:

- a secret that kept the old box's name when its job moved (msa2's `forgepi_backup_ssh_key` is
  forgebee's snapshot trigger);
- a runner or a user named after it (nixci's lane for forgebee was `forgepi-gate` until 2026-11-22;
  the router's SNMP user `wallpi`);
- forgepi's `update-press` key in `secrets/hosts/msa2-gitlab-update.yaml`, a revoked value beside
  nixci's live one until that file is next edited under a YubiKey ([[pi-round-retired]]);
- its snapshots in kopia, when they were kept.
