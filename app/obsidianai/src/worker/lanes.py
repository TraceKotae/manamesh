"""The worker's lanes: which job types each serial loop claims (ADR-0055, ADR-0087, ADR-0095 §7).

Three lanes over the one SQLite queue. The transcription and speech lanes are opt-in; every
other job type — including any future one — lands in the claude lane by construction, which
keeps its FIFO ordering (same-session ask_claude chains, email_digest before
briefing_assemble) and its usage gate. The claude lane runs as several loops split by vault:
BOX_LOOPS for the vaults — every one names `box_paths` since the cutover — and the container's
own, which runs no agent: it drains ended conversations' storage and fails a job of a vault no
profile names. Kept apart from main.py so the gate's tests can read the split without importing
every handler.
"""
from __future__ import annotations

from collections.abc import Iterable

# whisper transcription plus the small one-shots that open a workspace; ungated (ADR-0055).
TRANSCRIBE_LANE_TYPES = ("transcribe", "create_room")

# A spoken answer waits its turn for the card, for as long as that takes, and no work that
# needs no card may wait behind it. Ungated: the speech engine spends no Claude usage, and the
# one model turn that rewrites an answer for listening stays ungated by Daniel's call — a
# speech job exists only behind an answer the gated lane already produced (ADR-0087 and its
# amendment). A lane parallelises nothing ON the card: all GPU work is sequential by design, so
# a render and whisper's transcriptions take turns there whichever lane submitted them.
SPEECH_LANE_TYPES = ("speak_reply",)


def claude_lane_types(handler_types: Iterable[str]) -> tuple[str, ...]:
    """Every handled type the two opt-in lanes do not claim."""
    opted_in = set(TRANSCRIBE_LANE_TYPES) | set(SPEECH_LANE_TYPES)
    return tuple(t for t in handler_types if t not in opted_in)


# The boxed vaults' loops (ADR-0095 §7, Daniel 2026-10-23: *"Agree as recommeded"* — three boxes at
# most): up to this many runs at once — a headless lane's among them — one at a time per
# repository (Daniel 2026-10-28: *"repo"*). The
# launcher's socket admits this many and the self-test's box (hosts/msa2/obsidianai-box.nix
# `maxBoxes`), and the box's tests hold the two together.
BOX_LOOPS = 3


def boxed_vaults(profiles: Iterable) -> tuple[str, ...]:
    """The vaults whose runs happen in the agent's box — the profiles that name `box_paths`, a
    room's or a headless lane's. Their jobs are the boxed loops' and no other loop's: the claude
    lane splits by vault. A headless lane's jobs share one conversation (`rec-<vault>`, the api's
    database.py) and one repository, so the loops run them one at a time, in their order."""
    return tuple(sorted(p.id for p in profiles if p.box_paths))
