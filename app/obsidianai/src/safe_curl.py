#!/usr/bin/env python3
"""safe-curl — URL-allowlist-gated curl wrapper.

Installed at /usr/local/bin/safe-curl in the obsidianai container so Claude
can fetch web content without arbitrary network access. This wrapper:

1. Parses the URL Claude is trying to fetch
2. Resolves it via DNS and refuses if any IP is private/loopback/mesh/etc.
3. Checks the host against the user-managed allowlist at /data/web-allowlist.txt
4. If allowed, execs curl with mandatory safety flags:
   --max-redirs 0       (closes the redirect-bypass attack)
   --max-filesize 25M   (resource exhaustion bound)
   --max-time 30        (slow-loris bound)
   --resolve <pinned>   (closes DNS TOCTOU race)
   --fail-with-body     (Claude sees server error bodies)

The unprivileged claude user can execute this script but cannot modify it
(owned by root inside the container). The allowlist file is the only
configurable surface, and that's writable only by the bot via !allow.

Exit codes:
    0   curl succeeded
    1-N curl-native errors
    77  DOMAIN_NOT_ALLOWED — host is not in the allowlist
    78  IP_BLOCKED — host resolved to a private/mesh/special IP
    79  MALFORMED_URL — URL could not be parsed safely
    80  ALLOWLIST_ERROR — could not load the allowlist (missing/corrupt/huge)
"""

from __future__ import annotations

import datetime
import ipaddress
import os
import socket
import subprocess
import sys
from urllib.parse import urlparse

# --- Constants ---

EXIT_DOMAIN_NOT_ALLOWED = 77
EXIT_IP_BLOCKED = 78
EXIT_MALFORMED_URL = 79
EXIT_ALLOWLIST_ERROR = 80

DEFAULT_ALLOWLIST_PATH = "/data/web-allowlist.txt"
DEFAULT_GLOBAL_LOG_PATH = "/data/web-fetches.log"
MAX_ALLOWLIST_BYTES = 1024 * 1024  # 1 MB
MAX_ALLOWLIST_ENTRIES = 1000
MAX_FILESIZE_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_TIME_SECONDS = 30


# --- URL parsing ---


def parse_url(arg: str) -> tuple[str, int, str]:
    """Parse a URL string and return (host, port, scheme).

    Rejects non-http(s) schemes, URLs with userinfo (@), URLs with empty hosts,
    and hosts containing non-ASCII characters (homograph defense).
    Raises ValueError on any rejection.
    """
    if not arg:
        raise ValueError("empty URL")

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

    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80

    return host, port, parsed.scheme


# --- DNS resolution + IP validation ---

# Explicit extra blocked subnets that Python's ipaddress module's `is_private`
# does NOT catch in all releases:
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

    Blocks: private, loopback, link-local, multicast, reserved, unspecified,
    plus the CGNAT / NetBird-mesh 100.64.0.0/10 range. Applies to both
    IPv4 and IPv6.
    """
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True  # If we can't parse it, fail closed

    if (
        ip.is_private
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
    method is hardcoded to "GET" for now (we don't yet support other methods).
    """
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    job_id = os.path.basename(per_job_path or "").removesuffix(".log") or "-"
    line = f"{timestamp}\t{job_id}\tGET\t{url}\t{status}\t{bytes_count}\t{exit_code}\n"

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


# --- URL extraction from argv ---


def _extract_url_from_args(args: list[str]) -> tuple[str | None, list[str]]:
    """Walk the curl-style argv and find the URL positional.

    Returns (url, args_with_url_removed). The URL is the last positional
    arg that does NOT begin with '-'. We only remove ONE positional (the URL)
    so the rest of the args still flow through to curl unchanged.
    """
    # Curl options that take a value (we need to skip past their value).
    # Note: -O / --remote-name is intentionally NOT in this set — it's a
    # flag-only option (writes to a file named after the URL basename) and
    # must NOT cause us to skip the next positional. -w / --write-out IS
    # included because it takes a format string as its value.
    OPTIONS_WITH_VALUE = {
        "-o", "-d", "-H", "-X", "-A", "-e", "-u", "-F", "-w",
        "--output", "--data", "--data-raw", "--data-binary", "--data-urlencode",
        "--header", "--request", "--user-agent", "--referer", "--user", "--form",
        "--cookie", "--cookie-jar", "--cacert", "--cert", "--key",
        "--connect-to", "--resolve", "--proxy", "--range", "--write-out",
    }

    # Find the last positional that doesn't look like a flag value
    url = None
    url_idx = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg.startswith("-"):
            # Skip past flag value if needed
            base = arg.split("=", 1)[0]
            if base in OPTIONS_WITH_VALUE and "=" not in arg and i + 1 < len(args):
                i += 2
                continue
            i += 1
            continue
        # Positional — could be the URL. Track the LAST one.
        url = arg
        url_idx = i
        i += 1

    if url_idx is None:
        return None, args

    new_args = args[:url_idx] + args[url_idx + 1 :]
    return url, new_args


