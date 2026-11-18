"""Links to a vault's notes, built in code: one lookup and one address rule.

Three places post a link into a published vault site — the reply footer (api/router.py),
the morning briefing's ping (worker/handlers/briefing.py) and the agent's own text
(worker/handlers/ask_claude.py) — and all three go through here. The agent is given no
address rule: it names a note the way a note does, as a `[[wikilink]]`, and `link_reply`
finds the note and writes the link (Daniel, 2026-10-03: "yes in code is better. […] I dont
think too much of that should be visibile in the prompt at all actually.").

**The lookup is Obsidian's** (Daniel, 2026-10-03: "we can find out how obsidian searches for
links and use that same resolver logic"): `Notes.resolve` answers with the note Obsidian
itself would open for a name. Its source is closed and its pick among several notes of one
name is documented nowhere, so the rule was measured — Obsidian's own resolver asked for
every link of a vault of awkward names (tools/obsidian-probe/; the answers are
tests/obsidian_links.json, which the suite holds this file to):

  * a link names a file by its NAME, in any case: a note without its `.md`, any other file
    with its extension. No dash stands for a space, and a folder's name finds nothing;
  * a path from the vault's root that names a file is that file, whatever else shares its
    name — the root outranks the folder a link is written in;
  * otherwise every file whose path ENDS in the link is weighed — a plain ending, `ne/Case
    One` finds `Cases/One/Case One.md` — those under the linking note's folder first, and of
    those the shortest path wins;
  * two candidates of one length are told apart only by the order they appeared in while
    Obsidian ran, which no list of files carries. Such a link gets NO link here (Daniel,
    2026-10-09, to exactly this: "as proposed").

Where Obsidian opens nothing, the site's own reading is kept (`Notes._site`, Quartz v5's
`transformLink` under `markdownLinkResolution: shortest`): a dash for a space, a folder's
name for its index note — so nothing that linked before this rule stopped linking (Daniel,
2026-10-09: "as prposed above"). Since Quartz 5.1 that reading finds a note named like its
folder wherever the folder sits — `Nested`, typed with a dash or not, is
`Sub/Nested/Nested.md` when no file claims the name (`@quartz-community/utils` 1.1.0).

**The address is the site's** (`@quartz-community/utils`, `path.js`): `quartz_slug` is
`slugifyFilePath` — a file's address is its path in lowercase with every space a dash, so
`Briefing/2026-10-03.md` is served at `briefing/2026-10-03`. Since Quartz 5.1 the path is
read in NFC first (utils 1.2.0): a name written with a letter and a combining accent, as
macOS spells `é`, has the address of the same name written with the one letter.

`Notes.resolve` answers with the FILE, not with an address: a file's address never depends
on how it was found, and another surface that shows the same vault builds its own from the
same answer.

**A second address, into a SilverBullet space** (Daniel, 2026-10-06, which link an answer
shows: "both"; 2026-10-09, how the two stand: the name opens the site and a short `edit`
behind it opens the space). A vault that a space shows — its twin's root is the vault's
(ADR-0092) — gets `space_url`: the space's address, then the file's path with `.md` dropped,
any other extension kept, percent-encoded. That is SilverBullet 2.12.0's own rule, read at
its source (`client/navigator.ts` `pathToURI`, `plug-api/lib/ref.ts`) and ported with the
grammar it parses an address back with — because some names it cannot open at all: one with
`@ # | < > $` in it, and a note whose name ends in a dot and letters or digits (`Note
v2.1.md`), which it reads as a file of another kind. Such a file gets the site's link alone.
Nothing in the gate runs SilverBullet yet, so a press that moves it could change this rule
unseen ([[silverbullet-image-in-gate]] is where the standing check belongs); a wrong address
there opens an empty new page, not an error.

A second copy of rules that a press moves with Quartz would drift unseen, so the gate holds
the two together: `checks.quartz-fixture` publishes a vault of awkward names and compares
what this file answers with the pages and the links Quartz made (app/quartz/links-check.py)
— link by link, each with the relation it is declared to have: the same page, a page only
Obsidian's rule finds, or a different one.

Stdlib only — that check imports this file alone.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from urllib.parse import quote, unquote

_EXT = re.compile(r"\.[A-Za-z0-9]+$")
_DROPPED = re.compile(r'[?#<>:"|*]')


def _segment(segment: str) -> str:
    segment = re.sub(r"\s", "-", segment).replace("&", "-and-").replace("%", "-percent")
    return _DROPPED.sub("", segment).lower()


def _slugify(path: str) -> str:
    """Quartz's `slugifyPath`: the path in NFC, then each folder and name by `_segment`."""
    return "/".join(_segment(s) for s in unicodedata.normalize("NFC", path).split("/"))


