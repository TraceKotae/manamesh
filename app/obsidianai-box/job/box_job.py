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
            back with the rest ([[obsidianai-room-in-a-box]]).

  turn      the agent's turn (ADR-0095 §2, §3): the CLI started as the worker started it in its own
            container (app/obsidianai/src/worker/claude/runner.py) — stream-json, bypassPermissions
            under the guest's managed settings, the tools and model of /work/turn.json, a new
            conversation (--session-id) or the one in its storage (--resume) — standing in the tree
            the launcher unpacked at /tree, with the run's stand-in for its token, the gateway for its
            model and squid, when the box has it, for its way out; and for a run whose profile names
            Todoist, its Todoist stand-in and the gateway's Todoist address for the `todoist` command
            ([[obsidianai-gateway-todoist]]). Every line the CLI prints goes to the host as it is; then
            {"job": "cli-exit", "code", "stderr"}; the job ends as the CLI did.
"""

import json
import os
import socket
import subprocess
import sys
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
    for path in ("/selftest", "/nix/store/selftest", "/etc/selftest", SETTINGS):
        try:
            with open(path, "a", encoding="utf-8"):
                pass
            wrote.append(path)
        except OSError:
            pass
    if wrote:
        return "red", "the agent's user could write " + " ".join(wrote)
    return "ok", "the root, the store, /etc and the managed settings are not the agent's to write"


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
    c.run("settings", check_settings, expect)
    c.run("sandbox", check_sandbox)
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


# ------------------------------------------------------------------ main


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main():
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
    sys.exit(main())
