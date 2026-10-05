"""The loop around the sync: the stream, the hourly look, what is written down, the settings."""
from __future__ import annotations

import json
import threading
import time
import urllib.error

import pytest

from sbsync import __main__ as cli
from sbsync import config as configmod
from sbsync import git as gitmod
from sbsync import poke as pokemod
from sbsync import route as routemod
from sbsync import service as servicemod
from sbsync import sync as syncmod
from sbsync.git import GitError, Repo
from sbsync.sync import Record


# ---- the stream ----------------------------------------------------------------------------------

class Stream:
    """An ntfy JSON stream: lines, then what happens when they run out."""

    def __init__(self, lines, then=b""):
        self.lines, self.then = list(lines), then

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def readline(self):
        if self.lines:
            return (json.dumps(self.lines.pop(0)) + "\n").encode()
        if isinstance(self.then, Exception):
            raise self.then
        return self.then


class Server:
    def __init__(self, *streams):
        self.streams, self.asked = list(streams), []

    def __call__(self, request, timeout=None):
        self.asked.append(request.full_url)
        nxt = self.streams.pop(0) if self.streams else urllib.error.URLError("no more streams")
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


OPEN = {"id": "o1", "event": "open"}
ALIVE = {"id": "k1", "event": "keepalive"}


def message(ident):
    return {"id": ident, "event": "message", "message": "{...}"}


def test_a_message_wakes_the_wait_and_the_next_stream_asks_from_it():
    server = Server(Stream([OPEN, ALIVE, message("m1")]), Stream([OPEN, message("m2")]))
    changes = []
    poke = pokemod.Poke("https://ntfy.example/topic", on_change=lambda: changes.append(1),
                        opener=server, clock=lambda: 1000)
    assert poke.wait(30, threading.Event()) is True
    assert poke.connected and poke.pokes == 1 and poke.last_poke == 1000
    assert server.asked[0] == "https://ntfy.example/topic/json?since=1000"
    assert len(changes) >= 3                              # open, keepalive, message: a stamp each
    assert poke.wait(30, threading.Event()) is True
    assert server.asked[1].endswith("since=m1")           # replay from the last MESSAGE


def test_an_open_or_keepalive_never_becomes_the_since_and_a_seen_message_never_wakes_twice():
    server = Server(Stream([OPEN, ALIVE, message("m1")]),
                    Stream([OPEN, message("m1"), ALIVE, message("m2")]))
    poke = pokemod.Poke("https://ntfy.example/topic", opener=server, clock=lambda: 5)
    assert poke.wait(30, threading.Event())
    assert poke.wait(30, threading.Event())               # woken by m2, not by m1 again
    assert poke.pokes == 2 and server.asked[1].endswith("since=m1")
    assert poke._since == "m2" and not server.streams[0:] and poke._seen == ["m1", "m2"]


def test_the_stream_keeps_when_ntfy_took_the_message():
    server = Server(Stream([OPEN, dict(message("m1"), time=900)]), Stream([OPEN, message("m2")]))
    poke = pokemod.Poke("https://ntfy.example/topic", opener=server, clock=lambda: 1000)
    assert poke.wait(30, threading.Event())
    assert poke.last_published == 900 and poke.state()["last_published"] == 900
    assert poke.wait(30, threading.Event())
    assert poke.last_published == 1000                    # ntfy gave no time: the moment it came


def test_a_stream_that_cannot_be_opened_is_a_state_not_an_error(monkeypatch):
    monkeypatch.setattr(pokemod, "RETRY", 0.01)
    server = Server(urllib.error.URLError("no route to host"),
                    urllib.error.URLError("no route to host"), Stream([OPEN, message("m1")]))
    poke = pokemod.Poke("https://ntfy.example/topic", opener=server, clock=lambda: 5)
    assert poke.wait(30, threading.Event()) is True        # it kept trying, and then heard
    assert poke.failures == 2 and "no route to host" in poke.last_error and poke.connected


def test_a_silent_stream_is_marked_down(monkeypatch):
    monkeypatch.setattr(pokemod, "RETRY", 0.01)
    server = Server(*[Stream([OPEN], then=TimeoutError()) for _ in range(200)])
    poke = pokemod.Poke("https://ntfy.example/topic", opener=server, clock=lambda: 5)
    assert poke.wait(0.2, threading.Event()) is False
    assert not poke.connected and "silent" in poke.last_error and poke.failures >= 1


def test_a_stream_the_server_closes_after_holding_it_is_opened_again_at_once(monkeypatch):
    monkeypatch.setattr(pokemod, "SHORT_LIVED", 0)          # every stream here counts as held
    server = Server(Stream([OPEN]), Stream([OPEN, message("m1")]))
    poke = pokemod.Poke("https://ntfy.example/topic", opener=server, clock=lambda: 5)
    assert poke.wait(30, threading.Event()) is True
    assert len(server.asked) == 2 and poke.failures == 0


def test_a_stream_that_ends_the_moment_it_opens_is_a_fault_and_waits_before_asking_again(monkeypatch):
    monkeypatch.setattr(pokemod, "RETRY", 0.05)
    server = Server(*[Stream([OPEN]) for _ in range(1000)])
    poke = pokemod.Poke("https://ntfy.example/topic", opener=server, clock=lambda: 5)
    assert poke.wait(0.3, threading.Event()) is False
    assert 2 <= len(server.asked) <= 10                     # not a thousand
    assert poke.failures >= 1 and "ended" in poke.last_error and not poke.connected


