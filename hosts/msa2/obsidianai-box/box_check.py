#!/usr/bin/env python3
"""obsidianai-box-check — the look behind the `services_obsidianai-box` Gatus row (ADR-0095 §9).

The gate builds the agent's box and cannot boot it ([[gate-boots-a-vm]]), so msa2 does, hourly and
after every landing that changes the box: it asks the box's own socket, as root, for two boxes — a
chat room's (squid and the gateway) and a headless lane's (the gateway alone) — each running its
self-test (app/obsidianai-box/job/box_job.py), which asks no model. The answer it wants:

  THE BOX     started, ran its job and powered off by itself (`itself`, its job `success`); every one
              of the box's own checks ok — the user it runs as, the CLI at the pin and how it starts,
              the toolbox's commands and modules, loopback alone, a read-only root and settings, its
              storage, bubblewrap whole, and a refusal at each door through the box's relays
  SQUID       its log names the chat box's run on a refused tunnel — the box's own name reached squid
  GATEWAY     its log names each box's run, and not one of their requests went on to the API
  AFTER       nothing of either run left: its folder, its instance, its credentials in both doors'
              files, a process naming it

THREE ANSWERS, never two (CLAUDE.md). Red at once. A look that could not see — the socket gave no
answer at all (busy, or a launcher that crashed before it spoke, which msa2's failed-unit row sees),
or squid tried the public host and the web answered nobody — is held for one look (DEFER_S, the
hourly cadence) and red from the second. The row's heartbeat is the bound on a check that does not
run at all.

WHAT THIS CANNOT SEE, named: that the CLI holds to the managed settings in a real turn — that takes
a model (session 22's first turn); a box started by the worker (session 22); what the doors refuse in
full (obsidianai-doors-check, every 15 minutes, and its row).
"""

import argparse
import json
import os
import secrets
import socket
import sys
import time

import doors_check
import doors_files

DEFER_S = 3900          # an unread look is held once at the hourly cadence and red from the second
ANSWER_WAIT_S = 600     # a box's whole answer, its ceiling and its boot included
AFTER_WAIT_S = 30       # the unit's cleanup, after the answer's last line
SHAPES = ("chat", "headless")


def ask(socket_path, request, wait=ANSWER_WAIT_S):
    """One request on the box's socket: (every line of the answer, why there is none)."""
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(wait)
        s.connect(socket_path)
        s.sendall((json.dumps(request) + "\n").encode())
        data = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
        s.close()
    except OSError as exc:
        return [], "%s: %s" % (type(exc).__name__, exc)
    lines = []
    for raw in data.decode("utf-8", "replace").splitlines():
        try:
            obj = json.loads(raw)
        except ValueError:
            return lines, "a line that is not JSON"
        if isinstance(obj, dict):
            lines.append(obj)
    return lines, None


