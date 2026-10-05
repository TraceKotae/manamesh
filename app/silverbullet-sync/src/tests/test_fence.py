"""The worker's fence, from the three sides the worker's package sees it: the asking of a public
address before every pass (fence.py, service.py), the reading of the rules in a listing msa2's
reporter took (`rules_verdict`), and the pod as it is declared — the files that must agree for
the rules to mean anything. What the rules do to a packet is ../../fence-rig.sh's to show."""
from __future__ import annotations

import ipaddress
import json
import os
import threading

import pytest
import yaml

from sbsync import __main__ as cli
from sbsync import config as configmod
from sbsync import fence as fencemod
from sbsync import route as routemod
from sbsync import service as servicemod
from sbsync.sync import Record

OUTSIDE = [("1.1.1.1", 443), ("9.9.9.9", 443)]


def settings(tmp_path, **extra):
    raw = {"state_dir": str(tmp_path / "state"),
           "identity": {"name": "silverbullet-sync", "email": "silverbullet-sync@manamesh.org"},
           "vaults": [{"name": "research-de", "source": {"url": "file:///nowhere/p.git", "subdir": "vault"},
                       "twin": {"url": "file:///nowhere/p-sb.git"}},
                      {"name": "second", "source": {"url": "file:///nowhere/s.git"},
                       "twin": {"url": "file:///nowhere/s-sb.git"}}],
           "off_the_internet": ["1.1.1.1:443", "9.9.9.9:443"], **extra}
    return configmod.parse(raw)


# ---- the addresses that are asked ----------------------------------------------------------------

def test_the_addresses_are_read_as_address_and_port():
    assert fencemod.parse(["1.1.1.1:443", "9.9.9.9:853"]) == [("1.1.1.1", 443), ("9.9.9.9", 853)]
    assert fencemod.parse([]) == []


@pytest.mark.parametrize("raw,words", [
    ("1.1.1.1:443", "a list of address:port"),
    ([("1.1.1.1", 443)], "a list of address:port"),
    (["one.one.one.one:443"], "not an IPv4 address"),      # the seat has no resolver
    (["1.1.1.1"], "not an IPv4 address"),
    (["1.1.1.1:https"], "not an IPv4 address"),
    (["1.1.1.1:0"], "not an IPv4 address"),
    (["[2606:4700:4700::1111]:443"], "not an IPv4 address"),
    # an address a FENCED seat may reach would stop the sync for nothing
    (["100.94.197.53:443"], "not a public address"),       # the mesh
    (["172.16.16.1:443"], "not a public address"),         # docker's bridge
    (["127.0.0.1:443"], "not a public address"),
    (["192.0.2.1:443"], "not a public address"),           # routed nowhere: it would never answer
])
def test_an_address_that_cannot_show_an_open_seat_is_refused(raw, words):
    with pytest.raises(ValueError, match=words):
        fencemod.parse(raw)


def test_every_address_is_asked_and_the_first_that_accepts_is_named():
    asked = []

    def accepts(address, port):
        asked.append(address)
        return address == "9.9.9.9"

    assert fencemod.answered(OUTSIDE, ask=accepts) == "9.9.9.9:443"
    assert asked == ["1.1.1.1", "9.9.9.9"]                 # one that is away does not hide the other
    assert fencemod.answered(OUTSIDE, ask=lambda address, port: False) is None


def test_a_real_asking_tells_a_listener_from_a_closed_port():
    import socket
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))                          # bound, not listening: refused at once
    try:
        assert fencemod.accepts("127.0.0.1", server.getsockname()[1]) is True
        assert fencemod.accepts("127.0.0.1", closed.getsockname()[1]) is False
    finally:
        server.close()
        closed.close()


# ---- the loop: no pass while a public address answers --------------------------------------------

def passes(ran):
    def run(repo, vault, trigger):
        ran.append((vault.name, trigger))
        record = Record(vault.name, trigger, "2026-10-05T00:00:00Z", ended="2026-10-05T00:00:01Z")
        record.src_after, record.twin_after = "s1", "t1"
        record.verdict = "idle"
        return record
    return run


def outside(*answers):
    """Stand-in for the asking: one answer per asking, the last one for ever after."""
    queue, asked = list(answers), []

    def ask(addresses):
        asked.append(list(addresses))
        return queue.pop(0) if len(queue) > 1 else queue[0]
    ask.asked = asked
    return ask


