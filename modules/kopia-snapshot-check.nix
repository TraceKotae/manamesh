# checks.kopia-progress — how far a backup is, fired in the build ([[kopia-backup-progress]],
# ADR-0011's amendment of 2026-12-02). The hosts' own kopia snapshots a tree into a repository of
# the build's own through `kopia-snapshot` (modules/kopia-snapshot.sh) as msa2 and nas run it, and
# hoststats' own reader reads what that left. kopia's progress line is human output that kopia moves
# when it likes, and the press moves kopia; this is where a move to a line in other words reds,
# before any box runs it (Daniel, 2026-12-02: "1. ok" — the departure, named before it was built).
#
#   * kopia's line, measured from the other side: the files and links its last line says it went
#     through equal the summary of the snapshot it made (files + symlinks), on a first run and on a
#     run after changes; the count the helper wrote to measure against is the summary before; and
#     hoststats' backup_reading turns the two into the fraction the wall draws.
#   * the helper's own branches, with a stand-in kopia: kopia's own lines reach the journal and its
#     progress line does not, a log line glued to the progress line still does, the exit is kopia's,
#     a snapshot list that fails, answers garbage or answers nothing leaves the snapshot to run, and
#     a progress file that cannot be written leaves it to run without --progress.
#   * every backup unit on msa2 and nas snapshots through the helper, and none around it.
#   * THE TEETH, on every run (the craig-exporter idiom): a hoststats whose line is broken must fail
#     to read the real log, and a helper whose line is broken must let the progress line into the
#     journal. A mutant whose sed no longer finds its line reds here too.
#
# What it cannot see: the kopia server and the mesh (the repository is a local one), the tank's
# NFS between nas and msa2 (measured 2026-12-02, the task's Log), and the boxes' uids.
{ pkgs, kopia, snapshot, hoststats, unitScripts }:
let
  scripts = pkgs.linkFarm "kopia-backup-unit-scripts"
    (map (u: { name = "${u.name}.sh"; path = pkgs.writeText "${u.name}.sh" u.script; }) unitScripts);

  # A stand-in kopia for the helper's own branches: STUB_LIST decides what `snapshot list` answers,
  # STUB_RC the snapshot's exit, and STUB_NOPROGRESS=1 refuses --progress, which the helper must
  # not pass where no progress can be written. Its stderr is kopia's shape, a glued log line among it.
  stub = pkgs.writeShellScript "kopia-stub" ''
    case "$*" in
      *"snapshot list"*)
        case "''${STUB_LIST:-ok}" in
          ok) echo '[{"startTime": "2026-12-01T03:05:00Z", "rootEntry": {"summ": {"files": 1, "symlinks": 0}}},
                     {"startTime": "2026-12-02T03:05:00Z", "rootEntry": {"summ": {"files": 40, "symlinks": 2}}}]' ;;
          fail) exit 1 ;;
          garbage) echo 'not json' ;;
          empty) echo '[]' ;;
        esac ;;
      *"snapshot create"*)
        if [ "''${STUB_NOPROGRESS:-}" = 1 ]; then
          case "$*" in *--progress*) echo "stub: --progress where none can be written" >&2; exit 9 ;; esac
        fi
        printf 'Snapshotting root@stub:/src ...\n' >&2
        printf '\r | 1 hashing, 2 hashed (1 KB), 3 cached (1 KB), uploaded 1 B, estimating...' >&2
        printf '\r / 0 hashing, 10 hashed (1 KB), 30 cached (1 KB), uploaded 1 B, estimating...WARN glued to the line\n' >&2
        printf '\r * 0 hashing, 12 hashed (1 KB), 30 cached (1 KB), uploaded 2 B, estimating...\n' >&2
        printf 'Created snapshot with root k1 and ID 2 in 0s\n' >&2
        exit "''${STUB_RC:-0}" ;;
      *) echo "stub: unexpected kopia $*" >&2; exit 64 ;;
    esac
  '';

  # hoststats' reader, asked about a log and a state the way the collector asks on msa2.
  reader = pkgs.writeText "kopia-progress-reader.py" ''
    import importlib.util, json, sys
    path, directory, job, since, want_before, want_done = sys.argv[1:7]
    spec = importlib.util.spec_from_file_location("hoststats", path)
    hs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hs)
    done = hs.kopia_done(open(f"{directory}/{job}.log", encoding="utf-8", errors="replace").read())
    if want_done == "none":
        sys.exit(0 if done is None else f"a broken line still read {done}")
    if done != int(want_done):
        sys.exit(f"kopia's last line says {done} files and links, its snapshot holds {want_done}")
    hs.KOPIA_PROGRESS = directory
    state = json.load(open(f"{directory}/{job}.json"))
    degraded = []
    got = hs.backup_reading(job, int(since), degraded, now=state["at"] + 1)
    before = None if want_before == "null" else int(want_before)
    want = {"step": "snapshot", "host": "checkhost", "path": state["path"], "part": state["part"],
            "parts": state["parts"], "before": before, "done": done}
    if before:
        want["p"] = round(min(1.0, done / before), 4)
    if got != want or degraded:
        sys.exit(f"backup_reading: {json.dumps(got)} {degraded}, wanted {json.dumps(want)}")
    print(f"ok: {job} read as {json.dumps(got)}")
  '';
