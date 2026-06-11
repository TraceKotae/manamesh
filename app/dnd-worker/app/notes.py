"""Session-notes generation: prompt assembly, entity extraction, vault writes.

Ported from the old pipeline (dnddiscordtranscriptionpipeline
processing-service/ollama.py + the session-file logic of processor.py
@ 921df47). The parsing/templating functions are intent-verbatim; the
structural changes are:

  - transport: the claude pod (app.claudeclient) instead of a local CLI /
    Ollama — model + effort per stage from app.config (fable/max for notes).
  - layout: the imported campaign repos renamed content/ -> vault/, so the
    entity walk, session files, and meeting summaries all live under vault/.
  - load_previous_sessions reads vault/Sessions/ — the old code globbed a
    root-level Sessions/ that stopped existing when campaigns moved to
    content/, so the prev-3-sessions context had been silently empty; this
    port restores it.
  - the entity templates stay INLINE (generate_entity_markdown): the backup's
    templates/*.md were wired to nothing in the old worker either, and their
    placeholder set ({{allegiance}}, {{session_file}}, ...) does not match the
    entity JSON the notes prompt produces — baking them would regress output.
"""

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from app import claudeclient, config

logger = logging.getLogger(__name__)

# YAML-like frontmatter at the very top of a session file:
#   ---
#   recording_id: fRMzsuCDmm2l
#   date: 2026-04-11
#   ---
_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


@dataclass
class Entity:
    """An extracted entity (NPC, Location, etc.)."""
    name: str
    description: str
    is_new: bool = True
    extra: dict = field(default_factory=dict)  # Additional fields for PlayerCharacter etc.


@dataclass
class SessionNotes:
    """Generated session notes with extracted entities."""
    markdown: str
    title: str = ""
    entities: dict[str, list[Entity]] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Prompt assembly
# ---------------------------------------------------------------------------

def build_entity_index(existing_content: dict) -> str:
    """Build a concise entity name list from existing vault content.

    Returns a formatted string like:
        NPC: Larroakan, Elminster, Gale
        Location: Baldur's Gate, Sorcerous Sundries
    """
    if not existing_content or not existing_content.get("entities"):
        return "No existing entities."

    lines = []
    for category, entities in existing_content["entities"].items():
        if entities:
            names = sorted(entities.keys())
            lines.append(f"- **{category}**: {', '.join(names)}")

    return "\n".join(lines) if lines else "No existing entities."


def filter_entities_for_prompt(existing_content: dict, transcript: str) -> dict:
    """Filter existing entities to only include those mentioned in the transcript.

    Returns a copy of existing_content with entities filtered to those whose
    names appear in the transcript text (case-insensitive).
    """
    if not existing_content or not existing_content.get("entities"):
        return existing_content

    transcript_lower = transcript.lower()
    filtered = {
        "session": existing_content.get("session"),
        "entities": {},
    }

    for category, entities in existing_content["entities"].items():
        matched = {}
        for name, content in entities.items():
            if name.lower() in transcript_lower:
                matched[name] = content
        if matched:
            filtered["entities"][category] = matched

    return filtered


def load_prompt_template(repo_path: Path = None) -> str:
    """Load the session-notes prompt: the campaign repo's own copy wins.

    avernus and pirates carry prompts/session-notes-prompt.txt with their
    player→character maps; the baked default covers repos without one.
    """
    if repo_path:
        repo_prompt = repo_path / "prompts" / "session-notes-prompt.txt"
        if repo_prompt.exists():
            logger.info(f"Using prompt from repo: {repo_prompt}")
            return repo_prompt.read_text(encoding="utf-8")

    return (config.PROMPTS_DIR / "session-notes-prompt.txt").read_text(encoding="utf-8")


def load_meeting_prompt_template() -> str:
    """Load the meeting summary prompt template (baked only — no repo override)."""
    return (config.PROMPTS_DIR / "meeting-summary-prompt.txt").read_text(encoding="utf-8")


