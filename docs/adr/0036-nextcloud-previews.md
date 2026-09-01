# 36. Nextcloud server-side previews + custom image (laptop-fleet thumbnails)

- Status: Accepted
- Date: 2026-06-21
- Deciders: Daniel
- Extends: ADR-0010 (image pinning + Renovate), ADR-0017 (custom-image build), ADR-0031 (pin-bot)

## Context

The laptop fleet (`nixsurfer`; later `meglaptop`) mounts each user's Nextcloud **on-demand** over
rclone — files download only when opened, so a 64 GB laptop can browse a multi-hundred-GB account.
To show thumbnails in the GNOME file manager **without** downloading every file, the laptops display
Nextcloud's **server-rendered previews**. That needs the server to be able to hand back a small preview
for a file — which, for **video**, requires `ffmpeg`, absent from the stock `nextcloud:fpm` image; for
images the bundled `imagick` already suffices. (The client-side thumbnailer that consumes the preview
endpoint is the fleet's own concern; this ADR is the manamesh / server half.)

## Decision

Give Nextcloud server-side previews for **images + video, on-demand**, in two parts:

- **A custom image** (`app/nextcloud/Dockerfile`): a thin `FROM nextcloud:34-fpm` + `ffmpeg`. This is
  the first time Nextcloud leaves the pure-upstream-image model — the video preview provider
  (`OC\Preview\Movie`) shells out to the `ffmpeg` binary, which can only live in the image. It joins the
  custom-image pipeline (ADR-0017 build, ADR-0031 pin-bot `PIN_MAP["nextcloud"]`); the **NC version now
  lives in the Dockerfile `FROM`** (Renovate-bumped, one major at a time) and the compose `app`+`cron`
  digests are pin-bot-maintained in lockstep.
- **ffmpeg ONLY** — deliberately **no** ghostscript (no PDF previews) and **no** libreoffice (no office
  previews). Out of scope for the thumbnail use case; keeps the image minimal.
- **Preview config** (`hosts/msa2/nextcloud-previews.nix`, the `nextcloud-users.nix` oneshot pattern):
  `enable_previews` on and `enabledPreviewProviders` enumerated to the image set + `OC\Preview\Movie`
  (the key REPLACES the default list, so all wanted providers are listed; rebuilt delete-then-set so the
  list can shrink). `preview_max_x/y` capped at 2048 to bound a render and its cache file.
- **On-demand, NOT pre-generated.** No Preview Generator app, no scheduled `preview:pre-generate`.
  Nextcloud renders a preview the first time the preview endpoint is hit (the laptop browsing a folder
  IS the trigger) and caches it — so only files someone actually opens are ever computed/stored. A 1am
  sweep would render thumbnails nobody sees, wasting CPU + NAS storage (+ the backup tree-walk, ADR-0011).
  The cost is a one-time first-view render (sub-second images; ~1–2 s for a video frame), then cached.

**Conversion sequence (reusable).** Because the pod is RUNNING and deploy-pull rolls back on a failed
pull, and the pin-bot can only rewrite an *existing* registry image line, a running upstream→custom
conversion is **two PRs**: (1) add the Dockerfile + CI + `PIN_MAP` with compose untouched → inert (the
build runs, the pin no-ops), then (2) hand-pin compose `app`+`cron` to the now-built digest and land the
preview config. The placeholder-digest bootstrap that brand-new pods use is unsafe here — it would fail
the pull and quarantine the running pod.

## Consequences

- Nextcloud is now a custom image; its update seam moves from a compose digest bump to a Dockerfile
  `FROM` bump (Renovate) + a pin-bot compose bump — the standard custom-image cadence, one extra PR per
  upgrade. `app`/`cron` stay digest-locked by the bot's single rewrite pass.
- Image + video thumbnails render server-side on first view and cache; the fleet shows them without
  downloading originals. PDF / office files have no preview (deliberate).
- Previews cache under `/tank/nextcloud/appdata_*/preview` (the NAS Kopia source). On-demand keeps the
  cache to only-viewed files; it still adds to the nightly small-file tree-walk (ADR-0011's dominant
  cost). Excluding the (regenerable) preview cache from that source is a recommended, separable backup
  optimization — not done here.
- The visible result also depends on the fleet client requesting the preview endpoint rather than reading
  file bytes over the mount (a download); that client config is the fleet estate's responsibility.

## Alternatives considered

- **Eager pre-generation (Preview Generator + nightly `generate-all`)** — rejected: renders + stores
  previews for files that may never be viewed (wasted CPU / storage / backup); on-demand is waste-free
  and the cache becomes the ledger of what was actually seen.
- **Add ghostscript / libreoffice for PDF / office previews** — out of scope; deferred (re-addable by
  extending the Dockerfile + the provider list).
- **Keep the upstream image, no video previews** — rejected: the handover explicitly needs video, and
  `OC\Preview\Movie` is unusable without `ffmpeg` in the image.
- **Imaginary preview microservice** — rejected: covers images / PDF but NOT video (no ffmpeg), so it
  wouldn't avoid the custom image; extra moving parts for no net gain here.

## Addendum (2026-06-22): a running-pod conversion also needs the pod's `DOCKER_CONFIG`

The "Conversion sequence" above missed a step, and #287's deploy **quarantined** for it: the nextcloud
pod could not pull the custom image — `error from registry: access forbidden`. A pod that ran an
*upstream* (Docker Hub) image never needed registry auth, so — unlike every other pipeline-built pod —
it never set `DOCKER_CONFIG`; the mesh-registry pull is then unauthenticated → 403 → activation fails →
deploy-pull rolls back + quarantines (the estate stayed up on the old image throughout). The one-line
fix (#288), now part of the conversion:

```nix
systemd.services.manamesh-pod-<svc>.environment.DOCKER_CONFIG = "/run/secrets/rendered/docker";
```

(the host-global deploy-token creds in `hosts/msa2/services.nix` — the whisper / craig / claude /
obsidianai / claude-usage pods all set it). Recovery was automatic: the fix is a *new* sha, and
deploy-pull skips only the **exact** quarantined sha (`modules/deploy-pull.nix`), so it applied on its
own and the clean switch cleared the quarantine — no manual `rm quarantined` when advancing to a fix
commit.

**Conversion checklist (amends the sequence above):** PR-2 of a running upstream→custom conversion must
add the `DOCKER_CONFIG` opt-in **alongside** the compose digest flip.

## Addendum (2026-09-01): the build mechanism moves to a store-built image (ADR-0075)

The *decisions* of this ADR — ffmpeg only, on-demand previews, the provider list — are unchanged.
The *mechanism* that delivers the binary is not: the Dockerfile, its CI build lane and the registry
reference are retired by [[service-shape-migrate-nextcloud]] (lane 2 per ADR-0080). The image is now
**`app/nextcloud/image.nix`** — the vendor `nextcloud:34-fpm` base at a pinned digest plus a nix
customisation layer carrying nixpkgs **`ffmpeg-headless`** (frame extraction needs no playback
surface; the binary now moves with the package set on every press) and the ADR-0064 hook. Two
consequences reverse earlier addenda mechanically: the pod pulls nothing from any registry, so the
2026-06-22 `DOCKER_CONFIG` opt-in is **removed** (ADR-0075: registry credentials leave the unit with
the registry reference), and the two-PR "conversion sequence" is obsolete for this service — a store
image cannot fail a pull, so a bad recipe fails at nixci's gate with the estate untouched. This ADR's
pin-bot/Renovate references were already historical (retired by ADR-0073); the update seam is now the
recipe's base digest (README §Image pinning).
