"""One room's runs in the agent's box ([[obsidianai-room-in-a-box]]; ADR-0095): the profile that asks
for it, the commit that takes exactly what a run handed back, the handler's box path end to end on a
real clone, the reply's lines from squid's log, and `!endall`.

Real git where the claim is git's (the commit of named paths alone, the clone the copy is cut from);
the box itself is a stand-in that edits the copy it is handed and hands it back as a tar, the way
the launcher does.
"""
import asyncio
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tarfile
import types
from pathlib import Path

import pytest

from vault_profiles import VaultProfile, load_profiles

_SRC = Path(__file__).resolve().parents[1]
_HAS_GIT = shutil.which("git") is not None

_spec = importlib.util.spec_from_file_location("obsidianai_git_ops_box", _SRC / "worker" / "vault" / "git_ops.py")
git_ops = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(git_ops)


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout


def _profile(**kw):
    base = dict(id="research_de", display_name="Research DE", git_url="https://g/research-de.git",
                worker_vault_path="/w", index_path="/i", system_prompt_file="p.md", content_subdir="vault",
                tools=["Bash", "Read"], box_paths=["vault", "CLAUDE.md"])
    base.update(kw)
    return VaultProfile(**base)


# --- the profile ---------------------------------------------------------------------------

class TestProfile:
    @pytest.mark.parametrize("bad", ["/vault", "../x", "vault/../x", "vault/.git", ".claude", "x/.obsidian/y",
                                     ".mcp.json", ""])
    def test_a_path_that_is_not_plain_is_refused(self, bad):
        with pytest.raises(ValueError):
            _profile(box_paths=[bad])

    def test_plain_paths(self):
        assert _profile(box_paths=["vault/", "CLAUDE.md"]).box_paths == ["vault", "CLAUDE.md"]

    def test_research_first_and_alone(self):
        # Daniel, 2026-10-24: "research first, sure. Other rooms folow" — the others move later,
        # each by a change of its own; this pins which rooms run in a box today.
        shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML") or _SRC.parent / "config" / "vault-profiles.yaml")
        boxed = {p.id: p.box_paths for p in load_profiles(shipped) if p.box_paths}
        assert boxed == {"research_de": ["vault", "CLAUDE.md"]}


# --- the commit of named paths alone --------------------------------------------------------

@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_the_commit_takes_the_named_paths_and_nothing_else(tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "t@t")      # the commit is git_ops' own, not _git's
    _git(work, "config", "user.name", "t")
    (work / ".gitignore").write_text("*.tmp\n")
    (work / "vault").mkdir()
    for name in ("a.md", "gone.md"):
        (work / "vault" / name).write_text(name)
    (work / "README.md").write_text("readme")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "seed")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(bare)], check=True, capture_output=True)
    _git(work, "remote", "add", "origin", str(bare))
    _git(work, "fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")

    (work / "vault" / "a.md").write_text("a, changed by the box's run")
    (work / "vault" / "new.md").write_text("new")
    (work / "vault" / "gone.md").unlink()
    (work / "vault" / "x.tmp").write_text("ignored")
    (work / "vault" / "Übersicht – ä.md").write_text("beyond ASCII")
    (work / "vault" / "Grüße.tmp").write_text("ignored, beyond ASCII")
    (work / "README.md").write_text("debris an older run left — not this run's")
    (work / "stray.md").write_text("debris, untracked")

    res = git_ops.commit_and_push(str(work), "AI: box", only=("vault/a.md", "vault/new.md", "vault/gone.md",
                                                              "vault/x.tmp", "vault/Übersicht – ä.md",
                                                              "vault/Grüße.tmp"))
    assert res.success
    tree = _git(bare, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "-z", "main").split("\0")
    assert "vault/Übersicht – ä.md" in tree and "vault/Grüße.tmp" not in tree
    assert "vault/new.md" in tree and "vault/gone.md" not in tree and "vault/x.tmp" not in tree
    assert _git(bare, "show", "main:vault/a.md") == "a, changed by the box's run"
    assert _git(bare, "show", "main:README.md") == "readme"
    assert "stray.md" not in tree
    status = _git(work, "status", "--porcelain")
    assert " M README.md" in status and "?? stray.md" in status      # left as they were

    # nothing named: no commit, and the debris still not committed
    res = git_ops.commit_and_push(str(work), "AI: nothing", only=())
    assert res.success and "README" not in _git(bare, "log", "--stat", "-1", "main")


# --- the handler's box path, on a real clone ------------------------------------------------

def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


