# 12. nginx is the standard reverse proxy and TLS terminator

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-09 — **monolith exception** for vendored bundled nginx (GitLab omnibus); see Decision.

## Context

Several places call for HTTP reverse-proxying / TLS termination — the per-service pods (ADR-0003), in-house TLS (ADR-0006), and potentially future ingress or aggregation needs. Without a standard, each would invite its own choice (Caddy, Traefik, HAProxy, …), fragmenting config knowledge and the security surface.

## Decision

**Wherever a reverse proxy or TLS terminator is needed, use nginx.** No other proxy (Caddy, Traefik, HAProxy, …) is introduced unless a concrete need arises that nginx genuinely cannot meet — which would be its own ADR.

**Monolith exception — vendored bundled nginx (added 2026-06-09, Phase 5.2).** A few large applications ship their own bundled nginx that is impractical to unbundle (canonical case: **GitLab omnibus**, which packages nginx + Postgres + Redis + Gitaly + registry as one image). For these, the *bundled* nginx terminates the in-house `*.manamesh.org` wildcard (mounted read-only, ADR-0006) — it is **still nginx, still on our hardware, still the only TLS terminator for that pod**; we simply do not stand a *second*, separate nginx in front of it. The rule holds (nginx is the only proxy / TLS terminator); the only deviation is that the nginx is vendored inside the app image rather than a distinct sidecar container. Normal services keep the standard pattern (a separate nginx terminating the wildcard) — `app/hello` is the reference; GitLab is the first and (so far) only exception. A bundled component that is *not* nginx (e.g. an app shipping Apache/Caddy) would need its own ADR.

## Consequences

- One proxy to understand, configure, harden, and patch; every service's proxy config follows one mental model.
- Certificates come from `security.acme` (ADR-0006) and are mounted into nginx; nginx does **not** perform ACME itself, keeping issuance declarative and out of the containers.
- We forgo Caddy's automatic-HTTPS convenience and Traefik's dynamic Docker discovery; for a small, declaratively-defined service set, explicit nginx config is acceptable and more transparent.

## Alternatives considered

- **Caddy** — automatic ACME is convenient, but duplicates the cert role we centralised in `security.acme` and adds a second proxy idiom.
- **Traefik** — strong for dynamic/auto-discovered fleets; unneeded for a fixed, declarative set and heavier to reason about.
- **Per-service ad-hoc choice** — rejected: fragments knowledge and the attack surface.
