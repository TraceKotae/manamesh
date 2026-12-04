"""The headless lanes in the agent's box ([[obsidianai-headless-in-boxes]]; ADR-0095 §2, §4, §6): a
recording job's and the email digest's agent run on a copy of the vault handed in with the job's input
as data, the copy's paths taken back, landed whole or not at all with the job-file's archive, and the
job's storage ended however the run went; each refusal fired once.

Real git where the claim is git's (the copy, the landing, the push to a bare origin); the box is a
stand-in that edits the copy it is handed and hands it back as a tar, the way the launcher does, read
by the runner's own stream reader.
"""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import types
from pathlib import Path

import pytest

from vault_profiles import ReadOnlyMount, VaultProfile

_SRC = Path(__file__).resolve().parents[1]
_HAS_GIT = shutil.which("git") is not None
pytestmark = pytest.mark.skipif(not _HAS_GIT, reason="git not installed")

_spec = importlib.util.spec_from_file_location("obsidianai_git_ops_headless", _SRC / "worker" / "vault" / "git_ops.py")
git_ops = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(git_ops)

SESSION = "2026-10-24_aBcDeFgHiJkL"
NOTES_JOB = f"recording-jobs/pending/{SESSION}__notes.json"
TRANSCRIPT = f"_recordings/transcripts/{SESSION}/transcript.txt"
RECORDING_TOOLS = ["Bash", "Read", "Write", "Edit", "Glob", "Grep"]
EMAIL_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep"]
DATE = "2026-10-25"
EMAIL_JOB = f"recording-jobs/pending/{DATE}__email.json"
SECTION = f"briefing/sections/{DATE}/email.md"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout


