"""D&D transcription layer: whisper parameters, corrections, repetition
collapse, per-speaker merge.

Ported from the old worker (dnddiscordtranscriptionpipeline
processing-service/transcribe.py @ 921df47). The pure functions are VERBATIM —
test_transcribe.py is the old suite and acts as the compatibility oracle; the
structural change is the transport split: the generic HTTP client lives in
app.whisperclient (estate-shared shape), this module owns everything D&D.

apply_corrections is the one pure function that departs from the port
([[dnd-corrections-boundaries]], 2026-09-12) — see the comment above it.
"""

import json
import logging
import re
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from app import config
from app.whisperclient import Segment, TranscriptionResult, transcribe_file

logger = logging.getLogger(__name__)

# Path to corrections file
CORRECTIONS_FILE = Path(__file__).parent / "corrections.json"

# The old worker's whisper parameter set (server-side oracle-tested): the German D&D
# context prompt + the anti-hallucination thresholds. Sent verbatim; the opt-in levers
# (hotwords, vad_parameters) are added by build_whisper_params and stay UNSENT by
# default — parameter-faithful to the old worker with ONE deliberate departure:
#
# `language` is NOT sent (dropped 2026-09-09, [[whisper-language-auto]]). The old set
# carried `"language": "de"`, and that token is whisper's OUTPUT language: on English
# speech it made the model TRANSLATE rather than transcribe ("dropped to nine hit
# points. I rolled a Fireball, eight d6" came back as "droppte 9 hits ich habe eine
# feuerballe 86"; "unrelated" as "unerlässlich"). Measured on the golden record: word
# for word identical on every German-dominant track, CPU and card alike, and 6.7x fewer
# errors on the English DM track (0.614 -> 0.092). With the field absent, faster-whisper
# detects the language once per file from the first 30 s of VAD-filtered speech, so
# leading silence is not a hazard; whichever language the speaker opens in decides the
# file. `multilingual=True` (per-segment) was measured worse (0.450) and is not the fix.
DND_WHISPER_PARAMS = {
    "response_format": "verbose_json",
    "vad_filter": "true",
    "prompt": "Dungeons and Dragons Spielsitzung. Rollenspiel-Abenteuer mit Kampf, Magie und Erkundung. Fireball, Counterspell, Healing Word, advantage, disadvantage, spell slot, nat 20, attack of opportunity, saving throw, Backstory, Session, Party, Hexblade, Warlock, Sorcerer.",
    "temperature": "0.0,0.2,0.4,0.6,0.8,1.0",
    "beam_size": "5",
    "condition_on_previous_text": "false",
    "compression_ratio_threshold": "2.4",
    "log_prob_threshold": "-1.0",
    "no_speech_threshold": "0.6",
    "repetition_penalty": "1.0",
    "hallucination_silence_threshold": "2.0",
}


def _load_corrections_file() -> dict:
    """The whole corrections document, or {} if it cannot be read."""
    if not CORRECTIONS_FILE.exists():
        return {}
    try:
        with open(CORRECTIONS_FILE) as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        logger.warning(f"Failed to load corrections: {e}")
        return {}


def load_corrections() -> dict[str, str]:
    """The whole-word corrections: a misheard form -> the canonical name."""
    return _load_corrections_file().get("transcription_corrections", {})


def load_word_endings() -> dict[str, str]:
    """The word-ending corrections: a word ENDING in this -> the canonical name.

    For a name the engine mangles at the front but never at the back: whisper
    writes Hokulani thirteen ways (okulani, hukulani, rukulani, bokulani, …) and
    `kulani` catches the family, unseen manglings included.
    """
    return _load_corrections_file().get("word_ending_corrections", {})


