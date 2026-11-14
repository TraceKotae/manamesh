"""One pass: a vault's folder in its repo and its SilverBullet twin, made equal.

The source repo keeps the vault in a folder (`vault/`) beside files of its own; the twin's root IS
the vault, plus a few names the twin keeps for itself. A pass fetches both, compares every file
three ways — the source's, the twin's, and the one both last agreed on — and writes at most one
commit to each side. It works on git objects in the worker's own bare repository: no checkout, no
filter, no file anyone is typing in.

The rules, each of them Daniel's call (ADR-0092):

  * a file changed on one side goes to the other; changed on both, its lines are merged;
  * lines that clash become markers in the TWIN's copy, where SilverBullet shows them. The source
    never receives a marker line: it keeps its own version until the twin's copy has none left,
    and the file is HELD until then;
  * a file that cannot be merged by lines — a PDF, an image, an LFS pointer, a text too large to
    read — keeps the twin's version under its name and gets the source's beside it as
    `<name>.conflicted-<8 hex>.<ext>`, on both sides;
  * an edit beats a delete;
  * a file that cannot cross is REFUSED alone — the rest of the pass goes on, and the record names
    it. Nothing is dropped quietly: a case the worker has no rule for is a refusal;
  * code reaches a twin from SilverBullet alone. SilverBullet runs what content.py calls code — a
    `space-lua` or `space-style` block, an inline `${…}`, a plug — in the browser of whoever
    opens the space, so a file bound for the twin that carries code the twin's own files do not
    already hold is refused like any file that cannot cross (decision 5, as amended 2026-10-11).
    A mark that makes SilverBullet fetch an address — a `share` header, a library, repository or
    template-command tag, a `uri:` link — is asked the same way (amended 2026-11-14). What goes to
    the source is never asked;
  * a vault that names a TREE PAGE has it drawn in the same pass (decision 12): from the notes as
    the source will hold them when the pass is done, the same page for both sides, in the one
    commit each side gets. The page is the worker's own — never merged, never held, and whatever
    either side wrote on it is replaced. The drawing is tree.py, the file obsidianai draws with.

What the worker remembers is one ref in its repository, `refs/sync/state`: a commit whose tree is the
agreed tree and whose message lists the held files. Losing it costs a repeated conflict or a deleted
file coming back — never an edit — because without it every difference reads as both sides having
changed, and a file one side lacks reads as new on the other.
"""
from __future__ import annotations

import datetime
import json
from dataclasses import dataclass, field

from . import content, tree
from .git import EMPTY_BLOB, REGULAR, Entry, GitError, PushRefused, PushRejected, Repo

STATE_REF = "refs/sync/state"
SRC_REF = "refs/sync/source"
TWIN_REF = "refs/sync/twin"
STATE_SCHEMA = "silverbullet-sync/state/v1"

# A push that loses a race is answered by running the pass again from the fetch. Three times, then
# the pass gives up until the next push or the next hourly look wakes it.
MAX_ATTEMPTS = 3
# Refusing one file can uncover the next (a folder where a file was): bounded, and past the bound
# the whole pass is refused rather than half-applied.
MAX_GUARD_ROUNDS = 8
LISTED_MAX = 20


@dataclass
class Side:
    url: str
    branch: str = "main"
    label: str = ""
    subdir: str = ""


@dataclass
class Vault:
    name: str
    source: Side
    twin: Side
    # top-level names in the twin that are the twin's own (SilverBullet's libraries and settings,
    # its .gitattributes): never sent to the source, and a source file under one cannot cross
    twin_only: list[str] = field(default_factory=lambda: ["Library", "CONFIG.md", ".gitattributes"])
    # paths below the vault that stay where they are, on either side
    source_only: list[str] = field(default_factory=list)
    # the vault's construction tree, a note the worker draws from the others after every change
    # (tree.py); empty: this vault has none, and the name is a file like any other
    tree: str = ""


@dataclass
class Hold:
    """A file whose lines clashed: the twin carries the markers, the source keeps its own."""
    src: Entry | None       # the source's version the markers were written against
    marker: str             # the blob with the markers
    delivered: bool         # whether THAT blob reached the twin — not whether the twin has markers
    since: str

    def dump(self) -> dict:
        return {"src": list(self.src) if self.src else None, "marker": self.marker,
                "delivered": self.delivered, "since": self.since}

    @staticmethod
    def load(raw: dict) -> "Hold":
        return Hold(Entry(*raw["src"]) if raw.get("src") else None, raw["marker"],
                    bool(raw.get("delivered")), raw.get("since", ""))


