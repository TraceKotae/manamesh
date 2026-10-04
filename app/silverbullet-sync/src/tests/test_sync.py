"""The sync, case by case, on throwaway repositories with real git and real git-lfs.

Each test is one thing a writer can do to a vault or its twin and what both sides must hold
afterwards. Two things are asserted throughout, whatever the case: the source never receives
conflict markers, and nothing a writer wrote is gone.
"""
from __future__ import annotations

import hashlib
import subprocess

import pytest

import sbsync.sync as syncmod
from sbsync import content
from sbsync.git import PushRejected
from sbsync.sync import STATE_REF

PDF_1 = b"%PDF-1.4 the law, first edition\n" + bytes(range(256))
PDF_2 = b"%PDF-1.4 the law, second edition\n" + bytes(range(255, -1, -1))
PDF_3 = b"%PDF-1.4 the law, a third reading\n" + bytes(range(256)) * 2
INDEX = "# Research\n\nline one\nline two\nline three\n"


def pointer_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_pointer(stored: bytes | None) -> bool:
    return stored is not None and content.parse_pointer(stored) is not None


# ---- the first pass, and the pass with nothing to do ---------------------------------------------

def test_the_first_pass_fills_the_twin_and_leaves_the_source_alone(world):
    before = world.head(world.source_bare)
    record = world.sync()
    assert record.verdict == "synced" and not record.refused and not record.held
    assert world.head(world.source_bare) == before          # nothing to give the source
    assert world.equal()
    assert set(record.to_twin) == {"index.md", "notes/a.md", "laws/law.pdf"}
    # the PDF crossed as a pointer AND as its object: a fresh reader of the twin gets the file
    assert is_pointer(world.stored(world.twin_bare, "laws/law.pdf"))
    assert world.tw.read("laws/law.pdf") == PDF_1
    # the twin's own files are still its own
    assert world.tw.read("CONFIG.md") == b"space settings\n"
    assert world.tw.read("Library/own.md") == b"a library page\n"


def test_a_pass_with_nothing_to_do_writes_nothing(synced):
    heads = synced.head(synced.source_bare), synced.head(synced.twin_bare)
    state = synced.repo.resolve(STATE_REF)
    record = synced.sync()
    assert record.verdict == "idle" and record.to_source == [] and record.to_twin == []
    assert (synced.head(synced.source_bare), synced.head(synced.twin_bare)) == heads
    assert synced.repo.resolve(STATE_REF) == state          # not even the worker's own record


def test_a_twin_that_has_no_commit_yet_is_started_by_the_worker(tmp_path):
    from conftest import World
    world = World(tmp_path, twin_born=False)
    record = world.sync()
    # the notes cross; the PDF does not, because an unborn twin has no .gitattributes to route it
    assert record.verdict == "synced"
    assert set(record.to_twin) == {"index.md", "notes/a.md"}
    assert "laws/law.pdf" in record.refused and "Git LFS pointer" in record.refused["laws/law.pdf"]
    assert world.stored(world.twin_bare, "index.md") == INDEX.encode()


# ---- one side changes ---------------------------------------------------------------------------

def test_an_edit_in_the_source_reaches_the_twin(synced):
    synced.src.write({"vault/notes/a.md": "alpha, edited by obsidianai\n"})
    record = synced.sync()
    assert record.to_twin == ["notes/a.md"] and record.to_source == []
    assert synced.tw.read("notes/a.md") == b"alpha, edited by obsidianai\n"
    assert synced.equal()


def test_an_edit_in_the_twin_reaches_the_source_and_only_its_vault(synced):
    synced.tw.write({"notes/a.md": "alpha, edited in SilverBullet\n", "CONFIG.md": "changed\n"})
    record = synced.sync()
    assert record.to_source == ["notes/a.md"] and record.to_twin == []
    assert synced.src.read("vault/notes/a.md") == b"alpha, edited in SilverBullet\n"
    # the twin's own file did not cross, and nothing beside the vault moved
    assert "CONFIG.md" not in synced.vault_files
    assert synced.src.read("CLAUDE.md") == b"the assistant's rules\n"
    assert synced.src.git("diff", "--name-only", "HEAD~1", "HEAD") == "vault/notes/a.md"
    assert synced.equal()