# Corrections match on WORD BOUNDARIES, in ONE pass, longest key first — a
# deliberate departure from the old worker's substring replace, which is the
# second departure this module carries after the dropped `language` field
# ([[dnd-corrections-boundaries]], 2026-09-12; the coverage numbers are in that
# task's Log). The old loop had three defects, all measured on the golden record:
#
#   1. No boundaries, so a key fired INSIDE a longer word — `Bael` -> `Bel` made
#      `Baelfeuer` into `Belfeuer` — and a key that is a whole word could not be
#      written at all (`kulani` -> `Hokulani` would have made `HoHokulani`).
#   2. Sequential passes, so a rule rewrote another rule's output and the result
#      depended on the ORDER of the keys in the JSON file: with `Thora` -> `Toran`
#      ahead of `Thoran` -> `Toran`, `Thoran` came out as `Torann`. One pass over
#      one longest-first alternation makes the file's order not matter.
#   3. Nothing kept the German genitive/plural the engine writes on these names —
#      hence the optional trailing -s (and the English `'s`), carried over to the
#      correction: `Krakans` -> `Krakkans`. Strict boundaries alone would have
#      LOST 8 such occurrences across the 10 golden-record runs, which is why the
#      suffix is part of the rule and not a later refinement.
_SUFFIX = r"('s|’s|s)?"

# A key of several words matches them joined by spaces or hyphens alike: whisper writes
# "Tuk-Tun" as readily as "Tuk Tun", and a key written one way missed the other
# ([[misheard-names-second-round]], 2026-11-15). The lookup reads the matched words the
# same way, so a hyphenated shape never needs a key of its own.
_JOIN = re.compile(r"[\s-]+")


def _key_pattern(key: str) -> str:
    return r"[\s-]+".join(re.escape(part) for part in _JOIN.split(key))


def _lookup_key(text: str) -> str:
    return _JOIN.sub(" ", text).casefold()


@lru_cache(maxsize=8)
def _whole_word_matcher(items: tuple[tuple[str, str], ...]) -> tuple[re.Pattern, dict]:
    keys = sorted((k for k, _ in items), key=len, reverse=True)
    alt = "|".join(_key_pattern(k) for k in keys)
    return (re.compile(rf"\b({alt}){_SUFFIX}\b", re.IGNORECASE),
            {_lookup_key(k): v for k, v in items})


@lru_cache(maxsize=8)
def _word_ending_matcher(items: tuple[tuple[str, str], ...]) -> tuple[re.Pattern, dict]:
    keys = sorted((k for k, _ in items), key=len, reverse=True)
    alt = "|".join(re.escape(k) for k in keys)
    return (re.compile(rf"\w*({alt}){_SUFFIX}\b", re.IGNORECASE),
            {_lookup_key(k): v for k, v in items})


def apply_corrections(
    text: str,
    corrections: dict[str, str],
    word_endings: dict[str, str] | None = None,
) -> str:
    """Apply transcription corrections to text (case-insensitive, whole words).

    A key matches a whole word — plus a trailing -s / 's, which is kept. All keys
    are tried in one pass, longest first, so no correction can rewrite another's
    output and the order of the JSON file carries no meaning. `word_endings` keys
    match the END of a word instead of the whole of it.
    """
    for table, build in ((corrections, _whole_word_matcher),
                         (word_endings or {}, _word_ending_matcher)):
        if not table:
            continue
        pattern, lookup = build(tuple(sorted(table.items())))
        text = pattern.sub(
            lambda m: lookup[_lookup_key(m.group(1))] + (m.group(2) or ""), text
        )
    return text


def normalize_for_comparison(text: str) -> str:
    """Normalize text for comparison: lowercase, collapse whitespace, strip punctuation and speaker prefixes."""
    # Remove speaker prefixes like **speaker:**
    text = re.sub(r'\*\*[^*]+\*\*:?\s*', '', text)
    text = ' '.join(text.lower().split())
    return text.strip('.,!?;: ')


def collapse_repetitions(text: str, max_repeats: int = 2) -> str:
    """
    Collapse excessive consecutive repetitions of single words.

    Keeps up to max_repeats occurrences. Handles patterns like:
      "ähm, ähm, ähm, ähm, ähm" -> "ähm, ähm"
      "Ja. Ja. Ja. Ja." -> "Ja. Ja."
      "und und und und" -> "und und"
      "nein, nein" -> "nein, nein" (unchanged, only 2)
    """
    # Match a word repeated 3+ times with separators (comma, period, space) between
    pattern = re.compile(
        r'\b([\w\u00e4\u00f6\u00fc\u00c4\u00d6\u00dc\u00df]+)\b'
        r'(?:\s*[.,!?]?\s*,?\s*\b\1\b){' + str(max_repeats) + r',}',
        re.IGNORECASE,
    )

    def replace_with_max(match: re.Match) -> str:
        word = match.group(1)
        # Detect the separator style from the original match
        full = match.group(0)
        after_first = full[len(word):]
        sep_match = re.match(r'(\s*[.,!?]?\s*,?\s*)', after_first)
        sep = sep_match.group(1) if sep_match else ' '
        return sep.join([word] * max_repeats)

    return pattern.sub(replace_with_max, text).strip()


