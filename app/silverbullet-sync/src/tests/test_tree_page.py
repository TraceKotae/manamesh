"""A vault's tree page: drawn by the worker in the same pass as the sync (ADR-0092 decision 12).

The page is a note generated whole from the vault's other notes — its forks and cases. The worker
draws it from what the source will hold when the pass is done and hands the same file to both
sides, in the one commit each side gets. So the page follows every change to `main`, whoever made
it and on whichever side; nobody else commits it; and a pass that has drawn it leaves the next
pass nothing to do.
"""
from __future__ import annotations

import os

import pytest

import sbsync.sync as syncmod
from sbsync import __main__ as cli
from sbsync import config as configmod
from sbsync import service as servicemod
from sbsync import tree
from sbsync.git import GitError
from sbsync.sync import STATE_REF, Record

from conftest import World
from test_crash import STEPS, fresh, run_pass, settle
from test_service import MOVED, SAME, a_vault, settings
from test_sync import PDF_2

PAGE = "construction-tree.md"
FORK = "legal/layout.md"
CASE = "cases/raised-beds/case-raised-beds.md"

A_FORK = '---\nfork: "Permit or not?"\noptions: [no permit, permit]\nstate: open\n---\n\n# Layout\n'


def a_case(state: str = "active", focus: bool = False) -> str:
    return (f'---\nstate: {state}\nunder: "[[layout]]"\noption: permit\n'
            + ("focus: true\n" if focus else "")
            + "---\n\n# The case\n\n## Kill risks\n\n- [ ] one\n")


def with_cases(world: World) -> World:
    """The vault gets a fork and a case, and the worker is told its tree page's name."""
    world.vault.tree = PAGE
    world.src.write({"vault/" + FORK: A_FORK, "vault/" + CASE: a_case(),
                     "vault/cases/raised-beds/opinion.pdf": PDF_2}, "a fork and a case")
    return world


@pytest.fixture
def drawn(world) -> World:
    """A vault with a fork and a case, its twin, and the tree page both sides hold."""
    record = with_cases(world).sync()
    assert record.verdict == "synced" and record.clean, record.dump()
    assert world.equal()
    return world


def page_of(world: World, side: str = "source") -> str:
    stored = (world.stored(world.source_bare, "vault/" + PAGE) if side == "source"
              else world.stored(world.twin_bare, PAGE))
    return stored.decode() if stored is not None else ""


def commits(world: World, bare, since: str) -> int:
    return int(world._bare(bare, "rev-list", "--count", f"{since}..refs/heads/main").strip())


# ---- the page follows the notes, on both sides ---------------------------------------------------

def test_the_first_pass_draws_the_page_on_both_sides_in_the_one_commit_each(world):
    with_cases(world)
    source_was = world.head(world.source_bare)
    record = world.sync()
    assert record.verdict == "synced" and record.clean
    assert record.to_source == [PAGE] and PAGE in record.to_twin
    assert page_of(world) == page_of(world, "twin")
    assert "◇ Permit or not?" in page_of(world) and "● raised-beds" in page_of(world)
    assert "· opinion.pdf" in page_of(world)             # a case's files, the PDF by its name
    # one commit a side, and each says what it is: the page came from neither side
    assert commits(world, world.source_bare, source_was) == 1
    assert world.log(world.source_bare) == f"silverbullet-sync|tree: {PAGE} redrawn"
    assert world.log(world.twin_bare) == (
        f"silverbullet-sync|sync: 6 files from research-de; {PAGE} redrawn")
    body = world.log(world.twin_bare, "%b")
    assert CASE in body and PAGE not in body             # the files it carried; the page is not one


def test_the_pass_after_a_redraw_finds_nothing_to_do(drawn):
    """Every push of the worker's wakes one more pass through the other repo's hook. A drawing
    that wrote the page again would never come to rest."""
    heads = drawn.head(drawn.source_bare), drawn.head(drawn.twin_bare)
    state = drawn.repo.resolve(STATE_REF)
    for _ in range(2):
        record = drawn.sync()
        assert record.verdict == "idle" and record.to_source == [] and record.to_twin == []
    assert (drawn.head(drawn.source_bare), drawn.head(drawn.twin_bare)) == heads
    assert drawn.repo.resolve(STATE_REF) == state


