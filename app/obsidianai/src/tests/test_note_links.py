"""Links to a vault's notes (note_links.py): the address rule, the lookup, an answer once
its links are built, and the reply footer that uses the same rule.

Pure — no git, no network. The lookup is held to Obsidian's own answers, measured from the
app and kept beside this file (obsidian_links.json; tools/obsidian-probe/ asks them again).
What cannot be proven here is that the address rule and the fallback ARE Quartz's:
`checks.quartz-fixture` publishes a vault and compares this file's answers with the pages
and links Quartz made (app/quartz/links-check.py), so a move of Quartz that changes them reds there.
"""
import json
import types
from pathlib import Path

import pytest

from note_links import Notes, link_reply, page_url, quartz_slug, space_url, without_edit_links
from vault_profiles import VaultProfile

BASE = "https://vault.manamesh.org"
SITE = f"{BASE}/buddy"
SPACE = "https://sb-research.manamesh.org"


@pytest.mark.parametrize("path, slug", [
    ("Briefing/2026-10-03.md", "briefing/2026-10-03"),        # the morning briefing's note
    ("content/Location/Cloud Peaks.md", "content/location/cloud-peaks"),
    ("journal/2026-08-13.md", "journal/2026-08-13"),          # already an address: unchanged
    ("R&D 100%.md", "r-and-d-100-percent"),
    ('What? No #1 <a>:"b"|c*.md', "what-no-1-abc"),
    ("Über Uns.md", "über-uns"),
    ("Topic/Topic.md", "topic/index"),                        # a note named like its folder
    ("Folder/_index.md", "folder/index"),
    ("index.md", "index"),
    ("Note v2.1.md", "note-v2.1"),
    ("Maps/Map One.png", "maps/map-one.png"),                 # a file keeps its extension
    ("laws/HGB.PDF", "laws/hgb.PDF"),                         # … exactly as written
    ("/Folder/Note.md/", "folder/note"),
    # Quartz 5.1 reads a path in NFC: `e` with a combining accent is the one letter `é`
    ("Cafe\u0301.md", "caf\u00e9"),
    ("Caf\u00e9.md", "caf\u00e9"),
    ("U\u0308ber/Cafe\u0301 Ole\u0301.md", "\u00fcber/caf\u00e9-ol\u00e9"),
])
def test_quartz_slug(path, slug):
    assert quartz_slug(path) == slug


@pytest.mark.parametrize("path, url", [
    ("Briefing/2026-10-03.md", f"{SITE}/briefing/2026-10-03"),
    ("Über Uns.md", f"{SITE}/%C3%BCber-uns"),                 # nothing a Markdown link trips on
    ("Notes (old)/A, b.md", f"{SITE}/notes-%28old%29/a%2C-b"),
    ("Topic/Topic.md", f"{SITE}/topic/"),                     # a folder's index is the folder
    ("index.md", f"{SITE}/"),
    ("laws/hgb.pdf", f"{SITE}/laws/hgb.pdf"),
    ("Cafe\u0301.md", f"{SITE}/caf%C3%A9"),                    # NFC: the page Quartz 5.1 writes
])
def test_page_url(path, url):
    assert page_url(SITE, path) == url
    assert page_url(SITE + "/", path) == url


@pytest.mark.parametrize("path, url", [
    ("legal/example-page.md", f"{SPACE}/legal/example-page"),
    ("index.md", f"{SPACE}/"),                                 # the index page is the space itself
    ("laws/index.md", f"{SPACE}/laws/index"),                  # … the root's alone
    ("Folder/Deep Note.md", f"{SPACE}/Folder/Deep%20Note"),    # as written: no lowercase, no dash
    ("Topic/Topic.md", f"{SPACE}/Topic/Topic"),                # a note named like its folder is a page like any
    ("Über Uns.md", f"{SPACE}/%C3%9Cber%20Uns"),
    ("R&D 100%.md", f"{SPACE}/R%26D%20100%25"),
    ("Notes (old)/A, b.md", f"{SPACE}/Notes%20%28old%29/A%2C%20b"),   # nothing a Markdown link trips on
    ("laws/ao.pdf", f"{SPACE}/laws/ao.pdf"),                   # a file keeps its extension
    ("Maps/Map One.png", f"{SPACE}/Maps/Map%20One.png"),
    ("v1.2/Notes.md", f"{SPACE}/v1.2/Notes"),                  # a dot in a folder's name is no extension
    # what SilverBullet 2.12 has no address for
    ("Note v2.1.md", None),                                    # it reads `Note v2.1` as a file of kind `.1`
    ("2026.10.09.md", None),
    ("Was? Wie #1.md", None),                                  # `#` begins a header
    ("mail@home.md", None), ("a|b.md", None), ("cost $5.md", None), ("a<b>.md", None),
    ("^meta.md", None), (".hidden.md", None), ("a//b.md", None), ("a/../b.md", None),
    ("Loud.MD", f"{SPACE}/Loud.MD"),                           # a document with the extension MD, not the page Loud.md (measured in the client, checks.silverbullet-addresses)
    ("archive.tar-gz", None),                                  # no extension it takes for one
    ("", None),
])
def test_space_url(path, url):
    assert space_url(SPACE, path) == url
    assert space_url(SPACE + "/", path) == url


