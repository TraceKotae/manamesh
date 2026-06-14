# 15. Observability and alerting (planned)

- Status: Superseded by [ADR-0033](0033-observability-gatus-ntfy.md) (2026-06-14)
- Date: 2026-06-06
- Deciders: Daniel

> **Superseded.** This record captured the *intent* and deferred the design. ADR-0033 is that
> design (Gatus on the Pi + ntfy + Mailgun). The captured nas-down candidate below is carried into
> 0033's push/dead-man's-switch model; kept here for the reasoning trail.

## Context

The previous estate's full SOC (IDS / canaries / log pipeline) was deliberately torn down in the foundation switch as over-built for the actual threat model. A *minimal* operational safety net is still wanted — above all "did the backup run, and is a host/disk healthy?" — but it is not yet designed.

## Decision

Observability and alerting are **explicitly planned**, to be built on a **self-hosted custom notification server (push) + SMTP (email)**. The detailed design — exact signals, where checks run, retention — is **deferred to a future ADR**; this record exists so the intent is captured and tracked, not forgotten.

Likely first signals (non-binding): Kopia snapshot success + `kopia snapshot verify`, `zpool status`, disk-usage thresholds, failed systemd units, per-host heartbeat.

### Captured candidate: msa2 storage-dependency guard ("stop") + nas-down alert

Raised 2026-06-11 after nas dropped to emergency mode on a reboot (the `zfs-mount`
double-mount race, fixed in `modules/storage-zfs.nix`). msa2's service pods bind-mount
`/tank`, an NFS export from nas (`hard` automount), so a nas that never comes back leaves
those pods hung on storage rather than cleanly stopped. Two pieces were scoped here rather
than built ad hoc:

- **The "stop" (gate pods on nas presence).** A oneshot `nas-online` precondition on msa2
  that *bounded*-probes nas (a TCP connect to `100.94.1.94:2049` with a hard timeout — **not**
  a `stat /tank`, which would hang on the `hard` mount); `/tank`-dependent pods get
  `Requires=`/`After=` it, so an absent nas means the pods don't start instead of hanging.
  Small, self-contained, no new infra — a correctness guard that could land independently of
  alerting.
- **The "alert" (email "msa2 is online, nas is not, msa2 cannot act").** The mechanism is
  trivial — `programs.msmtp` → the Mailgun relay GitLab already uses (`smtp.eu.mailgun.org:587`,
  STARTTLS, sops password) fired from an `OnFailure=` handler. The hard part is **dedup / flap
  control**: the deploy-pull loop and pod restarts retry every few minutes, so a naive
  `OnFailure` email re-fires every tick while nas is down. Doing it without spamming needs the
  fire-once-per-incident state that this alerting design exists to provide. The truly robust
  form (nas itself down, nobody local to send from) wants the central push/notification server,
  not a peer-local handler — i.e. it belongs to this ADR, not a one-off.

Decision (Daniel, 2026-06-11): both deferred into this ADR's scope; pick them up when the
alerting design is built rather than bolting on an un-deduplicated stopgap now.

## Consequences

- Until built, there is **no automated alerting** — a consciously accepted gap. NetBird's dashboard shows mesh connectivity only, never service or backup health.
- Kept as a visible stub (rather than omitted) so the gap stays tracked and is upgraded to an Accepted design when implemented.

## Alternatives considered

- *(Deferred with the design.)* A full metrics/log stack (Prometheus + Grafana + Loki) — out of scope for the minimal net wanted; revisit only if needs grow.
