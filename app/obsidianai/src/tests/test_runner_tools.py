"""What each lane's Claude Code runs are offered, and that none loads memory
([[obsidianai-lane-tools]], [[obsidianai-auto-memory-off]]).

Until 2026-09-16 the runner passed --allowedTools under bypassPermissions, where it
restricts nothing, so every lane — the email briefing included — was offered every
tool, and auto-memory was on. Every agent run now happens in the agent's box (ADR-0095),
asked for with exactly the profile's tools, and the CLI's init event is checked against
them and against any memory; the one-turn calls the worker still runs offer none. These
tests pin Daniel's sets, what a boxed run asks for and how its end is read, the checks
the one-shots share, the one-shot helpers and the rule that nothing but the runner starts
the CLI.

The last test runs the CLI the worker runs (OBSIDIANAI_CLAUDE_CLI, set by the flake's
obsidianai-tests check) — the box's guest runs the same package — logged out: the CLI
prints its init event — the offered tools, the memory it would load and whether it reports
to Datadog — before it fails "Not logged in", so the gate reads each lane's real offer on
every CLI version a press brings, with no network and no credential, and the run checks
the CLI's own word that its telemetry is off ([[claude-code-telemetry]]).
"""
import ast
import importlib.util
import json
import os
import types
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from claude import box, runner  # noqa: E402 — worker root on sys.path (conftest)
from handlers import create_room, speak_reply, transcribe  # noqa: E402
from vault_profiles import VaultProfile, load_profiles  # noqa: E402

_SRC = Path(__file__).resolve().parents[1]

# worker/vault/context.py is shadowed by the backend's `vault` package under the test
# path (test_ask_claude_readonly.py's note), so it is loaded by file, as test_git_ops is.
_spec = importlib.util.spec_from_file_location(
    "obsidianai_vault_context", _SRC / "worker" / "vault" / "context.py")
context = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(context)

# Daniel's sets (2026-09-15, the task's Log). Changing a lane's tools means changing
# this table too — on purpose. Task, the tool that starts agents, joined every set on
# 2026-11-08 (*"D1 all"*, [[obsidianai-box-agents]]); the CLI's init event names it Task.
CHAT = ["Bash", "Edit", "Glob", "Grep", "Read", "Task", "WebFetch", "WebSearch", "Write"]
RECORDING = ["Bash", "Edit", "Glob", "Grep", "Read", "Task", "Write"]   # "bash can stay"; no web
EMAIL = ["Edit", "Glob", "Grep", "Read", "Task", "Write"]              # "disallow everything not directly needed"
SETTLED = {
    "daily": CHAT, "dnd": CHAT, "infra": CHAT, "research_de": CHAT,   # research_de: Daniel 2026-09-24
    "avernus": RECORDING, "pirates": RECORDING, "dm_analysis": RECORDING,
    "meetings": RECORDING,
    "briefing": EMAIL,
}

_CONFIG = types.SimpleNamespace(claude_code_path="claude")


def _shipped_profiles():
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or _SRC.parent / "config" / "vault-profiles.yaml")
    return load_profiles(shipped)


def _profile(**overrides):
    base = dict(
        id="daily", display_name="Daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/w", index_path="/i", system_prompt_file="daily.md",
    )
    base.update(overrides)
    return VaultProfile(**base)


# An init event that says nothing of the CLI's telemetry (no `analytics_disabled` key).
_UNSAID = object()


def _stream(tools, *, result="ok", is_error=False, memory=None, analytics=True):
    lines = []
    if tools is not None:
        init = {"type": "system", "subtype": "init", "tools": tools}
        if memory is not None:
            init["memory_paths"] = memory
        if analytics is not _UNSAID:
            init["analytics_disabled"] = analytics
        lines.append(init)
    lines.append({"type": "result", "subtype": "success", "is_error": is_error,
                  "result": result})
    return "".join(json.dumps(x) + "\n" for x in lines)


def _fake_run(captured, stdout, returncode=0, stderr=""):
    def fake(cmd, **kwargs):
        captured["cmd"] = cmd
        captured.update(kwargs)
        return types.SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)
    return fake


def _flag(cmd, name):
    return cmd[cmd.index(name) + 1]


