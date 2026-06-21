import json
import logging
import os
import shutil
import subprocess
import uuid

from api_client import Bee1Client
from claude.prompt import assemble_prompt, assemble_resume_prompt, load_system_prompt
from config import Settings
from vault.context import build_vault_context, extract_search_terms_with_claude, get_recent_notes
from vault.entities import build_entity_index_from_vault, format_entity_index
from vault.git_ops import (
    TOKEN_ENV,
    add_local_exclude,
    check_remote,
    commit_and_push,
    ensure_vault,
    get_changed_files,
    has_uncommitted_changes,
    pull,
)
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

CLAUDE_TIMEOUT = 1800  # 30 minutes

# Default Claude Code knobs. Per-profile overrides on VaultProfile (model,
# effort, max_turns, allowed_tools) take precedence when set.
DEFAULT_MODEL = "opus"
DEFAULT_EFFORT = "max"
DEFAULT_MAX_TURNS = 25
DEFAULT_ALLOWED_TOOLS = (
    "Bash(git*),Bash(cat*),Bash(ls*),Bash(grep*),Bash(rg*),"
    "Bash(mkdir*),Bash(mv*),Bash(cp*),Bash(safe-curl*),"
    "Bash(todoist*),Edit,Write,Read,Glob,Grep,WebSearch"
)

WEB_FETCHES_DIR = "/data/web-fetches"


