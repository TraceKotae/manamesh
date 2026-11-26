# app/status — status.manamesh.org (ADR-0033, Increment 4)

The estate health **dashboard**'s doorman. A **lane-1 nspawn container** on msa2 since
2026-08-30 (ADR-0080, [[service-shape-migrate-status]]; a docker pod — sidecar + nginx — before
that): nginx terminates the `*.manamesh.org` wildcard and passes everything through to
[Gatus](../../control/watchpi/) on the watch-tower — its pod on wallbee, on the retired watchpi's
mesh identity — so the page is browser-trusted and mesh-gated like every other service, even
though the engine lives off-msa2 (the watch-tower is the outside observer, ADR-0033).

## Shape

One container, one netns, three units — `container.nix` is the whole definition:

- **`nginx`** — `:443` terminates the wildcard (bind-mounted read-only from msa2's ACME store,
  read by a non-root inner nginx via the acme `group = "nginx"` pattern) and proxies `/` to
  `http://100.94.182.150:8080` (the watch-tower's stable mesh IP; no DNS record — a control node), with
  the websocket upgrade Gatus's auto-refreshing page rides, a 120 s read timeout, the five
  headers of the pod era and the **frame-ancestors** CSP that lets the hub's `status.html`
  frame this page for the wall (without it the wall's status tile is a one-way door — the kiosk
  has no back button). `:80` redirects. The door is open on `wt0` only.
- **`netbird-status`** — the mesh peer `status`, the SAME identity the pod carried (seeded once
  from the pod's `nb-state` volume at the migration), so the mesh IP `100.94.179.6`, the
  A-record and the container's seat on `srv_acc_gatus_tcp` never moved.
- **`systemd-resolved`** — nspawn's host-resolv.conf gotcha, and what netbird's DNS wants.

`checks.status-invariants` (flake.nix) pins what must not drift: the pod retired with its setup
key, the Pi upstream, the frame-ancestors CSP, the websocket upgrade, the wildcard read-only,
the door on `wt0` only, the NAT member, the cert reload reaching the container.

## Why a proxy (not the watch-tower serving it directly)

Gatus serves its dashboard on `:8080` plain-HTTP over the mesh. The watch-tower does not hold the
`*.manamesh.org` wildcard cert, so this container terminates TLS on msa2 and proxies to it
(`scar_status → frd_me_watchpi:8080` via `srv_acc_gatus_tcp`). The page is **down during
an msa2 outage** — acceptable, because that is exactly when the email/ntfy alert is doing its
job; you don't need a dashboard to learn msa2 is down when your inbox already told you.

## Access

`acc_status` (Daniel's devices only — the ops audience, posture-floored) → `scar_status:443`:
nixmain, nixsurfer (ADR-0089), the phone, and since 2026-08-30 **the wall** (`wallbee` since 2026-11-11, `wallpi` before) — the hub's `status.html`
frames this page for the kiosk (the app/games pairing), and the frame could only load once the
wall was a member; the `frame-ancestors` header was the other half. Browser:
**`https://status.manamesh.org`**. **Every workstation watcher that reads Gatus does so
through this front door** — `https://status.manamesh.org/api/v1/…`, served from msa2, so it is
down while msa2 is. The watch-tower's own `:8080` admits the hosts and four pods (status, kestra,
hub, meshcanary — `srv_acc_gatus_tcp` in `netbird/policies.tf`) and no workstation, and a path
the mesh does not allow times out instead of refusing: a watcher that polls it reads "keep
waiting" forever.

## Signal

**No Gatus row of its own, by decision** (Daniel, 2026-08-30 — the reasoning is in the task's
Log): this page *is* the window onto Gatus. When Gatus is down a row could not fire; when msa2
is down `hosts_msa2` and every msa2 row are already red; and the doorman broken with Gatus fine
is what the lane-1 inner-unit sweep catches — a failed inner `nginx` or `netbird-status` reds
`hosts_msa2` with `status-inner-N-failed`, a signal the pod never had. Told apart with no row:
alerts still arriving and a fresh estate card on the wall mean Gatus is alive and the doorman is
the fault. Known limit, shared by every container: the sweep sees a unit that STAYS failed, not
one restarting forever.

## Data & backup

Stateless (a pure reverse-proxy) — **backup-EXEMPT** (onboarding §10; the whisper/livekit
precedent). Gatus's own history lives in its `gatus-data` volume on wallbee
(`/data/gatus.sqlite`, the config's `storage`), and this door shows part of it, at Gatus's
defaults: `/api/v1/endpoints/statuses` carries each row's last 100 results and none of its
state changes — about 3⅓ hours of a two-minute probe — while a row's own
`/api/v1/endpoints/<key>/statuses` adds its last 50 state changes (`events`), days to weeks on
a quiet row: what a look back at red episodes reads.

## Versions

nginx is nixpkgs' at the flake pin and moves with the press — no image, no digest. The
`nginx:alpine` seat and the netbird sidecar seat left the roster with the pod.

## Ops (from msa2)

```
systemctl -M status list-units --state=failed   # what hosts_msa2 reads
journalctl -M status -u nginx -n 20              # the doorman's own log
systemctl -M status reload nginx                 # what the cert path unit runs on renewal
```

If the identity is ever lost (`/var/lib/nixos-containers/status/var/lib/netbird-status/config.json`),
the fallback is a fresh enrolment: taint the one-off key in `netbird/setup-keys.tf`, apply, hand
the container the new key once via `services.netbird.clients.status.login.setupKeyFile`. The
A-record follows the new peer via tofu, and `scar_status` membership comes from the key's
auto_groups, so `srv_acc_gatus_tcp` follows too.
