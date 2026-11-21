# checks.craig-bot-health — the bot container's health check (config/bot-health.cjs) fired in the
# build, every verdict once (app/craig/tools/bot_health_test.py), by node against a stand-in for
# the bot's control API as the pinned build answers `GET /shards`. The image runs the script on
# its own node 24; this runs it on the package set's node, and the script asks nothing of node
# that 18 did not have (fetch, AbortSignal.timeout).
#
# THE TEETH, on every run (the needs-lint idiom): copies of the script broken on purpose must each
# fail the test that guards what was broken, so a suite that stopped asserting reds here — and the
# gate sees a failure fired on purpose in every pipeline, not once.
#
# What it cannot see: the real bot (its contract is the pinned build's, held here by hand —
# app/craig/image.nix, TO BUMP BY HAND), and docker turning three failures into `unhealthy`
# (moby's, read in hosts/msa2/container-health-check.nix).
{ pkgs }:
let
  script = ./config/bot-health.cjs;
  test = ./tools/bot_health_test.py;
  python = "${pkgs.python3}/bin/python3";
in
pkgs.runCommand "craig-bot-health-tests"
  {
    env.BOT_HEALTH = "${script}";
    env.NODE = "${pkgs.nodejs}/bin/node";
    env.PYTHONDONTWRITEBYTECODE = "1";
  }
  ''
    ${python} ${test}

    # mutant <name> <the test that must catch it> <sed expression> — the test must pass on the
    # real script first, which also proves it exists: unittest answers a name it cannot find
    # with the same exit 1 as a failure, and a renamed test would otherwise "catch" everything.
    mutant() {
      if ! ${python} ${test} "BotHealthTest.$2" > "$1.real.log" 2>&1; then
        echo "TEETH: $2 does not pass on the real health check (renamed? gone?)" >&2
        cat "$1.real.log" >&2
        exit 1
      fi
      sed -e "$3" ${script} > "$1.cjs"
      if cmp -s ${script} "$1.cjs"; then
        echo "TEETH: mutant $1 changed nothing — its sed no longer matches the script" >&2
        exit 1
      fi
      if BOT_HEALTH=$PWD/$1.cjs ${python} ${test} "BotHealthTest.$2" > "$1.log" 2>&1; then
        echo "TEETH: the suite passed a health check broken on purpose ($1) — $2 guards nothing" >&2
        cat "$1.log" >&2
        exit 1
      fi
      echo "teeth: $2 caught mutant $1"
    }
    # either word taken for both: a resuming shard would read connected
    mutant either-not-both test_ready_by_the_manager_but_resuming \
      "s/s.ready === true && s.status === 'ready'/s.ready === true || s.status === 'ready'/"
    # no bound on the ask: a hanging API would hold the check past docker's timeout
    mutant unbounded test_an_api_that_hangs 's/, { signal: AbortSignal.timeout(timeoutMs) }//'
    touch $out
  ''
