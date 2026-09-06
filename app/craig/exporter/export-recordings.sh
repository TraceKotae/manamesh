#!/bin/bash
# app/craig/exporter — the UNIVERSAL recording archiver.
#
# Every ended Craig recording is cooked (per-track FLAC, zip, loudness-
# normalized) and placed on the recordings share as
#     $SHARE_DIR/craig/<guild>/<channel>/<YYYY-MM-DD>_<id>/
#         1-<speaker>.flac ... info.txt raw.dat
# Nextcloud surfaces the share as external storage (the human view); pipelines
# (dnd transcription, ...) consume it by watching their channels' subtrees.
# Deliberately NO selection / campaign / dnd logic here — that belongs to the
# consumers (Daniel's design, 2026-06-11).
#
# Mechanics are the bee1 export script's (old pipeline repo, scripts/
# bee1-export-recordings.sh) minus its tailscale-resolve, WebDAV-upload and
# n8n-webhook stages: everything is pod-local — postgres and the cook API are
# netns siblings on 127.0.0.1, the rec dir and the share are bind-mounts.
#
# State: $STATE_DIR/exported.txt (one id per line; '# reason' suffix on
# permanent skips) + target-folder existence as a second guard. Transient
# failures (craig restarting, cook timeout, NFS hiccup) retry on the next
# sweep forever; permanent ones (rec files expired, key rejected) are recorded
# and never retried. The loop never dies on one bad recording (hence no -e).
#
# Runs as uid 33 (www-data): Nextcloud's php-fpm co-owns everything it writes
# (share root is 33:33 setgid 2775; umask 002 here).
set -uo pipefail

POLL_INTERVAL="${POLL_INTERVAL:-120}"      # seconds between DB sweeps
SETTLE_MINUTES="${SETTLE_MINUTES:-2}"      # endedAt must be this old (bee1 contract)
COOK_POLL_TRIES="${COOK_POLL_TRIES:-720}"  # x5s = 1h ceiling per cook attempt
CRAIG_API="${CRAIG_API:-http://127.0.0.1:5029}"
SHARE_DIR="${SHARE_DIR:-/recordings}"
REC_DIR="${REC_DIR:-/rec}"                 # craig's rec dir, mounted RO
STATE_DIR="${STATE_DIR:-/state}"
export PGHOST="${PGHOST:-127.0.0.1}" PGPORT="${PGPORT:-5432}"
export PGUSER="${PGUSER:-craig}" PGDATABASE="${PGDATABASE:-craig}"
# PGPASSWORD arrives via the pod environment (sops)

STATE_FILE="$STATE_DIR/exported.txt"
umask 002

log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }

# Discord guild/channel names -> safe, readable path components
sanitize() {
  local s="${1//\//_}"
  s=$(printf '%s' "$s" | tr -c 'A-Za-z0-9._ -' '_')
  s="${s#"${s%%[! ]*}"}"   # trim leading spaces
  s="${s%"${s##*[! ]}"}"   # trim trailing spaces
  s="${s#.}"               # no hidden dirs from leading dots
  printf '%s' "${s:-unknown}"
}

mark()      { echo "$1${2:+ # $2}" >> "$STATE_FILE"; }
is_marked() { grep -qE "^$1( |$)" "$STATE_FILE" 2>/dev/null; }

# args: <id> <accessKey> <YYYY-MM-DD of endedAt>
# returns 0 when settled (archived or permanently skipped), 1 on transient failure
export_one() {
  local id="$1" key="$2" rec_date="$3"
  local info_file="$REC_DIR/$id.ogg.info"

  if [[ ! -r "$info_file" ]]; then
    log "[$id] rec files missing (expired before export?) — permanent skip"
    mark "$id" "rec files missing"
    return 0
  fi

  local guild channel
  guild=$(jq -r '.guildExtra.name // .guild // empty' "$info_file" 2>/dev/null)
  channel=$(jq -r '.channelExtra.name // .channel // empty' "$info_file" 2>/dev/null)
  [[ -n "$guild" ]] || guild=$(jq -r '.guildExtra.id // "unknown-guild"' "$info_file" 2>/dev/null)
  [[ -n "$channel" ]] || channel=$(jq -r '.channelExtra.id // "unknown-channel"' "$info_file" 2>/dev/null)

  local target
  target="$SHARE_DIR/craig/$(sanitize "$guild")/$(sanitize "$channel")/${rec_date}_${id}"
  if [[ -e "$target" ]]; then
    log "[$id] target exists — marking done"
    mark "$id"
    return 0
  fi

  # 1. trigger the cook (async server-side; 429 = already cooking, fine)
  local resp http
  resp=$(curl -sS -m 30 -w $'\n%{http_code}' -X POST \
           -H 'Content-Type: application/json' \
           -d '{"format":"flac","container":"zip","dynaudnorm":true}' \
           "$CRAIG_API/api/recording/$id/cook?key=$key") || {
    log "[$id] cook POST failed (transient)"
    return 1
  }
  http=$(tail -n1 <<<"$resp")
  resp=$(head -n -1 <<<"$resp")
  case "$http" in
    200) ;;
    429) log "[$id] cook already in progress — polling" ;;
    403|404|410)
      log "[$id] cook rejected HTTP $http: $resp — permanent skip"
      mark "$id" "cook HTTP $http"
      return 0
      ;;
    *)
      log "[$id] cook POST HTTP $http: $resp (transient)"
      return 1
      ;;
  esac

  # 2. poll until cooked
  local try file=""
  for ((try = 1; try <= COOK_POLL_TRIES; try++)); do
    resp=$(curl -sS -m 30 "$CRAIG_API/api/recording/$id/cook?key=$key") || resp=""
    if [[ "$(jq -r '.ready // false' <<<"$resp" 2>/dev/null)" == "true" ]]; then
      file=$(jq -r '.download.file // empty' <<<"$resp" 2>/dev/null)
      break
    fi
    sleep 5
  done
  if [[ -z "$file" ]]; then
    log "[$id] cook not ready after $((COOK_POLL_TRIES * 5))s (transient — server keeps cooking, next sweep re-polls)"
    return 1
  fi

  # 3. download + unpack in a tmpdir on the SAME filesystem, then atomic rename
  local tmp="$SHARE_DIR/.tmp/$id"
  rm -rf "$tmp" && mkdir -p "$tmp" || { log "[$id] tmpdir failed (transient)"; return 1; }
  if ! curl -sS -f -m 3600 -o "$tmp/recording.zip" "$CRAIG_API/dl/$file"; then
    log "[$id] download failed (transient)"
    rm -rf "$tmp"
    return 1
  fi
  if ! unzip -oq "$tmp/recording.zip" -d "$tmp"; then
    log "[$id] unzip failed (transient)"
    rm -rf "$tmp"
    return 1
  fi
  rm -f "$tmp/recording.zip"
  # The completeness marker ([[recording-pipeline-pokes]], ADR-0027 amendment): written
  # INSIDE the tmpdir so it arrives with the atomic rename below, never ahead of the
  # audio. recording-ingest skips its 10-min settle wait for a folder carrying it
  # (and strips it before committing). A failed write only costs the wait.
  : > "$tmp/.complete" || log "[$id] .complete marker not written (ingest settles instead)"
  mkdir -p "$(dirname "$target")"
  if ! mv "$tmp" "$target"; then
    log "[$id] final rename failed (transient)"
    rm -rf "$tmp"
    return 1
  fi
  mark "$id"
  log "[$id] archived -> ${target#"$SHARE_DIR"/}"
  # The poke: one write+close on the share-root flag. msa2's recording-ingest.path
  # watches it (inotify through the NFS client this container and the host share)
  # and starts the ingest at once. The content is never read — a poke carries zero
  # capability. A failed write costs latency only: the 5-min timer collects it.
  printf '%s\n' "${target#"$SHARE_DIR"/}" > "$SHARE_DIR/craig/.poke" \
    || log "[$id] poke flag write failed — recording-ingest's timer will collect it"
  return 0
}

