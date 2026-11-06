"""The command list (bot/help.py): held to the code, rendered for both room kinds, and posted
as a new workspace's first message.

The table is only worth having if it cannot drift, so the first two classes hold it to the
code from both sides: every `!word` the bot matches must be documented and every documented
word must still be matched (read from the source, so a new command added anywhere in bot/
counts), and each room kind the table claims must be the one the dispatcher answers in.

Hermetic: real aiosqlite on a tmp file via asyncio.run (the suite's no-pytest-asyncio
convention, close guaranteed), a stub bot, no network.
"""
import ast
import asyncio
import re
import types
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

import bot.matrix_bot as matrix_bot_mod
from bot.help import HELP, render_help
from bot.matrix_bot import MatrixBot
from db.database import Database
from vault_profiles import VaultProfile

BOT_DIR = Path(__file__).resolve().parent.parent / "bot"

# Matched as a message PREFIX by the two message handlers (`_handle_orchestrator_message`,
# `_handle_ephemeral_message`), never by the dispatcher, because the rest of the line is the
# message itself.
PREFIX_COMMANDS = {"!plan"}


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


def _profile():
    return VaultProfile(
        id="daily", display_name="Daily", git_url="u",
        worker_vault_path="/w", index_path="/i", system_prompt_file="p.md",
        matrix_room_id="!orch:hs",
    )


def _matched_words() -> set[str]:
    """Every `!word` a string literal in bot/*.py starts with — the words the code matches.
    help.py is the table itself and is left out; docstrings are prose, not matching. A word
    runs on across a hyphen followed by a letter, so `!tts-eng` is a command of its own and
    not one more `!tts` (2026-11-06); a bare `!tts-` prefix still reads as `!tts`."""
    words: set[str] = set()
    for path in sorted(BOT_DIR.glob("*.py")):
        if path.name == "help.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {
            id(node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        }
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in docstrings):
                m = re.match(r"![a-z]+(?:-[a-z]+)*", node.value)
                if m:
                    words.add(m.group(0))
    return words


def _documented_words() -> set[str]:
    return {word for entry in HELP for word in entry.commands}


class TestTableMatchesCode:
    def test_the_scan_sees_the_commands(self):
        # Guards the guard: a scan that found nothing would make both tests below vacuous, and
        # one that stopped at a hyphen would let a `!tts-eng` line outlive its command.
        assert {"!end", "!model", "!plan", "!help", "!tts-eng", "!model-fable"} <= _matched_words()

    def test_every_matched_command_is_documented(self):
        missing = _matched_words() - _documented_words()
        assert not missing, f"commands the bot matches but bot/help.py does not list: {missing}"

    def test_every_documented_command_is_still_matched(self):
        stale = _documented_words() - _matched_words()
        assert not stale, f"bot/help.py lists commands the bot no longer matches: {stale}"


def _stub_bot(monkeypatch):
    async def handled(*args, **kwargs):
        return "handled"

    # Every handler the bot imports, so a new command's handler is stubbed without an edit here.
    handlers = [name for name in vars(matrix_bot_mod) if name.startswith("handle_")]
    assert "handle_end" in handlers
    for name in handlers:
        monkeypatch.setattr(matrix_bot_mod, name, handled)
    settings = types.SimpleNamespace(
        matrix_homeserver="https://matrix.manamesh.org",
        matrix_user_id="@obsidianai:matrix.manamesh.org",
        matrix_access_token="syt_test_only",
        worker_heartbeat_timeout=60,
        claude_usage_url="",
    )
    return MatrixBot(settings, db=None, vault_profiles=[_profile()])


