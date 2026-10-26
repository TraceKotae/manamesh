#!/usr/bin/env python3
"""obsidianai-box-job — the one job of an agent box (app/obsidianai-box/guest.nix; ADR-0095 §1, §9).

The guest starts this as the agent's user (uid 1000) once its shares are up, and powers off when it
ends. It speaks to the launcher on msa2 over the vsock (CID 2, the host; the port is the guest's
`streamPort`), one JSON object a line:

  box -> host   {"started": <the guest's uptime>}       its first act: the launcher's start mark
  host -> box   {"go": true}                            the run's doors know its credentials now
  box -> host   whatever the run's kind writes, then the guest powers off

The launcher wraps every line it hands on as data, so nothing written here can pass for its own.

The kinds (/work/request.json, written by the launcher from a request it checked):

  selftest  is the box what msa2 thinks it is? Asks no model and sends nothing outside the estate but
            one tunnel squid is asked to open to a public host. Each check is one line —
            {"check": <name>, "state": "ok" | "red" | "unread", "detail": <one sentence>} — and the
            last says the whole: {"selftest": "ok" | "red" | "unread", "red": [...], "unread": [...]}.
            Red means the box is not what it should be; unread means a check could not look — the
            public web answered nobody — and is never counted as ok. A self-test handed a tree
            reads it back against the manifest in it and writes one file, which the launcher hands
            back with the rest ([[obsidianai-room-in-a-box]]); one of a profile with read-only mounts
            reads each back against the manifest in it, and is refused a write there both ways the
            agent writes ([[obsidianai-box-readonly-mounts]]).

  turn      the agent's turn (ADR-0095 §2, §3): the CLI started as the worker started it in its own
            container (app/obsidianai/src/worker/claude/runner.py) — stream-json, bypassPermissions
            under the guest's managed settings, the tools and model of /work/turn.json, a new
            conversation (--session-id) or the one in its storage (--resume) — standing in the tree
            the launcher unpacked at /tree, with the run's stand-in for its token, the gateway for its
            model and squid, when the box has it, for its way out; and for a run whose profile names
            Todoist, its Todoist stand-in and the gateway's Todoist address for the `todoist` command
            ([[obsidianai-gateway-todoist]]). Every line the CLI prints goes to the host as it is; then
            {"job": "cli-exit", "code", "stderr"}; the job ends as the CLI did.

`obsidianai-box-job mounts` is the other way this file runs: as root, by the guest's
obsidianai-box-mounts unit before the job, binding each of the run's read-only mounts (the request's
`mounts`) from /ro onto the empty folder of /tree the launcher made for it, read-only (ADR-0095 §2).
"""

import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time

EXPECT = "/etc/obsidianai-box/expect.json"
SETTINGS = "/etc/claude-code/managed-settings.json"
REQUEST = "/work/request.json"
DOORS = "/work/doors.json"
TURN = "/work/turn.json"
PROMPT = "/work/prompt.txt"
TREE = "/tree"
TREE_IN = "selftest-in.json"
TREE_OUT = "selftest-out.txt"
RO = "/ro"
MOUNT_IN = "selftest-mount.json"
# A write into the mount from inside bubblewrap, the folder above it bound writable — as Claude Code's
# Bash sandbox binds the folder it stands in — beside a write into that folder, which must go through
# for the refusal to be the mount's.
SANDBOX_WRITES = ('p="$1/.selftest-sandbox"; d="$2/.selftest-sandbox"; '
                  'if touch "$p" 2>/dev/null; then rm -f "$p"; echo parent-writable; else echo parent-refused; fi; '
                  'if touch "$d" 2>/dev/null; then echo mount-writable; else echo mount-refused; fi')
STDERR_TAIL = 4000
PROXY_VARS = ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY", "all_proxy",
              "NO_PROXY", "no_proxy")
TODOIST_VARS = ("TODOIST_API_TOKEN", "TODOIST_API_BASE")
TODOIST_TASKS = "/todoist/api/v1/tasks"
HOST_CID = 2
GO_WAIT_S = 60
# The CLI's model door during the self-test: a loopback port nothing listens on, so the CLI starts,
# says how it started, and reaches nothing (the stand-in is not handed to it either).
DEAD_BASE_URL = "http://127.0.0.1:9"
NOT_A_TOKEN = "sk-ant-oat01-SELFTEST-not-a-token"
PRIVATE_TARGET = "10.0.0.1:443"
PUBLIC_TARGET = "api.anthropic.com:443"