def test_new_and_deleted_and_renamed_files_follow_either_way(synced):
    synced.src.write({"vault/notes/new.md": "from the source\n", "vault/notes/a.md": None})
    synced.tw.write({"cases/case-one.md": "from the twin\n"})
    record = synced.sync()
    assert not record.refused
    assert synced.equal()
    assert set(synced.twin_files) == {"index.md", "notes/new.md", "laws/law.pdf",
                                      "cases/case-one.md"}
    # a rename is a delete and an add; the twin moves a page, the source follows
    synced.tw.write({"cases/case-one.md": None, "cases/case-1.md": "from the twin\n"})
    synced.sync()
    assert "cases/case-1.md" in synced.vault_files and "cases/case-one.md" not in synced.vault_files
    assert synced.equal()


# ---- both sides change ---------------------------------------------------------------------------

def test_different_files_on_each_side_both_cross_in_one_pass(synced):
    synced.src.write({"vault/notes/a.md": "alpha from the source\n"})
    synced.tw.write({"notes/b.md": "beta from the twin\n"})
    record = synced.sync()
    assert record.to_source == ["notes/b.md"] and record.to_twin == ["notes/a.md"]
    assert synced.equal()


def test_different_lines_of_one_file_are_merged(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line one", "line one, by the source")})
    synced.tw.write({"index.md": INDEX.replace("line three", "line three, by the twin")})
    record = synced.sync()
    assert not record.held and not record.refused
    want = INDEX.replace("line one", "line one, by the source").replace(
        "line three", "line three, by the twin").encode()
    assert synced.src.read("vault/index.md") == want
    assert synced.tw.read("index.md") == want
    assert synced.equal()


def test_the_same_line_puts_markers_in_the_twin_and_never_in_the_source(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "line two, says the source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "line two, says the twin")})
    source_before = synced.head(synced.source_bare)
    record = synced.sync()
    assert list(record.held) == ["index.md"] and record.verdict == "synced"
    page = synced.tw.read("index.md").decode()
    assert "<<<<<<< research-de" in page and ">>>>>>> SilverBullet" in page
    assert "says the source" in page and "says the twin" in page
    # the source: untouched, its own line still there
    assert synced.head(synced.source_bare) == source_before
    assert b"says the source" in synced.src.read("vault/index.md")
    # a held file does not make the worker commit again and again
    heads = synced.head(synced.source_bare), synced.head(synced.twin_bare)
    again = synced.sync()
    assert again.verdict == "idle" and list(again.held) == ["index.md"]
    assert (synced.head(synced.source_bare), synced.head(synced.twin_bare)) == heads
    # Daniel resolves it in the page; the resolution is what the source gets
    resolved = INDEX.replace("line two", "line two, says the source and the twin")
    synced.tw.write({"index.md": resolved})
    done = synced.sync()
    assert not done.held and done.to_source == ["index.md"]
    assert synced.src.read("vault/index.md") == resolved.encode()
    assert synced.equal()


def test_a_held_file_lets_everything_else_through(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "source"),
                      "vault/notes/a.md": "alpha two\n"})
    synced.tw.write({"index.md": INDEX.replace("line two", "twin"), "notes/b.md": "beta\n"})
    record = synced.sync()
    assert list(record.held) == ["index.md"]
    assert synced.tw.read("notes/a.md") == b"alpha two\n"
    assert synced.src.read("vault/notes/b.md") == b"beta\n"


