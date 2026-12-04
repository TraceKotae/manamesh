"""The command list: what every new workspace room opens with, and what !help shows.

This table is the one home of "which ! commands exist, and in which rooms". It lives apart
from the code that matches commands on purpose: tests/test_help.py reads every `!word` that
code matches (bot/*.py, this file excluded) and fails when the table and the code disagree in
either direction, and it drives the dispatcher to check each room kind claimed here. A new
command therefore cannot ship without its line, and a removed one cannot leave a stale one.
"""
from __future__ import annotations

from dataclasses import dataclass

from tts_models import VOICES

# The speech models `!tts-eng` / `!tts-ger` take, as the list names them.
_MODELS = " or ".join(f"`{model}`" for model in VOICES)


@dataclass(frozen=True)
class HelpEntry:
    usage: str                 # how it is typed, as markdown
    commands: tuple[str, ...]  # every !word this line documents, short forms included
    workspace: str | None      # what it does in a workspace room; None = not a command there
    main: str | None           # what it does in a main (orchestrator) room; None = not there


HELP: tuple[HelpEntry, ...] = (
    HelpEntry(
        "`!plan <message>`", ("!plan",),
        workspace="plan before changing anything; reply `do it` to carry the plan out",
        main="open a workspace that starts with a plan",
    ),
    HelpEntry(
        "`!new`", ("!new",),
        workspace="start the conversation over; the room stays",
        main=None,
    ),
    HelpEntry(
        "`!end`", ("!end",),
        workspace="close this workspace: the room leaves your list at once and is deleted a day later",
        main=None,
    ),
    HelpEntry(
        "`!endall`", ("!endall",),
        workspace=None,
        main="close every open workspace of this vault (`!endall` alone says how many, and how "
             "to confirm)",
    ),
    HelpEntry(
        "`!model fable` · `!model opus`",
        ("!model", "!model-fable", "!model-opus", "!fable", "!opus"),
        workspace="switch this workspace's model (`!fable` / `!opus` for short; "
                  "`!model` alone shows it)",
        main="set the model new workspaces open on (`!model` alone shows it)",
    ),
    HelpEntry(
        "`!tts on` · `!tts off`", ("!tts",),
        workspace="read this workspace's answers aloud as voice messages, or stop "
                  "(`!tts` alone shows it)",
        main="whether new workspaces read their answers aloud (`!tts` alone shows it)",
    ),
    HelpEntry(
        "`!tts-eng <model>` · `!tts-ger <model>`", ("!tts-eng", "!tts-ger"),
        workspace=f"which model reads this workspace's English or German answers aloud — "
                  f"{_MODELS} (alone shows it)",
        main=f"which model new workspaces read English or German answers with — {_MODELS} "
             f"(alone shows it)",
    ),
    HelpEntry(
        "`!status`", ("!status",),
        workspace=None,
        main="whether the worker is running, and the open workspaces",
    ),
    HelpEntry(
        "`!usage`", ("!usage",),
        workspace="Claude subscription usage",
        main="Claude subscription usage",
    ),
    HelpEntry(
        "`!unpause`", ("!unpause",),
        workspace=None,
        main="run queued work for 6 hours despite the usage pause (spends extra credits)",
    ),
    HelpEntry(
        "`!help`", ("!help",),
        workspace="this list",
        main="this list",
    ),
)


def render_help(*, is_orchestrator: bool) -> str:
    """The list for one kind of room, and a closing line naming what only the other kind
    understands, so nothing in the table is invisible from either."""
    lines = (
        ["**Commands in this room.** Any other message opens a new workspace."]
        if is_orchestrator else ["**Commands in this workspace**"]
    )
    elsewhere: list[str] = []
    for entry in HELP:
        here, there = (
            (entry.main, entry.workspace) if is_orchestrator
            else (entry.workspace, entry.main)
        )
        if here is not None:
            lines.append(f"- {entry.usage} — {here}")
        elif there is not None:
            elsewhere.append(entry.usage)
    if elsewhere:
        label = "Only in a workspace" if is_orchestrator else "Only in the main room"
        lines.append(f"\n{label}: " + " · ".join(elsewhere))
    return "\n".join(lines)
