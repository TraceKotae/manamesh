---
consumes: [kestra]
---

# app/ytqueue — YTPTube: a sequential YouTube download-job portal (mesh-only)

A **portal you submit download jobs to.** Submit `{url, folder:<target>, preset}` to the REST API; YTPTube
runs the jobs **one at a time** (yt-dlp engine) and writes each file to `/tank/media/<target>/` for the
already-live **Jellyfin** + **Nextcloud** to consume. ADR-0042.

H2S pod (the vaultwarden/jellyfin shape: sidecar + app + nginx) **+ a 4th internal container** (the bgutil
POT provider). Only `nginx` is inbound on `wt0:443` (`acc_ytqueue -> :443`); the app binds `127.0.0.1:8081`
in the shared netns; bgutil binds `127.0.0.1:4416`. No DB container — YTPTube's state is SQLite under
`/config`.

## The concept — output-decoupled
The portal's contract is *"take a job, run it, write the file to the configured sink."* `/tank/media` is
today's sink; **Jellyfin and Nextcloud are downstream consumers** of that tree, not part of the portal.
- **Sequential (`YTP_MAX_WORKERS=1`)**.
- **`target` is a per-job field** — `{url, folder:<target>, preset}`. The browser extension submits it today;
  a future Kestra flow (ADR-0041) POSTs the *same* job to the *same* API — the portal never knows which.

## Storage
- **Config** — msa2 NVMe at `/var/lib/ytqueue/config` (`/config`): SQLite job history + presets + the
  auto-updated yt-dlp binary. Owned `33:33` (the app runs as `33:33`). **Not** backed up (re-creatable — see
  *Backups*).
- **Downloads** — the NAS `tank/media` dataset, bind-mounted **read-write** at `/media`
  (`YTP_DOWNLOAD_PATH=/media`); files land in `<target>/` subfolders. A **subtree of the existing media
  library** (not a new dataset): `tank/media/Youtube/`. `tank/media` is
  `33:33 2775` (setgid), so YTPTube (running `33:33`) lands files group-uniform with the rest of the library —
  Jellyfin reads them `:ro`, Nextcloud reads/writes as uid 33. **Not** Kopia-backed (mirror-protected +
  re-acquirable, the jellyfin precedent).
- **Temp** — `YTP_TEMP_PATH=/media/.ytptube-tmp`, the **same filesystem** as the final tree, so completion is
  an atomic rename (no cross-fs copy of a multi-GB file). Hidden (`.`-prefixed); the prune + Jellyfin
  libraries ignore it.

**Mixed Nextcloud view is intentional** — because the youtube subtree sits *under* `tank/media`, Nextcloud's
"Media" external storage shows it too, so downloads are reachable for desktop sync + the mobile NC app. To
*keep* a clip past its retention, move it out of `Youtube/` into a permanent target.

## The target registry (the contract)
The single source of truth for *where a job lands, which Jellyfin library shows it, and how long it lives*.
The submission (`folder` + `preset`) and the age-prune (the transient targets + their retention) both derive
from it:

| target | subfolder (`folder`) | retention | Jellyfin library | preset |
|---|---|---|---|---|
| `Youtube` | `Youtube/` | age 60d (transient, ctime) | "Youtube" | `pipeline` — its folder, so the default target |

One target. The `Movies` row was dropped (Daniel, 2026-11-25): Jellyfin never had a library for it, so
a job sent there was as invisible as one in the root. `music-videos` is deferred until wanted (a one-row
add + a Jellyfin library + a preset). The **age-prune**
is a defensively-scoped `systemd` timer (`hosts/msa2/services.nix`, daily) whose allowlist IS the transient
rows of this table — see *Retention & prune* below.

