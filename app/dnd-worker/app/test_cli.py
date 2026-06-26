"""Stage-level tests for app.cli and app.glapi.

Hermetic with real git: each test gets a local bare "origin" plus a fresh
job-style clone; pushes really land (push options enabled on the bare), so
the checkpoint/resume semantics are exercised exactly as in CI. Whisper,
the claude pod, and the GitLab REST API are mocked at their module seams.
"""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import claudeclient, cli, config, dm_analysis, glapi, gitrepo, transcribe, wikilinker
from app.claudeclient import GenerateResult
from app.whisperclient import Segment, TranscriptionError, TranscriptionResult

SESSION = "2026-06-11_testid01"
BRANCH = f"session/{SESSION}"
PROJECT = "campaigns/test-campaign"


def _git(args, cwd):
    subprocess.run(
        ["git", "-c", "user.name=fixture", "-c", "user.email=f@x", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    )


def _bare_log_subjects(bare: Path, branch: str) -> list[str]:
    out = subprocess.run(
        ["git", "log", "--format=%s", branch],
        cwd=bare, check=True, capture_output=True, text=True,
    ).stdout
    return out.splitlines()


def _commit_on_branch(tmp_path: Path, bare: Path, branch: str, message: str, writer=None):
    """Push one commit onto `branch` of the bare (simulating earlier stages)."""
    side = tmp_path / f"side-{abs(hash(message)) % 99999}"
    _git(["clone", "-q", "-b", branch, str(bare), str(side)], cwd=tmp_path)
    if writer:
        writer(side)
        _git(["add", "-A"], side)
        _git(["commit", "-qm", message], side)
    else:
        _git(["commit", "-q", "--allow-empty", "-m", message], side)
    _git(["push", "-q", "origin", branch], side)


@pytest.fixture
def campaign(tmp_path, monkeypatch):
    """Bare origin + seeded main + ingested session branch + job clone + env."""
    bare = tmp_path / "origin.git"
    _git(["init", "-q", "--bare", str(bare)], cwd=tmp_path)
    _git(["config", "receive.advertisePushOptions", "true"], cwd=bare)

    seed = tmp_path / "seed"
    _git(["clone", "-q", str(bare), str(seed)], cwd=tmp_path)
    (seed / "vault" / "Sessions").mkdir(parents=True)
    (seed / "vault" / "Sessions" / ".gitkeep").touch()
    (seed / "README.md").write_text("seed")
    _git(["add", "-A"], seed)
    _git(["commit", "-qm", "seed vault"], seed)
    _git(["branch", "-M", "main"], seed)
    _git(["push", "-q", "origin", "main"], seed)

    _git(["checkout", "-qb", BRANCH], seed)
    rec = seed / "recordings" / SESSION
    rec.mkdir(parents=True)
    (rec / "1-alice_0.flac").write_bytes(b"FAKEAUDIO-A")
    (rec / "2-bob_0.flac").write_bytes(b"FAKEAUDIO-B")
    (rec / "raw.dat").write_bytes(b"RAW")
    (rec / "info.txt").write_text(
        "Recording testid01\n\nGuild:\t\tProject Mana (526)\nChannel:\t\tTrace (1514)\n"
        "Requester:\tT (player1#0) (184)\n\nTracks:\n\tA (alice#0) (1)\n\tB (bob#0) (2)\n"
    )
    _git(["add", "-A"], seed)
    _git(["commit", "-qm", f"session {SESSION}: audio from #table (craig cook -> recordings/{SESSION})"], seed)
    _git(["push", "-q", "origin", BRANCH], seed)

    work = tmp_path / "work"
    _git(["clone", "-q", str(bare), str(work)], cwd=tmp_path)

    monkeypatch.setenv("CI_COMMIT_BRANCH", BRANCH)
    monkeypatch.setenv("CI_PROJECT_DIR", str(work))
    monkeypatch.setenv("CI_PROJECT_PATH", PROJECT)
    monkeypatch.setenv("CAMPAIGN", "testcamp")
    monkeypatch.setenv("ANALYSIS_MODE", "none")

    remotes = {PROJECT: str(bare)}
    monkeypatch.setattr(gitrepo, "remote_url", lambda p: remotes.get(p, p))
    lfs_calls = []
    monkeypatch.setattr(
        gitrepo, "lfs_pull",
        lambda repo, include, exclude="": lfs_calls.append((include, exclude)),
    )
    return SimpleNamespace(
        bare=bare, work=work, tmp=tmp_path, remotes=remotes, lfs_calls=lfs_calls,
    )


def _fake_track(path: Path, speaker: str) -> TranscriptionResult:
    base = {"alice": 0.0, "bob": 1.0}.get(speaker, 5.0)
    return TranscriptionResult(
        speaker=speaker,
        text=f"{speaker} says hi",
        segments=[Segment(start=base, end=base + 0.5, text=f"{speaker} says hi", speaker=speaker)],
        language="de",
        duration=2.0,
    )


# ---------------------------------------------------------------------------
# transcribe
# ---------------------------------------------------------------------------

def test_transcribe_full_run(campaign, monkeypatch):
    calls = []

    def fake(path, speaker):
        calls.append(speaker)
        return _fake_track(path, speaker)

    monkeypatch.setattr(transcribe, "transcribe_track", fake)
    cli.cmd_transcribe()

    assert calls == ["alice", "bob"]
    subjects = _bare_log_subjects(campaign.bare, BRANCH)
    assert subjects[0].startswith(f"transcribe({SESSION}): merged transcript")
    assert subjects[1] == f"transcribe({SESSION}): track 2-bob_0 [2/2]"
    assert subjects[2] == f"transcribe({SESSION}): track 1-alice_0 [1/2]"
    transcript = (campaign.work / "transcripts" / SESSION / "transcript.txt").read_text()
    assert "**alice:**" in transcript and "**bob:**" in transcript
    assert transcript.index("**alice:**") < transcript.index("**bob:**")  # time order
    # raw.dat excluded from the LFS pull
    assert campaign.lfs_calls[0] == (f"recordings/{SESSION}/*", f"recordings/{SESSION}/raw.dat")


def test_transcribe_resume_redoes_only_missing_track(campaign, monkeypatch):
    attempts = []

    def flaky(path, speaker):
        attempts.append(speaker)
        if speaker == "bob":
            raise TranscriptionError("whisper died mid-job")
        return _fake_track(path, speaker)

    monkeypatch.setattr(transcribe, "transcribe_track", flaky)
    with pytest.raises(TranscriptionError):
        cli.cmd_transcribe()
    assert attempts == ["alice", "bob"]  # track 1 checkpointed before the crash

    monkeypatch.setattr(
        transcribe, "transcribe_track",
        lambda path, speaker: attempts.append(f"retry-{speaker}") or _fake_track(path, speaker),
    )
    cli.cmd_transcribe()
    assert attempts == ["alice", "bob", "retry-bob"]  # alice never re-POSTed
    assert (campaign.work / "transcripts" / SESSION / "transcript.txt").is_file()


def test_transcribe_noop_when_transcript_committed(campaign, monkeypatch):
    def writer(side):
        t = side / "transcripts" / SESSION
        t.mkdir(parents=True)
        (t / "transcript.txt").write_text("**alice:** done already\n")

    _commit_on_branch(campaign.tmp, campaign.bare, BRANCH, f"transcribe({SESSION}): merged transcript", writer)

    monkeypatch.setattr(
        transcribe, "transcribe_track",
        lambda *a: pytest.fail("must not transcribe again"),
    )
    before = _bare_log_subjects(campaign.bare, BRANCH)
    cli.cmd_transcribe()
    assert _bare_log_subjects(campaign.bare, BRANCH) == before


# ---------------------------------------------------------------------------
# notes
# ---------------------------------------------------------------------------

LLM_NOTES = (
    "# Test Session\n\nThe party met Larry.\n\n---\n"
    '```json\n{"session_title": "Tiny Title", "entities": '
    '{"NPC": [{"name": "Larry", "description": "A fence", "new": true}]}}\n```'
)


def _seed_transcript(campaign, text="**alice:** hi **bob:** there Larry"):
    def writer(side):
        t = side / "transcripts" / SESSION
        (t / "tracks").mkdir(parents=True)
        (t / "transcript.txt").write_text(text)
        (t / "tracks" / "1-alice_0.json").write_text("{}")
        (t / "tracks" / "2-bob_0.json").write_text("{}")

    _commit_on_branch(campaign.tmp, campaign.bare, BRANCH, f"transcribe({SESSION}): merged transcript", writer)


def test_notes_dnd_writes_session_and_entities(campaign, monkeypatch):
    _seed_transcript(campaign)
    prompts = []

    def fake_generate(prompt, **kw):
        prompts.append(prompt)
        return GenerateResult(text=LLM_NOTES, model="claude-opus-4-8-x", duration_s=1.0)

    monkeypatch.setattr(claudeclient, "generate", fake_generate)
    cli.cmd_notes()

    subjects = _bare_log_subjects(campaign.bare, BRANCH)
    assert subjects[0] == f"notes({SESSION}): Tiny Title + 1 entities"
    session_file = campaign.work / "vault" / "Sessions" / "Session_2026-06-11_Tiny_Title.md"
    content = session_file.read_text()
    assert content.startswith("---\nrecording_id: testid01\ndate: 2026-06-11\n---")
    assert (campaign.work / "vault" / "NPC" / "Larry.md").is_file()
    assert "{speaker_count}" not in prompts[0]
    assert "2" in prompts[0]  # two track checkpoints counted


def test_notes_skips_when_stage_commit_exists(campaign, monkeypatch):
    _seed_transcript(campaign)
    _commit_on_branch(campaign.tmp, campaign.bare, BRANCH, f"notes({SESSION}): done earlier")
    monkeypatch.setattr(
        claudeclient, "generate", lambda *a, **kw: pytest.fail("claude must not be called")
    )
    cli.cmd_notes()


def test_notes_meetings_uses_channel_from_info(campaign, monkeypatch):
    _seed_transcript(campaign)
    monkeypatch.setenv("CAMPAIGN", "meetings")
    monkeypatch.setattr(
        claudeclient, "generate",
        lambda prompt, **kw: GenerateResult(text="- decisions made", model="m", duration_s=1.0),
    )
    cli.cmd_notes()
    summary = campaign.work / "vault" / "2026-06-11_Trace.md"
    assert summary.is_file()
    content = summary.read_text()
    assert content.startswith("# Meeting Summary - Trace")
    subjects = _bare_log_subjects(campaign.bare, BRANCH)
    assert subjects[0] == f"notes({SESSION}): meeting summary (#Trace)"


def test_notes_fails_loud_without_transcript(campaign, monkeypatch):
    monkeypatch.setattr(
        claudeclient, "generate", lambda *a, **kw: pytest.fail("claude must not be called")
    )
    with pytest.raises(cli.StageError, match="transcribe did not run"):
        cli.cmd_notes()


# ---------------------------------------------------------------------------
# wikilink
# ---------------------------------------------------------------------------

def _seed_notes_commit(campaign):
    def writer(side):
        sessions = side / "vault" / "Sessions"
        sessions.mkdir(parents=True, exist_ok=True)
        (sessions / "Session_2026-06-11_Tiny_Title.md").write_text(
            "---\nrecording_id: testid01\ndate: 2026-06-11\n---\n\nThe party met Larry."
        )
        npc = side / "vault" / "NPC"
        npc.mkdir(parents=True, exist_ok=True)
        (npc / "Larry.md").write_text("# Larry\n\n## Description\nA fence\n")

    _commit_on_branch(campaign.tmp, campaign.bare, BRANCH, f"notes({SESSION}): Tiny Title + 1 entities", writer)


def test_wikilink_links_notes_files_in_own_commit(campaign, monkeypatch):
    _seed_notes_commit(campaign)

    def fake_linker(prompt):
        if "The party met Larry." in prompt:
            return prompt.split("## Document\n\n", 1)[-1].replace("met Larry.", "met [[NPC/Larry]].")
        raise RuntimeError("unexpected file")

    monkeypatch.setattr(wikilinker, "_call_claude_for_linker", fake_linker)
    cli.cmd_wikilink()

    subjects = _bare_log_subjects(campaign.bare, BRANCH)
    assert subjects[0] == f"wikilink({SESSION}): linked 1 file(s)"
    linked = (campaign.work / "vault" / "Sessions" / "Session_2026-06-11_Tiny_Title.md").read_text()
    assert "[[NPC/Larry]]" in linked

    # Idempotent: second run sees the wikilink commit and never calls Sonnet.
    monkeypatch.setattr(
        wikilinker, "_call_claude_for_linker", lambda p: pytest.fail("must not re-link")
    )
    cli.cmd_wikilink()


def test_wikilink_skipped_for_meetings(campaign, monkeypatch):
    monkeypatch.setenv("CAMPAIGN", "meetings")
    monkeypatch.setattr(
        wikilinker, "_call_claude_for_linker", lambda p: pytest.fail("must not link")
    )
    cli.cmd_wikilink()


# ---------------------------------------------------------------------------
# Re-ingest guard (the ingest-commit window)
# ---------------------------------------------------------------------------

def test_stage_done_hidden_by_fresh_ingest_commit(campaign):
    _commit_on_branch(campaign.tmp, campaign.bare, BRANCH, f"notes({SESSION}): first run")
    work = campaign.work
    gitrepo.fetch_checkout_tip(work, BRANCH)
    assert gitrepo.stage_done(work, "notes", SESSION) is True

    # A deliberate re-ingest puts a NEW ingest commit on top — the previous
    # run's stage commits (now below it) must stop counting.
    _commit_on_branch(
        campaign.tmp, campaign.bare, BRANCH,
        f"session {SESSION}: audio from #table (craig cook -> recordings/{SESSION})",
    )
    gitrepo.fetch_checkout_tip(work, BRANCH)
    assert gitrepo.stage_done(work, "notes", SESSION) is False


# ---------------------------------------------------------------------------
# analyze
# ---------------------------------------------------------------------------

@pytest.fixture
def dm_vault(campaign, tmp_path):
    bare = tmp_path / "dmvault.git"
    _git(["init", "-q", "--bare", str(bare)], cwd=tmp_path)
    _git(["config", "receive.advertisePushOptions", "true"], cwd=bare)  # land+enqueue pushes -o ci.skip
    seed = tmp_path / "dmseed"
    _git(["clone", "-q", str(bare), str(seed)], cwd=tmp_path)
    adir = seed / "vault" / "session-analysis" / "descent-into-avernus"
    adir.mkdir(parents=True)
    (adir / "2026-01-01_dm-analysis.md").write_text("earlier analysis")
    _git(["add", "-A"], seed)
    _git(["commit", "-qm", "seed vault"], seed)
    _git(["branch", "-M", "main"], seed)
    _git(["push", "-q", "origin", "main"], seed)
    campaign.remotes[config.DM_VAULT_PROJECT] = str(bare)
    return bare


def test_analyze_writes_branch_and_merges(campaign, dm_vault, monkeypatch):
    _seed_transcript(campaign)
    monkeypatch.setenv("CAMPAIGN", "avernus")
    monkeypatch.setenv("ANALYSIS_MODE", "dm")
    monkeypatch.setattr(
        dm_analysis, "_call_claude_for_analysis",
        lambda p: "# DM Analysis\n\n===TABLE_DYNAMICS===\n\n# Table Dynamics",
    )
    merges = []
    monkeypatch.setattr(
        glapi, "ensure_merged",
        lambda project, branch, title: merges.append((project, branch, title)) or "merged (!1)",
    )
    cli.cmd_analyze()

    analysis_branch = f"analysis/avernus-{SESSION}"
    assert merges == [(config.DM_VAULT_PROJECT, analysis_branch, f"Analysis: avernus session {SESSION}")]
    subjects = _bare_log_subjects(dm_vault, analysis_branch)
    assert subjects[0] == f"analysis(avernus {SESSION}): dm analysis + table dynamics"
    files = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", analysis_branch],
        cwd=dm_vault, check=True, capture_output=True, text=True,
    ).stdout
    assert "vault/session-analysis/descent-into-avernus/2026-06-11_dm-analysis.md" in files
    assert "vault/session-analysis/descent-into-avernus/2026-06-11_table-dynamics.md" in files


