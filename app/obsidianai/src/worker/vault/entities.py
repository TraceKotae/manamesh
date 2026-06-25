"""Entity index for dnd-taxonomy vaults.

When a vault has the dnd folder structure (`content/NPC/`, `content/Location/`,
`content/Quest/`, `content/Organisation/`, `content/PlayerCharacter/`,
`content/Item/`), the worker can build a concise name list of all existing
entities and inject it into Claude's prompt. This stops the bot from
inventing duplicate or misspelled entities — if "Zariel" is already canon
at content/NPC/Zariel.md, the prompt makes that fact unmissable.

The index is built at request time from the filesystem (cheap — directory
listings only). For the DM bot, it walks both the writable vault and any
read-only mounts (the player-facing campaign clone exposed under _player/),
so DM canon and player canon are indexed together.

Inspired by the dnd transcription pipeline's build_entity_index() but
filesystem-walking rather than dict-input. See
~/projects/dnddiscordtranscriptionpipeline/processing-service/ollama.py:34.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable

logger = logging.getLogger(__name__)

# Default entity categories used for dnd-taxonomy vaults. The bot's prompt
# expects [[Category/Name]] wikilinks, so the categories here must match
# the folder names under content/. Mirrors the descent-into-avernus
# campaign repo's existing layout (Sessions excluded — pipeline-generated
# in _player/Sessions/ rather than entity-shaped).
DEFAULT_ENTITY_CATEGORIES = (
    "Assets",
    "Calendar",
    "Faction",
    "Item",
    "Location",
    "Lore",
    "NPC",
    "Organisation",
    "PlayerCharacter",
    "Quest",
)


# The entity folders may sit under `content/` (the DM vault, avernus-dm-vault)
# or `vault/` (the player content repos — the P2.3 import did `git mv content
# vault`, and Quartz builds `vault/`). We auto-discover whichever exists under
# each root, so a single index spans a DM `content/` vault and its read-only
# `_player/` mirror (now `vault/`) without per-root configuration.
DEFAULT_CONTENT_SUBDIRS = ("content", "vault")


def build_entity_index_from_vault(
    vault_path: Path | str,
    categories: Iterable[str] = DEFAULT_ENTITY_CATEGORIES,
    extra_roots: Iterable[Path | str] = (),
    content_subdirs: Iterable[str] = DEFAULT_CONTENT_SUBDIRS,
) -> dict[str, list[str]]:
    """Walk <subdir>/<Category>/*.md under one or more vault roots and
    return {category: sorted list of entity names}.

    `vault_path` is the primary (writable) vault. `extra_roots` are
    additional roots to merge — for the DM bot, this is the read-only
    `_player/` mirror of the player-facing campaign vault.

    For each root, every subdir in `content_subdirs` (default `content/`
    then `vault/`) that exists is walked. A root with neither (e.g. a plain
    freeform vault) is silently skipped, so the same function is safe to
    call on a freeform vault — it just returns an empty dict. This lets a
    single index span a `content/`-layout DM vault and a `vault/`-layout
    player mirror.

    Names from multiple roots/subdirs are merged: an entity that exists in
    more than one place appears once in the result. Categories with no
    files anywhere are omitted entirely.
    """
    result: dict[str, set[str]] = {}
    roots: list[Path] = [Path(vault_path)] + [Path(p) for p in extra_roots]
    cat_list = list(categories)
    sub_list = list(content_subdirs)

    for root in roots:
        for subdir in sub_list:
            content_dir = root / subdir
            if not content_dir.is_dir():
                continue
            for category in cat_list:
                category_dir = content_dir / category
                if not category_dir.is_dir():
                    continue
                try:
                    for md_file in category_dir.glob("*.md"):
                        if md_file.is_file():
                            result.setdefault(category, set()).add(md_file.stem)
                except OSError as e:
                    logger.warning(
                        "Failed to list entity dir %s: %s", category_dir, e
                    )

    return {cat: sorted(names) for cat, names in result.items()}


def format_entity_index(index: dict[str, list[str]]) -> str:
    """Format an entity index dict as a human-readable string for the
    prompt.

    Returns a multi-line string like:
        - **NPC**: Elminster, Larroakan, Zariel
        - **Location**: Avernus, Elturel
        - **Quest**: Fall of Elturel

    Returns 'No existing entities.' when the index is empty (e.g. a fresh
    DM vault with no canon yet)."""
    if not index:
        return "No existing entities."
    lines = []
    for category in sorted(index.keys()):
        names = ", ".join(index[category])
        lines.append(f"- **{category}**: {names}")
    return "\n".join(lines)