def _ends(slug: str, name: str) -> bool:
    return slug == name or slug.endswith("/" + name)


def quartz_slug(path: str) -> str:
    """A vault file's address on its site, as Quartz v5 computes it (`slugifyFilePath`): the
    path relative to the vault's root, `.md` dropped and any other extension kept as written;
    the path is read in NFC; per folder and name, whitespace becomes `-`, `&` `-and-`, `%`
    `-percent`, `?#<>:"|*` are dropped and the rest is lowercased. A note named `_index`, or
    named like its folder, is that folder's `index`."""
    path = path.strip("/")
    ext = _EXT.search(path)
    stem = path[: ext.start()] if ext else path
    slug = _slugify(stem)
    if _ends(slug, "_index"):
        slug = slug[: -len("_index")] + "index"
    parts = slug.split("/")
    if len(parts) >= 2 and parts[-1] == parts[-2]:
        parts[-1] = "index"
        slug = "/".join(parts)
    return slug + (ext.group(0) if ext and ext.group(0) not in (".md", ".html") else "")


def _address(slug: str) -> str:
    """A slug as the site links it itself (`simplifySlug`): a folder's index is the folder."""
    return slug[: -len("index")] if _ends(slug, "index") else slug


def page_url(site: str, path: str) -> str:
    """The page of the vault file `path` (relative to the vault's root) on the site at
    `site` — its address without a redirect page in between."""
    return f"{site.rstrip('/')}/{quote(_address(quartz_slug(path)), safe='/')}"


# SilverBullet 2.12.0, plug-api/lib/ref.ts — `refRegex`, the one grammar it parses a link and
# an address with: an optional `^`, the path, then a position, a header or an anchor.
_SB_REF = re.compile(
    r"^(?P<meta>\^)?"
    r"(?P<path>(?!.*\.[a-zA-Z0-9]+\.md$)(?!/?(\.|\^))(?!.*(?:/|^)\.{1,2}(?:/|$)|.*/{2})"
    r"(?!.*(?:\]\]|\[\[))[^@#|<>$]*)"
    r"(?P<details>@\d+|@[Ll]\d+(?:[Cc]\d+)?|#\s*.*|\$[A-Za-z_][A-Za-z0-9_/:-]*)?$")


def _sb_file(name: str) -> str | None:
    """The file SilverBullet opens for a name in an address (`parseToRef`, `normalizePath`):
    the name itself when it ends in an extension — a dot, then letters and digits only —
    and the note `<name>.md` otherwise. None when the name is no plain path to it."""
    if "\n" in name or "\r" in name:
        return None
    ref = _SB_REF.match(name)
    if not ref or ref.group("meta") or ref.group("details") is not None:
        return None
    path = ref.group("path").removeprefix("/")
    dot = path.rfind(".")
    extension = 1 <= dot < len(path) - 1 and all(c.isascii() and c.isalnum() for c in path[dot + 1:])
    return path if extension or not path else path + ".md"


def space_url(space: str, path: str, index: str = "index.md") -> str | None:
    """The page of the vault file `path` in the SilverBullet space at `space` — whose root is
    the vault's — or None when SilverBullet has no address that opens it. `index` is the
    space's index page, which is the space's address itself."""
    # only a lowercase `.md` is a page to SilverBullet (`ref.ts` compares the extension as written);
    # `Note.MD` is a document with the extension MD, whose address is the file itself — measured in
    # the client the image ships, checks.silverbullet-addresses, 2026-10-11
    name = path[:-3] if path.endswith(".md") else path
    if not path or _sb_file(name) != path:
        return None
    space = space.rstrip("/")
    return f"{space}/" if path == index else f"{space}/{quote(name, safe='/')}"


