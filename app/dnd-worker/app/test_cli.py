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

from app import cli, config, glapi, gitrepo, transcribe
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


# A track that holds audio and comes back as nothing ([[transcribe-audio-comes-back-empty]]).
# whisper answers 200, 0.0 s and no segments for a file it decoded nothing of — and for the
# empty container Craig leaves when nobody spoke. The first fails the stage; the second
# keeps its transcript and its note (Daniel, 2026-10-07).

def _came_back_empty(path: Path, speaker: str) -> TranscriptionResult:
    return TranscriptionResult(speaker=speaker, text="", segments=[], language="de", duration=0.0)


def _resize_track(campaign, name: str, size: int) -> None:
    """One of the session's tracks is `size` bytes on the branch, as ingest pushed it."""
    def writer(side):
        (side / "recordings" / SESSION / name).write_bytes(b"\x00" * size)

    _commit_on_branch(campaign.tmp, campaign.bare, BRANCH, f"fixture: {name} is {size} bytes", writer)


def _stage_commits(campaign) -> list[str]:
    return [s for s in _bare_log_subjects(campaign.bare, BRANCH) if s.startswith("transcribe(")]


def test_transcribe_refuses_a_track_with_audio_that_comes_back_empty(campaign, monkeypatch):
    _resize_track(campaign, "2-bob_0.flac", cli.EMPTY_TRACK_MAX_BYTES + 1)
    calls = []

    def fake(path, speaker):
        calls.append(speaker)
        return _came_back_empty(path, speaker) if speaker == "bob" else _fake_track(path, speaker)

    monkeypatch.setattr(transcribe, "transcribe_track", fake)
    with pytest.raises(cli.StageError, match=r"^2-bob_0\.flac: 4097 bytes of audio came back"):
        cli.cmd_transcribe()

    # The track before it is checkpointed; the refused one never is, and nothing is merged.
    assert _stage_commits(campaign) == [f"transcribe({SESSION}): track 1-alice_0 [1/2]"]
    tdir = campaign.work / "transcripts" / SESSION
    assert not (tdir / "tracks" / "2-bob_0.json").exists()
    assert not (tdir / "transcript.txt").exists()

    # So GitLab's retry asks whisper for that track again, and a good answer goes through.
    monkeypatch.setattr(
        transcribe, "transcribe_track",
        lambda path, speaker: calls.append(f"retry-{speaker}") or _fake_track(path, speaker),
    )
    cli.cmd_transcribe()
    assert calls == ["alice", "bob", "retry-bob"]
    assert (tdir / "transcript.txt").is_file()


def test_the_job_fails_by_name_when_audio_comes_back_empty(campaign, monkeypatch, caplog):
    _resize_track(campaign, "1-alice_0.flac", 3_447_665)
    monkeypatch.setattr(transcribe, "transcribe_track", _came_back_empty)
    with caplog.at_level("ERROR", logger="pipeline"):
        assert cli.main(["transcribe"]) == 1
    assert ("transcribe: 1-alice_0.flac: 3447665 bytes of audio came back from whisper as 0.0 s"
            in caplog.text)


def test_transcribe_keeps_a_recording_nobody_spoke_in(campaign, monkeypatch):
    """Both tracks are empty containers (the fixture's are 11 bytes; Craig's is 65): they
    come back as 0.0 s too, and the session keeps its empty transcript for its note."""
    monkeypatch.setattr(transcribe, "transcribe_track", _came_back_empty)
    cli.cmd_transcribe()
    assert (campaign.work / "transcripts" / SESSION / "transcript.txt").read_text() == "\n"
    assert _stage_commits(campaign)[0] == f"transcribe({SESSION}): merged transcript (0 chars, 2 tracks)"


def test_the_empty_container_bound_is_the_last_size_that_passes(campaign, monkeypatch):
    _resize_track(campaign, "1-alice_0.flac", cli.EMPTY_TRACK_MAX_BYTES)
    monkeypatch.setattr(transcribe, "transcribe_track", _came_back_empty)
    cli.cmd_transcribe()
    assert (campaign.work / "transcripts" / SESSION / "transcript.txt").is_file()


def test_transcribe_passes_audio_in_which_nothing_was_said(campaign, monkeypatch):
    """A minute of an open microphone: whisper decoded it and heard no speech. Not this rule's."""
    _resize_track(campaign, "1-alice_0.flac", 500_000)
    monkeypatch.setattr(
        transcribe, "transcribe_track",
        lambda path, speaker: TranscriptionResult(
            speaker=speaker, text="", segments=[], language="de", duration=61.5),
    )
    cli.cmd_transcribe()
    assert (campaign.work / "transcripts" / SESSION / "transcript.txt").read_text() == "\n"


def test_transcribe_passes_speech_whose_length_whisper_did_not_say(campaign, monkeypatch):
    """Segments are speech, whatever the reply's `duration` says or leaves out (the client
    reads a missing one as 0): only an answer with neither is "nothing decoded"."""
    _resize_track(campaign, "1-alice_0.flac", 500_000)

    def no_length(path, speaker):
        return TranscriptionResult(
            speaker=speaker, text="hi", language="de", duration=0.0,
            segments=[Segment(start=0.0, end=0.5, text="hi", speaker=speaker)])

    monkeypatch.setattr(transcribe, "transcribe_track", no_length)
    cli.cmd_transcribe()
    assert "**alice:**" in (campaign.work / "transcripts" / SESSION / "transcript.txt").read_text()