def test_an_edit_made_in_the_source_while_a_file_is_held_survives_the_resolution(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "twin")})
    assert list(synced.sync().held) == ["index.md"]
    # obsidianai keeps working on the note: another line, far from the clash
    synced.src.write({"vault/index.md": INDEX.replace("line two", "source") + "\na new last line\n"})
    assert list(synced.sync().held) == ["index.md"]
    # the twin still shows the clash as it was; Daniel resolves it there
    synced.tw.write({"index.md": INDEX.replace("line two", "resolved")})
    done = synced.sync()
    assert not done.held
    final = synced.src.read("vault/index.md").decode()
    assert "resolved" in final and "a new last line" in final      # both, neither lost
    assert synced.equal()


def test_resolving_by_taking_the_twins_old_text_is_a_resolution_not_a_new_clash(synced):
    twin_version = INDEX.replace("line two", "twin")
    synced.src.write({"vault/index.md": INDEX.replace("line two", "source")})
    synced.tw.write({"index.md": twin_version})
    assert list(synced.sync().held) == ["index.md"]
    synced.tw.write({"index.md": twin_version}, "take mine")        # exactly what it had before
    done = synced.sync()
    assert not done.held
    assert synced.src.read("vault/index.md") == twin_version.encode()
    assert synced.sync().verdict == "idle"


def test_an_edit_beats_a_delete_whichever_side_deleted(synced):
    synced.src.write({"vault/notes/a.md": None})
    synced.tw.write({"notes/a.md": "alpha, still being written\n"})
    record = synced.sync()
    assert any("edit was kept over a delete" in n for n in record.notes)
    assert synced.src.read("vault/notes/a.md") == b"alpha, still being written\n"
    synced.tw.write({"index.md": None})
    synced.src.write({"vault/index.md": INDEX + "more\n"})
    synced.sync()
    assert synced.tw.read("index.md") == (INDEX + "more\n").encode()
    assert synced.equal()


# ---- files that are not merged by lines ----------------------------------------------------------

def test_a_pdf_crosses_each_way_with_its_object(synced):
    synced.src.write({"vault/laws/new.pdf": PDF_2})
    synced.sync()
    assert is_pointer(synced.stored(synced.twin_bare, "laws/new.pdf"))
    assert synced.tw.read("laws/new.pdf") == PDF_2
    synced.tw.write({"laws/dropped.pdf": PDF_3})
    record = synced.sync()
    assert record.to_source == ["laws/dropped.pdf"]
    assert is_pointer(synced.stored(synced.source_bare, "vault/laws/dropped.pdf"))
    assert synced.src.read("vault/laws/dropped.pdf") == PDF_3
    assert synced.equal()


def test_a_pdf_changed_on_both_sides_keeps_the_twins_and_gets_the_sources_beside_it(synced):
    synced.src.write({"vault/laws/law.pdf": PDF_2})
    synced.tw.write({"laws/law.pdf": PDF_3})
    source_pointer = synced.stored(synced.source_bare, "vault/laws/law.pdf")
    record = synced.sync()
    assert not record.held and not record.refused
    beside = [p for p in synced.twin_files if ".conflicted-" in p]
    assert len(beside) == 1 and beside[0].startswith("laws/law.conflicted-") \
        and beside[0].endswith(".pdf")
    for reader, root in ((synced.src, "vault/"), (synced.tw, "")):
        assert reader.read(root + "laws/law.pdf") == PDF_3          # the twin's keeps the name
        assert reader.read(root + beside[0]) == PDF_2               # the source's, beside it
    # pointers stayed pointers: no line of a merge inside one
    assert synced.stored(synced.twin_bare, beside[0]) == source_pointer
    assert synced.equal() and synced.sync().verdict == "idle"


def test_a_plain_binary_file_changed_on_both_sides_follows_the_same_rule(synced):
    synced.src.write({"vault/data.bin": b"\0\1\2 base"})
    synced.sync()
    synced.src.write({"vault/data.bin": b"\0\1\2 from the source"})
    synced.tw.write({"data.bin": b"\0\1\2 from the twin"})
    synced.sync()
    beside = [p for p in synced.twin_files if p.startswith("data.conflicted-")]
    assert len(beside) == 1
    assert synced.src.read("vault/data.bin") == b"\0\1\2 from the twin"
    assert synced.src.read("vault/" + beside[0]) == b"\0\1\2 from the source"
    assert synced.equal()


