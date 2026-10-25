"""Agentic recording job handlers (ADR-0038): recording_notes + recording_analysis.

A recording job hands a transcribed D&D session to a Claude Code agent running
INSIDE a campaign vault, and the worker commits the agent's diff. Two job types
share the `_run_recording_job` core (differing only in prompt / write-roots /
task-block / entity-index toggle):
  - **recording_notes** — in a player content vault: write the session note +
    MERGE-update the entity files the session touches (read-before-write).
  - **recording_analysis** (Stage 2b) — in the DM's private avernus-dm-vault:
    write the DM/player session analysis + table dynamics (reads prior analyses
    for deltas; touches nothing but vault/session-analysis/).

For notes the agent reads the transcript, writes the session note, and
MERGE-updates the entity files the session touches — reading each file before it
edits it. The worker then commits the agent's diff.

This structurally dissolves the entity-overwrite data-loss bug of the old
single-shot pipeline (`app/dnd-worker/app/notes.py`): there, the model picked
content and the harness picked which files to overwrite, on two different keys,
so a hand-edited entity file the model never saw could be clobbered. Here the
agent reads-then-edits in place, so read-before-write is the contract — see the
system prompt `claude/prompts/recording_notes.md` and its one invariant.

Lifecycle (the git-as-queue, authoritative in docs/plan-agentic-recording-notes):
  pull content main -> idempotency guard (job-file still in recording-jobs/
  pending/?) -> assemble prompt (recording_notes.md + entity index + task) ->
  run the agent (Read/Write/Edit/Glob/Grep, opus, multi-hour timeout) ->
  diff-scope guard (reject any write outside vault/ + recording-jobs/) ->
  archive the job-file pending->done -> commit_and_push (one commit: vault edits
  + the archived job-file) -> the content repo's publish CI fires.

The job-file leaving pending/ on success is what stops the scanner re-enqueuing
it. A push conflict or any failure leaves it in pending/, so the next hourly
scan re-enqueues; after repeated failures the scanner escalates (Part E).

A lane whose profile names `box_paths` runs its agent in the agent's box (ADR-0095
§2, §4; [[obsidianai-headless-in-boxes]]): a small VM of its own per job, handed a
copy of the vault and the job's transcript as data, the gateway its only door, its
storage deleted with the job. The worker keeps the sync, the guards and git: of the
copy that comes back only the profile's paths are taken — they stay inside the
lane's write roots — and anything else the run left fails the job by name, as the
diff-scope guard does (Daniel, 2026-10-25: D1 "a"). The work lands on the main the
run was shown, whole or not at all, with the job-file's archive in the same commit.
"""
import json
import logging
import os
import uuid
from typing import NamedTuple

import box_ends
from api_client import Bee1Client
from claude import box
from claude.handback import Sent, Taken, export_tree, take
from claude.prompt import PROMPTS_DIR, assemble_prompt
from claude.runner import run_claude_code, run_claude_in_box
from config import Settings
from vault.entities import build_entity_index_from_vault, format_entity_index
from vault.git_ops import (
    TOKEN_ENV,
    add_local_exclude,
    changed_paths,
    check_remote,
    commit_and_push,
    ensure_vault,
    get_changed_files,
    head,
    land_run,
    pull,
    reset_clean,
)
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

WEB_FETCHES_DIR = "/data/web-fetches"

# The session note + entity edits land under vault/; the handler itself archives
# the job-file under recording-jobs/. Anything the agent writes OUTSIDE these
# roots (CI files, quartz config, the read-only transcript mount) is a scope
# violation — the guard rejects it before the commit.
NOTES_WRITE_ROOTS = ("vault", "recording-jobs")

# Analysis writes ONLY the two session-analysis docs (+ the queue archive) — it
# must never touch the DM's prep, entities, scenes, or world-state. Tighter than
# notes: the diff-scope guard matches these as path PREFIXES (Stage 2b).
ANALYSIS_WRITE_ROOTS = ("vault/session-analysis", "recording-jobs")

