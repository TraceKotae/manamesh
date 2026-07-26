# 54. Nextcloud trash-bin retention: purge trashed files after 180 days

- Status: Accepted
- Date: 2026-07-26
- Deciders: Daniel

## Context

Nextcloud (Phase 6; pod ADR-0003, storage ADR-0014) shipped with no trash-bin retention policy, so
it ran Nextcloud's stock `trashbin_retention_obligation = 'auto'`: keep deleted files at least ~30
days, then delete older items only when a user's trash exceeds ~50% of their free space. No per-user
quotas are set, so "free space" resolves to the underlying `tank/nextcloud` NFS — in practice trash
accrues until the NAS is pressured, with no written promise about how long a deleted file stays
recoverable. That data (trash included, under each user's `files_trashbin/`) lives on the NAS and is
Kopia-backed nightly (ADR-0011, GFS). This is the Nextcloud sibling of ADR-0053 (Matrix media
retention): bound an unbounded surface and write the lifecycle promise down — though trash grows far
slower than a bridge-fed media store, so this is housekeeping, not urgent.

## Decision

Set the retention obligation in the declarative system-config overlay
(`app/nextcloud/config/manamesh.config.php`, merged onto `config.php`, RO-mounted, never persisted
back):

```php
'trashbin_retention_obligation' => 'auto, 180',
```

- **`'auto, 180'` = a ceiling with a safety valve.** Trashed items are hard-deleted once older than
  180 days; younger items can still be evicted early **if** space is needed (the `auto` minimum keeps
  Nextcloud's default 30-day space-pressure floor). Time-bounded, without giving up the space escape
  hatch.
- **Enforced by the background job — so the overlay is now mounted on `cron` too.** The proactive
  purge is Nextcloud's `OCA\Files_Trashbin` `ExpireTrash` job, which runs in the **cron** container.
  The overlay was previously bind-mounted only into `app`; without also mounting it on `cron` the
  scheduled expiry would never see the setting and the ceiling would silently never apply. This
  mirrors how the SMTP block is already duplicated onto `cron` — background jobs need the config the
  app has.
- **File versions deliberately untouched.** `versions_retention_obligation` stays unset (`auto`) —
  version history keeps no time ceiling; only the trash bin is bounded.

## Consequences

- Trash ≈ a rolling 180 days per user. Kopia GFS still holds purged items for their snapshot window —
  "expired from the trash bin" is not "erased from backups".
- The lifecycle promise is now written down: a deleted file is restorable from the trash for 180
  days, then permanently removed; edited-file version history is not time-bounded.
- **Dormant for months.** Nextcloud went live 2026-06-14 (~6 weeks ago), so nothing in trash is
  anywhere near 180 days old; the first purges land no earlier than ~December 2026. The ceiling
  arrives before it is ever needed.
- Runtime-only landing: not an image input, so no rebuild. The compose change recreates the `cron`
  container (a brief blip); the merged config is re-read on the next cron tick.

## Alternatives considered

- **`occ config:system:set trashbin_retention_obligation`** — rejected: writes into `config.php`
  imperatively and drifts from git; the overlay is the declarative path.
- **Hard `'180, 180'`** (keep a full 180 days, never evict early) — rejected: drops the
  space-pressure safety valve, so trash younger than 180 days could fill the NFS under load.
- **Also bounding file versions** — rejected for now: not requested; version history is deliberately
  kept unbounded in time. A second overlay line adds it later if wanted.
- **Do nothing (stock `auto`)** — rejected: no written retention promise, and eviction happens only
  under space pressure rather than on a predictable clock.
