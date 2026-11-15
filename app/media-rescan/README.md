---
see-also: [jellyfin]
adr: [0064]
---

# app/media-rescan — keeping Jellyfin's library current (ADR-0064)

Jellyfin only shows what it has scanned, and its real-time monitor uses **inotify, which does not fire
for NFS writes**. This is the compensator: a **doorbell** (the writers ring when they change the tree)
plus a **daily backstop** (a full reconcile that catches everything nothing rang for). It replaces the
`ytqueue-jellyfin-rescan` timer, which walked all of `/tank/media` over NFS every 5 minutes and was
structurally blind to deletions.

There is **one rescan job**. Jellyfin's `/Library/Refresh` is a full-library reconcile, so every
trigger runs the same flow and a ring carries no payload worth reading.

| Piece | Where |
|---|---|
| The rescan job (+ daily 07:20 Berlin backstop, heartbeat, Matrix alarm) | `app/kestra-flows/media-rescan.yaml` |
| The doorbell (webhook trigger → `wait: false` subflow) | `app/kestra-flows/media-rescan-hook.yaml` |
| Ringer 1 — Nextcloud webhook rows (declarative) | `hosts/msa2/nextcloud-webhooks.nix` |
| Ringer 1's prerequisite — the mesh-delivery patch | `app/nextcloud/hooks/before-starting/` |
| Ringer 2 — YTPTube notification target (**in-app, not declarative**) | this file, below |
| Secrets (webhook key + a dedicated Jellyfin API key) | `secrets.yaml` → `hosts/msa2/services.nix` |
| Dead-man's switch (`services_media-rescan`, 28h) | `control/watchpi/gatus/config.yaml` |

