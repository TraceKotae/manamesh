"""A pass that dies between two of its steps, then runs again: does it end where an undisturbed
pass ends? Every flow below is run once clean and once per step it can die at."""
from __future__ import annotations

import itertools

import pytest

import sbsync.sync as syncmod
from conftest import World
from test_sync import INDEX, PDF_2, PDF_3

STEPS = [f"{s}:{w}" for s in ("push-source", "save1", "push-twin", "save2") for w in ("before", "after")]


class Crash(Exception):
    pass


def run_pass(world, crash_at=None):
    real_save = syncmod.save_state
    real_push = world.repo.push
    saves, hit = [0], []

    def push(name, commit, branch):
        step = f"push-{name}"
        if crash_at == step + ":before":
            hit.append(1)
            raise Crash(crash_at)
        real_push(name, commit, branch)
        if crash_at == step + ":after":
            hit.append(1)
            raise Crash(crash_at)

    def save(repo, state):
        saves[0] += 1
        step = f"save{saves[0]}"
        if crash_at == step + ":before":
            hit.append(1)
            raise Crash(crash_at)
        real_save(repo, state)
        if crash_at == step + ":after":
            hit.append(1)
            raise Crash(crash_at)

    world.repo.push, syncmod.save_state = push, save
    try:
        record = world.sync()
    finally:
        del world.repo.push
        syncmod.save_state = real_save
    return record, bool(hit)


def settle(world):
    """Passes until one is idle; what both sides then hold."""
    for _ in range(6):
        record = world.sync()
        if record.verdict == "idle":
            break
    else:
        raise AssertionError("never idle: " + str(record.dump()))
    src = {p: world.stored(world.source_bare, "vault/" + p) for p in world.vault_files}
    twin = {p: world.stored(world.twin_bare, p) for p in world.twin_files}
    return {"held": sorted(record.held), "refused": sorted(record.refused), "source": src, "twin": twin}


def fresh(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    world = World(folder)
    assert world.sync().verdict == "synced"
    return world


A1 = INDEX.replace("line two", "source")
T1 = INDEX.replace("line two", "twin")
RESOLUTIONS = {"takes-its-own": T1, "back-to-the-old-line": INDEX, "takes-the-sources": A1,
               "writes-both": INDEX.replace("line two", "source and twin")}
SOURCE_MOVES = {"source-still": A1, "source-adds-a-line": A1 + "a new last line\n",
                "source-changes-the-line-again": INDEX.replace("line two", "source, again")}


def held_then_resolved(world, resolution, move):
    world.src.write({"vault/index.md": A1})
    world.tw.write({"index.md": T1})
    assert list(world.sync().held) == ["index.md"]
    world.tw.write({"index.md": RESOLUTIONS[resolution]}, "resolved")
    if SOURCE_MOVES[move] != A1:
        world.src.write({"vault/index.md": SOURCE_MOVES[move]})


@pytest.mark.parametrize("resolution,move", list(itertools.product(RESOLUTIONS, SOURCE_MOVES)))
def test_a_resolution_survives_a_pass_that_dies(tmp_path, resolution, move):
    clean = fresh(tmp_path, "clean")
    held_then_resolved(clean, resolution, move)
    want = settle(clean)
    differences = []
    for step in STEPS:
        world = fresh(tmp_path, step.replace(":", "-"))
        held_then_resolved(world, resolution, move)
        record, hit = run_pass(world, step)
        if not hit:
            continue
        got = settle(world)
        if got != want:
            differences.append((step, got))
    for step, got in differences:
        print(f"--- died at {step}:")
        for key in ("held", "refused"):
            if got[key] != want[key]:
                print(f"    {key}: {got[key]}   (undisturbed: {want[key]})")
        for side in ("source", "twin"):
            for p in sorted(set(got[side]) | set(want[side])):
                if got[side].get(p) != want[side].get(p):
                    print(f"    {side} {p}: {got[side].get(p)!r}\n       undisturbed: {want[side].get(p)!r}")
    assert not differences


FLOWS = {}


def flow(fn):
    FLOWS[fn.__name__] = fn
    return fn


@flow
def a_clash(world):
    world.src.write({"vault/index.md": A1})
    world.tw.write({"index.md": T1})


@flow
def a_clean_merge(world):
    world.src.write({"vault/index.md": INDEX.replace("line one", "line one, source")})
    world.tw.write({"index.md": INDEX.replace("line three", "line three, twin")})


@flow
def a_pdf_changed_on_both(world):
    world.src.write({"vault/laws/law.pdf": PDF_2})
    world.tw.write({"laws/law.pdf": PDF_3})


@flow
def a_plain_binary_changed_on_both(world):
    world.src.write({"vault/data.bin": b"\0 base"})
    world.sync()
    world.src.write({"vault/data.bin": b"\0 source"})
    world.tw.write({"data.bin": b"\0 twin"})


@flow
def edits_and_deletes_each_way(world):
    world.src.write({"vault/notes/s.md": "s\n", "vault/notes/gone-s.md": "x\n"})
    world.tw.write({"notes/t.md": "t\n", "notes/gone-t.md": "y\n"})
    world.sync()
    world.src.write({"vault/notes/s.md": "s two\n", "vault/notes/gone-s.md": None, "vault/notes/gone-t.md": "y, edited\n"})
    world.tw.write({"notes/t.md": "t two\n", "notes/gone-t.md": None, "notes/gone-s.md": "x, edited\n",
                    "laws/new.pdf": PDF_3})


@pytest.mark.parametrize("name", list(FLOWS))
def test_a_flow_survives_a_pass_that_dies(tmp_path, name):
    clean = fresh(tmp_path, "clean")
    FLOWS[name](clean)
    want = settle(clean)
    differences = []
    for step in STEPS:
        world = fresh(tmp_path, step.replace(":", "-"))
        FLOWS[name](world)
        record, hit = run_pass(world, step)
        if not hit:
            continue
        got = settle(world)
        again = world.sync()
        assert again.verdict == "idle"
        if got != want:
            differences.append((step, got))
    for step, got in differences:
        print(f"--- died at {step}:")
        for key in ("held", "refused"):
            if got[key] != want[key]:
                print(f"    {key}: {got[key]}   (undisturbed: {want[key]})")
        for side in ("source", "twin"):
            for p in sorted(set(got[side]) | set(want[side])):
                if got[side].get(p) != want[side].get(p):
                    print(f"    {side} {p}: {got[side].get(p)!r}\n       undisturbed: {want[side].get(p)!r}")
    assert not differences
