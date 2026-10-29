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
    open_conflict_branches=lambda *a, **k: ([], []),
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
        box_paths=["briefing"],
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


def _config(profiles=()):
    return SimpleNamespace(
        tts_url="http://tts:8000",
        quartz_base_url="https://vault.manamesh.org", claude_code_path="claude",
        get_vault_profiles=lambda: list(profiles),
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
        briefing, "_job_in_box",
        lambda *a, **k: pytest.fail("no box may run without the day's mail"),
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


# ---------------------------------------------------------------------------
# the work waiting to be merged ([[obsidianai-one-run-per-repo]])
# ---------------------------------------------------------------------------


def _vault_profile(id, name, repo, tmp):
    return VaultProfile(id=id, display_name=name, git_url=f"https://gitlab.manamesh.org/campaigns/{repo}.git",
                        worker_vault_path=str(tmp / id / "work"), index_path=str(tmp / id / "index"),
                        system_prompt_file="p.md", box_paths=["vault"])


def test_the_vaults_section_lists_each_repository_s_waiting_work_and_says_what_it_could_not_read(
        tmp_path, monkeypatch):
    # Daniel, 2026-10-29 (D1 "a)"): the open conflict branches are listed in the morning briefing.
    profiles = [_vault_profile("daily", "Daily", "obsidianbuddy", tmp_path),
                _vault_profile("research_de", "Research DE", "research-de", tmp_path),
                _vault_profile("meetings", "Meeting Minutes", "meeting-minutes", tmp_path),
                _vault_profile("briefing", "Morning Briefing", "obsidianbuddy", tmp_path),
                _vault_profile("pirates", "Pirate Campaign", "pirate-campaign", tmp_path)]
    asked = []

    def branches(url, clones, token_env=None):
        asked.append((url, clones, token_env))
        if "meeting-minutes" in url:
            raise RuntimeError("git ls-remote … failed (rc=128)")
        return {"obsidianbuddy": (["ai/conflict-20261003-101010"], []),
                "research-de": ([], ["ai/conflict-20261028-090000-abc1234"]),
                "pirate-campaign": ([], [])}[url.rsplit("/", 1)[1].removesuffix(".git")]
    monkeypatch.setattr(briefing, "open_conflict_branches", branches)
    section = briefing._vaults_section(profiles)
    # one read a repository, every clone of it named, with the token every vault is read with
    assert [(u.rsplit("/", 1)[1], len(c), t) for u, c, t in asked] == [
        ("obsidianbuddy.git", 2, "OBSIDIANAI_GITLAB_TOKEN"), ("research-de.git", 1, "OBSIDIANAI_GITLAB_TOKEN"),
        ("meeting-minutes.git", 1, "OBSIDIANAI_GITLAB_TOKEN"), ("pirate-campaign.git", 1, "OBSIDIANAI_GITLAB_TOKEN")]
    assert asked[0][1] == [str(tmp_path / "daily" / "work"), str(tmp_path / "briefing" / "work")]
    assert section.split("\n") == [
        "# Vault changes to merge",
        "",
        "- Daily: a change from October 3 could not go onto main — [merge it on GitLab]"
        "(https://gitlab.manamesh.org/campaigns/obsidianbuddy/-/merge_requests/new"
        "?merge_request%5Bsource_branch%5D=ai%2Fconflict-20261003-101010).",
        "- Research DE: a change from October 28 could not go onto main and never reached GitLab; "
        "the worker's clone keeps it, on ai/conflict-20261028-090000-abc1234.",
        "- Meeting Minutes: I couldn't read its branches this morning, so a change there may be missing "
        "from this list.",
    ]
    # the link's text alone is spoken
    assert "https://" not in briefing.strip_for_speech(section)


def test_no_vaults_section_when_every_repository_was_read_and_none_waits(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing, "open_conflict_branches", lambda *a, **k: ([], []))
    assert briefing._vaults_section([_vault_profile("daily", "Daily", "obsidianbuddy", tmp_path)]) is None
    assert briefing._vaults_section([]) is None
    assert briefing._branch_day("ai/conflict-20261003-101010-abc1234") == " from October 3"
    assert briefing._branch_day("ai/conflict-nodate") == ""
    assert briefing._branch_day("ai/conflict-20261399-101010") == ""


def test_assemble_puts_the_waiting_work_in_the_note(tmp_path, monkeypatch):
    date = "2026-10-30"
    work, payload = _seed_assemble(tmp_path, date)
    _quiet_sync(monkeypatch)
    monkeypatch.setattr(briefing, "_speak_and_deliver", lambda *a, **k: True)
    monkeypatch.setattr(briefing, "open_conflict_branches",
                        lambda *a, **k: (["ai/conflict-20261029-120000-abc1234"], []))
    result = briefing.handle_briefing_assemble(
        {"id": "a1", "payload": payload}, _Client(), _config([_profile(tmp_path)]), _profile(tmp_path))
    note = (work / "vault" / "Briefing" / f"{date}.md").read_text()
    assert note.index("# Email") < note.index("# Vault changes to merge")
    assert "- Morning Briefing: a change from October 29 could not go onto main" in note
    assert result["sections"] == ["email", "vaults"]
