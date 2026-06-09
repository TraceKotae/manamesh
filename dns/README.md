# dns/ — public DNS at Cloudflare (the one intentional public footprint)

manamesh is a private, split-horizon estate: every **service** name resolves only inside the mesh
(NetBird Custom DNS Zone, ADR-0005), and Cloudflare normally holds nothing but the transient
DNS-01 challenge TXTs that lego writes when issuing the `*.manamesh.org` wildcard (ADR-0006).

The ONE exception is **transactional email**: GitLab sends via Mailgun (Phase 5.2), and Mailgun's
sending domain `mg.manamesh.org` needs PUBLIC, internet-visible SPF / DKIM / DMARC + a tracking
CNAME so receivers can verify the mail. Those records are public by their very purpose — so they
are codified here (ADR-0023), not clicked into the Cloudflare dashboard.

## What's here
- `mailgun.tf` — the 4 `mg.manamesh.org` records (SPF, DKIM selector `s1`, DMARC, tracking CNAME),
  adopted from the existing Cloudflare records via `import` blocks (no recreate). Sending-only ⇒
  no MX records.
- `provider.tf` — the `cloudflare` provider; token `CLOUDFLARE_API_TOKEN` from sops
  (`secrets/cloudflare-tofu.yaml`).

## How it's applied
A separate tofu root + state from `netbird/`, run by the **Pi** (the off-estate IaC runner,
ADR-0008):

    ssh daniel@192.168.0.5
    cd /var/lib/manamesh/repo
    sops exec-env secrets/cloudflare-tofu.yaml 'tofu -chdir=dns init && tofu -chdir=dns apply'

The first `apply` imports the 4 existing records into state — validated as import + no DNS-data
change (the DKIM key was confirmed byte-identical to the live record). Thereafter, edit here → the
Pi re-applies.

**Follow-up:** fold `dns/` into the Pi's 5-min auto-reconcile loop (currently netbird-only,
ADR-0022) so out-of-band Cloudflare edits self-revert. Low urgency — these records are static.