def load_previous_sessions(repo_path: Path, limit: int = 3) -> str:
    """Load previous session notes from vault/Sessions/ for context."""
    sessions_dir = repo_path / config.VAULT_DIR / config.SESSIONS_SUBDIR
    if not sessions_dir.exists():
        return ""

    # Date-prefixed names sort chronologically; newest first.
    session_files = sorted(sessions_dir.glob("Session_*.md"), reverse=True)

    if not session_files:
        return ""

    context_parts = []
    for session_file in session_files[:limit]:
        try:
            content = session_file.read_text(encoding="utf-8")
            # Truncate very long sessions to avoid token limits
            if len(content) > 4000:
                content = content[:4000] + "\n...[truncated]..."
            context_parts.append(f"### {session_file.stem}\n{content}")
        except Exception as e:
            logger.warning(f"Failed to read {session_file}: {e}")

    if not context_parts:
        return ""

    return "## PREVIOUS SESSIONS (for context and consistency):\n\n" + "\n\n---\n\n".join(context_parts)


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def generate_session_notes(
    transcript: str,
    campaign: str,
    date_str: str,
    repo_path: Path = None,
    speaker_count: int = 0,
    existing_content: dict = None,
) -> SessionNotes:
    """Generate session notes from a transcript via the claude pod.

    existing_content is the dict load_existing_content() builds:
        - "session": existing session markdown (if any)
        - "entities": dict of category -> {name: markdown_content}
    """
    logger.info(f"Generating session notes for {campaign} ({date_str}), {speaker_count} speakers")

    # Load previous sessions for context
    previous_context = ""
    if repo_path:
        previous_context = load_previous_sessions(repo_path)
        if previous_context:
            logger.info(f"Loaded previous session context ({len(previous_context)} chars)")

    # Load and fill template (from repo if available)
    template = load_prompt_template(repo_path)

    # Build the full prompt with context
    full_transcript = transcript
    if previous_context:
        full_transcript = f"{previous_context}\n\n---\n\n## CURRENT SESSION TRANSCRIPT:\n{transcript}"

    # Build entity index (concise name list for all vault entities)
    entity_index = build_entity_index(existing_content)

    # Filter existing content to only include entities mentioned in transcript
    filtered_content = filter_entities_for_prompt(existing_content, transcript)

    # Build existing content section for merging (only transcript-relevant entities)
    existing_content_str = "No existing content - this is new."
    if filtered_content:
        parts = []
        if filtered_content.get("session"):
            parts.append(f"### Existing Session File:\n```markdown\n{filtered_content['session']}\n```")
        if filtered_content.get("entities"):
            for category, entities in filtered_content["entities"].items():
                for name, content in entities.items():
                    parts.append(f"### Existing {category}/{name}:\n```markdown\n{content}\n```")
        if parts:
            existing_content_str = "\n\n".join(parts)
            logger.info(f"Including existing content for merge ({len(existing_content_str)} chars)")

    # Both placeholder spellings survive from the old prompt generations.
    prompt = template.replace("{{transcript}}", full_transcript)
    prompt = prompt.replace("{merged_transcript}", full_transcript)
    prompt = prompt.replace("{{campaign}}", campaign)
    prompt = prompt.replace("{campaign_name}", campaign)
    prompt = prompt.replace("{{date}}", date_str)
    prompt = prompt.replace("{date}", date_str)
    prompt = prompt.replace("{speaker_count}", str(speaker_count))
    prompt = prompt.replace("{existing_content}", existing_content_str)
    prompt = prompt.replace("{entity_index}", entity_index)

    result = claudeclient.generate(
        prompt,
        url=config.CLAUDE_URL,
        model=config.CLAUDE_NOTES_MODEL,
        effort=config.CLAUDE_NOTES_EFFORT,
        gen_timeout=config.CLAUDE_GEN_TIMEOUT,
        read_timeout=config.CLAUDE_READ_TIMEOUT,
        retries=config.CLAUDE_RETRIES,
        backoff=config.CLAUDE_RETRY_BACKOFF,
    )

    # Parse response - split markdown, title, and entity JSON
    return parse_response(result.text)