def test_analyze_skips_when_mode_none_or_already_done(campaign, dm_vault, monkeypatch):
    monkeypatch.setattr(
        dm_analysis, "_call_claude_for_analysis", lambda p: pytest.fail("must not analyze")
    )
    cli.cmd_analyze()  # ANALYSIS_MODE=none from the fixture

    # Already-in-vault short-circuit
    _seed_transcript(campaign)
    monkeypatch.setenv("CAMPAIGN", "avernus")
    monkeypatch.setenv("ANALYSIS_MODE", "dm")

    side = campaign.tmp / "dmside"
    _git(["clone", "-q", "-b", "main", str(dm_vault), str(side)], cwd=campaign.tmp)
    adir = side / "vault" / "session-analysis" / "descent-into-avernus"
    (adir / "2026-06-11_dm-analysis.md").write_text("done")
    (adir / "2026-06-11_table-dynamics.md").write_text("done")
    _git(["add", "-A"], side)
    _git(["commit", "-qm", "analysis landed earlier"], side)
    _git(["push", "-q", "origin", "main"], side)

    monkeypatch.setattr(
        glapi, "ensure_merged", lambda *a, **kw: pytest.fail("must not merge")
    )
    cli.cmd_analyze()


# ---------------------------------------------------------------------------
# finalize + glapi
# ---------------------------------------------------------------------------

