"""ADR-0051: the !model command family, room model stamping, and the
Fable-room usage footer. DB tests run the real migrations against a tmp
SQLite file, driven via asyncio.run (the suite's no-pytest-asyncio
convention); the footer renderer is a pure function.

Import note: the footer-facts test imports the worker's ask_claude, so this
file follows the suite's `vault`-shadow pattern (test_ask_claude_readonly has
the full story): pin `vault` to the backend pkg and ADD stand-ins for the
worker submodules ask_claude imports — but only if a sibling test file has
not already installed them (never overwrite, theirs are load-bearing).
"""
import asyncio
import sys
import types
from contextlib import asynccontextmanager

import pytest

import vault  # noqa: F401 — pin `vault` to the backend pkg; we only ADD submodules


def _stub_if_missing(name, **attrs):
    if name in sys.modules:
        return
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod


_stub_if_missing(
    "vault.context",
    build_vault_context=lambda *a, **k: [],
    extract_search_terms_with_claude=lambda *a, **k: {},
    get_recent_notes=lambda *a, **k: [],
)
_stub_if_missing(
    "vault.entities",
    build_entity_index_from_vault=lambda *a, **k: {},
    format_entity_index=lambda *a, **k: "",
)
_stub_if_missing(
    "vault.git_ops",
    TOKEN_ENV="OBSIDIANAI_GITLAB_TOKEN",
    add_local_exclude=lambda *a, **k: None,
    check_remote=lambda *a, **k: True,
    commit_and_push=lambda *a, **k: None,
    ensure_vault=lambda *a, **k: None,
    get_changed_files=lambda *a, **k: [],
    has_uncommitted_changes=lambda *a, **k: False,
    pull=lambda *a, **k: None,
    put_back=lambda *a, **k: None,
    set_sparse=lambda *a, **k: None,
    sparse_patterns=lambda exclude: ["/*"] + ["!" + e for e in exclude],
    reset_clean=lambda *a, **k: None,
    file_landed_at=lambda *a, **k: None,
    head=lambda *a, **k: "base",
    land_run=lambda *a, **k: None,
)

from bot import commands  # noqa: E402
from claude import runner as R  # noqa: E402
from db.database import Database  # noqa: E402
from handlers import ask_claude as AC  # noqa: E402 — must follow the stubs
from vault_profiles import VaultProfile  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


