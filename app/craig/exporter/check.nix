# checks.craig-exporter — export-recordings.sh fired in the build, every way a recording can go
# (app/craig/tools/exporter_test.py): one sweep at a time, on the image's own tools (./tools.nix),
# against a stand-in for kitchen's job API as the pinned build answers it and a stand-in psql.
# The archive it writes is read back the way the pipeline reads it — the folder, its tracks, the
# .complete marker, the poke — and kitchen's side is read back from the stand-in: what was asked,
# which job was gone on with, which was dropped. owed.txt, which the recording lane reads, is read
# back for every reason a recording can be owed, and the hand acts are run as the README has them.
#
# THE TEETH, on every run (the needs-lint idiom): copies of the script broken on purpose must each
# fail the test that guards what was broken. A suite that stopped asserting, a runner that stopped
# failing, or a mutant whose sed no longer finds its line reds here instead of passing quietly —
# and the gate sees a failure fired on purpose in every pipeline, not once.
#
# What it cannot see: the real kitchen (its contract is the pinned build's, held here by hand —
# app/craig/image.nix, TO BUMP BY HAND), and the uids and modes on msa2 (the test runs
# unprivileged).
{ pkgs }:
let
  script = ./export-recordings.sh;
  test = ../tools/exporter_test.py;
  python = "${pkgs.python3}/bin/python3";
in
pkgs.runCommand "craig-exporter-tests"
  {
    env.EXPORTER = "${script}";
    env.EXPORTER_PATH = pkgs.lib.makeBinPath (import ./tools.nix { inherit pkgs; });
    env.PYTHONDONTWRITEBYTECODE = "1";
  }
  ''
    ${python} ${test}

    # mutant <name> <the test that must catch it> <sed expression> — the test must pass on the
    # real script first, which also proves it exists: unittest answers a name it cannot find
    # with the same exit 1 as a failure, and a renamed test would otherwise "catch" everything.
    mutant() {
      if ! ${python} ${test} "ExporterTest.$2" > "$1.real.log" 2>&1; then
        echo "TEETH: $2 does not pass on the real exporter (renamed? gone?)" >&2
        cat "$1.real.log" >&2
        exit 1
      fi
      sed -e "$3" ${script} > "$1.sh"
      if cmp -s ${script} "$1.sh"; then
        echo "TEETH: mutant $1 changed nothing — its sed no longer matches the script" >&2
        exit 1
      fi
      if EXPORTER=$PWD/$1.sh ${python} ${test} "ExporterTest.$2" > "$1.log" 2>&1; then
        echo "TEETH: the suite passed an exporter broken on purpose ($1) — $2 guards nothing" >&2
        cat "$1.log" >&2
        exit 1
      fi
      echo "teeth: $2 caught mutant $1"
    }
    # kitchen's 404 read as transient: the recording would be asked for forever
    mutant kitchen-404-transient test_kitchen_has_no_such_recording \
      's/mark "$id" "rec files missing (kitchen)"/: no mark/'
    # the completeness marker dropped: the ingest would wait out its settle for every cook
    mutant no-complete-marker test_archived 's|: > "$tmp/.complete"|: no marker|'
    # the wait on a cook deaf to a stop: docker would SIGKILL it at the leash
    mutant deaf-to-a-stop test_stop_during_a_wait_leaves_at_once '/kitchen keeps cooking job/d'
    # a sweep that could not read the database writing owed.txt anyway: "nothing owed", unlooked
    mutant unread-says-nothing-owed test_psql_failing_leaves_the_owed_list_as_it_was \
      '/psql sweep failed/s/return 1/rows=""/'
    # a give-up by hand not read: the recording lane would stay red after the act that clears it
    mutant hand-give-up-unread test_a_recording_given_up_by_hand_is_owed_no_more \
      '/index(rest, hand) == 1/d'
    # a recording Craig cut short left on the disk: its session would never reach the share
    mutant cut-short-left-behind test_a_recording_cut_short_is_cooked_from_its_raw_files \
      '/cut\[".id"\]=.mt$/d'
    # a recording cut short owed the moment it is found — a page for a cook a second away
    mutant cut-short-owed-at-once \
      test_a_recording_cut_short_is_owed_two_hours_after_it_was_found_and_after_its_files \
      '/now - found >= OWED_MINUTES/d'
    touch $out
  ''
