"""Headless Claude Code invocation — the shared subprocess runner.

Lifted out of handlers/ask_claude.py so every job type shares ONE place
that builds the CLI command, curates the subprocess environment, and parses
the stream-json output. The chat assistant (ask_claude), the agentic
recording and briefing jobs call `run_claude_code`; they differ only in the
assembled prompt, the per-profile knobs, and the timeout. The small one-turn
calls (a room's title, a chat's search terms, a voice message's display text)
call `run_claude_oneshot`. Nothing else starts the CLI
(tests/test_runner_tools.py holds that).

The cwd is `profile.agent_cwd`, so Claude operates inside that vault
and its Read/Write/Edit/Glob/Grep tools see the campaign content directly.
The WHOLE assembled prompt (system prompt + entity index + task) is passed as
the single `-p` argument — there is no separate --system-prompt.
"""
import json
import logging
import os
import subprocess
from collections.abc import Sequence
from typing import NamedTuple

from config import Settings
from usage_gate import FABLE_MODEL, FALLBACK_MODEL
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

# Default per-call timeout (seconds). Interactive chat jobs use this; the
# agentic recording jobs pass a much larger value (multi-turn read-then-merge
# over a whole transcript).
DEFAULT_CLAUDE_TIMEOUT = 1800  # 30 minutes

# Default Claude Code knobs. Per-profile overrides on VaultProfile (model,
# effort, max_turns) take precedence when set. Tools have no default: a run is
# offered what its profile names, and nothing when it names nothing.
DEFAULT_MODEL = "opus"
DEFAULT_EFFORT = "max"
DEFAULT_MAX_TURNS = 25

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
    "TODOIST_API_TOKEN", "WEB_ALLOWLIST_PATH",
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


class _Outcome(NamedTuple):
    text: str   # every text block, joined — a room's reply ("" when none)
    final: str  # the result line's own text — what --output-format json returned
    ok: bool    # exit 0 and no error result


def _run(
    cmd: list[str],
    *,
    tools: Sequence[str],
    env: dict[str, str],
    timeout: int,
    label: str,
    cwd: str | None = None,
) -> _Outcome:
    """Run one invocation and return what it said (_Outcome).

    Uses --output-format stream-json --verbose to capture ALL assistant text
    blocks across every turn. The plain --output-format json only returns
    the final text block in the `result` field, which loses intermediate
    text (questions, observations) that Claude outputs between tool calls.
    The stream-json format emits one JSON object per line: the `system/init`
    event first (with the offered tools), every text block from
    `type=assistant` messages, and the final `type=result` line for metadata
    and error detection.

    Raises RuntimeError on a timeout, on a failed run that printed no text, and
    on an offer that is unread or differs from `tools` (_check_offer), and on a
    run that loaded memory (_check_memory)."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Claude Code timed out after {timeout}s")

    text_parts: list[str] = []
    result_meta: dict | None = None
    offered: object = None
    memory: object = None

    for line in result.stdout.splitlines():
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

    # Check for errors. stream-json exits non-zero on error_max_turns
    # but we may still have useful text from earlier turns. Only fail
    # if we got NO text at all.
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
    if offered is not None or not failed:
        got = _check_offer(tools, offered)
        _check_memory(memory)
        logger.info("Claude Code offered (%s): %s; no memory",
                    label, ", ".join(got) or "no tools")
    if failed:
        err_msg = (
            result.stderr.strip() or result.stdout.strip() or "(no output)"
        )
        raise RuntimeError(f"Claude Code failed: {err_msg[:500]}")

    if result_meta and result_meta.get("subtype") == "error_max_turns":
        logger.warning(
            "Claude Code hit max-turns (%s turns) but produced %d text blocks",
            result_meta.get("num_turns"), len(text_parts),
        )

    meta = result_meta or {}
    return _Outcome(
        text="\n\n".join(text_parts),
        final=meta.get("result") or "",
        ok=result.returncode == 0 and not meta.get("is_error"),
    )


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
    when given (the briefing's speech script passes NO_TOOLS), else the
    profile's own `tools`. The cwd is `profile.agent_cwd` — the vault INSIDE
    the clone (content_subdir; `vault/` for the chat profiles, the clone root
    for the headless lanes) — so the prompts' vault-root-relative paths
    (`journal/`, `content/NPC/`, `_plans/`, `_infra/`) resolve where the
    publish job reads them.

    `timeout` is the per-call subprocess timeout in seconds — chat jobs use
    DEFAULT_CLAUDE_TIMEOUT; the recording jobs pass a multi-hour value.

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
        "Running claude (vault=%s model=%s [%s] effort=%s)",
        profile.id, model, source, effort,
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
        tools=offer,
        env=_claude_env(WEB_FETCH_LOG=fetch_log_path, VAULT_ID=profile.id),
        timeout=timeout,
        label=f"vault={profile.id}",
        cwd=str(profile.agent_cwd),
    )
    # Zero exit but no text — shouldn't happen, but handle it
    return outcome.text or "(no response)"


def run_claude_oneshot(
    prompt_text: str, claude_path: str, *, model: str, timeout: int,
) -> str:
    """One turn and no tools — the small calls: a room's title (create_room), a
    chat's search terms (vault/context.py), a voice message's display text
    (transcribe.py). The curated environment, the worker's own cwd, the CLI's
    default effort. Returns the stripped final answer (the result line, as the
    json output these calls used to parse); raises RuntimeError when the run
    failed or said nothing, and each caller keeps its own fallback."""
    cmd = _command(claude_path, prompt_text, model=model, tools=NO_TOOLS, max_turns=1)
    outcome = _run(
        cmd, tools=NO_TOOLS, env=_claude_env(), timeout=timeout,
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
