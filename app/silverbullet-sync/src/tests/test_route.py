"""The wait before the first request (route.py): what it asks the kernel, that it dials nothing
while a host still goes by the default route, and what the loop writes down while it waits."""
from __future__ import annotations

import json
import socket
import threading

import pytest

from sbsync import config as configmod
from sbsync import route as routemod
from sbsync import service as servicemod
from sbsync.route import Look
from sbsync.sync import Record

GITLAB, NTFY = ("gitlab.manamesh.org", 443), ("ntfy.manamesh.org", 443)
ADDRESS = {"gitlab.manamesh.org": "100.94.197.53", "ntfy.manamesh.org": "100.94.40.26"}
STREET, OWN = "172.16.16.2", "100.94.47.160"       # the pod's bridge address, and its mesh one


def settings(tmp_path, **extra):
    raw = {"state_dir": str(tmp_path / "state"),
           "identity": {"name": "silverbullet-sync", "email": "silverbullet-sync@manamesh.org"},
           "vaults": [{"name": "research-de",
                       "source": {"url": "https://gitlab.manamesh.org/campaigns/research-de.git",
                                  "subdir": "vault"},
                       "twin": {"url": "https://gitlab.manamesh.org/campaigns/research-de-sb.git"}}],
           "poke_url": "https://ntfy.manamesh.org/silverbullet-sync", **extra}
    return configmod.parse(raw)


# ---- which hosts ---------------------------------------------------------------------------------

def test_the_hosts_are_every_https_address_of_the_settings_once_each(tmp_path):
    assert routemod.targets(settings(tmp_path)) == [GITLAB, NTFY]


def test_a_repo_on_a_path_is_no_host_and_a_port_of_its_own_is_kept(tmp_path):
    raw = {"state_dir": str(tmp_path), "identity": {"name": "n", "email": "e"},
           "vaults": [{"name": "v", "source": {"url": "file:///nowhere/v.git"},
                       "twin": {"url": "/nowhere/v-sb.git"}}]}
    assert routemod.targets(configmod.parse(raw)) == []
    raw["poke_url"] = "https://ntfy.example:8443/topic"
    assert routemod.targets(configmod.parse(raw)) == [("ntfy.example", 8443)]


# ---- one look ------------------------------------------------------------------------------------

class Kernel:
    """Stand-ins for the three things a look asks: a name's address, the source the kernel would
    send from, and whether a host accepts a connection — which is the only one that sends."""

    def __init__(self, sources, resolves=ADDRESS, accepts=()):
        self.sources = {routemod.ELSEWHERE: STREET, **sources}
        self.resolves, self.accepts = resolves, set(accepts)
        self.dialled: list[str] = []

    def look(self, hosts=(GITLAB, NTFY)) -> Look:
        return routemod.look(list(hosts), resolve=lambda host, port: self.resolves.get(host),
                             source_for=lambda address, port=443: self.sources.get(address),
                             answers=self._answers)

    def _answers(self, address, port):
        self.dialled.append(address)
        return address in self.accepts


BOTH = set(ADDRESS.values())


def test_nothing_is_dialled_while_a_host_still_goes_by_the_default_route():
    # the pod's first second: no interface of its own, every request would leave by the street
    kernel = Kernel({a: STREET for a in BOTH}, accepts=BOTH)
    assert kernel.look() == Look(False, False, "default-route:gitlab.manamesh.org")
    assert kernel.dialled == []


def test_one_host_on_the_default_route_keeps_the_other_from_being_asked_too():
    kernel = Kernel({ADDRESS["gitlab.manamesh.org"]: OWN, ADDRESS["ntfy.manamesh.org"]: STREET},
                    accepts=BOTH)
    assert kernel.look() == Look(False, False, "default-route:ntfy.manamesh.org")
    assert kernel.dialled == []


