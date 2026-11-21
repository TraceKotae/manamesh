"""Drop-folder transcription worker.

A session folder appearing in Inbox/ IS the job — Craig's cooked output
carries all metadata (info.txt: guild/channel/requester/tracks; speakers in
the track filenames), so there are no job files and no trigger service:

    Inbox/2026-03-27_29oZgqzRC1QL/
        info.txt            Craig metadata (kept with the artifact)
        raw.dat
        1-player1.flac      per-speaker tracks → one whisper POST each
        2-player2.flac     (v2's cook wrote 1-player1_0.flac; both read the same —
                            transcribe.parse_speaker_from_filename)

Pickup waits for the folder to go quiescent (two identical poll snapshots),
so non-atomic copies are safe; `mv` into Inbox/ is still the recommended drop.
Each track is transcribed over the mesh, segments are merged chronologically
across speakers, corrections + repetition collapse applied, and transcript.txt
is written INTO the session folder — recordings and transcript stay together
as one artifact. Only then does the folder move to Processed/ (atomic, same
filesystem). Failures move to Failed/ with an error.log; `mv` back to Inbox/
retries.

Single-threaded by design: whisper serializes jobs anyway (FIFO queue), and
sequential sessions keep resume trivial — an Inbox folder that already has a
transcript.txt skips transcription. Phase 8 inserts the LLM notes stage (the
pipeline's value step) between the transcript and the move, in this same
stage-per-checkpoint shape: each stage checks its artifact and skips if done.

Polling (not inotify) is deliberate: the Phase-8 inbox is the NAS share Craig
cooks into (NFS emits no inotify events), surfaced to humans via Nextcloud.
"""

import logging
import os
import shutil
import signal
import sys
import time
import traceback
from pathlib import Path

from app import config, transcribe
from app.whisperclient import TranscriptionError

logger = logging.getLogger(__name__)

AUDIO_EXTENSIONS = {".flac", ".wav", ".mp3", ".m4a", ".ogg", ".opus"}
TRANSCRIPT_NAME = "transcript.txt"

shutdown_requested = False


def _handle_signal(signum, frame):
    global shutdown_requested
    logger.info("Shutdown requested...")
    shutdown_requested = True


def find_audio_tracks(session_dir: Path) -> list[Path]:
    """Audio files directly in the session folder, in Craig track order (name-sorted)."""
    return sorted(
        p for p in session_dir.iterdir()
        if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
    )


def discover_sessions(inbox: Path) -> list[Path]:
    """Session folders (directories holding at least one audio track), oldest name first.

    Craig folders are date-prefixed (YYYY-MM-DD_id), so name order is age order.
    A directory without audio yet (mid-copy) is simply not a session yet.
    """
    if not inbox.is_dir():
        return []
    return sorted(d for d in inbox.iterdir() if d.is_dir() and find_audio_tracks(d))


def session_signature(session_dir: Path) -> tuple:
    """Snapshot of every file's (path, size, mtime) — quiescence detection."""
    entries = []
    for p in sorted(session_dir.rglob("*")):
        if p.is_file():
            st = p.stat()
            entries.append((str(p.relative_to(session_dir)), st.st_size, st.st_mtime_ns))
    return tuple(entries)


def pick_ready_session(sessions: list[Path], signatures: dict[Path, tuple]) -> Path | None:
    """First session whose snapshot matches the previous poll; refresh the rest.

    Mutates `signatures` (the watcher's memory between polls) and prunes
    entries for sessions that vanished (processed, or removed by hand).
    """
    ready = None
    current = set(sessions)
    for stale in [s for s in signatures if s not in current]:
        del signatures[stale]
    for session in sessions:
        sig = session_signature(session)
        if ready is None and signatures.get(session) == sig:
            ready = session
        signatures[session] = sig
    return ready


def unique_destination(dest_root: Path, name: str) -> Path:
    """dest_root/name, suffixed -2, -3, ... if a previous run already used it."""
    dest = dest_root / name
    counter = 2
    while dest.exists():
        dest = dest_root / f"{name}-{counter}"
        counter += 1
    return dest


def process_session(session_dir: Path, processed_dir: Path, transcribe_fn=transcribe.transcribe_track) -> Path:
    """Transcribe one session folder and move it to Processed/. Returns the new path.

    Stage-per-checkpoint: a present, non-empty transcript.txt skips
    transcription (crash-safe resume — a re-POST of finished hours-long work
    is the expensive mistake this avoids).
    """
    transcript_path = session_dir / TRANSCRIPT_NAME

    if transcript_path.is_file() and transcript_path.stat().st_size > 0:
        logger.info(f"{session_dir.name}: transcript already present, resuming at move")
    else:
        tracks = find_audio_tracks(session_dir)
        logger.info(f"{session_dir.name}: {len(tracks)} track(s)")
        results = []
        for track in tracks:
            speaker = transcribe.parse_speaker_from_filename(track.name)
            results.append(transcribe_fn(track, speaker))
        merged = transcribe.merge_transcripts(results)

        # Write-then-rename + fsync: the transcript exists fully or not at all.
        tmp_path = session_dir / (TRANSCRIPT_NAME + ".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(merged + "\n")
            f.flush()
            os.fsync(f.fileno())
        tmp_path.rename(transcript_path)
        logger.info(f"{session_dir.name}: transcript written ({len(merged)} chars)")

    dest = unique_destination(processed_dir, session_dir.name)
    session_dir.rename(dest)  # same filesystem: atomic
    logger.info(f"{session_dir.name}: moved to {dest}")
    return dest


def fail_session(session_dir: Path, failed_dir: Path, error: BaseException) -> None:
    """Move a given-up session to Failed/ with an error.log (mv back to retry)."""
    try:
        with open(session_dir / "error.log", "w", encoding="utf-8") as f:
            f.write(f"{type(error).__name__}: {error}\n\n")
            f.write(traceback.format_exc())
    except OSError as e:
        logger.error(f"{session_dir.name}: could not write error.log: {e}")
    dest = unique_destination(failed_dir, session_dir.name)
    try:
        session_dir.rename(dest)
        logger.error(f"{session_dir.name}: FAILED, moved to {dest} ({error})")
    except OSError as e:
        logger.error(f"{session_dir.name}: could not move to Failed/: {e}")


def _sleep_interruptible(seconds: int) -> None:
    for _ in range(seconds):
        if shutdown_requested:
            return
        time.sleep(1)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    inbox = config.DATA_DIR / "Inbox"
    processed = config.DATA_DIR / "Processed"
    failed = config.DATA_DIR / "Failed"
    for d in (inbox, processed, failed):
        d.mkdir(parents=True, exist_ok=True)

    logger.info(
        f"dnd-worker watching {inbox} (poll {config.POLL_INTERVAL}s, "
        f"whisper {config.WHISPER_URL})"
    )

    signatures: dict[Path, tuple] = {}
    while not shutdown_requested:
        session = pick_ready_session(discover_sessions(inbox), signatures)
        if session is not None:
            signatures.pop(session, None)
            try:
                process_session(session, processed)
            except TranscriptionError as e:
                fail_session(session, failed, e)
            except Exception as e:  # a poison folder must not wedge the queue
                logger.error(f"{session.name}: unexpected error\n{traceback.format_exc()}")
                fail_session(session, failed, e)
            continue  # re-poll immediately: more sessions may be waiting
        _sleep_interruptible(config.POLL_INTERVAL)

    logger.info("dnd-worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