# ---- the loop ------------------------------------------------------------------------------------

def settings(tmp_path, vaults=(), **extra):
    raw = {"state_dir": str(tmp_path / "state"),
           "identity": {"name": "silverbullet-sync", "email": "silverbullet-sync@manamesh.org"},
           "vaults": list(vaults), **extra}
    return configmod.parse(raw)


def a_vault(name="research-de"):
    return {"name": name, "source": {"url": f"file:///nowhere/{name}.git", "subdir": "vault"},
            "twin": {"url": f"file:///nowhere/{name}-sb.git"}}


def fake_sync(verdicts):
    queue = list(verdicts)

    def run(repo, vault, trigger):
        record = Record(vault.name, trigger, "2026-10-04T00:00:00Z", ended="2026-10-04T00:00:01Z")
        record.src_after, record.twin_after = "s1", "t1"      # where every stand-in pass leaves them
        record.verdict = queue.pop(0)
        if record.verdict == "synced":
            record.to_source = ["a.md"]
        if record.verdict == "failed":
            record.reason = "gitlab did not answer"
        return record
    return run


def stands_at(*heads):
    """A stand-in for asking both sides where they stand."""
    def peek(repo, vault):
        return heads
    return peek


SAME = stands_at("s1", "t1")          # where fake_sync's passes leave them
MOVED = stands_at("s1", "t2")         # the twin has a commit the worker has not seen


def never_asked(repo, vault):
    raise AssertionError("the look had nothing to ask the repos for")


def no_answer(repo, vault):
    raise GitError(["ls-remote"], 128, b"", b"could not resolve host")


def test_work_the_hourly_look_finds_unannounced_is_counted_as_a_push_never_heard(tmp_path):
    service = servicemod.Service(settings(tmp_path, [a_vault()]), peek=MOVED,
                                 run_sync=fake_sync(["synced", "idle", "synced", "synced"]))
    service.pass_all("start")           # work at start: the worker was down, not deaf
    service.pass_all("sweep")           # nothing to do
    service.pass_all("poke")            # announced work
    assert service.vaults["research-de"]["missed"] == 0
    service.pass_all("sweep")           # work nobody announced
    seen = service.vaults["research-de"]
    assert seen["missed"] == 1 and seen["last_missed"] == "2026-10-04T00:00:01Z"
    line = (tmp_path / "state" / "records" / "research-de.jsonl").read_text().splitlines()[-1]
    assert "no message announced" in line


def test_work_left_over_from_a_failed_pass_is_not_a_push_never_heard(tmp_path):
    service = servicemod.Service(settings(tmp_path, [a_vault()]), peek=never_asked,
                                 run_sync=fake_sync(["failed", "synced"]))
    service.pass_all("poke")
    service.pass_all("sweep")           # the look finishes what the failed pass could not
    assert service.vaults["research-de"]["missed"] == 0
    assert service.vaults["research-de"]["verdict"] == "synced"


# ---- a failed pass is tried again ----------------------------------------------------------------

def test_a_failed_pass_is_due_again_soon_and_the_status_says_since_when(tmp_path):
    verdicts = ["failed", "deferred", "failed", "failed", "failed", "synced"]
    ends = iter(range(1, 60))

    def run(repo, vault, trigger):                    # every pass ends a minute after the last
        record = Record(vault.name, trigger, "2026-10-04T00:00:00Z",
                        ended=f"2026-10-04T00:{next(ends):02d}:00Z")
        record.verdict = verdicts.pop(0)
        return record

    service = servicemod.Service(settings(tmp_path, [a_vault()]), run_sync=run)
    seen, waits = service.vaults["research-de"], []
    for _ in range(5):
        service.pass_all("poke")
        waits.append(round(service._retry["research-de"] - time.monotonic()))
        assert seen["failing_since"] == "2026-10-04T00:01:00Z"      # the FIRST failure, kept
    assert waits == [60, 120, 300, 600, 600] and seen["failing_passes"] == 5
    service.pass_all("retry")
    assert service._retry == {} and seen["failing_since"] is None and seen["failing_passes"] == 0
    status = json.loads((tmp_path / "state" / "status.json").read_text())
    assert status["vaults"]["research-de"]["failing_since"] is None
    assert status["vaults"]["research-de"]["trigger"] == "retry"


def test_a_pass_that_was_refused_is_not_tried_again(tmp_path):
    service = servicemod.Service(settings(tmp_path, [a_vault()]), run_sync=fake_sync(["refused"]))
    service.pass_all("poke")
    assert service._retry == {} and service.vaults["research-de"]["failing_since"] is None


def recorded_sync(ran, verdict_for):
    def run(repo, vault, trigger):
        ran.append((vault.name, trigger))
        record = Record(vault.name, trigger, "2026-10-04T00:00:00Z", ended="2026-10-04T00:00:01Z")
        record.verdict = verdict_for(vault.name, trigger, len(ran))
        return record
    return run


