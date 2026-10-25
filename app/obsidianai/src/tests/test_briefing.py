"""Morning-briefing handlers + scanner additions (ADR-0046 cycle 3).

Hermetic: NO network, NO subprocess, NO Claude, NO real git — vault.git_ops is
stubbed exactly like test_recording.py, and the briefing module's collaborators
(GmailReadonly, TtsClient, run_claude_code, the recording-module privates it
imports) are monkeypatched per test.
"""
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

import vault  # noqa: F401 — pin `vault` to the backend pkg; we only ADD submodules


def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


def _push_ok(*a, **k):
    return types.SimpleNamespace(success=True, conflict_branch=None, message="ok")


# Same shadow problem as test_recording.py: install the stubs BEFORE import —
# UNCONDITIONALLY (an earlier test file may have stubbed a smaller surface;
# identical-behavior lambdas make re-stubbing safe in any collection order).
_stub(
    "vault.entities",
    build_entity_index_from_vault=lambda *a, **k: {},
    format_entity_index=lambda *a, **k: "No existing entities.",
)
_stub(
    "vault.git_ops",
    TOKEN_ENV="OBSIDIANAI_GITLAB_TOKEN",
    add_local_exclude=lambda *a, **k: None,
    changed_paths=lambda *a, **k: [],
    check_remote=lambda *a, **k: True,
    commit_and_push=_push_ok,
    ensure_vault=lambda *a, **k: None,
    ensure_scan_clone=lambda *a, **k: None,
    get_changed_files=lambda *a, **k: [],
    pull=lambda *a, **k: None,
    put_back=lambda *a, **k: None,
    set_sparse=lambda *a, **k: None,
    reset_clean=lambda *a, **k: None,
    file_landed_at=lambda *a, **k: None,
    head=lambda *a, **k: "base",
    land_run=lambda *a, **k: None,
)

import recording_scan  # noqa: E402
from handlers import briefing  # noqa: E402
from vault_profiles import VaultProfile  # noqa: E402


# ---------------------------------------------------------------------------
# scanner: suffix map + full-hour grid
# ---------------------------------------------------------------------------


def test_suffix_map_covers_briefing_jobs():
    assert recording_scan._job_type_for_file("2026-07-06__email.json") == "email_digest"
    assert (
        recording_scan._job_type_for_file("2026-07-06__briefing.json")
        == "briefing_assemble"
    )
    assert recording_scan._job_type_for_file("2026-07-06__unknown.json") is None


def test_grid_wait_lands_on_the_full_hour():
    # 59 minutes past -> 60s to the hour; exactly on the hour -> a FULL interval.
    on_hour = 486609 * 3600.0  # an exact epoch multiple of 3600
    assert recording_scan._seconds_to_next_grid(3600, on_hour - 60) == 60
    assert recording_scan._seconds_to_next_grid(3600, on_hour) == 3600
    assert recording_scan._seconds_to_next_grid(3600, on_hour + 1) == 3599


# ---------------------------------------------------------------------------
# speech stripping + merge
# ---------------------------------------------------------------------------


def test_write_roots_accept_porcelain_collapsed_untracked_dir(monkeypatch):
    # git status --porcelain collapses a brand-new untracked dir to `briefing/`
    # (trailing slash, no per-file entries). The first live run died on this:
    # a `briefing/sections` root can never match it, so the lane's root must be
    # `briefing`. Locks the regression via the real guard.
    from handlers import recording

    monkeypatch.setattr(
        recording, "changed_paths",
        lambda p: ["briefing/", "recording-jobs/pending/x.json"],
    )
    recording._assert_diff_in_scope("/v", briefing.EMAIL_WRITE_ROOTS, "s")  # no raise
    monkeypatch.setattr(recording, "changed_paths", lambda p: ["vault/evil.md"])
    with pytest.raises(RuntimeError, match="outside"):
        recording._assert_diff_in_scope("/v", briefing.EMAIL_WRITE_ROOTS, "s")


