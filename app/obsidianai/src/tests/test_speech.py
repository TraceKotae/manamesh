"""Text on its way to the speech portal (worker/speech.py, ADR-0087): an assistant answer
flattened into prose, its language told, and the voice each model reads that language in
(tts_models.py). Pure functions, no I/O."""
import pytest

from speech import detect_language, files_changed, speech_text
from tts_models import DEFAULT_MODEL, VOICES


class TestDetectLanguage:
    @pytest.mark.parametrize("text", [
        "Ich habe die Notiz angelegt und mit dem Projekt verknüpft.",
        "Erledigt, die Notiz ist angelegt.",
        "Der Build ist fehlgeschlagen, weil der Runner keinen Speicher mehr hatte.",
        "Müll rausstellen, Wäsche aufhängen",        # no function word: the umlauts decide
    ])
    def test_german(self, text):
        assert detect_language(text) == "de"

    @pytest.mark.parametrize("text", [
        "I created the note and linked it to the project.",
        "The build failed because the runner ran out of memory.",
        # An English answer quoting a German title stays English — the majority decides.
        "I added Müll rausstellen to your list for tomorrow, and it repeats every Friday.",
    ])
    def test_english(self, text):
        assert detect_language(text) == "en"

    @pytest.mark.parametrize("text", ["", "OK.", "Done", "12:30", "Notiz"])
    def test_nothing_telling_is_english(self, text):
        assert detect_language(text) == "en"

    def test_words_both_languages_spell_the_same_count_for_neither(self):
        # "in", "so", "was", "also", "will", "an": all spelled alike — a tie, so English.
        assert detect_language("in so was also will an") == "en"

    def test_every_model_reads_every_language_it_can_answer(self):
        # The two languages detect_language answers, each read by every model a room can pick
        # (ADR-0087 as amended 2026-11-06) — higgs and kokoro only, Daniel's call.
        assert set(VOICES) == {"higgs", "kokoro"}
        assert all(set(voices) == {"de", "en"} for voices in VOICES.values())
        assert VOICES["higgs"] == {"de": "pick_de_prose_04", "en": "boson_mabel"}   # ADR-0085 §2
        # Kokoro has no German voice, so af_heart reads German too: mangled, and accepted.
        assert VOICES["kokoro"] == {"de": "af_heart", "en": "af_heart"}
        assert DEFAULT_MODEL in VOICES and DEFAULT_MODEL == "higgs"


class TestFilesChanged:
    @pytest.mark.parametrize("count, language, sentence", [
        (1, "en", "1 file changed."), (3, "en", "3 files changed."),
        (1, "de", "1 Datei geändert."), (12, "de", "12 Dateien geändert."),
    ])
    def test_one_sentence_in_the_voices_language(self, count, language, sentence):
        assert files_changed(count, language) == sentence


class TestSpeechText:
    def test_code_blocks_are_never_read(self):
        md = "Run this:\n\n```bash\nnix build .#thing\n```\n\nThen it works."
        out = speech_text(md)
        assert "nix build" not in out
        assert "Run this:" in out and "Then it works." in out

    def test_an_unclosed_code_block_drops_to_the_end(self):
        out = speech_text("Here:\n```python\nprint('x')\n")
        assert out == "Here:"

    def test_wikilinks_read_as_the_note_name_or_alias(self):
        out = speech_text("See [[hobbies/Guitar practice.md]] and [[plans/q3#Goals|the plan]].")
        assert out == "See Guitar practice and the plan."

    def test_embeds_and_images_are_dropped(self):
        out = speech_text("Saved ![[diagram.png]] and ![a photo](https://x.example/p.jpg) here.")
        assert "diagram" not in out and "photo" not in out and "https" not in out

    def test_a_table_reads_row_by_row(self):
        md = "| Day | Task |\n|---|:---:|\n| Mon | Bins |\n| Tue | Laundry |"
        out = speech_text(md)
        assert "---" not in out and "|" not in out
        assert "Day, Task" in out and "Mon, Bins" in out and "Tue, Laundry" in out

    def test_markdown_links_emphasis_and_emoji_flatten(self):
        md = (
            "📋 **Plan:**\n\n- Read [the ADR](https://x.example/adr)\n"
            "> quoted line\n\nℹ️ Pushed 1 pending commit."
        )
        out = speech_text(md)
        for gone in ("**", "📋", "https", "> ", "ℹ", "- "):
            assert gone not in out
        assert "Plan:" in out and "the ADR" in out and "quoted line" in out
        assert "Pushed 1 pending commit." in out

    def test_nothing_speakable_is_empty(self):
        assert speech_text("```\nonly code\n```") == ""
        assert speech_text("") == ""
