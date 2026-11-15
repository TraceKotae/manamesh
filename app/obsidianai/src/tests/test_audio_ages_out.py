"""The audio obsidianai leaves behind ages out ([[audio-ages-out]]): every folder its code drops
audio into is aged out, by modification time alone, by one of the container's own tmpfiles rules
(app/obsidianai/container.nix), which the container's daily cleaner applies. A folder that moves
in the code without its rule would pile up again with nothing red — the way these did for months —
so this holds the rules to the folders the code names.

The rules come from the obsidianai-tests flake check (OBSIDIANAI_TMPFILES_RULES, as msa2 evaluates
the container); run by hand without them, this skips. The handlers' folders are read from their
source rather than imported: the briefing module must be imported behind test_briefing.py's stubs.
A new folder of dropped audio belongs in FOLDERS."""
import ast
import json
import os
import re
from pathlib import Path

import pytest

from config import Settings

SRC = Path(__file__).resolve().parent.parent
RULES = os.environ.get("OBSIDIANAI_TMPFILES_RULES")


def _assigned(relpath: str, name: str) -> str:
    """The string a module assigns to NAME at its top level."""
    for node in ast.parse((SRC / relpath).read_text()).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{relpath} no longer assigns {name}: say where its audio goes now")


FOLDERS = {
    "a voice message the bot saved to transcribe": Settings.model_fields["audio_path"].default,
    "an answer read aloud, before its post": _assigned("worker/handlers/speak_reply.py", "AUDIO_DROP_DIR"),
    "a briefing, dropped for its post": _assigned("worker/handlers/briefing.py", "AUDIO_DROP_DIR"),
}


def _ages(rules: list[str]) -> dict[str, list[str]]:
    """Folder -> the age field of each rule that names it, for the rules that carry an age."""
    ages: dict[str, list[str]] = {}
    for rule in rules:
        fields = rule.split()
        if len(fields) > 5 and fields[5] != "-":
            ages.setdefault(fields[1], []).append(fields[5])
    return ages


@pytest.mark.skipif(not RULES, reason="the container's tmpfiles rules come from the flake check")
@pytest.mark.parametrize("what", sorted(FOLDERS))
def test_each_audio_folder_ages_out_by_mtime(what):
    folder = FOLDERS[what]
    ages = _ages(json.loads(RULES)).get(folder, [])
    assert ages, f"nothing ages {folder} out ({what}): add its rule to app/obsidianai/container.nix"
    for age in ages:
        assert re.fullmatch(r"m:\d+[smhdw]", age), (
            f"{folder} ages by {age!r}, not by modification time alone: a ctime refresh would keep "
            "its files forever"
        )
