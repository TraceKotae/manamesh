#!/bin/sh
# config-render one-shot (ADR-0029, the app/livekit precedent): synapse cannot read
# env vars, so secrets become FILES. Four use synapse's *_path options verbatim; the
# two without a _path variant (db password, smtp) are substituted into the otherwise
# static homeserver.yaml. Everything lands in /rendered (a docker volume), owned by
# synapse's uid 991 — never git, never the Nix store, never a host path.
# ADR-0048 adds the mautrix-whatsapp renders: the bridge config (uid 1337, its
# runtime user) + the two appservice registrations synapse loads (uid 991).
# A missing/unsafe secret fails the render -> `compose up` fails -> the unit fails
# -> the deploy loop rolls back. busybox sh/awk only.
set -eu
umask 077

for s in SIGNING_KEY REGISTRATION_SHARED_SECRET MACAROON_SECRET_KEY FORM_SECRET POSTGRES_PASSWORD SMTP_PASSWORD \
         WHATSAPP_AS_TOKEN WHATSAPP_HS_TOKEN DOUBLEPUPPET_AS_TOKEN DOUBLEPUPPET_HS_TOKEN; do
  eval "v=\${$s:-}"
  [ -n "$v" ] || { echo "render: missing required env $s" >&2; exit 1; }
done

# awk gsub treats '&' and '\' specially in the replacement — refuse rather than
# corrupt. Self-minted secrets are hex (safe by construction); this guards the
# externally-minted SMTP password and any future rotation of the rest.
case "$POSTGRES_PASSWORD$SMTP_PASSWORD$WHATSAPP_AS_TOKEN$WHATSAPP_HS_TOKEN$DOUBLEPUPPET_AS_TOKEN$DOUBLEPUPPET_HS_TOKEN" in
  *'&'* | *'\'*)
    echo "render: substituted secrets must not contain '&' or '\\'" >&2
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

# ADR-0048: the two appservice registrations synapse loads (uid 991, like
# everything above) …
awk '{
  gsub(/__WHATSAPP_AS_TOKEN__/, ENVIRON["WHATSAPP_AS_TOKEN"]);
  gsub(/__WHATSAPP_HS_TOKEN__/, ENVIRON["WHATSAPP_HS_TOKEN"]);
  print
}' /template/whatsapp-registration.yaml > /rendered/whatsapp-registration.yaml
awk '{
  gsub(/__DOUBLEPUPPET_AS_TOKEN__/, ENVIRON["DOUBLEPUPPET_AS_TOKEN"]);
  gsub(/__DOUBLEPUPPET_HS_TOKEN__/, ENVIRON["DOUBLEPUPPET_HS_TOKEN"]);
  print
}' /template/doublepuppet-registration.yaml > /rendered/doublepuppet-registration.yaml

chown 991:991 /rendered /rendered/*
chmod 0400 /rendered/signing.key /rendered/registration_shared_secret \
  /rendered/macaroon_secret_key /rendered/form_secret /rendered/homeserver.yaml \
  /rendered/whatsapp-registration.yaml /rendered/doublepuppet-registration.yaml

# … and the bridge's own config, owned by ITS uid (1337 — the upstream image
# user), in a subdir so the glob-chown above can never hand it to synapse.
# /rendered itself stays 0755 (the volume default) so uid 1337 can traverse.
mkdir -p /rendered/whatsapp
awk '{
  gsub(/__WHATSAPP_AS_TOKEN__/, ENVIRON["WHATSAPP_AS_TOKEN"]);
  gsub(/__WHATSAPP_HS_TOKEN__/, ENVIRON["WHATSAPP_HS_TOKEN"]);
  gsub(/__DOUBLEPUPPET_AS_TOKEN__/, ENVIRON["DOUBLEPUPPET_AS_TOKEN"]);
  gsub(/__POSTGRES_PASSWORD__/, ENVIRON["POSTGRES_PASSWORD"]);
  print
}' /template/whatsapp-config.yaml > /rendered/whatsapp/config.yaml
chown -R 1337:1337 /rendered/whatsapp
chmod 0700 /rendered/whatsapp
chmod 0400 /rendered/whatsapp/config.yaml
echo "render: homeserver.yaml + 4 secret files + 2 registrations (991) + whatsapp config (1337) written"
