"""Tests for app.wikilinker — ported from the old pipeline's suite
(processing-service/tests/test_wikilinker.py) with the content/ -> vault/
layout change; the Sonnet seam (_call_claude_for_linker) is monkeypatched
exactly as before.
"""

import pytest

from app import wikilinker


# ---------------------------------------------------------------------------
# build_entity_lookup
# ---------------------------------------------------------------------------

def test_empty_repo_returns_empty_dict(tmp_path):
    assert wikilinker.build_entity_lookup(tmp_path) == {}


def test_walks_categories_and_collects_names(tmp_path):
    vault = tmp_path / "vault"
    (vault / "NPC").mkdir(parents=True)
    (vault / "Location").mkdir(parents=True)
    (vault / "NPC" / "Snap.md").write_text("# Snap\n")
    (vault / "NPC" / "Hokulani.md").write_text("# Hokulani\n")
    (vault / "Location" / "Baldurs_Gate.md").write_text("# Baldur's Gate\n")

    lookup = wikilinker.build_entity_lookup(tmp_path)
    assert set(lookup.keys()) == {"NPC", "Location"}
    assert lookup["NPC"] == ["Hokulani", "Snap"]
    assert lookup["Location"] == ["Baldurs_Gate"]


def test_skips_gitkeep_and_empty_categories(tmp_path):
    vault = tmp_path / "vault"
    (vault / "NPC").mkdir(parents=True)
    (vault / "NPC" / ".gitkeep").touch()
    (vault / "Location").mkdir(parents=True)
    (vault / "Location" / "Chult.md").write_text("# Chult\n")

    lookup = wikilinker.build_entity_lookup(tmp_path)
    assert "NPC" not in lookup
    assert lookup["Location"] == ["Chult"]


def test_walks_all_known_categories(tmp_path):
    vault = tmp_path / "vault"
    for category in wikilinker.ENTITY_CATEGORIES:
        (vault / category).mkdir(parents=True)
        (vault / category / "Test.md").write_text(f"# Test ({category})\n")
    lookup = wikilinker.build_entity_lookup(tmp_path)
    assert set(lookup.keys()) == set(wikilinker.ENTITY_CATEGORIES)


# ---------------------------------------------------------------------------
# format_entity_index_for_prompt / _derive_self_entity / _build_prompt
# ---------------------------------------------------------------------------

def test_format_empty_lookup_returns_placeholder():
    assert wikilinker.format_entity_index_for_prompt({}) == "(no entities)"


def test_format_multiple_categories_in_canonical_order():
    lookup = {
        "Item": ["Sword"],
        "NPC": ["Snap"],
        "Location": ["Chult"],
        "PlayerCharacter": ["Holly"],
    }
    lines = wikilinker.format_entity_index_for_prompt(lookup).split("\n")
    assert lines[0] == "- **PlayerCharacter**: Holly"
    assert lines[1] == "- **NPC**: Snap"
    assert lines[2] == "- **Location**: Chult"
    assert lines[3] == "- **Item**: Sword"


def test_format_unknown_categories_ignored():
    assert wikilinker.format_entity_index_for_prompt({"WeirdCat": ["X"]}) == "(no entities)"


def test_derive_self_entity():
    assert wikilinker._derive_self_entity("vault/PlayerCharacter/Snap.md") == "PlayerCharacter/Snap"
    assert wikilinker._derive_self_entity("vault/NPC/Flick.md") == "NPC/Flick"
    assert wikilinker._derive_self_entity("vault/Sessions/Session_2026-04-12_X.md") == "(none)"
    assert wikilinker._derive_self_entity("vault/WeirdCat/Thing.md") == "(none)"
    assert wikilinker._derive_self_entity("README.md") == "(none)"


def test_build_prompt_substitutes_all_placeholders():
    prompt = wikilinker._build_prompt(
        content="# My session\n\nSnap fought the dragon.",
        entity_index_str="- **NPC**: Snap",
        self_entity="NPC/Snap",
    )
    assert "# My session" in prompt
    assert "- **NPC**: Snap" in prompt
    assert "NPC/Snap" in prompt
    for leftover in ("{{document}}", "{{entity_index}}", "{{self_entity}}"):
        assert leftover not in prompt


# ---------------------------------------------------------------------------
# link_file / link_files (Sonnet seam monkeypatched)
# ---------------------------------------------------------------------------

@pytest.fixture
def repo_with_file(tmp_path):
    rel = "vault/NPC/Sample.md"
    (tmp_path / "vault" / "NPC").mkdir(parents=True)
    (tmp_path / rel).write_text("Snap walked in.\n", encoding="utf-8")
    return tmp_path, rel


def test_missing_file_returns_false(tmp_path, monkeypatch):
    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", lambda p: "nope")
    assert not wikilinker.link_file(tmp_path, "no/such/file.md", {"NPC": ["X"]})


def test_call_error_returns_false_and_file_unchanged(repo_with_file, monkeypatch):
    repo, rel = repo_with_file
    original = (repo / rel).read_text(encoding="utf-8")

    def boom(prompt):
        raise RuntimeError("claude pod exploded")

    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", boom)
    assert not wikilinker.link_file(repo, rel, {"NPC": ["Snap"]})
    assert (repo / rel).read_text(encoding="utf-8") == original


def test_empty_response_returns_false(repo_with_file, monkeypatch):
    repo, rel = repo_with_file
    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", lambda p: "   \n\n  \t\n")
    assert not wikilinker.link_file(repo, rel, {"NPC": ["Snap"]})
    assert (repo / rel).read_text(encoding="utf-8") == "Snap walked in.\n"


def test_identical_response_is_noop(repo_with_file, monkeypatch):
    repo, rel = repo_with_file
    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", lambda p: "Snap walked in.\n")
    assert not wikilinker.link_file(repo, rel, {"NPC": ["Snap"]})


def test_modified_response_writes_file(repo_with_file, monkeypatch):
    repo, rel = repo_with_file
    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", lambda p: "[[NPC/Snap]] walked in.\n")
    assert wikilinker.link_file(repo, rel, {"NPC": ["Snap"]})
    assert (repo / rel).read_text(encoding="utf-8") == "[[NPC/Snap]] walked in."


def test_empty_input_file_never_calls_sonnet(tmp_path, monkeypatch):
    rel = "vault/NPC/Empty.md"
    (tmp_path / "vault" / "NPC").mkdir(parents=True)
    (tmp_path / rel).write_text("", encoding="utf-8")
    called = []
    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", lambda p: called.append(1) or "x")
    assert not wikilinker.link_file(tmp_path, rel, {"NPC": ["Snap"]})
    assert called == []


def test_link_files_returns_only_changed(tmp_path, monkeypatch):
    vault = tmp_path / "vault" / "NPC"
    vault.mkdir(parents=True)
    (vault / "Snap.md").write_text("Snap is here.\n")
    (vault / "Hokulani.md").write_text("Hokulani is here.\n")
    (vault / "Zilos.md").write_text("Zilos is here.\n")

    def fake_call(prompt):
        if "Snap is here" in prompt:
            return "[[NPC/Snap]] is here.\n"
        if "Hokulani is here" in prompt:
            return "Hokulani is here.\n"
        raise RuntimeError("crash on Zilos")

    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", fake_call)
    changed = wikilinker.link_files(
        tmp_path,
        ["vault/NPC/Snap.md", "vault/NPC/Hokulani.md", "vault/NPC/Zilos.md"],
        {"NPC": ["Snap", "Hokulani", "Zilos"]},
    )
    assert changed == ["vault/NPC/Snap.md"]