def test_strip_for_speech_flattens_markdown():
    md = (
        "# Email\n\n**Action needed:**\n- Pay [the invoice](https://x.example/i/1) "
        "by Thursday\n\nSee https://raw.example/x for details.\n\n---\n"
    )
    out = briefing.strip_for_speech(md)
    assert "Email." in out
    assert "the invoice" in out
    assert "https://" not in out
    assert "**" not in out and "- " not in out and "---" not in out


def test_merge_sections_orders_known_first_then_alphabetical():
    merged = briefing._merge_sections(
        "2026-07-06",
        {
            "weather": "# Weather\n\nSunny.",
            "email": "# Email\n\nQuiet day.",
            "calendar": "# Calendar\n\nNothing.",
        },
    )
    assert merged.startswith("# Morning Briefing — 2026-07-06")
    body = merged.split("\n\n", 1)[1]
    assert body.index("# Email") < body.index("# Calendar") < body.index("# Weather")


# ---------------------------------------------------------------------------
# handler fixtures
# ---------------------------------------------------------------------------


def _profile(tmp):
    return VaultProfile(
        id="briefing",
        display_name="Morning Briefing",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path=str(tmp / "work"),
        index_path=str(tmp / "index"),
        system_prompt_file="email_digest.md",
        matrix_presence=False,
        scan_recording_jobs=True,
        quartz_render=False,
    )


class _Client:
    def __init__(self):
        self.recording_jobs = []
        self.notifications = []
        self.audio = []

    def create_recording_job(self, vault_id, job_type, payload):
        self.recording_jobs.append((vault_id, job_type, payload))
        return {"status": "created", "job_id": "j1"}

    def send_notification(self, message, vault_ids=None):
        self.notifications.append((message, vault_ids))

    def send_audio_notification(self, file_path, description, vault_ids=None):
        self.audio.append((file_path, description, vault_ids))
        return True


def _config():
    return SimpleNamespace(
        recording_job_timeout=60, tts_url="http://tts:8000",
        quartz_base_url="https://vault.manamesh.org", claude_code_path="claude",
    )


def _seed_vault(tmp, date, job_name, payload):
    """A fake clone with one pending job-file."""
    work = tmp / "work"
    pending = work / "recording-jobs" / "pending"
    pending.mkdir(parents=True)
    (pending / job_name).write_text(json.dumps(payload))
    return work