def judge_box(rows, shape, lines, error):
    """The launcher's answer and the box's own lines. Returns the run's start time, or None."""
    if error and not lines:
        if error.startswith(("FileNotFoundError", "ConnectionRefusedError")):
            rows.red("socket-down", "the box's socket is not there to ask (%s)" % error)
        else:
            rows.unread("no-answer-%s" % shape, "the box's socket gave no answer (%s)" % error)
        return None
    if not lines:
        rows.unread("no-answer-%s" % shape, "the box's socket closed with no answer — busy, or a launcher "
                    "that crashed before it spoke (msa2's failed units)")
        return None
    end = lines[-1] if "end" in lines[-1] else None
    if end is None:
        rows.red("box-%s-unended" % shape, "the %s box's answer has no end line" % shape)
        return None
    if end["end"] != "itself" or not str(end.get("job") or "").startswith("success"):
        rows.red("box-%s-%s" % (shape, end["end"]), "the %s box ended %s (%s)%s" % (
            shape, end["end"], end.get("why") or "no reason given",
            ", its job " + end["job"] if end.get("job") else ""))
    box_lines = []
    for x in lines:
        if "out" in x:
            try:
                box_lines.append(json.loads(x["out"]))
            except ValueError:
                rows.red("box-%s-garbled" % shape, "the %s box wrote a line that is not JSON" % shape)
    checks = [b for b in box_lines if isinstance(b, dict) and "check" in b]
    verdict = [b for b in box_lines if isinstance(b, dict) and "selftest" in b]
    for c in checks:
        state, name = c.get("state"), "%s-%s" % (shape, c.get("check"))
        text = "%s box, %s: %s" % (shape, c.get("check"), c.get("detail"))
        if state == "ok":
            rows.ok(text)
        elif state == "unread":
            rows.unread(name, text)
        else:
            rows.red(name, text)
    if not verdict:
        if end["end"] == "itself":
            rows.red("box-%s-no-verdict" % shape, "the %s box's self-test said no verdict" % shape)
    elif not checks:
        rows.red("box-%s-no-checks" % shape, "the %s box's self-test ran no check" % shape)
    started = [x for x in lines if x.get("event") == "started"]
    if started and end["end"] == "itself":
        rows.ok("the %s box: its job started %.2f s after the monitor, %.1f s in all" % (
            shape, started[0]["seconds"], end.get("seconds") or 0))
    return started[0]["seconds"] if started else None


def new_lines(path, mark):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    return lines[mark:] if len(lines) >= mark else lines


def count_lines(path):
    got = new_lines(path, 0)
    return len(got) if got is not None else 0


def gateway_fields(line):
    return dict(f.split("=", 1) for f in line.split()[1:] if "=" in f)


def judge_squid_log(rows, run, path, mark, wait=15.0, sleep=time.sleep, clock=time.monotonic):
    """The chat box's refused tunnel, under its run's name: squid writes a tunnel's line when it
    closes, so the line is waited for."""
    end = clock() + wait
    while True:
        lines = new_lines(path, mark)
        if lines is None:
            rows.unread("squid-log-unread", "squid's log could not be read")
            return
        mine = [p for p in map(doors_check.parse_log_line, lines) if p and p["user"] == run]
        denied = [p for p in mine if p["verdict"].startswith("TCP_DENIED") and p["server"] in ("-", "-:-")]
        if denied:
            rows.ok("squid's log: the chat box's run, %d line(s), its private tunnel refused before connecting"
                    % len(mine))
            return
        if clock() >= end:
            rows.red("squid-log-no-run", "squid's log holds no refused tunnel under the chat box's run")
            return
        sleep(0.5)


def judge_gateway_log(rows, runs, path, mark):
    lines = new_lines(path, mark)
    if lines is None:
        rows.unread("gateway-log-unread", "the gateway's log could not be read")
        return
    for shape, run in runs.items():
        mine = [gateway_fields(ln) for ln in lines if (" box=%s " % run) in ln]
        sent = [f for f in mine if f.get("upstream", "-") != "-"]
        if sent:
            rows.red("gateway-sent-%s" % shape, "the gateway passed %d of the %s box's requests on to the API"
                     % (len(sent), shape))
        elif len(mine) < 2:
            rows.red("gateway-log-%s" % shape, "the gateway's log holds %d line(s) under the %s box's run, "
                     "not its two" % (len(mine), shape))
        else:
            rows.ok("the gateway's log: the %s box's run, %d line(s), none sent on" % (shape, len(mine)))


