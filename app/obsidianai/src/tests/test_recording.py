"""Agentic recording-notes handler + git-as-queue scanner (ADR-0038).

Hermetic: NO network, NO subprocess, NO Claude. Like test_ask_claude_readonly,
the worker submodules ``vault.entities`` / ``vault.git_ops`` are shadowed by the
backend's ``src/vault`` package under the test's sys.path, so we stub them
(the handler/scanner only need the imports to succeed; the tests monkeypatch the
calls they exercise). The REAL entity index is tested by loading entities.py by
file path, the same trick test_git_ops uses for git_ops.
"""
import importlib.util
import json
import re
import sys
import types
from pathlib import Path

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

from claude.handback import Sent, Taken  # noqa: E402
from handlers import recording  # noqa: E402 — must follow the stub injection
import recording_scan  # noqa: E402
from vault_profiles import VaultProfile  # noqa: E402


def _profile(tmp, **overrides):
    base = dict(
        id="avernus", display_name="Avernus",
        git_url="https://gitlab.manamesh.org/campaigns/descent-into-avernus.git",
        worker_vault_path=str(tmp / "work"),
        index_path=str(tmp / "index"),
        system_prompt_file="recording_notes.md",
        taxonomy="dnd",
        git_token_env="OBSIDIANAI_CAMPAIGNS_TOKEN",
        matrix_presence=False,
        scan_recording_jobs=True,
        box_paths=["vault"],
    )
    base.update(overrides)
    return VaultProfile(**base)


def _payload(**overrides):
    base = dict(
        session="2026-03-29_lChSYKIUxyBz", date="2026-03-29",
        recording_id="lChSYKIUxyBz", campaign="avernus",
        transcript_path="_recordings/transcripts/2026-03-29_lChSYKIUxyBz/transcript.txt",
        job_file="recording-jobs/pending/2026-03-29_lChSYKIUxyBz__notes.json",
    )
    base.update(overrides)
    return base


def _seed_job_file(vault_work: Path, payload: dict) -> Path:
    p = vault_work / payload["job_file"]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload))
    return p



def _config():
    return types.SimpleNamespace(
        recording_scan_interval=3600,
        recording_scan_root="/unused",
        claude_code_path="claude",
    )


def _box(monkeypatch, ran=None, text="wrote the note", taken=None, sent=None):
    """The job's run in its box (handlers/recording.py `_job_in_box`) as a stand-in: the prompt it
    was handed goes into `ran`, and it hands back `taken` (nothing, by default) of the copy `sent`."""
    def run(job, profile, prompt_text, **k):
        if ran is not None:
            ran.update(prompt=prompt_text, label=k.get("label"), shown=k.get("shown"))
        return recording._BoxRun(taken or Taken(), "base", sent or Sent(), text)
    monkeypatch.setattr(recording, "_job_in_box", run)


def _landing(monkeypatch):
    """The real `_land_job` over a stand-in `land_run`: what it would put onto main, in one commit."""
    landed = {}

    def land_run(vault_path, base, writes, deletes, message, **k):
        landed.update(base=base, writes=dict(writes), deletes=list(deletes), message=message, **k)
        return types.SimpleNamespace(success=True, changes=[{"action": "create", "path": "vault/x.md"}],
                                     message="ok"), []
    monkeypatch.setattr(recording, "land_run", land_run)
    return landed


# --- handler: idempotency, the run in its box, its landing --------------------


def test_idempotent_noop_when_job_file_absent(tmp_path, monkeypatch):
    prof = _profile(tmp_path)
    (tmp_path / "work").mkdir()
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    called = {"ran": False}
    monkeypatch.setattr(recording, "_job_in_box", lambda *a, **k: called.__setitem__("ran", True))
    job = {"id": "j1", "type": "recording_notes", "payload": _payload()}
    out = recording.handle_recording_notes(job, object(), _config(), prof)
    assert out["status"] == "already_done"
    assert called["ran"] is False        # no Claude spend on an already-done file


