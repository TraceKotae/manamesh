# 5. Pure-mesh exposure with split-horizon private DNS

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

Services must be reachable by friends but never exposed to the public internet (ADR-0002). Friends are willing to run the NetBird client. We want stable, friendly names (`gitlab.manamesh.org`) that resolve to services for mesh members only, with valid TLS.

## Decision

- **Pure mesh.** Every service is reachable only over the NetBird overlay; there are no public ports and no public DNS records for services. Friends join the mesh via setup key (ADR-0002).
- **Split-horizon names via NetBird Custom DNS Zones.** A `manamesh.org` zone is defined in Terraform (ADR-0002) with records (`gitlab`, `nextcloud`, …) pointing at each service's sidecar mesh IP, distributed **only** to the groups that should resolve them. Public Cloudflare DNS holds **no** A records for these services.
- Names + valid TLS combine with ADR-0006 (a public-CA wildcard via DNS-01, no public exposure) so clients see trusted certificates even though resolution is mesh-only.

## Consequences

- No public attack surface for services; reachability requires mesh membership **and** an allowing policy.
- Friendly, stable hostnames independent of mesh IPs; both ACLs and DNS managed as code.
- Friends must install NetBird once. Accepted.
- Anything that **must** be public (Matrix federation; future game servers reached by players without the client) is explicitly **out of scope here** and handled as a deliberate, separately-reviewed exception — not via this pure-mesh path.

## Alternatives considered

- **Public DNS pointing at mesh IPs** — leaks topology and still requires the client; rejected in favour of group-scoped zone distribution.
- **NetBird reverse proxy / public ingress** — rejected (ADR-0002): terminates TLS off our hardware.