def test_finalize_calls_ensure_merged(campaign, monkeypatch):
    calls = []
    monkeypatch.setattr(
        glapi, "ensure_merged",
        lambda project, branch, title: calls.append((project, branch, title)) or "merged (!7)",
    )
    cli.cmd_finalize()
    assert calls == [(PROJECT, BRANCH, f"Session {SESSION}")]


# ---------------------------------------------------------------------------
# land+enqueue (ADR-0038)
# ---------------------------------------------------------------------------

@pytest.fixture
def content_repo(campaign, tmp_path):
    """A bare content repo (campaigns/descent-into-avernus) for land+enqueue's
    job-file push, mapped into the campaign's remote table."""
    bare = tmp_path / "content.git"
    _git(["init", "-q", "--bare", str(bare)], cwd=tmp_path)
    _git(["config", "receive.advertisePushOptions", "true"], cwd=bare)
    seed = tmp_path / "contentseed"
    _git(["clone", "-q", str(bare), str(seed)], cwd=tmp_path)
    (seed / "vault" / "Sessions").mkdir(parents=True)
    (seed / "vault" / "Sessions" / ".gitkeep").touch()
    (seed / "recording-jobs" / "pending").mkdir(parents=True)
    (seed / "recording-jobs" / "pending" / ".gitkeep").touch()
    _git(["add", "-A"], seed)
    _git(["commit", "-qm", "seed content"], seed)
    _git(["branch", "-M", "main"], seed)
    _git(["push", "-q", "origin", "main"], seed)
    campaign.remotes["campaigns/descent-into-avernus"] = str(bare)
    return bare