def _in_box(stdout, *, exit_code=0, asked=None):
    """A stand-in for the box's turn (claude/box.py run_turn): the knobs it was asked with go into
    `asked`, and the CLI's stream comes back as the box sends it."""
    def run_turn(prompt, tree, **knobs):
        if asked is not None:
            asked.update(knobs, prompt=prompt, tree=tree)
        return box.BoxAnswer(stdout, exit_code, "", [], b"", {"end": "itself", "tree": "handed-back"})
    return run_turn


def _boxed(profile, stdout, **kw):
    return runner.run_claude_in_box("p", profile, b"TREE", conversation_id="c-1",
                                    session_id="123e4567-e89b-12d3-a456-426614174000", is_resume=False,
                                    run_turn=_in_box(stdout, **kw))


def _one():
    """The shared invocation (`_run`) the one-turn calls take, asking for no tools."""
    return runner._run(["claude"], max_turns=1, tools=runner.NO_TOOLS, env={}, timeout=7, label="t")


# --- the settled sets ----------------------------------------------------------------


def test_shipped_profiles_offer_the_settled_tools():
    offered = {p.id: sorted(p.tools) for p in _shipped_profiles()}
    assert offered == SETTLED


def test_a_profile_that_names_no_tools_is_offered_none():
    assert _profile().tools == []


def test_the_retired_allowed_tools_key_is_refused():
    with pytest.raises(ValidationError, match="allowed_tools is retired"):
        _profile(allowed_tools=["Read"])


# --- the command and the offer check -------------------------------------------------


def test_a_boxed_run_asks_for_exactly_the_profile_tools_and_the_loop_catching_limit():
    # 500 turns and the box's 4-hour ceiling catch a run that loops; a long answer runs to its end
    # (Daniel 2026-09-24). No shipped profile brings back a cap of its own.
    asked = {}
    out = runner.run_claude_in_box(
        "the prompt", _profile(tools=["Bash", "Read"], content_subdir="vault"), b"TREE",
        conversation_id="c-1", session_id="123e4567-e89b-12d3-a456-426614174000", is_resume=True,
        model_override="opus", run_turn=_in_box(_stream(["Read", "Bash"]), asked=asked))[0]
    assert out == "ok"
    assert asked["tools"] == ["Bash", "Read"] and asked["max_turns"] == 500
    assert asked["model"] == "opus" and asked["effort"] == "max" and asked["cwd"] == "vault"
    assert asked["resume"] is True and asked["prompt"] == "the prompt" and asked["tree"] == b"TREE"
    assert [p.id for p in _shipped_profiles() if p.max_turns is not None] == []


def test_an_offer_wider_than_the_request_fails_the_run(monkeypatch):
    monkeypatch.setattr(runner.subprocess, "run", _fake_run({}, _stream(["Bash"])))
    with pytest.raises(RuntimeError, match="offered"):
        _one()
    with pytest.raises(RuntimeError, match="offered"):
        _boxed(_profile(tools=["Read"]), _stream(["Bash", "Read", "WebFetch"]))


def test_a_run_without_an_init_event_is_unread_not_fine(monkeypatch):
    monkeypatch.setattr(runner.subprocess, "run", _fake_run({}, _stream(None)))
    with pytest.raises(RuntimeError, match="unread"):
        _one()
    with pytest.raises(RuntimeError, match="unread"):
        _boxed(_profile(tools=["Read"]), _stream(None))


def test_a_run_that_failed_before_its_init_event_keeps_its_own_error(monkeypatch):
    monkeypatch.setattr(runner.subprocess, "run",
                        _fake_run({}, "", returncode=1, stderr="error: unknown option"))
    with pytest.raises(RuntimeError, match="unknown option"):
        _one()


def test_a_wrong_offer_outranks_a_failed_run(monkeypatch):
    stdout = json.dumps({"type": "system", "subtype": "init", "tools": ["Bash"]}) + "\n"
    monkeypatch.setattr(runner.subprocess, "run",
                        _fake_run({}, stdout, returncode=1, stderr="boom"))
    with pytest.raises(RuntimeError, match="offered"):
        _one()


# --- no auto-memory ------------------------------------------------------------------


