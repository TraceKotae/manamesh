import json
import logging
import os
import subprocess

from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

STOP_WORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "it", "this", "that", "was", "are",
    "be", "has", "had", "have", "do", "does", "did", "will", "would",
    "could", "should", "may", "might", "can", "i", "you", "he", "she",
    "we", "they", "me", "my", "your", "his", "her", "our", "their",
    "what", "which", "who", "when", "where", "how", "not", "no", "so",
    "if", "then", "than", "too", "very", "just", "about", "up", "out",
    "all", "also", "as", "into", "some", "its", "been", "being", "am",
    "were", "there", "here", "these", "those", "such", "only", "own",
    "same", "more", "most", "other", "each", "any", "both", "after",
    "before", "between", "through", "during", "above", "below",
})

MAX_CONTEXT_CHARS = 50_000

# Folder probe list for the freeform daily vault. The build_vault_context
# helper checks each of these (plus the vault root) when looking up
# filename guesses produced by the Sonnet extraction step.
DEFAULT_FILENAME_PROBE_FOLDERS = ("professional", "hobbies", "journal", "")

# Folder probe list for dnd-taxonomy vaults. The DM bot's filename guesses
# from the Sonnet extraction step are entity names (e.g. "Zariel"), which
# live under content/<Category>/. Includes the read-only `_player/` mirror
# so the DM bot finds player-facing entities too.
DND_FILENAME_PROBE_FOLDERS = (
    "content/NPC",
    "content/Location",
    "content/Quest",
    "content/Organisation",
    "content/PlayerCharacter",
    "content/Item",
    "_player/content/NPC",
    "_player/content/Location",
    "_player/content/Quest",
    "_player/content/Organisation",
    "_player/content/PlayerCharacter",
    "_player/content/Item",
)


def _filename_probe_folders(profile: VaultProfile) -> tuple[str, ...]:
    """Choose the right filename-probe folder list for a profile based on
    its taxonomy. dnd profiles probe content/<Category>/ subdirs and the
    read-only _player/ mirror; freeform profiles use the daily-vault
    layout (professional/, hobbies/, journal/, root)."""
    if profile.taxonomy == "dnd":
        return DND_FILENAME_PROBE_FOLDERS
    return DEFAULT_FILENAME_PROBE_FOLDERS


def extract_keywords(text: str) -> str:
    """Extract search keywords from user text, removing stop words.
    Fallback method when Claude extraction is unavailable.
    """
    words = []
    for word in text.lower().split():
        cleaned = "".join(c for c in word if c.isalnum())
        if cleaned and cleaned not in STOP_WORDS and len(cleaned) > 1:
            words.append(cleaned)
    return " ".join(words)


