# app/quartz/bpmn-js/default.nix — the viewer the published sites draw BPMN diagrams with
# ([[bpmn-on-the-sites]]; app/quartz/README.md, "BPMN diagrams"): bpmn.io's bpmn-js, its Viewer and
# NavigatedViewer joined into one browser module, with the two stylesheets the viewer needs and its
# licence. app/quartz/image.nix puts it inside the site plugin that loads it (plugins/bpmn/viewer/),
# and Quartz copies it into every site whose settings turn that plugin on, at static/plugins/bpmn/.
#
# Built from its source at a release tag the press moves (update-press.py's source walk, the `tags:`
# route the agent box's two bpmn.io tools take; Daniel, 2026-11-14, to "built from the release tag,
# nothing moved by hand": "2. a"). The tag carries no `dist/`: upstream's distro is rollup joining
# `lib/` with its dependencies — node-resolve, commonjs, json, a `process.env.NODE_ENV` replace and
# terser, no compiler (the tag's rollup.config.js and tasks/build-distro.mjs) — so the same join is
# made here, by esbuild, from the runtime half of the tag's lock installed by the box tools' build
# (app/obsidianai-box/bpmn/npm-tool.nix). The bundle is therefore the estate's own and not the file
# upstream tests: checks.quartz-fixture draws diagrams with it in a browser on every rebuild.
#
# The line is the major this build is written for; a newer major shows in the press's receipt as a tag
# outside the shape, and that hop is a change of its own. The press writes the shape's numbers alone —
# `v18.*.*` makes v18.31.1 "31.1" — so the version is spelled around them (update-guide.md, "Source
# pins move too").
#
# The licence (LICENSE beside the bundle) is MIT's text and one clause: the bpmn.io mark the viewer
# draws in a diagram's corner stays visible and unchanged — which is also why the canvas stays white
# in dark mode.
{ pkgs }:
let
  bpmnJsSource = {
    trackedSource = "github:bpmn-io/bpmn-js";
    trackedRef = "tags:v18.*.*";
    versionAttr = "bpmnJsMinorPatch";
    hashAttr = "bpmnJsHash";
    coupledFiles = "package.json package-lock.json";
  };
  bpmnJsMinorPatch = "31.1";
  bpmnJsHash = "sha256-NeHoJK2zDtkv3UC2XsaVhnwjgv1SCd6IEpsYILl8Fyw=";
  version = "18.${bpmnJsMinorPatch}";

  # The release's lib/ and LICENSE, its assets/ (bpmn-js.css) and the runtime packages of its lock.
  # node runs only npm's offline install here; nothing of it reaches the site.
  release = import ../../obsidianai-box/bpmn/npm-tool.nix { inherit pkgs; nodejs = pkgs.nodejs_22; } {
    pname = "bpmn-js";
    inherit version;
    src = pkgs.fetchFromGitHub {
      owner = "bpmn-io";
      repo = "bpmn-js";
      rev = "v${version}";
      hash = bpmnJsHash;
    };
    lockDir = ./.;
    files = [ "lib" "assets" "LICENSE" ];
  };
in
pkgs.runCommand "bpmn-js-viewer-${version}"
  {
    nativeBuildInputs = [ pkgs.esbuild ];
    # The contract above is read by the press out of this file's text, never by nix — passthru carries
    # it so a rename cannot orphan it silently (app/craig/image.nix's rule).
    passthru = { source = bpmnJsSource; inherit version release; };
  } ''
  pkg=${release}/lib/node_modules/bpmn-js
  # Both viewers, as the Obsidian plugin uses them: NavigatedViewer pans and zooms, Viewer does neither
  # (the block's `enablepanzoom: false`). One module, so their shared code is in it once.
  printf 'export { default as Viewer } from "%s/lib/Viewer.js";\nexport { default as NavigatedViewer } from "%s/lib/NavigatedViewer.js";\n' \
    "$pkg" "$pkg" > entry.js
  mkdir -p $out
  esbuild entry.js --bundle --format=esm --minify --log-level=warning \
    --define:process.env.NODE_ENV='"production"' --legal-comments=eof \
    --banner:js='/*! bpmn-js ${version}, https://github.com/bpmn-io/bpmn-js, its licence in LICENSE beside this file */' \
    --outfile=$out/bpmn-viewer.js
  cp $pkg/assets/bpmn-js.css $pkg/node_modules/diagram-js/assets/diagram-js.css $out/
  cp $pkg/LICENSE $out/LICENSE
  # The served copy names no store path, and the bundle reaches nobody by itself: a viewer that
  # fetches, opens a socket or names a CDN would make a reader's browser ask somebody but the site.
  if grep -l '/nix/store/' $out/*; then echo "bpmn-js viewer: a store path in what the site serves" >&2; exit 1; fi
  if grep -E -o 'fetch\(|XMLHttpRequest|WebSocket|sendBeacon|https?://[a-z0-9.-]*(jsdelivr|unpkg|cdnjs|googleapis)' $out/bpmn-viewer.js; then
    echo "bpmn-js viewer: the bundle can reach the network by itself (above)" >&2; exit 1
  fi
''
