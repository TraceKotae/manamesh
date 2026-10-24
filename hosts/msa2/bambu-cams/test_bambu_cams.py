"""bambu-cams' suite ([[printer-camera-hub-stream]]): one connection to each camera for every viewer,
fired against a stand-in probepi on a real TCP socket and a real unix socket for the viewers — the
list, the refusals, a viewer starting on a key frame, two viewers on one connection, the camera let go
after its last viewer and kept for one that comes back, a stalled viewer slowing nobody, every way a
session of the camera ends said and asked again, and the pins this daemon shares with its module, the
hub's route and bambu-stats."""

import asyncio
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

import bambu_cams as bc

HERE = os.path.dirname(os.path.abspath(__file__))
RECORD = struct.Struct("!cII")
SPS_PPS = b"\x00\x00\x00\x01\x67\x64\x00\x29\xac" + b"\x00\x00\x00\x01\x68\xee\x3c\x80"


def unit(seq: int, key: bool, pad: int = 0) -> bytes:
    """An Annex-B access unit numbered `seq`: SPS, PPS and an IDR slice, or a P slice. The number is
    written in digits: a real slice never holds 00 00 01 (emulation prevention), and nor may these."""
    body = b"#%08d" % seq + b"\x5a" * pad
    return (SPS_PPS + b"\x00\x00\x00\x01\x65" if key else b"\x00\x00\x01\x41") + body


def seq_of(data: bytes) -> int:
    i = data.index(b"#")
    return int(data[i + 1:i + 9])


PROBEPI: list = [None]


class Probepi:
    """bambu-live as msa2 meets it: GET /live/ lists the cameras, GET /live/<name> answers the script
    the test gave that camera — one per connection, the last repeating."""

    def __init__(self):
        self.cameras = [{"name": "a1", "label": "A1", "kind": "jpeg"},
                        {"name": "h2d", "label": "H2D", "kind": "h264"}]
        self.list_body: bytes | None = None
        self.scripts: dict[str, list] = {}
        self.opened: dict[str, int] = {}
        self.longest_drain = 0.0
        self.live: dict[str, int] = {}
        self.lists = 0

    async def start(self):
        PROBEPI[0] = self
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        return "127.0.0.1", self.server.sockets[0].getsockname()[1]

    async def handle(self, reader, writer):
        name = None
        try:
            target = (await reader.readuntil(b"\r\n\r\n")).split(b" ")[1].decode()
            if target == "/live/":
                self.lists += 1
                writer.write(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n"
                             + (self.list_body or json.dumps({"cameras": self.cameras}).encode()))
                await writer.drain()
                return
            name = target[len("/live/"):]
            self.opened[name] = self.opened.get(name, 0) + 1
            self.live[name] = self.live.get(name, 0) + 1
            scripts = self.scripts.get(name) or [h264()]
            await (scripts.pop(0) if len(scripts) > 1 else scripts[0])(reader, writer)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            if name is not None:
                self.live[name] -= 1
            writer.close()


def h264(units: int | None = None, every: float = 0.005, gop: int = 10, pad: int = 0, first: int = 0):
    """A stand-in H2D: the 200, then access units — a key frame every `gop` — until `units` or msa2
    has gone."""
    async def script(reader, writer):
        writer.write(b"HTTP/1.0 200 OK\r\nX-Camera-Kind: h264\r\n\r\n")
        n = first
        while units is None or n < first + units:
            data = unit(n, n % gop == 0, pad)
            writer.write(RECORD.pack(b"H", len(data), n * 3000) + data)
            t = asyncio.get_running_loop().time()
            await writer.drain()
            PROBEPI[0].longest_drain = max(PROBEPI[0].longest_drain, asyncio.get_running_loop().time() - t)
            n += 1
            await asyncio.sleep(every)
    return script


def jpegs(count: int | None = None, every: float = 0.02):
    async def script(reader, writer):
        writer.write(b"HTTP/1.0 200 OK\r\nX-Camera-Kind: jpeg\r\n\r\n")
        n = 0
        while count is None or n < count:
            data = b"\xff\xd8" + struct.pack("!I", n) + b"\xff\xd9"
            writer.write(RECORD.pack(b"J", len(data), 0) + data)
            await writer.drain()
            n += 1
            await asyncio.sleep(every)
    return script