def test_a_pointer_without_its_object_is_turned_away_and_the_rest_crosses(synced):
    # someone pushes the pointer and never uploads the file: --no-verify skips the LFS hook
    synced.src.write({"vault/laws/ghost.pdf": PDF_2, "vault/notes/a.md": "alpha three\n"},
                     push=False)
    synced.src.git("push", "-q", "--no-verify", "origin", "HEAD:refs/heads/main")
    record = synced.sync()
    assert "object could not be fetched from the source" in record.refused["laws/ghost.pdf"]
    assert "laws/ghost.pdf" not in synced.twin_files
    assert synced.tw.read("notes/a.md") == b"alpha three\n"          # the rest went through
    assert not record.clean
    # the object arrives; the next pass carries the file
    synced.src.git("lfs", "push", "--all", "origin")
    assert synced.sync().refused == {}
    assert synced.tw.read("laws/ghost.pdf") == PDF_2


def test_a_file_stored_raw_where_lfs_is_required_is_turned_away(synced, tmp_path):
    from conftest import Writer
    # a SilverBullet whose git has lost its LFS settings commits the PDF itself
    raw = Writer(tmp_path, "raw-writer", synced.twin_bare, lfs=False).clone()
    raw.write({"laws/raw.pdf": PDF_2, "notes/b.md": "beta\n"})
    assert synced.stored(synced.twin_bare, "laws/raw.pdf") == PDF_2
    record = synced.sync()
    assert "stores the file itself" in record.refused["laws/raw.pdf"]
    assert "laws/raw.pdf" not in synced.vault_files
    assert synced.src.read("vault/notes/b.md") == b"beta\n"


def test_a_pointer_the_other_side_does_not_route_to_lfs_is_turned_away(synced):
    # the source routes zips through LFS; the twin's .gitattributes does not know them
    synced.src.write({".gitattributes": "*.pdf filter=lfs diff=lfs merge=lfs -text\n"
                                        "*.png filter=lfs diff=lfs merge=lfs -text\n"
                                        "*.zip filter=lfs diff=lfs merge=lfs -text\n",
                      "vault/pack.zip": b"PK\3\4 a zip"})
    record = synced.sync()
    assert "does not send this path through Git LFS" in record.refused["pack.zip"]
    assert "pack.zip" not in synced.twin_files


def test_line_ends_and_bytes_cross_as_they_are(synced):
    crlf = b"one\r\ntwo\r\n"
    synced.src.write({"vault/notes/windows.md": crlf, "vault/notes/empty.md": b""})
    synced.sync()
    assert synced.stored(synced.twin_bare, "notes/windows.md") == crlf
    assert synced.stored(synced.twin_bare, "notes/empty.md") == b""
    assert synced.vault_files == synced.twin_files                    # the same objects


def test_awkward_names_cross(synced):
    names = {"vault/notes/Über Größe.md": "umlauts\n", "vault/notes/[ab].md": "brackets\n",
             "vault/notes/a b  c.md": "spaces\n", "vault/-dash.md": "a dash first\n",
             "vault/notes/100%.md": "percent\n"}
    synced.src.write(names)
    record = synced.sync()
    assert not record.refused
    for path, text in names.items():
        assert synced.tw.read(path[len("vault/"):]) == text.encode()
    # a name that reads like a pattern is a name: [ab].md is not a.md
    assert synced.tw.read("notes/a.md") == b"alpha\n"
    assert synced.equal()


def test_the_executable_bit_crosses(synced):
    synced.src.write({"vault/run.sh": "#!/bin/sh\n"}, push=False)
    synced.src.git("update-index", "--chmod=+x", "vault/run.sh")
    synced.src.git("commit", "-q", "--amend", "-m", "a script")
    synced.src.git("push", "-q", "origin", "HEAD:refs/heads/main")
    synced.sync()
    assert synced.repo.flat(synced.repo.commit_tree_of(synced.head(synced.twin_bare)))[0][
        "run.sh"].mode == "100755"


