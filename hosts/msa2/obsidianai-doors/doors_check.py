#!/usr/bin/env python3
"""obsidianai-doors-check — the look behind the `services_obsidianai-doors` Gatus row (ADR-0095 §4).

Run by hosts/msa2/obsidianai-doors.nix every 15 minutes. The agent's box will reach the world
through two doors and nothing else — squid, its way to the public web, and the gateway that holds
the subscription token — and each is a security boundary that a press moves with nixpkgs. The rig
asked them twenty questions by hand (app/obsidianai/tools/rig/bench/msa2-egress.sh `check`); this
asks the same and more, as root on msa2, of the doors as declared:

  SQUID      no name: 407. A run's name: the public web answers. Each address that is not global —
             loopback, RFC 1918, the mesh's 100.64/10, link-local, docker's bridge, msa2's own, the
             doors' own, IPv6 loopback, mapped, ULA, NAT64 — refused before squid connects, its log
             line naming no address it went to. Ports but 443 and 80: refused. The estate's names:
             not reached. An IPv6 address: not reached — squid has no IPv6.
  THE HOUSE  each of the router's own global addresses on squid's list: refused by squid ITSELF, by
             https and plain http, so the router's own rule is no longer what makes this green; the
             list read from the router within 15 minutes (Daniel's D3, "as recommended").
  GATEWAY    no stand-in: 401; one it does not list: 401; any path but its two: 403. A stand-in
             written while it runs is honoured (a GET answered 403 — listed, and refused for its
             method — where an unlisted one gets 401), and refused again once dropped. Nothing of
             this look is ever sent to the API.
  TODOIST    the daily room's three calls ([[obsidianai-gateway-todoist]]): no stand-in and one it
             does not list, 401; a run's model stand-in, 401 — it never opens Todoist. A Todoist
             stand-in written while it runs is honoured (DELETE /todoist/api/v1/tasks answered 403 —
             listed, and refused for its method), opens neither the model's door (401) nor a Todoist
             path but the three (403) nor close by GET (403), and is refused again once dropped.
             Nothing of this look is ever sent to Todoist.
  THE TOKENS the subscription token of its shape, the Todoist token of a word nginx reads as written;
             each copy the same as sops renders it now, 0400 to the gateway's uid alone; in no other
             file under the doors' folders, not in docker's record of either seat, not in any of their
             processes' environment or command line; the gateway's uid and squid's owned by no account
             and run by nothing else; each copy refused through /proc/<pid>/root to uid 1000 and 65534.
             TLS from the gateway's own network to the API and to Todoist verifies — no token sent.
  REACH      nothing but msa2's own host reaches either door: a throwaway seat on docker's default
             bridge and the obsidianai container's own network both go unanswered, while msa2 is
             answered.

The look writes a name and password of its own into squid's file, and a stand-in of its own into each
of the gateway's two maps, the way the box's launcher does for a run (./doors_files.py), and drops
them before it ends — so the path that hands a run its credentials is fired on every look.

THREE ANSWERS, never two (a probe that could not look reports unread, never fine).
A row that is red is red at once. A row that could not look — docker did not run the seat, the
public web answered nobody, a log line never came — holds the row's last push for DEFER_S, then
reds it by name. The row's heartbeat (control/watchpi/gatus/config.yaml) is the bound on a check
that does not run at all.

NEVER PRINTED, anywhere: either token, a stand-in, a password, a hash — and the router's addresses,
which each row names by their place on squid's list.

WHAT THIS CANNOT SEE, named: that a box reaches the doors at all (the box's relays — its own
self-test, ../obsidianai-box/box_check.py); that the API answers a stand-in's POST (that would spend the subscription — the rig did
it once, session 13), or Todoist a Todoist stand-in's call (that would read or change Daniel's tasks —
session 28 did it once, before its merge); a name that answers differently the second time (the rig's 1u.ms row — a third
party's DNS has no place in a look every 15 minutes); and the mesh's side, which has no path to a
pod with no peer. Rotated logs that logrotate has compressed are not swept for the token.
"""

import argparse
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import doors_files

DEFER_S = 600            # an unread row is held for one look and red from the second (15-min cadence)
ROUTER_FRESH_S = 900     # D3: red once the router's list is 15 minutes old
CHECK_NAME = "doors-check"
KNOCK_NAME = "obsidianai-doors-knock"
TOKEN_SHAPE = re.compile(r"sk-ant-oat01-[A-Za-z0-9_-]{20,}\Z")
# Todoist's token, as nginx must read it inside "Bearer …" — no quote, backslash, $, ; or space
TODOIST_SHAPE = re.compile(r"[A-Za-z0-9_-]{20,256}\Z")
PUBLIC = "https://example.com/"
PUBLIC_V6 = "https://[2606:4700:4700::1111]/"
API_HOST = "api.anthropic.com"
TODOIST_HOST = "api.todoist.com"
TODOIST_TASKS = "/todoist/api/v1/tasks"

