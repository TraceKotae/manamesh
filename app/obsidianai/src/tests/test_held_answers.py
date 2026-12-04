"""A boxed run's answer posted while its run stays open, and its backstop (ADR-0095 §7) — the socket read
as it comes (claude/box.py), the answers watched (claude/runner.py `_Held`), the runner's box path, the
handler's wiring (handlers/ask_claude.py) and the api's route (api/router.py `post_answer`). The stream
lines are the CLI's own shape, as the rig's session 18 recorded a held run (app/obsidianai/tools/rig/
records/msa2/session18/).
"""
import asyncio
import json
import socket
import threading
import time
import types
from contextlib import asynccontextmanager

import pytest

import api.router as router
from api.schemas import JobAnswerRequest
from claude import box, runner
from db.database import Database
from tests.test_room_in_box import handler  # noqa: F401 — its stand-ins for vault.*
from vault_profiles import VaultProfile

SESSION = "123e4567-e89b-12d3-a456-426614174000"
INIT = {"type": "system", "subtype": "init", "tools": ["Bash", "Read"], "memory_paths": None,
        "analytics_disabled": True, "model": "claude-haiku-5-5"}


def _text(t):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}


def _result(t):
    return {"type": "result", "subtype": "success", "is_error": False, "result": t}


EXIT = {"job": "cli-exit", "code": 0, "stderr": ""}
# a resumed conversation's opening after a backstop: the stopped command's notice, an empty result
EMPTY = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 0, "result": "",
         "origin": {"kind": "task-notification"}}


def _out(obj):
    return {"out": json.dumps(obj)}


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


# --- the socket, read as it comes ------------------------------------------------------------------

class _Slow:
    """A stand-in launcher that answers in pieces: each (pause, line) waits, then sends the line."""

    def __init__(self, tmp_path, pieces):
        self.path = str(tmp_path / "box.sock")
        self.pieces = pieces
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path)
        self.srv.listen(1)
        self.th = threading.Thread(target=self.serve, daemon=True)
        self.th.start()

    def serve(self):
        conn, _ = self.srv.accept()
        while conn.recv(65536):
            pass
        try:
            for pause, line in self.pieces:
                time.sleep(pause)
                conn.sendall(line)
        except OSError:      # the asker gave up on a silent answer and went: what that test is about
            pass
        conn.close()
        self.srv.close()


def test_lines_are_handed_on_as_they_come_and_ticks_run_meanwhile(tmp_path):
    fake = _Slow(tmp_path, [(0, b'{"a":1}\n'), (2.5, b'{"b":2}\n{"c":3}\n')])
    seen, ticks = [], []

    def tick():
        ticks.append((time.monotonic(), [x for x in seen]))
    lines = box.ask({"kind": "turn"}, socket_path=fake.path, on_line=seen.append, tick=tick)
    assert lines == seen == [{"a": 1}, {"b": 2}, {"c": 3}]
    # while the launcher paused, the first line was in and the tick ran — about once a second
    during = [s for _, s in ticks if s == [{"a": 1}]]
    assert len(during) >= 1
    assert len(ticks) >= 2


@pytest.mark.parametrize("tick", [lambda: None, None])
def test_a_socket_quiet_past_its_wait_has_gone_silent_ticks_or_not(tmp_path, tick):
    fake = _Slow(tmp_path, [(0, b'{"a":1}\n'), (6, b'{"b":2}\n')])
    t0 = time.monotonic()
    with pytest.raises(box.BoxError, match="went silent"):
        box.ask({"kind": "turn"}, socket_path=fake.path, wait=2.2, tick=tick)
    assert 2.0 < time.monotonic() - t0 < 5     # at its wait, not at the line six seconds on


# --- the answers, watched ---------------------------------------------------------------------------

class TestHeld:
    def held(self, ok=True):
        posts = []

        def post(text):
            posts.append(text)
            if isinstance(ok, Exception):
                raise ok
            return ok
        clock = Clock()
        return runner._Held(post, hold=10, clock=clock), posts, clock

    def feed(self, h, *objs):
        for o in objs:
            h.line(_out(o))

    def test_an_answer_the_cli_stays_open_after_is_posted_after_the_hold(self):
        h, posts, clock = self.held()
        self.feed(h, INIT, _text("starting it"), _result("STARTED"))
        clock.t += 9.9
        h.tick()
        assert posts == []
        clock.t += 0.2
        h.tick()
        assert posts == ["starting it\n\nSTARTED"]       # every text block so far, as the reply joins them
        assert h.posted == 2
        clock.t += 60
        h.tick()
        assert len(posts) == 1                          # once

    def test_a_cli_that_leaves_after_its_answer_posts_nothing_early(self):
        h, posts, clock = self.held()
        self.feed(h, INIT, _result("done"), EXIT)
        clock.t += 60
        h.tick()
        assert (posts, h.posted) == ([], 0)

    def test_an_empty_result_is_never_posted(self):
        h, posts, clock = self.held()
        self.feed(h, {"type": "system", "subtype": "task_notification", "status": "stopped"}, INIT, EMPTY)
        clock.t += 60
        h.tick()
        assert posts == []

    def test_a_second_hold_posts_only_what_is_new(self):
        h, posts, clock = self.held()
        self.feed(h, INIT, _result("STARTED"))
        clock.t += 11
        h.tick()
        self.feed(h, {"type": "system", "subtype": "task_notification", "status": "completed"}, INIT,
                  _text("it finished; starting the next"), _result("NEXT"))
        clock.t += 11
        h.tick()
        assert posts == ["STARTED", "it finished; starting the next\n\nNEXT"]
        assert h.posted == 3

    @pytest.mark.parametrize("ok", [False, RuntimeError("the api is down")])
    def test_a_post_that_fails_leaves_its_text_for_the_end(self, ok):
        h, posts, clock = self.held(ok=ok)
        self.feed(h, INIT, _result("STARTED"))
        clock.t += 11
        h.tick()
        assert len(posts) == 1 and h.posted == 0

    def test_a_box_line_that_is_not_the_cli_s_is_not_an_answer(self):
        h, posts, clock = self.held()
        h.line({"event": "started"})
        h.line({"out": "not json at all"})
        h.line(_out({"type": "result", "result": 7}))
        clock.t += 60
        h.tick()
        assert posts == []