def _quiet_sync(monkeypatch):
    monkeypatch.setattr(briefing, "_sync_recording_vault", lambda *a, **k: None)
    monkeypatch.setattr(briefing, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(briefing, "commit_and_push", _push_ok)


# ---------------------------------------------------------------------------
# email_digest
# ---------------------------------------------------------------------------


def test_email_digest_zero_ids_writes_stub_without_agent(tmp_path, monkeypatch):
    date = "2026-07-06"
    payload = {"session": date, "date": date, "window": "24h",
               "message_ids": [], "job_file": f"recording-jobs/pending/{date}__email.json"}
    work = _seed_vault(tmp_path, date, f"{date}__email.json", payload)
    _quiet_sync(monkeypatch)
    agent_calls = []
    monkeypatch.setattr(
        briefing, "run_claude_code",
        lambda *a, **k: agent_calls.append(1) or "",
    )
    client = _Client()

    result = briefing.handle_email_digest(
        {"id": "job1", "payload": payload}, client, _config(), _profile(tmp_path)
    )

    assert result["status"] == "ok" and result["staged"] == 0
    assert not agent_calls, "a quiet day must not spend agent tokens"
    section = work / "briefing" / "sections" / date / "email.md"
    assert "No new personal mail" in section.read_text()
    # The chain: the assemble job-file exists AND a direct enqueue happened.
    assert (work / "recording-jobs" / "pending" / f"{date}__briefing.json").exists()
    assert client.recording_jobs and client.recording_jobs[0][1] == "briefing_assemble"
    # The email job-file was archived pending -> done.
    assert not (work / "recording-jobs" / "pending" / f"{date}__email.json").exists()
    assert (work / "recording-jobs" / "done" / f"{date}__email.json").exists()


def test_email_digest_stages_fetches_and_cleans_up(tmp_path, monkeypatch):
    date = "2026-07-06"
    ids = ["m1", "m2"]
    payload = {"session": date, "date": date, "window": "24h",
               "message_ids": ids, "job_file": f"recording-jobs/pending/{date}__email.json"}
    work = _seed_vault(tmp_path, date, f"{date}__email.json", payload)
    _quiet_sync(monkeypatch)

    class FakeGmail:
        @classmethod
        def from_env(cls):
            return cls()

        def get_message(self, mid):
            if mid == "m2":
                raise RuntimeError("transient 500")
            return {"payload": {"headers": [
                {"name": "From", "value": "Amazon <x@amazon.de>"},
                {"name": "Subject", "value": "Bestellung"},
                {"name": "Date", "value": "Sun, 6 Jul 2026 05:00:00 +0200"},
            ]}}

        headers = staticmethod(lambda msg: {
            h["name"].lower(): h["value"] for h in msg["payload"]["headers"]})
        extract_text = staticmethod(lambda msg: "Ihre Bestellung ist unterwegs.")

    monkeypatch.setattr(briefing, "GmailReadonly", FakeGmail)

    seen_staging = {}

    def fake_agent(prompt_text, config, profile, fetch_log, timeout):
        staging = work / "_email" / date
        seen_staging["index"] = json.loads((staging / "index.json").read_text())
        seen_staging["files"] = sorted(p.name for p in staging.iterdir())
        assert "01_m1.txt" in seen_staging["files"]
        section = work / "briefing" / "sections" / date / "email.md"
        section.parent.mkdir(parents=True, exist_ok=True)
        section.write_text("# Email\n\nAmazon: your order shipped.\n")
        return "done"

    monkeypatch.setattr(briefing, "run_claude_code", fake_agent)
    client = _Client()

    result = briefing.handle_email_digest(
        {"id": "job1", "payload": payload}, client, _config(), _profile(tmp_path)
    )

    assert result["staged"] == 1 and result["ids"] == 2
    assert seen_staging["index"]["missing"] == ["m2"]
    assert seen_staging["index"]["messages"][0]["from"].startswith("Amazon")
    # Raw mail must not outlive the job.
    assert not (work / "_email").exists()
    assert (work / "briefing" / "sections" / date / "email.md").exists()


def test_email_digest_defers_when_nothing_fetchable(tmp_path, monkeypatch):
    date = "2026-07-06"
    payload = {"session": date, "date": date, "window": "24h",
               "message_ids": ["m1"], "job_file": f"recording-jobs/pending/{date}__email.json"}
    _seed_vault(tmp_path, date, f"{date}__email.json", payload)
    _quiet_sync(monkeypatch)

    class DeadGmail:
        @classmethod
        def from_env(cls):
            return cls()

        def get_message(self, mid):
            raise RuntimeError("gmail down")

    monkeypatch.setattr(briefing, "GmailReadonly", DeadGmail)
    monkeypatch.setattr(
        briefing, "run_claude_code",
        lambda *a, **k: pytest.fail("agent must not run without staged mail"),
    )

    with pytest.raises(RuntimeError, match="deferring"):
        briefing.handle_email_digest(
            {"id": "job1", "payload": payload}, _Client(), _config(),
            _profile(tmp_path),
        )


# ---------------------------------------------------------------------------
# briefing_assemble
# ---------------------------------------------------------------------------


def _seed_assemble(tmp_path, date, *, with_email=True):
    payload = {"session": date, "date": date,
               "job_file": f"recording-jobs/pending/{date}__briefing.json"}
    work = _seed_vault(tmp_path, date, f"{date}__briefing.json", payload)
    if with_email:
        sdir = work / "briefing" / "sections" / date
        sdir.mkdir(parents=True)
        (sdir / "email.md").write_text(
            "# Email\n\n**Action needed:**\n- Pay [the invoice](https://x/i) "
            "by Thursday\n\n…and 14 newsletters.\n"
        )
    return work, payload


def test_assemble_defers_until_required_sections_exist(tmp_path, monkeypatch):
    date = "2026-07-06"
    _, payload = _seed_assemble(tmp_path, date, with_email=False)
    _quiet_sync(monkeypatch)
    with pytest.raises(RuntimeError, match="missing.*email"):
        briefing.handle_briefing_assemble(
            {"id": "a1", "payload": payload}, _Client(), _config(),
            _profile(tmp_path),
        )


def test_assemble_writes_note_speaks_and_pings(tmp_path, monkeypatch):
    date = "2026-07-06"
    work, payload = _seed_assemble(tmp_path, date)
    _quiet_sync(monkeypatch)
    monkeypatch.setattr(briefing, "AUDIO_DROP_DIR", str(tmp_path / "drop"))
    # The speech-adaptation call returns an English script (German translated) — a one-turn call
    # that offers no tool, in the worker (ADR-0095 §1), at the profile's model and effort.
    oneshot = {}

    def fake_oneshot(prompt, claude_path, **k):
        oneshot.update(k, prompt=prompt, claude_path=claude_path)
        return ("First, your email. Pay the invoice by Thursday. "
                "Now, your calendar. Take out the residual waste at 12 pm. " * 3)

    monkeypatch.setattr(briefing, "run_claude_oneshot", fake_oneshot)
    monkeypatch.setattr(briefing, "run_claude_code",
                        lambda *a, **k: pytest.fail("the speech script is a one-turn call"))

    spoken = {}

    class FakeTts:
        def __init__(self, base_url, **k):
            spoken["url"] = base_url

        def synthesise(self, text, *, target, filename, **k):
            spoken["text"], spoken["target"], spoken["filename"] = text, target, filename
            spoken["fmt"] = k.get("fmt")
            return b"OPUS"

    monkeypatch.setattr(briefing, "TtsClient", FakeTts)
    client = _Client()

    result = briefing.handle_briefing_assemble(
        {"id": "a1", "payload": payload}, client, _config(), _profile(tmp_path)
    )

    assert result["status"] == "ok" and result["audio"] is True
    note = (work / "vault" / "Briefing" / f"{date}.md").read_text()
    assert note.startswith(f"# Morning Briefing — {date}") and "# Email" in note
    # Speech: humanized opener, THE TRANSLATED SCRIPT (not the raw note), opus.
    assert oneshot["claude_path"] == "claude" and oneshot["model"] == "opus"
    assert oneshot["effort"] is None and oneshot["timeout"] == 900
    assert "<briefing_note>" in oneshot["prompt"] and "Pay [the invoice]" in oneshot["prompt"]
    assert spoken["text"].startswith("Good morning.")
    assert "residual waste" in spoken["text"]
    assert "https://" not in spoken["text"]
    assert spoken["target"] == "briefing"
    assert spoken["filename"] == f"{date}_morning-briefing"
    assert spoken["fmt"] == "opus"
    # Audio dropped on the shared volume (.opus) and sent to the DAILY room only.
    assert client.audio and client.audio[0][2] == ["daily"]
    assert client.audio[0][0].endswith(".opus")
    assert Path(client.audio[0][0]).read_bytes() == b"OPUS"
    # The text ping links the published note at the page's own address — the site
    # lowercases it, and /buddy/Briefing/<date> would be a redirect page.
    msg, vaults = client.notifications[0]
    assert vaults == ["daily"] and f"https://vault.manamesh.org/buddy/briefing/{date}" in msg
    assert "/Briefing/" not in msg
    assert "audio unavailable" not in msg
    # Job file archived.
    assert not (work / "recording-jobs" / "pending" / f"{date}__briefing.json").exists()


def test_assemble_speech_falls_back_when_agent_fails(tmp_path, monkeypatch):
    # The adaptation call is BEST-EFFORT: an agent failure must cost only the
    # translation — the untranslated (stripped) note is spoken instead.
    date = "2026-07-06"
    _, payload = _seed_assemble(tmp_path, date)
    _quiet_sync(monkeypatch)
    monkeypatch.setattr(briefing, "AUDIO_DROP_DIR", str(tmp_path / "drop"))
    monkeypatch.setattr(
        briefing, "run_claude_oneshot",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("claude down")),
    )

    spoken = {}

    class FakeTts:
        def __init__(self, *a, **k):
            pass

        def synthesise(self, text, **k):
            spoken["text"] = text
            return b"OPUS"

    monkeypatch.setattr(briefing, "TtsClient", FakeTts)
    client = _Client()

    result = briefing.handle_briefing_assemble(
        {"id": "a1", "payload": payload}, client, _config(), _profile(tmp_path)
    )
    assert result["status"] == "ok" and result["audio"] is True
    # The original (untranslated) section text was spoken.
    assert "the invoice" in spoken["text"]


