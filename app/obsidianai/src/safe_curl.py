#!/usr/bin/env python3
"""safe-curl — URL-allowlist-gated curl wrapper.

Installed on the obsidianai worker's PATH as a store program (app.nix), so Claude can fetch
web content without arbitrary network access; the claude user can run it but never change
it. The agent calls it from its own Bash, so everything the caller hands over — arguments,
environment, the files in its home — is untrusted. This wrapper:

1. Takes exactly one URL and only the curl options in ALLOWED_OPTIONS; any other argument
   is refused before anything is fetched
2. Parses the URL: http(s) only, no whitespace or control characters, no userinfo (@),
   a plain ASCII host name
3. Resolves it via DNS and refuses if any address is not globally routable —
   private, loopback, link-local, the NetBird mesh, an IPv4 address written as IPv6
4. Checks the host against the allowlist at /data/web-allowlist.txt
5. Runs curl from its store path with a command line built here, never the caller's:
   -q                    (no .curlrc — the agent can write its own home)
   --globoff             (one URL is one fetch)
   --proto =http,https
   --noproxy '*'         (no proxy variable can route the fetch)
   --connect-to <pinned> (every connection goes to the checked address — no DNS race,
                          and no other host however curl reads the URL)
   --max-redirs 0        (closes the redirect-bypass attack)
   --max-filesize 25M    (resource exhaustion bound)
   --max-time 30         (slow-loris bound)
   --fail-with-body      (Claude sees server error bodies)
   and an empty environment.

The allowlist file is the only configurable surface, written by the bot via !allow. Its
path and the audit log's are fixed here: the caller's environment never moves them.

Exit codes:
    0   curl succeeded
    1-N curl-native errors
    77  DOMAIN_NOT_ALLOWED — host is not in the allowlist
    78  IP_BLOCKED — host resolved to a private/mesh/special IP
    79  MALFORMED_URL — URL could not be parsed safely
    80  ALLOWLIST_ERROR — could not load the allowlist (missing/corrupt/huge)
    81  ARGS_REFUSED — a second URL, or an option (or value) safe-curl does not pass on
"""

from __future__ import annotations

import datetime
import ipaddress
import os
import re
import socket
import subprocess
import sys
from collections.abc import Callable
from typing import NamedTuple
from urllib.parse import urlparse

# --- Constants ---

EXIT_DOMAIN_NOT_ALLOWED = 77
EXIT_IP_BLOCKED = 78
EXIT_MALFORMED_URL = 79
EXIT_ALLOWLIST_ERROR = 80
EXIT_ARGS_REFUSED = 81

ALLOWLIST_PATH = "/data/web-allowlist.txt"
AUDIT_LOG_PATH = "/data/web-fetches.log"
# app.nix replaces "curl" with curl's store path, so PATH cannot choose the program.
CURL = "curl"
MAX_ALLOWLIST_BYTES = 1024 * 1024  # 1 MB
MAX_ALLOWLIST_ENTRIES = 1000
MAX_FILESIZE_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_TIME_SECONDS = 30

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


# --- The options safe-curl passes on ---


def _text(value: str) -> str | None:
    # A line break in a header value would start a header of its own.
    return "control characters" if _CONTROL.search(value) else None


def _file(value: str) -> str | None:
    # Any path: the agent's Write tool reaches the same places (Daniel, 2026-09-17).
    return "no file name" if not value else _text(value)


# Request headers the agent may set, lower-case.
ALLOWED_HEADERS = frozenset({"accept"})


def _header(value: str) -> str | None:
    name, colon, rest = value.partition(":")
    if not colon or name.lower() not in ALLOWED_HEADERS:
        return "only these headers: " + ", ".join(sorted(ALLOWED_HEADERS))
    return _text(rest)


def _write_out(value: str) -> str | None:
    # %{variable} only: not a format read from @file, not %output{…} or %header{…}.
    if value.startswith("@") or re.search(r"%(?!\{)", value.replace("%%", "")):
        return "only %{variable} fields"
    return None


class Option(NamedTuple):
    short: str
    long: str
    # None for a flag; otherwise the check its value must pass — the reason it is
    # refused, or None when it is fine
    check: Callable[[str], str | None] | None = None
    metavar: str = ""


