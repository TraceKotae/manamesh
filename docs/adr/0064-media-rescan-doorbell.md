# 64. media rescan: a doorbell and a backstop replace the 5-minute NFS poll

- Status: Accepted
- Date: 2026-08-02
- Deciders: Daniel
- Amends: [0042](0042-ytqueue-youtube-portal.md) (retires its rescan follow-up timer), [0040](0040-jellyfin-media-server.md) (how the library learns it changed)

## Context

Jellyfin only shows what it has scanned. Its real-time monitor uses **inotify, which does not fire for
NFS writes**, so ADR-0042 shipped a host-side compensator: `ytqueue-jellyfin-rescan`, a systemd timer
that every **5 minutes** ran `find /tank/media -newer <watermark>` and POSTed `/Library/Refresh` if
anything came back. It worked, and it was the wrong shape for three measured reasons:

- **It walked the whole media tree over NFS 288 times a day** to answer "did anything change?", which
  on almost every tick was "no". The tree only grows.
- **It was structurally blind to deletions.** `find -newer` can only ever see files get *newer*. A
  removed file stayed in Jellyfin's library until something else happened to trigger a scan — which is
  why the ytqueue retention prune carries its own separate `/Library/Refresh` poke to this day.
- **It was a poll standing in for an event**, and the estate had just retired the identical shape
  next door: ADR-0047's edgewalk archive replaced its poll with a GitLab **pipeline webhook** on
  2026-08-01, after the original "a webhook is impossible here" reasoning turned out to be wrong. The
  media tree has the same property — the two writers that matter both *know* when they change it.

The writers are: **Nextcloud** (the "Media" external storage — the easy upload path, ADR-0040),
**YTPTube** (ytqueue downloads, ADR-0042), and **direct host writes** (tts audiobooks, hand-dropped
files) which know nothing about any of this. So a doorbell alone cannot be correct: the third writer
has no bell to ring.

Daniel's framing settled the flow shape up front: *"the webhook can run the same job as the 24h job —
some overhead is fine."* Jellyfin's `/Library/Refresh` is a **full-library reconcile**, so every
trigger can run the identical job and a doorbell ring carries no payload worth reading.

### The blocker this ADR is really about

Nextcloud refuses to make HTTP requests to "local" destinations, and
`OC\Net\IpAddressClassifier::LOCAL_ADDRESS_RANGES` includes **`100.64.0.0/10`** — the CGNAT block the
entire NetBird mesh lives inside. Measured on live NC 34.0.2.1 before anything was built:

```
Webhook(1) call failed: Host "100.94.231.201" (kestra.manamesh.org:80) violates local access rules
  [OCP\Http\Client\LocalServerException]
```

Every delivery to Kestra died *inside the client*, before a packet left the pod. Two guard layers do
this — `Client.php:159` (the `RemoteHostValidator` check) and `DnsPinMiddleware.php:120` (a re-resolve
guard, active because `dns_pinning` defaults true).

**Nextcloud ships no narrow allowlist.** `RemoteHostValidator::isValid` has exactly one escape, the
global `allow_local_remote_servers`; confirmed against the NC 34 admin manual's full parameter list
and the shipped source. This is precisely what ADR-0047 solved on the GitLab side with
`outbound_local_requests_whitelist` — a *per-host* allowlist Nextcloud simply does not have.
(`trusted_domains`, `trusted_proxies` and `trusted_servers` are all **inbound** controls and are
irrelevant to outbound filtering.) The global flag is not an option: it would open every local
address — the LAN, the omada gateway, every sibling pod — to every HTTP client in the instance,
**including the user-triggerable server-side fetches** (calendar subscriptions, link previews) that
are the actual SSRF surface the guard exists for.

## Decision

**Replace the 5-minute poll with a doorbell plus a daily backstop, both running one full-reconcile
Kestra flow — and reach the doorbell from Nextcloud via a narrow, per-request bypass carried in our
own image.**