def test_a_focus_set_in_the_twin_redraws_the_page_on_main_and_in_the_twin(drawn):
    assert "no case is marked" in page_of(drawn)
    source_was, twin_was = drawn.head(drawn.source_bare), drawn.head(drawn.twin_bare)
    drawn.tw.write({CASE: a_case(focus=True)}, "working on raised-beds")
    record = drawn.sync()
    assert record.clean and sorted(record.to_source) == [CASE, PAGE] and record.to_twin == [PAGE]
    assert drawn.equal()
    for side in ("source", "twin"):
        assert "**Working on:** [[case-raised-beds]]" in page_of(drawn, side)
        assert "◀ working on" in page_of(drawn, side)
    # the note and its page reach main in ONE commit; the twin, which had the note, gets the page
    assert commits(drawn, drawn.source_bare, source_was) == 1
    assert commits(drawn, drawn.twin_bare, twin_was) == 2    # SilverBullet's own, then the worker's
    assert drawn.log(drawn.source_bare) == (
        f"silverbullet-sync|sync: 1 file from SilverBullet; {PAGE} redrawn")
    assert drawn.log(drawn.twin_bare) == f"silverbullet-sync|tree: {PAGE} redrawn"
    assert drawn.sync().verdict == "idle"


def test_a_focus_set_in_the_source_redraws_the_page_on_main_and_in_the_twin(drawn):
    drawn.src.write({"vault/" + CASE: a_case(focus=True)}, "by hand, in Obsidian")
    record = drawn.sync()
    assert record.clean and record.to_source == [PAGE] and sorted(record.to_twin) == [CASE, PAGE]
    assert drawn.equal() and "◀ working on" in page_of(drawn, "twin")
    assert drawn.log(drawn.source_bare) == f"silverbullet-sync|tree: {PAGE} redrawn"
    assert drawn.log(drawn.twin_bare) == (
        f"silverbullet-sync|sync: 1 file from research-de; {PAGE} redrawn")
    # taken away again, the page says so again
    drawn.src.write({"vault/" + CASE: a_case()})
    assert drawn.sync().clean and "no case is marked" in page_of(drawn) == page_of(drawn, "twin")
    assert drawn.sync().verdict == "idle"


def test_a_change_that_leaves_the_tree_as_it_was_leaves_the_page_alone(drawn):
    drawn.tw.write({"notes/a.md": "alpha, edited\n"})
    record = drawn.sync()
    assert record.to_source == ["notes/a.md"] and record.to_twin == []
    assert drawn.log(drawn.source_bare) == "silverbullet-sync|sync: 1 file from SilverBullet"


def test_the_page_from_gits_objects_is_the_page_a_clones_folder_draws(drawn):
    """obsidianai draws the page from its clone's files. What the worker reads as git's objects —
    a dot folder, a note that is not text, a PDF that is a pointer here and a file there — has to
    give the same bytes, or the two would never agree on a page."""
    drawn.src.write({"vault/.obsidian/app.md": A_FORK.replace("Permit", "Never drawn"),
                     "vault/legal/latin1.md": b"---\nfork: \xe4\n---\n",
                     "vault/cases/raised-beds/raised-beds-notes.md": "Part of [[case-raised-beds]].\n"})
    assert drawn.sync().clean
    drawn.src.pull()
    root = drawn.src.dir / "vault"
    files = [os.path.relpath(os.path.join(folder, name), root)
             for folder, _, names in os.walk(root) for name in names]

    def read(rel):
        try:
            return (root / rel).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return None
    assert page_of(drawn) == tree.render(files, read, skip=PAGE)
    assert "Never drawn" not in page_of(drawn) and "[[raised-beds-notes]]" in page_of(drawn)


# ---- the page is the worker's own ----------------------------------------------------------------

def test_whatever_either_side_wrote_on_the_page_is_replaced(drawn):
    was = page_of(drawn)
    drawn.src.write({"vault/" + PAGE: "the agent's own drawing\n"})
    drawn.tw.write({PAGE: "typed over in SilverBullet\n"})
    record = drawn.sync()
    assert record.clean and not record.held
    assert record.to_source == [PAGE] and record.to_twin == [PAGE]
    assert page_of(drawn) == page_of(drawn, "twin") == was
    assert not [p for p in drawn.vault_files if "conflicted" in p]     # never a file that clashed
    assert drawn.sync().verdict == "idle"


def test_a_page_deleted_on_a_side_is_drawn_again(drawn):
    was = page_of(drawn)
    drawn.tw.write({PAGE: None}, "deleted in SilverBullet")
    record = drawn.sync()
    assert record.clean and record.to_source == [] and record.to_twin == [PAGE]
    assert page_of(drawn, "twin") == was


