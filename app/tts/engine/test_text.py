"""The splitter's rules — above all the one that is NARROWER than the bench's.

Round 2 put `\\d{1,2}\\.` in the abbreviation list to keep "den 15. September" whole, which
also glued every English sentence ending in a number to the next one. These tests pin both
halves: the German date stays whole, and the English number splits again."""
import unittest

from engine import text


class SplitSentences(unittest.TestCase):
    def test_plain_sentences_split(self):
        self.assertEqual(text.split_sentences("Eins. Zwei. Drei."), ["Eins.", "Zwei.", "Drei."])

    def test_abbreviation_never_ends_a_sentence(self):
        self.assertEqual(text.split_sentences("Dr. Petersen wartet. Er kommt."),
                         ["Dr. Petersen wartet.", "Er kommt."])

    def test_german_ordinal_date_stays_whole(self):
        self.assertEqual(text.split_sentences("Am Montag, den 15. September beginnt es. Danach Ruhe."),
                         ["Am Montag, den 15. September beginnt es.", "Danach Ruhe."])

    def test_english_number_at_a_sentence_end_still_splits(self):
        # The bench's broader rule kept these two as one piece — the regression this narrows.
        self.assertEqual(text.split_sentences("We leave by 10. From there it is short."),
                         ["We leave by 10.", "From there it is short."])

    def test_a_number_before_a_non_month_splits(self):
        self.assertEqual(text.split_sentences("Er zählte bis 7. Dann hörte er auf."),
                         ["Er zählte bis 7.", "Dann hörte er auf."])

    def test_question_and_exclamation_end_sentences(self):
        self.assertEqual(text.split_sentences("Wirklich? Ja! Gut."), ["Wirklich?", "Ja!", "Gut."])


class Chunks(unittest.TestCase):
    def test_packs_up_to_the_ceiling(self):
        out = text.chunks(" ".join(["Ein kurzer Satz."] * 10), 50)
        self.assertTrue(all(len(c) <= 50 for c in out), out)
        self.assertEqual(" ".join(out), " ".join(["Ein kurzer Satz."] * 10))

    def test_one_long_sentence_stays_whole(self):
        long = "Ein " + "sehr " * 100 + "langer Satz ohne Ende."
        self.assertEqual(text.chunks(long, 300), [long])

    def test_paragraphs_never_merge(self):
        out = text.chunks("Erster Absatz.\n\nZweiter Absatz.", 300)
        self.assertEqual(out, ["Erster Absatz.", "Zweiter Absatz."])

    def test_nothing_is_lost(self):
        src = ("Guten Morgen. Dein Briefing für Donnerstag, den 10. September. "
               "Zuerst deine E-Mails. Sieben neue Nachrichten, drei lohnen einen Blick. "
               "Der Termin ist am Dienstag, den 15. September, um 9:40 Uhr.")
        out = text.chunks(src, 60)
        self.assertEqual(" ".join(out), src)
        self.assertTrue(any("den 10. September" in c for c in out))
        self.assertTrue(any("den 15. September" in c for c in out))

    def test_empty_text_is_no_pieces(self):
        self.assertEqual(text.chunks("   \n\n  ", 300), [])


if __name__ == "__main__":
    unittest.main()
