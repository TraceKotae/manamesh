"""Headless Claude Code invocation — the shared subprocess runner.

Lifted out of handlers/ask_claude.py so every job type shares ONE place
that reads the CLI's stream-json output. Every agent run — the chat assistant
(ask_claude), the agentic recording and briefing jobs — calls `run_claude_in_box`:
the CLI started in a small VM of its own by msa2 (claude/box.py, ADR-0095), with the
profile's knobs, its stream read here. The small one-turn calls (a room's title, a
chat's search terms, a voice message's display text, an answer's listening version,
the briefing's spoken script) call `run_claude_oneshot`, the one CLI this container
still starts — with no tool (ADR-0095 §1). Nothing else starts the CLI
(tests/test_runner_tools.py holds that).

The WHOLE assembled prompt (system prompt + entity index + task) is passed as
the single `-p` argument — there is no separate --system-prompt.
"""
import json
import logging
import os
import subprocess
import time
from collections.abc import Sequence
from typing import NamedTuple

from claude import box
from usage_gate import FABLE_MODEL, FALLBACK_MODEL
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

# The turn limit and the box's 4-hour ceiling (hosts/msa2/obsidianai-box.nix) catch a run that
# loops or hangs; they are not a budget (Daniel 2026-09-24, [[obsidianai-long-runs]]). A long
# answer runs to its end, and a run that reaches either one fails by name (ClaudeStopped). 25
# turns and 30 minutes were the bee1 port's numbers: on 2026-09-24 two deck-building answers ran
# into the 25 after a press moved the `opus` alias to Opus 5.5, which makes about one tool call
# per turn where Opus 5 often made several; at the 30-40 s a turn took that day, 4 h sits near
# 500 turns.

# Default Claude Code knobs. Per-profile overrides on VaultProfile (model,
# effort, max_turns) take precedence when set; no shipped profile sets max_turns.
# Tools have no default: a run is offered what its profile names, and nothing
# when it names nothing.
DEFAULT_MODEL = "opus"
DEFAULT_EFFORT = "max"
DEFAULT_MAX_TURNS = 500

# Model resolution (ADR-0050/0051). main() wires the worker's UsageGate here
# at startup; without one (tests, early startup) resolution degrades to the
# ungated mapping. Precedence:
#   requested "opus"          -> opus, no gating (a room switched off Fable).
#   requested "fable"         -> the gate's pick_model: Fable, FORCED to opus
#                                above the 95% scoped-week bar (room choice
#                                does not bypass the guard — ADR-0051).
#   no request, profile pin   -> the pin (recording profiles, briefing: opus).
#   no request, no pin        -> pick_model (the fable-first floating default).
_usage_gate = None


def set_usage_gate(gate) -> None:
    global _usage_gate
    _usage_gate = gate


def fable_week() -> float | None:
    """Scoped Fable-week % for the room footer; None when unknown/no gate."""
    return _usage_gate.fable_utilization() if _usage_gate else None


def resolve_model(profile: VaultProfile, requested: str | None = None) -> str:
    if requested == "opus":
        return FALLBACK_MODEL
    if requested == "fable":
        return _usage_gate.pick_model() if _usage_gate else FABLE_MODEL
    if profile.model:
        return profile.model
    if _usage_gate is not None:
        return _usage_gate.pick_model()
    return DEFAULT_MODEL


# What a run is offered, by tool name ([[obsidianai-lane-tools]], Daniel's sets in
# config/vault-profiles.yaml). `--tools` is the flag that limits the offer:
# `--allowedTools`, which this runner passed until 2026-09-16, restricts nothing under
# bypassPermissions (measured on 2.1.270), so every lane was offered every tool. The
# CLI's init event names what it offered, and every run checks it against the request.
NO_TOOLS: tuple[str, ...] = ()