def status_of(tmp_path):
    return json.loads((tmp_path / "state" / "status.json").read_text())


def test_no_pass_is_made_while_a_public_address_answers_the_seat(tmp_path):
    ran, ask = [], outside("1.1.1.1:443")
    service = servicemod.Service(settings(tmp_path), run_sync=passes(ran), ask_outside=ask)
    assert service.pass_all("poke") == []
    assert ran == []                                        # no repository was asked, no git was run
    assert ask.asked == [OUTSIDE]
    fence = status_of(tmp_path)["fence"]
    assert fence["answered"] == "1.1.1.1:443" and fence["open_since"] == fence["asked"]
    assert servicemod.verdict(service.status_path) == ["fence-open"]
    # each vault is owed its pass and gets its turn again in a minute, as after a failed one
    assert set(service._retry) == {"research-de", "second"}


def test_the_passes_go_on_when_no_public_address_answers_any_more(tmp_path, monkeypatch):
    stamps = iter(f"2026-10-05T12:0{n}:00Z" for n in range(10))
    monkeypatch.setattr(servicemod.syncmod, "now_iso", lambda: next(stamps))    # a minute an asking
    ran, ask = [], outside("9.9.9.9:443", "9.9.9.9:443", None)
    service = servicemod.Service(settings(tmp_path), run_sync=passes(ran), ask_outside=ask)
    service.pass_all("poke")
    since = status_of(tmp_path)["fence"]["open_since"]
    service.pass_all("retry", only={"research-de", "second"})
    fence = status_of(tmp_path)["fence"]
    assert ran == [] and fence["open_since"] == since != fence["asked"]         # since the FIRST time
    service.pass_all("retry", only={"research-de", "second"})
    assert ran == [("research-de", "retry"), ("second", "retry")]
    assert status_of(tmp_path)["fence"] == {"asked": status_of(tmp_path)["fence"]["asked"],
                                            "answered": None, "open_since": None}
    assert servicemod.verdict(service.status_path) == [] and service._retry == {}


def test_it_is_asked_before_every_pass_and_never_remembered(tmp_path):
    ran, ask = [], outside(None)
    service = servicemod.Service(settings(tmp_path), run_sync=passes(ran), ask_outside=ask,
                                 peek=lambda repo, vault: ("s1", "t1"))
    for trigger in ("start", "poke", "sweep"):
        service.pass_all(trigger)
    assert len(ask.asked) == 3 and len(ran) == 6


def test_a_refused_retry_of_one_vault_leaves_the_others_turn_alone(tmp_path):
    ask = outside("1.1.1.1:443")
    service = servicemod.Service(settings(tmp_path), run_sync=passes([]), ask_outside=ask)
    service.pass_all("retry", only={"second"})
    assert set(service._retry) == {"second"}


def test_work_found_after_a_refusal_is_not_a_push_nobody_announced(tmp_path):
    # the look that finds the work the refused passes left is no look at a quiet vault
    def run(repo, vault, trigger):
        record = Record(vault.name, trigger, "2026-10-05T00:00:00Z", ended="2026-10-05T00:00:01Z")
        record.verdict, record.to_twin = "synced", ["a.md"]
        return record

    def never(repo, vault):
        raise AssertionError("known to be waiting: the look had nothing to ask the repos for")

    ask = outside("1.1.1.1:443", None)
    service = servicemod.Service(settings(tmp_path), run_sync=run, peek=never, ask_outside=ask)
    service.pass_all("poke")
    service.pass_all("sweep")
    assert all(vault["missed"] == 0 for vault in service.vaults.values())


def test_the_loop_asks_first_of_all_and_again_before_its_first_pass(tmp_path, monkeypatch):
    stop, order = threading.Event(), []

    def ask(addresses):
        order.append("asked")
        return None

    def await_route(hosts, stopping, on_look):
        order.append("waited")
        return True, 0.5, ""

    cfg = settings(tmp_path, wait_for_interface=True, poke_url="https://ntfy.manamesh.org/t")
    service = servicemod.Service(cfg, opener=lambda *a, **k: None, ask_outside=ask,
                                 run_sync=lambda repo, vault, trigger: order.append("pass") or
                                 passes([])(repo, vault, trigger), await_route=await_route)

    def wait(seconds, stopping):
        stop.set()
        return False

    monkeypatch.setattr(service, "_wait", wait)
    service.run(stop)
    assert order == ["asked", "waited", "asked", "pass", "pass"]