def generate_meeting_summary(transcript: str, channel: str, date_str: str) -> str:
    """Generate a simple meeting summary (no entities) via the claude pod."""
    logger.info(f"Generating meeting summary for {channel} ({date_str})")

    template = load_meeting_prompt_template()
    prompt = template.replace("{{transcript}}", transcript)
    prompt = prompt.replace("{{channel}}", channel)
    prompt = prompt.replace("{{date}}", date_str)

    result = claudeclient.generate(
        prompt,
        url=config.CLAUDE_URL,
        model=config.CLAUDE_NOTES_MODEL,
        effort=config.CLAUDE_NOTES_EFFORT,
        gen_timeout=config.CLAUDE_GEN_TIMEOUT,
        read_timeout=config.CLAUDE_READ_TIMEOUT,
        retries=config.CLAUDE_RETRIES,
        backoff=config.CLAUDE_RETRY_BACKOFF,
    )
    summary = result.text.strip()

    header = f"# Meeting Summary - {channel}\n\n**Date:** {date_str}\n\n---\n\n"
    return header + summary


def parse_response(response: str) -> SessionNotes:
    """
    Parse LLM response into markdown notes, title, and entity JSON.

    Expected format:
    [Markdown notes...]

    ---
    ```json
    {"session_title": "...", "entities": {...}}
    ```
    """
    entities: dict[str, list[Entity]] = {}
    title: str = ""

    # Try to find JSON block
    json_match = re.search(r"```json\s*(\{.*?\})\s*```", response, re.DOTALL)

    if json_match:
        logger.debug(f"Found JSON block: {json_match.group(1)[:500]}...")
        try:
            data = json.loads(json_match.group(1))
            raw_title = data.get("session_title", "")
            if isinstance(raw_title, str):
                title = raw_title.strip()
            entity_data = data.get("entities", {})

            # Handle case where LLM returns entities as a list instead of dict
            if isinstance(entity_data, list):
                logger.warning("Entities returned as list, attempting to parse")
                for item in entity_data:
                    if isinstance(item, dict):
                        category = item.get("type", item.get("category", "Unknown"))
                        if category not in entities:
                            entities[category] = []
                        entities[category].append(Entity(
                            name=item.get("name", "Unknown"),
                            description=item.get("description", ""),
                            is_new=item.get("new", True),
                        ))
            elif isinstance(entity_data, dict):
                for category, items in entity_data.items():
                    entities[category] = []
                    if not isinstance(items, list):
                        logger.warning(f"Expected list for category {category}, got {type(items)}")
                        continue
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        # Capture extra fields for PlayerCharacter
                        extra = {}
                        if category == "PlayerCharacter":
                            extra = {
                                "player": item.get("player", ""),
                                "race": item.get("race", ""),
                                "class": item.get("class", ""),
                                "backstory": item.get("backstory", ""),
                                "appearance": item.get("appearance", ""),
                                "personality": item.get("personality", ""),
                                "goals": item.get("goals", ""),
                                "relationships": item.get("relationships", ""),
                                "abilities": item.get("abilities", ""),
                            }
                        entities[category].append(Entity(
                            name=item.get("name", "Unknown"),
                            description=item.get("description", ""),
                            is_new=item.get("new", True),
                            extra=extra,
                        ))
            else:
                logger.warning(f"Unexpected entity_data type: {type(entity_data)}")

            # Remove JSON block from markdown
            markdown = response[:json_match.start()].strip()
            # Remove trailing separator if present
            markdown = re.sub(r"\n---\s*$", "", markdown).strip()
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse entity JSON: {e}")
            markdown = response
    else:
        logger.warning("No JSON block found in LLM response")
        markdown = response

    # Log extracted entities summary
    if entities:
        entity_summary = {cat: len(items) for cat, items in entities.items()}
        logger.info(f"Extracted entities: {entity_summary}")
    else:
        logger.warning("No entities extracted from response")

    if title:
        logger.info(f"Extracted session title: {title}")
    else:
        logger.warning("No session title in response")

    return SessionNotes(markdown=markdown, title=title, entities=entities)


# ---------------------------------------------------------------------------
# Filenames
# ---------------------------------------------------------------------------

def slugify_title(title: str) -> str:
    """Convert a session title into a filesystem-safe slug.

    Example: "The Serpent's Feather" -> "The_Serpents_Feather"
    Strips diacritics, removes apostrophes, replaces runs of non-alphanumerics
    with a single underscore, and caps at 60 characters.
    """
    if not title:
        return ""

    # German sharp-s doesn't decompose in NFKD; expand to "ss" so it survives ASCII encoding
    title = title.replace("ß", "ss").replace("ẞ", "SS")

    # Strip diacritics (ä -> a, é -> e, etc.)
    normalized = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")

    # Drop apostrophes entirely so "Serpent's" -> "Serpents", not "Serpent_s"
    normalized = normalized.replace("'", "").replace("’", "")

    # Replace any run of non-alphanumerics with a single underscore
    slug = re.sub(r"[^A-Za-z0-9]+", "_", normalized).strip("_")

    # Cap length to stay under typical path limits after the date prefix
    if len(slug) > 60:
        slug = slug[:60].rstrip("_")

    return slug


