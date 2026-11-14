"""A mark that makes SilverBullet fetch an address reaches a twin from SilverBullet alone (ADR-0092
decision 5, amended 2026-11-14; [[silverbullet-sync-fetch-mark-fence]]).

A note can arm a member's client without carrying code: a `share` header, a `meta/library` or
`meta/repository` tag, a `meta/template/…` tag with a `command` or a `key`, a `uri:` link — on a member's
action SilverBullet fetches the address and writes or runs what comes back. So a page bound for the twin
is turned away when it carries such a mark the twin's own pages do not already hold, byte for byte, as a
page with code is (test_code.py); what goes the other way is never asked.

Each test is one way a mark could arrive and what both sides hold afterwards. What counts as a mark is
content.py's, and the spellings at the end are the ones SilverBullet's own client was fired with
(checks.silverbullet-fetch, app/silverbullet/tools/fetch-check.py).
"""
from __future__ import annotations

import pytest

from sbsync import content
from sbsync.git import Entry
from sbsync.sync import Record, _Pass

from test_sync import INDEX
from test_tree_page import FORK, PAGE, page_of

SHARED = "---\nshare.uri: https://example.invalid/library.md\nshare.mode: pull\n---\n\n# Shared\n\nalpha\n"
LIBRARY = "---\ntags: meta/library\nshare.uri: https://example.invalid/library.md\n---\n\n# A library\n"
ONLY = "a mark that makes SilverBullet fetch reaches the twin only from SilverBullet"


# ---- from the source: turned away, alone ---------------------------------------------------------

def test_a_share_header_written_in_the_source_is_turned_away_and_the_rest_crosses(synced):
    before = synced.tw.read("notes/a.md")
    synced.src.write({"vault/notes/a.md": SHARED, "vault/notes/b.md": "beta\n"})
    record = synced.sync()
    assert list(record.refused) == ["notes/a.md"]
    assert record.refused["notes/a.md"] == f"it carries a `share` header the twin does not hold, and {ONLY}"
    assert synced.tw.read("notes/a.md") == before                 # the twin keeps the page it had
    assert synced.tw.read("notes/b.md") == b"beta\n"             # and the rest of the pass went on
    assert synced.sync().refused == record.refused               # named until its cause is gone
    synced.src.write({"vault/notes/a.md": "# Shared\n\nalpha\n"})   # the header taken out again
    assert synced.sync().refused == {}
    assert synced.tw.read("notes/a.md") == b"# Shared\n\nalpha\n" and synced.equal()


def test_control_without_the_check_the_same_header_does_reach_the_twin(synced, monkeypatch):
    """The fixture can show the fault the test above guards against."""
    monkeypatch.setattr(content, "fetch_marks", lambda data: {})
    synced.src.write({"vault/notes/a.md": SHARED})
    assert synced.sync().refused == {}
    assert synced.tw.read("notes/a.md") == SHARED.encode()


@pytest.mark.parametrize("page,kind", [
    (LIBRARY, "a `share` header"),
    ("---\ntags: meta/library\n---\n\n# A library\n", "a `meta/library` tag"),
    ("# A library\n\n#meta/library\n", "a `meta/library` tag"),
    ("---\ntags: [meta/repository]\n---\n\n# Offers\n", "a `meta/repository` tag"),
    ("---\ntags: meta/template/page\ncommand: Daily note\nkey: Ctrl-Alt-d\n---\n\n# Today\n",
     "a template with a `command` or a `key`"),
    ("# Notes\n\nsee [[uri:github:someone/library/README.md]]\n", "a `uri:` link"),
    ("# Notes\n\nsee [it](uri:ghr:someone/library/plug.js)\n", "a `uri:` link"),
])
def test_each_kind_of_mark_from_the_source_is_turned_away(synced, page, kind):
    before = synced.tw.read("notes/a.md")
    synced.src.write({"vault/notes/a.md": page})
    record = synced.sync()
    assert record.refused == {"notes/a.md": f"it carries {kind} the twin does not hold, and {ONLY}"}
    assert synced.tw.read("notes/a.md") == before


