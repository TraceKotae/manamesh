"""Unit tests for transcribe.py repetition-collapsing and correction logic.

COMPATIBILITY ORACLE: the test bodies are verbatim from the old worker
(processing-service/tests/test_transcribe.py @ 921df47) — only this import
header is adapted to the app package layout. The ported pure functions must
keep behaving identically; a red test here means the port drifted.

No external dependencies — uses stdlib unittest only.
"""

import unittest

from app.transcribe import (
    apply_corrections,
    merge_transcripts,
    collapse_interleaved_repetitions,
    collapse_interleaved_sentences,
    collapse_repeated_sentences,
    load_corrections,
    load_word_endings,
    parse_speaker_from_filename,
)
from app.whisperclient import Segment, TranscriptionResult


class TestCollapseInterleavedSentences(unittest.TestCase):
    def test_drops_repeated_sentence_within_block(self):
        # Hallucinated sentence appears 3x in one player2 block, separated by
        # legitimate content. With max_repeats=2 the third copy should be dropped.
        text = (
            "**player2:** Sie ist so ein bisschen der Ausguck und Spion der Crew. "
            "Und sie ist auch ein bisschen der Ausguck und Spion der Crew. "
            "Und als letztes haben wir noch Flick von den NPCs. "
            "Und sie ist auch ein bisschen der Ausguck und Spion der Crew. "
            "Hier kommt noch ein Satz. "
            "Und sie ist auch ein bisschen der Ausguck und Spion der Crew."
        )
        result = collapse_interleaved_sentences(text)
        self.assertEqual(
            result.count("Und sie ist auch ein bisschen der Ausguck und Spion der Crew."),
            2,
            "Should keep first 2 hallucinated copies, drop the rest",
        )
        self.assertIn("Sie ist so ein bisschen der Ausguck und Spion der Crew.", result)
        self.assertIn("Und als letztes haben wir noch Flick von den NPCs.", result)

    def test_drops_repeated_sentence_across_blocks_same_speaker(self):
        # 4 standalone player2 blocks (separated by player1 blocks) with the same
        # hallucinated sentence -> keep 2.
        text = (
            "**player2:** Und sie ist auch ein bisschen der Ausguck und Spion der Crew. "
            "**player1:** Genau, so ist das. "
            "**player2:** Und sie ist auch ein bisschen der Ausguck und Spion der Crew. "
            "**player1:** Hmm. "
            "**player2:** Und sie ist auch ein bisschen der Ausguck und Spion der Crew. "
            "**player1:** Verstehe. "
            "**player2:** Und sie ist auch ein bisschen der Ausguck und Spion der Crew."
        )
        result = collapse_interleaved_sentences(text)
        self.assertEqual(
            result.count("Und sie ist auch ein bisschen der Ausguck und Spion der Crew."),
            2,
        )
        # player1's content must be untouched
        self.assertIn("Genau, so ist das.", result)
        self.assertIn("Verstehe.", result)

    def test_preserves_legit_short_utterances(self):
        # "Ja." x5 from one speaker — all under min_length, must NOT be dropped.
        text = "**player2:** Ja. Ja. Ja. Ja. Ja."
        result = collapse_interleaved_sentences(text)
        self.assertEqual(result.count("Ja."), 5)

    def test_preserves_different_speakers_with_same_sentence(self):
        # If two different speakers happen to say identical sentences,
        # both should keep them (per-speaker tracking).
        sent = "Das ist eine sehr interessante Beobachtung in dieser Situation."
        text = (
            f"**player2:** {sent} {sent} {sent} "
            f"**player1:** {sent} {sent} {sent}"
        )
        result = collapse_interleaved_sentences(text)
        # 3 from each speaker -> 2 each = 4 total
        self.assertEqual(result.count(sent), 4)

    def test_preserves_remainder_without_terminator(self):
        # Trailing fragment without .!? must not be silently dropped.
        text = "**player2:** Ein vollständiger Satz. Ein Fragment ohne Ende"
        result = collapse_interleaved_sentences(text)
        self.assertIn("Ein Fragment ohne Ende", result)
        self.assertIn("Ein vollständiger Satz.", result)

    def test_passthrough_when_no_speaker_markers(self):
        # Text without speaker markers should round-trip unchanged.
        text = "Just some text without any speakers at all."
        result = collapse_interleaved_sentences(text)
        self.assertEqual(result, text)

    def test_drops_block_when_only_dropped_sentence_remains(self):
        # If a block contains only one (hallucinated) sentence and it's dropped,
        # the block itself should disappear from the output.
        sent = "Diese eine sehr lange Wiederholung kommt jetzt mehrfach vor."
        text = (
            f"**player2:** {sent} "
            f"**player1:** Echtes content. "
            f"**player2:** {sent} "
            f"**player1:** Mehr echtes content. "
            f"**player2:** {sent}"
        )
        result = collapse_interleaved_sentences(text)
        self.assertEqual(result.count(sent), 2)
        # The third player2 block should be gone — verify the speaker marker count
        self.assertEqual(result.count("**player2:**"), 2)

    def test_text_starting_with_speaker_marker(self):
        # Regression: handle text whose very first character is a speaker marker.
        text = (
            "**a:** Sentence one which is reasonably long for the threshold. "
            "Sentence one which is reasonably long for the threshold. "
            "Sentence one which is reasonably long for the threshold."
        )
        result = collapse_interleaved_sentences(text)
        self.assertEqual(
            result.count("Sentence one which is reasonably long for the threshold."),
            2,
        )


