"""What a blob is: an LFS pointer, a page with conflict markers in it, text or not — and what in
it SilverBullet would run as code, or fetch an address for.

The worker never checks a file out, so it never runs a filter and never sees a file "as LFS": it
sees the blob git stores. For a file routed through Git LFS that blob is a pointer — three short
lines — and a pointer is merged as what it stands for, a binary file, never as the text it is.
"""
from __future__ import annotations

import html
import re
import urllib.parse
from typing import NamedTuple

# the spec caps a pointer at 1024 bytes; anything longer is a file
POINTER_MAX = 1024
_POINTER_HEAD = b"version https://git-lfs.github.com/spec/v1\n"
_OID = re.compile(rb"^oid sha256:([0-9a-f]{64})$", re.M)
_SIZE = re.compile(rb"^size (\d+)$", re.M)

# The largest file the worker treats as text. Up to here a file is merged by lines and read for
# markers; past it, it is handled like a PDF — never merged, never marked — so that no file exists
# which the worker writes markers into and cannot find them in again.
TEXT_MAX = 32 * 1024 * 1024
_MARKER = re.compile(rb"^(?:<{7}|>{7}) ", re.M)


class Pointer(NamedTuple):
    oid: str
    size: int


def parse_pointer(data: bytes) -> Pointer | None:
    """The LFS object a blob points at, or None when the blob is a file of its own."""
    if len(data) > POINTER_MAX or not data.startswith(_POINTER_HEAD):
        return None
    oid, size = _OID.search(data), _SIZE.search(data)
    if not oid or not size:
        return None
    return Pointer(oid.group(1).decode(), int(size.group(1)))


def has_markers(data: bytes) -> bool:
    """Whether a merge left a mark in this text: a line that opens a conflict (`<<<<<<< …`) or one
    that closes it (`>>>>>>> …`). ONE such line is enough — a page someone has half cleaned up,
    with only the closing line left, is not resolved. The divider (`=======`) alone says nothing:
    it is also how Markdown underlines a heading."""
    return _MARKER.search(data) is not None


# ---- code a SilverBullet client runs -------------------------------------------------------------
#
# SilverBullet runs code it finds in a space's files, in the browser of whoever opens the space,
# with nobody asking it to. Read at 2.12.0's source (ADR-0092 decision 5, amended; the lines are in
# README "Code from the vault"), four things in a file's name or bytes do that:
#
#   * a fenced block whose info string is exactly `space-lua` — Lua, run when the client loads;
#   * a fenced block whose info string is exactly `space-style` — CSS, put into the client's page;
#   * an inline `${…}` — a Lua expression, run when the page is opened;
#   * a file whose name ends in `.plug.js` — a script the client starts as a worker.
#
# What this file answers is which stretches of a page are such code: its MARKS. A mark is a run of
# the page's bytes, and the pass compares marks byte for byte (sync.py, `_code`). The reading errs
# to one side on purpose: every stretch the client would run lies inside a mark, and a mark may
# hold more — a block the client leaves alone because it stands in a comment, an expression inside
# a code span. The worker does not parse Markdown, and a reader that tried to tell those apart
# would be a second parser to keep equal with the client's.
#
# The client reads a page two ways, and they differ on a carriage return: its index deletes every
# one before it parses (`space-lua` blocks are found there), its editor takes one for a line break
# (inline expressions are run there). So a page is read both ways here and the marks of both count.

_FENCE_OPEN = re.compile(rb"(`{3,}|~{3,})[ \t]*space-(lua|style)")
_INLINE_OPEN = b"${"
_BRACE = re.compile(rb"[{}]")


def is_page(path: str) -> bool:
    """A file SilverBullet reads as Markdown. It takes `.md` in lower case alone; the other
    spellings are read here as pages too, which refuses more and never less."""
    return path.lower().endswith(".md")


def is_plug(path: str) -> bool:
    """A file SilverBullet starts as a plug, whatever folder it is in."""
    return path.lower().endswith(".plug.js")


def _fenced(text: bytes) -> dict[bytes, str]:
    """Each `space-lua` and `space-style` block: from the line that opens it through the line
    that closes it. The opening is looked for anywhere in a line, so a block inside a list or a
    quote is found without knowing either. The closing is the first later line that is nothing
    but a fence of the same character and at least the same length, behind three blanks at most
    — the one form that closes a block wherever it stands; a block that ends earlier for the
    client, where its list or quote ends, is read to that line or to the end of the page."""
    found: dict[bytes, str] = {}
    at = 0
    while True:
        opened = _FENCE_OPEN.search(text, at)
        if opened is None:
            return found
        start = text.rfind(b"\n", 0, opened.start()) + 1
        fence = opened.group(1)
        closing = re.compile(rb"^ {0,3}" + re.escape(fence[:1]) + b"{%d,}[ \t]*$" % len(fence), re.M)
        line_end = text.find(b"\n", opened.end())
        closed = closing.search(text, line_end + 1) if line_end >= 0 else None
        end = closed.end() if closed else len(text)
        found[text[start:end]] = f"a `space-{opened.group(2).decode()}` block"
        at = end


