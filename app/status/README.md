# app/status — status.manamesh.org (ADR-0033, Increment 4)

The estate health **dashboard**. A thin H2S pod (sidecar + nginx, no app) on msa2 that
reverse-proxies to [Gatus](../../control/watchpi/) on the Pi, so the page is browser-trusted and
mesh-gated like every other service — even though the engine lives off-msa2 (the Pi is the
outside observer, ADR-0033).

## Why a proxy pod (not the Pi serving it directly)
Gatus on the Pi serves its dashboard on `:8080` plain-HTTP over the mesh. The Pi can't easily
hold the `*.manamesh.org` wildcard cert, so this pod terminates TLS on msa2 and proxies to
`http://100.94.182.150:8080` (the Pi's stable mesh IP; `scar_status → frd_me_rpi5:8080` via
`srv_acc_gatus_tcp`). The page is **down during an msa2 outage** — acceptable, because that is
exactly when the email/ntfy alert is doing its job; you don't need a dashboard to learn msa2 is
down when your inbox already told you.

## Access
`acc_status` (Daniel's devices only — the ops audience, posture-floored) → `scar_status:443`.
Browser: **`https://status.manamesh.org`**.

## Data & backup
Stateless (a pure reverse-proxy) — **backup-EXEMPT** (onboarding §10; the whisper/livekit
precedent). Gatus's own history lives in its `gatus-data` Podman volume on the Pi.

## Images
`nginx:alpine`, digest-pinned in compose — manual bumps until the one-press update job
lands (ADR-0073). The **netbird sidecar is no longer pinned here**: since 2026-08-28 it is
one shared `pullImage` recipe for the whole fleet (`modules/netbird-sidecar-image.nix`,
[[netbird-sidecar-drv]]), docker-loaded from the store by the pod unit.
