# app/ntfy/door-check.nix — checks.ntfy-door: the door rule, fired at the nginx and the ntfy msa2's ntfy
# container runs ([[poke-topics-fixed-body-row]]; ADR-0008 and ADR-0033 amended 2026-10-12). A topic that
# only carries pokes takes at most a poke — app/ntfy/container.nix, its header's ⭐ — so a GitLab webhook
# made by hand, which sends the whole event as its body, is answered 413 at the door and nothing of it
# reaches a topic every peer can read for twelve hours.
#
# Nothing is copied and nothing is spelled twice: `nginxStart` and `ntfyStart` are the two units' own
# start lines, read at evaluation — the binary each runs and the file it is handed, the rendered nginx
# config and ntfy's settings — so a change to either changes this check's input and reruns it. The six
# publishers of pages are read from where each declares its address: the press's roster, nas's Pi watchdog's
# script, Gatus's config, the games reaper's flow and the start lines of msa2's stranger check and its
# doors watch on the network gear; a publisher
# of pages whose address is no page door fails here, where its pages would have been answered 413 on msa2
# with nothing red.
#
# checks.ntfy-invariants holds what is declared and vmTests.ntfy-state-ownership the unit under nspawn,
# both without nginx; this is the one check that runs the front door. What it holds, each with the run
# that shows the assertion can fail, and what it cannot see, is in tools/door-test.sh.
{ pkgs, nginxStart, ntfyStart, pressTopic, piWatchScript, gatusConfig, reaperFlow, strangerStart, doorsStart, test }:
pkgs.runCommand "ntfy-door"
  {
    nativeBuildInputs = [
      pkgs.curl
      (pkgs.python3.withPackages (ps: [ ps.pyyaml ]))
    ];
    inherit nginxStart ntfyStart pressTopic piWatchScript gatusConfig reaperFlow strangerStart doorsStart test;
  } ''
  export HOME=$TMPDIR
  if bash "$test" > run.txt 2>&1; then
    cat run.txt
    tail -n 1 run.txt > $out
  else
    cat run.txt
    echo "ntfy-door: RED — $(tail -n 1 run.txt)" >&2
    exit 1
  fi
''
