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
# THE COOK IS KITCHEN'S, asked directly (Daniel, 2026-11-21: "kitchen directly it is." —
# [[craig-v3-hop]]). Craig v3 cooks in its `kitchen` app, a netns sibling on 127.0.0.1:9000, and
# this script uses kitchen's own job API — the one the download page (ferret) and the bot use:
#   GET  /recordings/<id>   the jobs kitchen holds for a recording (find one of ours to go on with)
#   POST /jobs              {"id","jobType":"recording","from":"exporter","options":{...}}
#   GET  /jobs/<job>        poll: status idle|queued|running -> complete|error|cancelled
#   DELETE /jobs/<job>      drop the job and its cooked file once the archive holds it
# No access key, no rate limit, and no clash with the download page: ferret only ever looks at
# jobs whose `from` is `download-page`, so a person cooking on the page and this exporter never
# cancel each other's jobs. A job without a post-task leaves its zip in kitchen's output/, which
# this container reads READ-ONLY at $COOKED_DIR and unpacks from — no HTTP download. Kitchen
# keeps a job a day (JOB_EXPIRATION) and forgets every job when it restarts (SAVE_JOBS is not
# set); either way the next sweep simply cooks again. The contract is read from the pinned build
# (a5a6de69: apps/kitchen/src/index.ts, packages/types/src/kitchen.d.ts); an image bump diffs
# those files first (app/craig/image.nix), and checks.craig-exporter holds this script to it.
#
# State: $STATE_DIR/exported.txt (one id per line; '# reason' suffix on permanent skips) +
# target-folder existence as a second guard, and $STATE_DIR/cook-failures.txt (one line per cook
# that failed: '<id> <reason>'). Transient failures (kitchen restarting or unreachable, a cook
# still running at the ceiling, NFS hiccup) retry on the next sweep forever. A cook that FAILS —
# kitchen says `error`, or hands over a zip that does not read back — is asked again until it has
# failed $COOK_MAX_FAILURES times, then the recording is skipped for good with the last reason:
# retrying a cook that fails the same way every time would burn a CPU every two minutes forever.
# The loop never dies on one bad recording (hence no -e).
#
# WHAT IS OWED IS WRITTEN DOWN ([[craig-exporter-give-up-red]]; Daniel, 2026-11-21: "D1 a)",
# "D2 a)", "D3 a)"). A recording not archived $OWED_MINUTES after it ended — given up, still
# retried, or past Craig's expiry with no mark at all — is owed until it is archived or somebody
# gives it up by hand. $STATE_DIR/owed.txt says so at the start and the end of every sweep that
# read the database and the rec dir (write_owed), and msa2's recording-lane-check turns
# `services_recording-lane` red from it — `craig:<date>_<id>:<why>`, or `craig:exporter-stalled`
# when the list has not been written for two hours. The hand acts are this script's own
# subcommands, run in this container so the files stay uid 33's (hand_act, at the bottom).
#
# A RECORDING CRAIG CUT SHORT IS COOKED LIKE ANY OTHER (Daniel, 2026-11-21: "Cook it like any
# other"). When the bot starts it deletes the row of every recording that never ended — the bot
# was killed or crashed under it — DMs its owner that it "abruptly ended", and leaves its raw
# files until their expiry (apps/bot/src/modules/recorder/index.ts, checkForErroredRecordings, at
# a5a6de69). Kitchen cooks from the files alone (its recordingExists is the .ogg.info), so the
# sweep also takes every recording in the rec dir that has audio, no row and no write for
# $SETTLE_MINUTES minutes, dated by its last write and remembered in $STATE_DIR/cut-short.txt
# ('<id> <YYYY-MM-DD> <epoch found>'), so it stays owed after its files expire.
#
# Runs as uid 33 (www-data): Nextcloud's php-fpm co-owns everything it writes
# (share root is 33:33 setgid 2775; umask 002 here).
set -uo pipefail