def answer(status: str, text: str):
    async def script(reader, writer):
        writer.write(f"HTTP/1.0 {status}\r\nContent-Type: text/plain\r\n\r\n{text}\n".encode())
        await writer.drain()
    return script


def silent():
    async def script(reader, writer):
        await reader.read()
    return script


def then_quiet(units: int):
    async def script(reader, writer):
        await h264(units)(reader, writer)
        await reader.read()
    return script


def odd_record(kind: bytes = b"X", length: int = 4):
    async def script(reader, writer):
        writer.write(b"HTTP/1.0 200 OK\r\n\r\n" + RECORD.pack(kind, length, 0) + b"\0" * min(length, 4))
        await writer.drain()
        await reader.read()
    return script


class Client:
    def __init__(self, reader, writer, head: bytes):
        self.reader, self.writer, self.head = reader, writer, head

    @property
    def status(self) -> str:
        return self.head.split(b"\r\n", 1)[0].decode()

    async def record(self, timeout: float = 5.0):
        kind, length, clock = RECORD.unpack(await asyncio.wait_for(self.reader.readexactly(RECORD.size), timeout))
        return kind, clock, await asyncio.wait_for(self.reader.readexactly(length), timeout)

    async def until(self, test, timeout: float = 5.0, limit: int = 10000):
        """Records until one passes `test`; returns them all, that one last."""
        got = []
        while len(got) < limit:
            got.append(await self.record(timeout))
            if test(got[-1]):
                return got
        raise AssertionError(f"none of {limit} records passed")

    async def body(self) -> bytes:
        return await asyncio.wait_for(self.reader.read(), 5)

    def close(self):
        self.writer.close()


def notes(records) -> list[str]:
    return [d.decode() for k, _, d in records if k == b"S"]


class Base(unittest.IsolatedAsyncioTestCase):
    hub_args: dict = {}

    async def asyncSetUp(self):
        self.lines = []
        self._log, bc.log = bc.log, self.lines.append
        self.probepi = Probepi()
        self.source = await self.probepi.start()
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "cams.sock")
        args = dict(linger_s=0.3, retry_s=(0.05, 0.1, 0.2), connect_s=1, first_s=1.5, quiet_s=1,
                    write_s=1)
        args.update(self.hub_args)
        self.hub = bc.Hub(self.source, **args)
        self.server = await asyncio.start_unix_server(self.hub.handle, path=self.path, limit=bc.REQUEST_MAX)

    async def asyncTearDown(self):
        await self.hub.close()
        self.server.close()
        self.probepi.server.close()
        shutil.rmtree(self.dir)
        bc.log = self._log

    async def request(self, line: str) -> Client:
        reader, writer = await asyncio.open_unix_connection(self.path)
        writer.write(f"{line}\r\nHost: hub.manamesh.org\r\n\r\n".encode())
        return Client(reader, writer, await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5))

    async def watch(self, name: str) -> Client:
        return await self.request(f"GET /cams/{name} HTTP/1.0")

    async def settle(self, test, timeout: float = 3.0):
        for _ in range(int(timeout / 0.02)):
            if test():
                return
            await asyncio.sleep(0.02)
        self.fail("never settled")


