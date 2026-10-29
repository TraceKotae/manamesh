"""One run at a time per repository, what a room is told while it waits, and what its next turn is
told when its work could not go onto main ([[obsidianai-one-run-per-repo]]; ADR-0095 §7).

The queue's half and the loops' are test_rooms_in_parallel.py's. Here: the backend's look for a
room's message held behind another conversation's run (bot/waiting.py) and the line its room gets,
over the api's own Database; the conversation's `last_turn_parked` the api hands the worker; and the
block the next turn's prompt carries, with the rule every room's prompt gives for it.
"""
import asyncio
import importlib.util
import json
import logging
import os
import sys
import types
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from bot import waiting
from bot.waiting import held_behind, tell_waiting, waiting_line, waiting_loop
from claude.prompt import assemble_prompt, assemble_resume_prompt, load_system_prompt, not_landed_block
from db.database import Database
from vault_profiles import VaultProfile, load_profiles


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


def _profile(id, name, repo):
    return VaultProfile(id=id, display_name=name, git_url=f"https://g/{repo}.git", worker_vault_path=f"/w/{id}",
                        index_path="/i", system_prompt_file="p.md", box_paths=["vault"])


PROFILES = [_profile("daily", "Daily", "obsidianbuddy"), _profile("briefing", "Morning Briefing", "obsidianbuddy"),
            _profile("research_de", "Research DE", "research-de")]


async def _room(db, vault, title, room_id):
    conv = await db.create_conversation(vault_id=vault)
    await db.update_conversation_room(conv.id, room_id, title, "sid")
    return await db.get_conversation(conv.id)


class _Bot:
    def __init__(self, ok=True):
        self.sent, self.ok = [], ok

    async def send_message(self, text, room_id):
        self.sent.append((room_id, text))
        return "$event" if self.ok else None


# --- the look: which messages are held, behind which run --------------------------------------------

