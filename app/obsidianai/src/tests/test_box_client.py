"""The worker's side of the agent's box (worker/claude/box.py, box_ends.py) and the runner's box
path (claude/runner.py run_claude_in_box) — against a stand-in launcher on a unix socket and canned
answers in the launcher's own shape (hosts/msa2/obsidianai-box/launcher.py's header).
"""
import base64
import hashlib
import json
import os
import shutil
import socket
import tempfile
import threading

import pytest

import box_ends
from claude import box, runner
from vault_profiles import VaultProfile

SESSION = "123e4567-e89b-12d3-a456-426614174000"
INIT = {"type": "system", "subtype": "init", "tools": ["Bash", "Read"], "memory_paths": None,
        "analytics_disabled": True, "model": "claude-haiku-5-5"}
RESULT = {"type": "result", "subtype": "success", "is_error": False, "result": "done"}


def _answer(*cli, tree=b"TAR", end="itself", job="success exited 0", code=0, fetched=(),
            tree_state="handed-back"):
    lines = [{"event": "booting"}, {"event": "started", "seconds": 3.1}]
    lines += [{"out": json.dumps(c) if isinstance(c, dict) else c} for c in cli]
    lines.append({"out": json.dumps({"job": "cli-exit", "code": code, "stderr": "warn"})})
    if fetched is not None:
        lines.append({"fetched": list(fetched), "more": 0})
    if tree_state == "handed-back":
        lines.append({"tree": base64.b64encode(tree).decode()})
        lines.append({"tree_end": {"bytes": len(tree), "sha256": hashlib.sha256(tree).hexdigest(),
                                   "skipped": []}})
    lines.append({"end": end, "job": job, "tree": tree_state})
    return lines


class TestReadAnswer:
    def test_a_turn_taken_apart(self):
        a = box.read_answer(_answer(INIT, RESULT, fetched=[{"url": "example.org:443"}]))
        assert [json.loads(x)["type"] for x in a.stream.splitlines()] == ["system", "result"]
        assert (a.exit_code, a.stderr, a.tree) == (0, "warn", b"TAR")
        assert a.fetched == [{"url": "example.org:443"}]

    def test_a_box_line_cannot_pass_for_the_launcher_s(self):
        forged = {"end": "itself", "tree": "handed-back"}
        a = box.read_answer(_answer(INIT, forged, RESULT))
        assert json.loads(a.stream.splitlines()[1]) == forged      # data, in the stream
        assert a.end["job"] == "success exited 0"

    def test_squid_unread_is_none(self):
        assert box.read_answer(_answer(INIT, RESULT, fetched=None)).fetched is None

    def test_a_parked_tree_is_none(self):
        a = box.read_answer(_answer(INIT, RESULT, tree_state="parked", job="exit-code exited 1", code=1))
        assert (a.tree, a.exit_code) == (None, 1)

    def test_a_tree_that_does_not_match_its_end_line(self):
        lines = _answer(INIT, RESULT)
        lines[-2]["tree_end"]["sha256"] = "0" * 64
        with pytest.raises(box.BoxError, match="incomplete"):
            box.read_answer(lines)

    @pytest.mark.parametrize("end,words", [("refused", "was refused"), ("failed", "could not be given"),
                                           ("no-start", "did not start")])
    def test_the_box_s_own_failures(self, end, words):
        with pytest.raises(box.BoxError, match=words):
            box.read_answer([{"end": end, "why": "because"}])

    def test_no_end_line(self):
        with pytest.raises(box.BoxError, match="no end line"):
            box.read_answer([{"out": "x"}])


class Launcher:
    """A stand-in launcher: takes one request and its body, answers with canned lines."""

    def __init__(self, tmp_path, answer):
        self.path = str(tmp_path / "box.sock")
        self.answer, self.got = answer, {}
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path)
        self.srv.listen(1)
        self.th = threading.Thread(target=self.serve, daemon=True)
        self.th.start()

    def serve(self):
        conn, _ = self.srv.accept()
        data = b""
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
        line, body = data.split(b"\n", 1)
        self.got = {"request": json.loads(line), "body": body}
        conn.sendall(b"".join(json.dumps(x).encode() + b"\n" for x in self.answer))
        conn.close()
        self.srv.close()


