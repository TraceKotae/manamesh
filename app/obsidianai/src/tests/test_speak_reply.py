"""ADR-0087: an answer read aloud, end to end short of the network — the router queues a
speech job behind a room's text answer, the worker has it rewritten for listening and renders
that through a fake portal, the router posts the audio and deletes the file, and a failure
reaches the room as one line.

Hermetic: real aiosqlite on a tmp file via asyncio.run (close guaranteed), a fake TtsClient,
a stand-in for the one model turn that writes the listening version, a recording stub bot,
files under tmp_path standing in for the shared /data volume.
"""
import asyncio
import json
import os
import time
import types
from contextlib import asynccontextmanager

import pytest

import api.router as router
from db.database import Database
import rewrite_record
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
    # Run as the render is asked for, to read what the handler has written by then.
    during = None

    def __init__(self, base_url, *a, **k):
        self.base_url = base_url

    def synthesise(self, text, **kwargs):
        _FakeTts.calls.append((self.base_url, text, kwargs))
        if _FakeTts.during:
            _FakeTts.during()
        if _FakeTts.fail_with:
            raise _FakeTts.fail_with
        return b"OggS-fake-opus"


@pytest.fixture
def fake_portal(monkeypatch, tmp_path):
    _FakeTts.calls = []
    _FakeTts.fail_with = None
    _FakeTts.during = None
    monkeypatch.setattr(speak_reply, "TtsClient", _FakeTts)
    monkeypatch.setattr(speak_reply, "AUDIO_DROP_DIR", str(tmp_path / "speech-replies"))
    # The rewrite's record for the wall, on the same stand-in for the shared /data volume.
    monkeypatch.setattr(rewrite_record, "RECORD_FILE", tmp_path / "speech-rewrites.json")
    return _FakeTts


class _Listening:
    """The one model turn that writes the listening version, stood in for: `says` is what it
    answers — text, or an exception to raise."""

    def __init__(self):
        self.says: str | Exception = "A listening version."
        self.calls: list[dict] = []

    def __call__(self, prompt, claude_path, *, model, timeout):
        self.calls.append({"prompt": prompt, "cli": claude_path, "model": model, "timeout": timeout})
        if isinstance(self.says, Exception):
            raise self.says
        return self.says


@pytest.fixture
def listening(monkeypatch):
    fake = _Listening()
    monkeypatch.setattr(speak_reply, "run_claude_oneshot", fake)
    return fake


def _config(tts_url="http://100.94.23.126:8000", spaces=None):
    return types.SimpleNamespace(tts_url=tts_url, claude_code_path="claude",
                                 silverbullet_spaces=spaces or {})


def _job(text, job_id="j1", **payload):
    return {"id": job_id, "payload": {"text": text, **payload}}


ANSWER = "**Done.** I linked [[notes/Guitar]] to the plan for you."
AS_WRITTEN = "Done. I linked Guitar to the plan for you."


