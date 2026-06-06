# 11. Backups with Kopia

- Status: Proposed
- Date: 2026-06-06
- Deciders: Daniel

## Context

The `kopia` host (weak CPU, ECC RAM, 2×8TB) is the dedicated backup destination, reached over the mesh (ADR-0004). We need encrypted, deduplicated, verifiable backups of service data (NAS) and databases (msa2 NVMe), with restore confidence.

## Decision (proposed)

- Run a **Kopia repository on the kopia host** (ECC guards backup integrity), with **Kopia clients on msa2 (and nas as needed)** snapshotting over the mesh. Client-side encryption + dedup means the kopia box only ever stores opaque, already-encrypted blobs — its weak CPU only bears WireGuard for transfer, which is light and latency-tolerant.
- **Database consistency:** take logical dumps (`pg_dump` / `mariadb-dump`) to a staging path immediately before the kopia snapshot, rather than snapshotting live DB files.
- Define a **retention policy** (e.g. GFS: hourly/daily/weekly/monthly) and run **periodic `kopia snapshot verify`** plus occasional test restores.

## Consequences

- Encrypted, deduplicated, off-the-service-host backups; ECC protects long-term integrity; the heavy crypto/dedup runs on the strong client (msa2), not the weak target.
- 3-2-1 becomes reachable later by adding an off-site Kopia target (also over the mesh).
- Logical DB dumps add a pre-snapshot step and transient disk; accepted for restore correctness.
- Retention and verification cadence are real policy choices still open.

## Alternatives considered

- **Filesystem/ZFS snapshots only** — fast and local, but not off-host and weaker for cross-host dedup/encryption; complementary at best.
- **Restic / Borg** — comparable; Kopia chosen for its repository-server model, dedup, and built-in verification.

> Proposed (not yet Accepted): "use Kopia, over the mesh, to the ECC box" is settled; the **strategy** (DB-consistency method, retention, verification cadence) is my recommendation, pending ratification.
