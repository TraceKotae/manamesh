{ config, ... }:
# msa2 — in-house TLS (ADR-0006). One Let's Encrypt *.manamesh.org WILDCARD via the
# Cloudflare DNS-01 challenge: no inbound/public exposure (the challenge is a TXT
# record in the manamesh.org zone we control at Cloudflare). The cert lands in
# /var/lib/acme/manamesh.org/ and is bind-mounted READ-ONLY into each pod's nginx
# (ADR-0012) — a single issuer holds the Cloudflare token; pods never touch ACME.
#
# The token is a sops secret (secrets/cloudflare.yaml, scoped to msa2 + the admin set);
# a sops TEMPLATE injects it into the EnvironmentFile lego reads (CF_DNS_API_TOKEN).
# Combined with the NetBird split-horizon zone (ADR-0005) this gives every service
# browser-trusted TLS with ZERO public DNS records.
{
  # Raw Cloudflare DNS-edit token; msa2 decrypts it unattended via its SSH->age key.
  sops.secrets."cloudflare_dns_token".sopsFile = ../../secrets/cloudflare.yaml;

  # lego reads CF_DNS_API_TOKEN from this EnvironmentFile; the template materialises
  # the decrypted token at activation into a root-only file under /run.
  sops.templates."cloudflare-dns.env".content =
    "CF_DNS_API_TOKEN=${config.sops.placeholder."cloudflare_dns_token"}";

  security.acme = {
    acceptTerms = true;
    defaults.email = "daniel@example.org"; # LE account contact (renewal/expiry notices)

    certs."manamesh.org" = {
      domain           = "*.manamesh.org";
      extraDomainNames = [ "manamesh.org" ]; # the wildcard excludes the apex; cover it too
      dnsProvider      = "cloudflare";
      environmentFile  = config.sops.templates."cloudflare-dns.env".path;
      dnsResolver      = "1.1.1.1:53"; # check TXT propagation via Cloudflare's resolver (authoritative for the zone)
      # server defaults to LE PRODUCTION. A wrong token fails the DNS-01 challenge
      # cheaply — only LE's failed-validation limit (5/h), never the successful-cert
      # limit — and shows up in acme-manamesh.org.service, so we issue straight to
      # production rather than via a staging round-trip.
    };
  };
}