@pytest.fixture
def handler(monkeypatch):
    """ask_claude with the worker's vault.* stand-ins (test_ask_claude_readonly.py's note)."""
    import vault  # noqa: F401 — the backend package keeps the name
    _stub("vault.context", build_vault_context=lambda *a, **k: [],
          extract_search_terms_with_claude=lambda *a, **k: {}, get_recent_notes=lambda *a, **k: [])
    _stub("vault.entities", build_entity_index_from_vault=lambda *a, **k: {}, format_entity_index=lambda *a, **k: "")
    if "vault.git_ops" not in sys.modules:
        sys.modules["vault.git_ops"] = git_ops
    from handlers import ask_claude
    return ask_claude


def _box_editing(edit):
    """A stand-in box: unpacks the copy it is handed, lets `edit` change it, hands it back."""
    from claude import box

    def run_turn(prompt, tree, **k):
        files = {}
        with tarfile.open(fileobj=io.BytesIO(tree)) as tar:
            for m in tar:
                files[m.name] = tar.extractfile(m).read()
        edit(files)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, data in sorted(files.items()):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        stream = "\n".join([
            '{"type":"system","subtype":"init","tools":["Bash","Read"],"memory_paths":null}',
            '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"WebFetch",'
            '"input":{"url":"https://www.gesetze-im-internet.de/bgb/__1.html"}}]}}',
            '{"type":"result","subtype":"success","is_error":false,"result":"done in the box"}',
        ])
        fetched = [
            {"method": "CONNECT", "url": "api.anthropic.com:443", "status": "200", "verdict": "TCP_TUNNEL/HIER_DIRECT"},
            {"method": "CONNECT", "url": "www.gesetze-im-internet.de:443", "status": "200", "verdict": "TCP_TUNNEL/HIER_DIRECT"},
            {"method": "CONNECT", "url": "example.org:443", "status": "200", "verdict": "TCP_TUNNEL/HIER_DIRECT"},
            {"method": "CONNECT", "url": "10.0.0.1:443", "status": "403", "verdict": "TCP_DENIED/HIER_NONE"},
            {"method": "GET", "url": "http://plain.example/x", "status": "200", "verdict": "TCP_MISS/HIER_DIRECT"},
            {"method": "CONNECT", "url": "example.org:443", "status": "407", "verdict": "TCP_DENIED/HIER_NONE"},
        ]
        return box.BoxAnswer(stream, 0, "", fetched, buf.getvalue(), {"end": "itself", "tree": "handed-back"})
    return run_turn


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_box_run_end_to_end(tmp_path, monkeypatch, handler):
    ask_claude = handler
    work = tmp_path / "work"
    (work / "vault" / "cases" / "a").mkdir(parents=True)
    (work / "vault" / "cases" / "b").mkdir(parents=True)
    files = {"CLAUDE.md": "root\n", "README.md": "readme\n", "vault/a.md": "a\n", "vault/gone.md": "g\n",
             "vault/cases/a/case-a.md": "---\nfocus: true\n---\n", "vault/cases/b/case-b.md": "# b\n",
             "vault/cases/b/b-secret.md": "b's own\n"}
    for rel, text in files.items():
        (work / rel).write_text(text)
    _git(work, "init", "-q", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "seed")
    profile = _profile(worker_vault_path=str(work), isolate_cases=True)
    seen = {}

    def edit(copy):
        seen["names"] = sorted(copy)
        copy["vault/a.md"] = b"a, changed\n"
        copy["vault/new.md"] = b"new\n"
        copy["BOX-OUTSIDE.md"] = b"outside\n"
        copy["vault/.obsidian/snippets/box.css"] = b"/* x */\n"
        del copy["vault/gone.md"]
    monkeypatch.setattr(ask_claude, "run_claude_in_box",
                        lambda prompt, prof, tree, **k: __import__("claude.runner", fromlist=["x"]).run_claude_in_box(
                            prompt, prof, tree, run_turn=_box_editing(edit), **k))
    committed = {}
    monkeypatch.setattr(ask_claude, "commit_and_push",
                        lambda path, msg, only=None, **k: committed.update(path=path, only=only)
                        or types.SimpleNamespace(success=True, changes=[], pushed_pending=0, rebased=False,
                                                 message="ok"))
    monkeypatch.setattr(ask_claude, "has_uncommitted_changes", lambda *a: True)
    monkeypatch.setattr(ask_claude, "has_unpushed_commits", lambda *a: False)

    text, fetched, note, only = ask_claude._run_in_box(
        "the prompt", profile, "c-1", "123e4567-e89b-12d3-a456-426614174000", True, "opus", {})
    assert "vault/cases/b/b-secret.md" not in seen["names"]          # the case it was not shown
    assert "vault/cases/b/case-b.md" in seen["names"]
    assert text == "done in the box"
    assert only == ("vault/a.md", "vault/gone.md", "vault/new.md")
    assert (work / "vault/a.md").read_text() == "a, changed\n"
    assert not (work / "vault/gone.md").exists()
    assert not (work / "BOX-OUTSIDE.md").exists() and not (work / "vault/.obsidian").exists()
    assert "`BOX-OUTSIDE.md` (outside vault and CLAUDE.md)" in note
    assert "`vault/.obsidian/snippets/box.css` (under .obsidian/)" in note
    assert fetched == [
        {"url": "https://www.gesetze-im-internet.de/bgb/__1.html", "refused": False},
        {"url": "https://example.org", "refused": False},
        {"url": "https://10.0.0.1", "refused": True},
        {"url": "http://plain.example/x", "refused": False},
    ]