class TheList(Base):
    async def test_lists_the_cameras_probepi_lists(self):
        c = await self.request("GET /cams HTTP/1.0")
        self.assertEqual(c.status, "HTTP/1.0 200 OK")
        self.assertEqual(json.loads(await c.body())["cameras"], self.probepi.cameras)

    async def test_an_entry_that_is_no_camera_is_left_out(self):
        self.probepi.cameras = [{"name": "Bad!", "label": "x", "kind": "h264"},
                                {"name": "ok", "label": "Ok", "kind": "mpeg"},
                                {"name": "h2d", "label": 5, "kind": "h264"}, "a1",
                                {"name": "a1", "label": "A1" * 40, "kind": "jpeg"}]
        c = await self.request("GET /cams HTTP/1.0")
        self.assertEqual(json.loads(await c.body())["cameras"], [{"name": "a1", "label": ("A1" * 40)[:64], "kind": "jpeg"}])

    async def test_the_list_is_asked_once_a_minute(self):
        for _ in range(3):
            await (await self.request("GET /cams HTTP/1.0")).body()
        self.assertEqual(self.probepi.lists, 1)

    async def test_the_list_unread_is_a_502_saying_why(self):
        self.probepi.server.close()
        await self.probepi.server.wait_closed()
        c = await self.request("GET /cams HTTP/1.0")
        self.assertEqual(c.status, "HTTP/1.0 502 Bad Gateway")
        self.assertIn(b"the cameras unread: probepi", await c.body())

    async def test_a_list_that_is_no_list_is_unread(self):
        for bad in (b"[]", b'{"cameras": 5}', b"not json"):
            self.hub.listed = None
            self.probepi.list_body = bad
            c = await self.request("GET /cams HTTP/1.0")
            self.assertEqual(c.status, "HTTP/1.0 502 Bad Gateway", bad)
            self.assertIn(b"sent a list that is no list", await c.body(), bad)


class Refusals(Base):
    async def test_each_refusal(self):
        for line, status, said in (
                ("POST /cams/h2d HTTP/1.0", "405", b"GET only"),
                ("GET /cams/ HTTP/1.0", "404", b"no /cams/ here"),
                ("GET /cams/H2D HTTP/1.0", "404", b"no /cams/H2D here"),
                ("GET /cams/h2d/x HTTP/1.0", "404", b"here"),
                ("GET /cams/zz HTTP/1.0", "404", b"no camera named zz"),
                ("HELLO", "400", b"one HTTP/1 request line"),
                ("GET /cams", "400", b"one HTTP/1 request line"),
                ("GET /cams SPDY/3", "400", b"one HTTP/1 request line")):
            c = await self.request(line)
            self.assertTrue(c.status.startswith(f"HTTP/1.0 {status} "), (line, c.status))
            self.assertIn(said, await c.body(), line)
        self.assertEqual(self.probepi.opened, {}, "a refusal reached a camera")

    async def test_a_request_that_never_ends_is_dropped(self):
        reader, writer = await asyncio.open_unix_connection(self.path)
        writer.write(b"GET /cams HTTP/1.0\r\n" + b"X: " + b"y" * (bc.REQUEST_MAX + 10) + b"\r\n\r\n")
        try:
            self.assertEqual(await asyncio.wait_for(reader.read(), 5), b"")
        except ConnectionResetError:
            pass


