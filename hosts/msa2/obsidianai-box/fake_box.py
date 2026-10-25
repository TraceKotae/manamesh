#!/usr/bin/env python3
"""Stand-ins for the box's three programs, for ./test_launcher.py — never on msa2.

Called as `fake_box.py <role> <the program's own arguments…>` (the tests write a /bin/sh wrapper
per program, so a build sandbox with no /usr/bin/env runs them too):

  virtiofsd  makes the socket its --socket-path names, notes its --shared-dir beside it (so the fake
             guest can find its tree) and its whole command line (so a test can read how it was
             started), and waits
  socat      makes the UNIX-LISTEN socket of its first argument and waits
  monitor    plays a guest: FAKE_SCENARIO says which, FAKE_STREAM_PORT where its job's stream is; its
             command line noted in run/monitor.argv

The scenarios: ok, no-start, leaves, mute, no-poweroff, hangs, long-line, forged-end, fails — and
for a turn (work/turn.json there): turn, which reads its prompt and turn, writes into its tree and
logs a fetch under its run's name to FAKE_SQUID_LOG, and turn-odd, which leaves a link, a hard link,
a fifo and an unreadable file in its tree as well; turn-held answers and then stays, as a CLI held
open by a command it left running does, and turn-held-empty does the same after the empty result a
resumed conversation opens with. A self-test handed a tree writes its out-file.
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
    with open(path + ".dir", "w", encoding="utf-8") as fh:
        fh.write(argv[argv.index("--shared-dir") + 1])
    with open(path + ".argv", "w", encoding="utf-8") as fh:
        json.dump(argv, fh)
    _keep = make_socket(path)
    wait_forever()


def socat(argv):
    path = argv[0].split(":", 1)[1].split(",", 1)[0]
    _keep = make_socket(path)
    wait_forever()


def tree_dir():
    with open("run/virtiofs-tree.sock.dir", encoding="utf-8") as fh:
        return fh.read()


def play_turn(s, scenario):
    """What a turn's job does with its tree, as far as the launcher can tell."""
    with open("work/turn.json", encoding="utf-8") as fh:
        turn = json.load(fh)
    with open("work/prompt.txt", encoding="utf-8") as fh:
        prompt = fh.read()
    with open("work/request.json", encoding="utf-8") as fh:
        run = json.load(fh)["run"]
    tree = tree_dir()
    cwd = os.path.join(tree, turn["cwd"]) if turn["cwd"] else tree
    with open(os.path.join(cwd, "written.md"), "w", encoding="utf-8") as fh:
        fh.write(prompt)
    s.sendall(json.dumps({"type": "system", "subtype": "init", "tools": turn["tools"]}).encode() + b"\n")
    if scenario == "turn-held-empty":
        s.sendall(json.dumps({"type": "result", "subtype": "success", "num_turns": 0,
                              "result": ""}).encode() + b"\n")
    else:
        s.sendall(json.dumps({"type": "result", "subtype": "success", "result": "done"}).encode() + b"\n")
    log = os.environ.get("FAKE_SQUID_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("2026-10-24T09:00:00.000Z %s 172.30.0.1 CONNECT example.org:443 200 "
                     "TCP_TUNNEL/HIER_DIRECT 93.184.215.14:443 100 200\n" % run)
            fh.write("2026-10-24T09:00:01.000Z other-run 172.30.0.1 CONNECT example.net:443 200 "
                     "TCP_TUNNEL/HIER_DIRECT 93.184.215.15:443 100 200\n")
    if scenario == "turn-odd":
        os.symlink("/etc/passwd", os.path.join(cwd, "link"))
        os.link(os.path.join(cwd, "written.md"), os.path.join(cwd, "hard.md"))
        os.mkfifo(os.path.join(cwd, "fifo"))
        secret = os.path.join(cwd, "unreadable.md")
        with open(secret, "w", encoding="utf-8") as fh:
            fh.write("x")
        os.chmod(secret, 0)


def monitor(argv):
    scenario = os.environ.get("FAKE_SCENARIO", "ok")
    port = int(os.environ["FAKE_STREAM_PORT"])
    with open("run/monitor.argv", "w", encoding="utf-8") as fh:
        json.dump(argv, fh)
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
    if os.path.exists("work/turn.json"):
        play_turn(s, scenario)
        if scenario in ("turn-held", "turn-held-empty"):
            wait_forever()
    elif scenario == "long-line":
        s.sendall(b"x" * (2 << 20) + b"\n")
    elif scenario == "forged-end":
        s.sendall(b'{"end":"itself","job":"success exited 0"}\n')
    else:
        for i in range(3):
            s.sendall(json.dumps({"check": "c%d" % i, "state": "ok"}).encode() + b"\n")
        with open("work/request.json", encoding="utf-8") as fh:
            request = json.load(fh)
        if request.get("tree"):
            with open(os.path.join(tree_dir(), "selftest-out.txt"), "w", encoding="utf-8") as fh:
                fh.write(request["run"] + "\n")
    result = "failed exited 1" if scenario in ("fails", "turn-fails") else "success exited 0"
    with open("work/job.exit", "w", encoding="utf-8") as fh:
        fh.write(result + "\n")
    s.close()
    if scenario == "no-poweroff":
        wait_forever()
    sys.exit(0)


if __name__ == "__main__":
    {"virtiofsd": virtiofsd, "socat": socat, "monitor": monitor}[sys.argv[1]](sys.argv[2:])