class TestHandler:
    def test_the_listening_version_is_what_the_portal_renders(self, fake_portal, listening):
        listening.says = "Done. I linked your guitar note to the plan."
        result = speak_reply.handle_speak_reply(_job(ANSWER), None, _config(), _profile())
        (url, text, kw), = fake_portal.calls
        assert url == "http://100.94.23.126:8000"
        assert text == "Done. I linked your guitar note to the plan."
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
        # The receipt: which text was read, and the text itself.
        assert result["read"] == "listening version" and "listening_error" not in result
        assert result["spoken"] == text and result["chars"] == len(text)

    def test_the_model_is_asked_once_with_the_answer_as_it_was_written(self, fake_portal, listening):
        speak_reply.handle_speak_reply(_job(ANSWER), None, _config(), _profile())
        (call,) = listening.calls
        assert call["model"] == "opus" and call["cli"] == "claude" and call["timeout"] == 300
        # The shipped prompt, then the answer with its markup: the model reads the table,
        # not the cells the stripping rule would leave of it.
        shipped = (speak_reply.PROMPTS_DIR / speak_reply.LISTENING_PROMPT).read_text(encoding="utf-8")
        assert "text-to-speech" in shipped
        assert call["prompt"] == f"{shipped}\n<answer>\n{ANSWER}\n</answer>"

    def test_markup_the_rewrite_still_carries_is_stripped(self, fake_portal, listening):
        listening.says = "**Done.** See [the plan](https://x.example/plan) \U0001f4cb"
        speak_reply.handle_speak_reply(_job(ANSWER), None, _config(), _profile())
        assert fake_portal.calls[0][1] == "Done. See the plan"

    def test_the_voice_follows_what_is_spoken(self, fake_portal, listening):
        listening.says = "Ich habe die Notiz angelegt und mit dem Projekt verknüpft."
        result = speak_reply.handle_speak_reply(
            _job("**Erledigt:** [[Notiz]] angelegt."), None, _config(), _profile(),
        )
        assert fake_portal.calls[0][2]["voice"] == "pick_de_prose_04"
        assert result["language"] == "de"


GERMAN = "Ich habe die Notiz angelegt und mit dem Projekt verknüpft."