def _units(path: str) -> int:
    """A path's length as Obsidian counts it: JavaScript's, in UTF-16 units."""
    return len(path.encode("utf-16-le")) // 2


class Notes:
    """A vault's published files, and the file a link names."""

    def __init__(self, paths: Iterable[str]):
        # Quartz builds every file whose name has a dot in it, and none below a dot folder
        # (quartz/util/glob.ts: globby's `**/*.*`, dot files off). Obsidian lists no dot
        # folder either, and none of its links finds a file without an extension.
        self._by_slug: dict[str, str] = {}
        self._by_name: dict[str, list[str]] = {}
        for path in dict.fromkeys(paths):
            parts = path.split("/")
            if "." in parts[-1] and not any(p.startswith(".") for p in parts):
                self._by_slug.setdefault(quartz_slug(path), path)
                self._by_name.setdefault(parts[-1].lower(), []).append(path)

    @staticmethod
    def _rank(path: str, folder: str) -> tuple[bool, int]:
        """What Obsidian weighs a candidate by: under the linking note's folder first — a
        plain beginning of the path, so from `B/` a file under `Briefing/` counts too — then
        the shorter path."""
        return (not path.lower().startswith(folder), _units(path))

    def candidates(self, target: str, source: str = "") -> list[str]:
        """Every file Obsidian weighs for a link, best first, as a vault it has just opened
        ranks them. `target` is the link's text before any `#` or `|`, exactly as written;
        `source` is the note the link stands in, by its path — none for an answer in a room,
        which Obsidian reads as a note at the vault's root."""
        if target == "":
            return [source] if source else []          # `[[#heading]]`: the note itself
        parts = target.removeprefix("/").split("/")
        if parts[0] in (".", ".."):                    # from the linking note's folder
            at = source.split("/")[:-1]
            while parts and parts[0] in (".", ".."):
                if parts.pop(0) == ".." and at:
                    at.pop()
            parts = at + parts
        if not parts or any(p in (".", "..") for p in parts):
            return []
        link = "/".join(parts).lower()
        name = parts[-1].lower()
        named = [*self._by_name.get(name, ()), *self._by_name.get(name + ".md", ())]
        for path in named:
            if path.lower() in (link, link + ".md"):
                return [path]                          # its path from the root: nothing outranks it
        folder = source.rsplit("/", 1)[0].lower() if "/" in source else ""
        ending = [p for p in named if p.lower().endswith((link, link + ".md"))]
        return sorted(ending, key=lambda p: (self._rank(p, folder), p.count("/"), p))

    def resolve(self, target: str, source: str = "") -> str | None:
        """The file a link names — the note Obsidian would open — or None: nothing by that
        name, or two candidates that only a running Obsidian could tell apart. Where
        Obsidian finds nothing at all, the site's own reading of the link is the answer."""
        ranked = self.candidates(target, source)
        if not ranked:
            return self._site(target)
        folder = source.rsplit("/", 1)[0].lower() if "/" in source else ""
        if len(ranked) > 1 and self._rank(ranked[0], folder) == self._rank(ranked[1], folder):
            return None
        return ranked[0]

    def _site(self, target: str) -> str | None:
        """The file the published site links for a target, or None when it has no one page
        for it — two files of that name, or none."""
        target = target.strip()
        if not target or any(part in (".", "..") for part in target.split("/")):
            return None
        slug = quartz_slug(target)
        folder = target.endswith("/") or _ends(slug, "index")
        name = _address(slug).strip("/")
        if "/" in name:
            hits = [s for s in self._by_slug
                    if _ends(s, name) or (folder and _ends(s, name + "/index"))]
        else:
            hits = [s for s in self._by_slug if s.rsplit("/", 1)[-1] == name]
            if not hits:
                # Quartz 5.1: a note named like its folder is `<folder>/index`, so its own name
                # never ends its slug. The name is tried again as a folder's, wherever the folder
                # sits — only when no file claims it, and only a name without a folder before it.
                hits = [s for s in self._by_slug if s.split("/")[-2:] == [name, "index"]]
        if len(hits) == 1:
            return self._by_slug[hits[0]]
        # Not one file of that name: the site reads the target as a path from its root.
        for candidate in (name, f"{name}/index".lstrip("/")):
            if candidate in self._by_slug:
                return self._by_slug[candidate]
        return None


