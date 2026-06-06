# 15. Observability and alerting (planned)

- Status: Proposed
- Date: 2026-06-06
- Deciders: Daniel

## Context

The previous estate's full SOC (IDS / canaries / log pipeline) was deliberately torn down in the foundation switch as over-built for the actual threat model. A *minimal* operational safety net is still wanted — above all "did the backup run, and is a host/disk healthy?" — but it is not yet designed.

## Decision

Observability and alerting are **explicitly planned**, to be built on a **self-hosted custom notification server (push) + SMTP (email)**. The detailed design — exact signals, where checks run, retention — is **deferred to a future ADR**; this record exists so the intent is captured and tracked, not forgotten.

Likely first signals (non-binding): Kopia snapshot success + `kopia snapshot verify`, `zpool status`, disk-usage thresholds, failed systemd units, per-host heartbeat.

## Consequences

- Until built, there is **no automated alerting** — a consciously accepted gap. NetBird's dashboard shows mesh connectivity only, never service or backup health.
- Kept as a visible stub (rather than omitted) so the gap stays tracked and is upgraded to an Accepted design when implemented.

## Alternatives considered

- *(Deferred with the design.)* A full metrics/log stack (Prometheus + Grafana + Loki) — out of scope for the minimal net wanted; revisit only if needs grow.