class TestCollapseRepeatedSentencesRegression(unittest.TestCase):
    """Regression tests — existing consecutive-dupe behavior must still work."""

    def test_consecutive_dupes_collapsed(self):
        text = "Sentence one. Sentence one. Sentence one. Sentence one."
        result = collapse_repeated_sentences(text)
        self.assertEqual(result.count("Sentence one."), 2)


class TestCollapseInterleavedRepetitionsRegression(unittest.TestCase):
    """Regression test — block-level interleaved fix from 2026-04-04 still works."""

    def test_block_level_interleaved_collapsed(self):
        text = (
            "**a:** Hallucinated block content here. "
            "**b:** Real content. "
            "**a:** Hallucinated block content here. "
            "**b:** More real content. "
            "**a:** Hallucinated block content here."
        )
        result = collapse_interleaved_repetitions(text)
        self.assertEqual(result.count("Hallucinated block content here."), 2)


class TestApplyCorrections(unittest.TestCase):
    def test_case_insensitive_replacement(self):
        text = "Wir sind nach eltoril gegangen, aber ELTORIL war zerstört."
        result = apply_corrections(text, {"Eltoril": "Elturel"})
        # Both case variants are replaced (with the canonical casing from the dict)
        self.assertNotIn("eltoril", result.lower().replace("elturel", ""))
        self.assertEqual(result.lower().count("elturel"), 2)

    def test_multiple_corrections(self):
        text = "Tokulani und Zillows trafen Vierbolg in der Stadt."
        result = apply_corrections(
            text,
            {"Tokulani": "Hokulani", "Zillows": "Zilos", "Vierbolg": "Firbolg"},
        )
        self.assertIn("Hokulani", result)
        self.assertIn("Zilos", result)
        self.assertIn("Firbolg", result)
        self.assertNotIn("Tokulani", result)
        self.assertNotIn("Zillows", result)
        self.assertNotIn("Vierbolg", result)