This doorbell keeps **Jellyfin** current. Nextcloud's own index of the Media storage has a ring of its
own on msa2, `nextcloud-ring-media`, which watches the folders the writers land in
(ADR-0094; `app/nextcloud/README.md`, *Files written behind Nextcloud's back*).

**Who rings, and who cannot:** Nextcloud (uploads to the "Media" external storage) and YTPTube
(downloads) both ring. **Direct host writes do not** — tts audiobooks, hand-dropped files, anything
written straight to `/tank/media`. Neither does a restore-from-trash (Nextcloud 34 ships no
webhook-compatible node Restored event). The daily backstop is what covers all of those; that is its
whole job, so do not "optimise" it away.

## Wiring YTPTube's ringer (one-time, after the flow is live)

**Done 2026-08-02** — target id 1, `media-rescan doorbell`, enabled. Verified ringing: kestra-nginx
logged `POST …/media-rescan-hook/<KEY> 200` from `100.94.40.213` with UA `YTPTube/v2.6.3`. The recipe
is kept because it is also the **rotation** procedure (below) and the rebuild path if `/config` is
ever lost — YTPTube's config is not declarative (ADR-0042), so nothing recreates this for you.

The container has **no curl/wget** (python image) — use the UI, or in-pod python:

```sh
# on msa2. ⭐ `export` + a BARE `-e KEY`: docker then reads the value from THIS process's
# environment, so the key never appears in msa2's process list. `-e KEY="$KEY"` would put it
# straight into docker's argv for anyone running `ps` — the gitlab-users.nix precedent.
export KEY=$(base64 -d < /run/secrets/media_webhook_key)
docker exec -i -e KEY ytqueue-app python3 - <<'PY'
import json, os, urllib.request
body = {
    "name": "media-rescan doorbell",
    # values are the lowercase Events strings, NOT the SCREAMING_CASE attribute names
    "on": ["item_completed", "item_deleted", "item_moved"],
    "enabled": True,
    "request": {
        "type": "json",
        "method": "POST",
        "url": "https://kestra.manamesh.org/api/v1/executions/webhook/manamesh/media-rescan-hook/" + os.environ["KEY"],
        "headers": [],
    },
}
req = urllib.request.Request(
    "http://127.0.0.1:8081/api/notifications/",      # ⭐ the trailing slash is required
    data=json.dumps(body).encode(), method="POST",
    headers={"Content-Type": "application/json"},
)
print(urllib.request.urlopen(req, timeout=15).status)
PY
```

Verify (safe — redacts the key):

```sh
docker exec ytqueue-app python3 -c "
import urllib.request, json, re
d = json.load(urllib.request.urlopen('http://127.0.0.1:8081/api/notifications/', timeout=10))
for i in d['items']:
    print(i['id'], i['name'], i['on'], re.sub(r'/[^/]+$', '/<KEY>', i['request']['url']))"
```

⭐ Schema checked against **v2.6.3**: `{name, on[], enabled, presets[], request{type, method, url,
headers[], data_key}}`, routes `GET|POST /api/notifications/` and `GET|PUT|PATCH|DELETE
/api/notifications/{id}`. It has moved before (v2.5.8 returned a bare array where v2.6.3 returns
`{items, pagination}`), so re-read `app/features/notifications/schemas.py` in the container after a
major bump rather than trusting this snippet.

## Verify the whole path

```sh
# 1. the Nextcloud rows exist (4). ⭐ NEVER `occ webhook_listeners:list` — it prints the key.
systemctl status nextcloud-webhooks        # "converged: … created/updated/unchanged"

# 2. the patch that lets those rows reach the mesh is in the running image
docker logs nextcloud-app 2>&1 | grep adr0064        # "applied" or "already applied"

# 3. ring it for real: upload into Media, wait <=5 min (NC delivers via cron), then
#    an execution appears under manamesh/media-rescan-hook -> media-rescan
docker exec kestra-app curl -sS --resolve jellyfin.manamesh.org:443:100.94.209.4 \
  https://jellyfin.manamesh.org/health                # Healthy

# 4. the old poll is really gone
systemctl list-timers | grep rescan                   # expect nothing
```

## Key rotation

The webhook key is **one sops value with three consumers**: the Kestra trigger declares it, the
Nextcloud reconciler builds its rows' URL from it, and YTPTube's target embeds it. Rotating:

1. `nix develop --command sops app/media-rescan/secrets.yaml` — replace `media_webhook_key`.
2. Merge + let the deploy land. The kestra pod picks up the new trigger key on its bounce.
3. **`systemctl start nextcloud-webhooks` on msa2 by hand.** The `nextcloud-hooks.env` template
   deliberately carries no `restartUnits` (the `gitlab-hooks.env` precedent — it would re-run the
   reconciler on every unrelated switch), so nothing re-runs it automatically. It matches its rows by
   URL **prefix**, so it *updates* them in place rather than leaving stale duplicates.
4. Re-run the YTPTube snippet above with the new key (`PATCH /api/notifications/{id}` also works).

Until steps 3–4 are done, those ringers POST a dead key and Kestra 404s them — the daily backstop
keeps the library correct meanwhile, and the heartbeat stays green, so **nothing will alarm**. Do not
leave a rotation half-finished.

## Traps

- ⭐⭐ **Never put `conditions:` on the doorbell's webhook trigger.** Kestra answers a non-matching
  webhook event with **409, not the documented 204** (measured on v1.3.29), which a sender's
  failure-tracking reads as a dead endpoint and may disable. Filter in tasks, never in the trigger.
- ⭐⭐ **Never log a webhook URL** — the key is *in the path*. That includes
  `occ webhook_listeners:list`, which prints the `uri` column straight into the journal.
- ⭐ **The Nextcloud path is `<=5 min`, not instant**, and that is by design: `webhook_listeners`
  delivers via background jobs, and the cron container runs `php cron.php` every 5 minutes. ytqueue's
  ring is immediate.
- ⭐ **A failed delivery is not retried** (Nextcloud's `QueuedJob` drops the job after `run()`), so a
  delivery lost during a pod bounce is lost. The backstop is the answer; do not add retry pressure to
  the ringers.
- ⭐ **A drifted patch pages as Gatus `services_nextcloud-webhook-patch`** (email + ntfy), with the
  hook's own failure text in the alert. Nextcloud stays UP — the hook is non-fatal — and the daily
  backstop keeps the library correct, so this is "the doorbell is dead", not an outage. Confirm with
  `docker logs nextcloud-app | grep adr0064` (expect `applied` / `already applied`), then fix the
  anchor in `app/nextcloud/hooks/`, rebuild, merge the pin. See `app/nextcloud/README.md`
  §The webhook mesh-delivery hook.
- ⭐ That tile is pushed **only** by the `nextcloud-webhooks` reconciler, which runs on a switch and
  on any `app/nextcloud/compose.yaml` change (its `restartTriggers`) — i.e. exactly when an image
  bump could break the patch. It stays silent when the image simply predates the hook, so an
  ordinary rollout never cries wolf.
- ⭐ **The reconciler skips (exit 0) while the running image lacks the patch.** That is expected right
  after a hook change merges, until the rebuilt image's digest bump lands and the pod restarts.