def handle_ask_claude(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    """Process an ask_claude job for a specific vault profile.

    Orchestrates: pre-flight check -> vault sync -> prompt assembly ->
    Claude Code invocation -> commit/push -> result formatting.
    """
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    user_text = payload.get("text", "")
    conversation_id = job["conversation_id"]
    attachments = payload.get("attachments", [])
    mode = payload.get("mode")  # None, "plan", or "execute"
    vault_path = str(profile.worker_vault_path)
    token_env = profile.git_token_env or TOKEN_ENV

    # Pre-flight: verify GitLab is reachable before spending API credits.
    if not check_remote(vault_path, token_env=token_env):
        raise RuntimeError(
            "GitLab is unreachable \u2014 skipping this request to avoid "
            "wasting API calls on work that can't be saved. "
            "Please try again when gitlab.manamesh.org is back online."
        )

    # 1. Sync vault: pull, fix symlinks, pull read-only mounts, stage attachments
    user_text = _sync_vault(profile, vault_path, attachments, user_text)

    # 2. Build prompt (context, system prompt, entity index)
    prompt_text, vault_context, claude_session_id, is_first_turn, mode = (
        _build_prompt(user_text, conversation_id, api_client, config, profile, mode)
    )

    # 3. Run Claude Code
    fetch_log_path = os.path.join(WEB_FETCHES_DIR, f"{job['id']}.log")
    fetched_urls: list[str] = []
    try:
        response_text = _run_claude_code(
            prompt_text, config, profile, fetch_log_path,
            mode=mode,
            session_id=claude_session_id,
            is_resume=not is_first_turn,
        )
        fetched_urls = _parse_fetch_log(fetch_log_path)
    finally:
        try:
            os.remove(fetch_log_path)
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning("Failed to clean up fetch log %s", fetch_log_path)

    # 4. Commit/push vault changes
    vault_changes, conflict_message = _commit_and_push(
        vault_path, user_text, mode, api_client, profile,
    )

    # 5. Format result
    return _format_result(
        response_text, vault_changes, vault_context,
        fetched_urls, conflict_message, mode,
    )


def _sync_vault(
    profile: VaultProfile,
    vault_path: str,
    attachments: list[dict],
    user_text: str,
) -> str:
    """Pull the writable vault, fix read-only mount symlinks, pull mounts,
    and stage any attachments. Returns the (possibly updated) user_text."""
    # Pull the vault. Read-only profiles use ensure_vault (clone-if-missing,
    # else re-assert sparse exclusion + pull origin/main with the profile's
    # token + scrub secret files); writable profiles pull normally. ensure_vault
    # (not a bare pull) so the FIRST job self-clones when the startup clone lost
    # the sidecar mesh race or a volume wipe removed it — the mesh is reachable
    # by job time (the preflight check_remote above already proved it).
    try:
        if profile.read_only:
            ensure_vault(
                profile.git_url,
                vault_path,
                token_env=profile.git_token_env or TOKEN_ENV,
                sparse_exclude=tuple(profile.sparse_exclude),
            )
        else:
            pull(vault_path)
    except Exception:
        logger.exception("Failed to pull vault for profile %s", profile.id)

    # Defensively re-ensure each read-only mount's symlink exists.
    # A `git pull` can remove it if the upstream .gitignore changed.
    for mount in profile.read_only_mounts:
        link_path = profile.worker_vault_path / mount.mount_into
        if not link_path.is_symlink():
            try:
                link_path.parent.mkdir(parents=True, exist_ok=True)
                if link_path.exists():
                    logger.warning(
                        "Cannot recreate symlink at %s: a non-symlink "
                        "file/dir already exists there", link_path,
                    )
                else:
                    link_path.symlink_to(
                        mount.local_path, target_is_directory=True
                    )
                    if not mount.mount_into.is_absolute():
                        add_local_exclude(
                            str(profile.worker_vault_path),
                            str(mount.mount_into),
                        )
                    logger.info(
                        "Recreated read-only mount symlink %s -> %s",
                        link_path, mount.local_path,
                    )
            except OSError:
                logger.exception(
                    "Failed to recreate symlink %s -> %s",
                    link_path, mount.local_path,
                )

    # Refresh each read-only mount so the bot sees the latest mirror. ensure_vault
    # (clone-if-missing) so a wiped mount self-heals; for a config mirror it also
    # re-asserts sparse exclusion + scrub with the least-privilege read token.
    for mount in profile.read_only_mounts:
        try:
            ensure_vault(
                mount.git_url, str(mount.local_path),
                latest_branch=mount.latest_branch,
                token_env=mount.git_token_env or TOKEN_ENV,
                sparse_exclude=tuple(mount.sparse_exclude),
            )
        except Exception:
            logger.exception(
                "Failed to refresh read-only mount %s for profile %s",
                mount.local_path, profile.id,
            )

    # Move any staged attachments into the vault
    if attachments:
        unprocessed_dir = os.path.join(
            vault_path, "attachments", "unprocessed",
        )
        os.makedirs(unprocessed_dir, exist_ok=True)
        moved_names = []
        for att in attachments:
            src = os.path.join("/data/attachments/incoming", att["staging_filename"])
            dst = os.path.join(unprocessed_dir, att["original_name"])
            if os.path.exists(src):
                shutil.move(src, dst)
                moved_names.append(att["original_name"])
                logger.info("Moved attachment %s -> %s", src, dst)
            else:
                logger.warning("Staging file not found: %s", src)

        if not user_text and moved_names:
            descriptions = []
            for att in attachments:
                if att["original_name"] in moved_names:
                    descriptions.append(
                        f"{att['original_name']} ({att['content_type']})"
                    )
            user_text = (
                "I sent you "
                + ("a file: " if len(descriptions) == 1 else "files: ")
                + ", ".join(descriptions)
                + ". Check attachments/unprocessed/ for "
                + ("it." if len(descriptions) == 1 else "them.")
            )

    return user_text


def _build_prompt(
    user_text: str,
    conversation_id: str,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
    mode: str | None,
) -> tuple[str, list[dict], str | None, bool, str | None]:
    """Fetch conversation, detect first turn vs resume, build prompt.

    Returns (prompt_text, vault_context, claude_session_id, is_first_turn, mode).
    """
    vault_path = str(profile.worker_vault_path)

    # Detect first turn vs resume. First turn = no assistant messages yet.
    conversation = api_client.get_conversation(conversation_id)
    claude_session_id = (
        conversation.get("claude_session_id") if conversation else None
    )
    has_prior_assistant = bool(
        conversation
        and any(
            m.get("role") == "assistant"
            for m in conversation.get("messages", [])
        )
    )
    is_first_turn = claude_session_id is None or not has_prior_assistant

    if is_first_turn and not claude_session_id:
        claude_session_id = str(uuid.uuid4())
        logger.info(
            "New Claude Code session %s for vault %s",
            claude_session_id, profile.id,
        )
    elif not is_first_turn:
        logger.info(
            "Resuming Claude Code session %s for vault %s",
            claude_session_id, profile.id,
        )

    if is_first_turn:
        # Full pipeline: Sonnet extraction -> FTS5 + file reads -> system prompt + entity index
        search_terms = extract_search_terms_with_claude(
            user_text, conversation, config.claude_code_path,
            taxonomy=profile.taxonomy,
        )
        vault_context = build_vault_context(
            api_client, profile, search_terms,
        )

        if mode is None and search_terms.get("needs_plan"):
            mode = "plan"
            logger.info("Auto-detected plan mode for vault %s", profile.id)

        quartz_site_url = ""
        if config.quartz_base_url and profile.quartz_render and profile.quartz_slug:
            quartz_site_url = (
                f"{config.quartz_base_url.rstrip('/')}/{profile.quartz_slug}"
            )
        system_prompt = load_system_prompt(
            profile.system_prompt_file, quartz_site_url=quartz_site_url,
        )
        entity_index_text: str | None = None
        if profile.taxonomy == "dnd":
            extra_roots = [m.local_path for m in profile.read_only_mounts]
            entity_index = build_entity_index_from_vault(
                profile.worker_vault_path, extra_roots=extra_roots,
            )
            entity_index_text = format_entity_index(entity_index)
            logger.info(
                "Built entity index for vault %s: %d categories, %d total names",
                profile.id,
                len(entity_index),
                sum(len(v) for v in entity_index.values()),
            )

        prompt_text = assemble_prompt(
            system_prompt, conversation, vault_context, user_text,
            entity_index_text=entity_index_text,
            plan_mode=(mode == "plan"),
        )
    else:
        # Resume: skip Sonnet extraction + FTS5 search entirely.
        recent_paths = get_recent_notes(vault_path, limit=5)
        vault_context = [{"path": p} for p in recent_paths]
        prompt_text = assemble_resume_prompt(vault_context, user_text)

    logger.info(
        "Assembled %s prompt for vault %s: %d chars, %d context notes",
        "first-turn" if is_first_turn else "resume",
        profile.id, len(prompt_text), len(vault_context),
    )

    return prompt_text, vault_context, claude_session_id, is_first_turn, mode


def _commit_and_push(
    vault_path: str,
    user_text: str,
    mode: str | None,
    api_client: Bee1Client,
    profile: VaultProfile,
) -> tuple[list[dict], str | None]:
    """Commit and push vault changes. Returns (vault_changes, conflict_message)."""
    # Read-only profiles (e.g. the infra config mirror) never write back —
    # bail before inspecting the worktree or triggering a reindex.
    if profile.read_only:
        return [], None
    if not has_uncommitted_changes(vault_path):
        return [], None

    commit_msg = f"AI: plan for {user_text[:50]}" if mode == "plan" else f"AI: {user_text[:50]}"
    push_result = commit_and_push(vault_path, commit_msg)
    vault_changes = get_changed_files(vault_path)
    conflict_message = None

    if not push_result.success:
        conflict_message = push_result.message
    else:
        try:
            api_client.trigger_reindex(vault_id=profile.id)
        except Exception:
            logger.warning("Failed to trigger reindex")

    return vault_changes, conflict_message


def _format_result(
    response_text: str,
    vault_changes: list[dict],
    vault_context: list[dict],
    fetched_urls: list[str],
    conflict_message: str | None,
    mode: str | None,
) -> dict:
    """Build the result dict, applying plan-mode prefixes and conflict messages."""
    plan_file = None
    if mode == "plan":
        for change in vault_changes:
            path = change.get("path", "")
            if path.startswith("_plans/"):
                plan_file = path
                break

        if plan_file:
            response_text = f"\U0001f4cb **Plan:**\n\n{response_text}"
        else:
            response_text = f"\U0001f5fa\ufe0f **Planning:**\n\n{response_text}"

    if conflict_message:
        response_text += f"\n\n{conflict_message}"

    result = {
        "response_text": response_text,
        "vault_changes": vault_changes,
        "vault_context_used": [n["path"] for n in vault_context],
        "fetched_urls": fetched_urls,
    }
    if plan_file:
        result["plan_file"] = plan_file

    return result


def _run_claude_code(
    prompt_text: str,
    config: Settings,
    profile: VaultProfile,
    fetch_log_path: str,
    *,
    mode: str | None = None,
    session_id: str | None = None,
    is_resume: bool = False,
) -> str:
    """Run Claude Code CLI and return the response text.

    Per-profile overrides on `profile` (model, effort, max_turns,
    allowed_tools) take precedence over the global defaults. The cwd is
    `profile.worker_vault_path`, so Claude operates inside that vault.

    fetch_log_path is exported as WEB_FETCH_LOG so safe-curl writes per-fetch
    audit lines to a job-scoped file the worker reads after Claude finishes.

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
    model = profile.model or DEFAULT_MODEL
    effort = profile.effort or DEFAULT_EFFORT
    max_turns = profile.max_turns or DEFAULT_MAX_TURNS
    allowed_tools = (
        ",".join(profile.allowed_tools)
        if profile.allowed_tools
        else DEFAULT_ALLOWED_TOOLS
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

    # Build a minimal env for the Claude Code subprocess. Only pass through
    # variables it actually needs — spreading all of os.environ would leak
    # MATRIX_ACCESS_TOKEN, OBSIDIANAI_GITLAB_TOKEN (the vault write token),
    # the NetBird mesh setup key, etc. CLAUDE_CODE_OAUTH_TOKEN is the
    # subscription auth (the long-lived `claude setup-token`); without it
    # the subprocess falls back to a stale on-disk OAuth login and fails
    # with HTTP 401.
    _CLAUDE_ENV_PASSTHROUGH = (
        "HOME", "PATH", "LANG", "LC_ALL", "USER", "SHELL", "TERM",
        "NODE_PATH", "NODE_OPTIONS", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
        "CLAUDE_CODE_PATH", "CLAUDE_CODE_OAUTH_TOKEN",
        "TODOIST_API_TOKEN", "WEB_ALLOWLIST_PATH",
    )
    env = {k: os.environ[k] for k in _CLAUDE_ENV_PASSTHROUGH if k in os.environ}
    env["WEB_FETCH_LOG"] = fetch_log_path
    env["VAULT_ID"] = profile.id

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=CLAUDE_TIMEOUT,
            cwd=str(profile.worker_vault_path),
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude Code timed out after 30 minutes")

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


def _parse_fetch_log(path: str) -> list[str]:
    """Parse a per-job safe-curl audit log; return URLs of successful fetches.

    Format (tab-separated, one line per fetch attempt):
        ISO8601 \\t job_id \\t method \\t url \\t status \\t bytes \\t exit_code

    Returns the URL field of every line whose exit_code is "0". Returns
    [] if the file doesn't exist (= no fetches were attempted) or can't
    be read. Never raises — fetch logging is best-effort and must not
    block the response.
    """
    if not os.path.exists(path):
        return []
    urls = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 7 and parts[6] == "0":
                    urls.append(parts[3])
    except (OSError, UnicodeDecodeError):
        logger.warning("Failed to parse fetch log %s", path)
    return urls
