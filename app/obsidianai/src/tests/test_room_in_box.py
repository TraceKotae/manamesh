"""One room's runs in the agent's box ([[obsidianai-room-in-a-box]]; ADR-0095): the profile that asks
for it, the landing that takes exactly what a run handed back onto the main it was shown
([[obsidianai-rooms-in-parallel]]), the handler's box path end to end on a real clone, the reply's
lines from squid's log, and `!endall`.

Real git where the claim is git's (the landing, the clone the copy is cut from); the box itself is a
stand-in that edits the copy it is handed and hands it back as a tar, the way the launcher does.
"""
import asyncio
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tarfile
import threading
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

    def test_which_vaults_run_in_a_box(self):
        # Daniel, 2026-10-24: "research first, sure. Other rooms folow" — the headless lanes moved on
        # 2026-10-25, each taking back the roots its handler writes ([[obsidianai-headless-in-boxes]]),
        # and the other chat rooms at the cutover the same day, as Research's. This pins which vaults
        # run in a box, and what of their runs is taken.
        shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML") or _SRC.parent / "config" / "vault-profiles.yaml")
        boxed = {p.id: p.box_paths for p in load_profiles(shipped) if p.box_paths}
        room = ["vault", "CLAUDE.md"]
        assert boxed == {"daily": room, "dnd": room, "infra": room, "research_de": room,
                         "avernus": ["vault"], "pirates": ["vault"],
                         "dm_analysis": ["vault/session-analysis"], "meetings": ["vault"],
                         "briefing": ["briefing"]}


# --- the landing: a run's work onto the main it was shown -------------------------------------