POLL_INTERVAL="${POLL_INTERVAL:-120}"        # seconds between DB sweeps
SETTLE_MINUTES="${SETTLE_MINUTES:-2}"        # endedAt must be this old (bee1 contract)
COOK_POLL_SECONDS="${COOK_POLL_SECONDS:-5}"  # between two looks at a running cook
COOK_POLL_TRIES="${COOK_POLL_TRIES:-720}"    # x5s = 1h ceiling per sweep's wait on one cook
COOK_MAX_FAILURES="${COOK_MAX_FAILURES:-3}"  # failed cooks of one recording before it is given up
OWED_MINUTES="${OWED_MINUTES:-120}"          # not archived this long after it ended = owed (Daniel: 2 h)
MAX_SWEEPS="${MAX_SWEEPS:-0}"                # 0 = forever; checks.craig-exporter runs one
KITCHEN_URL="${KITCHEN_URL:-http://127.0.0.1:9000}"
JOB_FROM="exporter"                          # how this script's jobs are told from the page's
SHARE_DIR="${SHARE_DIR:-/recordings}"
REC_DIR="${REC_DIR:-/rec}"                   # craig's rec dir, mounted RO
COOKED_DIR="${COOKED_DIR:-/cooked}"          # kitchen's output dir, mounted RO
STATE_DIR="${STATE_DIR:-/state}"
export PGHOST="${PGHOST:-127.0.0.1}" PGPORT="${PGPORT:-5432}"
export PGUSER="${PGUSER:-craig}" PGDATABASE="${PGDATABASE:-craig}"
# PGPASSWORD arrives via the pod environment (sops)

STATE_FILE="$STATE_DIR/exported.txt"
FAILURES_FILE="$STATE_DIR/cook-failures.txt"
OWED_FILE="$STATE_DIR/owed.txt"
CUT_FILE="$STATE_DIR/cut-short.txt"
GIVEN_UP_BY_HAND="given up by hand"          # the reason hand_act writes; owed.txt leaves such an id out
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
# An id is matched as the line's first field, exactly — never as a pattern.
is_marked() { awk -v id="$1" '$1 == id { found = 1 } END { exit !found }' "$STATE_FILE" 2>/dev/null; }
failures()  { awk -v id="$1" '$1 == id { n++ } END { print n + 0 }' "$FAILURES_FILE" 2>/dev/null; }

# remember_cut <id> <YYYY-MM-DD> — a recording Craig cut short, written down once with when it was
# found: its raw files go at their expiry, and what is owed must outlive them.
remember_cut() {
  awk -v id="$1" '$1 == id { found = 1 } END { exit !found }' "$CUT_FILE" 2>/dev/null && return 0
  echo "$1 $2 $(date +%s)" >> "$CUT_FILE"
  log "[$1] Craig deleted its row — a recording cut short; it is cooked from its raw files"
}

# owed_line <date> <id> <why> — one line of owed.txt. An id that is not Craig's shape never reaches
# the file, whose words travel on to ntfy and mail: it is said as `- malformed-id`.
owed_line() {
  if [[ "$2" =~ ^[0-9A-Za-z]+$ ]]; then echo "${1}_$2 $3"; else echo "- malformed-id"; fi
}