class TestTheRoomsModel:
    """ADR-0087 as amended 2026-11-06: each language is read by the model the room chose for it
    (!tts-eng / !tts-ger), which the router puts on the job, in that model's voice for it."""

    def test_kokoro_reads_english_in_af_heart(self, fake_portal, listening):
        listening.says = "Done. I linked your guitar note to the plan."
        result = speak_reply.handle_speak_reply(
            _job(ANSWER, models={"en": "kokoro", "de": "higgs"}), None, _config(), _profile(),
        )
        kw = fake_portal.calls[0][2]
        assert (kw["model"], kw["voice"], kw["fmt"]) == ("kokoro", "af_heart", "opus")
        assert (result["language"], result["model"], result["voice"]) == ("en", "kokoro", "af_heart")

    def test_each_language_reads_with_its_own_model(self, fake_portal, listening):
        listening.says = GERMAN
        result = speak_reply.handle_speak_reply(
            _job("**Erledigt:** [[Notiz]] angelegt.", models={"en": "kokoro", "de": "higgs"}),
            None, _config(), _profile(),
        )
        kw = fake_portal.calls[0][2]
        assert (kw["model"], kw["voice"]) == ("higgs", "pick_de_prose_04")
        assert result["model"] == "higgs"

    def test_german_on_kokoro_is_read_in_af_heart(self, fake_portal, listening):
        # Kokoro has no German voice, so its English one reads it: mangled, and accepted (Daniel,
        # 2026-11-06). The text is not translated — the listening version stays in German.
        listening.says = GERMAN
        speak_reply.handle_speak_reply(
            _job("**Erledigt:** [[Notiz]] angelegt.", models={"en": "higgs", "de": "kokoro"}),
            None, _config(), _profile(),
        )
        (_url, text, kw), = fake_portal.calls
        assert (kw["model"], kw["voice"]) == ("kokoro", "af_heart") and text == GERMAN

    def test_a_job_from_before_the_commands_reads_on_higgs(self, fake_portal, listening):
        result = speak_reply.handle_speak_reply(_job(ANSWER), None, _config(), _profile())
        kw = fake_portal.calls[0][2]
        assert (kw["model"], kw["voice"]) == ("higgs", "boson_mabel")
        assert result["model"] == "higgs"

    def test_a_model_it_does_not_know_fails_the_job_by_name(self, fake_portal, listening):
        # Never rendered in another model's voice: the job fails, and the room gets its one line.
        with pytest.raises(RuntimeError, match="'piper'"):
            speak_reply.handle_speak_reply(
                _job(ANSWER, models={"en": "piper", "de": "higgs"}), None, _config(), _profile(),
            )
        assert fake_portal.calls == []

    def test_an_edit_link_into_the_space_is_never_read_aloud(self, fake_portal, listening):
        # A vault with a SilverBullet space has `([edit](…))` behind every note an answer names
        # (note_links.py). A link's text is what is read, so neither the model nor the plain
        # reading is handed one.
        space = "https://sb-x.manamesh.org"
        site = "https://vault.manamesh.org/buddy"
        posted = f"I moved [Guitar]({site}/guitar) ([edit]({space}/Guitar)) under [Plan]({site}/plan) ([edit]({space}/Plan))."
        config = _config(spaces={"u": {"url": space, "subdir": ""}})
        listening.says = RuntimeError("no model today")
        result = speak_reply.handle_speak_reply(_job(posted), None, config, _profile())
        assert "edit" not in listening.calls[0]["prompt"].split("<answer>")[1]
        assert result["read"] == "as written" and result["spoken"] == "I moved Guitar under Plan."
        # a vault without a space is read as it was posted
        listening.calls.clear()
        speak_reply.handle_speak_reply(_job(posted), None, _config(), _profile())
        assert "([edit](" in listening.calls[0]["prompt"]

    def test_a_failed_rewrite_reads_the_answer_as_written(self, fake_portal, listening):
        listening.says = RuntimeError("Claude Code failed: Not logged in\nTraceback ...")
        result = speak_reply.handle_speak_reply(_job(ANSWER), None, _config(), _profile())
        assert fake_portal.calls[0][1] == AS_WRITTEN
        assert result["read"] == "as written" and result["spoken"] == AS_WRITTEN
        assert result["listening_error"] == "Claude Code failed: Not logged in"
        assert result["audio_path"].endswith("/speech-replies/j1.opus")

    def test_a_rewrite_with_nothing_to_say_reads_the_answer_as_written(self, fake_portal, listening):
        listening.says = "```\nonly code\n```"
        result = speak_reply.handle_speak_reply(_job(ANSWER), None, _config(), _profile())
        assert fake_portal.calls[0][1] == AS_WRITTEN
        assert result["read"] == "as written" and "nothing speakable" in result["listening_error"]

    def test_nothing_speakable_asks_nobody(self, fake_portal, listening):
        result = speak_reply.handle_speak_reply(
            _job("```\nonly code\n```"), None, _config(), _profile(),
        )
        assert result == {"skipped": "no speakable text"}
        assert fake_portal.calls == [] and listening.calls == []

    def test_without_a_portal_url_the_job_fails_by_name_before_any_model_turn(
            self, fake_portal, listening):
        with pytest.raises(RuntimeError, match="TTS_URL"):
            speak_reply.handle_speak_reply(_job("hello there"), None, _config(""), _profile())
        assert listening.calls == []

    def test_a_portal_failure_fails_the_job(self, fake_portal, listening):
        fake_portal.fail_with = TtsError("tts job x failed: card refused: no grant")
        with pytest.raises(TtsError, match="card refused"):
            speak_reply.handle_speak_reply(_job("hello there"), None, _config(), _profile())

    @pytest.mark.parametrize("changed, says, ending", [
        (3, "I updated your guitar note.", "3 files changed."),
        (1, "I updated your guitar note.", "1 file changed."),
        (3, "Ich habe die Notiz angelegt und mit dem Projekt verknüpft.", "3 Dateien geändert."),
    ])
    def test_the_speech_ends_on_how_many_files_changed(
            self, fake_portal, listening, changed, says, ending):
        listening.says = says
        result = speak_reply.handle_speak_reply(
            _job(ANSWER, changed=changed), None, _config(), _profile(),
        )
        assert fake_portal.calls[0][1] == f"{says}\n\n{ending}" == result["spoken"]

    @pytest.mark.parametrize("payload", [{}, {"changed": 0}, {"changed": None}, {"changed": "3"}])
    def test_no_changed_files_no_sentence(self, fake_portal, listening, payload):
        speak_reply.handle_speak_reply(_job(ANSWER, **payload), None, _config(), _profile())
        assert fake_portal.calls[0][1] == "A listening version."

    def test_an_answer_read_as_written_ends_on_the_count_too(self, fake_portal, listening):
        listening.says = RuntimeError("Claude Code timed out after 300 s before finishing")
        speak_reply.handle_speak_reply(_job(ANSWER, changed=2), None, _config(), _profile())
        assert fake_portal.calls[0][1] == f"{AS_WRITTEN}\n\n2 files changed."


