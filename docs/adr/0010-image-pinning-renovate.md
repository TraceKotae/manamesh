# 10. Image version pinning + Renovate

- Status: Accepted (pinning half); the Renovate half is superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — Renovate retired; digests move via the one-press update job, manual until it lands)
- Date: 2026-06-06
- Deciders: Daniel

## Context

All services are version-pinned, and updates come from Renovate on the forge. We need reproducible, auditable image versions and an automated-but-reviewable bump flow.

## Decision

- Pin every container image by **tag + digest** (e.g. `image: nextcloud:30.0.2@sha256:…`).
- Run **Renovate** on the forge to open PRs that bump tag+digest, with managers enabled for **docker-compose**, **Dockerfile**, **Nix flake inputs** (`flake.lock`), **Terraform** providers, and **CI workflow** actions.
- Merging a Renovate PR flows through the deploy path (ADR-0008).

## Consequences

- Reproducible deployments; every change to a running version is a reviewable commit.
- Updates are proposed automatically but applied **deliberately** (PR + merge), keeping a human in the loop on security-relevant bumps.
- Digest pinning makes diffs noisier and depends on Renovate (or a manual step) to refresh digests. Accepted for reproducibility.
- The Renovate config is itself a maintained artifact.

## Alternatives considered

- **Floating tags (`:latest`, `:30`)** — rejected: non-reproducible, surprise upgrades.
- **Manual pin bumps only** — rejected: toil and drift; Renovate automates discovery while preserving review.

## Addendum (2026-06-19): craig brought into tag+digest compliance + `docker:pinDigests`

craig was the lone image outside this ADR — its base `FROM`s (`ubuntu:22.04` ×2 — now
`24.04` since the 2026-06-26 major migration; `debian:bookworm-slim`) were bare tags, so
it received no digest-refresh/security stream. They are now pinned, and **`docker:pinDigests` was added to
`renovate.json` `extends`** to *enforce* tag+digest on any future bare-tag image
(a no-op the day it landed — craig's were the last unpinned). Rationale + the
full per-layer craig update policy: `docs/craig-update-mechanism.md`.
