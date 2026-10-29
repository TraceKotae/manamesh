import logging
import os
import signal
import sys
import threading
from pathlib import Path

from api_client import Bee1Client
from claude.box import drain_ends
from claude.runner import set_usage_gate
from config import Settings
from lane_loop import heartbeat_loop, polling_loop
from handlers.ask_claude import handle_ask_claude
from handlers.briefing import handle_briefing_assemble, handle_email_digest
from handlers.create_room import handle_create_room
from handlers.recording import (
    handle_recording_analysis,
    handle_recording_meeting,
    handle_recording_notes,
)
from handlers.speak_reply import handle_speak_reply
from handlers.transcribe import handle_transcribe
from lanes import BOX_LOOPS, SPEECH_LANE_TYPES, TRANSCRIBE_LANE_TYPES, boxed_vaults, claude_lane_types
from recording_scan import recording_scan_loop
from usage_gate import UsageGate
from vault.git_ops import TOKEN_ENV, ensure_vault, push_pending
from vault_profiles import ReadOnlyMount, VaultProfile

logger = logging.getLogger(__name__)

HANDLERS = {
    "ask_claude": handle_ask_claude,
    "transcribe": handle_transcribe,
    "create_room": handle_create_room,
    "recording_notes": handle_recording_notes,
    "recording_analysis": handle_recording_analysis,
    "recording_meeting": handle_recording_meeting,
    "email_digest": handle_email_digest,          # ADR-0046 morning briefing
    "briefing_assemble": handle_briefing_assemble,
    "speak_reply": handle_speak_reply,            # ADR-0087 answers read aloud
}

# Lane split (ADR-0055, ADR-0087): three serial loops over the ONE SQLite queue,
# each claiming only its own job types (lanes.py), so a voice message keeps
# transcribing, a workspace keeps opening and an answer read aloud keeps waiting
# for the card while a multi-hour claude-lane job runs. On the card itself a
# render and a transcription still take turns: all GPU work is sequential.
CLAUDE_LANE_TYPES = claude_lane_types(HANDLERS)
assert set(TRANSCRIBE_LANE_TYPES) <= HANDLERS.keys(), (
    "transcription lane references job types without a handler"
)
assert set(SPEECH_LANE_TYPES) <= HANDLERS.keys(), (
    "speech lane references job types without a handler"
)

_shutdown = threading.Event()


def _setup_read_only_mount(profile: VaultProfile, mount: ReadOnlyMount) -> None:
    """Clone (or pull) a read-only mirror at mount.local_path: what a chat run's copy of the
    mount is cut from (handlers/ask_claude.py `_copy_for_box`) and a recording job's transcript
    is read from (handlers/recording.py `_transcript_for_box`). It lives outside the writable
    vault, so it survives `git status` and `git clean`.

    Until the cutover (2026-10-25, ADR-0095) the worker also linked the mirror into the clone at
    mount_into, for the agent that ran in this container; no run reads that link any more. A link
    this worker made — inside the clone, pointing at this mirror — is removed here; anything else
    at that path was never ours and is left alone, named in the journal.
    """
    # A config mirror passes a least-privilege read token (git_token_env) and sparse_exclude so
    # secret files never materialise; the player book uses the defaults.
    mount_local = str(mount.local_path)
    logger.info(
        "Ensuring read-only mount %s at %s", mount.git_url, mount_local
    )
    ensure_vault(
        mount.git_url, mount_local,
        latest_branch=mount.latest_branch,
        token_env=mount.git_token_env or TOKEN_ENV,
        sparse_exclude=tuple(mount.sparse_exclude),
    )

    link_path, _exclude = profile.mount_link(mount)
    clone = profile.worker_vault_path
    for stale in dict.fromkeys((link_path, clone / mount.mount_into)):
        if not stale.is_relative_to(clone) or not (stale.is_symlink() or stale.exists()):
            continue
        if stale.is_symlink() and Path(os.readlink(stale)).resolve() == mount.local_path.resolve():
            stale.unlink()
            logger.info("Removed the read-only mount link %s, which no run reads since the cutover", stale)
        else:
            logger.warning("Left %s alone: it is not the mount link this worker made", stale)