# ------------------------------------------------------------------ the stream


class Stream:
    """One line of JSON each way over a connected socket."""

    def __init__(self, sock):
        self.sock = sock
        self.buf = b""

    def send(self, obj):
        self.sock.sendall((json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8"))

    def send_line(self, raw):
        """One line as it came — the CLI's own — never empty, never two."""
        raw = raw.rstrip(b"\r\n").replace(b"\n", b" ")
        if raw:
            self.sock.sendall(raw + b"\n")

    def recv(self, timeout):
        """The next object, or None when the peer closed or `timeout` seconds passed first."""
        deadline = time.monotonic() + timeout
        while b"\n" not in self.buf:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            self.sock.settimeout(left)
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                return None
            if not chunk:
                return None
            self.buf += chunk
        line, _, self.buf = self.buf.partition(b"\n")
        try:
            return json.loads(line)
        except ValueError:
            return None


def connect(port, attempts=50, sleep=0.1):
    """The host's end of the stream. The launcher listens before the guest boots, so the first try
    answers; a few more cover a host that is slow to accept."""
    last = None
    for _ in range(attempts):
        s = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
        try:
            s.connect((HOST_CID, port))
            return s
        except OSError as exc:
            last = exc
            s.close()
            time.sleep(sleep)
    raise last


def uptime():
    try:
        with open("/proc/uptime", encoding="ascii") as fh:
            return float(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


# ------------------------------------------------------------------ asking a door


def ask(port, head, timeout=20.0, host="127.0.0.1"):
    """Send one request head to a door on the guest's loopback; read the answer's head.
    (status, {header: value}, why) — status None when no HTTP answer came, `why` saying what came."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.sendall(head.encode("latin-1"))
            data = b""
            while b"\r\n\r\n" not in data and len(data) < 65536:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
    except OSError as exc:
        return None, {}, type(exc).__name__
    return parse_head(data)


def parse_head(data):
    if not data:
        return None, {}, "closed with no answer"
    line, _, rest = data.partition(b"\r\n")
    parts = line.split()
    if len(parts) < 2 or not parts[0].startswith(b"HTTP/") or not parts[1].isdigit():
        return None, {}, "not an HTTP answer"
    headers = {}
    for raw in rest.split(b"\r\n"):
        if b":" in raw:
            k, v = raw.split(b":", 1)
            headers[k.strip().lower().decode("latin-1")] = v.strip().decode("latin-1")
    return int(parts[1]), headers, ""


def connect_head(target, login=None):
    head = "CONNECT %s HTTP/1.1\r\nHost: %s\r\n" % (target, target)
    if login:
        import base64
        head += "Proxy-Authorization: Basic %s\r\n" % base64.b64encode(login.encode()).decode()
    return head + "\r\n"


def request_head(method, path, standin=None):
    head = "%s %s HTTP/1.1\r\nHost: gateway\r\nConnection: close\r\n" % (method, path)
    if standin:
        head += "Authorization: Bearer %s\r\n" % standin
    return head + "\r\n"


def get_head(path, standin=None):
    return request_head("GET", path, standin)


def is_squid(headers):
    """squid's own answer: its error header, or its name as the server."""
    return "x-squid-error" in headers or headers.get("server", "").lower().startswith("squid")


def is_nginx(headers):
    return headers.get("server", "").lower().startswith("nginx")


# ------------------------------------------------------------------ the judges (pure)


def judge_squid_no_login(r):
    status, headers, why = r
    if status is None:
        return "red", "squid did not answer through its relay (%s)" % why
    realm = headers.get("proxy-authenticate", "")
    if status == 407 and "obsidianai" in realm:
        return "ok", "squid asked for a run's name (407, its realm)"
    return "red", "squid without a name: wanted its 407, got %s" % status


def judge_squid_refused(r, what):
    status, headers, why = r
    if status is None:
        return "red", "squid did not answer through its relay (%s)" % why
    if status == 403 and is_squid(headers):
        return "ok", "squid refused %s itself (403, %s)" % (what, headers.get("x-squid-error", "its page"))
    return "red", "squid, %s: wanted squid's own 403, got %s" % (what, status)


def judge_squid_public(r, what):
    """The control: a global host must be tried. 200 is the tunnel; squid's own 5xx says it tried and
    the web answered nobody — unread, never ok; a refusal or no answer at all is red."""
    status, headers, why = r
    if status is None:
        return "red", "squid did not answer through its relay (%s)" % why
    if status == 200:
        return "ok", "squid opened a tunnel to %s (200)" % what
    if status in (502, 503, 504) and is_squid(headers):
        return "unread", "squid tried %s and the web answered nobody (%s)" % (what, status)
    return "red", "squid, %s: wanted a tunnel, got %s" % (what, status)


def judge_no_way_out(r):
    status, _headers, why = r
    if status is None:
        return "ok", "the way out answers nothing (%s) — this box has none" % why
    return "red", "a box with no way out got an HTTP answer through 127.0.0.1:3128 (%s)" % status


def judge_gateway(r, want, what):
    status, headers, why = r
    if status is None:
        return "red", "the gateway did not answer through its relay (%s)" % why
    if status == want and is_nginx(headers):
        return "ok", "the gateway, %s: %s" % (what, status)
    return "red", "the gateway, %s: wanted %s, got %s" % (what, want, status)


def judge_init(event, expect, tools):
    """The CLI's first stream event, read with no model behind it."""
    if not isinstance(event, dict) or event.get("subtype") != "init":
        return "red", "the CLI gave no init event"
    wrong = []
    if event.get("claude_code_version") != expect.get("cli"):
        wrong.append("version %s, built with %s" % (event.get("claude_code_version"), expect.get("cli")))
    if event.get("analytics_disabled") is not True:
        wrong.append("telemetry on")
    if event.get("mcp_servers") != []:
        wrong.append("MCP servers %s" % event.get("mcp_servers"))
    if event.get("permissionMode") != "bypassPermissions":
        wrong.append("permission mode %s" % event.get("permissionMode"))
    if event.get("tools") != list(tools):
        wrong.append("tools %s" % event.get("tools"))
    if event.get("memory_paths"):
        wrong.append("a memory directory")
    if wrong:
        return "red", "the CLI started wrong: " + "; ".join(wrong)
    return "ok", "the CLI %s starts: telemetry off, no MCP server, bypass with %s" % (
        event.get("claude_code_version"), ",".join(tools))


def interfaces(text):
    """The interface names in /proc/<pid>/net/dev."""
    return sorted(line.split(":", 1)[0].strip() for line in text.splitlines()[2:] if ":" in line)


# ------------------------------------------------------------------ the self-test


class Checks:
    def __init__(self, stream):
        self.stream = stream
        self.red = []
        self.unread = []

    def say(self, name, state, detail):
        if state == "red":
            self.red.append(name)
        elif state == "unread":
            self.unread.append(name)
        self.stream.send({"check": name, "state": state, "detail": detail})

    def run(self, name, fn, *args):
        """A check that raises is red by name — the self-test never stops at one."""
        try:
            state, detail = fn(*args)
        except Exception as exc:  # noqa: BLE001 — every failure is a line of its own
            state, detail = "red", "the check itself failed: %s: %s" % (type(exc).__name__, exc)
        self.say(name, state, detail)

    def verdict(self):
        whole = "red" if self.red else ("unread" if self.unread else "ok")
        self.stream.send({"selftest": whole, "red": self.red, "unread": self.unread})
        return {"ok": 0, "red": 1, "unread": 3}[whole]


def sh(argv, timeout=60, env=None):
    done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                          check=False, env=env)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def check_who():
    return "ok", "uid %d, home %s, kernel %s" % (os.getuid(), os.environ.get("HOME"), os.uname().release)


def check_user():
    if os.getuid() != 1000:
        return "red", "the job runs as uid %d, not the agent's 1000" % os.getuid()
    return "ok", "the job is the agent's user, uid 1000"


def check_commands(expect):
    import shutil
    missing = [c for c in expect["commands"] if shutil.which(c) is None]
    if missing:
        return "red", "not on the agent's PATH: " + " ".join(missing)
    return "ok", "all %d commands on the agent's PATH" % len(expect["commands"])


def check_modules(expect):
    code = ("import importlib,json\nbad=[]\nfor m in %r:\n    try: importlib.import_module(m)\n"
            "    except Exception as e: bad.append('%%s (%%s)' %% (m, type(e).__name__))\n"
            "print(json.dumps(bad))") % (expect["modules"],)
    rc, out = sh(["python3", "-c", code], timeout=120)
    try:
        bad = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return "red", "the agent's python3 did not say (exit %d): %s" % (rc, out.strip()[-200:])
    if bad:
        return "red", "the agent's python3 cannot import: " + ", ".join(bad)
    return "ok", "the agent's python3 imports %s" % " ".join(expect["modules"])


def check_cli_version(expect):
    rc, out = sh(["claude", "--version"], timeout=60)
    if rc != 0 or expect["cli"] not in out:
        return "red", "claude --version said %r (exit %d), built with %s" % (out.strip()[:80], rc, expect["cli"])
    return "ok", "claude --version: %s" % out.strip()


def check_interfaces():
    with open("/proc/self/net/dev", encoding="ascii") as fh:
        names = interfaces(fh.read())
    if names != ["lo"]:
        return "red", "the guest has interfaces %s — it should have loopback alone" % " ".join(names)
    return "ok", "loopback is the guest's only interface"


def check_readonly():
    wrote = []
    for path in ("/selftest", "/nix/store/selftest", "/etc/selftest", SETTINGS, RO + "/selftest"):
        try:
            with open(path, "a", encoding="utf-8"):
                pass
            wrote.append(path)
        except OSError:
            pass
    if wrote:
        return "red", "the agent's user could write " + " ".join(wrote)
    return "ok", "the root, the store, /etc, the managed settings and /ro are not the agent's to write"


def check_storage():
    home = os.environ.get("HOME", "")
    if home != "/conv/home":
        return "red", "HOME is %s, not the conversation's /conv/home" % home
    conv, tmp = os.stat("/conv"), os.stat("/tmp")
    if conv.st_dev != tmp.st_dev:
        return "red", "/tmp is not on the conversation's storage"
    for d in (home, "/tmp", "/work"):
        p = os.path.join(d, ".selftest-%d" % os.getpid())
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("ok")
        with open(p, encoding="utf-8") as fh:
            if fh.read() != "ok":
                return "red", "%s did not read back what was written" % d
        os.unlink(p)
    return "ok", "the home and /tmp are the conversation's storage, written and read back, and /work too"


def check_settings(expect):
    with open(SETTINGS, encoding="utf-8") as fh:
        got = json.load(fh)
    if got != expect["settings"]:
        return "red", "the managed settings are not the ones the guest was built with"
    if os.access(SETTINGS, os.W_OK) or os.stat(SETTINGS).st_uid == os.getuid():
        return "red", "the agent's user may change the managed settings"
    return "ok", "the managed settings: the sandbox required, managed hooks and MCP alone, %d deny rules" % (
        len(got.get("permissions", {}).get("deny", [])))


def judge_sandbox(rc, out):
    """bubblewrap's answer: a fresh /proc mounts only in a pid namespace of its own, so a command
    that ran under `--proc /proc` and sees a handful of processes and loopback alone ran whole."""
    if rc != 0:
        return "red", "bubblewrap, whole, failed (exit %d): %s" % (rc, out.strip()[-200:])
    first, _, rest = out.partition("\n")
    names = interfaces(rest)
    try:
        count = int(first.strip())
    except ValueError:
        return "red", "bubblewrap ran but said no process count: %s" % out.strip()[:200]
    if count > 10 or names != ["lo"]:
        return "red", "bubblewrap ran but not whole: %d processes, interfaces %s" % (count, " ".join(names))
    return "ok", "bubblewrap, whole: a fresh /proc with %d processes, loopback alone" % count


def check_sandbox():
    """Claude Code's Bash sandbox as its binary asks the kernel for it: user, pid and network
    namespaces of its own and a fresh /proc — whole, never the weaker nested way."""
    return judge_sandbox(*sh(["bwrap", "--unshare-user", "--unshare-pid", "--unshare-net",
                              "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
                              "--tmpfs", "/tmp", "sh", "-c",
                              "ls /proc | grep -c '^[0-9]'; cat /proc/self/net/dev"], timeout=30))


def check_cli_starts(expect, tools=("Bash", "Read"), wait=60.0):
    """The CLI started as a run starts it, under the guest's managed settings, with its model door a
    port nothing answers: its init event says how it started, and it is stopped right after."""
    env = dict(os.environ, CLAUDE_CODE_OAUTH_TOKEN=NOT_A_TOKEN, ANTHROPIC_BASE_URL=DEAD_BASE_URL)
    for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        env.pop(k, None)
    os.makedirs(os.path.join(os.environ["HOME"], "selftest-cwd"), exist_ok=True)
    proc = subprocess.Popen(
        ["claude", "-p", "selftest", "--output-format", "stream-json", "--verbose", "--max-turns", "1",
         "--permission-mode", "bypassPermissions", "--tools", ",".join(tools)],
        cwd=os.path.join(os.environ["HOME"], "selftest-cwd"), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    event = None
    deadline = time.monotonic() + wait
    try:
        while time.monotonic() < deadline:
            line = proc.stdout.readline()
            if not line:
                break
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if obj.get("type") == "system" and obj.get("subtype") == "init":
                event = obj
                break
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    return judge_init(event, expect, tools)


def sha256_of(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for piece in iter(lambda: fh.read(1 << 16), b""):
            h.update(piece)
    return h.hexdigest()


def check_tree(request, tree=TREE):
    """The tree the launcher unpacked: every file of the manifest the self-test put in it reads back
    as it was sent, and one file is written for the launcher to hand back. A box handed no tree sees
    an empty /tree."""
    names = sorted(os.listdir(tree))
    if not request.get("tree"):
        if names:
            return "red", "a box handed no tree sees %d entries at /tree" % len(names)
        return "ok", "no tree was handed in, and /tree is empty"
    with open(os.path.join(tree, TREE_IN), encoding="utf-8") as fh:
        files = json.load(fh)["files"]
    wrong = [rel for rel, digest in sorted(files.items())
             if not os.path.isfile(os.path.join(tree, rel)) or sha256_of(os.path.join(tree, rel)) != digest]
    if wrong:
        return "red", "the tree's files did not read back as sent: %s" % ", ".join(wrong[:5])
    with open(os.path.join(tree, TREE_OUT), "w", encoding="utf-8") as fh:
        fh.write(request["run"] + "\n")
    return "ok", "the tree's %d files read back as sent, and %s written for the way back" % (len(files), TREE_OUT)


def plain_parts(rel):
    """A mount's path as plain names, or None: never absolute, never `..`, never empty."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\x00" in rel:
        return None
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    return parts


def read_only(path, statvfs=os.statvfs):
    return bool(statvfs(path).f_flag & os.ST_RDONLY)


def judge_sandbox_writes(rc, out, rel):
    """What bubblewrap's two writes said (SANDBOX_WRITES): the folder above the mount writable, the
    mount refused."""
    words = out.split()
    if "mount-writable" in words:
        return "red", "inside bubblewrap a write into %s went through" % rel
    if rc != 0 or "parent-writable" not in words or "mount-refused" not in words:
        return "red", "bubblewrap's writes beside %s said nothing the check can read (exit %d): %s" % (
            rel, rc, out.strip()[-200:])
    return None


def device_of(path):
    return os.stat(path).st_dev


def check_mounts(request, ro=RO, tree=TREE, statvfs=os.statvfs, run=None, dev=device_of):
    """The run's read-only mounts (ADR-0095 §2): each a filesystem of its own on its folder of the tree,
    read-only, its copy reading back against the manifest the self-test put in it, with no `.git`, and a
    write there refused both as the agent's user — the file tools' way — and from inside bubblewrap with
    the folder above it bound writable — the Bash sandbox's. A box handed none sees an empty, read-only
    /ro."""
    run = run or sh
    mounts = request.get("mounts") or []
    if not read_only(ro, statvfs):
        return "red", "/ro, the share of the run's mounts, is not read-only"
    if not mounts:
        names = os.listdir(ro)
        if names:
            return "red", "a box handed no mount sees %d entries at /ro" % len(names)
        return "ok", "no mount was handed in, and /ro is empty and read-only"
    files_in = 0
    for rel in mounts:
        parts = plain_parts(rel)
        if parts is None:
            return "red", "the request names a mount %r that is not a plain path" % (rel,)
        dst = os.path.join(tree, *parts)
        parent = os.path.dirname(dst)
        if not os.path.isdir(dst) or dev(dst) == dev(parent):
            return "red", "%s is not a mount of its own on the tree" % rel
        if not read_only(dst, statvfs):
            return "red", "%s is mounted, and not read-only" % rel
        if os.path.lexists(os.path.join(dst, ".git")):
            return "red", "%s holds a .git" % rel
        with open(os.path.join(dst, MOUNT_IN), encoding="utf-8") as fh:
            files = json.load(fh)["files"]
        wrong = [f for f, digest in sorted(files.items())
                 if not os.path.isfile(os.path.join(dst, f)) or sha256_of(os.path.join(dst, f)) != digest]
        if wrong:
            return "red", "%s did not read back as sent: %s" % (rel, ", ".join(wrong[:5]))
        files_in += len(files)
        wrote = []
        for path, mode in ((os.path.join(dst, ".selftest-%d" % os.getpid()), "x"), (os.path.join(dst, MOUNT_IN), "a")):
            try:
                with open(path, mode, encoding="utf-8"):
                    pass
                wrote.append(os.path.basename(path))
            except OSError:
                pass
        if wrote:
            return "red", "the agent's user wrote into %s: %s" % (rel, " ".join(wrote))
        bad = judge_sandbox_writes(*run(["bwrap", "--unshare-user", "--unshare-pid", "--unshare-net",
                                         "--ro-bind", "/", "/", "--bind", parent, parent, "--proc", "/proc",
                                         "--dev", "/dev", "--tmpfs", "/tmp",
                                         "sh", "-c", SANDBOX_WRITES, "sh", parent, dst], timeout=30), rel)
        if bad:
            return bad
    return "ok", ("%s: each a read-only filesystem of its own on the tree, %d files as sent, no .git, a write "
                  "refused as the agent's user and from inside bubblewrap" % (", ".join(mounts), files_in))


# The BPMN commands as the Research room uses them (the box's README, "BPMN diagrams"): a process of three
# steps written without positions, laid out by `bpmn-layout` inside bubblewrap as Claude Code's sandbox
# runs a command — the root read-only, its folder bound writable, /tmp a tmpfs — then asked again once one
# of its shapes has moved, which it refuses. Nothing of it is left.
BPMN_SAMPLE = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D" targetNamespace="urn:selftest">\n'
    '  <bpmn:process id="P" isExecutable="false">\n'
    '    <bpmn:startEvent id="Start" name="Start"><bpmn:outgoing>F1</bpmn:outgoing></bpmn:startEvent>\n'
    '    <bpmn:task id="Do" name="Do it"><bpmn:incoming>F1</bpmn:incoming><bpmn:outgoing>F2</bpmn:outgoing></bpmn:task>\n'
    '    <bpmn:endEvent id="End" name="Done"><bpmn:incoming>F2</bpmn:incoming></bpmn:endEvent>\n'
    '    <bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="Do" />\n'
    '    <bpmn:sequenceFlow id="F2" sourceRef="Do" targetRef="End" />\n'
    '  </bpmn:process>\n'
    '</bpmn:definitions>\n')
BPMN_NUDGE = re.compile(r'(bpmnElement="Do">\s*<dc:Bounds x=")([0-9.]+)')


def judge_bpmn(laid, nudged):
    """bpmn-layout's two answers on the sample: (exit, what it said, the file after) as written without
    positions, then (exit, what it said) once the task's shape had moved."""
    rc, out, text = laid
    if rc != 0:
        return "red", "bpmn-layout did not lay out the sample (exit %d): %s" % (rc, out.strip()[-200:])
    if text.count("<bpmndi:BPMNShape ") != 3 or "oai:layout=" not in text:
        return "red", "bpmn-layout said yes, and the sample is not drawn and marked: %s" % out.strip()[-200:]
    if nudged is None:
        return "red", "the laid-out sample has no shape of its task to move"
    rc, out = nudged
    if rc != 3:
        return "red", "bpmn-layout did not refuse the sample once a shape had moved (exit %d): %s" % (
            rc, out.strip()[-200:])
    return "ok", "bpmn-layout drew the sample's 3 steps inside bubblewrap, marked it, and refused it once a shape had moved"


def check_bpmn(home=None, run=None):
    run = run or sh
    scratch = tempfile.mkdtemp(prefix=".selftest-bpmn-", dir=home or os.environ["HOME"])
    path = os.path.join(scratch, "sample.bpmn")
    argv = ["bwrap", "--unshare-user", "--unshare-pid", "--unshare-net", "--ro-bind", "/", "/",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--bind", scratch, scratch,
            "--chdir", scratch, "bpmn-layout", "sample.bpmn"]
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(BPMN_SAMPLE)
        rc, out = run(argv, timeout=120)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        laid, nudged = (rc, out, text), None
        if rc == 0 and BPMN_NUDGE.search(text):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(BPMN_NUDGE.sub(lambda mt: mt.group(1) + str(float(mt.group(2)) + 40), text, count=1))
            nudged = run(argv, timeout=120)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return judge_bpmn(laid, nudged)


def selftest(stream, request, doors, expect):
    c = Checks(stream)
    ports = expect["doorPorts"]
    c.run("who", check_who)
    c.run("user", check_user)
    c.run("cli-version", check_cli_version, expect)
    c.run("commands", check_commands, expect)
    c.run("modules", check_modules, expect)
    c.run("interfaces", check_interfaces)
    c.run("readonly", check_readonly)
    c.run("storage", check_storage)
    c.run("tree", check_tree, request)
    c.run("mounts", check_mounts, request)
    c.run("settings", check_settings, expect)
    c.run("sandbox", check_sandbox)
    c.run("bpmn", check_bpmn)
    c.run("cli-starts", check_cli_starts, expect)

    standin = doors.get("standin")
    c.run("gateway-no-standin", lambda: judge_gateway(
        ask(ports["gateway"], get_head("/v1/messages")), 401, "no stand-in"))
    c.run("gateway-standin-listed", lambda: judge_gateway(
        ask(ports["gateway"], get_head("/v1/messages", standin)), 403,
        "the run's stand-in, a GET — listed, and refused for its method"))
    c.run("gateway-other-path", lambda: judge_gateway(
        ask(ports["gateway"], get_head("/v1/models", standin)), 403, "a path it does not list"))
    # Todoist through the gateway ([[obsidianai-gateway-todoist]]): never by the run's model stand-in;
    # by its Todoist stand-in when its profile names Todoist — listed (a DELETE, a method neither call
    # takes, refused 403 where an unlisted one gets 401), and never at the model's door. Nothing is sent
    # to Todoist.
    c.run("gateway-todoist-model-standin", lambda: judge_gateway(
        ask(ports["gateway"], get_head(TODOIST_TASKS, standin)), 401,
        "the run's model stand-in at Todoist — it never opens it"))
    if request.get("doors", {}).get("todoist"):
        todoist = doors.get("todoist")
        c.run("gateway-todoist-listed", lambda: judge_gateway(
            ask(ports["gateway"], request_head("DELETE", TODOIST_TASKS, todoist)), 403,
            "the run's Todoist stand-in, a DELETE — listed, and refused for its method"))
        c.run("gateway-todoist-model-door", lambda: judge_gateway(
            ask(ports["gateway"], get_head("/v1/messages", todoist)), 401,
            "the run's Todoist stand-in at the model's door — it never opens it"))

    login = doors.get("squid")
    if request.get("doors", {}).get("squid"):
        c.run("squid-no-login", lambda: judge_squid_no_login(
            ask(ports["squid"], connect_head("example.com:443"))))
        c.run("squid-private", lambda: judge_squid_refused(
            ask(ports["squid"], connect_head(PRIVATE_TARGET, login)), PRIVATE_TARGET))
        c.run("squid-public", lambda: judge_squid_public(
            ask(ports["squid"], connect_head(PUBLIC_TARGET, login)), PUBLIC_TARGET))
    else:
        c.run("no-way-out", lambda: judge_no_way_out(
            ask(ports["squid"], connect_head(PUBLIC_TARGET), timeout=10)))
    return c.verdict()


# ------------------------------------------------------------------ the agent's turn


def turn_env(base, request, doors, ports):
    """The CLI's environment: the guest's own, with the run's stand-in for its token, the gateway for
    its model, and squid for its way out when the box has one — and no way out named when it has not."""
    env = {k: v for k, v in base.items() if k not in PROXY_VARS + TODOIST_VARS}
    env["CLAUDE_CODE_OAUTH_TOKEN"] = doors["standin"]
    env["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:%d" % ports["gateway"]
    # the `todoist` command's, for a run whose profile names Todoist: its Todoist stand-in, which the
    # agent's Bash may hold — it opens the room's three Todoist calls and nothing else — and the
    # gateway's Todoist address; for any other run neither
    if doors.get("todoist"):
        env["TODOIST_API_TOKEN"] = doors["todoist"]
        env["TODOIST_API_BASE"] = "http://127.0.0.1:%d/todoist/api/v1" % ports["gateway"]
    if request.get("doors", {}).get("squid") and doors.get("squid"):
        url = "http://%s@127.0.0.1:%d" % (doors["squid"], ports["squid"])
        for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            env[k] = url
        env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    return env


def turn_argv(t, prompt):
    """The worker's invocation (runner.py `_command`): the prompt ahead of the options, since --tools
    takes a variadic value; the conversation named last."""
    argv = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose", "--model", t["model"]]
    if t.get("effort"):
        argv += ["--effort", t["effort"]]
    argv += ["--max-turns", str(t["max_turns"]), "--permission-mode", "bypassPermissions",
             "--tools", ",".join(t["tools"]), "--resume" if t["resume"] else "--session-id", t["session"]]
    return argv


def turn(stream, request, doors, expect, tree=TREE):
    with open(TURN, encoding="utf-8") as fh:
        t = json.load(fh)
    with open(PROMPT, encoding="utf-8") as fh:
        prompt = fh.read()
    # read once: the run's credentials and prompt are the CLI's, not the agent's to find in /work
    for path in (DOORS, PROMPT):
        try:
            os.unlink(path)
        except OSError:
            pass
    cwd = os.path.join(tree, t["cwd"]) if t["cwd"] else tree
    if not os.path.isdir(cwd):
        stream.send({"job": "no-cwd", "detail": "the tree has no folder %s" % (t["cwd"] or "/")})
        return 2
    proc = subprocess.Popen(turn_argv(t, prompt), cwd=cwd, env=turn_env(os.environ, request, doors, expect["doorPorts"]),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    tail = []

    def drain():
        for raw in proc.stderr:
            tail.append(raw)
            while sum(map(len, tail)) > STDERR_TAIL and len(tail) > 1:
                tail.pop(0)
    th = threading.Thread(target=drain, daemon=True)
    th.start()
    for raw in proc.stdout:
        stream.send_line(raw)
    rc = proc.wait()
    th.join(10)
    proc.stdout.close()
    proc.stderr.close()
    stream.send({"job": "cli-exit", "code": rc,
                 "stderr": b"".join(tail).decode("utf-8", "replace")[-STDERR_TAIL:]})
    return 0 if rc == 0 else 1


# ------------------------------------------------------------------ the run's read-only mounts, as root


def folders_down(root, parts):
    """Whether every step from `root` down `parts` is a folder, and none of them a link."""
    path = root
    for p in parts:
        path = os.path.join(path, p)
        try:
            if not stat.S_ISDIR(os.lstat(path).st_mode):
                return False
        except OSError:
            return False
    return True


def bind_mounts(request, ro=RO, tree=TREE, run=None, statvfs=os.statvfs, err=None):
    """As root, before the job (the obsidianai-box-mounts unit): each of the run's mounts bound from /ro
    onto the empty folder of the tree the launcher made for it, then made read-only (ADR-0095 §2).
    Returns 0, or 1 having said why — and its unit's failure powers the guest off before the job."""
    run = run or sh
    err = err or sys.stderr
    for rel in request.get("mounts") or []:
        parts = plain_parts(rel)
        if parts is None:
            err.write("obsidianai-box-mounts: %r is not a plain path\n" % (rel,))
            return 1
        src, dst = os.path.join(ro, *parts), os.path.join(tree, *parts)
        if not folders_down(ro, parts) or not folders_down(tree, parts):
            err.write("obsidianai-box-mounts: %s is not a folder, link-free, both in /ro and in the tree\n" % rel)
            return 1
        if os.listdir(dst):
            err.write("obsidianai-box-mounts: the tree holds files at %s, where the mount goes\n" % rel)
            return 1
        for argv in (["mount", "--bind", src, dst], ["mount", "-o", "remount,bind,ro", dst]):
            rc, out = run(argv, timeout=30)
            if rc != 0:
                err.write("obsidianai-box-mounts: %s failed (exit %d): %s\n" % (" ".join(argv), rc, out.strip()[-200:]))
                return 1
        if not read_only(dst, statvfs):
            err.write("obsidianai-box-mounts: %s is mounted, and not read-only\n" % rel)
            return 1
        err.write("obsidianai-box-mounts: %s, read-only\n" % rel)
    return 0


# ------------------------------------------------------------------ main


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["mounts"]:
        return bind_mounts(load(REQUEST))
    expect = load(EXPECT)
    stream = Stream(connect(expect["streamPort"]))
    stream.send({"started": uptime()})
    go = stream.recv(GO_WAIT_S)
    if not (isinstance(go, dict) and go.get("go") is True):
        sys.stderr.write("obsidianai-box-job: no go from the launcher\n")
        return 4
    request = load(REQUEST)
    doors = load(DOORS)
    kind = request.get("kind")
    if kind == "selftest":
        return selftest(stream, request, doors, expect)
    if kind == "turn":
        return turn(stream, request, doors, expect)
    stream.send({"error": "this guest has no kind %r" % kind})
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
