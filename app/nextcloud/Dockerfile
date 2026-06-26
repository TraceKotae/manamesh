# Custom Nextcloud image = upstream nextcloud:34-fpm + ffmpeg. The OC\Preview\Movie
# provider shells out to ffmpeg to extract one video frame (then the bundled imagick
# scales it) — that binary is NOT in the stock image, so VIDEO thumbnails need this.
# IMAGE previews already work on the stock image (imagick is present); we add ONLY
# ffmpeg. DELIBERATELY no ghostscript (no PDF previews) and no libreoffice (no office
# previews) — out of scope for the laptop-fleet thumbnail use case (docs/adr/0036).
#
# Built rootless by the manamesh-ci runner per app/nextcloud/.gitlab-ci.yml (ADR-0017)
# and digest-pinned by the CI pin-bot (ADR-0031). The Nextcloud VERSION lives in the
# FROM digest below: Renovate bumps it (one major at a time — the in-place upgrade
# still steps majors, app/nextcloud/README.md §Image pinning), which re-triggers the
# build and a pin/nextcloud PR. app + cron share this one image (same digest).
FROM nextcloud:34-fpm@sha256:7ba76e0d89f6b70984bbf97590b3785bd32be488351d80fe780ca9b5262d97cc

# ffmpeg: video-preview frame extraction (OC\Preview\Movie). --no-install-recommends
# keeps the layer lean; drop the apt lists so the image carries no package cache.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# ci: rebuild trigger 2026-06-26 (re-fire the base-bump build after gitaly housekeeping)
