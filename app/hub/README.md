# app/hub — hub.manamesh.org: the wall/desk dashboard (ADR-0062 context)

The estate's home screen, built for the wall-mounted touchscreen (`wallpi`) and equally
usable from any `acc_hub` browser: clock (Berlin — hosts run UTC, humans don't) + Gatus
estate rollup, the **jobs card** (running now on top — pulsing, EMPTY when idle — fed
by the upcoming-timer queue below it; big jobs amber, routine ticks dim, colors over
countdown text), msa2 vitals, estate storage truth (msa2 root · nas tank pool ·
kopia backup pool, the latter cached across the box's sleep), and the Omada network
card. Hand-rolled static page in the ADR-0058 games mold — vanilla JS, no build step,
no upstream, no update lane (`site/` is the whole UI). Job curation (labels + the
big/routine tiers) lives in `site/app.js` on purpose: tweaks ride the ETag
self-reload to the wall, never a host switch; the renderer already understands the
future `kestra_jobs` and `nixci` feeds, so those land collector-side only.

- **No app container, no tokens, no privileges.** Every data card is a host
  file-contract bind-mounted read-only — `/var/lib/hoststats/latest.json` (30 s timer,
  `hosts/msa2/hoststats.nix`, schema `hoststats/v2`; it also relays the other boxes'
  storage truth: `nas_pool` read off the tank NFS mount that nas writes onto, and
  `kopia_box` polled from wt0:8731 with a cached fallback) and
  `/var/lib/omada-stats/latest.json` (2 min timer, `hosts/msa2/omada-stats.nix`,
  `docs/runbook-omada-stats.md`) — plus one nginx reverse-proxy of the Pi's Gatus
  statuses (`/api/estate`, the app/status precedent).
  The `/api/*` surface is an explicit three-route allowlist; auth is the mesh ACL
  (`acc_hub` = Daniel's seats + wallpi, posture-checked). Friends' surface stays
  games.manamesh.org — this one shows operator vitals.
- **Built for an always-on kiosk**: cards grey themselves when their source goes stale
  (each payload carries `collected_at`), an offline banner covers a dead pod/mesh hop,
  and the page self-reloads when index.html's ETag changes — a merged PR reaches the
  wall without anyone touching it.
- **Secrets**: `app/hub/secrets.yaml` — `hub_nb_setup_key` only (the sidecar's one-off
  enrollment key; spent after first use).
- Backup-exempt: fully git-reconstructible (config-only, no state).