# ⭐ WHY THIS SCRIPT TRAPS SIGTERM (2026-09-05, [[msa2-shutdown-no-dataloss]]).
# This script is the container's PID 1, and a PID 1 only receives a signal it has
# INSTALLED A HANDLER FOR — the kernel discards the rest. Bash without a trap catches
# only SIGINT and SIGCHLD (measured: `SigCgt: 0000000000010002` on the running
# container), so `docker stop`'s SIGTERM was discarded and the exporter was SIGKILLed
# at the grace period on all nine stop passes in the journal, burning the full wait
# every time. The trap alone is not enough: bash defers a trap until the FOREGROUND
# command returns, so the poll below is `sleep & wait` — `wait` is interruptible, a
# plain `sleep` is not.
#
# A kill remains SAFE here by construction and always was: export_one downloads and
# unpacks into $SHARE_DIR/.tmp/<id> on the same filesystem and lands it with an atomic
# `mv`, and each attempt starts by `rm -rf`-ing its own tmpdir. So a stop during a cook
# costs that download, never a half-written recording in the archive — which is why this
# is a trap and not a longer leash: the right behaviour is to go NOW, not to finish.
stopping=""
trap 'stopping=1' TERM INT

main() {
  mkdir -p "$STATE_DIR" "$SHARE_DIR/.tmp"
  touch "$STATE_FILE"
  log "exporter up — share=$SHARE_DIR rec=$REC_DIR poll=${POLL_INTERVAL}s settle=${SETTLE_MINUTES}m"
  local rows id key rec_date
  while [[ -z "$stopping" ]]; do
    # The sweep is EVERY unexpired ended recording, oldest first — never a fixed number
    # of the oldest. `LIMIT 25` (bee1's) worked until the 25 oldest ended recordings of
    # all time were all exported: from then on a new recording never entered the window
    # and the loop slept on, logging nothing (measured 2026-09-06 22:34Z–22:57Z: 32
    # ended, the 25 oldest marked, seven of Daniel's recordings invisible —
    # [[craig-exporter-sweep-window]]). `expiresAt` bounds it to what Craig still holds
    # (7 days): an expired recording has no rec files to cook and needs no mark.
    rows=$(psql -t -A -F '|' -c "
      SELECT id, \"accessKey\",
             to_char(\"endedAt\" AT TIME ZONE 'UTC', 'YYYY-MM-DD')
        FROM \"Recording\"
       WHERE \"endedAt\" IS NOT NULL
         AND \"errored\" = false
         AND \"endedAt\" < NOW() - INTERVAL '${SETTLE_MINUTES} minutes'
         AND \"expiresAt\" > NOW()
       ORDER BY \"endedAt\" ASC;" 2>&1) || { log "psql sweep failed: $rows"; rows=""; }
    while IFS='|' read -r id key rec_date; do
      [[ -n "$id" ]] || continue
      [[ -n "$stopping" ]] && break
      is_marked "$id" && continue
      export_one "$id" "$key" "$rec_date" || true
    done <<<"$rows"
    [[ -n "$stopping" ]] && break
    # `sleep & wait` — NOT a bare sleep: bash runs a trap only after the foreground
    # command returns, so a bare `sleep 120` would hold the stop for up to the poll
    # interval. `wait` returns as soon as the trapped signal arrives.
    sleep "$POLL_INTERVAL" & wait $!
  done
  log "SIGTERM received — exporter stopping"
}

main
