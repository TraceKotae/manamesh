"""Hermetic tests for app.notes — the claude pod is mocked, the vault is a
tmp_path. The parsing/frontmatter cases are ported from the old pipeline's
tests (processing-service/tests/test_processor.py) so the port keeps its
proven behavior; the vault/-layout and override mechanics are new coverage.
"""

import pytest

from app import claudeclient, config, notes
from app.claudeclient import GenerateResult
from app.notes import Entity


# ---------------------------------------------------------------------------
# parse_response
# ---------------------------------------------------------------------------

NOTES_RESPONSE = """# The Serpent's Feather

The party met [[NPC/Larry]] in [[Location/Baldurs_Gate]].

---
```json
{
  "session_title": "The Serpent's Feather",
  "entities": {
    "NPC": [{"name": "Larry", "description": "A fence", "new": true}],
    "PlayerCharacter": [{"name": "Snap", "player": "player1", "race": "Kenku",
      "class": "Rogue", "backstory": "b", "appearance": "a", "personality": "p",
      "goals": "g", "relationships": "r", "abilities": "ab", "new": false}]
  }
}
```
"""


def test_parse_response_extracts_markdown_title_entities():
    parsed = notes.parse_response(NOTES_RESPONSE)
    assert parsed.title == "The Serpent's Feather"
    assert parsed.markdown.startswith("# The Serpent's Feather")
    assert "```json" not in parsed.markdown
    assert [e.name for e in parsed.entities["NPC"]] == ["Larry"]
    snap = parsed.entities["PlayerCharacter"][0]
    assert snap.is_new is False
    assert snap.extra["player"] == "player1"
    assert snap.extra["class"] == "Rogue"


def test_parse_response_entities_as_list():
    response = 'notes\n```json\n{"entities": [{"name": "X", "type": "NPC", "description": "d"}]}\n```'
    parsed = notes.parse_response(response)
    assert parsed.entities["NPC"][0].name == "X"


def test_parse_response_without_json_block():
    parsed = notes.parse_response("just markdown, no JSON")
    assert parsed.markdown == "just markdown, no JSON"
    assert parsed.entities == {}
    assert parsed.title == ""


def test_parse_response_malformed_json_keeps_markdown():
    response = 'notes body\n```json\n{not json}\n```'
    parsed = notes.parse_response(response)
    assert "notes body" in parsed.markdown
    assert parsed.entities == {}


# ---------------------------------------------------------------------------
# Filenames
# ---------------------------------------------------------------------------

def test_slugify_title():
    assert notes.slugify_title("The Serpent's Feather") == "The_Serpents_Feather"
    assert notes.slugify_title("Ärger im Paß") == "Arger_im_Pass"
    assert notes.slugify_title("") == ""
    assert len(notes.slugify_title("x" * 200)) <= 60


def test_format_session_filename():
    assert notes.format_session_filename("2026-06-11", "Into the Tomb") == "Session_2026-06-11_Into_the_Tomb.md"
    assert notes.format_session_filename("2026-06-11") == "Session_2026-06-11.md"
    assert notes.format_session_filename("2026-06-11", "???") == "Session_2026-06-11.md"


def test_sanitize_channel():
    assert notes.sanitize_channel("Trace") == "Trace"
    assert notes.sanitize_channel("table talk!") == "table_talk"
    assert notes.sanitize_channel("///") == "unknown"


def test_unique_session_filename_collision(tmp_path):
    (tmp_path / "Session_2026-06-11_Tomb.md").write_text("x")
    name = notes.unique_session_filename(tmp_path, "2026-06-11", "Tomb", "abcdef")
    assert name == "Session_2026-06-11_Tomb_abcd.md"


# ---------------------------------------------------------------------------
# Frontmatter + recording_id matching (ported processor.py cases)
# ---------------------------------------------------------------------------