def collapse_repeated_sentences(text: str, max_repeats: int = 2) -> str:
    """
    Collapse consecutive repeated sentences.

    Handles patterns like:
      "Sentence one. Sentence one. Sentence one." -> "Sentence one. Sentence one."
    """
    # Split into sentences (capturing the delimiter)
    sentence_pattern = re.compile(r'([^.!?]*[.!?]+)')
    parts = sentence_pattern.findall(text)

    if not parts:
        return text

    # Capture any trailing text without sentence-ending punctuation
    remainder = sentence_pattern.sub('', text).strip()

    result = []
    prev_norm = None
    repeat_count = 0

    for sentence in parts:
        sentence = sentence.strip()
        if not sentence:
            continue

        norm = normalize_for_comparison(sentence)

        # Skip very short "sentences" (likely fragments)
        if len(norm) < 3:
            result.append(sentence)
            prev_norm = None
            repeat_count = 0
            continue

        if norm == prev_norm:
            repeat_count += 1
            if repeat_count <= max_repeats:
                result.append(sentence)
            # else: skip this duplicate
        else:
            result.append(sentence)
            prev_norm = norm
            repeat_count = 1

    output = ' '.join(result)
    if remainder:
        output += ' ' + remainder

    return output.strip()


def collapse_repeated_phrases(text: str, max_repeats: int = 2) -> str:
    """
    Collapse repeated phrases (3+ words) that appear consecutively.

    Handles mid-sentence patterns like:
      "Das ist ein bisschen Das ist ein bisschen Das ist ein bisschen"
      -> "Das ist ein bisschen Das ist ein bisschen"
    """
    # Match a phrase of 3-20 words repeated 3+ times consecutively
    pattern = re.compile(
        r'((?:\S+\s+){3,20}?)(\1){' + str(max_repeats) + r',}',
        re.IGNORECASE
    )

    def replace_with_max(match: re.Match) -> str:
        phrase = match.group(1)
        # Keep trailing space for continuation
        return phrase * max_repeats

    # Apply multiple times to catch nested patterns
    prev = None
    iterations = 0
    max_iterations = 10  # Safety limit
    while prev != text and iterations < max_iterations:
        prev = text
        text = pattern.sub(replace_with_max, text)
        iterations += 1

    return text.strip()