def test_the_loop_gives_a_failed_pass_its_turn_before_the_hour(tmp_path, monkeypatch):
    stop, ran, waits = threading.Event(), [], []
    verdicts = {1: "failed", 2: "failed", 3: "synced"}
    service = servicemod.Service(settings(tmp_path, [a_vault()]),
                                 run_sync=recorded_sync(ran, lambda v, t, n: verdicts[n]))

    def wait(seconds, stopping):
        waits.append(round(seconds))
        if len(waits) == 3:
            stop.set()
        return False

    monkeypatch.setattr(service, "_wait", wait)
    service.run(stop)
    assert [trigger for _, trigger in ran] == ["start", "retry", "retry"]
    assert waits == [60, 120, 3600]            # a minute, two, and then nothing but the hour


def test_only_the_vault_whose_pass_failed_is_tried_again(tmp_path, monkeypatch):
    stop, ran = threading.Event(), []
    service = servicemod.Service(
        settings(tmp_path, [a_vault("first"), a_vault("second")]),
        run_sync=recorded_sync(ran, lambda v, t, n: "failed" if (v, t) == ("second", "start")
                               else "idle"))
    calls = []

    def wait(seconds, stopping):
        calls.append(seconds)
        if len(calls) == 2:
            stop.set()
        return False

    monkeypatch.setattr(service, "_wait", wait)
    service.run(stop)
    assert ran == [("first", "start"), ("second", "start"), ("second", "retry")]


# ---- the hourly look waits for a message that is on its way --------------------------------------

def with_a_stream(tmp_path, server, verdicts, peek=MOVED):
    """A service that holds a stream and has ended one pass, so it knows where it left both sides."""
    cfg = settings(tmp_path, [a_vault()], poke_url="https://ntfy.example/topic")
    service = servicemod.Service(cfg, opener=server, clock=lambda: 1000, peek=peek,
                                 run_sync=fake_sync(["idle", *verdicts]))
    service.pass_all("start")
    return service


def last_record(tmp_path):
    return (tmp_path / "state" / "records" / "research-de.jsonl").read_text().splitlines()[-1]


def test_a_push_whose_message_is_a_moment_late_is_not_a_push_never_heard(tmp_path):
    service = with_a_stream(tmp_path, Server(Stream([OPEN, message("m1")])), ["synced"])
    service.pass_all("sweep", threading.Event())
    seen = service.vaults["research-de"]
    assert seen["missed"] == 0 and seen["last_missed"] is None and seen["late"] == 1
    assert service._owed                               # the message it took is owed its own pass
    assert "came within the minute" in last_record(tmp_path)


def test_a_message_ntfy_took_long_ago_does_not_excuse_the_look(tmp_path):
    replayed = dict(message("m1"), time=1000 - servicemod.FRESH - 1)
    service = with_a_stream(tmp_path, Server(Stream([OPEN, replayed])), ["synced"])
    service.pass_all("sweep", threading.Event())
    seen = service.vaults["research-de"]
    assert seen["missed"] == 1 and seen["late"] == 0 and service._owed
    assert "no message announced" in last_record(tmp_path)


def test_with_no_message_within_the_minute_the_push_was_never_heard(tmp_path, monkeypatch):
    monkeypatch.setattr(servicemod, "GRACE", 0.2)
    monkeypatch.setattr(pokemod, "RETRY", 0.01)
    silent = Server(*[Stream([OPEN], then=TimeoutError()) for _ in range(200)])
    service = with_a_stream(tmp_path, silent, ["synced"])
    began = time.monotonic()
    service.pass_all("sweep", threading.Event())
    assert time.monotonic() - began >= 0.2             # it did wait
    assert service.vaults["research-de"]["missed"] == 1 and not service._owed


def test_the_look_waits_before_it_syncs_so_the_echo_of_its_own_push_excuses_nothing(tmp_path):
    """The look carries an unannounced push to the other side, and that push fires the other
    side's hook. A message says nothing of which repo sent it: had the look waited AFTER its
    pass, this echo would have excused the push whose own hook is broken."""
    order = []

    def run(repo, vault, trigger):
        order.append("pass")
        record = Record(vault.name, trigger, "2026-10-04T00:00:00Z", ended="2026-10-04T00:00:01Z")
        record.src_after, record.twin_after = "s1", "t1"
        record.verdict = "idle" if trigger == "start" else "synced"
        return record

    cfg = settings(tmp_path, [a_vault()], poke_url="https://ntfy.example/topic")
    service = servicemod.Service(cfg, opener=Server(), clock=lambda: 1000, peek=MOVED, run_sync=run)
    echo = [False, True]                               # silence, then the echo of the look's push

    def wait(seconds, stopping):
        order.append("wait")
        return echo.pop(0)

    service.poke.wait = wait
    service.pass_all("start")
    service.pass_all("sweep", threading.Event())
    assert order == ["pass", "wait", "pass"]           # nothing listens after the pass
    seen = service.vaults["research-de"]
    assert seen["missed"] == 1 and seen["late"] == 0 and echo == [True]


def test_work_pushed_in_the_moment_of_the_look_is_late_and_nothing_is_waited_for(tmp_path):
    service = with_a_stream(tmp_path, Server(Stream([OPEN, message("m1")])), ["synced"], peek=SAME)
    service.pass_all("sweep", threading.Event())
    seen = service.vaults["research-de"]
    assert seen["late"] == 1 and seen["missed"] == 0
    assert service.poke.pokes == 0 and not service._owed       # the stream was never read
    assert "in the moment of the hourly look" in last_record(tmp_path)