def test_transcribe_refuses_an_empty_checkpoint_of_a_track_with_audio(campaign, monkeypatch):
    """A checkpoint from before the rule — what the pointer-fed image wrote in September."""
    def writer(side):
        (side / "recordings" / SESSION / "1-alice_0.flac").write_bytes(b"\x00" * 878_998)
        tracks = side / "transcripts" / SESSION / "tracks"
        tracks.mkdir(parents=True)
        (tracks / "1-alice_0.json").write_text(json.dumps(
            {"speaker": "alice", "text": "", "language": "de", "duration": 0.0, "segments": []}))

    _commit_on_branch(campaign.tmp, campaign.bare, BRANCH, "fixture: a checkpoint of nothing", writer)
    monkeypatch.setattr(transcribe, "transcribe_track", _fake_track)
    with pytest.raises(cli.StageError, match=r"^1-alice_0\.flac: 878998 bytes of audio came back"):
        cli.cmd_transcribe()
    assert not (campaign.work / "transcripts" / SESSION / "transcript.txt").exists()


# ---------------------------------------------------------------------------
# land+enqueue (ADR-0038) — the agentic-notes trigger. The notes/wikilink/
# analyze/finalize stages were retired to the obsidianai portal (Stage 3), so
# their tests are gone; the dm_vault fixture survives — land+enqueue drops the
# recording_analysis job-file into it.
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


# ---------------------------------------------------------------------------
# The job-file's push meets a main that moved ([[land-enqueue-loses-push-race]]):
# somebody else's commit lands on the queue repo's main between the stage's clone and
# its push — obsidianai's notes, a chat edit, a push by hand. Real git and real bares,
# so `! [rejected]` is git's own verdict and `! [remote rejected]` the server's.
# ---------------------------------------------------------------------------

def _main_moves_after_clones(monkeypatch, tmp: Path, bares: dict, moves: int) -> list[str]:
    """Wrap clone_shallow: after each of the first `moves` clones of a project in `bares`,
    a commit from elsewhere lands on that bare's main before the stage pushes. Returns the
    projects cloned, in order."""
    cloned = []
    real = gitrepo.clone_shallow

    def clone(project, dest, branch="main"):
        repo = real(project, dest, branch)
        cloned.append(project)
        n = cloned.count(project)
        if project in bares and n <= moves:
            _commit_on_branch(tmp, bares[project], "main", f"elsewhere: change {n} on {project}",
                              writer=lambda side: (side / f"elsewhere-{n}.md").write_text(f"{n}\n"))
        return repo

    monkeypatch.setattr(gitrepo, "clone_shallow", clone)
    return cloned


def _meeting_stage(campaign, monkeypatch) -> None:
    """The single-repo case (meetings), the queue repo being campaign.bare itself."""
    _git(["checkout", "-q", BRANCH], campaign.work)   # info.txt, the channel, is in the checkout
    monkeypatch.setenv("CAMPAIGN", "meetings")
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: "merged (!9)")


def test_land_enqueue_lands_its_job_file_when_main_moved_under_the_push(campaign, monkeypatch, caplog):
    _meeting_stage(campaign, monkeypatch)
    cloned = _main_moves_after_clones(monkeypatch, campaign.tmp, {PROJECT: campaign.bare}, moves=1)
    with caplog.at_level("INFO", logger="pipeline"):
        cli.cmd_land_enqueue()
    assert cloned == [PROJECT, PROJECT]        # the lost push was made again on a fresh clone
    # the job-file on top of the change that landed between the first clone and its push
    assert _bare_log_subjects(campaign.bare, "main")[:2] == [
        f"enqueue({SESSION}): recording_meeting job", f"elsewhere: change 1 on {PROJECT}"]
    assert f"main of {PROJECT} moved under the recording_meeting job-file's push" in caplog.text
    assert "after main moved under 1 push(es)" in caplog.text


def test_land_enqueue_retries_only_the_push_that_lost(campaign, content_repo, dm_vault, monkeypatch):
    # The DM vault's main moves under the analysis job-file's push: the notes, already on the
    # content repo's main, are not asked for again.
    monkeypatch.setenv("CAMPAIGN", "avernus")
    monkeypatch.setattr(glapi, "ensure_merged", lambda *a, **k: "merged (!4)")
    dm = config.DM_VAULT_PROJECT
    cloned = _main_moves_after_clones(monkeypatch, campaign.tmp, {dm: dm_vault}, moves=1)
    cli.cmd_land_enqueue()
    assert cloned == ["campaigns/descent-into-avernus", dm, dm]
    assert [s for s in _bare_log_subjects(content_repo, "main") if s.startswith("enqueue(")] == [
        f"enqueue({SESSION}): recording_notes job"]
    assert _bare_log_subjects(dm_vault, "main")[:2] == [
        f"enqueue({SESSION}): recording_analysis job", f"elsewhere: change 1 on {dm}"]