def collapse_interleaved_repetitions(text: str, max_repeats: int = 2) -> str:
    """
    Collapse repetitive patterns that span across speaker changes.

    Handles patterns where a speaker repeats the same phrase multiple times
    throughout the transcript, even with other speakers in between:

      **A:** Sentence X. **B:** Something. **A:** Sentence X. **B:** Other. **A:** Sentence X.
      -> **A:** Sentence X. **B:** Something. **A:** Sentence X. **B:** Other.

    This catches Whisper hallucinations where one speaker's content is
    hallucinated repeatedly throughout the recording.
    """
    # Split into speaker blocks
    block_pattern = re.compile(r'(\*\*[^*]+\*\*:?\s*)')
    parts = block_pattern.split(text)

    # parts alternates: [pre-text, speaker1, content1, speaker2, content2, ...]
    if len(parts) < 3:
        return text

    # Build list of (speaker, content) tuples
    blocks = []
    i = 0
    # Handle any text before first speaker marker
    if parts[0].strip():
        blocks.append(('', parts[0].strip()))
        i = 1
    else:
        # Text starts with speaker marker, skip empty first part
        i = 1

    while i < len(parts) - 1:
        speaker = parts[i].strip()
        content = parts[i + 1].strip() if i + 1 < len(parts) else ''
        if speaker:
            blocks.append((speaker, content))
        i += 2

    if len(blocks) < 2:
        return text

    # Track ALL content seen from each speaker as clusters of similar content
    # Maps speaker -> list of [canonical_norm, count]
    speaker_content_clusters: dict[str, list[list]] = {}

    result_blocks = []
    filtered_count = 0

    for speaker, content in blocks:
        content_norm = normalize_for_comparison(content)

        # Skip empty or very short blocks
        if not content_norm or len(content_norm) < 10:
            result_blocks.append((speaker, content))
            continue

        # Find if this content matches any existing cluster for this speaker
        matched_cluster_idx = None
        if speaker in speaker_content_clusters:
            for idx, cluster in enumerate(speaker_content_clusters[speaker]):
                canonical = cluster[0]
                # Check exact match - Whisper hallucinations are exactly identical
                if content_norm == canonical:
                    matched_cluster_idx = idx
                    break

        if matched_cluster_idx is not None:
            # Found a match - increment count
            speaker_content_clusters[speaker][matched_cluster_idx][1] += 1
            current_count = speaker_content_clusters[speaker][matched_cluster_idx][1]

            if current_count > max_repeats:
                # Skip this block - we've seen similar content too many times
                filtered_count += 1
                continue
        else:
            # New content for this speaker - create new cluster
            if speaker not in speaker_content_clusters:
                speaker_content_clusters[speaker] = []
            speaker_content_clusters[speaker].append([content_norm, 1])

        result_blocks.append((speaker, content))

    if filtered_count > 0:
        logger.info(f"Collapsed {filtered_count} interleaved repetitions")

    # Rebuild text
    result_parts = []
    for speaker, content in result_blocks:
        if speaker:
            result_parts.append(f"{speaker} {content}")
        else:
            result_parts.append(content)

    return ' '.join(result_parts).strip()


def collapse_interleaved_sentences(text: str, max_repeats: int = 2, min_length: int = 30) -> str:
    """
    Drop sentence-level duplicates tracked per-speaker across the entire transcript,
    regardless of block boundaries.

    Catches Whisper hallucinations where the same sentence is hallucinated repeatedly
    from one speaker, separated by legitimate content. This defeats both the
    consecutive-only `collapse_repeated_sentences` pass and the block-level exact-match
    `collapse_interleaved_repetitions` pass:

      **A:** Real sentence X. Halluc Y. Real sentence Z. Halluc Y.
      -> **A:** Real sentence X. Halluc Y. Real sentence Z.

    Sentences shorter than `min_length` (normalized) are always kept to preserve
    legitimate short utterances like "Ja.", "Stimmt.", "Okay.".
    """
    block_pattern = re.compile(r'(\*\*[^*]+\*\*:?\s*)')
    sentence_pattern = re.compile(r'([^.!?]*[.!?]+)')

    parts = block_pattern.split(text)
    if len(parts) < 3:
        return text

    # Parse into [(speaker_marker, [sentence, ...], remainder), ...].
    # speaker_marker is the raw captured group (preserves trailing whitespace).
    # remainder is any trailing fragment without sentence-ending punctuation.
    pre_text = parts[0]
    blocks: list[tuple[str, list[str], str]] = []
    i = 1
    while i < len(parts) - 1:
        speaker_marker = parts[i]
        content = parts[i + 1]
        sentences = [s.strip() for s in sentence_pattern.findall(content) if s.strip()]
        remainder = sentence_pattern.sub('', content).strip()
        blocks.append((speaker_marker, sentences, remainder))
        i += 2

    # Per-speaker counter of normalized sentences
    speaker_counts: dict[str, dict[str, int]] = {}
    filtered = 0

    new_blocks: list[tuple[str, list[str], str]] = []
    for speaker_marker, sentences, remainder in blocks:
        speaker_key = speaker_marker.strip()
        counter = speaker_counts.setdefault(speaker_key, {})
        kept: list[str] = []
        for s in sentences:
            norm = normalize_for_comparison(s)
            if len(norm) < min_length:
                kept.append(s)
                continue
            counter[norm] = counter.get(norm, 0) + 1
            if counter[norm] > max_repeats:
                filtered += 1
                continue
            kept.append(s)
        new_blocks.append((speaker_marker, kept, remainder))

    if filtered > 0:
        logger.info(f"Collapsed {filtered} interleaved sentence repetitions")

    # Reassemble. Drop blocks that became empty (no sentences AND no remainder).
    out: list[str] = []
    if pre_text:
        out.append(pre_text)
    for speaker_marker, sentences, remainder in new_blocks:
        if not sentences and not remainder:
            continue
        body = ' '.join(sentences)
        if remainder:
            body = (body + ' ' + remainder).strip()
        out.append(speaker_marker + body)

    return ' '.join(out).strip()