def test_a_side_that_does_not_answer_the_look_excuses_nothing(tmp_path):
    service = with_a_stream(tmp_path, Server(Stream([OPEN, message("m1")])), ["synced"],
                            peek=no_answer)
    service.pass_all("sweep", threading.Event())
    assert service.vaults["research-de"]["missed"] == 1 and service.poke.pokes == 0


def test_a_look_before_any_pass_has_ended_asks_nothing_and_excuses_nothing(tmp_path):
    cfg = settings(tmp_path, [a_vault()], poke_url="https://ntfy.example/topic")
    service = servicemod.Service(cfg, opener=Server(Stream([OPEN, message("m1")])),
                                 clock=lambda: 1000, peek=never_asked, run_sync=fake_sync(["synced"]))
    service.pass_all("sweep", threading.Event())
    assert service.vaults["research-de"]["missed"] == 1 and service.poke.pokes == 0


def test_a_pass_by_hand_does_not_wait_for_a_message(tmp_path):
    service = with_a_stream(tmp_path, Server(Stream([OPEN, message("m1")])), ["synced"])
    service.pass_all("sweep")                          # no loop behind it: nothing to wait with
    assert service.vaults["research-de"]["missed"] == 1 and service.poke.pokes == 0


def test_a_message_the_look_took_gets_a_pass_of_its_own(tmp_path, monkeypatch):
    stop, ran = threading.Event(), []
    verdicts = {1: "idle", 2: "synced", 3: "idle"}
    service = servicemod.Service(settings(tmp_path, [a_vault()], sweep_seconds=60), peek=MOVED,
                                 run_sync=recorded_sync(ran, lambda v, t, n: verdicts[n]))

    def took_one(stopping):
        service._owed = True
        return True

    def wait(seconds, stopping):
        if ran[-1][1] != "start":
            stop.set()
        return False

    monkeypatch.setattr(service, "_message_on_its_way", took_one)
    monkeypatch.setattr(service, "_wait", wait)
    service.run(stop)
    assert [trigger for _, trigger in ran] == ["start", "sweep", "poke"] and not service._owed
    assert service.vaults["research-de"]["late"] == 1


def test_asking_both_sides_where_they_stand_fetches_nothing(world):
    assert syncmod.heads(world.repo, world.vault) == (world.head(world.source_bare),
                                                      world.head(world.twin_bare))
    assert world.repo.resolve(syncmod.SRC_REF) is None         # asked, not fetched
    world.vault.twin.url = f"file://{world.tmp}/nowhere.git"
    with pytest.raises(GitError):                              # no answer is not "nothing moved"
        syncmod.heads(world.repo, world.vault)


def test_the_hourly_look_on_real_repos_counts_the_push_nobody_announced_and_no_other(world):
    raw = {"state_dir": str(world.tmp / "state"),
           "identity": {"name": "silverbullet-sync", "email": "silverbullet-sync@manamesh.org"},
           "vaults": [{"name": "research-de",
                       "source": {"url": world.vault.source.url, "subdir": "vault"},
                       "twin": {"url": world.vault.twin.url}}]}
    service = servicemod.Service(configmod.parse(raw))
    seen = service.vaults["research-de"]
    service.pass_all("start")                          # the fill
    service.pass_all("sweep")                          # nothing moved since: nothing to count
    assert seen["missed"] == 0 and seen["late"] == 0
    world.tw.write({"notes/typed.md": "typed in SilverBullet\n"})
    service.pass_all("sweep")                          # a side moved, and there is no stream
    assert seen["missed"] == 1 and world.equal()
    # where the look left both sides is where they stand, its own push to the source included
    assert service._left["research-de"] == (world.head(world.source_bare),
                                            world.head(world.twin_bare))
    service.pass_all("sweep")                          # the look's own push is where it left it
    assert seen["missed"] == 1 and seen["late"] == 0


def test_an_idle_pass_leaves_no_record_and_a_pass_that_did_something_leaves_one(tmp_path):
    service = servicemod.Service(settings(tmp_path, [a_vault()]),
                                 run_sync=fake_sync(["idle", "synced", "failed"]))
    records = tmp_path / "state" / "records" / "research-de.jsonl"
    service.pass_all("poke")
    assert not records.exists()
    service.pass_all("poke")
    service.pass_all("poke")
    lines = [json.loads(line) for line in records.read_text().splitlines()]
    assert [line["verdict"] for line in lines] == ["synced", "failed"]


def test_the_status_file_is_the_loops_sign_of_life(tmp_path):
    now = [10_000]
    service = servicemod.Service(settings(tmp_path, [a_vault()]), clock=lambda: now[0],
                                 run_sync=fake_sync(["idle"]))
    state = str(tmp_path / "state")
    assert servicemod.health(state, clock=lambda: now[0])[0] is False   # nothing stamped yet
    service.pass_all("start")
    status = json.loads((tmp_path / "state" / "status.json").read_text())
    assert status["schema"] == servicemod.STATUS_SCHEMA and status["updated"] == 10_000
    assert status["vaults"]["research-de"]["verdict"] == "idle" and status["poke"] is None
    alive, why = servicemod.health(state, clock=lambda: now[0] + 60)
    assert alive and "60s" in why
    alive, why = servicemod.health(state, clock=lambda: now[0] + servicemod.HEALTH_MAX_AGE + 1)
    assert not alive and "last moved" in why