def test_a_name_that_does_not_resolve_is_waited_for_and_nothing_is_dialled():
    kernel = Kernel({a: OWN for a in BOTH}, resolves={"gitlab.manamesh.org": "100.94.197.53"},
                    accepts=BOTH)
    assert kernel.look() == Look(False, False, "unresolved:ntfy.manamesh.org")
    assert kernel.dialled == []


def test_no_route_at_all_is_not_a_route_of_its_own():
    # a seat left behind in a namespace whose sidecar was restarted: loopback and nothing else
    kernel = Kernel({routemod.ELSEWHERE: None}, accepts=BOTH)
    assert kernel.look() == Look(False, False, "no-route:gitlab.manamesh.org")
    assert kernel.dialled == []


def test_a_pod_with_no_default_route_and_a_route_to_its_hosts_has_a_way_of_its_own():
    kernel = Kernel({routemod.ELSEWHERE: None, **{a: OWN for a in BOTH}}, accepts=BOTH)
    assert kernel.look() == Look(True, True, "")


def test_every_host_on_a_route_of_its_own_is_asked_and_the_one_that_does_not_accept_is_named():
    # the agent has its interface and not yet its peers: the first request is refused at once
    kernel = Kernel({a: OWN for a in BOTH}, accepts={ADDRESS["gitlab.manamesh.org"]})
    assert kernel.look() == Look(True, False, "no-answer:ntfy.manamesh.org")
    assert kernel.dialled == [ADDRESS["gitlab.manamesh.org"], ADDRESS["ntfy.manamesh.org"]]
    kernel.accepts, kernel.dialled = BOTH, []
    assert kernel.look() == Look(True, True, "")


# ---- the wait ------------------------------------------------------------------------------------

class Time:
    """A clock that moves only when the wait sleeps, and a stop that records each sleep."""

    def __init__(self, stop_after=None):
        self.now, self.slept, self.stop_after = 0.0, [], stop_after

    def clock(self):
        return self.now

    def wait(self, seconds):
        self.slept.append(seconds)
        self.now += seconds
        return self.stop_after is not None and len(self.slept) >= self.stop_after


def looks(*seen):
    queue = list(seen)
    return lambda hosts: queue.pop(0) if len(queue) > 1 else queue[0]


NOT_YET = Look(False, False, "default-route:gitlab.manamesh.org")
NO_PEERS = Look(True, False, "no-answer:gitlab.manamesh.org")
THERE = Look(True, True, "")


def test_the_wait_ends_when_every_host_answers_through_the_pods_own_interface():
    time, told = Time(), []
    result = routemod.wait([GITLAB], time, on_look=lambda seen, waited: told.append(seen.why),
                           look_once=looks(NOT_YET, NOT_YET, NO_PEERS, THERE), clock=time.clock)
    assert result == (True, 3 * routemod.TICK, "")
    assert told == [NOT_YET.why, NOT_YET.why, NO_PEERS.why]      # every look that did not end it


def test_a_host_that_never_accepts_holds_the_first_pass_for_half_a_minute_and_no_longer():
    # GitLab away at a press, ntfy down: the passes and the stream have their own retries
    time = Time(stop_after=500)                # far past the half minute: a wait still on then
    go_on, waited, why = routemod.wait([GITLAB], time, look_once=looks(NOT_YET, NO_PEERS),
                                       clock=time.clock)                  # is one that never ends
    assert go_on and why == NO_PEERS.why
    assert routemod.ANSWER_WAIT <= waited - routemod.TICK <= routemod.ANSWER_WAIT + routemod.SLOW_TICK


def test_without_a_route_of_its_own_the_wait_does_not_end_by_itself():
    time = Time(stop_after=2000)
    go_on, waited, why = routemod.wait([GITLAB], time, look_once=looks(NOT_YET), clock=time.clock)
    assert (go_on, why) == (False, NOT_YET.why)
    assert waited > 3600                                          # an hour in, still not dialling