def test_land_enqueue_lands_and_writes_job_file(campaign, content_repo, dm_vault, monkeypatch):
    monkeypatch.setenv("CAMPAIGN", "avernus")
    merges = []
    monkeypatch.setattr(
        glapi, "ensure_merged",
        lambda project, branch, title: merges.append((project, branch, title)) or "merged (!4)",
    )
    cli.cmd_land_enqueue()

    # 1. landed the transcript on the -recordings repo (PROJECT) main
    assert merges == [(PROJECT, BRANCH, f"Session {SESSION}")]

    # 2. recording_notes job-file committed to the content repo's main
    subjects = _bare_log_subjects(content_repo, "main")
    assert subjects[0] == f"enqueue({SESSION}): recording_notes job"
    blob = subprocess.run(
        ["git", "show", f"main:recording-jobs/pending/{SESSION}__notes.json"],
        cwd=content_repo, check=True, capture_output=True, text=True,
    ).stdout
    payload = json.loads(blob)
    assert payload["session"] == SESSION
    assert payload["date"] == "2026-06-11" and payload["recording_id"] == "testid01"
    assert payload["campaign"] == "avernus"
    assert payload["transcript_path"] == f"_recordings/transcripts/{SESSION}/transcript.txt"
    assert payload["job_file"] == f"recording-jobs/pending/{SESSION}__notes.json"

    # 3. recording_analysis job-file committed to the DM vault (avernus -> dm mode)
    assert _bare_log_subjects(dm_vault, "main")[0] == f"enqueue({SESSION}): recording_analysis job"
    ap = json.loads(subprocess.run(
        ["git", "show", f"main:recording-jobs/pending/{SESSION}__analysis.json"],
        cwd=dm_vault, check=True, capture_output=True, text=True,
    ).stdout)
    assert ap["analysis_mode"] == "dm"
    assert ap["analysis_dir"] == "descent-into-avernus"
    assert ap["transcript_path"] == f"_recordings_avernus/transcripts/{SESSION}/transcript.txt"
    assert ap["job_file"] == f"recording-jobs/pending/{SESSION}__analysis.json"


