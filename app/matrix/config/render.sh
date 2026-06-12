#!/bin/sh
# config-render one-shot (ADR-0029, the app/livekit precedent): synapse cannot read
# env vars, so secrets become FILES. Four use synapse's *_path options verbatim; the
# two without a _path variant (db password, smtp) are substituted into the otherwise
# static homeserver.yaml. Everything lands in /rendered (a docker volume), owned by
# synapse's uid 991 — never git, never the Nix store, never a host path.
# A missing/unsafe secret fails the render -> `compose up` fails -> the unit fails
# -> the deploy loop rolls back. busybox sh/awk only.
set -eu
umask 077

for s in SIGNING_KEY REGISTRATION_SHARED_SECRET MACAROON_SECRET_KEY FORM_SECRET POSTGRES_PASSWORD SMTP_PASSWORD; do
  eval "v=\${$s:-}"
  [ -n "$v" ] || { echo "render: missing required env $s" >&2; exit 1; }
done

# awk gsub treats '&' and '\' specially in the replacement — refuse rather than
# corrupt. Self-minted secrets are hex (safe by construction); this guards the
# externally-minted SMTP password.
case "$POSTGRES_PASSWORD$SMTP_PASSWORD" in
  *'&'* | *'\'*)
    echo "render: POSTGRES_PASSWORD/SMTP_PASSWORD must not contain '&' or '\\'" >&2
    exit 1 ;;
esac

printf '%s\n' "$SIGNING_KEY" > /rendered/signing.key
printf '%s\n' "$REGISTRATION_SHARED_SECRET" > /rendered/registration_shared_secret
printf '%s\n' "$MACAROON_SECRET_KEY" > /rendered/macaroon_secret_key
printf '%s\n' "$FORM_SECRET" > /rendered/form_secret

awk '{
  gsub(/__POSTGRES_PASSWORD__/, ENVIRON["POSTGRES_PASSWORD"]);
  gsub(/__SMTP_PASSWORD__/, ENVIRON["SMTP_PASSWORD"]);
  print
}' /template/homeserver.yaml > /rendered/homeserver.yaml

chown 991:991 /rendered /rendered/*
chmod 0400 /rendered/signing.key /rendered/registration_shared_secret \
  /rendered/macaroon_secret_key /rendered/form_secret /rendered/homeserver.yaml
echo "render: homeserver.yaml + 4 secret files written for uid 991"