def test_every_oneshot_turns_auto_memory_off(monkeypatch):
    # A boxed run's guest sets the same switch for its CLI (app/obsidianai-box/guest.nix), and
    # every run's init event is checked below.
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "0")   # the worker's own is never passed
    captured = {}
    monkeypatch.setattr(runner.subprocess, "run", _fake_run(captured, _stream([])))
    runner.run_claude_oneshot("p", "claude", model="haiku", timeout=5)
    assert captured["env"]["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"


def test_a_run_that_loaded_memory_fails(monkeypatch):
    memory = {"auto": "/conv/home/.claude/projects/-tree-vault/memory/"}
    monkeypatch.setattr(runner.subprocess, "run", _fake_run({}, _stream([], memory=memory)))
    with pytest.raises(RuntimeError, match="auto-memory must be off"):
        _one()
    with pytest.raises(RuntimeError, match="auto-memory must be off"):
        _boxed(_profile(tools=["Read"]), _stream(["Read"], memory=memory))


# --- no telemetry ([[claude-code-telemetry]]) -----------------------------------------


def test_the_oneshots_hand_on_the_units_telemetry_switch(monkeypatch):
    # The worker's unit sets it (app/obsidianai/container.nix; checks.claude-code-settings holds
    # the unit to it), and the curated environment hands it on, as it hands on nothing it does
    # not name. A boxed run's guest sets the same switch for its CLI (app/obsidianai-box/guest.nix).
    assert "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC" in runner._CLAUDE_ENV_PASSTHROUGH
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")
    captured = {}
    monkeypatch.setattr(runner.subprocess, "run", _fake_run(captured, _stream([])))
    runner.run_claude_oneshot("p", "claude", model="haiku", timeout=5)
    assert captured["env"]["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"


def test_a_run_that_started_with_telemetry_on_fails(monkeypatch):
    monkeypatch.setattr(runner.subprocess, "run", _fake_run({}, _stream([], analytics=False)))
    with pytest.raises(RuntimeError, match="telemetry on"):
        _one()
    with pytest.raises(RuntimeError, match="telemetry on"):
        _boxed(_profile(tools=["Read"]), _stream(["Read"], analytics=False))


def test_an_init_event_that_says_nothing_of_telemetry_fails_the_run(monkeypatch):
    # Unread, never fine: a CLI that stopped saying is not taken at its silence.
    monkeypatch.setattr(runner.subprocess, "run", _fake_run({}, _stream([], analytics=_UNSAID)))
    with pytest.raises(RuntimeError, match="telemetry on"):
        _one()
    with pytest.raises(RuntimeError, match="telemetry on"):
        _boxed(_profile(tools=["Read"]), _stream(["Read"], analytics=_UNSAID))


# --- how long a run may go, and how it ends ([[obsidianai-long-runs]]) ----------------

_INIT = {"type": "system", "subtype": "init", "tools": [], "model": "claude-opus-5-5",
         "analytics_disabled": True}
_TOOL = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}}
_DONE = {"type": "result", "subtype": "success", "is_error": False, "result": "ok"}


def _lines(*objs):
    return "".join(json.dumps(x) + "\n" for x in objs)


def _said(*texts):
    return {"type": "assistant",
            "message": {"content": [{"type": "text", "text": t} for t in texts]}}


def test_each_run_logs_the_model_its_alias_resolved_to(monkeypatch, caplog):
    # A press moved the `opus` alias to Opus 5.5 and nothing said so (2026-09-24);
    # the init event names the model, and the offer line logs it.
    with caplog.at_level("INFO", logger=runner.logger.name):
        _boxed(_profile(), _lines(_INIT, _DONE))
    assert "model claude-opus-5-5" in caplog.text


def test_a_finished_run_answers_with_everything_it_wrote(monkeypatch):
    # The progress notes a long run writes stay in the reply, ahead of the answer
    # (Daniel 2026-09-24: "i prefer to see everything").
    stdout = _lines(_INIT, _said("Still researching."), _TOOL, _said("The deck."),
                    {**_DONE, "result": "The deck."})
    reply, _answer = _boxed(_profile(), stdout)
    assert reply == "Still researching.\n\nThe deck."


def test_a_run_stopped_at_its_turn_limit_fails_with_what_it_wrote(monkeypatch):
    # 2026-09-24: two answers stopped at the old 25 turns, and their progress notes
    # were posted as the answer. A stopped run fails by name, carrying its text.
    stdout = _lines(_INIT, _said("Still researching."), _TOOL,
                    {"type": "result", "subtype": "error_max_turns", "is_error": True,
                     "num_turns": 501})
    with pytest.raises(runner.ClaudeStopped) as stopped:
        _boxed(_profile(), stdout, exit_code=1)
    assert str(stopped.value) == "Claude Code stopped at its 500-turn limit before finishing"
    assert stopped.value.text == "Still researching."