def collapse_all_repetitions(text: str, max_repeats: int = 2) -> str:
    """
    Apply all repetition collapsing in order: sentences, phrases, words, interleaved.

    This is the main entry point for cleaning up Whisper hallucinations.
    """
    original_len = len(text)

    # Pass 1: Collapse repeated sentences (within speaker blocks, consecutive only)
    text = collapse_repeated_sentences(text, max_repeats)

    # Pass 2: Collapse repeated phrases (mid-sentence)
    text = collapse_repeated_phrases(text, max_repeats)

    # Pass 3: Collapse repeated single words
    text = collapse_repetitions(text, max_repeats)

    # Pass 4: Collapse interleaved repetitions (across speaker changes, block-level)
    text = collapse_interleaved_repetitions(text, max_repeats)

    # Pass 5: Collapse interleaved sentences (per-speaker, sentence-level, across blocks)
    text = collapse_interleaved_sentences(text, max_repeats)

    # Clean up any double spaces introduced
    text = re.sub(r'  +', ' ', text)

    new_len = len(text)
    if original_len > new_len:
        reduction = (1 - new_len / original_len) * 100
        logger.info(f"Collapsed repetitions: {original_len} -> {new_len} chars ({reduction:.1f}% reduction)")

    return text.strip()


def filter_duplicate_segments(
    segments: list[Segment],
    max_repeats: int = 2,
    similarity_threshold: float = 0.95
) -> list[Segment]:
    """
    Filter out consecutive duplicate segments from the same speaker.

    This catches Whisper hallucinations where the same phrase is repeated
    in multiple consecutive segments during silence/noise.

    Args:
        segments: List of segments sorted by time
        max_repeats: Maximum number of identical segments to keep
        similarity_threshold: Fuzzy match threshold (0.0-1.0)

    Returns:
        Filtered list with duplicates removed
    """
    if not segments:
        return segments

    result = []
    prev_text_norm = None
    prev_speaker = None
    repeat_count = 0

    filtered_count = 0

    for seg in segments:
        text_norm = normalize_for_comparison(seg.text)

        # Check if this is a repeat from same speaker
        is_repeat = False
        if seg.speaker == prev_speaker and prev_text_norm:
            # Exact match
            if text_norm == prev_text_norm:
                is_repeat = True
            # Fuzzy match for longer texts (avoid false positives on short utterances)
            elif len(text_norm) > 20 and len(prev_text_norm) > 20:
                ratio = SequenceMatcher(None, text_norm, prev_text_norm).ratio()
                if ratio >= similarity_threshold:
                    is_repeat = True

        if is_repeat:
            repeat_count += 1
            if repeat_count < max_repeats:
                result.append(seg)
            else:
                filtered_count += 1
                # Skip this duplicate segment
        else:
            result.append(seg)
            prev_text_norm = text_norm
            prev_speaker = seg.speaker
            repeat_count = 1

    if filtered_count > 0:
        logger.info(f"Filtered {filtered_count} duplicate segments")

    return result


def build_whisper_params() -> dict[str, str]:
    """DND_WHISPER_PARAMS + model + the opt-in quality levers from config."""
    data = dict(DND_WHISPER_PARAMS)
    data["model"] = config.WHISPER_MODEL

    hotwords = config.WHISPER_HOTWORDS
    if hotwords == "auto":
        # Bias decoding toward the CANONICAL spellings — the corrections
        # values; the keys are the misspellings the corrections exist to fix.
        canonical = set(load_corrections().values()) | set(load_word_endings().values())
        hotwords = " ".join(sorted(canonical))
    if hotwords:
        data["hotwords"] = hotwords

    if config.WHISPER_VAD_PARAMETERS:
        data["vad_parameters"] = config.WHISPER_VAD_PARAMETERS

    return data