# Only pass through variables Claude Code actually needs — spreading all of
# os.environ would leak MATRIX_ACCESS_TOKEN, the git write tokens, the NetBird
# mesh setup key, etc. CLAUDE_CODE_OAUTH_TOKEN is the subscription auth (the
# long-lived `claude setup-token`); without it the subprocess falls back to a
# stale on-disk OAuth login and fails with HTTP 401.
# CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC is the unit's switch for no telemetry or error
# reports to Datadog ([[claude-code-telemetry]], app/obsidianai/container.nix); the
# container's managed settings say the same, and each run's init event proves it
# (_check_telemetry).
_CLAUDE_ENV_PASSTHROUGH = (
    "HOME", "PATH", "LANG", "LC_ALL", "USER", "SHELL", "TERM",
    "NODE_PATH", "NODE_OPTIONS", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    "CLAUDE_CODE_PATH", "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
)


def _claude_env(**extra: str) -> dict[str, str]:
    env = {k: os.environ[k] for k in _CLAUDE_ENV_PASSTHROUGH if k in os.environ}
    # No auto-memory for any run ([[obsidianai-auto-memory-off]], Daniel): the vault is the
    # assistant's only memory. The variable beats a settings file's autoMemoryEnabled
    # (measured on 2.1.270), and each run's init event proves it (_check_memory).
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    env.update(extra)
    return env


def _command(
    claude_path: str,
    prompt_text: str,
    *,
    model: str,
    tools: Sequence[str],
    max_turns: int,
    effort: str | None = None,
) -> list[str]:
    """The invocation every run shares: headless stream-json, bypassPermissions
    (nothing ever asks), and exactly `tools` on offer — an empty value offers
    none. The prompt stays ahead of the options: --tools takes a variadic value."""
    cmd = [
        claude_path,
        "-p", prompt_text,
        "--output-format", "stream-json",
        "--verbose",
        "--model", model,
    ]
    if effort:
        cmd += ["--effort", effort]
    cmd += [
        "--max-turns", str(max_turns),
        "--permission-mode", "bypassPermissions",
        "--tools", ",".join(tools),
    ]
    return cmd


def _check_offer(requested: Sequence[str], offered: object) -> list[str]:
    """The init event is the run's own record of what it was offered. A run that
    printed none is unread, and one offered other tools than it asked for fails
    loudly instead of passing as work."""
    if not isinstance(offered, list):
        raise RuntimeError(
            "Claude Code printed no init event — the tools this run was offered are unread"
        )
    want, got = sorted(set(requested)), sorted(set(offered))
    if got != want:
        logger.error("Claude Code offered %s where %s was requested", got, want)
        raise RuntimeError(f"Claude Code offered {got}, not the requested {want}")
    return got


def _check_memory(memory_paths: object) -> None:
    """The init event names the memory directories a run loads (`memory_paths`); with
    auto-memory off it names none. A run that names one fails instead of passing as work."""
    if memory_paths:
        logger.error("Claude Code ran with memory %s", memory_paths)
        raise RuntimeError(
            f"Claude Code ran with memory {memory_paths} — auto-memory must be off"
        )


def _check_telemetry(analytics_disabled: object) -> None:
    """The init event says whether a run reports how it is used to Datadog
    (`analytics_disabled`, [[claude-code-telemetry]]): true when the switch reached the
    CLI, by the container's managed settings or the variable handed on above — in the
    box, by its job's environment. A run that started with telemetry on, or whose init
    event says nothing of it, fails instead of passing as work."""
    if analytics_disabled is not True:
        logger.error("Claude Code ran with telemetry on (analytics_disabled=%r)", analytics_disabled)
        raise RuntimeError(
            f"Claude Code ran with telemetry on (analytics_disabled={analytics_disabled!r})"
            " — CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC must reach it"
        )


class ClaudeStopped(RuntimeError):
    """A run that did not end in success: it reached its turn limit or its timeout,
    returned an error result, or ended without saying how. str() is the one-line reason
    — what a job's error keeps, and what the wall shows (recording-stats reads an
    error's last line, the hub its first). `text` is everything the run wrote before it
    stopped, for a chat room to show under the reason (handlers/ask_claude.py)."""

    def __init__(self, reason: str, text: str = "") -> None:
        super().__init__(reason)
        self.text = text


