"""Waveforms for the Higgs engine: the guard's measurements, the join, and WAV in and out.

NO soundfile, NO ffmpeg — [measured 2026-09-12, inside the image] the chosen vendor image
(ADR-0085 §3) carries neither, and the whole reason it was chosen is that the estate
installs nothing on top of it. So the registry's clips are read with the stdlib's `wave`
and the answer is written the same way; format conversion is the portal's (ADR-0085 §5).
numpy IS in the image, and the guard's frame maths wants it.
"""
from __future__ import annotations

import io
import wave

import numpy as np

SAMPLE_RATE = 24000        # the port's own; read back from the model's config at load
GAP_S = 0.35               # the rig's silence between pieces, unchanged


def frame_rms(x: np.ndarray, sr: int, win_s: float = 0.02) -> np.ndarray:
    n = max(1, int(sr * win_s))
    m = len(x) // n
    return np.sqrt(np.mean(x[:m * n].reshape(m, n) ** 2, axis=1)) if m else np.zeros(0, dtype=np.float32)


def spoken_seconds(x: np.ndarray, sr: int, rel: float = 0.03, floor: float = 1e-3) -> float:
    """Seconds of 20 ms frames louder than a thirtieth of the loudest frame (-30 dB).
    Coarse, and that is the point: it tells 5 s of speech followed by 75 s of silence —
    Higgs's round-1 failure — from 40 s of speech."""
    r = frame_rms(x, sr)
    return float(np.sum(r > max(float(r.max()) * rel, floor)) * 0.02) if r.size else 0.0


def trim_trailing(x: np.ndarray, sr: int, keep_s: float = 0.3,
                  rel: float = 0.03, floor: float = 1e-3) -> np.ndarray:
    """Cut the silence after the last frame above -30 dB, keeping keep_s — the codec's
    padding, never prosody."""
    r = frame_rms(x, sr)
    if not r.size:
        return x
    idx = np.nonzero(r > max(float(r.max()) * rel, floor))[0]
    if not idx.size:
        return x
    return x[:min(len(x), int((idx[-1] + 1) * 0.02 * sr + keep_s * sr))]


def join(parts: list, sr: int, gap_s: float = GAP_S) -> np.ndarray:
    gap = np.zeros(int(sr * gap_s), dtype=np.float32)
    seq = []
    for i, p in enumerate(parts):
        if i:
            seq.append(gap)
        seq.append(np.asarray(p, dtype=np.float32).reshape(-1))
    return np.concatenate(seq) if seq else np.zeros(0, dtype=np.float32)


def read_wav(path: str) -> tuple[np.ndarray, int]:
    """A registry clip as mono float32 + its rate. Every voice in /tank/tts/voices is
    16-bit PCM mono at 24 kHz [read 2026-09-12]; 8- and 32-bit integer PCM are handled
    too, and anything else is refused BY NAME with the fix, never guessed at — a
    mis-scaled reference clip would come back as a quietly wrong voice."""
    with wave.open(path, "rb") as w:
        if w.getcomptype() != "NONE":
            raise ValueError(f"{path}: compressed WAV ({w.getcompname()}) — the registry holds PCM")
        width, channels, sr, frames = w.getsampwidth(), w.getnchannels(), w.getframerate(), w.getnframes()
        raw = w.readframes(frames)
    if width == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 4:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    elif width == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"{path}: {width * 8}-bit PCM is not read here — re-cut the clip as 16-bit")
    if channels > 1:
        x = x.reshape(-1, channels).mean(axis=1)
    return x.astype(np.float32, copy=False), sr


def wav_bytes(x: np.ndarray, sr: int) -> bytes:
    """16-bit PCM mono, clipped — what the door answers and what the portal transcodes."""
    pcm = np.clip(np.asarray(x, dtype=np.float32).reshape(-1), -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def write_wav(path: str, x: np.ndarray, sr: int) -> int:
    data = wav_bytes(x, sr)
    with open(path, "wb") as fh:
        fh.write(data)
    return len(data)
