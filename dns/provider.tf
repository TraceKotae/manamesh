# dns/ — PUBLIC DNS at Cloudflare, managed declaratively (ADR-0023). The estate's ONLY
# intentional public DNS footprint: the `mg.manamesh.org` transactional-email subdomain
# (Mailgun SPF / DKIM / DMARC + a tracking CNAME). All SERVICE names stay split-horizon /
# private in NetBird (ADR-0005); Cloudflare holds only this email subdomain plus the
# transient DNS-01 challenge TXTs that lego manages for the wildcard (ADR-0006).
#
# Applied by the estate's applier — forgebee since 2026-11-11 (ADR-0022) — as a separate tofu
# root + state from netbird/. Token = CLOUDFLARE_API_TOKEN from sops (secrets/cloudflare-tofu.yaml),
# injected via `sops exec-env`. The cloudflare provider reads that env var directly.
terraform {
  required_version = ">= 1.6"
  required_providers {
    # Attended, never by the press (ADR-0075 §Amendment 2026-09-02): the lock follows the
    # 4.x line by hand MR under the full-object diff rule; the 5.x hop is a rewrite, held on
    # purpose — README §The provider's version. The lock holds amd64 — the gate's (nixci) and
    # the applier's (forgebee) — and arm64 hashes from watchpi's time as the applier.
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }
}

provider "cloudflare" {}