class _Stream(NamedTuple):
    text_parts: list[str]   # every text block, in order
    result: dict | None     # the result line; None when the run printed none
    offered: object         # the init event's tools; None when it printed none
    memory: object          # the init event's memory_paths
    analytics: object       # the init event's analytics_disabled
    model: str | None       # the init event's model: what the alias resolved to


class _Outcome(NamedTuple):
    text: str    # every text block, joined — a room's reply ("" when none)
    final: str   # the result line's own text — what --output-format json returned
    ending: str  # how the run ended when that was not success ("" when it was)

    @property
    def ok(self) -> bool:
        return not self.ending


def _ending(result: dict | None, returncode: int, max_turns: int) -> str:
    """How a run ended, in words, when that was not success; "" when it was. The result
    line is the run's own record of its ending: a run that printed none is unread, never
    fine, and a subtype this code does not know is a refusal. An error comes back as
    subtype "success" with is_error set (the logged-out CLI, measured on 2.1.280)."""
    if result is None:
        return f"ended without a result line (exit {returncode})"
    subtype = result.get("subtype")
    if subtype == "error_max_turns":
        return f"stopped at its {max_turns}-turn limit before finishing"
    if subtype != "success":
        return f"ended in {subtype}" if subtype else "ended in a result line with no subtype"
    if result.get("is_error"):
        why = result.get("terminal_reason")
        said = (result.get("result") or "").strip().splitlines()
        return ("returned an error" + (f" ({why})" if why else "")
                + (f": {said[0][:200]}" if said else ""))
    if returncode != 0:
        return f"exited {returncode} after a success result"
    return ""


