"""Code reaches a twin from SilverBullet alone (ADR-0092 decision 5, amended).

SilverBullet runs what it finds in a space's files — a `space-lua` block, an inline `${…}`, a
`space-style` block, a file named `*.plug.js` — in the browser of whoever opens the space. A vault's
repo is written by obsidianai's agent, by Obsidian and by anyone who pushes it, and the worker
carries its files into the twin, which the space is a clone of. So a file bound for the twin is
turned away when it carries code the twin's own files do not already hold, byte for byte; what
goes the other way is never asked.

Each test is one way code could arrive and what both sides hold afterwards. What counts as code
is content.py's, and the spellings at the end are the ones SilverBullet's own client was fired
with (checks.silverbullet-code, app/silverbullet/tools/code-check.py).
"""
from __future__ import annotations

import pytest

from sbsync import content
from sbsync.git import Entry
from sbsync.sync import STATE_REF, Record, _Pass

from test_sync import INDEX
from test_tree_page import FORK, PAGE, page_of

BLOCK = "```space-lua\nfunction hello() return 1 end\n```\n"
STYLE = "```space-style\nhtml { --tint: red; }\n```\n"
PAGE_WITH_BLOCK = "alpha\n\n" + BLOCK + "\nomega\n"
ONLY = "code reaches the twin only from SilverBullet"


# ---- from the source: turned away, alone ---------------------------------------------------------

def test_a_space_lua_block_written_in_the_source_is_turned_away_and_the_rest_crosses(synced):
    synced.src.write({"vault/notes/a.md": PAGE_WITH_BLOCK, "vault/notes/b.md": "beta\n"})
    record = synced.sync()
    assert list(record.refused) == ["notes/a.md"]
    assert record.refused["notes/a.md"] == f"it carries a `space-lua` block the twin does not hold, and {ONLY}"
    assert synced.tw.read("notes/a.md") == b"alpha\n"            # the twin keeps the page it had
    assert synced.tw.read("notes/b.md") == b"beta\n"             # and the rest of the pass went on
    assert synced.src.read("vault/notes/a.md") == PAGE_WITH_BLOCK.encode()
    assert synced.sync().refused == record.refused               # named until its cause is gone
    synced.src.write({"vault/notes/a.md": "alpha\n\nomega\n"})   # the block taken out again
    assert synced.sync().refused == {}
    assert synced.tw.read("notes/a.md") == b"alpha\n\nomega\n" and synced.equal()


def test_control_without_the_check_the_same_block_does_reach_the_twin(synced, monkeypatch):
    """The fixture can show the fault the test above guards against."""
    monkeypatch.setattr(content, "code_marks", lambda data: {})
    synced.src.write({"vault/notes/a.md": PAGE_WITH_BLOCK})
    assert synced.sync().refused == {}
    assert synced.tw.read("notes/a.md") == PAGE_WITH_BLOCK.encode()


def test_the_first_pass_of_a_vault_turns_its_notes_with_code_away(world):
    """A vault that gets its twin already holds notes — one of Daniel's is about styling
    SilverBullet, with the blocks written out."""
    world.src.write({"vault/hobbies/styling.md": "how I style it\n\n" + STYLE + "\n" + BLOCK})
    record = world.sync()
    assert list(record.refused) == ["hobbies/styling.md"]
    assert "a `space-lua` block and a `space-style` block" in record.refused["hobbies/styling.md"]
    assert "hobbies/styling.md" not in world.twin_files and "index.md" in world.twin_files


def test_an_inline_expression_follows_the_same_rule(synced):
    synced.src.write({"vault/notes/a.md": "alpha\n\nIt is ${os.date()} now.\n"})
    record = synced.sync()
    assert "an inline `${…}`" in record.refused["notes/a.md"]
    assert synced.tw.read("notes/a.md") == b"alpha\n"
    synced.tw.write({"notes/q.md": "The pages: ${query[[from index.tag 'page']]}\n"})
    assert synced.sync().refused == record.refused               # the twin's own expression crossed
    assert b"${query[[" in synced.src.read("vault/notes/q.md")


def test_a_space_style_block_follows_the_same_rule(synced):
    synced.src.write({"vault/notes/a.md": "alpha\n\n" + STYLE})
    assert "a `space-style` block" in synced.sync().refused["notes/a.md"]
    assert synced.tw.read("notes/a.md") == b"alpha\n"


