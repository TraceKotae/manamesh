"""Every mention of a name a session note links, linked — by code, not by the agent.

The notes agent links an entity where the note first names it; this pass links every other mention
of the same name, the way the hand-written pages do (Daniel, 2026-11-13: *"Im thinking linking names
doesnt have to be an ai job. Note: linking once does the most important thing already - build the
node graph."*). It decides nothing about what an entity is: a name is linked only when one of the
note's own links already uses it, and only to the file that link opens, as Obsidian resolves it
(`note_links.Notes`).

A link's names are its file's name and the text it is shown with — `[[PlayerCharacter/Krakkan
Tukktun|Krakkan]]` gives "Krakkan Tukktun" and "Krakkan" (the notes prompt asks for a first link
written with the name the prose then uses, Daniel's D1 of 2026-11-14). Only a name with a capital
letter in it spreads, so a link shown as a common noun stays one link: an older pirates note shows
the organisation *Lizardfolk of Chrysos* as "lizardfolk", and every "half-lizardfolk" would have
followed it. A name that starts in lower case is found with a capital too ("the Hand" at the start
of a sentence). Mentions are whole words, never inside the frontmatter, a heading, code, an existing
link, a URL, an HTML tag, a table row or the change list the note ends with. A name two files share
links neither.

Every link written here, and every link with a folder the note already had, carries its text,
`[[Location/Cloud Peaks|Cloud Peaks]]`: Quartz v5 shows a folder link with a space in its name with
the folder, v4 with the name ([[quartz-v5-upstream-reports]]), and with its text the page reads the
same on both (Daniel, 2026-11-14: *"D2 yes"*). Running the pass again changes nothing.
"""
from __future__ import annotations

import re
from typing import NamedTuple

# The same reading of links and code that note_links builds reply links with.
from note_links import _CODE, _WIKILINK, Notes

_FRONTMATTER = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n", re.S)
# The notes prompt's closing change list (recording_notes.md, "Finishing"): file paths, left alone.
_MANIFEST = re.compile(r"^## Session changes\b", re.M)
# Where no mention is linked: code (note_links' pattern — its leading (?ms) holds for the whole
# expression, so nothing appended may use `.`), links and embeds, Markdown links, HTML tags, URLs,
# headings and table rows (a `|` inside a link would split the row).
_PROTECTED = re.compile(
    _CODE.pattern
    + r"|!?\[\[[^\]\n]*\]\]"
    + r"|!?\[[^\]\n]*\]\([^)\n]*\)"
    + r"|<[^>\n]+>"
    + r"|https?://[^\s<>]+"
    + r"|^[ \t]*#{1,6}[ \t][^\n]*$"
    + r"|^[ \t]*\|[^\n]*$"
)


class Linked(NamedTuple):
    """The note's text after the pass, how many mentions it linked and how many folder links it
    gave their text."""
    text: str
    mentions: int
    shown: int


def link_mentions(text: str, notes: Notes, source: str) -> Linked:
    """`text` with every mention of a name its links use linked (module doc). `notes` is the vault
    the note lives in and `source` the note's own path in it, both from the vault's root."""
    head = _FRONTMATTER.match(text)
    head = head.group(0) if head else ""
    rest = text[len(head):]
    end = _MANIFEST.search(rest)
    body, tail = (rest[:end.start()], rest[end.start():]) if end else (rest, "")

    forms = _names(body, notes, source)
    body, shown = _show_folder_links(body)
    mentions = 0
    if forms:
        alternation = "|".join(map(re.escape, sorted(forms, key=len, reverse=True)))
        mention = re.compile(rf"(?<!\w)(?:{alternation})(?!\w)")

        def link(m: re.Match) -> str:
            nonlocal mentions
            mentions += 1
            return f"[[{forms[m.group(0)][:-3]}|{m.group(0)}]]"

        parts, last = [], 0
        for p in _PROTECTED.finditer(body):
            parts += [mention.sub(link, body[last:p.start()]), p.group(0)]
            last = p.end()
        parts.append(mention.sub(link, body[last:]))
        body = "".join(parts)
    return Linked(head + body + tail, mentions, shown)


def _names(body: str, notes: Notes, source: str) -> dict[str, str]:
    """Each name the body's links use -> the one file it opens; a name two files share is left out."""
    names: dict[str, set[str]] = {}
    for m in _WIKILINK.finditer(body):
        embed, target, _anchor, shown = m.groups()
        if embed:
            continue
        path = notes.resolve(target.strip(), source)
        if not path or not path.endswith(".md") or path == source:
            continue
        for name in {path.rsplit("/", 1)[-1][:-3], (shown or "").strip()}:
            if not any(c.isupper() for c in name):
                continue
            for form in {name, name[0].upper() + name[1:]}:
                names.setdefault(form, set()).add(path)
    return {form: paths.pop() for form, paths in names.items() if len(paths) == 1}


def _show_folder_links(body: str) -> tuple[str, int]:
    """Every `[[Folder/Name]]` link given its name as its text; links with a text, a heading or no
    folder, and embeds, stay as written."""
    shown = 0

    def show(m: re.Match) -> str:
        nonlocal shown
        embed, target, anchor, text = m.groups()
        name = target.strip().rstrip("/").rsplit("/", 1)[-1]
        if embed or anchor or text is not None or "/" not in target.strip().rstrip("/") or not name:
            return m.group(0)
        shown += 1
        return f"[[{target}|{name}]]"

    return _WIKILINK.sub(show, body), shown
