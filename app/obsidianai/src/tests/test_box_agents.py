"""Agents in the agent's box ([[obsidianai-box-agents]], ADR-0095 §3).

A run in the box may start agents — Claude Code's subagents, its tool Task — and every agent runs on
opus at max effort, whatever its definition or the run's own call names (Daniel, 2026-11-08: "D3 opus
with max effort"), but a fork, the run itself carrying on, which stays on the run's own model ("Forks
stay, on the run's model"); and a run waits on its agents up to 60 minutes after its last turn ("60 min,
like the backstop"). The guest sets all of it in the environment its job unit hands every CLI it starts
(app/obsidianai-box/default.nix, `agentEnv`); a room's reply carries the run's own words and one line
for each agent the run started, none of an agent's own text (runner._read; "D2 a").

The tests that start the CLI run the one the worker runs — the box's guest runs the same package — in
the environment msa2's guest hands it (OBSIDIANAI_BOX_JOB_ENV; the flake's obsidianai-tests check sets
both), against a stand-in for the Messages API that plays the model: on its first turn the run starts
an agent with the call the test gives it, the stand-in answers as that agent, and it keeps every request
the CLI sends. So the gate reads, on every CLI version a press brings and with no network and no
credential, what an agent asks the API for and what the runner makes of the run's stream. The CLI's
agent variables have changed meaning within weeks — a model named on the call outranks the model
variable since 2.1.251, _FORCE came with 2.1.257, the effort default with 2.1.316 — which is why these
read the effect, not the setting.
"""
import json
import os
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from claude import runner  # noqa: E402 — worker root on sys.path (conftest)
from vault_profiles import load_profiles  # noqa: E402

_SRC = Path(__file__).resolve().parents[1]
_CLI = os.environ.get("OBSIDIANAI_CLAUDE_CLI")
_JOB_ENV = json.loads(os.environ["OBSIDIANAI_BOX_JOB_ENV"]) if os.environ.get("OBSIDIANAI_BOX_JOB_ENV") else None

needs_cli = pytest.mark.skipif(not (_CLI and _JOB_ENV),
                               reason="OBSIDIANAI_CLAUDE_CLI or OBSIDIANAI_BOX_JOB_ENV unset (the flake check sets both)")
needs_job_env = pytest.mark.skipif(not _JOB_ENV, reason="OBSIDIANAI_BOX_JOB_ENV unset (the flake check sets it)")

TOOLS = ["Bash", "Read", "Task"]


# ------------------------------------------------------------------ the stand-in API


def _texts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    out = []
    for block in content or []:
        if block.get("type") == "text":
            out.append(block.get("text", ""))
        elif block.get("type") == "tool_result":
            inner = block.get("content")
            out.extend(_texts(inner) if isinstance(inner, list) else [str(inner)])
    return out


class _Model:
    """Plays the model. A conversation whose user turns hold AGENT-TASK is the agent's: it answers
    AGENT-REPORT-TEXT, `agent_sleep` seconds late. Otherwise it is the run's: its first turn says
    RUN-PREAMBLE and makes `call` (the Agent tool's input); the turn after a background agent's launch
    says RUN-WAITING; any later one RUN-ANSWER. Each request is kept with the role it was answered as;
    past twenty the stand-in refuses, so a loop ends."""

    def __init__(self, call: dict, agent_sleep: float = 0.0) -> None:
        self.call, self.agent_sleep = call, agent_sleep
        self.requests: list[dict] = []
        self.lock = threading.Lock()

    def answer(self, body: dict) -> tuple[str, list[dict] | None, float]:
        msgs = body.get("messages") or []
        users = [m for m in msgs if m.get("role") == "user"]   # the CLI sends role "system" turns too
        said = "\n".join(t for m in users for t in _texts(m.get("content")))
        if len(self.requests) >= 20:
            role, blocks, sleep = "refused", None, 0.0
        elif "AGENT-TASK" in said:
            role, blocks, sleep = "agent", [{"type": "text", "text": "AGENT-REPORT-TEXT"}], self.agent_sleep
        elif not any(m.get("role") == "assistant" for m in msgs):
            role, blocks, sleep = "run-first", [
                {"type": "text", "text": "RUN-PREAMBLE"},
                {"type": "tool_use", "id": "toolu_standin_agent", "name": "Agent", "input": self.call}], 0.0
        elif users and "Async agent launched" in "\n".join(_texts(users[-1].get("content"))):
            role, blocks, sleep = "run-waiting", [{"type": "text", "text": "RUN-WAITING"}], 0.0
        else:
            role, blocks, sleep = "run-answer", [{"type": "text", "text": "RUN-ANSWER"}], 0.0
        with self.lock:
            self.requests.append({"as": role, "model": body.get("model"),
                                  "effort": (body.get("output_config") or {}).get("effort"),
                                  "tools": [t.get("name") for t in body.get("tools") or []]})
        return role, blocks, sleep