def test_a_note_held_with_a_clash_is_drawn_as_the_source_has_it(drawn):
    """The page follows `main`. A note whose lines clashed shows its markers in the twin and the
    source keeps its own version: that version is the one both sides' page is drawn from."""
    drawn.src.write({"vault/" + CASE: a_case(state="parked")})
    drawn.tw.write({CASE: a_case(state="declined")})
    record = drawn.sync()
    assert list(record.held) == [CASE] and not record.refused and not record.tree_fault
    assert b"<<<<<<< research-de" in drawn.stored(drawn.twin_bare, CASE)
    assert page_of(drawn) == page_of(drawn, "twin")
    assert "◐ raised-beds" in page_of(drawn) and "✕ raised-beds" not in page_of(drawn)
    assert "<<<<<<<" not in page_of(drawn)
    # saved clean in the twin: the note crosses and the page follows
    drawn.tw.write({CASE: a_case(state="declined")}, "resolved")
    record = drawn.sync()
    assert not record.held and sorted(record.to_source) == [CASE, PAGE]
    assert page_of(drawn) == page_of(drawn, "twin") and "✕ raised-beds" in page_of(drawn)


def test_a_question_that_is_a_marker_line_is_drawn_and_crosses(drawn):
    """The source never receives a line that opens or closes a conflict, and the page is checked
    like any file bound for it. The drawing keeps a note's text on the line it belongs to, so a
    fork whose question holds such a line draws a page the guard lets through."""
    drawn.src.write({"vault/legal/odd.md":
                     '---\nfork: |\n  Which?\n  <<<<<<< mine\noptions: [x]\nstate: open\n---\n'})
    record = drawn.sync()
    assert record.clean, record.dump()
    assert "◇ Which? <<<<<<< mine" in page_of(drawn) == page_of(drawn, "twin")


def test_a_page_that_cannot_be_written_is_turned_away_by_name_and_the_rest_crosses(drawn):
    was = page_of(drawn)
    drawn.tw.write({PAGE: None, PAGE + "/inside.md": "a page in a folder of that name\n",
                    "notes/t.md": "t\n"}, "a folder where the page belongs")
    record = drawn.sync()
    assert record.verdict == "synced" and set(record.refused) == {PAGE, PAGE + "/inside.md"}
    assert "notes/t.md" in record.to_source and not record.tree_fault
    assert page_of(drawn) == was and page_of(drawn, "twin") == ""
    assert drawn.sync().verdict == "idle"                  # named, and not drawn again each pass


# ---- a drawing that fails ------------------------------------------------------------------------

def test_a_drawing_that_fails_costs_the_pass_only_the_page(drawn, monkeypatch):
    was = page_of(drawn)

    def broken(*args, **kwargs):
        raise ZeroDivisionError("a bug in the drawing")
    monkeypatch.setattr(syncmod.tree, "render", broken)
    drawn.tw.write({CASE: a_case(focus=True), "notes/new.md": "n\n"})
    record = drawn.sync()
    assert record.verdict == "synced" and not record.refused
    assert record.tree_fault == "ZeroDivisionError: a bug in the drawing" and not record.clean
    assert sorted(record.to_source) == [CASE, "notes/new.md"] and record.to_twin == []
    assert page_of(drawn) == page_of(drawn, "twin") == was            # each side keeps its page
    assert [n for n in record.notes if "was not drawn" in n and PAGE in n]
    again = drawn.sync()                                   # nothing to carry, and still not drawn
    assert again.verdict == "idle" and again.tree_fault and not again.clean

    monkeypatch.undo()                                     # the drawing mended
    record = drawn.sync()
    assert record.clean and record.to_source == [PAGE] and record.to_twin == [PAGE]
    assert "◀ working on" in page_of(drawn) == page_of(drawn, "twin")


def test_git_failing_under_the_drawing_fails_the_pass_not_the_page(drawn, monkeypatch):
    """Not being able to read the notes is not a page that could not be drawn: nothing is pushed,
    and the pass is tried again like any that git failed."""
    heads = drawn.head(drawn.source_bare), drawn.head(drawn.twin_bare)
    drawn.tw.write({"notes/new.md": "n\n"})

    def no_blobs(oids):
        raise GitError(["cat-file", "--batch"], 128, b"", b"the object store is gone")
    monkeypatch.setattr(drawn.repo, "blobs", no_blobs)
    record = drawn.sync()
    assert record.verdict == "failed" and "object store is gone" in record.reason
    assert not record.tree_fault and drawn.head(drawn.source_bare) == heads[0]


