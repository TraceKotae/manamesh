# 12. nginx is the standard reverse proxy and TLS terminator

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

Several places call for HTTP reverse-proxying / TLS termination — the per-service pods (ADR-0003), in-house TLS (ADR-0006), and potentially future ingress or aggregation needs. Without a standard, each would invite its own choice (Caddy, Traefik, HAProxy, …), fragmenting config knowledge and the security surface.

## Decision

**Wherever a reverse proxy or TLS terminator is needed, use nginx.** No other proxy (Caddy, Traefik, HAProxy, …) is introduced unless a concrete need arises that nginx genuinely cannot meet — which would be its own ADR.

## Consequences

- One proxy to understand, configure, harden, and patch; every service's proxy config follows one mental model.
- Certificates come from `security.acme` (ADR-0006) and are mounted into nginx; nginx does **not** perform ACME itself, keeping issuance declarative and out of the containers.
- We forgo Caddy's automatic-HTTPS convenience and Traefik's dynamic Docker discovery; for a small, declaratively-defined service set, explicit nginx config is acceptable and more transparent.

## Alternatives considered

- **Caddy** — automatic ACME is convenient, but duplicates the cert role we centralised in `security.acme` and adds a second proxy idiom.
- **Traefik** — strong for dynamic/auto-discovered fleets; unneeded for a fixed, declarative set and heavier to reason about.
- **Per-service ad-hoc choice** — rejected: fragments knowledge and the attack surface.
