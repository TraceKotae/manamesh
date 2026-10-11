"""What a blob is: an LFS pointer, a page with conflict markers in it, text or not — and what in
it SilverBullet would run as code.

The worker never checks a file out, so it never runs a filter and never sees a file "as LFS": it
sees the blob git stores. For a file routed through Git LFS that blob is a pointer — three short
lines — and a pointer is merged as what it stands for, a binary file, never as the text it is.
"""
from __future__ import annotations

import re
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


def code_marks(data: bytes) -> dict[bytes, str]:
    """The code a page carries: each mark's bytes, and what kind it is in plain words."""
    found: dict[bytes, str] = {}
    for text in {data.replace(b"\r", b""), data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")}:
        found.update(_fenced(text))
        found.update(_inline(text))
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
