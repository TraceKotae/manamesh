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

      # Lane-1 containers (ADR-0080) read this dir through a bind mount with a
      # NON-root nginx — unlike the docker pods, whose in-container nginx master is
      # root and bypasses DAC. nginx's uid/gid is 60 on every NixOS system
      # (ids.nix, static), so group nginx here IS the containers' nginx group, and
      # acme's fixperms (0750 dir / 0640 files, acme:<group>) gives inner nginx
      # read access. Pods read as root and don't care. Found live at the dndlog
      # cutover: inner nginx red-looped on "Permission denied" (fullchain.pem).
      group = "nginx";
    };
  };

  # The host runs no nginx — this group exists solely as the certs' reader group,
  # pinned to the same static gid every container's nginx carries.
  users.groups.nginx.gid = config.ids.gids.nginx;
}
