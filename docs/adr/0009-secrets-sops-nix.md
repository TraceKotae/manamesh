# 9. Secrets via sops-nix

- Status: Proposed
- Date: 2026-06-06
- Deciders: Daniel

## Context

Declarative hosts (NixOS) and Terraform need secrets: DB passwords, the Cloudflare DNS-01 token (ADR-0006), NetBird setup keys and the API token (ADR-0002), etc. Secrets must live in the monorepo (GitOps) without being readable, and be decrypted only on the target that needs them.

## Decision (proposed)

- Use **sops-nix** with **age**. Secrets are committed **encrypted**; each host decrypts at activation using a host age key derived from its SSH host key. Secrets that *hosts* need are decrypted in-place by sops-nix; secrets that *CI/Terraform* needs (e.g. the NetBird API token) are provided to the runner from the same encrypted store. `.sops.yaml` defines creation/access rules per path. An offline admin age key is kept as recovery.

## Consequences

- Encrypted-at-rest in git; no plaintext secret is ever committed; decryption is scoped to the consumer.
- Fits the declarative model and survives pull-based deploys (a host holds its own age key — ADR-0008).
- Key management: each host's age key is provisioned at install; losing all keys loses access (mitigated by the recovery key).
- Editing secrets requires the sops tooling.

## Alternatives considered

- **agenix** — simpler, age-only, no SOPS multi-format. Comparable; sops-nix preferred for multi-format (YAML/JSON/env/binary) secrets and broader tooling. An acceptable substitute if you'd rather minimize moving parts.
- **Forge secret store only** — works for CI, but doesn't cover host-side secrets in a pull model; rejected as the sole mechanism.
- **Plaintext in a private repo / out-of-band** — rejected: defeats GitOps and leaks on any repo exposure.

> Proposed (not yet Accepted): sops-nix vs. agenix is a genuine open choice — this records my recommendation, pending ratification.
