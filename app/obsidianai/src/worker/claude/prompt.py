"""Prompt assembly and loading for the worker's Claude Code calls.

System prompts are stored as markdown files under bee1/worker/claude/prompts/.
Each VaultProfile names a per-profile prompt file (e.g. daily.md). The
loader reads `_base.md` (shared TRUST BOUNDARIES, WEB & DOWNLOADS, GIT
sections) and concatenates the per-profile content. The combined text is
formatted with the current date. WEB & DOWNLOADS is `_web_box.md`: every room's
agent runs in the agent's box, where WebFetch and curl reach the web through
squid (ADR-0095 §4 and §8).

Phase 1: only the daily profile exists; daily.md mirrors the original
SYSTEM_PROMPT constant. Phase 3 introduces dm_avernus.md with the
creative-collaborator framing for the DM bot.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

# Per-taxonomy search-extraction prompts for the lightweight Sonnet call.
_SEARCH_EXTRACTION_FREEFORM = """Extract search terms from this user message to find relevant notes in an Obsidian vault.

The vault has these folders:
- professional/ (work, career, projects, meetings, colleagues)
- hobbies/ (personal interests, side projects)
- journal/ (daily notes named YYYY-MM-DD.md)

Today's date: {current_date}

Return ONLY a JSON object with these fields:
- "keywords": list of 3-7 search terms (names, topics, concepts — NOT stop words)
- "date_patterns": list of date strings in YYYY-MM-DD format if the message references specific dates (resolve "yesterday", "last Tuesday", etc.)
- "filenames": list of potential note filenames to search for (kebab-case, no .md extension)

User message: {message}

Recent conversation context:
{conversation_snippet}

Respond with ONLY the JSON object, no explanation."""

_SEARCH_EXTRACTION_DND = """Extract search terms from this user message to find relevant notes in a D&D campaign vault.

The vault organizes content by entity type under content/:
- content/NPC/ (non-player characters, e.g. Zariel, Mad Maggie)
- content/Location/ (places, e.g. Elturel, Avernus)
- content/Quest/ (quests and objectives)
- content/Organisation/ (factions, groups, e.g. Hellriders, Cult of the Dead Three)
- content/PlayerCharacter/ (player characters)
- content/Item/ (magic items, artifacts)

There is also a read-only _player/ mirror with the same structure containing player-facing session notes.

Today's date: {current_date}

Return ONLY a JSON object with these fields:
- "keywords": list of 3-7 search terms (character names, location names, faction names, concepts — NOT stop words)
- "date_patterns": list of date strings in YYYY-MM-DD format if the message references specific dates (resolve "yesterday", "last Tuesday", etc.)
- "filenames": list of potential entity filenames to search for (PascalCase or kebab-case, no .md extension, e.g. "Zariel", "mad-maggie", "Elturel")

User message: {message}

Recent conversation context:
{conversation_snippet}

Respond with ONLY the JSON object, no explanation."""


def get_search_extraction_prompt(taxonomy: str = "freeform") -> str:
    """Return the search-extraction prompt for the given taxonomy."""
    if taxonomy == "dnd":
        return _SEARCH_EXTRACTION_DND
    return _SEARCH_EXTRACTION_FREEFORM


# Keep backward-compat alias for any code that imports the old name
SEARCH_EXTRACTION_PROMPT = _SEARCH_EXTRACTION_FREEFORM


# Resolved at runtime to bee1/worker/claude/prompts/. Relative
# system_prompt_file paths in VaultProfile are resolved against this.
PROMPTS_DIR = Path(__file__).parent / "prompts"


def load_system_prompt(
    system_prompt_file: Path,
    prompts_dir: Path | None = None,
    quartz_site_url: str = "",
) -> str:
    """Load `_base.md` + the per-profile prompt file and format with the
    current date (and optional Quartz site URL).

    Relative paths are resolved against `prompts_dir` (defaults to
    bee1/worker/claude/prompts/). Absolute paths pass through.
    """
    root = prompts_dir if prompts_dir is not None else PROMPTS_DIR
    base_path = root / "_base.md"
    web_path = root / "_web_box.md"
    profile_path = (
        system_prompt_file
        if Path(system_prompt_file).is_absolute()
        else root / system_prompt_file
    )

    base_text = base_path.read_text(encoding="utf-8").replace(
        "{web_and_downloads}", web_path.read_text(encoding="utf-8").rstrip(),
    )
    profile_text = profile_path.read_text(encoding="utf-8")

    current_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    combined = profile_text.rstrip() + "\n\n" + base_text.rstrip()
    # Use targeted .replace() rather than .format() — per-profile prompts
    # often contain literal {...} placeholders inside markdown templates
    # (e.g. `# {Name}`, `[[{Category}/{Name}]]`) that show the bot what
    # convention to follow. Those must pass through unchanged.
    combined = combined.replace("{current_date}", current_date)
    if quartz_site_url:
        combined = combined.replace("{quartz_site_url}", quartz_site_url)
    else:
        # Strip the entire QUARTZ SITE section when no URL is configured
        combined = re.sub(
            r"\nQUARTZ SITE:\n.*",
            "",
            combined,
            flags=re.DOTALL,
        )
    return combined


def not_landed_block(parked: dict | None) -> str | None:
    """The work of the conversation's last turn that main could not take (the api's
    `last_turn_parked`: its branch, where that is, its files, how the reply said it), as the next
    turn is told it. Facts alone: what to do with them is the system prompt's (`_base.md`, GIT)."""
    if not isinstance(parked, dict) or not parked.get("branch"):
        return None
    files = [f for f in parked.get("files") or [] if isinstance(f, str)]
    shown = ", ".join(files[:10]) + (f" and {len(files) - 10} more" if len(files) > 10 else "")
    where = ("on GitLab, for Daniel to merge by hand" if parked.get("on_gitlab")
             else "in the worker's clone alone: it never reached GitLab")
    lines = ["<previous_turn_not_landed>",
             "The changes of your previous turn did not go into the vault.",
             f"Branch: {parked['branch']} — {where}"]
    if shown:
        lines.append(f"Files: {shown}")
    if parked.get("said"):
        lines.append(f"Your reply then ended: {parked['said']}")
    lines += ["Your working copy holds the vault as it is now, without those changes.",
              "</previous_turn_not_landed>"]
    return "\n".join(lines)


