"""Pipeline stage entrypoints — ``python -m app.cli <stage>``.

One invocation = one CI job (ci/recording-transcribe.yml for the player
`-recordings` repos, ci/recording-meetings.yml for meeting-minutes), running
inside a campaign-repo checkout on a ``session/<date>_<id>`` branch. The repo is
the checkpoint store: transcribe starts at the branch TIP, checks whether its
artifact already exists, does only the missing work, and pushes its own commit
with ``-o ci.skip``. A cancelled job re-run therefore redoes at most the one
track that was in flight.

ADR-0038 retired the LLM stages (notes/wikilink/analyze/finalize) — they ran the
single-shot app/claude generate pod — onto agentic Claude-Code jobs on the
obsidianai portal. Only transcribe + land-enqueue remain here: transcribe makes
the transcript, land-enqueue lands it + drops a job-file the portal consumes.

Environment contract (set by the template + the per-repo stub + GitLab):

    CI_COMMIT_BRANCH    session/<date>_<id>      (the branch IS the job id)
    CI_PROJECT_DIR      the checkout             (cwd fallback)
    CI_PROJECT_PATH     campaigns/<repo>
    CI_SERVER_HOST / CI_API_V4_URL
    CAMPAIGN            avernus|pirates|meetings (stub variable; selects routing)
    CAMPAIGNS_BOT_TOKEN the campaigns group bot  (group CI variable, masked)
    WHISPER_URL                                  (manamesh-ci alias)

Stages:
    transcribe    flacs -> per-track checkpoint JSONs -> merged transcript.txt
    land-enqueue  (ADR-0038) land the transcript on main + drop a recording job-
                  file (recording_notes for players, recording_meeting for
                  meetings; + recording_analysis into the DM vault) for the portal
"""

import argparse
import json
import logging
import os
import re
import sys
import tempfile
from pathlib import Path

from app import config, gitrepo, glapi, transcribe
from app.main import find_audio_tracks
from app.whisperclient import result_from_dict, result_to_dict

logger = logging.getLogger("pipeline")

TRANSCRIPT_NAME = "transcript.txt"

# A track no larger than this holds no audio: it is an empty container. Craig's cook
# leaves one — `1.flac`, 65 bytes, which are the flac encoder's own usage line (`Type "flac"
# for a usage summary…`), no audio at all — for a recording nobody spoke in (measured on
# meeting-minutes: 2026-08-11_WaGlFhbp5xpQ, 2026-08-27_fKJPJFBbAmWp; read 2026-12-02); the
# smallest spoken track on record there is 325 KB for sixteen seconds. Bytes, not a
# header field, so the rule is the same for every extension find_audio_tracks takes.
EMPTY_TRACK_MAX_BYTES = 4096

# How many times one job-file's push may find that main moved under it and be made again on a
# fresh clone; one more such push fails the stage. The bound obsidianai's worker keeps for its
# own pushes to these same repos (app/obsidianai/src/worker/vault/git_ops.py MAX_PUSH_REBASES).
MAX_PUSH_RACES = 3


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