class TestRoomKindsMatchDispatcher:
    @pytest.mark.parametrize(
        "word,kind,claimed",
        [
            (word, kind, getattr(entry, kind))
            for entry in HELP
            for word in entry.commands
            if word not in PREFIX_COMMANDS
            for kind in ("workspace", "main")
        ],
    )
    def test_dispatcher_answers_where_the_table_says(self, monkeypatch, word, kind, claimed):
        bot = _stub_bot(monkeypatch)
        got = _run(bot._try_dispatch_command(
            word, _profile(), is_orchestrator=(kind == "main"),
            room_id="!ws:hs", sender="@daniel:hs",
        ))
        if claimed is None:
            assert got is None, f"{word} answers in a {kind} room, but the list says it does not"
        else:
            assert got is not None, f"the list offers {word} in a {kind} room, which ignores it"

    @pytest.mark.parametrize("word", sorted(PREFIX_COMMANDS))
    def test_prefix_commands_stay_out_of_the_dispatcher(self, monkeypatch, word):
        # If one ever moves into the dispatcher, it belongs in the check above instead.
        bot = _stub_bot(monkeypatch)
        for is_orchestrator in (True, False):
            assert _run(bot._try_dispatch_command(
                f"{word} something", _profile(), is_orchestrator=is_orchestrator,
                room_id="!ws:hs", sender="@daniel:hs",
            )) is None


class TestRender:
    @pytest.mark.parametrize("is_orchestrator", [True, False])
    def test_every_command_is_visible_from_both_room_kinds(self, is_orchestrator):
        text = render_help(is_orchestrator=is_orchestrator)
        for entry in HELP:
            assert entry.usage in text

    def test_workspace_list_names_main_room_commands_only_as_elsewhere(self):
        text = render_help(is_orchestrator=False)
        listed, _, elsewhere = text.partition("Only in the main room:")
        assert "`!status`" not in listed and "`!status`" in elsewhere
        assert "- `!end` —" in listed

    def test_main_room_list_names_workspace_commands_only_as_elsewhere(self):
        text = render_help(is_orchestrator=True)
        listed, _, elsewhere = text.partition("Only in a workspace:")
        assert "`!end`" not in listed and "`!end`" in elsewhere
        assert "- `!status` —" in listed

    def test_help_command_answers_with_the_list_for_its_room(self, monkeypatch):
        bot = _stub_bot(monkeypatch)
        for is_orchestrator in (True, False):
            got = _run(bot._try_dispatch_command(
                "!HELP", _profile(), is_orchestrator=is_orchestrator,
                room_id="!ws:hs", sender="@daniel:hs",
            ))
            assert got == render_help(is_orchestrator=is_orchestrator)


class _FakeBot:
    """Records sends; optionally raises on one exact text."""

    def __init__(self, fail_on: str | None = None):
        self.sent: list[tuple[str, str]] = []
        self.fail_on = fail_on

    async def create_ephemeral_room(self, profile, room_name, user_id):
        return "!ws:hs"

    def register_ephemeral_room(self, room_id, vault_id):
        pass

    async def send_message(self, text, room_id):
        if text == self.fail_on:
            raise RuntimeError("matrix said no")
        self.sent.append((room_id, text))
        return f"$event{len(self.sent)}"

    async def redact_message(self, event_id, room_id):
        pass


async def _create_room_completed(db, bot, result):
    from api.router import _complete_create_room

    conv = await db.create_conversation(vault_id="daily")
    msg = await db.create_message(conv.id, "user", content_text="hi", vault_id="daily")
    job = await db.create_job(
        conv.id, "create_room", {"text": "hi"}, message_id=msg.id, vault_id="daily",
    )
    request = types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(
        db=db, bot=bot, vault_profiles=[_profile()],
    )))
    body = types.SimpleNamespace(result=result)
    await _complete_create_room(job, body, request, db, bot, None)


class TestNewWorkspaceOpensWithTheList:
    def test_list_is_the_first_message_in_the_room(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot = _FakeBot()
                await _create_room_completed(db, bot, {
                    "title": "T", "context": "C", "sender": "@daniel:hs",
                    "display_transcription": "hello there",
                })
                in_room = [text for room, text in bot.sent if room == "!ws:hs"]
                assert in_room[0] == render_help(is_orchestrator=False)
                assert in_room[1].startswith("\U0001f3a4")   # the voice echo, after it
                assert in_room[2] == "⏳"                # then the answer's ack
                assert await db.get_pending_job(["ask_claude"]) is not None
        _run(go())

    def test_a_failed_list_costs_neither_the_workspace_nor_the_answer(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot = _FakeBot(fail_on=render_help(is_orchestrator=False))
                await _create_room_completed(db, bot, {
                    "title": "T", "context": "C", "sender": "@daniel:hs",
                })
                assert ("!ws:hs", "⏳") in bot.sent
                assert await db.get_pending_job(["ask_claude"]) is not None
        _run(go())
