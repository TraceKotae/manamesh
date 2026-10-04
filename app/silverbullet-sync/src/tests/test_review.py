"""Cases an independent review of the sync found on 2026-10-04, one short test each. Every one
failed on the code as it then was, at the line marked; each is a rule the worker now keeps."""
from __future__ import annotations

import os
import subprocess

from sbsync import config as configmod
from sbsync import service as servicemod
from sbsync.sync import Record

from conftest import Writer
from test_sync import INDEX, MARKED, PDF_2, PDF_3, racing


def at_source(world) -> list[bytes]:
    return [world.stored(world.source_bare, "vault/" + p) for p in world.vault_files]


# ---- 1: an edit lost or overwritten ---------------------------------------------------------------

def test_01a_source_pdf_stored_raw_twin_pdf_a_pointer_both_changed(synced, tmp_path):
    raw = Writer(tmp_path, "no-lfs", synced.source_bare, lfs=False).clone()
    raw.write({"vault/laws/law.pdf": PDF_2})          # the source's edit, committed without LFS
    synced.tw.write({"laws/law.pdf": PDF_3})          # the twin's edit, a proper pointer
    record = synced.sync()
    # the copy cannot cross, so the file it belongs to is turned away with it — and named
    assert list(record.refused) == ["laws/law.pdf"]
    assert "the copy that would keep the source's version cannot cross" in record.refused["laws/law.pdf"]
    assert PDF_2 in at_source(synced)                 # FAILED: law.pdf was the twin's pointer
    assert synced.tw.read("laws/law.pdf") == PDF_3    # and the twin keeps its own
    assert not [p for p in synced.twin_files if ".conflicted-" in p]


def test_01b_source_pointer_without_its_object_twin_pointer_both_changed(synced):
    synced.src.write({"vault/laws/law.pdf": PDF_2}, push=False)
    synced.src.git("push", "-q", "--no-verify", "origin", "HEAD:refs/heads/main")
    mine = synced.stored(synced.source_bare, "vault/laws/law.pdf")
    synced.tw.write({"laws/law.pdf": PDF_3})
    synced.sync()
    assert mine in at_source(synced)                  # FAILS


def test_01c_a_copy_name_the_lfs_route_does_not_match(synced):
    synced.src.write({"vault/laws/.pdf": PDF_2})      # `*.pdf` matches; `.pdf.conflicted-…` does not
    synced.sync()
    synced.src.write({"vault/laws/.pdf": PDF_2 + b"source"})
    mine = synced.stored(synced.source_bare, "vault/laws/.pdf")
    synced.tw.write({"laws/.pdf": PDF_3})
    synced.sync()
    assert mine in at_source(synced)                  # FAILS


def test_02_a_merge_reaches_the_source_the_twin_push_loses_the_twin_takes_its_words_back(
        synced, monkeypatch):
    synced.src.write({"vault/index.md": INDEX.replace("line one", "line one, by the source")})
    synced.tw.write({"index.md": INDEX.replace("line three", "line three, typed too soon")})
    racing(synced, monkeypatch, "twin", {"index.md": INDEX}, synced.tw)     # taken back
    record = synced.sync()
    assert record.attempts == 2 and not record.held and not record.refused
    assert b"typed too soon" not in synced.tw.read("index.md")              # FAILS: it is back


def test_02b_same_race_the_twin_types_on(synced, monkeypatch):
    synced.src.write({"vault/index.md": INDEX.replace("line one", "line one, by the source")})
    synced.tw.write({"index.md": INDEX.replace("line three", "line three, by the twin")})
    racing(synced, monkeypatch, "twin",
           {"index.md": INDEX.replace("line three", "line three, by the twin, and more")}, synced.tw)
    record = synced.sync()
    assert not record.held                            # FAILS: the twin clashes with its own words,
    #                                                   shown under the SOURCE's label


