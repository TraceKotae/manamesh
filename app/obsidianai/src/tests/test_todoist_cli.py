"""The `todoist` command's way to Todoist — hermetic: a stand-in proxy on loopback records what the
command sends, and nothing leaves the machine.

In the agent's box the command runs inside Claude Code's Bash sandbox: its localhost is its own, so the
gateway on the box's loopback is reached through the sandbox's proxy, which the sandbox names in
HTTP_PROXY while its NO_PROXY names loopback (measured in a daily box on msa2, 2026-10-25,
[[obsidianai-gateway-todoist]]). The command asks that proxy anyway, with the proxy's login and the
run's stand-in; and with no gateway named it goes to Todoist's own address as before.
"""
import http.server
import importlib.util
import json
import os
import socketserver
import subprocess
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "..", "todoist_cli.py")
GATEWAY = "http://127.0.0.1:8081/todoist/api/v1"


class Proxy(http.server.BaseHTTPRequestHandler):
    """Answers as the gateway would through the sandbox's proxy, and keeps each request's line and headers."""
    seen = []

    def _answer(self, body):
        n = int(self.headers.get("Content-Length") or 0)
        sent = self.rfile.read(n) if n else b""
        Proxy.seen.append({"method": self.command, "target": self.path, "headers": dict(self.headers),
                           "body": sent.decode()})
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        self._answer({"results": [{"id": "6Jf8VQXxpwv56VQ7", "content": "Milch", "priority": 1}]})

    def do_POST(self):  # noqa: N802
        self._answer({"id": "6Jf8VQXxpwv56VQ8", "content": "Zahnarzt"})

    def log_message(self, *_):
        pass


@pytest.fixture()
def proxy():
    Proxy.seen = []
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Proxy)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def run(args, env):
    base = {k: v for k, v in os.environ.items() if k not in ("HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy",
                                                              "HTTPS_PROXY", "https_proxy", "TODOIST_API_BASE")}
    return subprocess.run([sys.executable, "-I", CLI] + args, env=dict(base, **env), capture_output=True,
                          text=True, timeout=30)


def box_env(port, login="sbx:pw"):
    """The sandbox's own: its proxy with a login in HTTP_PROXY, loopback in NO_PROXY."""
    return {"TODOIST_API_TOKEN": "todoist-BOX-run-1-x", "TODOIST_API_BASE": GATEWAY,
            "HTTP_PROXY": f"http://{login}@localhost:{port}", "http_proxy": f"http://{login}@localhost:{port}",
            "NO_PROXY": "localhost,127.0.0.1,::1", "no_proxy": "localhost,127.0.0.1,::1"}


def test_in_the_box_each_call_asks_the_sandbox_s_proxy_for_the_gateway(proxy):
    r = run(["list"], box_env(proxy))
    assert r.returncode == 0, r.stderr
    assert "[6Jf8VQXxpwv56VQ7] Milch" in r.stdout
    r = run(["create", "Zahnarzt", "--due", "tomorrow"], box_env(proxy))
    assert r.returncode == 0, r.stderr
    r = run(["close", "6Jf8VQXxpwv56VQ7"], box_env(proxy))
    assert r.returncode == 0, r.stderr
    got = [(x["method"], x["target"]) for x in Proxy.seen]
    assert got == [("GET", GATEWAY + "/tasks"), ("POST", GATEWAY + "/tasks"),
                   ("POST", GATEWAY + "/tasks/6Jf8VQXxpwv56VQ7/close")]
    for x in Proxy.seen:
        assert x["headers"]["Authorization"] == "Bearer todoist-BOX-run-1-x"
        assert x["headers"]["Proxy-Authorization"] == "Basic c2J4OnB3"    # sbx:pw, as curl sends it
    assert json.loads(Proxy.seen[1]["body"]) == {"content": "Zahnarzt", "due_string": "tomorrow"}


def test_a_proxy_login_without_a_password_is_sent_as_curl_sends_it(proxy):
    r = run(["list"], box_env(proxy, login="sbx"))
    assert r.returncode == 0, r.stderr
    assert Proxy.seen[0]["headers"]["Proxy-Authorization"] == "Basic c2J4Og=="   # "sbx:"


def load(monkeypatch, env):
    """The module as a fresh import under `env` (it reads its address once, at import) — asked what it
    would do, so nothing is sent anywhere."""
    for k in ("TODOIST_API_BASE", "HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("todoist_cli_under_test", CLI)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_with_no_gateway_named_it_asks_todoist_itself_as_urllib_reads_the_environment(monkeypatch):
    mod = load(monkeypatch, {"HTTP_PROXY": "http://sbx:pw@localhost:3128", "NO_PROXY": "localhost,127.0.0.1"})
    assert mod.API_BASE == "https://api.todoist.com/api/v1"
    _opener, headers = mod._opener()
    assert headers == {}                                   # no login of a proxy it does not ask
    assert os.environ["NO_PROXY"] == "localhost,127.0.0.1"   # and the environment left as it was


def test_a_gateway_named_with_no_proxy_is_asked_directly(monkeypatch):
    mod = load(monkeypatch, {"TODOIST_API_BASE": GATEWAY})
    _opener, headers = mod._opener()
    assert headers == {}


def test_no_token_no_call(proxy):
    env = box_env(proxy)
    del env["TODOIST_API_TOKEN"]
    r = run(["list"], env)
    assert (r.returncode, Proxy.seen) == (2, [])
