# 6. In-house TLS via NixOS `security.acme` Cloudflare DNS-01 wildcard

- Status: Proposed
- Date: 2026-06-06
- Deciders: Daniel

## Context

TLS must terminate on our own hardware (nginx in each pod, ADR-0003); services are mesh-only with no public reachability (ADR-0005); we control `manamesh.org` DNS at Cloudflare. We still want browser-trusted certificates — Matrix/Nextcloud/clients expect valid TLS, and it's defense-in-depth even inside WireGuard.

## Decision (proposed)

- Obtain a **`*.manamesh.org` wildcard certificate from Let's Encrypt via the DNS-01 challenge** (a scoped Cloudflare API token), using NixOS-native **`security.acme`** on msa2 (where all services run). DNS-01 needs no inbound/public exposure — the challenge is a DNS TXT record.
- Keep the wildcard in one place on msa2 (`/var/lib/acme/manamesh.org/`) and **bind-mount it read-only** into each pod's nginx. A single issuer holds the Cloudflare token; pods never touch ACME or Cloudflare.

## Consequences

- Browser-trusted TLS for every `*.manamesh.org` service with **zero public exposure**; one cert, one renewer, fully declarative.
- The Cloudflare token (scoped to `manamesh.org` DNS edits) lives in exactly one place (a sops secret, ADR-0009), minimizing blast radius.
- A wildcard means one cert/key covers all subdomains — a single key compromise affects all names. Accepted for simplicity at this scale; per-host certs remain an option if isolation needs grow (open sub-decision).
- Adds a dependency on Cloudflare DNS for issuance/renewal (not for traffic).

## Alternatives considered

- **Per-service certs via DNS-01 (Caddy/lego per pod)** — more isolation, but multiplies the Cloudflare token across pods and duplicates ACME logic; rejected for now.
- **Caddy with automatic ACME** instead of nginx — the user chose nginx as the terminator; `security.acme` keeps issuance declarative and out of the container.
- **Self-signed / internal CA** — avoids a public CA but forces trust-store management on every friend device; rejected for friction.

> Proposed (not yet Accepted): the core — in-house nginx TLS — is settled (ADR-0003); the issuance mechanism (security.acme + DNS-01 wildcard) and wildcard-vs-per-host are my recommendation, pending ratification.