def test_many_blobs_are_read_in_one_command_and_a_missing_one_is_a_fault(drawn):
    repo = drawn.repo
    one, empty, odd = (repo.write_blob(data) for data in (b"one\n", b"", b"\n\x00 two\n\n"))
    assert repo.blobs([one, empty, odd, one]) == {one: b"one\n", empty: b"", odd: b"\n\x00 two\n\n"}
    assert repo.blobs([]) == {}
    with pytest.raises(GitError):
        repo.blobs([one, "0" * 40])                        # git says `missing`: never an empty note
    with pytest.raises(GitError):
        repo.blobs([repo.commit_tree_of(drawn.repo.resolve(STATE_REF))])   # a tree is not a note


# ---- a pass that dies ----------------------------------------------------------------------------

def test_a_redraw_survives_a_pass_that_dies(tmp_path):
    """The page goes to the source with the pass's first push and to the twin with its second;
    killed between any two steps and run again, the pass ends where an undisturbed one ends."""
    def moved(name):
        world = with_cases(fresh(tmp_path, name))
        assert world.sync().clean
        world.tw.write({CASE: a_case(focus=True)}, "working on it")
        world.src.write({"vault/" + FORK: A_FORK.replace("permit]", "permit, both]")})
        return world

    want = settle(moved("clean"))
    assert "◀ working on" in want["source"][PAGE].decode() and "both" in want["source"][PAGE].decode()
    assert want["source"][PAGE] == want["twin"][PAGE] and not want["held"] and not want["refused"]
    died = 0
    for step in STEPS:
        world = moved(step.replace(":", "-"))
        _, hit = run_pass(world, step)
        died += hit
        assert settle(world) == want, f"died at {step}"
        assert world.sync().verdict == "idle"
    assert died == len(STEPS)                              # this flow passes through every step


# ---- what the loop makes of it -------------------------------------------------------------------

AT = "2026-10-04T00:00:02Z"


def passes(*outcomes):
    """Stand-in passes: (verdict, why the page was not drawn, the files written to the source)."""
    queue = list(outcomes)

    def run(repo, vault, trigger):
        verdict, fault, wrote = queue.pop(0)
        record = Record(vault.name, trigger, "2026-10-04T00:00:00Z", ended="2026-10-04T00:00:01Z")
        record.src_after, record.twin_after = "s1", "t1"
        record.verdict, record.tree_fault, record.to_source = verdict, fault, list(wrote)
        if verdict == "failed":
            record.reason = "gitlab did not answer"
        return record
    return run


def a_service(tmp_path, peek, *outcomes):
    def clock():
        return servicemod._epoch(AT)
    service = servicemod.Service(settings(tmp_path, [{**a_vault(), "tree": PAGE}]), peek=peek,
                                 clock=clock, run_sync=passes(*outcomes))
    return service, lambda: servicemod.verdict(service.status_path, clock=clock)


def test_a_page_not_drawn_turns_the_row_red_until_a_pass_draws_it(tmp_path):
    service, verdict = a_service(
        tmp_path, SAME,
        ("idle", "ZeroDivisionError: a bug", []),          # nothing to carry, and no page
        ("failed", "", []),                                # GitLab away: it never got to the drawing
        ("synced", "", [PAGE]))                            # drawn
    service.pass_all("poke")
    assert verdict() == ["research-de:tree-not-drawn"]
    line = (tmp_path / "state" / "records" / "research-de.jsonl").read_text().splitlines()[-1]
    assert "ZeroDivisionError" in line                     # the why stays on the box; the row names none
    service.pass_all("poke")
    assert verdict() == ["research-de:tree-not-drawn"]     # a pass that failed clears nothing
    service.pass_all("sweep")
    assert verdict() == []
    seen = service.vaults["research-de"]
    assert seen["missed"] == 0 and seen["late"] == 0       # it was known to be waiting


def test_a_look_that_finds_only_the_page_to_redraw_counts_no_push(tmp_path):
    """The hourly look counts work it finds on a vault nothing was waiting for as a push never
    heard. A page redrawn while both sides stand where the last pass left them is no push."""
    service, verdict = a_service(tmp_path, SAME, ("idle", "", []), ("synced", "", [PAGE]))
    service.pass_all("poke")
    service.pass_all("sweep")
    seen = service.vaults["research-de"]
    assert seen["missed"] == 0 and seen["late"] == 0 and verdict() == []
    line = (tmp_path / "state" / "records" / "research-de.jsonl").read_text().splitlines()[-1]
    assert "nobody pushed" in line