class TestCorrectionMatching(unittest.TestCase):
    """The matching rules ([[dnd-corrections-boundaries]], 2026-09-12).

    NOT part of the compatibility oracle above: apply_corrections deliberately
    departs from the old worker's substring replace, and these are the reasons.
    """

    def test_does_not_fire_inside_a_longer_word(self):
        # The defect: `Bael` -> `Bel` turned `Baelfeuer` into `Belfeuer`.
        table = {"Bael": "Bel"}
        self.assertEqual(apply_corrections("Baelfeuer brennt", table), "Baelfeuer brennt")
        self.assertEqual(apply_corrections("Bael brennt", table), "Bel brennt")

    def test_keeps_a_trailing_genitive_or_plural_s(self):
        # The engine writes `Krakans Kajüte` for `Krakkans Kajüte`; strict word
        # boundaries would leave it uncorrected.
        table = {"Krakan": "Krakkan", "Astrea": "Astraea"}
        self.assertEqual(apply_corrections("Krakans Kajüte", table), "Krakkans Kajüte")
        self.assertEqual(apply_corrections("Astreas Blick", table), "Astraeas Blick")
        self.assertEqual(apply_corrections("Astrea's Blick", table), "Astraea's Blick")

    def test_the_order_of_the_map_carries_no_meaning(self):
        # `Thora` -> `Toran` ahead of `Thoran` -> `Toran` used to make `Torann`.
        forward = {"Thoran": "Toran", "Thora": "Toran"}
        reverse = {"Thora": "Toran", "Thoran": "Toran"}
        for table in (forward, reverse):
            self.assertEqual(apply_corrections("Thoran und Thora", table), "Toran und Toran")

    def test_the_longest_key_wins_whichever_way_the_map_is_written(self):
        # The overlap the trailing boundary does NOT resolve on its own: one key
        # is another key plus the -s the matcher tolerates, so both match the same
        # word and only the longest-first alternation decides which.
        forward = {"Krakans": "Krakkan", "Krakan": "Krakkan"}
        reverse = {"Krakan": "Krakkan", "Krakans": "Krakkan"}
        for table in (forward, reverse):
            self.assertEqual(apply_corrections("Krakans Kajüte", table), "Krakkan Kajüte")

    def test_one_pass_only_no_rule_rewrites_another_rules_output(self):
        # Sequentially applied, `Zilos` -> `Silos` -> `Zilos` would ping-pong.
        table = {"Silos": "Zilos", "Zilos": "Silos"}
        self.assertEqual(apply_corrections("Silos und Zilos", table), "Zilos und Silos")

    def test_word_ending_rule_catches_the_family_and_spares_the_name(self):
        endings = {"kulani": "Hokulani"}
        for wrong in ("rukulani", "okulani", "hukulani", "bokulani", "kulani"):
            self.assertEqual(apply_corrections(f"{wrong} war sauer", {}, endings),
                             "Hokulani war sauer")
        self.assertEqual(apply_corrections("Hokulani war sauer", {}, endings),
                         "Hokulani war sauer")
        # An ordinary word that merely CONTAINS the ending is not a word ending in it.
        self.assertEqual(apply_corrections("kulanix", {}, endings), "kulanix")

    def test_a_hyphen_and_a_space_join_a_keys_words_alike(self):
        # Whisper wrote "Tuk-Tun" where the key said `Tuk Tun`, and the name stayed
        # wrong ([[misheard-names-second-round]], 2026-11-15): a key's words match
        # joined either way, whichever way the key itself is written.
        table = {"Tuk Tun": "Tukktun", "Fantasy-Lehrer": "Penthesilea"}
        for wrong, right in (("Tuk-Tun lacht", "Tukktun lacht"),
                             ("Tuk Tun lacht", "Tukktun lacht"),
                             ("Tuk - Tun lacht", "Tukktun lacht"),
                             ("Tuk-Tuns Lachen", "Tukktuns Lachen"),
                             ("die Fantasy Lehrer kommt", "die Penthesilea kommt"),
                             ("die Fantasy-Lehrer kommt", "die Penthesilea kommt")):
            self.assertEqual(apply_corrections(wrong, table), right)
        # A one-word key keeps its own boundaries: the hyphen is still a word's end.
        self.assertEqual(apply_corrections("Kazak-Clan", {"Kazak": "Kazrak"}), "Kazrak-Clan")
        self.assertEqual(apply_corrections("TukTun lacht", table), "TukTun lacht")