def test_a_seat_that_is_open_at_its_start_is_red_before_the_wait_is_over(tmp_path):
    seen = []

    def await_route(hosts, stopping, on_look):
        seen.append(servicemod.verdict(str(tmp_path / "state" / "status.json")))
        return False, 1.0, "default-route:gitlab.manamesh.org"     # the stop ends the wait

    cfg = settings(tmp_path, wait_for_interface=True, poke_url="https://ntfy.manamesh.org/t")
    service = servicemod.Service(cfg, opener=lambda *a, **k: None, ask_outside=outside("1.1.1.1:443"),
                                 run_sync=passes([]), await_route=await_route)
    service.run(threading.Event())
    assert seen == [["fence-open"]]


def test_with_no_address_in_the_settings_nothing_is_asked(tmp_path):
    def ask(addresses):
        raise AssertionError("no address was named")

    ran = []
    service = servicemod.Service(settings(tmp_path, off_the_internet=[]), run_sync=passes(ran),
                                 ask_outside=ask)
    service.pass_all("poke")
    assert len(ran) == 2 and status_of(tmp_path)["fence"] is None


@pytest.mark.parametrize("fence,found", [
    (None, []),
    ({"asked": "2026-10-04T12:00:00Z", "answered": None, "open_since": None}, []),
    ({"asked": "2026-10-04T12:00:00Z", "answered": "1.1.1.1:443",
      "open_since": "2026-10-04T11:59:00Z"}, ["fence-open"]),
])
def test_the_verdict_names_an_open_seat_at_once(tmp_path, fence, found):
    status = {"schema": servicemod.STATUS_SCHEMA, "updated": 1_000, "started": "x", "poke": None,
              "sweep": {"every": 3600, "last": None}, "vaults": {}, "fence": fence}
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status))
    said = servicemod.verdict(str(path), clock=lambda: 1_000)
    assert said == found and "1.1.1.1" not in ",".join(said)


def test_a_fence_the_verdict_cannot_read_is_not_passed_over(tmp_path):
    status = {"schema": servicemod.STATUS_SCHEMA, "updated": 1_000, "started": "x", "poke": None,
              "sweep": {"every": 3600, "last": None}, "vaults": {}, "fence": {"asked": "x"}}
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status))
    assert servicemod.verdict(str(path), clock=lambda: 1_000) == ["status-unread-KeyError"]


# ---- the commands a person runs ------------------------------------------------------------------

def write_settings(tmp_path, world=None, **extra):
    raw = {"state_dir": str(tmp_path / "state"), "identity": {"name": "n", "email": "e@example.org"},
           "off_the_internet": ["1.1.1.1:443", "9.9.9.9:443"], **extra}
    path = tmp_path / "config.json"
    path.write_text(json.dumps(raw))
    return str(path)


def test_once_makes_no_pass_and_says_why_when_the_seat_is_open(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fencemod, "accepts", lambda address, port, timeout=0: address == "9.9.9.9")
    assert cli.main(["--config", write_settings(tmp_path), "once"]) == 1
    said = capsys.readouterr()
    assert "no pass was made: 9.9.9.9:443 accepted a connection" in said.err
    assert '"verdict"' not in said.out                     # no record of a pass: none was made


def test_check_says_whether_the_seat_is_off_the_internet(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fencemod, "accepts", lambda address, port, timeout=0: False)
    assert cli.main(["--config", write_settings(tmp_path), "check"]) == 0
    assert "ok    off the internet: none of 1.1.1.1:443, 9.9.9.9:443 accepted" in capsys.readouterr().out
    monkeypatch.setattr(fencemod, "accepts", lambda address, port, timeout=0: True)
    assert cli.main(["--config", write_settings(tmp_path), "check"]) == 1
    assert "FAIL  the seat is to be off the internet, and 1.1.1.1:443 accepted" in capsys.readouterr().out