@dataclass
class State:
    base: dict[str, Entry] = field(default_factory=dict)
    src_head: str | None = None
    twin_head: str | None = None
    holds: dict[str, Hold] = field(default_factory=dict)
    commit: str | None = None


@dataclass
class Record:
    """What one pass did. Written to the vault's record file, one line a pass."""
    vault: str
    trigger: str
    started: str
    ended: str = ""
    verdict: str = "idle"            # idle | synced | refused | failed | deferred
    reason: str = ""                 # why, when the pass as a whole was refused, failed or deferred
    attempts: int = 0
    src_before: str | None = None
    src_after: str | None = None
    twin_before: str | None = None
    twin_after: str | None = None
    to_source: list[str] = field(default_factory=list)
    to_twin: list[str] = field(default_factory=list)
    held: dict[str, str] = field(default_factory=dict)       # path -> since
    refused: dict[str, str] = field(default_factory=dict)    # path -> why
    notes: list[str] = field(default_factory=list)
    seen: dict = field(default_factory=dict)                 # who wrote each side since last pass
    tree_fault: str = ""             # why the tree page was not drawn; empty: it was, or there is none

    def dump(self) -> dict:
        return dict(self.__dict__)

    @property
    def clean(self) -> bool:
        """Nothing for a person to look at: the pass ran to its end, refused no file and drew
        the tree page it had to draw."""
        return self.verdict in ("idle", "synced") and not self.refused and not self.tree_fault


class VaultRefused(Exception):
    """The pass as a whole must not run. str() is the record's reason."""


class StateUnreadable(Exception):
    """refs/sync/state is there and cannot be read."""


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- state ----------------------------------------------------------------------------------------

def load_state(repo: Repo) -> State:
    commit = repo.resolve(STATE_REF)
    if not commit:
        return State()
    try:
        raw = json.loads(repo.message(commit))
        if raw.get("schema") != STATE_SCHEMA:
            raise ValueError(f"schema {raw.get('schema')!r}")
        base, _ = repo.flat(repo.commit_tree_of(commit))
        return State(base, raw.get("src"), raw.get("twin"),
                     {p: Hold.load(h) for p, h in (raw.get("holds") or {}).items()}, commit)
    except (ValueError, KeyError, TypeError, GitError) as e:
        # Not read as "no state": a state that is there and unreadable is a fault to look at,
        # and running as if it were the first pass would bring deleted files back unasked.
        raise StateUnreadable(str(e)) from None


def save_state(repo: Repo, state: State) -> None:
    message = json.dumps({"schema": STATE_SCHEMA, "src": state.src_head, "twin": state.twin_head,
                          "holds": {p: h.dump() for p, h in sorted(state.holds.items())}},
                         sort_keys=True, indent=1)
    tree = repo.write_tree(state.base)
    if state.commit and repo.commit_tree_of(state.commit) == tree \
            and repo.message(state.commit).strip() == message:
        return
    state.commit = repo.commit(tree, [state.commit] if state.commit else [], message + "\n")
    repo.run("update-ref", STATE_REF, state.commit)


# ---- the pass -------------------------------------------------------------------------------------

def heads(repo: Repo, vault: Vault) -> tuple[str | None, str | None]:
    """Where both sides stand right now, asked without fetching anything: (source, twin). Raises
    GitError when a side does not answer — not knowing is not the same as nothing having moved."""
    repo.init()
    repo.set_remote("source", vault.source.url)
    repo.set_remote("twin", vault.twin.url)
    return (repo.remote_head("source", vault.source.branch),
            repo.remote_head("twin", vault.twin.branch))


