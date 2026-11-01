"""Rooms in parallel ([[obsidianai-rooms-in-parallel]]) and one run at a time per repository
([[obsidianai-one-run-per-repo]]; ADR-0095 §7): the claude lane's loops split by vault, the boxed
loops working three repositories at once and a fourth waiting for a free loop; a job waiting behind
its repository's open run — another room's, or a headless lane's of the same repository — and no
other; the worker holding a run's repository for the whole job; the heartbeat that stops when a
lane's thread has died, or while its looks at the queue get no answer; the worker's loops and the
box's socket held to one ceiling; a headless lane's jobs in the boxed loops one at a time, in their
order; and the usage gate the loops share.

The loops run as worker/lane_loop.py has them, over the api's own Database (real aiosqlite on a tmp
file, on an event loop of its own) — the claim is SQL's, so the test asks SQL. Two runs of one vault
landing on one clone, should the handler ever be called so, are test_room_in_box.py's.
"""
import asyncio
import logging
import os
import threading
import time
import types as types_mod
from contextlib import asynccontextmanager, contextmanager

import pytest
import requests

import lane_loop
from api_client import Bee1Client
from db.database import Database
from lane_loop import LaneLooks, heartbeat_loop, polling_loop, repository_held
from lanes import BOX_LOOPS, boxed_vaults
from vault_profiles import VaultProfile


@pytest.fixture(autouse=True)
def _own_looks(monkeypatch):
    # The process's one LaneLooks would carry a test's failed looks into the next.
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks())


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


def _profile(id="research_de", repo=None, **kw):
    base = dict(id=id, display_name=id, git_url=f"https://g/{repo or id}.git", worker_vault_path=f"/w/{id}",
                index_path="/i", system_prompt_file="p.md", content_subdir="vault", tools=["Bash", "Read"])
    base.update(kw)
    return VaultProfile(**base)


# daily and the briefing write one repository, as obsidianbuddy is shipped; Research its own
SHARED = {"daily": "https://g/obsidianbuddy", "briefing": "https://g/obsidianbuddy",
          "research_de": "https://g/research-de"}


# --- the repository key ----------------------------------------------------------------------------

def test_profiles_of_one_repository_share_its_key():
    assert _profile("daily", repo="obsidianbuddy").repository == "https://g/obsidianbuddy"
    assert (_profile("daily", git_url="https://G/Campaigns/Obsidianbuddy.git/").repository
            == _profile("briefing", git_url="https://g/campaigns/obsidianbuddy").repository)
    assert _profile("dnd").repository != _profile("dm_analysis").repository   # unless they name one


def test_the_shipped_profiles_share_the_two_repositories_they_share():
    from vault_profiles import load_profiles
    from pathlib import Path
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    by_repository = {}
    for p in load_profiles(shipped):
        by_repository.setdefault(p.repository, set()).add(p.id)
    shared = sorted(sorted(ids) for ids in by_repository.values() if len(ids) > 1)
    assert shared == [["briefing", "daily"], ["dm_analysis", "dnd"]]


def test_two_profiles_in_one_clone_are_refused(tmp_path):
    from vault_profiles import load_profiles
    yaml_text = "\n".join(
        f"- {{id: {i}, display_name: {i}, git_url: 'https://g/{i}.git', worker_vault_path: /w/one, "
        f"index_path: /i/{i}, system_prompt_file: p.md, box_paths: [vault]}}" for i in ("a", "b"))
    (tmp_path / "p.yaml").write_text(yaml_text)
    with pytest.raises(ValueError, match="name one clone"):
        load_profiles(tmp_path / "p.yaml")


# --- the queue: a repository with a run open waits, and nothing else does ---------------------------