# ---- names that are one side's own ---------------------------------------------------------------

def test_the_twins_own_names_never_reach_the_source_and_the_sources_never_the_twin(synced):
    synced.tw.write({"Library/own.md": "changed\n", "Library/new.md": "new\n",
                     ".gitattributes": "*.pdf filter=lfs diff=lfs merge=lfs -text\n"
                                       "*.png filter=lfs diff=lfs merge=lfs -text\n# twin\n"})
    synced.src.write({"CLAUDE.md": "new rules\n", "README.md": "beside the vault\n"})
    record = synced.sync()
    assert record.verdict == "idle"
    assert not any(p.startswith("Library/") for p in synced.vault_files)
    assert "README.md" not in synced.files(synced.twin_bare)
    assert synced.stored(synced.source_bare, ".gitattributes").count(b"twin") == 0


def test_a_source_file_under_a_name_the_twin_keeps_is_named_and_stays(synced):
    synced.src.write({"vault/Library/mine.md": "a note of the vault's\n"})
    record = synced.sync()
    assert "keeps the name 'Library' for itself" in record.refused["Library/mine.md"]
    assert synced.tw.read("Library/mine.md") is None
    assert synced.src.read("vault/Library/mine.md") == b"a note of the vault's\n"
    assert synced.tw.read("Library/own.md") == b"a library page\n"


def test_a_path_declared_the_sources_own_stays_on_each_side(synced):
    synced.vault.source_only = [".obsidian"]
    synced.src.write({"vault/.obsidian/app.json": "{}\n"})
    synced.tw.write({".obsidian/other.json": "{}\n"})
    record = synced.sync()
    assert record.verdict == "idle" and not record.refused
    assert ".obsidian/app.json" not in synced.files(synced.twin_bare)
    assert ".obsidian/other.json" not in synced.vault_files


# ---- what must not cross -------------------------------------------------------------------------

MARKED = "intro\n<<<<<<< mine\none\n=======\ntwo\n>>>>>>> theirs\noutro\n"


def test_markers_typed_or_left_in_a_twin_page_never_reach_the_source(synced):
    synced.tw.write({"notes/a.md": MARKED, "notes/b.md": "beta\n"})
    record = synced.sync()
    assert "conflict markers" in record.refused["notes/a.md"]
    assert synced.src.read("vault/notes/a.md") == b"alpha\n"
    assert synced.src.read("vault/notes/b.md") == b"beta\n"
    synced.tw.write({"notes/a.md": "alpha, cleaned up\n"})
    assert synced.sync().refused == {}
    assert synced.src.read("vault/notes/a.md") == b"alpha, cleaned up\n"


def test_control_without_the_marker_check_the_same_page_does_reach_the_source(synced, monkeypatch):
    """The fixture can show the fault the test above guards against."""
    monkeypatch.setattr(content, "has_markers", lambda data: False)
    synced.tw.write({"notes/a.md": MARKED})
    synced.sync()
    assert synced.src.read("vault/notes/a.md") == MARKED.encode()


def test_the_last_check_turns_markers_away_from_the_source_whatever_let_them_through(synced):
    """The check on what is bound for the source, asked alone: it does not rest on the checks
    before it having caught the page."""
    from sbsync.git import Entry
    from sbsync.sync import Record, _Pass
    repo = synced.repo
    marked = Entry("100644", repo.write_blob(MARKED.encode()))
    plain = Entry("100644", repo.write_blob(b"a plain note\n"))
    tree = repo.commit_tree_of(synced.head(synced.source_bare))
    guard = _Pass(repo, synced.vault, Record("research-de", "test", ""), {})._guard
    new = {"notes/x.md": marked, "notes/y.md": plain}
    assert list(guard(new, {}, tree, "vault/", "source", "twin")) == ["notes/x.md"]
    assert guard(new, {}, tree, "", "twin", "source") == {}        # the twin may hold markers


