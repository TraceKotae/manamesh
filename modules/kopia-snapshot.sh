# kopia-snapshot — one kopia snapshot that says, while it runs, how far it is
# ([[kopia-backup-progress]], ADR-0011's amendment of 2026-12-02). Built by modules/kopia-client.nix,
# which sets KOPIA_SNAPSHOT_HOST (this box's name) and KOPIA_SNAPSHOT_KOPIA (the kopia-mesh wrapper)
# ahead of this text; the gate's kopia-progress check runs this same text against a repository of
# its own by setting both.
#
#   kopia-snapshot --job JOB --dir DIR --part K/N PATH          snapshot PATH, the K-th source of N
#   kopia-snapshot --job JOB --dir DIR --step STEP [--box BOX]  say which step the job is on
#
# DIR/JOB.json says where the job stands, in one JSON object (schema kopia-progress/v1):
#   step   ask (waiting for the backup box) · stop · snapshot · away (another box's own unit takes
#          its snapshot now; `box` names it) · start
#   at     when the step began, epoch seconds
#   and for a snapshot: path, part, parts, and `before` — the files and links of this source's
#   snapshot before, the count to measure against (null where there is none), with `unread`
#   saying why when it could not be read.
# DIR/JOB.log is kopia's stderr while that snapshot runs: its progress line, rewritten in place
# with \r every second, and its own lines. hoststats reads both on msa2 and works out how far.
#
# ⭐ The snapshot never depends on any of it.
#   * kopia writes to a FILE, never through a pipe: Go ends a program whose stderr pipe broke
#     unless it handles SIGPIPE, and kopia does not (read 2026-12-02 in go1.26's os/signal docs and
#     in kopia 0.23.1's source), so a reader that died would have killed the backup.
#   * A file that cannot be written leaves the snapshot to run as it did before this helper, with
#     no --progress, and says so in the journal.
#   * The query for the count before is bounded (30 s) and can only cost the wall its fraction.
#   * The exit is kopia's own.
#
# Why these flags (kopia 0.23.1, cli/cli_progress.go, snapshot/upload/upload_estimator.go):
#   --progress                  its default is on only when stdout is a terminal, so off here
#   --progress-update-interval  300 ms by default; once a second is plenty for a 5 s reader
#   --progress-estimation-type=rough
#                               --progress also starts kopia's own estimate, and the default,
#                               classic, walks the whole tree a second time while the snapshot
#                               runs — inside the window the service is stopped. rough reads
#                               the filesystem's counts and walks nothing; its percent is not
#                               used (on /tank/nextcloud it would end near 87 %, measured).
#
# What "how far" counts (Daniel, 2026-12-02: "2. ok"): the files and links kopia has gone
# through — hashed plus found cached, both in its line — of the files and links the snapshot
# before held. kopia's progress counts a symlink among them and a snapshot's summary keeps
# `symlinks` apart from `files`, so `before` is the two summed; the gate holds the final count
# equal to the summary of the snapshot the run made.

: "${KOPIA_SNAPSHOT_HOST:?kopia-snapshot: KOPIA_SNAPSHOT_HOST is not set}"
: "${KOPIA_SNAPSHOT_KOPIA:?kopia-snapshot: KOPIA_SNAPSHOT_KOPIA is not set}"
host=$KOPIA_SNAPSHOT_HOST
kopia=$KOPIA_SNAPSHOT_KOPIA

usage() {
  echo "usage: kopia-snapshot --job JOB --dir DIR --part K/N PATH" >&2
  echo "       kopia-snapshot --job JOB --dir DIR --step ask|stop|away|start [--box BOX]" >&2
  exit 2
}

job="" dir="" part="" step="" box=""
while [ $# -gt 0 ]; do
  case "$1" in
    --job | --dir | --part | --step | --box)
      [ $# -ge 2 ] || usage
      case "$1" in
        --job) job=$2 ;;
        --dir) dir=$2 ;;
        --part) part=$2 ;;
        --step) step=$2 ;;
        --box) box=$2 ;;
      esac
      shift 2
      ;;
    --) shift; break ;;
    -*) usage ;;
    *) break ;;
  esac
done