class Viewers(Base):
    async def test_a_viewer_starts_on_a_key_frame_and_gets_every_unit_after(self):
        a = await self.watch("h2d")
        self.assertEqual(a.status, "HTTP/1.0 200 OK")
        self.assertIn(b"X-Camera-Kind: h264", a.head)
        got = await a.until(lambda r: r[0] == b"H" and seq_of(r[2]) == 14)
        self.assertEqual(notes(got), ["h2d: opening the camera"])
        h = [r for r in got if r[0] == b"H"]
        self.assertTrue(bc.is_key(h[0][2]))
        self.assertEqual([seq_of(d) for _, _, d in h], list(range(15)))
        self.assertEqual([c for _, c, _ in h], [n * 3000 for n in range(15)])
        # A second viewer, mid-way between two key frames: the kept key frame first, then on.
        b = await self.watch("h2d")
        first = await b.record()
        self.assertEqual(first[0], b"H")
        self.assertTrue(bc.is_key(first[2]))
        self.assertEqual(seq_of(first[2]) % 10, 0)
        nxt = await b.record()
        self.assertEqual(seq_of(nxt[2]), seq_of(first[2]) + 1)

    async def test_a_viewer_that_joins_has_a_picture_at_once(self):
        self.probepi.scripts["h2d"] = [h264(gop=30)]
        a = await self.watch("h2d")
        seen = seq_of((await a.until(lambda r: r[0] == b"H" and seq_of(r[2]) == 33))[-1][2])
        b = await self.watch("h2d")
        first = await b.record()
        self.assertTrue(bc.is_key(first[2]))
        self.assertEqual(seq_of(first[2]), 30, f"not the kept key frame — the camera was at {seen}")

    async def test_a_jpeg_viewer_that_joins_has_the_last_picture_at_once(self):
        self.probepi.scripts["a1"] = [jpegs(every=0.2)]
        a = await self.watch("a1")
        last = (await a.until(lambda r: r[0] == b"J" and r[2][2:6] == struct.pack("!I", 2)))[-1][2]
        b = await self.watch("a1")
        self.assertEqual((await b.record(timeout=0.1))[2], last)

    async def test_two_viewers_share_one_connection(self):
        a, b = await self.watch("h2d"), await self.watch("h2d")
        for c in (a, b):
            await c.until(lambda r: r[0] == b"H" and seq_of(r[2]) >= 30)
        self.assertEqual(self.probepi.opened, {"h2d": 1})

    async def test_too_many_viewers(self):
        self.hub.max_viewers = 2
        a, b = await self.watch("h2d"), await self.watch("h2d")
        c = await self.watch("h2d")
        self.assertEqual(c.status, "HTTP/1.0 503 Service Unavailable")
        self.assertIn(b"h2d: 2 viewers already", await c.body())

    async def test_a_jpeg_camera_starts_on_its_last_picture(self):
        self.probepi.scripts["a1"] = [jpegs()]
        a = await self.watch("a1")
        self.assertIn(b"X-Camera-Kind: jpeg", a.head)
        await a.until(lambda r: r[0] == b"J" and r[2][2:6] == struct.pack("!I", 5))
        b = await self.watch("a1")
        first = await b.record()
        self.assertEqual(first[0], b"J")
        self.assertGreaterEqual(struct.unpack("!I", first[2][2:6])[0], 5)

    async def test_a_viewer_between_two_sessions_gets_no_picture_of_the_last(self):
        self.probepi.scripts["h2d"] = [h264(units=12), silent()]
        a = await self.watch("h2d")
        await a.until(lambda r: r[0] == b"S" and "opening the camera" in r[2].decode() and False
                      or (r[0] == b"S" and "ended the answer" in r[2].decode()))
        await self.settle(lambda: self.probepi.opened.get("h2d") == 2)
        b = await self.watch("h2d")
        self.assertEqual(notes([await b.record()]), ["h2d: opening the camera"])

    async def test_the_kept_units_go_when_no_key_frame_comes(self):
        self.hub.kept_max = 5
        self.probepi.scripts["h2d"] = [h264(gop=40, every=0.01)]
        a = await self.watch("h2d")
        await a.until(lambda r: r[0] == b"H" and seq_of(r[2]) == 12)   # past kept_max since the key frame
        b = await self.watch("h2d")
        first = await b.record()
        self.assertTrue(first[0] == b"H" and bc.is_key(first[2]) and seq_of(first[2]) == 40,
                        "a viewer was handed more than the kept units, or a unit after a dropped key frame")

    async def test_a_viewer_that_joins_while_the_camera_opens_hears_why(self):
        self.probepi.scripts["h2d"] = [silent()]
        a = await self.watch("h2d")
        self.assertEqual(notes([await a.record()]), ["h2d: opening the camera"])
        b = await self.watch("h2d")
        self.assertEqual(notes([await b.record()]), ["h2d: opening the camera"])


