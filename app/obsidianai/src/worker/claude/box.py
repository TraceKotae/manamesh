"""The agent's box, as the worker asks for it (ADR-0095 §5; hosts/msa2/obsidianai-box/launcher.py).

The worker's side of the box's socket — bound read-only into this container, and the worker unit's
alone to open (its group, `obsidianai-box-client`). One request a connection: a JSON line, then for a
turn its prompt and the tree as a tar; the answer is JSON lines, read here as they come (the
launcher's header is the protocol). Everything the answer carries is data: the CLI's stream, squid's
lines for the run, the tree as the box left it — what of the tree is committed is
claude/handback.py's call, never this file's.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import socket
import time
import uuid
from typing import NamedTuple

import box_ends

logger = logging.getLogger(__name__)

SOCKET = os.environ.get("OBSIDIANAI_BOX_SOCKET", "/run/obsidianai-box-socket/box.sock")
# A turn's ceiling is the launcher's (4 h, ADR-0095 §7); this only bounds a socket gone silent.
ANSWER_WAIT_S = 4 * 3600 + 15 * 60
CONNECT_WAIT_S = 30
# How often an asker's `tick` is called while the answer comes (runner.py's held answers time their
# hold there): about once a second, whether lines arrive or not.
TICK_S = 1.0
# How long a turn waits for a place on a full socket, and how often it asks again (`run_turn`): the
# boxed loops' three runs and the self-test's box fill it, and a self-test's look takes seconds.
BUSY_WAIT_S = 120
BUSY_STEP_S = 2


class BoxError(RuntimeError):
    """The box could not be given or was refused, or its answer could not be read. str() is the
    reason, in words a room can show."""


class BoxBusy(BoxError):
    """The socket let the connection go before the launcher said a word. systemd does that when all
    its places are taken (`MaxConnections`: the boxed loops' three runs and the self-test's box — an
    `end` beside them is a fifth, measured on msa2 2026-10-24: *"Too many incoming connections (4),
    dropping connection."*, the asker reading a reset), and so would a launcher that died at once,
    which msa2's failed-unit row sees. Nothing was started for it, so asking again is safe."""


class BoxAnswer(NamedTuple):
    stream: str                 # the CLI's own stream-json lines, as one text — runner._read parses it
    exit_code: int | None       # the CLI's exit, from the job's own line; None when it said none
    stderr: str                 # the tail of the CLI's stderr, as the job sent it
    fetched: list[dict] | None  # squid's lines under the run; None when squid's log was unread
    tree: bytes | None          # the tree as the box left it; None when it was not handed back
    end: dict                   # the launcher's end line


def new_run_id() -> str:
    """A run's name, never used twice: squid's login and the gateway's map name it."""
    return "run-" + uuid.uuid4().hex[:24]


def _connect(socket_path: str, wait: float) -> socket.socket:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(CONNECT_WAIT_S)
    try:
        s.connect(socket_path)
    except OSError as exc:
        s.close()
        raise BoxError(f"the box's socket could not be reached ({type(exc).__name__}: {exc})") from None
    s.settimeout(wait)
    return s


def _lines(s: socket.socket, wait: float, tick=None, clock=time.monotonic):
    """The answer's lines as they come, each a JSON object; a line that is not one is a broken answer.
    A socket quiet for `wait` seconds has gone silent; one that lets go before a word was said was too
    busy to serve (BoxBusy). The launcher's end line makes the answer whole, however the connection ends
    after it: a request it refuses before reading its body leaves that body unread when it goes, and the
    kernel answers the asker with a reset after the line ([[obsidianai-box-refusal-unread]]). `tick`,
    when given, is called about every TICK_S meanwhile — between lines, and while none come."""
    buf = b""
    said = ended = False
    s.settimeout(TICK_S if tick else wait)
    heard = ticked = clock()
    while True:
        try:
            chunk = s.recv(1 << 16)
        except socket.timeout:
            if tick is None or clock() - heard >= wait:
                raise BoxError("the box's answer went silent") from None
            chunk = None
        except OSError as exc:
            if not said:
                raise BoxBusy(f"the box's socket let the connection go before a word ({type(exc).__name__})") from None
            if ended and not buf.strip():
                break
            raise BoxError(f"the box's connection broke ({type(exc).__name__})") from None
        if chunk == b"":
            if not said:
                raise BoxBusy("the box's socket closed the connection before a word")
            break
        if chunk:
            said = True
            heard = clock()
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if line.strip():
                    obj = _parse(line)
                    ended = _is_end(obj)
                    yield obj
        if tick and clock() - ticked >= TICK_S:
            ticked = clock()
            tick()
    if buf.strip():
        yield _parse(buf)


def _parse(line: bytes) -> dict:
    try:
        obj = json.loads(line)
    except ValueError:
        raise BoxError("the box's answer holds a line that is not JSON") from None
    if not isinstance(obj, dict):
        raise BoxError("the box's answer holds a line that is not an object")
    return obj


def _is_end(obj: dict) -> bool:
    """Whether a line is the launcher's end line, its answer's last: nothing a box wrote can pass for
    one — those are the lines with "out"."""
    return "end" in obj and "out" not in obj


def ask(request: dict, body: bytes = b"", *, socket_path: str = SOCKET,
        wait: float = ANSWER_WAIT_S, on_line=None, tick=None) -> list[dict]:
    """One request and its whole answer, every line — each handed to `on_line` as it comes, with
    `tick` called about every TICK_S meanwhile (`_lines`). A send the socket lets go of is still
    answered: the launcher refuses a request before it has read the body, and its word is there to read;
    systemd lets a connection go when the socket is full, and says none (`_lines`: BoxBusy)."""
    s = _connect(socket_path, wait)
    try:
        try:
            s.sendall((json.dumps(request) + "\n").encode() + body)
        except OSError:
            pass                    # let go while the request was on its way: what was said is read
        else:
            try:
                s.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        lines = []
        for obj in _lines(s, wait, tick):
            lines.append(obj)
            if on_line:
                on_line(obj)
        return lines
    finally:
        s.close()


def run_turn(prompt: str, tree: bytes, *, profile: str, conversation: str, run: str, model: str,
             effort: str | None, max_turns: int, tools: list[str], session: str, resume: bool,
             cwd: str, mounts: bytes = b"", socket_path: str = SOCKET, wait: float = ANSWER_WAIT_S,
             on_line=None, tick=None, busy_wait: int = BUSY_WAIT_S, busy_step: int = BUSY_STEP_S) -> BoxAnswer:
    """The agent's turn in a box of its own: the request, its prompt and tree — and the copy of its
    room's read-only mounts, when it has any (handback.export_mounts) — and the answer taken apart,
    its lines handed to `on_line` as they come (`ask`). A full socket is asked again every
    BUSY_STEP_S for up to BUSY_WAIT_S. Raises BoxError when the launcher refused it or could not give
    a box, or the socket stayed full."""
    data = prompt.encode("utf-8")
    request = {
        "kind": "turn", "profile": profile, "conversation": conversation, "run": run,
        "turn": {"model": model, "effort": effort, "max_turns": max_turns, "tools": list(tools),
                 "session": session, "resume": resume, "cwd": cwd},
        "prompt_bytes": len(data), "tree_bytes": len(tree),
    }
    if mounts:
        request["mounts_bytes"] = len(mounts)
    waited = 0
    while True:
        try:
            lines = ask(request, data + tree + mounts, socket_path=socket_path, wait=wait, on_line=on_line,
                        tick=tick)
            break
        except BoxBusy as exc:
            if waited >= busy_wait:
                raise BoxError(f"the box's socket stayed full for {waited} s ({exc})") from None
            logger.info("The box's socket is full; run %s asks again in %d s (%s)", run, busy_step, exc)
            time.sleep(busy_step)
            waited += busy_step
    return read_answer(lines)


def read_answer(lines: list[dict]) -> BoxAnswer:
    """A turn's answer taken apart. The box's own lines are data: a line of the CLI's is kept as it
    came; the job's closing line ({"job": "cli-exit"}) gives the CLI's exit; nothing a box wrote can
    pass for the launcher's — those are the lines without "out"."""
    if not lines or not _is_end(lines[-1]):
        raise BoxError("the box's answer has no end line")
    end = lines[-1]
    if end["end"] in ("refused", "failed", "no-start"):
        raise BoxError(f"the box {_ENDED[end['end']]}: {end.get('why') or 'no reason given'}")
    stream: list[str] = []
    exit_code, stderr = None, ""
    fetched = None
    pieces: list[bytes] = []
    tree_end = None
    for x in lines[:-1]:
        if "out" in x:
            raw = x["out"] if isinstance(x["out"], str) else ""
            try:
                obj = json.loads(raw)
            except ValueError:
                obj = None
            if isinstance(obj, dict) and obj.get("job") == "cli-exit" and "type" not in obj:
                exit_code = obj.get("code") if isinstance(obj.get("code"), int) else None
                stderr = str(obj.get("stderr") or "")[-4000:]
            else:
                stream.append(raw)
        elif "fetched" in x:
            fetched = x["fetched"] if isinstance(x["fetched"], list) else None
        elif "tree" in x and isinstance(x["tree"], str):
            try:
                pieces.append(base64.b64decode(x["tree"], validate=True))
            except ValueError:
                raise BoxError("the box's tree came back in a piece that is not base64") from None
        elif "tree_end" in x:
            tree_end = x["tree_end"] if isinstance(x["tree_end"], dict) else {}
    tree = None
    if end.get("tree") == "handed-back":
        data = b"".join(pieces)
        if (tree_end is None or "error" in tree_end or tree_end.get("bytes") != len(data)
                or tree_end.get("sha256") != hashlib.sha256(data).hexdigest()):
            raise BoxError("the box's tree came back incomplete")
        tree = data
    return BoxAnswer("\n".join(stream), exit_code, stderr, fetched, tree, end)


_ENDED = {"refused": "was refused", "failed": "could not be given", "no-start": "did not start"}


def end_conversation(conversation: str, profile: str, *, socket_path: str = SOCKET) -> dict:
    """A conversation's storage and parked trees deleted (`!end`, the 30-day cleanup, `!endall`).
    Returns the end line; raises BoxError when the launcher could not be asked."""
    lines = ask({"kind": "end", "profile": profile, "conversation": conversation, "run": new_run_id()},
                socket_path=socket_path, wait=120)
    if not lines or "end" not in lines[-1]:
        raise BoxError("the box's socket gave no end line")
    return lines[-1]


# --------------------------------------------------------------------- !end's way to the box


def drain_ends(ends_dir: str | None = None, end=end_conversation) -> int:
    """Every conversation box_ends.mark_end marked has its storage deleted; a mark goes once its end
    is answered `ended`, and stays for the next drain while a run of it is still open. A mark the
    launcher refuses for any other reason is dropped, said in the journal — it would be refused again.
    Returns how many were ended."""
    done = 0
    for conversation, profile, path in box_ends.pending(ends_dir):
        try:
            answer = end(conversation, profile)
        except BoxError as exc:
            logger.warning("The box storage of conversation %s was not ended yet: %s", conversation, exc)
            continue
        state, why = answer.get("end"), answer.get("why") or ""
        if state == "ended":
            box_ends.done(path)
            done += 1
            logger.info("Ended the box storage of conversation %s: %s", conversation,
                        ", ".join(answer.get("deleted") or []) or "nothing there")
        elif state == "refused" and "run open" in why:
            logger.info("The box storage of conversation %s waits for its open run", conversation)
        elif state == "refused":
            box_ends.done(path)
            logger.error("The box refused to end conversation %s (%s); its mark is dropped", conversation, why)
        else:
            logger.error("The box could not end conversation %s: %s", conversation, why or answer)
    return done