def test_fetched_unread_is_said(handler):
    assert handler._fetched_lines(None, "") == [{"unread": True}]


def test_attachments_go_into_the_copy_alone(tmp_path, monkeypatch, handler):
    staging = tmp_path / "incoming"
    staging.mkdir()
    (staging / "s1").write_bytes(b"%PDF")
    monkeypatch.setattr(handler, "ATTACHMENTS_INCOMING", str(staging))
    text, extra, sources = handler._attachments_for_box(
        _profile(), [{"staging_filename": "s1", "original_name": "../../law.pdf", "content_type": "application/pdf"},
                     {"staging_filename": "missing", "original_name": "x.pdf", "content_type": "x"}], "")
    assert extra == {"vault/attachments/unprocessed/law.pdf": b"%PDF"}
    assert sources == [str(staging / "s1")]
    assert text.startswith("I sent you a file: law.pdf (application/pdf)")


# --- the reply -------------------------------------------------------------------------------

def test_the_reply_names_squid_s_lines():
    from api import router
    result = {"vault_changes": [],
              "fetched_urls": [{"url": "https://example.org", "refused": False},
                               {"url": "https://10.0.0.1", "refused": True}, {"unread": True}, "http://old.style/x"]}
    msg = router._format_ask_claude_message("hi", result, None, "research_de")
    assert "\U0001f310 Fetched: `https://example.org`" in msg
    assert "⛔ Refused: `https://10.0.0.1`" in msg
    assert "unread — squid's log could not be read" in msg
    assert "\U0001f310 Fetched: `http://old.style/x`" in msg


# --- !endall ---------------------------------------------------------------------------------

class _Conv(types.SimpleNamespace):
    pass


class _Db:
    def __init__(self, rooms):
        self.rooms = rooms
        self.deleted = []

    async def get_active_rooms_for_vault(self, vault_id):
        return [_Conv(id=f"c-{r}", matrix_room_id=r, vault_id=vault_id, claude_session_id=None) for r in self.rooms]

    async def get_all_conversations_for_room(self, room_id):
        return [_Conv(id=f"c-{room_id.strip('!')}", matrix_room_id=room_id, vault_id="research_de",
                      claude_session_id=None)]

    async def delete_conversation_cascade(self, conv_id):
        self.deleted.append(conv_id)


class _Bot:
    def __init__(self, profile):
        self.vault_profiles = [profile]
        self._ephemeral_rooms = {}
        self.sent, self.gone = [], []
        self.client = types.SimpleNamespace(room_kick=self._kick)

    async def _kick(self, *a, **k):
        return types.SimpleNamespace()

    async def send_message(self, text, room_id):
        self.sent.append((room_id, text))

    async def delete_ephemeral_room(self, room_id):
        self.gone.append(room_id)
        return True


def test_endall_says_the_number_then_ends_each_room(tmp_path, monkeypatch):
    import box_ends
    from bot import commands
    monkeypatch.setattr(box_ends, "ENDS_DIR", str(tmp_path / "ends"))
    monkeypatch.setattr(commands.asyncio if hasattr(commands, "asyncio") else asyncio, "sleep",
                        lambda *a: asyncio.sleep(0))
    profile = _profile()
    db, bot = _Db(["!r1", "!r2", "!r3"]), _Bot(profile)
    said = asyncio.run(commands.handle_end_all(db, bot, profile, "", "@daniel:x"))
    assert "**3** workspaces" in said and "`!endall 3`" in said and db.deleted == []
    said = asyncio.run(commands.handle_end_all(db, bot, profile, " 2 ", "@daniel:x"))
    assert db.deleted == [] and bot.gone == []
    said = asyncio.run(commands.handle_end_all(db, bot, profile, "3", "@daniel:x"))
    assert said.startswith("Closed **3** of 3")
    assert bot.gone == ["!r1", "!r2", "!r3"]
    assert sorted(os.listdir(tmp_path / "ends")) == ["c-r1", "c-r2", "c-r3"]   # each storage marked


def test_endall_with_nothing_open():
    from bot import commands
    profile = _profile()
    assert "no open workspace" in asyncio.run(commands.handle_end_all(_Db([]), _Bot(profile), profile, "", "@d:x"))