def test_markers_that_never_reached_the_twin_are_not_read_as_a_resolution(synced, monkeypatch):
    """Both sides changed one line; the worker's push of the markers loses a race. The twin's
    page has no markers — because it never got them, not because Daniel resolved anything."""
    synced.src.write({"vault/index.md": INDEX.replace("line two", "line two, says the source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "line two, says the twin")})
    racing(synced, monkeypatch, "twin", {"notes/b.md": "beta, pushed mid-pass\n"}, synced.tw)
    record = synced.sync()
    assert record.attempts == 2 and list(record.held) == ["index.md"]
    assert b"says the source" in synced.src.read("vault/index.md")
    assert "<<<<<<< research-de" in synced.tw.read("index.md").decode()
    assert synced.src.read("vault/notes/b.md") == b"beta, pushed mid-pass\n"


def test_a_file_on_one_side_and_a_folder_of_that_name_on_the_other_are_both_turned_away(synced):
    synced.src.write({"vault/topic": "a file\n", "vault/notes/a.md": "alpha two\n"})
    synced.tw.write({"topic/page.md": "a page in a folder\n"})
    record = synced.sync()
    assert set(record.refused) == {"topic", "topic/page.md"}
    assert synced.tw.read("notes/a.md") == b"alpha two\n"
    assert synced.src.read("vault/topic") == b"a file\n"
    assert synced.tw.read("topic/page.md") == b"a page in a folder\n"


def test_a_symlink_changed_on_both_sides_is_turned_away(synced):
    for writer, root, target in ((synced.src, "vault/", "notes/a.md"), (synced.tw, "", "index.md")):
        writer.pull()
        (writer.dir / (root + "link")).symlink_to(target)
        writer.git("add", root + "link")
        writer.git("commit", "-q", "-m", "a link")
        writer.git("push", "-q", "origin", "HEAD:refs/heads/main")
    record = synced.sync()
    assert "not a plain file" in record.refused["link"]


# ---- the worker against other writers ------------------------------------------------------------

def racing(world, monkeypatch, remote: str, files: dict, writer) -> None:
    """Have `writer` push `files` just before the worker's first push to `remote`."""
    real, fired = world.repo.push, []

    def push(name, commit, branch):
        if name == remote and not fired:
            fired.append(True)
            writer.write(files, "pushed while the worker worked")
        return real(name, commit, branch)

    monkeypatch.setattr(world.repo, "push", push)


def test_a_push_that_loses_a_race_is_run_again_and_nothing_is_lost(synced, monkeypatch):
    synced.tw.write({"notes/b.md": "beta from the twin\n"})
    racing(synced, monkeypatch, "source", {"vault/notes/c.md": "gamma, pushed mid-pass\n"},
           synced.src)
    record = synced.sync()
    assert record.attempts == 2 and record.verdict == "synced"
    assert synced.src.read("vault/notes/b.md") == b"beta from the twin\n"
    assert synced.tw.read("notes/c.md") == b"gamma, pushed mid-pass\n"
    assert synced.equal()


def test_a_twin_push_that_loses_a_race_does_not_cost_the_sources_edit(synced, monkeypatch):
    """The source changed a line; while the worker carried it over, SilverBullet changed the same
    line. The second attempt must see two changes, not one."""
    synced.src.write({"vault/index.md": INDEX.replace("line two", "line two, says the source")})
    racing(synced, monkeypatch, "twin",
           {"index.md": INDEX.replace("line two", "line two, says the twin")}, synced.tw)
    record = synced.sync()
    assert record.attempts == 2
    assert list(record.held) == ["index.md"]                 # a clash, shown in the twin
    assert b"says the source" in synced.src.read("vault/index.md")
    assert "says the source" in synced.tw.read("index.md").decode()


def test_control_a_base_that_moves_before_the_twin_has_the_change_loses_the_edit(synced, monkeypatch):
    """The fault the test above guards against, made on purpose: treat the pass as agreed the
    moment the source is done, and the twin's later change reads as the only one."""
    monkeypatch.setattr(syncmod, "_after_source", lambda base, a, s_new, t: dict(s_new))
    synced.src.write({"vault/index.md": INDEX.replace("line two", "line two, says the source")})
    racing(synced, monkeypatch, "twin",
           {"index.md": INDEX.replace("line two", "line two, says the twin")}, synced.tw)
    synced.sync()
    assert b"says the source" not in synced.src.read("vault/index.md")    # the edit is gone


def test_a_side_that_keeps_moving_ends_the_pass_as_deferred(synced, monkeypatch):
    synced.tw.write({"notes/b.md": "beta\n"})
    monkeypatch.setattr(synced.repo, "push",
                        lambda *a: (_ for _ in ()).throw(PushRejected("fetch first")))
    record = synced.sync()
    assert record.verdict == "deferred" and record.attempts == 3
    assert "notes/b.md" not in synced.vault_files


def test_a_push_the_remote_refuses_is_a_failure_named_in_its_own_words(synced):
    hook = synced.source_bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'GitLab: You are not allowed to push code to protected "
                    "branches on this project.' >&2\nexit 1\n")
    hook.chmod(0o755)
    synced.tw.write({"notes/b.md": "beta\n"})
    record = synced.sync()
    assert record.verdict == "failed" and record.attempts == 1
    assert "not allowed to push code to protected branches" in record.reason


def test_the_workers_commits_say_whose_work_they_carry(synced):
    synced.tw.write({"notes/b.md": "beta\n"}, "Update b.md")
    synced.tw.write({"notes/c.md": "gamma\n"}, "Create c.md")
    synced.sync()
    author, subject = synced.log(synced.source_bare, "%an <%ae>|%s").split("|")
    assert author == "silverbullet-sync <silverbullet-sync@manamesh.org>"
    assert subject == "sync: 2 files from SilverBullet"
    body = synced.log(synced.source_bare, "%b")
    assert "SilverBullet: Update b.md" in body and "SilverBullet: Create c.md" in body
    assert f"Synced-from: {synced.head(synced.twin_bare)}" in body
    assert "notes/b.md" in body and "notes/c.md" in body
    # its own commit on the other side is not listed back to it
    synced.src.write({"vault/notes/a.md": "alpha two\n"}, "an edit by obsidianai")
    synced.sync()
    body = synced.log(synced.twin_bare, "%b")
    assert "obsidianai: an edit by obsidianai" in body and "sync:" not in body


def test_the_record_says_who_wrote_each_side(synced):
    synced.tw.write({"notes/b.md": "beta\n"})
    synced.tw.write({"notes/c.md": "gamma\n"})
    record = synced.sync()
    assert record.seen["twin"] == {"commits": 2, "merges": 0, "authors": {"SilverBullet": 2}}


# ---- when something is wrong with a side, or with the worker's memory ---------------------------

def test_a_twin_whose_history_was_replaced_is_not_read_as_every_file_deleted(synced):
    synced.tw.git("checkout", "-q", "--orphan", "fresh")
    synced.tw.git("rm", "-q", "-rf", ".")
    (synced.tw.dir / "index.md").write_text("a new beginning\n")
    synced.tw.git("add", "index.md")
    synced.tw.git("commit", "-q", "-m", "start over")
    synced.tw.git("push", "-q", "--force", "origin", "HEAD:refs/heads/main")
    before = synced.vault_files
    record = synced.sync()
    assert record.verdict == "refused" and "was rewritten" in record.reason
    assert synced.vault_files == before


def test_a_twin_whose_branch_is_gone_is_refused(synced):
    subprocess.run(["git", "--git-dir", str(synced.twin_bare), "update-ref", "-d",
                    "refs/heads/main"], check=True)
    record = synced.sync()
    assert record.verdict == "refused" and "branch is gone" in record.reason


def test_a_pass_that_would_empty_the_sources_vault_is_refused(synced):
    synced.tw.write({"index.md": None, "notes/a.md": None, "laws/law.pdf": None}, "delete it all")
    before = synced.vault_files
    record = synced.sync()
    assert record.verdict == "refused" and "empty" in record.reason
    assert synced.vault_files == before


def test_losing_the_workers_memory_costs_no_edit(synced):
    synced.src.write({"vault/notes/a.md": "alpha, edited\n", "vault/notes/gone.md": "x\n"})
    synced.sync()
    synced.src.write({"vault/notes/gone.md": None})
    synced.tw.write({"notes/b.md": "beta\n"})
    synced.repo.run("update-ref", "-d", STATE_REF)                    # the memory is gone
    record = synced.sync()
    assert record.verdict == "synced" and not record.refused
    assert synced.src.read("vault/notes/b.md") == b"beta\n"
    assert synced.tw.read("notes/a.md") == b"alpha, edited\n"
    # the price, as documented: a file deleted on one side while the memory was lost comes back
    assert synced.src.read("vault/notes/gone.md") == b"x\n"
    assert synced.equal() and synced.sync().verdict == "idle"


def test_losing_the_memory_while_a_file_is_held_never_nests_markers_or_drops_a_side(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "twin")})
    assert list(synced.sync().held) == ["index.md"]
    page = synced.tw.read("index.md")
    synced.repo.run("update-ref", "-d", STATE_REF)
    record = synced.sync()
    assert "conflict markers the worker did not write" in record.refused["index.md"]
    assert synced.tw.read("index.md") == page                          # not merged a second time
    assert b"source" in synced.src.read("vault/index.md")
    # resolved in the twin: with the memory gone the two versions clash once more — the price —
    # and still neither is lost
    synced.tw.write({"index.md": INDEX.replace("line two", "resolved")})
    again = synced.sync()
    assert list(again.held) == ["index.md"]
    assert synced.tw.read("index.md").count(b"<<<<<<<") == 1
    assert b"source" in synced.src.read("vault/index.md")