def test_a_status_that_cannot_be_read_is_not_alive(tmp_path):
    alive, why = servicemod.health(str(tmp_path / "missing"))
    assert not alive and "unread" in why
    (tmp_path / "status.json").write_text('{"schema": "something/else", "updated": 0}')
    alive, why = servicemod.health(str(tmp_path), clock=lambda: 1)
    assert not alive and "schema" in why


# ---- the verdict ---------------------------------------------------------------------------------

NOW = servicemod._epoch("2026-10-04T12:00:00Z")


def ago(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - seconds))


def a_status(tmp_path, vault=None, **top):
    status = {"schema": servicemod.STATUS_SCHEMA, "updated": NOW, "started": ago(9000),
              "poke": None, "sweep": {"every": 3600, "last": ago(60)},
              "vaults": {"research-de": {
                  "missed": 0, "last_missed": None, "late": 0, "failing_since": None,
                  "failing_passes": 0, "verdict": "idle", "reason": "", "held": {}, "refused": {},
                  **(vault or {})}}}
    status.update(top)
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status))
    return str(path)


@pytest.mark.parametrize("vault,at,found", [
    ({}, 0, []),
    # a clash waiting in the SilverBullet page is nobody's fault
    ({"held": {"index.md": ago(7200)}}, 0, []),
    ({"refused": {"laws/a.pdf": "why", "laws/b.pdf": "why"}}, 0, ["research-de:turned-away-2"]),
    ({"verdict": "refused", "reason": "the twin's branch was rewritten"}, 0,
     ["research-de:pass-refused"]),
    # GitLab away for a press: failing, and not yet anyone's to look at
    ({"verdict": "failed", "failing_since": ago(servicemod.FAILING_MAX), "failing_passes": 4}, 0, []),
    ({"verdict": "failed", "failing_since": ago(servicemod.FAILING_MAX + 61), "failing_passes": 5},
     0, ["research-de:failing-21m"]),
    ({"verdict": "deferred", "failing_since": ago(3000), "failing_passes": 7}, 0,
     ["research-de:failing-50m"]),
    # red through the next hourly look, so a hook that stays broken never clears between two
    ({"missed": 1, "last_missed": ago(60)}, 0, ["research-de:push-unheard"]),
    ({"missed": 1, "last_missed": ago(7199)}, 0, ["research-de:push-unheard"]),
    ({"missed": 1, "last_missed": ago(7200)}, 0, []),
    ({}, servicemod.HEALTH_MAX_AGE, []),
    ({}, servicemod.HEALTH_MAX_AGE + 1, ["loop-stalled-20m"]),
    ({"refused": {"x.md": "why"}, "missed": 2, "last_missed": ago(10)}, 4000,
     ["loop-stalled-66m", "research-de:turned-away-1", "research-de:push-unheard"]),
])
def test_the_verdict_names_what_a_person_should_look_at(tmp_path, vault, at, found):
    said = servicemod.verdict(a_status(tmp_path, vault), clock=lambda: NOW + at)
    assert said == found
    assert ".pdf" not in ",".join(said) and "rewritten" not in ",".join(said)   # no name, no words


@pytest.mark.parametrize("route,found", [
    (None, []),                                   # the wait is switched off, or an older loop wrote this
    ({"ready": True, "awaited_since": None, "why": "", "waited": 1.3}, []),
    # went on without an answer from a host: the passes and the stream have their own red
    ({"ready": True, "awaited_since": None, "why": "no-answer:ntfy.manamesh.org", "waited": 31.5}, []),
    # a start: the interface takes a second or two
    ({"ready": False, "awaited_since": ago(2), "why": "default-route:gitlab.manamesh.org",
      "waited": 2.0}, []),
    ({"ready": False, "awaited_since": ago(servicemod.AWAITED_MAX), "why": "default-route:x",
      "waited": 1200.0}, []),
    ({"ready": False, "awaited_since": ago(servicemod.AWAITED_MAX + 61), "why": "no-route:x",
      "waited": 1261.0}, ["no-interface-21m"]),
    ({"ready": False, "awaited_since": ago(7300), "why": "unresolved:gitlab.manamesh.org",
      "waited": 7300.0}, ["no-interface-121m"]),
])
def test_a_wait_for_the_interface_that_does_not_end_is_a_finding(tmp_path, route, found):
    said = servicemod.verdict(a_status(tmp_path, route=route), clock=lambda: NOW)
    assert said == found
    assert "manamesh.org" not in ",".join(said)             # which host is in the file, not on the row


@pytest.mark.parametrize("route,why", [
    ({"ready": False, "awaited_since": None}, "status-unread-TypeError"),
    ({"ready": False, "awaited_since": "a while"}, "status-unread-ValueError"),
    ({"awaited_since": ago(5000)}, "status-unread-KeyError"),
    ("waiting", "status-unread-TypeError"),
])
def test_a_wait_the_verdict_cannot_read_is_not_passed_over(tmp_path, route, why):
    assert servicemod.verdict(a_status(tmp_path, route=route), clock=lambda: NOW) == [why]


