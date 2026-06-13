"""Helpers for managing the web fetch allowlist via Matrix bot commands.

The allowlist is a plain text file (default: /data/web-allowlist.txt) that
the safe-curl wrapper reads to decide which hosts Claude is permitted to
fetch from. This module is used by the bot's !allow / !disallow / !allowlist
command handlers to validate and persist additions/removals.

All file writes use a temp-and-rename pattern so that safe-curl never reads
a half-written file (os.rename is atomic on POSIX same-filesystem).

Functions are pure-ish: they take a path argument and operate on it. No
global state. Tests pass a tmp_path fixture.
"""

from __future__ import annotations

import ipaddress
import os
import re
from urllib.parse import urlparse

# --- Constants ---

MAX_ENTRY_LENGTH = 253  # DNS hostname max
MAX_ENTRIES = 1000
MAX_FILE_BYTES = 1024 * 1024  # 1 MB

# Hostname regexes (post-lowercasing).
# Non-wildcard: standard DNS labels separated by dots, must contain at least one dot.
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")
# Wildcard: '*.' followed by a normal hostname.
_WILDCARD_RE = re.compile(r"^\*\.[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")

# Hosts and suffixes that are never allowed in the allowlist. (safe-curl's
# IP-resolution block is the real backstop — it refuses any name that
# resolves into the NetBird mesh / CGNAT range — but we also reject the
# obvious private-network suffixes here so they never reach the allowlist.)
_BLOCKED_EXACT = {"localhost"}
_BLOCKED_SUFFIXES = (".local", ".ts.net")


# --- Validation ---


def validate_entry(raw: str) -> tuple[str | None, str | None]:
    """Validate raw user input for !allow / !disallow.

    Returns (normalized_entry, error_message). Exactly one is None.

    On success, returns (normalized, None) where normalized is the cleaned
    hostname (lowercased, scheme/path stripped).
    On failure, returns (None, error_message) explaining why.
    """
    if raw is None:
        return None, "Usage: !allow <host>\n\nExamples:\n- !allow example.com\n- !allow *.wikipedia.org"

    raw = raw.strip()
    if not raw:
        return None, "Usage: !allow <host>\n\nExamples:\n- !allow example.com\n- !allow *.wikipedia.org"

    # Reject if it has whitespace inside (multiple args)
    if len(raw.split()) > 1:
        return None, "Too many arguments. Usage: !allow <host>"

    scheme_stripped = False
    path_stripped = False

    # Strip scheme if present
    if re.match(r"^https?://", raw, re.IGNORECASE):
        try:
            parsed = urlparse(raw)
        except ValueError:
            return None, f"Could not parse {raw!r} as a URL."
        host = parsed.hostname
        if not host:
            return None, "URL has no host component."
        if parsed.path and parsed.path != "/":
            path_stripped = True
        raw = host
        scheme_stripped = True

    # Lowercase
    entry = raw.lower()

    # Length cap
    if len(entry) > MAX_ENTRY_LENGTH:
        return None, f"Hostname too long ({len(entry)} > {MAX_ENTRY_LENGTH} chars)."

    # ASCII-only (homograph defense)
    try:
        entry.encode("ascii")
    except UnicodeEncodeError:
        return None, (
            "Hostname contains non-ASCII characters. "
            "Use ASCII or the punycode form (xn--...)."
        )

    # Bare wildcard
    if entry == "*" or entry == "*.":
        return None, "Bare wildcard '*' is not allowed."

    # Reject IP literals (must be a name)
    # Try the host part — strip wildcard prefix first
    ip_check_target = entry[2:] if entry.startswith("*.") else entry
    try:
        ipaddress.ip_address(ip_check_target)
        return None, "IP literals are not allowed. Use a hostname."
    except ValueError:
        pass  # not an IP, good

    # Reject leading/trailing dots
    if entry.startswith(".") or entry.endswith("."):
        return None, "Invalid hostname: leading or trailing dot."

    # Reject blocked exact hosts
    base = entry[2:] if entry.startswith("*.") else entry
    if base in _BLOCKED_EXACT:
        return None, f"{base} cannot be added to the allowlist."

    # Reject blocked private-network suffixes (.local, legacy tailnet .ts.net).
    for suffix in _BLOCKED_SUFFIXES:
        if base.endswith(suffix):
            return None, f"Hostnames ending in {suffix} cannot be added to the allowlist."

    # Regex check
    if entry.startswith("*."):
        if not _WILDCARD_RE.match(entry):
            return None, f"Invalid wildcard syntax: {entry!r}"
    else:
        if not _HOST_RE.match(entry):
            return None, f"Invalid hostname: {entry!r}"
        # Non-wildcard hostnames must contain at least one dot
        if "." not in entry:
            return None, "Hostname must contain a dot (e.g. example.com)."

    # Build a friendly suffix for the success message
    notes = []
    if scheme_stripped:
        notes.append("scheme")
    if path_stripped:
        notes.append("path")
    if notes:
        return entry, f"NOTE_STRIPPED:{'/'.join(notes)}"

    return entry, None


