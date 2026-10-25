"""Headless Claude Code invocation — the shared subprocess runner.

Lifted out of handlers/ask_claude.py so every job type shares ONE place
that builds the CLI command, curates the subprocess environment, and parses
the stream-json output. The chat assistant (ask_claude), the agentic
recording and briefing jobs call `run_claude_code`; they differ only in the
assembled prompt, the per-profile knobs, and the timeout. The small one-turn
calls (a room's title, a chat's search terms, a voice message's display text,
an answer's listening version, the briefing's spoken script) call `run_claude_oneshot`.
Nothing else starts the CLI (tests/test_runner_tools.py holds that). A profile that runs
in the agent's box (`box_paths`, ADR-0095) — a room's or a headless lane's — calls
`run_claude_in_box`: the same knobs, the CLI started in a small VM of its own by msa2
(claude/box.py), its stream read here the same way.

The cwd is `profile.agent_cwd`, so Claude operates inside that vault
and its Read/Write/Edit/Glob/Grep tools see the campaign content directly.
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
from config import Settings
from usage_gate import FABLE_MODEL, FALLBACK_MODEL
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

# The turn limit and the per-call timeout catch a run that loops or hangs; they are not
# a budget (Daniel 2026-09-24, [[obsidianai-long-runs]]). A long answer runs to its end,
# and a run that reaches either one fails by name (ClaudeStopped). 25 turns and 30
# minutes were the bee1 port's numbers: on 2026-09-24 two deck-building answers ran into
# the 25 after a press moved the `opus` alias to Opus 5.5, which makes about one tool
# call per turn where Opus 5 often made several. The recording lanes pass the same 4 h
# (recording_job_timeout); at the 30-40 s a turn took that day, it sits near 500 turns.
DEFAULT_CLAUDE_TIMEOUT = 4 * 60 * 60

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
_CLAUDE_ENV_PASSTHROUGH = (
    "HOME", "PATH", "LANG", "LC_ALL", "USER", "SHELL", "TERM",
    "NODE_PATH", "NODE_OPTIONS", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    "CLAUDE_CODE_PATH", "CLAUDE_CODE_OAUTH_TOKEN",
    "TODOIST_API_TOKEN",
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
    unread or differs from `tools` (_check_offer), and on a run that loaded memory
    (_check_memory)."""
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
        logger.info("Claude Code offered (%s): %s; no memory; model %s",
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


def _read(stdout: str) -> _Stream:
    """Parse --output-format stream-json --verbose output, as far as it goes.

    stream-json captures ALL assistant text blocks across every turn. The plain
    --output-format json only returns the final text block in the `result` field,
    which loses intermediate text (questions, observations) that Claude outputs
    between tool calls — and Daniel reads all of it (2026-09-24: "i prefer to see
    everything"). The stream is one JSON object per line: the `system/init` event
    first (with the offered tools and the model), every text block from
    `type=assistant` messages, and the final `type=result` line for metadata and
    error detection. A run killed mid-way leaves a stream with no result line."""
    text_parts: list[str] = []
    result_meta: dict | None = None
    offered: object = None
    memory: object = None
    model: str | None = None

    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        obj_type = obj.get("type")

        if obj_type == "system" and obj.get("subtype") == "init":
            offered = obj.get("tools")
            memory = obj.get("memory_paths")
            model = obj.get("model")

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

    return _Stream(text_parts, result_meta, offered, memory, model)


def run_claude_code(
    prompt_text: str,
    config: Settings,
    profile: VaultProfile,
    fetch_log_path: str,
    *,
    mode: str | None = None,
    session_id: str | None = None,
    is_resume: bool = False,
    timeout: int = DEFAULT_CLAUDE_TIMEOUT,
    model_override: str | None = None,
    tools: Sequence[str] | None = None,
) -> str:
    """Run Claude Code CLI and return the response text.

    Per-profile overrides on `profile` (model, effort, max_turns) take
    precedence over the global defaults. The run is offered exactly `tools`
    when given, else the profile's own `tools`. The cwd is `profile.agent_cwd` — the vault INSIDE
    the clone (content_subdir; `vault/` for the chat profiles, the clone root
    for the headless lanes) — so the prompts' vault-root-relative paths
    (`journal/`, `content/NPC/`, `_plans/`, `_infra/`) resolve where the
    publish job reads them.

    `timeout` is the per-call subprocess timeout in seconds — chat jobs use
    DEFAULT_CLAUDE_TIMEOUT; the recording jobs pass recording_job_timeout.

    Returns every text block the run wrote. Raises ClaudeStopped when the run did
    not end in success — its turn limit, its timeout, an error result, no result
    line — carrying that text, so a stopped run fails by name instead of passing
    what it had written as the answer.

    fetch_log_path is exported as WEB_FETCH_LOG so safe-curl writes per-fetch
    audit lines to a job-scoped file the caller reads after Claude finishes.
    (Jobs that don't grant a fetch tool simply never write it.)

    mode is passed through from the job payload but does not affect the
    CLI flags — plan mode is enforced via prompt instructions, not
    --permission-mode. bypassPermissions is always used for headless
    operation, so no permission rule decides anything here: `--tools` is the
    curation layer.
    """
    # model_override: the caller already resolved the model (ask_claude — its
    # room footer must report the same choice this call runs with, so it
    # resolves once and passes the literal). Others resolve here.
    model = model_override or resolve_model(profile)
    effort = profile.effort or DEFAULT_EFFORT
    max_turns = profile.max_turns or DEFAULT_MAX_TURNS
    offer = tuple(profile.tools if tools is None else tools)
    source = (
        "room" if model_override
        else ("pin" if profile.model else "floating")
    )
    logger.info(
        "Running claude (vault=%s model=%s [%s] effort=%s turns=%d timeout=%ds)",
        profile.id, model, source, effort, max_turns, timeout,
    )

    cmd = _command(
        config.claude_code_path, prompt_text,
        model=model, tools=offer, max_turns=max_turns, effort=effort,
    )

    if session_id:
        if is_resume:
            cmd.extend(["--resume", session_id])
        else:
            cmd.extend(["--session-id", session_id])

    outcome = _run(
        cmd,
        max_turns=max_turns,
        tools=offer,
        env=_claude_env(WEB_FETCH_LOG=fetch_log_path, VAULT_ID=profile.id),
        timeout=timeout,
        label=f"vault={profile.id}",
        cwd=str(profile.agent_cwd),
    )
    if outcome.ending:
        raise ClaudeStopped(f"Claude Code {outcome.ending}", outcome.text)
    # Zero exit but no text — shouldn't happen, but handle it
    return outcome.text or "(no response)"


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
    """The agent's turn in a box of its own (ADR-0095): the knobs run_claude_code gives the CLI —
    the model, the effort, the turn limit, the profile's tools, the conversation's session — handed
    to msa2's launcher with the prompt, the vault copy `tree` and the copy of a chat room's read-only
    `mounts` (handback.export_mounts; b"" for a room with none), and the CLI's stream read the same
    way: the offer checked, no memory, and a run that did not end in success failing by name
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
    logger.info("Claude Code offered (box, vault=%s): %s; no memory; model %s",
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
