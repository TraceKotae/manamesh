# app/silverbullet/fetch-check.nix — checks.silverbullet-fetch: which marks in a space's notes make the
# client the recipe ships fetch an address or take a command, held against what silverbullet-sync turns
# away (ADR-0092 decision 5 as amended 2026-11-14; [[silverbullet-sync-fetch-mark-fence]]). A note can arm
# a member's client without carrying code: a `share` header, a library or repository tag, a template with a
# command or a key, a `uri:` link — and on a member's action the client fetches the address it names
# through the pod and writes or shows what comes back. The worker that carries a vault's files into a
# space's twin turns such a mark away, and what counts as one is its own reading of a page's bytes
# (app/silverbullet-sync/src/sbsync/content.py), written from 2.12.1's source — while a press takes every
# release. So this runs the recipe's image (tools/image-rig.sh), fills a space with one note per spelling,
# and a headless Chromium on the rig's server runs the member's actions over them; a note that made the
# client fetch, or gave it a command, and that the worker would have carried fails the check, at the gate
# of the press that moved the release. The sibling of checks.silverbullet-code, on the same rig; what it
# holds, and what it cannot see, is in tools/fetch-check.py's header.
{ pkgs, image, podImage, gitLfs, compose, conf, rig, test, probe, cdp, content }:
assert pkgs.lib.assertMsg (podImage == "${image.imageName}:${image.imageTag}")
  "checks.silverbullet-fetch: msa2's manamesh-pod-silverbullet unit hands compose ${podImage}, and app/silverbullet/image.nix builds ${image.imageName}:${image.imageTag} — the pod and this check must run one image";
pkgs.runCommand "silverbullet-fetch"
  {
    nativeBuildInputs = [
      pkgs.git pkgs.curl pkgs.openssl pkgs.jq pkgs.nginxMainline
      (pkgs.python3.withPackages (ps: [ ps.pyyaml ]))
    ];
    inherit image gitLfs compose conf rig test probe cdp content;
    chromium = "${pkgs.chromium}/bin/chromium";
  } ''
  export HOME=$TMPDIR
  mkdir tools && cp "$rig" tools/image-rig.sh && cp "$test" tools/fetch-check.sh && cp "$probe" tools/fetch-check.py
  if bash tools/fetch-check.sh "$image" "$compose" "$conf" "$gitLfs" "$chromium" "$cdp" "$content" "$TMPDIR/rig" > run.txt 2>&1; then
    cat run.txt
    tail -n 1 run.txt > $out
  else
    cat run.txt
    echo "silverbullet-fetch: RED — $(tail -n 1 run.txt)" >&2
    exit 1
  fi
''
