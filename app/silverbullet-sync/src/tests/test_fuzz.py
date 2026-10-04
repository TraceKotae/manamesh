"""Random writers on both sides, random passes (plain, crashed at a step, raced at a push), then
invariants. Every edit carries a unique token, and a token may only vanish when a writer who SAW
it removed it (replaced its line, dropped its block while resolving, deleted its file).

  I1  the source never holds a marker line (no writer here types one)
  I2  after quiescence + resolving every hold: nothing held, nothing refused, both sides equal
  I3  every token nobody removed knowingly is still there
  I4  every binary content nobody replaced knowingly is still there (under its name or a copy's)
  I5  two more passes are idle and move no head
"""
from __future__ import annotations

import hashlib
import os
import random

import pytest

import sbsync.sync as syncmod
from sbsync import content
from sbsync.sync import STATE_REF

from conftest import World

TEXT = ["index.md", "notes/a.md", "notes/n.md", "notes/keep.md"]
BINS = ["data.bin", "laws/law.pdf", "img/pic.png"]
STEPS = [f"{s}:{w}" for s in ("push-source", "save1", "push-twin", "save2") for w in ("before", "after")]


class Crash(Exception):
    pass


def is_marker(line: str) -> bool:
    return line.startswith("<<<<<<< ") or line.startswith(">>>>>>> ") or line.rstrip("\r\n") == "======="


