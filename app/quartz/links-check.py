#!/usr/bin/env python3
"""app/quartz/links-check.py — hold obsidianai's copy of Quartz's link rules to Quartz itself.

obsidianai posts links into the vault sites and computes them in Python
(app/obsidianai/src/note_links.py): a file's address, and the file a `[[wikilink]]` names.
Both are Quartz's rules, written a second time — and a press moves Quartz. This reads a
vault and the site Quartz built from it, and compares:

  1. every file of the vault: the address note_links gives it serves that file's own page —
     Quartz's `<body data-slug>` says which page it is — and never a redirect page;
  2. every `- [[wikilink]]` line of the vault's index.md, against the link Quartz made of
     the same line in index.html: both open the same file, or neither opens one.

    links-check.py NOTE_LINKS.py VAULT SITE

Exit 0: all of it agrees (the counts are printed). 1: a difference, each named. 2: it could
not look — no vault, no site, no link line, or the two link lists differ in length — which
is never read as agreement. The gate runs it in checks.quartz-fixture, on a right copy of
note_links.py and on a wrong one.
"""
import html
import importlib.util
import re
import sys
from pathlib import Path
from urllib.parse import unquote

SITE_URL = "https://sites.invalid/vault"


def unread(why: str):
    print(f"links-check: could not look — {why}", file=sys.stderr)
    sys.exit(2)


def served(site: Path, address: str) -> Path | None:
    """The file the site answers an address with (sites' nginx: `try_files $uri $uri.html
    $uri/`, the folder's index.html for the last)."""
    address = unquote(address.split("#", 1)[0]).removeprefix("./").lstrip("/")
    at = site / address
    if address == "" or address.endswith("/"):
        tries = [at / "index.html"]
    else:
        tries = [at, at.with_name(at.name + ".html"), at / "index.html"]
    return next((t for t in tries if t.is_file()), None)


def is_redirect(page: Path) -> bool:
    return page.suffix == ".html" and 'http-equiv="refresh"' in page.read_text(encoding="utf-8")


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        unread("usage: links-check.py NOTE_LINKS.py VAULT SITE")
    module, vault, site = Path(argv[1]), Path(argv[2]), Path(argv[3])
    for must, what in ((module.is_file(), module), (vault.is_dir(), vault), (site.is_dir(), site)):
        if not must:
            unread(f"{what} is not there")
    spec = importlib.util.spec_from_file_location("note_links", module)
    nl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nl)

    def opened(url: str) -> Path | None:
        return served(site, url[len(SITE_URL) + 1:])

    differences: list[str] = []
    files = sorted(str(p.relative_to(vault)) for p in vault.rglob("*") if p.is_file())

    # 1. Every file at the address note_links gives it.
    pages = 0
    for rel in files:
        url = nl.page_url(SITE_URL, rel)
        page = opened(url)
        if page is None:
            differences.append(f"{rel}: note_links puts it at {url[len(SITE_URL):]}, and the site serves nothing there")
        elif is_redirect(page):
            differences.append(f"{rel}: note_links puts it at {url[len(SITE_URL):]}, which is a redirect page")
        elif rel.endswith(".md"):
            named = re.search(r'<body[^>]*\sdata-slug="([^"]*)"', page.read_text(encoding="utf-8"))
            if not named:
                unread(f"{page} carries no <body data-slug> to read")
            if html.unescape(named.group(1)) != nl.quartz_slug(rel):
                differences.append(f"{rel}: Quartz calls its page {html.unescape(named.group(1))!r}, "
                                   f"note_links {nl.quartz_slug(rel)!r}")
            pages += 1
    if not pages:
        unread(f"{vault} holds no note")

    # 2. Every wikilink, beside the link Quartz made of it.
    index_md, index_html = vault / "index.md", site / "index.html"
    if not (index_md.is_file() and index_html.is_file()):
        unread("the vault or the site has no index page")
    written = re.findall(r"(?m)^- (\[\[[^\n]*\]\])$", index_md.read_text(encoding="utf-8"))
    made = re.findall(r'<li><a href="([^"]*)" class="internal[ "]', index_html.read_text(encoding="utf-8"))
    if not written or len(written) != len(made):
        unread(f"index.md has {len(written)} link line(s) and Quartz's index.html {len(made)} link(s)")
    notes = nl.Notes(files)
    for link, href in zip(written, made):
        theirs = served(site, html.unescape(href))
        ours_text = nl.link_reply(link, notes, SITE_URL, "https://sites.invalid")
        if ours_text == link:
            if theirs is not None:
                differences.append(f"{link}: note_links links nothing, Quartz links {theirs.relative_to(site)}")
            continue
        url = re.fullmatch(r"\[[^\]]*\]\(([^)]*)\)", ours_text)
        if not url:
            unread(f"{link} became {ours_text!r}, which is not one Markdown link")
        ours = opened(url.group(1))
        if ours is None or is_redirect(ours):
            differences.append(f"{link}: note_links links {url.group(1)[len(SITE_URL):]}, which is no page")
        elif theirs is None:
            differences.append(f"{link}: note_links links {ours.relative_to(site)}, Quartz's own link opens nothing")
        elif ours != theirs:
            differences.append(f"{link}: note_links links {ours.relative_to(site)}, Quartz {theirs.relative_to(site)}")

    for line in differences:
        print(f"links-check: {line}", file=sys.stderr)
    if differences:
        print("links-check: REFUSED — " f"{len(differences)} difference(s) between note_links.py and the site Quartz built",
              file=sys.stderr)
        return 1
    print(f"links-check: {len(files)} file(s) at the addresses note_links.py gives them, "
          f"and {len(written)} link(s) as Quartz made them")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