# write_owed — owed.txt, which msa2's recording-lane-check reads (hosts/msa2/recording-lane-check:
# change the two together): a first line `# owed <epoch> <UTC time>`, then one line per recording
# owed, `<YYYY-MM-DD>_<id> <why>`, sorted. Owed: not archived $OWED_MINUTES after it ended — after it
# was found, for one Craig cut short — and not given up by hand. <why> is one word: the exporter's
# own give-up (cook-failed, cook-refused, rec-missing, malformed-id, or skipped for a reason this
# function does not know), errored (Craig marked it so; v3 never does, at a5a6de69) or not-archived
# (still retried, or past Craig's expiry with no mark at all). A give-up of an id that neither the
# database nor cut-short.txt holds is owed at once, dated `unknown`. Called by sweep, whose rows are
# in known/row_date/row_overdue/row_errored.
write_owed() {
  local -A marks=()
  local id st day found now
  now=$(date +%s)
  # every id's standing in exported.txt: archived beats given up by hand, which beats a give-up
  while read -r id st; do marks["$id"]=$st; done < <(awk -v hand="# $GIVEN_UP_BY_HAND" '
      NF == 0 { next }
      { id = $1; rest = substr($0, length($1) + 1); sub(/^ +/, "", rest) }
      rest == ""                    { st[id] = "archived"; next }
      st[id] == "archived"          { next }
      index(rest, hand) == 1        { st[id] = "hand"; next }
      st[id] == "hand"              { next }
      rest ~ /^# rec files missing/ { st[id] = "rec-missing"; next }
      rest ~ /^# cook refused/      { st[id] = "cook-refused"; next }
      rest ~ /^# cook failed/       { st[id] = "cook-failed"; next }
      rest ~ /^# malformed id/      { st[id] = "malformed-id"; next }
                                    { st[id] = "skipped" }
      END { for (i in st) print i, st[i] }' "$STATE_FILE")
  {
    echo "# owed $now $(date -u -d "@$now" '+%Y-%m-%dT%H:%M:%SZ')"
    {
      for id in "${!row_overdue[@]}"; do
        st=${marks["$id"]-}
        case "$st" in archived | hand) continue ;; esac
        if [[ -z "$st" ]]; then
          if [[ -n "${row_errored["$id"]-}" ]]; then st=errored; else st=not-archived; fi
        fi
        owed_line "${row_date["$id"]}" "$id" "$st"
      done
      while read -r id day found; do
        [[ -n "$id" && -z "${known["$id"]-}" && "$found" =~ ^[0-9]+$ ]] || continue
        (( now - found >= OWED_MINUTES * 60 )) || continue
        st=${marks["$id"]-}
        case "$st" in archived | hand) continue ;; esac
        owed_line "$day" "$id" "${st:-not-archived}"
      done < "$CUT_FILE"
      for id in "${!marks[@]}"; do
        case "${marks["$id"]}" in archived | hand) continue ;; esac
        [[ -z "${known["$id"]-}" ]] || continue
        awk -v id="$id" '$1 == id { found = 1 } END { exit !found }' "$CUT_FILE" && continue
        owed_line unknown "$id" "${marks["$id"]}"
      done
    } | sort -u
  } > "$OWED_FILE.new" && mv -f "$OWED_FILE.new" "$OWED_FILE" \
    || log "owed.txt not written — it ages, and the recording lane says exporter-stalled at two hours"
}

# kitchen <method> <path> [json] — kitchen's answer: its body, then a last line holding the HTTP
# code. Fails only when kitchen could not be asked at all (refused, timed out). Bodies arrive by
# --data-binary, so nothing of a request ever sits on a command line beyond the path.
kitchen() {
  local args=(-sS -m 30 -X "$1" -w $'\n%{http_code}')
  [[ -z "${3-}" ]] || args+=(-H 'Content-Type: application/json' --data-binary "$3")
  curl "${args[@]}" "$KITCHEN_URL$2"
}
code_of() { tail -n1 <<<"$1"; }
body_of() { head -n -1 <<<"$1"; }

# drop_job <job> — best effort: kitchen deletes the job and its cooked file. A failure costs disk
# for a day, until kitchen's own hourly clean-up passes the job's expiry.
drop_job() { kitchen DELETE "/jobs/$1" >/dev/null 2>&1 || true; }