- **`media-rescan`** (`app/kestra-flows/`) is THE rescan job: POST Jellyfin `/Library/Refresh`
  (3× retry), push the `services_media-rescan` Gatus heartbeat, alarm to the estate Kestra Matrix room
  on failure. `concurrency: limit 1 / CANCEL` collapses a burst of rings into one scan — every run is
  a full reconcile, so the one already running does the burst's work.
- **`media-rescan-hook`** is the doorbell: a webhook trigger keyed by a sops secret, no `conditions:`,
  no `concurrency:`, and a `wait: false` subflow call. It answers **200 to every delivery**.
  ⭐⭐ No `conditions:` **ever** — Kestra answers a non-matching webhook event with **409, not the
  documented 204** (measured on v1.3.29, ADR-0047), which a sender's failure-tracking reads as a dead
  endpoint. Filters belong in tasks.
- **No filter task either**, unlike the edgewalk doorbell: both ringers are already scoped at the
  source to "the media tree changed", so every delivery that arrives is a legitimate reason to scan.
  The payload is a **doorbell, not a data source** — nothing downstream reads it, so a malformed,
  replayed or hostile body can at worst cause an extra scan, never a wrong one.
- **Ringer 1 — Nextcloud**: `webhook_listeners` rows asserted declaratively by
  `hosts/msa2/nextcloud-webhooks.nix`, scoped **server-side** to the media tree by `eventFilter`
  regex, so every other file event in the instance is dropped before a job is queued. Four events:
  `NodeWritten` + `NodeDeleted` (single-node, `event.node.path`) and `NodeRenamed` + `NodeCopied`
  (two-node, `$or` over `event.source.path` / `event.target.path`).
- **Ringer 2 — YTPTube**: a notification target on `ITEM_COMPLETED`/`MOVED`/`DELETED`, configured
  in-app (`app/media-rescan/README.md`) since YTPTube's config is not declarative (ADR-0042).