def _vault(tmp_path, files=None):
    """A clone as ensure_vault leaves it — origin a bare repository, the forge's main fetched — and
    the bare one. Returns (work, bare)."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "t@t")      # the commits are git_ops' own, not _git's
    _git(work, "config", "user.name", "t")
    (work / ".gitignore").write_text("*.tmp\n")
    for rel, text in (files or {"vault/a.md": "one\ntwo\nthree\n", "vault/gone.md": "g\n",
                                "README.md": "readme\n"}).items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text)
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "seed")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(bare)], check=True, capture_output=True)
    _git(work, "remote", "add", "origin", str(bare))
    _git(work, "fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    return work, bare


def _land(work, base, writes=None, deletes=(), msg="AI: a run"):
    return git_ops.land_run(str(work), base, {k: (v, False) for k, v in (writes or {}).items()},
                            list(deletes), msg)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_run_lands_the_paths_it_names_and_nothing_else(tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path)
    base = git_ops.head(str(work))
    (work / "README.md").write_text("debris an older run left — not this run's\n")
    (work / "stray.md").write_text("debris, untracked\n")
    res, refused = _land(work, base, {"vault/a.md": b"one, changed by the box's run\ntwo\nthree\n",
                                      "vault/new.md": b"new\n", "vault/x.tmp": b"ignored\n",
                                      "vault/\u00dcbersicht \u2013 \u00e4.md": "beyond ASCII".encode(),
                                      "vault/Gr\u00fc\u00dfe.tmp": b"ignored, beyond ASCII\n"},
                         deletes=["vault/gone.md"])
    assert res.success and res.committed and refused == []
    tree = _git(bare, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "-z", "main").split("\0")
    assert "vault/\u00dcbersicht \u2013 \u00e4.md" in tree and "vault/Gr\u00fc\u00dfe.tmp" not in tree
    assert "vault/new.md" in tree and "vault/gone.md" not in tree and "vault/x.tmp" not in tree
    assert _git(bare, "show", "main:vault/a.md").startswith("one, changed")
    assert _git(bare, "show", "main:README.md") == "readme\n" and "stray.md" not in tree
    # the clone moved with it, its debris left as it was
    assert (work / "vault/a.md").read_text().startswith("one, changed") and not (work / "vault/gone.md").exists()
    status = _git(work, "status", "--porcelain")
    assert " M README.md" in status and "?? stray.md" in status
    assert {c["path"] for c in res.changes} == {"vault/a.md", "vault/new.md", "vault/gone.md",
                                                "vault/\u00dcbersicht \u2013 \u00e4.md"}
    # nothing named: no commit
    res, refused = _land(work, git_ops.head(str(work)))
    assert res.success and not res.committed and res.message == "No changes to commit"


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_two_runs_of_one_vault_both_land(tmp_path, monkeypatch):
    # Shown the same main, each changes a line of its own of one note, the second also a note of
    # its own: both land, the second on top of the first, and the reply says so.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path)
    base = git_ops.head(str(work))
    first, _ = _land(work, base, {"vault/a.md": b"ONE\ntwo\nthree\n"}, msg="AI: first")
    second, refused = _land(work, base, {"vault/a.md": b"one\ntwo\nTHREE\n", "vault/b.md": b"b\n"},
                            msg="AI: second")
    assert first.success and second.success and refused == []
    assert _git(bare, "show", "main:vault/a.md") == "ONE\ntwo\nTHREE\n"
    assert _git(bare, "show", "main:vault/b.md") == "b\n"
    assert _git(bare, "log", "--format=%s", "main").split("\n")[:3] == ["AI: second", "AI: first", "seed"]
    assert _git(bare, "rev-list", "--merges", "--count", "main").strip() == "0"      # one line, no merges
    assert second.rebased == 1 and "on top of 1 change(s) made elsewhere" in second.message
    assert _git(work, "status", "--porcelain") == ""


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_run_lands_on_top_of_one_an_unreachable_forge_left_here(tmp_path, monkeypatch):
    # The first run's push never reached the forge, so its commit is on local main alone; the second
    # run, shown the same main, lands on top of it — put onto local main, not over it — and the
    # next push carries both.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path)
    base = git_ops.head(str(work))
    _git(work, "remote", "set-url", "origin", str(tmp_path / "unreachable.git"))
    first, _ = _land(work, base, {"vault/a.md": b"ONE\ntwo\nthree\n"}, msg="AI: first")
    second, _ = _land(work, base, {"vault/a.md": b"one\ntwo\nTHREE\n"}, msg="AI: second")
    assert not first.success and not second.success and "couldn't reach GitLab" in second.message
    assert _git(work, "log", "--format=%s", "main").split("\n")[:3] == ["AI: second", "AI: first", "seed"]
    assert (work / "vault/a.md").read_text() == "ONE\ntwo\nTHREE\n"
    _git(work, "remote", "set-url", "origin", str(bare))
    pushed = git_ops.push_pending(str(work))
    assert pushed.success and pushed.pushed_pending == 2
    assert _git(bare, "show", "main:vault/a.md") == "ONE\ntwo\nTHREE\n"


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_the_same_lines_send_the_later_run_to_a_branch_of_its_own(tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path)
    base = git_ops.head(str(work))
    first, _ = _land(work, base, {"vault/a.md": b"one, the first run's\ntwo\nthree\n"})
    landed = git_ops.head(str(work))
    second, _ = _land(work, base, {"vault/a.md": b"one, the second run's\ntwo\nthree\n"})
    assert first.success and not second.success
    assert second.conflict_branch.startswith("ai/conflict-")
    assert "`vault/a.md` changed there while I worked" in second.message
    assert second.changes == [{"action": "modify", "path": "vault/a.md"}]
    # the branch holds the second run's work on the main it was shown; main is the first's
    branch = second.conflict_branch
    assert _git(bare, "show", f"{branch}:vault/a.md").startswith("one, the second")
    assert _git(bare, "rev-parse", f"{branch}^").strip() == base
    assert _git(bare, "rev-parse", "main").strip() == landed == git_ops.head(str(work))
    assert _git(work, "status", "--porcelain") == ""


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_clone_with_debris_where_the_move_writes_branches_the_run_off(tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path)
    base = git_ops.head(str(work))
    (work / "vault/a.md").write_text("debris on the very note\n")
    res, _ = _land(work, base, {"vault/a.md": b"the run's\n"})
    assert not res.success and res.conflict_branch.startswith("ai/conflict-")
    assert "never committed" in res.message
    assert _git(bare, "rev-parse", "main").strip() == base == git_ops.head(str(work))
    assert (work / "vault/a.md").read_text() == "debris on the very note\n"


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_the_work_waiting_to_be_merged_is_read_from_gitlab_and_from_the_clone_alone(tmp_path, monkeypatch):
    # The morning briefing lists the work that waits for Daniel to merge it ([[obsidianai-one-run-per-repo]]):
    # the branches GitLab holds, and one whose push failed, which only the clone has — so the clone
    # keeps no copy of a branch GitLab holds, and a branch merged or deleted there leaves the list.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path)
    base = git_ops.head(str(work))
    _land(work, base, {"vault/a.md": b"one, the first run's\ntwo\nthree\n"})
    second, _ = _land(work, base, {"vault/a.md": b"one, the second run's\ntwo\nthree\n"})
    branch = second.conflict_branch
    assert branch and second.kept_branch is None
    assert _git(work, "branch", "--list", "ai/*").strip() == ""
    assert git_ops.open_conflict_branches(str(bare), [str(work)]) == ([branch], [])
    # a third run of that base while GitLab is gone: its branch stays in the clone alone, and is listed
    _git(work, "remote", "set-url", "origin", str(tmp_path / "nowhere.git"))
    third, _ = _land(work, base, {"vault/a.md": b"one, the third run's\ntwo\nthree\n"})
    kept = third.kept_branch
    assert not third.success and third.conflict_branch is None and kept.startswith("ai/conflict-")
    assert f"`{kept}` in the worker's clone" in third.message
    assert git_ops.open_conflict_branches(str(bare), [str(work), str(tmp_path / "no-clone")]) == ([branch], [kept])
    _git(bare, "branch", "-D", branch)                     # merged or deleted on GitLab
    assert git_ops.open_conflict_branches(str(bare), [str(work)]) == ([], [kept])
    with pytest.raises(git_ops.GitError):                  # unread is a fault, never an empty list
        git_ops.open_conflict_branches(str(tmp_path / "nowhere.git"), [str(work)])


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_run_lands_through_folders_alone_never_a_link(tmp_path, monkeypatch):
    # handback's commit always took a file this way: through folders that are folders in the run's
    # base and on the clone's disk — a read-only mount's link among what is not — and never over
    # anything but a regular file
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path, {"vault/a.md": "a\n", "vault/run.sh": "#!/bin/sh\n"})
    os.symlink("a.md", work / "vault" / "linked.md")
    _git(work, "add", "vault/linked.md")
    _git(work, "commit", "-qm", "a tracked link")
    _git(work, "push", "-q", "origin", "main")
    _git(work, "fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, work / "vault" / "_infra")          # a read-only mount's link, excluded
    with open(work / ".git" / "info" / "exclude", "a") as fh:
        fh.write("vault/_infra\n")
    base = git_ops.head(str(work))
    res, refused = git_ops.land_run(str(work), base, {
        "vault/_infra/y.md": (b"y\n", False), "vault/linked.md": (b"over a link\n", False),
        "vault/a.md/inner.md": (b"under a file\n", False), "vault/ok.md": (b"ok\n", False),
        "vault/tool.sh": (b"#!/bin/sh\n", True)}, ["vault/run.sh", "vault/never-was.md"], "AI: links")
    assert res.success
    assert dict(refused) == {"vault/_infra/y.md": "vault/_infra in the clone is not a folder",
                             "vault/linked.md": "in the clone it is not a regular file",
                             "vault/a.md/inner.md": "vault/a.md in the clone is not a folder"}
    assert list(outside.iterdir()) == []
    tree = _git(bare, "ls-tree", "-r", "main")
    assert "vault/ok.md" in tree and "100755 blob" in [l for l in tree.splitlines() if "tool.sh" in l][0]
    assert "vault/run.sh" not in tree and "120000" in [l for l in tree.splitlines() if "linked.md" in l][0]
    assert os.access(work / "vault/tool.sh", os.X_OK)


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
    # ask_claude may have been imported under another file's stand-in for git_ops: the box path's
    # git is the real one here, on a real clone
    for name in ("head", "land_run", "set_sparse", "put_back", "tracked_files", "sparse_patterns"):
        monkeypatch.setattr(ask_claude, name, getattr(git_ops, name))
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
            '{"type":"system","subtype":"init","tools":["Bash","Read"],"memory_paths":null,'
            '"analytics_disabled":true}',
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


class _Api:
    def __init__(self):
        self.reindexed = []
        self.posted = []

    def trigger_reindex(self, vault_id):
        self.reindexed.append(vault_id)

    def post_answer(self, job_id, text):
        self.posted.append(text)
        return True


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_box_run_end_to_end(tmp_path, monkeypatch, handler):
    ask_claude = handler
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path, {
        "CLAUDE.md": "root\n", "README.md": "readme\n", "vault/a.md": "a\n", "vault/gone.md": "g\n",
        "vault/cases/a/case-a.md": "---\nfocus: true\n---\n", "vault/cases/b/case-b.md": "# b\n",
        "vault/cases/b/b-secret.md": "b's own\n"})
    profile = _profile(worker_vault_path=str(work), isolate_cases=True)
    ask_claude._isolate_cases(profile)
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

    copy = ask_claude._copy_for_box(profile, {})
    assert copy.base == git_ops.head(str(work))
    text, fetched, taken = ask_claude._run_in_box(
        "the prompt", profile, copy, "c-1", "123e4567-e89b-12d3-a456-426614174000", True, "opus")
    api = _Api()
    changes, push_note, note, parked = ask_claude._land_box_run(profile, copy, taken, "the message", None, api)
    assert "vault/cases/b/b-secret.md" not in seen["names"]          # the case it was not shown
    assert "vault/cases/b/case-b.md" in seen["names"]
    assert text == "done in the box"
    assert sorted(c["path"] for c in changes) == ["a.md", "gone.md", "new.md"]   # as the reply lists them
    assert push_note is None and parked is None and api.reindexed == ["research_de"]
    assert _git(bare, "show", "main:vault/a.md") == "a, changed\n"
    assert "vault/gone.md" not in _git(bare, "ls-tree", "-r", "--name-only", "main")
    assert (work / "vault/a.md").read_text() == "a, changed\n" and not (work / "vault/gone.md").exists()
    assert not (work / "BOX-OUTSIDE.md").exists() and not (work / "vault/.obsidian").exists()
    assert not (work / "vault/cases/b/b-secret.md").exists()          # the hidden case stays off the disk
    assert _git(bare, "show", "main:vault/cases/b/b-secret.md") == "b's own\n"
    assert "`BOX-OUTSIDE.md` (outside vault and CLAUDE.md)" in note
    assert "`vault/.obsidian/snippets/box.css` (under .obsidian/)" in note
    assert fetched == [
        {"url": "https://www.gesetze-im-internet.de/bgb/__1.html", "refused": False},
        {"url": "https://example.org", "refused": False},
        {"url": "https://10.0.0.1", "refused": True},
        {"url": "http://plain.example/x", "refused": False},
    ]


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_two_runs_of_one_vault_run_at_once_and_both_land(tmp_path, monkeypatch, handler):
    # Two conversations of one vault, each in a loop of its own (ADR-0095 §7): both in their boxes at
    # once — the clone's lock is held for the sync, the copy and the landing, never for the run — and
    # both runs' work on main, the second put on top of the first.
    ask_claude = handler
    from claude import runner
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = _vault(tmp_path)
    profile = _profile(worker_vault_path=str(work))
    both_inside = threading.Barrier(2, timeout=10)
    edits = {
        "c-1": lambda copy: copy.update({"vault/a.md": b"ONE\ntwo\nthree\n", "vault/first.md": b"1\n"}),
        "c-2": lambda copy: copy.update({"vault/a.md": b"one\ntwo\nTHREE\n", "vault/second.md": b"2\n"}),
    }

    def in_box(prompt, prof, tree, **k):
        both_inside.wait()                    # each run waits for the other inside its box
        return runner.run_claude_in_box(prompt, prof, tree, run_turn=_box_editing(edits[k["conversation_id"]]), **k)
    monkeypatch.setattr(ask_claude, "run_claude_in_box", in_box)
    monkeypatch.setattr(ask_claude, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(ask_claude, "_sync_vault", lambda profile, path: None)
    monkeypatch.setattr(ask_claude, "_build_prompt",
                        lambda text, conv, config, prof, mode, api: ("p", [], "123e4567-e89b-12d3-a456-426614174000",
                                                                     True, None))

    class _Conversations(_Api):
        def get_conversation(self, conversation_id):
            return {"model": "opus", "messages": []}
    config = types.SimpleNamespace(quartz_base_url="", silverbullet_spaces="")
    results, errors = {}, {}

    def run(conv, text):
        try:
            results[conv] = ask_claude.handle_ask_claude(
                {"id": f"job-{conv}", "conversation_id": conv, "payload": {"text": text}},
                _Conversations(), config, profile)
        except Exception as exc:                  # noqa: BLE001 — read back below
            errors[conv] = exc
    runs = [threading.Thread(target=run, args=(c, f"message of {c}")) for c in ("c-1", "c-2")]
    for t in runs:
        t.start()
    for t in runs:
        t.join(30)
    assert errors == {}
    assert _git(bare, "show", "main:vault/a.md") == "ONE\ntwo\nTHREE\n"
    assert {"vault/first.md", "vault/second.md"} <= set(_git(bare, "ls-tree", "-r", "--name-only", "main").split())
    assert sorted(_git(bare, "log", "--format=%s", "main").split("\n")[:2]) == [
        "AI: message of c-1", "AI: message of c-2"]
    notes = [r["response_text"] for r in results.values()]
    assert sum("on top of 1 change(s) made elsewhere" in n for n in notes) == 1


def test_fetched_unread_is_said(handler):
    assert handler._fetched_lines(None, "") == [{"unread": True}]


# --- the read-only mounts: a copy of each mirror goes in beside the vault's ([[obsidianai-box-readonly-mounts]])

def _mirror(tmp_path, files):
    mirror = tmp_path / "ro" / "manamesh-config"
    mirror.mkdir(parents=True)
    _git(mirror, "init", "-q", "-b", "main")
    for rel, data in files.items():
        (mirror / rel).parent.mkdir(parents=True, exist_ok=True)
        (mirror / rel).write_text(data)
    _git(mirror, "add", "-A")
    _git(mirror, "commit", "-qm", "config")
    return mirror


def _mount(path, **kw):
    return dict(dict(git_url="https://g/manamesh.git", local_path=str(path), mount_into="_config"), **kw)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_chat_room_s_box_gets_its_mirrors_as_they_stand(tmp_path, monkeypatch, handler):
    ask_claude = handler
    work, _bare = _vault(tmp_path)
    mirror = _mirror(tmp_path, {"README.md": "the map\n", "app/x/default.nix": "{ }\n",
                                "app/x/secrets.yaml": "ENC[...]\n"})
    profile = _profile(id="infra", worker_vault_path=str(work),
                       read_only_mounts=[_mount(mirror, sparse_exclude=["secrets/", ".sops.yaml", "secrets.yaml"])])
    assert ask_claude._mounts_for_box(profile) == [
        ("vault/_config", mirror, ["/*", "!/secrets/", "!.sops.yaml", "!secrets.yaml"])]
    copy = ask_claude._copy_for_box(profile, {})
    with tarfile.open(fileobj=io.BytesIO(copy.mounts)) as tar:
        names = tar.getnames()
    assert names == ["vault/_config/README.md", "vault/_config/app/x/default.nix"]    # no secrets file
    assert copy.mounts_note is None
    # and the turn hands it to the box after the tree
    seen = {}

    def turn(prompt, tree, **k):
        seen.update(k)
        return _box_editing(lambda files: None)(prompt, tree, **k)
    from claude import runner
    monkeypatch.setattr(ask_claude, "run_claude_in_box",
                        lambda prompt, prof, tree, **k: runner.run_claude_in_box(prompt, prof, tree, run_turn=turn, **k))
    ask_claude._run_in_box("p", profile, copy, "c-1", "123e4567-e89b-12d3-a456-426614174000", True, "opus")
    assert seen["mounts"] == copy.mounts


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_mirror_that_cannot_be_read_leaves_its_mount_empty_and_says_so(tmp_path, handler):
    work, _bare = _vault(tmp_path)
    profile = _profile(id="infra", worker_vault_path=str(work), read_only_mounts=[_mount(tmp_path / "never-cloned")])
    copy = handler._copy_for_box(profile, {})
    with tarfile.open(fileobj=io.BytesIO(copy.mounts)) as tar:
        assert tar.getnames() == []
    assert copy.mounts_note.startswith("⚠️") and "`_config/`" in copy.mounts_note


def test_a_headless_lane_s_box_gets_no_mount(handler):
    # its job hands the transcript in as data (ADR-0095 §2 as amended on 2026-10-25)
    profile = _profile(id="avernus", matrix_presence=False, content_subdir="", box_paths=["vault"],
                       read_only_mounts=[_mount("/data/ro/recordings", mount_into="_recordings")])
    assert handler._mounts_for_box(profile) == []
    assert handler._mounts_for_box(_profile()) == []           # nor a room that reads none


def test_the_worker_hands_in_what_the_launcher_lists(handler):
    """Every shipped profile's mounts where the worker cuts them are where the launcher mounts them —
    the profile list msa2's flake renders (hosts/msa2/obsidianai-box/render_profiles.py) — or the
    launcher refuses the copy and the room's every run with it."""
    rendered = os.environ.get("OBSIDIANAI_BOX_PROFILES")
    if not rendered:
        pytest.skip("msa2's rendered profile list is the gate's to hand in")
    import json
    with open(rendered) as fh:
        listed = json.load(fh)
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML") or _SRC.parent / "config" / "vault-profiles.yaml")
    for p in load_profiles(shipped):
        assert [m[0] for m in handler._mounts_for_box(p)] == listed[p.id]["mounts"], p.id
    assert listed["daily"]["mounts"] == ["vault/_infra"]          # the hourly self-test's chat box carries one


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
        from bot.room_delete import RoomDeleted
        self.gone.append(room_id)
        return RoomDeleted(room_id, "deleted")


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
