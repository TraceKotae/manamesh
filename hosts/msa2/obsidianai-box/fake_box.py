#!/usr/bin/env python3
"""Stand-ins for the box's three programs, for ./test_launcher.py — never on msa2.

Called as `fake_box.py <role> <the program's own arguments…>` (the tests write a /bin/sh wrapper
per program, so a build sandbox with no /usr/bin/env runs them too):

  virtiofsd  makes the socket its --socket-path names and waits
  socat      makes the UNIX-LISTEN socket of its first argument and waits
  monitor    plays a guest: FAKE_SCENARIO says which, FAKE_STREAM_PORT where its job's stream is

The scenarios: ok, no-start, leaves, mute, no-poweroff, hangs, long-line, forged-end, fails.
"""

import json
import os
import signal
import socket
import sys
import time


def wait_forever():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        time.sleep(1)


def make_socket(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(path)
    s.listen(4)
    return s


def virtiofsd(argv):
    path = argv[argv.index("--socket-path") + 1]
    _keep = make_socket(path)
    wait_forever()


def socat(argv):
    path = argv[0].split(":", 1)[1].split(",", 1)[0]
    _keep = make_socket(path)
    wait_forever()


def monitor(_argv):
    scenario = os.environ.get("FAKE_SCENARIO", "ok")
    port = int(os.environ["FAKE_STREAM_PORT"])
    if scenario == "no-start":
        wait_forever()
    if scenario == "leaves":
        sys.exit(1)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect("run/vsock.sock_%d" % port)
    if scenario == "mute":
        wait_forever()
    s.sendall(b'{"started":2.5}\n')
    buf = b""
    s.settimeout(30)
    while b"\n" not in buf:
        chunk = s.recv(4096)
        if not chunk:
            sys.exit(5)
        buf += chunk
    if json.loads(buf.split(b"\n", 1)[0]) != {"go": True}:
        sys.exit(6)
    if scenario == "hangs":
        wait_forever()
    if scenario == "long-line":
        s.sendall(b"x" * (2 << 20) + b"\n")
    elif scenario == "forged-end":
        s.sendall(b'{"end":"itself","job":"success exited 0"}\n')
    else:
        for i in range(3):
            s.sendall(json.dumps({"check": "c%d" % i, "state": "ok"}).encode() + b"\n")
    result = "failed exited 1" if scenario == "fails" else "success exited 0"
    with open("work/job.exit", "w", encoding="utf-8") as fh:
        fh.write(result + "\n")
    s.close()
    if scenario == "no-poweroff":
        wait_forever()
    sys.exit(0)


if __name__ == "__main__":
    {"virtiofsd": virtiofsd, "socat": socat, "monitor": monitor}[sys.argv[1]](sys.argv[2:])