def test_land_enqueue_pirates_uses_player_mode(campaign, content_repo, dm_vault, monkeypatch):
    # reuse the content_repo bare for pirates' content so the notes enqueue lands
    monkeypatch.setitem(config.CONTENT_REPOS, "pirates", "campaigns/descent-into-avernus")
    monkeypatch.setenv("CAMPAIGN", "pirates")
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: "merged (!1)")
    cli.cmd_land_enqueue()
    ap = json.loads(subprocess.run(
        ["git", "show", f"main:recording-jobs/pending/{SESSION}__analysis.json"],
        cwd=dm_vault, check=True, capture_output=True, text=True,
    ).stdout)
    assert ap["analysis_mode"] == "player"
    assert ap["analysis_dir"] == "pirate-campaign"
    assert ap["transcript_path"] == f"_recordings_pirates/transcripts/{SESSION}/transcript.txt"


def test_land_enqueue_skips_analysis_when_no_mode(campaign, content_repo, monkeypatch):
    # A campaign with a content repo but no analysis mode enqueues notes only — and
    # must NOT try to clone the DM vault (no dm_vault fixture here proves the skip).
    monkeypatch.setenv("CAMPAIGN", "avernus")
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: "merged (!1)")
    monkeypatch.setattr(config, "ANALYSIS_MODES", {})
    cli.cmd_land_enqueue()
    assert _bare_log_subjects(content_repo, "main")[0] == f"enqueue({SESSION}): recording_notes job"