def _rewrites(tmp_path):
    with open(tmp_path / "speech-rewrites.json") as fh:
        doc = json.load(fh)
    assert doc["schema"] == "speech-rewrites/v1"
    return doc["rewrites"]


class TestRewriteRecord:
    """The rewrite says when it began and ended, and which text its job went on to read, for the
    wall's `rewrite` station ([[hub-oai-listening-stage]]): the work's own word, never a guess
    made from the render's absence."""

    def test_the_rewrite_is_on_record_while_its_model_turn_runs(
            self, fake_portal, monkeypatch, tmp_path):
        during = {}

        def turn(prompt, claude_path, *, model, timeout):
            during.update(_rewrites(tmp_path))
            return "A listening version."

        monkeypatch.setattr(speak_reply, "run_claude_oneshot", turn)
        before = time.time()
        speak_reply.handle_speak_reply(_job(ANSWER, job_id="j7"), None, _config(), _profile())
        assert list(during) == ["j7"]
        assert during["j7"]["ended"] is None and during["j7"]["read"] is None
        assert before <= during["j7"]["began"] <= time.time()

    def test_the_rewrite_has_ended_before_the_render_is_asked_for(
            self, fake_portal, listening, tmp_path):
        at_render = {}
        fake_portal.during = lambda: at_render.update(_rewrites(tmp_path))
        result = speak_reply.handle_speak_reply(_job(ANSWER, job_id="j8"), None, _config(),
                                                _profile())
        entry = at_render["j8"]
        assert entry["began"] <= entry["ended"] <= time.time()
        # the record's word is the result's word
        assert entry["read"] == result["read"] == "listening version"
        assert _rewrites(tmp_path) == at_render

    def test_a_failed_rewrite_is_on_record_as_read_as_written(self, fake_portal, listening, tmp_path):
        listening.says = RuntimeError("Claude Code failed: API Error: safeguards flagged this message")
        result = speak_reply.handle_speak_reply(_job(ANSWER, job_id="j9"), None, _config(),
                                                _profile())
        entry = _rewrites(tmp_path)["j9"]
        assert entry["read"] == result["read"] == "as written"
        assert entry["ended"] >= entry["began"]

    def test_a_portal_failure_leaves_the_rewrite_ended(self, fake_portal, listening, tmp_path):
        # how the live failures went: the rewrite done, the portal unreachable — so the
        # job's lap is red at `speak` with its rewrite ticked
        fake_portal.fail_with = TtsError("submit failed: HTTP 503")
        with pytest.raises(TtsError):
            speak_reply.handle_speak_reply(_job("hello there", job_id="j10"), None, _config(),
                                           _profile())
        entry = _rewrites(tmp_path)["j10"]
        assert entry["ended"] is not None and entry["read"] == "listening version"

    def test_no_rewrite_no_record(self, fake_portal, listening, tmp_path):
        speak_reply.handle_speak_reply(_job("```\nonly code\n```", job_id="j11"), None, _config(),
                                       _profile())
        with pytest.raises(RuntimeError, match="TTS_URL"):
            speak_reply.handle_speak_reply(_job("hello there", job_id="j12"), None, _config(""),
                                           _profile())
        assert not (tmp_path / "speech-rewrites.json").exists()

    def test_a_record_that_cannot_be_written_never_fails_the_speech(
            self, fake_portal, listening, monkeypatch, tmp_path, caplog):
        monkeypatch.setattr(rewrite_record, "RECORD_FILE", tmp_path / "missing" / "rewrites.json")
        result = speak_reply.handle_speak_reply(_job(ANSWER, job_id="j13"), None, _config(),
                                                _profile())
        assert result["read"] == "listening version" and fake_portal.calls
        assert "rewrite record for job j13 could not be written" in caplog.text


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
            quartz_base_url="", silverbullet_spaces={},
        ),
    )))


