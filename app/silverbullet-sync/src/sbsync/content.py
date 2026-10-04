"""What a blob is: an LFS pointer, a page with conflict markers in it, text or not.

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