def test_land_enqueue_idempotent_when_job_file_present(campaign, content_repo, dm_vault, monkeypatch):
    monkeypatch.setenv("CAMPAIGN", "avernus")
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: "already merged (!1)")
    cli.cmd_land_enqueue()
    before_content = _bare_log_subjects(content_repo, "main")
    before_dm = _bare_log_subjects(dm_vault, "main")
    cli.cmd_land_enqueue()  # same job-files -> gitrepo.commit returns False -> no new commit
    assert _bare_log_subjects(content_repo, "main") == before_content
    assert _bare_log_subjects(dm_vault, "main") == before_dm


def test_land_enqueue_meetings_drops_meeting_job(campaign, monkeypatch):
    """Meetings (ADR-0038 Stage 3) are the single-repo case: content == recordings
    == this repo (PROJECT). land+enqueue lands the transcript on PROJECT main and
    drops ONE recording_meeting job-file here — no notes/content repo, no analysis/
    DM vault. The channel comes from the session's info.txt in the work tree."""
    # CI runs land+enqueue on the session branch, so info.txt (the channel) is in
    # the checkout; the fixture's work clone defaults to main, so switch to it.
    _git(["checkout", "-q", BRANCH], campaign.work)
    monkeypatch.setenv("CAMPAIGN", "meetings")
    merges = []
    monkeypatch.setattr(
        glapi, "ensure_merged",
        lambda project, branch, title: merges.append((project, branch, title)) or "merged (!9)",
    )
    cli.cmd_land_enqueue()

    # 1. landed the transcript on THIS repo (PROJECT) main — title says "Meeting"
    assert merges == [(PROJECT, BRANCH, f"Meeting {SESSION}")]

    # 2. exactly one recording_meeting job-file on PROJECT main (no analysis vault)
    assert _bare_log_subjects(campaign.bare, "main")[0] == f"enqueue({SESSION}): recording_meeting job"
    payload = json.loads(subprocess.run(
        ["git", "show", f"main:recording-jobs/pending/{SESSION}__meeting.json"],
        cwd=campaign.bare, check=True, capture_output=True, text=True,
    ).stdout)
    assert payload["campaign"] == "meetings"
    assert payload["channel"] == "Trace"                          # from info.txt
    assert payload["note_path"] == "vault/2026-06-11_Trace.md"    # <date>_<channel>.md
    assert payload["transcript_path"] == f"transcripts/{SESSION}/transcript.txt"  # in-clone, no mount
    assert payload["job_file"] == f"recording-jobs/pending/{SESSION}__meeting.json"