class TestShippedCorrectionsMap(unittest.TestCase):
    """Invariants over the map that actually ships, so a future rule cannot
    reintroduce the class this change removed."""

    def setUp(self):
        self.corrections = load_corrections()
        self.endings = load_word_endings()
        self.assertTrue(self.corrections, "corrections.json did not load")

    def fix(self, text):
        return apply_corrections(text, self.corrections, self.endings)

    def test_no_rule_damages_a_canonical_name(self):
        # The rule that could not be added before: `kulani` -> `Hokulani` used to
        # turn `Hokulani` into `HoHokulani`. Every canonical name must survive.
        for name in sorted(set(self.corrections.values()) | set(self.endings.values())):
            self.assertEqual(self.fix(name), name, f"the map damages {name!r}")
            self.assertEqual(self.fix(f"Und dann sagte {name} nichts."),
                             f"Und dann sagte {name} nichts.")

    def test_corrections_are_idempotent(self):
        for text in ("Krakans Kajüte", "rukulani und Bael", "Thoran und Thora",
                     "Wandering empfohlen", *self.corrections):
            once = self.fix(text)
            self.assertEqual(self.fix(once), once, f"not idempotent: {text!r}")

    def test_no_key_is_an_ordinary_word(self):
        # Settled 2026-09-12: the two homograph rules (Silos -> Zilos, Polly ->
        # Holly) came out, because the map cannot tell the name from the word.
        ordinary = "Die Silos waren leer und Polly lachte über den Kraken im Tempo der Bale."
        self.assertEqual(self.fix(ordinary), ordinary)

    def test_the_exceptions_to_the_rule(self):
        # Real names and ordinary words the rule above would keep out — Daniel's calls
        # keep them in, because every one in the transcripts was the campaign's name:
        # Becker the pirates' Becca (2026-09-12), Sariel Avernus' Zariel (2026-11-14);
        # Serial Zariel, Ammen Amn, Blaster the pirates' helmsman Bluster, Asem and Azeem
        # Asim (2026-11-15). The README's "Adding a rule" holds the counts and how to recount.
        self.assertEqual(self.fix("Captain Becker hat nach euch verlangt."),
                         "Captain Becca hat nach euch verlangt.")
        self.assertEqual(self.fix("Beckers Crew spielt auf."), "Beccas Crew spielt auf.")
        self.assertEqual(self.fix("Sariel stürzte aus dem Himmel."),
                         "Zariel stürzte aus dem Himmel.")
        self.assertEqual(self.fix("Serial greift an, da Serial seinen Hammer hat."),
                         "Zariel greift an, da Zariel seinen Hammer hat.")
        self.assertEqual(self.fix("Kräutermischungen aus Ammen."), "Kräutermischungen aus Amn.")
        self.assertEqual(self.fix("Den Steuermann haben wir Blaster."),
                         "Den Steuermann haben wir Bluster.")
        self.assertEqual(self.fix("Du hast nach Asem gesucht, Holly von Azeem gehört."),
                         "Du hast nach Asim gesucht, Holly von Asim gehört.")

    def test_the_second_round_reaches_its_families(self):
        # Daniel's picks of 2026-11-15 ([[misheard-names-second-round]]), one shape of each
        # kind: a whole word, a genitive whose key leaves its -s to the matcher, a phrase,
        # a phrase hyphenated, and the two new endings with shapes nobody has heard yet.
        for wrong, right in (
                ("Zeriel lacht.", "Zariel lacht."),
                ("Wir holen Zaries Schwert aus Zerias Festung.",
                 "Wir holen Zariels Schwert aus Zariels Festung."),
                ("der Palast aus Alder Ravenguards Vision", "der Palast aus Ulder Ravengards Vision"),
                ("Schrecken des Ghostways", "Schrecken des Coastways"),
                ("Das hast du von Captain Beccars Schiff.", "Das hast du von Captain Beccas Schiff."),
                ("Vor dir siehst du Risas Karte.", "Vor dir siehst du Rilsa Karte."),
                ("Jim Bezos und Jim-Bezos", "Jinbeos und Jinbeos"),
                ("ein Halbblut-Lizard-Volk", "ein Halbblut-Lizardfolk"),
                ("Tuk-Tun, Tuktung", "Tukktun, Tukktun"),
                ("seinen Handy-Heversack", "seinen Handy-Haversack"),
                ("Olantius, Ollantius und Ulantius", "Olanthius, Olanthius und Olanthius"),
                ("Chimbeos und Wimbeos", "Jinbeos und Jinbeos")):
            self.assertEqual(self.fix(wrong), right)

    def test_no_two_keys_are_one_when_a_hyphen_reads_as_a_space(self):
        # The matcher joins a key's words by spaces or hyphens alike, so two keys that
        # differ only there would be one key with two answers — the map must not hold both.
        seen = {}
        for key, value in self.corrections.items():
            norm = " ".join(key.replace("-", " ").split()).casefold()
            self.assertNotIn(norm, seen, f"{key!r} and {seen.get(norm)!r} are one key")
            seen[norm] = key

    def test_a_split_name_is_caught_before_its_ending(self):
        # The whole-word block runs first: whisper's split "Pente Silea" becomes the name
        # whole, where the `silea` ending alone would leave "Pente Penthesilea".
        self.assertEqual(self.fix("Pente Silea zieht ihr Schwert."), "Penthesilea zieht ihr Schwert.")
        self.assertEqual(self.fix("Pen für Silea lacht."), "Penthesilea lacht.")
        # A shape nobody has heard yet is the endings' to catch, the genitive kept.
        self.assertEqual(self.fix("Pentasileas Pferd scheut."), "Penthesileas Pferd scheut.")
        self.assertEqual(self.fix("Kosrak hebt den Hammer."), "Kazrak hebt den Hammer.")

    def test_no_ending_is_the_tail_of_another(self):
        # The endings' matcher lets the SHORTEST fitting ending win (its leading \w* is
        # greedy), so an ending that is the tail of another would quietly shadow it.
        endings = [k.casefold() for k in self.endings]
        for a in endings:
            for b in endings:
                self.assertFalse(a != b and b.endswith(a),
                                 f"ending {a!r} is the tail of {b!r} and would win over it")

    def test_the_forms_left_out_survive(self):
        # Seen on 2026-11-13 and kept out (2026-11-14): names, places and words the map
        # cannot tell from the campaign's names — every form of Holly among them.
        text = ("Olli und Astrid fuhren mit dem Kahn von Kassel nach Krakau, "
                "die Pantys im Gepäck, zum Amt.")
        self.assertEqual(self.fix(text), text)
        # The second round's (2026-11-15): Penthesilea's nickname, the names and words
        # the sweep found standing for Rilsa, Zilos, Kazrak, Krakkan, Toran and the rest.
        text = ("Lea, Leia und Rita sahen Silas und Kasper vor den Toren von Tilos; Morgan, "
                "Valerie, Rea und Bekka aßen T-Brick, Kostja und Reza tranken Tee, Rakan las "
                "über Beos und Nightwing, und sie morden keinen.")
        self.assertEqual(self.fix(text), text)