def leftovers(a, run, run_cmd=None):
    """What of the run is still there — names, never contents — and whether its processes could be
    looked for at all."""
    run_cmd = run_cmd or doors_check.run
    left = []
    if os.path.lexists(os.path.join(a.runs, run)):
        left.append("its folder")
    if os.path.lexists(os.path.join(a.conversations, run)):
        left.append("its storage")
    for f in os.listdir(a.instances) if os.path.isdir(a.instances) else []:
        try:
            with open(os.path.join(a.instances, f), encoding="utf-8") as fh:
                if json.load(fh).get("run") == run:
                    left.append("an instance")
        except (OSError, ValueError):
            pass
    if run in doors_files.logins(a.logins):
        left.append("squid's login")
    if run in doors_files.standins(a.standins):
        left.append("the gateway's stand-in")
    rc, out, _ = run_cmd(["pgrep", "-f", "--", run], 10)
    if rc == 0 and out.strip():
        left.append("%d process(es)" % len(out.split()))
    return left, rc is None or rc not in (0, 1)


def judge_after(rows, a, runs, wait=AFTER_WAIT_S, sleep=time.sleep, clock=time.monotonic, run_cmd=None):
    end = clock() + wait
    while True:
        looked = {shape: leftovers(a, run, run_cmd) for shape, run in runs.items()}
        left = {shape: what for shape, (what, _blind) in looked.items()}
        blind = [shape for shape, (_what, b) in looked.items() if b]
        if not any(left.values()) and not blind:
            rows.ok("nothing of either run is left: folders, storage, instances, credentials, processes")
            return
        if clock() >= end:
            for shape, what in left.items():
                if what:
                    rows.red("left-%s" % shape, "the %s box's run left %s" % (shape, ", ".join(what)))
            for shape in blind:
                rows.unread("left-%s-processes" % shape, "the %s box's run: its processes could not be "
                            "looked for (pgrep)" % shape)
            return
        sleep(1)


def verdict(rows, unread_since, now):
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


def look(a, gatus_token, now=None, ask_fn=ask, post=None, run_cmd=None):
    now = time.time() if now is None else now
    rows = doors_check.Rows()
    stamp = "%d-%s" % (int(now), secrets.token_hex(2))
    runs = {"chat": "selftest-%s-chat" % stamp, "headless": "selftest-%s-headless" % stamp}
    profiles = {"chat": a.chat_profile, "headless": a.headless_profile}
    squid_mark, gw_mark = count_lines(a.squid_log), count_lines(a.gateway_log)
    answered = {}
    for shape in SHAPES:
        lines, error = ask_fn(a.socket, {"kind": "selftest", "profile": profiles[shape],
                                         "conversation": runs[shape], "run": runs[shape]})
        answered[shape] = judge_box(rows, shape, lines, error) is not None
    if answered["chat"]:
        judge_squid_log(rows, runs["chat"], a.squid_log, squid_mark)
    if any(answered.values()):
        judge_gateway_log(rows, {s: r for s, r in runs.items() if answered[s]}, a.gateway_log, gw_mark)
    judge_after(rows, a, runs, run_cmd=run_cmd)
    kind, text, unread_since = verdict(rows, doors_check.load_unread(a.state), now)
    doors_check.save_unread(a.state, unread_since)
    if kind != "hold":
        (post or doors_check.push)(a.push_url, gatus_token, kind == "ok", text)
    return rows.lines() + [("obsidianai-box: %s %s" % (kind, text)).rstrip()]


def parser():
    ap = argparse.ArgumentParser(prog="obsidianai-box-check")
    ap.add_argument("--socket", required=True, help="the box's socket")
    ap.add_argument("--chat-profile", required=True)
    ap.add_argument("--headless-profile", required=True)
    ap.add_argument("--squid-log", required=True)
    ap.add_argument("--gateway-log", required=True)
    ap.add_argument("--logins", required=True, help="squid's file of run names")
    ap.add_argument("--standins", required=True, help="the gateway's map of run stand-ins")
    ap.add_argument("--runs", required=True)
    ap.add_argument("--conversations", required=True)
    ap.add_argument("--instances", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--push-url", required=True)
    ap.add_argument("--push-token-file", required=True)
    return ap


def main(argv):
    a = parser().parse_args(argv)
    with open(a.push_token_file, encoding="utf-8") as fh:
        gatus_token = fh.read().strip()
    for line in look(a, gatus_token):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