class LettingGo(Base):
    async def test_the_camera_is_let_go_after_its_last_viewer(self):
        a = await self.watch("h2d")
        await a.until(lambda r: r[0] == b"H")
        a.close()
        await asyncio.sleep(0.15)
        self.assertEqual(self.probepi.live["h2d"], 1, "let go before the linger")
        await self.settle(lambda: self.probepi.live["h2d"] == 0)
        self.assertTrue(any(re.fullmatch(r"h2d: let go, no viewer for 0\.3 s — after \d+ s, \d+ pictures, \d+ bytes", l)
                            for l in self.lines), self.lines)

    async def test_a_viewer_back_inside_the_linger_keeps_the_connection(self):
        a = await self.watch("h2d")
        await a.until(lambda r: r[0] == b"H")
        a.close()
        await asyncio.sleep(0.1)
        b = await self.watch("h2d")
        await b.until(lambda r: r[0] == b"H" and seq_of(r[2]) > 40)
        self.assertEqual(self.probepi.opened, {"h2d": 1})

    async def test_the_linger_starts_over_from_the_last_viewer_to_leave(self):
        a = await self.watch("h2d")
        await a.until(lambda r: r[0] == b"H")
        a.close()
        await asyncio.sleep(0.15)
        b = await self.watch("h2d")
        await b.until(lambda r: r[0] == b"H")
        await asyncio.sleep(0.1)
        b.close()
        await asyncio.sleep(0.2)           # 0.45 s after the first left, 0.2 s after the second
        self.assertEqual(self.probepi.live["h2d"], 1, "let go on the first viewer's linger")
        await self.settle(lambda: self.probepi.live["h2d"] == 0)

    async def test_a_viewer_after_the_linger_opens_the_camera_again(self):
        a = await self.watch("h2d")
        await a.until(lambda r: r[0] == b"H")
        a.close()
        await self.settle(lambda: self.probepi.live["h2d"] == 0)
        b = await self.watch("h2d")
        got = await b.until(lambda r: r[0] == b"H")
        self.assertTrue(bc.is_key(got[-1][2]))
        self.assertEqual(self.probepi.opened, {"h2d": 2})

    async def test_a_viewer_leaving_while_no_picture_comes_is_noticed(self):
        self.hub.first_s = 30   # no note is due for half a minute: it is noticed by its leaving
        self.probepi.scripts["h2d"] = [silent()]
        a = await self.watch("h2d")
        self.assertEqual(notes([await a.record()]), ["h2d: opening the camera"])
        a.close()
        await self.settle(lambda: any("a viewer left — 0 watching" in l for l in self.lines), timeout=1)
        await self.settle(lambda: self.probepi.live.get("h2d") == 0)

    async def test_closing_lets_every_camera_go(self):
        a = await self.watch("h2d")
        await a.until(lambda r: r[0] == b"H")
        await self.hub.close()
        await self.settle(lambda: self.probepi.live["h2d"] == 0)
        await asyncio.wait_for(a.reader.read(), 5)   # the viewer's line closed, not left hanging
        self.assertTrue(any(l.startswith("h2d: let go, bambu-cams stopping") for l in self.lines), self.lines)


class SlowViewers(Base):
    hub_args = {"queue_max": 64, "write_s": 0.5}

    async def test_a_stalled_viewer_slows_nobody(self):
        self.probepi.scripts["h2d"] = [h264(every=0.004, pad=20000)]
        stalled = await self.watch("h2d")   # reads nothing from here on
        fast = await self.watch("h2d")
        got = await fast.until(lambda r: r[0] == b"H" and seq_of(r[2]) >= 300, timeout=5)
        seqs = [seq_of(d) for k, _, d in got if k == b"H"]
        self.assertEqual(seqs, list(range(seqs[0], 301)), "the fast viewer missed units")
        self.assertLess(self.probepi.longest_drain, 0.5, "probepi waited on msa2")
        await self.settle(lambda: any("1 watching" in l and "left" in l for l in self.lines))
        self.assertEqual(self.probepi.opened, {"h2d": 1})
        stalled.close()

    async def test_a_viewer_that_falls_behind_skips_to_the_next_key_frame(self):
        v = bc.Viewer(3)
        k, p = (bc.record(b"H", unit(n, n == 0)) for n in (0, 1))
        v.offer(p)                 # a viewer starts by waiting for a key frame
        self.assertTrue(v.queue.empty() and v.waiting)
        for rec in (k, p, p):
            v.offer(rec, key=rec is k)
        self.assertEqual(v.queue.qsize(), 3)
        v.offer(p)                 # full: emptied, and it waits
        self.assertTrue(v.queue.empty() and v.waiting and v.skips == 1)
        v.offer(p)                 # still waiting
        s = bc.note("h2d: opening the camera")
        v.offer(s, said=True)      # a note goes in, and the wait goes on
        self.assertTrue(v.waiting)
        self.assertEqual(v.queue.get_nowait(), s)
        v.offer(p)
        self.assertTrue(v.queue.empty())
        v.offer(k, key=True)       # a key frame ends the wait
        self.assertFalse(v.waiting)
        self.assertEqual(v.queue.get_nowait(), k)

    async def test_a_jpeg_viewer_that_falls_behind_takes_the_latest(self):
        v = bc.Viewer(2)
        js = [bc.record(b"J", bytes([n])) for n in range(4)]
        for j in js:
            v.offer(j, key=True)
        self.assertEqual([v.queue.get_nowait() for _ in range(v.queue.qsize())], js[2:])
        self.assertFalse(v.waiting)


