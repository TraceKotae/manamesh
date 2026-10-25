"""Rooms in parallel ([[obsidianai-rooms-in-parallel]]; ADR-0095 §7): the claude lane's loops split by
vault, the boxed rooms' three answering three conversations at once and a fourth waiting for a free
loop, a message waiting behind its own conversation's open run and no other; the heartbeat that stops
when a lane's thread has died; the worker's loops and the box's socket held to one ceiling; a
headless lane's jobs in the boxed loops one at a time, in their order; and the usage gate the loops
share.

The loops run as worker/lane_loop.py has them, over the api's own Database (real aiosqlite on a tmp
file, on an event loop of its own) — the claim is SQL's, so the test asks SQL. Two runs of one vault
landing on one clone are test_room_in_box.py's.
"""
import asyncio
import os
import threading
import time
import types as types_mod
from contextlib import asynccontextmanager

import pytest

from api_client import Bee1Client
from db.database import Database
from lane_loop import heartbeat_loop, polling_loop
from lanes import BOX_LOOPS, boxed_vaults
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


def _profile(id="research_de", **kw):
    base = dict(id=id, display_name=id, git_url=f"https://g/{id}.git", worker_vault_path=f"/w/{id}",
                index_path="/i", system_prompt_file="p.md", content_subdir="vault", tools=["Bash", "Read"])
    base.update(kw)
    return VaultProfile(**base)


# --- the queue: a conversation with a run open waits, and nothing else does -------------------------

