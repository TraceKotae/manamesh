# app/quartz-builder — Quartz v5 CI build image (no pod)

A **CI-only tool image** (no compose, no sidecar, no `hosts/msa2` entry). It bakes
**Quartz v5.0.0** + its npm deps + the ~42 default community plugins into `/opt/quartz`,
so the v5 publish template (`ci/quartz-publish-v5.yml`) can build a site WITHOUT cloning
Quartz, `npm ci`, or `quartz plugin install` on every run — one pinned image layer instead
of ~42 per-build github fetches, and a `@sha256:` digest instead of a mutable
`git clone -b v5.0.0` tag (the one place the estate still pinned a git tag, not a digest).

- **Built** rootless by the manamesh-ci runner (`app/quartz-builder/.gitlab-ci.yml`, ADR-0017);
  tag = short SHA, pushed to `registry.manamesh.org/manamesh/manamesh/quartz-builder`.
- **Pinned** in `ci/quartz-publish-v5.yml` (the `@sha256:` line); after a rebuild, write the
  new digest there by hand — manual until the one-press update job lands (ADR-0073;
  pin-bot retired 2026-08-18).
- **Bump Quartz**: change `ARG QUARTZ_REF` in the Dockerfile (the node base digest is a
  separate, also-manual bump), then re-pin the consumer from the new build.

Consumed by `ci/quartz-publish-v5.yml` on the `pipeline` runner lane (the only lane with
`/var/lib/sites` mounted rw). Part of the estate-wide Quartz v4.5.2 → v5 migration.

## Backup — EXEMPT
No durable state: the image is a pure derivation (this Dockerfile + upstream Quartz),
rebuildable from git. No Kopia source — a conscious skip, recorded here.

<!-- graph:begin -->
## Estate graph

- Related: [dnd-pipeline](../../docs/dnd-pipeline/README.md)
<!-- graph:end -->
