"""Hermetic tests for worker prompt assembly.

NO network, NO Claude: only the pure string assembly — system-prompt
loading (date substitution + the QUARTZ SITE section strip when no URL is
configured), the first-turn prompt structure (plan-mode block, vault
context, entity index, history, current message), and the lighter resume
prompt (paths-only context, no system prompt).
"""
from claude.prompt import (
    assemble_prompt,
    assemble_resume_prompt,
    get_search_extraction_prompt,
    load_system_prompt,
)


class TestLoadSystemPrompt:
    def _prompts(self, tmp_path):
        (tmp_path / "_base.md").write_text(
            "CURRENT DATE: {current_date}\n\n"
            "GIT:\n- auto-committed.\n\n"
            "QUARTZ SITE:\n- rendered at {quartz_site_url}/\n",
            encoding="utf-8",
        )
        (tmp_path / "daily.md").write_text(
            "You are the daily assistant.\n", encoding="utf-8",
        )
        return tmp_path

    def test_strips_quartz_section_without_url(self, tmp_path):
        root = self._prompts(tmp_path)
        out = load_system_prompt("daily.md", prompts_dir=root, quartz_site_url="")
        assert "QUARTZ SITE" not in out
        assert "{quartz_site_url}" not in out
        assert "You are the daily assistant." in out
        # date placeholder resolved
        assert "{current_date}" not in out

    def test_keeps_quartz_section_with_url(self, tmp_path):
        root = self._prompts(tmp_path)
        out = load_system_prompt(
            "daily.md", prompts_dir=root,
            quartz_site_url="https://vault.manamesh.org/buddy",
        )
        assert "QUARTZ SITE" in out
        assert "https://vault.manamesh.org/buddy/" in out
        assert "{quartz_site_url}" not in out


class TestAssemblePrompt:
    def test_minimal_has_system_and_current_message(self):
        out = assemble_prompt("SYS", None, [], "do the thing")
        assert "<system_prompt>\nSYS\n</system_prompt>" in out
        assert "<current_message>\ndo the thing\n</current_message>" in out
        # No optional blocks when inputs are empty.
        assert "<plan_mode>" not in out
        assert "<vault_context>" not in out
        assert "<entity_index>" not in out
        assert "<conversation_history>" not in out

    def test_plan_mode_block_injected(self):
        out = assemble_prompt("SYS", None, [], "plan it", plan_mode=True)
        assert "<plan_mode>" in out
        assert "_plans/" in out

    def test_vault_context_rendered_with_content(self):
        ctx = [{"path": "journal/2026-06-13.md", "content": "note body"}]
        out = assemble_prompt("SYS", None, ctx, "q")
        assert "<vault_context>" in out
        assert "journal/2026-06-13.md" in out
        assert "note body" in out

    def test_entity_index_only_when_provided(self):
        out = assemble_prompt("SYS", None, [], "q", entity_index_text="NPC: Zariel")
        assert "<entity_index>" in out
        assert "Zariel" in out

    def test_conversation_history_roles(self):
        conv = {"messages": [
            {"role": "user", "content_text": "hi"},
            {"role": "assistant", "content_text": "hello"},
        ]}
        out = assemble_prompt("SYS", conv, [], "next")
        assert "<conversation_history>" in out
        assert "User: hi" in out
        assert "Assistant: hello" in out


class TestAssembleResumePrompt:
    def test_paths_only_no_system_prompt(self):
        ctx = [{"path": "content/NPC/Zariel.md"}, {"path": "plans/next.md"}]
        out = assemble_resume_prompt(ctx, "continue")
        assert "<system_prompt>" not in out          # resume relies on --resume
        assert "<vault_context>" in out
        assert "- content/NPC/Zariel.md" in out
        assert "<current_message>\ncontinue\n</current_message>" in out


class TestSearchExtractionPrompt:
    def test_taxonomy_selects_prompt(self):
        assert "D&D campaign vault" in get_search_extraction_prompt("dnd")
        assert "Obsidian vault" in get_search_extraction_prompt("freeform")
        # Unknown taxonomy falls back to freeform.
        assert get_search_extraction_prompt("nonsense") == get_search_extraction_prompt("freeform")
