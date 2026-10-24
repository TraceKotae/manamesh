#!/usr/bin/env python3
"""bambu-cams — the printers' cameras for the hub's page: one connection to each, however many watch.

manamesh ADR-0093's amendment #8, [[printer-camera-hub-stream]]. probepi hands msa2 a camera live on
its wt0:8734 (bambu-live, amendment #7) and opens one session per camera at a time: a second request
for a camera waits 25 s for its turn and is then a 503. So this holds the one connection to a camera
for every viewer the hub's nginx brings, hands each of them what probepi sends, and hangs up LINGER_S
after the last one has gone; probepi then lets the camera go, which freezes a seat watching the H2D
until it reconnects (Daniel, 2026-10-24: "4. ok").

systemd runs it with its listening socket as fd 3 (socket activation, Accept=no) — root:nginx 0660, in
a directory mounted into the hub container and nowhere else (hosts/msa2/bambu-cams.nix), so who can
connect is the hub's nginx or root on msa2: no port, no bearer. It answers in HTTP/1.0:

  GET /cams          the cameras, {"cameras": [{name, label, kind}]}, as probepi lists them
  GET /cams/<name>   that camera until the viewer goes: records, each RECORD — its kind, its length,
                     the camera's clock — and then that many bytes:
     H  one access unit of the H2D's H.264 in Annex-B as probepi sent it, the clock its RTP timestamp
        at 90 kHz
     J  one JPEG as the A1's camera sent it, the clock 0
     S  one line of UTF-8 saying why no picture comes — the camera opening, what probepi answered, when
        it is asked again — the clock 0. A new session of the camera follows one, so a player times
        the pictures after it afresh (app/hub/site/cams.js).

⭐ NOTHING IS DECODED OR RE-ENCODED HERE (Daniel, 2026-10-24: "we can go with A"): the hub's page
decodes the H.264 with WebCodecs. This only finds the key frames — a unit holding an IDR slice, NAL
type 5, which probepi sends with its SPS and PPS — so that a viewer starts on one: a viewer that joins
gets the key frame kept here and every unit since, or the A1's last JPEG, and has a picture at once.

⭐ A VIEWER NEVER SLOWS THE CAMERA OR ANOTHER VIEWER. probepi takes msa2 for gone once it stops taking
records for 10 s, so the line to probepi is read as fast as it comes and each viewer has a queue of its
own: one that falls QUEUE_MAX records behind is emptied and skips to the next key frame (the A1's, to
the next JPEG), and one that takes nothing for WRITE_S has gone.

Every session of a camera and every viewer that comes and goes is one line on the journal
(`journalctl -u bambu-cams`), the session's with why it ended.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import signal
import socket
import struct
import sys
import time

# kind, length, the camera's clock — probepi's own framing (bambu_live.RECORD), passed on as it came
RECORD = struct.Struct("!cII")
# A camera's name, as probepi's path takes it and the hub's route lets through (app/hub/container.nix).
NAME = r"[a-z0-9]{1,16}"
KINDS = ("h264", "jpeg")
PICTURES = (b"H", b"J")
REQUEST_S = 10.0
REQUEST_MAX = 8192
# The camera stays open this long after its last viewer has gone: a reload, or a camera turned off and
# on again, keeps it — every open and close of the H2D's nudges a seat watching it.
LINGER_S = 10.0
MAX_VIEWERS = 4
# A viewer this many records behind is emptied — three seconds of the H2D.
QUEUE_MAX = 90
# The key frame and the units after it, kept for a viewer that joins: the H2D sends one every 30
# units, and with none for this many the kept ones are dropped. Never more than a queue holds.
KEPT_MAX = 60
RECORD_MAX = 4 << 20
CONNECT_S = 10.0
# probepi sends nothing before its first picture: its turn may take 25 s, and a key frame 20 s more.
FIRST_S = 60.0
# Between two records once the pictures come; probepi opens a frozen session again within 3–10 s.
QUIET_S = 30.0
# A viewer that takes nothing for this long has gone.
WRITE_S = 10.0
LIST_S = 10.0
LIST_TTL_S = 60.0
LIST_MAX = 65536
LABEL_MAX = 64
# The pause before probepi is asked again: the first after a session that brought pictures, and one
# more step down the row for each session in a row that brought none.
RETRY_S = (2.0, 5.0, 10.0, 20.0, 30.0)
NOTE_MAX = 300


def log(line: str) -> None:
    print(line, flush=True)


def why(e: BaseException) -> str:
    return getattr(e, "strerror", None) or str(e) or type(e).__name__


def is_key(unit: bytes) -> bool:
    """Whether an Annex-B access unit holds an IDR slice (NAL type 5)."""
    i = unit.find(b"\x00\x00\x01")
    while 0 <= i < len(unit) - 3:
        if unit[i + 3] & 0x1F == 5:
            return True
        i = unit.find(b"\x00\x00\x01", i + 3)
    return False


def record(kind: bytes, data: bytes, clock: int = 0) -> bytes:
    return RECORD.pack(kind, len(data), clock & 0xFFFFFFFF) + data


def note(text: str) -> bytes:
    """An S record: one line of at most NOTE_MAX characters."""
    return record(b"S", " ".join(text.split())[:NOTE_MAX].encode())


def head(writer: asyncio.StreamWriter, status: str, ctype: str, *extra: str) -> None:
    writer.write(("\r\n".join([f"HTTP/1.0 {status}", f"Content-Type: {ctype}", "Cache-Control: no-store",
                               "Connection: close", *extra]) + "\r\n\r\n").encode())


async def send(writer: asyncio.StreamWriter, status: str, ctype: str, body: bytes) -> None:
    head(writer, status, ctype, f"Content-Length: {len(body)}")
    writer.write(body)
    await writer.drain()


async def refuse(writer: asyncio.StreamWriter, status: str, text: str) -> None:
    log(f"refused: {status.split(' ')[0]} {text}")
    await send(writer, status, "text/plain; charset=utf-8", f"{text}\n".encode())


async def read_all(reader: asyncio.StreamReader, limit: int) -> bytes:
    """An HTTP/1.0 answer, read until probepi closes; ValueError past `limit` bytes."""
    chunks, size = [], 0
    while chunk := await reader.read(65536):
        size += len(chunk)
        if size > limit:
            raise ValueError(f"an answer of over {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


def cameras_from(raw: bytes) -> list[dict]:
    """probepi's answer to GET /live/ -> its cameras, each {name, label, kind}; ValueError says why
    there are none. An entry that is no camera is left out."""
    top, _, body = raw.partition(b"\r\n\r\n")
    status = top.split(b"\r\n", 1)[0].decode("latin-1")
    if status.split(" ")[1:2] != ["200"]:
        raise ValueError(f"answered {status[9:60] or 'nothing'}")
    try:
        listed = json.loads(body)["cameras"]
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError(f"sent a list that is no list ({why(e)})") from e
    if not isinstance(listed, list):
        raise ValueError("sent a list that is no list")
    return [{"name": c["name"], "label": c["label"][:LABEL_MAX], "kind": c["kind"]} for c in listed
            if isinstance(c, dict) and isinstance(c.get("name"), str) and re.fullmatch(NAME, c["name"])
            and isinstance(c.get("label"), str) and c.get("kind") in KINDS]


class Viewer:
    """One page watching a camera: its queue, and whether it waits for a key frame — as it does from
    the start, since a decoder can begin on nothing else."""

    def __init__(self, queue_max: int):
        self.queue: asyncio.Queue[bytes] = asyncio.Queue(queue_max)
        self.waiting = True
        self.skips = 0

    def offer(self, rec: bytes, key: bool = False, said: bool = False) -> None:
        """A record for this viewer: a key frame (or a JPEG) ends its wait, a note always goes in and
        leaves the wait as it was, and the units between key frames go in only while it does not wait.
        One that fell behind is emptied and waits again."""
        if self.queue.full():
            while not self.queue.empty():
                self.queue.get_nowait()
            self.skips += 1
            self.waiting = True
        if key:
            self.waiting = False
        elif self.waiting and not said:
            return
        self.queue.put_nowait(rec)


class Camera:
    """One camera and everyone watching it: the one connection to probepi, while anyone watches."""

    def __init__(self, hub: Hub, name: str):
        self.hub, self.name = hub, name
        self.viewers: set[Viewer] = set()
        self.kept: list[bytes] = []
        self.said: bytes | None = None
        self.task: asyncio.Task | None = None
        self.linger: asyncio.TimerHandle | None = None
        self.ending = ""
        self.opened, self.pictures, self.size = time.monotonic(), 0, 0

    def join(self, viewer: Viewer) -> None:
        if self.linger is not None:
            self.linger.cancel()
            self.linger = None
        self.viewers.add(viewer)
        for i, rec in enumerate(self.kept):
            viewer.offer(rec, key=i == 0)
        if not self.kept and self.said:
            viewer.offer(self.said, said=True)
        if self.task is None or self.task.done():
            self.task = asyncio.get_running_loop().create_task(self.run())
        log(f"{self.name}: a viewer joined — {len(self.viewers)} watching")

    def leave(self, viewer: Viewer) -> None:
        self.viewers.discard(viewer)
        skips = f", it skipped to a key frame {viewer.skips} time(s)" if viewer.skips else ""
        log(f"{self.name}: a viewer left — {len(self.viewers)} watching{skips}")
        if not self.viewers and self.task is not None and self.linger is None:
            self.linger = asyncio.get_running_loop().call_later(self.hub.linger_s, self.let_go)

    def let_go(self) -> None:
        self.linger = None
        if not self.viewers and self.task is not None:
            self.stop(f"no viewer for {self.hub.linger_s:g} s")

    def stop(self, ending: str) -> None:
        self.ending = ending
        if self.task is not None:
            self.task.cancel()
            self.task = None

    def tell(self, text: str) -> None:
        """A note to everyone watching, kept for whoever joins before the next picture."""
        self.kept = []
        self.said = note(f"{self.name}: {text}")
        for v in self.viewers:
            v.offer(self.said, said=True)

    def picture(self, kind: bytes, clock: int, data: bytes) -> None:
        rec = record(kind, data, clock)
        key = kind == b"J" or is_key(data)
        self.said = None
        if key:
            self.kept = [rec]
        elif self.kept:
            self.kept.append(rec)
            if len(self.kept) > self.hub.kept_max:
                self.kept = []
        for v in self.viewers:
            v.offer(rec, key=key)

    def summary(self) -> str:
        return f"after {time.monotonic() - self.opened:.0f} s, {self.pictures} pictures, {self.size} bytes"

    async def run(self) -> None:
        """Sessions of the camera, one after another, until it is let go."""
        fails = 0
        try:
            while True:
                ended = await self.session()
                log(f"{self.name}: {ended} — {self.summary()}")
                delay = self.hub.retry_s[0 if self.pictures else min(fails, len(self.hub.retry_s) - 1)]
                fails = 0 if self.pictures else fails + 1
                self.tell(f"{ended} — asked again in {delay:g} s")
                await asyncio.sleep(delay)
        except asyncio.CancelledError:
            log(f"{self.name}: let go, {self.ending} — {self.summary()}")
            self.kept, self.said = [], None
            raise

    async def session(self) -> str:
        """One answer of probepi's for this camera, its pictures handed on as they come; returns why it
        ended. A cancel closes the line, and probepi lets the camera go."""
        self.tell("opening the camera")
        self.opened, self.pictures, self.size = time.monotonic(), 0, 0
        host, port = self.hub.source
        writer = None
        try:
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), self.hub.connect_s)
                writer.write(f"GET /live/{self.name} HTTP/1.0\r\nHost: probepi\r\n\r\n".encode())
                await writer.drain()
            except (OSError, asyncio.TimeoutError) as e:
                return f"probepi did not answer ({why(e)})"
            try:
                top = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), self.hub.first_s)
            except asyncio.TimeoutError:
                return f"probepi sent no picture within {self.hub.first_s:g} s"
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError) as e:
                return f"probepi closed before it answered ({why(e)})"
            status = top.split(b"\r\n", 1)[0].decode("latin-1")
            if status.split(" ")[1:2] != ["200"]:
                try:
                    body = await asyncio.wait_for(reader.read(NOTE_MAX), self.hub.connect_s)
                except (OSError, asyncio.TimeoutError):
                    body = b""
                said = body.decode("utf-8", "replace").strip()
                return f"probepi answered {status[9:60] or status[:60]}" + (f": {said}" if said else "")
            log(f"{self.name}: the first picture {time.monotonic() - self.opened:.1f} s after asking")
            while True:
                try:
                    kind, length, clock = RECORD.unpack(
                        await asyncio.wait_for(reader.readexactly(RECORD.size), self.hub.quiet_s))
                    if kind not in PICTURES:
                        return f"probepi sent a record of kind {kind!r}"
                    if length > RECORD_MAX:
                        return f"probepi sent a record of {length} bytes"
                    data = await asyncio.wait_for(reader.readexactly(length), self.hub.quiet_s)
                except asyncio.TimeoutError:
                    return f"no picture for {self.hub.quiet_s:g} s"
                except asyncio.IncompleteReadError:
                    return "probepi ended the answer"
                except OSError as e:
                    return f"the line to probepi broke ({why(e)})"
                self.picture(kind, clock, data)
                self.pictures, self.size = self.pictures + 1, self.size + length
        finally:
            if writer is not None:
                writer.close()


class Hub:
    """Every camera, and the requests the hub's nginx brings."""

    def __init__(self, source: tuple[str, int], *, linger_s: float = LINGER_S,
                 max_viewers: int = MAX_VIEWERS, queue_max: int = QUEUE_MAX, kept_max: int = KEPT_MAX,
                 connect_s: float = CONNECT_S, first_s: float = FIRST_S, quiet_s: float = QUIET_S,
                 write_s: float = WRITE_S, list_ttl_s: float = LIST_TTL_S,
                 retry_s: tuple[float, ...] = RETRY_S):
        self.source = source
        self.linger_s, self.max_viewers, self.queue_max = linger_s, max_viewers, queue_max
        self.kept_max = min(kept_max, queue_max)
        self.connect_s, self.first_s, self.quiet_s, self.write_s = connect_s, first_s, quiet_s, write_s
        self.list_ttl_s, self.retry_s = list_ttl_s, retry_s
        self.cams: dict[str, Camera] = {}
        self.listed: tuple[float, list[dict]] | None = None
        self.handlers: set[asyncio.Task] = set()

    async def cameras(self) -> list[dict]:
        """probepi's cameras, asked at most every list_ttl_s; raises OSError, ValueError or a timeout
        saying why they are unread."""
        if self.listed and time.monotonic() - self.listed[0] < self.list_ttl_s:
            return self.listed[1]
        host, port = self.source
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), self.connect_s)
        try:
            writer.write(b"GET /live/ HTTP/1.0\r\nHost: probepi\r\n\r\n")
            await writer.drain()
            listed = cameras_from(await asyncio.wait_for(read_all(reader, LIST_MAX), LIST_S))
        finally:
            writer.close()
        self.listed = (time.monotonic(), listed)
        return listed

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self.handlers.add(task)
        try:
            top = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), REQUEST_S)
            await self.answer(top.split(b"\r\n", 1)[0].decode("latin-1"), reader, writer)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
            pass
        finally:
            self.handlers.discard(task)
            writer.close()

    async def answer(self, line: str, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        parts = line.split(" ")
        if len(parts) != 3 or not parts[2].startswith("HTTP/1."):
            return await refuse(writer, "400 Bad Request", "one HTTP/1 request line")
        if parts[0] != "GET":
            return await refuse(writer, "405 Method Not Allowed", "GET only")
        target = parts[1]
        m = re.fullmatch(f"/cams(?:/({NAME}))?", target)
        if m is None:
            return await refuse(writer, "404 Not Found", f"no {target[:40]} here")
        try:
            listed = await self.cameras()
        except (OSError, ValueError, asyncio.TimeoutError) as e:
            return await refuse(writer, "502 Bad Gateway", f"the cameras unread: probepi {why(e)}")
        name = m.group(1)
        if name is None:
            return await send(writer, "200 OK", "application/json", json.dumps({"cameras": listed}).encode() + b"\n")
        kind = next((c["kind"] for c in listed if c["name"] == name), None)
        if kind is None:
            return await refuse(writer, "404 Not Found", f"no camera named {name}")
        cam = self.cams.setdefault(name, Camera(self, name))
        if len(cam.viewers) >= self.max_viewers:
            return await refuse(writer, "503 Service Unavailable", f"{name}: {self.max_viewers} viewers already")
        head(writer, "200 OK", "application/x-bambu-live", f"X-Camera: {name}", f"X-Camera-Kind: {kind}")
        await self.watch(cam, reader, writer)

    async def watch(self, cam: Camera, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """One viewer, until it goes: what the camera sends, from its queue. nginx sends nothing after
        its request, so anything it does send — its closing, above all — is its leaving."""
        viewer = Viewer(self.queue_max)
        cam.join(viewer)

        async def pump() -> None:
            while True:
                writer.write(await viewer.queue.get())
                await asyncio.wait_for(writer.drain(), self.write_s)

        tasks = [asyncio.ensure_future(pump()), asyncio.ensure_future(reader.read(1))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                t.exception()
        finally:
            for t in tasks:
                t.cancel()
            cam.leave(viewer)

    async def close(self) -> None:
        """Every camera let go — probepi ends each session — and every viewer's line closed."""
        for cam in self.cams.values():
            if cam.linger is not None:
                cam.linger.cancel()
                cam.linger = None
        tasks = [c.task for c in self.cams.values() if c.task is not None] + list(self.handlers)
        for cam in self.cams.values():
            cam.stop("bambu-cams stopping")
        for t in self.handlers:
            t.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=5)


def listening_socket() -> socket.socket:
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or int(os.environ.get("LISTEN_FDS") or 0) != 1:
        raise SystemExit("REFUSED: no listening socket from systemd (LISTEN_PID/LISTEN_FDS) — "
                         "bambu-cams runs under bambu-cams.socket")
    return socket.socket(fileno=3)


async def serve(hub: Hub, sock: socket.socket) -> None:
    server = await asyncio.start_unix_server(hub.handle, sock=sock, limit=REQUEST_MAX)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    log(f"bambu-cams: listening, probepi at {hub.source[0]}:{hub.source[1]}")
    await stop.wait()
    server.close()
    await hub.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, metavar="HOST:PORT", help="probepi's bambu-live, on its mesh address")
    args = ap.parse_args(argv)
    host, _, port = args.source.rpartition(":")
    if not host or not port.isdigit():
        ap.error(f"--source {args.source!r} is no HOST:PORT")
    sock = listening_socket()
    asyncio.run(serve(Hub((host, int(port))), sock))
    return 0


if __name__ == "__main__":
    sys.exit(main())