@pytest.mark.parametrize("result, returncode, reason", [
    # an error comes back as subtype "success" with is_error set (the logged-out CLI)
    ({"subtype": "success", "is_error": True, "terminal_reason": "api_error",
      "result": "Not logged in · Please run /login"}, 1,
     "Claude Code returned an error (api_error): Not logged in · Please run /login"),
    ({"subtype": "error_during_execution", "is_error": True}, 1,
     "Claude Code ended in error_during_execution"),
    ({"is_error": False, "result": "ok"}, 0,
     "Claude Code ended in a result line with no subtype"),
    ({"subtype": "success", "is_error": False, "result": "ok"}, 1,
     "Claude Code exited 1 after a success result"),
    (None, -9, "Claude Code ended without a result line (exit -9)"),    # killed mid-run
])
def test_a_run_that_did_not_end_in_success_fails_by_name(
        monkeypatch, result, returncode, reason):
    lines = [_INIT, _said("halfway")]
    if result is not None:
        lines.append({"type": "result", **result})
    with pytest.raises(runner.ClaudeStopped) as stopped:
        _boxed(_profile(), _lines(*lines), exit_code=returncode)
    assert str(stopped.value) == reason
    assert stopped.value.text.startswith("halfway")


def test_a_timed_out_run_fails_with_what_it_printed(monkeypatch):
    # subprocess.run leaves the output so far on the exception — as bytes even under
    # text=True (measured on the flake's python 3.13.15).
    printed = _lines(_INIT, _said("Still going."), _TOOL).encode()

    def fake(cmd, **kwargs):
        raise runner.subprocess.TimeoutExpired(cmd, kwargs["timeout"], output=printed)

    monkeypatch.setattr(runner.subprocess, "run", fake)
    with pytest.raises(runner.ClaudeStopped) as stopped:
        _one()
    assert str(stopped.value) == "Claude Code timed out after 7 s before finishing"
    assert stopped.value.text == "Still going."


# --- the one-shots -------------------------------------------------------------------