def _notes():
    return Notes([
        "index.md", "Second Note.md", "Folder/Deep Note.md", "Topic/Topic.md",
        "A/Same.md", "B/Same.md", "R&D 100%.md", "Maps/Map One.png",
        "cases/a/case-a.md", "cases/a/index.md",
        "Sub/Nested/Nested.md", "Briefing/2026-07-05.md", "journal/2026-07-05.md",
        "Deep/Folder Note/Folder Note.md", "Elsewhere/Lone Topic.md", "Far/Lone Topic/Lone Topic.md",
        "X/Dup Note/Dup Note.md", "Y/Dup Note/Dup Note.md", "Cafe\u0301.md",
        ".obsidian/app.json", ".obsidian/Hidden.md", "no-extension",   # none of them published
    ])


@pytest.mark.parametrize("target, path", [
    ("Second Note", "Second Note.md"),              # the one file of that name
    ("second note", "Second Note.md"),              # … in any case
    ("Second Note.md", "Second Note.md"),
    ("Deep Note", "Folder/Deep Note.md"),           # by its name alone
    ("Folder/Deep Note", "Folder/Deep Note.md"),    # by its path
    ("a/case-a", "cases/a/case-a.md"),              # by the end of its path
    ("R&D 100%", "R&D 100%.md"),
    ("Map One.png", "Maps/Map One.png"),            # a file, by name with its extension
    ("Topic/Topic", "Topic/Topic.md"),
    ("Topic", "Topic/Topic.md"),                    # a note named like its folder
    ("Nested", "Sub/Nested/Nested.md"),             # … and one folder further down
    ("Nested/Nested", "Sub/Nested/Nested.md"),
    ("index", "index.md"),                          # the root's, though another folder has one
    ("cases/a/index", "cases/a/index.md"),
    ("A/Same", "A/Same.md"),
    ("2026-07-05", "journal/2026-07-05.md"),        # two notes of one name: the shorter path
    ("Briefing/2026-07-05", "Briefing/2026-07-05.md"),
    ("Same", None),                                 # … of one length: only a running Obsidian knows
    ("../Second Note", "Second Note.md"),           # nothing lies above the root
    ("./Deep Note", "Folder/Deep Note.md"),
    ("Nope", None),
    ("Hidden", None),                               # below a dot folder: not published
    ("no-extension", None),
    ("", None),
    # where Obsidian opens nothing, the site's own reading of the link
    ("second-note", "Second Note.md"),              # a dash for a space
    ("cases/a/", "cases/a/index.md"),               # a folder for its index note
    ("Sub/Nested", "Sub/Nested/Nested.md"),         # … or for the note named like it
    (" Second Note ", "Second Note.md"),
    # … and, since Quartz 5.1, a folder's name for the note named like it, wherever the folder is
    ("Folder-Note", "Deep/Folder Note/Folder Note.md"),
    ("Folder-Note/Folder-Note", "Deep/Folder Note/Folder Note.md"),
    ("Lone-Topic", "Elsewhere/Lone Topic.md"),      # a file that claims the name comes first
    ("Dup-Note", None),                             # two folders of that name: no one page
    ("Deep/Folder-Note", "Deep/Folder Note/Folder Note.md"),
    # a name in NFC finds the file written with a combining accent, and the other way round
    ("Caf\u00e9", "Cafe\u0301.md"),
    ("Cafe\u0301", "Cafe\u0301.md"),
])
def test_resolve(target, path):
    assert _notes().resolve(target) == path


def test_the_sites_reading_alone_finds_a_nested_folder_note():
    """Quartz 5.1's own link for `[[Nested]]`: Obsidian's rule answers first in `resolve`, so
    the copy of the site's reading is asked directly — the gate's test does the same with a
    lookup that is the site's alone."""
    notes = _notes()
    assert notes._site("Nested") == notes._site("Nested/Nested") == "Sub/Nested/Nested.md"
    assert notes._site("Topic") == "Topic/Topic.md"            # at the root, as before 5.1
    assert notes._site("Dup Note") is None and notes._site("Nope") is None