# ---- the rules, read in a listing ----------------------------------------------------------------
#
# The listings are what `iptables -S` and `ip6tables -S` print in a namespace the seat's script
# has run in — copied from ../../fence-rig.sh's run of 2026-10-05, with the policy lines and the
# chain's own line that a whole listing has around them.

WRAPPED = "-A WORKER-FENCE -p udp -m mark --mark 0x1bd00 -j ACCEPT"     # what the tunnel sends
WANTED = {
    "chain": "WORKER-FENCE", "uid": 1800, "mesh_if": "wt0", "mesh_spaces": ["100.64.0.0/10"],
    "tunnel_mark": "0x1bd00",
    "v4": ["-A OUTPUT -m owner --uid-owner 1800 -j WORKER-FENCE",
           "-A WORKER-FENCE -d 100.64.0.0/10 -o wt0 -j ACCEPT",
           WRAPPED,
           "-A WORKER-FENCE -p tcp -j REJECT --reject-with tcp-reset",
           "-A WORKER-FENCE -j REJECT --reject-with icmp-admin-prohibited"],
    "v6": ["-A OUTPUT -m owner --uid-owner 1800 -j WORKER-FENCE",
           WRAPPED,
           "-A WORKER-FENCE -p tcp -j REJECT --reject-with tcp-reset",
           "-A WORKER-FENCE -j REJECT --reject-with icmp6-adm-prohibited"],
}
POLICIES = ["-P INPUT ACCEPT", "-P FORWARD ACCEPT", "-P OUTPUT ACCEPT", "-N WORKER-FENCE"]


def listing(rules, policies=POLICIES):
    return "\n".join([*policies, *rules]) + "\n"


V4, V6 = listing(WANTED["v4"]), listing(WANTED["v6"])
BARE = listing([], POLICIES[:3])                      # a namespace nobody fenced


def test_the_rules_as_the_seat_installed_them_are_no_finding():
    assert fencemod.rules_verdict(WANTED, V4, V6) == []


def test_other_peoples_chains_beside_the_fence_are_nobodys_business():
    netbird = listing(["-A INPUT -i wt0 -j NETBIRD-ACL-INPUT", *WANTED["v4"],
                       "-A NETBIRD-ACL-INPUT -j ACCEPT"], [*POLICIES, "-N NETBIRD-ACL-INPUT"])
    assert fencemod.rules_verdict(WANTED, netbird, V6) == []


@pytest.mark.parametrize("v4,v6,found", [
    # the namespace a sidecar restarted alone leaves the worker's NEXT start in
    (BARE, BARE, ["fence-not-hooked"]),
    (BARE, V6, ["fence-not-hooked"]),
    (V4, BARE, ["fence-not-hooked"]),
    # the chain is there and hangs nowhere
    (listing(WANTED["v4"][1:]), V6, ["fence-not-hooked"]),
    # a rule above the hook gets to the worker's packets first
    (listing(["-A OUTPUT -m owner --uid-owner 1800 -d 1.1.1.1/32 -j ACCEPT", *WANTED["v4"]]), V6,
     ["fence-not-hooked"]),
    # hooked for another uid is not hooked for the worker
    (listing([WANTED["v4"][0].replace("1800", "1700"), *WANTED["v4"][1:]]), V6, ["fence-not-hooked"]),
    # hooked, and the chain was flushed: everything the worker sends falls through to ACCEPT
    (listing(WANTED["v4"][:1]), V6, ["fence-rules-differ"]),
    # a rule more is a way out
    (listing([WANTED["v4"][0], "-A WORKER-FENCE -d 1.1.1.1/32 -j ACCEPT", *WANTED["v4"][1:]]), V6,
     ["fence-rules-differ"]),
    # the last refusal gone: what is not TCP leaves
    (listing(WANTED["v4"][:-1]), V6, ["fence-rules-differ"]),
    # the mesh rule without its address space: the interface alone, an exit route's way out
    (listing([WANTED["v4"][0], "-A WORKER-FENCE -o wt0 -j ACCEPT", *WANTED["v4"][2:]]), V6,
     ["fence-rules-differ"]),
    # the rules as they first landed, 2026-10-05: nothing for what the tunnel wraps, and the
    # worker reached no host at all — closed, and a fence nobody wrote
    (listing([line for line in WANTED["v4"] if line != WRAPPED]), V6, ["fence-rules-differ"]),
    # any marked UDP accepted is not THE mark accepted
    (listing([WANTED["v4"][0], WANTED["v4"][1], WRAPPED.replace("0x1bd00", "0x1"), *WANTED["v4"][3:]]),
     V6, ["fence-rules-differ"]),
    # the rules in another order refuse the mesh before they accept it
    (listing([WANTED["v4"][0], *reversed(WANTED["v4"][1:])]), V6, ["fence-rules-differ"]),
    (V4, listing(WANTED["v6"][:-1]), ["fence-rules-differ"]),
    (BARE, listing(WANTED["v6"][:1]), ["fence-not-hooked", "fence-rules-differ"]),
])
def test_a_fence_that_is_not_as_written_is_named(v4, v6, found):
    assert fencemod.rules_verdict(WANTED, v4, v6) == found


