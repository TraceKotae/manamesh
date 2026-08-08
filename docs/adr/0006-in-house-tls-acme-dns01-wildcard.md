# 6. In-house TLS via NixOS `security.acme` Cloudflare DNS-01 wildcard

- Status: Accepted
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

> Confirmed 2026-06-06: the wildcard via `security.acme` + Cloudflare DNS-01 is accepted. Per-host certs remain a future option if isolation needs grow. nginx is the terminator per ADR-0012.

## Amendment (2026-08-08): a second issuer — forgepi issues the same wildcard itself

ADR-0070 puts a second TLS-terminating box on the mesh: forgepi, the architecture forge.
Its GitLab pod needs a browser-trusted cert, and msa2's copy cannot reach it — the
bind-mount model above is single-host by construction, no off-msa2 cert distribution
exists, and building one would couple the forge's TLS renewal to msa2 being alive:
exactly the dependency ADR-0070 exists to remove (the forge must stay serviceable while
the estate it serves is broken).

Decided by Daniel 2026-08-07 (recorded in the forge-gitlab-pod task):

- **forgepi runs its own `security.acme`** — msa2's `hosts/msa2/tls.nix` ported into the
  forgepi repo — issuing the **same `*.manamesh.org` wildcard** (+ apex) via Cloudflare
  DNS-01. Two independent issuers, two certs for the same name set: Let's Encrypt's
  duplicate-certificate limit is 5/week, and two boxes renewing ~every 60 days never
  approach it.
- **A second, separately-scoped Cloudflare token** (Zone → DNS → Edit on `manamesh.org`
  only), sops-managed in the forgepi repo. This is the per-consumer-token pattern the
  estate already runs — msa2's ACME token (`secrets/cloudflare.yaml`) and the Pi's
  public-DNS tofu token (`secrets/cloudflare-tofu.yaml`, ADR-0023) — each revocable
  alone, so a compromised box burns only its own token.
- **Deliberately the wildcard, not a `forge.manamesh.org` cert**: a per-name cert would
  publish the service name in public CT logs; the wildcard keeps disclosure at
  "manamesh.org exists" — the ADR-0005/0006 posture, unchanged.

"Keep the wildcard in one place" narrows to **one issuer + one token per
TLS-terminating host**; pods still never touch ACME or Cloudflare. Observability
consequence: each box's cert now expires on its own clock, so the forge's Gatus probe
carries its own `[CERTIFICATE_EXPIRATION]` condition — the hello canary only ever
proves msa2's copy.