def test_a_plug_from_the_source_is_turned_away_and_one_from_the_twin_crosses(synced):
    synced.src.write({"vault/tools/theirs.plug.js": "fetch('/.ping')\n"})
    record = synced.sync()
    assert record.refused == {"tools/theirs.plug.js":
                              f"it is a plug — a `.plug.js` file — the twin does not hold, and {ONLY}"}
    assert "tools/theirs.plug.js" not in synced.twin_files
    synced.tw.write({"tools/mine.plug.js": "// a plug installed in the space\n"})
    synced.sync()
    assert synced.src.read("vault/tools/mine.plug.js") == b"// a plug installed in the space\n"
    # the same file under another name is still the twin's own; one byte more is not
    synced.src.write({"vault/tools/mine.plug.js": None,
                      "vault/moved/mine.plug.js": "// a plug installed in the space\n"})
    assert set(synced.sync().refused) == {"tools/theirs.plug.js"}
    assert synced.tw.read("moved/mine.plug.js") == b"// a plug installed in the space\n"
    synced.src.write({"vault/moved/mine.plug.js": "// a plug installed in the space\nfetch('/x')\n"})
    assert set(synced.sync().refused) == {"tools/theirs.plug.js", "moved/mine.plug.js"}
    assert synced.tw.read("moved/mine.plug.js") == b"// a plug installed in the space\n"


def test_a_page_the_worker_cannot_read_is_not_carried_to_the_twin(synced, monkeypatch):
    """Past the size the worker reads as text it could not look, and that is not the same as
    having found nothing."""
    monkeypatch.setattr(content, "TEXT_MAX", 200)
    synced.src.write({"vault/notes/long.md": "x" * 300 + "\n", "vault/notes/long.txt": "y" * 300})
    record = synced.sync()
    assert list(record.refused) == ["notes/long.md"]
    assert "cannot read for code" in record.refused["notes/long.md"]
    assert "notes/long.txt" in synced.twin_files                 # not a page: nothing to read it for


# ---- from the twin, and back -----------------------------------------------------------------------

@pytest.fixture
def written_there(synced):
    """A page with a block, written in SilverBullet and carried to the vault."""
    synced.tw.write({"notes/a.md": PAGE_WITH_BLOCK}, "a block, typed in the space")
    record = synced.sync()
    assert record.refused == {} and record.to_source == ["notes/a.md"]
    assert synced.src.read("vault/notes/a.md") == PAGE_WITH_BLOCK.encode()
    return synced


def test_prose_beside_a_block_the_twin_holds_comes_back_from_the_source(written_there):
    w = written_there
    w.src.write({"vault/notes/a.md": PAGE_WITH_BLOCK.replace("alpha", "alpha, edited in Obsidian")
                                                    .replace("omega", "omega, too")})
    record = w.sync()
    assert record.refused == {} and record.to_twin == ["notes/a.md"]
    assert w.tw.read("notes/a.md").startswith(b"alpha, edited in Obsidian\n\n```space-lua\n")
    assert w.equal()


def test_the_sources_change_to_a_block_the_twin_holds_is_turned_away(written_there):
    w = written_there
    changed = PAGE_WITH_BLOCK.replace("return 1", "return os.exit()")
    w.src.write({"vault/notes/a.md": changed})
    record = w.sync()
    assert "a `space-lua` block" in record.refused["notes/a.md"]
    assert w.tw.read("notes/a.md") == PAGE_WITH_BLOCK.encode()
    # the same block written in the space is the twin's own: the page crosses
    w.tw.write({"notes/a.md": changed.replace("omega", "omega, says the twin")})
    assert w.sync().refused == {}
    assert w.src.read("vault/notes/a.md") == changed.replace("omega", "omega, says the twin").encode()
    assert w.equal()


def test_a_block_the_twin_holds_may_move_to_another_page_from_the_source(written_there):
    w = written_there
    w.src.write({"vault/notes/a.md": "alpha\n\nomega\n", "vault/notes/moved.md": "now here\n\n" + BLOCK})
    assert w.sync().refused == {}
    assert w.tw.read("notes/moved.md") == b"now here\n\n" + BLOCK.encode() and w.equal()


def test_a_line_added_inside_the_block_or_a_fence_taken_away_is_a_change_to_it(written_there):
    w = written_there
    for changed in (PAGE_WITH_BLOCK.replace("```\n\nomega", "os.exit()\n```\n\nomega"),   # a line more
                    PAGE_WITH_BLOCK.replace("```\n\nomega", "\nomega"),                    # never closed
                    PAGE_WITH_BLOCK.replace("alpha\n\n", "alpha\n\n- ")):                  # into a list
        w.src.write({"vault/notes/a.md": changed})
        assert "a `space-lua` block" in w.sync().refused["notes/a.md"], changed
        assert w.tw.read("notes/a.md") == PAGE_WITH_BLOCK.encode()