def test_a_room_s_message_held_behind_another_conversation_s_run_of_its_repository(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            garden = await _room(db, "daily", "Garden plan", "!garden:m")
            other = await _room(db, "daily", "Groceries", "!groc:m")
            pay = await _room(db, "research_de", "Research", "!pay:m")
            running = await db.create_job(garden.id, "ask_claude", {"text": "1"}, vault_id="daily")
            await db.claim_job(running.id)
            held = await db.create_job(other.id, "ask_claude", {"text": "2"}, vault_id="daily")
            own = await db.create_job(garden.id, "ask_claude", {"text": "3"}, vault_id="daily")   # its own run
            free = await db.create_job(pay.id, "ask_claude", {"text": "4"}, vault_id="research_de")
            rec = await db.get_or_create_recording_conversation("briefing")
            headless = await db.create_job(rec.id, "email_digest", {"date": "d"}, vault_id="briefing")
            # a voice render of another Research room holds nothing: the speech lane is not a run
            read_aloud = await _room(db, "research_de", "Read aloud", "!aloud:m")
            speak = await db.create_job(read_aloud.id, "speak_reply", {"text": "x"}, vault_id="research_de")
            await db.claim_job(speak.id)
            pairs = await held_behind(db, PROFILES)
            # not its own conversation's message, not another repository's, not the briefing's (no room)
            assert [(j.id, r.id) for j, r in pairs] == [(held.id, running.id)]
            assert {own.id, free.id, headless.id}.isdisjoint(j.id for j, _ in pairs)
    _run(go())


def test_a_daily_room_s_message_held_behind_the_morning_briefing(tmp_path):
    # The briefing writes obsidianbuddy as daily's rooms do: a room's message waits behind it, named.
    async def go():
        async with _fresh_db(tmp_path) as db:
            rec = await db.get_or_create_recording_conversation("briefing")
            briefing = await db.create_job(rec.id, "briefing_assemble", {"date": "d"}, vault_id="briefing")
            await db.claim_job(briefing.id)
            room = await _room(db, "daily", "Groceries", "!groc:m")
            held = await db.create_job(room.id, "ask_claude", {"text": "1"}, vault_id="daily")
            pairs = await held_behind(db, PROFILES)
            assert [(j.id, r.id) for j, r in pairs] == [(held.id, briefing.id)]
            line = await waiting_line(db, PROFILES, pairs[0][1])
            assert line.startswith("⏳ Waiting behind the Morning Briefing, started just now")
            assert line.endswith("— one run at a time per repository.")
    _run(go())


def test_the_line_names_the_room_its_age_and_an_answer_already_given(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            garden = await _room(db, "daily", "Garden plan", "!garden:m")
            run = await db.create_job(garden.id, "ask_claude", {"text": "1"}, vault_id="daily")
            await db.claim_job(run.id)
            run = await db.get_job(run.id)
            later = datetime.fromisoformat(run.picked_up_at) + timedelta(minutes=12, seconds=30)
            line = await waiting_line(db, PROFILES, run, now=later)
            assert line == ("⏳ Waiting behind the run in [Garden plan](https://matrix.to/#/!garden:m), "
                            "started 12 min ago — one run at a time per repository.")
            # an answer posted while its run stays open (ADR-0095 §7): it is finishing a command
            await db.create_message(garden.id, "assistant", content_text="done, a render runs on", vault_id="daily")
            line = await waiting_line(db, PROFILES, run, now=later)
            assert "started 12 min ago: it has answered and is finishing a command it left running" in line
            # an answer of an earlier turn says nothing of this one
            await db.db.execute("UPDATE messages SET timestamp=? WHERE conversation_id=?",
                                ("2026-01-01T00:00:00+00:00", garden.id))
            await db.db.commit()
            assert "answered" not in await waiting_line(db, PROFILES, run, now=later)
    _run(go())


def test_each_held_message_s_room_is_told_once_and_a_restart_does_not_tell_it_again(tmp_path, caplog):
    caplog.set_level("INFO", logger="bot.waiting")

    async def go():
        async with _fresh_db(tmp_path) as db:
            garden = await _room(db, "daily", "Garden plan", "!garden:m")
            other = await _room(db, "daily", "Groceries", "!groc:m")
            run = await db.create_job(garden.id, "ask_claude", {"text": "1"}, vault_id="daily")
            await db.claim_job(run.id)
            held = await db.create_job(other.id, "ask_claude", {"text": "2", "ack_event_id": "$ack"}, vault_id="daily")
            bot = _Bot()
            await tell_waiting(db, bot, PROFILES)
            assert len(bot.sent) == 1
            assert bot.sent[0][0] == "!groc:m" and "[Garden plan]" in bot.sent[0][1]
            # the line's event beside the ack, for the answer to take away; the payload stays whole
            assert json.loads((await db.get_job(held.id)).payload) == {
                "text": "2", "ack_event_id": "$ack", "wait_event_id": "$event"}
            await tell_waiting(db, bot, PROFILES)                   # once …
            await tell_waiting(db, _Bot(), PROFILES)                # … and a restarted backend knows it
            assert len(bot.sent) == 1
            second = await db.create_job(other.id, "ask_claude", {"text": "3"}, vault_id="daily")
            await tell_waiting(db, bot, PROFILES)
            assert len(bot.sent) == 2 and "wait_event_id" in json.loads((await db.get_job(second.id)).payload)
            assert sum("its room is told" in r.getMessage() for r in caplog.records) == 2
    _run(go())


def test_a_room_that_could_not_be_told_is_named_in_the_journal_once(tmp_path, caplog):
    async def go():
        async with _fresh_db(tmp_path) as db:
            garden = await _room(db, "daily", "Garden plan", "!garden:m")
            other = await _room(db, "daily", "Groceries", "!groc:m")
            run = await db.create_job(garden.id, "ask_claude", {"text": "1"}, vault_id="daily")
            await db.claim_job(run.id)
            held = await db.create_job(other.id, "ask_claude", {"text": "2"}, vault_id="daily")
            bot = _Bot(ok=False)
            await tell_waiting(db, bot, PROFILES)
            await tell_waiting(db, bot, PROFILES)
            assert len(bot.sent) == 1
            assert json.loads((await db.get_job(held.id)).payload)["wait_event_id"] == ""   # nothing to take away
            assert sum(r.levelno == logging.WARNING and "could not be told" in r.getMessage()
                       for r in caplog.records) == 1
    _run(go())


class _RedactingBot(_Bot):
    def __init__(self):
        super().__init__()
        self.redacted = []

    async def redact_message(self, event_id, room_id):
        self.redacted.append((event_id, room_id))


def test_the_answer_takes_the_line_away_with_its_ack(tmp_path):
    # Daniel, 2026-10-29, having seen the lines live: "I actually think we can remove them however
    # once we get an answer? similar how the ack emojis are handled." — the answer at the run's end,
    # an answer the run stays open after, and a failure each take both away.
    from api import router
    from api.schemas import JobAnswerRequest, JobCompleteRequest, JobFailRequest

    async def go():
        async with _fresh_db(tmp_path) as db:
            bot = _RedactingBot()
            state = types.SimpleNamespace(db=db, bot=bot, vault_profiles=PROFILES,
                                          settings=types.SimpleNamespace(quartz_base_url="", silverbullet_spaces={}))
            request = types.SimpleNamespace(app=types.SimpleNamespace(state=state))
            room = await _room(db, "daily", "Groceries", "!groc:m")

            async def held_job():
                job = await db.create_job(room.id, "ask_claude", {"text": "q", "ack_event_id": "$ack"},
                                          vault_id="daily")
                await db.mark_waiting_told(job.id, "$wait")
                await db.claim_job(job.id)
                return job
            job = await held_job()
            await router.complete_job(job.id, JobCompleteRequest(result={"response_text": "done"}), request)
            assert bot.redacted == [("$ack", "!groc:m"), ("$wait", "!groc:m")]
            bot.redacted.clear()
            job = await held_job()
            await router.post_answer(job.id, JobAnswerRequest(text="started"), request)
            assert bot.redacted == [("$ack", "!groc:m"), ("$wait", "!groc:m")]
            bot.redacted.clear()
            job = await held_job()
            await router.fail_job(job.id, JobFailRequest(error="stopped"), request)
            assert bot.redacted == [("$ack", "!groc:m"), ("$wait", "!groc:m")]
            bot.redacted.clear()
            plain = await db.create_job(room.id, "ask_claude", {"text": "q", "ack_event_id": "$ack"}, vault_id="daily")
            await db.claim_job(plain.id)                            # a message that never waited: its ack alone
            await router.complete_job(plain.id, JobCompleteRequest(result={"response_text": "done"}), request)
            assert bot.redacted == [("$ack", "!groc:m")]
    _run(go())


def test_the_backend_s_look_starts_at_the_first_sync_and_outlives_a_failed_one(tmp_path, monkeypatch, caplog):
    async def go():
        async with _fresh_db(tmp_path) as db:
            garden = await _room(db, "daily", "Garden plan", "!garden:m")
            other = await _room(db, "daily", "Groceries", "!groc:m")
            run = await db.create_job(garden.id, "ask_claude", {"text": "1"}, vault_id="daily")
            await db.claim_job(run.id)
            await db.create_job(other.id, "ask_claude", {"text": "2"}, vault_id="daily")
            bot = _Bot()
            bot.first_sync = asyncio.Event()
            real, calls = waiting.tell_waiting, []

            async def flaky(*a):
                calls.append(1)
                if len(calls) == 1:
                    raise RuntimeError("the database was busy")
                return await real(*a)
            monkeypatch.setattr(waiting, "tell_waiting", flaky)
            task = asyncio.create_task(waiting_loop(db, bot, PROFILES, every=0.01))
            await asyncio.sleep(0.1)
            assert calls == [] and bot.sent == []            # nothing before the bot has synced
            bot.first_sync.set()
            for _ in range(200):
                if bot.sent:
                    break
                await asyncio.sleep(0.01)
            task.cancel()
            assert len(bot.sent) == 1 and len(calls) >= 2      # the failed look named, the next one told
            assert "Telling held messages' rooms failed" in caplog.text
    _run(go())


# --- the next turn: what of the last one main could not take ----------------------------------------

PARKED = {"branch": "ai/conflict-20261029-101500-abc1234", "on_gitlab": True, "files": ["Garden/steps.md"],
          "said": "I couldn't push to main: `vault/Garden/steps.md` changed there while I worked. "
                  "I've saved my changes to branch `ai/conflict-20261029-101500-abc1234`."}


def test_the_conversation_carries_its_last_turn_s_parked_work(tmp_path):
    from api.router import get_conversation as endpoint

    async def go():
        async with _fresh_db(tmp_path) as db:
            request = types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(db=db)))
            conv = await db.create_conversation(vault_id="daily")
            assert (await endpoint(conv.id, request)).last_turn_parked is None
            first = await db.create_job(conv.id, "ask_claude", {"text": "1"}, vault_id="daily")
            await db.claim_job(first.id)
            await db.complete_job(first.id, {"response_text": "x", "parked": PARKED})
            assert (await endpoint(conv.id, request)).last_turn_parked == PARKED
            # the next turn runs while it is told: its own open job is not a finished turn
            second = await db.create_job(conv.id, "ask_claude", {"text": "2"}, vault_id="daily")
            await db.claim_job(second.id)
            assert (await endpoint(conv.id, request)).last_turn_parked == PARKED
            await db.complete_job(second.id, {"response_text": "y"})
            assert (await endpoint(conv.id, request)).last_turn_parked is None     # told once
            # a turn that failed was a turn: what came before it is not told again
            third = await db.create_job(conv.id, "ask_claude", {"text": "3"}, vault_id="daily")
            await db.claim_job(third.id)
            await db.complete_job(third.id, {"response_text": "z", "parked": PARKED})
            fourth = await db.create_job(conv.id, "ask_claude", {"text": "4"}, vault_id="daily")
            await db.claim_job(fourth.id)
            await db.fail_job(fourth.id, "stopped")
            assert (await endpoint(conv.id, request)).last_turn_parked is None
    _run(go())