# Everything safe-curl passes on to curl (Daniel, 2026-09-17, [[obsidianai-safe-curl-one-url]]).
# Anything else is refused. To allow another option, add its row here and a test to
# tests/test_safe_curl.py. GET only: nothing here sends a body or changes the method.
ALLOWED_OPTIONS = (
    Option("-o", "--output", _file, "FILE"),
    Option("-D", "--dump-header", _file, "FILE"),
    Option("-s", "--silent"),
    Option("-S", "--show-error"),
    Option("-f", "--fail"),
    Option("-i", "--include"),
    Option("-A", "--user-agent", _text, "AGENT"),
    Option("-H", "--header", _header, "'NAME: value'"),
    Option("-w", "--write-out", _write_out, "'%{variable}…'"),
)
_BY_SHORT = {option.short[1]: option for option in ALLOWED_OPTIONS}
_BY_LONG = {option.long: option for option in ALLOWED_OPTIONS}


def usage() -> str:
    """What safe-curl accepts, for the refusal message (from the table, never restated)."""
    options = ", ".join(
        f"{o.short}/{o.long}" + (f" {o.metavar}" if o.metavar else "")
        for o in ALLOWED_OPTIONS
    )
    return (
        "safe-curl fetches exactly one http(s) URL with a GET request and accepts only: "
        f"{options}; header names: {', '.join(sorted(ALLOWED_HEADERS))}"
    )


class Refused(ValueError):
    """An argument safe-curl does not pass on; the message says which and why."""


def parse_args(args: list[str]) -> tuple[str | None, list[str]]:
    """Split the command line into its one URL and the curl options it may pass on.

    Returns (url, options), each option spelled long and each value its own argument, so
    curl reads exactly what was checked. Short flags may be bundled (-sS); a short option
    that takes a value comes last in its bundle, with the value as the next argument.
    Raises Refused for anything else.
    """
    url = None
    options: list[str] = []
    rest = iter(args)
    for arg in rest:
        if not arg.startswith("-"):
            if url is not None:
                raise Refused("more than one URL — make one call per URL")
            url = arg
            continue

        if arg.startswith("--"):
            name, eq, value = arg.partition("=")
            option = _BY_LONG.get(name)
            if option is None:
                raise Refused(f"{name} is not an allowed option")
            if option.check is None:
                if eq:
                    raise Refused(f"{name} takes no value")
                options.append(option.long)
                continue
            if not eq:
                value = next(rest, None)
        else:
            if arg == "-":
                raise Refused("'-' is not an allowed argument")
            name, option, value = arg, None, None
            letters = arg[1:]
            for i, letter in enumerate(letters):
                found = _BY_SHORT.get(letter)
                if found is None:
                    raise Refused(f"-{letter} is not an allowed option")
                if found.check is None:
                    options.append(found.long)
                elif i < len(letters) - 1:
                    raise Refused(f"-{letter} takes a value: give it as the next argument")
                else:
                    option, value = found, next(rest, None)
            if option is None:
                continue

        if value is None:
            raise Refused(f"{name} needs a value")
        why = option.check(value)
        if why:
            raise Refused(f"{name} {value!r}: {why}")
        options += [option.long, value]
    return url, options


# --- URL parsing ---

_HOST_RE = re.compile(r"^[a-z0-9._-]+$")


def parse_url(arg: str) -> tuple[str, int, str]:
    """Parse a URL string and return (host, port, scheme).

    Rejects non-http(s) schemes, whitespace and control characters (urlparse drops some
    that curl keeps), URLs with userinfo (@), URLs with empty hosts, and hosts that are
    not plain ASCII names (homograph defense; no %-escapes, backslashes or IP literals
    in brackets). Raises ValueError on any rejection.
    """
    if not arg:
        raise ValueError("empty URL")

    if re.search(r"[\x00-\x20\x7f]", arg):
        raise ValueError("URL contains whitespace or control characters")

    parsed = urlparse(arg)

    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"unsupported scheme: {parsed.scheme!r}")

    if "@" in parsed.netloc:
        raise ValueError("URL contains userinfo (@) — refused")

    host = parsed.hostname
    if not host:
        raise ValueError("URL has no host component")

    # Homograph defense: refuse non-ASCII hosts. Users wanting an IDN host
    # can pass the punycode form (xn--...) explicitly.
    try:
        host.encode("ascii")
    except UnicodeEncodeError:
        raise ValueError(
            f"host contains non-ASCII characters: {host!r} — "
            "use the punycode form (xn--...) if intended"
        )

    host = host.lower()
    if not _HOST_RE.match(host):
        raise ValueError(f"host is not a plain name: {host!r}")

    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80

    return host, port, parsed.scheme


# --- DNS resolution + IP validation ---

