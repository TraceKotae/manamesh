"""ADR-0087: an answer read aloud, end to end short of the network — the router queues a
speech job behind a room's text answer, the worker renders it through a fake portal, the
router posts the audio and deletes the file, and a failure reaches the room as one line.

Hermetic: real aiosqlite on a tmp file via asyncio.run (close guaranteed), a fake TtsClient,
a recording stub bot, files under tmp_path standing in for the shared /data volume.
"""
import asyncio
import os
import types
from contextlib import asynccontextmanager

import pytest

import api.router as router
from db.database import Database
from handlers import speak_reply
from tts_client import TtsError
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


def _profile():
    return VaultProfile(
        id="daily", display_name="Daily", git_url="u", worker_vault_path="/w",
        index_path="/i", system_prompt_file="p.md", matrix_room_id="!orch:hs",
    )


# --- the worker's handler ----------------------------------------------------


class _FakeTts:
    calls: list = []
    fail_with: Exception | None = None

    def __init__(self, base_url, *a, **k):
        self.base_url = base_url

    def synthesise(self, text, **kwargs):
        _FakeTts.calls.append((self.base_url, text, kwargs))
        if _FakeTts.fail_with:
            raise _FakeTts.fail_with
        return b"OggS-fake-opus"


@pytest.fixture
def fake_portal(monkeypatch, tmp_path):
    _FakeTts.calls = []
    _FakeTts.fail_with = None
    monkeypatch.setattr(speak_reply, "TtsClient", _FakeTts)
    monkeypatch.setattr(speak_reply, "AUDIO_DROP_DIR", str(tmp_path / "speech-replies"))
    return _FakeTts


def _config(tts_url="http://100.94.23.126:8000"):
    return types.SimpleNamespace(tts_url=tts_url)


def _job(text, job_id="j1"):
    return {"id": job_id, "payload": {"text": text}}


class TestHandler:
    def test_renders_on_higgs_in_the_english_voice_and_drops_the_audio(self, fake_portal):
        result = speak_reply.handle_speak_reply(
            _job("**Done.** I linked [[notes/Guitar]] to the plan for you."),
            None, _config(), _profile(),
        )
        (url, text, kw), = fake_portal.calls
        assert url == "http://100.94.23.126:8000"
        assert text == "Done. I linked Guitar to the plan for you."
        # The render is named after its job: that name is how the wall's `speak` station
        # finds the portal row ([[hub-oai-speak-stage]]).
        assert kw == {
            "target": "ephemeral", "model": "higgs", "voice": "boson_mabel",
            "fmt": "opus", "filename": "speak_reply-j1", "wait_seconds": 21600,
        }
        assert result["language"] == "en" and result["voice"] == "boson_mabel"
        assert result["audio_path"].endswith("/speech-replies/j1.opus")
        with open(result["audio_path"], "rb") as f:
            assert f.read() == b"OggS-fake-opus"

    def test_a_german_answer_gets_the_german_voice(self, fake_portal):
        result = speak_reply.handle_speak_reply(
            _job("Ich habe die Notiz angelegt und mit dem Projekt verknüpft."),
            None, _config(), _profile(),
        )
        assert fake_portal.calls[0][2]["voice"] == "pick_de_prose_04"
        assert result["language"] == "de"

    def test_nothing_speakable_asks_the_portal_nothing(self, fake_portal):
        result = speak_reply.handle_speak_reply(
            _job("```\nonly code\n```"), None, _config(), _profile(),
        )
        assert result == {"skipped": "no speakable text"}
        assert fake_portal.calls == []

    def test_without_a_portal_url_the_job_fails_by_name(self, fake_portal):
        with pytest.raises(RuntimeError, match="TTS_URL"):
            speak_reply.handle_speak_reply(_job("hello there"), None, _config(""), _profile())

    def test_a_portal_failure_fails_the_job(self, fake_portal):
        fake_portal.fail_with = TtsError("tts job x failed: card refused: no grant")
        with pytest.raises(TtsError, match="card refused"):
            speak_reply.handle_speak_reply(_job("hello there"), None, _config(), _profile())


# --- the router ----------------------------------------------------------------


class _Bot:
    def __init__(self, audio_ok=True, audio_raises=False):
        self.texts: list[tuple[str, str]] = []
        self.audio: list[tuple[str, str, str]] = []
        self.audio_ok = audio_ok
        self.audio_raises = audio_raises

    async def send_message(self, text, room_id):
        self.texts.append((room_id, text))
        return "$ev"

    async def redact_message(self, event_id, room_id):
        pass

    async def send_audio(self, path, room_id, description=""):
        if self.audio_raises:
            raise RuntimeError("matrix upload failed")
        self.audio.append((path, room_id, description))
        return self.audio_ok


def _request(db, bot):
    return types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(
        db=db, bot=bot, vault_profiles=[_profile()], settings=types.SimpleNamespace(
            quartz_base_url="",
        ),
    )))