def test_a_template_without_a_command_or_a_key_crosses(synced):
    """A template a member runs by hand writes a page and fetches nothing: it is no mark."""
    page = "---\ntags: meta/template/page\n---\n\n# A template\n"
    synced.src.write({"vault/notes/t.md": page})
    assert synced.sync().refused == {}
    assert synced.tw.read("notes/t.md") == page.encode()


def test_a_page_with_code_and_a_mark_names_both(synced):
    page = "---\nshare.uri: https://example.invalid/x.md\n---\n\n${os.exit()}\n"
    synced.src.write({"vault/notes/a.md": page})
    assert synced.sync().refused["notes/a.md"] == (
        "it carries an inline `${…}` and a `share` header the twin does not hold, and code and fetch "
        "marks reach the twin only from SilverBullet")


def test_the_first_pass_of_a_vault_turns_its_notes_with_marks_away(world):
    world.src.write({"vault/notes/howto.md": "# How I share\n\nsee [[uri:github:a/b/c.md]]\n"})
    record = world.sync()
    assert list(record.refused) == ["notes/howto.md"]
    assert "notes/howto.md" not in world.twin_files and "index.md" in world.twin_files


# ---- from the twin, and back -----------------------------------------------------------------------

@pytest.fixture
def shared_there(synced):
    """A page with a share header, written in SilverBullet — Share: Page writes one — and carried to
    the vault."""
    synced.tw.write({"notes/a.md": SHARED}, "a page shared in the space")
    record = synced.sync()
    assert record.refused == {} and record.to_source == ["notes/a.md"]
    assert synced.src.read("vault/notes/a.md") == SHARED.encode()
    return synced


def test_the_sources_edit_of_the_body_under_a_header_the_twin_holds_comes_back(shared_there):
    w = shared_there
    w.src.write({"vault/notes/a.md": SHARED.replace("alpha", "alpha, edited in Obsidian")})
    record = w.sync()
    assert record.refused == {} and record.to_twin == ["notes/a.md"]
    assert w.tw.read("notes/a.md").endswith(b"alpha, edited in Obsidian\n") and w.equal()


def test_the_sources_change_to_a_header_the_twin_holds_is_turned_away(shared_there):
    """The whole header is the mark: a key added to it from the vault's side is a change to it, an
    alias as much as an address."""
    w = shared_there
    for changed in (SHARED.replace("library.md", "elsewhere.md"),
                    SHARED.replace("share.mode: pull\n", "share.mode: pull\naliases: [shared]\n")):
        w.src.write({"vault/notes/a.md": changed})
        assert "a `share` header" in w.sync().refused["notes/a.md"], changed
        assert w.tw.read("notes/a.md") == SHARED.encode()
    # the same header written in the space is the twin's own: the page crosses
    w.tw.write({"notes/a.md": changed.replace("alpha", "alpha, says the twin")})
    assert w.sync().refused == {}
    assert w.src.read("vault/notes/a.md") == changed.replace("alpha", "alpha, says the twin").encode()
    assert w.equal()


def test_a_uri_link_the_twin_holds_may_stand_on_another_page_from_the_source(synced):
    link = "see [[uri:github:someone/library/README.md]]\n"
    synced.tw.write({"notes/a.md": "# A\n\n" + link})
    assert synced.sync().refused == {}
    synced.src.write({"vault/notes/b.md": "# B\n\n" + link})
    assert synced.sync().refused == {}
    assert synced.tw.read("notes/b.md") == ("# B\n\n" + link).encode()
    # and not with another address, nor with more on its line
    synced.src.write({"vault/notes/c.md": link.replace("README", "plug"),
                      "vault/notes/d.md": link.replace("\n", " and more\n")})
    assert set(synced.sync().refused) == {"notes/c.md", "notes/d.md"}