def _inline(text: bytes) -> dict[bytes, str]:
    """Each `${…}`: from the dollar sign through the brace that balances its first one, counted
    as the client counts them — every brace, with no escape. One that is never balanced is read
    to the end of the page."""
    found: dict[bytes, str] = {}
    at = 0
    while True:
        start = text.find(_INLINE_OPEN, at)
        if start < 0:
            return found
        depth, end = 0, len(text)
        for brace in _BRACE.finditer(text, start + 1):
            depth += 1 if brace.group() == b"{" else -1
            if depth == 0:
                end = brace.end()
                break
        found[text[start:end]] = "an inline `${…}`"
        at = end


def _readings(data: bytes) -> set[bytes]:
    """The page as the client's index reads it (every carriage return deleted) and as its editor does
    (each one a line break)."""
    return {data.replace(b"\r", b""), data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")}


def code_marks(data: bytes) -> dict[bytes, str]:
    """The code a page carries: each mark's bytes, and what kind it is in plain words."""
    found: dict[bytes, str] = {}
    for text in _readings(data):
        found.update(_fenced(text))
        found.update(_inline(text))
    return found


# ---- marks that make SilverBullet fetch an address -------------------------------------------------
#
# A page can arm a member's client without carrying any code: something in it names an address, and on a
# member's action SilverBullet fetches that address through the pod and writes or runs what comes back
# (ADR-0092 decision 5, amended 2026-11-14; README "Code from the vault"). Read at 2.12.1's source and
# fired in the gate's rig ([[silverbullet-library-note-from-vault]]), four kinds:
#
#   * a `share` header — `share.uri` and its kin: *Share: Page* (Ctrl-P) pulls the address over the
#     page, and the Library commands fetch it for a library;
#   * a page tag `meta/library` (or `meta/library/remote`) or `meta/repository`: what the Library
#     commands fetch, and whose offers the Library Manager installs;
#   * a page tag `meta/template/…` with a `command` or a `key`: a command, and a key, the client takes
#     on as its own;
#   * a `uri:` reference: the client fetches the page it names through the server.
#
# These marks live where code does not — in a page's YAML, in a line of tags, in a link — so they have
# their own reader. It errs to one side as the code reader does, and for the same reason: the worker
# reads bytes and parses neither Markdown nor YAML. Read at 2.12.1's source and fired in the gate's rig:
#
#   * a stretch the client reads as YAML is one mark, whole, when any word in it could be such a key or
#     tag once YAML has read it — and since YAML spells words with escapes, a backslash in it counts.
#     Three such stretches: the header (whose first line after the opener the client always takes as
#     YAML, a `---` included), an HTML comment whose body opens with a `---` line (the client parses it
#     as a document of its own and merges it into the page's attributes), a fenced data block;
#   * any other line that names one of the tags, or starts an attribute `[share…` (the client takes a
#     `[name: value]` in the body as the page's own attribute), is a mark;
#   * on a page that names a template tag and a command or a key anywhere, every line that names
#     either is a mark (the client reads `[command: …]` from the body as it reads the header's);
#   * every line in which `uri:` stands — anywhere in a word: 2.12.1 writes its page pattern `uri:.+`
#     unanchored, though a name with `uri:` inside a word fired in the rig did not fetch, and the reader
#     does not lean on that — read as written, percent-decoded (a Markdown link's target is) and with
#     its character references decoded (a `data-ref`'s is), is a mark.
#
# The twin "holds" a mark as it holds code: the same bytes in any page of its own that crosses.

_OPENER = re.compile(rb"(?:\xef\xbb\xbf)?[ \t]*---[ \t]*\n")
_CLOSER = re.compile(rb"^[ \t]*(?:---|\.\.\.)[ \t]*$", re.M)
_COMMENT = re.compile(rb"<!--")
_COMMENT_END = re.compile(rb"-->")
_DATA_FENCE = re.compile(rb"^[ \t>]*(`{3,}|~{3,})[ \t]*(?:#|data\b)", re.M | re.I)
_SHARE = re.compile(rb"share", re.I)
_SHARE_ATTRIBUTE = re.compile(rb"\[[ \t]*share", re.I)
_LIBRARY = re.compile(rb"meta/library", re.I)
_REPOSITORY = re.compile(rb"meta/repository", re.I)
_TEMPLATE = re.compile(rb"meta/template", re.I)
_KEYS = re.compile(rb"command|key", re.I)
_URI = re.compile(rb"uri:", re.I)

SHARE, LIBRARY, REPOSITORY, TEMPLATE, URI, ESCAPE = (
    "a `share` header", "a `meta/library` tag", "a `meta/repository` tag",
    "a template with a `command` or a `key`", "a `uri:` link",
    "a header with a backslash, which YAML may read as any of these")
FETCH_KINDS = frozenset({SHARE, LIBRARY, REPOSITORY, TEMPLATE, URI, ESCAPE})


def _header_end(text: bytes, at: int) -> int:
    """Where a YAML header that opens with a `---` line at `at` ends, or -1 when none opens there. The
    client reads the line after the opener as YAML whatever it says — a `---` included — so the closing
    line is looked for after it; a header never closed is read to the end."""
    opened = _OPENER.match(text, at)
    if not opened:
        return -1
    first = text.find(b"\n", opened.end())
    if first < 0:
        return len(text)
    closed = _CLOSER.search(text, first + 1)
    return closed.end() if closed else len(text)


def _fence_end(text: bytes, opened) -> int:
    """Where a fenced block ends: the next line that is a fence of the same character, at least as long,
    whatever stands before it on the line; one never closed runs to the end."""
    fence = opened.group(1)
    closing = re.compile(rb"^[ \t>]*" + re.escape(fence[:1]) + b"{%d,}[ \t]*$" % len(fence), re.M)
    line_end = text.find(b"\n", opened.end())
    closed = closing.search(text, line_end + 1) if line_end >= 0 else None
    return closed.end() if closed else len(text)


def _yaml_blocks(text: bytes) -> list[tuple[int, int]]:
    """Every stretch the client reads as YAML for a page or an object: the header; an HTML comment whose
    body opens with a `---` line, which the client parses as a document of its own and merges into the
    page's attributes; a fenced data block (```#tag, ```data)."""
    blocks = []
    end = _header_end(text, 0)
    if end >= 0:
        blocks.append((0, end))
    for opened in _COMMENT.finditer(text):
        if _header_end(text, opened.end()) >= 0:
            closed = _COMMENT_END.search(text, opened.end())
            blocks.append((opened.start(), closed.end() if closed else len(text)))
    for opened in _DATA_FENCE.finditer(text):
        start = text.rfind(b"\n", 0, opened.start()) + 1
        blocks.append((start, _fence_end(text, opened)))
    return blocks


def _decodings(line: bytes) -> list[bytes]:
    """A line as written, and as the client may read a link in it: a Markdown link's target is
    percent-decoded before it is followed, and an HTML element's `data-ref` is read by the browser with
    its character references decoded."""
    unescaped = html.unescape(line.decode("utf-8", "replace")).encode("utf-8")
    unquoted = urllib.parse.unquote_to_bytes(line)
    return [line, unquoted, unescaped, urllib.parse.unquote_to_bytes(unescaped),
            html.unescape(unquoted.decode("utf-8", "replace")).encode("utf-8")]


def fetch_marks(data: bytes) -> dict[bytes, str]:
    """The fetch marks a page carries: each mark's bytes, and what kind it is in plain words."""
    found: dict[bytes, str] = {}
    for text in _readings(data):
        # a template tag and a command or a key anywhere in the page: every block and line that names
        # either is a mark, wherever the client may read the attribute from
        keyed = bool(_TEMPLATE.search(text)) and bool(_KEYS.search(text))
        armed: list[tuple[int, int]] = []
        for start, end in _yaml_blocks(text):
            block = text[start:end]
            kind = (SHARE if _SHARE.search(block) else
                    LIBRARY if _LIBRARY.search(block) else
                    REPOSITORY if _REPOSITORY.search(block) else
                    TEMPLATE if keyed and (_TEMPLATE.search(block) or _KEYS.search(block)) else
                    ESCAPE if b"\\" in block else "")
            if kind:
                found[block] = kind
                armed.append((start, end))
        at = 0
        for line in text.splitlines(keepends=True):
            start, at = at, at + len(line)
            if any(a <= start < b for a, b in armed):
                continue                       # a line of a block that is a mark already is part of it
            line = line.rstrip(b"\n")
            if _LIBRARY.search(line):
                found[line] = LIBRARY
            elif _REPOSITORY.search(line):
                found[line] = REPOSITORY
            elif _SHARE_ATTRIBUTE.search(line):
                found[line] = SHARE
            elif keyed and (_TEMPLATE.search(line) or _KEYS.search(line)):
                found[line] = TEMPLATE
            elif any(_URI.search(reading) for reading in _decodings(line)):
                found[line] = URI
    return found


def conflicted_name(path: str, oid: str, taken) -> str:
    """Where the other side's version of a file goes when both changed it and it cannot be
    merged: beside it, as `<name>.conflicted-<8 hex>.<ext>` — SilverBullet's own naming for the
    same thing. The hex is the other version's object id; a longer run of it is used when the
    name is already there, whatever it holds."""
    folder, _, name = path.rpartition("/")
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""
    for width in (8, 12, 20, 40):
        candidate = f"{stem}.conflicted-{oid[:width]}" + (f".{ext}" if ext else "")
        full = f"{folder}/{candidate}" if folder else candidate
        if not taken(full):
            return full
    raise ValueError(f"no free name beside {path}")
