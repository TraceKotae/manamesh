# 14. Storage layout: ZFS mirrors, NFS over the mesh, data placement

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

The Session-0 wipe (foundation switch) reinstalled all hosts to blank NixOS and **destroyed every ZFS pool** — `nas` and `kopia` each have their 2×8 TB IronWolf pair (`sda`/`sdb`) blank: no `tank`, no datasets. The prior storage design (a ZFS mirror per box, NFS from the NAS) must be re-established declaratively. Storage traffic between the three hosts rides the NetBird overlay (ADR-0004), and each box now sits in its own subnet.

## Decision

**ZFS mirrors, recreated declaratively in `disko.nix` — per host** (`nas`/`kopia` carry the pool; `msa2` stays single-disk):

- **`nas`** — mirror **`tank`** on `sda`+`sdb`, `ashift=12`, pool root at `/tank`, `recordsize=1M` (bulk files — DBs are *not* here). Per-service datasets `tank/<svc>` (e.g. `tank/nextcloud`). NFS server: `nfsd.threads=32`, export `/tank` to **msa2's NetBird mesh IP** `(rw,sync,no_subtree_check,no_root_squash)`.
- **`kopia`** — mirror **`tank`** on `sda`+`sdb`, `ashift=12`, dataset **`tank/kopia`** at `/tank/kopia` holding the Kopia repository (ECC RAM guards long-term integrity — ADR-0011).
- The pools are (re)created on the now-blank data disks; this can be done on the **live** boxes (disko on the data device, or `zpool create` + declare) — no second full reinstall.

**Data placement** (carried from the old NEW-SERVICE triage):

- Bulk / blobs / media → **NAS `tank` via NFS**, mounted by the **msa2 host** and bind-mounted into pods as plain volumes (pods need no L3 reach to the NAS — ADR-0003).
- Databases + hot / latency-sensitive data → **msa2 local NVMe**. **Never a DB on NFS** (breaks locking/fsync).

**NFS-over-overlay connection tuning** (so one flow doesn't saturate):

- **NFSv4.2 over TCP**; server `nfsd.threads=32`; client **`nconnect=<N>`** (multiple connections per mount). `nconnect` matters most *here* because storage now rides WireGuard: a single TCP flow is pinned to one core's crypto, so several connections parallelise it and keep throughput up. **No `krb5p`** — redundant atop WireGuard (ADR-0004).
- **Why overlay is acceptable now (it wasn't under OpenZiti):** the old architecture called overlay storage "catastrophic" because Ziti **hairpinned LAN→VPS→LAN**. NetBird is **direct host-to-host P2P** for the nas–msa2–kopia triangle (ADR-0004) — LAN-speed, just `+`WireGuard crypto, no cloud hop. Benchmarked acceptable.
- **Expand path:** `zpool add tank mirror <id3> <id4>`.

## Implementation notes (Phase 4)

How the above was realized on the live boxes, so future storage work doesn't re-derive it.

**The pool layout lives in disko, but the one-time create is scoped and version-matched.**
Each pool is described in `hosts/<h>/tank.nix` and **also** exported as a standalone flake
output `diskoConfigurations.tank-<h>` holding ONLY the data disks (`sda`/`sdb`). The scoping
is the point: `disko` acts on every disk in the config it is handed, so running it against a
host's full nixosConfiguration would repartition the boot NVMe — the standalone output keeps
the create on the mirror alone. A fresh `nixos-anywhere` install needs none of this; disko
lays down boot + tank together at install time.

Creating a pool on an **already-running** host:
1. `nixos-rebuild switch` with `modules/storage-zfs.nix` — sets `networking.hostId` (required
   by ZFS, unique per host) and installs the zfs module + tools.
2. Load zfs into the *running* kernel without a reboot. The booted system's modules predate
   zfs, so point modprobe at the *new* system: `modprobe -d /run/current-system/kernel-modules zfs`.
3. Create with **`--no-deps`** so the script uses the host's zfs (which matches the loaded
   kmod) rather than disko's bundled, newer zfs — a userland↔kmod version skew can fail
   `zpool create` on default feature flags. `--mode format` creates without mounting:
   ```
   cd /root/manamesh   # repo rsync'd to the host
   nix shell nixpkgs#jq nixpkgs#gptfdisk nixpkgs#parted nixpkgs#util-linux --command \
     nix run github:nix-community/disko/<flake.lock rev> -- \
       --mode format --flake .#tank-<h> --no-deps --yes-wipe-all-disks
   ```
   disko creates with altroot `-R /mnt`; `zpool export tank && zpool import tank` once to
   settle the mountpoint to `/tank`.
4. Add the `./tank.nix` import to the host and `nixos-rebuild switch` — NixOS now owns the
   mount (`fileSystems` `fsType=zfs`, `zfsutil`). Reboot once to confirm a cold auto-import.

**Per-service datasets (`tank/<svc>`)** are the same shape one level down, but cheap — plain
`zfs create` with the host zfs (no disko/`--no-deps`):
- `zfs create -o recordsize=<workload> tank/<svc>` on nas, then declare it in
  `hosts/nas/tank.nix` (`zpool.tank.datasets.<svc>`) so a rebuild reproduces it.
- **The NFS export and the msa2 mount do not change.** `/tank` is exported `fsid=0,crossmnt`,
  so the NFSv4 client auto-traverses into a new child dataset (the server gives it its own
  fsid) — verified: msa2 picks up `/tank/<svc>` as its own nfs4 sub-mount with no edit.
- `recordsize` inherits the pool's `1M` (bulk/media — most services); override only for an
  unusual access pattern. DBs never live here (NVMe — see Decision).

## Consequences

- Redundancy + integrity everywhere (mirror; ECC + scrubbable ZFS on the backup repo).
- Storage is fully declarative/reproducible: rebuilding a storage host re-creates the empty pool — **data returns from backup/snapshots, not from config**.
- `recordsize=1M` suits the NAS's bulk workload but is wrong for DBs — reinforcing "DBs on NVMe."
- The NFS path is encrypted end-to-end (WireGuard) with the tuning above; the first Nextcloud full backup is still heavy (ADR-0011).
- Local ZFS scrubs/snapshots are integrity hygiene, **not** off-host durability — that is Kopia (ADR-0011).

## Alternatives considered

- **Plain-LAN storage VLAN (off-overlay), as before** — rejected: ADR-0004 is overlay-only (fine on NetBird P2P, benchmarked); avoids a second trust domain and a parallel access model.
- **Single disk / no mirror** — rejected: no redundancy or self-healing for primary or backup data.
- **DBs on NFS** — rejected: NFS breaks DB locking/fsync; DBs stay on msa2 NVMe.
- **ZFS send/recv as *the* backup** — complementary at best; Kopia is the off-host, dedup/verify repository (ADR-0011).