async def _answered(db, bot, *, tts):
    """A person's message, its answer job, and that job completed — the bot's own order: the
    message row first, then the job carrying it (bot/matrix_bot.py)."""
    conv = await db.create_conversation(vault_id="daily", matrix_room_id="!ws:hs", tts=tts)
    asked = await db.create_message(conv.id, "user", content_text="q")
    job = await db.create_job(conv.id, "ask_claude", {"text": "q"}, message_id=asked.id,
                              vault_id="daily")
    await db.claim_job(job.id)
    body = types.SimpleNamespace(result={"response_text": "Here is **the** answer."})
    await router._complete_ask_claude(job, body, _request(db, bot), db, bot, None)
    return conv, asked


class TestRouterQueuesSpeech:
    def test_a_room_with_tts_on_gets_a_speech_job_after_its_text(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot = _Bot()
                conv, asked = await _answered(db, bot, tts=True)
                assert bot.texts == [("!ws:hs", "Here is **the** answer.")]
                job = await db.get_pending_job(["speak_reply"])
                assert job is not None and job.conversation_id == conv.id
                assert '"Here is **the** answer."' in job.payload
                # The CHAIN's message, like every other link — never the assistant message it
                # reads: the wall keys a message's strip on this id, and the speech drew as a
                # strip of its own while it carried the answer's ([[hub-oai-speak-stage]]).
                (assistant,) = [m for m in await db.get_conversation_messages(conv.id)
                                if m.role == "assistant"]
                assert job.message_id == asked.id != assistant.id
        _run(go())

    def test_a_room_with_tts_off_gets_none(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                await _answered(db, _Bot(), tts=False)
                assert await db.get_pending_job(["speak_reply"]) is None
        _run(go())


async def _speech_job(db):
    conv = await db.create_conversation(vault_id="daily", matrix_room_id="!ws:hs", tts=True)
    job = await db.create_job(conv.id, "speak_reply", {"text": "hi"}, vault_id="daily")
    await db.claim_job(job.id)
    return job


class TestRouterPostsSpeech:
    @pytest.fixture(autouse=True)
    def shared_data(self, monkeypatch, tmp_path):
        root = tmp_path / "data"
        (root / "speech-replies").mkdir(parents=True)
        monkeypatch.setattr(router, "_SHARED_DATA", str(root) + "/")
        return root

    def _audio(self, shared_data):
        path = shared_data / "speech-replies" / "j1.opus"
        path.write_bytes(b"OggS")
        return str(path)

    def test_posts_the_voice_message_into_the_room_and_deletes_the_file(self, tmp_path, shared_data):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot, job, path = _Bot(), await _speech_job(db), self._audio(shared_data)
                body = types.SimpleNamespace(result={"audio_path": path})
                await router._complete_speak_reply(job, body, _request(db, bot), bot)
                assert [(p, r) for p, r, _ in bot.audio] == [(os.path.realpath(path), "!ws:hs")]
                assert not os.path.exists(path)
        _run(go())

    def test_the_file_goes_even_when_posting_fails(self, tmp_path, shared_data):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot, job, path = _Bot(audio_raises=True), await _speech_job(db), self._audio(shared_data)
                body = types.SimpleNamespace(result={"audio_path": path})
                await router._complete_speak_reply(job, body, _request(db, bot), bot)
                assert not os.path.exists(path)
        _run(go())

    def test_nothing_to_post_posts_nothing(self, tmp_path, shared_data):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot, job = _Bot(), await _speech_job(db)
                body = types.SimpleNamespace(result={"skipped": "no speakable text"})
                await router._complete_speak_reply(job, body, _request(db, bot), bot)
                assert bot.audio == [] and bot.texts == []
        _run(go())

    def test_a_file_outside_the_shared_volume_is_refused_and_left_alone(self, tmp_path, shared_data):
        async def go():
            async with _fresh_db(tmp_path) as db:
                outside = tmp_path / "elsewhere.opus"
                outside.write_bytes(b"OggS")
                bot, job = _Bot(), await _speech_job(db)
                body = types.SimpleNamespace(result={"audio_path": str(outside)})
                await router._complete_speak_reply(job, body, _request(db, bot), bot)
                assert bot.audio == [] and outside.exists()
        _run(go())


class TestFailureLine:
    def test_a_failed_speech_job_says_so_in_one_line(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot, job = _Bot(), await _speech_job(db)
                error = "tts job 7 failed: card refused: " + "x" * 400 + "\nTraceback ..."
                await router.fail_job(job.id, types.SimpleNamespace(error=error), _request(db, bot))
                ((room, text),) = bot.texts
                assert room == "!ws:hs"
                assert text.startswith("\U0001f507 Couldn't read that answer aloud: tts job 7 failed")
                assert "Traceback" not in text and len(text) < 260
        _run(go())

    def test_other_failures_keep_their_wording(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot = _Bot()
                conv = await db.create_conversation(vault_id="daily", matrix_room_id="!ws:hs")
                job = await db.create_job(conv.id, "ask_claude", {"text": "q"}, vault_id="daily")
                await db.claim_job(job.id)
                await router.fail_job(job.id, types.SimpleNamespace(error="boom"), _request(db, bot))
                assert bot.texts == [("!ws:hs", "Sorry, I ran into an error: boom")]
        _run(go())