# cook_failed <id> <job> <reason> — one failed cook is counted and its job dropped; at the
# ceiling the recording is given up. Returns 0 when it was given up (settled), 1 otherwise.
cook_failed() {
  local id="$1" job="$2" reason="$3" n
  drop_job "$job"
  echo "$id ${reason//$'\n'/ }" >> "$FAILURES_FILE"
  n=$(failures "$id")
  if (( n >= COOK_MAX_FAILURES )); then
    log "[$id] cook failed $n times, the last: $reason — permanent skip"
    mark "$id" "cook failed ${n}x: ${reason:0:200}"
    return 0
  fi
  log "[$id] cook failed ($n of $COOK_MAX_FAILURES): $reason (the next sweep cooks again)"
  return 1
}

# args: <id> <YYYY-MM-DD it ended — its last write, for a recording Craig cut short>
# returns 0 when settled (archived or permanently skipped), 1 on transient failure
export_one() {
  local id="$1" rec_date="$2"
  local info_file="$REC_DIR/$id.ogg.info"

  if [[ ! "$id" =~ ^[0-9A-Za-z]+$ ]]; then
    # Craig's ids are 12 of [0-9A-Za-z]; anything else would be read as a pattern and a path.
    log "[$id] not an id Craig makes — permanent skip"
    mark "$id" "malformed id"
    return 0
  fi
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

  # 1. a cook of ours that kitchen still holds — complete, or still going — else a new one
  local resp http job
  resp=$(kitchen GET "/recordings/$id") || { log "[$id] kitchen unreachable (transient)"; return 1; }
  http=$(code_of "$resp")
  if [[ "$http" != 200 ]]; then
    log "[$id] kitchen's job list HTTP $http: $(head -c 200 <<<"$(body_of "$resp")") (transient)"
    return 1
  fi
  job=$(body_of "$resp" | jq -r --arg from "$JOB_FROM" '
          [.jobs[]? | select(.from == $from and (.status | IN("idle", "queued", "running", "complete")))]
          | sort_by(.createdAt) | last | .id // empty' 2>/dev/null)
  if [[ -n "$job" ]]; then
    log "[$id] going on with kitchen's job $job"
  else
    local body
    body=$(jq -nc --arg id "$id" --arg from "$JOB_FROM" \
             '{id: $id, jobType: "recording", from: $from,
               options: {format: "flac", container: "zip", dynaudnorm: true}}')
    resp=$(kitchen POST /jobs "$body") || { log "[$id] kitchen unreachable (transient)"; return 1; }
    http=$(code_of "$resp")
    resp=$(body_of "$resp")
    case "$http" in
      200)
        job=$(jq -r '.id // empty' <<<"$resp" 2>/dev/null)
        if [[ -z "$job" ]]; then
          log "[$id] kitchen took the cook but named no job: $(head -c 200 <<<"$resp") (transient)"
          return 1
        fi
        log "[$id] cook started — kitchen's job $job"
        ;;
      404)
        # kitchen looks for <id>.ogg.info itself: expired between the check above and now
        log "[$id] kitchen has no such recording — permanent skip"
        mark "$id" "rec files missing (kitchen)"
        return 0
        ;;
      400)
        case "$resp" in
          *NOT_ACCEPTING_NEW_JOBS*)
            log "[$id] kitchen is starting or stopping (transient)"
            return 1
            ;;
          *'"Invalid '*)
            # kitchen refuses the request itself — it would refuse it every time
            log "[$id] kitchen refused the cook: $(head -c 200 <<<"$resp") — permanent skip"
            mark "$id" "cook refused: $(head -c 100 <<<"$(jq -r '.error // empty' <<<"$resp" 2>/dev/null)")"
            return 0
            ;;
        esac
        log "[$id] kitchen HTTP 400: $(head -c 200 <<<"$resp") (transient)"
        return 1
        ;;
      *)
        log "[$id] kitchen HTTP $http: $(head -c 200 <<<"$resp") (transient)"
        return 1
        ;;
    esac
  fi

  # 2. wait for it — and leave at once when the container is stopped
  local try status="" file="" reason=""
  for ((try = 1; try <= COOK_POLL_TRIES; try++)); do
    [[ -n "$stopping" ]] && { log "[$id] stopping — kitchen keeps cooking job $job, the next start goes on with it"; return 1; }
    if resp=$(kitchen GET "/jobs/$job"); then
      http=$(code_of "$resp")
      resp=$(body_of "$resp")
      if [[ "$http" == 200 ]]; then
        status=$(jq -r '.status // empty' <<<"$resp" 2>/dev/null)
        case "$status" in
          complete) file=$(jq -r '.outputFileName // empty' <<<"$resp" 2>/dev/null); break ;;
          error|cancelled) reason=$(jq -r '.failReason // "no reason given"' <<<"$resp" 2>/dev/null); break ;;
        esac
      elif [[ "$http" == 400 ]]; then
        # kitchen restarted and forgot its jobs
        log "[$id] kitchen no longer knows job $job (restarted?) — the next sweep cooks again (transient)"
        return 1
      else
        # An answer kitchen's route never gives (a 5xx, or a 404 after its API moved) is said at
        # once, never waited out: the recordings behind this one would wait the hour with it.
        log "[$id] kitchen answered HTTP $http for job $job: $(head -c 200 <<<"$resp") (transient)"
        return 1
      fi
    fi
    # kitchen not answering at all (restarting) is waited out, up to the ceiling
    sleep "$COOK_POLL_SECONDS" & wait $!
  done
  case "$status" in
    complete) ;;
    error)
      cook_failed "$id" "$job" "$reason"
      return
      ;;
    cancelled)
      # kitchen restarting (SERVICE_RESTARTING), a job past its day (JOB_EXPIRED), a cancel by hand
      log "[$id] job $job was cancelled: $reason (transient)"
      drop_job "$job"
      return 1
      ;;
    *)
      log "[$id] job $job not finished after $((COOK_POLL_TRIES * COOK_POLL_SECONDS))s (transient — kitchen keeps cooking, the next sweep goes on with it)"
      return 1
      ;;
  esac

  # 3. read the zip back (a cook failure when it does not), unpack it in a tmpdir on the SAME
  #    filesystem as the target, then rename atomically
  local zip="$COOKED_DIR/$file"
  if [[ ! "$file" =~ ^[A-Za-z0-9_-]+\.flac\.zip$ ]]; then
    cook_failed "$id" "$job" "kitchen named its output '${file:0:80}', not a <job>.flac.zip"
    return
  fi
  if [[ ! -r "$zip" ]]; then
    log "[$id] $file is not in $COOKED_DIR (transient — job $job dropped, the next sweep cooks again)"
    drop_job "$job"
    return 1
  fi
  if ! unzip -tq "$zip" >/dev/null 2>&1; then
    cook_failed "$id" "$job" "the cooked zip $file does not read back"
    return
  fi
  local tmp="$SHARE_DIR/.tmp/$id"
  rm -rf "$tmp" && mkdir -p "$tmp" || { log "[$id] tmpdir failed (transient)"; return 1; }
  if ! unzip -oq "$zip" -d "$tmp"; then
    log "[$id] unpacking onto the share failed (transient — job $job kept, the next sweep goes on with it)"
    rm -rf "$tmp"
    return 1
  fi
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
  drop_job "$job"
  # the counts of a recording now archived are history
  if (( $(failures "$id") > 0 )); then
    awk -v id="$id" '$1 != id' "$FAILURES_FILE" > "$FAILURES_FILE.new" && mv "$FAILURES_FILE.new" "$FAILURES_FILE"
  fi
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
# command returns, so every wait below is `sleep & wait` — `wait` is interruptible, a
# plain `sleep` is not — and the wait on a cook looks at $stopping between two polls.
#
# A kill remains SAFE here by construction and always was: export_one unpacks into
# $SHARE_DIR/.tmp/<id> on the same filesystem and lands it with an atomic `mv`, and each
# attempt starts by `rm -rf`-ing its own tmpdir. So a stop during a cook costs that
# unpacking, never a half-written recording in the archive — and kitchen keeps cooking, the
# next start goes on with the job. That is why this is a trap and not a longer leash: the
# right behaviour is to go NOW, not to finish.
stopping=""
trap 'stopping=1' TERM INT