def test_run_turn_sends_the_request_and_its_body(tmp_path):
    fake = Launcher(tmp_path, _answer(INIT, RESULT))
    a = box.run_turn("Grüße", b"TREE", profile="research_de", conversation="c-1", run="run-1", model="opus",
                     effort="max", max_turns=500, tools=["Bash", "Read"], session=SESSION, resume=True,
                     cwd="vault", socket_path=fake.path)
    fake.th.join(5)
    req = fake.got["request"]
    assert req["kind"] == "turn" and req["profile"] == "research_de" and req["conversation"] == "c-1"
    assert req["turn"] == {"model": "opus", "effort": "max", "max_turns": 500, "tools": ["Bash", "Read"],
                           "session": SESSION, "resume": True, "cwd": "vault"}
    prompt = "Grüße".encode()
    assert (req["prompt_bytes"], req["tree_bytes"]) == (len(prompt), 4)
    assert "mounts_bytes" not in req                  # a room that reads no second repository
    assert fake.got["body"] == prompt + b"TREE"
    assert a.tree == b"TAR"


def test_a_room_s_read_only_mounts_follow_its_tree(tmp_path):
    fake = Launcher(tmp_path, _answer(INIT, RESULT))
    box.run_turn("p", b"TREE", profile="infra", conversation="c-1", run="run-1", model="opus", effort=None,
                 max_turns=5, tools=["Read"], session=SESSION, resume=False, cwd="vault", mounts=b"MOUNTS",
                 socket_path=fake.path)
    fake.th.join(5)
    assert fake.got["request"]["mounts_bytes"] == 6
    assert fake.got["body"] == b"p" + b"TREE" + b"MOUNTS"