@pytest.mark.parametrize("v4,v6,found", [
    ("", "", ["fence-unread"]),
    ("", V6, ["fence-unread"]),
    (V4, "iptables: Permission denied (you must be root)\n", ["fence-unread"]),
    # one family could not be read and the other is open: both are said
    ("", BARE, ["fence-unread", "fence-not-hooked"]),
])
def test_a_listing_nobody_could_take_is_unread_and_never_a_fence_without_rules(v4, v6, found):
    assert fencemod.rules_verdict(WANTED, v4, v6) == found


def test_the_command_reads_three_files_and_a_missing_listing_is_unread(tmp_path, capsys):
    (tmp_path / "wanted.json").write_text(json.dumps(WANTED))
    (tmp_path / "v4").write_text(V4)
    (tmp_path / "v6").write_text(BARE)
    files = [str(tmp_path / name) for name in ("wanted.json", "v4", "v6")]
    assert cli.main(["fence-verdict", *files]) == 0
    assert capsys.readouterr().out == "fence-not-hooked\n"
    (tmp_path / "v6").write_text(V6)
    assert cli.main(["fence-verdict", *files]) == 0
    assert capsys.readouterr().out == "\n"
    assert cli.main(["fence-verdict", files[0], files[1], str(tmp_path / "never-written")]) == 0
    assert capsys.readouterr().out == "fence-unread\n"


# ---- the pod as it is declared -------------------------------------------------------------------
#
# The gate hands these the files as they ship (check.nix); a run from the source folder skips
# them, and the gate fails on a skip.

def shipped(name):
    path = os.environ.get(name)
    if not path:
        pytest.skip(f"no {name} given (the gate gives it)")
    return path


