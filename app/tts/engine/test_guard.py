"""The guard's verdict — the thing that decides a piece is worth another attempt.

Round 1's failure it exists to catch: a piece speaking ~5 s of its 600 characters and then
emitting silence to the token cap, which reads as a fluent render and loses the text."""
import unittest

import numpy as np

from engine import child


def _speech(seconds, sr=24000):
    t = np.arange(int(sr * seconds), dtype=np.float32) / sr
    return (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


class CapTokens(unittest.TestCase):
    def test_the_cap_grows_with_the_text(self):
        self.assertLess(child.cap_tokens("kurz"), child.cap_tokens("kurz " * 50))

    def test_the_cap_never_exceeds_the_ports_own(self):
        self.assertEqual(child.cap_tokens("x" * 100000), child.TOKEN_CAP)

    def test_a_300_char_piece_fits_well_inside_the_port_ceiling(self):
        self.assertLess(child.cap_tokens("x" * 300), child.TOKEN_CAP)


class Verdict(unittest.TestCase):
    def test_a_full_piece_passes(self):
        piece = "x" * 160                      # 10 s of expected speech at 16 chars/s
        wav = _speech(9.0)
        v = child.verdict(wav, 24000, piece, child.cap_tokens(piece))
        self.assertTrue(v["ok"], v)

    def test_round_ones_silence_is_caught(self):
        piece = "x" * 600                      # 37.5 s expected
        wav = np.concatenate([_speech(5.0), np.zeros(24000 * 70, dtype=np.float32)])
        v = child.verdict(wav, 24000, piece, child.cap_tokens(piece))
        self.assertFalse(v["ok"])
        self.assertTrue(v["short"])

    def test_running_to_the_cap_is_caught_even_when_loud(self):
        piece = "x" * 160
        cap = child.cap_tokens(piece)
        wav = _speech(cap / child.FRAMES_PER_S)     # the loop ran the whole cap
        v = child.verdict(wav, 24000, piece, cap)
        self.assertTrue(v["hit_cap"])
        self.assertFalse(v["ok"])

    def test_the_verdict_reports_what_it_measured(self):
        piece = "x" * 160
        v = child.verdict(_speech(9.0), 24000, piece, child.cap_tokens(piece))
        self.assertEqual(sorted(v), ["cap_tokens", "expected_s", "hit_cap", "ok", "short", "spoken_s"])

    def test_an_impossible_ratio_refuses_everything(self):
        # How the retry branch is fired on purpose (TTS_ENGINE_MIN_RATIO=99, 2026-09-12).
        piece = "x" * 160
        v = child.verdict(_speech(9.0), 24000, piece, child.cap_tokens(piece), min_ratio=99.0)
        self.assertFalse(v["ok"])


class Classify(unittest.TestCase):
    def test_a_load_failure_is_always_the_cards(self):
        self.assertEqual(child._classify(RuntimeError("anything"), "load"), "card")

    def test_a_hip_error_mid_job_is_the_cards(self):
        self.assertEqual(child._classify(RuntimeError("HIP error: illegal address"), "job"), "card")

    def test_a_plain_job_error_blames_nothing(self):
        self.assertEqual(child._classify(ValueError("bad text"), "job"), "job")


if __name__ == "__main__":
    unittest.main()
