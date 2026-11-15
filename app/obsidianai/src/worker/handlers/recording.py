"""Agentic recording job handlers (ADR-0038): recording_notes + recording_analysis.

A recording job hands a transcribed D&D session to a Claude Code agent running
INSIDE a campaign vault, and the worker commits the agent's diff. Two job types
share the `_run_recording_job` core (differing only in prompt / write-roots /
task-block / entity-index toggle):
  - **recording_notes** — in a player content vault: write the session note +
    MERGE-update the entity files the session touches (read-before-write).
  - **recording_analysis** (Stage 2b) — in the DM's private avernus-dm-vault:
    write the DM/player session analysis + table dynamics (reads, in the DM's
    mode, the session's plan and the vault's running notes, and prior analyses
    for deltas; touches nothing but vault/session-analysis/). The pair is named
    for its session and titled by the worker, and the recording's other files
    there go in the same commit ([[dm-analysis-filenames]]).

Both prompts take the one player roster, `prompts/_rosters.md`, in at assembly
(`{player_rosters}`), so a new player is one edit.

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
  run the agent in its box (Read/Write/Edit/Glob/Grep, opus, the box's 4-hour ceiling) ->
  take back only the lane's paths, any other write failing the job -> (notes) link every
  mention of a name the session note links (mention_links.py) -> land it with
  the job-file's archive pending->done in one commit -> the content repo's publish CI fires.

The job-file leaving pending/ on success is what stops the scanner re-enqueuing
it. A push conflict or any failure leaves it in pending/, so the next hourly
scan re-enqueues; after repeated failures the scanner escalates (Part E).

Every lane runs its agent in the agent's box (ADR-0095 §2, §4; since 2026-10-25,
[[obsidianai-headless-in-boxes]]): a small VM of its own per job, handed a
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
import re
import uuid
from typing import NamedTuple

import box_ends
from api_client import Bee1Client
from claude import box
from claude.handback import Sent, Taken, export_tree, take
from claude.prompt import PROMPTS_DIR, assemble_prompt
from claude.runner import run_claude_in_box
from config import Settings
from mention_links import link_mentions
from note_links import Notes
from vault.entities import build_entity_index_from_vault, format_entity_index
from vault.git_ops import (
    TOKEN_ENV,
    changed_paths,
    check_remote,
    ensure_vault,
    head,
    land_run,
    pull,
    reset_clean,
)
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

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

# Who plays whom, written once for both recording prompts (Daniel, 2026-11-13): each takes it in
# where it says `{player_rosters}` — a new player or character is one edit, which cannot drift.
ROSTERS_FILE = "_rosters.md"
ROSTERS_PLACEHOLDER = "{player_rosters}"

# The DM prepares each session in the vault the analysis runs in, one plan a session named for the
# day it is played (dm_avernus.md). A `dm`-mode analysis judges what was prepared against it, and
# the task names the plan or says there is none — the code's finding, never the agent's guess.
PLANS_DIR = "vault/plans"
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# The analysis pair is named for its session (Daniel, 2026-11-14, D3): the date, what the file is,
# the session's title from the players' notes — handed in by the scanner as `session_title`
# (recording_scan.py), absent when the notes gave none — and the recording's code:
# `2026-11-13_dm-analysis_Wyrmageddon_the_Unsquished_nvyeFfsVrvus.md` and its table-dynamics twin.
# Each page is titled `2026-11-13 · DM analysis · Wyrmageddon the Unsquished` — the date first, as
# in the name, because the DM site's explorer sorts pages by title (Daniel, 2026-11-15: "DC a").
ANALYSIS_DIR = "vault/session-analysis"
_PLAIN = re.compile(r"[A-Za-z0-9_-]+")          # a recording id, an analysis dir
_TITLE = re.compile(r"[\w-]{1,80}")             # recording_scan.py makes a note's title this plain
_MODE_LABELS = {"dm": "DM analysis", "player": "Player analysis"}
DYNAMICS_LABEL = "Table dynamics"

# The notes agent links an entity once, where the note first names it; the worker links the rest of
# the session note's mentions before it lands (mention_links.py, [[session-notes-link-every-mention]]).
SESSIONS_DIR = "vault/Sessions"
_RECORDING_ID = re.compile(r"""^recording_id:[ \t]*["']?([^"'\s]+)""", re.M)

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
    avernus-dm-vault. The agent reads the transcript, in `dm` mode the session's
    plan and the vault's running notes, and recent prior analyses (for deltas),
    and writes the two docs the task names under vault/session-analysis/; the
    worker titles them and removes the recording's other files (`_name_analysis`)."""
    return _run_recording_job(
        job, api_client, config, profile,
        prompt_file="recording_analysis.md",
        write_roots=ANALYSIS_WRITE_ROOTS,
        index_mounts=False,
        build_index=False,             # the agent reads the prep it needs itself,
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
    plan = None
    if commit_kind == "analysis":
        plan = _session_plan(vault_path, payload)
        task_block = _build_analysis_task_block(payload, plan)
    elif commit_kind == "meeting":
        task_block = _build_meeting_task_block(payload)
    else:
        task_block = _build_task_block(payload)
    prompt_text = _assemble_recording_prompt(
        payload, profile, prompt_file=prompt_file, index_mounts=index_mounts,
        build_index=build_index, task_block=task_block,
    )

    # 4–7 in the agent's box: the run on a copy, its paths taken back, landed with the archive.
    _box_paths_within(profile, write_roots)
    transcript = payload["transcript_path"]
    extra = _transcript_for_box(profile, transcript)
    logger.info("Running recording_%s agent in a box for session %s (vault=%s)",
                commit_kind, session, profile.id)
    # The box must be shown what the task names: the transcript (from its mirror, or the vault's own
    # copy) and the plan it was told to read — a copy without them is refused before a box is spent.
    shown = (() if extra else (transcript,)) + ((plan,) if plan else ())
    run = _job_in_box(job, profile, prompt_text, extra=extra,
                      label=f"recording agent for session {session}",
                      shown=shown)
    writes: dict[str, tuple[bytes, bool]] = {}
    deletes: list[str] = []
    if commit_kind == "notes":
        writes = _link_session_note(run, payload["recording_id"])
    elif commit_kind == "analysis":
        writes, deletes = _name_analysis(run, payload)
    push = _land_job(profile, run.base, run.taken, job_file,
                     f"{commit_kind}: session {session} (agentic, ADR-0038)",
                     force_paths=FORCE_STAGE_ROOTS, writes=writes, deletes=deletes)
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

    # Refresh each read-only mount (the _recordings transcript mirror), which the job's
    # transcript is read from (`_transcript_for_box`).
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
    transcript->vault job; validated in the Stage-1 spike) with the player roster
    taken in where it says `{player_rosters}`, the entity index (notes only —
    analysis passes build_index=False), and the task block. Mirrors
    assemble_prompt's tag structure exactly."""
    system_prompt = (PROMPTS_DIR / prompt_file).read_text(encoding="utf-8")
    if ROSTERS_PLACEHOLDER in system_prompt:
        system_prompt = system_prompt.replace(
            ROSTERS_PLACEHOLDER,
            (PROMPTS_DIR / ROSTERS_FILE).read_text(encoding="utf-8").rstrip(),
        )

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


def _link_session_note(run: "_BoxRun", recording_id: str) -> dict[str, tuple[bytes, bool]]:
    """The session note this run wrote — the one under vault/Sessions/ whose frontmatter carries the
    job's recording_id — with every mention of a name its links use linked (mention_links.py), as
    {path: (bytes, executable)} for the landing; {} when the run wrote no such note, which the journal
    says. Links resolve in the vault as the run left it: the copy it was shown, less what it deleted,
    with what it wrote. A pass that fails lands the note as the agent wrote it and says so — the
    links are not worth a four-hour run's retry."""
    files = [p for p in run.sent.digests if p not in run.taken.deletes] + list(run.taken.writes)
    notes = Notes(p.removeprefix("vault/") for p in files if p.startswith("vault/"))
    linked: dict[str, tuple[bytes, bool]] = {}
    found = False
    for path, (data, executable) in run.taken.writes.items():
        if not (path.startswith(SESSIONS_DIR + "/") and path.endswith(".md")):
            continue
        try:
            text = data.decode("utf-8")
            head = text.split("\n---", 1)[0] if text.startswith("---") else ""
            rid = _RECORDING_ID.search(head)
            if not rid or rid.group(1) != recording_id:
                continue
            found = True
            result = link_mentions(text, notes, path.removeprefix("vault/"))
        except Exception:
            logger.exception("Could not link the mentions of %s; it lands as the agent wrote it", path)
            continue
        logger.info("Linked %s: %d mention(s) linked, %d folder link(s) given their text",
                    path, result.mentions, result.shown)
        if result.text != text:
            linked[path] = (result.text.encode("utf-8"), executable)
    if not found:
        logger.warning("The run wrote no session note carrying recording_id %s; nothing linked",
                       recording_id)
    return linked


def _session_plan(vault_path: str, payload: dict) -> str | None:
    """The plan a `dm`-mode analysis judges the session against: `vault/plans/session-<date>.md`
    when the clone holds it, else None, which the task block says out loud. `player` mode has no
    prep to read. The date becomes a path, so a date that is not one refuses the job."""
    if payload.get("analysis_mode") != "dm":
        return None
    date = str(payload.get("date", ""))
    if not _ISO_DATE.fullmatch(date):
        raise RuntimeError(f"the job's date {date!r} is not YYYY-MM-DD — refusing to look up its plan")
    rel = f"{PLANS_DIR}/session-{date}.md"
    return rel if os.path.isfile(os.path.join(vault_path, rel)) else None


def _build_analysis_task_block(payload: dict, plan: str | None = None) -> str:
    """The per-session analysis task (Stage 2b). Carries the mode (dm|player), the
    analysis dir and, in `dm` mode, the session's plan or that there is none; the
    agent reads the transcript at the mount path, the prep, and prior analyses, then
    writes the two docs at the paths `_analysis_files` names for the session."""
    adir = payload["analysis_dir"]
    date = payload["date"]
    rid = payload["recording_id"]
    mode = payload["analysis_mode"]
    analysis, dynamics = _analysis_files(payload)
    if mode != "dm":
        plan_line = ""
    elif plan:
        plan_line = f"- plan: `{plan}` — this session's prep\n"
    else:
        plan_line = (f"- plan: none — the vault holds no `{PLANS_DIR}/session-{date}.md`; "
                     "say so where you judge what was prepared\n")
    return (
        "Analyze this recorded session for the DM's private analysis vault.\n\n"
        f"- campaign: {payload['campaign']}\n"
        f"- session: {payload['session']}\n"
        f"- date: {date}\n"
        f"- recording_id: {rid}\n"
        f"- mode: {mode}\n"
        f"- analysis dir: {ANALYSIS_DIR}/{adir}/\n"
        f"{plan_line}\n"
        f"The transcript is at `{payload['transcript_path']}` — read it in full "
        "first. Then read what your instructions send you to — "
        + ("the prep, and " if mode == "dm" else "")
        + "the recent prior analyses in that dir for deltas — and "
        "write the two documents per your instructions, at exactly these paths:\n"
        f"- {analysis}\n"
        f"- {dynamics}"
    )


def _analysis_files(payload: dict) -> tuple[str, str]:
    """The two files a recording's analysis is, under its analysis dir: `<date>_<mode>-analysis_
    <Title>_<code>.md` and `<date>_table-dynamics_<Title>_<code>.md`, `_<Title>` left out when the
    job carries no `session_title`. Every part becomes a path, so one that is not plain refuses the
    job before a box is spent."""
    date, rid, mode, adir = (str(payload.get(k, "")) for k in
                             ("date", "recording_id", "analysis_mode", "analysis_dir"))
    if not (_ISO_DATE.fullmatch(date) and _PLAIN.fullmatch(rid) and _PLAIN.fullmatch(adir)
            and mode in _MODE_LABELS):
        raise RuntimeError(f"the analysis job's date {date!r}, recording_id {rid!r}, mode {mode!r} or "
                           f"dir {adir!r} is not plain — refusing to name its files")
    title = payload.get("session_title")
    if title is not None and not (isinstance(title, str) and _TITLE.fullmatch(title)):
        raise RuntimeError(f"the analysis job's session_title {title!r} is not a plain name — "
                           "refusing to name its files")
    mid = f"_{title}" if title else ""
    base = f"{ANALYSIS_DIR}/{adir}/{date}"
    return f"{base}_{mode}-analysis{mid}_{rid}.md", f"{base}_table-dynamics{mid}_{rid}.md"


def _page_title(payload: dict, label: str) -> str:
    """An analysis page's title: `2026-11-13 · DM analysis · Wyrmageddon the Unsquished` — the
    date and the label alone when the job carries no session title."""
    parts = [str(payload["date"]), label]
    if payload.get("session_title"):
        parts.append(str(payload["session_title"]).replace("_", " "))
    return " · ".join(parts)


def _titled(data: bytes, title: str) -> bytes:
    """An analysis as it lands: a `title:` line at its top — the DM site titles a page that has none
    by its file's name — and no title heading of the agent's own, which would show as a second
    title (Daniel, 2026-11-15: "DA a"). Frontmatter the agent wrote keeps its other lines."""
    text = data.decode("utf-8")
    front: list[str] = []
    if text.startswith("---\n"):
        end = text.find("\n---\n", 3)
        if end != -1:
            front = [ln for ln in text[4:end].split("\n") if ln and not ln.startswith("title:")]
            text = text[end + 5:]
    body = text.lstrip("\n")
    if body.startswith("# "):
        body = body.split("\n", 1)[1].lstrip("\n") if "\n" in body else ""
    head = "\n".join(["---", f"title: {json.dumps(title, ensure_ascii=False)}", *front, "---"])
    return f"{head}\n\n{body}".encode("utf-8")


def _of_recording(path: str, adir: str, rid: str) -> bool:
    """`path` is a file of recording `rid` in the analysis dir `adir`: named the way the analyses
    were since 2026-06-26 (`<date>_<code>_<kind>.md`) or are now (`<date>_<kind>[_<Title>]_<code>.md`)."""
    name = path[len(adir):] if path.startswith(adir) else ""
    code = re.escape(rid)
    return bool(name) and re.fullmatch(rf"\d{{4}}-\d{{2}}-\d{{2}}_(?:{code}_[^/]+|[^/]+_{code})\.md",
                                       name) is not None


def _name_analysis(run: "_BoxRun", payload: dict) -> tuple[dict[str, tuple[bytes, bool]], list[str]]:
    """The run's two documents as they land, each titled (`_titled`), and every other file of the
    recording its copy held in the analysis dir, to delete in the same commit — the code-named pair
    of before, an untitled pair the notes' title now replaces — so a recording keeps one pair. A run
    that did not write both documents, or wrote another file of the recording, fails the job by name:
    the files it would replace must never go with nothing in their place."""
    files = _analysis_files(payload)
    adir = files[0].rsplit("/", 1)[0] + "/"
    rid = payload["recording_id"]
    missing = [p for p in files if p not in run.taken.writes]
    if missing:
        raise RuntimeError(f"the analysis run did not write {', '.join(missing)} — nothing of it lands")
    stray = sorted(p for p in run.taken.writes if p not in files and _of_recording(p, adir, rid))
    if stray:
        raise RuntimeError(f"the analysis run wrote {', '.join(stray)} besides the two files it was "
                           "named — nothing of it lands")
    labels = (_MODE_LABELS[payload["analysis_mode"]], DYNAMICS_LABEL)
    writes = {}
    for path, label in zip(files, labels):
        data, executable = run.taken.writes[path]
        writes[path] = (_titled(data, _page_title(payload, label)), executable)
    deletes = sorted(p for p in run.sent.digests
                     if p not in files and p not in run.taken.deletes and _of_recording(p, adir, rid))
    if deletes:
        logger.info("The analysis of %s replaces %s", rid, ", ".join(deletes))
    return writes, deletes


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
    deletes: list[str] | None = None,
):
    """A headless job's work onto main, whole or not at all (git_ops.land_run): what its box handed
    back, `writes` and `deletes` — the handler's own (the briefing's next job-file, a quiet day's
    section, an analysis' titled pair and the files it replaces) — and the job-file moved pending ->
    done in the same commit, so a job that lands is never re-enqueued and one that does not stays
    pending. `force_paths` land under an ignore-all .gitignore, as commit_and_push force-stages
    them. A job-file that is not the queue's own is refused: its bytes would be committed. Returns
    the push's result."""
    parts = job_file.split("/")
    if len(parts) != 3 or parts[:2] != ["recording-jobs", "pending"] or parts[2] in ("", ".", ".."):
        raise RuntimeError(f"the job file {job_file!r} is not one of recording-jobs/pending/")
    vault_path = str(profile.worker_vault_path)
    with open(os.path.join(vault_path, job_file), "rb") as fh:
        archived = fh.read()
    landing = {**taken.writes, **(writes or {})}
    landing[os.path.join("recording-jobs", "done", os.path.basename(job_file))] = (archived, False)
    gone = [*taken.deletes, *(p for p in (deletes or []) if p not in taken.deletes), job_file]
    push, _refused = land_run(vault_path, base, landing, gone, message,
                              token_env=profile.git_token_env or TOKEN_ENV,
                              force_paths=force_paths, whole=True)
    return push
