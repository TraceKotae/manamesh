"""Headless Claude Code invocation — the shared subprocess runner.

Lifted out of handlers/ask_claude.py so multiple job types share ONE place
that builds the CLI command, curates the subprocess environment, and parses
the stream-json output. The chat assistant (ask_claude) and the agentic
recording-notes jobs both call `run_claude_code`; they differ only in the
assembled prompt, the per-profile knobs, and the timeout.

The cwd is `profile.agent_cwd`, so Claude operates inside that vault
and its Read/Write/Edit/Glob/Grep tools see the campaign content directly.
The WHOLE assembled prompt (system prompt + entity index + task) is passed as
the single `-p` argument — there is no separate --system-prompt.
"""
import json
import logging
import os
import subprocess

from config import Settings
from usage_gate import FABLE_MODEL, FALLBACK_MODEL
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

# Default per-call timeout (seconds). Interactive chat jobs use this; the
# agentic recording jobs pass a much larger value (multi-turn read-then-merge
# over a whole transcript).
DEFAULT_CLAUDE_TIMEOUT = 1800  # 30 minutes

# Default Claude Code knobs. Per-profile overrides on VaultProfile (model,
# effort, max_turns, allowed_tools) take precedence when set.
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
DEFAULT_ALLOWED_TOOLS = (
    "Bash(git*),Bash(cat*),Bash(ls*),Bash(grep*),Bash(rg*),"
    "Bash(mkdir*),Bash(mv*),Bash(cp*),Bash(safe-curl*),"
    "Bash(todoist*),Edit,Write,Read,Glob,Grep,WebSearch"
)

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
) -> str:
    """Run Claude Code CLI and return the response text.

    Per-profile overrides on `profile` (model, effort, max_turns,
    allowed_tools) take precedence over the global defaults. The cwd is
    `profile.agent_cwd` — the vault INSIDE the clone (content_subdir; `vault/`
    for the chat profiles, the clone root for the headless lanes) — so the
    prompts' vault-root-relative paths (`journal/`, `content/NPC/`, `_plans/`,
    `_infra/`) resolve where the publish job reads them.

    `timeout` is the per-call subprocess timeout in seconds — chat jobs use
    DEFAULT_CLAUDE_TIMEOUT; the recording jobs pass a multi-hour value.

    fetch_log_path is exported as WEB_FETCH_LOG so safe-curl writes per-fetch
    audit lines to a job-scoped file the caller reads after Claude finishes.
    (Jobs that don't grant a fetch tool simply never write it.)

    Uses --output-format stream-json --verbose to capture ALL assistant text
    blocks across every turn. The plain --output-format json only returns
    the final text block in the `result` field, which loses intermediate
    text (questions, observations) that Claude outputs between tool calls.
    The stream-json format emits one JSON object per line; we collect every
    text block from `type=assistant` messages and join them, then read the
    final `type=result` line for metadata and error detection.

    mode is passed through from the job payload but does not affect the
    CLI flags — plan mode is enforced via prompt instructions, not
    --permission-mode. bypassPermissions is always used for headless
    operation.

    The --allowedTools list remains the actual curation layer.
    """
    # model_override: the caller already resolved the model (ask_claude — its
    # room footer must report the same choice this call runs with, so it
    # resolves once and passes the literal). Others resolve here.
    model = model_override or resolve_model(profile)
    effort = profile.effort or DEFAULT_EFFORT
    max_turns = profile.max_turns or DEFAULT_MAX_TURNS
    allowed_tools = (
        ",".join(profile.allowed_tools)
        if profile.allowed_tools
        else DEFAULT_ALLOWED_TOOLS
    )
    source = (
        "room" if model_override
        else ("pin" if profile.model else "floating")
    )
    logger.info(
        "Running claude (vault=%s model=%s [%s] effort=%s)",
        profile.id, model, source, effort,
    )

    cmd = [
        config.claude_code_path,
        "-p", prompt_text,
        "--output-format", "stream-json",
        "--verbose",
        "--model", model,
        "--effort", effort,
        "--max-turns", str(max_turns),
        "--permission-mode", "bypassPermissions",
        "--allowedTools", allowed_tools,
    ]

    if session_id:
        if is_resume:
            cmd.extend(["--resume", session_id])
        else:
            cmd.extend(["--session-id", session_id])

    env = {k: os.environ[k] for k in _CLAUDE_ENV_PASSTHROUGH if k in os.environ}
    env["WEB_FETCH_LOG"] = fetch_log_path
    env["VAULT_ID"] = profile.id

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(profile.agent_cwd),
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Claude Code timed out after {timeout}s")

    # Parse stream-json output: one JSON object per line. Collect all
    # assistant text blocks and the final result metadata.
    text_parts: list[str] = []
    result_meta: dict | None = None

    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        obj_type = obj.get("type")

        if obj_type == "assistant":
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
    # but we may still have useful text from earlier turns. Only raise
    # if we got NO text at all.
    if not text_parts:
        if result.returncode != 0:
            logger.error(
                "Claude Code failed (rc=%d): stderr=%r stdout=%r",
                result.returncode,
                result.stderr[:1000],
                result.stdout[:2000],
            )
            err_msg = (
                result.stderr.strip() or result.stdout.strip() or "(no output)"
            )
            raise RuntimeError(f"Claude Code failed: {err_msg[:500]}")
        # Zero exit but no text — shouldn't happen, but handle it
        return "(no response)"

    if result_meta and result_meta.get("subtype") == "error_max_turns":
        logger.warning(
            "Claude Code hit max-turns (%s) but produced %d text blocks",
            max_turns, len(text_parts),
        )

    return "\n\n".join(text_parts)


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