def test_a_repository_with_a_run_open_is_passed_over(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            room = await db.create_conversation(vault_id="daily")
            other_room = await db.create_conversation(vault_id="daily")
            rec = await db.get_or_create_recording_conversation("briefing")
            pay = await db.create_conversation(vault_id="research_de")
            a1 = await db.create_job(room.id, "ask_claude", {"text": "1"}, vault_id="daily")
            b1 = await db.create_job(other_room.id, "ask_claude", {"text": "2"}, vault_id="daily")
            e1 = await db.create_job(rec.id, "email_digest", {"date": "d"}, vault_id="briefing")
            p1 = await db.create_job(pay.id, "ask_claude", {"text": "3"}, vault_id="research_de")
            types = ["ask_claude", "email_digest"]
            lane = dict(vaults=["briefing", "daily", "research_de"], repositories=SHARED)
            assert (await db.get_pending_job(types, **lane)).id == a1.id
            await db.claim_job(a1.id)
            # another room of the vault, and the briefing, which writes its repository, wait behind it
            assert (await db.get_pending_job(types, **lane)).id == p1.id
            # without the map the old FIFO stands — the container's loop is one at a time anyway
            assert (await db.get_pending_job(types, vaults=lane["vaults"])).id == b1.id
            # a map that does not name them still holds a job's own vault
            assert (await db.get_pending_job(types, vaults=lane["vaults"], repositories={})).id == e1.id
            await db.complete_job(a1.id, {})
            assert (await db.get_pending_job(types, **lane)).id == b1.id
            await db.claim_job(b1.id)
            await db.complete_job(b1.id, {})
            # the briefing's turn now, and its run holds the rooms in turn
            assert (await db.get_pending_job(types, **lane)).id == e1.id
            await db.claim_job(e1.id)
            c1 = await db.create_job(room.id, "ask_claude", {"text": "4"}, vault_id="daily")
            assert (await db.get_pending_job(types, **lane)).id == p1.id
            await db.claim_job(p1.id)
            assert await db.get_pending_job(types, **lane) is None
            await db.complete_job(e1.id, {})
            assert (await db.get_pending_job(types, **lane)).id == c1.id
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
            lane = dict(vaults=["research_de"], repositories=SHARED)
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
    # Two jobs of one repository made in the same instant, a room's and the briefing's: the row's
    # order decides, so two loops never hold one each of the same repository.
    async def go():
        async with _fresh_db(tmp_path) as db:
            a = await db.create_conversation(vault_id="daily")
            rec = await db.get_or_create_recording_conversation("briefing")
            first = await db.create_job(a.id, "ask_claude", {"text": "1"}, vault_id="daily")
            second = await db.create_job(rec.id, "email_digest", {"date": "d"}, vault_id="briefing")
            await db.db.execute("UPDATE jobs SET created_at=? WHERE id IN (?, ?)",
                                ("2026-10-29T18:00:00+00:00", first.id, second.id))
            await db.db.commit()
            for _ in range(3):
                got = await db.get_pending_job(["ask_claude", "email_digest"], vaults=["briefing", "daily"],
                                               repositories=SHARED)
                assert got.id == first.id
    _run(go())


def _request(db, profiles=()):
    state = types_mod.SimpleNamespace(db=db, vault_profiles=list(profiles))
    return types_mod.SimpleNamespace(app=types_mod.SimpleNamespace(state=state))


def test_the_endpoint_reads_the_split_and_each_vault_s_repository(tmp_path):
    from api.router import get_pending_job as endpoint

    async def go():
        async with _fresh_db(tmp_path) as db:
            d = await db.create_conversation(vault_id="daily")
            rec = await db.get_or_create_recording_conversation("briefing")
            p = await db.create_conversation(vault_id="research_de")
            busy = await db.create_job(d.id, "ask_claude", {"text": "1"}, vault_id="daily")
            await db.create_job(rec.id, "email_digest", {"date": "d"}, vault_id="briefing")
            pay = await db.create_job(p.id, "ask_claude", {"text": "p"}, vault_id="research_de")
            await db.claim_job(busy.id)
            profiles = [_profile("daily", repo="obsidianbuddy"), _profile("briefing", repo="obsidianbuddy"),
                        _profile("research_de")]
            request = _request(db, profiles)
            resp = await endpoint(request, types="ask_claude,email_digest", vaults="briefing,daily",
                                  free_repositories=True)
            assert resp.status_code == 204                    # the briefing waits behind daily's run
            resp = await endpoint(request, types="ask_claude,email_digest", vaults="briefing,daily")
            assert resp.type == "email_digest"                # without the flag it would not
            resp = await endpoint(request, types="ask_claude,email_digest",
                                  vaults="briefing,daily,research_de", free_repositories=True)
            assert resp.id == pay.id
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
    client.get_pending_job(("ask_claude",), vaults=("research_de",), free_repositories=True)
    client.get_pending_job(("ask_claude",), not_vaults=("research_de",))
    client.get_pending_job(("ask_claude",), not_vaults=())
    client.get_pending_job()
    assert calls == [
        {"types": "ask_claude", "vaults": "research_de", "free_repositories": "true"},
        {"types": "ask_claude", "not_vaults": "research_de"},
        {"types": "ask_claude"},
        None,
    ]


# --- the loops themselves ---------------------------------------------------------------------------

class _Queue:
    """The worker's client, over the api's own Database on an event loop of its own: what each call
    does is what the api's routes do with it — the repositories read from `profiles`, as the api reads
    them from its own."""

    def __init__(self, path, profiles=()):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.db = self.call(self._open(path))
        self.profiles = list(profiles)

    @staticmethod
    async def _open(path):
        db = Database(path)
        await db.init()
        return db

    def call(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(10)

    def get_pending_job(self, types=None, *, vaults=None, not_vaults=None, free_repositories=False):
        repositories = {p.id: p.repository for p in self.profiles} if free_repositories else None
        job = self.call(self.db.get_pending_job(
            list(types) if types else None, vaults=list(vaults) if vaults is not None else None,
            not_vaults=list(not_vaults) if not_vaults else None, repositories=repositories))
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


class _Runs:
    """Handlers that hold each job until let go, and keep what ran beside what."""

    def __init__(self, profiles):
        self.repo = {p.id: p.repository for p in profiles}
        self.started, self.gates, self.open, self.overlaps = [], {}, {}, []
        self.guard = threading.Lock()

    def __call__(self, job, client, config, profile):
        gate = threading.Event()
        repo = self.repo[job["vault_id"]]
        with self.guard:
            if repo in self.open:
                self.overlaps.append((self.open[repo], job["id"]))
            self.open[repo] = job["id"]
            self.gates[job["id"]] = gate
            self.started.append(job["id"])
        assert gate.wait(20), "never let go"
        with self.guard:
            self.open.pop(repo, None)
        return {}

    def let_go(self, job_id):
        self.gates[job_id].set()


def test_three_repositories_at_once_a_fourth_waits_and_a_job_waits_behind_its_repository(tmp_path, caplog):
    caplog.set_level("INFO", logger="lane_loop")
    profiles = [_profile(box_paths=["vault"]), _profile("daily", repo="obsidianbuddy", box_paths=["vault"]),
                _profile("briefing", repo="obsidianbuddy", box_paths=["briefing"], content_subdir="",
                         scan_recording_jobs=True, matrix_presence=False),
                _profile("meetings", box_paths=["vault"], content_subdir=""),
                _profile("pirates", box_paths=["vault"], content_subdir=""), _profile("infra")]
    q = _Queue(str(tmp_path / "q.db"), profiles)
    shutdown = threading.Event()
    runs = _Runs(profiles)
    try:
        def job(vault, kind="ask_claude", conv=None):
            conv = conv or (q.call(q.db.get_or_create_recording_conversation(vault)) if kind != "ask_claude"
                            else q.call(q.db.create_conversation(vault_id=vault)))
            return q.call(q.db.create_job(conv.id, kind, {"x": 1}, vault_id=vault))
        p1 = job("research_de")
        d1 = job("daily")
        b1 = job("briefing", "email_digest")             # obsidianbuddy, as daily
        m1 = job("meetings", "recording_meeting")
        p2 = job("research_de")                          # another Research room
        r1 = job("pirates", "recording_notes")
        unboxed = job("infra")
        kinds = ("ask_claude", "email_digest", "recording_meeting", "recording_notes")
        config = types_mod.SimpleNamespace(poll_interval=0.02)
        loops = [threading.Thread(target=polling_loop, args=(q, config, profiles, {k: runs for k in kinds}, shutdown),
                                  kwargs=dict(job_types=kinds, lane=f"box-{n}", vaults=boxed_vaults(profiles),
                                              one_per_repository=True),
                                  daemon=True) for n in range(1, BOX_LOOPS + 1)]
        for t in loops:
            t.start()

        assert _until(lambda: len(runs.started) == 3)
        time.sleep(0.3)                                   # every loop busy, or held: nothing else starts
        # the briefing passed over: daily's run holds its repository (three threads: any order)
        assert sorted(runs.started) == sorted([p1.id, d1.id, m1.id])
        assert all(q.status(j.id) == "pending" for j in (b1, p2, r1))

        runs.let_go(d1.id)                                # obsidianbuddy free: the briefing's turn, not
        assert _until(lambda: len(runs.started) == 4)     # Research's second room nor the pirates' newer job
        assert runs.started[3] == b1.id

        runs.let_go(m1.id)                                # a loop free: Research is still held, the pirates go
        assert _until(lambda: len(runs.started) == 5)
        assert runs.started[4] == r1.id and q.status(p2.id) == "pending"

        runs.let_go(b1.id)                                # a loop free, and nothing it may take
        time.sleep(0.3)
        assert len(runs.started) == 5 and q.status(p2.id) == "pending"

        runs.let_go(p1.id)                                # Research's first run over: its second room runs
        assert _until(lambda: len(runs.started) == 6)
        assert runs.started[5] == p2.id and q.status(p1.id) == "done"
        for j in (p2, r1):
            runs.let_go(j.id)
        assert _until(lambda: all(q.status(j.id) == "done" for j in (p1, d1, b1, m1, p2, r1)))
        assert q.status(unboxed.id) == "pending"          # never a boxed loop's
        assert runs.overlaps == []                        # never two runs of one repository at once
        # the journal names each run once, by the loop that took it; the loops' race says nothing
        # louder than debug (session 29's live journal: three "Picked up" lines and four warnings a
        # job), and the repository's hold was never waited on
        for j in (p1, d1, b1, m1, p2, r1):
            assert sum(f"Picked up job {j.id}" in r.getMessage() for r in caplog.records) == 1
        assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []
    finally:
        shutdown.set()
        for gate in list(runs.gates.values()):
            gate.set()
        for t in loops:
            t.join(5)
        q.close()


def test_a_second_run_of_a_held_repository_waits_for_it_and_says_so(caplog):
    # The queue never hands one out; should it ever, the worker's hold keeps the two runs apart, and
    # the journal names the job that holds the repository — the queue's fault, made visible.
    daily, briefing = _profile("daily", repo="obsidianbuddy"), _profile("briefing", repo="obsidianbuddy")
    inside, order, release = threading.Event(), [], threading.Event()

    def first():
        with repository_held(daily, "job-1"):
            order.append("first in")
            inside.set()
            release.wait(10)
            order.append("first out")

    def second():
        inside.wait(10)
        with repository_held(briefing, "job-2"):
            order.append("second in")
    threads = [threading.Thread(target=f) for f in (first, second)]
    for t in threads:
        t.start()
    assert _until(lambda: any("job-2" in r.getMessage() for r in caplog.records))
    assert order == ["first in"]
    release.set()
    for t in threads:
        t.join(10)
    assert order == ["first in", "first out", "second in"]
    fault = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(fault) == 1 and "job-1" in fault[0].getMessage() and "obsidianbuddy" in fault[0].getMessage()
    with repository_held(_profile("research_de"), "job-3"):     # another repository: no wait, no word
        pass
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1


def test_the_loop_holds_the_repository_for_the_whole_job(tmp_path, caplog):
    # A queue that hands out a second job of a busy repository (as if the check were gone): the
    # second loop's handler starts only once the first's is over.
    profiles = [_profile("daily", repo="obsidianbuddy", box_paths=["vault"]),
                _profile("briefing", repo="obsidianbuddy", box_paths=["briefing"], content_subdir="")]
    q = _Queue(str(tmp_path / "q.db"), profiles)
    blind = types_mod.SimpleNamespace(**{name: getattr(q, name) for name in
                                         ("claim_job", "complete_job", "fail_job")})
    blind.get_pending_job = lambda types=None, **k: q.get_pending_job(types, vaults=k.get("vaults"))
    shutdown = threading.Event()
    runs = _Runs(profiles)
    try:
        d1 = q.call(q.db.create_job(q.call(q.db.create_conversation(vault_id="daily")).id, "ask_claude",
                                    {"x": 1}, vault_id="daily"))
        config = types_mod.SimpleNamespace(poll_interval=0.02)
        handlers = {"ask_claude": runs, "email_digest": runs}
        loops = [threading.Thread(target=polling_loop, args=(blind, config, profiles, handlers, shutdown),
                                  kwargs=dict(job_types=("ask_claude", "email_digest"), lane=f"box-{n}",
                                              vaults=("briefing", "daily"), one_per_repository=True),
                                  daemon=True) for n in (1, 2)]
        for t in loops:
            t.start()
        assert _until(lambda: runs.started == [d1.id])              # daily's run holds obsidianbuddy
        b1 = q.call(q.db.create_job(q.call(q.db.get_or_create_recording_conversation("briefing")).id,
                                    "email_digest", {"x": 1}, vault_id="briefing"))
        assert _until(lambda: q.status(b1.id) == "processing")      # the other loop claims the briefing …
        time.sleep(0.3)
        assert runs.started == [d1.id]                              # … and waits for the repository
        runs.let_go(d1.id)
        assert _until(lambda: len(runs.started) == 2)
        runs.let_go(b1.id)
        assert _until(lambda: q.status(b1.id) == "done")
        assert runs.overlaps == []
        assert any(r.levelno == logging.ERROR and d1.id in r.getMessage() for r in caplog.records)
    finally:
        shutdown.set()
        for gate in list(runs.gates.values()):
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


class _OneJob:
    """A client with one job on offer until it is claimed, keeping what the loop did with it."""

    def __init__(self):
        self.job = {"id": "j1", "type": "ask_claude", "vault_id": "research_de"}
        self.claims, self.completed, self.failed = [], [], []

    def get_pending_job(self, *a, **k):
        return self.job

    def claim_job(self, job_id):
        self.claims.append(job_id)
        self.job = None
        return True

    def complete_job(self, job_id, result):
        self.completed.append(job_id)

    def fail_job(self, job_id, error):
        self.failed.append(job_id)


class _Gate:
    """A usage gate that raises while `broken`, as the worker's did on a null window (2026-11-01)."""

    def __init__(self, broken=True, opens=True):
        self.broken, self.opens = broken, opens

    def allows_processing(self):
        if self.broken:
            raise AttributeError("'NoneType' object has no attribute 'get'")
        return self.opens


@contextmanager
def _lane_and_heartbeat(client, handlers=None, gate=None):
    beats, shutdown = [], threading.Event()
    threads = [
        threading.Thread(target=polling_loop,
                         args=(client, types_mod.SimpleNamespace(poll_interval=0.01), [_profile()],
                               handlers or {}, shutdown),
                         kwargs=dict(usage_gate=gate, lane="box-1"), daemon=True),
        threading.Thread(target=heartbeat_loop,
                         args=(types_mod.SimpleNamespace(send_heartbeat=lambda: beats.append(1)), 0.01, shutdown),
                         daemon=True),
    ]
    for t in threads:
        t.start()
    try:
        yield beats
    finally:
        shutdown.set()
        for t in threads:
            t.join(5)


def _silent(beats):
    time.sleep(0.05)
    counted = len(beats)
    time.sleep(0.2)
    return len(beats) == counted


def test_a_lane_that_gets_no_answer_stops_the_heartbeat_until_it_gets_one(monkeypatch, caplog):
    # The fault of 2026-11-01: the loop alive, its job pending, its heartbeat beating.
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks(stuck_after_s=0.05))
    client, gate, ran = _OneJob(), _Gate(), threading.Event()
    with _lane_and_heartbeat(client, {"ask_claude": lambda *a: ran.set() or {}}, gate) as beats:
        assert _until(lambda: lane_loop.LOOKS.stuck() == ["box-1"])
        assert _silent(beats)
        assert "box-1" in caplog.text
        # The job was never claimed, so it stays the queue's: nothing to report failed.
        assert client.claims == [] and client.failed == []
        gate.broken = False
        assert _until(ran.is_set)
        counted = len(beats)
        assert _until(lambda: len(beats) > counted)
        assert lane_loop.LOOKS.stuck() == []
        assert _until(lambda: client.completed == ["j1"])
        assert client.failed == []


class _ClaimApiDown(_OneJob):
    def claim_job(self, job_id):
        raise requests.ConnectionError("the api is gone")


class _PendingApiDown(_OneJob):
    def get_pending_job(self, *a, **k):
        raise requests.ConnectionError("the api is gone")


@pytest.mark.parametrize("client", [_ClaimApiDown(), _PendingApiDown()], ids=["claim", "pending"])
def test_an_api_that_cannot_answer_stops_the_heartbeat(client, monkeypatch):
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks(stuck_after_s=0.05))
    with _lane_and_heartbeat(client) as beats:
        assert _until(lambda: lane_loop.LOOKS.stuck() == ["box-1"])
        assert _silent(beats)
    assert client.failed == []