def test_the_block_says_where_the_work_waits_and_what_the_reply_said():
    block = not_landed_block(PARKED)
    assert block.split("\n") == [
        "<previous_turn_not_landed>",
        "The changes of your previous turn did not go into the vault.",
        "Branch: ai/conflict-20261029-101500-abc1234 — on GitLab, for Daniel to merge by hand",
        "Files: Garden/steps.md",
        f"Your reply then ended: {PARKED['said']}",
        "Your working copy holds the vault as it is now, without those changes.",
        "</previous_turn_not_landed>",
    ]
    kept = not_landed_block({**PARKED, "on_gitlab": False, "files": [f"n{i}.md" for i in range(12)]})
    assert "in the worker's clone alone: it never reached GitLab" in kept
    assert "Files: n0.md, n1.md" in kept and "n9.md and 2 more" in kept
    assert not_landed_block(None) is None and not_landed_block({"files": ["a.md"]}) is None


def test_the_next_turn_s_prompt_carries_it_before_the_message():
    resumed = assemble_resume_prompt([{"path": "Garden/steps.md"}], "and now?", not_landed=PARKED)
    assert resumed.index("<vault_context>") < resumed.index("<previous_turn_not_landed>") \
        < resumed.index("<current_message>")
    first = assemble_prompt("SYS", None, [], "and now?", not_landed=PARKED)
    assert first.index("<previous_turn_not_landed>") < first.index("<current_message>")
    assert "previous_turn_not_landed" not in assemble_resume_prompt([], "and now?")
    assert "previous_turn_not_landed" not in assemble_prompt("SYS", None, [], "and now?")


