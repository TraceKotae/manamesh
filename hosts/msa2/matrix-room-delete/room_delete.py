"""msa2's side of the room-delete socket (../matrix-room-delete.nix; ADR-0030, amended 2026-12-02).

One connection, one request, as a line of JSON: {"rooms": ["!…", …]} — one to `max_rooms` room ids
of the two shapes Synapse gives them (room version 12's `!` and 43 characters, an older room's
`!letters:<server>`), never a path and never a command. The answer is one line: {"results": [{"room",
"outcome", "why"}, …]}, each room `deleted`, `gone` (Synapse no longer knows it), `refused` (not a
workspace of obsidianai's) or `failed`; or {"error": …} for a request refused whole. Then the
handler exits 0 when every room it was allowed to delete is gone, and 1 when one is not — so msa2's
failed-unit row says so, the agent box's convention.

The work happens inside Synapse's pod (driver.py, through `docker exec` as ../matrix-users.nix runs
its own driver) as @svc-admin; the driver's inputs travel in the environment, never on a command
line. The token it kept is in `token_file`, root's alone in /run, and a request holds `lock_file` for
its whole run, so two requests never log in at once.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys

MAX_LINE = 64 * 1024
OUTCOMES = ("deleted", "gone", "refused", "failed")


def log(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def room_shape(server: str) -> re.Pattern:
    return re.compile(r"!(?:[A-Za-z0-9_-]{43}|[A-Za-z0-9]{1,255}:" + re.escape(server) + r")\Z")


def parse(line: bytes, cfg: dict) -> tuple[list[str], str | None]:
    """The request's rooms, in order and each once, or why the request is refused whole."""
    if len(line) > MAX_LINE or not line.endswith(b"\n"):
        return [], f"no request line of at most {MAX_LINE} bytes"
    try:
        req = json.loads(line)
    except ValueError:
        return [], "the request is not JSON"
    rooms = req.get("rooms") if isinstance(req, dict) else None
    if not isinstance(rooms, list) or not rooms:
        return [], 'the request names no rooms ({"rooms": [...]})'
    if len(rooms) > cfg["max_rooms"]:
        return [], f"{len(rooms)} rooms in one request — at most {cfg['max_rooms']}"
    shape = room_shape(cfg["server"])
    bad = [r for r in rooms if not isinstance(r, str) or not shape.match(r)]
    if bad:
        return [], f"not a room id of this server: {str(bad[0])[:80]!r}"
    return list(dict.fromkeys(rooms)), None


def read_token(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except FileNotFoundError:
        return ""


def write_token(path: str, token: str) -> None:
    tmp = f"{path}.{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(token)
    os.replace(tmp, path)


def run_driver(cfg: dict, rooms: list[str], token: str) -> tuple[list[dict], str, list[str]]:
    """Each room's result, the token the driver ended with, and its notes. A driver that could not
    be run, or whose answer is not one, makes every room `failed` with what went wrong."""
    with open(cfg["password_file"], encoding="utf-8") as fh:
        password = fh.read().strip()
    with open(cfg["driver"], "rb") as fh:
        source = fh.read()
    env = {
        "PATH": "/var/empty",
        "DOCKER_CONFIG": cfg["docker_config"],
        "ROOMS": json.dumps(rooms),
        "CREATOR": cfg["creator"],
        "TOKEN": token,
        "PASSWORD": password,
    }
    argv = [cfg["docker"], "exec", "-i"]
    for name in ("ROOMS", "CREATOR", "TOKEN", "PASSWORD"):
        argv += ["-e", name]          # the value from this process's environment, not the command line
    argv += [cfg["container"], "python3", "-"]
    timeout = cfg["per_room_seconds"] * len(rooms) + cfg["start_seconds"]

    def failed(why: str) -> tuple[list[dict], str, list[str]]:
        return [{"room": r, "outcome": "failed", "why": why} for r in rooms], token, []

    try:
        done = subprocess.run(argv, input=source, env=env, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return failed(f"the driver gave no answer in {timeout} s")
    except OSError as err:
        return failed(f"the driver could not be started: {err}")
    for line in done.stderr.decode("utf-8", "replace").splitlines()[-20:]:
        log(f"driver: {line}")
    out = done.stdout.decode("utf-8", "replace").strip().splitlines()
    try:
        answer = json.loads(out[-1]) if out else None
    except ValueError:
        answer = None
    results = answer.get("results") if isinstance(answer, dict) else None
    if done.returncode != 0 or not isinstance(results, list):
        return failed(f"the driver ended {done.returncode} without an answer")
    by_room = {r.get("room"): r for r in results if isinstance(r, dict)}
    held = []
    for room in rooms:
        r = by_room.get(room)
        if r is None or r.get("outcome") not in OUTCOMES:
            held.append({"room": room, "outcome": "failed", "why": "the driver said nothing of it"})
        else:
            held.append({"room": room, "outcome": r["outcome"], "why": str(r.get("why") or "")[:300]})
    kept = answer.get("token") if isinstance(answer.get("token"), str) else token
    notes = [str(n)[:300] for n in answer.get("notes") or [] if isinstance(n, str)]
    return held, kept, notes


def serve(cfg: dict, stdin, stdout) -> int:
    rooms, refusal = parse(stdin.readline(MAX_LINE + 1), cfg)
    if refusal:
        log(f"refused a request: {refusal}")
        answer = {"error": refusal}
        code = 0
    else:
        with open(cfg["lock_file"], "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            token = read_token(cfg["token_file"])
            results, kept, notes = run_driver(cfg, rooms, token)
            if kept and kept != token:
                write_token(cfg["token_file"], kept)
        for note in notes:
            log(note)
        for r in results:
            log(f"{r['outcome']} {r['room']}" + (f": {r['why']}" if r["why"] else ""))
        answer = {"results": results}
        code = 1 if any(r["outcome"] == "failed" for r in results) else 0
    try:
        stdout.write((json.dumps(answer) + "\n").encode())
        stdout.flush()
    except BrokenPipeError:
        log("the asker was gone before the answer")
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("command", choices=["serve"])
    args = ap.parse_args(argv)
    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    return serve(cfg, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    sys.exit(main())
