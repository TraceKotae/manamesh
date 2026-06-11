"""Additive wiki-link cleanup pass.

A second-stage LLM call (Sonnet) that takes already-generated session notes
and entity files and wraps any entity mentions the notes model missed in
``[[Category/Name]]`` syntax. The pass is *additive only* — failures and
no-ops leave the file untouched, and the architecture relies on a separate
git commit per linker run so any over-eager rewrites by Sonnet show up as
visible diffs that can be reverted with ``git revert``.

Ported from the old pipeline (processing-service/wikilinker.py @ 921df47);
the entity walk moved content/ -> vault/ (the imported-repo layout) and the
transport is the claude pod (sonnet at effort high — the pod's floor for
sonnet; the old CLI call used sonnet at its default).

This module is intentionally narrow: it does not validate Sonnet's output
beyond catching empty/error responses and skipping no-op writes. The 2-commit
pipeline architecture is the audit log.
"""

import logging
from pathlib import Path

from app import claudeclient, config

logger = logging.getLogger(__name__)

# Categories the linker knows about, in the order they appear in the prompt
# index. Order is stable so the prompt is reproducible across runs.
ENTITY_CATEGORIES = config.ENTITY_CATEGORIES

_PROMPT_PATH = config.PROMPTS_DIR / "wikilinker-prompt.txt"


def _load_linker_prompt() -> str:
    """Read the linker prompt template from disk."""
    return _PROMPT_PATH.read_text(encoding="utf-8")


def build_entity_lookup(repo_path: Path) -> dict[str, list[str]]:
    """Walk ``vault/{Category}/*.md`` and return ``{category: [name, ...]}``.

    Re-read fresh on every call so newly created entities (from the recording
    that just produced this linker run) are included. Skips ``.gitkeep`` and
    any non-markdown files.
    """
    lookup: dict[str, list[str]] = {}
    for category in ENTITY_CATEGORIES:
        category_dir = repo_path / config.VAULT_DIR / category
        if not category_dir.exists():
            continue
        names = sorted(
            p.stem for p in category_dir.glob("*.md") if p.name != ".gitkeep"
        )
        if names:
            lookup[category] = names
    return lookup


def format_entity_index_for_prompt(lookup: dict[str, list[str]]) -> str:
    """Render the entity lookup as a markdown bullet list.

    Output shape (one bullet per category, names comma-separated):
        - **NPC**: Snap, Hokulani, Zilos
        - **Location**: Baldur's Gate, Chult

    Returns ``"(no entities)"`` for an empty lookup so the prompt placeholder
    is never left literally empty.
    """
    if not lookup:
        return "(no entities)"
    lines = []
    for category in ENTITY_CATEGORIES:
        names = lookup.get(category)
        if not names:
            continue
        lines.append(f"- **{category}**: {', '.join(names)}")
    return "\n".join(lines) if lines else "(no entities)"


def _derive_self_entity(relative_path: str) -> str:
    """Return ``Category/Name`` if the file is an entity page, else ``(none)``.

    For example ``vault/PlayerCharacter/Snap.md`` → ``PlayerCharacter/Snap``.
    Session files and anything outside a known entity category return ``(none)``.
    """
    parts = Path(relative_path).parts  # ('vault', 'PlayerCharacter', 'Snap.md')
    if len(parts) >= 3 and parts[-2] in ENTITY_CATEGORIES:
        return f"{parts[-2]}/{Path(parts[-1]).stem}"
    return "(none)"


def _build_prompt(content: str, entity_index_str: str, self_entity: str = "(none)") -> str:
    """Substitute the ``{{document}}``, ``{{entity_index}}``, and ``{{self_entity}}`` placeholders."""
    template = _load_linker_prompt()
    prompt = template.replace("{{entity_index}}", entity_index_str)
    prompt = prompt.replace("{{self_entity}}", self_entity)
    prompt = prompt.replace("{{document}}", content)
    return prompt


def _call_claude_for_linker(prompt: str) -> str:
    """One linker generation against the claude pod (sonnet/high, tight budget)."""
    logger.info(f"Calling claude pod for linker (prompt length={len(prompt)})")
    result = claudeclient.generate(
        prompt,
        url=config.CLAUDE_URL,
        model=config.CLAUDE_LINKER_MODEL,
        effort=config.CLAUDE_LINKER_EFFORT,
        gen_timeout=config.CLAUDE_LINKER_TIMEOUT,
        read_timeout=config.CLAUDE_READ_TIMEOUT,
        retries=config.CLAUDE_RETRIES,
        backoff=config.CLAUDE_RETRY_BACKOFF,
    )
    return result.text


def link_file(
    repo_path: Path, relative_path: str, lookup: dict[str, list[str]]
) -> bool:
    """Run the Sonnet linker on one file in the campaign repo.

    Reads ``repo_path/relative_path``, sends the content to Sonnet with the
    entity lookup, and writes the response back if it differs from the
    original. Returns ``True`` when the file was modified, ``False`` for any
    no-op outcome (no changes, empty response, exception). Never raises —
    failures are logged and swallowed so the linker stage cannot bring down
    the pipeline.
    """
    file_path = repo_path / relative_path
    if not file_path.exists():
        logger.warning(f"Linker target missing, skipping: {relative_path}")
        return False

    try:
        original = file_path.read_text(encoding="utf-8")
    except Exception as e:
        logger.warning(f"Failed to read {relative_path} for linking: {e}")
        return False

    if not original.strip():
        return False

    entity_index_str = format_entity_index_for_prompt(lookup)
    self_entity = _derive_self_entity(relative_path)
    prompt = _build_prompt(original, entity_index_str, self_entity)

    try:
        response = _call_claude_for_linker(prompt)
    except Exception as e:
        logger.warning(f"Linker call failed on {relative_path}: {e}")
        return False

    # Minimal post-processing: strip wrapping whitespace from the LLM response
    # but otherwise trust whatever Sonnet returned. The 2-commit architecture
    # makes the actual diff visible in git for review.
    linked = response.strip()
    if not linked:
        logger.warning(f"Linker returned empty response for {relative_path}")
        return False

    if linked == original.strip():
        return False

    try:
        file_path.write_text(linked, encoding="utf-8")
    except Exception as e:
        logger.warning(f"Failed to write linked content for {relative_path}: {e}")
        return False

    logger.info(f"Linker modified {relative_path}")
    return True


def link_files(
    repo_path: Path,
    relative_paths: list[str],
    lookup: dict[str, list[str]],
) -> list[str]:
    """Run ``link_file`` on each path, returning the list that actually changed."""
    changed: list[str] = []
    for path in relative_paths:
        if link_file(repo_path, path, lookup):
            changed.append(path)
    return changed
