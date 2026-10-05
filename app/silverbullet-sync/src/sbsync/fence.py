"""Is this seat off the internet? Asked before every pass, by trying.

The worker's seat is to reach the mesh and nothing else (ADR-0092 decision 8). What keeps it so
is not this module: it is a handful of rules in the pod's own network namespace, keyed on the
worker's uid, that a seat of the pod installs before the worker starts (fence.nix, compose.yaml).
But rules live in a namespace, and docker makes a pod's namespace anew whenever its sidecar is
restarted by itself; a worker restarted after that joins the new one, where nobody installed
anything (measured on msa2, 2026-10-05). The seat that installs them runs when the pod is brought
up and at no other time.

So the worker asks, at the one point every start and every pass goes through: does a public
address accept a connection from here? One that does means the fence is not there, and the worker
syncs nothing — it runs no git and reads no repository — until none does.

What this can and cannot say. An answer is proof: the seat reaches the internet. No answer is not
proof of a fence — an uplink that is down is as silent — so the rules themselves are read from
outside, in the namespace the worker is really in, by msa2's reporter (`rules_verdict` below is
its reader). The two together are the signal: this one refuses, that one sees.
"""
from __future__ import annotations

import ipaddress
import socket

ASK_TIMEOUT = 2.0


def parse(raw, where: str = "off_the_internet") -> list[tuple[str, int]]:
    """`["1.1.1.1:443", …]` as (address, port). An ADDRESS, never a name: the seat may have no
    resolver at all, and a name that does not resolve would read as silence."""
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ValueError(f"{where}: a list of address:port")
    found = []
    for item in raw:
        address, colon, port = item.rpartition(":")
        try:
            if not colon or not port.isdigit() or not 0 < int(port) < 65536:
                raise ValueError(item)
            public = ipaddress.IPv4Address(address).is_global
        except ValueError:
            raise ValueError(f"{where}: {item!r} is not an IPv4 address and a port") from None
        if not public:
            # a private or mesh address may answer a fenced seat, and would stop it for nothing
            raise ValueError(f"{where}: {address} is not a public address")
        found.append((address, int(port)))
    return found


def accepts(address: str, port: int, timeout: float = ASK_TIMEOUT) -> bool:
    try:
        socket.create_connection((address, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def answered(addresses: list[tuple[str, int]], ask=None) -> str | None:
    """The first of `addresses` that accepted a connection, as `address:port`; None when none
    did. Every one is asked: a seat that reaches one resolver's address and not another's is
    as open as one that reaches both."""
    ask = ask or accepts
    for address, port in addresses:
        if ask(address, port):
            return f"{address}:{port}"
    return None


# ---- the rules themselves, read from outside ---------------------------------------------------

def _rules(listing: str, chain: str) -> list[str]:
    return [line.strip() for line in listing.splitlines() if line.startswith(f"-A {chain} ")]


def rules_verdict(expected: dict, listing4: str, listing6: str) -> list[str]:
    """Are the fence's rules in the namespace these two listings were taken in? `expected` is
    fence.nix's `expected` file; a listing is all of `iptables -S` (`ip6tables -S`) there.

      fence-unread        a listing is empty: whoever took it could not look. Never read as "no
                          rules" — an empty listing has no policy line either, and a namespace
                          always has one.
      fence-not-hooked    the chain does not hang FIRST in OUTPUT for the worker's uid: it is not
                          there, or a rule above it gets to the worker's packets before it does
      fence-rules-differ  it hangs there and holds other rules than the ones written — a rule
                          more is a way out, a rule fewer may be one too
    """
    found = []
    for family, listing in (("v4", listing4), ("v6", listing6)):
        if "-P OUTPUT " not in listing:
            found.append("fence-unread")
            continue
        hook, *rules = expected[family]
        if _rules(listing, "OUTPUT")[:1] != [hook]:
            found.append("fence-not-hooked")
        elif _rules(listing, expected["chain"]) != rules:
            found.append("fence-rules-differ")
    return list(dict.fromkeys(found))