def test_parse_frontmatter_basic():
    fm = notes.parse_frontmatter("---\nrecording_id: abc\ndate: 2026-06-11\n---\nbody")
    assert fm == {"recording_id": "abc", "date": "2026-06-11"}


def test_parse_frontmatter_absent_or_unterminated():
    assert notes.parse_frontmatter("no frontmatter") == {}
    assert notes.parse_frontmatter("---\nrecording_id: abc\nbody") == {}


def test_parse_frontmatter_ignores_lines_without_colon():
    fm = notes.parse_frontmatter("---\nrecording_id: abc\njunk line\n---\n")
    assert fm == {"recording_id": "abc"}


def _session_file(sessions_dir, name, recording_id):
    sessions_dir.mkdir(parents=True, exist_ok=True)
    (sessions_dir / name).write_text(
        f"---\nrecording_id: {recording_id}\ndate: x\n---\nbody", encoding="utf-8"
    )


def test_match_session_by_recording_id(tmp_path):
    _session_file(tmp_path, "Session_2026-06-11_One.md", "aaa")
    _session_file(tmp_path, "Session_2026-06-11_Two.md", "bbb")
    _session_file(tmp_path, "Session_2026-06-10_Old.md", "ccc")
    (tmp_path / "Session_2026-06-11_NoFM.md").write_text("no frontmatter")

    match = notes.match_session_by_recording_id(tmp_path, "2026-06-11", "bbb")
    assert match.name == "Session_2026-06-11_Two.md"
    assert notes.match_session_by_recording_id(tmp_path, "2026-06-11", "ccc") is None
    assert notes.match_session_by_recording_id(tmp_path, "2026-06-11", "") is None
    assert notes.match_session_by_recording_id(tmp_path / "nope", "2026-06-11", "aaa") is None


# ---------------------------------------------------------------------------
# Vault writes
# ---------------------------------------------------------------------------

def test_write_session_notes_new_file(tmp_path):
    rel = notes.write_session_notes(tmp_path, "# Notes\nbody", "2026-06-11", "rec123", "My Title")
    assert rel == "vault/Sessions/Session_2026-06-11_My_Title.md"
    content = (tmp_path / rel).read_text(encoding="utf-8")
    assert content.startswith("---\nrecording_id: rec123\ndate: 2026-06-11\n---\n")
    assert "# Notes" in content


def test_write_session_notes_reprocessing_replaces_matched_file(tmp_path):
    sessions = tmp_path / "vault" / "Sessions"
    _session_file(sessions, "Session_2026-06-11_Old_Name.md", "rec123")
    rel = notes.write_session_notes(tmp_path, "new body", "2026-06-11", "rec123", "Different Title")
    assert rel == "vault/Sessions/Session_2026-06-11_Old_Name.md"
    assert "new body" in (tmp_path / rel).read_text(encoding="utf-8")


def test_write_session_notes_strips_llm_frontmatter(tmp_path):
    rel = notes.write_session_notes(
        tmp_path, "---\ndate: bogus\n---\n\nreal body", "2026-06-11", "rec1", ""
    )
    content = (tmp_path / rel).read_text(encoding="utf-8")
    assert content.count("---\n") == 2  # exactly one frontmatter block
    assert "bogus" not in content


def test_load_existing_content_and_entity_index(tmp_path):
    sessions = tmp_path / "vault" / "Sessions"
    _session_file(sessions, "Session_2026-06-11_X.md", "rec1")
    npc_dir = tmp_path / "vault" / "NPC"
    npc_dir.mkdir(parents=True)
    (npc_dir / "Larry.md").write_text("# Larry")
    (npc_dir / ".gitkeep").touch()

    existing = notes.load_existing_content(tmp_path, "2026-06-11", "rec1")
    assert existing["session"] is not None
    assert existing["entities"]["NPC"] == {"Larry": "# Larry"}

    index = notes.build_entity_index(existing)
    assert "- **NPC**: Larry" in index

    filtered = notes.filter_entities_for_prompt(existing, "we met larry today")
    assert "Larry" in filtered["entities"]["NPC"]
    filtered = notes.filter_entities_for_prompt(existing, "nobody here")
    assert filtered["entities"] == {}


