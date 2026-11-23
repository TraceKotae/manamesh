#!/usr/bin/env python3
"""update-control — the wall's start of a part of the press (ADR-0102's amendments of
2026-11-14 and 2026-11-15; the games-control/agenda-control daemon shape).

ONE action verb: POST /v1/parts/<1|2|3>/start (bearer), and for part 2 the update after it:
POST /v1/parts/2/start/<run>. It asks that part for its own answer — the check the part's start
runs, `press-feed --answer` (hosts/msa2/press/feed.py) — and starts the part's unit when the
answer is that it would start. A part that would not start is a 409 in the part's own words,
which the wall's menu shows on the row that was tapped. The refusal is never this daemon's: it
keeps no rule about when a part may run, so a timer, a hand on msa2 and a tap at the wall are
all told the same thing by the same check.

PART 2 IS STARTED ON A NAMED UPDATE (Daniel, 2026-11-15; ADR-0102's amendment of that day): the
update its row showed, by the run that prepared it, so that a run of part 1 between a look and
a tap cannot change what is staged. The part is asked of that update, and a live answer must
name it back; its unit is a template whose instance is the update (`manamesh-press-stage@<run>`,
hosts/msa2/press.nix). A start of part 2 that names no update, and one of part 1 or 3 that
names one, is no path this daemon has.

GET /healthz is tokenless for Gatus's pull. What the menu's rows say before a tap never comes
through here: hoststats relays the press's entry to /api/host (`press`).

What the wall is told:
    202  the part said it would start, and systemd took the start — part 2's on the update named
    409  the part said it would not: {"error": <its why>} — "part 1 is running", "no update is staged — part 2 stages one"
    500  the part's check did not answer (it failed, hung, or said something that is no answer);
         or the part would start and this daemon was handed no unit for it; or systemd turned
         the start down. A check that could not be had is never read as "would start".
    401  no bearer, or a wrong one — before anything is asked
    404  any other path: the retired /v1/press, a part the press does not have, a query

Between the answer and the start a run can begin by another hand. `systemctl start` then joins
the run that is starting, and the wall is told 202: a run of that part is starting, which is
what was asked for.

Run: update_control.py <config.json>
     keys: listen, port, token_file; answer_cmd, the command a part's number is appended to —
     and part 2's update after it; units, the unit each built part starts, by its number as a
     string, a template (`…@.service`) for a part that is started on an update
Self-test: update_control.py --self-test   (also always-on at startup — the house rule: a
control daemon's dangerous state is a silent wrong answer on its one verb.)
"""

import hmac
import json
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CFG = {}
# The whole allowlist of the verb: three parts, and an update's run after part 2 alone; no query.
VERB = re.compile(r"^/v1/parts/([1-3])/start(?:/([0-9]{8}T[0-9]{6}Z))?$")
# The parts that are started on a named update, and only they take one (PART 2 IS STARTED ON A
# NAMED UPDATE, above).
NAMED = {"2"}
TEMPLATE = "@.service"
# The check asks one lock and reads no file (feed.py): it answers in milliseconds.
ANSWER_TIMEOUT_S = 10


def route(path: str):
    """Pure (self-tested): a path -> (part, the update it names or None), or None for any path
    this daemon does not have."""
    verb = VERB.match(path)
    if not verb:
        return None
    part, update = verb.group(1), verb.group(2)
    if (part in NAMED) != (update is not None):
        return None
    return part, update


def read_answer(text: str, part: str, update=None) -> tuple:
    """Pure (self-tested): what the part's check printed -> (answer, None), or (None, why it is
    no answer). An answer is one JSON object about THIS part with a boolean `live`, and with
    its reason when it is not live — anything else was not understood, and is not a yes. A
    part asked of an update that says it would start names that update, or it is no answer."""
    try:
        got = json.loads(text)
    except ValueError:
        return None, "it said something that is no answer: %r" % text.strip()[:120]
    if not isinstance(got, dict) or got.get("part") != int(part) or not isinstance(got.get("live"), bool):
        return None, "it said something that is no answer for part %s: %r" % (part, text.strip()[:120])
    if not got["live"] and not (isinstance(got.get("why"), str) and got["why"].strip()):
        return None, "it would not start and gave no reason"
    if got["live"] and update is not None and got.get("update") != update:
        return None, "it would start another update than %s: %r" % (update, got.get("update"))
    return got, None