def test_any_answer_ends_it(monkeypatch):
    # The api back with an empty queue, the gate back and saying wait: neither claims a job, and
    # the lane can take jobs again all the same.
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks(stuck_after_s=0.05))

    class _ApiBack(_PendingApiDown):
        down = True

        def get_pending_job(self, *a, **k):
            if self.down:
                return super().get_pending_job(*a, **k)

    api = _ApiBack()
    with _lane_and_heartbeat(api) as beats:
        assert _until(lambda: lane_loop.LOOKS.stuck() == ["box-1"])
        assert _silent(beats)
        api.down = False
        counted = len(beats)
        assert _until(lambda: len(beats) > counted)
    gate = _Gate(opens=False)
    with _lane_and_heartbeat(_OneJob(), gate=gate) as beats:
        assert _until(lambda: lane_loop.LOOKS.stuck() == ["box-1"])
        assert _silent(beats)
        gate.broken = False
        counted = len(beats)
        assert _until(lambda: len(beats) > counted)


def test_the_client_tells_no_answer_from_no_job():
    class _Session:
        def __init__(self, status=None, fault=None):
            self.status, self.fault = status, fault

        def _answer(self):
            if self.fault:
                raise self.fault

            def raise_for_status():
                if self.status >= 400:
                    raise requests.HTTPError(str(self.status))
            return types_mod.SimpleNamespace(status_code=self.status, raise_for_status=raise_for_status)

        def get(self, url, params=None, timeout=None):
            return self._answer()

        def post(self, url, timeout=None):
            return self._answer()

    client = Bee1Client("http://bee1:8100")
    client.session = _Session(status=204)
    assert client.get_pending_job() is None             # the queue's answer: none
    client.session = _Session(status=409)
    assert client.claim_job("j1") is False              # the queue's answer: another loop has it
    client.session = _Session(status=200)
    assert client.claim_job("j1") is True
    for broken in (_Session(status=500), _Session(fault=requests.ConnectionError("gone"))):
        client.session = broken
        with pytest.raises(requests.RequestException):
            client.get_pending_job()
        with pytest.raises(requests.RequestException):
            client.claim_job("j1")