def test_an_interface_that_goes_again_starts_the_half_minute_anew():
    time = Time()

    def flapping(hosts):          # twenty seconds with the interface, then one look without, on and on
        return NOT_YET if time.now < 1 or 20 <= time.now % 22 < 22 else NO_PEERS

    time.stop_after = 400
    go_on, waited, why = routemod.wait([GITLAB], time, look_once=flapping, clock=time.clock)
    assert go_on is False and waited > 300    # never thirty seconds in one piece: it went on waiting


def test_it_looks_four_times_a_second_at_first_and_every_two_seconds_after_ten():
    time = Time(stop_after=50)
    routemod.wait([GITLAB], time, look_once=looks(NOT_YET), clock=time.clock)
    quick = int(routemod.QUICK_FOR / routemod.TICK)
    assert time.slept[:quick] == [routemod.TICK] * quick
    assert set(time.slept[quick:]) == {routemod.SLOW_TICK}


# ---- the kernel itself, no stand-ins -------------------------------------------------------------

@pytest.fixture
def listener():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(4)
    yield server.getsockname()[1]
    server.close()


def test_the_kernel_names_the_address_it_would_send_from_and_sends_nothing(listener):
    assert routemod.source_for("127.0.0.1", listener) == "127.0.0.1"
    # the default route's source is some other address, or none at all in a sandbox with no network
    assert routemod.source_for(routemod.ELSEWHERE) != "127.0.0.1"
    assert routemod.resolve("127.0.0.1", listener) == "127.0.0.1"
    assert routemod.resolve("no-such-host.invalid", 443) is None


def test_a_real_look_asks_a_host_with_a_source_of_its_own_and_names_one_that_does_not_accept(listener):
    assert routemod.look([("127.0.0.1", listener)]) == Look(True, True, "")
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    port = closed.getsockname()[1]             # bound and not listening: refused at once
    assert routemod.look([("127.0.0.1", port)]) == Look(True, False, "no-answer:127.0.0.1")
    closed.close()


def test_a_real_look_dials_nothing_for_a_host_the_default_route_would_carry(listener, monkeypatch):
    def dialled(*args, **kwargs):
        raise AssertionError("a host without a route of its own was dialled")

    monkeypatch.setattr(socket, "create_connection", dialled)
    seen = routemod.look([("127.0.0.1", listener), (routemod.ELSEWHERE, 443)])
    # by the default route on a machine that has one, by no route at all in the gate's sandbox
    assert seen.own is False and seen.why in (f"default-route:{routemod.ELSEWHERE}",
                                              f"no-route:{routemod.ELSEWHERE}")


# ---- the loop ------------------------------------------------------------------------------------

def passes(ran):
    def run(repo, vault, trigger):
        ran.append(trigger)
        record = Record(vault.name, trigger, "2026-10-05T00:00:00Z", ended="2026-10-05T00:00:01Z")
        record.verdict = "idle"
        return record
    return run


def stop_at_the_first_wait(service, stop, monkeypatch):
    def wait(seconds, stopping):
        stop.set()
        return False
    monkeypatch.setattr(service, "_wait", wait)


def test_the_loop_asks_nothing_before_the_wait_is_over(tmp_path, monkeypatch):
    stop, order = threading.Event(), []

    def await_route(hosts, stopping, on_look):
        order.append(("wait", tuple(hosts)))
        return True, 1.3, ""

    service = servicemod.Service(settings(tmp_path, wait_for_interface=True), opener=lambda *a, **k: None,
                                 run_sync=passes(order), await_route=await_route)
    stop_at_the_first_wait(service, stop, monkeypatch)
    service.run(stop)
    assert order == [("wait", (GITLAB, NTFY)), "start"]
    status = json.loads((tmp_path / "state" / "status.json").read_text())
    assert status["route"] == {"ready": True, "awaited_since": None, "why": "", "waited": 1.3}
    assert servicemod.verdict(service.status_path) == []