def test_03_a_resolution_then_a_second_clash_whose_markers_never_arrive(synced, monkeypatch):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "twin")})
    assert list(synced.sync().held) == ["index.md"]
    synced.tw.write({"index.md": INDEX}, "resolved: neither, the line as it was")
    synced.src.write({"vault/index.md": INDEX.replace("line two", "source, second thought")})
    racing(synced, monkeypatch, "twin", {"notes/b.md": "beta\n"}, synced.tw)   # any push at all
    record = synced.sync()
    assert record.attempts == 2
    assert list(record.held) == ["index.md"]          # FAILS: no clash is shown, and
    assert b"line two\n" in synced.tw.read("index.md")   # the twin's page now says "second thought"


def test_04_markers_of_someone_elses_count_as_the_workers_own_having_arrived(synced, monkeypatch):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "line two, says the source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "line two, says the twin")})
    own = INDEX.replace("line two", "<<<<<<< HEAD\nline two, says the twin\n=======\n"
                                    "line two, typed on the phone\n>>>>>>> origin/main")
    racing(synced, monkeypatch, "twin", {"index.md": own}, synced.tw)   # SilverBullet's own merge
    record = synced.sync()
    # the worker's markers never arrived, so nothing is held: the page is turned away for the
    # markers it does carry, which are not the worker's
    assert not record.held and "did not write" in record.refused["index.md"]
    assert b"says the source" not in synced.tw.read("index.md")          # the twin never saw it
    synced.tw.write({"index.md": INDEX.replace("line two", "line two, typed on the phone")})
    after = synced.sync()
    # cleaned up, the page clashes with the source's line for the first time — and shows it
    assert list(after.held) == ["index.md"]
    assert b"says the source" in synced.src.read("vault/index.md")       # FAILED: overwritten
    assert b"says the source" in synced.tw.read("index.md")


