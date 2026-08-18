#!/usr/bin/env python3
"""update-control — the hub's update button, point 1 of the sequence
([[update-one-press]] MR 3; the games-control/agenda-control daemon shape).

ONE action verb: POST /v1/press (bearer) starts manamesh-update.service — the same
`systemctl start` a hand-press is, nothing more. 409 while a run (or its post-reboot
resume tail) is already in flight, so a double-tap cannot stack runs. GET /healthz is
tokenless for the Pi's Gatus pull. The card's STATUS half never comes through here:
hoststats already relays the run's state file to /api/host (`update_press`).

Run: update_control.py <config.json>   (keys: listen, port, token_file, units{press,resume})
Self-test: update_control.py --self-test   (also always-on at startup — the house rule:
a control daemon's dangerous state is a silent wrong answer on its one verb.)
"""

import hmac
import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CFG = {}


def unit_state(unit: str) -> str:
    p = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True)
    return p.stdout.strip() or "unknown"


def press_verdict(press_state: str, resume_state: str) -> tuple:
    """Pure (self-tested): -> (http_status, reason). A run in flight is 409 — the
    press unit through the ladder, or the resume tail still finishing point 6."""
    if press_state in ("active", "activating", "reloading"):
        return 409, "a run is already in flight (manamesh-update is %s)" % press_state
    if resume_state in ("active", "activating", "reloading"):
        return 409, "the previous run's resume tail is still finishing point 6"
    return 202, "pressed"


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
        if self.path != "/v1/press":
            return self._send(404, {"error": "unknown path"})
        if not self._authed():
            return self._send(401, {"error": "bad or missing bearer"})
        code, reason = press_verdict(unit_state(CFG["units"]["press"]),
                                     unit_state(CFG["units"]["resume"]))
        if code != 202:
            return self._send(code, {"error": reason})
        p = subprocess.run(["systemctl", "start", "--no-block", CFG["units"]["press"]],
                           capture_output=True, text=True)
        if p.returncode != 0:
            return self._send(500, {"error": "systemctl start failed: %s"
                                    % (p.stderr.strip() or p.returncode)})
        print("[update-control] PRESSED — %s started" % CFG["units"]["press"], flush=True)
        return self._send(202, {"ok": True, "detail": reason})

    def log_message(self, fmt, *args):  # quiet the default per-request stderr line
        pass


def _self_test():
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append("%s: got %r want %r" % (name, got, want))

    check("idle presses", press_verdict("inactive", "inactive")[0], 202)
    check("failed press unit still presses (retry after a red)",
          press_verdict("failed", "inactive")[0], 202)
    check("run in flight is 409", press_verdict("active", "inactive")[0], 409)
    check("starting run is 409", press_verdict("activating", "inactive")[0], 409)
    check("resume tail in flight is 409", press_verdict("inactive", "active")[0], 409)
    if fails:
        print("update-control self-test: FAILED %d of 5\n  " % len(fails)
              + "\n  ".join(fails), file=sys.stderr)
        sys.exit(1)
    print("update-control self-test: 5/5 — press verdicts", flush=True)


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
