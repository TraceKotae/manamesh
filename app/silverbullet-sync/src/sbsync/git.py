"""git, as the worker uses it: plumbing on a bare repository, never a checkout.

Every command runs with a configuration of its own, handed over in the environment
(GIT_CONFIG_COUNT), with the system's and the user's files switched off — so the box, the gate's
sandbox and a workstation run the same git, and nothing a clone or a home directory holds can change
what a command does. Paths are read with `-z` everywhere: git quotes a name with a non-ASCII byte in
its plain listings, and a quoted name is not the name on disk.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from typing import Iterable, NamedTuple

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
EMPTY_BLOB = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"

REGULAR = ("100644", "100755")

# A command that talks to a remote can take as long as the link does; one that does not is local
# plumbing, and a minute of it is a hang.
LOCAL_TIMEOUT = 60
NET_TIMEOUT = 300
LFS_TIMEOUT = 900
# A connection that is there and carries nothing is given up by git itself after this long, where
# the bound above would wait out its five minutes. That is what a pass meets in the pod's first
# minute: its connection to GitLab is made from the pod's bridge address, through msa2, and when
# the sidecar's own mesh interface takes the route the connection stays established and nobody
# answers it (measured 2026-10-04: ESTAB, retransmitting, from 172.16.16.2 to GitLab's mesh
# address). git-lfs has the same rule of its own (lfs.activitytimeout, 30 s).
STALL_SECONDS = 60


class Entry(NamedTuple):
    """One file of a tree. Two entries are the same file when mode and object are the same."""
    mode: str
    oid: str


class GitError(Exception):
    """A git command that did not end the way its caller could use. str() is safe to log."""

    def __init__(self, argv: list[str], returncode: int, stdout: bytes, stderr: bytes):
        self.argv = argv
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        tail = stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        super().__init__(f"git {argv[0] if argv else ''} exited {returncode}: {' | '.join(tail)}")


class PushRejected(Exception):
    """The remote branch moved since the fetch: the push was refused as not a fast-forward."""


class PushRefused(Exception):
    """The remote itself said no — a hook, a protected branch. Running again will not help."""


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", "surrogateescape")


def _raw(text: str) -> bytes:
    return text.encode("utf-8", "surrogateescape")


class Repo:
    """A bare repository and the environment every git command in it runs with."""

    def __init__(self, path: str, *, name: str, email: str, home: str,
                 credential: dict | None = None):
        self.path = path
        self.email = email
        # called after every command: the service's sign that a long pass is still moving
        self.on_step = None
        config = [
            ("user.name", name),
            ("user.email", email),
            # nothing is ever unreachable here by accident: the base and the two heads are refs,
            # and a pruned object would be a lost side of a merge
            ("gc.auto", "0"),
            ("core.logAllRefUpdates", "false"),
            # a note keeps the line ends it has: blobs cross as they are
            ("core.autocrlf", "false"),
            ("advice.detachedHead", "false"),
            # curl's low-speed rule: under one byte a second for STALL_SECONDS ends the transfer
            ("http.lowSpeedLimit", "1"),
            ("http.lowSpeedTime", str(STALL_SECONDS)),
        ]
        if credential and credential.get("token_env"):
            # The token stays in the worker's environment. git asks this helper, which answers
            # from there, and git-lfs asks git — so no URL, no command line and no file in the
            # repository ever holds it. Scoped to the one origin it is for.
            helper = ('!f() { test "$1" = get || exit 0; echo "username=%s"; '
                      'echo "password=${%s}"; }; f') % (
                          credential.get("username", "oauth2"), credential["token_env"])
            config.append((f"credential.{credential['origin']}.helper", helper))
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": home,
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email,
            "GIT_CONFIG_COUNT": str(len(config)),
        }
        for i, (key, value) in enumerate(config):
            env[f"GIT_CONFIG_KEY_{i}"] = key
            env[f"GIT_CONFIG_VALUE_{i}"] = value
        for passthrough in ("SSL_CERT_FILE", "GIT_SSL_CAINFO", "TMPDIR"):
            if passthrough in os.environ:
                env[passthrough] = os.environ[passthrough]
        if credential and credential.get("token_env") in os.environ:
            env[credential["token_env"]] = os.environ[credential["token_env"]]
        self.env = env

    # ---- running ---------------------------------------------------------------------------

    def run(self, *args: str, input: bytes | None = None, timeout: int = LOCAL_TIMEOUT,
            ok: tuple[int, ...] = (0,), env: dict | None = None) -> subprocess.CompletedProcess:
        argv = ["git", "-C", self.path, *args]
        try:
            proc = subprocess.run(argv, input=input, capture_output=True, timeout=timeout,
                                  env={**self.env, **(env or {})})
        except subprocess.TimeoutExpired as e:
            raise GitError(list(args), -1, e.stdout or b"",
                           f"timed out after {timeout}s".encode()) from None
        finally:
            if self.on_step:
                self.on_step()
        if proc.returncode not in ok:
            raise GitError(list(args), proc.returncode, proc.stdout, proc.stderr)
        return proc

    def out(self, *args: str, **kw) -> str:
        return _text(self.run(*args, **kw).stdout).strip()

    # ---- the repository itself -------------------------------------------------------------

    def init(self) -> None:
        if not os.path.isdir(os.path.join(self.path, "objects")):
            os.makedirs(self.path, exist_ok=True)
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.path],
                           check=True, capture_output=True, env=self.env)
        # the two objects every merge may name, whether or not anything was ever fetched
        self.run("mktree", input=b"")
        self.run("hash-object", "-w", "--stdin", input=b"")

    def set_remote(self, name: str, url: str) -> None:
        if self.run("remote", "get-url", name, ok=(0, 2)).returncode == 0:
            self.run("remote", "set-url", name, url)
        else:
            self.run("remote", "add", name, url)

    # ---- objects ---------------------------------------------------------------------------

    def resolve(self, rev: str) -> str | None:
        proc = self.run("rev-parse", "--verify", "-q", rev, ok=(0, 1))
        return _text(proc.stdout).strip() or None if proc.returncode == 0 else None

    def flat(self, tree: str | None) -> tuple[dict[str, Entry], dict[str, int]]:
        """Every file below a tree, by its path, and the size of every blob among them."""
        entries: dict[str, Entry] = {}
        sizes: dict[str, int] = {}
        if not tree or tree == EMPTY_TREE:
            return entries, sizes
        for record in self.run("ls-tree", "-r", "-z", "-l", tree).stdout.split(b"\0"):
            if not record:
                continue
            meta, path = record.split(b"\t", 1)
            mode, _kind, oid, size = _text(meta).split()
            entries[_text(path)] = Entry(mode, oid)
            if size != "-":
                sizes[oid] = int(size)
        return entries, sizes

    def blob(self, oid: str, limit: int | None = None) -> bytes:
        data = self.run("cat-file", "blob", oid).stdout
        return data if limit is None else data[:limit]

    def blobs(self, oids: Iterable[str]) -> dict[str, bytes]:
        """Many blobs in one command — a vault's notes, read for its tree page."""
        oids = sorted(set(oids))
        if not oids:
            return {}
        out = self.run("cat-file", "--batch", input="".join(o + "\n" for o in oids).encode()).stdout
        found: dict[str, bytes] = {}
        at = 0
        for oid in oids:
            end = out.find(b"\n", at)
            head = out[at:end].split() if end >= 0 else []
            if len(head) != 3 or head[1] != b"blob":
                # `<oid> missing`, or another kind of object: never read as an empty note
                raise GitError(["cat-file", "--batch"], 0, b"",
                               f"{oid} is not a blob git could hand over".encode())
            size = int(head[2])
            found[oid] = out[end + 1:end + 1 + size]
            at = end + 1 + size + 1
        return found

    def blob_size(self, oid: str) -> int:
        return int(self.out("cat-file", "-s", oid))

    def write_blob(self, data: bytes) -> str:
        return self.out("hash-object", "-w", "--stdin", input=data)

    def write_tree(self, entries: dict[str, Entry]) -> str:
        """The tree that holds exactly these files. Built in an index of its own, so nothing is
        ever checked out and two trees can be built without knowing of each other."""
        if not entries:
            return EMPTY_TREE
        fd, index = tempfile.mkstemp(prefix="sbsync-index-", dir=self.path)
        os.close(fd)
        os.unlink(index)                # git wants to create it
        env = {"GIT_INDEX_FILE": index}
        try:
            self.run("read-tree", "--empty", env=env)
            feed = b"".join(_raw(f"{e.mode} {e.oid}\t{path}") + b"\0"
                            for path, e in sorted(entries.items()))
            self.run("update-index", "-z", "--index-info", input=feed, env=env)
            tree = self.out("write-tree", env=env)
        finally:
            for leftover in (index, index + ".lock"):
                try:
                    os.unlink(leftover)
                except FileNotFoundError:
                    pass
        # Read back: git's index replaces a file by a folder of its name and passes over a name it
        # will not hold, both with exit 0. A tree that is not the one asked for must never be
        # recorded as what a side holds.
        built, _ = self.flat(tree)
        if built != entries:
            odd = sorted(set(entries) ^ set(built))[:5] or sorted(
                p for p in entries if built.get(p) != entries[p])[:5]
            raise GitError(["write-tree"], 0, b"", (
                "the tree git built is not the tree it was given; first differences: "
                + ", ".join(odd)).encode())
        return tree

    def ls_tree(self, tree: str) -> list[tuple[str, str, str, bytes]]:
        """One level of a tree: (mode, type, object, name)."""
        out = []
        for record in self.run("ls-tree", "-z", tree).stdout.split(b"\0"):
            if record:
                meta, name = record.split(b"\t", 1)
                mode, kind, oid = _text(meta).split()
                out.append((mode, kind, oid, name))
        return out

    def replace_subtree(self, root: str, folder: str, new_tree: str) -> str:
        """`root` with the folder at `folder` replaced by `new_tree`, and everything beside it
        left as the objects it is — never re-read, so a name git's index would refuse stays."""
        if not folder:
            return new_tree
        head, _, rest = folder.partition("/")
        entries = self.ls_tree(root)
        inner = next((oid for mode, kind, oid, name in entries
                      if name == _raw(head) and kind == "tree"), None)
        if rest:
            new_tree = self.replace_subtree(inner or EMPTY_TREE, rest, new_tree)
        kept = [e for e in entries if e[3] != _raw(head)]
        if new_tree != EMPTY_TREE:
            kept.append(("040000", "tree", new_tree, _raw(head)))
        feed = b"".join(f"{mode} {kind} {oid}\t".encode() + name + b"\0"
                        for mode, kind, oid, name in kept)
        return self.out("mktree", "-z", input=feed)

    def commit(self, tree: str, parents: Iterable[str], message: str) -> str:
        args = ["commit-tree", tree]
        for parent in parents:
            args += ["-p", parent]
        return self.out(*args, input=_raw(message))

    def commit_tree_of(self, commit: str) -> str:
        return self.out("rev-parse", "--verify", f"{commit}^{{tree}}")

    def message(self, commit: str) -> str:
        return _text(self.run("log", "-1", "--format=%B", commit).stdout)

    def is_ancestor(self, older: str, newer: str) -> bool:
        return self.run("merge-base", "--is-ancestor", older, newer, ok=(0, 1)).returncode == 0

    def has_object(self, oid: str) -> bool:
        return self.run("cat-file", "-e", oid, ok=(0, 1, 128)).returncode == 0

    def merge_file(self, ours: str, base: str, theirs: str,
                   labels: tuple[str, str, str]) -> tuple[str | None, int]:
        """Three blobs merged line by line, the result written as a blob.

        Returns (blob, conflicts). conflicts is 0 for a clean merge and the number of marked
        places otherwise; blob is None when git will not merge the contents at all — a binary
        file — which is a different answer from a conflict."""
        proc = self.run("merge-file", "--object-id",
                        "-L", labels[0], "-L", labels[1], "-L", labels[2],
                        ours, base, theirs, ok=tuple(range(0, 256)))
        oid = _text(proc.stdout).strip()
        if proc.returncode >= 128 or not oid:
            return None, -1
        return oid, proc.returncode

    def lfs_routed(self, tree: str, paths: list[str]) -> dict[str, bool]:
        """Which of these paths that tree's own .gitattributes hands to Git LFS."""
        if not paths:
            return {}
        feed = b"".join(_raw(p) + b"\0" for p in paths)
        fields = self.run("check-attr", f"--source={tree}", "-z", "--stdin", "filter",
                          input=feed).stdout.split(b"\0")
        routed: dict[str, bool] = {}
        for i in range(0, len(fields) - 2, 3):
            routed[_text(fields[i])] = fields[i + 2] == b"lfs"
        return routed

    # ---- remotes ---------------------------------------------------------------------------

    def remote_head(self, remote: str, branch: str) -> str | None:
        """The remote branch's commit, or None when the remote has no such branch yet. Raises
        when the remote did not answer: 'no branch' and 'no answer' are different facts."""
        proc = self.run("ls-remote", "--exit-code", remote, f"refs/heads/{branch}",
                        timeout=NET_TIMEOUT, ok=(0, 2))
        if proc.returncode == 2:
            return None
        return _text(proc.stdout).split()[0]

    def fetch(self, remote: str, branch: str, ref: str) -> str | None:
        head = self.remote_head(remote, branch)
        if head is None:
            return None
        self.run("fetch", "--no-tags", remote, f"+refs/heads/{branch}:{ref}", timeout=NET_TIMEOUT)
        return self.resolve(ref)

    def push(self, remote: str, commit: str, branch: str) -> None:
        proc = self.run("push", "--porcelain", remote, f"{commit}:refs/heads/{branch}",
                        timeout=NET_TIMEOUT, ok=tuple(range(0, 256)))
        if proc.returncode == 0:
            return
        said = _text(proc.stdout) + _text(proc.stderr)
        # git's own two words for a push that reached the remote and was turned down
        if "[remote rejected]" in said:
            raise PushRefused(_remote_words(said))
        if "[rejected]" in said:
            raise PushRejected(said.strip().splitlines()[-1] if said.strip() else "rejected")
        raise GitError(["push", remote], proc.returncode, proc.stdout, proc.stderr)

    # ---- Git LFS ---------------------------------------------------------------------------

    def lfs_object_path(self, oid: str) -> str:
        return os.path.join(self.path, "lfs", "objects", oid[0:2], oid[2:4], oid)

    def lfs_have(self, oid: str, size: int) -> bool:
        try:
            return os.path.getsize(self.lfs_object_path(oid)) == size
        except OSError:
            return False

    def lfs_fetch(self, remote: str, ref: str) -> None:
        self.run("lfs", "fetch", remote, ref, timeout=LFS_TIMEOUT)

    def lfs_push(self, remote: str, oids: list[str]) -> dict[str, str]:
        """Upload these objects. Returns the ones the remote did not take, each with why — all at
        once first, and one by one only when that fails, so one bad object is named and the
        others still arrive."""
        oids = sorted(set(oids))
        if not oids:
            return {}
        try:
            self.run("lfs", "push", "--object-id", remote, *oids, timeout=LFS_TIMEOUT)
            return {}
        except GitError:
            pass
        failed: dict[str, str] = {}
        for oid in oids:
            try:
                self.run("lfs", "push", "--object-id", remote, oid, timeout=LFS_TIMEOUT)
            except GitError as e:
                failed[oid] = str(e)
        return failed


def _remote_words(said: str) -> str:
    """What the remote said for itself: its `remote:` lines, else git's last line."""
    lines = [ln.split("remote:", 1)[1].strip() for ln in said.splitlines() if "remote:" in ln]
    lines = [ln for ln in lines if ln]
    if lines:
        return " ".join(lines)[:300]
    return (said.strip().splitlines() or ["refused"])[-1][:300]