def sync(repo: Repo, vault: Vault, trigger: str = "poke") -> Record:
    """Run a pass to its end and say what it did. Never raises: a failure is a verdict."""
    record = Record(vault.name, trigger, now_iso())
    # what the first attempt found, for the attempts after it: the commits each side was last
    # synced at, so a commit message still names the work it carries after a push lost a race
    since: dict[str, str | None] = {}
    try:
        repo.init()
        repo.set_remote("source", vault.source.url)
        repo.set_remote("twin", vault.twin.url)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            record.attempts = attempt
            try:
                _Pass(repo, vault, record, since).run()
                break
            except PushRejected as e:
                # someone pushed between this pass's fetch and its push: start over at the fetch
                record.notes.append(f"attempt {attempt}: a push lost a race ({e})")
                if attempt == MAX_ATTEMPTS:
                    record.verdict = "deferred"
                    record.reason = f"a side kept moving through {MAX_ATTEMPTS} attempts"
    except VaultRefused as e:
        record.verdict, record.reason = "refused", str(e)
    except PushRefused as e:
        record.verdict, record.reason = "failed", f"the remote refused the push: {e}"
    except StateUnreadable as e:
        record.verdict, record.reason = "failed", f"the worker's own state cannot be read: {e}"
    except GitError as e:
        record.verdict, record.reason = "failed", str(e)
    except Exception as e:                                   # a fault of the worker's own
        record.verdict, record.reason = "failed", f"{type(e).__name__}: {e}"
    record.ended = now_iso()
    return record


