# modules/pool-health-check.nix — a ZFS pool's own record of whether its data is intact, read with
# `zpool status`, as a checked script (ADR-0033's amendment of 2026-11-15, [[disk-health]] #2). nas's
# and kopia's publishers already red a pool that is not ONLINE or is 85 % full; until this, nothing read
# whether the data in it was still intact — its error counters, the files it holds damaged, whether a
# scrub still runs. A health publisher calls it and puts what it prints on its host's row; the two
# storage hosts call it for `tank`, the pool each declares in hosts/<host>/tank.nix:
#   import ../../modules/pool-health-check.nix { inherit pkgs; zfs = config.boot.zfs.package; pool = "tank"; }
#
# What reds — Daniel's set (2026-11-15):
#   <pool>-read-errors-<n>, <pool>-write-errors-<n>, <pool>-checksum-errors-<n>
#       the pool, or any device in it, counted an error of that kind since its counters were last
#       cleared; n is the most any one of them counts. Answered by looking (`zpool status -v <pool>` on
#       the box), then `zpool clear <pool>` — operating, not configuring. ZFS also zeroes the counters
#       when it imports the pool, so a boot clears them too.
#   <pool>-data-errors-<n>    files ZFS holds damaged beyond repair, which `zpool status -v` lists
#   <pool>-scrub-<n>d         the last scrub finished more than 65 days ago, or the one running started
#                             that long ago (Daniel's 65; modules/storage-zfs.nix scrubs monthly, so one
#                             missed month stays green and a second one reds)
#   <pool>-scrub-never        no scan has ever run on the pool
#   <pool>-scrub-unknown      the last scan is neither a scrub that finished nor one that runs — one
#                             stopped by hand, or a resilver since — so when one last finished cannot be
#                             read; `zpool scrub <pool>` answers it, which a resilver wants anyway
#   <pool>-integrity-unread   zpool could not answer or ran out of time, or answered without a field
#                             a verdict reads
# Logged only, on stderr — the publisher's journal — one line per run: the pool's state, its counters,
# the devices that counted an error, and the last scan — its kind, its state, when it started and
# ended, what it repaired and how many errors it met.
#
# The test seam is the zpool binary (ZPOOL, BOUND_S to keep a hang short, NOW for the clock): the
# build runs the lines the live tick runs against a stub answering with nas's and kopia's real
# readouts, one field changed per case, and checking the call it gets — so every verdict, the 65 days
# from both sides and every way of not reading is proven here
# (a check whose red branch never ran is unshipped code).
{ pkgs, zfs, pool }:
let
  inherit (pkgs) lib;
  # Daniel, 2026-11-15: "65d without scrub".
  maxDays = 65;

  # One line of facts, or jq fails: a field a verdict or the log line reads that is missing or no whole
  # number is an answer not understood — unread, never a zero.
  facts = ''
    def count: if type == "number" and . == floor and . >= 0 then . else error("not a count: \(.)") end;
    def when: if . == 0 then "-" else todate end;
    (.pools[$pool] // error("no pool \($pool) in the answer")) as $p
    | ($p.state | if type == "string" then . else error("no state") end) as $state
    | ($p.error_count | count) as $data
    | ([ $p.vdevs | .. | objects | select(has("vdev_type")) ] | if length == 0 then error("no devices") else . end) as $vs
    | ([ $vs[] | .read_errors | count ] | max) as $r
    | ([ $vs[] | .write_errors | count ] | max) as $w
    | ([ $vs[] | .checksum_errors | count ] | max) as $c
    | ([ $vs[] | select(.read_errors + .write_errors + .checksum_errors > 0)
         | "\(.name | tostring | gsub("[^A-Za-z0-9._:-]"; "_")) \(.read_errors)/\(.write_errors)/\(.checksum_errors)" ]
       | if length == 0 then "none" else join(" ") end) as $devs
    | ($p.scan_stats // {}) as $s
    | if ($s.function // "NONE") == "NONE" then [ "never", "-", "none", "-", "-", "-", "-", "-" ]
      else
        ($s.function | if type == "string" then . else error("no scan function") end) as $fn
        | ($s.state | if type == "string" then . else error("no scan state") end) as $st
        | ($s.start_time | count) as $start
        | ($s.end_time | count) as $end
        | (if $fn == "SCRUB" and $st == "FINISHED" then [ "age", $end ]
           elif $fn == "SCRUB" and $st == "SCANNING" then [ "age", $start ]
           else [ "unknown", "-" ] end) as $k
        | [ $k[0], $k[1], $fn, $st, ($start | when), ($end | when), ($s.processed | count), ($s.errors | count) ]
      end
    | [ $state, $data, $r, $w, $c, $devs ] + . | map(tostring) | join("\t")
  '';

  mkScript = pool: pkgs.writeShellApplication {
    name = "pool-health-check";
    runtimeInputs = [ pkgs.coreutils pkgs.jq ];
    text = ''
      pool=${lib.escapeShellArg pool}
      zpool=''${ZPOOL:-${zfs}/bin/zpool}
      if [ $# -gt 0 ]; then echo "usage: pool-health-check (the pool is the box's declaration)" >&2; exit 2; fi
      unread() {
        printf '%s-integrity-unread,' "$pool"
        echo "pool $pool: unread — $1" >&2
      }
      # zpool's own complaint goes to stderr, the journal, as it is; the exit says it could not answer.
      rc=0
      out=$(timeout "''${BOUND_S:-20}" "$zpool" status -j --json-int "$pool") || rc=$?
      if [ "$rc" -ne 0 ]; then unread "zpool status exit $rc"; exit 0; fi
      # jq's own complaint is the reason, so it rides along to the journal.
      line=$(jq -e -r --arg pool "$pool" ${lib.escapeShellArg facts} <<<"$out" 2>&1) \
        || { unread "an answer without the fields the check reads: $line"; exit 0; }
      IFS=$'\t' read -r state data r w c devs kind since fn st started ended repaired serr <<<"$line"
      if [ "$r" -gt 0 ]; then printf '%s-read-errors-%s,' "$pool" "$r"; fi
      if [ "$w" -gt 0 ]; then printf '%s-write-errors-%s,' "$pool" "$w"; fi
      if [ "$c" -gt 0 ]; then printf '%s-checksum-errors-%s,' "$pool" "$c"; fi
      if [ "$data" -gt 0 ]; then printf '%s-data-errors-%s,' "$pool" "$data"; fi
      case "$kind" in
        never) printf '%s-scrub-never,' "$pool" ;;
        unknown) printf '%s-scrub-unknown,' "$pool" ;;
        age)
          now=''${NOW:-$(date +%s)}
          age=$((now - since))
          if [ "$age" -gt $((${toString maxDays} * 86400)) ]; then printf '%s-scrub-%sd,' "$pool" "$((age / 86400))"; fi
          ;;
        *) unread "a scan this check does not know: $kind" ;;
      esac
      echo "pool $pool: $state, data errors $data, read/write/checksum errors $r/$w/$c, devices with errors: $devs; last scan $fn $st, started $started, ended $ended, repaired $repaired B, $serr errors" >&2
    '';
  };

  # The proofs' pool is the live one's name, so the stub's call is the call a tick makes.
  fixture = mkScript "tank";

  # Answers the one question the way zpool does: the file and exit code the case names, or a hang.
  # A call it does not know exits 99, which reads unread — so a change to the live call reds here.
  stub = pkgs.writeShellScript "zpool-stub" ''
    [ "''${STUB_HANG:-}" = 1 ] && exec sleep 30
    case "$*" in
      "status -j --json-int tank") cat "$STUB_ANSWER"; exit "''${STUB_RC:-0}" ;;
      *) echo "zpool-stub: unexpected call: $*" >&2; exit 99 ;;
    esac
  '';