def ask(part: str, update=None) -> tuple:
    """The part's own answer, asked now: (answer, None), or (None, why it could not be had)."""
    try:
        p = subprocess.run(CFG["answer_cmd"] + [part] + ([update] if update else []),
                           stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=ANSWER_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return None, "it did not answer within %d s" % ANSWER_TIMEOUT_S
    except OSError as e:
        return None, "it did not run: %s" % e
    if p.returncode != 0:
        said = " ".join((p.stderr.strip() or p.stdout.strip() or "it said nothing").split())
        return None, "it exited %d: %s" % (p.returncode, said[:200])
    return read_answer(p.stdout, part, update)


def verdict(part: str, answer, unread, units: dict, update=None) -> tuple:
    """Pure (self-tested): -> (http_status, body, the unit to start or None)."""
    if answer is None:
        return 500, {"error": "part %s's check did not answer — %s" % (part, unread)}, None
    if not answer["live"]:
        return 409, {"error": answer["why"]}, None
    unit = units.get(part)
    if not unit:
        return 500, {"error": "part %s says it would start, and this daemon is handed no unit "
                              "for it" % part}, None
    # A template is started on the update the start names, and nothing else is: a template
    # with no update, or an update for a unit that takes none, is a daemon handed the wrong
    # list, never a start.
    if unit.endswith(TEMPLATE) != (update is not None):
        return 500, {"error": "part %s's unit, %s, and the update this start names, %s, do not "
                              "go together" % (part, unit, update)}, None
    if update is not None:
        unit = unit[:-len(TEMPLATE)] + "@" + update + ".service"
        return 202, {"ok": True, "detail": "part %s started on the update run %s prepared"
                     % (part, update)}, unit
    return 202, {"ok": True, "detail": "part %s started" % part}, unit


class Handler(BaseHTTPRequestHandler):
    server_version = "update-control"

    def _send(self, code: int, obj: dict):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authed(self) -> bool:
        got = self.headers.get("Authorization", "")
        want = "Bearer " + CFG["token"]
        return hmac.compare_digest(got.encode(), want.encode())

    def do_GET(self):
        if self.path == "/healthz":
            return self._send(200, {"ok": True})
        return self._send(404, {"error": "unknown path"})

    def do_POST(self):
        verb = route(self.path)
        if not verb:
            return self._send(404, {"error": "unknown path"})
        if not self._authed():
            return self._send(401, {"error": "bad or missing bearer"})
        part, update = verb
        answer, unread = ask(part, update)
        code, body, unit = verdict(part, answer, unread, CFG["units"], update)
        if unit is None:
            print("[update-control] part %s not started — %s" % (part, body["error"]), flush=True)
            return self._send(code, body)
        p = subprocess.run(["systemctl", "start", "--no-block", unit],
                           capture_output=True, text=True)
        if p.returncode != 0:
            said = " ".join((p.stderr.strip() or str(p.returncode)).split())
            print("[update-control] part %s not started — systemctl: %s" % (part, said), flush=True)
            return self._send(500, {"error": "systemctl start failed: %s" % said[:200]})
        print("[update-control] part %s — %s started" % (part, unit), flush=True)
        return self._send(code, body)

    def log_message(self, fmt, *args):  # quiet the default per-request stderr line
        pass


def _self_test():
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append("%s: got %r want %r" % (name, got, want))

    live = {"part": 1, "live": True, "why": None}
    busy = {"part": 1, "live": False, "why": "part 1 is running"}
    units = {"1": "manamesh-press-prepare.service"}
    check("a part that would start starts its unit",
          verdict("1", live, None, units), (202, {"ok": True, "detail": "part 1 started"},
                                            "manamesh-press-prepare.service"))
    check("a part that would not start is a 409 in its own words",
          verdict("1", busy, None, units), (409, {"error": "part 1 is running"}, None))
    check("a check that did not answer is never a start",
          verdict("1", None, "it exited 1: no", units)[::2], (500, None))
    check("a part with no unit is never a start", verdict("2", dict(live, part=2), None, units)[::2],
          (500, None))
    check("an answer is read", read_answer(json.dumps(busy), "1"), (busy, None))
    check("an answer for another part is no answer", read_answer(json.dumps(busy), "2")[0], None)
    check("a live that is no boolean is no answer",
          read_answer('{"part": 1, "live": "yes"}', "1")[0], None)
    check("a refusal with no reason is no answer",
          read_answer('{"part": 1, "live": false, "why": ""}', "1")[0], None)
    check("words are no answer", read_answer("would start\n", "1")[0], None)
    check("the verb is three parts, part 2's on an update, and nothing else",
          [route(p) for p in ("/v1/parts/1/start", "/v1/parts/3/start", "/v1/parts/4/start",
                              "/v1/parts/1/start?x", "/v1/press", "/v1/parts/1/stop",
                              "/v1/parts/2/start/20261121T200028Z", "/v1/parts/2/start",
                              "/v1/parts/1/start/20261121T200028Z", "/v1/parts/2/start/newest",
                              "/v1/parts/2/start/20261121T200028Z/x", "/v1/parts/2/start/../../x")],
          [("1", None), ("3", None), None, None, None, None, ("2", "20261121T200028Z"), None,
           None, None, None, None])
    run = "20261121T200028Z"
    two = {"part": 2, "live": True, "why": None, "update": run}
    units2 = dict(units, **{"2": "manamesh-press-stage@.service"})
    check("part 2 starts its template on the update the start names",
          verdict("2", two, None, units2, run),
          (202, {"ok": True, "detail": "part 2 started on the update run %s prepared" % run},
           "manamesh-press-stage@%s.service" % run))
    check("a live answer for another update is no answer",
          read_answer(json.dumps(dict(two, update="20261120T064500Z")), "2", run)[0], None)
    check("a live answer that names no update is no answer when one was asked",
          read_answer(json.dumps(dict(two, update=None)), "2", run)[0], None)
    check("a refusal of part 2 is read whatever it names",
          read_answer(json.dumps({"part": 2, "live": False, "why": "an update is staged already",
                                  "update": None}), "2", run)[0]["why"], "an update is staged already")
    check("a template with no update is never a start", verdict("2", two, None, units2)[::2], (500, None))
    check("an update for a unit that takes none is never a start",
          verdict("1", live, None, units, run)[::2], (500, None))
    total = 16
    if fails:
        print("update-control self-test: FAILED %d of %d\n  " % (len(fails), total)
              + "\n  ".join(fails), file=sys.stderr)
        sys.exit(1)
    print("update-control self-test: %d/%d — a part's answer, part 2's update, and what the wall "
          "is told" % (total, total), flush=True)


def main():
    _self_test()
    if "--self-test" in sys.argv:
        return
    global CFG
    with open(sys.argv[1]) as f:
        CFG = json.load(f)
    with open(CFG["token_file"]) as f:
        CFG["token"] = f.read().strip()
    srv = ThreadingHTTPServer((CFG["listen"], CFG["port"]), Handler)
    print("[update-control] listening on %s:%d" % (CFG["listen"], CFG["port"]), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