def test_update_entity_files(tmp_path):
    written = notes.update_entity_files(tmp_path, {
        "NPC": [Entity(name="Larry", description="A fence", is_new=True)],
        "Location": [Entity(name="Empty", description="", is_new=False)],  # minimal update: skipped
        "session_title": [],  # non-entity key: ignored
    })
    assert written == ["vault/NPC/Larry.md"]
    assert "A fence" in (tmp_path / "vault/NPC/Larry.md").read_text(encoding="utf-8")


def test_load_previous_sessions_reads_vault_sessions(tmp_path):
    sessions = tmp_path / "vault" / "Sessions"
    sessions.mkdir(parents=True)
    (sessions / "Session_2026-01-01_A.md").write_text("first")
    (sessions / "Session_2026-02-01_B.md").write_text("second")
    (sessions / "Session_2026-03-01_C.md").write_text("third")
    (sessions / "Session_2026-04-01_D.md").write_text("x" * 5000)

    context = notes.load_previous_sessions(tmp_path, limit=3)
    assert "PREVIOUS SESSIONS" in context
    assert "...[truncated]..." in context  # newest is long
    assert "third" in context and "second" in context
    assert "first" not in context  # beyond limit


def test_load_prompt_template_repo_override(tmp_path):
    assert "{merged_transcript}" in notes.load_prompt_template(None)  # baked default
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "session-notes-prompt.txt").write_text("CUSTOM {merged_transcript}")
    assert notes.load_prompt_template(tmp_path).startswith("CUSTOM")


# ---------------------------------------------------------------------------
# Generation (claude mocked)
# ---------------------------------------------------------------------------

def test_generate_session_notes_substitutes_and_parses(tmp_path, monkeypatch):
    captured = {}

    def fake_generate(prompt, **kwargs):
        captured["prompt"] = prompt
        captured["kwargs"] = kwargs
        return GenerateResult(text=NOTES_RESPONSE, model="claude-opus-4-8-x", duration_s=1.0)

    monkeypatch.setattr(claudeclient, "generate", fake_generate)

    sessions = tmp_path / "vault" / "Sessions"
    sessions.mkdir(parents=True)
    (sessions / "Session_2026-05-01_Prev.md").write_text("previous notes")

    existing = {"session": None, "entities": {"NPC": {"Larry": "# Larry"}}}
    result = notes.generate_session_notes(
        "Larry said hi", campaign="avernus", date_str="2026-06-11",
        repo_path=tmp_path, speaker_count=4, existing_content=existing,
    )
    prompt = captured["prompt"]
    for leftover in ("{merged_transcript}", "{{transcript}}", "{campaign_name}",
                     "{date}", "{speaker_count}", "{existing_content}", "{entity_index}"):
        assert leftover not in prompt
    assert "Larry said hi" in prompt
    assert "previous notes" in prompt          # prev-sessions context restored
    assert "- **NPC**: Larry" in prompt        # entity index
    assert captured["kwargs"]["model"] == config.CLAUDE_NOTES_MODEL
    assert captured["kwargs"]["effort"] == config.CLAUDE_NOTES_EFFORT
    assert result.title == "The Serpent's Feather"


def test_generate_meeting_summary(monkeypatch):
    monkeypatch.setattr(
        claudeclient, "generate",
        lambda prompt, **kw: GenerateResult(text="- we decided things", model="m", duration_s=1.0),
    )
    summary = notes.generate_meeting_summary("we talked", "Trace", "2026-06-11")
    assert summary.startswith("# Meeting Summary - Trace")
    assert "**Date:** 2026-06-11" in summary
    assert "- we decided things" in summary
