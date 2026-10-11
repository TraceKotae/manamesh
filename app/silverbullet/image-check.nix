# app/silverbullet/image-check.nix — checks.silverbullet-image: msa2's accounts check and its look, whole,
# against the server the recipe ships (ADR-0091 amended 2026-10-11; [[silverbullet-image-in-gate]],
# [[silverbullet-sync-failed-after-start]]). The press takes every SilverBullet release, and both programs
# rest on how one release behaves: the Dashboard's accounts, spaces and git-sync API, the sign-in page
# naming its space, the sync call and its status. Run here, in the gate's flake-check, a release that
# breaks either reds the merge request the press opens, and the press stops at its gate with nothing
# touched. 2.12.0 would have been met here and not on msa2 after the reboot: it answered the app's
# manifest with 401 where 2.11.1 answered with the space's name ([[silverbullet-manifest-needs-login]]).
#
# The image is the recipe's own derivation, so the press moving the recipe changes this check's input
# and reruns it — the lockstep is structural, nothing is copied and nothing rewritten (update-guide.md
# §Vendor recipes) — and msa2's pod unit is held to the same image at evaluation: `podImage` is the
# name:tag the unit hands compose, read from the unit itself. The server in the image is a static
# binary and runs on the build's own loopback with no container (tools/image-rig.sh); what the rig
# stands in for and what it swaps is in that file's header. What this check holds, each with the run
# that shows the assertion can fail, is in tools/image-check.sh.
{ pkgs, image, podImage, gitLfs, compose, conf, rig, test, checkScript, watchScript }:
assert pkgs.lib.assertMsg (podImage == "${image.imageName}:${image.imageTag}")
  "checks.silverbullet-image: msa2's manamesh-pod-silverbullet unit hands compose ${podImage}, and app/silverbullet/image.nix builds ${image.imageName}:${image.imageTag} — the pod and this check must run one image";
pkgs.runCommand "silverbullet-image"
  {
    nativeBuildInputs = [
      pkgs.git pkgs.curl pkgs.openssl pkgs.jq
      pkgs.nginxMainline  # the line the pod's nginx:alpine tracks
      (pkgs.python3.withPackages (ps: [ ps.pyyaml ]))
    ];
    inherit image gitLfs compose conf rig test checkScript watchScript;
  } ''
  export HOME=$TMPDIR
  mkdir tools && cp "$rig" tools/image-rig.sh && cp "$test" tools/image-check.sh
  if bash tools/image-check.sh "$image" "$compose" "$conf" "$gitLfs" "$checkScript" "$watchScript" "$TMPDIR/rig" > run.txt 2>&1; then
    cat run.txt
    tail -n 1 run.txt > $out
  else
    cat run.txt
    echo "silverbullet-image: RED — $(tail -n 1 run.txt)" >&2
    exit 1
  fi
''
