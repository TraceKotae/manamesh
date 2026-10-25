"""The assistant never answers itself: everything it posts — its text, the briefing's voice
message, an answer read aloud (ADR-0087), and whatever it posts next — comes back to it through
sync and must stop at the door, and no finished job may start a chain that comes back round.

Two properties hold that up, and this file pins both where the gate can see them:

  * every inbound handler the bot registers drops an event whose sender is the bot itself. The
    test walks the callbacks `start()` actually registers, so a handler added later (video, a
    generated image) is checked without an edit here — or fails until the test knows its event;
  * the job graph only runs forward: message -> create_room | transcribe -> ask_claude ->
    speak_reply -> nothing, and every headless job (the briefing's, the recordings') finishes
    creating nothing.

The same walk pins a third ([[obsidianai-api-door-closed]]): the bot acts for its owner alone —
an event from any other account reaches nothing at any handler, and leaves one line saying so.

Hermetic: real aiosqlite on a tmp file via asyncio.run (close guaranteed), nio events parsed
from their wire form, no network.
"""
import asyncio
import logging
import types
from contextlib import asynccontextmanager

import nio
import pytest

import api.router as router
from bot.matrix_bot import MatrixBot
from db.database import Database
from vault_profiles import VaultProfile

BOT = "@obsidianai:matrix.manamesh.org"
HUMAN = "@daniel:matrix.manamesh.org"
STRANGER = "@kestra:matrix.manamesh.org"   # another account of the estate's: not the owner
MAIN_ROOM = "!orch:matrix.manamesh.org"

# The wire content of one event per inbound type the bot handles. A new handler for a type
# not listed here fails test_every_handler_is_known until its example is added.
CONTENT = {
    nio.RoomMessageText: {"msgtype": "m.text", "body": "hello"},
    nio.RoomMessageAudio: {"msgtype": "m.audio", "body": "voice.ogg", "url": "mxc://hs/a"},
    nio.RoomMessageImage: {"msgtype": "m.image", "body": "picture.png", "url": "mxc://hs/i"},
    nio.RoomMessageFile: {"msgtype": "m.file", "body": "notes.pdf", "url": "mxc://hs/f"},
}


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
        id="daily", display_name="Daily", git_url="u", worker_vault_path="/w",
        index_path="/i", system_prompt_file="p.md", matrix_room_id=MAIN_ROOM,
    )


def _event(cls, sender, content=None):
    return nio.Event.parse_event({
        "type": "m.room.message", "event_id": "$e1", "sender": sender,
        "origin_server_ts": 0, "content": content or CONTENT[cls],
    })


class _Untouchable:
    """A stand-in that fails the test on ANY use: the own-event path must reach nothing."""

    def __init__(self, what):
        self._what = what

    def __getattr__(self, name):
        raise AssertionError(f"the bot's own event reached {self._what}.{name}")


async def _started(db, tmp_path):
    settings = types.SimpleNamespace(
        matrix_homeserver="https://matrix.manamesh.org", matrix_user_id=BOT,
        matrix_owner_id=HUMAN,
        matrix_access_token="syt_test_only", worker_heartbeat_timeout=60,
        audio_path=str(tmp_path / "audio"), attachments_path=str(tmp_path / "incoming"),
        claude_usage_url="",
    )
    bot = MatrixBot(settings, db=db, vault_profiles=[_profile()])
    await bot.start()
    bot._initial_sync_done = True
    return bot


def _registered(bot):
    return [(cb.filter, cb.func) for cb in bot.client.event_callbacks]


class TestTheBotIgnoresItself:
    def test_every_handler_is_known(self, tmp_path):
        bot = _run(_started(None, tmp_path))
        registered = {event_type for event_type, _ in _registered(bot)}
        assert registered, "start() registered no inbound handler at all"
        unknown = registered - set(CONTENT)
        assert not unknown, f"teach this test an example event for: {unknown}"

    def test_its_own_events_reach_nothing(self, tmp_path):
        bot = _run(_started(_Untouchable("db"), tmp_path))

        async def refuse(*a, **k):
            raise AssertionError("the bot's own event reached Matrix")
        bot.client.download = refuse
        bot.send_message = refuse
        room = nio.MatrixRoom(MAIN_ROOM, BOT)
        for event_type, handler in _registered(bot):
            _run(handler(room, _event(event_type, BOT)))   # returns, touching nothing

    def test_the_same_events_from_a_person_reach_the_queue(self, tmp_path):
        # Without this, a handler broken before its guard would pass the test above for nothing.
        async def download(url, *a, **k):
            return types.SimpleNamespace(body=b"bytes", content_type="application/octet-stream")

        async def sent(text, room_id):
            return "$ack"

        for event_type, _ in _registered(_run(_started(None, tmp_path))):
            async def go(event_type=event_type):
                async with _fresh_db(tmp_path / event_type.__name__) as db:
                    bot = await _started(db, tmp_path)
                    bot.client.download = download
                    bot.send_message = sent
                    handler = dict(_registered(bot))[event_type]
                    await handler(nio.MatrixRoom(MAIN_ROOM, BOT), _event(event_type, HUMAN))
                    assert await db.count_pending_jobs() == 1, event_type.__name__
            (tmp_path / event_type.__name__).mkdir()
            _run(go())


