import json
import logging
import os
import shutil
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from api_client import Bee1Client
from claude.handback import Sent, Taken, export_mounts, export_tree, mounts_note, not_taken_note, take
from claude.prompt import assemble_prompt, assemble_resume_prompt, load_system_prompt
from claude.runner import (
    ClaudeStopped,
    fable_week,
    resolve_model,
    run_claude_code,
    run_claude_in_box,
)
from config import Settings
from note_links import Notes, link_reply
from usage_gate import FABLE_MODEL
from vault.context import build_vault_context, extract_search_terms_with_claude, get_recent_notes
from vault.entities import build_entity_index_from_vault, format_entity_index
from vault.cases import TreeNotDrawn, focused_case, isolation_patterns, redraw
from vault.git_ops import (
    TOKEN_ENV,
    add_local_exclude,
    check_remote,
    commit_and_push,
    ensure_vault,
    has_uncommitted_changes,
    has_unpushed_commits,
    head,
    land_run,
    pull,
    put_back,
    set_sparse,
    short_reason,
    sparse_patterns,
    tracked_files,
)
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

WEB_FETCHES_DIR = "/data/web-fetches"
# Where the api stages a message's files until a run takes them.
ATTACHMENTS_INCOMING = "/data/attachments/incoming"

# How much of a stopped run's writing its failure message carries — the latest part,
# since that is where a loop shows. The room gets the failure as ONE Matrix event, and
# an event (the text plus its HTML twin) must stay under Synapse's 64 KiB or nothing
# arrives at all; the largest answer ever sent was 19 857 bytes (measured 2026-09-24).
STOPPED_TEXT_CHARS = 16_000

# A boxed run's reply when every word it wrote is in the room already (posted while the run stayed
# open, ADR-0095 §7): what its end adds — the commit, the fetched lines — goes under this line.
NOTHING_AFTER = "Nothing more after the answer above — the run is over."

# One lock a clone (ADR-0095 §7): boxed runs happen up to three at once, conversations of one vault
# among them, and everything they do to their vault's clone — the sync, the case isolation, the tree
# page, the prompt, the copy, the landing — happens under it; the run itself does not. A container
# run is alone in its loop (worker/lane_loop.py) and takes none.
_CLONE_LOCKS: dict[str, threading.Lock] = {}
_CLONE_LOCKS_GUARD = threading.Lock()


@contextmanager
def _clone_held(profile: VaultProfile, in_box: bool):
    if not in_box:
        yield
        return
    key = str(profile.worker_vault_path)
    with _CLONE_LOCKS_GUARD:
        lock = _CLONE_LOCKS.setdefault(key, threading.Lock())
    asked = time.monotonic()
    with lock:
        waited = time.monotonic() - asked
        if waited >= 1:
            logger.info("Waited %.1f s for vault %s's clone, another run of it busy there",
                        waited, profile.id)
        yield


class _Copy(NamedTuple):
    """A boxed run's copy of its vault: the tar it is handed, what went into it, and the commit
    of the clone it was cut from — the main the run is shown, which its work lands on; and the copy
    of its room's read-only mounts (b"" when it has none), with the reply's line for a mirror that
    could not be read."""
    tree: bytes
    sent: Sent
    base: str
    mounts: bytes = b""
    mounts_note: str | None = None