@pytest.mark.parametrize("write,why", [
    (None, "status-unread-FileNotFoundError"),
    ("{ not json", "status-unread-JSONDecodeError"),
    ('{"schema": "something/else", "updated": 0}', "status-schema"),
    ('{"schema": "%s"}' % servicemod.STATUS_SCHEMA, "status-unread-KeyError"),
    ('[1, 2]', "status-unread-AttributeError"),
])
def test_a_status_that_cannot_be_read_is_a_finding_never_an_empty_answer(tmp_path, write, why):
    path = tmp_path / "status.json"
    if write is not None:
        path.write_text(write)
    assert servicemod.verdict(str(path), clock=lambda: NOW) == [why]


@pytest.mark.parametrize("vault,why", [
    ({"failing_since": "yesterday"}, "status-unread-ValueError"),
    ({"last_missed": 5}, "status-unread-TypeError"),
])
def test_a_time_the_verdict_cannot_read_is_not_passed_over(tmp_path, vault, why):
    assert servicemod.verdict(a_status(tmp_path, vault), clock=lambda: NOW) == [why]


def test_the_verdict_reads_what_the_loop_itself_wrote(tmp_path):
    began = servicemod._epoch("2026-10-04T00:00:01Z")      # when fake_sync's passes end
    now = [began]
    service = servicemod.Service(settings(tmp_path, [a_vault()]), clock=lambda: now[0], peek=MOVED,
                                 run_sync=fake_sync(["failed", "failed", "synced", "synced"]))
    path = str(tmp_path / "state" / "status.json")
    service.pass_all("poke")
    assert servicemod.verdict(path, clock=lambda: began + 600) == []
    now[0] = began + servicemod.FAILING_MAX + 50
    service.pass_all("retry")                             # still failing, and the loop is alive
    assert servicemod.verdict(path, clock=lambda: now[0]) == ["research-de:failing-20m"]
    service.pass_all("retry")                             # it went through
    assert servicemod.verdict(path, clock=lambda: now[0]) == []
    service.pass_all("sweep")                             # work nobody announced
    assert servicemod.verdict(path, clock=lambda: now[0]) == ["research-de:push-unheard"]


def test_the_loop_runs_a_pass_at_start_on_a_message_and_at_the_hourly_look(tmp_path, monkeypatch):
    stop = threading.Event()
    passes = []
    service = servicemod.Service(settings(tmp_path, [a_vault()], sweep_seconds=60))
    woke = iter([True, False])

    def wait(seconds, stopping):
        try:
            return next(woke)
        except StopIteration:
            stop.set()
            return False

    monkeypatch.setattr(service, "_wait", wait)
    monkeypatch.setattr(service, "pass_all", lambda trigger, *more, **kw: passes.append(trigger))
    service.run(stop)
    assert passes == ["start", "poke", "sweep"]


def test_with_no_stream_the_loop_still_stamps_while_it_waits(tmp_path, monkeypatch):
    monkeypatch.setattr(servicemod, "IDLE_SLICE", 0.01)
    service = servicemod.Service(settings(tmp_path))
    stamps = []
    monkeypatch.setattr(service, "stamp", lambda force=True: stamps.append(1))
    assert service._wait(0.05, threading.Event()) is False
    assert len(stamps) >= 2


def test_the_service_syncs_a_real_vault_and_says_so_in_its_status(world):
    raw = {"state_dir": str(world.tmp / "state"),
           "identity": {"name": "silverbullet-sync", "email": "silverbullet-sync@manamesh.org"},
           "vaults": [{"name": "research-de",
                       "source": {"url": world.vault.source.url, "subdir": "vault",
                                  "label": "research-de"},
                       "twin": {"url": world.vault.twin.url, "label": "SilverBullet"}}]}
    service = servicemod.Service(configmod.parse(raw))
    record, = service.pass_all("hand")
    assert record.verdict == "synced" and world.equal()
    status = json.loads((world.tmp / "state" / "status.json").read_text())
    assert status["vaults"]["research-de"]["twin"] == world.head(world.twin_bare)
    assert status["vaults"]["research-de"]["last_change"] == record.ended


