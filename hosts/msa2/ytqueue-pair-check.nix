# hosts/msa2/ytqueue-pair-check.nix — the ytqueue PAIR's failure signal, as a checked script
# ([[press-recipe-versions]] part 2, 2026-09-03). The provider's major must match the bgutil
# plugin bundled INSIDE the ytptube image (app/ytqueue/image.nix, the pair rule); the walker
# moves both to their newest tag on every press and cannot read the bundled plugin, so the
# invariant is proven where it always was — the plugin's own log line — and this turns that
# read into a `hosts_msa2` red (health-publisher.nix), so the press drain and the wall see
# the day the two majors part. The line, verbatim from the plugin source
# (plugin/yt_dlp_plugins/extractor/getpot_bgutil.py at 1.3.2): "Plugin and HTTP server major
# versions are mismatched." It fails nothing by itself: downloads keep working via the
# token-free tv client while the PO-token backstop silently degrades.
#
# Read since the container's own start (docker logs --since <StartedAt>), so a pair fixed by
# a landing clears on the next tick and a warning from a previous image never lingers.
# Best-effort like every gathering step in the publisher (a monitor must not die before it
# pushes): no container prints NOTHING (not ours to judge), an unreadable log prints
# `ytqueue-pair-unread,` (what a probe could not look at is not a state it learned), only
# the warning prints `ytqueue-pair-mismatch,`. Both log verdicts are proven in THIS build
# against fixture logs — a check whose red branch never ran is unshipped code (CLAUDE.md).
{ pkgs }:
let
  script = pkgs.writeShellApplication {
    name = "ytqueue-pair-check";
    runtimeInputs = [ pkgs.docker pkgs.coreutils pkgs.gnugrep ];
    text = ''
      # $1 (the test seam): read this file instead of the live container's log.
      if [ $# -ge 1 ]; then
        log=$(cat "$1")
      else
        since=$(docker inspect -f '{{.State.StartedAt}}' ytqueue-app 2>/dev/null) || exit 0
        log=$(docker logs --since "$since" ytqueue-app 2>&1) \
          || { printf 'ytqueue-pair-unread,'; exit 0; }
      fi
      # A here-string, never a pipe into grep -q: under pipefail an early-exiting grep can
      # SIGPIPE the writer and flip the verdict.
      if grep -qi 'major versions are mismatched' <<<"$log"; then
        printf 'ytqueue-pair-mismatch,'
      fi
    '';
  };
  bad = pkgs.writeText "ytqueue-log-mismatch" ''
    [youtube] Extracting URL: https://www.youtube.com/watch?v=x
    WARNING: [youtube] [GetPOT] BgUtilHTTP: Plugin and HTTP server major versions are mismatched. Update both the plugin and the HTTP server to the same version to proceed.
  '';
  good = pkgs.writeText "ytqueue-log-clean" ''
    [youtube] Extracting URL: https://www.youtube.com/watch?v=x
    [info] x: Downloading 1 format(s): 18
  '';
in
pkgs.runCommand "ytqueue-pair-check" { } ''
  got=$(${script}/bin/ytqueue-pair-check ${bad})
  [ "$got" = "ytqueue-pair-mismatch," ] || { echo "sad path did not red: '$got'"; exit 1; }
  got=$(${script}/bin/ytqueue-pair-check ${good})
  [ -z "$got" ] || { echo "a clean log redded: '$got'"; exit 1; }
  mkdir -p $out/bin
  ln -s ${script}/bin/ytqueue-pair-check $out/bin/ytqueue-pair-check
''
