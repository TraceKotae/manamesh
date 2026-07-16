# app/quartz-builder — Quartz v5 CI build image (no pod)

A **CI-only tool image** (no compose, no sidecar, no `hosts/msa2` entry). It bakes
**Quartz v5.0.0** + its npm deps + the ~42 default community plugins into `/opt/quartz`,
so the v5 publish template (`ci/quartz-publish-v5.yml`) can build a site WITHOUT cloning
Quartz, `npm ci`, or `quartz plugin install` on every run — one pinned image layer instead
of ~42 per-build github fetches, and a `@sha256:` digest instead of a mutable
`git clone -b v5.0.0` tag (the one place the estate still pinned a git tag, not a digest).

- **Built** rootless by the manamesh-ci runner (`app/quartz-builder/.gitlab-ci.yml`, ADR-0017);
  tag = short SHA, pushed to `registry.manamesh.org/manamesh/manamesh/quartz-builder`.
- **Pinned** by the CI pin-bot (ADR-0031): `quartz-builder:pin` opens a `pin/quartz-builder`
  GitHub PR that rewrites the `@sha256:` in `ci/quartz-publish-v5.yml`. A human merges it.
- **Bump Quartz**: change `ARG QUARTZ_REF` in the Dockerfile (Renovate bumps the node base
  digest separately). The pin-bot re-pins the consumer on the next build.

Consumed by `ci/quartz-publish-v5.yml` on the `pipeline` runner lane (the only lane with
`/var/lib/sites` mounted rw). Part of the estate-wide Quartz v4.5.2 → v5 migration.

## Backup — EXEMPT
No durable state: the image is a pure derivation (this Dockerfile + upstream Quartz),
rebuildable from git. No Kopia source — a conscious skip, recorded here.
