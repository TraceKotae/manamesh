terraform {
  required_version = ">= 1.6"
  required_providers {
    # Attended, never by the press (ADR-0075 §Amendment 2026-09-02): a bump is a hand MR
    # under the full-object diff rule — README §How the provider moves. Exact pin; the
    # lock is the version the applier runs — amd64, the gate's (nixci) and the applier's
    # (forgebee since 2026-11-11); its arm64 hashes date from watchpi's time as the applier.
    netbird = {
      source  = "netbirdio/netbird"
      version = "0.0.10"
    }
  }
}

provider "netbird" {
  token          = var.netbird_token
  management_url = var.netbird_management_url
}
