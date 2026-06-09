# Mailgun transactional-email records for mg.manamesh.org (Mailgun EU). These ALREADY exist
# (created with the Mailgun sending domain); the `import` blocks below adopt them into state
# WITHOUT recreating — future changes then flow through git → the Pi. Sending-only domain, so
# no MX (those are for receiving). Values mirror Cloudflare exactly; `tofu plan` must show
# "N to import, 0 to add/change/destroy" — any diff means a value drifted from reality.

data "cloudflare_zone" "manamesh" {
  name = "manamesh.org"
}

# SPF — authorise Mailgun to send as mg.manamesh.org.
resource "cloudflare_record" "mg_spf" {
  zone_id = data.cloudflare_zone.manamesh.id
  name    = "mg" # relative to the zone => mg.manamesh.org
  type    = "TXT"
  content = "v=spf1 include:mailgun.org ~all"
  ttl     = 3600
}

# DKIM — Mailgun's signing public key (selector s1). One logical TXT value; Cloudflare stores
# it chunked at 255 chars and the provider concatenates on read, so it's declared whole here.
resource "cloudflare_record" "mg_dkim" {
  zone_id = data.cloudflare_zone.manamesh.id
  name    = "s1._domainkey.mg" # => s1._domainkey.mg.manamesh.org
  type    = "TXT"
  content = "k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAn+NdmjCsy1ad8vkuy9Lo8MHZskLJkCqiUbKKqDhXuqT6jHxPsbwjGym51ta953qIjFpsQ7cVM5dQU1agstqC0a7o3t5b4dOLhx22idlLTxFu9d/Gdaz7ca3zt+r7wrXAz54OwhEFlTks9xfaIODkzeaAgvXW/3Iz0hG5NzdlRNJqVIYGu15gxxSy+IXT8eJ5IFTQqdN6lNpEtqFvsxx3hzG6nfDU5lJ099GcUgZ3Xnoo1dBwxi2/GlsuEAb0F36MC0zYIxnnSca/TXpVj6iTgKIHsbzNAB57hriIFJV8HuxUwZcdYnOKruvb8ppqQPMvu3rhbWcFhdrxpBTmy+CyBwIDAQAB"
  ttl     = 3600
}

# DMARC — p=none (monitor) with Mailgun + ondmarc aggregate/forensic reporting.
resource "cloudflare_record" "mg_dmarc" {
  zone_id = data.cloudflare_zone.manamesh.id
  name    = "_dmarc.mg" # => _dmarc.mg.manamesh.org
  type    = "TXT"
  content = "v=DMARC1; p=none; pct=100; fo=1; ri=3600; rua=mailto:e9f41001@dmarc.mailgun.org,mailto:cbe0cd77@inbox.ondmarc.com; ruf=mailto:e9f41001@dmarc.mailgun.org,mailto:cbe0cd77@inbox.ondmarc.com;"
  ttl     = 3600
}

# Open/click tracking CNAME (Mailgun EU).
resource "cloudflare_record" "mg_tracking" {
  zone_id = data.cloudflare_zone.manamesh.id
  name    = "email.mg" # => email.mg.manamesh.org
  type    = "CNAME"
  content = "eu.mailgun.org"
  ttl     = 3600
  proxied = false
}

# Adopt the existing Cloudflare records (zone_id/record_id) — no recreate.
import {
  to = cloudflare_record.mg_spf
  id = "671fd5ed53d5adfaae2a9069187a5d73/4feba5bb2e3e3b58fb5b061f92713807"
}
import {
  to = cloudflare_record.mg_dkim
  id = "671fd5ed53d5adfaae2a9069187a5d73/fe3d8f8d896fcda33f2c40131e7f8a56"
}
import {
  to = cloudflare_record.mg_dmarc
  id = "671fd5ed53d5adfaae2a9069187a5d73/a5156f14f1b33b59117c29e77d403e56"
}
import {
  to = cloudflare_record.mg_tracking
  id = "671fd5ed53d5adfaae2a9069187a5d73/a2b3310df0be339d001efbf3f56590fc"
}
