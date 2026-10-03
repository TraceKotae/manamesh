"""Text on its way to the speech portal: markdown flattened into prose, and the voice picked
for its language.

Two consumers: the spoken morning briefing (handlers/briefing.py, ADR-0046) and the spoken
workspace answers (handlers/speak_reply.py, ADR-0087). An answer is rewritten for listening
by a model first; `speech_text` strips whatever markup that rewrite still carries, and is
what reads the answer as written when the rewrite fails.
"""
from __future__ import annotations

import re

# One Higgs voice per language, for every pipeline (ADR-0085 §2, Daniel). The portal does no
# language detection by design, so a caller that may send either language names the voice.
VOICES = {"de": "pick_de_prose_04", "en": "boson_mabel"}

# Short words that give a text's language away. A word spelled the same in both languages
# is in neither list — `in`, `so`, `was`, `also`, `will`, `an`, `am`, `um`, `man`, `her`,
# `war`, `gut` — because it would count for both.
_GERMAN = frozenset("""
    der die das den dem des ein eine einen einem einer und oder aber nicht kein keine keinen
    ist sind bin bist hat habe haben hatte wird werden wurde kann muss soll ich du sie wir ihr
    es sich mit auf für von zu zum zur im bei nach aus über unter vom noch nur schon auch wenn
    dann dass weil wie ob hier jetzt mehr sehr diese dieser dieses gibt ja nein
""".split())
_ENGLISH = frozenset("""
    the a and or but not no is are be been were has have had does do did can could would
    should shall must i you he she we they it its my me your our their this that these those
    of to for with from on at by as into about there here now just only then than what which
    who when where why how yes
""".split())


def detect_language(text: str) -> str:
    """"de" or "en" for a text, by the majority of the telling words above; a letter only
    German writes (ä ö ü ß) counts once per word. A tie — which includes a text with no
    telling word at all — is English (Daniel's pick, 2026-09-15)."""
    words = re.findall(r"[a-zäöüß]+", text.lower())
    german = sum(1 for w in words if w in _GERMAN or re.search(r"[äöüß]", w))
    english = sum(1 for w in words if w in _ENGLISH)
    return "de" if german > english else "en"


def files_changed(count: int, language: str) -> str:
    """How many files an answer's run changed, as the one sentence a spoken answer ends on
    (Daniel, 2026-10-03: "3 files changed"), in the language its voice speaks."""
    if language == "de":
        return "1 Datei geändert." if count == 1 else f"{count} Dateien geändert."
    return "1 file changed." if count == 1 else f"{count} files changed."


def strip_for_speech(markdown: str) -> str:
    """Flatten markdown into TTS-friendly prose: links keep their
    text, headings become short sentences, list markers, emphasis and emoji
    drop (calendar titles carry 👍/🔒 markers the engine would vocalize)."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", markdown)   # [text](url) -> text
    text = re.sub(r"(?m)^#{1,6}\s*(.+?)\s*$", r"\1.", text)     # heading -> sentence
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)                # list markers
    text = re.sub(r"(?m)^\s*\d+\.\s+", "", text)                # numbered lists
    text = re.sub(r"`{1,3}([^`]*)`{1,3}", r"\1", text)          # code spans
    text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)        # emphasis
    text = re.sub(r"(?m)^\s*(---|___|\*\*\*)\s*$", "", text)    # rules
    text = re.sub(r"https?://\S+", "", text)                    # stray bare URLs
    text = re.sub(                                              # emoji / symbols
        "[\U0001F000-\U0001FAFF←-⯿️‍]", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _wikilink_name(match: re.Match) -> str:
    target = match.group(1).split("#", 1)[0]
    return target.rsplit("/", 1)[-1].removesuffix(".md")


def speech_text(markdown: str) -> str:
    """An assistant answer as something worth hearing. What a chat answer carries and the
    briefing never does goes first — code blocks (never read aloud), images and embeds,
    `[[wikilinks]]` (the note's name, or its alias), tables (a row becomes its cells) and
    quote markers — then strip_for_speech does the rest. Empty when nothing speakable is
    left, e.g. an answer that is only a code block."""
    text = re.sub(r"(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)", "", markdown)
    text = re.sub(r"!\[\[[^\]]*\]\]", "", text)                       # ![[embed]]
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)                  # ![image](url)
    text = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", text)         # [[note|alias]]
    text = re.sub(r"\[\[([^\]]*)\]\]", _wikilink_name, text)          # [[folder/note]]
    text = re.sub(r"(?m)^[ \t]*\|?[ \t]*:?-{3,}:?[ \t]*(\|[ \t]*:?-{3,}:?[ \t]*)*\|?[ \t]*$",
                  "", text)                                           # table rule rows
    text = re.sub(r"(?m)^[ \t]*\|(.*)\|[ \t]*$",
                  lambda m: ", ".join(c.strip() for c in m.group(1).split("|") if c.strip()),
                  text)                                               # table rows
    text = re.sub(r"(?m)^[ \t]*>[ \t]?", "", text)                    # quote markers
    text = re.sub(r"[℀-⅏]", "", text)                       # ℹ and its kin
    return strip_for_speech(text)
