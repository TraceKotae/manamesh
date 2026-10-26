# bpmnlint — bpmn.io's linter for BPMN 2.0 diagrams: what `bpmn-layout` and `bpmn-check` run on every
# diagram, its recommended rules and their `no-bpmndi` among them, which names an element a layout left
# undrawn ([[bpmn-auto-layout]]'s measurements; app/obsidianai-box/README.md, "BPMN diagrams").
#
# Built from its source at a release tag the press moves (update-press.py's source walk, the `tags:`
# route fdkaac takes): plain JavaScript, no build step. The line is the major this build is written
# for — 12 asks for node 24, the box's — and a newer major shows in the press's receipt as a tag outside
# the shape; the hop is a change of its own, this file's 12 with the shape's. The press writes the
# version as the shape's numbers alone — `v12.*.*` makes v12.0.0 "0.0", the line's minor and patch
# (read on 2026-10-26 with the press's own walk, which would have written 12.0.0 → 0.0) — so the
# version is spelled around them.
{ pkgs, nodejs }:
let
  bpmnlintSource = {
    trackedSource = "github:bpmn-io/bpmnlint";
    trackedRef = "tags:v12.*.*";
    versionAttr = "bpmnlintMinorPatch";
    hashAttr = "bpmnlintHash";
    coupledFiles = "package.json package-lock.json";
  };
  bpmnlintMinorPatch = "0.0";
  bpmnlintHash = "sha256-DrqVPi5+NINGsklGvFioOXS25zej1j9jBl8bki3gxjQ=";
  version = "12.${bpmnlintMinorPatch}";
in
(import ../npm-tool.nix { inherit pkgs nodejs; } {
  pname = "bpmnlint";
  inherit version;
  src = pkgs.fetchFromGitHub {
    owner = "bpmn-io";
    repo = "bpmnlint";
    rev = "v${version}";
    hash = bpmnlintHash;
  };
  lockDir = ./.;
}).overrideAttrs (old: {
  # The contract above is read by the press out of this file's text, never by nix — passthru carries it
  # so a rename cannot orphan it silently (app/craig/image.nix's rule).
  passthru = old.passthru // { source = bpmnlintSource; };
})