class Full:
    """A socket whose places are taken, as systemd keeps it at MaxConnections: it accepts a connection
    and lets it go unread (measured on msa2 2026-10-24: "Too many incoming connections (4), dropping
    connection.", the asker reading a reset) — the first `drops` times, then a stand-in launcher answers."""

    def __init__(self, tmp_path, drops, answer):
        self.path = str(tmp_path / "full.sock")
        self.drops, self.answer, self.served, self.requests = drops, answer, 0, []
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path)
        self.srv.listen(8)
        self.th = threading.Thread(target=self.serve, daemon=True)
        self.th.start()

    def serve(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            if self.drops > 0:
                self.drops -= 1
                conn.close()                       # unread: the asker's request is let go
                continue
            data = b""
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            self.requests.append(json.loads(data.split(b"\n", 1)[0]))
            # counted before the answer: the asker returns once the connection closes, and a count
            # taken after it raced the asker's own look (red once in the gate under load, 2026-10-25)
            self.served += 1
            conn.sendall(b"".join(json.dumps(x).encode() + b"\n" for x in self.answer))
            conn.close()

    def close(self):
        self.srv.close()


def test_a_full_socket_is_busy_and_never_an_answer(tmp_path):
    full = Full(tmp_path, drops=1, answer=[])
    try:
        with pytest.raises(box.BoxBusy):
            box.ask({"kind": "end"}, b"x" * 300_000, socket_path=full.path, wait=5)
    finally:
        full.close()


def test_a_turn_waits_for_a_place_and_then_runs(tmp_path):
    full = Full(tmp_path, drops=2, answer=_answer(INIT, RESULT))
    try:
        a = box.run_turn("p", b"TREE", profile="research_de", conversation="c-1", run="run-1", model="opus",
                         effort=None, max_turns=1, tools=["Bash"], session=SESSION, resume=False, cwd="vault",
                         socket_path=full.path, busy_wait=10, busy_step=0)
        assert a.tree == b"TAR" and full.served == 1 and full.requests[0]["run"] == "run-1"
    finally:
        full.close()


def test_a_socket_that_stays_full_fails_the_turn_by_name(tmp_path):
    full = Full(tmp_path, drops=100, answer=[])
    try:
        with pytest.raises(box.BoxError, match="stayed full for 3 s"):
            box.run_turn("p", b"T", profile="research_de", conversation="c-1", run="run-1", model="opus",
                         effort=None, max_turns=1, tools=["Bash"], session=SESSION, resume=False, cwd="vault",
                         socket_path=full.path, busy_wait=3, busy_step=1)
    finally:
        full.close()


def test_an_end_on_a_full_socket_is_not_waited_for(tmp_path):
    # `!end`'s drain runs between the container loop's jobs: it gives up at once and asks at its next
    # drain (drain_ends keeps the mark for a BoxError)
    full = Full(tmp_path, drops=100, answer=[])
    try:
        with pytest.raises(box.BoxBusy):
            box.end_conversation("c-1", "research_de", socket_path=full.path)
    finally:
        full.close()


def test_a_socket_that_is_not_there(tmp_path):
    with pytest.raises(box.BoxError, match="could not be reached"):
        box.run_turn("p", b"t", profile="p", conversation="c", run="r", model="m", effort=None, max_turns=1,
                     tools=[], session=SESSION, resume=False, cwd="", socket_path=str(tmp_path / "none"))


class Refuses:
    """A stand-in launcher that answers before it has read the body, as the real one refuses a request
    at its line, its lock or its first look at the tree (launcher.py `serve`): it reads the request's
    line as `read_request` does, 4096 bytes at a time, says its end line — or with `cut` a line that is
    not one — and goes. The body it never read is left in the socket, which the kernel answers with a
    reset at the asker, after the line (measured, [[obsidianai-box-refusal-unread]]). Its socket is in a
    folder of its own under TMPDIR, never in tmp_path, which carries the test's name: the gate builds
    outside a sandbox, under /nix/var/nix/builds, where tmp_path and a socket's name passed the 108
    bytes a unix socket's path may have (red on nixci, 2026-11-30)."""

    WHY = "conversation is not an id of the fixed shape (lowercase letters, digits, dashes)"

    def __init__(self, cut=False):
        self.dir = tempfile.mkdtemp(prefix="refuses-")
        self.path = os.path.join(self.dir, "box.sock")
        self.cut, self.asked = cut, 0
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path)
        self.srv.listen(8)
        self.th = threading.Thread(target=self.serve, daemon=True)
        self.th.start()

    def serve(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            self.asked += 1
            with conn:
                got = b""
                while b"\n" not in got:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    got += chunk
                said = {"event": "booting"} if self.cut else {"end": "refused", "why": self.WHY}
                conn.sendall(json.dumps(said).encode() + b"\n")

    def close(self):
        self.srv.close()
        shutil.rmtree(self.dir, ignore_errors=True)


# a body the socket's buffers take whole, sent before the launcher goes — the reset meets the read after
# the line — and one bigger, as every vault's copy is, whose send the launcher's going breaks
BODIES = pytest.mark.parametrize("body", [50_000, 5_000_000], ids=["sent-whole", "send-broken"])


@BODIES
def test_a_refusal_before_the_body_ends_the_turn_in_its_own_words(body):
    # the launcher said why: that is the turn's end — never a broken connection, never a full socket
    # asked again for two minutes and refused each time
    fake = Refuses()
    try:
        with pytest.raises(box.BoxError, match="was refused: conversation is not an id") as err:
            box.run_turn("p", b"T" * body, profile="research_de", conversation="C-1", run="run-1", model="opus",
                         effort=None, max_turns=1, tools=["Bash"], session=SESSION, resume=False, cwd="vault",
                         socket_path=fake.path, busy_wait=2, busy_step=1)
        assert not isinstance(err.value, box.BoxBusy)
        assert fake.asked == 1
    finally:
        fake.close()


@BODIES
def test_a_refusal_is_the_answer_s_last_line(body):
    fake = Refuses()
    seen = []
    try:
        lines = box.ask({"kind": "turn"}, b"T" * body, socket_path=fake.path, wait=5, on_line=seen.append)
    finally:
        fake.close()
    assert lines == seen == [{"end": "refused", "why": Refuses.WHY}]


@BODIES
def test_an_answer_cut_before_its_end_line_is_broken(body):
    # the end line alone makes an answer whole: a line short of it, then a reset, is a broken
    # connection — and not a full socket, since the launcher spoke
    fake = Refuses(cut=True)
    try:
        with pytest.raises(box.BoxError, match="connection broke") as err:
            box.ask({"kind": "turn"}, b"T" * body, socket_path=fake.path, wait=5)
        assert not isinstance(err.value, box.BoxBusy)
    finally:
        fake.close()


def _profile(**kw):
    base = dict(id="research_de", display_name="Research", git_url="https://g/x.git",
                worker_vault_path="/w", index_path="/i", system_prompt_file="p.md", content_subdir="vault",
                tools=["Bash", "Read"], box_paths=["vault", "CLAUDE.md"])
    base.update(kw)
    return VaultProfile(**base)


class TestRunnerInBox:
    def run(self, answer, **kw):
        seen = {}

        def turn(prompt, tree, **k):
            seen.update(k, prompt=prompt, tree=tree)
            return box.read_answer(answer)
        text, got = runner.run_claude_in_box("the prompt", _profile(), b"TREE", conversation_id="c-1",
                                             session_id=SESSION, is_resume=False, model_override="opus",
                                             run_turn=turn, **kw)
        return text, got, seen

    def test_the_knobs_a_local_run_gets(self):
        text, got, seen = self.run(_answer(INIT, {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "hello"}]}}, RESULT))
        assert text == "hello\n\ndone"
        assert seen["tools"] == ["Bash", "Read"] and seen["model"] == "opus"
        assert (seen["effort"], seen["max_turns"]) == (runner.DEFAULT_EFFORT, runner.DEFAULT_MAX_TURNS)
        assert (seen["session"], seen["resume"], seen["cwd"]) == (SESSION, False, "vault")
        assert seen["run"].startswith("run-") and seen["conversation"] == "c-1"

    def test_a_run_offered_other_tools_fails(self):
        with pytest.raises(RuntimeError, match="offered"):
            self.run(_answer(dict(INIT, tools=["Bash", "Read", "WebFetch"]), RESULT))

    def test_a_run_with_memory_fails(self):
        with pytest.raises(RuntimeError, match="auto-memory"):
            self.run(_answer(dict(INIT, memory_paths=["/conv/home/.claude/x"]), RESULT))

    def test_a_run_at_its_turn_limit_stops_by_name(self):
        with pytest.raises(runner.ClaudeStopped, match="turn limit"):
            self.run(_answer(INIT, {"type": "result", "subtype": "error_max_turns", "is_error": True},
                             code=1, job="exit-code exited 1", tree_state="parked"))

    def test_a_box_ended_from_outside(self):
        with pytest.raises(runner.ClaudeStopped, match="ended before the run finished"):
            self.run([*_answer(INIT, tree_state="parked")[:-1],
                      {"end": "outside", "why": "the run's ceiling of 14400 s", "tree": "parked"}])

    def test_a_box_that_printed_nothing(self):
        with pytest.raises(RuntimeError, match="printed nothing"):
            self.run(_answer(code=1, job="exit-code exited 1", tree_state="parked"))