# Explicit extra blocked subnets, on top of "not globally routable":
#   100.64.0.0/10  — RFC 6598 Carrier-Grade NAT space. The NetBird mesh (CGNAT)
#                    lives in this range, so the estate's mesh hostnames resolve
#                    into it. CRITICAL: without this entry safe-curl would
#                    happily SSRF the agent's web research into estate services
#                    (matrix/gitlab/whisper/…) from inside the obsidianai pod.
_EXTRA_BLOCKED_NETS = (
    ipaddress.ip_network("100.64.0.0/10"),
)


def _ip_is_blocked(ip_str: str) -> bool:
    """Return True if the given IP address should be blocked outright.

    Blocks everything that is not globally routable — private, loopback, link-local,
    reserved, unspecified, shared — plus multicast and the CGNAT / NetBird-mesh
    100.64.0.0/10 range. Python judges an IPv4 address written as IPv6 (::ffff:a.b.c.d)
    by its IPv4 half for every predicate here, but the range below only matches its own
    version: for that spelling of a mesh address, `not is_global` is the block.
    """
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True  # If we can't parse it, fail closed

    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True

    for net in _EXTRA_BLOCKED_NETS:
        if ip.version == net.version and ip in net:
            return True

    return False


def resolve_and_validate_ips(host: str) -> list[str]:
    """Resolve `host` to all A/AAAA records and refuse if any are blocked.

    Returns the list of validated IP strings on success.
    Raises ValueError on rejection (host won't resolve, or any IP is blocked).
    """
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise ValueError(f"DNS resolution failed for {host!r}: {e}")

    ips = []
    for info in infos:
        # info = (family, type, proto, canonname, sockaddr)
        sockaddr = info[4]
        ip_str = sockaddr[0]
        if _ip_is_blocked(ip_str):
            raise ValueError(
                f"host {host!r} resolves to blocked address {ip_str}"
            )
        ips.append(ip_str)

    if not ips:
        raise ValueError(f"host {host!r} returned no addresses")

    # Dedupe while preserving order
    seen = set()
    unique = []
    for ip in ips:
        if ip not in seen:
            seen.add(ip)
            unique.append(ip)
    return unique


# --- Allowlist loading and matching ---


