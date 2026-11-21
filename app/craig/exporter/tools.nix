# app/craig/exporter/tools.nix — the exporter's tools, ONE list for the image that runs the script
# (./image.nix) and the check that fires it (./check.nix, checks.craig-exporter), so the check runs
# export-recordings.sh on the very curl, jq, unzip and awk the container runs it on.
{ pkgs }:
[
  pkgs.bashInteractive # the script's own interpreter (the image's ENTRYPOINT names it)
  pkgs.coreutils # date/tr/head/tail/mkdir/mv/touch/sleep/…
  pkgs.gawk # the state files: an id is matched as a whole field, never as a pattern
  pkgs.curl # kitchen's job API (127.0.0.1 — no TLS in play)
  pkgs.cacert
  pkgs.unzip # reads the cooked zip back (-t), then unpacks it onto the share
  pkgs.jq # kitchen's answers, and .ogg.info's guild/channel names
  pkgs.postgresql_18 # psql, matched to the pod's postgres major
  pkgs.tzdata # parity with the debian base (date rendering is UTC anyway)
]
