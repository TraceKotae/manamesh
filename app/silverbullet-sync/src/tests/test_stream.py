"""The stream against a real socket: what a server can do to a held-open response."""
from __future__ import annotations

import socket
import threading
import time

from sbsync import poke as pokemod


def serving(respond, accepts=10000):
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(64)
    count = []

    def serve():
        for _ in range(accepts):
            try:
                conn, _addr = listener.accept()
            except OSError:
                return
            try:
                conn.recv(65536)
                count.append(1)
                respond(conn)
            except OSError:
                pass
            finally:
                conn.close()

    threading.Thread(target=serve, daemon=True).start()
    return listener, listener.getsockname()[1], count


HEAD = (b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n")
OPEN = b'{"id":"o1","event":"open"}\n'


def chunk(data: bytes) -> bytes:
    return hex(len(data))[2:].encode() + b"\r\n" + data + b"\r\n"


def test_a_stream_cut_between_chunks_is_a_state(monkeypatch):
    monkeypatch.setattr(pokemod, "RETRY", 0.05)
    monkeypatch.setattr(pokemod, "CONNECT_READ_TIMEOUT", 2)
    listener, port, count = serving(lambda conn: conn.sendall(HEAD + chunk(OPEN)))
    try:
        poke = pokemod.Poke(f"http://127.0.0.1:{port}/topic")
        assert poke.wait(0.5, threading.Event()) is False
        print("   requests in 0.5 s:", len(count), poke.state())
    finally:
        listener.close()


def test_a_stream_cut_inside_a_chunk_is_a_state(monkeypatch):
    monkeypatch.setattr(pokemod, "RETRY", 0.05)
    monkeypatch.setattr(pokemod, "CONNECT_READ_TIMEOUT", 2)
    # a chunk announced as 0x40 bytes, of which 27 arrive before the connection ends
    listener, port, count = serving(lambda conn: conn.sendall(HEAD + b"40\r\n" + OPEN))
    try:
        poke = pokemod.Poke(f"http://127.0.0.1:{port}/topic")
        assert poke.wait(0.5, threading.Event()) is False          # "Never raises"
    finally:
        listener.close()


def test_a_stream_cut_inside_a_line_is_a_state(monkeypatch):
    monkeypatch.setattr(pokemod, "RETRY", 0.05)
    monkeypatch.setattr(pokemod, "CONNECT_READ_TIMEOUT", 2)
    listener, port, count = serving(
        lambda conn: conn.sendall(HEAD + chunk(OPEN) + chunk(b'{"id":"m1","event":"mess')))
    try:
        poke = pokemod.Poke(f"http://127.0.0.1:{port}/topic")
        assert poke.wait(0.5, threading.Event()) is False
        print("   ", poke.state())
    finally:
        listener.close()


def test_a_json_line_that_is_not_an_object_is_a_state(monkeypatch):
    monkeypatch.setattr(pokemod, "RETRY", 0.05)
    monkeypatch.setattr(pokemod, "CONNECT_READ_TIMEOUT", 2)
    listener, port, count = serving(lambda conn: conn.sendall(HEAD + chunk(b'"ok"\n') + b"0\r\n\r\n"))
    try:
        poke = pokemod.Poke(f"http://127.0.0.1:{port}/topic")
        assert poke.wait(0.5, threading.Event()) is False
    finally:
        listener.close()


def test_a_server_that_answers_and_closes_at_once_is_not_asked_without_pause(monkeypatch):
    monkeypatch.setattr(pokemod, "CONNECT_READ_TIMEOUT", 2)
    listener, port, count = serving(
        lambda conn: conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"))
    stamps = []
    try:
        poke = pokemod.Poke(f"http://127.0.0.1:{port}/topic", on_change=lambda: stamps.append(1))
        started = time.monotonic()
        assert poke.wait(1.0, threading.Event()) is False
        print(f"   requests in {time.monotonic() - started:.2f}s: {len(count)}; stamps: {len(stamps)}; "
              f"failures counted: {poke.failures}")
        assert len(count) < 20
    finally:
        listener.close()