in
pkgs.runCommand "kopia-progress-check"
  {
    nativeBuildInputs = [ pkgs.jq pkgs.python3 ];
    env.KOPIA = "${kopia}/bin/kopia";
    env.SNAP = "${snapshot}/bin/kopia-snapshot";
    env.SNAP_TEXT = "${./kopia-snapshot.sh}";
    env.HOSTSTATS = "${hoststats}";
    env.SCRIPTS = "${scripts}";
    env.STUB = "${stub}";
    env.READER = "${reader}";
    env.PYTHONDONTWRITEBYTECODE = "1";
  }
  ''
    set -euo pipefail
    fail() { echo "FAIL: $*" >&2; exit 1; }
    w=$TMPDIR/w
    mkdir -p "$w"/src "$w"/repo "$w"/cfg "$w"/cache "$w"/logs "$w"/home "$w"/prog
    export HOME=$w/home KOPIA_PASSWORD=check KOPIA_CONFIG_PATH=$w/cfg/repo.config \
      KOPIA_CACHE_DIRECTORY=$w/cache KOPIA_LOG_DIR=$w/logs KOPIA_CHECK_FOR_UPDATES=false \
      KOPIA_SNAPSHOT_HOST=checkhost

    # ── every backup unit snapshots through the helper, and none around it
    n=0
    for f in "$SCRIPTS"/*.sh; do
      n=$((n + 1))
      grep -q '/bin/kopia-snapshot --job ' "$f" || fail "$(basename "$f") does not go through kopia-snapshot"
      if grep -q 'snapshot create' "$f"; then
        fail "$(basename "$f") snapshots around kopia-snapshot: $(grep -m1 'snapshot create' "$f")"
      fi
    done
    [ "$n" -ge 20 ] || fail "only $n backup units reached the check"
    echo "ok: $n backup units on msa2 and nas snapshot through kopia-snapshot"

    # ── kopia's line, from the other side: the hosts' own kopia, a repository of the build's own
    "$KOPIA" repository create filesystem --path="$w/repo" --override-hostname=checkhost \
      --override-username=root >"$w/create.out" 2>&1 || fail "no repository: $(cat "$w/create.out")"
    for d in $(seq 1 12); do
      mkdir -p "$w/src/d$d"
      for f in $(seq 1 80); do printf 'file %s of %s\n' "$f" "$d" >"$w/src/d$d/f$f"; done
    done
    ln -s d1/f1 "$w/src/link1"
    ln -s d2 "$w/src/linkdir"
    head -c 3000000 /dev/urandom >"$w/src/big"
    summ() {
      "$KOPIA" snapshot list "$w/src" --json \
        | jq 'sort_by(.startTime) | last | .rootEntry.summ | .files + (.symlinks // 0)'
    }
    export KOPIA_SNAPSHOT_KOPIA=$KOPIA

    t1=$(date +%s)
    "$SNAP" --job check --dir "$w/prog" --part 1/2 "$w/src" 2>"$w/journal1" \
      || fail "the first snapshot failed: $(cat "$w/journal1")"
    after1=$(summ)
    jq -e '.step == "snapshot" and .part == 1 and .parts == 2 and .before == null
           and (has("unread") | not)' "$w/prog/check.json" >/dev/null \
      || fail "a first snapshot's state: $(cat "$w/prog/check.json")"
    grep -q '^Created snapshot with root ' "$w/journal1" || fail "kopia's own line is not in the journal: $(cat "$w/journal1")"
    if grep -q ' hashing, ' "$w/journal1"; then fail "kopia's progress line reached the journal"; fi
    grep -q "^==> $after1 files and links gone through" "$w/journal1" \
      || fail "the journal's sentence does not count the $after1 the snapshot holds: $(grep '^==>' "$w/journal1" || true)"
    python3 "$READER" "$HOSTSTATS" "$w/prog" check "$t1" null "$after1"

    printf 'changed\n' | tee "$w/src/d3/f1" "$w/src/d3/f2" "$w/src/d4/f9" >/dev/null
    for f in $(seq 1 7); do printf 'new %s\n' "$f" >"$w/src/d5/new$f"; done
    rm -f "$w/src/d6/f1" "$w/src/d6/f2" "$w/src/d6/f3"
    ln -s d7/f7 "$w/src/link2"
    t2=$(date +%s)
    "$SNAP" --job check --dir "$w/prog" --part 2/2 "$w/src" 2>"$w/journal2" \
      || fail "the second snapshot failed: $(cat "$w/journal2")"
    after2=$(summ)
    [ "$after2" != "$after1" ] || fail "the second snapshot holds what the first did ($after2): the change did not reach it"
    jq -e --argjson b "$after1" '.part == 2 and .before == $b' "$w/prog/check.json" >/dev/null \
      || fail "the count to measure against is not the summary before ($after1): $(cat "$w/prog/check.json")"
    python3 "$READER" "$HOSTSTATS" "$w/prog" check "$t2" "$after1" "$after2"

    # ── the helper's own branches, with the stand-in
    export KOPIA_SNAPSHOT_KOPIA=$STUB
    rc=0
    STUB_RC=3 "$SNAP" --job stub --dir "$w/prog" --part 1/1 /src 2>"$w/journal3" || rc=$?
    [ "$rc" = 3 ] || fail "the helper's exit is not kopia's 3: $rc"
    jq -e '.before == 42 and (has("unread") | not)' "$w/prog/stub.json" >/dev/null \
      || fail "the newest summary is not the count before (42): $(cat "$w/prog/stub.json")"
    grep -q '^WARN glued to the line$' "$w/journal3" || fail "a log line glued to the progress line was lost: $(cat "$w/journal3")"
    grep -q '^Created snapshot with root k1' "$w/journal3" || fail "kopia's own line is lost: $(cat "$w/journal3")"
    if grep -q ' hashing, ' "$w/journal3"; then fail "the progress line reached the journal: $(cat "$w/journal3")"; fi
    grep -q '^==> 42 files and links gone through (12 hashed, 30 cached), 2 B uploaded — the snapshot before held 42$' \
      "$w/journal3" || fail "the journal's sentence: $(grep '^==>' "$w/journal3" || true)"
    for c in fail:'the snapshot before could not be listed' garbage:'the snapshot before could not be read' empty:; do
      STUB_LIST=''${c%%:*} "$SNAP" --job stub --dir "$w/prog" --part 1/1 /src 2>"$w/journal4" \
        || fail "a snapshot list that answers ''${c%%:*} failed the snapshot"
      jq -e --arg why "''${c#*:}" '.before == null and ((.unread // "") == $why)' "$w/prog/stub.json" >/dev/null \
        || fail "a snapshot list that answers ''${c%%:*}: $(cat "$w/prog/stub.json")"
      grep -q '^Created snapshot' "$w/journal4" || fail "a snapshot list that answers ''${c%%:*} skipped the snapshot"
    done
    : >"$w/afile"   # a progress directory under a FILE cannot be made, whoever runs the build
    STUB_NOPROGRESS=1 "$SNAP" --job stub --dir "$w/afile/prog" --part 1/1 /src 2>"$w/journal5" \
      || fail "a progress file that cannot be written failed the snapshot: $(cat "$w/journal5")"
    grep -q 'snapshotted without saying how far it is' "$w/journal5" || fail "the journal does not say the snapshot ran unmeasured"
    rc=0
    "$SNAP" --job Bad --dir "$w/prog" --step stop 2>/dev/null || rc=$?
    [ "$rc" = 2 ] || fail "a job name that is not one was taken: $rc"
    echo "ok: the helper's exit, journal, count before and unwritable progress, with a stand-in kopia"

    # ── THE TEETH
    sed 's/ cached \\(/ kached \\(/' "$HOSTSTATS" >"$w/broken.py"
    if cmp -s "$HOSTSTATS" "$w/broken.py"; then fail "the hoststats mutant's sed no longer finds KOPIA_LINE"; fi
    python3 "$READER" "$w/broken.py" "$w/prog" check "$t2" "$after1" none \
      || fail "a hoststats whose line is broken still read the real log: the check has no teeth"
    sed 's/ hashing, (\[0-9\]+) hashed/ hashin, ([0-9]+) hashed/' "$SNAP_TEXT" >"$w/broken.sh"
    if cmp -s "$SNAP_TEXT" "$w/broken.sh"; then fail "the helper mutant's sed no longer finds line_re"; fi
    bash -euo pipefail "$w/broken.sh" --job stub --dir "$w/prog" --part 1/1 /src 2>"$w/journal6" || true
    grep -q ' hashing, ' "$w/journal6" || fail "a helper whose line is broken kept the progress line out of the journal: the check has no teeth"
    echo "ok: the teeth bite — a broken hoststats reads nothing, a broken helper leaks its line"
    touch $out
  ''
