"""Before the first request: does the pod already have a way of its own to the hosts it asks?

The worker starts in the same second as the sidecar that makes its pod's mesh interface, and its
first pass used to ask GitLab before that interface existed. The request left by the pod's default
route, where msa2 drops it (ADR-0068 amendment #4), and the worker sat out its own connection
attempt before the retry carried the pass: a minute and a half on one start, nearly four minutes
on two others (README, "Reach").

So the loop waits here before its first pass, and what it waits for is asked of the kernel, never
read off an interface's name: for each host the settings name, which address would a request to
it be sent FROM? Connecting a UDP socket is a route lookup and sends nothing. As long as the
answer is the address the default route gives — the pod's street — the pod's own interface is not
there and nothing is dialled. Once every host has a source of its own, each is asked to accept
one connection, through that interface: an agent that has its interface and not yet its peers
refuses the first request at once, and a first pass that met it would be a failed one.

Two ways out of the wait, and only one of them is a wait that ends by itself:

  * no route of its own (a name that does not resolve, no route at all, the default route's) —
    waited for as long as it takes. Dialling would send the request the way msa2 drops it. The
    loop's status says since when, and `verdict` names it after twenty minutes;
  * a route of its own and a host that does not accept — waited for ANSWER_WAIT and no longer.
    GitLab is away for a quarter of an hour at every press and ntfy may be down for a day: the
    passes and the stream have their own retries and their own red, and the hourly look syncs
    without the stream.
"""
from __future__ import annotations

import socket
import threading
import time
import urllib.parse
from dataclasses import dataclass

# TEST-NET-1 (RFC 5737): an address no interface of a pod is on and no route but the default one
# leads to, so the source the kernel picks for it is the default route's.
ELSEWHERE = "192.0.2.1"
TICK, SLOW_TICK, QUICK_FOR = 0.25, 2.0, 10.0    # four looks a second for ten seconds, then one in two
ANSWER_TIMEOUT = 3.0
ANSWER_WAIT = 30.0


def targets(config) -> list[tuple[str, int]]:
    """Every https host the settings name — the vaults' repos and the stream — once each. A repo
    on a path of this machine (the suite's, a rig's) is no host and is waited for by nobody."""
    urls = [side.url for vault in config.vaults for side in (vault.source, vault.twin)]
    if config.poke_url:
        urls.append(config.poke_url)
    found: list[tuple[str, int]] = []
    for url in urls:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme == "https" and parts.hostname:
            target = (parts.hostname, parts.port or 443)
            if target not in found:
                found.append(target)
    return found


def resolve(host: str, port: int) -> str | None:
    """The host's IPv4 address — the mesh is IPv4 — or None while its name does not resolve."""
    try:
        return socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    except (OSError, IndexError):
        return None


def source_for(address: str, port: int = 443) -> str | None:
    """The address the kernel would send from to reach `address`, or None when it has no route
    there at all. A route lookup: connecting a UDP socket sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as lookup:
        try:
            lookup.connect((address, port))
            return lookup.getsockname()[0]
        except OSError:
            return None


def answers(address: str, port: int, timeout: float = ANSWER_TIMEOUT) -> bool:
    """Does the host accept a connection? The one request this module sends."""
    try:
        socket.create_connection((address, port), timeout=timeout).close()
        return True
    except OSError:
        return False


@dataclass
class Look:
    own: bool        # every host is reached by a route of the pod's own
    answered: bool   # and every one accepted a connection
    why: str         # what is missing: `<kind>:<host>`, or "" when nothing is


def look(hosts: list[tuple[str, int]], resolve=resolve, source_for=source_for,
         answers=answers) -> Look:
    """One look. Nothing is dialled until EVERY host has a route of its own: a host that still
    goes by the default route is not asked, and neither is any host beside it."""
    street = source_for(ELSEWHERE)
    own = []
    for host, port in hosts:
        address = resolve(host, port)
        if address is None:
            return Look(False, False, f"unresolved:{host}")
        source = source_for(address, port)
        if source is None:
            return Look(False, False, f"no-route:{host}")
        if source == street:
            return Look(False, False, f"default-route:{host}")
        own.append((host, address, port))
    for host, address, port in own:
        if not answers(address, port):
            return Look(True, False, f"no-answer:{host}")
    return Look(True, True, "")


def wait(hosts: list[tuple[str, int]], stop: threading.Event, on_look=lambda seen, waited: None,
         look_once=None, clock=time.monotonic) -> tuple[bool, float, str]:
    """Wait until every host can be asked through the pod's own interface. Returns (go on, the
    seconds waited, what was still missing): go on is False only when `stop` ended the wait.
    `on_look(seen, waited)` is called after every look that did not end it — the loop stamps its
    status there, so a wait is never a loop that stopped moving."""
    look_once = look_once or look
    began = clock()
    own_since = None
    while True:
        seen = look_once(hosts)
        now = clock()
        if seen.answered:
            return True, now - began, ""
        if seen.own:
            own_since = now if own_since is None else own_since
            if now - own_since >= ANSWER_WAIT:
                return True, now - began, seen.why
        else:
            own_since = None                    # the interface went again: the bound starts anew
        on_look(seen, now - began)
        if stop.wait(TICK if now - began < QUICK_FOR else SLOW_TICK):
            return False, clock() - began, seen.why
