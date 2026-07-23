# 53. Matrix media retention: expire local media unaccessed for a year

- Status: Accepted
- Date: 2026-07-23
- Deciders: Daniel

## Context

The homeserver (ADR-0029) gained a WhatsApp bridge (ADR-0048), and the bridge turned the media
repository into the estate's fastest-growing unbounded surface: mautrix-whatsapp re-uploads every
inbound WhatsApp blob into synapse's media store. Live numbers at decision time: `/tank/matrix`
holds 123M after six weeks of homeserver life — but **93 of the 209 `local_content` files arrived
in the ~2.5 days since the bridge went live**, a ~10× jump in media inflow. ADR-0048 already keeps
backfill (and its login-day flood) off; nothing bounds steady state. The store lives on the NAS
(`/tank/matrix`, NFS) and is Kopia-backed nightly (03:35, GFS), so unbounded live growth compounds
into backup growth. The inflow is overwhelmingly ephemeral chat blobs nobody fetches a year later
(WhatsApp's own source URLs expire within days — the re-upload is the only copy, and its useful
life is short).

## Decision

Set synapse's **built-in retention knob** in `app/matrix/config/homeserver.yaml`:

```yaml
media_retention:
  local_media_lifetime: 365d
```

- **The built-in, declarative knob.** Synapse's own hourly background task
  (`apply_media_retention_rules`) does the purging — no admin token, no timer, no new machinery.
- **Last-ACCESS semantics** (verified in the running v1.156.0 source, not just the docs):
  purge-eligible = `last_access_ts` older than 365d, so anything anyone re-opens within a year
  self-preserves. Avatars/profile media are exempt (`keep_profiles=True`).
- **Media only, never events.** Text history is untouched; a purged attachment 404s if someone
  scrolls past a year. This is deliberately NOT synapse's message-retention (event-purging)
  feature.
- **Global policy, deliberately.** Per-room/bridge-only selectivity is not expressible in the
  config knob; the last-access semantics already protect anything friends still look at.
- **`remote_media_lifetime` deliberately absent.** Federation is off
  (`federation_domain_whitelist: []`) — remote media cannot exist; the knob would be dead
  scaffolding. (`url_cache` has its own built-in expiry and is unaffected.)

## Consequences

- Steady-state media ≈ one rolling year of inflow; the nightly backup tree caps with it. Kopia GFS
  still holds purged blobs for their snapshot window — "expired from live" is not "erased from
  history".
- The data-lifecycle promise to friends is now written down: a shared file untouched for a year
  silently expires; anything re-viewed keeps living; text never expires.
- **Dormant until ~2027-06**: the homeserver was born 2026-06-12, so nothing is purge-eligible for
  ~10 months — the cap lands at zero risk, before it is ever needed. Until then the hourly task
  purges nothing.
- Landing is a whole-pod bounce (ADR-0003): a brief Matrix + bridge blip; the bridge re-links on
  its own.

## Alternatives considered

- **Admin purge API (`POST /_synapse/admin/v1/media/delete`) on a timer** (systemd/Kestra) —
  rejected: a standing admin token + a scheduler + failure modes, to replicate what a 2-line
  built-in knob does declaratively.
- **Synapse message retention policies** (event purge) — rejected: deletes history; a far more
  invasive feature. The goal is bounding blobs, not forgetting conversations.
- **Bridge-only / per-room selectivity** — rejected: not expressible in the config knob, so it
  costs the admin-API machinery above — for little gain over a global rule whose last-access
  semantics protect still-viewed media.
- **Do nothing** — rejected: unbounded tank + backup growth for blobs with a provably short
  useful life.
