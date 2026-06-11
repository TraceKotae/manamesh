#!/bin/bash
# app/craig entrypoint — BOOT-ONLY work; every heavy step is baked in the image
# (see Dockerfile). This renders the same per-deployment surface upstream's
# install.sh produces (config_env's five .env files + the deploy values its
# config_react sed-injects, expressed as node-config local.js overlays), then
# migrates the DB and hands off to pm2.
set -euo pipefail

log() { echo "[entrypoint] $*"; }

req() {
  if [[ -z "${!1:-}" ]]; then
    echo "FATAL: required env $1 is unset" >&2
    exit 1
  fi
}
req DISCORD_BOT_TOKEN
req DISCORD_APP_ID
req CLIENT_ID
req CLIENT_SECRET
req POSTGRES_PASSWORD
req JWT_SECRET

# One FQDN serves dashboard + downloads (nginx splits by path) — this is both
# the OAuth base (APP_URI) and the domain in the bot's DM download links.
CRAIG_DOMAIN="${CRAIG_DOMAIN:-craig.manamesh.org}"
DATABASE_HOST="${DATABASE_HOST:-127.0.0.1}"   # netns siblings (ADR-0003 pod)
REDIS_HOST="${REDIS_HOST:-127.0.0.1}"
REDIS_PORT="${REDIS_PORT:-6379}"
DEVELOPMENT_GUILD_ID="${DEVELOPMENT_GUILD_ID:-}"
DATABASE_URL="postgresql://craig:${POSTGRES_PASSWORD}@${DATABASE_HOST}:5432/craig?schema=public"

cd /app

# ---- the five .env files (upstream install.sh config_env, same targets) -----
umask 077
cat > /app/.env <<EOF
DISCORD_BOT_TOKEN=${DISCORD_BOT_TOKEN}
DISCORD_APP_ID=${DISCORD_APP_ID}
DEVELOPMENT_GUILD_ID=${DEVELOPMENT_GUILD_ID}
EOF
cp /app/.env /app/apps/bot/.env

cat > /app/prisma/.env <<EOF
DATABASE_URL=${DATABASE_URL}
EOF

# Patreon/Google/Microsoft/Dropbox stay upstream's 'test' stubs: the dashboard
# works Discord-only and the cloud-backup connect buttons fail gracefully at
# the provider (verified against pages/api at the pinned ref).
cat > /app/apps/dashboard/.env <<EOF
CLIENT_ID=${CLIENT_ID}
CLIENT_SECRET=${CLIENT_SECRET}
PATREON_CLIENT_ID=test
PATREON_CLIENT_SECRET=test
PATRON_TIER_MAP={"00001":2,"0002":3}
PATREON_WEBHOOK_SECRET=test
GOOGLE_CLIENT_ID=test
GOOGLE_CLIENT_SECRET=test
MICROSOFT_CLIENT_ID=test
MICROSOFT_CLIENT_SECRET=test
DROPBOX_CLIENT_ID=test
DROPBOX_CLIENT_SECRET=test
APP_URI=https://${CRAIG_DOMAIN}
JWT_SECRET=${JWT_SECRET}
EOF

cat > /app/apps/download/.env <<EOF
API_PORT=5029
API_HOST=127.0.0.1
API_HOMEPAGE=https://${CRAIG_DOMAIN}/
ENNUIZEL_BASE=https://ez.craig.horse/
TRUST_PROXY=true
SENTRY_DSN=
SENTRY_HOST=
SENTRY_SAMPLE_RATE=1.0
SENTRY_DSN_API=
SENTRY_ENV=
SENTRY_SAMPLE_RATE_API=1.0
INFLUX_URL=
INFLUX_TOKEN=
INFLUX_ORG=
INFLUX_BUCKET=
SERVER_NAME=manamesh
REDIS_HOST=${REDIS_HOST}
REDIS_PORT=${REDIS_PORT}
EOF
umask 022

# ---- node-config local.js overlays (replaces install.sh's sed surgery) ------
# Redis stays each app's default (empty = 127.0.0.1:6379 'craig:' prefix —
# correct in the shared netns). webapp.on=false: no self-hosted web-client
# shard server exists; the default would connect-loop against localhost:9001.
umask 077
cat > /app/apps/bot/config/local.js <<EOF
module.exports = {
  dexare: {
    token: '${DISCORD_BOT_TOKEN}',
    applicationID: '${DISCORD_APP_ID}',
    craig: {
      downloadProtocol: 'https',
      downloadDomain: '${CRAIG_DOMAIN}',
      webapp: { on: false }
    }
  }
};
EOF
umask 022
cat > /app/apps/tasks/config/local.js <<'EOF'
module.exports = {
  timezone: 'UTC',
  tasks: { ignore: ['refreshPatrons'] }
};
EOF

# ---- DB migrate (idempotent; applies only missing migrations) ---------------
migrated=""
for attempt in $(seq 1 30); do
  if node_modules/.bin/prisma migrate deploy --schema prisma/schema.prisma; then
    migrated=1
    break
  fi
  log "prisma migrate deploy failed (attempt ${attempt}/30) — postgres not ready yet? retrying in 2s"
  sleep 2
done
if [[ -z "$migrated" ]]; then
  echo "FATAL: prisma migrate deploy never succeeded" >&2
  exit 1
fi

# ---- global slash-command sync (idempotent registration) --------------------
# Commands persist Discord-side across restarts, so a sync hiccup must degrade
# to a warning, never a dead pod.
if (cd apps/bot && yarn run sync); then
  log "slash commands synced"
else
  log "WARN: slash-command sync failed — continuing with previously-registered commands"
fi

# ---- hand off to pm2 (foreground supervisor, propagates SIGTERM so a pod
# stop lets the bot finalize an in-flight recording within the grace period) --
exec pm2-runtime start /app/ecosystem.docker.config.js