# --- the runner's box path ---------------------------------------------------------------------------

def _profile(**kw):
    base = dict(id="research_de", display_name="Research", git_url="https://g/x.git",
                worker_vault_path="/w", index_path="/i", system_prompt_file="p.md", content_subdir="vault",
                tools=["Bash", "Read"], box_paths=["vault", "CLAUDE.md"])
    base.update(kw)
    return VaultProfile(**base)


def _driving(clock, *cli, end=None, tree=b"TAR"):
    """A stand-in run_turn that hands each line to on_line and ticks after it, as box.ask does; a
    number among the lines is time passing — the clock moves on by that many seconds, a tick each."""
    def run_turn(prompt, tree_in, *, on_line=None, tick=None, **k):
        lines = [{"event": "booting"}, {"event": "started", "seconds": 3.0}]
        for c in cli:
            if isinstance(c, (int, float)):
                for _ in range(int(c)):
                    clock.t += 1
                    if tick:
                        tick()
                continue
            x = _out(c)
            lines.append(x)
            if on_line:
                on_line(x)
            if tick:
                tick()
        lines.append({"fetched": [], "more": 0})
        lines.append(end or {"end": "itself", "job": "success exited 0", "tree": "parked"})
        return box.read_answer(lines)
    return run_turn


class TestRunnerPosts:
    @pytest.fixture(autouse=True)
    def clock(self, monkeypatch):
        clock = Clock()
        held = runner._Held
        monkeypatch.setattr(runner, "_Held", lambda post: held(post, clock=clock))
        return clock

    def run(self, run_turn, post=None):
        return runner.run_claude_in_box("p", _profile(), b"TREE", conversation_id="c-1", session_id=SESSION,
                                        is_resume=False, model_override="opus", run_turn=run_turn, post=post)

    def test_a_held_answer_is_posted_and_the_rest_comes_back(self, clock):
        posts = []
        # the rig's held run: the answer, the stream still for 29 s, the notice, one more turn, the exit
        text, _ = self.run(_driving(clock, INIT, _text("starting"), _result("STARTED"), 29,
                                    {"type": "system", "subtype": "task_notification"}, INIT,
                                    _text("it finished"), _result("FINISHED"), 1, EXIT),
                           lambda t: posts.append(t) or True)
        assert posts == ["starting\n\nSTARTED"]
        assert text == "it finished\n\nFINISHED"

    def test_a_run_whose_cli_leaves_after_its_answer_posts_one_reply(self, clock):
        posts = []
        text, _ = self.run(_driving(clock, INIT, _text("x"), _result("END"), 1, EXIT, 30),
                           lambda t: posts.append(t) or True)
        assert posts == [] and text == "x\n\nEND"

    def test_everything_posted_and_nothing_after_comes_back_empty(self, clock):
        text, _ = self.run(_driving(clock, INIT, _result("STARTED"), 12, dict(INIT), EXIT),
                           lambda t: True)
        assert text == ""

    def test_without_a_post_the_reply_is_whole_as_before(self, clock):
        text, _ = self.run(_driving(clock, INIT, _result("STARTED"), 30, _text("x"), _result("END"), EXIT))
        assert text == "STARTED\n\nx\n\nEND"

    def test_a_run_its_backstop_ended_says_so_and_what_was_kept(self, clock):
        posts = []
        end = {"end": "outside", "why": "its backstop, 3600 s after its first answer", "clock": "backstop",
               "backstop": 3600, "job": None, "tree": "parked"}
        with pytest.raises(runner.ClaudeStopped) as e:
            self.run(_driving(clock, INIT, _result("STARTED"), 12, _text("half a thought"), end=end),
                     lambda t: posts.append(t) or True)
        assert posts == ["STARTED"]
        said = str(e.value)
        assert "backstop" in said and "60 minutes after its first answer" in said
        assert "nothing this run wrote was kept" in said and "next message continues" in said
        assert e.value.text == "half a thought"            # what the room has not seen yet

    def test_the_ceiling_is_named_as_before(self, clock):
        end = {"end": "outside", "why": "the run's ceiling of 14400 s", "clock": "ceiling", "job": None,
               "tree": "parked"}
        with pytest.raises(runner.ClaudeStopped, match="ended before the run finished: the run's ceiling"):
            self.run(_driving(clock, INIT, _text("x"), end=end), lambda t: True)