# --- Main orchestration ---


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    allowlist_path = os.environ.get("WEB_ALLOWLIST_PATH", DEFAULT_ALLOWLIST_PATH)
    global_log_path = os.environ.get("WEB_AUDIT_LOG", DEFAULT_GLOBAL_LOG_PATH)
    per_job_log_path = os.environ.get("WEB_FETCH_LOG") or None

    # 1. Extract URL from args
    url, remaining_args = _extract_url_from_args(argv)
    if url is None:
        print("safe-curl: no URL provided", file=sys.stderr)
        return EXIT_MALFORMED_URL

    # 2. Parse URL
    try:
        host, port, scheme = parse_url(url)
    except ValueError as e:
        print(f"MALFORMED_URL: {e}", file=sys.stderr)
        audit_log(
            global_log_path, per_job_log_path,
            url=url, status="malformed", bytes_count="-",
            exit_code=EXIT_MALFORMED_URL,
        )
        return EXIT_MALFORMED_URL

    # 3. Resolve and validate IPs (unconditional — IP denylist runs before allowlist)
    try:
        ips = resolve_and_validate_ips(host)
    except ValueError as e:
        print(f"IP_BLOCKED: {e}", file=sys.stderr)
        audit_log(
            global_log_path, per_job_log_path,
            url=url, status="ip_blocked", bytes_count="-",
            exit_code=EXIT_IP_BLOCKED,
        )
        return EXIT_IP_BLOCKED

    # 4. Load allowlist
    try:
        entries = load_allowlist(allowlist_path)
    except FileNotFoundError as e:
        print(f"ALLOWLIST_ERROR: {e}", file=sys.stderr)
        audit_log(
            global_log_path, per_job_log_path,
            url=url, status="allowlist_missing", bytes_count="-",
            exit_code=EXIT_ALLOWLIST_ERROR,
        )
        return EXIT_ALLOWLIST_ERROR
    except ValueError as e:
        print(f"ALLOWLIST_ERROR: {e}", file=sys.stderr)
        audit_log(
            global_log_path, per_job_log_path,
            url=url, status="allowlist_error", bytes_count="-",
            exit_code=EXIT_ALLOWLIST_ERROR,
        )
        return EXIT_ALLOWLIST_ERROR

    # 5. Check allowlist
    if not match_allowlist(host, entries):
        print(f"DOMAIN_NOT_ALLOWED: {host}", file=sys.stderr)
        audit_log(
            global_log_path, per_job_log_path,
            url=url, status="domain_not_allowed", bytes_count="-",
            exit_code=EXIT_DOMAIN_NOT_ALLOWED,
        )
        return EXIT_DOMAIN_NOT_ALLOWED

    # 6. Build curl command and exec
    pinned_ip = ips[0]
    curl_cmd = [
        "curl",
        "--resolve", f"{host}:{port}:{pinned_ip}",
        "--max-redirs", "0",
        "--max-filesize", str(MAX_FILESIZE_BYTES),
        "--max-time", str(MAX_TIME_SECONDS),
        "--fail-with-body",
        "-sS",
    ] + remaining_args + [url]

    try:
        result = subprocess.run(curl_cmd, capture_output=False)
    except FileNotFoundError:
        print("safe-curl: curl binary not found", file=sys.stderr)
        return 127

    status = "ok" if result.returncode == 0 else f"curl_rc={result.returncode}"
    audit_log(
        global_log_path, per_job_log_path,
        url=url, status=status, bytes_count="-",
        exit_code=result.returncode,
    )
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
