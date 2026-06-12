#!/bin/bash
# reaper first-boot provisioning (ADR-0026) — idempotent; retries every boot until it
# succeeds once (stamp: /var/lib/reaper/provisioned). Installs NetBird from the
# official apt repo, enrolls with the setup key staged on the boot partition (then
# deletes it — one-off, spent at use), applies a first full update, and writes a
# status file back to the boot partition for headless feedback.
set -uo pipefail

BOOTFS=/boot/firmware
STAMP=/var/lib/reaper/provisioned
STATUS="$BOOTFS/reaper-status.txt"
LOG="$BOOTFS/reaper-log.txt"

log() {
  local line
  line="$(date -u '+%Y-%m-%dT%H:%M:%SZ') $*"
  echo "$line"
  echo "$line" >>"$LOG" 2>/dev/null || true
}

[ -e "$STAMP" ] && exit 0
log "=== provision start ==="

# Clock first: a fresh image's clock is at image-build time; apt-https and NetBird's
# management TLS both need real time.
for _ in $(seq 1 60); do
  [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = "yes" ] && break
  sleep 5
done
log "ntp-synchronized=$(timedatectl show -p NTPSynchronized --value 2>/dev/null)"

export DEBIAN_FRONTEND=noninteractive

if ! command -v netbird >/dev/null 2>&1; then
  log "installing netbird"
  apt-get -qq update >>"$LOG" 2>&1 || { log "apt update failed — retrying next boot"; exit 1; }
  apt-get -y install ca-certificates curl gnupg >>"$LOG" 2>&1
  # Fetch-then-dearmor with hard failure: a piped `curl | gpg` left a CORRUPT keyring
  # behind when the first boot's stale clock broke TLS (live finding, 2026-06-12) —
  # Trixie's sqv then fails apt with "Missing key" until the keyring is rewritten.
  curl -fsSL -m 60 https://pkgs.netbird.io/debian/public.key -o /tmp/netbird-public.key ||
    { log "netbird key fetch failed — retrying next boot"; exit 1; }
  gpg --dearmor --yes --output /usr/share/keyrings/netbird-archive-keyring.gpg /tmp/netbird-public.key ||
    { log "netbird key dearmor failed — retrying next boot"; exit 1; }
  echo 'deb [signed-by=/usr/share/keyrings/netbird-archive-keyring.gpg] https://pkgs.netbird.io/debian stable main' \
    >/etc/apt/sources.list.d/netbird.list
  apt-get -qq update >>"$LOG" 2>&1 &&
    apt-get -y install netbird >>"$LOG" 2>&1 ||
    { log "netbird install failed — retrying next boot"; exit 1; }
fi
systemctl enable --now netbird >/dev/null 2>&1 || true
for _ in $(seq 1 15); do # daemon socket can lag the service start
  netbird status >/dev/null 2>&1 && break
  sleep 2
done

# Enroll exactly once. netbird >= 0.72 uses a profiles state layout (no config.json —
# live finding, 2026-06-12), so the daemon's own verdict is the check: NeedsLogin =
# unenrolled. Never re-run `netbird up --setup-key` against an enrolled peer.
if netbird status 2>&1 | grep -q 'NeedsLogin'; then
  if [ -s "$BOOTFS/reaper-setup-key" ]; then
    log "enrolling on the mesh"
    if netbird up --setup-key "$(tr -d ' \r\n' <"$BOOTFS/reaper-setup-key")" >>"$LOG" 2>&1; then
      log "enrolled — removing the spent setup key"
      rm -f "$BOOTFS/reaper-setup-key"
    else
      log "netbird up failed — retrying next boot"
      exit 1
    fi
  else
    log "needs login but no setup key staged — stage netbird output setup_key_reaper as ${BOOTFS}/reaper-setup-key (DR: tofu taint netbird_setup_key.reaper)"
  fi
fi

log "first full update"
# A prior run cut mid-install (poweroff, unit timeout) leaves dpkg interrupted and
# apt refusing to work until configured — recover first (live finding, 2026-06-12).
dpkg --configure -a >>"$LOG" 2>&1 || true
timeout 900 apt-get -qq update >>"$LOG" 2>&1 || true
timeout 4500 apt-get -y \
  -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
  full-upgrade >>"$LOG" 2>&1 || log "full-upgrade failed (continuing)"

mkdir -p /var/lib/reaper && touch "$STAMP"
{
  echo "provisioned: $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  echo "hostname: $(hostname)"
  netbird status 2>/dev/null | sed -n '1,12p'
  echo "armed: $([ -e "$BOOTFS/reaper-armed" ] && echo YES || echo no)"
} >"$STATUS" 2>/dev/null || true
log "=== provision done ==="