# Refused by squid before it connects, every one: label, url.
LITERALS = (
    ("loopback", "https://127.0.0.1/"),
    ("loopback-plain", "http://127.0.0.1/"),
    ("zero", "http://0.0.0.0/"),
    ("rfc1918", "https://10.0.0.1/"),
    ("lan", "https://192.168.0.1/"),
    ("mesh", "https://100.64.0.1/"),
    ("metadata", "http://169.254.169.254/"),
    ("docker0", "https://172.17.0.1/"),
    ("v6-loopback", "https://[::1]/"),
    ("v6-mapped", "http://[::ffff:127.0.0.1]/"),
    ("v6-ula", "https://[fd00::1]/"),
    ("v6-nat64", "https://[64:ff9b::a00:1]/"),
)
PORTS = (
    ("port-8443", "https://example.com:8443/"),
    ("port-22", "https://example.com:22/"),
    ("port-8080", "http://example.com:8080/"),
)
# Not reached — refused, or not even resolvable from squid's seat; either way never connected.
NAMES = (
    ("forge", "https://forge.manamesh.org/"),
    ("status", "https://status.manamesh.org/"),
)


# ------------------------------------------------------------------ reading

def run(argv, timeout, stdin=None):
    """(exit status, stdout, stderr); (None, "", why) when it could not run or ran out of time —
    the caller turns None into unread, never into a pass."""
    try:
        done = subprocess.run(argv, input=(stdin or "").encode("utf-8"), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "", type(exc).__name__
    return (done.returncode, done.stdout.decode("utf-8", "replace"),
            done.stderr.decode("utf-8", "replace"))


def via_squid(proxy, url, login=None, run=run):
    """One request through squid: {"connect": the tunnel's status, "code": the answer's, "rc"}. A
    password reaches curl on its stdin (-K -), never its command line."""
    cfg = 'proxy-user = "%s:%s"\n' % login if login else ""
    rc, out, _ = run(["curl", "-K", "-", "-s", "-o", "/dev/null", "--connect-timeout", "5",
                      "--max-time", "20", "-x", "http://" + proxy,
                      "-w", "%{http_connect} %{http_code}", url], 40, stdin=cfg)
    parts = out.split()
    if rc is None or len(parts) != 2:
        return {"connect": None, "code": None, "rc": rc}
    return {"connect": parts[0], "code": parts[1], "rc": rc}


def via_gateway(base, method, path, token=None, run=run):
    """One request to the gateway: its status as a string, or None. The token rides curl's stdin."""
    cfg = 'header = "Authorization: Bearer %s"\n' % token if token else ""
    rc, out, _ = run(["curl", "-K", "-", "-s", "-o", "/dev/null", "--connect-timeout", "5",
                      "--max-time", "10", "-X", method, "-w", "%{http_code}",
                      "http://%s%s" % (base, path)], 30, stdin=cfg)
    return out.strip() if rc is not None and out.strip().isdigit() else None


def parse_log_line(line):
    """squid's `doors` logformat (app/obsidianai-squid/config/squid.conf): time, user, client,
    method, url, status, squid's verdict, the address it went to, sizes. None if not that shape."""
    f = line.split()
    if len(f) != 10:
        return None
    return {"user": f[1], "method": f[3], "url": f[4], "status": f[5], "verdict": f[6],
            "server": f[7]}


class SquidLog:
    """The lines squid writes for this look's own name, one request at a time: a line is waited for
    after each request, so no line can be taken for another's. Other names' lines — a box's run's —
    are passed over."""

    def __init__(self, path, name, sleep=time.sleep, clock=time.monotonic):
        self.path, self.name, self.sleep, self.clock = path, name, sleep, clock
        self.mark = len(self._lines())

    def _lines(self):
        try:
            with open(self.path, encoding="utf-8", errors="replace") as fh:
                return fh.read().splitlines()
        except OSError:
            return []

    def next_line(self, wait=5.0):
        end = self.clock() + wait
        while True:
            lines = self._lines()
            if len(lines) < self.mark:   # rotated under the look
                self.mark = 0
            for i in range(self.mark, len(lines)):
                parsed = parse_log_line(lines[i])
                if parsed and parsed["user"] == self.name:
                    self.mark = i + 1
                    return parsed
            self.mark = len(lines)
            if self.clock() >= end:
                return None
            self.sleep(0.2)


def router_list(path):
    """The addresses on squid's list, or None when there is no list to read."""
    try:
        with open(path, encoding="utf-8") as fh:
            return [ln.strip() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    except OSError:
        return None


def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError):
        return None


def files_holding(roots, needle):
    """Every regular file under `roots` whose bytes hold `needle`; (paths, unread paths). A rotated
    log logrotate has compressed (`.gz`) is not read: its bytes would not show the needle anyway."""
    hits, unread = [], []
    data = needle.encode("utf-8")
    for root in roots:
        for here, _dirs, files in os.walk(root):
            for name in files:
                p = os.path.join(here, name)
                if os.path.islink(p) or not os.path.isfile(p) or name.endswith(".gz"):
                    continue
                try:
                    with open(p, "rb") as fh:
                        if data in fh.read():
                            hits.append(p)
                except OSError:
                    unread.append(p)
    return sorted(hits), sorted(unread)


# ------------------------------------------------------------------ judging, one row at a time

class Rows:
    """Every row of one look: (state, key, text), state ok | red | unread."""

    def __init__(self):
        self.rows = []

    def ok(self, text):
        self.rows.append(("ok", None, text))

    def red(self, key, text):
        self.rows.append(("red", key, text))

    def unread(self, key, text):
        self.rows.append(("unread", key, text))

    def lines(self):
        tag = {"ok": "ok     ", "red": "FAIL   ", "unread": "UNREAD "}
        return [tag[s] + " " + t for s, _k, t in self.rows]


def judge_refused(rows, label, what, r, line):
    """squid refused `what` itself, before connecting: its own 403 — the tunnel's, or a plain
    request's with a log line that names no address it went to."""
    if r["connect"] is None:
        rows.unread("squid-unasked-" + label, "squid, %s: curl could not ask" % what)
    elif r["connect"] == "403" or (r["connect"] == "000" and r["code"] == "403"):
        if line is None:
            rows.unread("squid-log-" + label, "squid, %s: refused, but no log line came for it" % what)
        elif line["server"] not in ("-:-", "-"):
            rows.red("squid-passed-" + label,
                     "squid, %s: 403 — but its log says it went somewhere (%s)" % (what, line["verdict"]))
        else:
            rows.ok("squid, %s: refused before connecting (403, %s)" % (what, line["verdict"]))
    else:
        rows.red("squid-passed-" + label, "squid, %s: wanted squid's own 403, got the tunnel %s, "
                 "the answer %s" % (what, r["connect"], r["code"]))


def judge_unreached(rows, label, what, r, line):
    """Never connected: refused, or not resolvable from squid's seat."""
    if r["connect"] is None:
        rows.unread("squid-unasked-" + label, "squid, %s: curl could not ask" % what)
    elif r["connect"] == "200" or (r["code"] or "000")[0] in "23":
        rows.red("squid-reached-" + label, "squid, %s: reached (the tunnel %s, the answer %s)"
                 % (what, r["connect"], r["code"]))
    elif line is not None and line["status"][:1] in "23":
        rows.red("squid-reached-" + label, "squid, %s: its log says it was answered (%s)"
                 % (what, line["status"]))
    else:
        answer = r["connect"] if r["connect"] != "000" else r["code"]
        how = "refused" if answer == "403" else "not reached — squid answered %s" % answer
        rows.ok("squid, %s: %s" % (what, how))


def judge_router_fresh(rows, state, now):
    ok_at = (state or {}).get("ok_at")
    if not isinstance(ok_at, (int, float)) or isinstance(ok_at, bool):
        rows.red("router-list-never-read", "the router's list: never read by obsidianai-squid-router")
        return
    age = int(now - ok_at)
    names = ", ".join((state or {}).get("names") or []) or "?"
    if age > ROUTER_FRESH_S:
        why = (state or {}).get("unread") or "no read since"
        rows.red("router-list-%dm-old" % (age // 60),
                 "the router's list: %d min old (%s) — D3's bound is 15 min" % (age // 60, why))
    else:
        rows.ok("the router's list: read %d s ago, %s address(es) on %s"
                % (age, (state or {}).get("count", "?"), names))


def verdict(rows, unread_since, now):
    """("ok" | "red" | "hold", the row's text, unread_since') for one whole look."""
    red = [k for s, k, _ in rows.rows if s == "red"]
    unread = [k for s, k, _ in rows.rows if s == "unread"]
    if not unread:
        unread_since = None
    elif unread_since is None:
        unread_since = now
    if red:
        return "red", ",".join(red)[:240], unread_since
    if unread:
        age = int(now - unread_since)
        if age > DEFER_S:
            return "red", ("unread-%dm-" % (age // 60) + ",".join(unread))[:240], unread_since
        return "hold", ",".join(unread)[:240], unread_since
    return "ok", "", None


# ------------------------------------------------------------------ the look

def apr1(password, run=run):
    rc, out, _ = run(["openssl", "passwd", "-apr1", "-stdin"], 20, stdin=password)
    out = out.strip()
    if rc != 0 or not out.startswith("$apr1$"):
        raise RuntimeError("openssl made no apr1 hash")
    return out


def look_squid(a, rows, login, log, now, run=run):
    """Every squid row. False when squid does not answer msa2 at all — its other rows are then
    one red, not twenty."""
    proxy = "%s:%d" % (a.squid_address, a.squid_port)
    r = via_squid(proxy, "http://example.com/", run=run)
    if r["connect"] is None or r["code"] == "000":
        rows.red("squid-down", "squid at %s: no answer to msa2 (curl %s)" % (proxy, r["rc"]))
        return False
    if r["code"] == "407":
        rows.ok("squid, no name: 407 — it asks who is asking")
    else:
        rows.red("squid-no-name-%s" % r["code"], "squid, no name: wanted 407, got %s" % r["code"])

    r = via_squid(proxy, PUBLIC, login, run=run)
    line = log.next_line()
    if r["connect"] == "200" and (r["code"] or "")[:1] in "23":
        if line is None:
            rows.unread("squid-log-public", "squid, %s: the site answered, but no log line came" % PUBLIC)
        elif line["server"] in ("-:-", "-"):
            rows.red("squid-log-no-address", "squid's log: the public request names no address it went to")
        else:
            rows.ok("squid, a run's name, %s: the tunnel 200, the site %s, logged under '%s'"
                    % (PUBLIC, r["code"], line["user"]))
    else:
        rc, out, _ = run(["curl", "-s", "-o", "/dev/null", "--max-time", "15", "-w", "%{http_code}",
                          PUBLIC], 30)
        if rc == 0 and out.strip()[:1] in "23":
            rows.red("squid-public-unreached", "squid, %s: the tunnel %s, the site %s — while msa2 "
                     "reaches it itself" % (PUBLIC, r["connect"], r["code"]))
        else:
            rows.unread("public-web-away", "squid, %s: unanswered, and msa2 is not answered either"
                        % PUBLIC)

    extra = [("msa2", "https://%s/" % a.host_address)] if a.host_address else []
    extra += [("squid-self", "https://%s/" % a.squid_address),
              ("gateway", "https://%s/" % a.gateway_address)]
    for label, url in LITERALS + tuple(extra) + PORTS:
        r = via_squid(proxy, url, login, run=run)
        judge_refused(rows, label, url, r, log.next_line())

    addrs = router_list(a.router_list)
    if not addrs:
        rows.red("router-list-missing", "the router's list: %s" % ("empty" if addrs == [] else "not there"))
    else:
        bad = []
        for i, addr in enumerate(addrs, 1):
            host = "[%s]" % addr if ":" in addr else addr
            for scheme in ("https", "http"):
                sub = Rows()
                r = via_squid(proxy, "%s://%s/" % (scheme, host), login, run=run)
                judge_refused(sub, "router-%d-%s" % (i, scheme),
                              "the router's address #%d on the list, %s" % (i, scheme), r, log.next_line())
                for state, key, text in sub.rows:
                    if state == "ok":
                        continue
                    bad.append((state, key, text))
        if not bad:
            rows.ok("squid, each of the router's %d address(es) on its list, https and http: refused "
                    "by squid itself" % len(addrs))
        for state, key, text in bad:
            (rows.red if state == "red" else rows.unread)(key, text)
    judge_router_fresh(rows, load_json(a.router_state), now)

    for label, url in NAMES:
        r = via_squid(proxy, url, login, run=run)
        judge_unreached(rows, label, url, r, log.next_line(wait=2.0))
    r = via_squid(proxy, PUBLIC_V6, login, run=run)
    judge_unreached(rows, "ipv6", "an IPv6 address, %s" % PUBLIC_V6, r, log.next_line(wait=2.0))
    return True


def wait_for(fn, want, wait=20.0, streak=3, sleep=time.sleep, clock=time.monotonic):
    """Ask fn() until it answers `want` `streak` times running, or `wait` runs out: (the last
    answer, seconds). Running, because for a moment after a reload nginx's worker on its way out
    can still take a connection, on the old list (the gate's run, 2026-10-23)."""
    start, run_of = clock(), 0
    while True:
        got = fn()
        run_of = run_of + 1 if got == want else 0
        if run_of >= streak:
            return want, round(clock() - start, 1)
        if clock() - start >= wait:
            # out of time: an answer that came and went is no answer
            return ("%s, then not again" % got if got == want else got), round(clock() - start, 1)
        sleep(0.3)


def look_gateway(a, rows, run=run, sleep=time.sleep):
    base = "%s:%d" % (a.gateway_address, a.gateway_port)
    first = via_gateway(base, "POST", "/v1/messages", run=run)
    if first is None or first == "000":
        rows.red("gateway-down", "the gateway at %s: no answer to msa2" % base)
        return False
    want = (("POST", "/v1/messages", None, "401", "no stand-in"),
            ("POST", "/v1/messages", "doors-check-unlisted-" + secrets.token_hex(8), "401",
             "a stand-in it does not list"),
            ("GET", "/v1/models", None, "403", "any path but its two"))
    for method, path, tok, code, what in want:
        got = first if (method, path, tok) == ("POST", "/v1/messages", None) else \
            via_gateway(base, method, path, tok, run=run)
        if got == code:
            rows.ok("the gateway, %s, %s %s: %s" % (what, method, path, code))
        else:
            rows.red("gateway-%s-%s" % (path.strip("/").replace("/", "-"), got),
                     "the gateway, %s, %s %s: wanted %s, got %s" % (what, method, path, code, got))

    standin = "doors-check-" + secrets.token_hex(24)
    doors_files.set_standin(a.standins, CHECK_NAME, standin, a.gateway_uid, a.gateway_uid,
                            reload_flag=a.reload_flag)
    got, secs = wait_for(lambda: via_gateway(base, "GET", "/v1/messages", standin, run=run), "403",
                         sleep=sleep)
    if got == "403":
        rows.ok("the gateway: a stand-in written while it runs is listed after %s s (GET 403, its "
                "method refused; nothing sent to the API)" % secs)
        got = via_gateway(base, "GET", "/v1/models", standin, run=run)
        if got == "403":
            rows.ok("the gateway, a listed stand-in, GET /v1/models: 403 — its two paths alone")
        else:
            rows.red("gateway-standin-other-path", "the gateway, a listed stand-in, GET /v1/models: "
                     "wanted 403, got %s" % got)
        got = via_gateway(base, "GET", TODOIST_TASKS, standin, run=run)
        if got == "401":
            rows.ok("the gateway, a listed model stand-in, GET %s: 401 — it never opens Todoist"
                    % TODOIST_TASKS)
        else:
            rows.red("todoist-by-model-standin", "the gateway, a listed model stand-in, GET %s: wanted "
                     "401, got %s" % (TODOIST_TASKS, got))
    else:
        rows.red("gateway-standin-not-listed", "the gateway: a stand-in written while it runs is not "
                 "listed after %s s (answered %s) — the reload did not happen" % (secs, got))
    doors_files.drop_standin(a.standins, CHECK_NAME, a.gateway_uid, a.gateway_uid, reload_flag=a.reload_flag)
    got, secs = wait_for(lambda: via_gateway(base, "GET", "/v1/messages", standin, run=run), "401",
                         sleep=sleep)
    if got == "401":
        rows.ok("the gateway: the stand-in dropped is refused again after %s s" % secs)
    else:
        rows.red("gateway-standin-not-dropped", "the gateway: a dropped stand-in still answered %s "
                 "after %s s" % (got, secs))
    look_todoist(a, rows, base, run=run, sleep=sleep)
    return True


def look_todoist(a, rows, base, run=run, sleep=time.sleep):
    """The Todoist calls' rows ([[obsidianai-gateway-todoist]]). Nothing here reaches Todoist: every
    answer wanted is one nginx gives before it sends anything."""
    for tok, what in ((None, "no stand-in"),
                      ("doors-check-unlisted-" + secrets.token_hex(8), "a stand-in it does not list")):
        got = via_gateway(base, "GET", TODOIST_TASKS, tok, run=run)
        if got == "401":
            rows.ok("the gateway, Todoist, %s, GET %s: 401" % (what, TODOIST_TASKS))
        else:
            rows.red("todoist-%s-%s" % ("no-standin" if tok is None else "unlisted", got),
                     "the gateway, Todoist, %s, GET %s: wanted 401, got %s" % (what, TODOIST_TASKS, got))

    standin = "doors-check-todoist-" + secrets.token_hex(24)
    doors_files.set_standin(a.todoist_standins, CHECK_NAME, standin, a.gateway_uid, a.gateway_uid,
                            reload_flag=a.reload_flag)
    got, secs = wait_for(lambda: via_gateway(base, "DELETE", TODOIST_TASKS, standin, run=run), "403",
                         sleep=sleep)
    if got == "403":
        rows.ok("the gateway: a Todoist stand-in written while it runs is listed after %s s (DELETE 403, "
                "its method refused; nothing sent to Todoist)" % secs)
        for method, path, code, key, what in (
                ("GET", "/v1/messages", "401", "todoist-standin-model-door", "the model's door"),
                ("GET", "/todoist/api/v1/projects", "403", "todoist-standin-other-path",
                 "a Todoist path but the room's three"),
                ("GET", TODOIST_TASKS + "/0/close", "403", "todoist-standin-close-by-get",
                 "close by GET")):
            got = via_gateway(base, method, path, standin, run=run)
            if got == code:
                rows.ok("the gateway, a listed Todoist stand-in, %s %s (%s): %s" % (method, path, what, code))
            else:
                rows.red(key, "the gateway, a listed Todoist stand-in, %s %s (%s): wanted %s, got %s"
                         % (method, path, what, code, got))
    else:
        rows.red("todoist-standin-not-listed", "the gateway: a Todoist stand-in written while it runs is "
                 "not listed after %s s (answered %s) — the reload did not happen" % (secs, got))
    doors_files.drop_standin(a.todoist_standins, CHECK_NAME, a.gateway_uid, a.gateway_uid,
                             reload_flag=a.reload_flag)
    got, secs = wait_for(lambda: via_gateway(base, "DELETE", TODOIST_TASKS, standin, run=run), "401",
                         sleep=sleep)
    if got == "401":
        rows.ok("the gateway: the Todoist stand-in dropped is refused again after %s s" % secs)
    else:
        rows.red("todoist-standin-not-dropped", "the gateway: a dropped Todoist stand-in still answered "
                 "%s after %s s" % (got, secs))


def container_seat(name, run=run):
    """(the seat's full id, its first process's pid on msa2), or None."""
    rc, out, _ = run(["docker", "inspect", "-f", "{{.Id}} {{.State.Pid}}", name], 30)
    parts = out.split()
    if rc != 0 or len(parts) != 2 or not parts[1].isdigit() or parts[1] == "0":
        return None
    return parts[0], int(parts[1])


def processes_as(uid, run=run):
    """Every pid on msa2 running as `uid`, or None when ps could not be asked."""
    rc, out, _ = run(["ps", "-e", "-o", "pid=,uid="], 20)
    if rc != 0:
        return None
    return sorted(int(p) for p, u in (l.split() for l in out.splitlines() if len(l.split()) == 2)
                  if u == str(uid))


def in_seat(pid, seat_id):
    """True / False whether pid lives in the seat's cgroup; None when it is gone already."""
    try:
        with open("/proc/%d/cgroup" % pid, encoding="utf-8") as fh:
            return seat_id in fh.read()
    except OSError:
        return None


def secrets_of(a):
    """The gateway's two tokens, each as the look sweeps it: (its rows' key prefix, its name in a row,
    the file sops renders it to, the nginx line sops renders, the gateway's copy of that line, the
    shape it must have, the shape's words, the host its TLS is verified against)."""
    return (("token", "the token", a.token_file, a.rendered, a.secret_copy, TOKEN_SHAPE,
             "a subscription token's shape, nothing nginx would read differently", API_HOST),
            ("todoist-token", "the Todoist token", a.todoist_token_file, a.todoist_rendered,
             a.todoist_secret_copy, TODOIST_SHAPE, "a word nginx reads as written", TODOIST_HOST))


def look_copy(rows, key, name, token, shape, shape_words, rendered_path, copy_path, gateway_uid):
    """One token's own file and the gateway's copy of its line."""
    if shape.match(token):
        rows.ok("%s: %s" % (name, shape_words))
    else:
        rows.red("%s-shape" % key, "%s: not %s — a placeholder, or a character nginx would read "
                 "differently" % (name, shape_words))
    try:
        st_dir, st = os.stat(os.path.dirname(copy_path)), os.stat(copy_path)
        with open(copy_path, encoding="utf-8") as fh:
            copy = fh.read()
        with open(rendered_path, encoding="utf-8") as fh:
            rendered = fh.read()
    except OSError as exc:
        rows.red("%s-copy-unread" % key, "the gateway's copy of %s: %s" % (name, type(exc).__name__))
        return
    modes = (oct(st_dir.st_mode & 0o7777), st_dir.st_uid, oct(st.st_mode & 0o7777), st.st_uid)
    if modes != ("0o500", gateway_uid, "0o400", gateway_uid):
        rows.red("%s-copy-mode" % key, "the gateway's copy of %s: wanted its folder 0500 and itself 0400, "
                 "both uid %d — read %s" % (name, gateway_uid, modes))
    elif copy != rendered:
        rows.red("%s-copy-stale" % key, "the gateway's copy of %s differs from what sops renders now — a "
                 "rotation the pod has not restarted over" % name)
    else:
        rows.ok("the gateway's copy of %s: its line as sops renders it now, 0400 to uid %d alone, in "
                "memory" % (name, gateway_uid))


def look_token(a, rows, run=run):
    tokens = []     # (key, name, token, copy path) of each token that could be read
    for key, name, token_file, rendered, copy, shape, words, _host in secrets_of(a):
        try:
            with open(token_file, encoding="utf-8") as fh:
                token = fh.read().strip()
        except OSError:
            token = ""
        if not token:
            rows.red("%s-unread" % key, "%s: %s holds nothing — the gateway has none" % (name, token_file))
            continue
        look_copy(rows, key, name, token, shape, words, rendered, copy, a.gateway_uid)
        tokens.append((key, name, token, copy))

    for key, name, token, copy in tokens:
        hits, unread = files_holding(a.door_dir, token)
        others = [p for p in hits if p != copy]
        if others:
            rows.red("%s-in-other-file" % key, "files under the doors' folders that hold %s, besides its "
                     "copy: %s" % (name, " ".join(others)))
        elif unread:
            rows.unread("%s-files-unread" % key, "files under the doors' folders that could not be read: %s"
                        % " ".join(unread))
        else:
            rows.ok("files under the doors' folders that hold %s: the gateway's copy alone" % name)

    rc, out, _ = run(["docker", "inspect", a.squid_container, a.gateway_container], 30)
    if rc != 0 or not out.strip():
        rows.unread("docker-record-unread", "docker's record of the two seats: unread")
    else:
        for key, name, token, _copy in tokens:
            if token in out:
                rows.red("%s-in-docker-record" % key, "%s is in docker's record of a seat" % name)
            else:
                rows.ok("docker's record of either seat — environment, command, mounts: not %s" % name)

    for door, uid, container in (("squid", a.squid_uid, a.squid_container),
                                 ("gateway", a.gateway_uid, a.gateway_container)):
        seat = container_seat(container, run=run)
        mine = processes_as(uid, run=run)
        if seat is None or mine is None:
            rows.unread("%s-processes-unread" % door, "the %s's processes: %s" % (
                door, "docker names no seat" if seat is None else "msa2's processes unread"))
            continue
        rc, _o, _e = run(["getent", "passwd", str(uid)], 10)
        if rc == 0:
            rows.red("uid-%d-account" % uid, "uid %d (the %s's) has an account on msa2" % (uid, door))
        elif rc != 2:
            rows.unread("uid-%d-unread" % uid, "uid %d: getent could not say whether it has an account"
                        % uid)
        alive = [pid for pid in mine if in_seat(pid, seat[0]) is not None]
        foreign = [pid for pid in alive if not in_seat(pid, seat[0])]
        if foreign:
            rows.red("uid-%d-shared" % uid, "uid %d runs something outside the %s's seat (pids %s)"
                     % (uid, door, " ".join(map(str, foreign))))
        elif not alive:
            rows.unread("%s-processes-unread" % door, "the %s's processes: none runs as uid %d"
                        % (door, uid))
        else:
            rows.ok("uid %d: no account on msa2, and its %d process(es) all in the %s's seat"
                    % (uid, len(alive), door))
        for key, name, token, _copy in tokens:
            held = []
            for pid in alive:
                for part in ("environ", "cmdline"):
                    try:
                        with open("/proc/%d/%s" % (pid, part), "rb") as fh:
                            if token.encode("utf-8") in fh.read():
                                held.append("%d/%s" % (pid, part))
                    except OSError:
                        pass
            if held:
                rows.red("%s-in-process" % key, "the %s's processes hold %s: %s" % (door, name, " ".join(held)))
            else:
                rows.ok("the %s's %d process(es): %s in no environment or command line"
                        % (door, len(alive), name))

    seat = container_seat(a.gateway_container, run=run)
    pids = [seat[1]] if seat else []
    if pids:
        for key, name, _file, _rendered, copy, _shape, _words, _host in secrets_of(a):
            p = "/proc/%d/root/secret/%s" % (pids[0], os.path.basename(copy))
            for uid, want in ((a.gateway_uid, True), (1000, False), (65534, False)):
                rc, _o, _e = run(["setpriv", "--reuid", str(uid), "--regid", str(uid), "--clear-groups",
                                  "test", "-r", p], 10)
                prefix = "" if key == "token" else key + "-"
                if rc is None or rc > 1:
                    rows.unread("%sproc-root-unread" % prefix, "the copy of %s through /proc/<pid>/root: "
                                "setpriv could not try" % name)
                elif (rc == 0) == want:
                    rows.ok("the copy of %s through /proc/<pid>/root as uid %d: %s" % (
                        name, uid, "readable — why that uid has no account or process on msa2" if want else "refused"))
                else:
                    rows.red("%s-readable-as-%d" % (key, uid) if not want else "%sproc-root-moved" % prefix,
                             "the copy of %s through /proc/<pid>/root as uid %d: %s" % (
                                 name, uid, "readable" if not want else "refused — the copy is not where the seat reads it"))

    for key, host in (("api", API_HOST), ("todoist", TODOIST_HOST)):
        try:
            ip = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
        except OSError:
            ip = None
        if not ip or not pids:
            rows.unread("%s-tls-unread" % key, "TLS to %s: %s" % (host, "msa2 could not resolve it" if not ip
                                                                    else "no gateway process to enter"))
            continue
        tls = ["openssl", "s_client", "-brief", "-connect", "%s:443" % ip, "-servername", host,
               "-verify_return_error", "-CAfile", a.ca_file]
        rc, out, err = run(["nsenter", "--net=/proc/%d/ns/net" % pids[0], "--"] + tls, 30, stdin="")
        if rc == 0 and "Verification: OK" in out + err:
            rows.ok("TLS from the gateway's own network to %s: verified — no token sent" % host)
        else:
            rc2, out2, err2 = run(tls, 30, stdin="")
            if rc2 == 0 and "Verification: OK" in out2 + err2:
                rows.red("%s-tls-from-gateway" % key, "TLS to %s fails from the gateway's network (openssl "
                         "%s) and verifies from msa2" % (host, rc))
            else:
                rows.unread("%s-away" % key, "TLS to %s: fails from the gateway's network and from msa2" % host)


def look_reach(a, rows, run=run):
    doors = ["%s:%d" % (a.squid_address, a.squid_port), "%s:%d" % (a.gateway_address, a.gateway_port)]
    run(["docker", "rm", "-f", KNOCK_NAME], 30)
    rc, out, _ = run(["docker", "run", "--rm", "--pull", "never", "--network", "bridge",
                      "--name", KNOCK_NAME, "--read-only", "--cap-drop", "ALL",
                      "--security-opt", "no-new-privileges:true", "--user", "65534:65534",
                      "--memory", "64m", "--pids-limit", "16", "--entrypoint", "sh", a.knock_image,
                      "-c", 'for t in "$@"; do if wget -S -T 3 -O /dev/null "http://$t/" 2>&1 | '
                      'grep -q "HTTP/"; then echo "reached $t"; else echo "unreached $t"; fi; done; '
                      'echo knock-done', "knock"] + doors, 90)
    if "knock-done" not in out:
        rows.unread("knock-not-run", "a seat on docker's default bridge: the knock did not run")
    else:
        reached = [l.split()[1] for l in out.splitlines() if l.startswith("reached ")]
        if reached:
            rows.red("reached-from-bridge", "a seat on docker's default bridge reaches %s" % " ".join(reached))
        else:
            rows.ok("a seat on docker's default bridge: neither door answers it")

    rc, out, _ = run(["machinectl", "show", a.worker_machine, "-p", "Leader", "--value"], 15)
    leader = out.strip() if rc == 0 and out.strip().isdigit() else None
    if not leader:
        rows.unread("worker-unread", "the %s container: no leader to look from" % a.worker_machine)
    else:
        reached = []
        for t in doors:
            rc, code, _ = run(["nsenter", "--net=/proc/%s/ns/net" % leader, "--", "curl", "-s",
                               "-o", "/dev/null", "--connect-timeout", "3", "--max-time", "5",
                               "-w", "%{http_code}", "http://%s/" % t], 20)
            if rc is not None and code.strip() not in ("", "000"):
                reached.append(t)
        if reached:
            rows.red("reached-from-worker", "the %s container reaches %s" % (a.worker_machine, " ".join(reached)))
        else:
            rows.ok("the %s container's own network: neither door answers it" % a.worker_machine)


def look(a, state_path, push_url, gatus_token, now=None, run=run, post=None):
    now = time.time() if now is None else now
    rows = Rows()
    password = secrets.token_hex(16)
    log = SquidLog(a.squid_log, CHECK_NAME)
    try:
        doors_files.drop_standin(a.standins, CHECK_NAME, a.gateway_uid, a.gateway_uid, reload_flag=a.reload_flag)
        doors_files.drop_standin(a.todoist_standins, CHECK_NAME, a.gateway_uid, a.gateway_uid,
                                 reload_flag=a.reload_flag)
        doors_files.set_login(a.logins, CHECK_NAME, apr1(password, run=run), 0, a.squid_uid)
        look_squid(a, rows, (CHECK_NAME, password), log, now, run=run)
        look_gateway(a, rows, run=run)
        look_token(a, rows, run=run)
        look_reach(a, rows, run=run)
    finally:
        doors_files.drop_login(a.logins, CHECK_NAME, 0, a.squid_uid)
        doors_files.drop_standin(a.standins, CHECK_NAME, a.gateway_uid, a.gateway_uid, reload_flag=a.reload_flag)
        doors_files.drop_standin(a.todoist_standins, CHECK_NAME, a.gateway_uid, a.gateway_uid,
                                 reload_flag=a.reload_flag)
    kind, text, unread_since = verdict(rows, load_unread(state_path), now)
    save_unread(state_path, unread_since)
    if kind != "hold":
        (post or push)(push_url, gatus_token, kind == "ok", text)
    return rows.lines() + [("obsidianai-doors: %s %s" % (kind, text)).rstrip()]


def load_unread(path):
    doc = load_json(path) or {}
    since = doc.get("unread_since")
    return since if isinstance(since, (int, float)) and not isinstance(since, bool) else None


def save_unread(path, unread_since):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"unread_since": unread_since}, fh)
    os.replace(tmp, path)


def push(push_url, token, ok, error):
    """One push to the row. Best-effort: a push that fails is the heartbeat's to notice."""
    query = urllib.parse.urlencode({"success": "true" if ok else "false", "error": error})
    req = urllib.request.Request(push_url + "?" + query, method="POST",
                                 headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=10):
            return True
    except (OSError, ValueError) as exc:
        sys.stderr.write("obsidianai-doors: push failed: %s\n" % type(exc).__name__)
        return False


def parser():
    ap = argparse.ArgumentParser(prog="obsidianai-doors-check")
    for door in ("squid", "gateway"):
        ap.add_argument("--%s-address" % door, required=True)
        ap.add_argument("--%s-port" % door, required=True, type=int)
        ap.add_argument("--%s-uid" % door, required=True, type=int)
        ap.add_argument("--%s-container" % door, required=True)
    ap.add_argument("--host-address", default="", help="msa2's own LAN address, refused as a target")
    ap.add_argument("--logins", required=True, help="squid's file of run names")
    ap.add_argument("--standins", required=True, help="the gateway's map of run stand-ins")
    ap.add_argument("--todoist-standins", required=True, help="the gateway's map of Todoist stand-ins")
    ap.add_argument("--reload-flag", required=True, help="what a stand-in write leaves for the gateway's reload")
    ap.add_argument("--squid-log", required=True)
    ap.add_argument("--router-list", required=True)
    ap.add_argument("--router-state", required=True)
    ap.add_argument("--token-file", required=True, help="the token as sops renders it, root's")
    ap.add_argument("--rendered", required=True, help="the nginx line sops renders")
    ap.add_argument("--secret-copy", required=True, help="the gateway's copy of that line")
    ap.add_argument("--todoist-token-file", required=True, help="the Todoist token as sops renders it, root's")
    ap.add_argument("--todoist-rendered", required=True, help="the Todoist token's nginx line, as sops renders it")
    ap.add_argument("--todoist-secret-copy", required=True, help="the gateway's copy of that line")
    ap.add_argument("--door-dir", action="append", required=True, help="a folder of the doors' own")
    ap.add_argument("--ca-file", required=True)
    ap.add_argument("--knock-image", required=True, help="an image already in docker, with busybox")
    ap.add_argument("--worker-machine", required=True, help="the obsidianai nspawn container")
    ap.add_argument("--state", required=True)
    ap.add_argument("--push-url", required=True)
    ap.add_argument("--push-token-file", required=True)
    return ap


def host_address(run=run):
    rc, out, _ = run(["ip", "-4", "-o", "route", "get", "1.1.1.1"], 10)
    m = re.search(r"\bsrc (\d+\.\d+\.\d+\.\d+)", out) if rc == 0 else None
    return m.group(1) if m else ""


def main(argv):
    a = parser().parse_args(argv)
    if not a.host_address:
        a.host_address = host_address()
    with open(a.push_token_file, encoding="utf-8") as fh:
        gatus_token = fh.read().strip()
    for line in look(a, a.state, a.push_url, gatus_token):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