def test_a_stop_ends_the_loop_at_once_even_while_it_reads_a_silent_stream(tmp_path):
    """docker stops the seat with SIGTERM and kills it ten seconds later. The loop is usually
    inside a blocking read of the stream then — a read Python resumes after a handler returns —
    so the handler has to leave, not only ask."""
    import http.server
    import os
    import signal
    import subprocess
    import sys
    import time

    class Held(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"id":"o1","event":"open"}\n')
            self.wfile.flush()
            time.sleep(60)                               # and then: nothing

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Held)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    driver = (
        "import sys\n"
        "from sbsync import __main__ as cli, config\n"
        f"cfg = config.Config({str(tmp_path / 'state')!r}, 'n', 'e@x', "
        f"poke_url='http://127.0.0.1:{server.server_address[1]}/topic')\n"
        "sys.exit(cli.cmd_run(cfg))\n")
    worker = subprocess.Popen([sys.executable, "-c", driver], env=dict(os.environ),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        status = tmp_path / "state" / "status.json"
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if status.exists() and json.loads(status.read_text())["poke"]["connected"]:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("the loop never connected: " + worker.stderr.read().decode()
                                 if worker.poll() is not None else "the loop never connected")
        worker.send_signal(signal.SIGTERM)
        assert worker.wait(timeout=5) == 0
    finally:
        worker.kill()
        server.shutdown()


# ---- the settings --------------------------------------------------------------------------------

GOOD = {"state_dir": "/data",
        "identity": {"name": "silverbullet-sync", "email": "silverbullet-sync@manamesh.org"},
        "poke_url": "https://ntfy.manamesh.org/silverbullet-sync",
        "credential": {"origin": "https://gitlab.manamesh.org", "token_env": "TOKEN"},
        "vaults": [{"name": "research-de",
                    "source": {"url": "https://gitlab.manamesh.org/campaigns/research-de.git",
                               "subdir": "vault", "label": "research-de"},
                    "twin": {"url": "https://gitlab.manamesh.org/campaigns/research-de-sb.git",
                             "label": "SilverBullet"}}]}


def changed(path, value):
    raw = json.loads(json.dumps(GOOD))
    node = raw
    *parents, last = path
    for key in parents:
        node = node[key]
    if value is None:
        node.pop(last)
    else:
        node[last] = value
    return raw


def test_good_settings_are_read():
    cfg = configmod.parse(GOOD)
    vault, = cfg.vaults
    assert vault.source.subdir == "vault" and vault.twin.subdir == ""
    assert vault.twin_only == ["Library", "CONFIG.md", ".gitattributes"]


@pytest.mark.parametrize("path,value,words", [
    (["vaults", 0, "twin_olny"], ["Library"], "unknown key(s) twin_olny"),
    (["vaults", 0, "source", "url"], "https://example.org/x.git", "not under the credential"),
    (["vaults", 0, "twin", "subdir"], "vault", "takes no subdir"),
    (["vaults", 0, "twin", "url"], "https://gitlab.manamesh.org/campaigns/research-de.git",
     "the same repository"),
    (["vaults", 0, "name"], "Research DE", "lower-case"),
    (["vaults", 0, "twin_only"], ["Library/sub"], "top-level names only"),
    (["vaults", 0, "source", "subdir"], "../elsewhere", "inside the repository"),
    (["identity"], None, "missing key(s) identity"),
    (["sweep_seconds"], 5, "at least 60"),
    (["poke_url"], "http://ntfy.manamesh.org/x", "https://"),
    (["credential", "origin"], "http://gitlab.manamesh.org", "https://"),
    (["extra"], 1, "unknown key(s) extra"),
    (["wait_for_interface"], "false", "true or false"),
    (["wait_for_interface"], 1, "true or false"),
    (["off_the_internet"], "1.1.1.1:443", "a list of address:port"),
    (["off_the_internet"], ["one.one.one.one:443"], "not an IPv4 address"),
    (["off_the_internet"], ["100.94.197.53:443"], "not a public address"),
])
def test_settings_that_are_off_are_refused_by_name(path, value, words):
    with pytest.raises(configmod.ConfigError) as refused:
        configmod.parse(changed(path, value))
    assert words in str(refused.value)


def test_a_vault_named_twice_is_refused():
    raw = changed(["vaults"], GOOD["vaults"] * 2)
    with pytest.raises(configmod.ConfigError, match="used twice"):
        configmod.parse(raw)


def test_the_settings_the_box_runs_with_are_read_by_this_loader():
    """The gate hands this test the file msa2's pod mounts; a workstation run skips it."""
    import os
    shipped = os.environ.get("SILVERBULLET_SYNC_SHIPPED_CONFIG")
    if not shipped:
        pytest.skip("no shipped settings given (the gate gives them)")
    cfg = configmod.load(shipped)
    assert cfg.name == "silverbullet-sync" and cfg.poke_url.startswith("https://ntfy.manamesh.org/")
    assert cfg.credential["origin"] == "https://gitlab.manamesh.org"
    # the pod's loop asks nothing before its pod has a way of its own to both hosts: without the
    # switch its first request leaves by the pod's street, where msa2 drops it, and a start costs
    # minutes (route.py). A settings file that loses the line fails here, before it lands.
    assert cfg.wait_for_interface is True
    assert routemod.targets(cfg) == [("gitlab.manamesh.org", 443), ("ntfy.manamesh.org", 443)]


# ---- the credential ------------------------------------------------------------------------------

def test_git_gets_the_token_from_the_environment_for_its_origin_and_for_no_other(tmp_path,
                                                                               monkeypatch):
    monkeypatch.setenv("SBSYNC_TEST_TOKEN", "glpat-not-a-real-one")
    (tmp_path / "home").mkdir()
    repo = Repo(str(tmp_path / "probe.git"), name="silverbullet-sync", email="s@example.org",
                home=str(tmp_path / "home"),
                credential={"origin": "https://gitlab.example.org", "token_env": "SBSYNC_TEST_TOKEN"})
    repo.init()
    ask = b"protocol=https\nhost=gitlab.example.org\npath=campaigns/x.git\n\n"
    answer = repo.run("credential", "fill", input=ask).stdout.decode()
    assert "username=oauth2" in answer and "password=glpat-not-a-real-one" in answer
    # another host gets nothing: git has no helper for it and may not prompt
    with pytest.raises(GitError):
        repo.run("credential", "fill", input=b"protocol=https\nhost=elsewhere.example.org\n\n")
    # the token is in exactly one place: its own variable
    holders = [k for k, v in repo.env.items() if "glpat-not-a-real-one" in v]
    assert holders == ["SBSYNC_TEST_TOKEN"]


def test_git_gives_up_on_a_connection_that_is_there_and_carries_nothing(tmp_path, monkeypatch):
    """What a pass meets in the pod's first minute: its connection to GitLab stays established
    and is answered by nobody. git gives it up itself, long before the worker's own bound."""
    import socket

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    held = []

    def take_the_request_and_say_nothing():
        conn, _ = listener.accept()
        held.append(conn)
        conn.recv(4096)

    threading.Thread(target=take_the_request_and_say_nothing, daemon=True).start()
    monkeypatch.setattr(gitmod, "STALL_SECONDS", 2)
    (tmp_path / "home").mkdir()
    repo = Repo(str(tmp_path / "probe.git"), name="silverbullet-sync", email="s@example.org",
                home=str(tmp_path / "home"))
    repo.init()
    began = time.monotonic()
    try:
        with pytest.raises(GitError) as gave_up:
            repo.run("ls-remote", f"http://127.0.0.1:{listener.getsockname()[1]}/vault.git",
                     timeout=30)
    finally:
        listener.close()
        for conn in held:
            conn.close()
    assert time.monotonic() - began < 20
    assert "timed out after" not in str(gave_up.value)      # git's own word, not the worker's kill
    assert "too slow" in str(gave_up.value).lower()


# ---- the command ---------------------------------------------------------------------------------

def write_settings(tmp_path, raw):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(raw))
    return str(path)