# --- the handler's wiring ----------------------------------------------------------------------------

def test_the_box_run_hands_its_post_on_and_an_empty_end_says_so(monkeypatch, handler):
    ask_claude = handler
    got = {}

    def fake_run(prompt, prof, tree, **k):
        got.update(k)
        return "", types.SimpleNamespace(tree=b"", fetched=[], stream="")
    monkeypatch.setattr(ask_claude, "run_claude_in_box", fake_run)
    monkeypatch.setattr(ask_claude, "take", lambda *a, **k: types.SimpleNamespace(writes={}, deletes=[], refused=[]))
    post = object()
    copy = ask_claude._Copy(b"", object(), "base")
    text, _, _ = ask_claude._run_in_box("p", _profile(), copy, "c-1", SESSION, True, "opus", post=post)
    assert got["post"] is post
    assert text == ask_claude.NOTHING_AFTER


# --- the api's route ---------------------------------------------------------------------------------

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


class _Bot:
    def __init__(self, fails=False):
        self.texts, self.redacted, self.fails = [], [], fails

    async def send_message(self, text, room_id):
        if self.fails:
            raise RuntimeError("matrix is down")
        self.texts.append((room_id, text))
        return "$ev"

    async def redact_message(self, event_id, room_id):
        self.redacted.append((event_id, room_id))


def _request(db, bot):
    return types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(
        db=db, bot=bot, vault_profiles=[_profile(matrix_room_id="!orch:hs")],
        settings=types.SimpleNamespace(quartz_base_url="", silverbullet_spaces={}))))


async def _open_job(db, *, tts=False, claim=True, job_type="ask_claude"):
    conv = await db.create_conversation(vault_id="research_de", matrix_room_id="!ws:hs", tts=tts)
    asked = await db.create_message(conv.id, "user", content_text="q")
    job = await db.create_job(conv.id, job_type, {"text": "q", "ack_event_id": "$ack"},
                              message_id=asked.id, vault_id="research_de")
    if claim:
        await db.claim_job(job.id)
    return conv, asked, job


class TestRoute:
    def test_the_answer_reaches_the_room_under_its_line_and_the_conversation_keeps_it(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot = _Bot()
                conv, asked, job = await _open_job(db, tts=True)
                said = await router.post_answer(job.id, JobAnswerRequest(text=" STARTED \n"), _request(db, bot))
                assert said == {"posted": True}
                (room, text), = bot.texts
                assert room == "!ws:hs" and text.startswith("STARTED\n\n\u23f3 ")
                assert "still running" in text and "when it ends" in text      # what the room is told
                assert bot.redacted == [("$ack", "!ws:hs")]
                kept = [m for m in await db.get_conversation_messages(conv.id) if m.role == "assistant"]
                assert [m.content_text for m in kept] == ["STARTED"]
                speech = await db.get_pending_job(["speak_reply"])
                assert json.loads(speech.payload) == {
                    "text": "STARTED", "changed": 0, "models": {"en": "higgs", "de": "higgs"},
                }
                assert speech.message_id == asked.id               # the chain's, as the end's own
                assert (await db.get_job(job.id)).status == "processing"   # the job is not over
        _run(go())

    def test_a_room_that_did_not_get_it_keeps_nothing(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                conv, _, job = await _open_job(db, tts=True)
                said = await router.post_answer(job.id, JobAnswerRequest(text="STARTED"), _request(db, _Bot(fails=True)))
                assert said == {"posted": False}
                assert [m for m in await db.get_conversation_messages(conv.id) if m.role == "assistant"] == []
                assert await db.get_pending_job(["speak_reply"]) is None
        _run(go())

    def test_nothing_to_say_is_not_posted(self, tmp_path):
        async def go():
            async with _fresh_db(tmp_path) as db:
                bot = _Bot()
                _, _, job = await _open_job(db)
                assert await router.post_answer(job.id, JobAnswerRequest(text="  "), _request(db, bot)) == {"posted": False}
                assert bot.texts == []
        _run(go())

    @pytest.mark.parametrize("claim,job_type", [(False, "ask_claude"), (True, "speak_reply")])
    def test_only_an_answer_of_a_run_still_open(self, tmp_path, claim, job_type):
        async def go():
            async with _fresh_db(tmp_path) as db:
                _, _, job = await _open_job(db, claim=claim, job_type=job_type)
                with pytest.raises(router.HTTPException) as e:
                    await router.post_answer(job.id, JobAnswerRequest(text="x"), _request(db, _Bot()))
                assert e.value.status_code == 409
                with pytest.raises(router.HTTPException) as e:
                    await router.post_answer("no-such-job", JobAnswerRequest(text="x"), _request(db, _Bot()))
                assert e.value.status_code == 404
        _run(go())