def test_a_merge_that_would_bring_the_sources_mark_is_turned_away_whole(synced):
    synced.src.write({"vault/index.md": INDEX + "\n#meta/library\n"})
    synced.tw.write({"index.md": INDEX.replace("line one", "line one, says the twin")})
    record = synced.sync()
    assert "a `meta/library` tag" in record.refused["index.md"]
    assert synced.tw.read("index.md") == INDEX.replace("line one", "line one, says the twin").encode()


# ---- every way into the twin ---------------------------------------------------------------------

def test_the_check_is_asked_of_what_is_bound_for_the_twin_and_never_of_the_source(synced):
    repo = synced.repo
    page = Entry("100644", repo.write_blob(SHARED.encode()))
    held = Entry("100644", repo.write_blob(SHARED.encode()))
    tree = repo.commit_tree_of(synced.head(synced.twin_bare))
    new = {"notes/x.md": page}

    def guard(*args):
        return _Pass(repo, synced.vault, Record("research-de", "test", ""), {})._guard(new, *args)

    assert list(guard({}, tree, "", "twin", "source")) == ["notes/x.md"]
    assert guard({"elsewhere.md": held}, tree, "", "twin", "source") == {}
    source_tree = repo.commit_tree_of(synced.head(synced.source_bare))
    assert guard({}, source_tree, "vault/", "source", "twin") == {}        # the source may hold marks


def test_a_library_page_in_the_twins_own_folder_holds_nothing_for_the_source(synced):
    """A library a member installs lands under Library/, a name the twin keeps for itself: it never
    crosses, and its header lets no note of the vault's through."""
    synced.tw.write({"Library/someone/lib.md": LIBRARY})
    assert synced.sync().refused == {}
    synced.src.write({"vault/notes/lib.md": LIBRARY})
    assert "a `share` header" in synced.sync().refused["notes/lib.md"]


def test_a_uri_link_in_a_fork_does_not_ride_the_tree_page_into_the_twin(world):
    from test_tree_page import with_cases
    record = with_cases(world).sync()
    assert record.clean
    was = page_of(world, "twin")
    world.src.write({"vault/" + FORK: '---\nfork: "Permit [[uri:github:a/b/c.md]] or not?"\n'
                                      'options: [no permit, permit]\nstate: open\n---\n\n# Layout\n'})
    record = world.sync()
    assert FORK in record.refused
    assert page_of(world, "twin") == was and "uri:" not in page_of(world, "twin")


# ---- what counts as a fetch mark ------------------------------------------------------------------

SH, LI, RE, TE, UR, ES = (content.SHARE, content.LIBRARY, content.REPOSITORY, content.TEMPLATE,
                          content.URI, content.ESCAPE)