class TestTheBotActsForItsOwnerAlone:
    """[[obsidianai-api-door-closed]]: the person in the control above is the owner; the same
    events from any other account reach nothing — no queue, no reply, no download — and each
    leaves one line naming its sender."""

    def _strangers_events(self, bot):
        for event_type, handler in _registered(bot):
            yield handler, _event(event_type, STRANGER)
            if event_type is nio.RoomMessageText:   # a command answers without the queue
                yield handler, _event(event_type, STRANGER, {"msgtype": "m.text", "body": "!help"})

    def test_a_strangers_events_reach_nothing(self, tmp_path, caplog):
        bot = _run(_started(_Untouchable("db"), tmp_path))

        async def refuse(*a, **k):
            raise AssertionError("a stranger's event reached Matrix")
        bot.client.download = refuse
        bot.send_message = refuse
        room = nio.MatrixRoom(MAIN_ROOM, BOT)
        events = list(self._strangers_events(bot))
        with caplog.at_level(logging.WARNING, logger="bot.matrix_bot"):
            for handler, event in events:
                _run(handler(room, event))                     # returns, touching nothing
        dropped = [r for r in caplog.records if STRANGER in r.getMessage()]
        assert len(dropped) == len(events), [r.getMessage() for r in caplog.records]

    def test_its_own_events_leave_no_line(self, tmp_path, caplog):
        # its own come back on every send: a line each would bury the strangers'
        bot = _run(_started(_Untouchable("db"), tmp_path))
        room = nio.MatrixRoom(MAIN_ROOM, BOT)
        with caplog.at_level(logging.WARNING, logger="bot.matrix_bot"):
            for event_type, handler in _registered(bot):
                _run(handler(room, _event(event_type, BOT)))
        assert not caplog.records

    def test_an_owner_that_is_the_bot_itself_still_ignores_its_echo(self, tmp_path):
        # the order of the two checks: a misconfigured owner must not turn the echo into a loop
        bot = _run(_started(_Untouchable("db"), tmp_path))
        bot.settings.matrix_owner_id = BOT
        room = nio.MatrixRoom(MAIN_ROOM, BOT)
        for event_type, handler in _registered(bot):
            _run(handler(room, _event(event_type, BOT)))


# --- the job graph runs one way --------------------------------------------------

# What finishing a job may create, at most. Keys are every job type; a type missing here
# fails test_every_job_type_has_its_successors_pinned.
SUCCESSORS = {
    "create_room": {"ask_claude"},
    "transcribe": {"ask_claude"},
    "ask_claude": {"speak_reply"},         # only in a room with its answers read aloud
    "speak_reply": set(),
    "email_digest": set(),
    "briefing_assemble": set(),
    "recording_notes": set(),
    "recording_analysis": set(),
    "recording_meeting": set(),
}

RESULTS = {
    "create_room": {"title": "T", "context": "C", "sender": HUMAN, "display_transcription": "hi"},
    "transcribe": {"transcription": "hello", "display_transcription": "hello"},
    "ask_claude": {"response_text": "An answer."},
    "speak_reply": {"skipped": "no speakable text"},
    "email_digest": {"status": "ok"},
    "briefing_assemble": {"status": "ok", "audio": True},
    "recording_notes": {"status": "ok"},
    "recording_analysis": {"status": "ok"},
    "recording_meeting": {"status": "ok"},
}


class _Bot:
    async def create_ephemeral_room(self, profile, room_name, user_id):
        return "!ws:matrix.manamesh.org"

    def register_ephemeral_room(self, room_id, vault_id):
        pass

    async def send_message(self, text, room_id):
        return "$ev"

    async def redact_message(self, event_id, room_id):
        pass

    async def send_audio(self, path, room_id, description=""):
        return True


def test_every_job_type_has_its_successors_pinned():
    import ast
    from pathlib import Path

    tree = ast.parse((Path(__file__).resolve().parent.parent / "worker" / "main.py").read_text())
    (registry,) = [
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "HANDLERS" for t in node.targets)
    ]
    assert {k.value for k in registry.keys} == set(SUCCESSORS)


def test_the_pinned_graph_has_no_cycle():
    def reaches(start, seen=()):
        for nxt in SUCCESSORS[start]:
            assert nxt not in seen + (start,), f"{start} -> {nxt} closes a loop"
            reaches(nxt, seen + (start,))
    for job_type in SUCCESSORS:
        reaches(job_type)


@pytest.mark.parametrize("job_type", sorted(SUCCESSORS))
def test_finishing_a_job_creates_only_its_successors(tmp_path, job_type):
    async def go():
        async with _fresh_db(tmp_path) as db:
            headless = job_type in router._RECORDING_JOB_TYPES
            conv = (await db.get_or_create_recording_conversation("daily") if headless else
                    await db.create_conversation(
                        vault_id="daily", matrix_room_id="!ws:matrix.manamesh.org",
                        tts=True))            # the widest case: answers read aloud
            msg = await db.create_message(conv.id, "user", content_text="hi", vault_id="daily")
            job = await db.create_job(conv.id, job_type, {"text": "hi", "job_file": "x"},
                                      message_id=msg.id, vault_id="daily")
            await db.claim_job(job.id)
            request = types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(
                db=db, bot=_Bot(), vault_profiles=[_profile()],
                settings=types.SimpleNamespace(quartz_base_url=""),
            )))
            await router.complete_job(
                job.id, types.SimpleNamespace(result=RESULTS[job_type]), request,
            )
            created = await db.db.execute_fetchall(
                "SELECT type FROM jobs WHERE id != ?", (job.id,))
            assert {r["type"] for r in created} <= SUCCESSORS[job_type]
            if job_type in ("create_room", "transcribe", "ask_claude"):
                assert {r["type"] for r in created} == SUCCESSORS[job_type]   # and not vacuously
    _run(go())