def _refuse_audio_that_came_back_empty(track: Path, result) -> None:
    """A track that holds audio and comes back as nothing fails the stage, by name.

    whisper answers 200 with `duration: 0.0` and no segments for a file it decoded
    nothing of. For four days in September 2026 that file was an LFS pointer handed
    over instead of the audio, every transcript was one byte, every note said nothing
    was said, and every step was green ([[recording-silent-failures]]). The pointer is
    refused before whisper now (gitrepo.lfs_pull); this refuses the SYMPTOM, whatever
    the next cause is.

    A recording nobody spoke in gives the same answer and is not a fault: its track is
    an empty container, and it keeps its (empty) transcript and its note — Daniel,
    2026-10-07: "nothing was said is probably the best". What tells the two apart is
    what was stored, never what came back, so the size is the test.
    """
    if result.segments or result.duration:
        return
    size = track.stat().st_size
    if size <= EMPTY_TRACK_MAX_BYTES:
        return
    raise StageError(
        f"{track.name}: {size} bytes of audio came back from whisper as 0.0 s with no "
        f"speech — nothing of it was decoded. (A track nobody spoke in is an empty "
        f"container of at most {EMPTY_TRACK_MAX_BYTES} bytes, and passes.)"
    )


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
            result = result_from_dict(json.loads(ckpt.read_text(encoding="utf-8")))
            # A checkpoint written before this rule existed says the same thing a fresh
            # answer would, and is refused the same way: the runbook's re-ingest starts
            # the session without it.
            _refuse_audio_that_came_back_empty(track, result)
            results.append(result)
            continue
        speaker = transcribe.parse_speaker_from_filename(track.name)
        result = transcribe.transcribe_track(track, speaker)
        # BEFORE the checkpoint: a checkpoint makes every retry skip the track.
        _refuse_audio_that_came_back_empty(track, result)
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

    A push that main's move turned away — obsidianai's notes, a chat edit or a push by
    hand landed between this clone and its push; the pipeline lane runs one job at a
    time, so never another landing — is made again on a fresh clone of the new main,
    MAX_PUSH_RACES times at most. The fresh clone also finds a main that already holds
    this very job-file, and pushes nothing. GitLab's own refusal, and a push that never
    reached GitLab, are never retried: the stage fails by name and the recording lane's
    rule L names the session ([[land-enqueue-loses-push-race]]). Each job-file retries
    only its own push, so a lost push into the DM vault never asks for the notes again.

    force=True + the post-condition exist because the queue is the ONLY handoff to
    the portal — a content repo whose ignore-all .gitignore forgot the
    `!recording-jobs/**` whitelist would otherwise silently (or cryptically) drop
    the job and strand the session."""
    races = 0
    while True:
        with tempfile.TemporaryDirectory(prefix="enqueue.") as tmp:
            repo = gitrepo.clone_shallow(project, Path(tmp) / "repo")
            target = repo / job_file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            if gitrepo.commit(repo, f"enqueue({session}): {kind} job", [job_file], force=True):
                try:
                    gitrepo.push(repo, project, "main", ci_skip=True)
                except gitrepo.PushRaceLost as e:
                    races += 1
                    if races > MAX_PUSH_RACES:
                        raise StageError(
                            f"{session}: main of {project} moved under {races} pushes of the "
                            f"{kind} job-file in a row, and the job-file is not there — retry "
                            f"the job once main is quiet"
                        ) from e
                    logger.warning(
                        f"{session}: main of {project} moved under the {kind} job-file's push "
                        f"— cloning it again ({races} of {MAX_PUSH_RACES})"
                    )
                    continue
                after = f", after main moved under {races} push(es)" if races else ""
                logger.info(f"{session}: enqueued {kind} job -> {project}{after}")
            else:
                logger.info(f"{session}: {kind} job-file already in {project} — nothing to enqueue")
            if not gitrepo.is_tracked(repo, job_file):
                raise StageError(
                    f"{session}: {job_file} did not land in {project} — is recording-jobs/ "
                    f"whitelisted in its .gitignore? The git-as-queue needs `!recording-jobs/` "
                    f"+ `!recording-jobs/**`."
                )
            return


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
    and dashes survive; anything else collapses to one underscore."""
    cleaned = re.sub(r"[^\w.-]+", "_", channel, flags=re.UNICODE).strip("_")
    return cleaned or "unknown"


# ---------------------------------------------------------------------------

STAGES = {
    "transcribe": cmd_transcribe,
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
    # Name the interpreter in every stage's log: the image is a nix build ([[ci-tool-images-nix]]),
    # so the resolved path is a store path — the job log's own proof of WHICH python ran.
    logger.info(f"{args.stage}: python {sys.version.split()[0]} at {os.path.realpath(sys.executable)}")

    try:
        STAGES[args.stage]()
    except (StageError, gitrepo.GitError) as e:
        # A refused git step (an LFS pull that left pointers, a push that failed) is a
        # named stage failure, not a traceback: the job log says which exit it took.
        logger.error(f"{args.stage}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