def test_a_side_that_moved_unannounced_is_a_push_never_heard_though_only_the_page_was_written(tmp_path):
    """Someone wrote on the page and the hook said nothing: the pass replaces the page and writes
    nothing else — and the push was still never heard."""
    service, verdict = a_service(tmp_path, MOVED, ("idle", "", []), ("synced", "", [PAGE]))
    service.pass_all("poke")
    service.pass_all("sweep")
    assert service.vaults["research-de"]["missed"] == 1
    assert verdict() == ["research-de:push-unheard"]


def test_the_service_draws_a_real_vaults_page_and_says_nothing_is_wrong(world):
    with_cases(world)
    cfg = configmod.Config(str(world.tmp / "state"), "silverbullet-sync",
                           "silverbullet-sync@manamesh.org", vaults=[world.vault])
    service = servicemod.Service(cfg)
    record, = service.pass_all("start")
    assert record.clean and PAGE in record.to_twin
    assert service.vaults["research-de"]["tree_fault"] == ""
    assert servicemod.verdict(service.status_path) == []
    assert "◇ Permit or not?" in page_of(world, "twin")


# ---- the setting ---------------------------------------------------------------------------------

@pytest.mark.parametrize("page", ["construction-tree.md", "maps/the tree.md"])
def test_a_tree_page_is_named_by_its_path_from_the_vaults_root(tmp_path, page, capsys):
    cfg = settings(tmp_path, [{**a_vault(), "tree": page}])
    assert cfg.vaults[0].tree == page
    cli.cmd_config(cfg)
    assert f"; draws {page}" in capsys.readouterr().out
    assert settings(tmp_path, [a_vault()]).vaults[0].tree == ""       # and a vault may have none


@pytest.mark.parametrize("page,words", [
    ("tree.txt", "a .md note inside the vault"),
    ("/abs.md", "a .md note inside the vault"),
    ("../up.md", "a .md note inside the vault"),
    ("a//b.md", "a .md note inside the vault"),
    (".hidden/tree.md", "a .md note inside the vault"),
    ("", "a .md note inside the vault"),
    (7, "a .md note inside the vault"),
    ("CONFIG.md", "lies under CONFIG.md, which stays on one side"),
    ("Library/tree.md", "lies under Library, which stays on one side"),
    ("kept/tree.md", "lies under kept, which stays on one side"),
])
def test_a_tree_page_only_one_side_would_hold_is_refused(tmp_path, page, words):
    with pytest.raises(configmod.ConfigError) as refused:
        settings(tmp_path, [{**a_vault(), "tree": page, "source_only": ["kept"]}])
    assert words in str(refused.value)


# ---- the page's two names ------------------------------------------------------------------------

def test_the_page_obsidianai_draws_is_the_page_this_worker_commits():
    """A vault's tree page is named in two files: obsidianai's profile, which draws it for a run
    and never commits it, and this worker's list, which commits it. A profile that names a page
    this worker does not draw leaves the page on `main` to nobody; two different names, or two
    different folders, are two pages. The gate hands this test both files as they ship."""
    import yaml
    shipped = os.environ.get("SILVERBULLET_SYNC_SHIPPED_CONFIG")
    profiles = os.environ.get("SILVERBULLET_SYNC_OBSIDIANAI_PROFILES")
    if not (shipped and profiles):
        pytest.skip("no shipped settings and profiles given (the gate gives them)")
    by_repo = {v.source.url: v for v in configmod.load(shipped).vaults}
    with open(profiles, encoding="utf-8") as fh:
        drawing = [p for p in yaml.safe_load(fh) if p.get("construction_tree")]
    assert drawing, "no profile draws a tree page: this test would hold nothing"
    for profile in drawing:
        vault = by_repo.get(profile["git_url"])
        assert vault is not None and vault.tree, (
            f"obsidianai's profile {profile['id']} draws {profile['construction_tree']} and never "
            "commits it, and no vault of silverbullet-sync's names that page: nobody commits it")
        assert (vault.source.subdir, vault.tree) == (
            profile.get("content_subdir", ""), profile["construction_tree"]), (
            f"{profile['id']}: obsidianai draws {profile.get('content_subdir', '')}/"
            f"{profile['construction_tree']}, silverbullet-sync commits "
            f"{vault.source.subdir}/{vault.tree}")
    for vault in by_repo.values():
        if vault.tree:
            assert any(p["git_url"] == vault.source.url for p in drawing), (
                f"{vault.name}: silverbullet-sync commits {vault.tree}, and obsidianai, which "
                "writes the same repo, would commit over it: its profile names no such page")
