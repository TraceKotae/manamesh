#!/usr/bin/env python3
"""lan-gear-doors — the doors watch on the network gear (LAN #21, ADR-0004 #7).

Run hourly by hosts/msa2/lan-gear-doors.nix. Since the LAN rework the gear's own doors answer the
admin port alone: the management LAN, the router's and the switch's own address on each network,
their IPv6 link-locals and the router's WAN side. Nothing on the gear says when one opens again
— a rule lost to a restored backup, a firmware update, a slip. So a box on each network looks at
those doors every 30 min (modules/gear-doors/probe.sh, "the look"), and this check reads every
look, looks itself at every address the router holds on its internet side, and holds what it read
against control/lan/doors.nix: every door closed but the ones that file names.

It pages Daniel on ntfy (`manamesh-alerts`), never through a Gatus row — the gear must gain no say
over updates (Daniel, the stranger check's rule):
  page (4)    a door that answers and doors.nix does not name
  note (3)    a door doors.nix names that no longer answers — the record wants bringing up to date
  quiet (2)   either of them back as doors.nix says
  note (3)    a lookout unread three checks in a row, and (2) when it reads again
The state takes only what ntfy took, so a message that did not go out is said again next check.

THE ROADS — each lookout's look as only that box offers it (lan-accept-check's, for a second
document):
  local:<path>     msa2's own look
  file:<path>      nas's, on the tank msa2 mounts — read by a killed child, never in-process
  url:<url>        kopia's, from its hubstats server
  pihealth:<path>  a Pi's, inside its pihealth facts as msa2's hoststats last fetched them
                   (`gear_doors`) — no second fetch, no second address list

A LOOK COUNTS ONLY WHEN ITS BOX REACHED THE ROUTER. A box that lost its link sees every door
closed; so the router's own address must answer ping for the IPv4 doors to be read, its
link-local for the IPv6 ones, and each WAN-side address for its own. A look older than STALE_S, from
another network than its lookout's, or without a key this check expects is unread — never closed.

WHAT IT CANNOT SEE, named: a door that opens and closes between two looks; a network no lookout
sits on (the admin port 22, the management LAN, the guest network 30, the router's sealed free
ports); a door of a kind no look asks (another port, another protocol).

Exit 0 whatever the gear or the lookouts do; a fault of its own — an unreadable doors file, a
state file it cannot parse, a bug — fails the unit, which msa2's health row shows like any failed
unit (the stranger check's shape).
"""

import argparse
import errno
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

STATE_SCHEMA = "lan-gear-doors/v1"
LOOK_SCHEMA = "gear-doors/v1"
# A box looks every 30 min, a Pi's look reaches msa2 through hoststats' fetch: a look older than
# this is two looks missed.
STALE_S = 4500
# A look stamped this far ahead of msa2's clock is not a time to judge freshness by.
AHEAD_S = 300
UNREAD_AFTER = 3
MAX_BODY = 1 << 20
PAGE_LINES = 12

# What every look holds — modules/gear-doors/probe.sh's keys. A key named here that a look lacks
# is unread for that look; a key a look adds is ignored.
BASE_KEYS = tuple(
    [f"mgmt-{a} {k}" for a in (1, 2, 3, 4) for k in ("ping", "tcp/22", "tcp/80", "tcp/443")]
    + ["mgmt-1 udp/161"]
    + [f"router {k}" for k in ("ping", "tcp/22", "tcp/53", "tcp/80", "tcp/443", "udp/161")]
    + [f"{w}-ll {k}" for w in ("router", "switch") for k in ("ping", "tcp/22", "tcp/80", "tcp/443")]
)
SWITCH_KEYS = ("switch ping", "switch tcp/22", "switch tcp/80", "switch tcp/443")
WAN_KEYS = ("wan ping", "wan tcp/22", "wan tcp/80", "wan tcp/443")
ALL_KEYS = frozenset(BASE_KEYS + SWITCH_KEYS + WAN_KEYS)
# Each family's control: the look's proof that its box reached the router at all.
CONTROLS = {"v4": "router ping", "v6": "router-ll ping", "wan": "wan ping"}
REACHED = frozenset(("open", "refused", "answer"))
CLOSED = frozenset(("filtered", "unreach", "none"))

