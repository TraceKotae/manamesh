"""Morning-report handlers (ADR-0046 cycle 3): email_digest + briefing_assemble.

The briefing is a two-phase, source-agnostic pipeline over obsidianbuddy:

  PRODUCE   any source commits a text section to briefing/sections/<date>/<source>.md
            (outside vault/ -> never published on its own). email_digest is the first
            producer: refetch the Kestra manifest's message-ids READ-ONLY, stage the
            bodies in git-excluded _email/, and have a NO-NETWORK agent write an
            importance-weighted summary section.
  ASSEMBLE  briefing_assemble merges whatever sections exist for the date into
            vault/Briefing/<date>.md (deterministic — obsidianbuddy's own publish CI
            renders it), then BEST-EFFORT speaks it: the morning's SECOND AI call
            adapts the note into an ENGLISH spoken script (German items sound mangled
            through Kokoro's English voice; times/numbers are untouchable and any
            failure falls back to the untranslated strip) -> tts portal
            target=briefing, format=opus (the artifact lands in /tank/media/briefings
            for Jellyfin/Nextcloud AND is fetched back) -> MSC3245 VOICE MESSAGE
            (survives app backgrounding, unlike a file attachment) + text ping into
            the daily room.

Adding a source later = drop another section file before assembly (a Kestra flow
for deterministic sources, another handler for agentic ones) — the assembler and
this contract don't change. See docs/runbook-briefing.md.

Security: email is UNTRUSTED, attacker-deliverable content, so the email agent
runs in the dedicated headless `briefing` profile whose allowed_tools carry no
network (no Bash, no WebSearch, no safe-curl) — a prompt-injection mail has
nothing to exfiltrate with. Raw mail bodies live only in the git-excluded
_email/ staging and are deleted after the agent finishes; only the distilled
summary is committed. Assembly is pure code — injected text can at worst be
read aloud.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import shutil

from api_client import Bee1Client
from claude.runner import run_claude_code
from config import Settings
from gmail_client import GmailReadonly, MailmeshEnvError
from handlers.recording import (
    _archive_job_file,
    _assemble_recording_prompt,
    _assert_diff_in_scope,
    _sync_recording_vault,
)
from tts_client import TtsClient, TtsError
from vault.git_ops import TOKEN_ENV, add_local_exclude, check_remote, commit_and_push
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

SECTIONS_DIR = "briefing/sections"          # per-date section files (git, unpublished)
NOTE_DIR = "vault/Briefing"                 # the assembled report (published by repo CI)
PENDING_DIR = os.path.join("recording-jobs", "pending")
EMAIL_STAGING = "_email"                    # git-excluded raw-mail staging (never committed)

# The email agent may write ONLY inside the briefing tree (+ the handler archives
# the job file). The root is `briefing`, not `briefing/sections`: git status
# --porcelain COLLAPSES a brand-new untracked directory to a single `briefing/`
# entry (caught live on the first run — the deeper root can never match it), and
# the whole tree is this lane's pipeline infra anyway; vault/ and repo config
# stay out of reach, which is what the guard is for.
EMAIL_WRITE_ROOTS = ("briefing", "recording-jobs")

# recording-jobs/ AND briefing/ are pipeline infra that must commit even under an
# ignore-all .gitignore (the ADR-0038 whitelist lesson); vault/ is deliberately
# NOT force-staged (it carries intentionally-ignored sub-paths).
FORCE_STAGE_ROOTS = ("recording-jobs", "briefing")

# Assembly defers (fails soft -> hourly re-enqueue -> escalation after N) until
# every required section exists. v1: email. A new REQUIRED source extends this;
# optional sources just show up (or don't).
REQUIRED_SECTIONS = ("email",)

# Known sections render in this order; unknown extras follow alphabetically —
# so a brand-new producer needs NO change here to be included.
SECTION_ORDER = ("email",)

# Where assemble drops the fetched wav for the backend's Matrix upload (worker
# and backend share the container filesystem; /data is the shared volume).
AUDIO_DROP_DIR = "/data/briefing-audio"


# ---------------------------------------------------------------------------
# email_digest — the first section producer
# ---------------------------------------------------------------------------


def handle_email_digest(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    date = payload["date"]
    job_file = payload["job_file"]
    message_ids = list(payload.get("message_ids") or [])
    vault_path = str(profile.worker_vault_path)
    token_env = profile.git_token_env or TOKEN_ENV

    if not check_remote(vault_path, token_env=token_env):
        raise RuntimeError(
            "GitLab is unreachable — deferring the email section so it isn't "
            "produced against a vault that can't be pushed."
        )

    _sync_recording_vault(profile, vault_path, token_env)

    # Idempotency: the job-file leaving pending/ is what marks the section done.
    if not os.path.isfile(os.path.join(vault_path, job_file)):
        logger.info("email job-file %s no longer pending; no-op", job_file)
        return {"status": "already_done", "date": date, "vault_id": profile.id}

    section_rel = os.path.join(SECTIONS_DIR, date, "email.md")
    section_abs = os.path.join(vault_path, section_rel)
    os.makedirs(os.path.dirname(section_abs), exist_ok=True)

    staging_root = os.path.join(vault_path, EMAIL_STAGING)
    staged = 0
    try:
        if not message_ids:
            # A quiet day: a deterministic stub — no staging, no agent, no spend.
            with open(section_abs, "w", encoding="utf-8") as f:
                f.write(
                    "# Email\n\nNo new personal mail in the last 24 hours.\n"
                )
        else:
            staged, missing = _stage_messages(
                vault_path, date, message_ids, payload.get("window", "24h")
            )
            if staged == 0:
                raise RuntimeError(
                    f"could not fetch ANY of the {len(message_ids)} briefing "
                    "messages — deferring the email section"
                )
            task_block = _build_email_task_block(
                payload, staged=staged, missing=missing, section_rel=section_rel
            )
            prompt_text = _assemble_recording_prompt(
                payload, profile,
                prompt_file="email_digest.md",
                index_mounts=False, build_index=False,
                task_block=task_block,
            )
            logger.info(
                "Running email_digest agent for %s (%d staged, %d missing)",
                date, staged, len(missing),
            )
            run_claude_code(
                prompt_text, config, profile,
                os.path.join("/data/web-fetches", f"{job['id']}.log"),
                timeout=config.recording_job_timeout,
            )
            if not os.path.isfile(section_abs):
                raise RuntimeError(
                    f"email agent finished without writing {section_rel}"
                )
    finally:
        # Raw mail bodies never outlive the job (re-fetchable on retry).
        shutil.rmtree(staging_root, ignore_errors=True)

    _assert_diff_in_scope(vault_path, EMAIL_WRITE_ROOTS, date)

    # Chain the assembler: the job file rides the SAME commit as the section
    # (git = the durable queue), and a direct enqueue below skips the wait for
    # the next hourly scan. Duplicate enqueues dedup in the backend.
    assemble_name = f"{date}__briefing.json"
    assemble_rel = os.path.join(PENDING_DIR, assemble_name)
    assemble_abs = os.path.join(vault_path, assemble_rel)
    if not os.path.exists(assemble_abs):
        os.makedirs(os.path.dirname(assemble_abs), exist_ok=True)
        with open(assemble_abs, "w", encoding="utf-8") as f:
            json.dump({"session": date, "date": date}, f)

    _archive_job_file(vault_path, job_file)
    push = commit_and_push(
        vault_path, f"briefing: email section {date} (ADR-0046)",
        token_env=token_env, force_paths=FORCE_STAGE_ROOTS,
    )
    if not push.success:
        raise RuntimeError(push.message)

    resp = api_client.create_recording_job(
        profile.id, "briefing_assemble",
        {"session": date, "date": date, "job_file": assemble_rel},
    )
    logger.info("briefing_assemble enqueue for %s: %s", date, resp.get("status"))

    return {
        "status": "ok", "date": date, "vault_id": profile.id,
        "staged": staged, "ids": len(message_ids),
    }


def _stage_messages(
    vault_path: str, date: str, message_ids: list[str], window: str
) -> tuple[int, list[str]]:
    """Refetch each id read-only into _email/<date>/ (git-excluded). Returns
    (staged_count, missing_ids). Partial fetch failures degrade — the agent is
    told what's missing; total failure is the caller's defer."""
    gmail = GmailReadonly.from_env()  # MailmeshEnvError -> a clear job failure
    add_local_exclude(vault_path, EMAIL_STAGING)
    staging = os.path.join(vault_path, EMAIL_STAGING, date)
    shutil.rmtree(staging, ignore_errors=True)  # a retry restages cleanly
    os.makedirs(staging, exist_ok=True)

    index, missing = [], []
    for i, mid in enumerate(message_ids, start=1):
        try:
            msg = gmail.get_message(mid)
        except Exception:  # noqa: BLE001 — one bad message must not sink the batch
            logger.exception("failed to fetch message %s", mid)
            missing.append(mid)
            continue
        hdrs = GmailReadonly.headers(msg)
        body = GmailReadonly.extract_text(msg)
        fname = f"{i:02d}_{mid}.txt"
        with open(os.path.join(staging, fname), "w", encoding="utf-8") as f:
            f.write(
                f"From: {hdrs.get('from', '')}\n"
                f"Subject: {hdrs.get('subject', '')}\n"
                f"Date: {hdrs.get('date', '')}\n\n{body}\n"
            )
        index.append({
            "id": mid, "file": fname,
            "from": hdrs.get("from", ""), "subject": hdrs.get("subject", ""),
            "date": hdrs.get("date", ""),
        })
    with open(os.path.join(staging, "index.json"), "w", encoding="utf-8") as f:
        json.dump(
            {"date": date, "window": window, "count": len(index),
             "missing": missing, "messages": index},
            f, indent=1,
        )
    return len(index), missing


def _build_email_task_block(
    payload: dict, *, staged: int, missing: list[str], section_rel: str
) -> str:
    date = payload["date"]
    lines = [
        "Write the EMAIL section of today's morning briefing.",
        "",
        f"- date: {date}",
        f"- window: last {payload.get('window', '24h')}",
        f"- staged messages: {staged} under `{EMAIL_STAGING}/{date}/` "
        f"(start with `index.json`, then read each listed file)",
    ]
    if missing:
        lines.append(
            f"- {len(missing)} message(s) could not be fetched — mention that "
            "count in one closing line; never invent their content"
        )
    lines += [
        f"- write EXACTLY ONE file: `{section_rel}` (overwrite if it exists)",
        "",
        "Summarize per your instructions: importance-weighted, prose that reads "
        "well aloud, actionable mail first.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# briefing_assemble — deterministic merge + speak + deliver (no agent)
# ---------------------------------------------------------------------------


def handle_briefing_assemble(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    date = payload["date"]
    job_file = payload["job_file"]
    vault_path = str(profile.worker_vault_path)
    token_env = profile.git_token_env or TOKEN_ENV

    if not check_remote(vault_path, token_env=token_env):
        raise RuntimeError("GitLab is unreachable — deferring assembly.")

    _sync_recording_vault(profile, vault_path, token_env)

    if not os.path.isfile(os.path.join(vault_path, job_file)):
        logger.info("assemble job-file %s no longer pending; no-op", job_file)
        return {"status": "already_done", "date": date, "vault_id": profile.id}

    sections = _collect_sections(vault_path, date)
    missing = [s for s in REQUIRED_SECTIONS if s not in sections]
    if missing:
        # Fail SOFT: the scanner re-enqueues next hour; after
        # recording_max_attempts the escalation notifies Daniel.
        raise RuntimeError(
            f"briefing sections not ready for {date} (missing: {missing}); deferring"
        )

    note_text = _merge_sections(date, sections)
    note_rel = os.path.join(NOTE_DIR, f"{date}.md")
    note_abs = os.path.join(vault_path, note_rel)
    os.makedirs(os.path.dirname(note_abs), exist_ok=True)
    with open(note_abs, "w", encoding="utf-8") as f:
        f.write(note_text)

    _archive_job_file(vault_path, job_file)
    push = commit_and_push(
        vault_path, f"briefing: morning report {date} (ADR-0046)",
        token_env=token_env, force_paths=FORCE_STAGE_ROOTS,
    )
    if not push.success:
        raise RuntimeError(push.message)

    # --- everything below is BEST-EFFORT: the committed note is the deliverable;
    # audio and pings must never fail the job. ---
    audio_ok = _speak_and_deliver(api_client, config, date, note_text, profile, job)

    note_url = _note_url(config, profile, date)
    ping = f"📰 Morning briefing for {date} is ready: {note_url}"
    if not audio_ok:
        ping += " (audio unavailable this morning)"
    try:
        api_client.send_notification(ping, vault_ids=["daily"])
    except Exception:  # noqa: BLE001
        logger.exception("briefing text ping failed")

    return {
        "status": "ok", "date": date, "vault_id": profile.id,
        "sections": sorted(sections), "audio": audio_ok, "note": note_rel,
    }


def _collect_sections(vault_path: str, date: str) -> dict[str, str]:
    """{section_name: text} for every briefing/sections/<date>/*.md present."""
    sdir = os.path.join(vault_path, SECTIONS_DIR, date)
    out: dict[str, str] = {}
    if not os.path.isdir(sdir):
        return out
    for name in sorted(os.listdir(sdir)):
        if not name.endswith(".md"):
            continue
        try:
            with open(os.path.join(sdir, name), encoding="utf-8") as f:
                text = f.read().strip()
        except OSError:
            logger.exception("unreadable section %s", name)
            continue
        if text:
            out[name[:-3]] = text
    return out


def _merge_sections(date: str, sections: dict[str, str]) -> str:
    """Deterministic merge: known sections in SECTION_ORDER, unknown extras
    alphabetically after — a new producer is included with zero code change."""
    ordered = [s for s in SECTION_ORDER if s in sections]
    ordered += sorted(s for s in sections if s not in SECTION_ORDER)
    parts = [f"# Morning Briefing — {date}\n"]
    parts += [sections[s] for s in ordered]
    return "\n\n".join(parts).rstrip() + "\n"


def strip_for_speech(markdown: str) -> str:
    """Flatten the briefing markdown into TTS-friendly prose: links keep their
    text, headings become short sentences, list markers, emphasis and emoji
    drop (calendar titles carry 👍/🔒 markers the engine would vocalize)."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", markdown)   # [text](url) -> text
    text = re.sub(r"(?m)^#{1,6}\s*(.+?)\s*$", r"\1.", text)     # heading -> sentence
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)                # list markers
    text = re.sub(r"(?m)^\s*\d+\.\s+", "", text)                # numbered lists
    text = re.sub(r"`{1,3}([^`]*)`{1,3}", r"\1", text)          # code spans
    text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)        # emphasis
    text = re.sub(r"(?m)^\s*(---|___|\*\*\*)\s*$", "", text)    # rules
    text = re.sub(r"https?://\S+", "", text)                    # stray bare URLs
    text = re.sub(                                              # emoji / symbols
        "[\U0001F000-\U0001FAFF\u2190-\u2BFF\uFE0F\u200D]", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _spoken_date(date: str) -> str:
    try:
        d = _dt.date.fromisoformat(date)
        return d.strftime("%A, %B %d").replace(" 0", " ")
    except ValueError:
        return date


def _english_speech_script(
    body: str, config: Settings, profile: VaultProfile, job_id: str
) -> str | None:
    """The morning's SECOND (and last) AI call: adapt the written note into a
    natural ENGLISH spoken script — Kokoro has no German voice, and Daniel's
    German calendar/mail items sound mangled through an English one. Hard
    constraints in the prompt: times, dates, numbers, names and counts are
    untouchable; nothing added or dropped. BEST-EFFORT: None on any failure or
    a suspiciously short answer — the caller falls back to the untranslated
    strip (today's behavior), so a flaky agent can only cost pronunciation,
    never the voice message."""
    try:
        from claude.prompt import PROMPTS_DIR
        system = (PROMPTS_DIR / "briefing_speech.md").read_text(encoding="utf-8")
        prompt = f"{system}\n\n<briefing_note>\n{body}\n</briefing_note>"
        script = run_claude_code(
            prompt, config, profile,
            os.path.join("/data/web-fetches", f"{job_id}-speech.log"),
            timeout=900,
        ).strip()
        if len(script) < max(60, len(body) // 4):
            logger.warning("speech script suspiciously short (%d chars); falling back",
                           len(script))
            return None
        return script
    except Exception:  # noqa: BLE001 — best-effort by contract
        logger.exception("speech-script adaptation failed; falling back")
        return None


def _speak_and_deliver(
    api_client: Bee1Client, config: Settings, date: str, note_text: str,
    profile: VaultProfile, job: dict,
) -> bool:
    """TTS the report (as an English spoken script, ogg/opus) and voice-message
    the daily room. True on full success; every failure is logged and swallowed
    (best-effort by contract)."""
    if not config.tts_url:
        logger.info("TTS_URL not set; skipping the spoken briefing")
        return False
    body = note_text.split("\n", 1)[1] if note_text.startswith("#") else note_text
    script = _english_speech_script(body, config, profile, job["id"])
    speech = f"Good morning. Your briefing for {_spoken_date(date)}.\n\n" + \
        strip_for_speech(script or body)
    try:
        # opus: Kokoro-native, ~1/6th the wav size, and the format Matrix
        # voice messages (MSC3245) want — Jellyfin plays it fine off the tank.
        audio = TtsClient(config.tts_url).synthesise(
            speech, target="briefing", filename=f"{date}_morning-briefing",
            fmt="opus",
        )
    except Exception:  # noqa: BLE001 — best-effort by contract (TtsError included)
        logger.exception("briefing TTS failed for %s", date)
        return False
    try:
        os.makedirs(AUDIO_DROP_DIR, exist_ok=True)
        audio_path = os.path.join(AUDIO_DROP_DIR, f"{date}_morning-briefing.opus")
        with open(audio_path, "wb") as f:
            f.write(audio)
        ok = api_client.send_audio_notification(
            audio_path, f"Morning briefing {date}", vault_ids=["daily"],
        )
        if not ok:
            logger.warning("audio notification declined for %s", date)
        return ok
    except Exception:  # noqa: BLE001
        logger.exception("briefing audio delivery failed for %s", date)
        return False


def _note_url(config: Settings, profile: VaultProfile, date: str) -> str:
    base = (config.quartz_base_url or "").rstrip("/")
    slug = getattr(profile, "quartz_slug", None) or "buddy"
    if not base:
        return f"{NOTE_DIR}/{date}.md"
    return f"{base}/{slug}/Briefing/{date}"