- **Backstop**: a daily **07:20 Berlin** schedule with `recoverMissedSchedules: LAST` — the
  edgewalk-artifacts setting (ADR-0047, #737) for the same reason. Precisely *because* this is a
  reconciler, a replayed run is worth full value, so a slot missed during a reboot is **owed**, not
  skipped; dropping it would cost a full 24h of cover silently, under the 28h heartbeat. This is what
  covers direct host writes, restore-from-trash, and any lost delivery.
- **The Nextcloud bypass** ships as an entrypoint hook in our existing custom image
  (`app/nextcloud/hooks/before-starting/`), adding `'nextcloud' => ['allow_local_address' => true]` to
  webhook_listeners' one delivery call. Core uses the same per-request option for the same reason
  (`Preview/Imaginary.php`), and it satisfies **both** guard layers. It is narrow because every
  webhook_listeners route is `#[AuthorizedAdminSetting]`: the only reachable URLs are ones the estate
  admin registered — never a payload-chosen or user-supplied destination.
- **Gatus `services_media-rescan`**, a 28h heartbeat sized exactly like `edgewalk-archive` (daily cron
  + DST stretch). One signal covers everything that can go quiet: Kestra down, flow broken or
  unscheduled, Jellyfin unreachable, API key revoked.

The Jellyfin key is a **dedicated** `media-rescan` API key, revocable without touching the prune's
separate key. The webhook key is **one sops value with two consumers** — the flow declares the trigger
with it and the reconciler builds the registered URL from it — so the ends cannot drift.

## Consequences

- **The 5-minute NFS tree walk is gone**, and deletions/renames are now covered as first-class events
  rather than not at all.
- **Nextcloud uploads ring within ≤5 minutes, not instantly.** `webhook_listeners` delivers via
  background jobs, and the cron container runs `php cron.php` every 5 minutes — so the NC path trades
  the old poll's 5-minute worst case for a 5-minute *delivery* worst case. The wins are the removed
  tree walk, deletions, instant ytqueue rings, and daily self-healing. ytqueue's ring is immediate.
- **We now carry a patch to third-party PHP.** It is one line, idempotent, `php -l`-gated, and
  re-applied on every container start (the live tree is the persistent `/var/www/html` bind mount,
  which an upgrade rsync would otherwise revert). If upstream reshapes the call, the hook **logs and
  exits 0** — Nextcloud starts and serves normally — and the `nextcloud-webhooks` reconciler raises
  the alarm instead (below).

  *(Corrected 2026-08-02, same day: this shipped FATAL, on the stated grounds that a failed start
  would roll back to the last-good image. That was wrong on two counts, both verified. First, the
  rollback does not happen — `docker compose up -d` returns once containers are **started**, the app
  container carries `restart: unless-stopped` so a refusing hook merely CRASH-LOOPS, and
  `deployPull.healthCheckCommand` only asserts sshd + netbird + the tank mount, so the deploy reports
  "switched and healthy" throughout. Second, even a real rollback would not help: the entrypoint runs
  its upgrade path **before** `before-starting`, so on a major the database is already migrated and
  re-pinning the old image would put old code against a newer schema. Refusing to start protected
  nothing and cost an outage of the estate's most-used service.)*

- **A drifted hook now pages, by name.** Gatus `services_nextcloud-webhook-patch` (email + ntfy,
  `failure-threshold: 1`, no heartbeat) receives a verdict from the reconciler on every switch and
  every image bump. It distinguishes *"the patched image isn't deployed yet"* (silent — otherwise
  every rollout of this shape would cry wolf) from *"the image ships the hook and the patch is still
  absent"*, which is real drift and carries the hook's own failure text into the alert. Verified by
  simulating all three states against the live instance.
- **The nix side lands one merge before the image does** (the pin-bot opens `pin/nextcloud` only after
  CI rebuilds it). The reconciler therefore **skips registration until it sees the patch marker** in
  the running image, rather than registering rows whose deliveries would all fail. It converges on the
  next switch after the pin merges.
- **`webhook_listeners` does not validate the event class**, so a typo or an upstream removal yields a
  row that silently never fires. The reconciler probes that each declared class is actually shipped
  and fails loudly if not. This is not hypothetical: the first draft of this work carried
  `NodeRestoredEvent`, which **does not exist** in NC 34.
- **Restore-from-trash into Media is not covered by the doorbell** — Nextcloud 34 ships no
  webhook-compatible node Restored event (verified against every `IWebhookCompatibleEvent` in core).
  The daily backstop picks it up.
- **A delivery lost in the seconds after a pod start is lost for good** (NC's `QueuedJob` does not
  retry a failed run). Same answer: the backstop.
- The kestra pod **bounces on this deploy** (compose change), and gains an `extra_hosts` pin for
  Jellyfin — re-pin on Jellyfin re-enrollment, like the existing gitlab/ntfy pins.
- The hub's jobs card picks up the 07:20 schedule automatically via `kestra-stats`.

## Alternatives considered

- **Flip `allow_local_remote_servers`** — rejected, see Context. The one-line global that would have
  made this "just work" is the one change that trades a media convenience for real SSRF exposure to
  the LAN. ADR-0047 faced the same fork on GitLab and took the narrow branch; Nextcloud offers no
  narrow branch, so we built one.
- **Drop the Nextcloud ringer, keep YTPTube + the daily backstop** — the genuine fallback if the patch
  ever becomes unmaintainable. Costs up to 24h latency on the *easy upload path*, which is the path
  most likely to be used by a human waiting to watch the thing they just uploaded.
- **An inotify watcher on nas**, where `/tank/media` is local ZFS and every writer is visible
  (including direct host writes). Strictly the most complete ringer, and rejected only on scope: a new
  always-on service on nas, a new `nas → kestra` mesh grant, and the webhook secret distributed to a
  second host. Worth revisiting if the backstop's daily window ever proves too coarse.
- **A host-side Nextcloud audit-log tailer** ringing the doorbell — avoids patching PHP, but
  `admin_audit` logs every user's activity estate-wide, which is a heavy privacy surface to enable for
  a rescan trigger.
- **Keep the poll but slow it down** — halves the cost of the wrong thing while keeping the blindness
  to deletions.
- **Have the doorbell read the payload and scan only the affected library** — rejected: it would make
  a hostile or malformed body able to cause a *wrong* scan instead of merely an extra one, for a
  saving Jellyfin's own reconcile already makes irrelevant.