def _run(
    cmd: list[str],
    *,
    max_turns: int,
    tools: Sequence[str],
    env: dict[str, str],
    timeout: int,
    label: str,
    cwd: str | None = None,
) -> _Outcome:
    """Run one invocation and return what it said (_Outcome), `ending` naming how it
    ended when that was not success.

    Raises ClaudeStopped on a timeout (with what the run printed before it was
    killed); RuntimeError on a failed run that printed no text, on an offer that is
    unread or differs from `tools` (_check_offer), on a run that loaded memory
    (_check_memory), and on one that started with telemetry on (_check_telemetry)."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
            env=env,
        )
    except subprocess.TimeoutExpired as expired:
        # What the run printed before the kill rides the exception — as bytes even
        # under text=True (measured on the flake's python 3.13.15).
        printed = expired.stdout or b""
        if isinstance(printed, bytes):
            printed = printed.decode("utf-8", "replace")
        raise ClaudeStopped(
            f"Claude Code timed out after {timeout} s before finishing",
            "\n\n".join(_read(printed).text_parts),
        ) from None

    stream = _read(result.stdout)
    text_parts = stream.text_parts

    # A run that printed nothing fails here, in its own words. One that printed text and
    # then ended in anything but success returns it with its `ending` — the caller
    # decides what the failure is.
    failed = not text_parts and result.returncode != 0
    if failed:
        logger.error(
            "Claude Code failed (rc=%d): stderr=%r stdout=%r",
            result.returncode,
            result.stderr[:1000],
            result.stdout[:2000],
        )
    # A wrong offer outranks the failure; a run that failed before its init
    # event has no offer to read and says why in its own words.
    if stream.offered is not None or not failed:
        got = _check_offer(tools, stream.offered)
        _check_memory(stream.memory)
        _check_telemetry(stream.analytics)
        logger.info("Claude Code offered (%s): %s; no memory; no telemetry; model %s",
                    label, ", ".join(got) or "no tools", stream.model)
    if failed:
        err_msg = (
            result.stderr.strip() or result.stdout.strip() or "(no output)"
        )
        raise RuntimeError(f"Claude Code failed: {err_msg[:500]}")

    return _Outcome(
        text="\n\n".join(text_parts),
        final=(stream.result or {}).get("result") or "",
        ending=_ending(stream.result, result.returncode, max_turns),
    )


def _agent_line(started: dict, status: str | None = None) -> str:
    """The reply's line for an agent the run started ([[obsidianai-box-agents]], Daniel's D2 "a"): its
    kind and the task it was given, and how it ended when that was not done."""
    line = f"🤖 {started.get('subagent_type') or 'agent'} — {started.get('description') or 'no description'}"
    if status and status != "completed":
        line += f" ({status} before it finished)" if status in ("stopped", "killed") else f" ({status})"
    return line


def _read(stdout: str) -> _Stream:
    """Parse --output-format stream-json --verbose output, as far as it goes.

    stream-json captures ALL assistant text blocks across every turn. The plain
    --output-format json only returns the final text block in the `result` field,
    which loses intermediate text (questions, observations) that Claude outputs
    between tool calls — and Daniel reads all of it (2026-09-24: "i prefer to see
    everything"). The stream is one JSON object per line: the `system/init` event
    first (with the offered tools and the model) — again before each turn a
    background command or agent starts — every text block from `type=assistant`
    messages, and the final `type=result` line for metadata and error detection. A
    run killed mid-way leaves a stream with no result line.

    An agent the run starts (Claude Code's subagents, [[obsidianai-box-agents]]) writes
    into the same stream, each of its lines marked with the `parent_tool_use_id` of the
    call that started it; the run's own lines carry null. None of an agent's text is the
    reply: the agent reports to the run, which answers from it (Daniel, 2026-11-08: "D2
    a"). In its place the reply has one line for each agent the run itself started, from
    the CLI's own record — `system/task_started` of a `local_agent` at spawn depth 1 —
    and that line says so when its `task_notification` ends it any other way than done
    (measured on 2.1.318 against a stand-in API: an agent's text reaches the stream when
    it runs in the background and not when it runs in the foreground)."""
    text_parts: list[str] = []
    result_meta: dict | None = None
    offered: object = None
    memory: object = None
    analytics: object = None
    model: str | None = None
    agents: dict[str, tuple[int, dict]] = {}   # an agent's tool_use_id -> its line's place, its start

    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        obj_type = obj.get("type")
        if obj_type in ("assistant", "user") and obj.get("parent_tool_use_id") is not None:
            continue   # an agent's own line: what it says goes to the run, not the room

        if obj_type == "system" and obj.get("subtype") == "init":
            offered = obj.get("tools")
            memory = obj.get("memory_paths")
            analytics = obj.get("analytics_disabled")
            model = obj.get("model")

        elif (obj_type == "system" and obj.get("subtype") == "task_started"
              and obj.get("task_type") == "local_agent" and obj.get("spawn_depth") == 1
              and isinstance(obj.get("tool_use_id"), str) and obj["tool_use_id"] not in agents):
            agents[obj["tool_use_id"]] = (len(text_parts), obj)
            text_parts.append(_agent_line(obj))

        elif (obj_type == "system" and obj.get("subtype") == "task_notification"
              and isinstance(obj.get("tool_use_id"), str) and obj["tool_use_id"] in agents):
            at, started = agents[obj["tool_use_id"]]
            text_parts[at] = _agent_line(started, obj.get("status") if isinstance(obj.get("status"), str) else None)

        elif obj_type == "assistant":
            for block in obj.get("message", {}).get("content", []):
                if block.get("type") == "text" and block.get("text", "").strip():
                    text_parts.append(block["text"])
                elif (
                    block.get("type") == "tool_use"
                    and block.get("name") == "AskUserQuestion"
                ):
                    # Claude asked questions via the interactive prompt
                    # tool. Render them as readable text so they appear
                    # in the Matrix response.
                    rendered = _render_ask_user_question(block.get("input", {}))
                    if rendered:
                        text_parts.append(rendered)

        elif obj_type == "result":
            result_meta = obj
            # The result line may also contain a final text in "result"
            # that isn't in a prior assistant message (single-turn case).
            result_text = obj.get("result", "")
            if result_text and result_text not in text_parts:
                text_parts.append(result_text)

    return _Stream(text_parts, result_meta, offered, memory, analytics, model)


# A boxed run's answer goes into its room at once when the CLI is still running this long after it:
# a command the agent left running holds the CLI open after its answer, for one more turn once the
# command is over, and the launcher's backstop ends a run held too long (ADR-0095 §7). A CLI leaves
# a second or two after its last answer (1.4 s in the rig, 2026-10-23), so nearly every run still
# posts one reply, at its end.
HOLD_S = 10


class _Held:
    """A boxed run's answers as its lines bring them (box.ask's `on_line` and `tick`): an answer the
    CLI is still running HOLD_S after is handed to `post` — the text blocks since the last one posted,
    read the way `_read` reads the stream — and `posted` counts the run's text blocks the room has;
    the rest come with the run's end. An answer with no text (the empty result a resumed conversation
    opens with) is never posted, and a post that fails leaves its blocks for the end. The CLI's exit
    is the guest job's own line: after it, nothing is posted early."""

    def __init__(self, post, hold: float | None = None, clock=time.monotonic) -> None:
        self.post, self.clock = post, clock
        self.hold = HOLD_S if hold is None else hold
        self.lines: list[str] = []         # the CLI's own lines so far
        self.posted = 0                    # how many of the run's text blocks the room has
        self.since: float | None = None    # when an answer came that the CLI has not left after
        self.left = False

    def line(self, obj: dict) -> None:
        raw = obj.get("out")
        if not isinstance(raw, str) or self.left:
            return
        try:
            cli = json.loads(raw)
        except ValueError:
            cli = None
        if isinstance(cli, dict) and cli.get("job") == "cli-exit" and "type" not in cli:
            self.left, self.since = True, None
            return
        self.lines.append(raw)
        if (isinstance(cli, dict) and cli.get("type") == "result"
                and isinstance(cli.get("result"), str) and cli["result"].strip()):
            self.since = self.clock()

    def tick(self) -> None:
        if self.since is None or self.left or self.clock() - self.since < self.hold:
            return
        self.since = None
        parts = _read("\n".join(self.lines)).text_parts
        text = "\n\n".join(parts[self.posted:]).strip()
        if not text:
            return
        try:
            ok = self.post(text)
        except Exception:   # the answer still comes with the run's end
            logger.exception("Posting an answer while its run stays open failed")
            ok = False
        if ok:
            self.posted = len(parts)
            logger.info("Posted an answer while its run stays open (%d characters)", len(text))


def _backstop_reason(end: dict) -> str:
    """A run the launcher's backstop ended, in the words its room and the job's error get (Daniel,
    2026-10-24: a run ended there keeps nothing — *"as recommended, keep nothing"*)."""
    seconds = end.get("backstop")
    after = (f"{round(seconds / 60)} minutes after its first answer"
             if isinstance(seconds, (int, float)) and seconds > 0 else "after its first answer")
    return (f"the run was ended at its backstop, {after}, with a command it left running still going — "
            "nothing this run wrote was kept, and your next message continues the conversation")


def run_claude_in_box(
    prompt_text: str,
    profile: VaultProfile,
    tree: bytes,
    *,
    conversation_id: str,
    session_id: str,
    is_resume: bool,
    model_override: str | None = None,
    run_turn=None,
    post=None,
    mounts: bytes = b"",
) -> tuple[str, box.BoxAnswer]:
    """The agent's turn in a box of its own (ADR-0095): the CLI's knobs —
    the model, the effort, the turn limit, the profile's tools, the conversation's session — handed
    to msa2's launcher with the prompt, the vault copy `tree` and the copy of a chat room's read-only
    `mounts` (handback.export_mounts; b"" for a room with none), and the CLI's stream read the same
    way: the offer checked, no memory, no telemetry, and a run that did not end in success failing by name
    (ClaudeStopped, with what it wrote). Returns every text block and the box's answer — its
    fetched lines, its tree. The box's own failures (refused, not given) raise box.BoxError.

    `post`, when given, takes an answer the run stays open after (`_Held`) and says whether the room
    got it; the text returned, and a stop's, is then what came after the last one posted — "" when
    nothing did."""
    model = model_override or resolve_model(profile)
    effort = profile.effort or DEFAULT_EFFORT
    max_turns = profile.max_turns or DEFAULT_MAX_TURNS
    offer = tuple(profile.tools)
    logger.info("Running claude in a box (vault=%s model=%s effort=%s turns=%d conversation=%s %s)",
                profile.id, model, effort, max_turns, conversation_id,
                "resume" if is_resume else "new session")
    held = _Held(post) if post else None
    answer = (run_turn or box.run_turn)(
        prompt_text, tree, profile=profile.id, conversation=conversation_id, run=box.new_run_id(),
        model=model, effort=effort, max_turns=max_turns, tools=list(offer), session=session_id,
        resume=is_resume, cwd=profile.content_subdir, mounts=mounts,
        on_line=held.line if held else None, tick=held.tick if held else None,
    )
    stream = _read(answer.stream)
    posted = held.posted if held else 0
    text = "\n\n".join(stream.text_parts[posted:])
    if stream.offered is None and not stream.text_parts:
        raise RuntimeError(
            "Claude Code in the box printed nothing"
            + (f": {answer.stderr.strip()[-300:]}" if answer.stderr.strip() else "")
        )
    got = _check_offer(offer, stream.offered)
    _check_memory(stream.memory)
    _check_telemetry(stream.analytics)
    logger.info("Claude Code offered (box, vault=%s): %s; no memory; no telemetry; model %s",
                profile.id, ", ".join(got) or "no tools", stream.model)
    if answer.end.get("end") == "outside":
        if answer.end.get("clock") == "backstop":
            raise ClaudeStopped(_backstop_reason(answer.end), text)
        raise ClaudeStopped(f"the box was ended before the run finished: {answer.end.get('why')}", text)
    ending = _ending(stream.result, answer.exit_code if answer.exit_code is not None else -1, max_turns)
    if ending:
        raise ClaudeStopped(f"Claude Code {ending}", text)
    if posted:
        return text, answer
    return text or "(no response)", answer


def run_claude_oneshot(
    prompt_text: str, claude_path: str, *, model: str, timeout: int, effort: str | None = None,
) -> str:
    """One turn and no tools — the small calls: a room's title (create_room), a
    chat's search terms (vault/context.py), a voice message's display text
    (transcribe.py), an answer's listening version (speak_reply.py), the briefing's
    spoken script (briefing.py, at its profile's effort). The curated environment,
    the worker's own cwd — never a vault's, whose settings the CLI would read — and
    the CLI's default effort unless `effort` names one. ADR-0095 §1 keeps these
    calls in the worker: they offer no tool. Returns the stripped final answer (the
    result line, as the json output these calls used to parse); raises RuntimeError
    when the run failed or said nothing, and each caller keeps its own fallback."""
    cmd = _command(claude_path, prompt_text, model=model, tools=NO_TOOLS, max_turns=1,
                   effort=effort)
    outcome = _run(
        cmd, max_turns=1, tools=NO_TOOLS, env=_claude_env(), timeout=timeout,
        label=f"one-shot {model}",
    )
    if not outcome.ok:
        raise RuntimeError(f"Claude Code failed: {(outcome.final or outcome.text)[:200]}")
    answer = (outcome.final or outcome.text).strip()
    if not answer:
        raise RuntimeError("Claude Code returned no text")
    return answer


def _render_ask_user_question(input_data: dict) -> str:
    """Render an AskUserQuestion tool_use block as readable markdown.

    Claude's interactive AskUserQuestion tool emits structured questions
    with headers, options, and descriptions. Since the bot is non-
    interactive, we render these into text so they appear in the Matrix
    response and the user can answer naturally.
    """
    questions = input_data.get("questions", [])
    if not questions:
        # Single-question form (question at top level)
        q = input_data.get("question", "")
        return q if q else ""

    parts: list[str] = []
    for q in questions:
        header = q.get("header", "")
        question = q.get("question", "")
        line = f"**{header}:** {question}" if header else question
        parts.append(line)

        options = q.get("options", [])
        for opt in options:
            label = opt.get("label", "")
            desc = opt.get("description", "")
            if desc:
                parts.append(f"- **{label}** — {desc}")
            else:
                parts.append(f"- {label}")

        parts.append("")  # blank line between questions

    return "\n".join(parts).rstrip()
