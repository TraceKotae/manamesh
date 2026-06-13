"""Hermetic tests for the whisper anti-hallucination layer.

NO network, NO subprocess, NO Claude: only the pure text functions that
filter silence-hallucinations and collapse whisper's repetition loops
(sentence / phrase / word granularity). These are the voice-UX safety
net the bee1 original shipped; faithful behaviour is the contract.
"""
from handlers.transcribe import (
    _collapse_all_repetitions,
    _collapse_repeated_phrases,
    _collapse_repeated_sentences,
    _collapse_repeated_words,
    _is_hallucination,
)


class TestIsHallucination:
    def test_known_silence_phrases_rejected(self):
        for s in ("you", "thank you", "Thanks for watching", "subscribe",
                  "like and subscribe", "Bye.", "the end"):
            assert _is_hallucination(s) is True, s

    def test_punctuation_only_and_too_short_rejected(self):
        assert _is_hallucination("...") is True
        assert _is_hallucination(".") is True
        assert _is_hallucination("ok") is True   # < 3 chars after strip

    def test_trailing_dot_and_case_normalized(self):
        assert _is_hallucination("Thank you.") is True
        assert _is_hallucination("THANKS FOR LISTENING") is True

    def test_real_speech_passes(self):
        assert _is_hallucination(
            "Add a note about the netbird mesh rollout for tomorrow."
        ) is False
        assert _is_hallucination("Remind me to call Robin.") is False


class TestCollapseRepeatedSentences:
    def test_collapses_to_max_repeats(self):
        text = "Sentence X. Sentence X. Sentence X. Sentence X."
        out = _collapse_repeated_sentences(text, max_repeats=2)
        # Only two copies survive.
        assert out.count("Sentence X.") == 2

    def test_distinct_sentences_preserved(self):
        text = "First thing. Second thing. Third thing."
        out = _collapse_repeated_sentences(text, max_repeats=2)
        assert "First thing." in out
        assert "Second thing." in out
        assert "Third thing." in out


class TestCollapseRepeatedPhrases:
    def test_collapses_repeated_phrase(self):
        phrase = "and yeah essentially "
        text = phrase * 6
        out = _collapse_repeated_phrases(text, max_repeats=2)
        # Far shorter than the input; the loop is broken.
        assert len(out) < len(text)
        assert out.count("essentially") <= 3


class TestCollapseRepeatedWords:
    def test_collapses_um_run(self):
        out = _collapse_repeated_words("um, um, um, um, um", max_repeats=2)
        assert out.lower().count("um") == 2

    def test_leaves_short_runs(self):
        # Two repeats is the cap, so "no no" stays.
        assert _collapse_repeated_words("no no", max_repeats=2) == "no no"


class TestCollapseAllRepetitions:
    def test_idempotent_on_clean_text(self):
        clean = "Add a task to review the runbook and ping the team."
        assert _collapse_all_repetitions(clean) == clean

    def test_reduces_a_mixed_loop(self):
        text = (
            "Okay so the plan is this. The plan is this. The plan is this. "
            "um um um um um and yeah essentially and yeah essentially "
            "and yeah essentially and yeah essentially"
        )
        out = _collapse_all_repetitions(text, max_repeats=2)
        assert len(out) < len(text)
        # The hallucinated triple-sentence is collapsed.
        assert out.count("The plan is this.") <= 2