def test_the_oneshot_offers_nothing_and_passes_no_secret(monkeypatch):
    monkeypatch.setenv("MATRIX_ACCESS_TOKEN", "secret")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "the-agent-credential")
    captured = {}
    monkeypatch.setattr(runner.subprocess, "run",
                        _fake_run(captured, _stream([], result="  an answer \n")))
    assert runner.run_claude_oneshot("p", "claude", model="haiku", timeout=5) == "an answer"
    cmd = captured["cmd"]
    assert _flag(cmd, "--tools") == "" and _flag(cmd, "--max-turns") == "1"
    assert _flag(cmd, "--model") == "haiku" and "--effort" not in cmd
    assert "MATRIX_ACCESS_TOKEN" not in captured["env"]
    assert captured["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "the-agent-credential"
    assert captured["cwd"] is None                     # the worker's own cwd, as before


def test_the_oneshot_takes_an_effort_when_named(monkeypatch):
    # The briefing's spoken script runs at its profile's effort, a one-turn call like the rest.
    captured = {}
    monkeypatch.setattr(runner.subprocess, "run", _fake_run(captured, _stream([], result="script")))
    assert runner.run_claude_oneshot("p", "claude", model="opus", timeout=5, effort="max") == "script"
    assert _flag(captured["cmd"], "--effort") == "max" and _flag(captured["cmd"], "--tools") == ""
    assert _flag(captured["cmd"], "--max-turns") == "1" and captured["cwd"] is None


def test_the_oneshot_answers_with_the_final_text(monkeypatch):
    # Two text blocks and the result line that joins them: the one-shot returns what
    # --output-format json returned, not the blocks and the result stacked.
    answer = '{"title": "T", "context": "C"}'
    lines = [
        {"type": "system", "subtype": "init", "tools": [], "analytics_disabled": True},
        {"type": "assistant", "message": {"content": [
            {"type": "text", "text": '{"title": "T",'},
            {"type": "text", "text": ' "context": "C"}'}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": answer},
    ]
    stdout = "".join(json.dumps(x) + "\n" for x in lines)
    monkeypatch.setattr(runner.subprocess, "run", _fake_run({}, stdout))
    assert runner.run_claude_oneshot("p", "claude", model="opus", timeout=5) == answer


def test_the_oneshot_refuses_an_error_result_and_silence(monkeypatch):
    monkeypatch.setattr(runner.subprocess, "run",
                        _fake_run({}, _stream([], result="Not logged in", is_error=True),
                                  returncode=1))
    with pytest.raises(RuntimeError, match="failed"):
        runner.run_claude_oneshot("p", "claude", model="haiku", timeout=5)
    monkeypatch.setattr(runner.subprocess, "run", _fake_run({}, _stream([], result="")))
    with pytest.raises(RuntimeError, match="no text"):
        runner.run_claude_oneshot("p", "claude", model="haiku", timeout=5)


def _record_oneshot(monkeypatch, module, answer):
    calls = []

    def fake(prompt, claude_path, *, model, timeout):
        calls.append(model)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(module, "run_claude_oneshot", fake)
    return calls


def test_room_titles_come_from_the_oneshot(monkeypatch):
    calls = _record_oneshot(monkeypatch, create_room, '{"title": "T", "context": "C"}')
    assert create_room._extract_title_and_context("hi", _CONFIG) == {"title": "T", "context": "C"}
    assert calls == ["opus"]
    _record_oneshot(monkeypatch, create_room, RuntimeError("Claude Code failed: x"))
    assert create_room._extract_title_and_context("hi there", _CONFIG)["context"] == "hi there"


def test_voice_cleanup_comes_from_the_oneshot(monkeypatch):
    calls = _record_oneshot(monkeypatch, transcribe, "Clean text.")
    assert transcribe.cleanup_for_display("um clean text", _CONFIG) == "Clean text."
    assert calls == ["haiku"]
    _record_oneshot(monkeypatch, transcribe, RuntimeError("Claude Code returned no text"))
    assert transcribe.cleanup_for_display("um raw", _CONFIG) == "um raw"


def test_search_terms_come_from_the_oneshot(monkeypatch):
    calls = _record_oneshot(monkeypatch, context, '```json\n{"keywords": ["dragon"]}\n```')
    assert context.extract_search_terms_with_claude("the dragon?", None, "claude") == {
        "keywords": ["dragon"]}
    assert calls == ["sonnet"]
    _record_oneshot(monkeypatch, context, RuntimeError("Claude Code timed out after 30s"))
    assert context.extract_search_terms_with_claude("the dragon", None, "claude")[
        "keywords"] == ["dragon"]


def test_listening_versions_come_from_the_oneshot(monkeypatch):
    calls = _record_oneshot(monkeypatch, speak_reply, "A table, **told** as sentences.")
    assert speak_reply.listening_version("| a | b |", _CONFIG) == "A table, told as sentences."
    assert calls == ["opus"]
    # Its failure is the caller's to catch: the handler then reads the answer as written
    # (tests/test_speak_reply.py).
    _record_oneshot(monkeypatch, speak_reply, RuntimeError("Claude Code returned no text"))
    with pytest.raises(RuntimeError, match="no text"):
        speak_reply.listening_version("| a | b |", _CONFIG)


# --- nothing but the runner starts the CLI -------------------------------------------

# Flags only a Claude Code command line carries; a hand-built command elsewhere needs one.
_CLAUDE_FLAGS = {
    "--output-format", "--max-turns", "--permission-mode", "--tools",
    "--allowedTools", "--allowed-tools", "--disallowedTools", "--disallowed-tools",
    "--dangerously-skip-permissions", "--session-id",
}
_SPAWNS = {"run", "Popen", "call", "check_call", "check_output",
           "create_subprocess_exec", "create_subprocess_shell"}


def _sources():
    for path in sorted(_SRC.rglob("*.py")):
        rel = path.relative_to(_SRC)
        if rel.parts[0] != "tests" and "__pycache__" not in rel.parts:
            yield rel, ast.parse(path.read_text(encoding="utf-8"))


def test_only_the_runner_starts_claude():
    runner_rel = Path("worker/claude/runner.py")
    found = []
    for rel, tree in _sources():
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and rel != runner_rel and node.value in _CLAUDE_FLAGS):
                found.append(f"{rel}:{node.lineno} builds a command with {node.value}")
            if (isinstance(node, ast.Constant) and node.value in ("--allowedTools", "--allowed-tools")):
                found.append(f"{rel}:{node.lineno} passes {node.value}, which restricts nothing")
            if (isinstance(node, ast.Call) and rel != runner_rel and node.args
                    and getattr(node.func, "attr", getattr(node.func, "id", None)) in _SPAWNS
                    and "claude" in ast.unparse(node.args[0]).lower()):
                found.append(f"{rel}:{node.lineno} starts the CLI itself")
    assert [str(r) for r, _ in _sources()], "the scan read no source"
    assert found == []


# --- the real CLI, logged out (the gate) ---------------------------------------------

_CLI = os.environ.get("OBSIDIANAI_CLAUDE_CLI")


@pytest.mark.skipif(not _CLI, reason="OBSIDIANAI_CLAUDE_CLI unset (the flake check sets it)")
def test_the_real_cli_offers_each_lane_its_tools_and_no_memory(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))              # no login on disk
    for var in ("CLAUDE_CODE_OAUTH_TOKEN", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(var, raising=False)          # and none in the environment
    # The worker unit's telemetry switch as msa2 evaluates it (the flake check hands it in), set as
    # the unit sets it and handed on as the runner hands the unit's on: a unit that lost it reds the
    # runs below on the CLI's own word.
    unit_switch = os.environ.get("OBSIDIANAI_WORKER_TELEMETRY_SWITCH", "")
    if unit_switch:
        monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", unit_switch)
    else:
        monkeypatch.delenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", raising=False)

    seen, memories, telemetry = [], [], []
    real_offer, real_memory, real_telemetry = runner._check_offer, runner._check_memory, runner._check_telemetry

    def recording_offer(requested, offered):
        seen.append(offered)
        return real_offer(requested, offered)

    def recording_memory(memory_paths):
        memories.append(memory_paths)
        return real_memory(memory_paths)

    def recording_telemetry(analytics_disabled):
        telemetry.append(analytics_disabled)
        return real_telemetry(analytics_disabled)

    monkeypatch.setattr(runner, "_check_offer", recording_offer)
    monkeypatch.setattr(runner, "_check_memory", recording_memory)
    monkeypatch.setattr(runner, "_check_telemetry", recording_telemetry)

    for shipped in _shipped_profiles():
        cwd = tmp_path / shipped.id
        cwd.mkdir()
        seen.clear()
        memories.clear()
        telemetry.clear()
        # The invocation a boxed run's guest builds (app/obsidianai-box/job/box_job.py
        # `turn_argv`, the shape of runner.py `_command`). It never reached the API, and the
        # CLI's error result names how it ended in the CLI's own words — the shape of every
        # stopped run, read on each press.
        cmd = runner._command(_CLI, "hi", model="haiku", tools=shipped.tools, max_turns=1)
        out = runner._run(cmd + ["--session-id", str(uuid.uuid4())], max_turns=1, tools=shipped.tools,
                          env=runner._claude_env(), timeout=120, label=shipped.id, cwd=str(cwd))
        assert "returned an error" in out.ending and "Not logged in" in out.ending, shipped.id
        assert [sorted(x) for x in seen] == [SETTLED[shipped.id]], shipped.id
        assert memories == [None], (shipped.id, memories)
        assert telemetry == [True], (shipped.id, telemetry)

    seen.clear()                                        # the one-shots' shape
    memories.clear()
    telemetry.clear()
    with pytest.raises(RuntimeError, match="Not logged in"):
        runner.run_claude_oneshot("hi", _CLI, model="haiku", timeout=120)
    assert seen == [[]] and memories == [None] and telemetry == [True]
    assert not list(home.glob(".claude/projects/*/memory")), "a run created a memory dir"

    # Without the switch the same CLI starts with its telemetry on — no managed settings stand in
    # for it where the gate builds — and the run fails on the CLI's own word, before it could pass
    # as work: the check's red, fired on every CLI version a press brings. The gate builds outside
    # a sandbox, so this one run's way out is a proxy on a port nothing answers, which the CLI asks
    # for every host it reaches, Datadog's intakes among them (the rig's records, 2026-10-13):
    # whatever it would report goes nowhere.
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC")
    dead = "http://127.0.0.1:9"
    telemetry.clear()
    cmd = runner._command(_CLI, "hi", model="haiku", tools=runner.NO_TOOLS, max_turns=1)
    with pytest.raises(RuntimeError, match="telemetry on"):
        runner._run(cmd, max_turns=1, tools=runner.NO_TOOLS, timeout=120, label="no switch",
                    env=dict(runner._claude_env(), HTTPS_PROXY=dead, HTTP_PROXY=dead, https_proxy=dead,
                             http_proxy=dead))
    assert telemetry == [False]
