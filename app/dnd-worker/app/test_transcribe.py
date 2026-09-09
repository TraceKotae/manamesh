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
    collapse_interleaved_repetitions,
    collapse_interleaved_sentences,
    collapse_repeated_sentences,
    parse_speaker_from_filename,
)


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


class TestParseSpeakerFromFilename(unittest.TestCase):
    """Speaker extraction from Craig's `{track}-{username}_{segment}.flac` filenames."""

    def test_simple_username(self):
        self.assertEqual(parse_speaker_from_filename("1-player1_0.flac"), "player1")

    def test_username_with_underscore(self):
        # Regression: Player6 used to be parsed as "senor".
        self.assertEqual(
            parse_speaker_from_filename("4-player6_0.flac"),
            "player6",
        )

    def test_username_with_leading_and_trailing_underscores(self):
        # Regression: player3 used to be parsed as "" (empty).
        self.assertEqual(
            parse_speaker_from_filename("1-player3_0.flac"),
            "player3",
        )

    def test_numeric_handle(self):
        self.assertEqual(
            parse_speaker_from_filename("1-player4_0.flac"),
            "player4",
        )

    def test_multi_digit_track_and_segment(self):
        self.assertEqual(
            parse_speaker_from_filename("12-player2_15.flac"),
            "player2",
        )

    def test_no_dash_fallback(self):
        # Defensive: filenames without the expected dash structure return as-is.
        self.assertEqual(parse_speaker_from_filename("weird.flac"), "weird")

    def test_no_segment_suffix(self):
        # If there is no `_segment` suffix at all, the whole remainder is the username.
        self.assertEqual(parse_speaker_from_filename("1-player1.flac"), "player1")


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
