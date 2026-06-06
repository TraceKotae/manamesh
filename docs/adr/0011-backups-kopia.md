# 11. Backups with Kopia: graceful stop/start snapshots, msa2-orchestrated

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

The `kopia` host (capable-enough CPU, ECC RAM, 2×8TB) is the dedicated backup **repository**, reached over the mesh (ADR-0004). We back up service data and databases with restore confidence. Two shaping facts: the NAS is otherwise an NFS server only (it does no compute), and Nextcloud's data set on the NAS is far too large to relay through msa2 for backup.

## Decision

- **Repository on the kopia host** (ECC guards long-term integrity). Clients connect over the mesh and push client-side-encrypted, deduplicated blobs; the kopia box only ever stores opaque data.
- **Method: graceful stop → snapshot → start (no cold dumps).** For each service: `docker compose down` → Kopia snapshot of that service's data + database volumes → `docker compose up`. The service is cleanly quiesced, so on-disk state (DB files included) is consistent without per-engine dump logic. This is the procedure for **all** services unless genuinely impossible — in which case that service falls back to a hot/online method, recorded per-service.
- **Window: 03:00–07:00 UTC**, accepting the brief outage ("blip") each stop/start causes.
- **Orchestration by msa2.** msa2 owns all service lifecycles, so it drives the window: pod down → snapshot(s) → pod up, service by service.
- **Data paths:**
  - *Most services* — msa2 is the Kopia client: databases (msa2 NVMe) and modestly-sized data are snapshotted by msa2 → kopia box.
  - *Nextcloud (exception)* — its bulk data lives on the NAS and is **too large to hop through msa2**, so a **Kopia client runs on the NAS** and snapshots that data **directly NAS → kopia box**. msa2 still orchestrates: it stops the Nextcloud pod, triggers the NAS-side snapshot over the mesh (alongside the msa2-side DB snapshot), and restarts the pod only once both complete.
- **Retention & verification:** a GFS-style policy (exact counts set at implementation) plus periodic `kopia snapshot verify` and occasional test restores.

## Consequences

- Consistent backups of every service with **no per-engine dump logic** — stop/start yields a clean on-disk state. Simple and uniform.
- Heavy crypto/dedup runs on the reading client; for Nextcloud that is the NAS (acceptable: incremental snapshots keep steady-state light; the **first full snapshot** is CPU/time-heavy and may need a one-off extended window, and compression can be lowered for already-incompressible media).
- The NAS keeps its "NFS-only in normal operation" character; the lone Kopia client there exists solely because the data size forbids the msa2 hop.
- A short, scheduled outage per service each night. Explicitly accepted.
- Requires an orchestrator on msa2 that sequences stop → snapshot(s) → start within the window and coordinates the NAS-side run for Nextcloud.
- 3-2-1 is reachable later by adding an off-site Kopia target (also over the mesh).

## Alternatives considered

- **Cold logical dumps (`pg_dump`, etc.) before snapshot** (previous draft) — superseded: stop/start gives whole-stack consistency (DB + app state) without engine-specific tooling, at the cost of a short outage we accept.
- **Routing Nextcloud's data through msa2** — rejected: doubles the transfer of a very large data set and bottlenecks on msa2; a NAS-resident client backs it up directly.
- **Filesystem/ZFS snapshots only** — fast and local but not off-host; complementary at best.
- **Restic / Borg** — comparable; Kopia chosen for its repository model, dedup, and built-in verification.