class TestMergeAppliesBothCorrectionBlocks(unittest.TestCase):
    """The wiring, not the matcher: the stage that builds the transcript must
    reach for BOTH blocks of corrections.json. Nothing else covers this path —
    the word-ending block was read from disk and passed through by hand when it
    was added ([[dnd-corrections-boundaries]], 2026-09-12)."""

    def merged(self, *lines):
        results = [
            TranscriptionResult(
                speaker="dm", text=" ".join(lines), language="de", duration=9.0,
                segments=[Segment(start=float(i), end=float(i) + 1.0, text=t, speaker="dm")
                          for i, t in enumerate(lines)],
            )
        ]
        return merge_transcripts(results)

    def test_whole_word_block_reaches_the_transcript(self):
        self.assertIn("Krakkan", self.merged("Krakan stand am Kai."))

    def test_word_ending_block_reaches_the_transcript(self):
        # The block that is loaded separately: if merge_transcripts stops passing
        # it, this is the only test that notices.
        self.assertIn("Hokulani", self.merged("rukulani war immer noch sauer."))

    def test_a_longer_word_is_still_left_alone(self):
        self.assertIn("Baelfeuer", self.merged("Baelfeuer brannte die ganze Nacht."))


class TestMergeKeepsOneTurnPerLine(unittest.TestCase):
    """Every speaker turn starts a line of its own, and breaking the lines changes no
    character but the space before each marker ([[transcript-one-turn-per-line]]):
    three of the collapse passes join with spaces, so the break comes after them —
    until 2026-11-14 every transcript landed as one line."""

    REPEAT = "Und sie ist auch ein bisschen der Ausguck und Spion der Crew."

    def results(self):
        # Three speakers, interleaved; a hallucinated sentence three times in one
        # block and once more later (the sentence passes drop copies), a stutter
        # (the word pass), a misheard name (the corrections), and a turn without
        # closing punctuation, which the sentence pass reads into the next turn.
        tracks = {
            "player1": [(0, "Willkommen zurück am Tisch."), (3, self.REPEAT), (4, self.REPEAT),
                        (5, self.REPEAT), (12, "Ihr steht am Rand der Schlucht."), (20, self.REPEAT)],
            "player2": [(1, "Ich schaue mich um."), (10, "Ich ziehe mein Schwert")],
            "player3": [(2, "Krakan fliegt voraus."), (11, "Ja. Ja. Ja. Ja. Gut.")],
        }
        return [
            TranscriptionResult(
                speaker=who, text="", language="de", duration=30.0,
                segments=[Segment(start=float(t), end=float(t) + 1.0, text=text, speaker=who)
                          for t, text in segs],
            )
            for who, segs in tracks.items()
        ]

    def test_every_turn_starts_its_own_line(self):
        lines = merge_transcripts(self.results()).split("\n")
        self.assertEqual(len(lines), 7)
        for line in lines:
            self.assertRegex(line, r"^\*\*[^*]+:\*\* \S")
            self.assertEqual(line.count("**"), 2, line)

    def test_breaking_the_lines_changes_nothing_else(self):
        from unittest import mock
        with mock.patch("app.transcribe.one_turn_per_line", lambda text: text):
            before = merge_transcripts(self.results())
        after = merge_transcripts(self.results())
        self.assertNotIn("\n", before)
        self.assertEqual(after.replace("\n", " "), before)
        self.assertIn("Krakkan", after)                    # the passes still ran
        self.assertEqual(after.count(self.REPEAT), 2)

    def test_the_line_break_touches_only_whitespace(self):
        from app.transcribe import one_turn_per_line
        text = "**a:** eins zwei. **b:** drei  **a:**vier **c:**\tfünf"
        self.assertEqual(one_turn_per_line(text).split(), text.split())
        self.assertEqual(one_turn_per_line(text),
                         "**a:** eins zwei.\n**b:** drei\n**a:**vier\n**c:**\tfünf")