def test_a_memory_that_is_there_and_cannot_be_read_fails_the_pass(synced):
    tree = synced.repo.commit_tree_of(synced.repo.resolve(STATE_REF))
    synced.repo.run("update-ref", STATE_REF, synced.repo.commit(tree, [], "not json\n"))
    synced.tw.write({"notes/b.md": "beta\n"})
    record = synced.sync()
    assert record.verdict == "failed" and "state cannot be read" in record.reason
    assert "notes/b.md" not in synced.vault_files


def test_a_source_that_does_not_answer_is_a_failure_not_an_empty_vault(synced):
    synced.vault.source.url = f"file://{synced.tmp}/nowhere.git"
    record = synced.sync()
    assert record.verdict == "failed"
    assert synced.files(synced.twin_bare)                               # the twin kept its files


@pytest.mark.parametrize("data,want", [
    (b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"a" * 64 + b"\nsize 12\n", True),
    (b"version https://git-lfs.github.com/spec/v1\noid sha256:short\nsize 12\n", False),
    (b"oid sha256:" + b"a" * 64 + b"\nsize 12\n", False),
    (b"version https://git-lfs.github.com/spec/v1\n" + b"x" * 2000, False),
])
def test_what_counts_as_a_pointer(data, want):
    assert (content.parse_pointer(data) is not None) is want


@pytest.mark.parametrize("text,want", [
    (MARKED, True),
    ("<<<<<<< only an opening line\n", True),                   # one line is enough:
    ("two\n=======\n>>>>>>> a page half cleaned up\n", True),    # a half-resolved page is not clean
    ("<<<<<<< a\r\none\r\n=======\r\ntwo\r\n>>>>>>> b\r\n", True),
    ("A heading\n=======\n\ntext\n", False),                    # Markdown underlines a heading so
    ("a line with <<<<<<< inside it\nand >>>>>>> too\n", False),
    ("<<<<<<<no space after it\n>>>>>>>\n", False),
])
def test_what_counts_as_conflict_markers(text, want):
    assert content.has_markers(text.encode()) is want
