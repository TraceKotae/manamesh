"""Links to a vault's notes, built in code: one address rule and one resolver.

Three places post a link into a published vault site — the reply footer (api/router.py),
the morning briefing's ping (worker/handlers/briefing.py) and the agent's own text
(worker/handlers/ask_claude.py) — and all three go through here. The agent is given no
address rule: it names a note the way a note does, as a `[[wikilink]]`, and `link_reply`
finds the note and writes the link (Daniel, 2026-10-03: "yes in code is better. […] I dont
think too much of that should be visibile in the prompt at all actually.").

Both rules are Quartz v5's own (`@quartz-community/utils`, `path.js`), because the site is
where the link has to open:

  * `quartz_slug` is `slugifyFilePath`: a file's address is its path in lowercase with every
    space a dash — so `Briefing/2026-10-03.md` is served at `briefing/2026-10-03`.
  * `Notes.resolve` is `transformLink` under the vault sites' `markdownLinkResolution:
    shortest`: a link names the one file of that name, or the one file whose path ends in
    it, in any case; failing that it is read as a path from the vault's root.

`Notes.resolve` answers with the FILE, not with an address, so another surface that shows
the same vault can build its own address from the same answer.

A second copy of rules that a press moves with Quartz would drift unseen, so the gate holds
the two together: `checks.quartz-fixture` publishes a vault of awkward names and compares
what this file answers with the pages and the links Quartz made (app/quartz/links-check.py).

Stdlib only — that check imports this file alone.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import quote, unquote

_EXT = re.compile(r"\.[A-Za-z0-9]+$")
_DROPPED = re.compile(r'[?#<>:"|*]')


def _segment(segment: str) -> str:
    segment = re.sub(r"\s", "-", segment).replace("&", "-and-").replace("%", "-percent")
    return _DROPPED.sub("", segment).lower()


def _ends(slug: str, name: str) -> bool:
    return slug == name or slug.endswith("/" + name)


def quartz_slug(path: str) -> str:
    """A vault file's address on its site, as Quartz v5 computes it (`slugifyFilePath`): the
    path relative to the vault's root, `.md` dropped and any other extension kept as written;
    per folder and name, whitespace becomes `-`, `&` `-and-`, `%` `-percent`, `?#<>:"|*` are
    dropped and the rest is lowercased. A note named `_index`, or named like its folder, is
    that folder's `index`."""
    path = path.strip("/")
    ext = _EXT.search(path)
    stem = path[: ext.start()] if ext else path
    slug = "/".join(_segment(s) for s in stem.split("/"))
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


class Notes:
    """A vault's published files, looked up the way the site resolves a link."""

    def __init__(self, paths: Iterable[str]):
        # Quartz builds every file whose name has a dot in it, and none below a dot folder
        # (quartz/util/glob.ts: globby's `**/*.*`, dot files off).
        self._by_slug: dict[str, str] = {}
        for path in paths:
            parts = path.split("/")
            if "." in parts[-1] and not any(p.startswith(".") for p in parts):
                self._by_slug.setdefault(quartz_slug(path), path)

    def resolve(self, target: str) -> str | None:
        """The file a link's target names (the text before any `#` or `|`), or None when
        the site has no one page for it — two files of that name, or none."""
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


def _wikilink(match: re.Match, notes: Notes, site: str) -> str:
    embed, target, _heading, shown = match.groups()
    target = target.strip().rstrip("\\")     # `[[note\|shown]]`, as a table cell writes it
    path = None if embed else notes.resolve(target)
    if path is None:
        return match.group(0)
    name = target.rstrip("/").rsplit("/", 1)[-1].removesuffix(".md")
    return f"[{(shown or '').strip() or name}]({page_url(site, path)})"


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
        address = "/".join(_segment(s) for s in page.rstrip("/").split("/")) + "/"
    else:
        address = _address(quartz_slug(page))
    return f"{base}/{site}/{quote(address, safe='/')}{rest[cut:]}{sentence}"


def link_reply(text: str, notes: Notes, site: str, base: str) -> str:
    """An answer as the room gets it. A `[[wikilink]]` that names one published file becomes
    a link to its page on `site`, this vault's own; one that names none, or two, stays as
    written — never a link to a page that is not there. And an address under `base`, where
    every vault site is served, that the agent typed out itself is rewritten to the page's
    real address, whatever capitals or spaces it was typed with: a conversation opened
    before the agent stopped being given an address rule keeps that rule until it ends."""
    typed = re.compile(f"({re.escape(base.rstrip('/'))})/([^{_URL_END}]+)")
    out, at = [], 0
    for code in [*_CODE.finditer(text), None]:
        prose = text[at: code.start() if code else len(text)]
        prose = _WIKILINK.sub(lambda m: _wikilink(m, notes, site), prose)
        out.append(typed.sub(_canonical, prose))
        if code:
            out.append(code.group(0))
            at = code.end()
    return "".join(out)