def test_an_empty_queue_and_a_paused_gate_are_answers(monkeypatch):
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks(stuck_after_s=0.05))
    empty = _OneJob()
    empty.job = None
    paused = _OneJob()
    for client, gate in ((empty, None), (paused, _Gate(broken=False, opens=False))):
        with _lane_and_heartbeat(client, gate=gate) as beats:
            time.sleep(0.2)
            assert lane_loop.LOOKS.stuck() == []
            assert not _silent(beats)
    assert paused.claims == []


def test_a_long_job_is_not_held_against_its_lane(monkeypatch):
    # A run lasts as long as it lasts: a claim is the look's answer, whatever came before it.
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks(stuck_after_s=0.05))
    client, gate = _OneJob(), _Gate()
    running, let_go = threading.Event(), threading.Event()

    def handler(*a):
        running.set()
        assert let_go.wait(10)
        return {}
    with _lane_and_heartbeat(client, {"ask_claude": handler}, gate) as beats:
        assert _until(lambda: lane_loop.LOOKS.stuck() == ["box-1"])
        gate.broken = False
        assert _until(running.is_set)
        time.sleep(0.2)
        assert lane_loop.LOOKS.stuck() == []
        assert not _silent(beats)
        let_go.set()
        assert _until(lambda: client.completed == ["j1"])