@asynccontextmanager
async def _fresh_db(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.init()
    try:
        yield db
    finally:
        # MUST close: aiosqlite ≥0.22 runs a NON-daemon worker thread per
        # connection — a leaked test connection can block interpreter exit
        # forever (the 2026-07-22 CI hang: "195 passed", then the job sat
        # until server_timeout_running).
        await db.close()


def _profile(**kw):
    base = dict(
        id="daily", display_name="Daily",
        git_url="u", worker_vault_path="/w", index_path="/i",
        system_prompt_file="p.md",
    )
    base.update(kw)
    return VaultProfile(**base)


class TestParseModelCommand:
    @pytest.mark.parametrize("text,choice", [
        ("!fable", "fable"), ("!opus", "opus"),
        ("!model-fable", "fable"), ("!model-opus", "opus"),
        ("!model fable", "fable"), ("!model opus", "opus"),
        ("!Model  Fable", "fable"),          # case + whitespace tolerant
    ])
    def test_accepted_forms(self, text, choice):
        assert commands.parse_model_command(text) == (True, choice, None)

    def test_bare_model_shows_state(self):
        assert commands.parse_model_command("!model") == (True, None, None)

    def test_unknown_model_complains(self):
        is_cmd, choice, err = commands.parse_model_command("!model sonnet")
        assert is_cmd and choice is None and "opus" in err

    @pytest.mark.parametrize("text", ["!models", "!usage", "hello", "!fables"])
    def test_non_commands_pass_through(self, text):
        assert commands.parse_model_command(text) == (False, None, None)


class TestSpawnDefault:
    def test_defaults_to_fable_and_persists(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                assert await db.get_spawn_model("daily") == "fable"
                await db.set_spawn_model("daily", "opus")
                assert await db.get_spawn_model("daily") == "opus"
                assert await db.get_spawn_model("infra") == "fable"  # per-vault
        _run(t())

    def test_orchestrator_handle_model_sets_default(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                reply = await commands.handle_model(
                    db, _profile(), is_orchestrator=True, room_id=None,
                    choice="opus",
                )
                assert "Opus" in reply and "Daily" in reply
                assert await db.get_spawn_model("daily") == "opus"
                shown = await commands.handle_model(
                    db, _profile(), is_orchestrator=True, room_id=None,
                    choice=None,
                )
                assert "Opus" in shown
        _run(t())


class TestRoomModel:
    def test_conversation_model_roundtrip(self, tmp_path):
        # Also proves migration 005 applied (the column exists).
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(
                    vault_id="daily", matrix_room_id="!r:hs", model="fable",
                )
                conv = await db.get_conversation_by_room("!r:hs")
                assert conv.model == "fable"
        _run(t())

    def test_ephemeral_handle_model_switches_room(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(
                    vault_id="daily", matrix_room_id="!r:hs", model="fable",
                )
                reply = await commands.handle_model(
                    db, _profile(), is_orchestrator=False, room_id="!r:hs",
                    choice="opus",
                )
                assert "Opus" in reply
                conv = await db.get_conversation_by_room("!r:hs")
                assert conv.model == "opus"
        _run(t())

    def test_ephemeral_show_and_missing_room(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(
                    vault_id="daily", matrix_room_id="!r:hs", model=None,
                )
                shown = await commands.handle_model(
                    db, _profile(), is_orchestrator=False, room_id="!r:hs",
                    choice=None,
                )
                assert "Fable" in shown        # None renders as the default
                missing = await commands.handle_model(
                    db, _profile(), is_orchestrator=False, room_id="!nope:hs",
                    choice="fable",
                )
                assert "no active conversation" in missing
        _run(t())

    def test_new_ephemeral_carries_room_model(self, tmp_path):
        # !new resets context but must NOT reset the room's model choice.
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(
                    vault_id="daily", matrix_room_id="!r:hs", model="opus",
                )
                await commands.handle_new_ephemeral(db, "!r:hs")
                conv = await db.get_conversation_by_room("!r:hs")
                assert conv.model == "opus"
        _run(t())


class TestFableFooter:
    """The router's reply footer (pure rendering) + the worker's result facts."""

    def _render(self, result):
        from api.router import _format_ask_claude_message
        return _format_ask_claude_message("answer", result, None, "daily")

    def test_fable_room_shows_week_pct(self):
        msg = self._render({"fable_room": True, "fable_week_pct": 23.0})
        assert "Fable week: 23%" in msg

    def test_forced_room_says_opus_until_reset(self):
        msg = self._render({
            "fable_room": True, "fable_forced": True, "fable_week_pct": 97.0,
        })
        assert "97%" in msg and "Opus" in msg and "reset" in msg

    def test_opus_room_has_no_footer(self):
        assert "Fable" not in self._render({"model_used": "opus"})

    def test_unknown_pct_still_renders(self):
        msg = self._render({"fable_room": True, "fable_week_pct": None})
        assert "Fable week: unknown" in msg

    def test_worker_result_carries_the_facts(self):
        R.set_usage_gate(None)
        try:
            fable = AC._format_result(
                "hi", [], [], [], None, None,
                model_used="claude-fable-5", fable_room=True,
            )
            assert fable["fable_room"] is True
            assert fable["fable_forced"] is False
            forced = AC._format_result(
                "hi", [], [], [], None, None,
                model_used="opus", fable_room=True,
            )
            assert forced["fable_forced"] is True
            opus = AC._format_result(
                "hi", [], [], [], None, None,
                model_used="opus", fable_room=False,
            )
            assert "fable_room" not in opus and opus["model_used"] == "opus"
        finally:
            R.set_usage_gate(None)