class Fuzz:
    def __init__(self, world: World, seed: int, lose_state: bool = False):
        self.w, self.rng, self.n = world, random.Random(seed), 0
        self.gone_ok: set[str] = set()          # tokens a writer removed knowingly
        self.tokens: set[str] = set()
        self.bins: dict[str, str] = {}          # sha256 -> token
        self.bins_gone_ok: set[str] = set()
        self.log: list[str] = []
        self.lose_state = lose_state

    # -- helpers ---------------------------------------------------------------------------------

    def side(self, name):
        return (self.w.src, "vault/", self.w.source_bare) if name == "src" else (self.w.tw, "", self.w.twin_bare)

    def stored(self, name, path) -> bytes | None:
        _, root, bare = self.side(name)
        return self.w.stored(bare, root + path)

    def files(self, name) -> dict[str, str]:
        return self.w.vault_files if name == "src" else self.w.twin_files

    def token(self, who) -> str:
        self.n += 1
        t = f"tok-{who}-{self.n:04d}"
        self.tokens.add(t)
        return t

    def tokens_in(self, text: str) -> set[str]:
        return {t for t in self.tokens if t in text}

    def sha_of(self, name, path) -> str | None:
        blob = self.stored(name, path)
        if blob is None:
            return None
        ptr = content.parse_pointer(blob)
        return ptr.oid if ptr else hashlib.sha256(blob).hexdigest()

    def say(self, msg):
        self.log.append(msg)

    # -- writers ---------------------------------------------------------------------------------

    def op_insert(self, name):
        writer, root, _ = self.side(name)
        path = self.rng.choice(TEXT)
        old = self.stored(name, path)
        lines = old.decode().splitlines(True) if old is not None else []
        tok = self.token(name)
        lines.insert(self.rng.randint(0, len(lines)), tok + "\n")
        writer.write({root + path: "".join(lines)}, f"{name} inserts {tok} in {path}")
        self.say(f"{name}: insert {tok} into {path}")

    def op_replace(self, name):
        writer, root, _ = self.side(name)
        path = self.rng.choice(TEXT)
        old = self.stored(name, path)
        if not old:
            return self.op_insert(name)
        lines = old.decode().splitlines(True)
        i = self.rng.randrange(len(lines))
        if is_marker(lines[i]):
            return
        self.gone_ok |= self.tokens_in(lines[i])
        tok = self.token(name)
        was = lines[i].strip()
        lines[i] = tok + "\n"
        writer.write({root + path: "".join(lines)}, f"{name} replaces a line of {path} with {tok}")
        self.say(f"{name}: replace line {i} ({was!r}) of {path} with {tok}")

    def op_delete(self, name):
        writer, root, _ = self.side(name)
        have = [p for p in self.files(name) if p != "notes/keep.md"]
        if not have:
            return
        path = self.rng.choice(sorted(have))
        blob = self.stored(name, path)
        if path in TEXT:
            self.gone_ok |= self.tokens_in(blob.decode())
        else:
            self.bins_gone_ok.add(self.sha_of(name, path))
        writer.write({root + path: None}, f"{name} deletes {path}")
        self.say(f"{name}: delete {path}")

    def op_bin(self, name):
        writer, root, _ = self.side(name)
        path = self.rng.choice(BINS)
        old = self.sha_of(name, path)
        if old:
            self.bins_gone_ok.add(old)
        tok = self.token(name)
        data = b"\0\1\2 " + tok.encode() + b"\n" + bytes(range(256))
        self.tokens.discard(tok)
        self.bins[hashlib.sha256(data).hexdigest()] = tok
        writer.write({root + path: data}, f"{name} writes {path} ({tok})")
        self.say(f"{name}: write binary {path} ({tok})")

    def op_resolve(self, how=None):
        """The twin's writer resolves every marked page: per block, the source's, the twin's, or both."""
        changed = {}
        for path in sorted(self.w.twin_files):
            blob = self.w.stored(self.w.twin_bare, path)
            if blob is None or content.parse_pointer(blob) or b"\0" in blob[:8000]:
                continue
            text = blob.decode()
            if not content.has_markers(blob):
                continue
            out, state, src_block, twin_block = [], "out", [], []
            for line in text.splitlines(True):
                if state == "out" and line.startswith("<<<<<<< "):
                    state, src_block, twin_block = "src", [], []
                elif state == "src" and line.rstrip("\r\n") == "=======":
                    state = "twin"
                elif state == "twin" and line.startswith(">>>>>>> "):
                    pick = how or self.rng.choice(["source", "twin", "both"])
                    keep = {"source": src_block, "twin": twin_block, "both": src_block + twin_block}[pick]
                    dropped = "".join(src_block + twin_block)
                    kept = "".join(keep)
                    self.gone_ok |= {t for t in self.tokens_in(dropped) if t not in kept}
                    out += keep
                    state = "out"
                elif state == "src":
                    assert not is_marker(line), f"nested markers in {path}:\n{text}"
                    src_block.append(line)
                elif state == "twin":
                    assert not is_marker(line), f"nested markers in {path}:\n{text}"
                    twin_block.append(line)
                else:
                    out.append(line)
            assert state == "out", f"malformed markers in {path}:\n{text}"
            changed[path] = "".join(out)
        if changed:
            self.w.tw.write(changed, "resolved in SilverBullet")
            self.say(f"tw: resolve {sorted(changed)} ({how or 'random'})")

    def writer_op(self, name=None):
        name = name or self.rng.choice(["src", "tw"])
        r = self.rng.random()
        if r < 0.40:
            self.op_insert(name)
        elif r < 0.75:
            self.op_replace(name)
        elif r < 0.85:
            self.op_delete(name)
        else:
            self.op_bin(name)

    # -- the worker ------------------------------------------------------------------------------

    def run_pass(self, crash_at=None, race=None):
        world = self.w
        real_push, real_save = world.repo.push, syncmod.save_state
        saves, fired = [0], []

        def push(name, commit, branch):
            step = f"push-{name}"
            if race == name and not fired:
                fired.append(1)
                self.say(f"   (race at the push to {name})")
                self.writer_op("src" if name == "source" else "tw")
            if crash_at == step + ":before":
                raise Crash(crash_at)
            real_push(name, commit, branch)
            if crash_at == step + ":after":
                raise Crash(crash_at)

        def save(repo, state):
            saves[0] += 1
            step = f"save{saves[0]}"
            if crash_at == step + ":before":
                raise Crash(crash_at)
            real_save(repo, state)
            if crash_at == step + ":after":
                raise Crash(crash_at)

        world.repo.push, syncmod.save_state = push, save
        try:
            record = world.sync()
        finally:
            del world.repo.push
            syncmod.save_state = real_save
        self.say(f"PASS crash_at={crash_at} race={race} -> {record.verdict} {record.reason[:60]!r} "
                 f"attempts={record.attempts} to_source={record.to_source} to_twin={record.to_twin} "
                 f"held={sorted(record.held)} refused={sorted(record.refused)}")
        self.check_source_has_no_markers()
        return record

    def op_pass(self):
        r = self.rng.random()
        if r < 0.5:
            return self.run_pass()
        if r < 0.8:
            return self.run_pass(crash_at=self.rng.choice(STEPS))
        return self.run_pass(race=self.rng.choice(["source", "twin"]))

    # -- invariants ------------------------------------------------------------------------------

    def check_source_has_no_markers(self):
        for path in self.w.vault_files:
            if path in TEXT:
                text = self.stored("src", path).decode()
                bad = [ln for ln in text.splitlines(True) if is_marker(ln)]
                assert not bad, f"I1: marker lines in the source's {path}: {bad}\n" + self.story()

    def story(self) -> str:
        return "\n".join(self.log)

    def quiesce(self):
        for _ in range(8):
            for _ in range(6):
                record = self.run_pass()
                if record.verdict == "idle":
                    break
            else:
                raise AssertionError("never idle\n" + self.story())
            if not record.held and not any("conflict markers" in why for why in record.refused.values()):
                return record
            self.op_resolve()
        raise AssertionError("holds never end\n" + self.story())

    def finish(self):
        record = self.quiesce()
        assert not record.refused, f"I2: refused at the end: {record.refused}\n" + self.story()
        assert self.w.equal(), ("I2: the sides differ at the end\n"
                                f"source: {self.w.vault_files}\ntwin: {self.w.twin_files}\n" + self.story())
        everything = ""
        present_bins = set()
        for path in self.w.vault_files:
            blob = self.stored("src", path)
            ptr = content.parse_pointer(blob)
            present_bins.add(ptr.oid if ptr else hashlib.sha256(blob).hexdigest())
            if not ptr and b"\0" not in blob[:8000]:
                everything += blob.decode()
        lost = sorted(t for t in self.tokens if t not in self.gone_ok and t not in everything)
        assert not lost, f"I3: tokens lost: {lost}\n" + self.story()
        lost_bins = sorted(tok for sha, tok in self.bins.items()
                           if sha not in self.bins_gone_ok and sha not in present_bins)
        assert not lost_bins, f"I4: binary contents lost: {lost_bins}\n" + self.story()
        heads = self.w.head(self.w.source_bare), self.w.head(self.w.twin_bare)
        for _ in range(2):
            record = self.run_pass()
            assert record.verdict == "idle", "I5: not idle\n" + self.story()
        assert heads == (self.w.head(self.w.source_bare), self.w.head(self.w.twin_bare)), "I5\n" + self.story()