def test_every_room_s_prompt_says_what_to_do_with_it():
    # The block is facts; the rule is the system prompt's — and it keeps Daniel's write rule of
    # 2026-10-28: the agent says so, and makes the changes again only when he asks.
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    rooms = [p for p in load_profiles(shipped) if p.matrix_presence]
    assert rooms
    for p in rooms:
        out = load_system_prompt(p.system_prompt_file)
        assert "`<previous_turn_not_landed>` block" in out, p.id
        assert "Say so at the start of your answer" in out, p.id
        assert "only when Daniel asks" in out, p.id


def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod


@pytest.fixture
def ask_claude():
    """ask_claude with the worker's vault.* stand-ins, as test_room_in_box.py's `handler` has it."""
    import vault  # noqa: F401 — the backend package keeps the name
    _stub("vault.context", build_vault_context=lambda *a, **k: [],
          extract_search_terms_with_claude=lambda *a, **k: {}, get_recent_notes=lambda *a, **k: [])
    _stub("vault.entities", build_entity_index_from_vault=lambda *a, **k: {}, format_entity_index=lambda *a, **k: "")
    if "vault.git_ops" not in sys.modules:
        src = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("vault.git_ops", src / "worker" / "vault" / "git_ops.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["vault.git_ops"] = module
    from handlers import ask_claude
    return ask_claude


def test_the_handler_tells_the_next_turn_and_says_so_in_the_journal(ask_claude, monkeypatch, caplog):
    caplog.set_level("INFO", logger="handlers.ask_claude")
    monkeypatch.setattr(ask_claude, "get_recent_notes", lambda *a, **k: ["Garden/steps.md"])
    profile = VaultProfile(id="daily", display_name="Daily", git_url="https://g/obsidianbuddy.git",
                           worker_vault_path="/w/daily", index_path="/i", system_prompt_file="daily.md",
                           content_subdir="vault", box_paths=["vault"])
    conversation = {"claude_session_id": "sid", "last_turn_parked": PARKED,
                    "messages": [{"role": "user", "content_text": "1"}, {"role": "assistant", "content_text": "x"}]}
    prompt, _ctx, sid, first, _mode = ask_claude._build_prompt(
        "and now?", conversation, types.SimpleNamespace(), profile, None, None)
    assert not first and sid == "sid"
    assert "<previous_turn_not_landed>" in prompt
    assert any("told of the last turn's work on ai/conflict-20261029-101500-abc1234" in r.getMessage()
               for r in caplog.records)
    conversation["last_turn_parked"] = None
    prompt, *_ = ask_claude._build_prompt("and now?", conversation, types.SimpleNamespace(), profile, None, None)
    assert "previous_turn_not_landed" not in prompt
