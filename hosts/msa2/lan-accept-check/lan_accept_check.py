#!/usr/bin/env python3
"""lan-accept-check — the look behind the `hosts_lan-accept` Gatus row (ADR-0068 #9, #10).

Run by hosts/msa2/lan-accept-reporter.nix every ~5 min. Every estate box takes the mesh's port
and nothing else from the LAN (ADR-0068 #6, #7): eight copies of one posture, five of them in
repos this one cannot gate, and from 2026-10 the shared Wi-Fi of [[lan-topology-rework]] rests
on them. So each look reads every box's LIVE filter table, both families, and judges it with
the walk the gate runs over the flake hosts' rendered firewalls (modules/base/lan_accept.py):
the rule lives there once, and no box keeps a copy of it.

THE ROADS — each box's table as only that box can read it, every producer writing
`collected_at` and null for a table it could not read:
  local            msa2 itself: `iptables -S` and `ip6tables -S`, here
  file:<path>      nas: /tank/.hubstats/nas-filter.json over the NFS mount — read by a killed
                   child, never in-process: a frozen hard mount must not hang the look
  url:<url>        kopia (its hubstats server, :8731) and nixci (its lan-facts server, :8733)
  pihealth:<path>  the four Pis: filter_v4/filter_v6 in their pihealth facts, as msa2's
                   hoststats last fetched them — no second fetch, no second address list

THREE ANSWERS PER BOX, never two (CLAUDE.md: a probe that could not look reports unread,
never fine):
  read, clean   the newest table, younger than STALE_S, walks clean
  a door        the newest table read has an accept beyond the chosen list — red at once, and
                red until a newer table walks clean, however long the box is dark after it
  unread        no table younger than STALE_S: nothing pushed while that has lasted under
                DEFER_S, red by name after — except a box dark BY DESIGN (`--dark`: wallpi, off
                most nights; Daniel 2026-08-25, "'wallpi is offline' should never become a
                red", and 2026-10-14 for this row), whose unread is never red: its last read
                stands
THE ROW is red when any box is, held (nothing pushed) when any box is held, green otherwise.
The row's heartbeat (control/watchpi/gatus/config.yaml) is the bound on a look that never
runs; DEFER_S is sized so a held box reds by name before that heartbeat would.

Tokens, as Gatus shows them (joined by "; "):
  <box> v4|v6: <the walk's sentence>                a door in the table read now
  <box> (read <N>m ago) v4|v6: <the walk's sentence> a door in the last table read
  unread-<N>m-<box>-<why>                            no table for N minutes: stale-<N>m,
      file-hung, file-missing, fetch-failed, unparseable, table-unread, no-collected-at,
      never-fetched, cache-unreadable, iptables-unread, clock-ahead-<N>m, read-crashed

WHAT THIS CANNOT SEE, named: where a packet a box forwards ends — the walk reds every accept a
packet from the LAN can meet on its way through, a port a container publishes among them, but
FORWARD's own ACCEPT policy takes what no rule claims ([[lan-forward-default-deny]]); and a table
is as fresh as its producer's last write — up to ~5 min on every box, plus hoststats' fetch for a
Pi.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from lan_accept import live, walk

# A table older than this is not this box's table any more: every producer writes every five
# minutes (and at each switch), and a Pi's reaches msa2 through hoststats' fetch, ~2 min more.
STALE_S = 660
# How long a box may stay unread before the row says so: a box first unread at one look is red
# by name at the second look after it, three periods of the look after the row's last push —
# so the row's heartbeat (control/watchpi/gatus/config.yaml) is sized above three periods:
# measured 2026-10-14, that red landed 15 min 52 s after the push before it, eight seconds
# inside the 16 minutes the heartbeat first had.
DEFER_S = 540
# A producer clock this far ahead of msa2's is not a timestamp to judge freshness by.
AHEAD_S = 300
MAX_ERROR = 800
MAX_BODY = 1 << 20


class Unread(Exception):
    def __init__(self, why):
        super().__init__(why)
        self.why = why


def run(argv, timeout):
    """(exit status, stdout) of a command; (None, "") when it could not be run or ran out of
    time — the caller turns None into unread, never into a pass. A child that runs out of time
    is killed (an NFS wait is killable), so a frozen mount costs this look `timeout`, no more."""
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def fetch(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read(MAX_BODY).decode("utf-8")


def stamp(text):
    """`collected_at` as the producers write it (UTC, second precision) → epoch seconds."""
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def table_from(doc):
    """(filter_v4, filter_v6, collected_at) from a producer's document."""
    v4, v6 = doc.get("filter_v4"), doc.get("filter_v6")
    if not (isinstance(v4, list) and isinstance(v6, list)
            and all(isinstance(line, str) for line in v4 + v6)):
        raise Unread("table-unread")  # null: the box could not read its own table
    at = stamp(doc.get("collected_at"))
    if at is None:
        raise Unread("no-collected-at")
    return v4, v6, at