def _handler(model: _Model):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send_json(self, code: int, obj: dict) -> None:
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self._send_json(404, {"type": "error", "error": {"type": "not_found_error", "message": "stand-in"}})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            path = self.path.split("?")[0]
            if path == "/v1/messages/count_tokens":
                return self._send_json(200, {"input_tokens": 100})
            if path != "/v1/messages":
                return self.do_GET()
            _, blocks, sleep = model.answer(body)
            if blocks is None:
                return self._send_json(400, {"type": "error", "error": {
                    "type": "invalid_request_error", "message": "stand-in: too many requests"}})
            time.sleep(sleep)
            stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
            try:
                self._stream(body.get("model") or "?", blocks, stop)
            except (BrokenPipeError, ConnectionResetError):
                pass   # the CLI stopped this request — an agent ended at its limit

        def _stream(self, model_name: str, blocks: list[dict], stop: str) -> None:
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("connection", "close")
            self.end_headers()
            self.close_connection = True

            def event(kind: str, data: dict) -> None:
                self.wfile.write(("event: %s\ndata: %s\n\n" % (kind, json.dumps(data))).encode())
                self.wfile.flush()
            event("message_start", {"type": "message_start", "message": {
                "id": "msg_standin_%d" % time.time_ns(), "type": "message", "role": "assistant",
                "model": model_name, "content": [], "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 1}}})
            for i, b in enumerate(blocks):
                if b["type"] == "text":
                    event("content_block_start", {"type": "content_block_start", "index": i,
                                                  "content_block": {"type": "text", "text": ""}})
                    event("content_block_delta", {"type": "content_block_delta", "index": i,
                                                  "delta": {"type": "text_delta", "text": b["text"]}})
                else:
                    event("content_block_start", {"type": "content_block_start", "index": i, "content_block": {
                        "type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}})
                    event("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {
                        "type": "input_json_delta", "partial_json": json.dumps(b["input"])}})
                event("content_block_stop", {"type": "content_block_stop", "index": i})
            event("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                    "usage": {"output_tokens": 20}})
            event("message_stop", {"type": "message_stop"})
    return Handler


def _run(tmp_path: Path, call: dict, *, agent_sleep: float = 0.0, extra_env: dict | None = None):
    """One run of the real CLI, invoked as the worker invokes it (runner._command) on the model
    `haiku`, in the box job's environment, against the stand-in. Returns the CLI's stdout and the
    requests the stand-in was sent."""
    model = _Model(call, agent_sleep)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(model))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        home, work = tmp_path / "home", tmp_path / "work"
        home.mkdir()
        work.mkdir()
        env = dict(_JOB_ENV)
        env.update(HOME=str(home), PATH=os.environ.get("PATH", "/usr/bin:/bin"),
                   CLAUDE_CODE_OAUTH_TOKEN="sk-ant-oat01-standin-not-a-token",
                   ANTHROPIC_BASE_URL="http://127.0.0.1:%d" % server.server_address[1],
                   HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9",
                   NO_PROXY="127.0.0.1,localhost")
        env.update(extra_env or {})
        cmd = runner._command(_CLI, "RUN-TASK go", model="haiku", tools=TOOLS, max_turns=20, effort="max")
        cmd += ["--session-id", str(uuid.uuid4())]
        done = subprocess.run(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=180)
    finally:
        server.shutdown()
        server.server_close()
    return done, model.requests


def _agent_call(kind: str, **more) -> dict:
    return {"description": "probe agent", "prompt": "AGENT-TASK report back", "subagent_type": kind, **more}


# ------------------------------------------------------------------ what an agent asks for


@needs_cli
@pytest.mark.parametrize("call", [
    _agent_call("general-purpose", model="haiku", effort="low", run_in_background=False),
    _agent_call("Explore", run_in_background=False),
    _agent_call("Plan", run_in_background=False),
], ids=["general-purpose-naming-haiku-low", "Explore", "Plan"])
def test_every_agent_runs_on_opus_at_max_effort_whatever_its_call_names(tmp_path, call):
    done, requests = _run(tmp_path, call)
    agents = [r for r in requests if r["as"] == "agent"]
    runs = [r for r in requests if r["as"].startswith("run")]
    assert agents, f"no agent asked the API anything — exit {done.returncode}: {done.stderr[-500:]}"
    assert runs and all("haiku" in (r["model"] or "") for r in runs), runs          # the run keeps its own
    assert all("opus" in (r["model"] or "") and r["effort"] == "max" for r in agents), agents
    assert all(set(r["tools"]) - {"DeferredToolPlaceholder"} <= {"Agent", "Bash", "Read"} for r in agents), agents


@needs_cli
def test_a_fork_stays_on_the_runs_own_model_at_max_effort(tmp_path):
    """Forks stay, on the run's model (Daniel, 2026-11-08): a fork is the run itself carrying on, which
    the model variables do not reach — the docs say so, and this reds when that stops being true."""
    done, requests = _run(tmp_path, _agent_call("fork", run_in_background=False))
    forks = [r for r in requests if r["as"] == "agent"]
    assert forks, f"no fork asked the API anything — forks are off? exit {done.returncode}: {done.stderr[-500:]}"
    assert all("haiku" in (r["model"] or "") and r["effort"] == "max" for r in forks), forks


@needs_job_env
def test_every_box_run_is_at_the_effort_the_box_forces_on_its_agents():
    """The variable that holds an agent's effort sets the run's own as well: a lane whose runs are not
    at that effort would be overridden without a word, so none may be."""
    forced = _JOB_ENV.get("CLAUDE_CODE_EFFORT_LEVEL")
    assert forced, "the box's job hands its CLI no CLAUDE_CODE_EFFORT_LEVEL"
    shipped = load_profiles(Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                                 or _SRC.parent / "config" / "vault-profiles.yaml"))
    assert {p.id: (p.effort or runner.DEFAULT_EFFORT) for p in shipped} == {p.id: forced for p in shipped}


# ------------------------------------------------------------------ what the room gets


@needs_cli
def test_the_reply_names_the_runs_agent_and_carries_none_of_its_text(tmp_path):
    done, _ = _run(tmp_path, _agent_call("general-purpose"))   # in the background: the CLI's default
    lines = [json.loads(x) for x in done.stdout.splitlines() if x.strip().startswith("{")]
    # the agent's own text is in the stream, so the reader has something to keep out
    assert any(o.get("type") == "assistant" and o.get("parent_tool_use_id")
               and any(b.get("text") == "AGENT-REPORT-TEXT" for b in o["message"]["content"]) for o in lines), \
        f"the agent's text never reached the stream — exit {done.returncode}: {done.stderr[-500:]}"
    stream = runner._read(done.stdout)
    assert runner._check_offer(TOOLS, stream.offered) == sorted(TOOLS)   # exact across the run's second init
    assert stream.text_parts == ["RUN-PREAMBLE", "🤖 general-purpose — probe agent", "RUN-WAITING", "RUN-ANSWER"]


@needs_cli
def test_the_limit_the_box_sets_stops_an_agent_and_the_reply_says_so(tmp_path):
    """The box gives a run 60 minutes after its last turn to wait on its agents (Daniel: "60 min, like
    the backstop") through the variable the CLI stops them by; here the same variable at 1.5 s."""
    assert _JOB_ENV.get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS") == str(60 * 60 * 1000), _JOB_ENV
    done, _ = _run(tmp_path, _agent_call("general-purpose"), agent_sleep=8,
                   extra_env={"CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "1500"})
    stream = runner._read(done.stdout)
    assert "🤖 general-purpose — probe agent (stopped before it finished)" in stream.text_parts, \
        f"{stream.text_parts} — exit {done.returncode}: {done.stderr[-500:]}"
    assert "AGENT-REPORT-TEXT" not in "\n".join(stream.text_parts)


def test_the_reader_names_only_the_runs_own_agents_and_drops_every_agent_line():
    lines = [
        {"type": "system", "subtype": "init", "tools": TOOLS, "analytics_disabled": True},
        {"type": "assistant", "parent_tool_use_id": None, "message": {"content": [{"type": "text", "text": "mine"}]}},
        {"type": "system", "subtype": "task_started", "task_type": "local_agent", "spawn_depth": 1,
         "tool_use_id": "t1", "subagent_type": "Explore", "description": "look around"},
        {"type": "system", "subtype": "task_started", "task_type": "local_bash", "tool_use_id": "b1",
         "description": "a background command"},
        {"type": "user", "parent_tool_use_id": "t1", "message": {"content": [{"type": "text", "text": "AGENT PROMPT"}]}},
        {"type": "assistant", "parent_tool_use_id": "t1", "message": {"content": [
            {"type": "text", "text": "AGENT TEXT"},
            {"type": "tool_use", "name": "AskUserQuestion", "input": {"question": "AGENT ASKS"}}]}},
        {"type": "system", "subtype": "task_started", "task_type": "local_agent", "spawn_depth": 2,
         "tool_use_id": "t2", "subagent_type": "general-purpose", "description": "nested"},
        {"type": "system", "subtype": "task_notification", "tool_use_id": "t2", "status": "failed"},
        {"type": "system", "subtype": "task_notification", "tool_use_id": "t1", "status": "failed"},
        {"type": "system", "subtype": "task_started", "task_type": "local_agent", "spawn_depth": 1,
         "tool_use_id": "t3", "description": "no kind given"},
        {"type": "system", "subtype": "task_notification", "tool_use_id": "t3", "status": "completed"},
        {"type": "result", "subtype": "success", "result": "mine"},
    ]
    stream = runner._read("\n".join(json.dumps(x) for x in lines))
    assert stream.text_parts == ["mine", "🤖 Explore — look around (failed)", "🤖 agent — no kind given"]