def test_a_conversation_with_a_run_open_is_passed_over(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            a = await db.create_conversation(vault_id="research_de")
            b = await db.create_conversation(vault_id="research_de")
            a1 = await db.create_job(a.id, "ask_claude", {"text": "1"}, vault_id="research_de")
            a2 = await db.create_job(a.id, "ask_claude", {"text": "2"}, vault_id="research_de")
            b1 = await db.create_job(b.id, "ask_claude", {"text": "3"}, vault_id="research_de")
            lane = dict(vaults=["research_de"], free_conversations=True)
            assert (await db.get_pending_job(["ask_claude"], **lane)).id == a1.id
            await db.claim_job(a1.id)
            # a2 is older than b1, and waits behind its own conversation's open run
            assert (await db.get_pending_job(["ask_claude"], **lane)).id == b1.id
            # without the flag the old FIFO stands — the container's loop is one at a time anyway
            assert (await db.get_pending_job(["ask_claude"], vaults=["research_de"])).id == a2.id
            await db.complete_job(a1.id, {})
            assert (await db.get_pending_job(["ask_claude"], **lane)).id == a2.id
    _run(go())


def test_a_speech_job_holds_nothing_of_the_claude_lane(tmp_path):
    # A run's answer read aloud is the speech lane's job, of the same conversation: while it renders,
    # the conversation's next message runs (a render takes minutes on the card).
    async def go():
        async with _fresh_db(tmp_path) as db:
            a = await db.create_conversation(vault_id="research_de")
            speak = await db.create_job(a.id, "speak_reply", {"text": "hi"}, vault_id="research_de")
            ask = await db.create_job(a.id, "ask_claude", {"text": "next"}, vault_id="research_de")
            await db.claim_job(speak.id)
            lane = dict(vaults=["research_de"], free_conversations=True)
            assert (await db.get_pending_job(["ask_claude", "recording_notes"], **lane)).id == ask.id
    _run(go())


def test_the_claude_lane_splits_by_vault(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            p = await db.create_conversation(vault_id="research_de")
            d = await db.create_conversation()
            daily = await db.create_job(d.id, "ask_claude", {"text": "d"})
            boxed = await db.create_job(p.id, "ask_claude", {"text": "p"}, vault_id="research_de")
            assert (await db.get_pending_job(["ask_claude"], vaults=["research_de"])).id == boxed.id
            assert (await db.get_pending_job(["ask_claude"], not_vaults=["research_de"])).id == daily.id
            assert await db.get_pending_job(["ask_claude"], vaults=[]) is None       # no boxed vault
    _run(go())


def test_two_loops_asking_at_once_are_offered_the_same_job(tmp_path):
    # Two jobs of one conversation made in the same instant: the row's order decides, so two loops
    # never hold one each of the same conversation.
    async def go():
        async with _fresh_db(tmp_path) as db:
            a = await db.create_conversation(vault_id="research_de")
            first = await db.create_job(a.id, "ask_claude", {"text": "1"}, vault_id="research_de")
            second = await db.create_job(a.id, "ask_claude", {"text": "2"}, vault_id="research_de")
            await db.db.execute("UPDATE jobs SET created_at=? WHERE id IN (?, ?)",
                                ("2026-10-24T18:00:00+00:00", first.id, second.id))
            await db.db.commit()
            for _ in range(3):
                got = await db.get_pending_job(["ask_claude"], vaults=["research_de"], free_conversations=True)
                assert got.id == first.id
    _run(go())


def test_the_endpoint_reads_the_split_and_the_flag(tmp_path):
    from api.router import get_pending_job as endpoint

    async def go():
        async with _fresh_db(tmp_path) as db:
            p = await db.create_conversation(vault_id="research_de")
            d = await db.create_conversation()
            busy = await db.create_job(p.id, "ask_claude", {"text": "1"}, vault_id="research_de")
            await db.create_job(p.id, "ask_claude", {"text": "2"}, vault_id="research_de")
            daily = await db.create_job(d.id, "ask_claude", {"text": "d"})
            await db.claim_job(busy.id)
            request = types_mod.SimpleNamespace(app=types_mod.SimpleNamespace(state=types_mod.SimpleNamespace(db=db)))
            resp = await endpoint(request, types="ask_claude", vaults="research_de", free_conversations=True)
            assert resp.status_code == 204
            resp = await endpoint(request, types="ask_claude", not_vaults="research_de")
            assert resp.id == daily.id
            resp = await endpoint(request, types="ask_claude", vaults="")
            assert resp.status_code == 204
    _run(go())


def test_the_client_sends_the_split_and_the_flag():
    calls = []

    class _Session:
        def get(self, url, params=None, timeout=None):
            calls.append(params)
            return types_mod.SimpleNamespace(status_code=204, raise_for_status=lambda: None)
    client = Bee1Client("http://bee1:8100")
    client.session = _Session()
    client.get_pending_job(("ask_claude",), vaults=("research_de",), free_conversations=True)
    client.get_pending_job(("ask_claude",), not_vaults=("research_de",))
    client.get_pending_job(("ask_claude",), not_vaults=())
    client.get_pending_job()
    assert calls == [
        {"types": "ask_claude", "vaults": "research_de", "free_conversations": "true"},
        {"types": "ask_claude", "not_vaults": "research_de"},
        {"types": "ask_claude"},
        None,
    ]


# --- the loops themselves ---------------------------------------------------------------------------

class _Queue:
    """The worker's client, over the api's own Database on an event loop of its own: what each call
    does is what the api's routes do with it."""

    def __init__(self, path):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.db = self.call(self._open(path))

    @staticmethod
    async def _open(path):
        db = Database(path)
        await db.init()
        return db

    def call(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(10)

    def get_pending_job(self, types=None, *, vaults=None, not_vaults=None, free_conversations=False):
        job = self.call(self.db.get_pending_job(
            list(types) if types else None, vaults=list(vaults) if vaults is not None else None,
            not_vaults=list(not_vaults) if not_vaults else None, free_conversations=free_conversations))
        return None if job is None else {"id": job.id, "type": job.type, "vault_id": job.vault_id,
                                         "conversation_id": job.conversation_id}

    def claim_job(self, job_id):
        return self.call(self.db.claim_job(job_id))

    def complete_job(self, job_id, result):
        return self.call(self.db.complete_job(job_id, result))

    def fail_job(self, job_id, error):
        return self.call(self.db.fail_job(job_id, error))

    def status(self, job_id):
        return self.call(self.db.get_job(job_id)).status

    def close(self):
        self.call(self.db.close())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


def _until(cond, wait=10.0):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_three_conversations_at_once_a_fourth_waits_and_a_message_waits_behind_its_own(tmp_path, caplog):
    caplog.set_level("INFO", logger="lane_loop")
    q = _Queue(str(tmp_path / "q.db"))
    shutdown = threading.Event()
    started, gates, guard = [], {}, threading.Lock()

    def ask_claude(job, client, config, profile):
        gate = threading.Event()
        with guard:
            gates[job["id"]] = gate
            started.append(job["id"])
        assert gate.wait(20), "never let go"
        return {}

    try:
        convs = [q.call(q.db.create_conversation(vault_id="research_de")) for _ in range(4)]
        jobs = [q.call(q.db.create_job(c.id, "ask_claude", {"text": f"m{i}"}, vault_id="research_de"))
                for i, c in enumerate(convs)]
        again = q.call(q.db.create_job(convs[0].id, "ask_claude", {"text": "again"}, vault_id="research_de"))
        daily = q.call(q.db.create_job(q.call(q.db.create_conversation()).id, "ask_claude", {"text": "d"}))
        profiles = [_profile(box_paths=["vault"]), _profile("daily")]
        config = types_mod.SimpleNamespace(poll_interval=0.02)
        loops = [threading.Thread(target=polling_loop, args=(q, config, profiles, {"ask_claude": ask_claude}, shutdown),
                                  kwargs=dict(job_types=("ask_claude",), lane=f"box-{n}",
                                              vaults=boxed_vaults(profiles), free_conversations=True),
                                  daemon=True) for n in range(1, BOX_LOOPS + 1)]
        for t in loops:
            t.start()

        assert _until(lambda: len(started) == 3)
        time.sleep(0.3)                                   # every loop busy: the fourth waits
        assert sorted(started) == sorted(j.id for j in jobs[:3])
        assert q.status(jobs[3].id) == "pending" and q.status(again.id) == "pending"

        gates[jobs[1].id].set()                           # a box frees: the fourth conversation's turn,
        assert _until(lambda: len(started) == 4)          # not the first's second message
        assert started[3] == jobs[3].id and q.status(again.id) == "pending"

        gates[jobs[3].id].set()                           # a loop free, and nothing it may take
        time.sleep(0.3)
        assert len(started) == 4 and q.status(again.id) == "pending"

        gates[jobs[0].id].set()                           # the first conversation's run over: its
        assert _until(lambda: len(started) == 5)          # next message runs
        assert started[4] == again.id
        for gate in list(gates.values()):
            gate.set()
        assert _until(lambda: all(q.status(j.id) == "done" for j in [*jobs, again]))
        assert q.status(daily.id) == "pending"            # never a boxed loop's
        # the journal names each run once, by the loop that took it, and the loops' race says nothing
        # louder than debug (session 29's live journal: three "Picked up" lines and four warnings a job)
        for j in [*jobs, again]:
            assert sum(f"Picked up job {j.id}" in r.getMessage() for r in caplog.records) == 1
        assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"] == []
    finally:
        shutdown.set()
        for gate in list(gates.values()):
            gate.set()
        for t in loops:
            t.join(5)
        q.close()


# --- the heartbeat ----------------------------------------------------------------------------------

def test_a_dead_lane_stops_the_heartbeat(caplog):
    beats = []
    client = types_mod.SimpleNamespace(send_heartbeat=lambda: beats.append(1))
    alive_until = threading.Event()
    lane = threading.Thread(target=alive_until.wait, name="lane-box-2", daemon=True)
    lane.start()
    shutdown = threading.Event()
    hb = threading.Thread(target=heartbeat_loop, args=(client, 0.02, shutdown, (lane,)), daemon=True)
    hb.start()
    try:
        assert _until(lambda: len(beats) >= 3)
        alive_until.set()
        lane.join(5)
        time.sleep(0.1)
        counted = len(beats)
        time.sleep(0.3)
        assert len(beats) == counted                      # silent while the lane is dead
        assert "lane-box-2" in caplog.text
    finally:
        shutdown.set()
        hb.join(5)


# --- one ceiling ------------------------------------------------------------------------------------

def test_the_socket_admits_the_box_loops_and_the_self_test():
    # The worker's boxed loops and the launcher's socket hold ADR-0095 §7's three boxes together: the
    # socket admits them and the self-test's box (hosts/msa2/obsidianai-box.nix `maxBoxes`), so a run
    # never meets a full socket of the worker's own making. The gate hands in msa2's declared value.
    declared = os.environ.get("OBSIDIANAI_BOX_SOCKET_MAX")
    if not declared:
        pytest.skip("OBSIDIANAI_BOX_SOCKET_MAX unset — the gate sets it from msa2's socket unit")
    assert int(declared) == BOX_LOOPS + 1


def test_a_headless_lane_s_jobs_run_in_the_boxed_loops_one_at_a_time_in_their_order(tmp_path):
    # Since the headless lanes moved into boxes ([[obsidianai-headless-in-boxes]]) a boxed vault may
    # scan recordings, and its jobs are the boxed loops' — which pass over a conversation with a run
    # open. Every job of a headless lane shares the lane's one conversation (`rec-<vault>`), so the
    # loops still run the lane one job at a time, and the briefing's assembly never before its email
    # section — while another lane's job and a room's run beside them.
    headless = _profile("briefing", content_subdir="", box_paths=["briefing"], scan_recording_jobs=True,
                        matrix_presence=False)
    assert boxed_vaults([_profile(box_paths=["vault"]), headless, _profile("daily")]) == (
        "briefing", "research_de")

    async def go():
        async with _fresh_db(tmp_path) as db:
            rec = await db.get_or_create_recording_conversation("briefing")
            meet = await db.get_or_create_recording_conversation("meetings")
            room = await db.create_conversation(vault_id="research_de")
            email = await db.create_job(rec.id, "email_digest", {"date": "d"}, vault_id="briefing")
            assemble = await db.create_job(rec.id, "briefing_assemble", {"date": "d"}, vault_id="briefing")
            minutes = await db.create_job(meet.id, "recording_meeting", {"s": "m"}, vault_id="meetings")
            ask = await db.create_job(room.id, "ask_claude", {"text": "1"}, vault_id="research_de")
            types = ["ask_claude", "email_digest", "briefing_assemble", "recording_meeting"]
            lane = dict(vaults=["briefing", "meetings", "research_de"], free_conversations=True)
            assert (await db.get_pending_job(types, **lane)).id == email.id
            await db.claim_job(email.id)
            # the assembly waits behind its section; the other lane and the room do not
            assert (await db.get_pending_job(types, **lane)).id == minutes.id
            await db.claim_job(minutes.id)
            assert (await db.get_pending_job(types, **lane)).id == ask.id
            await db.claim_job(ask.id)
            assert await db.get_pending_job(types, **lane) is None
            await db.complete_job(email.id, {})
            assert (await db.get_pending_job(types, **lane)).id == assemble.id
    _run(go())


# --- the usage gate the loops share -----------------------------------------------------------------

def test_the_gate_is_asked_by_one_loop_at_a_time(monkeypatch):
    import usage_gate as ug

    gate = ug.UsageGate(types_mod.SimpleNamespace(send_notification=lambda *a, **k: None), "")
    inside, most, guard, release = [0], [0], threading.Lock(), threading.Event()

    def slow_usage():
        with guard:
            inside[0] += 1
            most[0] = max(most[0], inside[0])
        release.wait(0.5)
        with guard:
            inside[0] -= 1
        return None
    monkeypatch.setattr(gate, "_get_usage", slow_usage)
    monkeypatch.setattr(gate, "_write_verdict", lambda *a, **k: None)
    callers = [threading.Thread(target=f) for f in (gate.allows_processing, gate.pick_model,
                                                    gate.fable_utilization, gate.allows_processing)]
    for t in callers:
        t.start()
    for t in callers:
        t.join(10)
    assert most[0] == 1
