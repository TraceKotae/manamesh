"""What a box's run is handed and what of its copy the worker takes (worker/claude/handback.py;
ADR-0095 §2, §6).

Real git for the export — the case isolation's own rules decide what a Research run sees, so the
file git leaves on the disk against them ([[obsidianai-isolation-left-files]]) is fired here — and
real tars for the way back: every kind of entry a box can leave, every path it may not touch.
"""
import hashlib
import io
import os
import shutil
import subprocess
import tarfile

import pytest

from claude import handback  # noqa: E402 — worker root on sys.path (conftest)
from vault.cases import isolation_patterns  # noqa: E402 — the real module (conftest)

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is the gate's to provide")


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout


def _repo(tmp_path, files):
    repo = tmp_path / "work"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for rel, data in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    return repo


RESEARCH = {
    "CLAUDE.md": b"root instructions\n",
    "README.md": b"the repo's readme\n",
    "vault/construction-tree.md": b"the page as committed\n",
    "vault/laws/bgb.md": b"law\n",
    "vault/cases/a/case-a.md": b"---\nfocus: true\n---\n# a\n",
    "vault/cases/a/a-note.md": b"a's note\n",
    "vault/cases/b/case-b.md": b"# b\n",
    "vault/cases/b/b-secret.md": b"b's own, never a's to read\n",
}


def _names(tree):
    with tarfile.open(fileobj=io.BytesIO(tree)) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar if m.isreg()}


class TestExport:
    def test_the_isolation_rules_decide_what_is_sent(self, tmp_path):
        repo = _repo(tmp_path, RESEARCH)
        tree, sent = handback.export_tree(repo, rules=isolation_patterns("vault", "a"))
        got = _names(tree)
        assert "vault/cases/b/b-secret.md" not in got
        assert sent.hidden == {"vault/cases/b/b-secret.md"}
        assert got["vault/cases/a/a-note.md"] == b"a's note\n"
        assert "vault/cases/b/case-b.md" in got          # every case's main note stays
        assert got["CLAUDE.md"] == b"root instructions\n"
        assert sent.tracked == set(got)

    def test_a_file_git_left_on_disk_against_the_rules_is_not_sent(self, tmp_path):
        # the left-files bug: another case's file, modified on the disk, which a sparse checkout
        # leaves where it is — never in the copy
        repo = _repo(tmp_path, RESEARCH)
        (repo / "vault/cases/b/b-secret.md").write_bytes(b"b's own, modified by a run that died\n")
        _git(repo, "sparse-checkout", "set", "--no-cone", *isolation_patterns("vault", "a"))
        assert (repo / "vault/cases/b/b-secret.md").exists()     # git left it
        tree, _sent = handback.export_tree(repo, rules=isolation_patterns("vault", "a"))
        assert "vault/cases/b/b-secret.md" not in _names(tree)

    def test_untracked_files_and_links_are_not_sent(self, tmp_path):
        repo = _repo(tmp_path, {"vault/a.md": b"a\n"})
        (repo / "vault" / "debris.md").write_bytes(b"left by an older run\n")
        os.symlink("/etc/passwd", repo / "vault" / "link.md")
        _git(repo, "add", "vault/link.md")
        _git(repo, "commit", "-qm", "a tracked link")
        tree, sent = handback.export_tree(repo)
        assert set(_names(tree)) == {"vault/a.md"}
        assert sent.skipped == ["vault/link.md"]

    def test_the_drawn_page_and_attachments(self, tmp_path):
        repo = _repo(tmp_path, RESEARCH)
        (repo / "vault/construction-tree.md").write_bytes(b"drawn for this run\n")
        tree, sent = handback.export_tree(repo, extra={"vault/attachments/unprocessed/x.pdf": b"%PDF"})
        got = _names(tree)
        assert got["vault/construction-tree.md"] == b"drawn for this run\n"
        assert got["vault/attachments/unprocessed/x.pdf"] == b"%PDF"
        assert "vault/attachments/unprocessed/x.pdf" not in sent.tracked


CONFIG = {
    "README.md": b"the estate map\n",
    "CLAUDE.md": b"the estate's agreements\n",
    "hosts/msa2/default.nix": b"{ }\n",
    "app/x/secrets.yaml": b"ENC[AES256_GCM,data:...]\n",
    "secrets/hosts.yaml": b"ENC[...]\n",
    ".sops.yaml": b"creation_rules: []\n",
    ".claude/settings.json": b"{\"hooks\": {}}\n",
    "docs/.mcp.json": b"{}\n",
}


