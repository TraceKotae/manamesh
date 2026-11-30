"""The title a published page carries — the `title:` line the sites show as its title — for the
DM's analyses ([[dm-analysis-filenames]]) and the players' session notes ([[session-notes-title-line]]).

Quartz titles a page that has no `title:` line by its file's name, underscores and all, and shows a
note's own opening `# ` heading below that as a second title. So the worker writes the title line
itself and drops such a heading: on the analyses since 2026-11-15, on the session notes since
2026-11-30. Each title leads with its date, because the sites' explorer sorts a folder's pages by
title (Daniel, 2026-11-15: *"DC a"*; for the notes, 2026-11-30: *"D1 a"*).

Standard library only, so a content repo's older notes are titled by hand with the bytes the notes
handler writes (`handlers/recording.py`).
"""
from __future__ import annotations

import json
import re

# A session note's name (prompts/recording_notes.md): `Session_<date>_<Title_With_Underscores>.md`,
# or `Session_<date>.md` from the old pipeline.
_SESSION_NOTE = re.compile(r"Session_(\d{4}-\d{2}-\d{2})(?:_([^/]+))?\.md")
# An Obsidian link in a heading — `[[Folder/Name]]`, `[[Folder/Name|shown]]` — read as what it shows.
_LINK = re.compile(r"\[\[([^\[\]|\n]*)(?:\|([^\[\]\n]*))?\]\]")
SEPARATOR = " · "


def _split(text: str) -> tuple[list[str], str]:
    """A page's frontmatter lines and its body; no lines when it has no frontmatter."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 3)
        if end != -1:
            return text[4:end].split("\n"), text[end + 5:]
    return [], text


def titled(data: bytes, title: str) -> bytes:
    """A page as it lands: a `title:` line at its top, and no title heading of its own — a `# `
    heading it opens with, which would show as a second title (Daniel, 2026-11-15: *"DA a"*).
    Frontmatter it carries keeps its other lines; a heading below level 1 is a section and stays."""
    front, body = _split(data.decode("utf-8"))
    front = [ln for ln in front if ln and not ln.startswith("title:")]
    body = body.lstrip("\n")
    if body.startswith("# "):
        body = body.split("\n", 1)[1].lstrip("\n") if "\n" in body else ""
    head = "\n".join(["---", f"title: {json.dumps(title, ensure_ascii=False)}", *front, "---"])
    return f"{head}\n\n{body}".encode("utf-8")


def _title_line(front: list[str]) -> str | None:
    """The value of a page's `title:` line, its quotes read the way YAML reads them, or None."""
    for line in front:
        if not line.startswith("title:"):
            continue
        raw = line[len("title:"):].strip()
        if len(raw) >= 2 and raw[0] == raw[-1] == '"':
            try:
                return str(json.loads(raw))
            except ValueError:
                return raw[1:-1]
        if len(raw) >= 2 and raw[0] == raw[-1] == "'":
            return raw[1:-1].replace("''", "'")
        return raw
    return None


def session_note_title(path: str, text: str) -> str:
    """The title of a session note's page: `2026-11-28 · Of Sisters and Sister Ships` — the date
    from its name, then the note's own `title:` line (a date already leading it is not repeated),
    else the `# ` heading it opens with, its links read as the text they show, else its name past
    the date with spaces for its underscores; the date alone when it has none of these. Taken from
    what it gives, it gives the same, so a note run again keeps its title. A path that is not a
    session note's name is refused (ValueError)."""
    name = _SESSION_NOTE.fullmatch(path.rsplit("/", 1)[-1])
    if name is None:
        raise ValueError(f"{path!r} is not named Session_<date>[_<Title>].md")
    date, from_name = name.groups()
    front, body = _split(text)
    title = (_title_line(front) or "").strip()
    if title == date or title.startswith(date + SEPARATOR):
        title = title[len(date) + len(SEPARATOR):].strip()
    if not title:
        first = body.lstrip("\n").split("\n", 1)[0]
        if first.startswith("# "):
            title = _LINK.sub(lambda m: m.group(2) or m.group(1).split("#")[0].rsplit("/", 1)[-1],
                              first[2:]).strip()
    if not title and from_name:
        title = from_name.replace("_", " ")
    return f"{date}{SEPARATOR}{title}" if title else date
