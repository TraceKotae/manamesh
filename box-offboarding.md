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
is Gatus's reload line in its pod — `sudo docker logs gatus 2>&1 | grep "Validated .* external
endpoints"` — with the count the config now has, the rows answering 404 on the API, and no row red.

**By hand, once it has landed:** `kopia server user delete root@<box>` on kopia — the loop only ever
adds; whether its snapshots stay is an explicit choice, recorded — and the cache's leftovers on msa2,
`/var/lib/nixcache/{state,roots,src}/<box>*`: a `.failed` marker left behind pages forever.

## 2. Out of the Pi lane — buildpi's repo

Its target in `modules/pibuilder.nix` and its token pair in `secrets/pibuilder.yaml` (one YubiKey
touch, `docs/runbook-sops.md`). The manifest is assembled from the declared targets, so the entry
goes with the declaration — at buildpi's first pass after it has booted the new system, a quarter
of an hour at most. This lands **before** its deploy token is revoked and before any seat buildpi
holds for it leaves the mesh, or buildpi's clone fails and `services_pibuilder` pages. Afterwards
`/var/lib/pibuilder-fetch/roots/<box>` on msa2 is a leftover like the cache's: the fetch never
prunes a root, and that one holds the box's whole last system.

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

Each deploy token is revoked once its reader is gone — the box's own pull, the cache's, buildpi's —
and its hooks are deleted. Then the project is **archived, never deleted** while anything still
reads it: an archived project still answers `ls-remote` and the files API. On msa2's GitLab the
archive is an owner's act, done as `root` in `gitlab-rails runner` with `Projects::ArchiveService`
and a guard on the project's path (`app/gitlab/README.md`); the receipts go into that file's
table.

## 7. The records — one merge request

The estate map's row (`README.md`), the shutdown order (`control/rpi3-reaper/reaper-mission.sh` —
only flake hosts are read from it at eval), the runbooks that list boxes, and the update guide.
`control/lan/members.nix` and the box's Wi-Fi key on the controller leave in **one** controller
write: a write to HouseWiFi's keys drops its devices for some seconds, so boxes are batched.

## 8. The disk

Wiped and read back empty, as its own sitting: it holds the box's host key — the identity that
opens its repo's secrets — and its NetBird state.

## Names that stay on purpose

A grep finds these too, and they are not the box:

- a secret that kept the old box's name when its job moved (msa2's `forgepi_backup_ssh_key` is
  forgebee's snapshot trigger);
- a runner or a user named after it (nixci's `forgepi-gate`; the router's SNMP user `wallpi`);
- the old press's lists, stations and tokens, which keep every Pi until the press is rebuilt
  (Daniel, 2026-11-11; [[pi-round-retired]]);
- its snapshots in kopia, when they were kept.