ORACLE = json.loads((Path(__file__).parent / "obsidian_links.json").read_text(encoding="utf-8"))


def _rank(path, source):
    folder = source.rsplit("/", 1)[0].lower() if "/" in source else ""
    return (not path.lower().startswith(folder), len(path.encode("utf-16-le")) // 2)


def test_the_candidates_are_obsidians_own():
    """Every link of the measured table, from every linking note: the files Obsidian weighs,
    in the order a vault it has just opened ranks them."""
    notes = Notes(ORACLE["files"])
    asked, wrong = 0, []
    for source, row in ORACLE["answers"].items():
        for link, theirs in row.items():
            asked += 1
            ours = notes.candidates(link, source)
            if ours != theirs:
                wrong.append(f"[[{link}]] from {source or 'no note'}: Obsidian {theirs}, here {ours}")
    assert asked == len(ORACLE["sources"]) * len(ORACLE["links"]) > 1500
    assert not wrong, "\n".join(wrong[:20])


def test_the_lookup_opens_what_obsidian_opens():
    """`resolve` is Obsidian's first candidate — except where the two best are of one length
    under one folder, which Obsidian settles by the order the files appeared in: no link."""
    notes = Notes(ORACLE["files"])
    settled = unsettled = nothing = 0
    for source, row in ORACLE["answers"].items():
        for link, theirs in row.items():
            ours = notes.resolve(link, source)
            if not theirs:
                nothing += 1                       # the site's reading may still find a page
                assert ours is None or ours in ORACLE["files"]
            elif len(theirs) > 1 and _rank(theirs[0], source) == _rank(theirs[1], source):
                unsettled += 1
                assert ours is None, f"[[{link}]] from {source or 'no note'}: {theirs[:2]} are one length, linked {ours}"
            else:
                settled += 1
                assert ours == theirs[0], f"[[{link}]] from {source or 'no note'}: Obsidian {theirs[0]}, here {ours}"
    assert settled > 800 and unsettled > 50 and nothing > 200, (settled, unsettled, nothing)


def test_the_table_holds_what_it_was_measured_for():
    answers = ORACLE["answers"]
    assert answers[""]["Nested"] == ["Sub/Nested/Nested.md"]                 # named like its folder
    assert answers[""]["2026-07-05"] == ["journal/2026-07-05.md", "Briefing/2026-07-05.md"]
    assert answers["Briefing/x.md"]["2026-07-05"][0] == "Briefing/2026-07-05.md"
    assert answers["C/x.md"]["Same2"] == ["Same2.md"]                        # the root outranks the folder
    assert answers[""]["ne/Case One"] == ["Cases/One/Case One.md"]           # a plain ending
    assert answers["B/x.md"]["2026-07-05"][0] == "Briefing/2026-07-05.md"    # … and a plain beginning
    assert answers[""]["second-note"] == answers[""]["laws"] == answers[""]["Sub/Nested"] == []
    assert "created" not in ORACLE["how"] and "appeared" in ORACLE["not_from_a_file_list"]


def _linked(text):
    return link_reply(text, _notes(), SITE, BASE)


def test_a_wikilink_becomes_a_link_to_the_page():
    assert _linked("Done — see [[Second Note]].") == f"Done — see [Second Note]({SITE}/second-note)."
    assert _linked("[[Folder/Deep Note]]") == f"[Deep Note]({SITE}/folder/deep-note)"
    assert _linked("[[Deep Note|the deep one]]") == f"[the deep one]({SITE}/folder/deep-note)"
    assert _linked("[[Second Note#A heading]]") == f"[Second Note]({SITE}/second-note)"
    assert _linked("[[Map One.png]]") == f"[Map One.png]({SITE}/maps/map-one.png)"
    # as a table cell writes it, the pipe escaped
    assert _linked("| [[Second Note\\|two]] |") == f"| [two]({SITE}/second-note) |"
    # a nested note named like its folder — Obsidian opens it, and since Quartz 5.1 the site
    # links it too — and one the site's own rule still leaves without a page
    assert _linked("[[Nested]]") == f"[Nested]({SITE}/sub/nested/)"
    assert _linked("[[2026-07-05]]") == f"[2026-07-05]({SITE}/journal/2026-07-05)"
    # found by the site's reading alone: a dash typed for the space, a name in the other form
    assert _linked("[[Folder-Note]]") == f"[Folder-Note]({SITE}/deep/folder-note/)"
    assert _linked("[[Caf\u00e9]]") == f"[Caf\u00e9]({SITE}/caf%C3%A9)"


def test_a_wikilink_without_one_page_stays_as_written():
    for text in ("[[Nope]]", "[[Same]]", "[[#only a heading]]", "![[Map One.png]]", "[[]]"):
        assert _linked(text) == text


def test_code_is_left_alone():
    text = ("Write `[[Second Note]]` to link it:\n\n```md\n[[Second Note]]\n"
            f"{SITE}/Folder/Deep Note\n```\n\nand [[Second Note]].")
    assert _linked(text) == text[: -len("[[Second Note]].")] + f"[Second Note]({SITE}/second-note)."


def test_a_typed_address_is_put_right():
    # the shape a conversation opened before 2026-10-03 still writes: the path, as on disk
    assert _linked(f"[note]({SITE}/Hobbies/3D-Druck/Bambu-Lab)") == f"[note]({SITE}/hobbies/3d-druck/bambu-lab)"
    assert _linked(f"See {SITE}/Folder/Deep%20Note.") == f"See {SITE}/folder/deep-note."
    assert _linked(f"**{SITE}/Folder/Note.md**") == f"**{SITE}/folder/note**"
    assert _linked(f"<{SITE}/Briefing/2026-10-03>, then") == f"<{SITE}/briefing/2026-10-03>, then"
    # an anchor and a query are kept as typed; so is the sentence's own punctuation
    assert _linked(f"{SITE}/Folder/Note#Some-Heading?") == f"{SITE}/folder/note#Some-Heading?"
    assert _linked(f"{SITE}/Briefing/?x=Y!") == f"{SITE}/briefing/?x=Y!"
    # another vault's site is under the same rule
    assert _linked(f"{BASE}/infra/Architecture/Mesh") == f"{BASE}/infra/architecture/mesh"


@pytest.mark.parametrize("url", [
    f"{SITE}/hobbies/bambu-lab", f"{SITE}/briefing/", f"{SITE}/", SITE, BASE, f"{BASE}/",
    f"{SITE}/%C3%BCber-uns", f"{SITE}/laws/hgb.pdf#page=3",
    f"{SITE}/static/fonts/SchibstedGrotesk.woff2",          # the site's own files: not a page
    "https://example.org/Some/Path", "https://vault.manamesh.org.example/Buddy/X",
])
def test_a_right_address_and_a_foreign_one_are_unchanged(url):
    assert _linked(f"see {url} here") == f"see {url} here"


def test_a_vault_with_a_space_gets_an_edit_link_behind_each_note():
    out = link_reply("See [[Second Note]] and [[Map One.png|the map]].", _notes(), SITE, BASE, SPACE)
    assert out == (f"See [Second Note]({SITE}/second-note) ([edit]({SPACE}/Second%20Note)) and "
                   f"[the map]({SITE}/maps/map-one.png) ([edit]({SPACE}/Maps/Map%20One.png)).")
    assert link_reply(out, _notes(), SITE, BASE, SPACE) == out          # a second pass changes nothing
    # the root's index page, and a table cell
    assert link_reply("[[index]]", _notes(), SITE, BASE, SPACE) == f"[index]({SITE}/) ([edit]({SPACE}/))"
    assert (link_reply("| [[Second Note\\|two]] |", _notes(), SITE, BASE, SPACE)
            == f"| [two]({SITE}/second-note) ([edit]({SPACE}/Second%20Note)) |")
    # every other vault: no space, no edit link
    assert link_reply("[[Second Note]]", _notes(), SITE, BASE) == f"[Second Note]({SITE}/second-note)"
    # a note SilverBullet cannot open keeps the site's link alone
    assert (link_reply("[[Note v2.1]]", Notes(["Note v2.1.md"]), SITE, BASE, SPACE)
            == f"[Note v2.1]({SITE}/note-v2.1)")
    # a name with no link gets no edit link either
    assert link_reply("[[Same]] [[Nope]]", _notes(), SITE, BASE, SPACE) == "[[Same]] [[Nope]]"


def test_the_edit_links_are_taken_out_for_the_voice():
    text = "See [[Second Note]], then [[Deep Note|the deep one]] and [[index]]."
    posted = link_reply(text, _notes(), SITE, BASE, SPACE)
    assert posted.count("([edit](") == 3
    assert without_edit_links(posted, SPACE) == link_reply(text, _notes(), SITE, BASE)
    assert without_edit_links(posted, SPACE + "/") == link_reply(text, _notes(), SITE, BASE)
    # only that shape, and only into this space
    for other in ("a ([edit](https://example.org/x)) b", f"an [edit]({SPACE}/x) of mine", f"({SPACE}/x)"):
        assert without_edit_links(other, SPACE) == other
    assert without_edit_links(posted, "") == posted


def test_built_links_are_stable():
    once = _linked("[[Second Note]] and [[R&D 100%]] and " + SITE + "/Topic/Topic")
    assert once == (f"[Second Note]({SITE}/second-note) and [R&D 100%]({SITE}/r-and-d-100-percent)"
                    f" and {SITE}/topic/")
    assert _linked(once) == once


# --- the reply footer (api/router.py) ---------------------------------------------------

def _request(base=BASE, spaces=None):
    profile = VaultProfile(
        id="dnd", display_name="DnD", matrix_room_id="!r:matrix.manamesh.org",
        git_url="https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git",
        worker_vault_path="/w", index_path="/i", system_prompt_file="dm_avernus.md",
        quartz_render=True, quartz_slug="avernus-dm", content_subdir="vault",
    )
    return types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(
        vault_profiles=[profile],
        settings=types.SimpleNamespace(quartz_base_url=base, silverbullet_spaces=spaces or {}))))