### Retention & prune
`ytqueue-prune.timer` (daily, `hosts/msa2/services.nix`) evicts files older than each transient target's
retention — **Youtube = 60d**. Notes:
- **By ctime, not mtime.** yt-dlp's default `--mtime` can backdate a file's mtime to the video's *upload* date
  (the format string's single-stream fallbacks), which would evict a freshly-downloaded old video at once.
  `ctime` is the moment the file landed on disk, so retention always means "keep N days **after download**."
  A file moved into `Youtube/` later, by `ytqueue-automove` or by hand, counts from the move: a rename on
  the tank sets ctime (measured on nas, 2026-11-25), and the mover's chmod marks it in any case.
- **Safety.** Runs as root over the `no_root_squash` NFS mount: hardcoded paths, `-mindepth 1`, a `-d` guard,
  and only the allowlisted subfolders — never the `/tank/media` parent.
- **Jellyfin.** On an eviction it POSTs `/Library/Refresh` directly (its own sops key + the `srv_acc_jellyfin`
  grant) so removed items drop from the library immediately — the prune knows it deleted something, so it says
  so rather than waiting on the media-rescan backstop's daily tick (ADR-0064).
- **Re-downloads.** `archive.log` (on `/config`, outside the prune target) survives a prune, so re-submitting a
  pruned URL is a **no-op** (yt-dlp treats it as already-downloaded). To deliberately re-pull, first remove its
  line from `/var/lib/ytqueue/config/archive.log`.

## A download that lands in the root
YTPTube writes a job to `/media/<folder>/`, the folder from the job or, when it brings none, from its
preset. `pipeline` carries `Youtube` and is the default preset (`YTP_DEFAULT_PRESET` in `compose.yaml`),
so a job or a channel task that leaves its folder empty lands in `Youtube/`. A job that picks another
preset and leaves the folder empty still lands in the root, `/tank/media/` itself: no Jellyfin library
looks there and the prune never reaches it. YTPTube's shipped presets have no folder, and it refuses
edits to them.

**`ytqueue-automove`** (`hosts/msa2/ytqueue-automove.nix`) moves such a video into `Youtube/`
every 15 minutes, with the thumbnail and sidecars named after it, then pokes Jellyfin:
- It moves only what YTPTube's history says it wrote to the root. A file Nextcloud or a hand put there
  stays, and so does an audio-only download, which is not a video. It never overwrites: a name
  `Youtube/` already holds stays in the root, and the run fails.
- **A failed run fails the unit**, which turns `hosts_msa2` red (`N-failed-units`);
  `journalctl -u ytqueue-automove` names the file and the reason. A run with nothing to move prints nothing.
- YTPTube's history keeps the path a moved file had, so the UI's link to that file goes nowhere;
  Jellyfin and Nextcloud see the new one. `POST /api/history/{id}` with
  `{"folder": "Youtube", "download_dir": "/media/Youtube"}` points the item at its new place.

## In-app setup (not declarative — like Jellyfin libraries / Foundry worlds)
YTPTube presets and Jellyfin libraries live in their apps' state (persist in `/config`), set once and
recorded here. They agree with the registry above **by convention**.

1. **YTPTube presets** (Settings → Presets). One media-server preset, **`pipeline`**, which every job
   uses, with **folder `Youtube`** (set 2026-11-25) and these yt-dlp options:
   - format: `-S vcodec:h264 --format 'bv[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b[ext=webm]'`;
   - thumbnail: `--write-thumbnail --convert-thumbnails jpg --embed-thumbnail`; the `.jpg` beside the
     video is Jellyfin's poster;
   - **PO-token backstop**: `--extractor-args "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"`
     (the bgutil plugin is pre-installed; this points it at the provider sibling);
   - **per-job watchdog** (there is no per-job timeout in this tool class — the #1 structural risk):
     `--socket-timeout 30 --retries 10 --fragment-retries 20`;
   - **`.nfo`** (since 2026-11-25): `--use-postprocessor "NFOMakerPP:when=after_move;mode=movie"`, the
     postprocessor YTPTube ships for its `nfo_maker_movie` preset. It writes `<video>.nfo` beside the
     video, with the title, the description, the upload date, the year and the runtime, which
     Jellyfin's NFO reader turns into the item's name, overview and premiere date;
   - and YTPTube's own `--download-archive %(archive_file)s`.

   The `.nfo` names two things on YouTube: its `<thumb>` is the thumbnail's URL, which Jellyfin
   downloads as the poster for an item with no `.jpg` of its own (the July video, 2026-11-25), and its
   `<trailer>` is the video's own page. A `pipeline` download's own `.jpg` stays its poster, from its
   first scan on (measured 2026-11-25), so Jellyfin reaches nothing outside for one. A video downloaded before its preset wrote one gets its `.nfo`
   from `POST /api/history/{id}/nfo` with `{"type": "movie"}`, which fetches its metadata again, so
   the title is today's, and only while its history points at the file (above).
   A **task** (a channel or playlist on a timer) takes its preset's folder when its own is empty, so
   leave it empty.
2. **Jellyfin library** (Dashboard → Libraries). One, pointed at the target's subfolder:
   - `Youtube/` → content type **mixed** (its folder holds no type file, read 2026-11-30): Jellyfin
     takes each video for a movie and reads its `.nfo` with the movie reader, as a Movies library
     would, richer than *Home Videos*. **Online metadata agents OFF**, **NFO reader ON**, **NFO
     saver OFF** (since 2026-11-30, [[jellyfin-known-proxies]]). The library is mounted read-only,
     so with the saver on, every new video's scan logged an `Error in metadata saver`, and a
     refresh that replaces all metadata skipped the reader and left the video without its overview
     and date.

## Reliability — PO tokens, freshness
- **yt-dlp defaults to the `tv` client, which needs no PO token**, so the stock path frequently works
  token-free. **bgutil is the BACKSTOP** — wired by the preset above. Provider = `brainicism/bgutil-ytdlp-pot-provider` at **the same
  major as YTPTube's bundled bgutil plugin** (`1.3.1` at migration): a major-version mismatch makes the plugin
  refuse the provider (caught live — the jim60105 Rust port `v0.8.x` major-mismatched the `1.x` plugin).
  **The pair's pins live together in `image.nix`**; the press moves both to their newest tag on every run
  ([[press-recipe-versions]] part 2, 2026-09-03), and the day the majors part msa2's health publisher reds
  `hosts_msa2` with `ytqueue-pair-mismatch` on the plugin's own warning (`hosts/msa2/ytqueue-pair-check.nix`)
  — the pair's failure signal, since nothing else reds: downloads keep working token-free.
- **yt-dlp
  freshness**: `YTP_YTDLP_AUTO_UPDATE=true` refreshes yt-dlp at runtime (the felddy/Foundry
  auto-download precedent, ADR-0028) — a documented exception to strict image-pinning. Monitor monthly.
- **Cookies** — none by default.

## Access
`acc_ytqueue -> scar_ytqueue:443` (`netbird/policies.tf`), `acc_baseline` posture-gated — ytqueue's entire
inbound mesh surface. **Daniel's devices** (nixmain + daniel-pixel11pro + daniel-pixel6 until it retires + winmain + nixsurfer) and, since
2026-11-28, **Robin's phone, iPad and PC** (ADR-0042's amendment of that date, [[robin-media-exit-optin]]).
The mesh IS the auth gate (v1 has no app-level login — the submission path stays frictionless for the
extension), so everyone in `acc_ytqueue` shares the one queue and history with the same rights: submit,
cancel, remove records, edit presets and tasks — `pipeline` among them, which the default target rests
on. Nobody deletes a file through it: `remove_files`, the file browser's control and the console stay at
YTPTube's off defaults (read at v2.7.7) and `compose.yaml` turns none on. The submitting device must run
NetBird, and a browser opens `https://ytqueue.manamesh.org`: `http://` hangs, since the mesh opens 443
alone and drops the rest without answering (new-user-onboarding.md §3; Daniel's phone, 2026-11-28).

**YTPTube 2.7 has accounts, switched ON by default, and this pod switches them off** (`YTP_DISABLE_AUTH=true`
in `compose.yaml`, ADR-0042's 2026-09-17 amendment). Without it the UI opens on "Create your account" and
every API call without a session gets 401, which is what happened from the v2.7.2 press until 2026-09-17.
Gatus's `ytqueue` row reads the app's own `/api/auth/status` and is green only while `disabled` is `true`, so
a release that drops or renames the switch shows up there first. Turning accounts on (users, API keys for
the extension, OIDC from 2.7.3) is a design change, not a fix: it goes through the ADR.

**If the UI sticks on "Getting the UI ready"**, reload the page once. The browser is showing a page it kept
from an older image, and that page asks for scripts the new image no longer has (they 404 in
`docker logs ytqueue-app`). Since 2026-09-17 every estate nginx tells browsers to re-check a page before
reusing it (`modules/nginx-page-revalidate.nix`), so this only affects a page a browser stored before then:
YTPTube 2.6.7 sent its page as fresh for a year.

## Secrets
`secrets.yaml` holds only `ytqueue_nb_setup_key` (the NB setup key; sops, decrypted by msa2 + the admin set).
Source-of-truth is `netbird/` (cycle 1): `sudo manamesh-tofu output -raw setup_key_ytqueue` on the applier (forgebee) →
`nix develop --command sops app/ytqueue/secrets.yaml`.

## Backups — EXEMPT (recorded here per onboarding §10 / ADR-0011)
**No `modules/backup-jobs.nix` entry.** Both data locations are non-backed by design:
- `tank/media/<target>/` — the bulk downloads: the ZFS mirror protects them and they are re-acquirable
  (the jellyfin `tank/media` precedent, already backup-exempt).
- `/var/lib/ytqueue/config` — disposable: the SQLite history is transient, and the presets are re-created
  from the *In-app setup* section above (the kestra precedent — disposable state, DR = redeploy + reconfigure).

## Image
Four **upstream** images, none pipeline-built — **no DOCKER_CONFIG** — and all four
store-loaded `pullImage` recipes since 2026-09 (ADR-0075; lane 2 per ADR-0080, re-verified
at migration: nixpkgs packages neither YTPTube nor the provider *server* — its
`bgutil-ytdlp-pot-provider` attr is the yt-dlp *plugin* half of that repo). The two
application images live in **`image.nix` — ONE file for the pair**, because the provider's
major must match YTPTube's bundled bgutil plugin (*Reliability* above; the file's header
carries the invariant, the pair-bump procedure and the live-log mismatch check). nginx and
the netbird sidecar ride the shared estate recipes (`modules/nginx-alpine-image.nix`,
`modules/netbird-sidecar-image.nix`). Versions are readable in the repo and the press moves
both recipes on every run, as a pair ([[press-recipe-versions]] part 2, 2026-09-03).
yt-dlp itself is refreshed at runtime by `YTP_YTDLP_AUTO_UPDATE` (above), independent of the
image pins — weighed at the migration and **kept** (2026-09-01): the
estate's one deliberately self-updating thing.

**From v2.7.3 the ytptube image carries its own PO-token provider** and starts it on `0.0.0.0:4416` unless
`YTP_BGUTIL_ENABLED` is false. That is the port the `bgutil` sibling already holds in this netns, and the
image's start script exits the container when either process dies, so the pod sets it `false` (inert on
older images). The sibling stays the provider (Daniel, 2026-11-26, [[ytqueue-bundled-provider]]): a fix to the
provider alone moves without waiting for a YTPTube release, and the pair's pins and check stay with it.

## Follow-ons (separate PRs)
- **Stuck-job alarm** — a queue-depth / oldest-running-age check → ntfy (the no-per-job-timeout compensator).
- **Browser extension** (`app/ytqueue/extension/`) — bookmarklet first, then an MV3 extension with a target picker.

Shipped: cycles 1–3 (#378/#379/#380), bgutil version-match (#381), instant Jellyfin rescan (#382), age-prune.

<!-- graph:begin -->
## Estate graph

- Consumed by: [jellyfin](../jellyfin/README.md) (files)
<!-- graph:end -->
