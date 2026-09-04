# 25. Monorepo mirror into GitLab + deploy-time registry pull path

- Status: Accepted
- Date: 2026-06-10
- Deciders: Daniel
- Extends: ADR-0017 (custom-image build), ADR-0020 (engine decoupled from estate)
- Amended: 2026-08-08 (ADR-0070 accepted) — at forge-train-and-bots the mirror **unit**
  (`hosts/msa2/gitlab-mirror.nix`) retires in favour of GitLab-native push-mirroring,
  forge → `manamesh/manamesh` (protected branches only; semantics shift deployed-HEAD →
  merged-HEAD, both gate-passed). The mirror **project** and every consumer — image-build
  triggers, pin-bot, obsidianai's Reporter read — survive untouched, and the registry
  pull path is unaffected. Receiver-side pipeline triggering was proven 2026-08-08
  (forge-prove-throwaway).
- Amended: 2026-09-04 — the **deploy-time registry pull path is RETIRED** ([[registry-machinery-retire]]): no pod image is registry-built any more (ADR-0075 — every image is a store path, the two CI tool images nix builds loaded onto msa2's daemon), so the `msa2-registry-pull` deploy token was revoked (2026-09-03 22:28Z), a converge and a full press ran green without it (2026-09-04), and the `docker-registry-config.json` template, its two sops secrets and the per-unit `DOCKER_CONFIG` opt-in are gone. The mirror half of this ADR stands; `srv_acc_gitlab → scar_gitlab:443` stays for the mirror push, and the registry vhost stays live, unused (Daniel, 2026-09-01).
- Amended: 2026-08-09 — the unit retires as a **pusher** only. Its other job, being the
  estate's sole mirror-health signal, survives as `hosts/msa2/gitlab-mirror-watch.nix`:
  it compares the forge's `main` to the target's and fails loudly on sustained divergence,
  so the failed-unit → health-publisher → Gatus path that paged on a rejected push still
  pages on a dead mirror. Rationale and the rejected Gatus-check alternative: ADR-0070 §8.

## Context

Phase 7 introduces custom-built services (Whisper first). ADR-0017 builds their images on the
in-house GitLab CI runner and pins them by digest in `app/<svc>/compose.yaml` — which assumes
two paths that did not exist:

1. **GitLab needs the source.** The monorepo lives on GitHub; GitLab is mesh-only (GitHub
   can't webhook or push to it) and CE's pull-mirroring is a paid feature.
2. **msa2 needs the images.** At deploy time `docker compose up` must pull
   `registry.manamesh.org/...` — but no policy allowed any *host* to reach the GitLab pod,
   msa2 could not resolve the mesh zone, and docker had no registry credentials.

Renovate (GitHub-hosted) can reach neither GitLab nor the registry, so it cannot bump
custom-image digests.

## Decision

### One-way mirror, pushed by msa2 from the deployed checkout

msa2 already holds the build-verified `deploy` checkout at `/var/lib/manamesh/repo`
(deploy-pull). A 5-minute timer (`hosts/msa2/gitlab-mirror.nix`) pushes `HEAD →
refs/heads/main` of `gitlab.manamesh.org/manamesh/manamesh` when it differs. Properties:

- **GitHub stays the only source of truth.** The mirror is write-only toward GitLab; nothing
  ever flows back. A direct push to the GitLab project makes the mirror fail loudly (plain
  push, no force) — by design, since that push is illegitimate.
- **No deploy-path coupling (ADR-0020 preserved).** GitLab down ⇒ image builds pause; deploys
  are untouched. The mirror unit is its own timer, independent of `manamesh-deploy-pull`.
- **What is mirrored is what is deployed** — pipelines always build from gate-passed commits.

### Per-service CI in the monorepo

The mirror project runs the root `.gitlab-ci.yml`, which only `include:`s each custom
service's own `app/<svc>/.gitlab-ci.yml` (ADR-0016 co-location). Service jobs gate themselves
with `rules: changes: [app/<svc>/**/*]`, so a push that touches nothing custom creates no
pipeline. Builds follow ADR-0017 (rootless BuildKit → registry, tag = short SHA).

### msa2's server path to GitLab

- **Mesh**: `srv_acc_gitlab` capability group (declarative `peers = [msa2]`) → one one-way
  policy to `scar_gitlab:443`. One grant covers both SNI-routed names (registry pull + mirror
  push). Server-only — humans stay on `acc_gitlab` (ADR-0013).
- **DNS**: `services.resolved` on msa2; netbird programs `~manamesh.org` split-DNS into it
  (the zone was already distributed to `hosts`). The hardened (non-root) agent cannot program
  resolved, so msa2 runs the host agent unhardened (`manamesh.netbirdHost.hardened = false`)
  — the same posture as nixmain, the long-proven split-DNS reference; nas/kopia keep the
  sandbox. Containers are unaffected (dockerd hands them the real upstreams).
- **Auth** *(the deploy-token half retired 2026-09-04 — header)*: a project **deploy token** (`read_registry`, registry-only identity) rendered via
  sops template to `/run/secrets/rendered/docker/config.json`; only units that pull custom
  images set `DOCKER_CONFIG` to it. The mirror authenticates with a project **access token**
  (`write_repository`, the project bot user). Both are scoped to the single mirror project;
  no admin credential persists (the bootstrap PAT is short-lived + revoked —
  `app/gitlab/README.md`).

### Digest bumps stay manual (two-PR cadence)

> **Superseded by ADR-0031 (2026-06-13):** an on-mesh CI **pin-bot** now opens the digest pin-PR
> automatically (you still merge it) — the "revisit … tiny digest-pin PR bot on the mesh" exit
> below. The manual hand-edit is no longer the path; the rationale here is retained as the record.

Renovate is disabled for `registry.manamesh.org/**` (it cannot reach the registry). Shipping
a custom-image change is therefore two PRs: (1) source change → mirror → pipeline pushes the
new image; (2) pin the new digest in `compose.yaml` → loop deploys it. Revisit only if the
cadence becomes a real burden (e.g. a tiny digest-pin PR bot on the mesh).

## Consequences

- Custom services get the full pinned/reviewed/gate-passed flow with zero new always-on
  infrastructure — one timer unit, two narrow tokens, one policy.
- GitLab's project content is disposable; the GitLab backup (ADR-0011) still covers the
  DB-side objects (project, tokens, runner registration), and `app/gitlab/README.md`
  documents from-scratch re-provisioning.
- The deployed-checkout-as-source means an unmerged branch never builds — intentional; CI
  experiments happen by merging (the gate is fast, ADR-0024).
- Mirror-failure alerting is a Phase-9 item (the unit failure is journal-visible until then).

## Alternatives considered

- **GitLab pull-mirroring** — paid (CE lacks it); would also invert the trust direction.
- **Push from GitHub Actions** — the hosted runner is off-mesh; punching GitLab inbound
  through the boundary for CI source delivery contradicts ADR-0005's mesh-only exposure.
- **A second remote on the deploy-pull unit itself** — couples image-build availability into
  the deploy path; rejected on the ADR-0020 principle the mirror exists to preserve.
- **Renovate self-hosted on the mesh for digest bumps** — solves the two-PR cadence at the
  cost of a standing service + GitHub App credentials on the estate; not worth it at
  one-custom-service scale.
