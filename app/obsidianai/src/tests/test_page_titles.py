"""The title a published page carries (page_titles.py, [[dm-analysis-filenames]], [[session-notes-title-line]])."""
import pytest

from page_titles import session_note_title, titled

NOTE = "vault/Sessions/Session_2026-11-28_Of_Sisters_and_Sister_Ships.md"
HEAD = "---\nrecording_id: nGw2gu3daFL4\ndate: 2026-11-28\n---\n\n"


def test_titled_writes_the_title_line_and_drops_the_agents_heading():
    out = titled(b"# DM Analysis \xe2\x80\x94 Descent\n\n## Arc\ntext\n", "2026-03-29 · DM analysis")
    assert out.decode() == '---\ntitle: "2026-03-29 · DM analysis"\n---\n\n## Arc\ntext\n'
    # frontmatter the agent wrote keeps its other lines; a heading below level 1 is a section, kept
    out = titled(b"---\ntitle: old\ntags: [x]\n---\n## Table Dynamics\n", "T \"q\"")
    assert out.decode() == '---\ntitle: "T \\"q\\""\ntags: [x]\n---\n\n## Table Dynamics\n'


def test_a_session_note_takes_its_own_title_line_the_date_first():
    text = HEAD.replace("date:", "title: \"The Siren's Broken Encore\"\ndate:") + "# Another\n\n## Steps\n"
    assert session_note_title(NOTE, text) == "2026-11-28 · The Siren's Broken Encore"


def test_a_title_line_reads_the_same_in_any_of_yamls_quotes():
    for line in ('title: "Character Retrospective: Holly"', "title: 'Character Retrospective: Holly'",
                 "title: Character Retrospective: Holly"):
        assert session_note_title(NOTE, f"---\n{line}\n---\n\ntext\n") == \
            "2026-11-28 · Character Retrospective: Holly"
    assert session_note_title(NOTE, "---\ntitle: 'The Siren''s Song'\n---\n") == "2026-11-28 · The Siren's Song"


def test_a_date_already_leading_the_title_is_not_repeated():
    assert session_note_title(NOTE, '---\ntitle: "2026-11-28 · Of Sisters"\n---\n\ntext\n') == \
        "2026-11-28 · Of Sisters"


def test_without_a_title_line_the_opening_heading_is_the_title_its_links_read_as_their_text():
    text = HEAD + "# A Portrait of [[PlayerCharacter/Holly|Holly]] in [[Location/Skull Bay]]\n\n## Hair\n"
    assert session_note_title(NOTE, text) == "2026-11-28 · A Portrait of Holly in Skull Bay"
    assert session_note_title(NOTE, HEAD.replace("date:", 'title: ""\ndate:') + "# Of Sisters\n") == \
        "2026-11-28 · Of Sisters"                                   # an empty title line is none


def test_without_an_opening_heading_the_name_is_the_title():
    assert session_note_title(NOTE, HEAD + "Night had fallen.\n\n# Later\n") == \
        "2026-11-28 · Of Sisters and Sister Ships"                  # a later heading is a section
    assert session_note_title(NOTE, HEAD + "## Nine Gold\n") == "2026-11-28 · Of Sisters and Sister Ships"


def test_a_note_named_by_its_date_alone_and_without_a_heading_is_titled_by_its_date():
    assert session_note_title("vault/Sessions/Session_2026-04-03.md", HEAD + "Penthesilea speaks.\n") == \
        "2026-04-03"


def test_a_note_without_frontmatter_takes_its_heading():
    assert session_note_title("vault/Sessions/Session_2026-03-31.md", "# Campaign Recap\n\n## Chapter 1\n") \
        == "2026-03-31 · Campaign Recap"


@pytest.mark.parametrize("path,text", [
    (NOTE, HEAD + "# Of Sisters and Sister Ships\n\n## Nine Gold\ntext\n"),
    (NOTE, HEAD.replace("date:", 'title: "Of Sisters"\ndate:') + "## Nine Gold\n"),
    (NOTE, HEAD + "## Nine Gold\n"),
    ("vault/Sessions/Session_2026-04-03.md", HEAD + "Penthesilea speaks.\n"),
    ("vault/Sessions/Session_2026-03-31.md", "# Campaign Recap\n\n## Chapter 1\n"),
])
def test_a_note_titled_again_keeps_its_title_and_its_bytes(path, text):
    once = titled(text.encode(), session_note_title(path, text))
    assert titled(once, session_note_title(path, once.decode())) == once


@pytest.mark.parametrize("path", ["vault/Sessions/Session-2026-11-28.md", "vault/Sessions/Notes_2026-11-28_X.md",
                                  "vault/Sessions/Session_2026-11-28_X.txt"])
def test_a_path_that_is_not_a_session_notes_name_is_refused(path):
    with pytest.raises(ValueError, match="is not named"):
        session_note_title(path, HEAD)
