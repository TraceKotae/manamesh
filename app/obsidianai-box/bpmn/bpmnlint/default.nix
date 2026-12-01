# bpmnlint — bpmn.io's linter for BPMN 2.0 diagrams: what `bpmn-layout` and `bpmn-check` run on every
# diagram, its recommended rules and their `no-bpmndi` among them, which names an element a layout left
# undrawn ([[bpmn-auto-layout]]'s measurements; app/obsidianai-box/README.md, "BPMN diagrams").
#
# Built from its source at a release tag the press moves (press/rules.py's source walk, the `tags:`
# route fdkaac takes): plain JavaScript, no build step. The line is the major this build is written
# for — 12 asks for node 24, the box's — and a newer major shows in the press's record as a tag outside
# the shape; the hop is a change of its own, the shape's 12 with the version's. The press writes the
# tag's whole version, its fixed major in it (update-guide.md, "Source pins move too").
{ pkgs, nodejs }:
let
  bpmnlintSource = {
    trackedSource = "github:bpmn-io/bpmnlint";
    trackedRef = "tags:v12.*.*";
    versionAttr = "bpmnlintVersion";
    hashAttr = "bpmnlintHash";
    coupledFiles = "package.json package-lock.json";
  };
  bpmnlintVersion = "12.2.0";
  bpmnlintHash = "sha256-Oqr2ElBJ/Dzrt7pCqrPN8J6JEgkbRnkoNwlUK9yev84=";
  version = bpmnlintVersion;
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