def roster_usernames() -> list:
    """Every username on the player roster the notes take in (app/obsidianai's
    prompts/_rosters.md: `- <username> → <who>`). checks.dnd-worker-tests hands the
    file in as DND_ROSTERS; a checkout finds it beside this app."""
    import os
    import re
    from pathlib import Path
    path = Path(os.environ.get("DND_ROSTERS") or Path(__file__).resolve().parents[2]
                / "obsidianai/src/worker/claude/prompts/_rosters.md")
    return sorted({m.group(1) for m in re.finditer(r"^- (\S+) →", path.read_text(encoding="utf-8"), re.M)})


class TestParseSpeakerFromFilename(unittest.TestCase):
    """Speaker extraction from Craig's `{track}-{username}.flac` — v3's bare names, and v2's,
    which carry `_0` (parse_speaker_from_filename's docstring says why)."""

    def test_every_roster_name_reads_back_from_both_craigs(self):
        names = roster_usernames()
        # a roster this cannot read is unread, never a pass with nothing in it
        self.assertGreaterEqual(len(names), 5, f"the roster read back as {names}")
        for track, name in enumerate(names, start=1):
            for filename in (f"{track}-{name}.flac", f"{track}-{name}_0.flac"):
                with self.subTest(filename=filename):
                    self.assertEqual(parse_speaker_from_filename(filename), name)

    def test_simple_username(self):
        self.assertEqual(parse_speaker_from_filename("1-player1.flac"), "player1")
        self.assertEqual(parse_speaker_from_filename("1-player1_0.flac"), "player1")

    def test_username_with_underscore(self):
        # Regression: Player6 used to be parsed as "senor" — and would have been
        # again on v3's names, had the rule stayed "drop what follows the last _".
        self.assertEqual(parse_speaker_from_filename("4-player6.flac"), "player6")
        self.assertEqual(parse_speaker_from_filename("4-player6_0.flac"), "player6")

    def test_username_with_leading_and_trailing_underscores(self):
        # Regression: player3 used to be parsed as "" (empty).
        self.assertEqual(parse_speaker_from_filename("1-player3.flac"), "player3")
        self.assertEqual(parse_speaker_from_filename("1-player3_0.flac"), "player3")

    def test_numeric_handle(self):
        self.assertEqual(parse_speaker_from_filename("1-player4.flac"), "player4")
        self.assertEqual(parse_speaker_from_filename("1-player4_0.flac"), "player4")

    def test_multi_digit_track(self):
        self.assertEqual(parse_speaker_from_filename("12-player2.flac"), "player2")
        self.assertEqual(parse_speaker_from_filename("12-player2_0.flac"), "player2")

    def test_a_real_discriminator_is_part_of_the_name(self):
        # Accounts that still have one (bots) keep `_<discriminator>` in v2 and v3 alike.
        self.assertEqual(parse_speaker_from_filename("3-Avrae_6944.flac"), "Avrae_6944")

    def test_a_name_that_is_only_the_suffix_stays(self):
        self.assertEqual(parse_speaker_from_filename("1-_0.flac"), "_0")

    def test_no_dash_fallback(self):
        # Defensive: filenames without the expected dash structure return as-is.
        self.assertEqual(parse_speaker_from_filename("weird.flac"), "weird")


if __name__ == "__main__":
    unittest.main()


class TestWhisperParams(unittest.TestCase):
    """The D&D parameter contract as the pipeline sends it ([[whisper-language-auto]]).

    Not part of the old worker's oracle above: the old set forced `language=de`, and
    that token is whisper's OUTPUT language — on English speech it made the model
    translate instead of transcribe (6.7x the errors on the English DM track). The
    field stays out; the prompt, VAD and the verbose_json stamps the merge needs stay in.
    """

    def test_language_is_not_sent(self):
        from app.transcribe import DND_WHISPER_PARAMS, build_whisper_params
        self.assertNotIn("language", DND_WHISPER_PARAMS)
        self.assertNotIn("language", build_whisper_params())

    def test_prompt_stamps_and_vad_still_sent(self):
        from app.transcribe import build_whisper_params
        data = build_whisper_params()
        self.assertIn("Counterspell", data["prompt"])
        self.assertEqual(data["response_format"], "verbose_json")
        self.assertEqual(data["vad_filter"], "true")
        self.assertEqual(data["condition_on_previous_text"], "false")