def test_land_enqueue_fails_by_name_when_main_keeps_moving(campaign, monkeypatch, caplog):
    _meeting_stage(campaign, monkeypatch)
    cloned = _main_moves_after_clones(monkeypatch, campaign.tmp, {PROJECT: campaign.bare}, moves=99)
    with caplog.at_level("INFO", logger="pipeline"):
        assert cli.main(["land-enqueue"]) == 1
    assert len(cloned) == cli.MAX_PUSH_RACES + 1
    assert (f"land-enqueue: {SESSION}: main of {PROJECT} moved under {cli.MAX_PUSH_RACES + 1} "
            f"pushes of the recording_meeting job-file in a row") in caplog.text
    assert not any(s.startswith("enqueue(") for s in _bare_log_subjects(campaign.bare, "main"))


def test_land_enqueue_never_retries_gitlabs_own_refusal(campaign, monkeypatch, caplog):
    # GitLab's own no is `! [remote rejected]` — here a pre-receive hook, the way GitLab turns
    # away a push to a branch it protects. No second try changes it: one clone, one push, and
    # the job fails with GitLab's words.
    hook = campaign.bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\n"
                    "echo 'GitLab: You are not allowed to push code to protected branches on this project.' >&2\n"
                    "exit 1\n")
    hook.chmod(0o755)
    _meeting_stage(campaign, monkeypatch)
    cloned = _main_moves_after_clones(monkeypatch, campaign.tmp, {}, moves=0)
    with caplog.at_level("INFO", logger="pipeline"):
        assert cli.main(["land-enqueue"]) == 1
    assert cloned == [PROJECT]
    assert "[remote rejected]" in caplog.text
    assert "not allowed to push code to protected branches" in caplog.text
    assert "cloning it again" not in caplog.text


def test_a_failed_push_never_names_the_token_it_carried(campaign, monkeypatch):
    # GitError quotes a command's first arguments, and a push's carry its write URL with the
    # token in it: until the message was redacted, only the CI variable's masking kept the
    # token out of a failed push's job log.
    monkeypatch.setenv("CAMPAIGNS_BOT_TOKEN", "sekret-token")
    monkeypatch.setattr(gitrepo, "remote_url", lambda p: f"https://127.0.0.1:9/{p}.git")  # nothing listens
    with pytest.raises(gitrepo.GitError) as failed:
        gitrepo.push(campaign.work, PROJECT, "main")
    assert "sekret-token" not in str(failed.value)
    assert f"https://***@127.0.0.1:9/{PROJECT}.git" in str(failed.value)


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



def _fake_get(tip, merge_base, mrs):
    """glapi's three GETs by URL: the branch head, the merge-base with main, MR lists.
    `tip` None = the branch does not exist (404)."""
    def get(url, headers=None, params=None, timeout=None):
        if "/repository/branches/" in url:
            return FakeResponse(200, {"commit": {"id": tip}}) if tip else FakeResponse(404, {})
        if "/repository/merge_base" in url:
            assert params == {"refs[]": ["main", tip]}, params
            return FakeResponse(200, {"id": merge_base})
        if "/merge_requests" in url:
            return FakeResponse(200, mrs)
        raise AssertionError(url)
    return get

def test_glapi_already_merged_short_circuits(monkeypatch):
    # The tip is ON main (the merge-base of the two is the tip itself): no MR, no merge.
    _glapi_env(monkeypatch)
    monkeypatch.setattr(glapi.requests, "get", _fake_get("abc123def", "abc123def", [{"iid": 5}]))
    monkeypatch.setattr(
        glapi.requests, "post", lambda *a, **kw: pytest.fail("must not create")
    )
    assert glapi.ensure_merged(PROJECT, BRANCH, "t") == "already merged (abc123de on main)"


def test_glapi_recreated_branch_with_a_merged_mr_still_merges(monkeypatch):
    # 2026-09-06: a re-created session branch carries its FIRST run's merged MR under the
    # same name; deciding by MR state answered "already merged" and left the real
    # transcript on the branch. Containment of the tip is the only question.
    _glapi_env(monkeypatch)
    monkeypatch.setattr(glapi.requests, "get", _fake_get("def456", "abc123", []))   # tip not on main
    monkeypatch.setattr(
        glapi.requests, "post",
        lambda url, headers=None, data=None, timeout=None: FakeResponse(201, {"iid": 30}),
    )
    monkeypatch.setattr(
        glapi.requests, "put",
        lambda url, headers=None, timeout=None: FakeResponse(200, {"state": "merged"}),
    )
    assert glapi.ensure_merged(PROJECT, BRANCH, "t") == "merged (!30)"


def test_glapi_create_then_merge_retries_405_race(monkeypatch):
    _glapi_env(monkeypatch)
    monkeypatch.setattr(glapi.requests, "get", _fake_get("def456", "abc123", []))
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
    monkeypatch.setattr(glapi.requests, "get", _fake_get("def456", "abc123", []))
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
