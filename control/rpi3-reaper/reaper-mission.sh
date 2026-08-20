#!/bin/bash
# reaper mission (ADR-0026) — armed boot: gracefully power the estate off in
# dependency order, verify each host dark, self-update, power off. Runs as root via
# reaper-mission.service, ONLY when /boot/firmware/reaper-armed exists.
#
# Contract: every armed boot terminates in poweroff (EXIT trap here + ExecStopPost in
# the unit), success or failure — the device is never left running.
#
# Bench flags (files on the boot partition, editable from any machine):
#   reaper-no-poweroff  finish without powering the Pi off (bench/test only)
#   reaper-no-update    skip the apt self-update
#   reaper-no-linger    skip the 1h post-mission patch window (fast drills)
set -uo pipefail

BOOTFS=/boot/firmware
KEY=/root/.ssh/reaper_ed25519
LOG="$BOOTFS/reaper-log.txt"

# Ordered. msa2 first (nas's NFS consumer — ADR-0021: nas's own shutdown hangs while
# msa2 still holds the hard mount), then nas, then kopia (independent; usually already
# off once Phase 10 lands), then nixci (the CI host, ADR-0057 — fully independent and
# stateless, so it goes last to leave the estate-critical order untouched; its runner
# is ephemeral, an interrupted job just re-queues), then githubpi DEAD LAST (the
# observability/tofu Pi: it watches the estate die first, then goes dark itself —
# Daniel 2026-07-28: the mesh is off intentionally, no alarm storm wanted; total
# blindness accepted as break-glass semantics). Format:
# name:mesh-ip:dark-deadline-seconds.
# Mesh IPs are PINNED (the reaper is not in the DNS zone distribution) — re-pin if a
# host ever re-enrolls. A new host: add it here in dependency order (the hosts
# aggregate already grants the policy path; githubpi rides its own frd_me_rpi5
# destination grant instead).
TARGETS="msa2:100.94.12.253:720 nas:100.94.1.94:480 kopia:100.94.4.51:300 nixci:100.94.167.39:300 githubpi:100.94.182.150:300"

log() {
  local line
  line="$(date -u '+%Y-%m-%dT%H:%M:%SZ') $*"
  echo "$line"
  echo "$line" >>"$LOG" 2>/dev/null || true
}

finale() {
  log "=== mission end ==="
  sync
  if [ -e "$BOOTFS/reaper-no-poweroff" ]; then
    log "reaper-no-poweroff present — staying up (bench mode)"
  else
    systemctl poweroff
  fi
}
trap finale EXIT

# tcp/22 connect probe — the one port the policy grants us; default-deny means no ICMP.
alive() {
  timeout 5 bash -c ">/dev/tcp/$1/22" 2>/dev/null
}

log "=== mission start (armed) ==="

# 1) Clock. fake-hwclock is months stale after a long power-off; NetBird's management
# TLS (and apt-https) need real time. Gate on NTP with a timeout, then proceed
# best-effort — SSH itself is clock-immune.
for _ in $(seq 1 60); do
  [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = "yes" ] && break
  sleep 5
done
log "ntp-synchronized=$(timedatectl show -p NTPSynchronized --value 2>/dev/null)"

# 2) Mesh. Ensure the agent is up and management-connected (timeout), then proceed
# regardless — cached peer state may still carry the kill path.
systemctl start netbird 2>/dev/null || true
for _ in $(seq 1 60); do
  netbird status 2>/dev/null | grep -q 'Management: Connected' && break
  sleep 5
done
log "netbird: $(netbird status 2>/dev/null | grep -E 'Management|Signal' | tr '\n' ' ')"

# 3) The shutdowns — in order, verify-then-proceed.
for spec in $TARGETS; do
  host="${spec%%:*}"
  rest="${spec#*:}"
  ip="${rest%%:*}"
  deadline="${rest#*:}"

  if ! alive "$ip"; then
    sleep 5
    if ! alive "$ip"; then
      log "$host ($ip): already dark — skipping"
      continue
    fi
  fi

  log "$host ($ip): sending poweroff"
  # Authenticating IS the poweroff (forced command on the host); the requested
  # command is ignored and the session usually dies with the host — any rc is fine.
  ssh -i "$KEY" -o BatchMode=yes -o ConnectTimeout=10 \
    -o StrictHostKeyChecking=accept-new \
    "reaper@$ip" true >/dev/null 2>&1
  rc=$?
  log "$host: poweroff sent (ssh rc=$rc)"

  start=$SECONDS
  dark=0
  while [ $((SECONDS - start)) -lt "$deadline" ]; do
    if alive "$ip"; then dark=0; else dark=$((dark + 1)); fi
    [ "$dark" -ge 6 ] && break # ~60s of continuous silence = dark
    sleep 10
  done
  if [ "$dark" -ge 6 ]; then
    log "$host: confirmed dark after $((SECONDS - start))s"
  else
    log "$host: DEADLINE ${deadline}s exceeded, still answering — proceeding anyway"
  fi
done

# 4) Self-update — mission N updates for mission N+1. Time-boxed, noninteractive,
# within-release; failure never blocks the poweroff.
if [ -e "$BOOTFS/reaper-no-update" ]; then
  log "reaper-no-update present — skipping self-update"
else
  export DEBIAN_FRONTEND=noninteractive
  log "self-update: apt-get update"
  timeout 900 apt-get -qq update >>"$LOG" 2>&1 || log "apt-get update failed (rc=$?)"
  log "self-update: apt-get upgrade"
  timeout 1800 apt-get -y \
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
    upgrade >>"$LOG" 2>&1 || log "apt-get upgrade failed (rc=$?)"
  log "self-update done"
fi

# 5) Patch window (Daniel, 2026-06-12): stay online for 1h after the work is done.
# The estate is down but the Pi is mesh-reachable (admin -> reaper:22) — time to fix
# the reaper itself, read logs, or disarm before the final poweroff. Abort the
# poweroff entirely during the window by touching reaper-no-poweroff.
LINGER=3600
if [ -e "$BOOTFS/reaper-no-linger" ]; then
  log "reaper-no-linger present — skipping the patch window"
else
  log "patch window: online for ${LINGER}s (ssh root@<mesh-ip>; touch $BOOTFS/reaper-no-poweroff to stay up)"
  sleep "$LINGER"
fi

# EXIT trap powers off.