@pytest.fixture
def wanted():
    with open(shipped("SILVERBULLET_SYNC_FENCE_EXPECTED"), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def pod():
    with open(shipped("SILVERBULLET_SYNC_COMPOSE"), encoding="utf-8") as fh:
        return yaml.safe_load(fh)["services"]


def test_the_listings_these_tests_read_are_the_rules_as_they_ship(wanted):
    assert wanted == WANTED


def test_on_paper_the_rules_accept_the_mesh_by_both_keys_and_refuse_everything_else(wanted):
    chain, spaces = wanted["chain"], wanted["mesh_spaces"]
    hook, *rules = wanted["v4"]
    assert hook == f"-A OUTPUT -m owner --uid-owner {wanted['uid']} -j {chain}"
    accepts = [rule for rule in rules if rule.endswith("-j ACCEPT")]
    # the address space AND the interface, one rule a space: neither key alone lets a packet out.
    # Then what the tunnel makes of such a packet — UDP with the agent's mark, a mark the worker
    # has no capability to set — and no third thing
    wrapped = f"-A {chain} -p udp -m mark --mark {wanted['tunnel_mark']} -j ACCEPT"
    assert int(wanted["tunnel_mark"], 16) > 0
    assert accepts == [f"-A {chain} -d {space} -o {wanted['mesh_if']} -j ACCEPT" for space in spaces] + [wrapped]
    assert rules[:len(accepts)] == accepts
    for space in spaces:
        assert ipaddress.ip_network(space).is_private or ipaddress.ip_network(space).subnet_of(
            ipaddress.ip_network("100.64.0.0/10")), f"{space} is no mesh address space"
    # after them nothing is accepted, and the last rule refuses whatever is left, unconditionally
    assert all(" -j REJECT " in rule for rule in rules[len(accepts):])
    assert rules[-1].startswith(f"-A {chain} -j REJECT ")
    # IPv6: the worker needs none of it, so nothing is accepted but what the tunnel wraps
    hook6, *rules6 = wanted["v6"]
    assert hook6 == hook and rules6[0] == wrapped
    assert len(rules6) > 1 and all(" -j REJECT " in rule for rule in rules6[1:])
    assert rules6[-1].startswith(f"-A {chain} -j REJECT ")


def test_the_seats_script_installs_exactly_the_rules_the_reporter_holds_the_pod_to(wanted):
    with open(shipped("SILVERBULLET_SYNC_FENCE_SCRIPT"), encoding="utf-8") as fh:
        script = fh.read()
    for line in [*wanted["v4"], *wanted["v6"]]:
        assert line in script, f"the script does not install or read back: {line}"
    # and nothing beside them: every rule line of the script is one of those
    written = {line.rstrip("'") for line in script.splitlines() if line.startswith("-A ")}
    assert written and written <= set(wanted["v4"]) | set(wanted["v6"])
    assert "reads back something else than was installed" in script


def test_the_fence_seat_runs_once_in_the_pods_namespace_with_one_capability(pod):
    seat = pod["fence"]
    assert seat["image"] == pod["sidecar"]["image"]             # for its iptables; it moves with it
    assert seat["network_mode"] == "service:sidecar"
    assert seat["restart"] == "no"
    assert seat["user"] == "0:0" and seat["cap_drop"] == ["ALL"] and seat["cap_add"] == ["NET_ADMIN"]
    assert seat["read_only"] is True and seat["security_opt"] == ["no-new-privileges:true"]
    assert seat["entrypoint"] == ["/bin/sh", "/fence.sh"]
    assert [volume.rsplit("}", 1)[-1] for volume in seat["volumes"]] == [":/fence.sh:ro"]
    assert seat["volumes"][0].startswith("${SILVERBULLET_SYNC_FENCE:?")


def test_the_worker_never_starts_before_its_fence_and_is_the_uid_the_rules_name(pod, wanted):
    worker = pod["worker"]
    assert worker["depends_on"]["fence"] == {"condition": "service_completed_successfully"}
    assert worker["user"] == f"{wanted['uid']}:{wanted['uid']}"
    assert worker["network_mode"] == "service:sidecar"
    assert worker["cap_drop"] == ["ALL"] and "cap_add" not in worker and "privileged" not in worker
    # no seat but the sidecar and the fence holds the capability that could take the rules away
    holders = sorted(name for name, seat in pod.items() if "NET_ADMIN" in seat.get("cap_add", []))
    assert holders == ["fence", "sidecar"]


def test_every_host_the_settings_name_is_pinned_in_the_pod_to_a_mesh_address(pod, wanted):
    cfg = configmod.load(shipped("SILVERBULLET_SYNC_SHIPPED_CONFIG"))
    pinned = dict(entry.split(":", 1) for entry in pod["sidecar"]["extra_hosts"])
    hosts = [host for host, port in routemod.targets(cfg)]
    assert hosts and sorted(pinned) == sorted(hosts)         # every host, and no pin left behind
    spaces = [ipaddress.ip_network(space) for space in wanted["mesh_spaces"]]
    for host, address in pinned.items():
        assert any(ipaddress.ip_address(address) in space for space in spaces), \
            f"{host} is pinned to {address}, which the fence refuses the worker"
    # the hosts file is the namespace owner's: a pin on another seat would be read by nobody
    assert [name for name, seat in pod.items() if "extra_hosts" in seat] == ["sidecar"]


def test_the_image_looks_names_up_in_the_hosts_file_and_nowhere_else():
    with open(shipped("SILVERBULLET_SYNC_NSSWITCH"), encoding="utf-8") as fh:
        lookups = dict(line.split(":", 1) for line in fh.read().splitlines() if line.strip())
    assert lookups["hosts"].split() == ["files"]


def test_the_settings_the_box_runs_with_name_public_addresses_to_ask():
    cfg = configmod.load(shipped("SILVERBULLET_SYNC_SHIPPED_CONFIG"))
    assert len(cfg.off_the_internet) >= 2, "one address that is away would hide an open seat"
