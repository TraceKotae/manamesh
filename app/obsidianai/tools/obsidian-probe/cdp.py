"""A minimal Chrome DevTools Protocol client — standard library only.

Enough to ask a running Electron or Chromium (started with --remote-debugging-port) to evaluate
an expression in a page and hand the value back: an HTTP GET for the target list, an RFC 6455
client for the target's socket, Runtime.evaluate over it.
"""
import base64
import json
import os
import socket
import struct
import time
import urllib.request
from urllib.parse import urlparse


def targets(port: int, host: str = "127.0.0.1") -> list[dict]:
    with urllib.request.urlopen(f"http://{host}:{port}/json/list", timeout=5) as r:
        return json.load(r)


class CDP:
    def __init__(self, ws_url: str, timeout: float = 60.0):
        u = urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("the socket closed during the handshake")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"no upgrade: {head[:120]!r}")
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.next_id = 0

    def _send(self, text: str) -> None:
        data = text.encode()
        mask = os.urandom(4)
        n = len(data)
        if n < 126:
            head = struct.pack("!BB", 0x81, 0x80 | n)
        elif n < 65536:
            head = struct.pack("!BBH", 0x81, 0x80 | 126, n)
        else:
            head = struct.pack("!BBQ", 0x81, 0x80 | 127, n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("the socket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv(self) -> str:
        message = b""
        while True:
            b1, b2 = self._read(2)
            fin, opcode, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            payload = self._read(n)
            if opcode == 0x8:
                raise ConnectionError("the far side closed the socket")
            if opcode == 0x9:        # ping: answer and go on
                self.sock.sendall(struct.pack("!BB", 0x8A, 0x80) + os.urandom(4))
                continue
            if opcode == 0xA:
                continue
            message += payload
            if fin:
                return message.decode("utf-8", errors="replace")

    def call(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        mine = self.next_id
        self._send(json.dumps({"id": mine, "method": method, "params": params or {}}))
        while True:
            answer = json.loads(self._recv())
            if answer.get("id") == mine:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer["result"]

    def evaluate(self, expression: str):
        """The expression's value, JSON-serialised in the page and parsed here."""
        result = self.call("Runtime.evaluate", {
            "expression": f"(async () => JSON.stringify(await ({expression})))()",
            "awaitPromise": True, "returnByValue": True,
        })
        if "exceptionDetails" in result:
            raise RuntimeError(f"the page threw: {json.dumps(result['exceptionDetails'])[:600]}")
        value = result["result"].get("value")
        return None if value is None else json.loads(value)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def wait_for_page(port: int, ready: str, seconds: float = 90.0) -> CDP:
    """A connection to the first page target in which `ready` evaluates truthy."""
    deadline, last = time.time() + seconds, "no target answered"
    while time.time() < deadline:
        try:
            for t in targets(port):
                if t.get("type") != "page" or "webSocketDebuggerUrl" not in t:
                    continue
                c = CDP(t["webSocketDebuggerUrl"])
                try:
                    if c.evaluate(ready):
                        return c
                    last = f"{t.get('url', '')[:80]}: not ready"
                except Exception as err:      # noqa: BLE001 — a page still loading throws
                    last = f"{t.get('url', '')[:80]}: {str(err)[:120]}"
                c.close()
        except Exception as err:              # noqa: BLE001 — the port is not open yet
            last = str(err)[:160]
        time.sleep(1.0)
    raise TimeoutError(f"no page became ready in {seconds:.0f}s — last: {last}")