def extract_search_terms_with_claude(
    user_text: str,
    conversation: dict | None,
    claude_path: str,
    taxonomy: str = "freeform",
) -> dict:
    """Use a lightweight Claude call to extract smart search terms.

    Returns {"keywords": [...], "date_patterns": [...], "filenames": [...]}.
    Falls back to naive extraction on failure.
    """
    from datetime import datetime, timezone
    from claude.prompt import get_search_extraction_prompt

    # Build a short conversation snippet (last 4 messages)
    snippet = ""
    if conversation and conversation.get("messages"):
        recent = conversation["messages"][-4:]
        lines = []
        for msg in recent:
            role = "User" if msg["role"] == "user" else "Assistant"
            text = msg.get("content_text", "") or ""
            if text:
                lines.append(f"{role}: {text[:200]}")
        snippet = "\n".join(lines)

    current_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    prompt = get_search_extraction_prompt(taxonomy).format(
        current_date=current_date,
        message=user_text,
        conversation_snippet=snippet or "(no prior messages)",
    )

    try:
        result = subprocess.run(
            [claude_path, "-p", prompt, "--output-format", "json", "--model", "sonnet", "--max-turns", "1"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            logger.warning("Search extraction Claude call failed (rc=%d)", result.returncode)
            return _fallback_extraction(user_text)

        output = json.loads(result.stdout)
        # Extract the text response from Claude's output
        response_text = ""
        if isinstance(output, dict) and "result" in output:
            response_text = output["result"]
        elif isinstance(output, str):
            response_text = output

        # Parse the JSON from the response
        # Claude might wrap it in markdown code blocks
        response_text = response_text.strip()
        if response_text.startswith("```"):
            lines = response_text.split("\n")
            response_text = "\n".join(
                l for l in lines if not l.startswith("```")
            )

        search_terms = json.loads(response_text)
        logger.info("Claude extracted search terms: %s", search_terms)
        return search_terms

    except (subprocess.TimeoutExpired, json.JSONDecodeError, KeyError) as e:
        logger.warning("Search extraction failed (%s), using fallback", e)
        return _fallback_extraction(user_text)
    except Exception:
        logger.exception("Unexpected error in search extraction")
        return _fallback_extraction(user_text)


def _fallback_extraction(text: str) -> dict:
    """Naive keyword extraction as fallback."""
    return {
        "keywords": extract_keywords(text).split(),
        "date_patterns": [],
        "filenames": [],
        "needs_plan": False,
    }


def build_vault_context(
    api_client,
    profile: VaultProfile,
    search_terms: dict,
) -> list[dict]:
    """Search for relevant notes in `profile`'s vault using extracted
    search terms.

    The FTS5 search is scoped to the profile's vault_id; filename probes
    walk the profile's agent_cwd (the vault inside the clone — the same root
    the FTS index stores paths relative to), not a global one. The folder
    probe list is currently hardcoded to the daily-vault layout — phase 3
    introduces a per-profile probe list (or taxonomy-aware lookup for
    `dnd` profiles).

    search_terms: {"keywords": [...], "date_patterns": [...], "filenames": [...]}
    Returns a list of {path, title, content} dicts.
    """
    seen_paths: set[str] = set()
    context: list[dict] = []
    total_chars = 0
    vault_path = str(profile.agent_cwd)

    # 1. Search by keywords via FTS5 (scoped to this profile's vault_id)
    keywords = search_terms.get("keywords", [])
    if keywords:
        keyword_query = " ".join(keywords)
        results = api_client.search_vault(keyword_query, vault_id=profile.id)
        for result in results:
            if result["path"] not in seen_paths:
                note = _read_note(vault_path, result["path"])
                if note:
                    context, total_chars, seen_paths = _add_note(
                        context, total_chars, seen_paths, note
                    )

    # 2. Search by date patterns (match journal filenames)
    for date_str in search_terms.get("date_patterns", []):
        journal_path = f"journal/{date_str}.md"
        if journal_path not in seen_paths:
            note = _read_note(vault_path, journal_path)
            if note:
                context, total_chars, seen_paths = _add_note(
                    context, total_chars, seen_paths, note
                )

    # 3. Search by suggested filenames in known folders. The probe list
    # is taxonomy-aware: dnd profiles look under content/<Category>/ and
    # the _player/ mirror; freeform profiles use the daily-vault layout.
    probe_folders = _filename_probe_folders(profile)
    for filename in search_terms.get("filenames", []):
        for folder in probe_folders:
            candidate = f"{folder}/{filename}.md" if folder else f"{filename}.md"
            if candidate not in seen_paths:
                note = _read_note(vault_path, candidate)
                if note:
                    context, total_chars, seen_paths = _add_note(
                        context, total_chars, seen_paths, note
                    )

    # 4. Add recently modified notes (often relevant to ongoing work)
    recent = get_recent_notes(vault_path, limit=3)
    for rel_path in recent:
        if rel_path not in seen_paths and total_chars < MAX_CONTEXT_CHARS:
            note = _read_note(vault_path, rel_path)
            if note:
                context, total_chars, seen_paths = _add_note(
                    context, total_chars, seen_paths, note
                )

    return context


def _read_note(vault_path: str, rel_path: str) -> dict | None:
    """Read a note from the vault. Returns {path, title, content} or None."""
    full_path = os.path.join(vault_path, rel_path)
    if not os.path.isfile(full_path):
        return None
    try:
        with open(full_path, "r", encoding="utf-8") as f:
            content = f.read()
        title = os.path.basename(rel_path).replace(".md", "")
        return {"path": rel_path, "title": title, "content": content}
    except (OSError, UnicodeDecodeError):
        logger.warning("Failed to read note: %s", rel_path)
        return None


def _add_note(
    context: list, total_chars: int, seen_paths: set, note: dict
) -> tuple[list, int, set]:
    """Add a note to context if within the char limit."""
    content = note["content"]
    if total_chars + len(content) > MAX_CONTEXT_CHARS:
        if context:
            return context, total_chars, seen_paths
        content = content[:MAX_CONTEXT_CHARS]
        note = {**note, "content": content}

    context.append(note)
    total_chars += len(content)
    seen_paths.add(note["path"])
    return context, total_chars, seen_paths


def get_recent_notes(vault_path: str, limit: int = 3) -> list[str]:
    """Get the most recently modified .md files in the vault."""
    notes = []
    for root, _dirs, files in os.walk(vault_path):
        if ".git" in root.split(os.sep):
            continue
        for filename in files:
            if not filename.endswith(".md"):
                continue
            filepath = os.path.join(root, filename)
            rel_path = os.path.relpath(filepath, vault_path)
            mtime = os.path.getmtime(filepath)
            notes.append((mtime, rel_path))

    notes.sort(reverse=True)
    return [path for _, path in notes[:limit]]