# Left exactly as written: fenced blocks and code spans, where a `[[link]]` is an example.
_CODE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)|`[^`\n]*`")
# `[[target]]`, `[[target#heading]]`, `[[target|shown]]`; an embed (`![[…]]`) is not a link.
_WIKILINK = re.compile(r"(!?)\[\[([^\[\]|#\n]*)(#[^\[\]|\n]*)?(?:\|([^\[\]\n]*))?\]\]")
# What ends an address in running text. `*`, `"`, `<`, `>` and `|` are also characters the
# slug rule drops, so reading past them would eat the Markdown around the address.
_URL_END = r"\s<>\[\]()\"'`*|"


def _edit(space: str, path: str) -> str:
    """` ([edit](…))` behind a link to a note: its page in the space, where it is edited —
    nothing for a vault without a space, or a file SilverBullet cannot open."""
    address = space_url(space, path) if space else None
    return f" ([edit]({address}))" if address else ""


def without_edit_links(text: str, space: str) -> str:
    """A posted answer without the `edit` links `link_reply` put behind its notes — for
    whatever reads the answer aloud. Only a link into `space` is taken out."""
    if not space:
        return text
    return re.sub(r" \(\[edit\]\(" + re.escape(space.rstrip("/")) + r"/[^)\s]*\)\)", "", text)


def _wikilink(match: re.Match, notes: Notes, site: str, space: str) -> str:
    embed, target, _heading, shown = match.groups()
    target = target.strip().rstrip("\\")     # `[[note\|shown]]`, as a table cell writes it
    path = None if embed else notes.resolve(target)
    if path is None:
        return match.group(0)
    name = target.rstrip("/").rsplit("/", 1)[-1].removesuffix(".md")
    return f"[{(shown or '').strip() or name}]({page_url(site, path)}){_edit(space, path)}"


def _canonical(match: re.Match) -> str:
    base, rest = match.groups()
    end = len(rest.rstrip(".,;:!?"))         # the sentence's punctuation, not the address's
    rest, sentence = rest[:end], rest[end:]
    cut = min((i for i in (rest.find("#"), rest.find("?")) if i >= 0), default=len(rest))
    site, _, page = rest[:cut].partition("/")
    if not page or page.startswith("static/"):
        return match.group(0)
    page = unquote(page)
    if page.endswith("/"):                   # a folder's own page
        address = _slugify(page.rstrip("/")) + "/"
    else:
        address = _address(quartz_slug(page))
    return f"{base}/{site}/{quote(address, safe='/')}{rest[cut:]}{sentence}"


def link_reply(text: str, notes: Notes, site: str, base: str, space: str = "") -> str:
    """An answer as the room gets it. A `[[wikilink]]` becomes a link to the page, on `site`,
    of the note Obsidian would open for it — and, for a vault that a SilverBullet space at
    `space` shows, an `edit` link behind it to the note's page there. One that names no
    file, or files Obsidian's choice between cannot be known, stays as written — never a
    link to a page that is not there, or to the wrong one. And an address under `base`, where
    every vault site is served, that the agent typed out itself is rewritten to the page's
    real address, whatever capitals or spaces it was typed with: a conversation opened
    before the agent stopped being given an address rule keeps that rule until it ends."""
    typed = re.compile(f"({re.escape(base.rstrip('/'))})/([^{_URL_END}]+)")
    out, at = [], 0
    for code in [*_CODE.finditer(text), None]:
        prose = text[at: code.start() if code else len(text)]
        prose = _WIKILINK.sub(lambda m: _wikilink(m, notes, site, space), prose)
        out.append(typed.sub(_canonical, prose))
        if code:
            out.append(code.group(0))
            at = code.end()
    return "".join(out)