def test_land_enqueue_rejects_unknown_campaign(campaign, monkeypatch):
    monkeypatch.setenv("CAMPAIGN", "klingons")  # not a player campaign, not meetings
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: pytest.fail("must not land"))
    with pytest.raises(cli.StageError, match="no content repo"):
        cli.cmd_land_enqueue()


@pytest.fixture
def content_repo_ignore_all(campaign, tmp_path):
    """Like content_repo but seeded with the realistic ignore-all-then-whitelist
    .gitignore that does NOT whitelist recording-jobs/ — the trap a freshly
    split content repo can fall into. The hardening (gitrepo.commit force=True)
    must still land the job-file, which a plain `git add` would refuse (an
    explicitly-named ignored path exits 1)."""
    bare = tmp_path / "content_ig.git"
    _git(["init", "-q", "--bare", str(bare)], cwd=tmp_path)
    _git(["config", "receive.advertisePushOptions", "true"], cwd=bare)
    seed = tmp_path / "contentigseed"
    _git(["clone", "-q", str(bare), str(seed)], cwd=tmp_path)
    (seed / ".gitignore").write_text(
        "*\n!*/\n!.gitignore\n"
        "!vault/\n!vault/**/*.md\n"
        "!recordings/\n!recordings/**\n!transcripts/\n!transcripts/**\n"
        # recording-jobs/ DELIBERATELY not whitelisted — that is the bug case.
    )
    (seed / "vault" / "Sessions").mkdir(parents=True)
    (seed / "vault" / "Sessions" / ".gitkeep").touch()
    (seed / "recording-jobs" / "pending").mkdir(parents=True)
    (seed / "recording-jobs" / "pending" / ".gitkeep").touch()
    # force so the .gitkeeps land despite the ignore-all default
    _git(["add", "-f", ".gitignore", "vault/Sessions/.gitkeep",
          "recording-jobs/pending/.gitkeep"], seed)
    _git(["commit", "-qm", "seed content (ignore-all, no recording-jobs whitelist)"], seed)
    _git(["branch", "-M", "main"], seed)
    _git(["push", "-q", "origin", "main"], seed)
    campaign.remotes["campaigns/descent-into-avernus"] = str(bare)
    return bare


def test_land_enqueue_commits_under_ignore_all_gitignore(campaign, content_repo_ignore_all, dm_vault, monkeypatch):
    """Hardening regression: even when the content repo's ignore-all .gitignore
    forgot `!recording-jobs/**`, land+enqueue force-adds the job-file so it lands
    in the committed tree (without `force=True` the stage would crash on a
    cryptic 'paths are ignored')."""
    monkeypatch.setenv("CAMPAIGN", "avernus")
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: "merged (!1)")
    cli.cmd_land_enqueue()

    subjects = _bare_log_subjects(content_repo_ignore_all, "main")
    assert subjects[0] == f"enqueue({SESSION}): recording_notes job"
    files = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "main"],
        cwd=content_repo_ignore_all, check=True, capture_output=True, text=True,
    ).stdout
    assert f"recording-jobs/pending/{SESSION}__notes.json" in files


def test_land_enqueue_fails_loud_if_job_file_untracked(campaign, content_repo, monkeypatch):
    """Post-condition: if the job-file somehow still didn't land in git, fail
    LOUD with a whitelist hint rather than silently strand the session un-noted."""
    monkeypatch.setenv("CAMPAIGN", "avernus")
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: "merged (!1)")
    monkeypatch.setattr(gitrepo, "is_tracked", lambda repo, path: False)
    with pytest.raises(cli.StageError, match="whitelisted in its .gitignore"):
        cli.cmd_land_enqueue()


class FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {}
        self.text = json.dumps(self._body)

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _glapi_env(monkeypatch):
    monkeypatch.setenv("CAMPAIGNS_BOT_TOKEN", "t0ken")
    monkeypatch.setenv("CI_API_V4_URL", "https://gitlab.example/api/v4")