def test_05_a_held_page_renamed_in_the_twin(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "line two, says the source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "line two, says the twin")})
    assert list(synced.sync().held) == ["index.md"]
    page = synced.tw.read("index.md")
    synced.tw.write({"index.md": None, "Start.md": page}, "rename the page")   # or just delete it
    record = synced.sync()
    assert "Start.md" in record.refused               # "markers the worker did not write"
    assert b"".join(at_source(synced)).count(b"says the source") == 1    # FAILS: index.md deleted


def test_06_the_copys_name_reused_and_then_deleted_by_its_own_turn(synced):
    synced.src.write({"vault/data.bin": b"\0 base"})
    synced.sync()
    mine = b"\0 from the source"
    synced.src.write({"vault/data.bin": mine})
    synced.tw.write({"data.bin": b"\0 from the twin"})
    synced.sync()
    beside, = [p for p in synced.twin_files if p.startswith("data.conflicted-")]
    synced.src.write({"vault/data.bin": mine})                       # "mine is the right one"
    synced.tw.write({beside: None, "data.bin": b"\0 from the twin, again"})   # tidies, edits again
    synced.sync()
    assert mine in at_source(synced)                  # FAILS: neither data.bin nor the copy has it


def test_07_source_only_below_a_folder(synced):
    synced.vault.source_only = ["drafts/private"]                    # config.py accepts this
    synced.tw.write({"drafts/private/own.md": "the twin's own\n"})
    synced.sync()
    synced.src.write({"vault/drafts": "a file called drafts\n"})
    record = synced.sync()
    # turned away by name, not by a tree git could not build
    assert record.verdict != "failed" and "drafts" in record.refused
    synced.sync()
    assert synced.src.read("vault/drafts") == b"a file called drafts\n"     # FAILED: deleted


# ---- 2: marker lines in the source ---------------------------------------------------------------

def test_08_a_half_resolved_page(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line two", "line two, says the source")})
    synced.tw.write({"index.md": INDEX.replace("line two", "line two, says the twin")})
    assert list(synced.sync().held) == ["index.md"]
    page = synced.tw.read("index.md").decode()
    half = "".join(line for line in page.splitlines(True)
                   if not line.startswith("<<<<<<<") and "says the source" not in line)
    synced.tw.write({"index.md": half})               # typing stopped here; SilverBullet commits
    synced.sync()
    assert b">>>>>>> SilverBullet" not in synced.src.read("vault/index.md")    # FAILS


def test_08b_a_half_cleaned_page_whose_markers_were_never_the_workers(synced):
    synced.tw.write({"notes/a.md": MARKED})
    assert "notes/a.md" in synced.sync().refused
    synced.tw.write({"notes/a.md": MARKED.replace("<<<<<<< mine\none\n", "")})
    synced.sync()
    assert b">>>>>>> theirs" not in synced.src.read("vault/notes/a.md")        # FAILS


def test_09_a_text_file_larger_than_the_marker_scan(synced):
    rows = "".join(f"row {i:07d} " + "x" * 80 + "\n" for i in range(70000))    # 6.5 MiB
    synced.src.write({"vault/big.csv": rows})
    synced.sync()
    synced.src.write({"vault/big.csv": rows + "appended by the source\n"})
    synced.tw.write({"big.csv": rows + "appended by the twin\n"})
    assert list(synced.sync().held) == ["big.csv"]
    synced.sync()                                     # nobody did anything in between
    assert b"<<<<<<< research-de" not in synced.stored(synced.source_bare, "vault/big.csv")  # FAILS


# ---- 4: what is refused, and what is not ----------------------------------------------------------

def test_11_the_sources_vault_folder_is_moved(synced):
    synced.src.pull()
    synced.src.git("mv", "vault", "notes-moved")
    synced.src.git("commit", "-q", "-m", "restructure")
    synced.src.git("push", "-q", "origin", "HEAD:refs/heads/main")
    before = synced.twin_files
    record = synced.sync()
    assert record.verdict == "refused" and synced.twin_files == before     # FAILS: twin emptied


def test_12_a_source_note_that_really_holds_marker_lines(synced):
    synced.src.write({"vault/notes/git.md": MARKED})
    assert synced.sync().refused == {}                # it crosses, as the ADR says it may
    synced.src.write({"vault/notes/git.md": MARKED + "one more line\n"})
    record = synced.sync()
    assert record.refused == {}                       # FAILS: "markers the worker did not write"
    assert synced.tw.read("notes/git.md") == (MARKED + "one more line\n").encode()


def test_13_one_lfs_object_the_twin_will_not_store(synced):
    synced.src.write({"vault/laws/new.pdf": PDF_2, "vault/notes/a.md": "alpha two\n"})
    store = synced.twin_bare / "lfs" / "objects"
    os.chmod(store, 0o500)
    try:
        record = synced.sync()
    finally:
        os.chmod(store, 0o700)
    assert record.verdict != "failed"                 # FAILED: the whole pass did
    assert synced.stored(synced.twin_bare, "notes/a.md") == b"alpha two\n"
    # the one file whose object the twin would not take is turned away, by name
    assert "could not be uploaded to the twin" in record.refused["laws/new.pdf"]
    assert "laws/new.pdf" not in synced.twin_files


def test_14_an_empty_file_under_an_lfs_route(synced):
    synced.src.write({"vault/laws/empty.pdf": b""})   # git-lfs itself stores an empty file as empty
    assert synced.sync().refused == {}                # FAILS: "the source stores the file itself"


def test_15_a_symlink_and_a_submodule_added_on_one_side(synced):
    synced.src.pull()
    (synced.src.dir / "vault/link").symlink_to("/etc/passwd")
    synced.src.git("add", "vault/link")
    synced.src.git("update-index", "--add", "--cacheinfo",
                   f"160000,{synced.src.git('rev-parse', 'HEAD')},vault/sub")
    synced.src.git("commit", "-q", "-m", "a link and a submodule")
    synced.src.git("push", "-q", "origin", "HEAD:refs/heads/main")
    record = synced.sync()
    assert {"link", "sub"} <= set(record.refused)     # FAILS: both are in record.to_twin


# ---- 5: plain bugs --------------------------------------------------------------------------------

def test_16_a_file_beside_the_vault_under_a_name_git_will_not_index(synced):
    def plumb(*args, data=None):
        return subprocess.run(["git", *args], cwd=synced.src.dir, env=synced.src.env, input=data,
                              capture_output=True, check=True).stdout.decode().strip()
    blob = plumb("hash-object", "-w", "--stdin", data=b"beside the vault\n")
    tree = plumb("mktree", data=(plumb("ls-tree", "HEAD") + f"\n100644 blob {blob}\tgit~1\n").encode())
    commit = plumb("commit-tree", tree, "-p", "HEAD", "-m", "an odd name")
    plumb("push", "-q", "origin", f"{commit}:refs/heads/main")
    synced.tw.write({"notes/b.md": "beta\n"})
    record = synced.sync()
    assert record.to_source == ["notes/b.md"]
    assert "git~1" in synced.files(synced.source_bare)     # FAILS: the worker's commit dropped it


def test_18_the_record_after_a_twin_push_that_lost(synced, monkeypatch):
    synced.tw.write({"notes/b.md": "beta from the twin\n"})
    synced.src.write({"vault/notes/a.md": "alpha two\n"}, "an edit by obsidianai")
    racing(synced, monkeypatch, "twin", {"notes/c.md": "gamma\n"}, synced.tw)
    before = synced.head(synced.source_bare)
    record = synced.sync()
    assert synced.src.read("vault/notes/b.md") == b"beta from the twin\n"   # it did get there
    body = synced.log(synced.twin_bare, "%b")
    assert "an edit by obsidianai" in body            # FAILED (ADR-0092, decision 9)
    assert "sync:" not in body                        # the worker's own first commit is not listed
    assert "notes/b.md" in record.to_source and record.src_before == before     # FAILED too


def test_a_text_too_large_to_read_is_handled_like_a_pdf(synced, monkeypatch):
    """Past the size the worker reads for markers it never writes any: such a file is not merged
    by lines, so no file exists that carries the worker's markers where it cannot find them."""
    from sbsync import content
    monkeypatch.setattr(content, "TEXT_MAX", 64)
    long = "a line of an export\n" * 8
    synced.src.write({"vault/export.csv": long})
    synced.sync()
    synced.src.write({"vault/export.csv": long + "by the source\n"})
    synced.tw.write({"export.csv": long + "by the twin\n"})
    record = synced.sync()
    assert not record.held and not record.refused
    beside, = [p for p in synced.twin_files if p.startswith("export.conflicted-")]
    assert synced.src.read("vault/export.csv") == (long + "by the twin\n").encode()
    assert synced.src.read("vault/" + beside) == (long + "by the source\n").encode()
    assert not any(b"<<<<<<<" in blob for blob in at_source(synced))


def test_a_tree_git_did_not_build_as_asked_is_an_error_not_a_record(synced):
    """git's index turns a file into a folder of its name without a word. The worker reads every
    tree it builds back, and a tree that is not the one it asked for stops the pass."""
    import pytest
    from sbsync.git import Entry, GitError
    blob = synced.repo.write_blob(b"x\n")
    with pytest.raises(GitError, match="not the tree it was given"):
        synced.repo.write_tree({"a": Entry("100644", blob), "a/b.md": Entry("100644", blob)})


def test_19_a_file_carried_once_its_lfs_object_arrived_counts_as_a_push_never_heard(tmp_path):
    def run(repo, vault, trigger, queue=[("idle", {"laws/ghost.pdf": "its object could not be fetched"}),
                                         ("synced", {})]):
        record = Record(vault.name, trigger, "t0", ended="t1")
        record.verdict, record.refused = queue.pop(0)
        return record
    raw = {"state_dir": str(tmp_path / "state"), "identity": {"name": "n", "email": "e@x"},
           "vaults": [{"name": "v", "source": {"url": "file:///a.git", "subdir": "vault"},
                       "twin": {"url": "file:///b.git"}}]}
    service = servicemod.Service(configmod.parse(raw), run_sync=run)
    service.pass_all("poke")        # the pointer is turned away: its object is not uploaded yet
    service.pass_all("sweep")       # an LFS upload fires no push hook; the hourly look carries it
    assert service.vaults["v"]["missed"] == 0         # FAILS: counted as a push never heard