def assemble_prompt(
    system_prompt: str,
    conversation: dict | None,
    vault_context: list[dict],
    current_message: str,
    entity_index_text: str | None = None,
    plan_mode: bool = False,
    not_landed: dict | None = None,
) -> str:
    """Assemble the full prompt for a Claude Code call.

    `system_prompt` is the already-loaded, already-formatted text. The
    caller (worker handler) loads it via `load_system_prompt(profile)`.
    Tests pass a literal string.

    `entity_index_text` is the formatted entity index from
    `vault.entities.format_entity_index()`. Only the dnd taxonomy
    populates it; freeform vaults pass None and the block is omitted.
    The block goes between vault_context and conversation_history so
    it's anchored near the model's other "what exists in the vault"
    information.

    `plan_mode` injects a planning instruction block that tells Claude
    to produce a concrete plan rather than executing changes or asking
    clarifying questions.

    `not_landed` is the last turn's work main could not take (`not_landed_block`),
    told just before the current message.
    """
    parts = [f"<system_prompt>\n{system_prompt}\n</system_prompt>"]

    if plan_mode:
        parts.append(
            "<plan_mode>\n"
            "You are in PLAN MODE. Your job is to produce a detailed, "
            "actionable plan — not to execute it yet.\n\n"
            "- Explore the vault (read files, search, list directories) to "
            "understand the current state.\n"
            "- If you need more information from the user, ask clarifying "
            "questions. This is encouraged — good plans need clear "
            "requirements.\n"
            "- When you have enough information, write your plan as a "
            "markdown file in the `_plans/` folder at the vault root. "
            "Name it descriptively in kebab-case (e.g. "
            "`_plans/netbird-setup-guide.md`). The plan file should "
            "include: proposed filenames and folder paths, note structure "
            "and headings for each file, content outlines with key points "
            "to cover, wikilinks between notes, and the order of creation.\n"
            "- Do NOT modify any files outside of `_plans/`. Do not create "
            "or edit notes in the main vault folders — that happens after "
            "the user approves your plan.\n"
            "</plan_mode>"
        )

    # Vault context
    if vault_context:
        context_parts = ["<vault_context>",
                         "The following notes from the vault may be relevant to this conversation:",
                         ""]
        for note in vault_context:
            context_parts.append(f"--- {note['path']} ---")
            context_parts.append(note["content"])
            context_parts.append("--- end ---")
            context_parts.append("")
        context_parts.append("</vault_context>")
        parts.append("\n".join(context_parts))

    # Entity index (dnd taxonomy only)
    if entity_index_text:
        parts.append(
            "<entity_index>\n"
            "Existing entities in this vault. Use these exact names when "
            "referencing them — do not invent variants or duplicates. "
            "Only create a new entity file if the name is not in this list.\n"
            f"\n{entity_index_text}\n"
            "</entity_index>"
        )

    # Conversation history
    if conversation and conversation.get("messages"):
        messages = conversation["messages"]
        # Take the last 20 messages (excluding the current one if it's the last)
        history_messages = messages[-20:]
        if history_messages:
            history_parts = ["<conversation_history>"]
            for msg in history_messages:
                role = "User" if msg["role"] == "user" else "Assistant"
                text = msg.get("content_text", "") or ""
                if text:
                    history_parts.append(f"{role}: {text}")
            history_parts.append("</conversation_history>")
            parts.append("\n".join(history_parts))

    block = not_landed_block(not_landed)
    if block:
        parts.append(block)

    # Current message
    parts.append(f"<current_message>\n{current_message}\n</current_message>")

    return "\n\n".join(parts)


def assemble_resume_prompt(
    vault_context: list[dict],
    current_message: str,
    not_landed: dict | None = None,
) -> str:
    """Assemble a lightweight prompt for resumed sessions.

    No system prompt or conversation history — Claude Code's --resume
    manages that internally. Vault context is paths-only (no file
    content) to avoid bloating the session's context window across
    turns. Claude can Read/Grep any file it needs from its cwd. The last
    turn's work main could not take comes before the message (`not_landed_block`):
    the resumed agent saw its own answer, never the push's line under it.
    """
    parts = []

    if vault_context:
        context_parts = [
            "<vault_context>",
            "Potentially relevant vault notes (read any you need with the Read tool):",
        ]
        for note in vault_context:
            context_parts.append(f"- {note['path']}")
        context_parts.append("</vault_context>")
        parts.append("\n".join(context_parts))

    block = not_landed_block(not_landed)
    if block:
        parts.append(block)

    parts.append(f"<current_message>\n{current_message}\n</current_message>")
    return "\n\n".join(parts)
