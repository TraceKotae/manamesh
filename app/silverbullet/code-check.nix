# app/silverbullet/code-check.nix — checks.silverbullet-code: what the client the recipe ships runs out
# of a space's files, held against what silverbullet-sync turns away (ADR-0092 decision 5 as amended
# 2026-10-11; [[silverbullet-sync-space-lua-fence]]). SilverBullet runs a `space-lua` or `space-style`
# block, an inline `${…}` and a file named `*.plug.js` in the browser of whoever opens a space, and the
# worker that carries a vault's files into a space's twin turns away a file that brings such code. What
# counts as code there is the worker's own reading of a file's name and bytes
# (app/silverbullet-sync/src/sbsync/content.py), written from 2.12.0's source — and a press takes every
# release. So this runs the recipe's image (tools/image-rig.sh), fills a space with one file per spelling,
# and a headless Chromium on the rig's server finds out which of them run; a file that ran and that the
# worker would have carried fails the check, at the gate of the press that moved the release. The image
# is the recipe's own derivation, the pod's unit held to it by name, as in image-check.nix; the worker's
# file is the one its package ships. What it holds, and what it cannot see, is in tools/code-check.py's
# header.
{ pkgs, image, podImage, gitLfs, compose, conf, rig, test, probe, cdp, content }:
assert pkgs.lib.assertMsg (podImage == "${image.imageName}:${image.imageTag}")
  "checks.silverbullet-code: msa2's manamesh-pod-silverbullet unit hands compose ${podImage}, and app/silverbullet/image.nix builds ${image.imageName}:${image.imageTag} — the pod and this check must run one image";
pkgs.runCommand "silverbullet-code"
  {
    nativeBuildInputs = [
      pkgs.git pkgs.curl pkgs.openssl pkgs.jq pkgs.nginxMainline
      (pkgs.python3.withPackages (ps: [ ps.pyyaml ]))
    ];
    inherit image gitLfs compose conf rig test probe cdp content;
    chromium = "${pkgs.chromium}/bin/chromium";
  } ''
  export HOME=$TMPDIR
  mkdir tools && cp "$rig" tools/image-rig.sh && cp "$test" tools/code-check.sh && cp "$probe" tools/code-check.py
  if bash tools/code-check.sh "$image" "$compose" "$conf" "$gitLfs" "$chromium" "$cdp" "$content" "$TMPDIR/rig" > run.txt 2>&1; then
    cat run.txt
    tail -n 1 run.txt > $out
  else
    cat run.txt
    echo "silverbullet-code: RED — $(tail -n 1 run.txt)" >&2
    exit 1
  fi
''