# --- File I/O ---


def _read_lines(path: str) -> list[str]:
    """Read non-comment, non-blank lines from the allowlist file.

    Returns [] if the file doesn't exist. Raises ValueError on file too large
    or non-UTF8.
    """
    if not os.path.exists(path):
        return []

    size = os.path.getsize(path)
    if size > MAX_FILE_BYTES:
        raise ValueError(
            f"Allowlist file is too large ({size} bytes > {MAX_FILE_BYTES})."
        )

    try:
        with open(path, encoding="utf-8") as f:
            raw = f.readlines()
    except UnicodeDecodeError as e:
        raise ValueError(f"Allowlist is not valid UTF-8: {e}")

    out = []
    for line in raw:
        cleaned = line.strip().lower()
        if not cleaned or cleaned.startswith("#"):
            continue
        out.append(cleaned)
    return out


def _write_atomic(path: str, lines: list[str]) -> None:
    """Write lines to `path` atomically via temp-and-rename.

    Caller is responsible for ensuring `lines` is the full desired contents.
    """
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.rename(tmp_path, path)


# --- Public operations ---


def add_to_allowlist(path: str, raw_entry: str) -> tuple[bool, str]:
    """Validate and add an entry to the allowlist file.

    Returns (success, message_for_user). On success, the message confirms
    the addition. On failure, the message explains why.
    """
    normalized, err = validate_entry(raw_entry)
    if normalized is None:
        return False, err or "Invalid entry."

    note = None
    if err and err.startswith("NOTE_STRIPPED:"):
        stripped_parts = err.split(":", 1)[1]
        if "scheme" in stripped_parts and "path" in stripped_parts:
            note = " (Dropped scheme/path — allowlist entries are hostnames only.)"
        elif "scheme" in stripped_parts:
            note = " (Dropped scheme — allowlist entries are hostnames only.)"
        elif "path" in stripped_parts:
            note = " (Dropped path — allowlist entries are hostnames only.)"

    try:
        existing = _read_lines(path)
    except ValueError as e:
        return False, str(e)

    if len(existing) >= MAX_ENTRIES:
        return False, f"Allowlist is full ({MAX_ENTRIES} entries). Remove some with !disallow first."

    if normalized in existing:
        return False, f"`{normalized}` is already in the allowlist."

    existing.append(normalized)
    existing.sort()

    try:
        _write_atomic(path, existing)
    except OSError as e:
        return False, f"Failed to write allowlist: {e}"

    wildcard_note = ""
    if normalized.startswith("*."):
        wildcard_note = (
            f"\n\nWildcard `{normalized}` matches any subdomain of "
            f"`{normalized[2:]}` but NOT `{normalized[2:]}` itself."
        )

    suffix = note or ""
    return True, (
        f"Added `{normalized}`.{suffix} Allowlist now has {len(existing)} entries."
        f"{wildcard_note}"
    )


def remove_from_allowlist(path: str, raw_entry: str) -> tuple[bool, str]:
    """Validate and remove an entry from the allowlist file.

    Returns (success, message_for_user).
    """
    normalized, err = validate_entry(raw_entry)
    if normalized is None:
        return False, err or "Invalid entry."

    try:
        existing = _read_lines(path)
    except ValueError as e:
        return False, str(e)

    if normalized not in existing:
        return False, f"`{normalized}` is not in the allowlist."

    existing = [e for e in existing if e != normalized]

    try:
        _write_atomic(path, existing)
    except OSError as e:
        return False, f"Failed to write allowlist: {e}"

    return True, (
        f"Removed `{normalized}`. Allowlist now has {len(existing)} entries.\n\n"
        "Note: any fetch currently in progress will complete. Check the vault "
        "for new files from this domain: `git log -- attachments/`"
    )


def format_allowlist(path: str) -> str:
    """Render the current allowlist for display in Matrix."""
    try:
        existing = _read_lines(path)
    except ValueError as e:
        return f"Error reading allowlist: {e}"

    if not existing:
        return "Web allowlist is **empty**. No domains are authorized for fetching.\n\nUse `!allow <host>` to add one."

    lines = [f"Web allowlist ({len(existing)} entries):"]
    for entry in sorted(existing):
        lines.append(f"- `{entry}`")
    return "\n".join(lines)
