"""The loop around the sync: the stream, the hourly look, what is written down, the settings."""
from __future__ import annotations

import json
import threading
import urllib.error

import pytest

from sbsync import __main__ as cli
from sbsync import config as configmod
from sbsync import poke as pokemod
from sbsync import service as servicemod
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
        record.verdict = queue.pop(0)
        if record.verdict == "synced":
            record.to_source = ["a.md"]
        if record.verdict == "failed":
            record.reason = "gitlab did not answer"
        return record
    return run


def test_work_the_hourly_look_finds_unannounced_is_counted_as_a_push_never_heard(tmp_path):
    service = servicemod.Service(settings(tmp_path, [a_vault()]),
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
    service = servicemod.Service(settings(tmp_path, [a_vault()]),
                                 run_sync=fake_sync(["failed", "synced"]))
    service.pass_all("poke")
    service.pass_all("sweep")           # the look finishes what the failed pass could not
    assert service.vaults["research-de"]["missed"] == 0
    assert service.vaults["research-de"]["verdict"] == "synced"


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
    monkeypatch.setattr(service, "pass_all", lambda trigger: passes.append(trigger))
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
