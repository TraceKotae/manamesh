"""A source repo, its twin and two other writers — all real git and real git-lfs, on local bare
repositories, with no network.

`world.src` and `world.tw` are ordinary clones that stand for everyone but the worker: obsidianai and
Obsidian on the source, SilverBullet on the twin. They write through git's own filters, so a PDF
they commit is an LFS pointer whose object their push uploads — and a PDF they read back after a
pull is the file itself, fetched from the bare repo the worker pushed it to. That round trip is
the proof that an object crossed, not only its pointer.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import atexit
import importlib.util
import sys
import tempfile

import pytest


def _package_with_the_drawing() -> None:
    """tree.py, the drawing of a vault's tree page, is obsidianai's file. The package the image
    ships carries it (app.nix), and the gate runs this suite against that package. A run from the
    source folder — `PYTHONPATH=src pytest src/tests` — puts the package together the same way,
    out of links, and hands it on to the worker this suite starts as a process of its own."""
    folder = Path(importlib.util.find_spec("sbsync").submodule_search_locations[0])
    if (folder / "tree.py").exists():
        return
    drawing = (Path(__file__).resolve().parents[3] / "obsidianai" / "src" / "worker" / "vault"
               / "tree.py")
    built = Path(tempfile.mkdtemp(prefix="sbsync-package-"))
    atexit.register(shutil.rmtree, built, True)
    (built / "sbsync").mkdir()
    for source in [*folder.glob("*.py"), drawing]:
        (built / "sbsync" / source.name).symlink_to(source)
    sys.path.insert(0, str(built))
    os.environ["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(built), os.environ.get("PYTHONPATH")]))


_package_with_the_drawing()

from sbsync.git import Repo  # noqa: E402
from sbsync.sync import Side, Vault, sync  # noqa: E402

if shutil.which("git") is None or subprocess.run(
        ["git", "lfs", "version"], capture_output=True).returncode != 0:
    # the gate asserts both are there before it runs this suite; a workstation without them
    # must not report green for tests that never ran
    raise RuntimeError("these tests need git and git-lfs on PATH")

ATTRIBUTES = "*.pdf filter=lfs diff=lfs merge=lfs -text\n*.png filter=lfs diff=lfs merge=lfs -text\n"

LFS_FILTER = """[filter "lfs"]
\tclean = git-lfs clean -- %f
\tsmudge = git-lfs smudge -- %f
\tprocess = git-lfs filter-process
\trequired = true
"""
WHO = "[user]\n\tname = {name}\n\temail = {name}@example.org\n[core]\n\tautocrlf = false\n"


class Writer:
    """Someone else with a clone: commits and pushes like any git user."""

    def __init__(self, tmp: Path, name: str, bare: Path, lfs: bool = True):
        self.name, self.bare = name, bare
        self.dir = tmp / f"clone-{name}"
        self.home = tmp / f"home-{name}"
        self.home.mkdir()
        config = self.home / "gitconfig"
        config.write_text(WHO.format(name=name) + (LFS_FILTER if lfs else ""))
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LC_ALL": "C",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(config),
                    "GIT_TERMINAL_PROMPT": "0"}
        self.lfs = lfs

    def git(self, *args: str, cwd: Path | None = None, check: bool = True) -> str:
        proc = subprocess.run(["git", *args], cwd=cwd or self.dir, env=self.env,
                              capture_output=True)
        if check and proc.returncode != 0:
            raise AssertionError(f"{self.name}: git {' '.join(args)} failed:\n"
                                 f"{proc.stdout.decode()}\n{proc.stderr.decode()}")
        return proc.stdout.decode("utf-8", "surrogateescape").strip()

    def clone(self) -> "Writer":
        self.git("clone", "-q", f"file://{self.bare}", str(self.dir), cwd=self.bare.parent)
        if self.lfs:
            self.git("lfs", "install", "--local")        # its pre-push hook uploads
        return self

    def pull(self) -> None:
        if self.git("ls-remote", "origin", "refs/heads/main"):
            self.git("pull", "-q", "--ff-only", "origin", "main")

    def write(self, files: dict[str, bytes | str | None], message: str = "edit",
              push: bool = True) -> str:
        """Write (or, for None, delete) files, commit, push. Returns the commit."""
        self.pull()
        for path, data in files.items():
            target = self.dir / path
            if data is None:
                self.git("rm", "-q", "--", path)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data.encode() if isinstance(data, str) else data)
            self.git("add", "--", path)
        self.git("commit", "-q", "-m", message)
        if push:
            self.git("push", "-q", "origin", "HEAD:refs/heads/main")
        return self.git("rev-parse", "HEAD")

    def read(self, path: str) -> bytes | None:
        """The file as a person with a clone sees it — an LFS file as the file itself."""
        self.pull()
        target = self.dir / path
        return target.read_bytes() if target.is_file() else None


class World:
    def __init__(self, tmp: Path, twin_born: bool = True):
        self.tmp = tmp
        self.source_bare = tmp / "source.git"
        self.twin_bare = tmp / "twin.git"
        for bare in (self.source_bare, self.twin_bare):
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True,
                           capture_output=True)
        self.src = Writer(tmp, "obsidianai", self.source_bare).clone()
        self.src.write({
            ".gitattributes": ATTRIBUTES,
            "CLAUDE.md": "the assistant's rules\n",
            "quartz.config.yaml": "configuration: {}\n",
            "vault/index.md": "# Research\n\nline one\nline two\nline three\n",
            "vault/notes/a.md": "alpha\n",
            "vault/laws/law.pdf": b"%PDF-1.4 the law, first edition\n" + bytes(range(256)),
        }, "seed the vault")
        self.tw = Writer(tmp, "SilverBullet", self.twin_bare).clone()
        if twin_born:
            self.tw.write({".gitattributes": ATTRIBUTES, "CONFIG.md": "space settings\n",
                           "Library/own.md": "a library page\n"}, "the twin's own files")
        (tmp / "worker-home").mkdir()
        self.repo = Repo(str(tmp / "worker.git"), name="silverbullet-sync",
                         email="silverbullet-sync@manamesh.org", home=str(tmp / "worker-home"))
        self.vault = Vault(
            "research-de",
            Side(f"file://{self.source_bare}", "main", "research-de", "vault"),
            Side(f"file://{self.twin_bare}", "main", "SilverBullet", ""))

    def sync(self, trigger: str = "test"):
        return sync(self.repo, self.vault, trigger)

    # the bare repos, as git stores them (an LFS file is its pointer here)

    def _bare(self, bare: Path, *args: str, check: bool = True) -> bytes:
        proc = subprocess.run(["git", "--git-dir", str(bare), *args], capture_output=True,
                              env=self.src.env)
        if check and proc.returncode != 0:
            raise AssertionError(proc.stderr.decode())
        return proc.stdout

    def head(self, bare: Path) -> str | None:
        out = self._bare(bare, "rev-parse", "-q", "--verify", "refs/heads/main", check=False)
        return out.decode().strip() or None

    def files(self, bare: Path, under: str = "") -> dict[str, str]:
        """path -> blob id, below a folder (the folder's own name stripped)."""
        if self.head(bare) is None:
            return {}
        out = self._bare(bare, "ls-tree", "-r", "-z", "refs/heads/main")
        found = {}
        for record in out.split(b"\0"):
            if record:
                meta, path = record.split(b"\t", 1)
                path = path.decode("utf-8", "surrogateescape")
                if path.startswith(under):
                    found[path[len(under):]] = meta.split()[2].decode()
        return found

    def stored(self, bare: Path, path: str) -> bytes | None:
        out = subprocess.run(["git", "--git-dir", str(bare), "cat-file", "blob",
                              f"refs/heads/main:{path}"], capture_output=True)
        return out.stdout if out.returncode == 0 else None

    def log(self, bare: Path, fmt: str = "%an|%s", count: int = 1) -> str:
        return self._bare(bare, "log", f"-{count}", f"--format={fmt}", "refs/heads/main").decode().strip()

    @property
    def vault_files(self) -> dict[str, str]:
        return self.files(self.source_bare, "vault/")

    @property
    def twin_files(self) -> dict[str, str]:
        """The twin's files that are the vault's, without the names it keeps for itself."""
        return {p: o for p, o in self.files(self.twin_bare).items()
                if p.split("/", 1)[0] not in self.vault.twin_only}

    def equal(self) -> bool:
        return self.vault_files == self.twin_files


@pytest.fixture
def world(tmp_path) -> World:
    return World(tmp_path)


@pytest.fixture
def synced(world) -> World:
    """A vault and a twin that have agreed once."""
    record = world.sync()
    assert record.verdict == "synced" and not record.refused, record.dump()
    assert world.equal()
    return world
