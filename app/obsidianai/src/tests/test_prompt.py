"""Hermetic tests for worker prompt assembly.

NO network, NO Claude: only the pure string assembly — system-prompt
loading (date substitution, the box's WEB & DOWNLOADS section, the QUARTZ SITE
section strip when no URL is configured), the
first-turn prompt structure (plan-mode block, vault context, entity index,
history, current message), and the lighter resume prompt (paths-only
context, no system prompt).
"""
import os
from pathlib import Path

from claude.prompt import (
    assemble_prompt,
    assemble_resume_prompt,
    get_search_extraction_prompt,
    load_system_prompt,
)
from vault_profiles import load_profiles


class TestLoadSystemPrompt:
    def _prompts(self, tmp_path):
        (tmp_path / "_base.md").write_text(
            "CURRENT DATE: {current_date}\n\n"
            "{web_and_downloads}\n\n"
            "GIT:\n- auto-committed.\n\n"
            "QUARTZ SITE:\n- rendered at {quartz_site_url}/\n",
            encoding="utf-8",
        )
        (tmp_path / "_web_box.md").write_text(
            "WEB & DOWNLOADS:\n- fetch with WebFetch or curl.\n", encoding="utf-8",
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

    def test_every_room_gets_the_box_s_web_section(self, tmp_path):
        out = load_system_prompt("daily.md", prompts_dir=self._prompts(tmp_path))
        assert "\n\nWEB & DOWNLOADS:\n- fetch with WebFetch or curl.\n\nGIT:" in out
        assert "{web_and_downloads}" not in out


def test_every_room_s_prompt_names_the_web_its_agent_has():
    """The agent's box has no safe-curl and no domain allowlist — its fetches go through squid
    (ADR-0095 §4, §8) — so a room's whole prompt, its own file included, names neither safe-curl
    nor `!allow`: told safe-curl only, Research's first run in a box fetched nothing (2026-10-24).
    The shipped profiles and the real prompt files, so a prompt that names safe-curl again reds
    here."""
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    rooms = [p for p in load_profiles(shipped) if p.matrix_presence]
    assert rooms
    for p in rooms:
        out = load_system_prompt(p.system_prompt_file)
        assert out.count("WEB & DOWNLOADS:") == 1 and "{web_and_downloads}" not in out, p.id
        assert "safe-curl" not in out and "!allow" not in out, p.id


def test_no_boxed_room_s_prompt_offers_git():
    """A box holds the vault's files and no `.git`, and its read-only mounts none either (ADR-0095
    §2), so a boxed room's prompt offers no git command: one that did sent the agent to a git that
    fails there — daily ran about 85 git reads a month in the container (Daniel, 2026-10-25: "D2
    a) as recommended" — the prompt says the history is out of reach). The shipped profiles and the
    real prompt files, as above."""
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    rooms = [p for p in load_profiles(shipped) if p.matrix_presence]
    assert rooms
    for p in rooms:
        out = load_system_prompt(p.system_prompt_file)
        offered = [c for c in ("git log", "git show", "git diff", "git status", "git -C", "git add")
                   if c in out]
        assert offered == [], p.id
        assert "git does not work here" in out, p.id


def test_every_room_s_prompt_says_when_to_write():
    """Each room's prompt used to cast the vault as the output of every turn, and the agent
    wrote into it on nearly every one: a question in the Daily room started a note that took
    30 commits in twelve days. When to write is one section of `_base.md` now, so every chat room
    carries it (Daniel, 2026-10-28: "i dont write into the vault in every turn and daniel will
    let me know if something needs to be written down"). The shipped profiles and the real
    prompt files, as above."""
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    rooms = [p for p in load_profiles(shipped) if p.matrix_presence]
    assert rooms
    for p in rooms:
        out = load_system_prompt(p.system_prompt_file)
        assert out.count("VAULT WRITES:") == 1, p.id
        assert "Daniel lets you know when something needs to be written down" in out, p.id
        assert "Don't offer or ask to write something down" in out, p.id
        # what he has not settled is written as open, never asked about first
        assert "in notes he asked you to write, write it as open" in out, p.id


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
