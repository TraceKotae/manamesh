# app/craig/exporter — tooling image for the universal recording archiver.
# Descendant of the talos-era export image (bash/curl/unzip/psql) + jq (reads
# .ogg.info JSON for guild/channel names). The script is baked: it IS the
# service, and rebuilding this image is seconds (vs the talos ConfigMap-mount
# pattern, which manamesh has no equivalent for).
FROM debian:bookworm-slim@sha256:96e378d7e6531ac9a15ad505478fcc2e69f371b10f5cdf87857c4b8188404716
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      bash curl unzip jq postgresql-client ca-certificates coreutils tzdata && \
    rm -rf /var/lib/apt/lists/*
COPY export-recordings.sh /export-recordings.sh
ENTRYPOINT ["/bin/bash", "/export-recordings.sh"]
