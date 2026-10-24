import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path

from api_client import Bee1Client
from claude.box import drain_ends
from claude.runner import set_usage_gate
from config import Settings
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
from lanes import SPEECH_LANE_TYPES, TRANSCRIBE_LANE_TYPES, claude_lane_types
from recording_scan import recording_scan_loop
from usage_gate import UsageGate
from vault.git_ops import TOKEN_ENV, add_local_exclude, ensure_vault, push_pending
from vault_profiles import ReadOnlyMount, VaultProfile, get_profile_by_id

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

# How often the claude lane asks the box to delete ended conversations' storage (box_ends.py):
# between runs, at most once a minute — `!end` is not in a hurry, and a run of the conversation
# that is still open makes the box refuse until it is over.
BOX_ENDS_EVERY_S = 60


def heartbeat_loop(client: Bee1Client, interval: int) -> None:
    """Send heartbeats to bee1 on a regular interval."""
    while not _shutdown.is_set():
        client.send_heartbeat()
        _shutdown.wait(interval)


def _setup_read_only_mount(profile: VaultProfile, mount: ReadOnlyMount) -> None:
    """Clone (or pull) a read-only mirror at mount.local_path and symlink
    it into the agent's working directory at mount.mount_into.

    The result is that the agent's cwd (profile.agent_cwd — the clone root, or
    content_subdir under it) has a directory entry like `_player/` that points
    at the cloned mirror, so Claude can read it as part of its cwd. The
    mount.local_path lives outside the writable vault so it survives
    `git status` and `git clean`.

    The symlink is idempotent: if it already exists and points at the
    correct target, no-op. If it points at the wrong target, recreate.
    If a non-symlink file/dir blocks the path, refuse loudly rather than
    deleting it.
    """
    # 1. Clone or pull the read-only mirror. A config mirror passes a
    # least-privilege read token (git_token_env) and sparse_exclude so secret
    # files never materialise; the player book uses the defaults.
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

    # 2. Resolve the symlink path inside the agent's cwd, and keep it out of
    # the writable vault's git (never committed, pushed, or Quartz-published)
    # regardless of the upstream .gitignore.
    link_path, exclude = profile.mount_link(mount)
    if exclude:
        add_local_exclude(str(profile.worker_vault_path), exclude)
        # A link the pre-content_subdir worker left at the clone root (the same
        # name, one level up) is stale once the cwd moved: drop it so nothing
        # keeps reading a mirror from the wrong place.
        legacy = profile.worker_vault_path / mount.mount_into
        if profile.content_subdir and legacy != link_path and legacy.is_symlink():
            legacy.unlink()
            logger.info("Removed stale clone-root mount symlink %s", legacy)
    target = mount.local_path

    # 3. Create the parent dir if needed (e.g. for mount_into=foo/_player)
    link_path.parent.mkdir(parents=True, exist_ok=True)

    # 4. Idempotent symlink creation
    if link_path.is_symlink():
        try:
            current_target = os.readlink(link_path)
        except OSError:
            current_target = None
        if current_target and Path(current_target).resolve() == target.resolve():
            return  # already correct
        link_path.unlink()
    elif link_path.exists():
        raise RuntimeError(
            f"refusing to replace non-symlink at {link_path} "
            f"(read-only mount target was {target})"
        )

    link_path.symlink_to(target, target_is_directory=True)
    logger.info("Symlinked %s -> %s", link_path, target)


