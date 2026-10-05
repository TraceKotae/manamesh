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
- **Signing in** is through Authentik: *Sign in with manamesh* on SilverBullet's sign-in page, then the
  Authentik password and phone code at `auth.manamesh.org` ([[silverbullet-sso]]). SilverBullet's server
  checks the sign-in there itself — the pod's one way out onto the mesh is Authentik's people's door,
  `auth.manamesh.org:443` (`srv_acc_authentik` in `netbird/groups.tf`). Nothing but the sign-in page and
  `/.ping` answers without a sign-in. The local administrator `admin` stays, for recovery and for the
  accounts check; its password is `silverbullet_admin_password` in `app/silverbullet/secrets.yaml` and is
  handed to nobody.
- **A new person** is four entries in one MR (`new-user-onboarding.md` §5): an Authentik account, their name
  in Authentik's `silverbullet` group, their devices in `acc_silverbullet`, and their account in
  `hosts/msa2/silverbullet-users.nix`. Anyone with write access runs code in every other member's browser
  (SilverBullet's Space Lua) and can make the server fetch any address it reaches, so write access is an
  access decision, not a convenience.

## Accounts

**Every account is declared in `hosts/msa2/silverbullet-users.nix`** — the estate's users contract. The
`silverbullet-users` unit signs in as `admin` at every switch that changes it, at boot and hourly; creates a
declared account that is missing; turns accounts off and on from `enabled`; makes the space's members exactly
the declared, enabled accounts, each a writer — and **fails when an account exists that no entry declares**,
one made in the Dashboard included, when anyone but `admin` is an administrator or has a password, or when an
account holds an API token. A failed run turns `hosts_msa2` red.

- A declared account signs in through Authentik only, and its **first sign-in binds it for good** to the
  Authentik account whose address it expects. SilverBullet compares the part before the @ exactly, so the
  address is written as in `50-accounts.yaml`. A binding cannot be changed: delete the account in the
  Dashboard and let the next run create it again.
- **Someone leaves:** `enabled = false` here, and `is_active: false` at Authentik. Turning them off here ends
  their SilverBullet sessions (seven days otherwise) and takes them out of the space; turning them off at
  Authentik alone does not end a session SilverBullet already gave them.
- **The sign-on itself** is written by the pod's setup seat into `authentication.json` at every start — the
  issuer, a fixed provider id and the client secret (`app/silverbullet/secrets-oidc.yaml`). SilverBullet reads
  the client secret from that file alone and never shows it back, not even to `admin`. A change made in the
  Dashboard's *Authentication* page lasts until the pod's next start. The check reds when the active provider
  is not the declared one.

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
  **refuses** unless the folder is multi-space, has users, and still names that primary URL, the client
  secret is present, and git-lfs runs (§Git LFS) — then the server does not start and
  `manamesh-pod-silverbullet.service` fails. Then it
  writes `authentication.json`, the sign-on through Authentik (§Accounts). SilverBullet never starts on an empty folder, whose
  setup page would take the first visitor as its administrator.
- **SilverBullet** listens on `127.0.0.1:3000` only, as uid 1700, read-only root, no capabilities.
- **nginx** terminates TLS, always sets `X-Forwarded-Proto` (the server believes it from anyone, so
  nobody else may reach the server), hides `X-Space-Path`, refuses `/.setup` and any `/.proxy` fetch
  that would go out as plain http (a raw IP or `localhost` — it reaches the pod's own loopback, behind nginx's
  back; msa2's own ports are closed to every container, ADR-0068 #3), streams the live updates
  on `/.events` unbuffered, and caps uploads at 100 MiB.
- The image is the **slim** variant: the browser app is the same, without the experimental Runtime API
  and its Chromium.

## Git LFS

A space can be synced with a git repository, and the estate's vault repos keep their PDFs and images in
Git LFS. So that such a space holds the files themselves and commits them as LFS pointers, the server
has **git-lfs**. No space uses it yet: Notes has no remote and no `.gitattributes`, and git calls
git-lfs only for a file `.gitattributes` routes to it. The Research space will be the first
([[research-silverbullet]]).

- **Where it comes from.** The vendor's image has git and no git-lfs, and the image is not changed.
  git-lfs is one statically linked file from the nix store (`git-lfs.nix`), bound read-only into the
  setup and server seats at `/usr/local/bin/git-lfs`. Why a bound file and not a layer on the image is
  that file's header and ADR-0091's 2026-10-04 amendment.
- **How it is switched on.** Four `GIT_CONFIG_*` settings in the server seat's environment
  (`compose.yaml`) — the ones `git lfs install` would write, which it cannot here: the root is read-only.
  With them SilverBullet's own commits store a routed file as a pointer; without them the same file is
  committed raw and nothing fails.
- **The hooks an LFS push needs** are per repo, and nothing here installs them: git-lfs writes its four
  hooks into a repo itself the first time its filter runs there. Measured in a rig on 2026-10-04 — after
  SilverBullet's first commit of a routed file, the space's repo had `pre-push`, `post-checkout`,
  `post-commit` and `post-merge`. Notes has none.
- **Check it:** `docker logs silverbullet-setup` ends with the git-lfs version that answered at this
  start; `docker exec silverbullet-app git lfs version` and
  `docker exec silverbullet-app git config --show-origin --get filter.lfs.process` (the origin reads
  `command line:`, git's word for a setting from its environment).

## GitLab

A space that is synced with a vault's twin repo ([[research-silverbullet]]) is pushed by SilverBullet's
own server, so the server has an account on msa2's GitLab: **`silverbullet`**, a bot nobody signs in as,
declared in `hosts/msa2/gitlab-users.nix`. It is Maintainer on the twin repos listed in
`app/silverbullet-sync/vaults.nix` — `campaigns/research-de-sb` today — and on nothing else: it can push
a twin and has no access to a vault's own repo (ADR-0091, decision 9).

No space uses it yet, and the pod cannot reach GitLab yet: the route there and the account's token are
the next steps of [[silverbullet-gitlab-route]].

## Failure signals

- **Gatus** `services_silverbullet` probes `/.ping` through nginx every two minutes — 200 with the body
  `OK` — and pages by email and ntfy.
- **docker's health mark** on `silverbullet-app` (the image's own check) turns `hosts_msa2` red
  (ADR-0033), as does a crash loop.
- **The accounts check** (`silverbullet-users`, and its hourly twin) failing turns `hosts_msa2` red
  (`1-failed-units`); its verdicts are in `journalctl -u silverbullet-users -u silverbullet-users-hourly`.
  The forge gate fires its verdicts on seeded inputs every pipeline (`--self-test`). A pod that does not
  answer within three minutes is a `DEFER` line, and the next run tries again.
- **A refusing setup seat** fails `manamesh-pod-silverbullet.service` (`1-failed-units` on `hosts_msa2`); its reason is
  the last line of `docker logs silverbullet-setup`. A git-lfs that does not run is one of its reasons, so it
  keeps Notes down too — chosen over a server that stays green while a space's history stops. Measured in a
  rig on 2026-10-04, with the settings set and no git-lfs to run: the server answers `/.ping` and its health
  check as before and skips every auto-commit in a space that routes a file to LFS, the pages' too, with
  one line in its log — `WARN … History auto-commit skipped: …`.
- **The gate** holds Git LFS before a change lands: `checks.silverbullet-git-lfs` takes the file msa2's unit
  binds and the settings from `compose.yaml`, commits through them, and fails when a seat does not bind the
  file, when the settings are missing or decide nothing, or when the file is not static (`git-lfs-check.nix`).

## Trying the image without docker

The seats can be tried on a workstation that has nix and no docker — how git-lfs was proven before it
landed. The recipe's output is the vendor's image as a docker archive: build it with the flake's plain
package set (never a host's system on nixsurfer), unpack its layers into one folder in the order its
`manifest.json` lists them, and run that folder under bubblewrap the way the seats run:

```sh
bwrap --bind rootfs / --dev /dev --proc /proc --tmpfs /tmp --bind data /data \
  --ro-bind /nix/store/…-git-lfs-…/bin/git-lfs /usr/local/bin/git-lfs \
  --remount-ro / --unshare-user --uid 1700 --gid 1700 --unshare-net --clearenv \
  --setenv HOME / --setenv PATH /usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  /bin/sh
```

The server runs there too, on the sandbox's own loopback: `/silverbullet setup /data --admin … --space …
--at /`, then `/silverbullet /data`. A file dropped into a space's folder is committed about half a minute
later as `External`. It is not docker: the bind into a read-only container and the seats' hardening were
proven in a throwaway container on msa2, from the pod's own image with `--network none`.

## Backup and restore

`/var/lib/silverbullet` — users, sessions, the space and its history — is one Kopia source, backed up at
03:52 UTC with the pod stopped (`modules/backup-jobs.nix`). Browsers keep their offline copy and sync
when the pod is back. Restore: stop the pod, restore the source, start the pod.

## Image and updates

`app/silverbullet/image.nix` tracks `*.*.*-slim`, so the press takes every release. A new release that
changes the data folder's shape under the setup seat's checks stops the pod rather than starting it on
something it does not recognise.

git-lfs is not in the image and has no pin: `git-lfs.nix` builds it from the package set, so it moves
with nixpkgs on every press. It is not in cache.nixos.org as a static file, so the gate and msa2 compile
it when the package set moves git-lfs or Go — about a minute.
