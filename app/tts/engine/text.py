"""Sentence splitting for the Higgs engine (ADR-0085 §4, [[tts-text-splitter]]).

WHY THE ENGINE AND NOT THE PORTAL: the ~300-character ceiling is Higgs's own — its port
stops only on the model's own end token, so a long piece runs to the 2048-token cap and
emits silence for the rest of it (round 1, 2026-09-11). Kokoro copes with whole text and
keeps needing no splitter, so the portal keeps ADR-0043's engine-agnostic contract and
this lives here, behind the engine's door.

THE DATE RULE IS NARROWER THAN THE BENCH'S. The rig put `\\d{1,2}\\.` in the abbreviation
list, which stops the split after ANY sentence ending in a one- or two-digit number — in
both languages ("leave by 10:30. From there…" never split). What Daniel actually heard was
the pause inside a German ordinal date ("den 15. September"), so the rule here needs the
month on the OTHER side of the break: a 1–2 digit number, then a German month name. An
English sentence ending in a number splits normally again.
"""
from __future__ import annotations

import re

# Higgs's per-call ceiling, measured: 300-character pieces took the German clone briefing
# from WER 0.676 to 0.071 (round 2, 2026-09-11). The default; TTS_ENGINE_MAX_CHARS moves it.
MAX_CHARS = 300

MONTHS_DE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
             "September", "Oktober", "November", "Dezember")

# A break after . ! ? … when the next word starts a sentence — the rig's regex, unchanged.
_BREAK = re.compile(r"(?<=[.!?…»“\"])\s+(?=[„»\"(A-ZÄÖÜ0-9])")

# Never a sentence end after a known abbreviation: "Dr. Petersen" stays one sentence,
# because a splitter-made pause inside a name would be charged to the engine.
_ABBREV = re.compile(r"\b(?:Dr|Mr|Mrs|Ms|Prof|St|Apt|Nr|No|Vol|ca|bzw|ggf|usw|etc|vs|approx|"
                     r"max|min|Min|Est|ext|OG|z\.B|u\.a|d\.h|i\.e|e\.g|a\.m|p\.m)\.$")

_ORDINAL_END = re.compile(r"\b\d{1,2}\.$")
_MONTH_START = re.compile(r"(?:%s)\b" % "|".join(MONTHS_DE))


def _is_ordinal_date(cur: str, nxt: str) -> bool:
    """`cur` ends in a 1–2 digit ordinal and `nxt` opens with a German month: one date."""
    return bool(_ORDINAL_END.search(cur)) and bool(_MONTH_START.match(nxt))


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def split_sentences(para: str) -> list[str]:
    """One paragraph's sentences, abbreviations and German ordinal dates kept whole."""
    pieces = [p.strip() for p in _BREAK.split(para) if p.strip()]
    out, cur = [], ""
    for i, s in enumerate(pieces):
        cur = f"{cur} {s}".strip()
        nxt = pieces[i + 1] if i + 1 < len(pieces) else ""
        if _ABBREV.search(cur):
            continue                       # the break fell after an abbreviation: gather on
        if nxt and _is_ordinal_date(cur, nxt):
            continue                       # "den 15." + "September 2026" is one date
        out.append(cur)
        cur = ""
    if cur:
        out.append(cur)
    return out


def chunks(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Sentence groups of at most `max_chars`. A single longer sentence stays whole —
    cutting mid-sentence would put a pause where the writer put none, and the guard
    (audio.py) is what catches a piece the model then fumbles."""
    out, cur = [], ""
    for para in paragraphs(text):
        for s in split_sentences(para):
            if cur and len(cur) + 1 + len(s) > max_chars:
                out.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            out.append(cur)
            cur = ""
    return out
