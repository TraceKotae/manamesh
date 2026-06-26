"""Pipeline stage entrypoints — ``python -m app.cli <stage>``.

One invocation = one CI job of ci/recording-pipeline.yml, running inside a
campaign-repo checkout on a ``session/<date>_<id>`` branch. The repo is the
checkpoint store: every stage starts by moving to the branch TIP, checks
whether its artifact/commit already exists, does only the missing work, and
pushes its own commit with ``-o ci.skip``. A cancelled job re-run therefore
redoes at most the one track/call that was in flight.

Environment contract (set by the template + the per-repo stub + GitLab):

    CI_COMMIT_BRANCH    session/<date>_<id>      (the branch IS the job id)
    CI_PROJECT_DIR      the checkout             (cwd fallback)
    CI_PROJECT_PATH     campaigns/<repo>
    CI_SERVER_HOST / CI_API_V4_URL
    CAMPAIGN            avernus|pirates|meetings (stub variable)
    ANALYSIS_MODE       dm|player|none           (stub variable)
    CAMPAIGNS_BOT_TOKEN the campaigns group bot  (group CI variable, masked)
    WHISPER_URL / CLAUDE_URL                     (manamesh-ci aliases)

Stages:
    transcribe    flacs -> per-track checkpoint JSONs -> merged transcript.txt
    notes         transcript -> session notes + entities (or meeting summary)
    wikilink      additive [[links]] over the files the notes commit touched
    analyze       DM/player analysis -> avernus-dm-vault via branch + MR
    finalize      MR session branch -> main, immediate merge (retry the race)
    land-enqueue  (ADR-0038) land transcript on -recordings/main + drop a
                  recording_notes job-file into the content repo for the portal
                  (replaces notes/wikilink/analyze/finalize for player campaigns)
"""

import argparse
import json
import logging
import os
import re
import sys
import tempfile
from pathlib import Path

from app import config, dm_analysis, gitrepo, glapi, notes, transcribe, wikilinker
from app.main import find_audio_tracks
from app.whisperclient import result_from_dict, result_to_dict

logger = logging.getLogger("pipeline")

TRANSCRIPT_NAME = "transcript.txt"


class StageError(Exception):
    """The stage cannot proceed; message is the operator-facing reason."""


# ---------------------------------------------------------------------------
# Environment plumbing
# ---------------------------------------------------------------------------

def _require_env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise StageError(f"required environment variable {name} is not set")
    return value


def repo_root() -> Path:
    return Path(os.environ.get("CI_PROJECT_DIR") or os.getcwd())


def session_from_branch() -> tuple[str, str, str]:
    """(session, date_str, recording_id) from CI_COMMIT_BRANCH."""
    branch = _require_env("CI_COMMIT_BRANCH")
    if not branch.startswith("session/"):
        raise StageError(f"not a session branch: {branch}")
    session = branch.removeprefix("session/")
    date_str, _, recording_id = session.partition("_")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_str) or not recording_id:
        raise StageError(f"branch does not carry <YYYY-MM-DD>_<id>: {branch}")
    return session, date_str, recording_id


def parse_channel_from_info(info_path: Path) -> str:
    """The channel name from Craig's info.txt, trailing (id) stripped.

    Format observed live:  ``Channel:\\t\\tTrace (1514678652691021995)``.
    """
    try:
        text = info_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "unknown"
    for line in text.splitlines():
        if line.startswith("Channel:"):
            value = line.partition(":")[2].strip()
            value = re.sub(r"\s*\(\d+\)\s*$", "", value)
            return value or "unknown"
    return "unknown"


