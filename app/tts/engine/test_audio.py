"""WAV in and out with the stdlib, and the frame maths the guard's verdict rests on.

The image carries no soundfile, so every byte of this path is ours: a mis-scaled reference
clip would come back as a quietly wrong voice, which is exactly the failure no listener
attributes to a decoder."""
import io
import unittest
import wave

import numpy as np

from engine import audio


def _tone(seconds=1.0, sr=24000, amp=0.5, freq=220.0):
    t = np.arange(int(sr * seconds), dtype=np.float32) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _write(path, x, sr=24000, width=2, channels=1):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(sr)
        scale = {1: 127.0, 2: 32767.0, 4: 2147483647.0}[width]
        dtype = {1: np.uint8, 2: "<i2", 4: "<i4"}[width]
        pcm = np.clip(x, -1.0, 1.0) * scale
        w.writeframes((pcm + 128 if width == 1 else pcm).astype(dtype).tobytes())


class WavRoundTrip(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()

    def test_16_bit_round_trip(self):
        x = _tone()
        p = f"{self.dir}/a.wav"
        audio.write_wav(p, x, 24000)
        y, sr = audio.read_wav(p)
        self.assertEqual(sr, 24000)
        self.assertEqual(len(y), len(x))
        self.assertLess(float(np.abs(x - y).max()), 1e-3)   # 16-bit quantisation only

    def test_written_header_is_mono_16_bit(self):
        data = audio.wav_bytes(_tone(0.1), 24000)
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, 24000))

    def test_stereo_is_downmixed(self):
        x = _tone(0.2)
        p = f"{self.dir}/st.wav"
        _write(p, np.repeat(x, 2), channels=2)
        y, _ = audio.read_wav(p)
        self.assertEqual(len(y), len(x))

    def test_8_and_32_bit_are_read(self):
        for width in (1, 4):
            p = f"{self.dir}/w{width}.wav"
            _write(p, _tone(0.1), width=width)
            y, sr = audio.read_wav(p)
            self.assertEqual(sr, 24000)
            self.assertLess(float(np.abs(y).max()), 1.01)

    def test_an_unread_width_is_refused_by_name(self):
        p = f"{self.dir}/w3.wav"
        with wave.open(p, "wb") as w:
            w.setnchannels(1); w.setsampwidth(3); w.setframerate(24000)
            w.writeframes(b"\x00" * 300)
        with self.assertRaises(ValueError) as e:
            audio.read_wav(p)
        self.assertIn("24-bit", str(e.exception))

    def test_clipping_never_wraps(self):
        loud = np.array([2.0, -2.0, 0.0], dtype=np.float32)
        with wave.open(io.BytesIO(audio.wav_bytes(loud, 24000))) as w:
            pcm = np.frombuffer(w.readframes(3), dtype="<i2")
        self.assertEqual(list(pcm), [32767, -32767, 0])


class FrameMaths(unittest.TestCase):
    def test_spoken_seconds_ignores_trailing_silence(self):
        x = np.concatenate([_tone(2.0), np.zeros(24000 * 3, dtype=np.float32)])
        self.assertAlmostEqual(audio.spoken_seconds(x, 24000), 2.0, delta=0.1)

    def test_spoken_seconds_of_silence_is_zero(self):
        self.assertEqual(audio.spoken_seconds(np.zeros(24000, dtype=np.float32), 24000), 0.0)

    def test_trim_trailing_keeps_a_little(self):
        x = np.concatenate([_tone(1.0), np.zeros(24000 * 4, dtype=np.float32)])
        out = audio.trim_trailing(x, 24000)
        self.assertGreater(len(out) / 24000, 1.0)
        self.assertLess(len(out) / 24000, 1.5)

    def test_trim_leaves_speech_alone(self):
        x = _tone(1.0)
        self.assertEqual(len(audio.trim_trailing(x, 24000)), len(x))

    def test_join_inserts_one_gap_between_pieces(self):
        a, b = _tone(1.0), _tone(1.0)
        out = audio.join([a, b], 24000, gap_s=0.35)
        self.assertEqual(len(out), len(a) + len(b) + int(24000 * 0.35))

    def test_join_of_nothing_is_empty(self):
        self.assertEqual(len(audio.join([], 24000)), 0)


if __name__ == "__main__":
    unittest.main()