def test_happy_path_lands_with_the_archive(tmp_path, monkeypatch):
    prof = _profile(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    payload = _payload()
    job_file = _seed_job_file(work, payload)

    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    _box(monkeypatch)
    landed = _landing(monkeypatch)

    job = {"id": "j2", "type": "recording_notes", "payload": payload}
    out = recording.handle_recording_notes(job, object(), _config(), prof)

    assert out["status"] == "ok" and out["response"] == "wrote the note"
    # the job-file leaves pending/ and lands in done/ in the same commit as the run's work
    assert landed["deletes"] == [payload["job_file"]]
    assert landed["writes"] == {
        "recording-jobs/done/2026-03-29_lChSYKIUxyBz__notes.json": (job_file.read_bytes(), False)}
    assert landed["message"] == "notes: session 2026-03-29_lChSYKIUxyBz (agentic, ADR-0038)"
    assert landed["token_env"] == "OBSIDIANAI_CAMPAIGNS_TOKEN"   # campaign write token used
    assert landed["force_paths"] == recording.FORCE_STAGE_ROOTS and landed["whole"] is True


_NOTE = "vault/Sessions/Session_2026-03-29_The_Stealthy_Hand.md"
_NOTE_TEXT = ("---\nrecording_id: lChSYKIUxyBz\ndate: 2026-03-29\n---\n\n"
              "[[PlayerCharacter/Holly]] hides. Holly waits.\n")


def _box_writing_notes(monkeypatch, others=None, note=_NOTE_TEXT):
    """A run that wrote the session's note, the entity it links (new in this run) and `others`."""
    def run(job, profile, prompt_text, **k):
        writes = {_NOTE: (note.encode(), False), "vault/PlayerCharacter/Holly.md": (b"# Holly\n", False)}
        writes.update(others or {})
        return recording._BoxRun(Taken(writes=writes), "base", Sent(digests={"vault/Location/Amn.md": "d"}),
                                 "wrote the note")
    monkeypatch.setattr(recording, "_job_in_box", run)


def _notes_job(tmp_path, monkeypatch):
    prof = _profile(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    payload = _payload()
    _seed_job_file(work, payload)
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    return prof, {"id": "j7", "type": "recording_notes", "payload": payload}


_TITLED_HEAD = '---\ntitle: "2026-03-29 · The Stealthy Hand"\nrecording_id: lChSYKIUxyBz\ndate: 2026-03-29\n---\n\n'


def test_notes_land_with_every_mention_of_the_session_note_linked_and_its_title_line(tmp_path, monkeypatch):
    prof, job = _notes_job(tmp_path, monkeypatch)
    other = "vault/Sessions/Session_2026-03-28_Another.md"
    other_text = b"---\nrecording_id: someoneelse\n---\n\n[[PlayerCharacter/Holly]] and Holly.\n"
    _box_writing_notes(monkeypatch, others={other: (other_text, False)})
    landed = _landing(monkeypatch)
    recording.handle_recording_notes(job, object(), _config(), prof)
    # no title line and no heading of its own: the title is the note's name past its date
    assert landed["writes"][_NOTE] == (
        (_TITLED_HEAD + "[[PlayerCharacter/Holly|Holly]] hides. [[PlayerCharacter/Holly|Holly]] waits.\n")
        .encode(), False)
    assert landed["writes"][other] == (other_text, False)      # another session's note: as written
    assert landed["writes"]["vault/PlayerCharacter/Holly.md"] == (b"# Holly\n", False)


def test_a_note_lands_with_the_agents_title_dated_and_without_its_title_heading(tmp_path, monkeypatch, caplog):
    prof, job = _notes_job(tmp_path, monkeypatch)
    note = ("---\nrecording_id: lChSYKIUxyBz\ndate: 2026-03-29\ntitle: \"The Kenku's Hood\"\n---\n\n"
            "# The Kenku's Hood\n\n## A Portrait\n[[PlayerCharacter/Holly]] hides.\n")
    _box_writing_notes(monkeypatch, note=note)
    landed = _landing(monkeypatch)
    caplog.set_level("INFO")
    recording.handle_recording_notes(job, object(), _config(), prof)
    assert landed["writes"][_NOTE] == (
        ('---\ntitle: "2026-03-29 · The Kenku\'s Hood"\nrecording_id: lChSYKIUxyBz\ndate: 2026-03-29\n---\n\n'
         "## A Portrait\n[[PlayerCharacter/Holly|Holly]] hides.\n").encode(), False)
    assert f"Titled {_NOTE}: \"2026-03-29 · The Kenku's Hood\"" in caplog.text


def test_a_linking_pass_that_fails_lands_the_note_unlinked_and_titled(tmp_path, monkeypatch):
    prof, job = _notes_job(tmp_path, monkeypatch)
    _box_writing_notes(monkeypatch)
    landed = _landing(monkeypatch)

    def broken(*a, **k):
        raise ValueError("a pass that breaks")
    monkeypatch.setattr(recording, "link_mentions", broken)
    out = recording.handle_recording_notes(job, object(), _config(), prof)
    assert out["status"] == "ok"
    assert landed["writes"][_NOTE] == ((_TITLED_HEAD + "[[PlayerCharacter/Holly]] hides. Holly waits.\n")
                                       .encode(), False)


def test_a_title_that_fails_lands_the_note_linked_without_its_title_line(tmp_path, monkeypatch, caplog):
    prof, job = _notes_job(tmp_path, monkeypatch)
    _box_writing_notes(monkeypatch)
    landed = _landing(monkeypatch)

    def broken(*a, **k):
        raise ValueError("a title that breaks")
    monkeypatch.setattr(recording, "session_note_title", broken)
    out = recording.handle_recording_notes(job, object(), _config(), prof)
    assert out["status"] == "ok"
    assert landed["writes"][_NOTE] == (
        _NOTE_TEXT.replace("[[PlayerCharacter/Holly]] hides. Holly waits.",
                           "[[PlayerCharacter/Holly|Holly]] hides. [[PlayerCharacter/Holly|Holly]] waits.")
        .encode(), False)
    assert f"Could not title {_NOTE}; it lands without its title line" in caplog.text


def test_task_block_carries_transcript_and_campaign():
    block = recording._build_task_block(_payload())
    assert "_recordings/transcripts/2026-03-29_lChSYKIUxyBz/transcript.txt" in block
    assert "avernus" in block and "lChSYKIUxyBz" in block


def test_archive_job_file_moves_pending_to_done(tmp_path):
    work = tmp_path / "work"
    (work / "recording-jobs" / "pending").mkdir(parents=True)
    f = work / "recording-jobs" / "pending" / "s__notes.json"
    f.write_text("{}")
    recording._archive_job_file(str(work), "recording-jobs/pending/s__notes.json")
    assert not f.exists()
    assert (work / "recording-jobs" / "done" / "s__notes.json").exists()


# --- handler: recording_analysis (Stage 2b) ------------------------------------


def _analysis_payload(**overrides):
    base = dict(
        session="2026-03-29_lChSYKIUxyBz", date="2026-03-29",
        recording_id="lChSYKIUxyBz", campaign="avernus",
        analysis_mode="dm", analysis_dir="descent-into-avernus",
        transcript_path="_recordings_avernus/transcripts/2026-03-29_lChSYKIUxyBz/transcript.txt",
        job_file="recording-jobs/pending/2026-03-29_lChSYKIUxyBz__analysis.json",
    )
    base.update(overrides)
    return base


ADIR = "vault/session-analysis/descent-into-avernus/"


def _analysis_run(payload, **files):
    """What an analysis run hands back: the two documents the task named, as the agent wrote them,
    plus `files` ({path: text}) — or only `files`, when `files` names `only=True`."""
    only = files.pop("only", False)
    analysis, dynamics = recording._analysis_files(payload)
    writes = {} if only else {analysis: (b"# DM Analysis - a heading of its own\n\n## Session Arc\n", False),
                              dynamics: (b"### Session Profile\n- **Date**: 2026-03-29\n", False)}
    writes.update({p: (t.encode(), False) for p, t in files.items()})
    return Taken(writes=writes)


def test_analysis_task_block_carries_mode_dir_and_exact_paths():
    block = recording._build_analysis_task_block(_analysis_payload())
    assert "mode: dm" in block
    assert "_recordings_avernus/transcripts/2026-03-29_lChSYKIUxyBz/transcript.txt" in block
    # the two EXACT paths the agent must produce: the date, what the file is, the recording's code —
    # untitled, since this job carries no session title
    assert f"- {ADIR}2026-03-29_dm-analysis_lChSYKIUxyBz.md\n" in block
    assert block.endswith(f"- {ADIR}2026-03-29_table-dynamics_lChSYKIUxyBz.md")


def test_analysis_is_named_for_its_session():
    # Daniel's scheme (2026-11-14, D3): date, kind, the notes' title, the recording's code
    titled = _analysis_payload(session_title="The_Stealthy_Hand")
    assert recording._analysis_files(titled) == (
        f"{ADIR}2026-03-29_dm-analysis_The_Stealthy_Hand_lChSYKIUxyBz.md",
        f"{ADIR}2026-03-29_table-dynamics_The_Stealthy_Hand_lChSYKIUxyBz.md")
    assert f"- {ADIR}2026-03-29_dm-analysis_The_Stealthy_Hand_lChSYKIUxyBz.md" in \
        recording._build_analysis_task_block(titled)
    player = _analysis_payload(analysis_mode="player", analysis_dir="pirate-campaign",
                               session_title="The_Sirens_Broken_Encore")
    assert recording._analysis_files(player)[0] == \
        "vault/session-analysis/pirate-campaign/2026-03-29_player-analysis_The_Sirens_Broken_Encore_lChSYKIUxyBz.md"
    # the page titles: the date first, as in the name (Daniel, 2026-11-15: "DC a")
    assert recording._page_title(titled, "DM analysis") == "2026-03-29 · DM analysis · The Stealthy Hand"
    assert recording._page_title(_analysis_payload(), "Table dynamics") == "2026-03-29 · Table dynamics"


@pytest.mark.parametrize("bad", [
    {"session_title": "../../world-state"}, {"session_title": "a/b"}, {"session_title": ""},
    {"session_title": "x" * 81}, {"session_title": 7}, {"recording_id": "../x"},
    {"analysis_dir": "../plans"}, {"analysis_mode": "gm"}, {"date": "2026-3-29"},
])
def test_analysis_refuses_a_name_part_that_is_not_plain(bad):
    with pytest.raises(RuntimeError, match="not (a )?plain"):
        recording._analysis_files(_analysis_payload(**bad))


def test_analysis_happy_path_skips_index_and_commits_analysis_message(tmp_path, monkeypatch):
    prof = _profile(
        tmp_path, id="dm_analysis", system_prompt_file="recording_analysis.md",
        git_url="https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git",
        box_paths=["vault/session-analysis"],
    )
    work = tmp_path / "work"
    work.mkdir()
    payload = _analysis_payload()
    _seed_job_file(work, payload)

    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    ran = {}
    _box(monkeypatch, ran, "wrote analysis", taken=_analysis_run(payload))
    landed = _landing(monkeypatch)
    # build_index=False for analysis: the entity-index builder must NOT be called
    monkeypatch.setattr(recording, "build_entity_index_from_vault",
                        lambda *a, **k: pytest.fail("analysis must not build the entity index"))

    job = {"id": "ja", "type": "recording_analysis", "payload": payload}
    out = recording.handle_recording_analysis(job, object(), _config(), prof)

    assert out["status"] == "ok"
    assert landed["message"].startswith("analysis: session")   # commit_kind drives the message
    assert "mode: dm" in ran["prompt"]                         # the analysis task block was assembled
    assert landed["deletes"] == [payload["job_file"]]          # archived pending -> done
    assert sorted(landed["writes"]) == [
        "recording-jobs/done/2026-03-29_lChSYKIUxyBz__analysis.json",
        f"{ADIR}2026-03-29_dm-analysis_lChSYKIUxyBz.md",
        f"{ADIR}2026-03-29_table-dynamics_lChSYKIUxyBz.md"]
    # no plan in the vault: the task says so, and the box is held to the transcript alone
    assert "- plan: none — the vault holds no `vault/plans/session-2026-03-29.md`" in ran["prompt"]
    assert ran["shown"] == (payload["transcript_path"],)


def _analysis_job(tmp_path, monkeypatch, payload, taken, sent=None):
    """An analysis job through the handler, its run handing back `taken` of the copy `sent`: what it
    would land, or the RuntimeError it fails with."""
    prof = _analysis_profile(tmp_path)
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    _seed_job_file(work, payload)
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    _box(monkeypatch, None, "wrote analysis", taken=taken, sent=sent)
    landed = _landing(monkeypatch)
    recording.handle_recording_analysis(
        {"id": "jt", "type": "recording_analysis", "payload": payload}, object(), _config(), prof)
    return landed


def test_analysis_lands_titled_and_replaces_the_recordings_other_files(tmp_path, monkeypatch):
    payload = _analysis_payload(session_title="The_Stealthy_Hand")
    held = [f"{ADIR}2026-03-29_lChSYKIUxyBz_dm-analysis.md",                  # the code-named pair
            f"{ADIR}2026-03-29_lChSYKIUxyBz_table-dynamics.md",
            f"{ADIR}2026-03-29_dm-analysis_lChSYKIUxyBz.md",                   # an untitled one
            f"{ADIR}2026-03-29_sIuKJ1lttxtR_dm-analysis.md",                   # another recording's
            f"{ADIR}2026-03-29_dm-analysis_A_Portrait_of_Holly_0uDH0pkPsrhd.md",
            f"{ADIR}2026-03-29_dm-analysis.md",                                # the date-only one
            "vault/session-analysis/pirate-campaign/2026-03-29_lChSYKIUxyBz_player-analysis.md",
            "vault/plans/session-2026-03-29.md"]
    landed = _analysis_job(tmp_path, monkeypatch, payload, _analysis_run(payload),
                           Sent(digests={p: "d" for p in held}))
    analysis = f"{ADIR}2026-03-29_dm-analysis_The_Stealthy_Hand_lChSYKIUxyBz.md"
    dynamics = f"{ADIR}2026-03-29_table-dynamics_The_Stealthy_Hand_lChSYKIUxyBz.md"
    assert landed["writes"][analysis][0].decode() == (
        '---\ntitle: "2026-03-29 · DM analysis · The Stealthy Hand"\n---\n\n## Session Arc\n')
    assert landed["writes"][dynamics][0].decode().startswith(
        '---\ntitle: "2026-03-29 · Table dynamics · The Stealthy Hand"\n---\n\n### Session Profile\n')
    # one recording, one pair: this recording's other files in its dir go in the same commit, and
    # nothing of another recording's, nor of another dir
    assert landed["deletes"] == sorted(held[:3]) + [payload["job_file"]]


def test_analysis_run_that_did_not_write_both_documents_lands_nothing(tmp_path, monkeypatch):
    payload = _analysis_payload(session_title="The_Stealthy_Hand")
    analysis = recording._analysis_files(payload)[0]
    with pytest.raises(RuntimeError, match="did not write .*table-dynamics_The_Stealthy_Hand"):
        _analysis_job(tmp_path, monkeypatch, payload, _analysis_run(payload, only=True, **{analysis: "x"}),
                      Sent(digests={f"{ADIR}2026-03-29_lChSYKIUxyBz_dm-analysis.md": "d"}))


def test_analysis_run_that_wrote_another_file_of_the_recording_lands_nothing(tmp_path, monkeypatch):
    payload = _analysis_payload(session_title="The_Stealthy_Hand")
    old = f"{ADIR}2026-03-29_lChSYKIUxyBz_dm-analysis.md"
    with pytest.raises(RuntimeError, match="wrote .*_lChSYKIUxyBz_dm-analysis.md besides"):
        _analysis_job(tmp_path, monkeypatch, payload, _analysis_run(payload, **{old: "kept it"}),
                      Sent(digests={old: "d"}))


def test_analysis_with_a_bad_title_refuses_before_a_box_is_spent(tmp_path, monkeypatch):
    payload = _analysis_payload(session_title="../../plans/x")
    prof = _analysis_profile(tmp_path)
    (tmp_path / "work").mkdir()
    _seed_job_file(tmp_path / "work", payload)
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    monkeypatch.setattr(recording, "_job_in_box", lambda *a, **k: pytest.fail("no box for a bad name"))
    with pytest.raises(RuntimeError, match="session_title .* not a plain name"):
        recording.handle_recording_analysis(
            {"id": "jb", "type": "recording_analysis", "payload": payload}, object(), _config(), prof)


# --- the analysis reads the prep (dnd-pipeline-improvements #1) -----------------


def _analysis_profile(tmp_path):
    return _profile(
        tmp_path, id="dm_analysis", system_prompt_file="recording_analysis.md",
        git_url="https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git",
        box_paths=["vault/session-analysis"],
    )


def test_analysis_run_names_the_plan_and_the_box_must_be_shown_it(tmp_path, monkeypatch):
    prof = _analysis_profile(tmp_path)
    work = tmp_path / "work"
    (work / "vault" / "plans").mkdir(parents=True)
    (work / "vault" / "plans" / "session-2026-03-29.md").write_text("# Session prep\n")
    payload = _analysis_payload()
    _seed_job_file(work, payload)
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    ran = {}
    _box(monkeypatch, ran, "wrote analysis", taken=_analysis_run(payload))
    _landing(monkeypatch)

    out = recording.handle_recording_analysis(
        {"id": "jp", "type": "recording_analysis", "payload": payload}, object(), _config(), prof)

    assert out["status"] == "ok"
    assert "- plan: `vault/plans/session-2026-03-29.md` — this session's prep" in ran["prompt"]
    assert ran["shown"] == (payload["transcript_path"], "vault/plans/session-2026-03-29.md")


def test_session_plan_is_found_by_the_session_date_alone(tmp_path):
    plans = tmp_path / "vault" / "plans"
    plans.mkdir(parents=True)
    (plans / "session-2026-03-28.md").write_text("# the day before")
    assert recording._session_plan(str(tmp_path), _analysis_payload()) is None
    (plans / "session-2026-03-29.md").write_text("# the day itself")
    assert recording._session_plan(str(tmp_path), _analysis_payload()) == "vault/plans/session-2026-03-29.md"


def test_player_mode_reads_no_plan(tmp_path):
    (tmp_path / "vault" / "plans").mkdir(parents=True)
    (tmp_path / "vault" / "plans" / "session-2026-03-29.md").write_text("# not his prep")
    payload = _analysis_payload(analysis_mode="player", campaign="pirates", analysis_dir="pirate-campaign")
    assert recording._session_plan(str(tmp_path), payload) is None
    block = recording._build_analysis_task_block(payload, None)
    assert "- plan:" not in block and "the prep" not in block


def test_session_plan_refuses_a_date_that_is_not_one(tmp_path):
    with pytest.raises(RuntimeError, match="not YYYY-MM-DD"):
        recording._session_plan(str(tmp_path), _analysis_payload(date="../../world-state"))


# --- one roster for both recording prompts (dnd-pipeline-improvements #1) -------


def _rosters_text():
    return (recording.PROMPTS_DIR / recording.ROSTERS_FILE).read_text(encoding="utf-8").rstrip()


@pytest.mark.parametrize("prompt_file", ["recording_notes.md", "recording_analysis.md"])
def test_both_recording_prompts_take_in_the_one_roster(tmp_path, prompt_file):
    prof = _profile(tmp_path, system_prompt_file=prompt_file)
    text = recording._assemble_recording_prompt(
        _payload(), prof, prompt_file=prompt_file, index_mounts=False,
        build_index=False, task_block="the task")
    assert _rosters_text() in text
    assert recording.ROSTERS_PLACEHOLDER not in text


def test_the_roster_lives_in_one_file():
    """A second copy is how a new player drifts: no recording prompt names a player but through the
    roster — player1 aside, whom the analysis' two modes address as the DM and as Snap."""
    roster = _rosters_text()
    users = re.findall(r"^- (\S+) → ", roster, flags=re.M)
    assert {"player2", "player7", "player3"} <= set(users)
    for prompt_file in ("recording_notes.md", "recording_analysis.md"):
        raw = (recording.PROMPTS_DIR / prompt_file).read_text(encoding="utf-8")
        assert recording.ROSTERS_PLACEHOLDER in raw
        strays = sorted({u for u in users if u != "player1" and u in raw})
        assert not strays, f"{prompt_file} names {strays} outside the roster"
    # Daniel, 2026-11-13: "we should mark penthesilea as a guest player"
    player7 = next(line for line in roster.splitlines() if line.startswith("- player7 → "))
    assert "Penthesilea" in player7 and "guest" in player7


# --- handler: recording_meeting (Stage 3 — app/claude's last consumer) ---------


def _meeting_payload(**overrides):
    base = dict(
        session="2026-06-11_testid01", date="2026-06-11",
        recording_id="testid01", campaign="meetings", channel="Trace",
        note_path="vault/2026-06-11_Trace.md",
        transcript_path="transcripts/2026-06-11_testid01/transcript.txt",  # in-clone, NO mount
        job_file="recording-jobs/pending/2026-06-11_testid01__meeting.json",
    )
    base.update(overrides)
    return base


def test_meeting_task_block_carries_channel_and_exact_note_path():
    block = recording._build_meeting_task_block(_meeting_payload())
    assert "channel: Trace" in block
    assert "transcripts/2026-06-11_testid01/transcript.txt" in block  # in-clone, no _recordings mount
    assert "vault/2026-06-11_Trace.md" in block                       # the exact note path
    # meetings are standalone — the prompt must steer away from entities/wikilinks
    assert "no [[wikilinks]]" in block.lower() or "no entity" in block.lower()


def test_meeting_happy_path_skips_index_and_commits_meeting_message(tmp_path, monkeypatch):
    prof = _profile(
        tmp_path, id="meetings", system_prompt_file="recording_meeting.md",
        taxonomy="freeform", git_token_env=None,
        git_url="https://gitlab.manamesh.org/campaigns/meeting-minutes.git",
    )
    work = tmp_path / "work"
    work.mkdir()
    payload = _meeting_payload()
    _seed_job_file(work, payload)

    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    ran = {}
    _box(monkeypatch, ran, "wrote the summary")
    landed = _landing(monkeypatch)
    # build_index=False for meetings: a standalone summary references no entities
    monkeypatch.setattr(recording, "build_entity_index_from_vault",
                        lambda *a, **k: pytest.fail("meeting must not build the entity index"))

    job = {"id": "jm", "type": "recording_meeting", "payload": payload}
    out = recording.handle_recording_meeting(job, object(), _config(), prof)

    assert out["status"] == "ok"
    assert landed["message"].startswith("meeting: session")    # commit_kind drives the message
    assert landed["token_env"] == "OBSIDIANAI_GITLAB_TOKEN"    # no git_token_env -> DEFAULT token
    assert "channel: Trace" in ran["prompt"]                   # the meeting task block was assembled
    assert landed["deletes"] == [payload["job_file"]]          # archived pending -> done
    assert list(landed["writes"]) == ["recording-jobs/done/2026-06-11_testid01__meeting.json"]


def test_job_type_for_file():
    assert recording_scan._job_type_for_file("2026-03-29_x__notes.json") == "recording_notes"
    assert recording_scan._job_type_for_file("s__analysis.json") == "recording_analysis"
    assert recording_scan._job_type_for_file("2026-06-11_x__meeting.json") == "recording_meeting"
    assert recording_scan._job_type_for_file("no-suffix.json") is None
    assert recording_scan._job_type_for_file("s__bogus.json") is None


class _FakeClient:
    def __init__(self, responses):
        self._responses = responses    # job_file -> response dict
        self.enqueued = []
        self.notifications = []

    def create_recording_job(self, vault_id, job_type, payload):
        self.enqueued.append((vault_id, job_type, payload))
        return self._responses.get(payload["job_file"], {"status": "created"})

    def send_notification(self, msg):
        self.notifications.append(msg)


def _scan_layout(tmp_path):
    scan_root = tmp_path / "scan"
    pend = scan_root / "avernus" / "recording-jobs" / "pending"
    pend.mkdir(parents=True)
    return scan_root, pend


def test_scan_enqueues_each_pending_file(tmp_path, monkeypatch):
    scan_root, pend = _scan_layout(tmp_path)
    (pend / "s1__notes.json").write_text(json.dumps(_payload(session="s1")))
    (pend / "s2__notes.json").write_text(json.dumps(_payload(session="s2")))
    (pend / "README.txt").write_text("ignored")    # non-json ignored
    monkeypatch.setattr(recording_scan, "ensure_scan_clone", lambda *a, **k: None)
    client = _FakeClient({})
    cfg = types.SimpleNamespace(recording_scan_root=str(scan_root))
    recording_scan._scan_profile(client, cfg, _profile(tmp_path))

    assert {p["session"] for _, _, p in client.enqueued} == {"s1", "s2"}
    for vid, jtype, payload in client.enqueued:
        assert vid == "avernus" and jtype == "recording_notes"
        assert payload["job_file"].startswith("recording-jobs/pending/")


def test_scan_escalates_and_notifies(tmp_path, monkeypatch):
    scan_root, pend = _scan_layout(tmp_path)
    jf = "recording-jobs/pending/s9__notes.json"
    (pend / "s9__notes.json").write_text(json.dumps(_payload(session="s9", job_file=jf)))
    monkeypatch.setattr(recording_scan, "ensure_scan_clone", lambda *a, **k: None)
    moved = {}
    monkeypatch.setattr(recording_scan, "commit_and_push",
                        lambda path, msg, **k: moved.update(msg=msg) or _push_ok())
    client = _FakeClient({jf: {"status": "escalated", "failed_attempts": 3}})
    cfg = types.SimpleNamespace(recording_scan_root=str(scan_root))
    recording_scan._scan_profile(client, cfg, _profile(tmp_path))

    # file moved pending -> failed, escalation committed, Daniel notified once
    assert not (pend / "s9__notes.json").exists()
    assert (scan_root / "avernus" / "recording-jobs" / "failed" / "s9__notes.json").exists()
    assert "escalate" in moved["msg"]
    assert len(client.notifications) == 1 and "failed" in client.notifications[0]


# --- an analysis waits for its session's notes (dm-analysis-filenames) ----------

SESSION = "2026-03-29_lChSYKIUxyBz"


def _held_layout(tmp_path, monkeypatch, *, notes_pending, landed_ago=60, note=None, fetch_fails=False):
    """The dm_analysis scan clone with one analysis job-file pending, the avernus clone beside it —
    its notes job-file pending or not, `note` ({filename: text}) in its sessions folder — and the two
    profiles as the scanner holds them. Returns (client, cfg, dm profile, by_id, fetched paths)."""
    scan_root = tmp_path / "scan"
    dm_pend = scan_root / "dm_analysis" / "recording-jobs" / "pending"
    dm_pend.mkdir(parents=True)
    (dm_pend / f"{SESSION}__analysis.json").write_text(json.dumps(_analysis_payload()))
    av = scan_root / "avernus"
    (av / "recording-jobs" / "pending").mkdir(parents=True)
    if notes_pending:
        (av / "recording-jobs" / "pending" / f"{SESSION}__notes.json").write_text("{}")
    (av / "vault" / "Sessions").mkdir(parents=True)
    for name, text in (note or {}).items():
        (av / "vault" / "Sessions" / name).write_text(text)
    fetched = []

    def fetch(path, url, **k):
        if fetch_fails and path.endswith("avernus"):
            raise RuntimeError("git fetch failed: GitLab is not responding")
        fetched.append(path)
    monkeypatch.setattr(recording_scan, "ensure_scan_clone", fetch)
    monkeypatch.setattr(recording_scan, "file_landed_at",
                        lambda *a, **k: int(recording_scan.time.time()) - landed_ago)
    dm = _analysis_profile(tmp_path).model_copy(update={"notes_from": {"avernus": "avernus"}})
    by_id = {"dm_analysis": dm, "avernus": _profile(tmp_path)}
    cfg = types.SimpleNamespace(recording_scan_root=str(scan_root))
    return _FakeClient({}), cfg, dm, by_id, fetched


def _note(rid, body="# The Stealthy Hand\n"):
    return f"---\nrecording_id: {rid}\ndate: 2026-03-29\n---\n{body}"


def test_scan_holds_an_analysis_while_its_notes_are_pending(tmp_path, monkeypatch):
    client, cfg, dm, by_id, fetched = _held_layout(tmp_path, monkeypatch, notes_pending=True)
    recording_scan._scan_profile(client, cfg, dm, by_id)
    assert client.enqueued == []                        # held: no job, so no attempt is counted
    # the notes repo was read afresh, after the analysis job-file was seen
    assert fetched == [str(tmp_path / "scan" / "dm_analysis"), str(tmp_path / "scan" / "avernus")]


def test_scan_releases_an_analysis_titled_once_its_notes_have_landed(tmp_path, monkeypatch):
    client, cfg, dm, by_id, _ = _held_layout(
        tmp_path, monkeypatch, notes_pending=False,
        note={"Session_2026-03-29_The_Stealthy_Hand.md": _note("lChSYKIUxyBz"),
              "Session_2026-03-29_A_Portrait_of_Holly.md": _note("0uDH0pkPsrhd"),
              "Session_2026-03-29.md": _note("sIuKJ1lttxtR")})
    recording_scan._scan_profile(client, cfg, dm, by_id)
    [(vid, jtype, payload)] = client.enqueued
    assert (vid, jtype) == ("dm_analysis", "recording_analysis")
    assert payload["session_title"] == "The_Stealthy_Hand"


def test_scan_releases_an_analysis_untitled_after_a_day(tmp_path, monkeypatch):
    client, cfg, dm, by_id, _ = _held_layout(
        tmp_path, monkeypatch, notes_pending=True, landed_ago=recording_scan.NOTES_WAIT_S + 5,
        note={"Session_2026-03-29_The_Stealthy_Hand.md": _note("lChSYKIUxyBz")})
    recording_scan._scan_profile(client, cfg, dm, by_id)
    [(_, _, payload)] = client.enqueued
    assert "session_title" not in payload               # D4: past 24 h it runs untitled


@pytest.mark.parametrize("note, why", [
    ({}, "no session note carries"),
    ({"Session_2026-03-29.md": _note("lChSYKIUxyBz")}, "has no title"),
    ({"Session_2026-03-29_A.md": _note("lChSYKIUxyBz"), "Session_2026-03-29_B.md": _note("lChSYKIUxyBz")},
     "2 session notes carry"),
    ({"Session_2026-03-29_The_Stealthy_Hand.md": "# no frontmatter\nrecording_id: lChSYKIUxyBz\n"},
     "no session note carries"),
])
def test_scan_releases_an_analysis_untitled_when_the_notes_give_no_one_title(tmp_path, monkeypatch, caplog,
                                                                             note, why):
    client, cfg, dm, by_id, _ = _held_layout(tmp_path, monkeypatch, notes_pending=False, note=note)
    with caplog.at_level("INFO", logger="recording_scan"):
        recording_scan._scan_profile(client, cfg, dm, by_id)
    [(_, _, payload)] = client.enqueued
    assert "session_title" not in payload
    assert why in caplog.text and "untitled" in caplog.text


def test_scan_gives_no_verdict_on_notes_it_could_not_read(tmp_path, monkeypatch):
    # inside the day: the profile's scan fails, so the loop retries in a minute
    client, cfg, dm, by_id, _ = _held_layout(tmp_path, monkeypatch, notes_pending=False, fetch_fails=True)
    with pytest.raises(RuntimeError, match="GitLab is not responding"):
        recording_scan._scan_profile(client, cfg, dm, by_id)
    assert client.enqueued == []
    # past it, the wait is over: the analysis runs untitled
    client, cfg, dm, by_id, _ = _held_layout(tmp_path / "late", monkeypatch, notes_pending=True,
                                             fetch_fails=True, landed_ago=recording_scan.NOTES_WAIT_S)
    recording_scan._scan_profile(client, cfg, dm, by_id)
    [(_, _, payload)] = client.enqueued
    assert "session_title" not in payload


def test_scan_holds_nothing_else(tmp_path, monkeypatch):
    # the notes' own queue, and a campaign the profile names no notes for, are never held
    client, cfg, dm, by_id, _ = _held_layout(tmp_path, monkeypatch, notes_pending=True)
    recording_scan._scan_profile(client, cfg, by_id["avernus"], by_id)
    assert [p["job_file"] for _, _, p in client.enqueued] == [f"recording-jobs/pending/{SESSION}__notes.json"]
    client = _FakeClient({})
    recording_scan._scan_profile(client, cfg, dm.model_copy(update={"notes_from": {"pirates": "avernus"}}), by_id)
    [(_, _, payload)] = client.enqueued
    assert "session_title" not in payload


@pytest.mark.parametrize("filename, title", [
    ("Session_2026-11-13_Wyrmageddon_the_Unsquished.md", "Wyrmageddon_the_Unsquished"),
    ("Session_2026-11-13_The_Serpent's_Feather.md", "The_Serpents_Feather"),
    ("Session_2026-11-13_Größe  und Glück.md", "Größe_und_Glück"),
    ("Session_2026-11-13_" + "A" * 90 + ".md", "A" * 80),
])
def test_session_title_is_made_a_plain_name(tmp_path, filename, title):
    (tmp_path / "vault" / "Sessions").mkdir(parents=True)
    (tmp_path / "vault" / "Sessions" / filename).write_text(_note("nvyeFfsVrvus"))
    assert recording_scan._session_title(str(tmp_path), "nvyeFfsVrvus") == (title, "")
    assert recording._analysis_files(_analysis_payload(session_title=title))    # the handler takes it


class _FakeShutdown:
    """A shutdown Event whose wait() records the requested delay and sets itself
    after `break_after` calls, so recording_scan_loop runs a bounded number of
    cycles without real sleeping."""
    def __init__(self, break_after):
        self._n = 0
        self._break = break_after
        self._set = False
        self.waits = []

    def is_set(self):
        return self._set

    def wait(self, timeout=None):
        self.waits.append(timeout)
        self._n += 1
        if self._n >= self._break:
            self._set = True
        return self._set


def test_scan_loop_survives_a_failing_cycle_and_retries_fast(tmp_path, monkeypatch):
    """A scan cycle that raises (the GitLab-502-at-startup case that silently
    killed the daemon thread, 2026-06-26) must NOT terminate the loop — it logs,
    keeps the thread alive, and retries on the short interval, not the full hour."""
    prof = _profile(tmp_path)   # scan_recording_jobs=True
    scanned = []

    def boom(client, config, profile, *rest):
        scanned.append(profile.id)
        raise RuntimeError("git fetch failed: remote: GitLab is not responding")

    monkeypatch.setattr(recording_scan, "_scan_profile", boom)
    cfg = types.SimpleNamespace(recording_scan_interval=3600)
    # break_after=2: the startup wait, then the post-cycle wait, then stop.
    sd = _FakeShutdown(break_after=2)

    recording_scan.recording_scan_loop(object(), cfg, [prof], sd)  # must return, not raise/hang

    assert scanned == ["avernus"]                       # it DID scan despite the raise
    # waits = [startup delay, post-cycle wait]; the post-cycle wait is the SHORT
    # retry (not the hourly interval) because the cycle failed.
    assert sd.waits[-1] == recording_scan._RETRY_INTERVAL
    assert 3600 not in sd.waits


def test_scan_loop_waits_for_the_grid_after_a_clean_cycle(tmp_path, monkeypatch):
    # A clean cycle waits until the next EPOCH-ALIGNED tick (interval 3600 ->
    # the next full hour), not interval-from-now (ADR-0046: the 06:33 briefing
    # enqueue is picked up at 07:00 sharp regardless of pod-restart phase).
    prof = _profile(tmp_path)
    monkeypatch.setattr(recording_scan, "_scan_profile", lambda *a, **k: None)  # clean
    monkeypatch.setattr(recording_scan.time, "time", lambda: 486609 * 3600.0 - 137)
    cfg = types.SimpleNamespace(recording_scan_interval=3600)
    sd = _FakeShutdown(break_after=2)
    recording_scan.recording_scan_loop(object(), cfg, [prof], sd)
    assert sd.waits[-1] == 137                       # clean cycle -> the :00 grid tick
    assert 3600 not in sd.waits                      # never interval-from-now


# --- entity index: auto-discovers vault/ AND content/ (real, by file path) -----

_ENT = Path(__file__).resolve().parents[1] / "worker" / "vault" / "entities.py"
_spec = importlib.util.spec_from_file_location("obsidianai_entities", _ENT)
_entities = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_entities)


def test_entity_index_discovers_vault_layout(tmp_path):
    # the player content repos use vault/<Category>/ (not content/)
    (tmp_path / "vault" / "NPC").mkdir(parents=True)
    (tmp_path / "vault" / "NPC" / "Kazrak.md").write_text("k")
    (tmp_path / "vault" / "Location").mkdir()
    (tmp_path / "vault" / "Location" / "Elturel.md").write_text("e")
    idx = _entities.build_entity_index_from_vault(tmp_path)
    assert idx == {"NPC": ["Kazrak"], "Location": ["Elturel"]}


def test_entity_index_merges_content_and_vault_roots(tmp_path):
    # a content/-layout DM vault + a vault/-layout player mirror, merged
    (tmp_path / "dm" / "content" / "NPC").mkdir(parents=True)
    (tmp_path / "dm" / "content" / "NPC" / "Zariel.md").write_text("z")
    (tmp_path / "player" / "vault" / "NPC").mkdir(parents=True)
    (tmp_path / "player" / "vault" / "NPC" / "Kazrak.md").write_text("k")
    idx = _entities.build_entity_index_from_vault(
        tmp_path / "dm", extra_roots=[tmp_path / "player"],
    )
    assert idx == {"NPC": ["Kazrak", "Zariel"]}      # merged + sorted


def test_entity_index_empty_for_freeform(tmp_path):
    (tmp_path / "journal").mkdir()
    assert _entities.build_entity_index_from_vault(tmp_path) == {}


# --- the vault that cannot be synced fails the job (2026-09-06) ------------------


def test_sync_failure_fails_the_job_before_the_agent_runs(tmp_path, monkeypatch):
    # A pull the handler only LOGGED left every job on a stale tree: false "already done"
    # for job-files the tree could not see, false scope violations for debris it held.
    prof = _profile(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    (work / ".git").mkdir()                                   # an existing clone: pull, not clone
    payload = _payload()
    _seed_job_file(work, payload)
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)

    def boom(*a, **k):
        raise RuntimeError("git merge --ff-only refs/remotes/origin/main failed (rc=128): "
                           "Not possible to fast-forward")
    monkeypatch.setattr(recording, "pull", boom)
    monkeypatch.setattr(recording, "_job_in_box",
                        lambda *a, **k: pytest.fail("the agent must not run on an unsynced vault"))
    job = {"id": "j4", "type": "recording_notes", "payload": payload}
    with pytest.raises(RuntimeError, match="could not sync"):
        recording.handle_recording_notes(job, object(), _config(), prof)
    assert (work / payload["job_file"]).exists()               # stays pending: re-enqueued


def test_dirty_tree_after_sync_is_swept_before_the_agent_runs(tmp_path, monkeypatch):
    prof = _profile(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    payload = _payload()
    _seed_job_file(work, payload)
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    # debris after the sync, clean after the sweep
    states = iter([["transcripts/s/transcript.txt"], []])
    monkeypatch.setattr(recording, "changed_paths", lambda *a, **k: next(states))
    swept = []
    monkeypatch.setattr(recording, "reset_clean", lambda path, **k: swept.append((path, k)))
    _box(monkeypatch)
    _landing(monkeypatch)
    job = {"id": "j5", "type": "recording_notes", "payload": payload}
    out = recording.handle_recording_notes(job, object(), _config(), prof)
    assert out["status"] == "ok"
    assert swept == [(str(work), {})]                           # one sweep


def test_dirty_tree_that_will_not_sweep_refuses_to_run(tmp_path, monkeypatch):
    prof = _profile(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    payload = _payload()
    _seed_job_file(work, payload)
    monkeypatch.setattr(recording, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(recording, "_sync_recording_vault", lambda *a, **k: None)
    monkeypatch.setattr(recording, "changed_paths", lambda *a, **k: ["vault/2026-09-06_unknown.md"])
    monkeypatch.setattr(recording, "reset_clean", lambda *a, **k: None)
    monkeypatch.setattr(recording, "_job_in_box",
                        lambda *a, **k: pytest.fail("the agent must not run on a dirty tree"))
    job = {"id": "j6", "type": "recording_notes", "payload": payload}
    with pytest.raises(RuntimeError, match="still dirty"):
        recording.handle_recording_notes(job, object(), _config(), prof)


def test_scan_passes_the_job_files_landing_when_the_clone_is_git(tmp_path, monkeypatch):
    """The backend scopes escalation to jobs since `landed_at`; the scanner reads it
    off the file's last commit in its own scan clone (None outside a repository)."""
    import subprocess
    scan_root, pend = _scan_layout(tmp_path)
    repo = scan_root / "avernus"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (pend / "s1__notes.json").write_text(json.dumps(_payload(session="s1")))
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_AUTHOR_DATE": "2026-09-06T21:07:24+00:00",
           "GIT_COMMITTER_DATE": "2026-09-06T21:07:24+00:00"}
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "enqueue"], check=True,
                   env={**__import__("os").environ, **env})
    monkeypatch.setattr(recording_scan, "ensure_scan_clone", lambda *a, **k: None)
    # the real helper, not the module stub
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "real_git_ops", Path(__file__).resolve().parents[1] / "worker" / "vault" / "git_ops.py")
    real = importlib.util.module_from_spec(spec); spec.loader.exec_module(real)
    monkeypatch.setattr(recording_scan, "file_landed_at", real.file_landed_at)
    client = _FakeClient({})
    cfg = types.SimpleNamespace(recording_scan_root=str(scan_root))
    recording_scan._scan_profile(client, cfg, _profile(tmp_path))
    (_, _, payload), = client.enqueued
    assert payload["landed_at"] == 1788728844          # 2026-09-06T21:07:24Z, the commit
    assert real.file_landed_at(str(tmp_path), "nowhere.json") is None   # not a repo: None
