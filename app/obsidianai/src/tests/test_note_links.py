"""Links to a vault's notes (note_links.py): the address rule, the resolver, an answer once
its links are built, and the reply footer that uses the same rule.

Pure — no git, no network. What cannot be proven here is that the two rules ARE Quartz's:
`checks.quartz-fixture` publishes a vault and compares this file's answers with the pages
and links Quartz made (app/quartz/links-check.py), so a press that moves Quartz reds there.
"""
import types

import pytest

from note_links import Notes, link_reply, page_url, quartz_slug
from vault_profiles import VaultProfile

BASE = "https://vault.manamesh.org"
SITE = f"{BASE}/buddy"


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
])
def test_page_url(path, url):
    assert page_url(SITE, path) == url
    assert page_url(SITE + "/", path) == url


def _notes():
    return Notes([
        "index.md", "Second Note.md", "Folder/Deep Note.md", "Topic/Topic.md",
        "A/Same.md", "B/Same.md", "R&D 100%.md", "Maps/Map One.png",
        "cases/a/case-a.md", "cases/a/index.md",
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
    ("Topic", "Topic/Topic.md"),                    # a folder's own note
    ("cases/a/", "cases/a/index.md"),
    ("index", "index.md"),
    ("A/Same", "A/Same.md"),
    ("Same", None),                                 # two files: the site has no one page
    ("Nope", None),
    ("Hidden", None),                               # below a dot folder: not published
    ("no-extension", None),
    ("../Second Note", None),
    ("", None),
])
def test_resolve(target, path):
    assert _notes().resolve(target) == path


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


def test_built_links_are_stable():
    once = _linked("[[Second Note]] and [[R&D 100%]] and " + SITE + "/Topic/Topic")
    assert once == (f"[Second Note]({SITE}/second-note) and [R&D 100%]({SITE}/r-and-d-100-percent)"
                    f" and {SITE}/topic/")
    assert _linked(once) == once


# --- the reply footer (api/router.py) ---------------------------------------------------

def _request(base=BASE):
    profile = VaultProfile(
        id="dnd", display_name="DnD", matrix_room_id="!r:matrix.manamesh.org",
        git_url="https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git",
        worker_vault_path="/w", index_path="/i", system_prompt_file="dm_avernus.md",
        quartz_render=True, quartz_slug="avernus-dm", content_subdir="vault",
    )
    return types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(
        vault_profiles=[profile], settings=types.SimpleNamespace(quartz_base_url=base))))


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


def test_the_footer_has_no_link_without_a_site():
    from api.router import _format_ask_claude_message
    changes = {"vault_changes": [{"action": "create", "path": "a/B.md"}]}
    assert "\U0001f517" not in _format_ask_claude_message("answer", changes, _request(""), "dnd")
    assert "\U0001f517" not in _format_ask_claude_message("answer", changes, _request(), "no-such-vault")