class Sessions(Base):
    async def got_notes(self, c: Client, until: str, timeout: float = 5.0) -> list[str]:
        return notes(await c.until(lambda r: r[0] == b"S" and until in r[2].decode(), timeout=timeout))

    async def test_a_refusal_is_said_and_asked_again(self):
        self.probepi.scripts["h2d"] = [answer("503 Service Unavailable", "h2d: the reader kept the camera for 25 s"),
                                       h264()]
        a = await self.watch("h2d")
        got = await a.until(lambda r: r[0] == b"H")
        self.assertEqual(notes(got), [
            "h2d: opening the camera",
            "h2d: probepi answered 503 Service Unavailable: h2d: the reader kept the camera for 25 s — asked again in 0.05 s",
            "h2d: opening the camera"])
        self.assertTrue(bc.is_key(got[-1][2]))
        self.assertEqual(self.probepi.opened, {"h2d": 2})

    async def test_refusals_in_a_row_wait_longer(self):
        self.probepi.scripts["h2d"] = [answer("502 Bad Gateway", "h2d: no key frame within 20 s")]
        a = await self.watch("h2d")
        said = await self.got_notes(a, "asked again in 0.2 s")
        self.assertEqual([re.search(r"asked again in ([0-9.]+) s", n).group(1) for n in said if "asked again" in n],
                         ["0.05", "0.1", "0.2"])

    async def test_a_session_with_pictures_starts_the_pauses_over(self):
        refused = answer("503 Service Unavailable", "h2d: the reader kept the camera for 25 s")
        self.probepi.scripts["h2d"] = [refused, refused, h264(units=5), refused]
        a = await self.watch("h2d")
        said = notes(await a.until(lambda r: r[0] == b"S" and "ended the answer" in r[2].decode()))
        self.assertTrue(said[-1].endswith("asked again in 0.05 s"), said)

    async def test_an_answer_that_ends_is_asked_again_at_once(self):
        self.probepi.scripts["h2d"] = [h264(units=15), h264(first=100)]
        a = await self.watch("h2d")
        got = await a.until(lambda r: r[0] == b"H" and seq_of(r[2]) == 101)
        self.assertIn("h2d: probepi ended the answer — asked again in 0.05 s", notes(got))
        self.assertTrue(any(re.fullmatch(r"h2d: probepi ended the answer — after \d+ s, 15 pictures, \d+ bytes", l)
                            for l in self.lines), self.lines)

    async def test_probepi_unreachable_is_said(self):
        self.probepi.server.close()
        await self.probepi.server.wait_closed()
        self.hub.listed = (1e18, self.probepi.cameras)   # the list as it was before probepi went
        a = await self.watch("h2d")
        said = await self.got_notes(a, "asked again")
        self.assertRegex(said[-1], r"^h2d: probepi did not answer \(.+\) — asked again in 0\.05 s$")

    async def test_no_picture_from_the_first_ask(self):
        self.probepi.scripts["h2d"] = [silent()]
        a = await self.watch("h2d")
        said = await self.got_notes(a, "asked again")
        self.assertEqual(said[-1], "h2d: probepi sent no picture within 1.5 s — asked again in 0.05 s")

    async def test_a_line_gone_quiet_is_opened_again(self):
        self.probepi.scripts["h2d"] = [then_quiet(5), h264(first=50)]
        a = await self.watch("h2d")
        got = await a.until(lambda r: r[0] == b"H" and seq_of(r[2]) == 50)
        self.assertIn("h2d: no picture for 1 s — asked again in 0.05 s", notes(got))

    async def test_a_record_that_is_no_picture_ends_the_session(self):
        self.probepi.scripts["h2d"] = [odd_record(b"X"), odd_record(b"H", bc.RECORD_MAX + 1), h264()]
        a = await self.watch("h2d")
        got = await a.until(lambda r: r[0] == b"H")
        said = notes(got)
        self.assertIn("h2d: probepi sent a record of kind b'X' — asked again in 0.05 s", said)
        self.assertIn(f"h2d: probepi sent a record of {bc.RECORD_MAX + 1} bytes — asked again in 0.1 s", said)

    async def test_probepi_closing_before_it_answers(self):
        async def hang_up(reader, writer):
            pass
        self.probepi.scripts["h2d"] = [hang_up, h264()]
        a = await self.watch("h2d")
        got = await a.until(lambda r: r[0] == b"H")
        self.assertTrue(any(n.startswith("h2d: probepi closed before it answered") for n in notes(got)), notes(got))


