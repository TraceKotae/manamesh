"""The wake-up: a subscription to one ntfy topic, held open.

A push to a vault's repo or to its twin fires a GitLab webhook, the webhook publishes to a mesh-only
ntfy topic, and this holds that topic's JSON stream open and returns the moment a message arrives.
The message is never read: it carries nothing but the fact that something was pushed, and the pass
that follows asks the repos themselves.

The contract is the recording scanner's (`app/obsidianai/src/worker/recording_scan.py`,
`PokeSubscription`), written here for the standard library: `since=<last message id>` on every
reconnect, so a message published inside a gap is replayed from ntfy's cache; only MESSAGE ids
advance `since`, because ntfy cannot replay from an open or keepalive id; ids already seen never
wake twice. What it cannot do is hear a message ntfy never took — a delivery refused under a rate
limit while GitLab's hook stays green. That is what the hourly look is for.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request

CONNECT_READ_TIMEOUT = 90        # twice ntfy's ~45 s keepalive: a silent stream is a dead one
RETRY = 60
# A stream that ends this soon after it opened was not held open at all: asked again at once, a
# server that answers and hangs up would be asked thousands of times a second.
SHORT_LIVED = 5
SEEN_MAX = 64


class Poke:
    def __init__(self, url: str, on_change=lambda: None, opener=urllib.request.urlopen,
                 clock=time.time):
        self.url = url.rstrip("/")
        self._on_change = on_change
        self._open = opener
        self._clock = clock
        self._since = str(int(clock()))
        self._seen: list[str] = []
        self.connected = False
        self.connected_since: int | None = None
        self.last_poke: int | None = None
        # when ntfy took the last message, by ntfy's own word: a message replayed from its cache
        # after a gap arrives now and was published long ago
        self.last_published: int | None = None
        self.pokes = 0
        self.failures = 0
        self.last_error: str | None = None

    def state(self) -> dict:
        return {"url": self.url, "connected": self.connected,
                "connected_since": self.connected_since, "last_poke": self.last_poke,
                "last_published": self.last_published, "pokes": self.pokes, "failures": self.failures, "last_error": self.last_error}

    def _mark(self, connected: bool, error: str | None = None) -> None:
        if connected and not self.connected:
            self.connected_since = int(self._clock())
        if not connected:
            self.connected_since = None
            if error:
                self.failures += 1
                self.last_error = error
        self.connected = connected
        self._on_change()

    def wait(self, seconds: float, stop: threading.Event) -> bool:
        """Block until a new message arrives (True) or the time is up or `stop` is set (False).
        Never raises: a stream that cannot be held is a state, and the caller's hourly look goes
        on without it."""
        deadline = time.monotonic() + seconds
        while not stop.is_set() and time.monotonic() < deadline:
            opened = time.monotonic()
            try:
                if self._stream(deadline, stop):
                    return True
                if stop.is_set() or time.monotonic() >= deadline:
                    return False
                lived = time.monotonic() - opened
                if lived >= SHORT_LIVED:
                    self._mark(False)            # the server closed a stream it had held: reopen
                    continue
                error = f"the stream ended {lived:.1f}s after it opened"
            except TimeoutError:
                error = f"stream silent for {CONNECT_READ_TIMEOUT}s"
            except Exception as e:               # whatever a stream can do wrong is a state here
                error = f"{type(e).__name__}: {str(e)[:160]}"
            self._mark(False, error)
            stop.wait(min(RETRY, max(0.0, deadline - time.monotonic())))
        return False

    def _stream(self, deadline: float, stop: threading.Event) -> bool:
        address = f"{self.url}/json?since={urllib.parse.quote(self._since)}"
        request = urllib.request.Request(address, headers={"User-Agent": "silverbullet-sync"})
        with self._open(request, timeout=CONNECT_READ_TIMEOUT) as response:
            self._mark(True)
            while not stop.is_set() and time.monotonic() < deadline:
                line = response.readline()
                if not line:
                    return False
                line = line.strip()
                if not line:
                    continue
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError(f"a line of the stream is not an event: {line[:60]!r}")
                ident = str(event.get("id") or "")
                if event.get("event") == "message" and ident and ident not in self._seen:
                    self._since = ident
                    self._seen.append(ident)
                    del self._seen[:-SEEN_MAX]
                    self.last_poke = int(self._clock())
                    published = event.get("time")
                    self.last_published = (published if isinstance(published, int)
                                           and not isinstance(published, bool) else self.last_poke)
                    self.pokes += 1
                    self._on_change()
                    return True
                self._on_change()                # open / keepalive: the stream is alive
        return False
