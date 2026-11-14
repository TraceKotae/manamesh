"""A session note's mentions, linked by code (mention_links.py, [[session-notes-link-every-mention]])."""
from mention_links import link_mentions
from note_links import Notes

SOURCE = "Sessions/Session_2026-11-13_The_Test.md"
VAULT = Notes([
    "PlayerCharacter/Holly.md", "PlayerCharacter/Krakkan Tukktun.md", "PlayerCharacter/Toran.md",
    "Organisation/Die Hand.md", "Organisation/Lizardfolk of Chrysos.md", "Location/Cloud Peaks.md",
    "NPC/Twin.md", "Item/Twin.md", SOURCE,
])
HEAD = "---\nrecording_id: abc\ndate: 2026-11-13\n---\n"


def _link(body: str, head: str = HEAD):
    return link_mentions(head + body, VAULT, SOURCE)


def test_every_other_mention_of_a_linked_name_is_linked_with_its_own_text():
    out = _link("[[PlayerCharacter/Holly]] runs. Holly falls, and Holly's sword breaks.\n")
    assert out.text == HEAD + ("[[PlayerCharacter/Holly|Holly]] runs. [[PlayerCharacter/Holly|Holly]] falls, "
                               "and [[PlayerCharacter/Holly|Holly]]'s sword breaks.\n")
    assert (out.mentions, out.shown) == (2, 1)


def test_a_mention_before_the_first_link_is_linked_too():
    out = _link("Holly wakes. Later [[PlayerCharacter/Holly]] runs.\n")
    assert out.text == HEAD + "[[PlayerCharacter/Holly|Holly]] wakes. Later [[PlayerCharacter/Holly|Holly]] runs.\n"


def test_a_name_the_note_never_links_stays_plain():
    out = _link("[[PlayerCharacter/Holly]] meets Toran.\n")
    assert out.text.endswith("meets Toran.\n") and out.mentions == 0


def test_a_first_link_written_with_a_short_name_spreads_both_names():
    out = _link("[[PlayerCharacter/Krakkan Tukktun|Krakkan]] hunts. Krakkan Tukktun eats; Krakkan sleeps.\n")
    k = "PlayerCharacter/Krakkan Tukktun"
    assert out.text == HEAD + (f"[[{k}|Krakkan]] hunts. [[{k}|Krakkan Tukktun]] eats; [[{k}|Krakkan]] sleeps.\n")


def test_a_name_without_a_capital_never_spreads():
    out = _link("[[Organisation/Lizardfolk of Chrysos|lizardfolk]] guide us. A half-lizardfolk cook, "
                "sworn to the Lizardfolk of Chrysos.\n")
    assert "A half-lizardfolk cook" in out.text
    assert out.text.endswith("[[Organisation/Lizardfolk of Chrysos|Lizardfolk of Chrysos]].\n")
    assert out.mentions == 1


def test_a_lower_case_name_is_found_at_the_start_of_a_sentence():
    out = _link("[[Organisation/Die Hand|the Hand]] rests. The Hand rides on, and the Hand wins.\n")
    h = "Organisation/Die Hand"
    assert out.text == HEAD + f"[[{h}|the Hand]] rests. [[{h}|The Hand]] rides on, and [[{h}|the Hand]] wins.\n"


def test_nothing_is_linked_where_a_link_would_not_belong():
    body = ("[[PlayerCharacter/Holly]] leads.\n"
            "## Holly's Tale\n"
            "Inline `Holly` and [Holly](https://example.org/Holly) and <span title=\"Holly\">x</span>.\n"
            "```\nHolly in a fence\n```\n"
            "| Holly | a row |\n"
            "[[PlayerCharacter/Holly|the bard]] keeps its text.\n"
            "\n## Session changes\n\n- Updated `vault/PlayerCharacter/Holly.md` — Holly levels up\n")
    head = "---\nrecording_id: abc\ntitle: Holly\n---\n"
    out = _link(body, head)
    assert out.mentions == 0
    assert out.text == head + body.replace("[[PlayerCharacter/Holly]] leads",
                                           "[[PlayerCharacter/Holly|Holly]] leads")


def test_a_name_two_files_share_links_neither():
    out = _link("[[NPC/Twin]] and [[Item/Twin]] — which Twin?\n")
    assert out.text.endswith("— which Twin?\n") and out.mentions == 0


def test_a_link_that_opens_no_file_spreads_nothing():
    out = _link("[[NPC/Nobody]] speaks, and Nobody answers.\n")
    assert out.text == HEAD + "[[NPC/Nobody|Nobody]] speaks, and Nobody answers.\n"


def test_embeds_headings_and_links_without_a_folder_keep_their_form():
    body = "![[Location/Cloud Peaks]] [[Location/Cloud Peaks#Weather]] [[Holly]], then Holly.\n"
    out = _link(body)
    assert out.text == HEAD + body.replace("then Holly", "then [[PlayerCharacter/Holly|Holly]]")
    assert out.shown == 0


def test_the_note_never_links_itself():
    out = _link("See [[Sessions/Session_2026-11-13_The_Test]]; Session_2026-11-13_The_Test again.\n")
    assert out.text.endswith("; Session_2026-11-13_The_Test again.\n") and out.mentions == 0


def test_a_note_without_frontmatter_is_linked_the_same():
    out = link_mentions("# Recap\n\n[[PlayerCharacter/Toran]] and Toran.\n", VAULT, SOURCE)
    assert out.text == "# Recap\n\n[[PlayerCharacter/Toran|Toran]] and [[PlayerCharacter/Toran|Toran]].\n"


def test_running_it_again_changes_nothing():
    once = _link("[[PlayerCharacter/Holly]] runs; [[Organisation/Die Hand|the Hand]] follows. Holly. The Hand.\n")
    twice = link_mentions(once.text, VAULT, SOURCE)
    assert twice.text == once.text and (twice.mentions, twice.shown) == (0, 0)
