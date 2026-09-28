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
  no MX records. **Click and open tracking are off** for `mg.manamesh.org` (Daniel checked, 2026-09-28):
  no mail's links pass through Mailgun's redirector, which would learn every click — a reset link's
  included (`app/authentik/README.md` §Mail). It is a setting in Mailgun's control panel (Send → Sending
  → Domain settings → Tracking settings), declared nowhere, so nothing reds if it turns on; the CNAME
  stays for it.
- `provider.tf` — the `cloudflare` provider; token `CLOUDFLARE_API_TOKEN` from sops
  (`secrets/cloudflare-tofu.yaml`).

## How it's applied
A separate tofu root + state from `netbird/`, run by the **Pi** (the off-estate IaC runner,
ADR-0008):

    ssh daniel@192.168.0.5
    cd /var/lib/manamesh/repo
    sops exec-env secrets/cloudflare-tofu.yaml 'tofu -chdir=dns init && tofu -chdir=dns apply'

The first `apply` imports the 4 existing records into state — validated as import + no DNS-data
change (the DKIM key was confirmed byte-identical to the live record).

**Auto-reconciled since 2026-07-22** (closing the original follow-up): the Pi's ~30-min
`manamesh-reconcile` loop (ADR-0022) plans/applies `dns/` right after the `netbird/` root —
merge to `main` and the Pi converges; an out-of-band Cloudflare edit to a managed record is
drift and self-reverts within ~30 min. The dns step runs AFTER the mesh step, so Cloudflare/API
trouble can never block mesh reconciliation. Manual runs (break-glass) stay the one-liner above,
minus the `init` (a provider bump needs a one-off re-`init`, like the netbird root).

## The provider's version — attended, held on the 4.x line ([[tofu-providers-attended]])

`cloudflare/cloudflare` moves by hand MR under the same rule as the netbird root
(`netbird/README.md` §How the provider moves — the partial-model trap, ADR-0002 §Amendment
2026-08-24), and the mechanism cannot auto-apply a bump: the reconcile runs `tofu plan` with
no `init`, so a new lock fails the tick by name until `tofu -chdir=dns init` has run on watchpi.
Both platforms in the lock (`tofu providers lock -platform=linux_amd64 -platform=linux_arm64`).

**Held on `~> 4.0` — decided 2026-09-02, revisited by [[cloudflare-provider-v5]].** The 5.x
line is a resource rewrite, not a bump: `cloudflare_record` becomes `cloudflare_dns_record`
(a `moved` block or `tf-migrate`, state upgraders since 5.19), the `cloudflare_zone` data
source changes shape, and the four objects it would rewrite are the public mail records
(SPF, DKIM, DMARC, tracking). That is its own attended session with a plan read on watchpi
first. Within 4.x the line still receives patches (4.52.9, 2026-09-01) and the lock follows
them.
