"""The speech models a room can choose to read its answers aloud, and the voice each one reads
each language in (ADR-0087, amended 2026-11-06).

One table, read by both processes: the bot offers its keys to `!tts-eng` and `!tts-ger` and
refuses anything else, and the worker's `speak_reply` sends the speech portal the model and its
voice. A new model is a line here once the portal can route to it (`app/tts/app/engines.py`) —
higgs and kokoro only for now, Daniel's call: *"We keep only kokoro and higgs for now (to be
explicit about the different models - we dont add them now.)"*

The voice is per model because the portal's engines share no voice names (ADR-0085 §8). Higgs
clones from a clip in /tank/tts/voices, one per language (ADR-0085 §2). Kokoro picks one of the
voices baked into its image, and none of them is German [measured 2026-11-06, `GET
/v1/audio/voices`], so it reads German in `af_heart` too: mangled, and accepted (Daniel,
2026-11-06: *"setting !tts-ger kokoro results in mangled speach accepted"*).
"""
from __future__ import annotations

# model -> language -> voice. The languages are the two speech.detect_language tells apart.
VOICES: dict[str, dict[str, str]] = {
    "higgs": {"de": "pick_de_prose_04", "en": "boson_mabel"},
    "kokoro": {"de": "af_heart", "en": "af_heart"},
}

# What a room reads with until a command says otherwise — and what every room from before the
# commands reads with: the card, as it did.
DEFAULT_MODEL = "higgs"
