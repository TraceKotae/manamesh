# checks.kopia-progress — how far a backup is, read the way the wall gets it ([[kopia-backup-progress]],
# ADR-0011's amendment of 2026-12-02). estate-lib's kopia-snapshot-check.nix runs the hosts' own kopia
# through msa2's `kopia-snapshot` into a repository of the build's own — the helper's half: kopia's line
# against its summaries, the helper's branches, every backup unit on msa2 and nas through it and none
# around it, its teeth — and keeps what its two real runs left. Here hoststats' own reader reads those
# very files, so a press that moves kopia to a progress line in other words reds in one half or the
# other, before any box runs it (Daniel, 2026-12-02: "1. ok" — the departure, named before it was built).
# The helper and its half lived here until forgebee took the forge's snapshots through it (ADR-0096).
#
#   * hoststats' backup_reading turns each run's state and kopia's log into what the wall draws: the
#     files and links kopia's last line counts — equal to the summary of the snapshot the run made — of
#     the count before, the summary of the run before it, and the fraction of the one over the other.
#   * THE TEETH, on every run (the craig-exporter idiom): a hoststats whose line is broken must fail to
#     read the real log. A mutant whose sed no longer finds its line reds here too.
#
# What it cannot see: the kopia server and the mesh (the repository is a local one), the tank's NFS
# between nas and msa2 (measured 2026-12-02, the task's Log), forgebee's door (its own suite in
# forgebee's gate, and hoststats' against a stand-in), and the boxes' uids.
{ pkgs, helperCheck, hoststats }:
let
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
    env.RUNS = "${helperCheck}";
    env.HOSTSTATS = "${hoststats}";
    env.READER = "${reader}";
    env.PYTHONDONTWRITEBYTECODE = "1";
  }
  ''
    set -euo pipefail
    fail() { echo "FAIL: $*" >&2; exit 1; }
    t1=$(jq -er .t1 "$RUNS/counts.json")
    after1=$(jq -er .after1 "$RUNS/counts.json")
    t2=$(jq -er .t2 "$RUNS/counts.json")
    after2=$(jq -er .after2 "$RUNS/counts.json")

    # ── hoststats reads what each real run left: a first snapshot, then one after changes
    python3 "$READER" "$HOSTSTATS" "$RUNS/run1" check "$t1" null "$after1"
    python3 "$READER" "$HOSTSTATS" "$RUNS/run2" check "$t2" "$after1" "$after2"

    # ── THE TEETH
    sed 's/ cached \\(/ kached \\(/' "$HOSTSTATS" >"$TMPDIR/broken.py"
    if cmp -s "$HOSTSTATS" "$TMPDIR/broken.py"; then fail "the hoststats mutant's sed no longer finds KOPIA_LINE"; fi
    python3 "$READER" "$TMPDIR/broken.py" "$RUNS/run2" check "$t2" "$after1" none \
      || fail "a hoststats whose line is broken still read the real log: the check has no teeth"
    echo "ok: the teeth bite — a hoststats whose line is broken reads nothing"
    touch $out
  ''