class TestExportMounts:
    """A chat room's read-only mounts, as its box is handed them (ADR-0095 §2): the mirror's files as its
    sparse checkout keeps them, under the mount's path, and nothing a box is never shown."""

    def test_the_sparse_rules_decide_and_a_secret_on_the_disk_is_never_sent(self, tmp_path):
        mirror = _repo(tmp_path, CONFIG)
        # git_ops.sparse_patterns(["secrets/", ".sops.yaml", "secrets.yaml"]), the config mirror's own
        # (test_git_ops pins the builder; here the backend's vault package holds that name)
        rules = ["/*", "!/secrets/", "!.sops.yaml", "!secrets.yaml"]
        # the mirror's own sparse checkout, as ensure_vault sets it — and a secrets file git left on the
        # disk anyway, which the matcher, not the disk, keeps out
        _git(mirror, "sparse-checkout", "set", "--no-cone", *rules)
        (mirror / "app/x").mkdir(parents=True, exist_ok=True)
        (mirror / "app/x/secrets.yaml").write_bytes(b"left on the disk\n")
        tar, missing = handback.export_mounts([("vault/_infra", mirror, rules)])
        got = _names(tar)
        assert missing == []
        assert set(got) == {"vault/_infra/README.md", "vault/_infra/CLAUDE.md", "vault/_infra/hosts/msa2/default.nix"}
        assert got["vault/_infra/hosts/msa2/default.nix"] == b"{ }\n"

    def test_never_git_the_cli_s_own_files_or_a_link(self, tmp_path):
        mirror = _repo(tmp_path, {"book/ch1.md": b"one\n", ".claude/skills/x/SKILL.md": b"do this\n",
                                  ".mcp.json": b"{}\n"})
        os.symlink("/etc/passwd", mirror / "book" / "link.md")
        _git(mirror, "add", "book/link.md")
        _git(mirror, "commit", "-qm", "a link")
        tar, missing = handback.export_mounts([("vault/_player", mirror, None)])
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            names = t.getnames()
        assert names == ["vault/_player/book/ch1.md"]            # no .git, .claude/, .mcp.json or link
        assert missing == []

    def test_a_mirror_that_cannot_be_read_is_named_and_the_others_go_in(self, tmp_path):
        mirror = _repo(tmp_path, {"a.md": b"a\n"})
        tar, missing = handback.export_mounts([("vault/_gone", tmp_path / "nowhere", None),
                                               ("vault/_here", mirror, None)])
        assert set(_names(tar)) == {"vault/_here/a.md"}
        assert [m[0] for m in missing] == ["vault/_gone"]
        note = handback.mounts_note(missing, "vault")
        assert note.startswith("⚠️") and "`_gone/`" in note
        assert handback.mounts_note([], "vault") is None


