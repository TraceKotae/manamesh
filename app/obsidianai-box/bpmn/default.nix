# app/obsidianai-box/bpmn — the BPMN commands every agent box carries (ADR-0095 §8; the box's README,
# "BPMN diagrams"): `bpmn-layout` and `bpmn-check` (./bpmn_tools.py), which run bpmn.io's layout command
# and its linter (./bpmn-auto-layout, ./bpmnlint) by their store paths — the two are on no PATH, so the
# room reaches them only through the rules of ours that come first. Only the Research room's prompt
# names them (Daniel, 2026-10-26: "D6 every box is fine.").
{ pkgs }:
let
  nodejs = pkgs.nodejs;   # the box's own node
  bpmnlint = import ./bpmnlint { inherit pkgs nodejs; };
  bpmnAutoLayout = import ./bpmn-auto-layout { inherit pkgs nodejs; };

  # bpmnlint's recommended rules, `no-bpmndi` among them, and nothing a vault can add: the commands
  # name this file, so a `.bpmnlintrc` in the room's folder is never read.
  lintConfig = pkgs.writeText "obsidianai-box-bpmnlintrc.json" (builtins.toJSON { extends = "bpmnlint:recommended"; });

  commands = pkgs.runCommand "obsidianai-box-bpmn" { } ''
    install -Dm755 ${./bpmn_tools.py} $out/libexec/bpmn_tools.py
    substituteInPlace $out/libexec/bpmn_tools.py \
      --replace-fail '#!/usr/bin/env python3' '#!${pkgs.python3}/bin/python3 -I' \
      --replace-fail '@bpmnAutoLayout@' '${bpmnAutoLayout}/bin/bpmn-auto-layout' \
      --replace-fail '@bpmnlint@' '${bpmnlint}/bin/bpmnlint' \
      --replace-fail '@lintConfig@' '${lintConfig}'
    chmod 555 $out/libexec/bpmn_tools.py
    mkdir $out/bin
    ln -s ../libexec/bpmn_tools.py $out/bin/bpmn-layout
    ln -s ../libexec/bpmn_tools.py $out/bin/bpmn-check
  '';
in
{
  inherit commands bpmnlint bpmnAutoLayout lintConfig;
  names = [ "bpmn-layout" "bpmn-check" ];   # what the self-test asks the box for
}