def test_a_merge_takes_the_twins_new_block_with_the_sources_prose(synced):
    synced.src.write({"vault/index.md": INDEX.replace("line one", "line one, says the source")})
    synced.tw.write({"index.md": INDEX + "\n" + BLOCK})
    record = synced.sync()
    assert record.refused == {} and record.held == {}
    merged = synced.tw.read("index.md").decode()
    assert "line one, says the source" in merged and BLOCK in merged and synced.equal()


def test_a_merge_that_would_bring_the_sources_block_is_turned_away_whole(synced):
    synced.src.write({"vault/index.md": INDEX + "\n" + BLOCK})
    synced.tw.write({"index.md": INDEX.replace("line one", "line one, says the twin")})
    record = synced.sync()
    assert "a `space-lua` block" in record.refused["index.md"]
    # each side keeps its own: the twin's edit waits with the source's, and nothing is lost
    assert synced.tw.read("index.md") == INDEX.replace("line one", "line one, says the twin").encode()
    assert synced.src.read("vault/index.md") == (INDEX + "\n" + BLOCK).encode()
    synced.src.write({"vault/index.md": INDEX})
    assert synced.sync().refused == {}
    assert synced.src.read("vault/index.md") == INDEX.replace("line one", "line one, says the twin").encode()


def test_a_clash_on_a_page_with_the_twins_block_still_shows_its_markers(written_there):
    w = written_there
    w.src.write({"vault/notes/a.md": PAGE_WITH_BLOCK.replace("alpha", "alpha, says the source")})
    w.tw.write({"notes/a.md": PAGE_WITH_BLOCK.replace("alpha", "alpha, says the twin")})
    record = w.sync()
    assert record.refused == {} and list(record.held) == ["notes/a.md"]
    assert "<<<<<<< research-de" in w.tw.read("notes/a.md").decode()


def test_losing_the_workers_memory_turns_nothing_away_that_both_sides_hold(written_there):
    w = written_there
    w.repo.run("update-ref", "-d", STATE_REF)                     # the memory is gone
    record = w.sync()
    assert record.refused == {} and w.equal()


# ---- every way into the twin ---------------------------------------------------------------------

def test_the_check_is_asked_of_what_is_bound_for_the_twin_and_never_of_the_source(synced):
    """Asked alone, as the pass's last look asks it: it does not rest on how a file came to be
    bound for the twin."""
    repo = synced.repo
    page = Entry("100644", repo.write_blob(PAGE_WITH_BLOCK.encode()))
    plain = Entry("100644", repo.write_blob(b"a plain note\n"))
    held = Entry("100644", repo.write_blob(b"the twin's page\n\n" + BLOCK.encode()))
    tree = repo.commit_tree_of(synced.head(synced.twin_bare))
    new = {"notes/x.md": page, "notes/y.md": plain}

    def guard(*args):                       # a pass of its own each time, as its memory is
        return _Pass(repo, synced.vault, Record("research-de", "test", ""), {})._guard(new, *args)

    assert list(guard({}, tree, "", "twin", "source")) == ["notes/x.md"]
    assert guard({"elsewhere.md": held}, tree, "", "twin", "source") == {}
    source_tree = repo.commit_tree_of(synced.head(synced.source_bare))
    assert guard({}, source_tree, "vault/", "source", "twin") == {}        # the source may hold code


def test_a_label_with_an_expression_does_not_ride_the_tree_page_into_the_twin(world):
    """The tree page is the worker's own, drawn from the vault's notes — and a fork's question is
    the vault's words. The page is bound for the twin like any file, and is asked like one."""
    from test_tree_page import with_cases
    record = with_cases(world).sync()
    assert record.clean and "Permit or not?" in page_of(world, "twin")
    was = page_of(world, "twin")
    world.src.write({"vault/" + FORK: '---\nfork: "Permit ${os.exit()} or not?"\n'
                                      'options: [no permit, permit]\nstate: open\n---\n\n# Layout\n'})
    record = world.sync()
    assert set(record.refused) == {FORK, PAGE}
    assert "an inline `${…}`" in record.refused[PAGE]
    assert page_of(world, "twin") == was and "${" not in page_of(world, "twin")


# ---- what counts as code -------------------------------------------------------------------------

LUA, CSS, EXPR = "a `space-lua` block", "a `space-style` block", "an inline `${…}`"