def test_the_footer_links_the_page_not_the_path():
    from api.router import _format_ask_claude_message
    msg = _format_ask_claude_message("answer", {"vault_changes": [
        {"action": "create", "path": "content/Location/Cloud Peaks.md"},
        {"action": "modify", "path": "content/NPC/Mad Maggie.md"},
        {"action": "create", "path": "brainstorms/Link Test/Über Größe.md"},
        {"action": "delete", "path": "content/NPC/Gone.md"},
        {"action": "create", "path": "attachments/Map One.png"},
        {"action": "modify", "path": "quartz.config.yaml", "outside_vault": True},
    ]}, _request(), "dnd")
    site = f"{BASE}/avernus-dm"
    # the text is the path Daniel knows the note by; the address is the page's own
    assert f"\U0001f517 [content/Location/Cloud Peaks]({site}/content/location/cloud-peaks)\n" in msg
    assert f"\U0001f517 [content/NPC/Mad Maggie]({site}/content/npc/mad-maggie)\n" in msg
    assert (f"\U0001f517 [brainstorms/Link Test/Über Größe]"
            f"({site}/brainstorms/link-test/%C3%BCber-gr%C3%B6%C3%9Fe)\n") in msg
    assert msg.count("\U0001f517") == 3          # no link for a deleted note, a file or a stray
    assert "\U0001f4c1 Location: content/Location/Cloud Peaks.md\n" in msg
    assert "outside the vault (not published): quartz.config.yaml" in msg