def table_of(text):
    try:
        doc = json.loads(text)
    except ValueError:
        raise Unread("unparseable") from None
    if not isinstance(doc, dict):
        raise Unread("unparseable")
    return table_from(doc)


def read(road, box, now, run=run, fetch=fetch):
    """One box's table by its road: (filter_v4, filter_v6, collected_at), or Unread."""
    kind, _, where = road.partition(":")
    if kind == "local":
        rc4, out4 = run(["iptables", "-w", "5", "-S"], 20)
        rc6, out6 = run(["ip6tables", "-w", "5", "-S"], 20)
        if rc4 != 0 or rc6 != 0:
            raise Unread("iptables-unread")
        return out4.splitlines(), out6.splitlines(), now
    if kind == "file":
        rc, out = run(["cat", where], 2)
        if rc is None:
            raise Unread("file-hung")
        if rc != 0:
            raise Unread("file-missing")
        return table_of(out)
    if kind == "url":
        try:
            body = fetch(where)
        except Exception:  # noqa: BLE001 — any way a fetch fails is a fetch that failed
            raise Unread("fetch-failed") from None
        return table_of(body)
    if kind == "pihealth":
        try:
            with open(where, encoding="utf-8") as fh:
                cache = json.load(fh)
        except (OSError, ValueError):
            raise Unread("cache-unreadable") from None
        entry = cache.get(box) if isinstance(cache, dict) else None
        data = entry.get("data") if isinstance(entry, dict) else None
        if not isinstance(data, dict):
            raise Unread("never-fetched")
        return table_from(data)
    raise ValueError("unknown road %r" % road)


def judge(v4, v6, mesh_port, mesh_iface):
    try:
        return walk(live(v4, v6), mesh_port, mesh_iface)[1]
    except Exception as exc:  # noqa: BLE001 — a table the walk cannot take is not a clean one
        return ["the walk failed on this table (%s) — unread" % type(exc).__name__]