def load_allowlist(path: str) -> list[str]:
    """Load the allowlist file and return cleaned entries.

    Refuses if the file is missing, larger than 1 MB, or not valid UTF-8.
    Skips blank lines and lines starting with '#'. Lowercases entries.
    Caps the returned list at MAX_ALLOWLIST_ENTRIES.
    Raises FileNotFoundError or ValueError on error.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"allowlist not found at {path}")

    size = os.path.getsize(path)
    if size > MAX_ALLOWLIST_BYTES:
        raise ValueError(
            f"allowlist file is too large ({size} > {MAX_ALLOWLIST_BYTES} bytes)"
        )

    try:
        with open(path, encoding="utf-8") as f:
            raw_lines = f.readlines()
    except UnicodeDecodeError as e:
        raise ValueError(f"allowlist is not valid UTF-8: {e}")

    entries = []
    for line in raw_lines:
        cleaned = line.strip().lower()
        if not cleaned or cleaned.startswith("#"):
            continue
        entries.append(cleaned)
        if len(entries) >= MAX_ALLOWLIST_ENTRIES:
            break

    return entries


def match_allowlist(host: str, entries: list[str]) -> bool:
    """Return True if `host` matches any allowlist entry.

    Match strategy:
    - Exact host match (case-insensitive — entries are pre-lowercased)
    - Entries starting with '*.' are subdomain wildcards: '*.example.com'
      matches 'foo.example.com' and 'foo.bar.example.com', but NOT
      'example.com' itself.
    """
    host = host.lower()
    for entry in entries:
        if entry == host:
            return True
        if entry.startswith("*."):
            # Wildcard '*.example.com' matches 'foo.example.com' but NOT
            # 'example.com' itself, because 'example.com' does not end with
            # '.example.com'.
            suffix = entry[1:]  # ".example.com"
            if host.endswith(suffix):
                return True
    return False


# --- Audit logging ---


def _field(text: str) -> str:
    # A tab or line break inside a field would split the line or forge another one,
    # and the per-job log decides the reply's "Fetched" lines.
    return _CONTROL.sub(lambda m: f"%{ord(m.group()):02X}", text)


def audit_log(
    global_path: str,
    per_job_path: str | None,
    *,
    url: str,
    status: str,
    bytes_count: str,
    exit_code: int,
) -> None:
    """Append a tab-separated audit line to the global log and per-job log.

    Format: ISO8601 \t job_id \t method \t url \t status \t bytes \t exit_code
    method is always "GET": safe-curl passes on nothing that changes it.
    """
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    job_id = os.path.basename(per_job_path or "").removesuffix(".log") or "-"
    fields = (timestamp, job_id, "GET", url, status, bytes_count, str(exit_code))
    line = "\t".join(_field(f) for f in fields) + "\n"

    for target in (global_path, per_job_path):
        if not target:
            continue
        try:
            # Ensure parent dir exists for the per-job log path
            parent = os.path.dirname(target)
            if parent and not os.path.exists(parent):
                os.makedirs(parent, exist_ok=True)
            with open(target, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError as e:
            # Don't fail the fetch because of an audit log write error;
            # safe-curl's primary job is the security check, not logging.
            print(f"WARN: audit log write failed for {target}: {e}", file=sys.stderr)


# --- The curl command ---


def curl_command(url: str, port: int, address: str, options: list[str]) -> list[str]:
    """curl's whole command line, built from what was checked.

    -q must come first to keep curl from reading a config file. The safety options come
    after the caller's, where curl takes the last value.
    """
    target = f"[{address}]" if ":" in address else address
    return [
        CURL,
        "-q",
        *options,
        "--globoff",
        "--proto", "=http,https",
        "--noproxy", "*",
        "--connect-to", f"::{target}:{port}",
        "--max-redirs", "0",
        "--max-filesize", str(MAX_FILESIZE_BYTES),
        "--max-time", str(MAX_TIME_SECONDS),
        "--fail-with-body",
        "-sS",
        "--url", url,
    ]


# --- Main orchestration ---


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    per_job_log_path = os.environ.get("WEB_FETCH_LOG") or None

    def refuse(url: str, status: str, exit_code: int) -> int:
        audit_log(
            AUDIT_LOG_PATH, per_job_log_path,
            url=url, status=status, bytes_count="-", exit_code=exit_code,
        )
        return exit_code

    # 1. Split the arguments into the one URL and the options passed on
    try:
        url, options = parse_args(argv)
    except Refused as e:
        print(f"ARGS_REFUSED: {e}\n{usage()}", file=sys.stderr)
        first_url = next((a for a in argv if a.startswith(("http://", "https://"))), "-")
        return refuse(first_url, "args_refused", EXIT_ARGS_REFUSED)
    if url is None:
        print("safe-curl: no URL provided", file=sys.stderr)
        return EXIT_MALFORMED_URL

    # 2. Parse URL
    try:
        host, port, scheme = parse_url(url)
    except ValueError as e:
        print(f"MALFORMED_URL: {e}", file=sys.stderr)
        return refuse(url, "malformed", EXIT_MALFORMED_URL)

    # 3. Resolve and validate IPs (unconditional — IP denylist runs before allowlist)
    try:
        ips = resolve_and_validate_ips(host)
    except ValueError as e:
        print(f"IP_BLOCKED: {e}", file=sys.stderr)
        return refuse(url, "ip_blocked", EXIT_IP_BLOCKED)

    # 4. Load allowlist
    try:
        entries = load_allowlist(ALLOWLIST_PATH)
    except FileNotFoundError as e:
        print(f"ALLOWLIST_ERROR: {e}", file=sys.stderr)
        return refuse(url, "allowlist_missing", EXIT_ALLOWLIST_ERROR)
    except ValueError as e:
        print(f"ALLOWLIST_ERROR: {e}", file=sys.stderr)
        return refuse(url, "allowlist_error", EXIT_ALLOWLIST_ERROR)

    # 5. Check allowlist
    if not match_allowlist(host, entries):
        print(f"DOMAIN_NOT_ALLOWED: {host}", file=sys.stderr)
        return refuse(url, "domain_not_allowed", EXIT_DOMAIN_NOT_ALLOWED)

    # 6. Run curl — with none of the caller's environment (proxies, CURL_HOME, …)
    try:
        result = subprocess.run(
            curl_command(url, port, ips[0], options), capture_output=False, env={},
        )
    except FileNotFoundError:
        print("safe-curl: curl binary not found", file=sys.stderr)
        return 127

    status = "ok" if result.returncode == 0 else f"curl_rc={result.returncode}"
    audit_log(
        AUDIT_LOG_PATH, per_job_log_path,
        url=url, status=status, bytes_count="-",
        exit_code=result.returncode,
    )
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
