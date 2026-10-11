# app/silverbullet/address-check.nix — checks.silverbullet-addresses: obsidianai's addresses into a
# SilverBullet space, opened in the client the recipe ships (ADR-0091; [[silverbullet-image-in-gate]],
# [[obsidianai-silverbullet-links]]). An answer in a vault's room links each note it names into the
# vault's space, and the address is built in Python by SilverBullet's own rule, ported
# (app/obsidianai/src/note_links.py `space_url`, read at 2.12.0's plug-api/lib/ref.ts). The site's
# addresses are held to Quartz in checks.quartz-fixture; this holds the space's to SilverBullet the same
# way: the recipe's image runs (tools/image-rig.sh), a headless Chromium signs in to it, opens the
# address the port builds for each file of a space of awkward names and reads back which file the
# page's own client shows and what is in it; a name SilverBullet has no address for must get none; a
# planted wrong expectation must be caught. The image is the recipe's own derivation, the pod's unit
# held to it by name, as in image-check.nix. What it holds is in tools/address-check.py's header.
{ pkgs, image, podImage, gitLfs, compose, conf, rig, test, probe, cdp, noteLinks }:
assert pkgs.lib.assertMsg (podImage == "${image.imageName}:${image.imageTag}")
  "checks.silverbullet-addresses: msa2's manamesh-pod-silverbullet unit hands compose ${podImage}, and app/silverbullet/image.nix builds ${image.imageName}:${image.imageTag} — the pod and this check must run one image";
pkgs.runCommand "silverbullet-addresses"
  {
    nativeBuildInputs = [
      pkgs.git pkgs.curl pkgs.openssl pkgs.jq pkgs.nginxMainline
      (pkgs.python3.withPackages (ps: [ ps.pyyaml ]))
    ];
    inherit image gitLfs compose conf rig test probe cdp noteLinks;
    chromium = "${pkgs.chromium}/bin/chromium";
  } ''
  export HOME=$TMPDIR
  mkdir tools && cp "$rig" tools/image-rig.sh && cp "$test" tools/address-check.sh && cp "$probe" tools/address-check.py
  if bash tools/address-check.sh "$image" "$compose" "$conf" "$gitLfs" "$chromium" "$cdp" "$noteLinks" "$TMPDIR/rig" > run.txt 2>&1; then
    cat run.txt
    tail -n 1 run.txt > $out
  else
    cat run.txt
    echo "silverbullet-addresses: RED — $(tail -n 1 run.txt)" >&2
    exit 1
  fi
''