def _write_atomic(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.rename(path)


# ---------------------------------------------------------------------------
# transcribe
# ---------------------------------------------------------------------------

def cmd_transcribe() -> None:
    repo = repo_root()
    session, _, _ = session_from_branch()
    branch = f"session/{session}"
    project = _require_env("CI_PROJECT_PATH")

    gitrepo.fetch_checkout_tip(repo, branch)

    tdir = repo / "transcripts" / session
    transcript_path = tdir / TRANSCRIPT_NAME
    if transcript_path.is_file() and transcript_path.stat().st_size > 0:
        logger.info(f"{session}: merged transcript already committed — nothing to do")
        return

    rec_dir = repo / "recordings" / session
    if not rec_dir.is_dir():
        raise StageError(f"recordings/{session}/ missing — was this branch ingested?")

    # Audio only; raw.dat (the opus original) stays a pointer.
    gitrepo.lfs_pull(
        repo,
        include=f"recordings/{session}/*",
        exclude=f"recordings/{session}/raw.dat",
    )

    tracks = find_audio_tracks(rec_dir)
    if not tracks:
        raise StageError(f"recordings/{session}/ holds no audio tracks")

    tracks_sub = tdir / "tracks"
    tracks_sub.mkdir(parents=True, exist_ok=True)

    results = []
    total = len(tracks)
    for i, track in enumerate(tracks, start=1):
        ckpt = tracks_sub / f"{track.stem}.json"
        if ckpt.is_file():
            logger.info(f"{session}: track {track.stem} already transcribed, skipping [{i}/{total}]")
            results.append(result_from_dict(json.loads(ckpt.read_text(encoding="utf-8"))))
            continue
        speaker = transcribe.parse_speaker_from_filename(track.name)
        result = transcribe.transcribe_track(track, speaker)
        _write_atomic(ckpt, json.dumps(result_to_dict(result), ensure_ascii=False))
        rel = str(ckpt.relative_to(repo))
        gitrepo.commit(repo, f"transcribe({session}): track {track.stem} [{i}/{total}]", [rel])
        gitrepo.push(repo, project, branch)
        results.append(result)

    merged = transcribe.merge_transcripts(results)
    _write_atomic(transcript_path, merged + "\n")
    rel = str(transcript_path.relative_to(repo))
    gitrepo.commit(
        repo,
        f"transcribe({session}): merged transcript ({len(merged)} chars, {total} tracks)",
        [rel],
    )
    gitrepo.push(repo, project, branch)
    logger.info(f"{session}: transcription complete")


# ---------------------------------------------------------------------------
# notes
# ---------------------------------------------------------------------------

def _read_transcript(repo: Path, session: str) -> str:
    transcript_path = repo / "transcripts" / session / TRANSCRIPT_NAME
    if not transcript_path.is_file():
        raise StageError(f"transcripts/{session}/{TRANSCRIPT_NAME} missing — transcribe did not run?")
    return transcript_path.read_text(encoding="utf-8")


def _speaker_count(repo: Path, session: str) -> int:
    return len(list((repo / "transcripts" / session / "tracks").glob("*.json")))


def cmd_notes() -> None:
    repo = repo_root()
    session, date_str, recording_id = session_from_branch()
    branch = f"session/{session}"
    project = _require_env("CI_PROJECT_PATH")
    campaign = _require_env("CAMPAIGN")

    gitrepo.fetch_checkout_tip(repo, branch)
    if gitrepo.stage_done(repo, "notes", session):
        logger.info(f"{session}: notes commit already on this run — skipping")
        return

    transcript = _read_transcript(repo, session)

    if campaign in config.SIMPLE_CAMPAIGNS:
        info = repo / "recordings" / session / "info.txt"
        if info.is_file():
            gitrepo.lfs_pull(repo, include=f"recordings/{session}/info.txt")
        channel = parse_channel_from_info(info)
        summary = notes.generate_meeting_summary(transcript, channel, date_str)
        rel = f"{config.VAULT_DIR}/{date_str}_{notes.sanitize_channel(channel)}.md"
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(summary, encoding="utf-8")
        message = f"notes({session}): meeting summary (#{channel})"
        written = [rel]
    else:
        existing = notes.load_existing_content(repo, date_str, recording_id)
        session_notes = notes.generate_session_notes(
            transcript,
            campaign=campaign,
            date_str=date_str,
            repo_path=repo,
            speaker_count=_speaker_count(repo, session),
            existing_content=existing,
        )
        session_rel = notes.write_session_notes(
            repo, session_notes.markdown, date_str, recording_id, title=session_notes.title,
        )
        entity_rels = notes.update_entity_files(repo, session_notes.entities)
        title = session_notes.title or "session notes"
        message = f"notes({session}): {title} + {len(entity_rels)} entities"
        written = [session_rel, *entity_rels]

    if not gitrepo.commit(repo, message, written):
        raise StageError(f"{session}: notes stage produced no changes — refusing to continue silently")
    gitrepo.push(repo, project, branch)
    logger.info(f"{session}: notes committed ({len(written)} file(s))")


# ---------------------------------------------------------------------------
# wikilink
# ---------------------------------------------------------------------------

def cmd_wikilink() -> None:
    repo = repo_root()
    session, _, _ = session_from_branch()
    branch = f"session/{session}"
    project = _require_env("CI_PROJECT_PATH")
    campaign = _require_env("CAMPAIGN")

    if campaign in config.SIMPLE_CAMPAIGNS:
        logger.info(f"{session}: {campaign} carries no entities — linker skipped")
        return

    gitrepo.fetch_checkout_tip(repo, branch)
    if gitrepo.stage_done(repo, "wikilink", session):
        logger.info(f"{session}: wikilink commit already on this run — skipping")
        return

    notes_sha = gitrepo.find_stage_commit(repo, "notes", session)
    if not notes_sha:
        raise StageError(f"{session}: no notes commit found to link")

    touched = [
        p for p in gitrepo.changed_files_of_commit(repo, notes_sha)
        if p.startswith(f"{config.VAULT_DIR}/") and p.endswith(".md")
    ]
    if not touched:
        logger.info(f"{session}: notes commit touched no vault files — nothing to link")
        return

    lookup = wikilinker.build_entity_lookup(repo)
    if not lookup:
        logger.info(f"{session}: no entities in vault yet — linker skipped")
        return

    logger.info(f"{session}: linking {len(touched)} file(s)")
    changed = wikilinker.link_files(repo, touched, lookup)
    if not changed:
        logger.info(f"{session}: linker modified nothing")
        return

    gitrepo.commit(repo, f"wikilink({session}): linked {len(changed)} file(s)", changed)
    gitrepo.push(repo, project, branch)
    logger.info(f"{session}: wikilink committed ({len(changed)} file(s))")


# ---------------------------------------------------------------------------
# analyze
# ---------------------------------------------------------------------------

def cmd_analyze() -> None:
    repo = repo_root()
    session, date_str, _ = session_from_branch()
    branch = f"session/{session}"
    campaign = _require_env("CAMPAIGN")
    mode = os.environ.get("ANALYSIS_MODE", "none")

    if mode not in ("dm", "player"):
        logger.info(f"{session}: ANALYSIS_MODE={mode!r} requests no analysis")
        return

    gitrepo.fetch_checkout_tip(repo, branch)
    transcript = _read_transcript(repo, session)

    with tempfile.TemporaryDirectory(prefix="dm-vault.") as tmp:
        vault = gitrepo.clone_shallow(config.DM_VAULT_PROJECT, Path(tmp) / "vault")

        adir = dm_analysis.analysis_dir_name(campaign)
        primary, dynamics = dm_analysis.analysis_filenames(date_str, mode)
        base = vault / config.VAULT_DIR / "session-analysis" / adir
        if (base / primary).is_file() and (base / dynamics).is_file():
            logger.info(f"{session}: analysis already in the vault — skipping")
            return

        written = dm_analysis.run_analysis_stage(transcript, campaign, date_str, mode, vault)

        analysis_branch = f"analysis/{campaign}-{session}"
        gitrepo.checkout_new_branch(vault, analysis_branch)
        if not gitrepo.commit(
            vault,
            f"analysis({campaign} {session}): {mode} analysis + table dynamics",
            written,
        ):
            raise StageError(f"{session}: analysis stage produced no changes")
        gitrepo.push(vault, config.DM_VAULT_PROJECT, analysis_branch, ci_skip=False)

    outcome = glapi.ensure_merged(
        config.DM_VAULT_PROJECT,
        analysis_branch,
        title=f"Analysis: {campaign} session {session}",
    )
    logger.info(f"{session}: analysis {outcome}")


# ---------------------------------------------------------------------------
# finalize
# ---------------------------------------------------------------------------

def cmd_finalize() -> None:
    session, _, _ = session_from_branch()
    branch = f"session/{session}"
    project = _require_env("CI_PROJECT_PATH")

    outcome = glapi.ensure_merged(project, branch, title=f"Session {session}")
    logger.info(f"{session}: {outcome}")


# ---------------------------------------------------------------------------
# land+enqueue (ADR-0038) — the agentic-notes trigger, in the -recordings repo
# ---------------------------------------------------------------------------

def cmd_land_enqueue() -> None:
    """Land the transcript on the -recordings repo's main, then drop the agentic
    job-files into the portal's git-as-queue: a recording_notes job into the
    CONTENT repo, and — for campaigns with an analysis mode — a recording_analysis
    job into the DM analysis vault. Replaces notes/wikilink/analyze/finalize for
    the player campaigns after the ADR-0038 split.

    Runs in the -recordings repo (CI_PROJECT_PATH), on a session/* branch.
    Idempotent: re-running re-merges (no-op if already merged) and re-writes the
    same job-files (gitrepo.commit returns False when unchanged → no push).
    """
    session, date_str, recording_id = session_from_branch()
    branch = f"session/{session}"
    project = _require_env("CI_PROJECT_PATH")     # the -recordings repo
    campaign = _require_env("CAMPAIGN")

    # Meetings (ADR-0038 Stage 3) are the single-repo case: content == recordings
    # == this repo (campaigns/meeting-minutes), one plain summary, no entities and
    # no analysis. Handle it on its own and return.
    if campaign in config.SIMPLE_CAMPAIGNS:
        _land_enqueue_meeting(project, branch, session, date_str, recording_id, campaign)
        return

    content_project = config.CONTENT_REPOS.get(campaign)
    if not content_project:
        raise StageError(
            f"no content repo for CAMPAIGN={campaign!r} — land+enqueue is for the "
            f"player campaigns ({', '.join(sorted(config.CONTENT_REPOS))})"
        )

    # 1. Land the transcript (+ audio) on the -recordings repo's main, so the
    #    portal's read-only _recordings mounts (tracking main) see it.
    outcome = glapi.ensure_merged(project, branch, title=f"Session {session}")
    logger.info(f"{session}: landed transcript on {project} main -> {outcome}")

    # 2. Enqueue a recording_notes job into the content repo's main. The agent
    #    reads the transcript via the content vault's own _recordings/ mount.
    notes_job = f"recording-jobs/pending/{session}__notes.json"
    _enqueue_job_file(content_project, notes_job, "recording_notes", session, {
        "session": session,
        "date": date_str,
        "recording_id": recording_id,
        "campaign": campaign,
        "transcript_path": f"_recordings/transcripts/{session}/{TRANSCRIPT_NAME}",
        "job_file": notes_job,
    })

    # 3. Enqueue a recording_analysis job into the DM analysis vault for campaigns
    #    that get one (avernus→dm, pirates→player). The DM vault mounts each
    #    campaign's transcripts at _recordings_<campaign>/.
    mode = config.ANALYSIS_MODES.get(campaign)
    if not mode:
        logger.info(f"{session}: CAMPAIGN={campaign!r} requests no analysis — done")
        return
    analysis_job = f"recording-jobs/pending/{session}__analysis.json"
    _enqueue_job_file(config.DM_VAULT_PROJECT, analysis_job, "recording_analysis", session, {
        "session": session,
        "date": date_str,
        "recording_id": recording_id,
        "campaign": campaign,
        "analysis_mode": mode,
        "analysis_dir": config.ANALYSIS_DIRS.get(campaign, campaign),
        "transcript_path": f"_recordings_{campaign}/transcripts/{session}/{TRANSCRIPT_NAME}",
        "job_file": analysis_job,
    })


def _enqueue_job_file(
    project: str, job_file: str, kind: str, session: str, payload: dict
) -> None:
    """Drop one git-as-queue job-file onto `project`'s main: clone shallow, write
    the JSON, commit (force — recording-jobs/ may be gitignored) + push (ci.skip,
    so no empty pipeline; the path is outside vault/ so it never trips publish),
    and assert it landed. Idempotent: an unchanged job-file no-ops (commit→False).

    force=True + the post-condition exist because the queue is the ONLY handoff to
    the portal — a content repo whose ignore-all .gitignore forgot the
    `!recording-jobs/**` whitelist would otherwise silently (or cryptically) drop
    the job and strand the session."""
    with tempfile.TemporaryDirectory(prefix="enqueue.") as tmp:
        repo = gitrepo.clone_shallow(project, Path(tmp) / "repo")
        target = repo / job_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        if gitrepo.commit(repo, f"enqueue({session}): {kind} job", [job_file], force=True):
            gitrepo.push(repo, project, "main", ci_skip=True)
            logger.info(f"{session}: enqueued {kind} job -> {project}")
        else:
            logger.info(f"{session}: {kind} job-file already in {project} — nothing to enqueue")
        if not gitrepo.is_tracked(repo, job_file):
            raise StageError(
                f"{session}: {job_file} did not land in {project} — is recording-jobs/ "
                f"whitelisted in its .gitignore? The git-as-queue needs `!recording-jobs/` "
                f"+ `!recording-jobs/**`."
            )


def _land_enqueue_meeting(
    project: str, branch: str, session: str, date_str: str,
    recording_id: str, campaign: str,
) -> None:
    """Meetings fold (ADR-0038 Stage 3): content == recordings == this repo. Land
    the transcript on main, then drop ONE recording_meeting job-file here. The
    portal's `meetings` profile clones this repo and the agent reads
    transcripts/<s>/transcript.txt straight from its own clone (no _recordings
    mount), then writes a single vault/<date>_<channel>.md summary. No entities,
    no wikilinks, no analysis — the simple summary case the old SIMPLE_CAMPAIGNS
    path covered, now agentic so app/claude can retire."""
    outcome = glapi.ensure_merged(project, branch, title=f"Meeting {session}")
    logger.info(f"{session}: landed transcript on {project} main -> {outcome}")

    channel = _meeting_channel(repo_root(), session)
    note_rel = f"{config.VAULT_DIR}/{date_str}_{_sanitize_channel(channel)}.md"
    meeting_job = f"recording-jobs/pending/{session}__meeting.json"
    _enqueue_job_file(project, meeting_job, "recording_meeting", session, {
        "session": session,
        "date": date_str,
        "recording_id": recording_id,
        "campaign": campaign,
        "channel": channel,
        "note_path": note_rel,
        "transcript_path": f"transcripts/{session}/{TRANSCRIPT_NAME}",
        "job_file": meeting_job,
    })


def _meeting_channel(repo: Path, session: str) -> str:
    """The Discord channel name from the session's Craig info.txt (LFS), the
    human label for the meeting note. info.txt is LFS-tracked (recordings/**); a
    smudge-skipped checkout has only a pointer, so pull the one small file before
    parsing. Mirrors the old cmd_notes meeting branch."""
    info = repo / "recordings" / session / "info.txt"
    if info.is_file():
        gitrepo.lfs_pull(repo, include=f"recordings/{session}/info.txt")
    return parse_channel_from_info(info)


def _sanitize_channel(channel: str) -> str:
    """Make a Discord channel name safe as a filename component: word chars, dots
    and dashes survive; anything else collapses to one underscore. (Kept here so
    land-enqueue stays self-contained once notes.py is deleted in Stage 3.)"""
    cleaned = re.sub(r"[^\w.-]+", "_", channel, flags=re.UNICODE).strip("_")
    return cleaned or "unknown"


# ---------------------------------------------------------------------------

STAGES = {
    "transcribe": cmd_transcribe,
    "notes": cmd_notes,
    "wikilink": cmd_wikilink,
    "analyze": cmd_analyze,
    "finalize": cmd_finalize,
    "land-enqueue": cmd_land_enqueue,
}


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    parser = argparse.ArgumentParser(prog="app.cli", description=__doc__)
    parser.add_argument("stage", choices=sorted(STAGES))
    args = parser.parse_args(argv)

    try:
        STAGES[args.stage]()
    except StageError as e:
        logger.error(f"{args.stage}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