def test_health_answers_from_the_status_file(tmp_path, capsys):
    raw = {"state_dir": str(tmp_path / "state"), "identity": {"name": "n", "email": "e@x"}}
    path = write_settings(tmp_path, raw)
    assert cli.main(["--config", path, "health"]) == 1
    assert "unread" in capsys.readouterr().out
    servicemod.Service(configmod.parse(raw)).stamp()
    assert cli.main(["--config", path, "health"]) == 0
    assert "alive" in capsys.readouterr().out


def test_verdict_prints_its_findings_or_nothing_and_needs_no_settings_for_a_file(tmp_path, capsys):
    turned_away = a_status(tmp_path, {"refused": {"a.pdf": "why"}}, updated=int(time.time()))
    assert cli.main(["--config", str(tmp_path / "no-such-settings.json"), "verdict",
                     turned_away]) == 0
    assert capsys.readouterr().out == "research-de:turned-away-1\n"
    assert cli.main(["verdict", a_status(tmp_path, updated=int(time.time()))]) == 0
    assert capsys.readouterr().out == "\n"                 # nothing to look at: an empty line
    assert cli.main(["verdict", str(tmp_path / "missing.json")]) == 0
    assert capsys.readouterr().out == "status-unread-FileNotFoundError\n"


def test_verdict_without_a_file_reads_the_state_folder_of_the_settings(tmp_path, capsys):
    raw = {"state_dir": str(tmp_path / "state"), "identity": {"name": "n", "email": "e@x"}}
    path = write_settings(tmp_path, raw)
    assert cli.main(["--config", path, "verdict"]) == 0
    assert capsys.readouterr().out == "status-unread-FileNotFoundError\n"
    servicemod.Service(configmod.parse(raw)).stamp()
    assert cli.main(["--config", path, "verdict"]) == 0
    assert capsys.readouterr().out == "\n"


def test_refused_settings_end_the_command_with_2(tmp_path, capsys):
    path = write_settings(tmp_path, {"state_dir": "/data"})
    with pytest.raises(SystemExit) as left:
        cli.main(["--config", path, "config"])
    assert left.value.code == 2 and "settings refused" in capsys.readouterr().err


def test_check_asks_each_repo_and_says_which_did_not_answer(world, capsys):
    raw = {"state_dir": str(world.tmp / "state"), "identity": {"name": "n", "email": "e@x"}}
    path = write_settings(world.tmp, raw)
    assert cli.main(["--config", path, "check", world.vault.source.url]) == 0
    assert "ok    " + world.vault.source.url in capsys.readouterr().out
    assert cli.main(["--config", path, "check", world.vault.source.url,
                     f"file://{world.tmp}/nowhere.git"]) == 1
    out = capsys.readouterr().out
    assert "FAIL  file://" in out and "ok    " in out


def test_once_runs_a_pass_and_its_exit_code_says_whether_all_is_clean(world, capsys):
    raw = {"state_dir": str(world.tmp / "state"), "identity": {"name": "silverbullet-sync",
                                                              "email": "s@manamesh.org"},
           "vaults": [{"name": "research-de",
                       "source": {"url": world.vault.source.url, "subdir": "vault"},
                       "twin": {"url": world.vault.twin.url}}]}
    path = write_settings(world.tmp, raw)
    assert cli.main(["--config", path, "once"]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["verdict"] == "synced"
    world.src.write({"vault/Library/mine.md": "cannot cross\n"})
    assert cli.main(["--config", path, "once"]) == 1          # a file was turned away
