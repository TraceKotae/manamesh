"""ADR-0087: the !tts command, where it is stored, and how a new workspace is stamped with it.
The ADR-0051 !model shape, mirrored — so this file mirrors test_model_command.py.

DB tests run the real migrations against a tmp SQLite file, driven via asyncio.run (the
suite's no-pytest-asyncio convention, close guaranteed — the 2026-07-22 CI hang).
"""
import asyncio
import types
from contextlib import asynccontextmanager

import pytest

import bot.matrix_bot as matrix_bot_mod
from bot import commands
from bot.matrix_bot import MatrixBot
from db.database import Database
from vault_profiles import VaultProfile


def _run(coro):
    return asyncio.run(coro)


@asynccontextmanager
async def _fresh_db(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.init()
    try:
        yield db
    finally:
        await db.close()


def _profile(**kw):
    base = dict(
        id="daily", display_name="Daily",
        git_url="u", worker_vault_path="/w", index_path="/i",
        system_prompt_file="p.md", matrix_room_id="!orch:hs",
    )
    base.update(kw)
    return VaultProfile(**base)


class TestParseTtsCommand:
    @pytest.mark.parametrize("text,choice", [
        ("!tts on", True), ("!tts off", False), ("!TTS  On", True),
    ])
    def test_accepted_forms(self, text, choice):
        assert commands.parse_tts_command(text) == (True, choice, None)

    def test_bare_tts_shows_state(self):
        assert commands.parse_tts_command("!tts") == (True, None, None)

    @pytest.mark.parametrize("text", ["!tts loud", "!tts-on", "!tts on please"])
    def test_unknown_argument_complains(self, text):
        is_cmd, choice, err = commands.parse_tts_command(text)
        assert is_cmd and choice is None and "`!tts on`" in err

    @pytest.mark.parametrize("text", ["!ttsx", "!model", "hello", "tts on"])
    def test_non_commands_pass_through(self, text):
        assert commands.parse_tts_command(text) == (False, None, None)


class TestStorage:
    def test_spawn_default_is_off_per_vault_and_persists(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                assert await db.get_spawn_tts("daily") is False
                await db.set_spawn_tts("daily", True)
                assert await db.get_spawn_tts("daily") is True
                assert await db.get_spawn_tts("infra") is False
                await db.set_spawn_tts("daily", False)
                assert await db.get_spawn_tts("daily") is False
        _run(t())

    def test_room_setting_roundtrip_and_pre_feature_rows_read_off(self, tmp_path):
        # Also proves migration 006 applied (the column exists).
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(vault_id="daily", matrix_room_id="!on:hs", tts=True)
                assert (await db.get_conversation_by_room("!on:hs")).tts is True
                # A row written without the column — every room from before the feature.
                await db.db.execute(
                    "INSERT INTO conversations (id, created_at, updated_at, status, vault_id, "
                    "matrix_room_id) VALUES ('old', 'x', 'x', 'active', 'daily', '!old:hs')"
                )
                await db.db.commit()
                assert (await db.get_conversation_by_room("!old:hs")).tts is False
        _run(t())


class TestHandleTts:
    def test_orchestrator_sets_and_shows_the_spawn_default(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                reply = await commands.handle_tts(
                    db, _profile(), is_orchestrator=True, room_id=None, choice=True,
                )
                assert "Daily" in reply and "**on**" in reply
                assert await db.get_spawn_tts("daily") is True
                shown = await commands.handle_tts(
                    db, _profile(), is_orchestrator=True, room_id=None, choice=None,
                )
                assert "**on**" in shown
        _run(t())

    def test_workspace_switches_only_its_room(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(vault_id="daily", matrix_room_id="!a:hs")
                await db.create_conversation(vault_id="daily", matrix_room_id="!b:hs")
                reply = await commands.handle_tts(
                    db, _profile(), is_orchestrator=False, room_id="!a:hs", choice=True,
                )
                assert "read aloud" in reply
                assert (await db.get_conversation_by_room("!a:hs")).tts is True
                assert (await db.get_conversation_by_room("!b:hs")).tts is False
                assert await db.get_spawn_tts("daily") is False   # the default is untouched
                off = await commands.handle_tts(
                    db, _profile(), is_orchestrator=False, room_id="!a:hs", choice=False,
                )
                assert "text only" in off
                assert (await db.get_conversation_by_room("!a:hs")).tts is False
        _run(t())

    def test_workspace_show_and_missing_room(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(vault_id="daily", matrix_room_id="!r:hs")
                shown = await commands.handle_tts(
                    db, _profile(), is_orchestrator=False, room_id="!r:hs", choice=None,
                )
                assert "**off**" in shown
                missing = await commands.handle_tts(
                    db, _profile(), is_orchestrator=False, room_id="!nope:hs", choice=True,
                )
                assert "no active conversation" in missing
        _run(t())

    def test_new_keeps_the_room_setting(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(
                    vault_id="daily", matrix_room_id="!r:hs", model="opus", tts=True,
                )
                await commands.handle_new_ephemeral(db, "!r:hs")
                conv = await db.get_conversation_by_room("!r:hs")
                assert conv.tts is True and conv.model == "opus"
        _run(t())


def _bot(db):
    settings = types.SimpleNamespace(
        matrix_homeserver="https://matrix.manamesh.org",
        matrix_user_id="@obsidianai:matrix.manamesh.org",
        matrix_access_token="syt_test_only",
        worker_heartbeat_timeout=60,
        web_allowlist_path="/nonexistent",
        claude_usage_url="",
    )
    return MatrixBot(settings, db=db, vault_profiles=[_profile()])


class TestBotWiring:
    def test_dispatcher_routes_tts_in_both_room_kinds(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                bot = _bot(db)
                await db.create_conversation(vault_id="daily", matrix_room_id="!ws:hs")
                on = await bot._try_dispatch_command(
                    "!tts on", _profile(), is_orchestrator=False, room_id="!ws:hs",
                )
                assert "read aloud" in on
                assert (await db.get_conversation_by_room("!ws:hs")).tts is True
                err = await bot._try_dispatch_command(
                    "!tts loud", _profile(), is_orchestrator=True, room_id="!orch:hs",
                )
                assert "`!tts on`" in err
                assert await db.get_spawn_tts("daily") is False
        _run(t())

    def test_a_new_workspace_is_stamped_with_both_spawn_defaults(self, tmp_path, monkeypatch):
        async def t():
            async with _fresh_db(tmp_path) as db:
                bot = _bot(db)

                async def sent(text, room_id):
                    return "$ack"
                monkeypatch.setattr(bot, "send_message", sent)

                await db.set_spawn_tts("daily", True)
                await db.set_spawn_model("daily", "opus")
                await bot._handle_orchestrator_message("plan my week", "$e1", "@d:hs", _profile())
                await db.set_spawn_tts("daily", False)       # a later flip in the main room
                await bot._handle_orchestrator_message("and my month", "$e2", "@d:hs", _profile())

                rows = await db.db.execute_fetchall(
                    "SELECT model, tts FROM conversations ORDER BY created_at"
                )
                assert [(r["model"], r["tts"]) for r in rows] == [("opus", 1), ("opus", 0)]
        _run(t())

    def test_the_stamp_is_shared_by_every_spawn_path(self):
        # Voice and file messages in a main room spawn workspaces too; all three paths must
        # go through the one helper, or a new default would reach only some of them.
        import inspect
        src = inspect.getsource(matrix_bot_mod.MatrixBot)
        assert src.count("self._new_workspace_conversation(profile)") == 3
        assert src.count("get_spawn_tts") == 1