def box_verdict(box, mine, dark, now):
    """("ok" | "red" | "hold" | "dark", [tokens], note) for one box from its remembered state."""
    seen_at, violations, why = mine.get("seen_at"), mine.get("violations") or [], mine.get("why")
    age = None if seen_at is None else now - seen_at
    fresh = age is not None and -AHEAD_S <= age <= STALE_S
    if fresh:
        mine["unread_since"] = None
    else:
        if age is not None and age < -AHEAD_S:
            why = "clock-ahead-%dm" % (-age // 60)
        elif age is not None and not why:
            why = "stale-%dm" % (age // 60)
        if mine.get("unread_since") is None:
            mine["unread_since"] = now
    if violations:
        ago = "" if fresh else " (read %dm ago)" % (max(age, 0) // 60)
        return "red", ["%s%s %s" % (box, ago, v) for v in violations], "door"
    if fresh:
        return "ok", [], "ok"
    if box in dark:
        note = "never read" if seen_at is None else "read %dm ago" % (max(age, 0) // 60)
        return "dark", [], "dark (%s)" % note
    held = now - mine["unread_since"]
    blind = held if seen_at is None else max(age, held)
    if held > DEFER_S:
        return "red", ["unread-%dm-%s-%s" % (blind // 60, box, why)], "unread %s" % why
    return "hold", [], "held %s" % why


def look(boxes, dark, mesh_port, mesh_iface, state, now, run=run, fetch=fetch):
    """Read every box, remember what was seen, and decide: (kind, error text, journal line).

    `state` is {box: {seen_at, violations, why, unread_since}} and is updated in place."""
    reds, held, notes = [], False, []
    for box, road in boxes:
        mine = state.setdefault(box, {})
        try:
            v4, v6, at = read(road, box, now, run=run, fetch=fetch)
        except Unread as u:
            mine["why"] = u.why
        except Exception as exc:  # noqa: BLE001 — one box's road failing is that box unread
            mine["why"] = "read-crashed"
            sys.stderr.write("lan-accept: %s: read crashed: %s\n" % (box, type(exc).__name__))
        else:
            # the table as the box serves it now, dated by the box: a stamp that is old, or
            # a clock that is wrong, makes it stale below rather than younger than it is
            mine["why"] = None
            mine["seen_at"] = at
            mine["violations"] = judge(v4, v6, mesh_port, mesh_iface)
        kind, tokens, note = box_verdict(box, mine, dark, now)
        reds.extend(tokens)
        held = held or kind == "hold"
        notes.append("%s %s" % (box, note))
    if reds:
        text = "; ".join(reds)
        if len(text) > MAX_ERROR:
            text = text[:MAX_ERROR - 20].rsplit("; ", 1)[0] + "; …(+more, journal)"
        kind = "red"
    else:
        text, kind = "", "hold" if held else "ok"
    line = "lan-accept: %s — %s" % (kind, ", ".join(notes))
    if reds:
        line += " — " + "; ".join(reds)
    return kind, text, line


def load_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def post(push_url, token, ok, error):
    """One push to the row. Best-effort: a push that fails is the heartbeat's to notice."""
    query = urllib.parse.urlencode({"success": "true" if ok else "false", "error": error})
    req = urllib.request.Request(push_url + "?" + query, method="POST",
                                 headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=10):
            return True
    except (OSError, ValueError) as exc:
        sys.stderr.write("lan-accept: push failed: %s\n" % type(exc).__name__)
        return False


def once(boxes, dark, mesh_port, mesh_iface, state_path, push_url, token, now=None,
         run=run, fetch=fetch, post=post):
    """One whole look: read, decide, remember, push. Returns the line for the journal."""
    now = time.time() if now is None else now
    state = load_state(state_path)
    kind, text, line = look(boxes, dark, mesh_port, mesh_iface, state, now, run=run, fetch=fetch)
    save_state(state_path, state)
    if kind == "ok":
        post(push_url, token, True, "")
    elif kind == "red":
        post(push_url, token, False, text)
    # "hold": nothing is pushed — unread is neither fine nor, yet, a finding.
    return line


def parse_box(text):
    box, sep, road = text.partition("=")
    kind = road.partition(":")[0]
    if not sep or not box or kind not in ("local", "file", "url", "pihealth") \
            or (kind != "local" and not road.partition(":")[2]):
        raise argparse.ArgumentTypeError("a box is NAME=local|file:PATH|url:URL|pihealth:PATH, got %r" % text)
    return box, road


def main(argv):
    ap = argparse.ArgumentParser(prog="lan-accept-check")
    ap.add_argument("--box", action="append", type=parse_box, required=True,
                    help="NAME=ROAD, once per box: local, file:PATH, url:URL or pihealth:PATH")
    ap.add_argument("--dark", action="append", default=[],
                    help="a box dark by design, whose unread is never red")
    ap.add_argument("--mesh-port", type=int, required=True)
    ap.add_argument("--mesh-iface", required=True)
    ap.add_argument("--state", required=True, help="where each box's last table is remembered")
    ap.add_argument("--push-url", required=True, help="the row's external-endpoint URL")
    ap.add_argument("--token-file", required=True)
    args = ap.parse_args(argv)
    names = [box for box, _ in args.box]
    if len(set(names)) != len(names) or not set(args.dark) <= set(names):
        ap.error("a box named twice, or a --dark box that is not a --box")
    with open(args.token_file, encoding="utf-8") as fh:
        token = fh.read().strip()
    print(once(args.box, set(args.dark), args.mesh_port, args.mesh_iface, args.state,
               args.push_url, token))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