def test_strip_for_speech_drops_emoji():
    out = briefing.strip_for_speech("👍 Haushaltsplan · Müll rausstellen 🔒 done ✅")
    assert "👍" not in out and "🔒" not in out and "✅" not in out
    assert "Haushaltsplan" in out and "rausstellen" in out


def test_audio_meta_parses_ogg_and_wav(tmp_path):
    import struct
    from bot.matrix_bot import _audio_meta

    # A minimal last-OggS-page: granule 96000 samples @48k = 2000 ms.
    ogg = tmp_path / "x.opus"
    ogg.write_bytes(b"OggS" + b"\x00\x04" + struct.pack("<q", 96000) + b"\x00" * 12)
    assert _audio_meta(str(ogg)) == ("audio/ogg", 2000)
    # Garbage wav -> mimetype right, duration None (cosmetic).
    bad = tmp_path / "x.wav"
    bad.write_bytes(b"nope")
    assert _audio_meta(str(bad)) == ("audio/wav", None)


def test_send_audio_posts_a_voice_message(tmp_path):
    import asyncio
    import struct
    from types import SimpleNamespace

    from bot.matrix_bot import MatrixBot

    f = tmp_path / "brief.opus"
    f.write_bytes(b"OggS" + b"\x00\x04" + struct.pack("<q", 480000) + b"\x00" * 12)

    sent = {}

    class FakeClient:
        async def upload(self, fh, content_type, filename, filesize):
            sent["upload"] = (content_type, filename, filesize)
            return SimpleNamespace(content_uri="mxc://manamesh/abc"), None

        async def room_send(self, room_id, message_type, content):
            sent["room"], sent["content"] = room_id, content
            return SimpleNamespace(event_id="$e")

    fake_self = SimpleNamespace(client=FakeClient())
    ok = asyncio.run(MatrixBot.send_audio(fake_self, str(f), "!room", "Briefing"))
    assert ok is True
    c = sent["content"]
    assert c["msgtype"] == "m.audio" and c["url"] == "mxc://manamesh/abc"
    assert c["info"]["mimetype"] == "audio/ogg" and c["info"]["duration"] == 10000
    # The MSC3245 voice-message marker + MSC1767 audio block (what makes Element
    # use the background-surviving voice player instead of a file attachment).
    assert c["org.matrix.msc3245.voice"] == {}
    audio_block = c["org.matrix.msc1767.audio"]
    assert audio_block["duration"] == 10000
    assert 30 <= len(audio_block["waveform"]) <= 120
    assert sent["upload"][0] == "audio/ogg"


def test_assemble_survives_tts_failure(tmp_path, monkeypatch):
    date = "2026-07-06"
    work, payload = _seed_assemble(tmp_path, date)
    _quiet_sync(monkeypatch)
    monkeypatch.setattr(briefing, "run_claude_oneshot", lambda *a, **k: "A script. " * 30)

    class BrokenTts:
        def __init__(self, *a, **k):
            pass

        def synthesise(self, *a, **k):
            raise briefing.TtsError("lane wedged")

    monkeypatch.setattr(briefing, "TtsClient", BrokenTts)
    client = _Client()

    result = briefing.handle_briefing_assemble(
        {"id": "a1", "payload": payload}, client, _config(), _profile(tmp_path)
    )

    assert result["status"] == "ok" and result["audio"] is False
    assert (work / "vault" / "Briefing" / f"{date}.md").exists()
    assert not client.audio
    assert "audio unavailable" in client.notifications[0][0]