[[ $job =~ ^[a-z0-9][a-z0-9-]*$ ]] || usage
[[ $dir == /* ]] || usage

# The job's state, written whole or not at all. A state that cannot be written costs the wall
# its word on this job and nothing else.
write_state() {
  local tmp="$dir/.$job.json.tmp"
  if mkdir -p "$dir" 2>/dev/null && printf '%s\n' "$1" 2>/dev/null >"$tmp" \
    && mv -f "$tmp" "$dir/$job.json" 2>/dev/null; then
    return 0
  fi
  echo "kopia-snapshot: could not write $dir/$job.json — the wall cannot say where $job stands" >&2
  return 0
}

if [ -n "$step" ]; then
  if [ $# -ne 0 ] || [ -n "$part" ]; then usage; fi
  case "$step" in
    ask | stop | start) if [ -n "$box" ]; then usage; fi ;;
    away) [[ $box =~ ^[a-z0-9][a-z0-9-]*$ ]] || usage ;;
    *) usage ;;
  esac
  write_state "$(jq -nc --arg job "$job" --arg host "$host" --arg step "$step" --arg box "$box" \
    --argjson at "$(date +%s)" \
    '{schema: "kopia-progress/v1", job: $job, host: $host, at: $at, step: $step}
     + (if $box == "" then {} else {box: $box} end)')"
  exit 0
fi

if [ $# -ne 1 ] || [ -n "$box" ]; then usage; fi
[[ $part =~ ^([1-9][0-9]*)/([1-9][0-9]*)$ ]] || usage
k=${BASH_REMATCH[1]}
n=${BASH_REMATCH[2]}
if [ "$k" -gt "$n" ]; then usage; fi
path=$1
log="$dir/$job.log"
started=$(date +%s)

# The count to measure against: this source's snapshot before, in kopia's own record. A source
# with no snapshot before has nothing to measure against, which is no fault.
before=null
why=""
if listed=$(timeout 30 "$kopia" snapshot list "$path" --json 2>/dev/null); then
  if ! before=$(printf '%s' "$listed" | jq -c '
      if type != "array" then error("not a list")
      elif length == 0 then null
      else sort_by(.startTime) | last | .rootEntry.summ
        | if type == "object" and (.files | type) == "number"
          then .files + (.symlinks // 0) else error("no summary") end
      end' 2>/dev/null); then
    before=null
    why="the snapshot before could not be read"
  fi
else
  why="the snapshot before could not be listed"
fi

# The log is emptied BEFORE the state names this snapshot, so a reader never pairs the new state
# with the last run's log.
progress=0
if mkdir -p "$dir" 2>/dev/null && { : >"$log"; } 2>/dev/null; then
  progress=1
else
  why="kopia's progress could not be written"
fi

write_state "$(jq -nc --arg job "$job" --arg host "$host" --arg path "$path" --arg why "$why" \
  --argjson at "$started" --argjson part "$k" --argjson parts "$n" --argjson before "$before" \
  '{schema: "kopia-progress/v1", job: $job, host: $host, at: $at, step: "snapshot",
    path: $path, part: $part, parts: $parts, before: $before}
   + (if $why == "" then {} else {unread: $why} end)')"

# kopia's progress line in full: what the replay below takes off a line, and what hoststats reads
# the counts from (hosts/msa2/hoststats/hoststats.py, KOPIA_LINE — the gate holds the two to the
# line kopia really prints). Its own log lines are written to the same stderr with no regard for
# the line, so one can arrive glued to its end.
line_re='^ . ([0-9]+) hashing, ([0-9]+) hashed \([^()]*\), ([0-9]+) cached \([^()]*\), uploaded ([^ ]+ [^ ,(]+)( \([0-9]+ fatal errors\))?( \([0-9]+ errors ignored\))?(, estimating\.\.\.|, estimated [^ ]+ [^ ]+ \([0-9.]+%\) [^ ]+ left)? *'

# kopia's own lines go to the journal, where they went before this helper; its progress line is one
# terminal line rewritten in place, so it goes once, at the end, as a sentence.
replay() {
  local seg rest last=""
  while IFS= read -r seg || [ -n "$seg" ]; do
    if [[ $seg =~ $line_re ]]; then
      last=$seg
      rest=${seg:${#BASH_REMATCH[0]}}
    else
      rest=$seg
    fi
    if [ -n "${rest//[[:space:]]/}" ]; then printf '%s\n' "$rest" >&2; fi
  done < <(tr '\r' '\n' <"$log")
  if [[ $last =~ $line_re ]]; then
    local said
    case "$before" in
      null) said=${why:-no snapshot before to measure against} ;;
      *) said="the snapshot before held $before" ;;
    esac
    printf '==> %s files and links gone through (%s hashed, %s cached), %s uploaded — %s\n' \
      "$((BASH_REMATCH[2] + BASH_REMATCH[3]))" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}" \
      "${BASH_REMATCH[4]}" "$said" >&2
  else
    echo "==> kopia left no progress line for $path" >&2
  fi
}

rc=0
if [ "$progress" = 1 ]; then
  "$kopia" --progress --progress-update-interval=1s --progress-estimation-type=rough \
    snapshot create "$path" 2>>"$log" || rc=$?
  replay
else
  echo "kopia-snapshot: cannot write $log — $path is snapshotted without saying how far it is" >&2
  "$kopia" snapshot create "$path" || rc=$?
fi
exit "$rc"