class Pieces(unittest.TestCase):
    def test_key_frames(self):
        self.assertTrue(bc.is_key(unit(0, True)))
        self.assertFalse(bc.is_key(unit(1, False)))
        self.assertTrue(bc.is_key(b"\x00\x00\x01\x65\x88"))
        self.assertFalse(bc.is_key(b"\x00\x00\x01\x06\x05\x00\x00\x01\x41\x9a"))   # SEI, then a P slice
        self.assertTrue(bc.is_key(b"\x00\x00\x01\x09\xf0\x00\x00\x00\x01\x65\x88"))  # AUD, then an IDR
        self.assertFalse(bc.is_key(b"\x00\x00\x01"))
        self.assertFalse(bc.is_key(b""))

    def test_a_note_is_one_bounded_line(self):
        kind, length, clock = RECORD.unpack(bc.note("a\nb " * 500)[:RECORD.size])
        text = bc.note("a\nb " * 500)[RECORD.size:].decode()
        self.assertEqual((kind, clock), (b"S", 0))
        self.assertEqual(len(text), bc.NOTE_MAX)
        self.assertNotIn("\n", text)

    def test_the_kept_frames_fit_a_queue(self):
        self.assertLessEqual(bc.Hub(("x", 1), kept_max=500, queue_max=90).kept_max, 90)
        self.assertLessEqual(bc.KEPT_MAX, bc.QUEUE_MAX)

    def test_main_refuses_without_systemds_socket(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("LISTEN_")}
        p = subprocess.run([sys.executable, os.path.join(HERE, "bambu_cams.py"), "--source", "127.0.0.1:9"],
                           env=env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("REFUSED: no listening socket from systemd", p.stderr)

    def test_main_refuses_a_source_that_is_no_address(self):
        p = subprocess.run([sys.executable, os.path.join(HERE, "bambu_cams.py"), "--source", "probepi"],
                           capture_output=True, text=True, timeout=30)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("is no HOST:PORT", p.stderr)


class Pins(unittest.TestCase):
    """What this daemon shares with the files around it, held equal here rather than in prose."""

    def read_env(self, var: str, rel: str) -> str:
        path = os.environ.get(var) or os.path.join(HERE, "..", "..", "..", rel)
        with open(path) as fh:
            return fh.read()

    def test_probepi_is_the_address_bambu_stats_reads(self):
        cams = self.read_env("BAMBU_CAMS_NIX", "hosts/msa2/bambu-cams.nix")
        stats = self.read_env("BAMBU_STATS_NIX", "hosts/msa2/bambu-stats.nix")
        mine = re.search(r'probepi = "([0-9.]+)";', cams)
        theirs = re.search(r'source = "http://([0-9.]+):8733/bambu/latest\.json";', stats)
        self.assertTrue(mine and theirs, "a pin moved shape")
        self.assertEqual(mine.group(1), theirs.group(1))
        self.assertIn('--source ${probepi}:8734', cams)

    def test_the_hub_lets_through_the_names_this_takes(self):
        route = re.search(r'locations\."~ \\"\^/api/cams/\(\?<cam>(.+?)\)\$\\""',
                          self.read_env("HUB_CONTAINER_NIX", "app/hub/container.nix"))
        self.assertIsNotNone(route, "the hub's camera route moved shape")
        self.assertEqual(route.group(1), bc.NAME)

    def test_the_player_reads_these_records(self):
        js = self.read_env("HUB_CAMS_JS", "app/hub/site/cams.js")
        self.assertIn(f"const HEAD = {RECORD.size};", js)
        for kind in ("H", "J", "S"):
            self.assertIn(f'case "{kind}":', js)


if __name__ == "__main__":
    unittest.main()