# How a message names a door. The addresses are control/lan/README.md's.
WHO = {
    "mgmt-1": "the router at 192.168.0.1",
    "mgmt-2": "the controller at 192.168.0.2",
    "mgmt-3": "the switch at 192.168.0.3",
    "mgmt-4": "the access point at 192.168.0.4",
    "router": "the router's own address (.1)",
    "switch": "the switch's own address (.2)",
    "router-ll": "the router's IPv6 link-local",
    "switch-ll": "the switch's IPv6 link-local",
    "wan": "the router's WAN-side address",
}
WHAT = {
    "ping": "ping", "tcp/22": "SSH (tcp/22)", "tcp/53": "DNS over TCP (tcp/53)",
    "tcp/80": "HTTP (tcp/80)", "tcp/443": "HTTPS (tcp/443)", "udp/161": "SNMP (udp/161)",
}


class Unread(Exception):
    def __init__(self, why):
        super().__init__(why)
        self.why = why


def family(key):
    if key.startswith(("router-ll ", "switch-ll ")):
        return "v6"
    if key.startswith("wan "):
        return "wan"
    return "v4"


def is_wan(scope):
    return scope == "wan" or scope.startswith("wan:")


def door_text(key, scope=None):
    who, _, what = key.partition(" ")
    where = f" on {scope.partition(':')[2]}" if scope and scope.startswith("wan:") else ""
    return f"{WHO.get(who, who)}{where}, {WHAT.get(what, what)}"


def checks_text(n):
    return f"{n} check" if n == 1 else f"{n} checks"