def test_a_job_that_fails_is_reported_and_is_not_the_lane_s_fault(monkeypatch):
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks(stuck_after_s=0.05))
    client = _OneJob()

    def handler(*a):
        raise RuntimeError("the run went wrong")
    with _lane_and_heartbeat(client, {"ask_claude": handler}) as beats:
        assert _until(lambda: client.failed == ["j1"])
        time.sleep(0.2)
        assert lane_loop.LOOKS.stuck() == []
        assert not _silent(beats)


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
            lane = dict(vaults=["briefing", "meetings", "research_de"],
                        repositories={**SHARED, "meetings": "https://g/meeting-minutes"})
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


def test_a_job_runs_while_a_usage_window_is_empty(tmp_path, monkeypatch):
    # The gate itself, in the loop: the reply of 2026-11-01, and the job it held for ten hours.
    import usage_gate as ug

    monkeypatch.setattr(ug, "VERDICT_FILE", tmp_path / "usage-gate.json")
    monkeypatch.setattr(ug, "UNPAUSE_FILE", tmp_path / "usage-unpause")
    monkeypatch.setattr(lane_loop, "LOOKS", LaneLooks(stuck_after_s=0.05))
    gate = ug.UsageGate(types_mod.SimpleNamespace(send_notification=lambda *a, **k: None), "http://unused")
    monkeypatch.setattr(gate, "_fetch_usage", lambda: {
        "ok": True, "five_hour": None,
        "seven_day": {"utilization": 35.0, "resets_at": "2026-11-02T16:59:59+00:00"},
    })
    client = _OneJob()
    with _lane_and_heartbeat(client, {"ask_claude": lambda *a: {}}, gate) as beats:
        assert _until(lambda: client.completed == ["j1"])
        assert client.failed == []
        time.sleep(0.1)
        assert lane_loop.LOOKS.stuck() == []
        assert not _silent(beats)
