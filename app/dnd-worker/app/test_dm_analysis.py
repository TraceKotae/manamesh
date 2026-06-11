"""Tests for app.dm_analysis — ported from the old pipeline's suite
(processing-service/tests/test_dm_analysis.py); the layout moved under
vault/session-analysis/ and the stage now takes mode + a vault checkout
explicitly (the clone/MR mechanics live in app.cli and are tested there).
"""

import pytest

from app import dm_analysis


# ---------------------------------------------------------------------------
# _parse_analysis_response
# ---------------------------------------------------------------------------

def test_valid_response_splits_correctly():
    response = "# DM Analysis\n\nStuff.\n\n===TABLE_DYNAMICS===\n\n# Table Dynamics\n\nMore."
    primary, dynamics = dm_analysis._parse_analysis_response(response, "dm")
    assert "DM Analysis" in primary
    assert "Table Dynamics" in dynamics
    assert "===TABLE_DYNAMICS===" not in primary


def test_missing_separator_raises():
    with pytest.raises(ValueError, match="missing separator"):
        dm_analysis._parse_analysis_response("no separator here", "dm")


def test_empty_sections_raise():
    with pytest.raises(ValueError, match="Primary analysis section is empty"):
        dm_analysis._parse_analysis_response("===TABLE_DYNAMICS===\n\ncontent", "dm")
    with pytest.raises(ValueError, match="Table dynamics section is empty"):
        dm_analysis._parse_analysis_response("content\n\n===TABLE_DYNAMICS===\n", "dm")


def test_separator_only_splits_once():
    response = "# Part 1\n\n===TABLE_DYNAMICS===\n\n# Part 2 mentions ===TABLE_DYNAMICS=== in text"
    primary, dynamics = dm_analysis._parse_analysis_response(response, "dm")
    assert primary == "# Part 1"
    assert "===TABLE_DYNAMICS===" in dynamics


# ---------------------------------------------------------------------------
# _load_previous_analyses (vault/session-analysis/<analysis-dir>/)
# ---------------------------------------------------------------------------

def _adir(tmp_path, name="descent-into-avernus"):
    d = tmp_path / "vault" / "session-analysis" / name
    d.mkdir(parents=True)
    return d


def test_empty_vault_returns_empty_string(tmp_path):
    assert dm_analysis._load_previous_analyses(tmp_path, "descent-into-avernus") == ""


def test_sorts_by_date_descending_and_respects_limit(tmp_path):
    d = _adir(tmp_path)
    for i in range(1, 6):
        (d / f"2026-01-0{i}_dm-analysis.md").write_text(f"session {i}")
    result = dm_analysis._load_previous_analyses(tmp_path, "descent-into-avernus", limit=2)
    assert "session 5" in result and "session 4" in result
    assert "session 3" not in result
    assert result.index("session 5") < result.index("session 4")


def test_truncates_long_files(tmp_path):
    d = _adir(tmp_path)
    (d / "2026-01-01_dm-analysis.md").write_text("x" * 5000)
    result = dm_analysis._load_previous_analyses(tmp_path, "descent-into-avernus")
    assert "...[truncated]..." in result
    assert len(result) < 5000


def test_ignores_table_dynamics_and_reads_player_files(tmp_path):
    d = _adir(tmp_path, "pirate-campaign")
    (d / "2026-01-01_player-analysis.md").write_text("player content")
    (d / "2026-01-01_table-dynamics.md").write_text("dynamics content")
    result = dm_analysis._load_previous_analyses(tmp_path, "pirate-campaign")
    assert "player content" in result
    assert "dynamics content" not in result


# ---------------------------------------------------------------------------
# Prompt build / names
# ---------------------------------------------------------------------------

def test_build_prompt_substitutes_everything_dm():
    result = dm_analysis._build_analysis_prompt(
        transcript="test transcript", campaign="avernus", date_str="2026-06-11",
        mode="dm", previous_analyses="previous stuff",
    )
    for leftover in ("{mode}", "{mode_instructions}", "{campaign}", "{date}",
                     "{transcript}", "{previous_analyses}"):
        assert leftover not in result
    assert "test transcript" in result
    assert "perspective of the DM" in result


def test_build_prompt_player_mode_and_default_previous():
    result = dm_analysis._build_analysis_prompt(
        transcript="t", campaign="pirates", date_str="2026-06-11",
        mode="player", previous_analyses="",
    )
    assert "Snap" in result
    assert "first session being analyzed" in result


def test_analysis_dir_name_keeps_pre_pipeline_names():
    assert dm_analysis.analysis_dir_name("avernus") == "descent-into-avernus"
    assert dm_analysis.analysis_dir_name("pirates") == "pirate-campaign"
    assert dm_analysis.analysis_dir_name("other") == "other"


def test_analysis_filenames():
    assert dm_analysis.analysis_filenames("2026-06-11", "dm") == (
        "2026-06-11_dm-analysis.md", "2026-06-11_table-dynamics.md")
    assert dm_analysis.analysis_filenames("2026-06-11", "player") == (
        "2026-06-11_player-analysis.md", "2026-06-11_table-dynamics.md")


# ---------------------------------------------------------------------------
# run_analysis_stage
# ---------------------------------------------------------------------------

def test_run_analysis_stage_skips_mode_none(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(dm_analysis, "_call_claude_for_analysis", lambda p: called.append(1) or "x")
    assert dm_analysis.run_analysis_stage("t", "meetings", "2026-06-11", "none", tmp_path) == []
    assert called == []


def test_run_analysis_stage_writes_both_documents(tmp_path, monkeypatch):
    d = _adir(tmp_path)
    (d / "2026-01-01_dm-analysis.md").write_text("earlier analysis")
    captured = {}

    def fake_call(prompt):
        captured["prompt"] = prompt
        return "# DM Analysis\n\n===TABLE_DYNAMICS===\n\n# Table Dynamics"

    monkeypatch.setattr(dm_analysis, "_call_claude_for_analysis", fake_call)
    written = dm_analysis.run_analysis_stage("transcript", "avernus", "2026-06-11", "dm", tmp_path)

    assert written == [
        "vault/session-analysis/descent-into-avernus/2026-06-11_dm-analysis.md",
        "vault/session-analysis/descent-into-avernus/2026-06-11_table-dynamics.md",
    ]
    for rel in written:
        assert (tmp_path / rel).is_file()
    assert "earlier analysis" in captured["prompt"]  # delta context fed in