def test_while_it_waits_the_status_says_since_when_and_for_what(tmp_path, monkeypatch):
    stop, seen_on_disk = threading.Event(), []

    def await_route(hosts, stopping, on_look):
        on_look(NOT_YET, 0.0)
        on_look(NOT_YET, 0.25)
        seen_on_disk.append(json.loads((tmp_path / "state" / "status.json").read_text())["route"])
        return True, 0.5, NO_PEERS.why            # went on although a host did not accept

    service = servicemod.Service(settings(tmp_path, wait_for_interface=True), opener=lambda *a, **k: None,
                                 run_sync=passes([]), await_route=await_route)
    stop_at_the_first_wait(service, stop, monkeypatch)
    service.run(stop)
    waiting = seen_on_disk[0]
    assert waiting["ready"] is False and waiting["why"] == NOT_YET.why
    assert servicemod._epoch(waiting["awaited_since"]) > 0
    after = json.loads((tmp_path / "state" / "status.json").read_text())["route"]
    assert after == {"ready": True, "awaited_since": None, "why": NO_PEERS.why, "waited": 0.5}


def test_a_wait_that_the_stop_ends_runs_no_pass(tmp_path, monkeypatch):
    ran = []
    service = servicemod.Service(settings(tmp_path, wait_for_interface=True), opener=lambda *a, **k: None,
                                 run_sync=passes(ran),
                                 await_route=lambda hosts, stopping, on_look: (False, 4.0, NOT_YET.why))

    def went_on(seconds, stopping):           # named here, where a loop that went on would hang
        raise AssertionError("the loop went on after a wait the stop had ended")

    monkeypatch.setattr(service, "_wait", went_on)
    service.run(threading.Event())
    assert ran == []


@pytest.mark.parametrize("extra", [{}, {"wait_for_interface": False}])
def test_without_the_setting_the_loop_waits_for_nothing(tmp_path, monkeypatch, extra):
    stop, ran = threading.Event(), []

    def await_route(*args, **kwargs):
        raise AssertionError("the wait is switched off")

    service = servicemod.Service(settings(tmp_path, **extra), opener=lambda *a, **k: None,
                                 run_sync=passes(ran), await_route=await_route)
    stop_at_the_first_wait(service, stop, monkeypatch)
    service.run(stop)
    assert ran == ["start"]
    assert json.loads((tmp_path / "state" / "status.json").read_text())["route"] is None


def test_with_no_host_in_the_settings_there_is_nothing_to_wait_for(tmp_path, monkeypatch):
    raw = {"state_dir": str(tmp_path / "state"), "identity": {"name": "n", "email": "e"},
           "wait_for_interface": True,
           "vaults": [{"name": "v", "source": {"url": "file:///nowhere/v.git"},
                       "twin": {"url": "file:///nowhere/v-sb.git"}}]}

    def await_route(*args, **kwargs):
        raise AssertionError("no host was named")

    stop, ran = threading.Event(), []
    service = servicemod.Service(configmod.parse(raw), run_sync=passes(ran), await_route=await_route)
    stop_at_the_first_wait(service, stop, monkeypatch)
    service.run(stop)
    assert ran == ["start"]


def test_the_loop_waits_through_the_real_wait_and_keeps_stamping(tmp_path, monkeypatch):
    """The loop and route.wait together, with only the kernel stood in for: two looks without an
    interface, then one with — and the status file rewritten at the first of them."""
    stop, ran = threading.Event(), []
    seen = [NOT_YET, NOT_YET, THERE]
    monkeypatch.setattr(routemod, "look", lambda hosts: seen.pop(0))
    monkeypatch.setattr(routemod, "TICK", 0.01)
    service = servicemod.Service(settings(tmp_path, wait_for_interface=True), opener=lambda *a, **k: None,
                                 run_sync=passes(ran))
    stop_at_the_first_wait(service, stop, monkeypatch)
    service.run(stop)
    assert ran == ["start"] and seen == []
    assert json.loads((tmp_path / "state" / "status.json").read_text())["route"]["ready"] is True
