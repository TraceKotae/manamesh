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