def test_the_footer_links_into_the_space_too_where_the_vault_has_one():
    from api.router import _format_ask_claude_message
    spaces = {"https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git": {"url": SPACE, "subdir": "vault"}}
    msg = _format_ask_claude_message("answer", {"vault_changes": [
        {"action": "create", "path": "content/Location/Cloud Peaks.md"},
        {"action": "modify", "path": "notes/Note v2.1.md"},
        {"action": "delete", "path": "content/NPC/Gone.md"},
    ]}, _request(spaces=spaces), "dnd")
    site = f"{BASE}/avernus-dm"
    assert (f"\U0001f517 [content/Location/Cloud Peaks]({site}/content/location/cloud-peaks)"
            f" ([edit]({SPACE}/content/Location/Cloud%20Peaks))\n") in msg
    # a note the space cannot open: the site's link alone
    assert f"\U0001f517 [notes/Note v2.1]({site}/notes/note-v2.1)\n" in msg
    assert msg.count("([edit](") == 1
    # a space that shows another folder of the repo is not this vault's
    elsewhere = {k: {**v, "subdir": "other"} for k, v in spaces.items()}
    assert "edit" not in _format_ask_claude_message(
        "answer", {"vault_changes": [{"action": "create", "path": "a/B.md"}]}, _request(spaces=elsewhere), "dnd")


def test_the_footer_has_no_link_without_a_site():
    from api.router import _format_ask_claude_message
    changes = {"vault_changes": [{"action": "create", "path": "a/B.md"}]}
    assert "\U0001f517" not in _format_ask_claude_message("answer", changes, _request(""), "dnd")
    assert "\U0001f517" not in _format_ask_claude_message("answer", changes, _request(), "no-such-vault")