class _Pass:
    def __init__(self, repo: Repo, vault: Vault, record: Record, since: dict):
        self.repo, self.vault, self.record, self.since = repo, vault, record, since
        self.sizes: dict[str, int] = {}
        self._pointers: dict[str, content.Pointer | None] = {}
        self._markers: dict[str, bool] = {}
        self._marks: dict[str, dict[bytes, str]] = {}
        self._held_marks: set[bytes] | None = None

    # -- what a blob is, asked once ----------------------------------------------------------

    def _size(self, entry: Entry) -> int:
        if entry.oid not in self.sizes:
            self.sizes[entry.oid] = self.repo.blob_size(entry.oid)
        return self.sizes[entry.oid]

    def pointer(self, entry: Entry | None) -> content.Pointer | None:
        if entry is None or entry.mode not in REGULAR:
            return None
        if entry.oid not in self._pointers:
            self._pointers[entry.oid] = (
                content.parse_pointer(self.repo.blob(entry.oid))
                if self._size(entry) <= content.POINTER_MAX else None)
        return self._pointers[entry.oid]

    def text(self, entry: Entry | None) -> bool:
        """A plain file small enough to be merged by lines and read for markers."""
        return (entry is not None and entry.mode in REGULAR
                and self._size(entry) <= content.TEXT_MAX and not self.pointer(entry))

    def marked(self, entry: Entry | None) -> bool:
        if not self.text(entry) or self._size(entry) == 0:
            return False
        if entry.oid not in self._markers:
            self._markers[entry.oid] = content.has_markers(self.repo.blob(entry.oid))
        return self._markers[entry.oid]

    # -- which paths are a side's own --------------------------------------------------------

    def twin_own(self, path: str) -> bool:
        return path.split("/", 1)[0] in self.vault.twin_only

    def private(self, path: str) -> bool:
        if self.twin_own(path):
            return True
        return any(path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/")
                   for p in self.vault.source_only)

    # -- the pass ----------------------------------------------------------------------------

    def run(self) -> None:
        repo, vault, record = self.repo, self.vault, self.record

        src_head = repo.fetch("source", vault.source.branch, SRC_REF)
        if src_head is None:
            raise VaultRefused(f"the source has no branch {vault.source.branch!r}")
        twin_head = repo.fetch("twin", vault.twin.branch, TWIN_REF)
        if record.attempts == 1:
            record.src_before, record.twin_before = src_head, twin_head
        record.src_after, record.twin_after = src_head, twin_head

        state = load_state(repo)
        self._refuse_rewritten(state.src_head, src_head, state.twin_head, twin_head)
        self._who_wrote(state.src_head, src_head, state.twin_head, twin_head)
        self.since.setdefault("source", state.src_head)
        self.since.setdefault("twin", state.twin_head)

        # the source: its vault folder, and everything beside it, which is never touched
        root_tree = repo.commit_tree_of(src_head)
        root, sizes = repo.flat(root_tree)
        self.sizes.update(sizes)
        folder = vault.source.subdir.strip("/")
        prefix = folder + "/" if folder else ""
        a_all = {p[len(prefix):]: e for p, e in root.items() if p.startswith(prefix)}
        a = {p: e for p, e in a_all.items() if not self.private(p)}
        a_private = {p: e for p, e in a_all.items() if self.private(p)}

        # the twin: its root, minus the names it keeps for itself
        t_all, sizes = repo.flat(repo.commit_tree_of(twin_head)) if twin_head else ({}, {})
        self.sizes.update(sizes)
        t = {p: e for p, e in t_all.items() if not self.private(p)}
        t_private = {p: e for p, e in t_all.items() if self.private(p)}

        base = {p: e for p, e in state.base.items() if not self.private(p)}
        was_agreed = dict(base)
        holds = dict(state.holds)

        refused: dict[str, str] = {}
        for p in sorted(a_private):
            if self.twin_own(p):
                refused[p] = (f"the twin keeps the name {p.split('/', 1)[0]!r} for itself, so "
                              "this file of the source does not cross")

        s_new, t_new, new_holds, groups, copies = self._decide(base, a, t, holds, refused)

        # The guards: what would land on a side is checked as that side will hold it. A file a
        # guard turns away goes back to "each side keeps its own" — with every file that was
        # decided together with it — and the round runs again.
        on_source, on_twin = set(root.values()), set(t_all.values())
        for _ in range(MAX_GUARD_ROUNDS):
            # in every round: a file a guard turned away changes what the source will hold
            self._draw(s_new, t_new, a_private, a, t, refused)
            whole_source, whole_twin = {**s_new, **a_private}, {**t_new, **t_private}
            again = self._clashing_names(whole_source, whole_twin)
            if not again:
                src_tree = repo.replace_subtree(root_tree, folder, repo.write_tree(whole_source))
                twin_tree = repo.write_tree(whole_twin)
                again = self._guard(s_new, a, src_tree, prefix, "source", "twin")
                again.update(self._guard(t_new, t, twin_tree, "", "twin", "source"))
            if not again:
                again = self._objects_missing(s_new, a, on_source, "twin", TWIN_REF)
                again.update(self._objects_missing(t_new, t, on_twin, "source", SRC_REF))
            if not again:
                again = self._upload(s_new, a, on_source, "source")
                again.update(self._upload(t_new, t, on_twin, "twin"))
            if not again:
                break
            for p, why in again.items():
                if self.private(p):
                    continue                        # a side's own file is never the one to move
                file = copies.get(p, p)             # a copy stands for the file it belongs to
                refused[file] = why if file == p else (
                    f"changed on both sides, and the copy that would keep the source's version "
                    f"cannot cross: {why}")
                for q in groups.get(p, {p}):
                    _put(s_new, q, a.get(q))
                    _put(t_new, q, t.get(q))
                    _put(base, q, was_agreed.get(q))
                    new_holds.pop(q, None)
                    if q in holds:                  # a clash already known stays known
                        new_holds[q] = holds[q]
        else:
            raise VaultRefused("turning one file away kept uncovering another; nothing was pushed")

        if record.tree_fault:
            note = (f"the tree page {vault.tree} was not drawn ({record.tree_fault}); each side "
                    "keeps the page it has")
            if note not in record.notes:
                record.notes.append(note)

        if a and not s_new:
            raise VaultRefused("the pass would leave the source's vault empty; nothing was pushed")
        if t and not t_new:
            raise VaultRefused("the pass would leave the twin empty; nothing was pushed")

        to_source = sorted(p for p in set(a) | set(s_new) if a.get(p) != s_new.get(p))
        to_twin = sorted(p for p in set(t) | set(t_new) if t.get(p) != t_new.get(p))
        record.refused = refused
        record.held = {p: h.since for p, h in sorted(new_holds.items())}

        # The source first. What it now shares with the twin moves into the agreed tree the moment
        # its push lands, so a twin push that then loses a race is answered by a pass that knows
        # what the source already took in — and what the twin has not seen stays a change.
        if to_source:
            commit = repo.commit(src_tree, [src_head], self._message(
                to_source, vault.twin.label or "the twin", self.since["twin"], twin_head))
            repo.push("source", commit, vault.source.branch)
            src_head = record.src_after = commit
            record.to_source = sorted(set(record.to_source) | set(to_source))
        state.base = _after_source(base, a, s_new, t)
        state.src_head, state.holds = src_head, new_holds
        save_state(repo, state)

        if to_twin:
            commit = repo.commit(twin_tree, [twin_head] if twin_head else [], self._message(
                to_twin, vault.source.label or "the source", self.since["source"], src_head))
            repo.push("twin", commit, vault.twin.branch)
            twin_head = record.twin_after = commit
            record.to_twin = sorted(set(record.to_twin) | set(to_twin))
        for p, hold in new_holds.items():
            if t_new.get(p) and t_new[p].oid == hold.marker:
                hold.delivered = True
        state.base = _agreed(state.base, s_new, t_new)
        state.twin_head = twin_head
        save_state(repo, state)

        record.verdict = "synced" if (record.to_source or record.to_twin) else "idle"

    # -- one file, three ways ----------------------------------------------------------------

    def _decide(self, base, a, t, holds, refused):
        s_new: dict[str, Entry] = {}
        t_new: dict[str, Entry] = {}
        new_holds: dict[str, Hold] = {}
        groups: dict[str, set[str]] = {}      # files decided together are turned away together
        copies: dict[str, str] = {}           # a conflicted copy -> the file it belongs to
        every = set(base) | set(a) | set(t)

        def keep(p):                                    # each side as it is
            _put(s_new, p, a.get(p))
            _put(t_new, p, t.get(p))

        def both(p, entry):                             # both sides get this
            _put(s_new, p, entry)
            _put(t_new, p, entry)

        for p in sorted(every):
            if p == self.vault.tree:
                keep(p)         # the worker's own page: drawn after this, never merged or held
                continue
            b_, a_, t_ = base.get(p), a.get(p), t.get(p)
            hold = holds.get(p)
            if hold is not None:
                if t_ is not None and t_.oid == hold.marker:
                    hold.delivered = True               # the worker's own markers did arrive
                if hold.delivered and self.marked(t_):  # still unresolved in the twin
                    new_holds[p] = hold
                    keep(p)
                    continue
                if hold.delivered and t_ is None:
                    # The held page was deleted or moved away in the twin. That is a delete
                    # against the source's edit, and an edit beats a delete: the source's
                    # version goes back to the twin.
                    both(p, a_)
                    self.record.notes.append(f"{p}: held, then deleted in the twin; the "
                                             "source's version was kept")
                    continue
                if hold.delivered:                      # resolved: the twin's clean copy answers
                    b_ = hold.src                       # the source's version the markers showed
                    _put(base, p, b_)
                # never delivered: the twin never saw the markers, so the clash is still fresh
            if (hold is None or not hold.delivered) and t_ != a_ and t_ != b_ and self.marked(t_):
                refused[p] = ("the twin's copy carries conflict markers the worker did not "
                              "write; the source keeps its own until they are gone")
                keep(p)
                continue

            if a_ == t_:
                both(p, a_)
            elif a_ == b_:
                both(p, t_)
            elif t_ == b_:
                both(p, a_)
            elif a_ is None or t_ is None:              # deleted on one side, changed on the other
                both(p, a_ or t_)
                self.record.notes.append(f"{p}: an edit was kept over a delete")
            elif a_.mode not in REGULAR or t_.mode not in REGULAR:
                refused[p] = "changed on both sides, and it is not a plain file on both"
                keep(p)
            else:
                self._both_changed(p, b_, a_, t_, s_new, t_new, new_holds, groups, copies, every)
        return s_new, t_new, new_holds, groups, copies

    def _both_changed(self, p, b_, a_, t_, s_new, t_new, new_holds, groups, copies, every):
        vault = self.vault
        merged, conflicts = None, -1
        if self.text(a_) and self.text(t_):
            ancestor = b_.oid if self.text(b_) else EMPTY_BLOB
            merged, conflicts = self.repo.merge_file(
                a_.oid, ancestor, t_.oid,
                (vault.source.label or "source", "before", vault.twin.label or "twin"))
        if merged is None:
            # not mergeable by lines: the twin's version keeps the name, the source's goes
            # beside it, on both sides. A name already there is never reused.
            beside = content.conflicted_name(
                p, a_.oid, lambda q: q in every or q in s_new or q in t_new)
            for q, entry in ((p, t_), (beside, a_)):
                _put(s_new, q, entry)
                _put(t_new, q, entry)
            groups[p] = groups[beside] = {p, beside}
            copies[beside] = p
            self.record.notes.append(f"{p}: changed on both sides and cannot be merged by "
                                     f"lines; the source's version is {beside}")
            return
        if a_.mode == t_.mode or (b_ is not None and a_.mode == b_.mode):
            mode = t_.mode
        else:
            mode = a_.mode
        if conflicts == 0:
            entry = Entry(mode, merged)
            _put(s_new, p, entry)
            _put(t_new, p, entry)
            return
        # lines clash: markers for the twin, the source keeps its own, the file is held
        _put(s_new, p, a_)
        _put(t_new, p, Entry(t_.mode, merged))
        new_holds[p] = Hold(a_, merged, False, now_iso())

    # -- the tree page -----------------------------------------------------------------------

    def _draw(self, s_new, t_new, a_private, a, t, refused) -> None:
        """The vault's tree page, drawn from what the SOURCE will hold when this pass is done —
        the vault's `main`, which the site shows — and handed to both sides as the same file. A
        page held with a clash in the twin is therefore drawn as the source has it.

        A drawing that fails costs the pass nothing but the page: each side keeps the one it
        has, the rest syncs, and the record says why (`tree_fault`). A page a guard has turned
        away is not drawn again in the rounds after."""
        page = self.vault.tree
        if not page or page in refused:
            return
        notes = {p: e for p, e in {**s_new, **a_private}.items() if p != page}
        try:
            data = self._render(notes, page).encode("utf-8")
        except GitError:
            raise                               # git itself failing is the pass's failure
        except Exception as e:                  # a fault of the drawing's own
            self.record.tree_fault = f"{type(e).__name__}: {e}"[:300]
            _put(s_new, page, a.get(page))
            _put(t_new, page, t.get(page))
            return
        self.record.tree_fault = ""
        entry = Entry("100644", self.repo.write_blob(data))
        self.sizes[entry.oid] = len(data)
        s_new[page] = t_new[page] = entry

    def _render(self, notes: dict[str, Entry], page: str) -> str:
        """tree.py's page for these files. It reads notes only (`.md`), so those are fetched
        in one command; a note that is not a plain text file — a link, an LFS pointer, bytes
        that are not UTF-8 — is one it cannot read, as on a disk."""
        blobs = self.repo.blobs(
            e.oid for p, e in notes.items()
            if p.endswith(".md") and e.mode in REGULAR and self._size(e) <= content.TEXT_MAX)

        def read(rel: str) -> str | None:
            data = blobs.get(notes[rel].oid) if notes[rel].mode in REGULAR else None
            if data is None or content.parse_pointer(data):
                return None
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                return None
        return tree.render(notes, read, skip=page)

    # -- guards ------------------------------------------------------------------------------

    def _clashing_names(self, whole_source, whole_twin) -> dict[str, str]:
        """A file where the same tree has a folder: the two cannot be in one tree. Looked for in
        each side's WHOLE tree, its own names included."""
        again: dict[str, str] = {}
        for result in (whole_source, whole_twin):
            for p in result:
                parts = p.split("/")
                for i in range(1, len(parts)):
                    folder = "/".join(parts[:i])
                    if folder in result:
                        why = f"{folder!r} is a file on one side and a folder on the other"
                        again[folder] = again[p] = why
        return again

    def _guard(self, new, current, tree, prefix, side, other) -> dict[str, str]:
        """What this pass would write to one side, checked as that side will hold it."""
        again: dict[str, str] = {}
        incoming = [p for p in new if new[p] != current.get(p)]
        if not incoming:
            return again
        routed = self.repo.lfs_routed(tree, [prefix + p for p in incoming])
        for p in incoming:
            entry = new[p]
            if entry.mode not in REGULAR:
                again[p] = ("it is not a plain file — a link or a repository inside the "
                            "repository — and only plain files cross")
                continue
            if side == "source" and self.marked(entry):
                again[p] = "it carries a conflict marker line, which the source never receives"
                continue
            if side == "twin":
                why = self._code(p, entry, current)
                if why:
                    again[p] = why
                    continue
            is_pointer = self.pointer(entry) is not None
            wants_lfs = routed.get(prefix + p, False)
            if is_pointer and not wants_lfs:
                again[p] = (f"it is a Git LFS pointer, and the {side}'s .gitattributes does not "
                            "send this path through Git LFS")
            elif wants_lfs and not is_pointer and self._size(entry) > 0:
                # (an empty file is stored as it is even under an LFS route: git-lfs does that)
                again[p] = (f"the {side}'s .gitattributes sends this path through Git LFS, and "
                            f"the {other} stores the file itself")
        return again

    def _code(self, path: str, entry: Entry, current: dict[str, Entry]) -> str:
        """Why a file bound for the twin may not land there for the code or the fetch marks it
        carries; empty when it may. SilverBullet runs what content.py calls code in the browser of
        whoever opens the space, and fetches the address a fetch mark names on a member's action, so
        both reach a twin from SilverBullet alone: a file this pass would write there crosses only
        when every mark in it is one the twin's own files already hold, byte for byte. Asked here,
        of everything bound for the twin — a file one side changed, a merge, a conflicted copy, the
        tree page drawn from the source's notes — and never of what goes the other way."""
        only = "and code reaches the twin only from SilverBullet"
        if content.is_plug(path):
            if any(entry.oid == held.oid for held in current.values()):
                return ""
            return f"it is a plug — a `.plug.js` file — the twin does not hold, {only}"
        if not content.is_page(path) or self._size(entry) == 0:
            return ""
        if not self.text(entry):
            # a page the twin's clone would turn into text the worker never saw
            return ("it is a page the worker cannot read for code — a Git LFS pointer, or more "
                    f"than {content.TEXT_MAX} bytes — so it does not reach the twin")
        if entry.oid not in self._marks:
            data = self.repo.blob(entry.oid)
            self._marks[entry.oid] = {**content.code_marks(data), **content.fetch_marks(data)}
        marks = self._marks[entry.oid]
        if not marks:
            return ""
        new = sorted({kind for mark, kind in marks.items() if mark not in self._held(current)})
        if not new:
            return ""
        code = [k for k in new if k not in content.FETCH_KINDS]
        fetch = [k for k in new if k in content.FETCH_KINDS]
        if fetch and not code:
            only = "and a mark that makes SilverBullet fetch reaches the twin only from SilverBullet"
        elif fetch:
            only = "and code and fetch marks reach the twin only from SilverBullet"
        return f"it carries {' and '.join(code + fetch)} the twin does not hold, {only}"

    def _held(self, current: dict[str, Entry]) -> set[bytes]:
        """Every mark in the twin's pages as this pass found them — the ones that cross, without
        the names the twin keeps for itself. Read once a pass, and only when a page bound for the
        twin carries a mark at all."""
        if self._held_marks is None:
            pages = {e.oid for p, e in current.items() if content.is_page(p)
                     and e.mode in REGULAR and 0 < self._size(e) <= content.TEXT_MAX}
            self._held_marks = set()
            for data in self.repo.blobs(pages).values():      # one command for all of them
                if not content.parse_pointer(data):
                    self._held_marks.update(content.code_marks(data))
                    self._held_marks.update(content.fetch_marks(data))
        return self._held_marks

    def _objects(self, new, current, on_side) -> list[tuple[content.Pointer, str]]:
        """The LFS objects a commit for one side will name that the side does not hold yet, each
        with the path that names it. A pointer the side already has at another path brings its
        object with it."""
        need = []
        for p in new:
            entry = new[p]
            if entry != current.get(p) and entry not in on_side:
                pointer = self.pointer(entry)
                if pointer:
                    need.append((pointer, p))
        return need

    def _objects_missing(self, new, current, on_side, origin, origin_ref) -> dict[str, str]:
        """A pointer may cross only with its object. What the other side cannot give is turned
        away by name: a commit naming it would break every clone of the side it lands on."""
        need = self._objects(new, current, on_side)
        said = ""
        if any(not self.repo.lfs_have(ptr.oid, ptr.size) for ptr, _ in need):
            try:
                self.repo.lfs_fetch(origin, origin_ref)
            except GitError as e:
                said = f" ({e})"
        return {p: f"it is a Git LFS pointer, and its object could not be fetched from the "
                   f"{origin}{said}"
                for ptr, p in need if not self.repo.lfs_have(ptr.oid, ptr.size)}

    def _upload(self, new, current, on_side, side) -> dict[str, str]:
        """LFS first: a commit may only name objects its repository already holds. An object the
        side will not take turns its file away, and no other."""
        need = self._objects(new, current, on_side)
        failed = self.repo.lfs_push(side, [ptr.oid for ptr, _ in need])
        return {p: f"its Git LFS object could not be uploaded to the {side} ({failed[ptr.oid]})"
                for ptr, p in need if ptr.oid in failed}

    def _refuse_rewritten(self, was_src, src_head, was_twin, twin_head) -> None:
        for name, was, now in (("source", was_src, src_head), ("twin", was_twin, twin_head)):
            if not was or was == now:
                continue
            if now is None:
                raise VaultRefused(f"the {name}'s branch is gone; the worker will not read that "
                                   "as every file deleted")
            if not self.repo.has_object(was) or not self.repo.is_ancestor(was, now):
                raise VaultRefused(f"the {name}'s branch was rewritten: {now[:12]} does not "
                                   f"continue {was[:12]}, the commit this worker last synced")

    def _who_wrote(self, was_src, src_head, was_twin, twin_head) -> None:
        for name, was, now in (("source", was_src, src_head), ("twin", was_twin, twin_head)):
            if not now or was == now:
                continue
            rng = [f"{was}..{now}"] if was else ["--max-count=200", now]
            authors: dict[str, int] = {}
            merges = commits = 0
            for line in self.repo.out("log", "--format=%an%x00%P", *rng).splitlines():
                author, _, parents = line.partition("\0")
                commits += 1
                merges += len(parents.split()) > 1
                authors[author] = authors.get(author, 0) + 1
            self.record.seen[name] = {"commits": commits, "merges": merges, "authors": authors}

    def _message(self, paths, origin, was, now) -> str:
        """The commit says where its files came from: the other side's commits it carries, by
        their own authors and subjects, and the commit it was read at. `was` is where that side
        stood when this pass began — so the list is whole even on a second attempt, when the
        worker's own commit of the first one is in the range and is left out. The tree page came
        from neither side: it is named as redrawn, and a commit of it alone says only that."""
        page = self.vault.tree
        drawn = bool(page) and page in paths
        paths = [p for p in paths if not (drawn and p == page)]
        if paths:
            subject = (f"sync: {len(paths)} file{'s' if len(paths) != 1 else ''} from {origin}"
                       + (f"; {page} redrawn" if drawn else ""))
        else:
            subject = f"tree: {page} redrawn"
        lines = [subject, ""]
        carried = []
        if now and was and was != now and self.repo.has_object(was):
            for line in self.repo.out("log", "--format=%h%x00%ae%x00%an%x00%s",
                                      f"{was}..{now}").splitlines():
                sha, email, author, subject = (line.split("\0") + ["", "", ""])[:4]
                if email != self.repo.email:
                    carried.append(f"{sha} {author}: {subject}")
        if carried:
            lines += carried[:LISTED_MAX]
            if len(carried) > LISTED_MAX:
                lines.append(f"… and {len(carried) - LISTED_MAX} more commits")
            lines.append("")
        lines += paths[:LISTED_MAX]
        if len(paths) > LISTED_MAX:
            lines.append(f"… and {len(paths) - LISTED_MAX} more files")
        if now:
            lines += ["", f"Synced-from: {now}"]
        return "\n".join(lines) + "\n"