def now_text(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%d %H:%MZ")


def stamp(text):
    """`collected_at` as the probe writes it (UTC, second precision) → epoch seconds."""
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- the declared doors

def load_doors(path):
    """control/lan/doors.nix as JSON, checked: a file this check cannot take is its own fault."""
    with open(path, encoding="utf-8") as fh:
        doors = json.load(fh)
    lookouts, legs, answers = doors.get("lookouts"), doors.get("switchLegs"), doors.get("answers")
    if not (isinstance(lookouts, dict) and lookouts
            and all(isinstance(n, str) and n.isdigit() and isinstance(b, str) and b
                    for n, b in lookouts.items())):
        raise ValueError(f"{path}: lookouts must map networks to boxes")
    if not (isinstance(legs, list) and all(n in lookouts for n in legs)):
        raise ValueError(f"{path}: switchLegs must name lookout networks")
    if not isinstance(answers, dict):
        raise ValueError(f"{path}: answers must be a map")
    for scope, named in answers.items():
        if scope not in ("*", "wan") and scope not in lookouts:
            raise ValueError(f"{path}: answers.{scope} is no lookout network, '*' or 'wan'")
        if not isinstance(named, dict):
            raise ValueError(f"{path}: answers.{scope} must map doors to reasons")
        for key, why in named.items():
            if key not in ALL_KEYS or key in CONTROLS.values():
                raise ValueError(f"{path}: answers.{scope}: {key!r} is no door a look asks")
            if not (isinstance(why, str) and why.strip()):
                raise ValueError(f"{path}: answers.{scope}.{key!r} says no why")
            if (scope == "wan") != (family(key) == "wan"):
                raise ValueError(f"{path}: answers.{scope}: {key!r} belongs to the other scope")
    return doors


def declared(doors, scope, key):
    named = doors["answers"]
    if is_wan(scope):
        return key in (named.get("wan") or {})
    return key in (named.get(scope) or {}) or key in (named.get("*") or {})


def expected_keys(doors, net):
    return BASE_KEYS + (SWITCH_KEYS if net in doors["switchLegs"] else ())


# ---------------------------------------------------------------- reading the looks

def run(argv, timeout):
    """(exit status, stdout); (None, "") when it could not run or ran out of time — the caller
    turns None into unread. A child that runs out of time is killed: a frozen NFS mount costs
    the look its timeout, no more."""
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def fetch(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read(MAX_BODY).decode("utf-8")


def parse(text):
    try:
        doc = json.loads(text)
    except ValueError:
        raise Unread("unparseable") from None
    if not isinstance(doc, dict):
        raise Unread("unparseable")
    return doc


def read_look(road, box, run=run, fetch=fetch):
    """One lookout's look by its road, or Unread."""
    kind, _, where = road.partition(":")
    if kind == "local":
        try:
            with open(where, encoding="utf-8") as fh:
                return parse(fh.read(MAX_BODY))
        except FileNotFoundError:
            raise Unread("no look yet") from None
        except OSError:
            raise Unread("look unreadable") from None
    if kind == "file":
        rc, out = run(["cat", where], 2)
        if rc is None:
            raise Unread("the tank's file hung")
        if rc != 0:
            raise Unread("no look on the tank")
        return parse(out)
    if kind == "url":
        try:
            return parse(fetch(where))
        except Unread:
            raise
        except Exception:  # noqa: BLE001 — any way a fetch fails is a fetch that failed
            raise Unread("fetch failed") from None
    if kind == "pihealth":
        try:
            with open(where, encoding="utf-8") as fh:
                cache = json.load(fh)
        except (OSError, ValueError):
            raise Unread("hoststats' Pi cache unreadable") from None
        entry = cache.get(box) if isinstance(cache, dict) else None
        data = entry.get("data") if isinstance(entry, dict) else None
        if not isinstance(data, dict):
            raise Unread("never fetched")
        look = data.get("gear_doors")
        if not isinstance(look, dict):
            raise Unread("its facts carry no look")
        return look
    raise ValueError(f"unknown road {road!r}")


def check_look(doc, net, now):
    """The look's results if it is this network's and fresh, else Unread."""
    if doc.get("schema") != LOOK_SCHEMA:
        raise Unread(f"not a {LOOK_SCHEMA} look")
    at = stamp(doc.get("collected_at"))
    if at is None:
        raise Unread("no collected_at")
    if at - now > AHEAD_S:
        raise Unread(f"clock {int((at - now) / 60)}m ahead")
    if now - at > STALE_S:
        raise Unread(f"stale, {int((now - at) / 60)}m old")
    if doc.get("net") != net:
        where = f"from {doc['net']}" if doc.get("net") else "from no network"
        why = f" ({doc['error']})" if doc.get("error") else ""
        raise Unread(f"looked {where}{why}")
    results = doc.get("results")
    if not isinstance(results, dict):
        raise Unread("no results")
    return results


# ---------------------------------------------------------------- msa2's own look at the WAN

def load_env_file(path):
    """omada-stats' env file, parsed as omada-stats parses it — never sourced: the passphrase
    holds shell metacharacters."""
    env = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    return env


def snmp_walk(host, user, auth_pass, oid):
    """One numeric walk of the router's SNMP. The passphrase rides snmpwalk's argv, as
    omada-stats' does (its reasoning: hosts/msa2/omada-stats/omada_stats.py, _snmp_get); so no
    error here ever carries the command."""
    if not shutil.which("snmpwalk"):
        raise Unread("snmpwalk not on PATH")
    cmd = ["snmpwalk", "-v3", "-l", "authNoPriv", "-u", user, "-a", "MD5", "-A", auth_pass,
           "-t", "3", "-r", "1", "-On", host, oid]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise Unread("the router's SNMP timed out") from None  # argv carries the passphrase
    if out.returncode != 0:
        raise Unread(f"the router's SNMP failed: {(out.stderr or out.stdout).strip()[:120]}")
    return out.stdout


def snmp_addresses(host, user, auth_pass, walk=snmp_walk):
    """[(address, interface name)] for every IPv4 address the router's IP-MIB lists, the name its
    IF-MIB ifDescr's last path component (omada-stats' identity rule: firmware 1.2.1 writes
    `default/pe-wan1_poe`), or `if<N>` when the table has no name for it."""
    index = dict(re.findall(r"\.1\.3\.6\.1\.2\.1\.4\.20\.1\.2\.(\d+\.\d+\.\d+\.\d+) = INTEGER: (\d+)",
                            walk(host, user, auth_pass, ".1.3.6.1.2.1.4.20.1.2")))
    names = {int(i): n.strip().strip('"').rpartition("/")[2] for i, n in re.findall(
        r"\.1\.3\.6\.1\.2\.1\.2\.2\.1\.2\.(\d+) = STRING: (.*)", walk(host, user, auth_pass, ".1.3.6.1.2.1.2.2.1.2"))}
    return [(a, names.get(int(i)) or f"if{i}") for a, i in sorted(index.items())]


def wan_addresses(rows):
    """{interface: address} for every global address the router holds — its internet side: the
    PPPoE address on pe-wan1_poe and the DSL VLAN's own on inf.7 (both read 2026-10-23). None
    is no look at all."""
    found = {}
    for addr, name in rows:
        try:
            if ipaddress.ip_address(addr).is_global:
                found[name] = addr
        except ValueError:
            continue  # not an address: the walk's text, never the router's
    if not found:
        raise Unread("no global address in the router's table")
    return found


def tcp_look(addr, port, timeout=3.0):
    try:
        with socket.create_connection((addr, port), timeout=timeout):
            return "open"
    except ConnectionRefusedError:
        return "refused"
    except (socket.timeout, TimeoutError):
        return "filtered"
    except OSError as exc:
        if exc.errno in (errno.EHOSTUNREACH, errno.ENETUNREACH):
            return "unreach"
        return f"error:{errno.errorcode.get(exc.errno, exc.errno)}"


def ping_look(addr):
    rc, _ = run(["ping", "-n", "-c1", "-W2", addr], 10)
    return {0: "answer", 1: "none"}.get(rc, f"error:ping-rc{rc}")


def look_at_wan(env, addresses=snmp_addresses, tcp=tcp_look, ping=ping_look):
    """msa2's look at each address the router holds on its internet side, learned from the
    router at each check — never from an echo service (Daniel, 2026-10-22): {interface: results}.
    An address is said nowhere; its interface names it."""
    missing = [k for k in ("OMADA_SNMP_HOST", "OMADA_SNMP_USER", "OMADA_SNMP_AUTH_PASS") if not env.get(k)]
    if missing:
        raise Unread(f"no {', '.join(missing)} in the env file")
    looks = {}
    for name, addr in sorted(wan_addresses(addresses(
            env["OMADA_SNMP_HOST"], env["OMADA_SNMP_USER"], env["OMADA_SNMP_AUTH_PASS"])).items()):
        results = {"wan ping": ping(addr)}
        for key in WAN_KEYS[1:]:
            results[key] = tcp(addr, int(key.rpartition("/")[2]))
        looks[name] = results
    return looks


# ---------------------------------------------------------------- holding the looks to the record

def judge(doors, results, scope):
    """(observations, unread keys, why) for one look: each read door → (its deviation from the
    record — "open" (answers, not named), "shut" (named, does not answer) or None — and whether it
    answered)."""
    keys = WAN_KEYS if is_wan(scope) else expected_keys(doors, scope)
    fams = {family(k) for k in keys}
    blind = {f for f in fams if results.get(CONTROLS[f]) != "answer"}
    seen, unread = {}, []
    for key in keys:
        if key in CONTROLS.values():
            continue
        value = results.get(key)
        # A value that is no verdict — absent, an error, or not even a string — is the look's fault:
        # unread, never closed, and never this check's crash.
        if family(key) in blind or not isinstance(value, str) or value not in REACHED | CLOSED:
            unread.append(key)
            continue
        reached, named = value in REACHED, declared(doors, scope, key)
        seen[key] = ("open" if reached and not named else ("shut" if named and not reached else None), reached)
    why = [f"{CONTROLS[f]} {results.get(CONTROLS[f], 'missing')}" for f in sorted(blind)]
    odd = [k for k in unread if family(k) not in blind]
    if odd:
        why.append(f"{len(odd)} doors unread ({', '.join(f'{k}={results.get(k)}' for k in odd[:3])})")
    return seen, unread, "; ".join(why)


def where_text(scope, doors):
    return "msa2" if is_wan(scope) else f"{scope} ({doors['lookouts'][scope]})"


def message(kind, items, doors):
    """(title, body) for one kind of finding: items are (scope, key, why) for a page or a shut — why
    is doors.nix's reason — and (scope, key, (the old deviation, whether it answers now)) for a back.
    One line per door and what it says, naming every network it was seen from."""
    groups = {}
    for scope, key, extra in items:
        # a LAN door's line names every network it was seen from; each WAN-side address is its own
        door = door_text(key, scope if is_wan(scope) else None)
        groups.setdefault((door, extra if kind == "back" else None), []).append((scope, extra))
    lines = []
    for (door, was), found in sorted(groups.items(), key=lambda g: (g[0][0], str(g[0][1]))):
        frm = ", ".join(where_text(s, doors) for s, _ in sorted(found, key=lambda f: (is_wan(f[0]), f[0])))
        if kind == "page":
            lines.append(f"{door} answers from {frm}")
        elif kind == "shut":
            lines.append(f"{door} no longer answers from {frm} — doors.nix says it does: {found[0][1]}")
        else:
            old, reached = was
            if old == "open":
                how = "answers, and doors.nix names it now" if reached else "is closed again"
            else:
                how = "answers again" if reached else "is closed, and doors.nix no longer names it"
            lines.append(f"{door} {how} from {frm}")
    more = len(lines) - PAGE_LINES
    lines = lines[:PAGE_LINES] + ([f"... and {more} more: journalctl -u lan-gear-doors on msa2"] if more > 0 else [])
    n = len(groups)
    if kind == "page":
        title = "Network gear: a door answers" if n == 1 else f"Network gear: {n} doors answer"
        lines.append("Nothing in control/lan/doors.nix (manamesh) says they may." if n > 1
                     else "Nothing in control/lan/doors.nix (manamesh) says it may.")
    elif kind == "shut":
        title = ("Network gear: a door the record keeps open is closed" if n == 1
                 else f"Network gear: {n} doors the record keeps open are closed")
        lines.append("Bring control/lan/doors.nix up to date, or find what closed it.")
    else:
        title = "Network gear: as recorded again"
    return title, "\n".join(lines)


def ntfy_publish(url, title, body, priority, tags):
    """POST one message; None once ntfy took it, else why not. Never raises."""
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers={
        "X-Title": title, "X-Priority": str(priority), "X-Tags": tags})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        return None
    except Exception as exc:  # noqa: BLE001 — every miss is reported, none is fatal
        return f"{type(exc).__name__}: {exc}"[:200]


def load_state(path):
    """Absent is a first check. Present but unreadable is this check's fault and raises: it holds
    what was already said, and a guess would page everything again, or nothing."""
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except FileNotFoundError:
        return {}
    if not isinstance(state, dict) or state.get("schema") != STATE_SCHEMA:
        raise ValueError(f"{path}: not a {STATE_SCHEMA} state file")
    return state


def save_state(path, state, now):
    state["schema"] = STATE_SCHEMA
    state["last_check"] = now_text(now)
    tmp = f"{path}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh, indent=1, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def check(doors, roads, state, now, send, wan=None, read=read_look, unread_after=UNREAD_AFTER):
    """One check: read every look (and the WAN's, `wan` a callable or None), hold it to the record,
    say what changed. Mutates and returns `state`; prints one line per finding and a verdict."""
    looks = {}  # scope -> results, or Unread
    for net, box in sorted(doors["lookouts"].items()):
        try:
            looks[net] = check_look(read(roads[box], box), net, now)
        except Unread as exc:
            looks[net] = exc
    if wan is not None:
        try:
            looks.update({f"wan:{name}": results for name, results in wan().items()})
        except Unread as exc:
            looks["wan"] = exc

    seen_doors = state.setdefault("doors", {})
    unread_state = state.setdefault("unread", {})
    # A finding of a lookout or a door the record no longer watches has nothing left to say.
    # The WAN's findings stand while the WAN as a whole is unread, as a lookout's do while it is.
    watched = {f"{scope}|{key}" for scope in looks
               for key in (WAN_KEYS if is_wan(scope) else expected_keys(doors, scope))}
    if isinstance(looks.get("wan"), Unread):
        watched |= {sk for sk in seen_doors if sk.startswith("wan:")}
    for sk in sorted(set(seen_doors) - watched):
        print(f"lan-gear-doors: forgotten: {sk} — no longer watched")
        del seen_doors[sk]

    new_open, new_shut, back, blind_now = [], [], [], {}
    for scope, look in sorted(looks.items()):
        name = ("WAN" if scope == "wan" else f"WAN {scope[4:]}") if is_wan(scope) else doors["lookouts"][scope]
        if isinstance(look, Unread):
            blind_now[name] = (scope, look.why)
            continue
        seen, unread_keys, why = judge(doors, look, scope)
        if unread_keys:
            blind_now[name] = (scope, why)
        for key, (deviation, reached) in seen.items():
            sk = f"{scope}|{key}"
            prev = seen_doors.get(sk)
            if deviation is None:
                if prev and prev.get("said"):
                    back.append((scope, key, (prev["deviation"], reached)))
                elif prev:
                    del seen_doors[sk]  # found and never said: nothing to take back
                continue
            if prev and prev.get("deviation") == deviation:
                if prev.get("said"):
                    continue  # said before, and still so
                since = prev.get("since")
            else:
                since = now_text(now)  # new, or flipped: the message says what is true now
            seen_doors[sk] = {"deviation": deviation, "said": False, "since": since}
            reason = (doors["answers"].get(scope) or {}).get(key) or (doors["answers"].get("*") or {}).get(key)
            (new_open if deviation == "open" else new_shut).append((scope, key, reason))

    said, missed = [], []

    def say(title, body, priority, tags, label, on_sent):
        err = send(title, body, priority, tags)
        if err is None:
            on_sent()
            said.append(label)
        else:
            missed.append(f"{label} NOT sent ({err})")

    for kind, items, priority, tags in (("page", new_open, 4, "warning"),
                                        ("shut", new_shut, 3, "memo"),
                                        ("back", back, 2, "white_check_mark")):
        if not items:
            continue
        for scope, key, _ in items:
            print(f"lan-gear-doors: {kind}: {door_text(key, scope if is_wan(scope) else None)} from {where_text(scope, doors)}")

        def mark(items=items, kind=kind):
            for scope, key, _ in items:
                if kind == "back":
                    del seen_doors[f"{scope}|{key}"]
                else:
                    seen_doors[f"{scope}|{key}"]["said"] = True
        say(*message(kind, items, doors), priority, tags, f"{kind} {len(items)}", mark)

    # Lookouts: unread counted per lookout, said once after `unread_after` checks in a row.
    to_note = []
    for name, (scope, why) in sorted(blind_now.items()):
        u = unread_state.setdefault(name, {})
        u["checks"] = int(u.get("checks") or 0) + 1
        u.setdefault("since", now_text(now))
        u["why"] = why
        print(f"lan-gear-doors: unread: {name} ({scope}) — {why}, check {u['checks']} in a row")
        if u["checks"] >= unread_after and not u.get("noted"):
            to_note.append((name, scope, u))
    if to_note:
        body = "\n".join(f"{name} ({scope}): {u['why']}, {checks_text(u['checks'])} since {u['since']}"
                         for name, scope, u in to_note)
        body += "\nWhile a lookout is unread its doors are not looked at; what it saw last stands."

        def noted():
            for _, _, u in to_note:
                u["noted"] = True
        title = (f"Doors watch cannot look from {to_note[0][0]}" if len(to_note) == 1
                 else f"Doors watch cannot look from {len(to_note)} places")
        say(title, body, 3, "warning", f"unread note {len(to_note)}", noted)
    quiet_unread = []
    for name in sorted(n for n in list(unread_state) if n not in blind_now):
        if unread_state[name].get("noted"):
            quiet_unread.append((name, unread_state[name]))
        else:
            del unread_state[name]
    if quiet_unread:
        body = "\n".join(f"{name}: unread from {u.get('since')} to {now_text(now)} "
                         f"({checks_text(u.get('checks'))})" for name, u in quiet_unread)

        def cleared():
            for name, _ in quiet_unread:
                del unread_state[name]
        say(f"Doors watch looks from {quiet_unread[0][0]} again" if len(quiet_unread) == 1
            else "Doors watch looks again", body, 2, "white_check_mark",
            f"looks again {len(quiet_unread)}", cleared)

    read_n = sum(1 for look in looks.values() if not isinstance(look, Unread))
    standing = sorted(k for k, e in seen_doors.items() if e.get("said") and e.get("deviation") == "open")
    parts = said + missed
    if standing:
        parts.append(f"{len(standing)} paged and still open: {', '.join(standing[:6])}")
    print(f"lan-gear-doors: read {read_n} of {len(looks)} looks; "
          + ("; ".join(parts) if parts else "every door as control/lan/doors.nix says"))
    return state


def parse_box(text):
    box, sep, road = text.partition("=")
    kind = road.partition(":")[0]
    if not sep or not box or kind not in ("local", "file", "url", "pihealth") or ":" not in road:
        raise argparse.ArgumentTypeError(f"a box is NAME=local|file|url|pihealth:WHERE, got {text!r}")
    return box, road


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doors", required=True, metavar="PATH", help="control/lan/doors.nix, rendered as JSON")
    ap.add_argument("--box", action="append", type=parse_box, default=[], metavar="NAME=ROAD",
                    help="once per lookout: local:PATH, file:PATH, url:URL or pihealth:PATH")
    ap.add_argument("--env-file", metavar="PATH",
                    help="omada-stats' env file — the router's SNMP, for its WAN-side addresses")
    ap.add_argument("--no-wan", action="store_true", help="skip the look at the WAN (a drill)")
    ap.add_argument("--state", required=True, metavar="PATH", help=f"what earlier checks said ({STATE_SCHEMA})")
    ap.add_argument("--ntfy", required=True, metavar="URL", help="the ntfy topic to page")
    ap.add_argument("--unread-after", type=int, default=UNREAD_AFTER, metavar="N",
                    help="checks in a row a lookout may be unread before it is said (default %(default)s)")
    args = ap.parse_args(argv)

    doors = load_doors(args.doors)
    roads = dict(args.box)
    missing = sorted(set(doors["lookouts"].values()) - set(roads))
    if missing:
        ap.error(f"no --box for {', '.join(missing)}")
    wan = None
    if not args.no_wan:
        if not args.env_file:
            ap.error("--env-file is needed for the WAN look (or --no-wan)")
        env = load_env_file(args.env_file)
        wan = lambda: look_at_wan(env)  # noqa: E731
    state = load_state(args.state)
    now = time.time()
    check(doors, roads, state, now,
          lambda title, body, priority, tags: ntfy_publish(args.ntfy, title, body, priority, tags),
          wan=wan, unread_after=args.unread_after)
    save_state(args.state, state, now)
    return 0


if __name__ == "__main__":
    sys.exit(main())