def main() -> None:
    settings = Settings()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )

    client = Bee1Client(settings.bee1_api_url)

    # Set up graceful shutdown
    def shutdown_handler(signum, frame):
        logger.info("Received signal %s, shutting down", signum)
        _shutdown.set()

    signal.signal(signal.SIGTERM, shutdown_handler)
    signal.signal(signal.SIGINT, shutdown_handler)

    # Load profiles (YAML or compat-shim from legacy env vars). Same source
    # of truth as the bee1 backend — both processes read the same file.
    profiles = settings.get_vault_profiles()
    logger.info(
        "Loaded %d vault profile(s): %s",
        len(profiles), ", ".join(p.id for p in profiles),
    )

    # Ensure each profile's full clone is available before processing jobs: a run's copy is cut
    # from it, and its work lands there. Failures here are tolerated (lazy retry on first job for
    # that vault). Read-only mounts' mirrors are cloned here too — a run's copy of its mounts is
    # cut from them.
    for profile in profiles:
        worker_path = str(profile.worker_vault_path)
        logger.info(
            "Ensuring vault %s available at %s", profile.id, worker_path
        )
        try:
            # Recording content vaults use their own write token and skip LFS
            # (the agent reads markdown, never the campaign's LFS map blobs).
            ensure_vault(
                profile.git_url, worker_path,
                token_env=profile.git_token_env or TOKEN_ENV,
                skip_lfs=profile.scan_recording_jobs,
            )
        except Exception:
            logger.exception(
                "Failed to initialize vault %s (will retry on first job)",
                profile.id,
            )

        # A push an unreachable GitLab refused earlier left its commit on local
        # main (vault/git_ops.py); send it now rather than with the next message.
        try:
            pushed = push_pending(worker_path, token_env=profile.git_token_env or TOKEN_ENV)
            if pushed is not None:
                logger.warning("Vault %s: %s", profile.id, pushed.message)
        except Exception:
            logger.exception("Failed to push pending commits for vault %s", profile.id)

        for mount in profile.read_only_mounts:
            try:
                _setup_read_only_mount(profile, mount)
            except Exception:
                logger.exception(
                    "Failed to set up read-only mount %s for vault %s",
                    mount.local_path, profile.id,
                )

    # Start the recording git-as-queue scanner (ADR-0038). A daemon thread that
    # polls scan-enabled content repos and enqueues recording jobs; the claude
    # lane's container loop below still RUNS them (usage gate + FIFO honoured).
    # No-op if no profile has scan_recording_jobs.
    scan_thread = threading.Thread(
        name="recording-scan",
        target=recording_scan_loop,
        args=(Bee1Client(settings.bee1_api_url), settings, profiles, _shutdown),
        daemon=True,
    )
    scan_thread.start()

    # Start the transcription lane (ADR-0055): its own serial loop + its own
    # Bee1Client (requests.Session isn't thread-safe), no usage gate. Voice
    # messages transcribe and workspaces open while the claude lane is busy
    # or paused; the chained ask_claude jobs land in the claude lane as usual.
    transcribe_thread = threading.Thread(
        name="lane-transcribe",
        target=polling_loop,
        args=(Bee1Client(settings.bee1_api_url), settings, profiles, HANDLERS, _shutdown),
        kwargs={"job_types": TRANSCRIBE_LANE_TYPES, "lane": "transcribe"},
        daemon=True,
    )
    transcribe_thread.start()

    # Start the speech lane (ADR-0087): answers read aloud, its own serial loop and
    # Bee1Client, no usage gate. A render waits for the card — behind whisper, for as
    # long as that takes — and in the worker holds up nothing but the next render.
    speech_thread = threading.Thread(
        name="lane-speech",
        target=polling_loop,
        args=(Bee1Client(settings.bee1_api_url), settings, profiles, HANDLERS, _shutdown),
        kwargs={"job_types": SPEECH_LANE_TYPES, "lane": "speech"},
        daemon=True,
    )
    speech_thread.start()

    # The claude lane (everything the transcription and speech lanes do not claim), its loops
    # sharing one usage gate, which asks the api through a client of its own.
    usage_gate = UsageGate(Bee1Client(settings.bee1_api_url), settings.claude_usage_url)
    # Room-chosen and floating models resolve through the gate (fable-first
    # with the 95% forced-opus guard, ADR-0050/0051); pinned profiles are
    # untouched. The gate also feeds the Fable-room usage footer.
    set_usage_gate(usage_gate)

    # The boxed rooms' loops (ADR-0095 §7): their runs happen in the agent's box, up to BOX_LOOPS at
    # once, one at a time per repository — a job whose repository has a run open, a room's or a
    # headless lane's, waits behind it, and no other (Daniel, 2026-10-28: "repo"). The launcher's
    # socket holds the same ceiling, with the self-test's box beside them
    # (hosts/msa2/obsidianai-box.nix `maxBoxes`).
    boxed = boxed_vaults(profiles)
    box_threads = []
    for n in range(1, BOX_LOOPS + 1) if boxed else ():
        thread = threading.Thread(
            name=f"lane-box-{n}",
            target=polling_loop,
            args=(Bee1Client(settings.bee1_api_url), settings, profiles, HANDLERS, _shutdown),
            kwargs={"usage_gate": usage_gate, "job_types": CLAUDE_LANE_TYPES, "lane": f"box-{n}",
                    "vaults": boxed, "one_per_repository": True},
            daemon=True,
        )
        thread.start()
        box_threads.append(thread)

    # The heartbeat, while every thread above lives (lane_loop.heartbeat_loop): a lane that died
    # turns the obsidianai row red instead of leaving its rooms waiting in silence.
    heartbeat_thread = threading.Thread(
        name="heartbeat",
        target=heartbeat_loop,
        args=(Bee1Client(settings.bee1_api_url), settings.heartbeat_interval, _shutdown,
              (scan_thread, transcribe_thread, speech_thread, *box_threads)),
        daemon=True,
    )
    heartbeat_thread.start()
    logger.info("Heartbeat thread started (interval=%ds)", settings.heartbeat_interval)

    logger.info(
        "Worker started, polling %s every %ds (claude lane: %s — boxed vaults %s in %d loops; this "
        "container's loop runs no agent | transcription lane: %s | speech lane: %s)",
        settings.bee1_api_url, settings.poll_interval, ", ".join(CLAUDE_LANE_TYPES),
        ", ".join(boxed) or "none", len(box_threads),
        ", ".join(TRANSCRIBE_LANE_TYPES), ", ".join(SPEECH_LANE_TYPES),
    )
    # The container's loop runs no agent since the cutover (every profile names box_paths): it drains
    # `!end`'s marks and a dead job's (box_ends.py), and fails by name a job of a vault no profile
    # names.
    polling_loop(
        client, settings, profiles, HANDLERS, _shutdown,
        usage_gate=usage_gate, job_types=CLAUDE_LANE_TYPES, lane="claude",
        not_vaults=boxed, drain_ends=drain_ends,
    )

    logger.info("Worker shut down")


if __name__ == "__main__":
    main()