SEEDS = [int(s) for s in os.environ.get("FUZZ_SEEDS", "").split(",") if s] or list(range(12))
OPS = int(os.environ.get("FUZZ_OPS", "45"))
WRITE = float(os.environ.get("FUZZ_WRITE", "0.55"))


@pytest.mark.parametrize("seed", SEEDS)
def test_fuzz(tmp_path, seed):
    world = World(tmp_path)
    world.src.write({"vault/notes/keep.md": "kept\n", "vault/notes/n.md": "n one\nn two\nn three\nn four\n",
                     "vault/data.bin": b"\0\1\2 seed", "vault/img/pic.png": b"\x89PNG seed\0"})
    assert world.sync().verdict == "synced"
    fuzz = Fuzz(world, seed, lose_state=bool(os.environ.get("FUZZ_LOSE_STATE")))
    for _ in range(OPS):
        r = fuzz.rng.random()
        if r < WRITE:
            fuzz.writer_op()
        elif r < WRITE + 0.08:
            fuzz.op_resolve()
        elif fuzz.lose_state and r < WRITE + 0.11:
            world.repo.run("update-ref", "-d", STATE_REF, ok=(0, 1))
            fuzz.say("STATE LOST")
        else:
            fuzz.op_pass()
    fuzz.finish()
    if os.environ.get("FUZZ_STORY"):
        print(fuzz.story())