# sweep — one read of Craig's database and one listing of its rec dir, then a cook for every
# recording that wants one, oldest first, with owed.txt written before the cooks and after them.
# A sweep that could read neither cooks nothing and leaves owed.txt as it was: a list written then
# would say "nothing owed" without having looked, so the list ages instead — and an unreadable rec
# dir would otherwise read as every recording's raw files gone, each given up for good.
sweep() {
  local rows names
  # EVERY row, every time — never a window. `LIMIT 25` (bee1's) worked until the 25 oldest ended
  # recordings of all time were all exported: from then on a new recording never entered the window
  # and the loop slept on, logging nothing (measured 2026-09-06 22:34Z–22:57Z: 32 ended, the 25
  # oldest marked, seven of Daniel's recordings invisible — [[craig-exporter-sweep-window]]). A cook
  # is asked only for what Craig still holds (`expiresAt`: an expired recording has no raw files to
  # cook); what is owed reads every row, expired or not; and the ids say which recordings in the
  # rec dir have lost theirs. A handful of rows a week, each judged by the database's own clock.
  rows=$(psql -t -A -F '|' -c "
    SELECT id,
           COALESCE(to_char(\"endedAt\" AT TIME ZONE 'UTC', 'YYYY-MM-DD'), ''),
           COALESCE(\"endedAt\" < NOW() - INTERVAL '${SETTLE_MINUTES} minutes', false),
           COALESCE(\"endedAt\" < NOW() - INTERVAL '${OWED_MINUTES} minutes', false),
           COALESCE(\"expiresAt\" > NOW(), false),
           COALESCE(\"errored\", false)
      FROM \"Recording\"
     ORDER BY \"endedAt\" ASC NULLS LAST;" 2>&1) || { log "psql sweep failed: $rows"; return 1; }
  # `ls`, not a glob: a glob over a folder it cannot read answers "no files"; a listing fails
  names=$(ls -1A -- "$REC_DIR" 2>&1) || { log "rec dir unread — nothing cooked: ${names:0:200}"; return 1; }

  local -A known=() row_date=() row_overdue=() row_errored=() cut=()
  local cook=() id rec_date settled overdue live errored name mt now
  while IFS='|' read -r id rec_date settled overdue live errored; do
    [[ -n "$id" ]] || continue
    known["$id"]=1
    row_date["$id"]=$rec_date
    [[ "$overdue" == t ]] && row_overdue["$id"]=1
    [[ "$errored" == t ]] && row_errored["$id"]=1
    [[ "$settled" == t && "$live" == t && "$errored" == f ]] && cook+=("$id")
  done <<<"$rows"

  now=$(date +%s)
  while IFS= read -r name; do
    [[ "$name" =~ ^([0-9A-Za-z]+)\.ogg\.info$ ]] || continue
    id=${BASH_REMATCH[1]}
    # Craig holds its row (the database says when it ended), or its audio was deleted on the
    # download page, which keeps the .info and removes the rest (ferret's deleteRecording)
    [[ -z "${known["$id"]-}" && -e "$REC_DIR/$id.ogg.data" ]] || continue
    mt=$(stat -c %Y -- "$REC_DIR/$id.ogg.data" 2>/dev/null) || continue
    (( now - mt >= SETTLE_MINUTES * 60 )) || continue   # written to minutes ago: not settled yet
    cut["$id"]=$mt
    remember_cut "$id" "$(date -u -d "@$mt" +%F)"
  done <<<"$names"

  write_owed
  for id in "${cook[@]}"; do
    [[ -n "$stopping" ]] && return 0
    is_marked "$id" && continue
    export_one "$id" "${row_date["$id"]}" || true
  done
  while read -r mt id; do
    [[ -n "$id" ]] || continue
    [[ -n "$stopping" ]] && return 0
    is_marked "$id" && continue
    export_one "$id" "$(date -u -d "@$mt" +%F)" || true   # dated by its last write
  done < <(for id in "${!cut[@]}"; do echo "${cut["$id"]} $id"; done | sort -n)
  write_owed
}

# hand_act retry|give-up <id> — the two acts that take a recording off owed.txt (docs/dnd-pipeline/
# README.md, «When the recording lane is red»), run in this container so the files stay uid 33's:
#   docker exec craig-exporter /export-recordings.sh retry <id>    — cooked again at the next sweep
#   docker exec craig-exporter /export-recordings.sh give-up <id>  — owed no more; its audio is kept
# An archived recording is refused both: nothing is owed, and the ingest has taken it off the share,
# so a second cook would land the session twice. A retry rewrites the two files while a sweep may be
# appending to them, which can lose that sweep's line; the target folder still guards an archive.
hand_act() {
  local act="$1" id="${2-}" f
  if [[ $# -ne 2 || ! "$id" =~ ^[0-9A-Za-z]+$ ]]; then
    echo "usage: export-recordings.sh retry|give-up <recording id: letters and digits>" >&2
    return 2
  fi
  touch "$STATE_FILE" "$FAILURES_FILE" || return 1
  if awk -v id="$id" '$1 == id && NF == 1 { found = 1 } END { exit !found }' "$STATE_FILE"; then
    echo "$id is archived — nothing is owed, and a second cook would land it twice" >&2
    return 1
  fi
  case "$act" in
    retry)
      for f in "$STATE_FILE" "$FAILURES_FILE"; do
        awk -v id="$id" '$1 != id' "$f" > "$f.new" && mv -f "$f.new" "$f" || return 1
      done
      echo "$id: its marks and failed cooks are gone — the next sweep cooks it, while Craig holds its raw files"
      ;;
    give-up)
      if awk -v line="$id # $GIVEN_UP_BY_HAND" 'index($0, line) == 1 { found = 1 } END { exit !found }' "$STATE_FILE"; then
        echo "$id was given up by hand already"
      else
        mark "$id" "$GIVEN_UP_BY_HAND" || return 1
        echo "$id: given up by hand — owed no more and never cooked again; its raw files stay until Craig's expiry"
      fi
      ;;
  esac
}

main() {
  mkdir -p "$STATE_DIR" "$SHARE_DIR/.tmp"
  touch "$STATE_FILE" "$FAILURES_FILE" "$CUT_FILE"
  log "exporter up — share=$SHARE_DIR rec=$REC_DIR cooked=$COOKED_DIR kitchen=$KITCHEN_URL poll=${POLL_INTERVAL}s settle=${SETTLE_MINUTES}m owed=${OWED_MINUTES}m"
  local sweeps=0
  while [[ -z "$stopping" ]]; do
    sweep || true
    [[ -n "$stopping" ]] && break
    if (( MAX_SWEEPS > 0 && ++sweeps >= MAX_SWEEPS )); then
      log "$sweeps sweep(s) done — exporter stopping (MAX_SWEEPS)"
      return 0
    fi
    # `sleep & wait` — NOT a bare sleep: bash runs a trap only after the foreground
    # command returns, so a bare `sleep 120` would hold the stop for up to the poll
    # interval. `wait` returns as soon as the trapped signal arrives.
    sleep "$POLL_INTERVAL" & wait $!
  done
  log "SIGTERM received — exporter stopping"
}

case "${1-}" in
  "") main ;;
  retry | give-up) hand_act "$@" ;;
  *) echo "usage: export-recordings.sh [retry|give-up <recording id>]" >&2; exit 2 ;;
esac