def format_session_filename(date_str: str, title: str = "") -> str:
    """Generate filename for session notes.

    If a title is provided and slugifies to a non-empty string, the filename
    becomes ``Session_{date}_{slug}.md``. Otherwise falls back to the legacy
    date-only format ``Session_{date}.md``.
    """
    slug = slugify_title(title) if title else ""
    if slug:
        return f"Session_{date_str}_{slug}.md"
    return f"Session_{date_str}.md"


def sanitize_channel(channel: str) -> str:
    """Make a Discord channel name safe as a filename component.

    Word characters, dots and dashes survive; anything else collapses to a
    single underscore (the old worker took the name verbatim from its job
    JSON; here it comes from Craig's info.txt and can carry spaces/emoji).
    """
    cleaned = re.sub(r"[^\w.-]+", "_", channel, flags=re.UNICODE).strip("_")
    return cleaned or "unknown"


# ---------------------------------------------------------------------------
# Session-file matching (frontmatter / recording_id)
# ---------------------------------------------------------------------------

def parse_frontmatter(content: str) -> dict[str, str]:
    """Parse simple ``key: value`` YAML frontmatter from a markdown file.

    Returns ``{}`` when frontmatter is absent or malformed. Intentionally
    minimal — only handles flat string key/value pairs, which is all that
    session files use. Avoids adding a YAML dependency.
    """
    m = _FRONTMATTER_RE.match(content)
    if not m:
        return {}
    result: dict[str, str] = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            result[key.strip()] = value.strip()
    return result


