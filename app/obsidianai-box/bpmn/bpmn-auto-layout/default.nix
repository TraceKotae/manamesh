# bpmn-auto-layout — bpmn.io's layout command for BPMN 2.0 diagrams: it reads a process written without
# positions and draws it, left to right ([[bpmn-auto-layout]] measured it on 38 models). `bpmn-layout`
# runs it and nothing else does (app/obsidianai-box/README.md, "BPMN diagrams").
#
# The command exists only in the 2.0.0 pre-releases (npm's `next`; 1.3.0, its `latest`, is a library
# alone), so the press follows their tags (update-press.py's source walk, `tags:`) — the shape's one
# number is the pre-release's, and the version is spelled around it — and reports the final 2.0.0 as the
# successor when it is published; that hop is a change of its own.
#
# Run from its source: the release's command imports the bundle rollup makes (`dist/`, not in git), and
# rollup does nothing there but join `lib/`'s modules — its two dependencies external, nothing compiled
# (the tag's rollup.config.js) — so the command imports `lib/` instead, and a tag that moves that line
# fails this build by its name.
{ pkgs, nodejs }:
let
  bpmnAutoLayoutSource = {
    trackedSource = "github:bpmn-io/bpmn-auto-layout";
    trackedRef = "tags:v2.0.0-alpha.*";
    successorRef = "tags:v2.*.*";
    versionAttr = "bpmnAutoLayoutAlpha";
    hashAttr = "bpmnAutoLayoutHash";
    coupledFiles = "package.json package-lock.json";
  };
  bpmnAutoLayoutAlpha = "2";
  bpmnAutoLayoutHash = "sha256-qDbWVChN/Te3Eu2v7NhmVKLMYcuLBt6KCrjqtyMieyo=";
  version = "2.0.0-alpha.${bpmnAutoLayoutAlpha}";
in
(import ../npm-tool.nix { inherit pkgs nodejs; } {
  pname = "bpmn-auto-layout";
  inherit version;
  src = pkgs.fetchFromGitHub {
    owner = "bpmn-io";
    repo = "bpmn-auto-layout";
    rev = "v${version}";
    hash = bpmnAutoLayoutHash;
  };
  lockDir = ./.;
  files = [ "bin" "lib" ];   # its package.json names bin and dist
  postPatch = ''
    substituteInPlace bin/bpmn-auto-layout.js \
      --replace-fail "from '../dist/index.js';" "from '../lib/index.js';"
  '';
}).overrideAttrs (old: {
  # The contract above is read by the press out of this file's text, never by nix — passthru carries it
  # so a rename cannot orphan it silently (app/craig/image.nix's rule).
  passthru = old.passthru // { source = bpmnAutoLayoutSource; };
})