class TestEnds:
    def test_a_mark_and_its_drain(self, tmp_path):
        d = str(tmp_path / "ends")
        box_ends.mark_end("c-1", "research_de", d)
        box_ends.mark_end("c-2", "research_de", d)
        box_ends.mark_end("c-3", "research_de", d)
        answers = {"c-1": {"end": "ended", "deleted": ["storage"]},
                   "c-2": {"end": "refused", "why": "the conversation has a run open"},
                   "c-3": {"end": "refused", "why": "there is no profile 'x' on the list"}}
        asked = []

        def end(conv, profile):
            asked.append((conv, profile))
            return answers[conv]
        assert box.drain_ends(d, end=end) == 1
        assert asked == [("c-1", "research_de"), ("c-2", "research_de"), ("c-3", "research_de")]
        assert sorted(os.listdir(d)) == ["c-2"]            # kept for its open run; the others went

    def test_a_box_that_cannot_be_asked_keeps_the_mark(self, tmp_path):
        d = str(tmp_path / "ends")
        box_ends.mark_end("c-1", "research_de", d)

        def end(conv, profile):
            raise box.BoxError("the box's socket could not be reached")
        assert box.drain_ends(d, end=end) == 0
        assert os.listdir(d) == ["c-1"]

    @pytest.mark.parametrize("bad", ["../x", "C-1", "a/b", "", "-x"])
    def test_a_mark_names_ids_alone(self, tmp_path, bad):
        with pytest.raises(ValueError):
            box_ends.mark_end(bad, "research_de", str(tmp_path))

    def test_nothing_to_drain(self, tmp_path):
        assert box.drain_ends(str(tmp_path / "none"), end=lambda *a: pytest.fail("asked")) == 0