def match_session_by_recording_id(
    sessions_dir: Path, date_str: str, recording_id: str
) -> Path | None:
    """Find an existing session file for this recording_id under sessions_dir.

    Globs ``Session_{date_str}*.md``, parses frontmatter on each, returns the
    first file whose ``recording_id`` matches — so multiple recordings on the
    same day each keep their own file, while reprocessing the same Craig
    recording finds and replaces its existing one.
    """
    if not recording_id or not sessions_dir.exists():
        return None
    for path in sorted(sessions_dir.glob(f"Session_{date_str}*.md")):
        try:
            fm = parse_frontmatter(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if fm.get("recording_id") == recording_id:
            return path
    return None


def unique_session_filename(
    sessions_dir: Path, date_str: str, title: str, recording_id: str
) -> str:
    """Pick a session filename with a slug-collision tiebreaker.

    If a different recording on the same date already produced a file with
    the same slug, append the first 4 chars of the recording_id.
    """
    base = format_session_filename(date_str, title)
    if not (sessions_dir / base).exists():
        return base
    suffix = recording_id[:4] or "x"
    stem = base.removesuffix(".md")
    return f"{stem}_{suffix}.md"


def write_session_notes(
    repo_path: Path,
    markdown: str,
    date_str: str,
    recording_id: str,
    title: str = "",
) -> str:
    """Write session notes into vault/Sessions/, return the repo-relative path.

    Filename is either the existing file matched by recording_id (reprocessing
    — replaces content) or a freshly-slugged name with collision tiebreaker.
    Frontmatter carries the recording_id and date so future reprocessing can
    find this file again.
    """
    sessions_dir = repo_path / config.VAULT_DIR / config.SESSIONS_SUBDIR
    sessions_dir.mkdir(parents=True, exist_ok=True)

    matched = match_session_by_recording_id(sessions_dir, date_str, recording_id)
    if matched:
        filename = matched.name  # reprocessing — same recording, same file
        logger.info(f"Matched existing session by recording_id: {filename}")
    else:
        filename = unique_session_filename(sessions_dir, date_str, title, recording_id)

    # Defensive: if the LLM ever decides to emit its own frontmatter at the
    # top of the markdown, strip it so we don't end up with two blocks.
    body = markdown.lstrip()
    m = _FRONTMATTER_RE.match(body)
    if m:
        body = body[m.end():].lstrip()

    frontmatter = f"---\nrecording_id: {recording_id}\ndate: {date_str}\n---\n\n"
    (sessions_dir / filename).write_text(frontmatter + body, encoding="utf-8")

    relative_path = f"{config.VAULT_DIR}/{config.SESSIONS_SUBDIR}/{filename}"
    logger.info(f"Wrote session notes to {relative_path}")
    return relative_path


# ---------------------------------------------------------------------------
# Entity files
# ---------------------------------------------------------------------------

def load_existing_content(repo_path: Path, date_str: str, recording_id: str) -> dict:
    """Load existing session and entity content for merging.

    Returns dict with:
        - "session": existing session markdown (if any, matched by recording_id)
        - "entities": dict of category -> {name: markdown_content}
    """
    existing = {"session": None, "entities": {}}

    sessions_dir = repo_path / config.VAULT_DIR / config.SESSIONS_SUBDIR
    matched = match_session_by_recording_id(sessions_dir, date_str, recording_id)
    if matched:
        try:
            existing["session"] = matched.read_text(encoding="utf-8")
        except Exception as e:
            logger.warning(f"Failed to read existing session: {e}")

    for category in config.ENTITY_CATEGORIES:
        category_path = repo_path / config.VAULT_DIR / category
        if not category_path.exists():
            continue

        existing["entities"][category] = {}
        for entity_file in category_path.glob("*.md"):
            if entity_file.name == ".gitkeep":
                continue
            try:
                existing["entities"][category][entity_file.stem] = entity_file.read_text(encoding="utf-8")
            except Exception as e:
                logger.warning(f"Failed to read {entity_file}: {e}")

    return existing


def update_entity_files(repo_path: Path, entities: dict[str, list[Entity]]) -> list[str]:
    """Create or update markdown files for entities under vault/.

    Returns the list of repo-relative paths actually written. Skipped
    no-content updates are excluded so the linker stage only sees files that
    genuinely changed.
    """
    written: list[str] = []
    for category, entity_list in entities.items():
        # Skip non-entity categories that might be in the JSON
        if category in ("session_type", "session_title"):
            continue

        for entity in entity_list:
            relative_path = f"{config.VAULT_DIR}/{category}/{entity.name}.md"

            # For existing entities (new=false), only update if we have substantial content
            if not entity.is_new:
                has_content = bool(
                    entity.description
                    or (entity.extra and any(v for v in entity.extra.values() if v))
                )
                if not has_content:
                    logger.debug(f"Skipping minimal update for: {relative_path}")
                    continue

            content = generate_entity_markdown(entity, category, entity.extra)
            target = repo_path / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            written.append(relative_path)

            if entity.is_new:
                logger.info(f"Created entity file: {relative_path}")
            else:
                logger.info(f"Updated entity file: {relative_path}")
    return written


def generate_entity_markdown(entity: Entity, category: str, extra_data: dict = None) -> str:
    """Generate markdown content for a new entity file."""
    extra = extra_data or {}

    # Special handling for PlayerCharacter with richer data
    if category == "PlayerCharacter":
        return f"""# {entity.name}

**Player:** {extra.get('player', 'Unknown')}
**Race:** {extra.get('race', 'Unknown')}
**Class:** {extra.get('class', 'Unknown')}

## Backstory
{extra.get('backstory', entity.description)}

## Appearance
{extra.get('appearance', 'No description available.')}

## Personality
{extra.get('personality', 'No description available.')}

## Goals & Motivations
{extra.get('goals', 'No goals specified.')}

## Abilities & Equipment
{extra.get('abilities', '')}

## Relationships
{extra.get('relationships', '')}

## Session Appearances

"""

    templates = {
        "NPC": f"""# {entity.name}

## Description
{entity.description}

## Relationships


## Notes

""",
        "Location": f"""# {entity.name}

## Description
{entity.description}

## Notable Features


## Connections


## Notes

""",
        "Quest": f"""# {entity.name}

## Description
{entity.description}

## Objectives


## Status
Active

## Notes

""",
        "Item": f"""# {entity.name}

## Description
{entity.description}

## Properties


## Notes

""",
        "Organisation": f"""# {entity.name}

## Description
{entity.description}

## Members


## Goals


## Notes

""",
    }

    return templates.get(category, f"""# {entity.name}

## Description
{entity.description}

## Notes

""")