async def _answered(db, bot, *, tts, changes=None, **room):
    """A person's message, its answer job, and that job completed — the bot's own order: the
    message row first, then the job carrying it (bot/matrix_bot.py)."""
    conv = await db.create_conversation(vault_id="daily", matrix_room_id="!ws:hs", tts=tts, **room)
    asked = await db.create_message(conv.id, "user", content_text="q")
    job = await db.create_job(conv.id, "ask_claude", {"text": "q"}, message_id=asked.id,
                              vault_id="daily")
    await db.claim_job(job.id)
    result = {"response_text": "Here is **the** answer."}
    if changes is not None:
        result["vault_changes"] = changes
    body = types.SimpleNamespace(result=result)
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
                # The answer as it was written, how many files its run changed (none), and the
                # model each language is read with: a room that never chose reads on higgs.
                assert json.loads(job.payload) == {
                    "text": "Here is **the** answer.", "changed": 0,
                    "models": {"en": "higgs", "de": "higgs"},
                }
                # The CHAIN's message, like every other link — never the assistant message it
                # reads: the wall keys a message's strip on this id, and the speech drew as a
                # strip of its own while it carried the answer's ([[hub-oai-speak-stage]]).
                (assistant,) = [m for m in await db.get_conversation_messages(conv.id)
                                if m.role == "assistant"]
                assert job.message_id == asked.id != assistant.id
        _run(go())

    def test_the_speech_job_carries_how_many_files_the_run_changed(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot = _Bot()
                await _answered(db, bot, tts=True, changes=[
                    {"action": "modify", "path": "hobbies/Guitar.md"},
                    {"action": "create", "path": "hobbies/Chords.md"},
                ])
                # The footers name the files in the room's text; the speech gets the count.
                assert "Guitar" in bot.texts[0][1] and "Chords" in bot.texts[0][1]
                job = await db.get_pending_job(["speak_reply"])
                assert json.loads(job.payload) == {
                    "text": "Here is **the** answer.", "changed": 2,
                    "models": {"en": "higgs", "de": "higgs"},
                }
        _run(go())

    def test_the_speech_job_carries_the_models_the_room_reads_with(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                await _answered(db, _Bot(), tts=True, tts_model_en="kokoro")
                job = await db.get_pending_job(["speak_reply"])
                assert json.loads(job.payload)["models"] == {"en": "kokoro", "de": "higgs"}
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
                assert bot.texts == []      # a listening version was read: nothing to add
        _run(go())

    def test_an_answer_read_as_written_says_so_under_its_voice_message(self, tmp_path, shared_data):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot, job, path = _Bot(), await _speech_job(db), self._audio(shared_data)
                error = "Claude Code failed: Not logged in " + "x" * 400
                body = types.SimpleNamespace(result={"audio_path": path, "listening_error": error})
                await router._complete_speak_reply(job, body, _request(db, bot), bot)
                assert len(bot.audio) == 1
                ((room, text),) = bot.texts
                assert room == "!ws:hs"
                assert text.startswith(
                    "\U0001f508 Read as written: the listening version failed — "
                    "Claude Code failed: Not logged in")
                assert len(text) < 270
        _run(go())

    def test_no_line_about_the_reading_when_the_voice_message_was_not_posted(
            self, tmp_path, shared_data):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot, job, path = _Bot(audio_ok=False), await _speech_job(db), self._audio(shared_data)
                body = types.SimpleNamespace(result={"audio_path": path, "listening_error": "boom"})
                await router._complete_speak_reply(job, body, _request(db, bot), bot)
                assert bot.texts == [] and not os.path.exists(path)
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