def _vault(tmp_path, files, forced=()):
    """A clone as ensure_vault leaves it, its origin a bare repository: `files` committed, `forced`
    among them added past the .gitignore, as a pipeline commits a queue file. Returns (work, bare)."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "t@t")
    _git(work, "config", "user.name", "t")
    for rel, text in files.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text)
    _git(work, "add", "-A")
    for rel in forced:
        _git(work, "add", "-f", rel)
    _git(work, "commit", "-qm", "seed")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(bare)], check=True, capture_output=True)
    _git(work, "remote", "add", "origin", str(bare))
    _git(work, "fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    return work, bare


@pytest.fixture
def handlers(monkeypatch, tmp_path):
    """handlers.recording and handlers.briefing with the real git where the box path asks it — another
    test file may have imported them over its own stand-in for vault.git_ops (test_recording.py's note)."""
    import vault  # noqa: F401 — the backend package keeps the name
    # An import made here takes the real git_ops, whatever smaller stand-in another file installed;
    # both entries go back as they were after the test.
    monkeypatch.setitem(sys.modules, "vault.git_ops", git_ops)
    if "vault.entities" not in sys.modules:
        monkeypatch.setitem(sys.modules, "vault.entities", types.SimpleNamespace(
            build_entity_index_from_vault=lambda *a, **k: {},
            format_entity_index=lambda *a, **k: "No existing entities."))
    from handlers import briefing, recording
    for name in ("head", "land_run"):
        monkeypatch.setattr(recording, name, getattr(git_ops, name))
    monkeypatch.setattr(briefing, "head", git_ops.head)
    for module in (recording, briefing):
        monkeypatch.setattr(module, "check_remote", lambda *a, **k: True)
        monkeypatch.setattr(module, "_sync_recording_vault", lambda *a, **k: None)
    monkeypatch.setattr(recording, "changed_paths", lambda *a, **k: [])
    monkeypatch.setattr(recording.box_ends, "ENDS_DIR", str(tmp_path / "ends"))
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    return recording, briefing


def _marks(tmp_path):
    ends = tmp_path / "ends"
    return sorted(p.name for p in ends.iterdir()) if ends.exists() else []


class _Box:
    """The box as the worker meets it: run_turn takes the copy, `edit` changes it, the copy comes back
    as a tar; every request kept, and the storage ends asked for."""

    def __init__(self, monkeypatch, recording, edit=None, tools=RECORDING_TOOLS, ended="ended"):
        from claude import runner
        self.edit, self.tools, self.copies, self.requests, self.ends = edit, tools, [], [], []
        self.marks_during = []           # the end marks there while the box ran
        self.recording = recording
        monkeypatch.setattr(recording, "run_claude_in_box",
                            lambda prompt, prof, tree, **k: runner.run_claude_in_box(
                                prompt, prof, tree, run_turn=self.run_turn, **k))
        self.ended = ended
        monkeypatch.setattr(recording.box, "end_conversation", self.end)

    def run_turn(self, prompt, tree, **k):
        files = {}
        with tarfile.open(fileobj=io.BytesIO(tree)) as tar:
            for m in tar:
                files[m.name] = tar.extractfile(m).read()
        self.copies.append(dict(files))
        self.requests.append(dict(k, prompt=prompt))
        ends = self.recording.box_ends.ENDS_DIR
        self.marks_during.append(sorted(os.listdir(ends)) if os.path.isdir(ends) else [])
        if self.edit:
            self.edit(files)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, data in sorted(files.items()):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        stream = "\n".join([
            json.dumps({"type": "system", "subtype": "init", "tools": self.tools, "memory_paths": None,
                        "analytics_disabled": True}),
            '{"type":"result","subtype":"success","is_error":false,"result":"done in the box"}',
        ])
        from claude import box
        return box.BoxAnswer(stream, 0, "", None, buf.getvalue(), {"end": "itself", "tree": "handed-back"})

    def end(self, conversation, profile, **k):
        self.ends.append((conversation, profile))
        if isinstance(self.ended, Exception):
            raise self.ended
        return {"end": self.ended, "deleted": ["home"], "why": "a run open" if self.ended != "ended" else ""}


def _notes_profile(work, mirror, **kw):
    base = dict(id="avernus", display_name="Avernus", git_url="https://g/avernus.git",
                worker_vault_path=str(work), index_path="/i", system_prompt_file="recording_notes.md",
                taxonomy="dnd", matrix_presence=False, scan_recording_jobs=True, tools=RECORDING_TOOLS,
                model="opus", effort="max", box_paths=["vault"],
                read_only_mounts=[ReadOnlyMount(git_url="https://g/avernus-recordings.git",
                                                local_path=str(mirror), mount_into="_recordings")])
    base.update(kw)
    return VaultProfile(**base)


def _notes_vault(tmp_path):
    payload = {"session": SESSION, "date": "2026-10-24", "recording_id": "aBcDeFgHiJkL", "campaign": "avernus",
               "transcript_path": TRANSCRIPT, "job_file": NOTES_JOB}
    work, bare = _vault(tmp_path, {
        ".gitignore": "recording-jobs/done/\n",        # a whitelist the repository forgot
        "quartz.config.ts": "config\n", "vault/NPC/Kazrak.md": "# Kazrak\n",
        NOTES_JOB: json.dumps(payload)}, forced=(NOTES_JOB,))
    mirror = tmp_path / "mirror"
    (mirror / "transcripts" / SESSION).mkdir(parents=True)
    (mirror / "transcripts" / SESSION / "transcript.txt").write_text("DM: you enter the hall\n")
    (mirror / "secret.txt").write_text("not the job's\n")
    return work, bare, mirror, payload


def _config():
    return types.SimpleNamespace(claude_code_path="claude")


# --- a recording job ----------------------------------------------------------------------------

def test_a_recording_job_runs_in_its_box_and_lands_with_its_archive(tmp_path, monkeypatch, handlers):
    recording, _ = handlers
    work, bare, mirror, payload = _notes_vault(tmp_path)

    def edit(copy):
        copy[f"vault/Sessions/{SESSION}.md"] = b"# Session\n"
        copy["vault/NPC/Kazrak.md"] = b"# Kazrak\n\nMet the party.\n"
        copy[".claude/settings.local.json"] = b"{}"        # the CLI's own bookkeeping: never taken, unsaid
    box = _Box(monkeypatch, recording, edit)
    job = {"id": "6f1c2e7a-0000-4000-8000-000000000001", "payload": payload}

    out = recording.handle_recording_notes(job, object(), _config(), _notes_profile(work, mirror))

    assert out["status"] == "ok" and out["response"] == "done in the box"
    copy, request = box.copies[0], box.requests[0]
    # the copy: the vault without .git, and the job's transcript from its mirror, nothing else of it
    assert copy[TRANSCRIPT] == b"DM: you enter the hall\n"
    assert not any(n.startswith(".git/") for n in copy) and "_recordings/secret.txt" not in copy
    assert request["profile"] == "avernus" and request["conversation"] == f"job-{job['id']}"
    assert request["resume"] is False and request["cwd"] == "" and request["tools"] == RECORDING_TOOLS
    assert request["model"] == "opus" and request["effort"] == "max"
    # landed: the agent's two files and the archive, past the .gitignore, in one commit
    tree = _git(bare, "ls-tree", "-r", "--name-only", "main").split("\n")
    assert f"vault/Sessions/{SESSION}.md" in tree and f"recording-jobs/done/{SESSION}__notes.json" in tree
    assert NOTES_JOB not in tree and not any(n.startswith((".claude", "_recordings")) for n in tree)
    assert _git(bare, "show", "main:vault/NPC/Kazrak.md").endswith("Met the party.\n")
    assert _git(bare, "log", "-1", "--format=%s", "main").strip() == f"notes: session {SESSION} (agentic, ADR-0038)"
    assert _git(bare, "rev-list", "--count", "main").strip() == "2"
    assert not (work / NOTES_JOB).exists() and (work / f"recording-jobs/done/{SESSION}__notes.json").exists()
    assert {c["path"] for c in out["changes"]} >= {f"vault/Sessions/{SESSION}.md", "vault/NPC/Kazrak.md"}
    # and the job's storage went with it — its end marked before the run, so a worker that died
    # mid-run would leave the mark for the container's loop, and the mark gone once the box ended it
    assert box.ends == [(f"job-{job['id']}", "avernus")]
    assert box.marks_during == [[f"job-{job['id']}"]] and _marks(tmp_path) == []


def test_a_write_outside_the_lane_fails_the_job_and_nothing_lands(tmp_path, monkeypatch, handlers):
    # Daniel, 2026-10-25, D1: "a" — a headless job has no reply to name a stray write in.
    recording, _ = handlers
    work, bare, mirror, payload = _notes_vault(tmp_path)

    def edit(copy):
        copy[f"vault/Sessions/{SESSION}.md"] = b"# Session\n"
        copy["quartz.config.ts"] = b"changed by the run\n"
    box = _Box(monkeypatch, recording, edit)
    before = _git(bare, "rev-parse", "main")
    job = {"id": "6f1c2e7a-0000-4000-8000-000000000002", "payload": payload}

    with pytest.raises(RuntimeError, match=r"recording agent for session .* wrote outside \('vault',\): "
                                           r"quartz\.config\.ts \(outside vault\)"):
        recording.handle_recording_notes(job, object(), _config(), _notes_profile(work, mirror))

    assert _git(bare, "rev-parse", "main") == before and (work / NOTES_JOB).exists()
    assert not (work / "vault/Sessions").exists()
    assert box.ends == [(f"job-{job['id']}", "avernus")]          # ended all the same
    assert _marks(tmp_path) == []


def test_a_run_that_cannot_land_whole_lands_nothing(tmp_path, monkeypatch, handlers):
    # A path the box hands back that git cannot take on this clone — a folder of the vault that is a
    # file here — sends nothing at all: the job fails and stays pending.
    recording, _ = handlers
    work, bare, mirror, payload = _notes_vault(tmp_path)
    (work / "vault" / "Sessions").write_text("a file where the box saw a folder\n")
    box = _Box(monkeypatch, recording, lambda copy: copy.update({
        f"vault/Sessions/{SESSION}.md": b"# Session\n", "vault/NPC/Kazrak.md": b"# K\n"}))
    before = _git(bare, "rev-parse", "main")
    with pytest.raises(RuntimeError, match="nothing of the run landed"):
        recording.handle_recording_notes({"id": "6f1c2e7a-0000-4000-8000-000000000003", "payload": payload},
                                         object(), _config(), _notes_profile(work, mirror))
    assert _git(bare, "rev-parse", "main") == before and (work / NOTES_JOB).exists()
    assert (work / "vault/NPC/Kazrak.md").read_text() == "# Kazrak\n"


@pytest.mark.parametrize("bad", ["_recordings/../secret.txt", "/etc/passwd", "_recordings/.git/config",
                                 "_recordings/transcripts/link.txt", "_recordings/transcripts/missing.txt"])
def test_a_transcript_outside_its_mirror_is_refused_before_a_box(tmp_path, monkeypatch, handlers, bad):
    recording, _ = handlers
    work, bare, mirror, payload = _notes_vault(tmp_path)
    (mirror / "transcripts" / "link.txt").symlink_to(tmp_path / "work" / "quartz.config.ts")
    box = _Box(monkeypatch, recording)
    payload = dict(payload, transcript_path=bad)
    with pytest.raises(RuntimeError, match="transcript"):
        recording.handle_recording_notes({"id": "6f1c2e7a-0000-4000-8000-000000000004", "payload": payload},
                                         object(), _config(), _notes_profile(work, mirror))
    assert box.copies == [] and box.ends == []


def test_a_meeting_s_transcript_comes_with_its_copy(tmp_path, monkeypatch, handlers):
    # The meetings vault holds its transcripts itself: no mirror, and the copy must carry the one named.
    recording, _ = handlers
    job_file = f"recording-jobs/pending/{SESSION}__meeting.json"
    payload = {"session": SESSION, "date": "2026-10-24", "channel": "Holly", "recording_id": "aBcDeFgHiJkL",
               "transcript_path": f"transcripts/{SESSION}/transcript.txt",
               "note_path": "vault/2026-10-24_Holly.md", "job_file": job_file}
    work, bare = _vault(tmp_path, {f"transcripts/{SESSION}/transcript.txt": "A: hello\n",
                                   job_file: json.dumps(payload)})
    profile = VaultProfile(id="meetings", display_name="Meetings", git_url="https://g/m.git",
                           worker_vault_path=str(work), index_path="/i", system_prompt_file="recording_meeting.md",
                           matrix_presence=False, scan_recording_jobs=True, tools=RECORDING_TOOLS,
                           box_paths=["vault"])
    box = _Box(monkeypatch, recording, lambda copy: copy.update({"vault/2026-10-24_Holly.md": b"# Minutes\n"}))
    out = recording.handle_recording_meeting({"id": "6f1c2e7a-0000-4000-8000-000000000005", "payload": payload},
                                             object(), _config(), profile)
    assert out["status"] == "ok" and box.copies[0][f"transcripts/{SESSION}/transcript.txt"] == b"A: hello\n"
    assert _git(bare, "show", "main:vault/2026-10-24_Holly.md") == "# Minutes\n"

    # one that names a transcript its vault does not hold is refused before a box is spent
    _git(work, "fetch", "-q", "origin")
    payload2 = dict(payload, transcript_path="transcripts/none/transcript.txt",
                    job_file=f"recording-jobs/pending/{SESSION}__meeting2.json")
    (work / payload2["job_file"]).parent.mkdir(parents=True, exist_ok=True)
    (work / payload2["job_file"]).write_text(json.dumps(payload2))
    _git(work, "add", payload2["job_file"])
    _git(work, "commit", "-qm", "another job")
    with pytest.raises(RuntimeError, match="in neither its vault nor a mirror"):
        recording.handle_recording_meeting({"id": "6f1c2e7a-0000-4000-8000-000000000006", "payload": payload2},
                                           object(), _config(), profile)
    assert len(box.copies) == 1


def test_a_profile_that_names_more_than_its_lane_writes_is_refused(tmp_path, monkeypatch, handlers):
    recording, _ = handlers
    work, bare, mirror, payload = _notes_vault(tmp_path)
    box = _Box(monkeypatch, recording)
    with pytest.raises(RuntimeError, match="reach past what this lane writes"):
        recording.handle_recording_analysis(
            {"id": "6f1c2e7a-0000-4000-8000-000000000007",
             "payload": dict(payload, analysis_dir="avernus", analysis_mode="dm")}, object(), _config(),
            _notes_profile(work, mirror, id="dm_analysis", box_paths=["vault"]))
    assert box.copies == []


def test_a_storage_the_box_cannot_end_now_is_marked(tmp_path, monkeypatch, handlers):
    recording, _ = handlers
    from claude import box as box_mod
    work, bare, mirror, payload = _notes_vault(tmp_path)
    _Box(monkeypatch, recording, lambda copy: copy.update({f"vault/Sessions/{SESSION}.md": b"# S\n"}),
         ended=box_mod.BoxBusy("full"))
    job = {"id": "6f1c2e7a-0000-4000-8000-000000000008", "payload": payload}
    assert recording.handle_recording_notes(job, object(), _config(), _notes_profile(work, mirror))["status"] == "ok"
    assert (tmp_path / "ends" / f"job-{job['id']}").read_text() == "avernus"


def test_a_job_file_that_is_not_the_queue_s_is_never_committed(tmp_path, handlers):
    recording, _ = handlers
    from claude.handback import Taken
    work, bare, mirror, payload = _notes_vault(tmp_path)
    with pytest.raises(RuntimeError, match="not one of recording-jobs/pending/"):
        recording._land_job(_notes_profile(work, mirror), git_ops.head(str(work)), Taken(),
                            "recording-jobs/pending/../../quartz.config.ts", "m", force_paths=())


# --- the email digest ---------------------------------------------------------------------------

class _Gmail:
    @classmethod
    def from_env(cls):
        return cls()

    def get_message(self, mid):
        return {"from": "Amazon <x@amazon.de>", "subject": "Bestellung", "date": "Sun, 25 Oct 2026"}

    headers = staticmethod(lambda msg: msg)
    extract_text = staticmethod(lambda msg: "Ihre Bestellung ist unterwegs.")


class _Client:
    def __init__(self):
        self.recording_jobs = []

    def create_recording_job(self, vault_id, job_type, payload):
        self.recording_jobs.append((vault_id, job_type, payload))
        return {"status": "created"}


def _briefing(tmp_path, ids):
    payload = {"session": DATE, "date": DATE, "window": "24h", "message_ids": ids, "job_file": EMAIL_JOB}
    work, bare = _vault(tmp_path, {
        ".gitignore": "briefing/\nrecording-jobs/done/\n",
        "CLAUDE.md": "Standing instructions.\n", "vault/journal/2026-10-24.md": "Daniel's own note\n",
        "briefing/sections/2026-10-24/email.md": "# Email\n\nyesterday's\n",
        EMAIL_JOB: json.dumps(payload)}, forced=(EMAIL_JOB, "briefing/sections/2026-10-24/email.md"))
    profile = VaultProfile(id="briefing", display_name="Morning Briefing", git_url="https://g/buddy.git",
                           worker_vault_path=str(work), index_path="/i", system_prompt_file="email_digest.md",
                           matrix_presence=False, scan_recording_jobs=True, tools=EMAIL_TOOLS, model="opus",
                           effort="max", box_paths=["briefing"])
    return work, bare, profile, payload


def test_the_email_section_comes_from_a_box_shown_the_mail_alone(tmp_path, monkeypatch, handlers):
    # Daniel, 2026-10-25, D2: "a" — the day's mail, the section's folder and CLAUDE.md; no note.
    recording, briefing = handlers
    work, bare, profile, payload = _briefing(tmp_path, ["19a2b3c4d5e6f708", "29a2b3c4d5e6f708"])
    monkeypatch.setattr(briefing, "GmailReadonly", _Gmail)
    box = _Box(monkeypatch, recording, lambda copy: copy.update({SECTION: b"# Email\n\nAmazon shipped.\n"}),
               tools=EMAIL_TOOLS)
    client = _Client()
    job = {"id": "6f1c2e7a-0000-4000-8000-000000000011", "payload": payload}

    out = briefing.handle_email_digest(job, client, _config(), profile)

    assert out == {"status": "ok", "date": DATE, "vault_id": "briefing", "staged": 2, "ids": 2}
    copy = box.copies[0]
    assert sorted(copy) == ["CLAUDE.md", f"_email/{DATE}/01_19a2b3c4d5e6f708.txt",
                            f"_email/{DATE}/02_29a2b3c4d5e6f708.txt", f"_email/{DATE}/index.json"]
    assert b"Ihre Bestellung" in copy[f"_email/{DATE}/01_19a2b3c4d5e6f708.txt"]
    assert json.loads(copy[f"_email/{DATE}/index.json"])["count"] == 2
    assert box.requests[0]["tools"] == EMAIL_TOOLS and box.requests[0]["effort"] == "max"
    # landed: the section, the assembly's job-file and the archive — all past the .gitignore
    assert _git(bare, "show", f"main:{SECTION}") == "# Email\n\nAmazon shipped.\n"
    tree = _git(bare, "ls-tree", "-r", "--name-only", "main").split("\n")
    assert f"recording-jobs/pending/{DATE}__briefing.json" in tree and f"recording-jobs/done/{DATE}__email.json" in tree
    assert EMAIL_JOB not in tree and not any(n.startswith("_email") for n in tree)
    assert not (work / "_email").exists()                                # the mail never touched the clone
    assert _git(bare, "show", "main:vault/journal/2026-10-24.md") == "Daniel's own note\n"
    assert client.recording_jobs == [("briefing", "briefing_assemble", {
        "session": DATE, "date": DATE, "job_file": f"recording-jobs/pending/{DATE}__briefing.json"})]
    assert box.ends == [(f"job-{job['id']}", "briefing")]


def test_an_email_agent_that_writes_a_note_fails_the_job(tmp_path, monkeypatch, handlers):
    recording, briefing = handlers
    work, bare, profile, payload = _briefing(tmp_path, ["19a2b3c4d5e6f708"])
    monkeypatch.setattr(briefing, "GmailReadonly", _Gmail)
    _Box(monkeypatch, recording, lambda copy: copy.update({
        SECTION: b"# Email\n", "vault/journal/2026-10-24.md": b"rewritten by a mail\n"}), tools=EMAIL_TOOLS)
    before = _git(bare, "rev-parse", "main")
    client = _Client()
    with pytest.raises(RuntimeError, match=r"email agent for 2026-10-25 wrote outside \('briefing',\): "
                                           r"vault/journal/2026-10-24\.md \(outside briefing\)"):
        briefing.handle_email_digest({"id": "6f1c2e7a-0000-4000-8000-000000000012", "payload": payload},
                                     client, _config(), profile)
    assert _git(bare, "rev-parse", "main") == before and client.recording_jobs == []


def test_an_email_agent_that_writes_no_section_fails_the_job(tmp_path, monkeypatch, handlers):
    recording, briefing = handlers
    work, bare, profile, payload = _briefing(tmp_path, ["19a2b3c4d5e6f708"])
    monkeypatch.setattr(briefing, "GmailReadonly", _Gmail)
    _Box(monkeypatch, recording, tools=EMAIL_TOOLS)
    with pytest.raises(RuntimeError, match="without writing briefing/sections/2026-10-25/email.md"):
        briefing.handle_email_digest({"id": "6f1c2e7a-0000-4000-8000-000000000013", "payload": payload},
                                     _Client(), _config(), profile)


def test_a_quiet_day_lands_its_stub_and_no_box_is_asked(tmp_path, monkeypatch, handlers):
    recording, briefing = handlers
    work, bare, profile, payload = _briefing(tmp_path, [])
    box = _Box(monkeypatch, recording, tools=EMAIL_TOOLS)
    client = _Client()
    out = briefing.handle_email_digest({"id": "6f1c2e7a-0000-4000-8000-000000000014", "payload": payload},
                                       client, _config(), profile)
    assert out["staged"] == 0 and box.copies == [] and box.ends == []
    assert "No new personal mail" in _git(bare, "show", f"main:{SECTION}")
    assert client.recording_jobs[0][1] == "briefing_assemble"


@pytest.mark.parametrize("bad", ["../../x", "2026-10-25/../..", "today"])
def test_a_date_that_is_not_a_day_is_refused(tmp_path, monkeypatch, handlers, bad):
    recording, briefing = handlers
    work, bare, profile, payload = _briefing(tmp_path, ["19a2b3c4d5e6f708"])
    box = _Box(monkeypatch, recording, tools=EMAIL_TOOLS)
    with pytest.raises(RuntimeError, match="is not a day"):
        briefing.handle_email_digest({"id": "6f1c2e7a-0000-4000-8000-000000000015",
                                      "payload": dict(payload, date=bad)}, _Client(), _config(), profile)
    assert box.copies == []


def test_a_mail_id_that_names_no_gmail_message_is_never_fetched(monkeypatch, handlers):
    _, briefing = handlers
    fetched = []

    class Gmail(_Gmail):
        def get_message(self, mid):
            fetched.append(mid)
            return super().get_message(mid)
    monkeypatch.setattr(briefing, "GmailReadonly", Gmail)
    files, staged, missing = briefing._fetch_messages(DATE, ["19a2b3c4", "../../etc", "a/b"], "24h")
    assert fetched == ["19a2b3c4"] and staged == 1 and missing == ["../../etc", "a/b"]
    assert sorted(files) == ["01_19a2b3c4.txt", "index.json"]


# --- the landing's two knobs, on git_ops alone ----------------------------------------------------

def test_force_paths_land_a_new_file_the_gitignore_keeps_out(tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path, {".gitignore": "recording-jobs/done/\n*.tmp\n", "vault/a.md": "a\n"})
    base = git_ops.head(str(work))
    res, refused = git_ops.land_run(str(work), base, {"recording-jobs/done/x.json": (b"{}", False),
                                                      "vault/b.tmp": (b"tmp\n", False)}, [], "m",
                                    force_paths=("recording-jobs",))
    assert res.success and refused == []
    tree = _git(bare, "ls-tree", "-r", "--name-only", "main")
    assert "recording-jobs/done/x.json" in tree and "vault/b.tmp" not in tree     # vault/ is never forced


def test_without_whole_a_run_lands_what_it_can(tmp_path, monkeypatch):
    # The rooms' landing, unchanged: a path git cannot take is named and the rest lands.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path, {"vault/a.md": "a\n"})
    (work / "vault" / "x").write_text("a file\n")
    res, refused = git_ops.land_run(str(work), git_ops.head(str(work)),
                                    {"vault/a.md": (b"A\n", False), "vault/x/y.md": (b"y\n", False)}, [], "m")
    assert res.success and [p for p, _ in refused] == ["vault/x/y.md"]
    assert _git(bare, "show", "main:vault/a.md") == "A\n"