def polling_loop(
    client: Bee1Client,
    config: Settings,
    profiles: list[VaultProfile],
    usage_gate: UsageGate | None = None,
    job_types: tuple[str, ...] | None = None,
    lane: str = "claude",
) -> None:
    """Serial job-processing loop for ONE lane (ADR-0055, ADR-0087).

    Claims only `job_types` (None = every type) and runs them FIFO. The
    claude lane passes the usage gate; the transcription and speech lanes
    pass None — whisper and the speech engine are estate-local, and the two
    lanes' one-turn calls (the haiku/opus one-shots, the opus turn that
    rewrites an answer for listening) are small and fail soft, so voice
    messages keep transcribing and answers keep being read aloud while the
    gate pauses claude-lane work.

    Each claimed job carries a `vault_id`. The dispatcher resolves it to
    a VaultProfile from the configured list and passes the profile to the
    handler. Jobs whose vault_id has no matching profile are failed with a
    clear error rather than running against the wrong vault.
    """
    last_ends = 0.0
    while not _shutdown.is_set():
        job = None
        try:
            if lane == "claude" and time.monotonic() - last_ends >= BOX_ENDS_EVERY_S:
                last_ends = time.monotonic()
                try:
                    drain_ends()
                except Exception:
                    logger.exception("Asking the box to end conversations failed; next time")
            job = client.get_pending_job(job_types)
            if job is None:
                _shutdown.wait(config.poll_interval)
                continue

            # Usage gate: check before claiming. Job stays pending if paused.
            if usage_gate is not None and not usage_gate.allows_processing():
                _shutdown.wait(config.poll_interval)
                continue

            job_id = job["id"]
            job_type = job["type"]
            job_vault_id = job.get("vault_id", "daily")
            logger.info(
                "Picked up job %s (type=%s, vault=%s, lane=%s)",
                job_id, job_type, job_vault_id, lane,
            )

            if not client.claim_job(job_id):
                logger.warning("Failed to claim job %s, skipping", job_id)
                continue

            profile = get_profile_by_id(profiles, job_vault_id)
            if profile is None:
                msg = (
                    f"job {job_id} references unknown vault_id={job_vault_id!r}; "
                    f"configured profiles: {[p.id for p in profiles]}"
                )
                logger.error(msg)
                client.fail_job(job_id, msg)
                continue

            handler = HANDLERS.get(job_type)
            if handler is None:
                client.fail_job(job_id, f"Unknown job type: {job_type}")
                continue

            result = handler(job, client, config, profile)
            client.complete_job(job_id, result)
            logger.info("Completed job %s", job_id)

        except KeyboardInterrupt:
            break
        except Exception as e:
            logger.exception("Error processing job")
            if job:
                try:
                    client.fail_job(job["id"], str(e))
                except Exception:
                    logger.exception("Failed to report job failure")
            _shutdown.wait(config.poll_interval)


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

    # Ensure each profile's full clone is available before processing jobs.
    # The worker uses these as cwd for Claude Code. Failures here are
    # tolerated (lazy retry on first job for that vault). Read-only mounts
    # are also cloned and symlinked into the writable vault here so Claude
    # can read them as part of its working directory.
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

    # Start heartbeat thread
    heartbeat_thread = threading.Thread(
        target=heartbeat_loop,
        args=(client, settings.heartbeat_interval),
        daemon=True,
    )
    heartbeat_thread.start()
    logger.info("Heartbeat thread started (interval=%ds)", settings.heartbeat_interval)

    # Start the recording git-as-queue scanner (ADR-0038). A daemon thread that
    # polls scan-enabled content repos and enqueues recording jobs; the serial
    # claude lane below still RUNS them (usage gate + FIFO honoured). No-op if
    # no profile has scan_recording_jobs.
    scan_thread = threading.Thread(
        target=recording_scan_loop,
        args=(client, settings, profiles, _shutdown),
        daemon=True,
    )
    scan_thread.start()

    # Start the transcription lane (ADR-0055): its own serial loop + its own
    # Bee1Client (requests.Session isn't thread-safe), no usage gate. Voice
    # messages transcribe and workspaces open while the claude lane is busy
    # or paused; the chained ask_claude jobs land in the claude lane as usual.
    transcribe_thread = threading.Thread(
        target=polling_loop,
        args=(Bee1Client(settings.bee1_api_url), settings, profiles),
        kwargs={"job_types": TRANSCRIBE_LANE_TYPES, "lane": "transcribe"},
        daemon=True,
    )
    transcribe_thread.start()

    # Start the speech lane (ADR-0087): answers read aloud, its own serial loop and
    # Bee1Client, no usage gate. A render waits for the card — behind whisper, for as
    # long as that takes — and in the worker holds up nothing but the next render.
    speech_thread = threading.Thread(
        target=polling_loop,
        args=(Bee1Client(settings.bee1_api_url), settings, profiles),
        kwargs={"job_types": SPEECH_LANE_TYPES, "lane": "speech"},
        daemon=True,
    )
    speech_thread.start()

    # Start the claude lane (everything the transcription and speech lanes do not claim).
    usage_gate = UsageGate(client, settings.claude_usage_url)
    # Room-chosen and floating models resolve through the gate (fable-first
    # with the 95% forced-opus guard, ADR-0050/0051); pinned profiles are
    # untouched. The gate also feeds the Fable-room usage footer.
    set_usage_gate(usage_gate)
    logger.info(
        "Worker started, polling %s every %ds (claude lane: %s | "
        "transcription lane: %s | speech lane: %s)",
        settings.bee1_api_url, settings.poll_interval,
        ", ".join(CLAUDE_LANE_TYPES), ", ".join(TRANSCRIBE_LANE_TYPES),
        ", ".join(SPEECH_LANE_TYPES),
    )
    polling_loop(
        client, settings, profiles,
        usage_gate=usage_gate, job_types=CLAUDE_LANE_TYPES, lane="claude",
    )

    logger.info("Worker shut down")


if __name__ == "__main__":
    main()