def handle_ask_claude(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    """Process an ask_claude job for a specific vault profile.

    Orchestrates: pre-flight check -> vault sync -> prompt assembly ->
    Claude Code invocation -> commit/push -> result formatting.

    A profile with `box_paths` runs its agent in the agent's box (ADR-0095, `_run_in_box`): the
    clone stays the worker's, the box gets a copy of it, and what comes back is taken under the
    profile's paths alone (claude/handback.py) and committed path by path. The rest — the sync, the
    case isolation, the drawn tree, the prompt, the links, the reply — is the same for both.
    """
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    user_text = payload.get("text", "")
    conversation_id = job["conversation_id"]
    attachments = payload.get("attachments", [])
    mode = payload.get("mode")  # None, "plan", or "execute"
    # The clone root: every git operation runs here. The agent itself stands in
    # profile.agent_cwd (content_subdir under it — `vault/` for the chat
    # profiles), which is also where attachments are staged and notes looked up.
    vault_path = str(profile.worker_vault_path)

    # Pre-flight: verify GitLab is reachable before spending API credits.
    if not check_remote(vault_path):
        raise RuntimeError(
            "GitLab is unreachable \u2014 skipping this request to avoid "
            "wasting API calls on work that can't be saved. "
            "Please try again when gitlab.manamesh.org is back online."
        )

    in_box = bool(profile.box_paths)

    box_extra: dict[str, bytes] = {}
    box_sources: list[str] = []
    copy = None
    with _clone_held(profile, in_box):
        # 1. Sync vault: pull, fix symlinks, pull read-only mounts, stage attachments.
        # First the tree page as the last commit has it: a run that died left its drawing there,
        # and the pull is about to bring the page another worker commits.
        _put_tree_back(profile)
        if in_box:
            # A box's attachments go into its copy alone; the clone gets what the run hands back.
            user_text, box_extra, box_sources = _attachments_for_box(profile, attachments, user_text)
            user_text, sync_note = _sync_vault(profile, vault_path, [], user_text)
        else:
            user_text, sync_note = _sync_vault(profile, vault_path, attachments, user_text)
        # Only the focused case on the agent's disk, before anything reads the vault for it.
        _isolate_cases(profile)
        # The page the agent reads (its CLAUDE.md imports the tree) matches the notes as synced,
        # so a ⚠ from an edit made elsewhere reaches this run — also when silverbullet-sync, which
        # commits the page, is behind.
        tree_note = _redraw_tree(profile)

        # 2. Resolve the room's model (ADR-0051): the conversation carries the
        # room's choice ("fable"/"opus"; None = pre-feature room -> "fable", the
        # historical floating default). Resolved ONCE here so the reply footer
        # reports exactly what the call ran with (>95% forces opus inside
        # resolve_model, room choice notwithstanding).
        conversation = api_client.get_conversation(conversation_id)
        requested = (conversation or {}).get("model") or "fable"
        model_used = resolve_model(profile, requested)
        fable_room = requested == "fable"

        # 3. Build prompt (context, system prompt, entity index)
        prompt_text, vault_context, claude_session_id, is_first_turn, mode = (
            _build_prompt(user_text, conversation, config, profile, mode, api_client)
        )
        if in_box:
            copy = _copy_for_box(profile, box_extra)

    # 4. Run Claude Code — in the agent's box, or in this container as before
    box_note = None
    fetched_urls: list = []
    if in_box:
        def post(text: str) -> bool:
            """An answer the run stays open after, into the room now (ADR-0095 §7) — its notes
            linked as the clone has them; one this run made is linked in the reply at its end."""
            return api_client.post_answer(job["id"], _link_notes(text, config, profile))
        try:
            response_text, fetched_urls, taken = _run_in_box(
                prompt_text, profile, copy, conversation_id, claude_session_id, is_first_turn,
                model_used, post=post,
            )
        except ClaudeStopped as stopped:
            raise RuntimeError(_stopped_message(stopped)) from stopped
    else:
        fetch_log_path = os.path.join(WEB_FETCHES_DIR, f"{job['id']}.log")
        try:
            response_text = run_claude_code(
                prompt_text, config, profile, fetch_log_path,
                mode=mode,
                session_id=claude_session_id,
                is_resume=not is_first_turn,
                model_override=model_used,
            )
            fetched_urls = _parse_fetch_log(fetch_log_path)
        except ClaudeStopped as stopped:
            # The job fails by name, and the room sees what the run wrote under the reason
            # (Daniel 2026-09-24: "i prefer to see everything") — the reason stays the first
            # line, which is what the hub shows of a failed job.
            raise RuntimeError(_stopped_message(stopped)) from stopped
        finally:
            try:
                os.remove(fetch_log_path)
            except FileNotFoundError:
                pass
            except OSError:
                logger.warning("Failed to clean up fetch log %s", fetch_log_path)

    with _clone_held(profile, in_box):
        # 5. Commit/push vault changes — never the tree page, which is silverbullet-sync's to
        # commit: it redraws it from this run's push, seconds later. A box's run lands what was
        # taken from what it handed back, on the main it was shown.
        _put_tree_back(profile)
        if in_box:
            vault_changes, push_note, box_note = _land_box_run(
                profile, copy, taken, user_text, mode, api_client,
            )
        else:
            vault_changes, push_note = _commit_and_push(
                vault_path, user_text, mode, api_client, profile,
            )
        for src in box_sources:          # the box's attachments, now in the vault or let go by it
            try:
                os.remove(src)
            except OSError:
                logger.warning("Could not remove the staged attachment %s", src)
        mount_note = copy.mounts_note if copy is not None else None
        push_note = "\n\n".join(n for n in (sync_note, tree_note, mount_note, box_note, push_note) if n) or None

        # 6. The answer's links to notes — after the commit, so a note this run made is one
        response_text = _link_notes(response_text, config, profile)

    # 7. Format result (+ the Fable-room footer facts, ADR-0051)
    return _format_result(
        response_text, vault_changes, vault_context,
        fetched_urls, push_note, mode,
        model_used=model_used, fable_room=fable_room,
    )


def _attachments_for_box(
    profile: VaultProfile, attachments: list[dict], user_text: str,
) -> tuple[str, dict[str, bytes], list[str]]:
    """A box run's attachments: read from staging into its copy, at the vault's
    `attachments/unprocessed/` as the local path moves them there. Returns the (possibly
    updated) user_text, {repository path: bytes} for the copy, and the staged files to remove
    once the run's commit is done. A name is its last part alone — never a path."""
    extra: dict[str, bytes] = {}
    sources: list[str] = []
    named: list[str] = []
    base = "/".join(p for p in (profile.content_subdir, "attachments", "unprocessed") if p)
    for att in attachments:
        name = os.path.basename(att.get("original_name") or "")
        src = os.path.join(ATTACHMENTS_INCOMING, os.path.basename(att.get("staging_filename") or ""))
        if name in ("", ".", "..") or not os.path.isfile(src):
            logger.warning("Staged attachment %r not found or not nameable", att.get("staging_filename"))
            continue
        with open(src, "rb") as fh:
            extra[f"{base}/{name}"] = fh.read()
        sources.append(src)
        named.append(f"{name} ({att.get('content_type')})")
    if not user_text and named:
        user_text = (
            "I sent you " + ("a file: " if len(named) == 1 else "files: ") + ", ".join(named)
            + ". Check attachments/unprocessed/ for " + ("it." if len(named) == 1 else "them.")
        )
    return user_text, extra, sources


def _copy_for_box(profile: VaultProfile, extra: dict[str, bytes]) -> _Copy:
    """The copy a boxed run is handed, cut under the clone's lock: the clone as synced, a Research
    run's other cases left out by the isolation's own rules, the tree page as drawn for this run, the
    attachments — and the commit it was cut from, which the run's work lands on (`_land_box_run`); and
    its room's read-only mounts as their mirrors stand after this run's sync (`_mounts_for_box`)."""
    rules = None
    if profile.isolate_cases:
        rules = isolation_patterns(profile.content_subdir, focused_case(profile.agent_cwd))
    tree, sent = export_tree(profile.worker_vault_path, rules=rules, extra=extra)
    base = head(str(profile.worker_vault_path))
    _put_tree_back(profile)                  # the drawing was for the copy
    mounts, note = b"", None
    wanted = _mounts_for_box(profile)
    if wanted:
        mounts, missing = export_mounts(wanted)
        note = mounts_note(missing, profile.content_subdir)
        if missing:
            logger.warning("Read-only mounts empty in this run of vault %s: %s", profile.id, missing)
    return _Copy(tree, sent, base, mounts, note)


def _mounts_for_box(profile: VaultProfile) -> list[tuple[str, Path, list[str] | None]]:
    """What a chat room's box is handed of its read-only mounts (ADR-0095 §2): each mount's path in the
    tree — where the worker's own clone links it — its mirror, and the rules its sparse checkout keeps,
    so the box is shown what the mirror shows and never its `.git` (Daniel, 2026-10-25: "D1 a as
    recommended"). The launcher takes the same paths from the profile list the flake renders and refuses
    a copy that differs; the gate holds the two together. A headless lane's box gets none: its job
    hands the transcript in as data."""
    if not profile.matrix_presence:
        return []
    out = []
    for mount in profile.read_only_mounts:
        _link, rel = profile.mount_link(mount)
        if rel is None:          # an absolute mount_into is no folder of the tree: the rendered list refuses it
            continue
        rules = sparse_patterns(mount.sparse_exclude) if mount.sparse_exclude else None
        out.append((rel, mount.local_path, rules))
    return out


def _run_in_box(
    prompt_text: str,
    profile: VaultProfile,
    copy: _Copy,
    conversation_id: str,
    session_id: str,
    is_first_turn: bool,
    model_used: str,
    post=None,
) -> tuple[str, list, Taken]:
    """The run in the agent's box (ADR-0095), outside the clone's lock: its copy handed in, the answer
    read, an answer the run stays open after handed to `post` as it comes (runner.py `_Held`), and of
    the copy the box handed back what the profile's paths allow taken (claude/handback.py). Returns
    the answer's text not yet posted, its fetched lines, and what was taken. Nothing of a run that
    did not finish is taken: its copy stays parked on msa2 with its conversation (ADR-0095 §6) — a
    run its backstop ended among them."""
    text, answer = run_claude_in_box(
        prompt_text, profile, copy.tree, conversation_id=conversation_id, session_id=session_id,
        is_resume=not is_first_turn, model_override=model_used, post=post, mounts=copy.mounts,
    )
    if answer.tree is None:
        raise RuntimeError("The box handed no copy of the vault back, so nothing this run wrote was kept.")
    keep_out = set()
    if profile.construction_tree:
        keep_out.add("/".join(p for p in (profile.content_subdir, profile.construction_tree) if p))
    taken = take(answer.tree, copy.sent, profile.box_paths, keep_out)
    # "" only when every word the run wrote is in the room already: the reply then carries what its
    # end adds — the commit, the fetched lines — under a line that says so
    return text or NOTHING_AFTER, _fetched_lines(answer.fetched, answer.stream), taken


def _land_box_run(
    profile: VaultProfile,
    copy: _Copy,
    taken: Taken,
    user_text: str,
    mode: str | None,
    api_client: Bee1Client,
) -> tuple[list[dict], str | None, str | None]:
    """What a boxed run handed back, landed under the clone's lock: a commit on the main the run was
    shown, put onto main by git's three-way merge and pushed (git_ops.land_run). Returns the changes
    as the reply lists them, a line for the push when it did not simply land, and the line naming what
    was not taken."""
    vault_path = str(profile.worker_vault_path)
    commit_msg = f"AI: plan for {user_text[:50]}" if mode == "plan" else f"AI: {user_text[:50]}"
    push_result, refused = land_run(
        vault_path, copy.base, taken.writes, taken.deletes, commit_msg,
        token_env=profile.git_token_env or TOKEN_ENV,
    )
    taken.refused.extend(refused)
    logger.info("Box run for vault %s: %d written, %d deleted, %d not taken",
                profile.id, len(taken.writes) - len(refused), len(taken.deletes), len(taken.refused))
    vault_changes = [_content_change(profile, c) for c in push_result.changes]
    push_note = None
    if not push_result.success:
        push_note = push_result.message
    elif push_result.committed or push_result.pushed_pending:
        if push_result.pushed_pending or push_result.rebased:
            push_note = f"\u2139\ufe0f {push_result.message}."
        try:
            api_client.trigger_reindex(vault_id=profile.id)
        except Exception:
            logger.warning("Failed to trigger reindex")
    return vault_changes, push_note, not_taken_note(taken)


def _webfetch_urls(stream_text: str) -> list[str]:
    urls: list[str] = []
    for line in stream_text.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if obj.get("type") != "assistant":
            continue
        for block in obj.get("message", {}).get("content", []) or []:
            if block.get("type") == "tool_use" and block.get("name") == "WebFetch":
                url = (block.get("input") or {}).get("url")
                if isinstance(url, str) and url not in urls:
                    urls.append(url)
    return urls


def _fetched_lines(entries: list[dict] | None, stream_text: str, limit: int = 30) -> list:
    """The reply's fetched lines from squid's log (ADR-0095 §4): one a place the run reached,
    squid's refusals marked — the URL a WebFetch named where the stream has one, the host alone
    for any other https tunnel (squid reads no TLS), the whole URL for plain http. The CLI's own
    tunnel to api.anthropic.com for WebFetch's domain check, and squid's ask for a name (407), are
    left out. None from the box — squid's log unread — is said, never shown as nothing."""
    if entries is None:
        return [{"unread": True}]
    webfetch = _webfetch_urls(stream_text)
    out: list[dict] = []
    for e in entries:
        if not isinstance(e, dict) or str(e.get("status")) == "407":
            continue
        refused = str(e.get("verdict") or "").startswith("TCP_DENIED")
        url = str(e.get("url") or "")
        if e.get("method") == "CONNECT":
            host, _, port = url.rpartition(":")
            if host == "api.anthropic.com" and not refused:
                continue
            named = [u for u in webfetch if urlsplit(u).hostname == host]
            shown = named or [f"https://{host}" + ("" if port in ("443", "") else f":{port}")]
        else:
            shown = [url]
        for u in shown:
            item = {"url": u, "refused": refused}
            if item not in out:
                out.append(item)
    return out[:limit]


def _isolate_cases(profile: VaultProfile) -> None:
    """Leave every case but the focused one off the agent's disk (vault/tree.py
    isolation_patterns): its main notes stay, the rest stays in git. Refuses the job when
    the checkout cannot be set — a run that could see every case is the thing this exists
    to prevent (Daniel: "keeping their contexts fully seperate")."""
    if not profile.isolate_cases:
        return
    focus = focused_case(profile.agent_cwd)
    try:
        set_sparse(str(profile.worker_vault_path),
                   isolation_patterns(profile.content_subdir, focus))
    except Exception as err:
        raise RuntimeError(f"Could not keep the cases apart, so nothing ran: {err}") from err
    logger.info("Cases isolated for vault %s: %s on disk", profile.id,
                f"case {focus}" if focus else "no case (none focused)")


def _redraw_tree(profile: VaultProfile) -> str | None:
    """Draw the profile's construction tree into the clone for this run, if it names one
    (worker/vault/cases.py `redraw`). Returns a line for the reply when the tree could not
    be drawn — the agent then read the page as `main` had it; None otherwise. The drawing
    is for the agent to read and is never committed: `_put_tree_back` takes it off again."""
    if not profile.construction_tree:
        return None
    path = profile.agent_cwd / profile.construction_tree
    # An isolated clone is read through git, so the page still draws every case.
    git_repo = profile.worker_vault_path if profile.isolate_cases else None
    try:
        if redraw(path, profile.agent_cwd, git_repo):
            logger.info("Redrew the construction tree %s for vault %s", path, profile.id)
        return None
    except TreeNotDrawn as why:
        logger.error("Construction tree for vault %s not drawn: %s", profile.id, why)
        return f"\u26a0\ufe0f The construction tree was not redrawn: {why}."
    except Exception as err:   # a bug in the drawing must not cost the run its commit
        logger.exception("Drawing the construction tree for vault %s failed", profile.id)
        return f"\u26a0\ufe0f The construction tree was not redrawn: {type(err).__name__}: {err}."


def _put_tree_back(profile: VaultProfile) -> None:
    """Make the tree page what the clone's last commit holds: the drawing made for a run,
    and anything the run wrote on the page, gone. silverbullet-sync commits the page after
    every change to `main` (ADR-0092 decision 12). A run that committed it too would have
    rewritten a file that worker rewrites, and a push put on top of that worker's commit
    would clash on the page with no note changed — the work would go to `ai/conflict-*`.
    Called before the vault is pulled and again before the commit; a failure costs the run
    nothing but that guarantee, and the journal says so."""
    if not profile.construction_tree:
        return
    rel = "/".join(p for p in (profile.content_subdir, profile.construction_tree) if p)
    try:
        put_back(str(profile.worker_vault_path), rel)
    except Exception:   # the run's work is worth more than the page's tidiness
        logger.exception("The construction tree of vault %s was not put back to what the "
                         "last commit holds; this run's commit may carry it", profile.id)


def _sync_vault(
    profile: VaultProfile,
    vault_path: str,
    attachments: list[dict],
    user_text: str,
) -> tuple[str, str | None]:
    """Pull the writable vault, fix read-only mount symlinks, pull mounts,
    and stage any attachments. Returns the (possibly updated) user_text, and a
    line for the reply when the pull failed: the run goes on with the notes as
    they are on the box, and until 2026-10-03 only the journal said so."""
    # Pull the writable vault.
    sync_note = None
    try:
        pull(vault_path)
    except Exception as err:
        logger.exception("Failed to pull vault for profile %s", profile.id)
        sync_note = (
            "⚠️ The vault could not be synced before this run "
            f"({short_reason(err)}), so I worked from the notes as they were here."
        )

    # Defensively re-ensure each read-only mount's symlink exists (in the
    # agent's cwd — profile.mount_link). A `git pull` can remove it if the
    # upstream .gitignore changed.
    for mount in profile.read_only_mounts:
        link_path, exclude = profile.mount_link(mount)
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
                    if exclude:
                        add_local_exclude(
                            str(profile.worker_vault_path), exclude,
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

    # Move any staged attachments into the vault — the agent's cwd, where the
    # prompt's `attachments/unprocessed/` resolves and the publish job looks.
    if attachments:
        unprocessed_dir = os.path.join(
            str(profile.agent_cwd), "attachments", "unprocessed",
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

    return user_text, sync_note


def _build_prompt(
    user_text: str,
    conversation: dict | None,
    config: Settings,
    profile: VaultProfile,
    mode: str | None,
    api_client: Bee1Client,
) -> tuple[str, list[dict], str | None, bool, str | None]:
    """Detect first turn vs resume and build the prompt. The caller fetched
    the conversation (it also carries the room's model, ADR-0051).

    Returns (prompt_text, vault_context, claude_session_id, is_first_turn, mode).
    """
    # Notes live in the agent's cwd (content_subdir under the clone root).
    vault_path = str(profile.agent_cwd)

    # Detect first turn vs resume. First turn = no assistant messages yet.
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

        system_prompt = load_system_prompt(
            profile.system_prompt_file,
            quartz_site_url=profile.site_url(config.quartz_base_url),
            box=bool(profile.box_paths),
        )
        entity_index_text: str | None = None
        if profile.taxonomy == "dnd":
            extra_roots = [m.local_path for m in profile.read_only_mounts]
            entity_index = build_entity_index_from_vault(
                profile.agent_cwd, extra_roots=extra_roots,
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
    """Commit and push vault changes — and any commit an earlier push could not
    deliver (vault/git_ops.py). Returns (vault_changes, push_note): the changes
    as the agent and the site see them (relative to profile.agent_cwd, with
    anything written OUTSIDE it flagged `outside_vault`), and a line for the
    reply when the push did not simply land — a conflict branch, GitLab
    unreachable, stranded commits delivered late, or work that was put on top
    of changes someone else pushed meanwhile."""
    if not has_uncommitted_changes(vault_path) and not has_unpushed_commits(vault_path):
        return [], None

    commit_msg = f"AI: plan for {user_text[:50]}" if mode == "plan" else f"AI: {user_text[:50]}"
    push_result = commit_and_push(vault_path, commit_msg)
    vault_changes = [_content_change(profile, c) for c in push_result.changes]
    push_note = None

    if not push_result.success:
        push_note = push_result.message
    else:
        if push_result.pushed_pending or push_result.rebased:
            push_note = f"\u2139\ufe0f {push_result.message}."
        try:
            api_client.trigger_reindex(vault_id=profile.id)
        except Exception:
            logger.warning("Failed to trigger reindex")

    return vault_changes, push_note


def _link_notes(text: str, config: Settings, profile: VaultProfile) -> str:
    """The answer with its links to notes built in code (note_links.py): a `[[wikilink]]`
    becomes a link to the note's page — with an `edit` link into the vault's SilverBullet
    space behind it, where it has one — and an address the agent typed out is put right.
    The notes are the files git tracks in the vault — what the publish job builds, the
    cases a sparse checkout keeps off the disk included. A vault that publishes no site
    is left as written, and so is an answer whose links could not be built: the journal
    says why, and the room reads the `[[wikilinks]]` as the agent wrote them."""
    site = profile.site_url(config.quartz_base_url)
    if not site:
        return text
    try:
        tracked = tracked_files(str(profile.worker_vault_path), profile.content_subdir)
        notes = Notes(rel for rel in map(profile.content_rel, tracked) if rel)
        return link_reply(text, notes, site, config.quartz_base_url,
                          profile.space_url(config.silverbullet_spaces))
    except Exception:   # the answer is worth more than its links
        logger.exception("The links of an answer in vault %s were not built", profile.id)
        return text


def _content_change(profile: VaultProfile, change: dict) -> dict:
    """A clone-relative {action, path} as the reply should show it: relative to
    the agent's cwd (what the Quartz URL is built from), or flagged when the
    agent wrote outside it — visible in the footer, never a silent stray."""
    rel = profile.content_rel(change.get("path", ""))
    if rel is None:
        return {**change, "outside_vault": True}
    return {**change, "path": rel}


def _format_result(
    response_text: str,
    vault_changes: list[dict],
    vault_context: list[dict],
    fetched_urls: list[str],
    push_note: str | None,
    mode: str | None,
    *,
    model_used: str | None = None,
    fable_room: bool = False,
) -> dict:
    """Build the result dict, applying plan-mode prefixes and the push note.

    A Fable room's result carries the footer facts (ADR-0051): the router
    renders "⚡ Fable week: N%" on every reply there, plus the forced-to-opus
    note when the 95% guard overrode the room's choice. Opus rooms carry none.
    """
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

    if push_note:
        response_text += f"\n\n{push_note}"

    result = {
        "response_text": response_text,
        "vault_changes": vault_changes,
        "vault_context_used": [n["path"] for n in vault_context],
        "fetched_urls": fetched_urls,
    }
    if plan_file:
        result["plan_file"] = plan_file

    if model_used is not None:
        result["model_used"] = model_used
    if fable_room:
        result["fable_room"] = True
        result["fable_forced"] = model_used != FABLE_MODEL
        result["fable_week_pct"] = fable_week()

    return result


def _stopped_message(stopped: ClaudeStopped) -> str:
    """A stopped run's failure as the room reads it: the reason, then everything the run
    wrote — its latest STOPPED_TEXT_CHARS when there is more, saying how much is left
    out (the whole run stays in its session transcript)."""
    text = stopped.text.strip()
    if not text:
        return f"{stopped}."
    if len(text) > STOPPED_TEXT_CHARS:
        left_out = len(text) - STOPPED_TEXT_CHARS
        text = (f"[the first {left_out} characters are left out]\n\n"
                + text[-STOPPED_TEXT_CHARS:])
    return f"{stopped}.\n\nEverything it wrote before it stopped:\n\n{text}"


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