@pytest.mark.parametrize("text,kinds", [
    # the share header, in the forms YAML takes for it
    (b"---\nshare.uri: https://x.invalid/a.md\n---\n", {SH}),
    (b"---\nshare:\n  uri: https://x.invalid/a.md\n  mode: pull\n---\n", {SH}),
    (b"---\n\"share\": {uri: https://x.invalid/a.md}\n---\n", {SH}),
    (b"---\nShare.URI: x\n---\n", {SH}),
    (b"\xef\xbb\xbf---\nshare.uri: x\n---\n", {SH}),
    (b"---\nshare.uri: x\n...\n# after\n", {SH}),
    (b"---\nshare.uri: x\n", {SH}),                                  # never closed: read to the end
    (b"---\r\nshare.uri: x\r\n---\r\n", {SH}),
    # the tags, in the header and in the body
    (b"---\ntags: meta/library\n---\n", {LI}),
    (b"---\ntags:\n  - meta/library/remote\n---\n", {LI}),
    (b"---\ntags: \"#meta/repository\"\n---\n", {RE}),
    (b"# A page\n\n#meta/library\n", {LI}),
    (b"# A page\n\ntext #meta/repository more\n", {RE}),
    (b"# A page\n\n#[[meta/library]]\n", {LI}),
    # a template with a command or a key; without one it is no mark
    (b"---\ntags: meta/template/page\ncommand: X\n---\n", {TE}),
    (b"---\ntags: meta/template/slash\nkey: Ctrl-x\n---\n", {TE}),
    (b"---\ncommand: X\n---\n# T\n\n#meta/template/page\n", {TE}),
    (b"---\ntags: meta/template/page\n---\n\n[command: X]\n", {TE}),     # an attribute in the body
    (b"---\ntags: meta/template/page\n---\n", set()),
    (b"---\ncommand: X\n---\n", set()),                                   # a command and no template
    # uri: references, wherever they stand
    (b"see [[uri:github:a/b/c.md]]\n", {UR}),
    (b"see ![[uri:https://x.invalid/a.md]]\n", {UR}),
    (b"see [x](uri:ghr:a/b/c)\n", {UR}),
    (b"see [[URI:github:a/b]]\n", {UR}),
    (b"see [[1234github:o/r/fXuri:]]\n", {UR}),                       # the client matches it unanchored
    (b"see [x](/%75ri:github:a/b)\n", {UR}),                           # a link's target, percent-decoded
    (b"<a data-ref=\"&#117;ri:github:a/b\">x</a>\n", {UR}),             # an element's, references decoded
    (b"---\nlink: \"[[uri:github:a/b]]\"\n---\n", {UR}),                 # a link in a header that is no mark
    # the share header where the client also reads one: a comment that opens with one, an attribute
    (b"<!-----\nshare: {uri: x, mode: pull}\n---\n-->\n", {SH}),
    (b"<!-----\n\"\\x73hare\": {a: b}\n---\n-->\n", {ES}),
    (b"# A page\n\n[share: {\"uri\" : x, mode: pull}]\n", {SH}),
    (b"```#meta/data\nshare: {uri: x}\n```\n", {SH}),
    # a backslash in a header: YAML may read it as any of the words above
    (b"---\ntitle: \"\\x73hare\"\n---\n", {ES}),
    # what is no mark
    (b"Share of player words: Holly ~40%\n", set()),
    (b"---\ntitle: a plain note\ntags: [research, notes]\n---\n\nShare it.\n", set()),
    (b"the URI of the page, and a curious: thing\n", set()),
    (b"a plain note\n", set()),
    (b"", set()),
])
def test_what_counts_as_a_fetch_mark(text, kinds):
    assert set(content.fetch_marks(text).values()) == kinds


def test_a_mark_is_the_whole_header_the_tag_line_or_the_line_with_the_link():
    page = b"---\nshare.uri: x\ntitle: t\n---\n\n#meta/library and words\n\nsee [[uri:github:a/b]] here\n"
    assert set(content.fetch_marks(page)) == {
        b"---\nshare.uri: x\ntitle: t\n---",
        b"#meta/library and words",
        b"see [[uri:github:a/b]] here",
    }
    # prose elsewhere is no part of any mark
    assert content.fetch_marks(page) == content.fetch_marks(page + b"\nmore prose\n")


def test_the_header_takes_the_line_after_its_opener_whatever_it_says():
    """2.12.1 reads the first line after `---` as YAML even when it is `---`: the header then runs to the
    next closing line, and an escape on the way is in it."""
    page = b"---\n---\n\"\\x73hare.uri\": x\n---\n\n# After\n"
    assert content.fetch_marks(page) == {page[:page.index(b"\n\n# After")]: content.ESCAPE}


def test_a_comment_that_opens_with_a_header_is_read_as_one():
    page = b"# Notes\n\n<!-----\nshare.uri: x\nshare.mode: pull\n---\n-->\n\nafter\n"
    assert content.fetch_marks(page) == {b"<!-----\nshare.uri: x\nshare.mode: pull\n---\n-->": content.SHARE}
    # a comment of plain words is no header
    assert content.fetch_marks(b"<!-- Generated from the vault's notes; edits are replaced. -->\n") == {}


def test_a_carriage_return_is_read_both_ways():
    assert set(content.fetch_marks(b"see [[uri:github:a\rb]]\n")) == {b"see [[uri:github:ab]]", b"see [[uri:github:a"}