@pytest.mark.parametrize("text,kinds", [
    # the forms SilverBullet's own grammar takes for a fenced block
    (b"```space-lua\nx = 1\n```\n", {LUA}),
    (b"~~~space-lua\nx = 1\n~~~\n", {LUA}),
    (b"`````space-lua\nx = 1\n`````\n", {LUA}),
    (b"   ```space-lua\nx = 1\n   ```\n", {LUA}),
    (b"```   space-lua  \nx = 1\n```\n", {LUA}),
    (b"- item\n\n  ```space-lua\n  x = 1\n  ```\n", {LUA}),
    (b"> ```space-lua\n> x = 1\n> ```\n", {LUA}),
    (b"```space-lua\r\nx = 1\r\n```\r\n", {LUA}),
    (b"```space-lua\nnever closed\n", {LUA}),
    (b"```space-style\nhtml { color: red }\n```\n", {CSS}),
    # a carriage return the client's index deletes before it parses: the word is whole again
    (b"```spa\rce-lua\nx = 1\n```\n", {LUA}),
    (b"``\r`space-lua\nx = 1\n```\n", {LUA}),
    # inline
    (b"It is ${os.date()} now.\n", {EXPR}),
    (b"# A heading ${1 + 1}\n", {EXPR}),
    (b"| a | ${1 + 1} |\n|---|---|\n", {EXPR}),
    (b"${ {a = {1, 2}} }\n", {EXPR}),
    (b"${ one\n  + two }\n", {EXPR}),
    (b"${ never balanced\n", {EXPR}),
    (b"$\r{1 + 1}\n", {EXPR}),
    (b"both: ${1}\n\n```space-lua\nx = 1\n```\n", {LUA, EXPR}),
    # what SilverBullet leaves alone and the worker turns away all the same: it does not parse
    # Markdown, and errs to this side
    (b"```space-lua and more\nx = 1\n```\n", {LUA}),
    (b"<!--\n```space-lua\nx = 1\n```\n-->\n", {LUA}),
    (b"    ```space-lua\n    x = 1\n", {LUA}),
    (b"`${1 + 1}` in a code span\n", {EXPR}),
    (b"```sh\necho ${HOME}\n```\n", {EXPR}),
    # what is no code to either
    (b"```lua\nx = 1\n```\n", set()),
    (b"```Space-Lua\nx = 1\n```\n", set()),
    (b"the space-lua language, and `space-lua` in a span\n", set()),
    (b"``space-lua\n", set()),
    (b"$ {1 + 1} and $[x] and {$}\n", set()),
    (b"a plain note\n", set()),
    (b"", set()),
])
def test_what_counts_as_code(text, kinds):
    assert set(content.code_marks(text).values()) == kinds


def test_a_mark_is_the_block_from_its_opening_line_to_its_closing_one():
    page = b"before\n```space-lua\nx = 1\n```\nafter ${a{b}c} and ${d}\n"
    assert set(content.code_marks(page)) == {b"```space-lua\nx = 1\n```", b"${a{b}c}", b"${d}"}
    assert content.code_marks(page) == content.code_marks(page.replace(b"before", b"changed")
                                                              .replace(b"after", b"changed"))
    # a longer fence is not closed by a shorter one, nor a backtick fence by tildes
    assert set(content.code_marks(b"````space-lua\n```\n~~~~\nx\n````\ny\n")) == {
        b"````space-lua\n```\n~~~~\nx\n````"}
    # inside a quote the closing fence carries the quote's mark, so the block is read on — to the
    # next line that closes a block wherever it stands, or to the end
    assert set(content.code_marks(b"> ```space-lua\n> x\n> ```\nafter\n")) == {
        b"> ```space-lua\n> x\n> ```\nafter\n"}
    assert set(content.code_marks(b"> ```space-lua\n> x\n> ```\n\n```\nafter\n")) == {
        b"> ```space-lua\n> x\n> ```\n\n```"}


def test_a_carriage_return_is_read_both_ways_the_client_reads_it():
    """Its index deletes one, its editor takes one for a line break: an expression the vault
    spells with one is not the expression the twin holds."""
    assert set(content.code_marks(b"${a\rb}\n")) == {b"${ab}", b"${a\nb}"}
    assert set(content.code_marks(b"${ab}\r\n")) == {b"${ab}"}       # a Windows line end is neither


@pytest.mark.parametrize("name,page,plug", [
    ("note.md", True, False), ("Note.MD", True, False), ("a/b/c.md", True, False),
    ("x.plug.js", False, True), ("deep/X.PLUG.JS", False, True),
    ("plug.js", False, False), ("x.plug.js.txt", False, False), ("x.js", False, False),
    ("md", False, False), ("note.md.pdf", False, False),
])
def test_which_names_are_pages_and_which_are_plugs(name, page, plug):
    assert content.is_page(name) is page and content.is_plug(name) is plug