def test_glapi_already_merged_short_circuits(monkeypatch):
    _glapi_env(monkeypatch)
    monkeypatch.setattr(
        glapi.requests, "get",
        lambda url, headers=None, params=None, timeout=None: FakeResponse(200, [{"iid": 5}]),
    )
    monkeypatch.setattr(
        glapi.requests, "post", lambda *a, **kw: pytest.fail("must not create")
    )
    assert glapi.ensure_merged(PROJECT, BRANCH, "t") == "already merged (!5)"


def test_glapi_create_then_merge_retries_405_race(monkeypatch):
    _glapi_env(monkeypatch)
    monkeypatch.setattr(
        glapi.requests, "get",
        lambda url, headers=None, params=None, timeout=None: FakeResponse(200, []),
    )
    monkeypatch.setattr(
        glapi.requests, "post",
        lambda url, headers=None, data=None, timeout=None: FakeResponse(201, {"iid": 9}),
    )
    puts = []

    def fake_put(url, headers=None, timeout=None):
        puts.append(url)
        return FakeResponse(405 if len(puts) == 1 else 200, {"state": "merged"})

    monkeypatch.setattr(glapi.requests, "put", fake_put)
    monkeypatch.setattr(glapi.time, "sleep", lambda s: None)
    assert glapi.ensure_merged(PROJECT, BRANCH, "t") == "merged (!9)"
    assert len(puts) == 2
    assert "/merge_requests/9/merge" in puts[0]


def test_glapi_conflict_raises_after_retries(monkeypatch):
    _glapi_env(monkeypatch)
    monkeypatch.setattr(
        glapi.requests, "get",
        lambda url, headers=None, params=None, timeout=None: FakeResponse(200, []),
    )
    monkeypatch.setattr(
        glapi.requests, "post",
        lambda url, headers=None, data=None, timeout=None: FakeResponse(201, {"iid": 3}),
    )
    monkeypatch.setattr(
        glapi.requests, "put",
        lambda url, headers=None, timeout=None: FakeResponse(422, {"message": "conflict"}),
    )
    monkeypatch.setattr(glapi.time, "sleep", lambda s: None)
    with pytest.raises(glapi.MergeRequestError, match="did not merge after"):
        glapi.ensure_merged(PROJECT, BRANCH, "t")


def test_glapi_hard_error_no_retry(monkeypatch):
    _glapi_env(monkeypatch)
    puts = []
    monkeypatch.setattr(
        glapi.requests, "put",
        lambda url, headers=None, timeout=None: puts.append(1) or FakeResponse(401, {"message": "nope"}),
    )
    with pytest.raises(glapi.MergeRequestError):
        glapi.merge_mr(PROJECT, 1)
    assert len(puts) == 1


# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------

def test_authed_url_embeds_token_only_when_present(monkeypatch):
    monkeypatch.setenv("CI_SERVER_HOST", "gitlab.example.org")
    monkeypatch.delenv("CAMPAIGNS_BOT_TOKEN", raising=False)
    assert gitrepo.authed_url("campaigns/x") == "https://gitlab.example.org/campaigns/x.git"
    monkeypatch.setenv("CAMPAIGNS_BOT_TOKEN", "sekret")
    assert gitrepo.authed_url("campaigns/x") == "https://oauth2:sekret@gitlab.example.org/campaigns/x.git"


def test_parse_channel_from_info(tmp_path):
    info = tmp_path / "info.txt"
    info.write_text("Recording x\n\nGuild:\t\tG (1)\nChannel:\t\tTrace (1514678652691021995)\n")
    assert cli.parse_channel_from_info(info) == "Trace"
    info.write_text("Channel: Kitchen Table\n")
    assert cli.parse_channel_from_info(info) == "Kitchen Table"
    assert cli.parse_channel_from_info(tmp_path / "missing.txt") == "unknown"


def test_session_from_branch_validation(monkeypatch):
    monkeypatch.setenv("CI_COMMIT_BRANCH", "session/2026-06-11_abc")
    assert cli.session_from_branch() == ("2026-06-11_abc", "2026-06-11", "abc")
    monkeypatch.setenv("CI_COMMIT_BRANCH", "main")
    with pytest.raises(cli.StageError, match="not a session branch"):
        cli.session_from_branch()
    monkeypatch.setenv("CI_COMMIT_BRANCH", "session/garbage")
    with pytest.raises(cli.StageError, match="YYYY-MM-DD"):
        cli.session_from_branch()