def _put(tree: dict[str, Entry], path: str, entry: Entry | None) -> None:
    if entry is None:
        tree.pop(path, None)
    else:
        tree[path] = entry


def _after_source(base, a, s_new, t) -> dict[str, Entry]:
    """What both sides share once the SOURCE has taken this pass and the twin has not yet.

    Where the two hold the same, that. Where the source took something in — the twin's version,
    or a merge of it — the twin's version is what both now have in common, because everything of
    it is in the source. Where the source did not move, the file is still what it was agreed to
    be: the twin has not seen the source's change, so it must stay a change."""
    out: dict[str, Entry] = {}
    for p in set(base) | set(a) | set(s_new) | set(t):
        if s_new.get(p) == t.get(p):
            entry = s_new.get(p)
        elif s_new.get(p) != a.get(p):
            entry = t.get(p)
        else:
            entry = base.get(p)
        if entry is not None:
            out[p] = entry
    return out


def _agreed(base: dict[str, Entry], x: dict[str, Entry], y: dict[str, Entry]) -> dict[str, Entry]:
    """The tree both sides have in common: a file is agreed where the two hold the same, and stays
    what it was agreed to be where they do not."""
    out: dict[str, Entry] = {}
    for p in set(base) | set(x) | set(y):
        entry = x.get(p) if x.get(p) == y.get(p) else base.get(p)
        if entry is not None:
            out[p] = entry
    return out
