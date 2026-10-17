#!/bin/bash
# reaper mission (ADR-0026) — armed boot: gracefully power the estate off — msa2 alone
# and verified dark, then every other host at once, each verified dark — self-update,
# power off. Runs as root via reaper-mission.service, ONLY when
# /boot/firmware/reaper-armed exists.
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

# The FIRST entry goes alone and must be confirmed dark before anything else is touched:
# msa2, nas's only NFS consumer (nas exports /tank to msa2 alone — hosts/nas/nfs.nix; and
# ADR-0021: nas's own shutdown hangs while msa2 still holds the hard mount). Nothing else
# here has a shutdown dependency on anything, so EVERY OTHER entry goes in one wave —
# killed at once, each confirmed dark in one shared loop against its own deadline
# (Daniel, 2026-09-25, "msa2 -> all other boxes at once"; ADR-0026 amendment). The serial
# loop this replaced spent ~60 s of confirmation per host on an order only msa2 -> nas
# needs: 7m22s at eight targets (2026-08-21). The wave, and why each is safe to take at
# any moment: nas (msa2 is already dark), kopia (a mission mid-backup-window is safe by
# Phase-9 design), nixci (CI, ADR-0057; runner is ephemeral, an interrupted job
# re-queues), wallpi (wall display, ADR-0062 — stateless kiosk), buildpi (native aarch64
# builder, ADR-0077 — stateless; an interrupted nix build is atomic and simply re-runs),
# forgepi (the forge, ADR-0070; 480s grace, GitLab omnibus stops slowly), watchpi (the
# watch-tower, ADR-0076 — no longer dead last: it sees msa2 go and then goes with the
# wave; total blindness stays the accepted break-glass semantics, Daniel 2026-07-28).
# Format: name:mesh-ip:dark-deadline-seconds — and modules/safe-stop.nix reads each
# NixOS host's deadline out of this line at eval, matching that shape exactly once in
# this file, so the shape is spelled nowhere else.
# Mesh IPs are PINNED (the reaper is not in the DNS zone distribution) — re-pin if a
# host ever re-enrolls; all eight matched the live peer map 2026-09-25, and probepi's is
# the address it enrolled with (2026-10-17).
# A new host: add it anywhere after msa2 (the hosts aggregate already grants the policy
# path; watchpi rides its own frd_me_watchpi destination grant instead — the group
# formerly named frd_me_rpi5, relabeled at the 2026-08-20 retire).
TARGETS="msa2:100.94.12.253:720 nas:100.94.1.94:480 kopia:100.94.4.51:300 nixci:100.94.167.39:300 wallpi:100.94.250.63:300 buildpi:100.94.82.208:300 forgepi:100.94.239.217:480 watchpi:100.94.182.150:300 probepi:100.94.130.54:300"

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

# 3) The shutdowns — msa2 alone, then the wave.

# A host that no longer answers is left alone: re-powering re-runs the mission, and dark
# hosts are skipped (ADR-0026's idempotence).
answering() { # name ip
  alive "$2" && return 0
  sleep 5
  alive "$2" && return 0
  log "$1 ($2): already dark — skipping"
  return 1
}

kill_host() { # name ip
  log "$1 ($2): sending poweroff"
  # Authenticating IS the poweroff (forced command on the host); the requested
  # command is ignored and the session usually dies with the host — any rc is fine.
  ssh -i "$KEY" -o BatchMode=yes -o ConnectTimeout=10 \
    -o StrictHostKeyChecking=accept-new \
    "reaper@$2" true >/dev/null 2>&1
  local rc=$?
  log "$1: poweroff sent (ssh rc=$rc)"
}

# Wait until each name:ip:deadline in "$@" has been silent ~60 s straight (6 probes 10 s
# apart) or its own deadline has passed — one line per host either way. A pass probes all
# of them at once: a dark host's probe spends its whole 5 s timeout, and seven of those in
# a row would stretch "60 s of silence" into minutes.
confirm_dark() {
  local start=$SECONDS spec host rest deadline tmp
  local -A silent=()
  local pending=("$@") next
  while ((${#pending[@]})); do
    tmp=$(mktemp -d)
    for spec in "${pending[@]}"; do
      rest="${spec#*:}"
      (alive "${rest%%:*}" && touch "$tmp/${spec%%:*}") &
    done
    wait
    next=()
    for spec in "${pending[@]}"; do
      host="${spec%%:*}"
      rest="${spec#*:}"
      deadline="${rest#*:}"
      if [ -e "$tmp/$host" ]; then silent[$host]=0; else silent[$host]=$((${silent[$host]:-0} + 1)); fi
      if [ "${silent[$host]}" -ge 6 ]; then
        log "$host: confirmed dark after $((SECONDS - start))s"
      elif [ $((SECONDS - start)) -ge "$deadline" ]; then
        log "$host: DEADLINE ${deadline}s exceeded, still answering — proceeding anyway"
      else
        next+=("$spec")
      fi
    done
    rm -rf "$tmp"
    pending=("${next[@]}")
    [ ${#pending[@]} -gt 0 ] && sleep 10
  done
}

set -- $TARGETS
first="$1"
shift
rest="${first#*:}"
if answering "${first%%:*}" "${rest%%:*}"; then
  kill_host "${first%%:*}" "${rest%%:*}"
  confirm_dark "$first"
fi

wave=()
for spec in "$@"; do
  rest="${spec#*:}"
  answering "${spec%%:*}" "${rest%%:*}" && wave+=("$spec")
done
if [ ${#wave[@]} -gt 0 ]; then
  log "wave: ${#wave[@]} host(s) at once — ${wave[*]%%:*}"
  for spec in "${wave[@]}"; do
    rest="${spec#*:}"
    kill_host "${spec%%:*}" "${rest%%:*}" &
  done
  wait
  confirm_dark "${wave[@]}"
fi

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
