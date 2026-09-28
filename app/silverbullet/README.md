---
consumes: [authentik]
adr: [0091]
---

# app/silverbullet — SilverBullet, Markdown pages written together (mesh-only)

**SilverBullet** is where Daniel writes together with others: plain Markdown pages that several people
edit in the browser, on a phone too, and offline once the page is installed as an app. It runs at
`https://silverbullet.manamesh.org`, reachable only over the mesh
([ADR-0091](../../docs/adr/0091-silverbullet-pages-written-together.md)). Daniel's own notes stay in
Obsidian.

## Who can reach it, and who can sign in

- **Reaching the page** is `acc_silverbullet` in `netbird/groups.tf` — Daniel's four devices for now.
- **Signing in** is SilverBullet's own login: nothing but the sign-in page and `/.ping` answers without
  one. The one account today is the local administrator `admin`, for recovery and scripted checks; its
  password is `silverbullet_admin_password` in `app/silverbullet/secrets.yaml` and is handed to nobody.
  People will sign in through Authentik ([[silverbullet-sso]]); for that, the pod's one way out onto the mesh
  is Authentik's people's door, `auth.manamesh.org:443` (`srv_acc_authentik` in `netbird/groups.tf`), where
  SilverBullet's server checks a sign-in.
- **A new person** is a member of `acc_silverbullet` and an account, in the same MR. Anyone with write
  access runs code in every other member's browser (SilverBullet's Space Lua) and can make the server
  fetch any address it reaches, so write access is an access decision, not a convenience.

## The space

One space, `Notes`, at `/`. Visitors without an account get nothing, no shell commands run, and every
change is committed to the space's own git history a short while after editing stops, under the editing
account's name (`/var/lib/silverbullet/spaces/<id>/.git`). Earlier versions of a page are in the app's
*Revisions*. Accounts, spaces and access are set in the Dashboard at `/.dashboard`, as `admin`, and kept
in the data folder's JSON files — which the server reads at start and overwrites on the next change, so
a hand edit happens only with the pod stopped.

## Shape

One pod on the Manyfold mold: the NetBird sidecar (peer `silverbullet`), a **setup** seat, SilverBullet,
and nginx on :443.

- **setup** runs before the server on every start. On an empty data folder it creates `admin` and the
  space, and writes the primary URL `https://silverbullet.manamesh.org` into `server.json` (the address
  sign-ins go through — required for single sign-on) with the Runtime API off. On every start it
  **refuses** unless the folder is multi-space, has users, and still names that primary URL — then the
  server does not start and `manamesh-pod-silverbullet.service` fails. SilverBullet never starts on an empty folder, whose
  setup page would take the first visitor as its administrator.
- **SilverBullet** listens on `127.0.0.1:3000` only, as uid 1700, read-only root, no capabilities.
- **nginx** terminates TLS, always sets `X-Forwarded-Proto` (the server believes it from anyone, so
  nobody else may reach the server), hides `X-Space-Path`, refuses `/.setup` and any `/.proxy` fetch
  that would go out as plain http (a raw IP or `localhost` — it reaches msa2's own ports), streams the live updates
  on `/.events` unbuffered, and caps uploads at 100 MiB.
- The image is the **slim** variant: the browser app is the same, without the experimental Runtime API
  and its Chromium.

## Failure signals

- **Gatus** `services_silverbullet` probes `/.ping` through nginx every two minutes — 200 with the body
  `OK` — and pages by email and ntfy.
- **docker's health mark** on `silverbullet-app` (the image's own check) turns `hosts_msa2` red
  (ADR-0033), as does a crash loop.
- **A refusing setup seat** fails `manamesh-pod-silverbullet.service` (`1-failed-units` on `hosts_msa2`); its reason is
  the last line of `docker logs silverbullet-setup`.

## Backup and restore

`/var/lib/silverbullet` — users, sessions, the space and its history — is one Kopia source, backed up at
03:52 UTC with the pod stopped (`modules/backup-jobs.nix`). Browsers keep their offline copy and sync
when the pod is back. Restore: stop the pod, restore the source, start the pod.

## Image and updates

`app/silverbullet/image.nix` tracks `*.*.*-slim`, so the press takes every release. A new release that
changes the data folder's shape under the setup seat's checks stops the pod rather than starting it on
something it does not recognise.
