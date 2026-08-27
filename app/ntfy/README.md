# app/ntfy — self-hosted push notifications (ADR-0033, Phase 9 observability)

The estate's **push channel** for alerts. [Gatus](../../control/watchpi/) on the Pi POSTs alerts
to a topic here; Daniel's devices subscribe with the ntfy app. Email (Mailgun, sent by the Pi)
is the independent companion channel that survives msa2 being down — ntfy is the nicer push for
the common case (see ADR-0033).

## Shape (H2S — the hello/n8n pattern)
`sidecar + ntfy + nginx`, one shared netns (ADR-0003). ntfy binds `127.0.0.1:2586`; nginx
terminates the `*.manamesh.org` wildcard on `wt0:443` and reverse-proxies it (ADR-0006/0012).
`ntfy.manamesh.org` resolves split-horizon for `acc_ntfy` (ADR-0005).

## Access — the mesh is the only gate
There is **no app-level auth** (`auth-default-access: read-write`). The `acc_ntfy` NetBird
policy (`acc_ntfy → scar_ntfy:443`, posture-floored) is the sole boundary — the whisper /
static-site precedent (ADR-0004/0013). `acc_ntfy` is **Daniel's devices only** (`nixmain`,
`daniel-pixel6`) plus the Pi publisher (which reaches `:443` via `srv_acc_monitor`,
Increment 2). Friends are never added here — it is Daniel's ops channel. If that ever
changes, the empty `user.db` makes per-topic auth a purely additive tightening.

## Subscribing (Daniel, Android) — LIVE since 2026-06-18
ntfy Android app → add server `https://ntfy.manamesh.org` (over the mesh) → subscribe to topic
`manamesh-alerts`, **no login** (mesh-gated). Instant delivery is direct from this server (Android
foreground service); **no `upstream-base-url`** is set, so nothing leaves to ntfy.sh. (An iOS
subscriber would need the upstream relay — add it then.) **First live subscriber set up + proven
2026-06-18** via the stop-a-pod drill — both the *down* alert and the *resolved* push landed on the
Pixel 6. Push works only while NetBird is up (the server is mesh-only); **email is the backup**.

## Data & backup
State on msa2 NVMe at `/var/lib/ntfy` (`cache.db` + an empty `user.db`). The cache is a
**rolling 12h buffer** of recently-published messages (delivery retry / brief history).
This pod was backup-EXEMPT until 2026-08-18: the one-press design round
([[update-one-press]] point 5.3, Daniel's call) gave it a Kopia job
(`modules/backup-jobs.nix`, 03:24 UTC) — not because the buffer is precious, but because
the press's backup window stops every pod and needs a unit that captures ntfy then
**restarts it first**, so pages flow for the rest of the run. The nightly slot rides along
(seconds, tiny tree).

## Image
`binwiederhier/ntfy` (upstream, digest-pinned — manual bumps until the one-press update job
lands, ADR-0073; not pipeline-built, so no `DOCKER_CONFIG`),
pinned by digest in `compose.yaml`.

<!-- graph:begin -->
## Estate graph

- Consumed by: [gitlab](../gitlab/README.md), [kestra](../kestra/README.md), [obsidianai](../obsidianai/README.md)
<!-- graph:end -->
