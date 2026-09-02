# dns/ — PUBLIC DNS at Cloudflare, managed declaratively (ADR-0023). The estate's ONLY
# intentional public DNS footprint: the `mg.manamesh.org` transactional-email subdomain
# (Mailgun SPF / DKIM / DMARC + a tracking CNAME). All SERVICE names stay split-horizon /
# private in NetBird (ADR-0005); Cloudflare holds only this email subdomain plus the
# transient DNS-01 challenge TXTs that lego manages for the wildcard (ADR-0006).
#
# Applied by the Pi (the off-estate IaC runner, ADR-0008/0022), separate tofu root + state
# from netbird/. Token = CLOUDFLARE_API_TOKEN from sops (secrets/cloudflare-tofu.yaml),
# injected via `sops exec-env`. The cloudflare provider reads that env var directly.
terraform {
  required_version = ">= 1.6"
  required_providers {
    # Attended, never by the press (ADR-0075 §Amendment 2026-09-02): the lock follows the
    # 4.x line by hand MR under the full-object diff rule; the 5.x hop is a rewrite, held on
    # purpose — README §The provider's version. Both platforms in the lock (gate: amd64,
    # watchpi: arm64).
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }
}

provider "cloudflare" {}