def transcribe_track(audio_path: Path, speaker_name: str) -> TranscriptionResult:
    """Transcribe one Craig speaker track with the D&D parameter contract."""
    logger.info(f"Transcribing {audio_path} for speaker {speaker_name}")
    return transcribe_file(
        audio_path,
        speaker_name,
        url=config.WHISPER_URL,
        data=build_whisper_params(),
        timeout=config.WHISPER_TIMEOUT,
        retries=config.WHISPER_RETRIES,
        backoff=config.WHISPER_RETRY_BACKOFF,
    )


# A speaker marker as the merge writes it, `**<username>:**` — the shape the collapse passes split
# speaker blocks on. Three of those passes join their pieces back with spaces, so a transcript came
# out as one line until 2026-11-14; the line breaks go in after every pass instead of inside them,
# which leaves each pass the input it always had: the words cannot change, only where lines end
# ([[transcript-one-turn-per-line]]).
_SPEAKER_MARKER = re.compile(r'\s*(\*\*[^*\n]+\*\*:?)')


def one_turn_per_line(text: str) -> str:
    """Start every speaker turn on a line of its own: the whitespace before each speaker
    marker becomes one line break, and nothing else changes."""
    return _SPEAKER_MARKER.sub(r'\n\1', text).strip()


def merge_transcripts(results: list[TranscriptionResult]) -> str:
    """
    Merge multiple speaker transcripts chronologically.

    Args:
        results: List of transcription results from different speakers

    Returns:
        Merged transcript with speaker labels, corrections applied,
        repetitions collapsed, and one speaker turn per line
    """
    # Load corrections
    corrections = load_corrections()
    word_endings = load_word_endings()
    if corrections or word_endings:
        logger.info(
            f"Loaded {len(corrections)} transcription corrections "
            f"and {len(word_endings)} word-ending corrections"
        )

    # Collect all segments
    all_segments: list[Segment] = []
    for result in results:
        all_segments.extend(result.segments)

    # Sort by start time
    all_segments.sort(key=lambda s: s.start)

    # Pass 0: Filter duplicate segments (catches hallucinations at source)
    all_segments = filter_duplicate_segments(all_segments)

    # Build merged transcript
    lines = []
    current_speaker = None

    for seg in all_segments:
        text = seg.text
        # Apply corrections if any
        if corrections or word_endings:
            text = apply_corrections(text, corrections, word_endings)

        if seg.speaker != current_speaker:
            current_speaker = seg.speaker
            lines.append(f"\n**{current_speaker}:** {text}")
        else:
            lines.append(text)

    merged = " ".join(lines).strip()

    # Apply all repetition collapsing (sentences, phrases, words), then give every
    # speaker turn its own line — last, so the passes see what they always saw.
    return one_turn_per_line(collapse_all_repetitions(merged))


def parse_speaker_from_filename(filename: str) -> str:
    """
    Extract speaker name from Craig recording filename: {track}-{username}.flac,
    the username with every character outside [A-Za-z0-9] made `_`.

    The two Craigs name a track differently, and both must read the same:
        v3   1-player1.flac          -> player1
        v2   1-player1_0.flac        -> player1
        v3   4-player6.flac    -> player6   (username contains _)
        v2   4-player6_0.flac  -> player6
        v3   1-player3.flac         -> player3        (starts and ends with _)
        v2   1-player3_0.flac       -> player3
    The `_0` is v2's, and it is no segment: v2's cook appended `#<discriminator>`
    to every name (cook/userinfo.js compared the discriminator with the NUMBER 0,
    and Discord sends the string "0", so the bare-name branch never ran), and `#`
    became `_`. v3 compares with the string and writes the bare username; the
    accounts that still have a real discriminator — bots — keep `_<discriminator>`
    in both (`Avrae_6944`), and that stays part of the name. So exactly one
    trailing `_0` is dropped. A v3 username that itself ends in `_0` would lose it
    ([[craig-v3-hop]], session 2 — the roster has none).
    """
    # Remove extension
    name = Path(filename).stem

    # Split by dash, take second part
    parts = name.split("-", 1)
    if len(parts) < 2:
        return name

    username = parts[1]
    return username[:-2] if username.endswith("_0") and len(username) > 2 else username
