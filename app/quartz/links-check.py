#!/usr/bin/env python3
"""app/quartz/links-check.py — hold obsidianai's copy of Quartz's link rules to Quartz itself.

obsidianai posts links into the vault sites and computes them in Python
(app/obsidianai/src/note_links.py): a file's address, and the file a `[[wikilink]]` names.
The address rule is Quartz's, written a second time — and Quartz moves, by hand (README, "Versions"). The lookup
is Obsidian's, with Quartz's own reading where Obsidian finds nothing, so the two agree on
most links and part on a few known kinds. This reads a vault and the site Quartz built from
it, and compares:

  1. every file of the vault: the address note_links gives it serves that file's own page —
     Quartz's `<body data-slug>` says which page it is — and never a redirect page;
  2. every `- [[wikilink]]` line of the vault's index.md, against the link Quartz made of
     the same line in index.html, by the relation the line is DECLARED to have:

        same            both open the same page, or neither opens one (every line not listed)
        obsidian-only   note_links links a page, Quartz's own link opens nothing
        site-only       Quartz links a page, note_links links nothing
        other-page      both link a page, and not the same one

    links-check.py NOTE_LINKS.py VAULT SITE [RELATIONS]

RELATIONS is a file of `relation [[wikilink]]` lines. A line whose relation is not the one
declared is a difference — in either direction: a link Quartz starts to resolve reds here
as surely as one it stops resolving.

Exit 0: all of it is as declared (the counts are printed). 1: a difference, each named. 2: it
could not look — no vault, no site, no link line, the two link lists differ in length, or a
declared link that index.md does not have — which is never read as agreement. The gate runs
it in checks.quartz-fixture: on the right note_links.py, on a copy that does not lowercase,
on a copy whose lookup is the site's alone, and with no relation declared.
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


RELATIONS = ("same", "obsidian-only", "site-only", "other-page")


def declared_relations(path: Path | None) -> dict[str, str]:
    """`relation [[wikilink]]` per line; a `#` line and an empty one are skipped."""
    declared: dict[str, str] = {}
    if path is None:
        return declared
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        relation, _, link = line.strip().partition(" ")
        if relation not in RELATIONS or relation == "same" or not re.fullmatch(r"\[\[[^\n]*\]\]", link.strip()):
            unread(f"{path}: {line!r} is not `obsidian-only|site-only|other-page [[wikilink]]`")
        declared[link.strip()] = relation
    return declared


def main(argv: list[str]) -> int:
    if len(argv) not in (4, 5):
        unread("usage: links-check.py NOTE_LINKS.py VAULT SITE [RELATIONS]")
    module, vault, site = Path(argv[1]), Path(argv[2]), Path(argv[3])
    relations = Path(argv[4]) if len(argv) == 5 else None
    for must, what in ((module.is_file(), module), (vault.is_dir(), vault), (site.is_dir(), site),
                       (relations is None or relations.is_file(), relations)):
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
    declared = declared_relations(relations)
    for link in declared:
        if link not in written:
            unread(f"{relations} declares {link}, and index.md has no such line")
    seen = dict.fromkeys(RELATIONS, 0)
    for link, href in zip(written, made):
        theirs = served(site, html.unescape(href))
        ours_text = nl.link_reply(link, notes, SITE_URL, "https://sites.invalid")
        if ours_text == link:
            ours = None
        else:
            url = re.fullmatch(r"\[[^\]]*\]\(([^)]*)\)", ours_text)
            if not url:
                unread(f"{link} became {ours_text!r}, which is not one Markdown link")
            ours = opened(url.group(1))
            if ours is None or is_redirect(ours):
                differences.append(f"{link}: note_links links {url.group(1)[len(SITE_URL):]}, which is no page")
                continue
        if ours == theirs:
            relation, what = "same", ("both link " + str(ours.relative_to(site)) if ours else "neither links a page")
        elif theirs is None:
            relation, what = "obsidian-only", f"note_links links {ours.relative_to(site)}, Quartz's own link opens nothing"
        elif ours is None:
            relation, what = "site-only", f"note_links links nothing, Quartz links {theirs.relative_to(site)}"
        else:
            relation, what = "other-page", f"note_links links {ours.relative_to(site)}, Quartz {theirs.relative_to(site)}"
        seen[relation] += 1
        want = declared.get(link, "same")
        if relation != want:
            differences.append(f"{link}: {what}" + ("" if want == "same" else f" — declared {want}"))

    for line in differences:
        print(f"links-check: {line}", file=sys.stderr)
    if differences:
        print("links-check: REFUSED — " f"{len(differences)} difference(s) between note_links.py and the site Quartz built",
              file=sys.stderr)
        return 1
    print(f"links-check: {len(files)} file(s) at the addresses note_links.py gives them, and "
          f"{len(written)} link(s) as declared beside Quartz's own — "
          + ", ".join(f"{n} {r}" for r, n in seen.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