# Meetings (Stage 3) write a single standalone vault/<date>_<channel>.md summary
# (+ the queue archive). No entities, no wikilinks — same vault/ root as notes.
MEETING_WRITE_ROOTS = ("vault", "recording-jobs")

# The queue dir is portal infra that must commit regardless of the content
# repo's ignore-all .gitignore — force-staged in commit_and_push so a forgotten
# `!recording-jobs/**` whitelist can't silently drop the pending->done archive
# (`git add .` skips an ignored new file). vault/ is NOT force-staged: it carries
# deliberately-ignored sub-paths (e.g. .obsidian/workspace.json) that must stay
# out of git.
FORCE_STAGE_ROOTS = ("recording-jobs",)


def handle_recording_notes(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    """Process a recording_notes job for a player campaign content vault."""
    return _run_recording_job(
        job, api_client, config, profile,
        prompt_file="recording_notes.md",
        write_roots=NOTES_WRITE_ROOTS,
        index_mounts=False,            # entity index = the content vault alone
        commit_kind="notes",
    )


def handle_recording_analysis(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    """Process a recording_analysis job (ADR-0038 Stage 2b): write the DM-side
    (or player-side) session analysis + table dynamics into the DM's PRIVATE
    avernus-dm-vault. The agent reads the transcript + recent prior analyses (for
    deltas) and writes the two date-stable docs under vault/session-analysis/."""
    return _run_recording_job(
        job, api_client, config, profile,
        prompt_file="recording_analysis.md",
        write_roots=ANALYSIS_WRITE_ROOTS,
        index_mounts=False,
        build_index=False,             # analysis reads transcript + prior analyses,
                                       # never the DM entity index
        commit_kind="analysis",
    )


def handle_recording_meeting(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    """Process a recording_meeting job (ADR-0038 Stage 3): write a single plain
    meeting summary into the Daniel-only meeting-minutes vault. The agent reads
    the transcript straight from its own clone (transcripts/<session>/, no mount)
    and writes one vault/<date>_<channel>.md note — no entities, no wikilinks, no
    analysis. This is app/claude's last consumer moving to the portal so the
    single-shot generate pod can retire."""
    return _run_recording_job(
        job, api_client, config, profile,
        prompt_file="recording_meeting.md",
        write_roots=MEETING_WRITE_ROOTS,
        index_mounts=False,
        build_index=False,             # a standalone summary references no entities
        commit_kind="meeting",
    )


# ---------------------------------------------------------------------------
# Shared core (recording_notes + recording_analysis + recording_meeting reuse
# this with a different prompt / write-roots / task-block / entity-index toggle).
# ---------------------------------------------------------------------------


def _run_recording_job(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
    *,
    prompt_file: str,
    write_roots: tuple[str, ...],
    index_mounts: bool,
    commit_kind: str,
    build_index: bool = True,
) -> dict:
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    session = payload["session"]
    job_file = payload["job_file"]  # recording-jobs/pending/<session>__<type>.json
    vault_path = str(profile.worker_vault_path)
    token_env = profile.git_token_env or TOKEN_ENV

    # Pre-flight: don't spend API credits if we can't save the result. A
    # transient unreachable GitLab raises -> job fails -> re-enqueued next scan.
    if not check_remote(vault_path, token_env=token_env):
        raise RuntimeError(
            "GitLab is unreachable — deferring this recording job so the "
            "transcript isn't processed against a vault that can't be pushed."
        )

    # 1. Sync the writable content vault to fresh main + refresh read-only mounts
    #    (the _recordings transcript mirror).
    _sync_recording_vault(profile, vault_path, token_env)

    # 1b. The guard below and the agent both assume a clean fresh-main tree. Debris a died
    #     job left (uncommitted edits, untracked files) would fail the diff-scope guard as
    #     if the agent had written it — sweep it once, refuse if it will not go.
    leftover = changed_paths(vault_path)
    if leftover:
        logger.warning("Recording vault %s not clean after sync (%s); resetting to origin/main",
                       profile.id, leftover[:5])
        reset_clean(vault_path)
        leftover = changed_paths(vault_path)
        if leftover:
            raise RuntimeError(
                f"{profile.id} vault still dirty after a reset: {leftover[:5]} — refusing to run"
            )

    # 2. Idempotency guard. On fresh main, if the job-file is no longer in
    #    pending/, a prior run already handled it (duplicate enqueue, scanner
    #    restart, a manual edit) — complete as a no-op rather than re-noting.
    job_file_abs = os.path.join(vault_path, job_file)
    if not os.path.isfile(job_file_abs):
        logger.info(
            "Recording job-file %s no longer pending; completing as no-op",
            job_file,
        )
        return {"status": "already_done", "session": session, "vault_id": profile.id}

    # 3. Assemble the prompt: own system prompt + (notes only) entity index + task.
    if commit_kind == "analysis":
        task_block = _build_analysis_task_block(payload)
    elif commit_kind == "meeting":
        task_block = _build_meeting_task_block(payload)
    else:
        task_block = _build_task_block(payload)
    prompt_text = _assemble_recording_prompt(
        payload, profile, prompt_file=prompt_file, index_mounts=index_mounts,
        build_index=build_index, task_block=task_block,
    )

    # 4–7 in the agent's box: the run on a copy, its paths taken back, landed with the archive.
    if profile.box_paths:
        _box_paths_within(profile, write_roots)
        transcript = payload["transcript_path"]
        extra = _transcript_for_box(profile, transcript)
        logger.info("Running recording_%s agent in a box for session %s (vault=%s)",
                    commit_kind, session, profile.id)
        run = _job_in_box(job, profile, prompt_text, extra=extra,
                          label=f"recording agent for session {session}",
                          shown=() if extra else (transcript,))
        push = _land_job(profile, run.base, run.taken, job_file,
                         f"{commit_kind}: session {session} (agentic, ADR-0038)",
                         force_paths=FORCE_STAGE_ROOTS)
        if not push.success:
            raise RuntimeError(push.message)
        logger.info("Recording_%s for session %s committed from its box (%d file(s) changed)",
                    commit_kind, session, len(push.changes))
        return {
            "status": "ok",
            "session": session,
            "vault_id": profile.id,
            "changes": push.changes,
            "response": run.text[:1000],
        }

    # 4. Run the agent inside the content vault (cwd = worker_vault_path).
    logger.info(
        "Running recording_%s agent for session %s (vault=%s)",
        commit_kind, session, profile.id,
    )
    fetch_log_path = os.path.join(WEB_FETCHES_DIR, f"{job['id']}.log")
    response_text = run_claude_code(
        prompt_text, config, profile, fetch_log_path,
        timeout=config.recording_job_timeout,
    )

    # 5. Diff-scope guard: the agent must only have written inside write_roots.
    _assert_diff_in_scope(vault_path, write_roots, session)

    # 6. Archive the job-file pending -> done (committed atomically with the
    #    vault edits below), so on success it leaves pending/ and is never
    #    re-enqueued.
    _archive_job_file(vault_path, job_file)

    # 7. Commit + push everything in one commit; the content repo's publish fires.
    #    force_paths keeps the recording-jobs/ archive committing even if a repo
    #    forgot the `!recording-jobs/**` whitelist (see FORCE_STAGE_ROOTS).
    push = commit_and_push(
        vault_path, f"{commit_kind}: session {session} (agentic, ADR-0038)",
        token_env=token_env, force_paths=FORCE_STAGE_ROOTS,
    )
    if not push.success:
        # A conflict-branch was made and main was reset; the job-file is back in
        # pending/ on the reset main, so the next scan re-enqueues. Surface as a
        # failure so the SQLite job records it.
        raise RuntimeError(push.message)

    changes = get_changed_files(vault_path)
    logger.info(
        "Recording_%s for session %s committed (%d file(s) changed)",
        commit_kind, session, len(changes),
    )
    return {
        "status": "ok",
        "session": session,
        "vault_id": profile.id,
        "changes": changes,
        "response": response_text[:1000],
    }


def _sync_recording_vault(
    profile: VaultProfile, vault_path: str, token_env: str
) -> None:
    """Bring the writable content clone to fresh main and refresh the read-only
    mounts (the transcript mirror). Self-heals a missing clone (first job after
    a startup-clone failure). Pulls markdown only (lfs=False) — the agent reads
    notes, never the LFS map blobs."""
    if not os.path.isdir(os.path.join(vault_path, ".git")):
        logger.info("Recording vault %s not yet cloned; cloning", profile.id)
        ensure_vault(profile.git_url, vault_path, token_env=token_env, skip_lfs=True)
    else:
        # A pull that fails is the job's failure, never a warning to carry on past: run on
        # a stale tree and the idempotency guard reports "already done" for a job-file it
        # cannot see, and the diff-scope guard blames the agent for debris — both measured
        # 2026-09-06 ([[obsidianai-recording-clone-heal]]). The scanner re-enqueues a
        # failed job; a false "done" it never revisits.
        try:
            pull(vault_path, token_env=token_env, lfs=False)
        except Exception as exc:
            logger.exception("Failed to pull recording vault %s", profile.id)
            raise RuntimeError(
                f"could not sync the {profile.id} vault to fresh main "
                f"({str(exc)[:200]}) — deferring this recording job"
            ) from None

    # Refresh each read-only mount (the _recordings transcript mirror) and
    # re-assert its symlink if a pull removed it.
    for mount in profile.read_only_mounts:
        link_path = profile.worker_vault_path / mount.mount_into
        if not link_path.is_symlink() and not link_path.exists():
            try:
                link_path.parent.mkdir(parents=True, exist_ok=True)
                link_path.symlink_to(mount.local_path, target_is_directory=True)
                if not mount.mount_into.is_absolute():
                    add_local_exclude(str(profile.worker_vault_path), str(mount.mount_into))
            except OSError:
                logger.exception(
                    "Failed to recreate mount symlink %s", link_path,
                )
        try:
            ensure_vault(
                mount.git_url, str(mount.local_path),
                latest_branch=mount.latest_branch,
                token_env=mount.git_token_env or TOKEN_ENV,
                sparse_exclude=tuple(mount.sparse_exclude),
            )
        except Exception:
            logger.exception(
                "Failed to refresh read-only mount %s for %s",
                mount.local_path, profile.id,
            )


def _assemble_recording_prompt(
    payload: dict,
    profile: VaultProfile,
    *,
    prompt_file: str,
    index_mounts: bool,
    build_index: bool,
    task_block: str,
) -> str:
    """Build the single -p prompt: the recording system prompt (loaded STANDALONE
    — no _base.md, whose WEB/QUARTZ/GIT sections don't apply to a closed
    transcript->vault job; validated in the Stage-1 spike), the entity index (notes
    only — analysis passes build_index=False), and the task block. Mirrors
    assemble_prompt's tag structure exactly."""
    system_prompt = (PROMPTS_DIR / prompt_file).read_text(encoding="utf-8")

    entity_index_text = ""
    if build_index:
        extra_roots = (
            [m.local_path for m in profile.read_only_mounts] if index_mounts else []
        )
        entity_index = build_entity_index_from_vault(
            profile.worker_vault_path, extra_roots=extra_roots,
        )
        entity_index_text = format_entity_index(entity_index)
        logger.info(
            "Recording entity index for %s: %d categories, %d names",
            profile.id, len(entity_index), sum(len(v) for v in entity_index.values()),
        )

    return assemble_prompt(
        system_prompt,
        conversation=None,
        vault_context=[],
        current_message=task_block,
        entity_index_text=entity_index_text,
        plan_mode=False,
    )


def _build_task_block(payload: dict) -> str:
    """The per-session task (the <current_message>). The transcript path is
    relative to the agent's cwd (the content vault) — for notes it resolves
    through the read-only _recordings/ mount."""
    return (
        "Chronicle this recorded session into the campaign vault.\n\n"
        f"- campaign: {payload['campaign']}\n"
        f"- session: {payload['session']}\n"
        f"- date: {payload['date']}\n"
        f"- recording_id: {payload['recording_id']}\n\n"
        f"The transcript is at `{payload['transcript_path']}`. Read the whole "
        "transcript first, then write the session note and merge-update the "
        "entities it touches, following your instructions. Put the date and "
        "recording_id above in the session note's frontmatter."
    )


def _build_analysis_task_block(payload: dict) -> str:
    """The per-session analysis task (Stage 2b). Carries the mode (dm|player) and
    the analysis dir; the agent reads the transcript at the mount path + prior
    analyses, then writes the two date-stable docs under vault/session-analysis/."""
    adir = payload["analysis_dir"]
    date = payload["date"]
    rid = payload["recording_id"]
    mode = payload["analysis_mode"]
    # Filenames carry the recording_id so multiple recordings on ONE date don't
    # overwrite each other's analysis (the prior date-only scheme collided).
    return (
        "Analyze this recorded session for the DM's private analysis vault.\n\n"
        f"- campaign: {payload['campaign']}\n"
        f"- session: {payload['session']}\n"
        f"- date: {date}\n"
        f"- recording_id: {rid}\n"
        f"- mode: {mode}\n"
        f"- analysis dir: vault/session-analysis/{adir}/\n\n"
        f"The transcript is at `{payload['transcript_path']}` — read it in full "
        "first. Then read the recent prior analyses in that dir for deltas, and "
        "write the two documents per your instructions:\n"
        f"- vault/session-analysis/{adir}/{date}_{rid}_{mode}-analysis.md\n"
        f"- vault/session-analysis/{adir}/{date}_{rid}_table-dynamics.md"
    )


def _build_meeting_task_block(payload: dict) -> str:
    """The per-meeting task (Stage 3). The transcript is in the agent's own clone
    (transcripts/<session>/, no mount). The agent writes ONE standalone summary at
    the exact note_path land-enqueue chose (vault/<date>_<channel>.md), so the
    published URL is predictable and the filename convention survives."""
    return (
        "Summarize this recorded meeting into the meetings vault.\n\n"
        f"- date: {payload['date']}\n"
        f"- channel: {payload['channel']}\n"
        f"- recording_id: {payload['recording_id']}\n\n"
        f"The transcript is at `{payload['transcript_path']}` — read it in full "
        f"first. Then write a SINGLE meeting-summary note to `{payload['note_path']}` "
        "following your instructions. This is a standalone summary: no entity files, "
        "no [[wikilinks]], no cross-references to other notes — just the one file."
    )


def _assert_diff_in_scope(
    vault_path: str, write_roots: tuple[str, ...], session: str
) -> None:
    """Reject (raise) if the agent wrote any path outside `write_roots`. Each root
    is a path PREFIX — a top-level dir like 'vault' (notes) or a deeper prefix
    like 'vault/session-analysis' (analysis, which must not touch DM prep). A path
    is in scope if it equals a root or sits beneath it. A stray edit to
    quartz.config.ts, ci/, vault/content/, etc. is a scope violation. The
    read-only mount symlinks are .git/info/exclude'd, so they never show up here."""
    def in_scope(p: str) -> bool:
        return any(p == root or p.startswith(root + "/") for root in write_roots)

    offenders = [p for p in changed_paths(vault_path) if not in_scope(p)]
    if offenders:
        raise RuntimeError(
            f"recording agent for session {session} wrote outside "
            f"{write_roots}: {offenders[:10]}"
        )


def _archive_job_file(vault_path: str, job_file: str) -> None:
    """Move recording-jobs/pending/<name> -> recording-jobs/done/<name>. The
    delete+add is staged with the vault edits so success atomically removes the
    file from pending/ (never re-enqueued) in the same commit."""
    src = os.path.join(vault_path, job_file)
    name = os.path.basename(job_file)
    done_dir = os.path.join(vault_path, "recording-jobs", "done")
    os.makedirs(done_dir, exist_ok=True)
    os.replace(src, os.path.join(done_dir, name))


# ---------------------------------------------------------------------------
# The agent's box (ADR-0095 §2, §4, §6): the recording lanes' and the email
# digest's runs, when their profile names `box_paths`.
# ---------------------------------------------------------------------------


class _BoxRun(NamedTuple):
    """A headless job's run in its box: what was taken of the copy it handed back, the main it was
    shown, what went into its copy, and every text block it wrote."""
    taken: Taken
    base: str
    sent: Sent
    text: str


def _box_paths_within(profile: VaultProfile, write_roots: tuple[str, ...]) -> None:
    """A lane's `box_paths` lie inside the roots its handler writes, the queue's aside — the job-file's
    archive is the handler's own — so the profiles file names what of a run is taken and can never
    widen what the lane may change."""
    roots = [r for r in write_roots if r != "recording-jobs"]
    wide = [p for p in profile.box_paths if not any(p == r or p.startswith(r + "/") for r in roots)]
    if wide:
        raise RuntimeError(f"profile {profile.id}: box_paths {wide} reach past what this lane writes "
                           f"({', '.join(roots)}) — refusing to run")


def _transcript_for_box(profile: VaultProfile, transcript_path: str) -> dict[str, bytes]:
    """The job's transcript for its box, at the path the job names: read here from the read-only
    mirror that path lies in — a regular file inside the mirror's clone once every link is followed —
    and handed in as data, {path: bytes}; {} when the path names no mirror, for a transcript the
    vault's own copy carries (the meetings'). A job file is written by a content repository's
    pipeline, and the worker decides what enters a box: a path that is not plain, or that leaves
    its mirror, is refused."""
    parts = [p for p in transcript_path.split("/") if p not in ("", ".")]
    if not parts or transcript_path.startswith("/") or ".." in parts or ".git" in parts:
        raise RuntimeError(f"the job's transcript path {transcript_path!r} is not a plain path")
    for mount in profile.read_only_mounts:
        lead = mount.mount_into.parts
        if mount.mount_into.is_absolute() or tuple(parts[:len(lead)]) != lead:
            continue
        root = os.path.realpath(mount.local_path)
        full = os.path.realpath(os.path.join(root, *parts[len(lead):]))
        if not full.startswith(root + os.sep) or not os.path.isfile(full):
            raise RuntimeError(f"the job's transcript {transcript_path!r} is no file inside its mirror")
        with open(full, "rb") as fh:
            return {"/".join(parts): fh.read()}
    return {}


def _job_in_box(
    job: dict,
    profile: VaultProfile,
    prompt_text: str,
    *,
    extra: dict[str, bytes],
    label: str,
    shown: tuple[str, ...] = (),
    rules: list[str] | None = None,
) -> _BoxRun:
    """A headless job's agent in a box of its own (ADR-0095 §2, §4): handed a copy of the vault as
    its clone's main holds it — no .git; cut by `rules` as a case isolation cuts a room's — and
    `extra`, the job's inputs, by repository path; the gateway its only door; storage of its own,
    `job-<id>`, deleted with the job however the run ended — its end marked before the run
    (box_ends), so a worker that dies mid-run leaves the mark for the container's loop to end, and
    the mark taken away once the box has ended it. `shown` are paths the copy must hold, refused
    before a box is spent. Of the copy that
    comes back only what the profile's paths allow is taken (claude/handback.py), and a run that left
    anything else fails its job by name — a headless job has no reply to name it in (Daniel,
    2026-10-25, D1: *"a"*). `label` opens that failure's words."""
    tree, sent = export_tree(profile.worker_vault_path, rules=rules, extra=extra)
    missing = [p for p in shown if p not in sent.digests]
    if missing:
        raise RuntimeError(f"{label}: {', '.join(missing)} is in neither its vault nor a mirror of it "
                           "— refusing to run")
    base = head(str(profile.worker_vault_path))
    storage = f"job-{job['id']}"
    mark = box_ends.mark_end(storage, profile.id)
    try:
        text, answer = run_claude_in_box(prompt_text, profile, tree, conversation_id=storage,
                                         session_id=str(uuid.uuid4()), is_resume=False)
        if answer.tree is None:
            raise RuntimeError("the box handed no copy of the vault back, so nothing this run wrote was kept")
        taken = take(answer.tree, sent, profile.box_paths)
    finally:
        _end_job_storage(storage, profile, mark)
    if taken.refused:
        raise RuntimeError(f"{label} wrote outside {tuple(profile.box_paths)}: "
                           + "; ".join(f"{p} ({why})" for p, why in taken.refused[:10]))
    return _BoxRun(taken, base, sent, text)


def _end_job_storage(storage: str, profile: VaultProfile, mark: str) -> None:
    """A headless job's storage goes with the job (ADR-0095 §2), its parked tree with it when the run
    did not finish; its mark goes once the box has ended it. A box that cannot be asked, or still
    counts the run open, leaves the mark for the container's loop, which ends it as it ends `!end`'s
    (box_ends.py, claude/box.py drain_ends)."""
    try:
        answer = box.end_conversation(storage, profile.id)
    except box.BoxError as exc:
        answer = {"end": "unasked", "why": str(exc)}
    if answer.get("end") == "ended":
        box_ends.done(mark)
        logger.info("Ended the box storage of %s: %s", storage,
                    ", ".join(answer.get("deleted") or []) or "nothing there")
        return
    logger.warning("The box storage of %s was not ended yet (%s); its mark waits for the next drain",
                   storage, answer.get("why") or answer)


def _land_job(
    profile: VaultProfile,
    base: str,
    taken: Taken,
    job_file: str,
    message: str,
    *,
    force_paths: tuple[str, ...],
    writes: dict[str, tuple[bytes, bool]] | None = None,
):
    """A headless job's work onto main, whole or not at all (git_ops.land_run): what its box handed
    back, `writes` — the handler's own (the briefing's next job-file, a quiet day's section) — and
    the job-file moved pending -> done in the same commit, so a job that lands is never re-enqueued
    and one that does not stays pending. `force_paths` land under an ignore-all .gitignore, as
    commit_and_push force-stages them. A job-file that is not the queue's own is refused: its
    bytes would be committed. Returns the push's result."""
    parts = job_file.split("/")
    if len(parts) != 3 or parts[:2] != ["recording-jobs", "pending"] or parts[2] in ("", ".", ".."):
        raise RuntimeError(f"the job file {job_file!r} is not one of recording-jobs/pending/")
    vault_path = str(profile.worker_vault_path)
    with open(os.path.join(vault_path, job_file), "rb") as fh:
        archived = fh.read()
    landing = {**taken.writes, **(writes or {})}
    landing[os.path.join("recording-jobs", "done", os.path.basename(job_file))] = (archived, False)
    push, _refused = land_run(vault_path, base, landing, [*taken.deletes, job_file], message,
                              token_env=profile.git_token_env or TOKEN_ENV,
                              force_paths=force_paths, whole=True)
    return push
