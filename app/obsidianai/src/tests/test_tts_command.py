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

    @pytest.mark.parametrize("text", ["!tts-eng kokoro", "!tts-ger", "!tts-eng piper"])
    def test_the_model_commands_are_not_its_own(self, text):
        # Disjoint from parse_tts_model_command, whichever of the two the dispatcher asks first.
        assert commands.parse_tts_command(text) == (False, None, None)


class TestParseTtsModelCommand:
    """ADR-0087 as amended 2026-11-06: !tts-eng / !tts-ger <model>."""

    @pytest.mark.parametrize("text,language,choice", [
        ("!tts-eng kokoro", "en", "kokoro"), ("!tts-ger higgs", "de", "higgs"),
        ("!TTS-Ger   Kokoro", "de", "kokoro"),
    ])
    def test_accepted_forms(self, text, language, choice):
        assert commands.parse_tts_model_command(text) == (True, language, choice, None)

    @pytest.mark.parametrize("text,language", [("!tts-eng", "en"), ("!tts-ger", "de")])
    def test_bare_shows_state(self, text, language):
        assert commands.parse_tts_model_command(text) == (True, language, None, None)

    @pytest.mark.parametrize("text", ["!tts-eng piper", "!tts-ger kokoro please", "!tts-eng on"])
    def test_a_model_it_does_not_know_complains(self, text):
        is_cmd, _language, choice, err = commands.parse_tts_model_command(text)
        assert is_cmd and choice is None
        assert err.startswith("Only `higgs` and `kokoro` here")

    @pytest.mark.parametrize("text", ["!tts", "!tts on", "!tts-english kokoro", "!tts-de x", "hi"])
    def test_other_text_passes_through(self, text):
        assert commands.parse_tts_model_command(text) == (False, None, None, None)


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