in
assert lib.assertMsg (builtins.isString pool && builtins.match "[A-Za-z0-9][A-Za-z0-9_.:-]*" pool != null)
  "pool-health-check: pool must be a pool's name, which is spelled into the row's error";
pkgs.runCommand "pool-health-check" { nativeBuildInputs = [ pkgs.jq ]; } ''
  nas=${./pool-health-check/nas.json}
  kopia=${./pool-health-check/kopia.json}
  # nas's last scrub ended at 1793512662 (2026-11-01 05:57:42Z); the clock is set from it per case.
  end=1793512662
  day=86400
  # A copy of nas's readout with one field changed: edit <name> <jq assignment>.
  edit() { jq "$2" "$nas" > "$1"; }
  t='.pools.tank'
  leaf0="$t.vdevs.tank.vdevs[\"mirror-0\"].vdevs[\"wwn-0x5000c50113e448c9-part1\"]"
  leaf1="$t.vdevs.tank.vdevs[\"mirror-0\"].vdevs[\"wwn-0x5000c50113fa6d3e-part1\"]"
  mirror="$t.vdevs.tank.vdevs[\"mirror-0\"]"
  edit cksum3 "$leaf0.checksum_errors = 3"
  edit read1write2 "$leaf0.read_errors = 1 | $leaf1.write_errors = 2"
  edit both_leaves "$leaf0.checksum_errors = 2 | $leaf1.checksum_errors = 5"
  edit mirror_only "$mirror.checksum_errors = 1"
  edit root_only "$t.vdevs.tank.read_errors = 4"
  edit data2 "$t.error_count = 2"
  edit scanning "$t.scan_stats.state = \"SCANNING\" | $t.scan_stats.start_time = $((end + 10 * day)) | $t.scan_stats.end_time = 0"
  edit canceled "$t.scan_stats.state = \"CANCELED\""
  edit resilvered "$t.scan_stats.function = \"RESILVER\""
  edit noscan "del($t.scan_stats)"
  edit scan_none "$t.scan_stats.function = \"NONE\""
  edit nopool '.pools.other = .pools.tank | del(.pools.tank)'
  edit nostate "del($t.state)"
  edit nodata "del($t.error_count)"
  edit datastring "$t.error_count = \"0\""
  edit nocksum "del($leaf1.checksum_errors)"
  edit novdevs "$t.vdevs = {}"
  edit endstring "$t.scan_stats.end_time = \"1793512662\""
  edit nofunction "$t.scan_stats.function = 5"
  echo "cannot open 'tank': no such pool" > missing
  echo 'zpool: not json' > garbage
  : > empty

  # run <answer> [<rc> [<now>]] — the clock a day after nas's scrub unless named.
  run() {
    STUB_ANSWER=$1 STUB_RC=''${2:-0} NOW=''${3:-$((end + day))} \
      ZPOOL=''${ZPOOL_AT:-${stub}} BOUND_S=1 ${fixture}/bin/pool-health-check 2>stderr
  }
  want() { [ "$got" = "$2" ] || { echo "$1: '$got', want '$2'"; cat stderr; exit 1; }; }

  got=$(run "$nas");           want "nas's pool as it answered" ""
  grep -qx 'pool tank: ONLINE, data errors 0, read/write/checksum errors 0/0/0, devices with errors: none; last scan SCRUB FINISHED, started 2026-11-01T02:25:24Z, ended 2026-11-01T05:57:42Z, repaired 0 B, 0 errors' stderr \
    || { echo "the numbers line for nas's pool is not as written:"; cat stderr; exit 1; }
  got=$(run "$kopia");         want "kopia's pool as it answered" ""
  grep -qx 'pool tank: ONLINE, data errors 0, read/write/checksum errors 0/0/0, devices with errors: none; last scan SCRUB FINISHED, started 2026-11-01T01:40:50Z, ended 2026-11-01T03:23:34Z, repaired 0 B, 0 errors' stderr \
    || { echo "the numbers line for kopia's pool is not as written:"; cat stderr; exit 1; }
  got=$(run cksum3);           want "checksum errors on one disk" "tank-checksum-errors-3,"
  grep -q 'devices with errors: wwn-0x5000c50113e448c9-part1 0/0/3;' stderr || { echo "the disk with errors is not named:"; cat stderr; exit 1; }
  got=$(run read1write2);      want "a read error on one disk and write errors on the other" "tank-read-errors-1,tank-write-errors-2,"
  got=$(run both_leaves);      want "checksum errors on both disks: the most on one" "tank-checksum-errors-5,"
  got=$(run mirror_only);      want "an error the mirror counted and neither disk did" "tank-checksum-errors-1,"
  got=$(run root_only);        want "an error the pool counted and no device did" "tank-read-errors-4,"
  got=$(run data2);            want "two damaged files" "tank-data-errors-2,"
  got=$(run "$nas" 0 $((end + 65 * day)));     want "a scrub 65 days old to the second" ""
  got=$(run "$nas" 0 $((end + 65 * day + 1))); want "a scrub one second past 65 days" "tank-scrub-65d,"
  got=$(run "$nas" 0 $((end + 100 * day)));    want "a scrub 100 days old" "tank-scrub-100d,"
  got=$(run scanning 0 $((end + 12 * day)));   want "a scrub that runs, started 2 days ago" ""
  got=$(run scanning 0 $((end + 80 * day)));   want "a scrub that runs, started 70 days ago" "tank-scrub-70d,"
  got=$(run canceled);         want "a scrub stopped by hand" "tank-scrub-unknown,"
  got=$(run resilvered);       want "a resilver since the last scrub" "tank-scrub-unknown,"
  got=$(run noscan);           want "no scan in the answer" "tank-scrub-never,"
  got=$(run scan_none);        want "a scan of kind NONE" "tank-scrub-never,"
  got=$(run data2 0 $((end + 70 * day))); want "two reds at once, in order" "tank-data-errors-2,tank-scrub-70d,"
  got=$(run missing 1);        want "zpool's answer for a pool it cannot open" "tank-integrity-unread,"
  grep -q 'zpool status exit 1' stderr || { echo "the unread line does not carry the exit:"; cat stderr; exit 1; }
  got=$(run garbage);          want "an answer that is no JSON" "tank-integrity-unread,"
  got=$(run empty);            want "no answer at all" "tank-integrity-unread,"
  got=$(run nopool);           want "an answer about another pool" "tank-integrity-unread,"
  grep -q 'no pool tank in the answer' stderr || { echo "the unread line does not say the pool is missing:"; cat stderr; exit 1; }
  got=$(run nostate);          want "no state" "tank-integrity-unread,"
  got=$(run nodata);           want "no count of damaged files" "tank-integrity-unread,"
  got=$(run datastring);       want "a count of damaged files that is a string" "tank-integrity-unread,"
  got=$(run nocksum);          want "a disk without its checksum counter" "tank-integrity-unread,"
  got=$(run novdevs);          want "no devices" "tank-integrity-unread,"
  got=$(run endstring);        want "a scrub's end that is a string" "tank-integrity-unread,"
  got=$(run nofunction);       want "a scan kind that is no name" "tank-integrity-unread,"
  got=$(STUB_HANG=1 run "$nas"); want "a zpool that hangs" "tank-integrity-unread,"
  got=$(ZPOOL_AT=/nonexistent run "$nas"); want "a zpool that is not there" "tank-integrity-unread,"
  rc=0; ${fixture}/bin/pool-health-check tank 2>/dev/null || rc=$?
  [ "$rc" = 2 ] || { echo "an argument: exit $rc, want 2"; exit 1; }

  mkdir -p $out/bin
  ln -s ${mkScript pool}/bin/pool-health-check $out/bin/pool-health-check
''