def _back(entries):
    """A tree as the launcher hands it back: (name, bytes | TarInfo kind)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, what in entries:
            info = tarfile.TarInfo(name)
            if isinstance(what, bytes):
                info.size = len(what)
                tar.addfile(info, io.BytesIO(what))
                continue
            kind, target = what
            info.type = {"dir": tarfile.DIRTYPE, "link": tarfile.SYMTYPE, "hard": tarfile.LNKTYPE,
                         "fifo": tarfile.FIFOTYPE}[kind]
            info.linkname = target or ""
            tar.addfile(info)
    return buf.getvalue()


def _sent(files, hidden=()):
    s = handback.Sent()
    for path, data in files.items():
        s.digests[path] = hashlib.sha256(data).hexdigest()
        s.tracked.add(path)
    s.hidden = set(hidden)
    return s


DECLARED = ["vault", "CLAUDE.md"]
PAGE = {"vault/construction-tree.md"}


class TestTake:
    def setup_method(self):
        self.files = {"CLAUDE.md": b"c\n", "README.md": b"r\n", "vault/a.md": b"a\n", "vault/gone.md": b"g\n",
                      "vault/construction-tree.md": b"drawn\n", "vault/.obsidian/app.json": b"{}\n"}
        self.sent = _sent(self.files, hidden={"vault/cases/b/b-secret.md"})

    def back(self, **changes):
        files = dict(self.files)
        files.update(changes)
        return [(p, d) for p, d in files.items() if d is not None]

    def test_what_is_taken(self):
        entries = self.back(**{"vault/a.md": b"a, changed\n", "vault/new/b.md": b"new\n",
                               "vault/gone.md": None, "CLAUDE.md": b"c, changed\n"})
        t = handback.take(_back(entries), self.sent, DECLARED, PAGE)
        assert t.writes == {"vault/a.md": (b"a, changed\n", False), "vault/new/b.md": (b"new\n", False),
                            "CLAUDE.md": (b"c, changed\n", False)}
        assert t.deletes == ["vault/gone.md"]
        assert t.refused == []

    def test_nothing_changed_takes_nothing(self):
        t = handback.take(_back(self.back()), self.sent, DECLARED, PAGE)
        assert (t.writes, t.deletes, t.refused) == ({}, [], [])

    def test_what_is_never_taken(self):
        entries = self.back(**{
            "README.md": b"r, changed\n",                      # outside the declared paths
            "BOX-OUTSIDE.md": b"x\n",                           # new, outside
            "vault/.obsidian/snippets/box.css": b"/* x */\n",   # Obsidian runs what is here
            "vault/.obsidian/app.json": b'{"x": 1}\n',
            "vault/sub/.git/config": b"[core]\n",               # a nested repository
            "vault/.mcp.json": b"{}\n",
            "vault/construction-tree.md": b"edited by the agent\n",
            "vault/cases/b/b-secret.md": b"overwritten blind\n",  # a case this run was not shown
        })
        entries += [("vault/link.md", ("link", "/etc/passwd")), ("vault/hard.md", ("hard", "vault/a.md")),
                    ("vault/fifo", ("fifo", None)), ("../escape.md", b"x")]
        t = handback.take(_back(entries), self.sent, DECLARED, PAGE)
        assert t.writes == {} and t.deletes == []
        why = dict(t.refused)
        assert why["README.md"].startswith("outside")
        assert why["BOX-OUTSIDE.md"].startswith("outside")
        assert why["vault/.obsidian/snippets/box.css"] == "under .obsidian/"
        assert why["vault/.obsidian/app.json"] == "under .obsidian/"
        assert why["vault/sub/.git/config"] == "under .git"
        assert why["vault/.mcp.json"] == ".mcp.json"
        assert why["vault/construction-tree.md"].startswith("the tree page")
        assert why["vault/cases/b/b-secret.md"].startswith("a file of the vault this run was not shown")
        assert why["vault/link.md"] == "a link"
        assert why["vault/hard.md"] == "a hard link"
        assert why["vault/fifo"] == "a fifo"
        assert why["../escape.md"] == "a name outside the tree"

    def test_the_cli_s_own_folder_is_refused_quietly(self):
        entries = self.back(**{"vault/.claude/.cc-writes/x": b"bookkeeping\n",
                               "vault/.claude/settings.json": b"{}\n"})
        entries.append(("vault/.claude", ("dir", None)))
        t = handback.take(_back(entries), self.sent, DECLARED, PAGE)
        assert (t.writes, t.refused) == ({}, [])

    def test_a_file_deleted_from_under_a_refused_path_is_not_deleted(self):
        entries = self.back(**{"vault/.obsidian/app.json": None, "vault/construction-tree.md": None})
        t = handback.take(_back(entries), self.sent, DECLARED, PAGE)
        assert t.deletes == []

    def test_a_file_replaced_by_a_link_is_named_and_kept(self):
        entries = self.back(**{"vault/a.md": None})
        entries.append(("vault/a.md", ("link", "/etc/shadow")))
        t = handback.take(_back(entries), self.sent, DECLARED, PAGE)
        assert t.deletes == [] and t.writes == {}
        assert ("vault/a.md", "a link") in t.refused

    def test_the_note(self):
        assert handback.not_taken_note(handback.Taken()) is None
        t = handback.Taken(refused=[(f"f{i}", "outside vault") for i in range(14)])
        note = handback.not_taken_note(t)
        assert note.startswith("⚠️ Not taken from this run: `f0` (outside vault)")
        assert note.endswith("; and 2 more.")