class TestModelStorage:
    def test_spawn_defaults_are_higgs_per_vault_and_language_and_persist(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                assert await db.get_spawn_tts_model("daily", "en") == "higgs"
                await db.set_spawn_tts_model("daily", "en", "kokoro")
                assert await db.get_spawn_tts_model("daily", "en") == "kokoro"
                assert await db.get_spawn_tts_model("daily", "de") == "higgs"
                assert await db.get_spawn_tts_model("infra", "en") == "higgs"
        _run(t())

    def test_a_language_it_does_not_have_is_refused(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                conv = await db.create_conversation(vault_id="daily", matrix_room_id="!r:hs")
                with pytest.raises(KeyError):
                    await db.set_conversation_tts_model(conv.id, "fr", "kokoro")
                with pytest.raises(KeyError):
                    await db.set_spawn_tts_model("daily", "fr", "kokoro")
        _run(t())

    def test_room_models_roundtrip_and_pre_feature_rows_read_higgs(self, tmp_path):
        # Also proves migration 007 applied (the columns exist).
        async def t():
            async with _fresh_db(tmp_path) as db:
                conv = await db.create_conversation(
                    vault_id="daily", matrix_room_id="!r:hs", tts_model_de="kokoro",
                )
                got = await db.get_conversation_by_room("!r:hs")
                assert got.tts_models() == {"en": "higgs", "de": "kokoro"}
                await db.set_conversation_tts_model(conv.id, "en", "kokoro")
                got = await db.get_conversation_by_room("!r:hs")
                assert (got.tts_model_en, got.tts_model_de) == ("kokoro", "kokoro")
                # A row written without the columns — every room from before the commands.
                await db.db.execute(
                    "INSERT INTO conversations (id, created_at, updated_at, status, vault_id, "
                    "matrix_room_id) VALUES ('old', 'x', 'x', 'active', 'daily', '!old:hs')"
                )
                await db.db.commit()
                old = await db.get_conversation_by_room("!old:hs")
                assert (old.tts_model_en, old.tts_model_de) == (None, None)
                assert old.tts_models() == {"en": "higgs", "de": "higgs"}
        _run(t())


class TestHandleTtsModel:
    def test_orchestrator_sets_and_shows_the_spawn_default(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                reply = await commands.handle_tts_model(
                    db, _profile(), is_orchestrator=True, room_id=None,
                    language="en", choice="kokoro",
                )
                assert "Daily" in reply and "English" in reply and "**kokoro**" in reply
                assert await db.get_spawn_tts_model("daily", "en") == "kokoro"
                assert await db.get_spawn_tts_model("daily", "de") == "higgs"
                shown = await commands.handle_tts_model(
                    db, _profile(), is_orchestrator=True, room_id=None,
                    language="de", choice=None,
                )
                assert "German" in shown and "**higgs**" in shown
        _run(t())

    def test_workspace_switches_only_its_room_and_language(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(vault_id="daily", matrix_room_id="!a:hs", tts=True)
                await db.create_conversation(vault_id="daily", matrix_room_id="!b:hs", tts=True)
                reply = await commands.handle_tts_model(
                    db, _profile(), is_orchestrator=False, room_id="!a:hs",
                    language="en", choice="kokoro",
                )
                assert reply == "This workspace now reads English answers with **kokoro**."
                a = await db.get_conversation_by_room("!a:hs")
                assert a.tts_models() == {"en": "kokoro", "de": "higgs"} and a.tts is True
                b = await db.get_conversation_by_room("!b:hs")
                assert b.tts_models() == {"en": "higgs", "de": "higgs"}
                assert await db.get_spawn_tts_model("daily", "en") == "higgs"  # untouched
                shown = await commands.handle_tts_model(
                    db, _profile(), is_orchestrator=False, room_id="!a:hs",
                    language="en", choice=None,
                )
                assert shown == "This workspace reads English answers with **kokoro**."
        _run(t())

    def test_a_room_not_read_aloud_is_told_so_and_stays_text_only(self, tmp_path):
        # !tts on / !tts off stay !tts's alone (Daniel, 2026-11-06): a model is no switch.
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(vault_id="daily", matrix_room_id="!r:hs")
                reply = await commands.handle_tts_model(
                    db, _profile(), is_orchestrator=False, room_id="!r:hs",
                    language="de", choice="kokoro",
                )
                assert "`!tts on`" in reply
                conv = await db.get_conversation_by_room("!r:hs")
                assert conv.tts is False and conv.tts_model_de == "kokoro"
        _run(t())

    def test_missing_room(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                missing = await commands.handle_tts_model(
                    db, _profile(), is_orchestrator=False, room_id="!nope:hs",
                    language="en", choice="kokoro",
                )
                assert "no active conversation" in missing
        _run(t())

    def test_new_keeps_the_rooms_models(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                await db.create_conversation(
                    vault_id="daily", matrix_room_id="!r:hs", tts=True,
                    tts_model_en="kokoro", tts_model_de="kokoro",
                )
                await commands.handle_new_ephemeral(db, "!r:hs")
                conv = await db.get_conversation_by_room("!r:hs")
                assert conv.tts is True
                assert conv.tts_models() == {"en": "kokoro", "de": "kokoro"}
        _run(t())


def _bot(db):
    settings = types.SimpleNamespace(
        matrix_homeserver="https://matrix.manamesh.org",
        matrix_user_id="@obsidianai:matrix.manamesh.org",
        matrix_access_token="syt_test_only",
        worker_heartbeat_timeout=60,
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

    def test_dispatcher_routes_the_model_commands_in_both_room_kinds(self, tmp_path):
        async def t():
            async with _fresh_db(tmp_path) as db:
                bot = _bot(db)
                await db.create_conversation(vault_id="daily", matrix_room_id="!ws:hs", tts=True)
                got = await bot._try_dispatch_command(
                    "!tts-eng kokoro", _profile(), is_orchestrator=False, room_id="!ws:hs",
                )
                assert "**kokoro**" in got
                assert (await db.get_conversation_by_room("!ws:hs")).tts_model_en == "kokoro"
                main = await bot._try_dispatch_command(
                    "!tts-ger kokoro", _profile(), is_orchestrator=True, room_id="!orch:hs",
                )
                assert "German" in main
                assert await db.get_spawn_tts_model("daily", "de") == "kokoro"
                err = await bot._try_dispatch_command(
                    "!tts-eng piper", _profile(), is_orchestrator=False, room_id="!ws:hs",
                )
                assert "`kokoro`" in err
                conv = await db.get_conversation_by_room("!ws:hs")
                assert conv.tts_models() == {"en": "kokoro", "de": "higgs"}   # nothing moved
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

    def test_a_new_workspace_is_stamped_with_the_spawn_models(self, tmp_path, monkeypatch):
        async def t():
            async with _fresh_db(tmp_path) as db:
                bot = _bot(db)

                async def sent(text, room_id):
                    return "$ack"
                monkeypatch.setattr(bot, "send_message", sent)

                await db.set_spawn_tts_model("daily", "en", "kokoro")
                await bot._handle_orchestrator_message("plan my week", "$e1", "@d:hs", _profile())
                await db.set_spawn_tts_model("daily", "de", "kokoro")   # a later flip
                await bot._handle_orchestrator_message("and my month", "$e2", "@d:hs", _profile())

                rows = await db.db.execute_fetchall(
                    "SELECT tts_model_en, tts_model_de FROM conversations ORDER BY created_at"
                )
                assert [(r["tts_model_en"], r["tts_model_de"]) for r in rows] == [
                    ("kokoro", "higgs"), ("kokoro", "kokoro"),
                ]
        _run(t())

    def test_the_stamp_is_shared_by_every_spawn_path(self):
        # Voice and file messages in a main room spawn workspaces too; all three paths must
        # go through the one helper, or a new default would reach only some of them.
        import inspect
        src = inspect.getsource(matrix_bot_mod.MatrixBot)
        assert src.count("self._new_workspace_conversation(profile)") == 3
        assert src.count("get_spawn_tts(") == 1
        assert src.count("get_spawn_tts_model(") == 2   # one per language, in the one helper
