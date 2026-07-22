# 23. Public DNS for transactional email (the one public footprint)

- Status: Accepted
- Date: 2026-06-09
- Deciders: Daniel
- Amended: 2026-07-22 — the follow-up is built: `dns/` is folded into the Pi's 5-min auto-reconcile loop (`manamesh-tofu-reconcile`, after the mesh root), so out-of-band Cloudflare edits self-revert. The scoped least-privilege Pi token stays a possible future hardening.

## Context

manamesh is deliberately private: services are reached only over the NetBird mesh with
split-horizon DNS (ADR-0005), and the only thing in public DNS is the transient DNS-01 ACME
challenge (ADR-0006). Phase 5.2 added GitLab, which sends notification email via Mailgun. For a
receiver to accept that mail (and not bin it as spam/forgery), the sending domain
`mg.manamesh.org` must publish PUBLIC, internet-resolvable SPF, DKIM and DMARC records (plus a
Mailgun tracking CNAME). These are public by their very purpose — they tell the whole internet
"Mailgun may send for mg.manamesh.org, here is the signing key." This is the estate's first and
(intentionally) only standing public DNS footprint.

The records were created when the Mailgun domain was set up — by hand, in the Cloudflare
dashboard. That violates "everything declarative, no dashboard clicking" (ADR-0002/0013).

## Decision

- **`mg.manamesh.org`'s public records are codified in Terraform** (`dns/`, the `cloudflare`
  provider) and adopted from the existing records via `import` blocks (no recreate). Future
  changes flow through git, like everything else.
- **It is its own tofu root + state, separate from `netbird/`** — a different provider, a different
  concern (public DNS vs. the private mesh), and a clean blast-radius boundary.
- **Applied by the Pi** (the off-estate IaC runner, ADR-0008), with the Cloudflare token from sops
  (`secrets/cloudflare-tofu.yaml`, Pi + admin recipients — a token scoped to Zone:DNS:Edit).
- **The public footprint stays minimal:** only the `mg.manamesh.org` email subdomain is public.
  All service names remain split-horizon/private (ADR-0005); no service A-records or apex ever go
  to public Cloudflare DNS.

## Consequences

- The dashboard-clicking gap is closed; the email DNS is reproducible and reviewable.
- A second tofu root means a second apply path. Initially it is applied manually from the Pi;
  folding it into the Pi's auto-reconcile loop (ADR-0022) is a follow-up — low urgency, as these
  records are static (the DKIM key, SPF, DMARC change ~never). **Built 2026-07-22** — see the
  header amendment.
- The Cloudflare token now also reaches the Pi (re-used from the acme DNS-01 token). A separate
  least-privilege token for the Pi is a possible future hardening.

## Alternatives considered

- **Leave them dashboard-managed** — rejected: violates the declarative rule; the first public
  footprint is exactly what should be in code.
- **Fold into `netbird/`** — rejected: mixes public DNS into the mesh root and couples two
  unrelated providers/states; separate is cleaner in naming and blast radius.
- **Mint a separate least-privilege Cloudflare token now** — deferred: the existing Zone:DNS:Edit
  token suffices; a scoped token is a later hardening.
