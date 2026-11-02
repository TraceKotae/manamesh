#!/usr/bin/env python3
"""obsidianai-box — msa2's launcher of the agent box (ADR-0095 §5; hosts/msa2/obsidianai-box.nix).

systemd starts one of these per connection on the box's socket (Accept=yes) — `serve <instance>`,
the connection on its stdin and stdout — and runs `cleanup <instance>` after it, however it ended
(ExecStopPost). It runs as root for three things alone: the run's two credential files, the run's
folders, and the uid it drops to; everything of the box itself — the share daemons, the relays to
the two doors, the monitor, and the hands that unpack and pack the run's tree — runs as the box's
uid, which has no account, no capability and /dev/kvm alone.

THE REQUEST is one line of JSON. Every kind carries these four keys, each a string:

  kind          what is asked — `selftest` (a box that asks no model; ./box_check.py asks for it),
                `turn` (a box that runs the agent's turn, ADR-0095 §2), `end` (no box: a
                conversation's storage deleted, at `!end` and the 30-day cleanup)
  profile       a profile of the static list the flake renders from obsidianai's vault profiles;
                it says which doors the box gets — a chat room squid and the gateway, a headless lane
                the gateway alone (ADR-0095 §4), and a profile that names Todoist a Todoist stand-in
                besides ([[obsidianai-gateway-todoist]]) — and which tools a turn may be offered
  conversation  whose storage the box gets: /var/lib/obsidianai-box/conversations/<conversation> —
                its home and /tmp, kept until `end`. A self-test's is new, and goes with it
  run           this run's name — squid's login and the gateway's map name it, its folder is
                /run/obsidianai-box/runs/<run>, its tree /var/lib/obsidianai-box/trees/<run>, and it
                is never used while its folder is there

and these besides, by kind (a key another kind carries is refused):

  tree_bytes    `turn`, and a `selftest` that takes a tree: the size of the tar that follows the
                request (after the prompt, for a turn) — the tree the box works on, at /tree. Regular
                files and folders alone are taken (`unpack`, as the box's uid)
  mounts_bytes  `turn` and `selftest` of a profile whose list names `mounts` — a chat room's read-only
                mounts (ADR-0095 §2) — and of no other: the size of the tar that follows the tree, a
                copy of each mount, every member under the path in the tree the list names for it. It
                is unpacked as the box's uid into the run's folder (ro/), shared with the box through a
                share daemon that refuses every write, and never handed back; the guest mounts each,
                read-only, on the empty folder of its tree the launcher makes for it there
                ([[obsidianai-box-readonly-mounts]])
  prompt_bytes  `turn`: the size of the prompt, UTF-8, that follows the request line
  turn          `turn`: the CLI's knobs — model, effort (or null), max_turns, tools (each one the
                profile names), session (a uuid), resume (true: --resume, false: --session-id) and cwd
                (the folder of the tree the agent stands in, relative: `vault`, or "" for its root)

The ids have the shape of a run's name in the doors' files (lowercase letters, digits, dashes).
Anything else — a key it does not know, a path, a profile not on the list, a tool the profile does
not name, a box of a profile with mounts without their copy or one with a copy it names none for, a
member of that copy outside its mounts, a tree that holds something where a mount goes, a body
shorter than it said — is refused, and why.

THE ANSWER is JSON lines: {"event": …} for the launcher's own steps; {"out": "<a line>"} for each line
the box writes, carried as data — no line of the box's can pass for the launcher's; for a turn with
the way out, one {"fetched": [...]}: squid's lines under the run's name, read after the box is off;
when the box ran its job to the end (`itself`, the job `success`), its tree handed back as data —
{"tree": "<base64>"} lines and one {"tree_end": {"bytes", "sha256", "skipped"}} (or {"error"}), the
whole of /tree as the box left it, packed as the box's uid without following anything; and last, one
{"end": …} that says how it ended:

  itself    the guest powered off after its job (its job's own ending in "job")
  outside   the launcher ended it: one of its clocks (named in "clock"), the asker gone — a write that
            failed, or a hangup seen within half a second while the box writes nothing — or a guest
            that did not power off
  no-start  the job never started within the start limit — the box could not be given
  failed    the box's own machinery failed: a share daemon, a relay, a door that never listed the run
  refused   the request, and why
  ended     an `end`: what of the conversation was deleted

THE CLOCKS (ADR-0095 §7), each a kind's in the config: its `ceiling`, from the box's start — every
turn's 4 hours — and a turn's `backstop`, from its CLI's first answer: the first line of the box's that
is a stream-json `result` with text (`is_answer`). A command the agent left running holds the CLI open
after its answer, for one more turn once the command is over; the backstop ends a run held that way.
A box can only shorten its own life with a result line of its own making, and the empty result a
resumed conversation opens with (a stopped command's notice, no turn) starts no clock. The end line
of a run a clock ended names it — "clock": "ceiling" or "backstop" — and the backstop's carries its
seconds ("backstop").

A turn's end line says what became of its tree: `handed-back`, or `parked` — a turn that did not run
to the end, or whose tree could not be handed back, leaves it in parked/<conversation>/<run>, out of
every box's view, until the conversation's `end` (ADR-0095 §6). Nothing of it is committed: a run
ended at its backstop keeps nothing either (Daniel, 2026-10-24: *"as recommended, keep nothing"*).

The unit fails only on `no-start` and `failed` (and on a crash), so a failed instance is msa2's fault
and nothing else, and its failed-unit row shows it; a refused or served request exits 0.
"""

import argparse
import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import secrets
import select
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import threading
import time

import doors_check
import doors_files

ID = doors_files.NAME
INSTANCE = re.compile(r"[0-9A-Za-z][0-9A-Za-z_.@-]{0,127}\Z")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,63}\Z")
CWD_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\Z")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
REQUEST_MAX = 65536
REQUEST_WAIT_S = 10
BODY_WAIT_S = 120
POWEROFF_GRACE_S = 30
LINE_MAX = 1 << 20
CHUNK = 48 * 1024           # a tree's piece on the answer: 64 KiB of base64, one line
MEMBERS_MAX = 200000
FETCHED_MAX = 300
SQUID_SETTLE_S = 0.5        # squid writes a tunnel's line when it closes: read until two looks agree
SQUID_WAIT_S = 3.0
KEYS = ("kind", "profile", "conversation", "run")
# what each kind carries besides KEYS: True must, False may — and mounts_bytes is a must exactly when
# the profile names mounts (parse_request)
EXTRA = {
    "selftest": {"tree_bytes": False, "mounts_bytes": False},
    "turn": {"turn": True, "prompt_bytes": True, "tree_bytes": True, "mounts_bytes": False},
    "end": {},
}
TURN_KEYS = ("model", "effort", "max_turns", "tools", "session", "resume", "cwd")


class Refused(Exception):
    """The request, not the box: answered `refused`, and the unit does not fail."""


class Failed(Exception):
    """The box's own machinery: answered `failed`, and the unit fails."""


def log(msg):
    sys.stderr.write("obsidianai-box: %s\n" % msg)
    sys.stderr.flush()


# ------------------------------------------------------------------ the request


def parse_request(raw, profiles, kinds, limits=None):
    limits = limits or {}
    try:
        req = json.loads(raw)
    except ValueError:
        raise Refused("the request is not one line of JSON")
    if not isinstance(req, dict):
        raise Refused("the request is not a JSON object")
    kind = req.get("kind")
    extra = EXTRA.get(kind, {}) if isinstance(kind, str) and kind in kinds else {}
    unknown = sorted(set(req) - set(KEYS) - set(extra))
    if unknown:
        raise Refused("the request names what this launcher does not know: %s" % ", ".join(unknown))
    missing = [k for k in KEYS if k not in req] + [k for k, must in extra.items() if must and k not in req]
    if missing:
        raise Refused("the request lacks %s" % ", ".join(missing))
    for k in KEYS:
        if not isinstance(req[k], str):
            raise Refused("%s is not a string" % k)
    if req["kind"] not in kinds:
        raise Refused("there is no kind %r — the kinds are %s" % (req["kind"], ", ".join(sorted(kinds))))
    if req["profile"] not in profiles:
        raise Refused("there is no profile %r on the list" % req["profile"])
    for k in ("conversation", "run"):
        if not ID.match(req[k]):
            raise Refused("%s is not an id of the fixed shape (lowercase letters, digits, dashes)" % k)
    for k, cap in (("prompt_bytes", limits.get("prompt_max", 1 << 20)),
                   ("tree_bytes", limits.get("tree_max", 1 << 30)),
                   ("mounts_bytes", limits.get("mounts_max", 1 << 28))):
        if k in req:
            n = req[k]
            if not isinstance(n, int) or isinstance(n, bool) or not 0 < n <= cap:
                raise Refused("%s is not a size between 1 and %d bytes" % (k, cap))
    if req["kind"] != "end":
        # a chat room's read-only mounts come with every box of it, and with no other's (ADR-0095 §2)
        mounts = profiles[req["profile"]].get("mounts") or []
        if mounts and "mounts_bytes" not in req:
            raise Refused("the profile %s reads %s: their copy comes with the request (mounts_bytes)"
                          % (req["profile"], ", ".join(mounts)))
        if not mounts and "mounts_bytes" in req:
            raise Refused("the profile %s names no read-only mount" % req["profile"])
    if "turn" in req:
        req["turn"] = parse_turn(req["turn"], profiles[req["profile"]].get("tools") or [])
    return req


def parse_turn(turn, may):
    """The CLI's knobs for a turn, each of its fixed shape; a tool the profile does not name is
    refused (ADR-0095 §5), never dropped."""
    if not isinstance(turn, dict):
        raise Refused("turn is not a JSON object")
    unknown = sorted(set(turn) - set(TURN_KEYS))
    if unknown:
        raise Refused("turn names what this launcher does not know: %s" % ", ".join(unknown))
    missing = [k for k in TURN_KEYS if k not in turn]
    if missing:
        raise Refused("turn lacks %s" % ", ".join(missing))
    if not isinstance(turn["model"], str) or not MODEL.match(turn["model"]):
        raise Refused("turn's model is not a model's name")
    if turn["effort"] is not None and turn["effort"] not in EFFORTS:
        raise Refused("turn's effort is none of %s" % ", ".join(EFFORTS))
    n = turn["max_turns"]
    if not isinstance(n, int) or isinstance(n, bool) or not 0 < n <= 10000:
        raise Refused("turn's max_turns is not a number between 1 and 10000")
    tools = turn["tools"]
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools) or len(set(tools)) != len(tools):
        raise Refused("turn's tools are not a list of names, each once")
    other = [t for t in tools if t not in may]
    if other:
        raise Refused("the profile does not name the tool%s %s" % ("s" if len(other) > 1 else "", ", ".join(other)))
    if not isinstance(turn["session"], str) or not UUID.match(turn["session"]):
        raise Refused("turn's session is not a uuid")
    if not isinstance(turn["resume"], bool):
        raise Refused("turn's resume is not true or false")
    cwd = turn["cwd"]
    if not isinstance(cwd, str) or (cwd and not all(CWD_PART.match(p) for p in cwd.split("/"))) \
            or ".." in cwd.split("/") or cwd.count("/") > 3:
        raise Refused("turn's cwd is not a folder of the tree, relative")
    return turn


def read_request(stream, wait=None):
    """One line from the asker, at most REQUEST_MAX bytes, within REQUEST_WAIT_S seconds:
    (the line, what came after it — the start of a body)."""
    wait = REQUEST_WAIT_S if wait is None else wait
    fd = stream.fileno()
    buf = b""
    deadline = time.monotonic() + wait
    while b"\n" not in buf:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            raise Refused("no request within %d s" % wait)
        chunk = os.read(fd, 4096)
        if not chunk:
            raise Refused("the asker closed before a whole request")
        buf += chunk
        if len(buf) > REQUEST_MAX:
            raise Refused("the request is longer than %d bytes" % REQUEST_MAX)
    line, rest = buf.split(b"\n", 1)
    return line.decode("utf-8", "replace"), rest


class Body:
    """What follows the request line, read to the byte it said, within one deadline."""

    def __init__(self, stream, first, wait=None):
        self.fd = stream.fileno()
        self.buf = first
        self.deadline = time.monotonic() + (BODY_WAIT_S if wait is None else wait)

    def chunks(self, n):
        while n > 0:
            if not self.buf:
                left = self.deadline - time.monotonic()
                if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                    raise Refused("the body did not come within %d s" % BODY_WAIT_S)
                self.buf = os.read(self.fd, 1 << 16)
                if not self.buf:
                    raise Refused("the asker closed before the body it announced")
            piece, self.buf = self.buf[:n], self.buf[n:]
            n -= len(piece)
            yield piece

    def read(self, n):
        return b"".join(self.chunks(n))


# ------------------------------------------------------------------ as the box


def is_root():
    return os.geteuid() == 0


def box_ids(cfg):
    """The uid and gid the box's processes run as — the box's own on msa2; the launcher's own where
    it runs without root (its tests), which is the one case it drops nothing."""
    if is_root():
        return cfg["box_uid"], cfg["box_uid"]
    return os.getuid(), os.getgid()


def as_box(cfg, argv):
    if not is_root():
        return list(argv)
    uid, gid = box_ids(cfg)
    return [cfg["tools"]["setpriv"], "--reuid=%d" % uid, "--regid=%d" % gid, "--clear-groups",
            "--inh-caps=-all", "--no-new-privs", "--"] + list(argv)


def own_hand(mode, *args):
    """This file run as one of its hands (`unpack`, `pack`) — what as_box wraps."""
    return [sys.executable, os.path.abspath(__file__), mode] + [str(a) for a in args]


def give(cfg, path):
    """The path to the box's uid, never following a link."""
    if is_root():
        uid, gid = box_ids(cfg)
        os.chown(path, uid, gid, follow_symlinks=False)


def delete_as_box(cfg, path):
    """A folder the box has written: its contents deleted as the box's uid — so nothing the box left
    behind, a link least of all, is ever followed with root's rights — and the folder itself by
    root, from the root-owned folder above it."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if not os.path.isdir(path) or os.path.islink(path):
        raise Failed("%s is not a folder — not deleted" % path)
    rc = subprocess.run(as_box(cfg, [cfg["tools"]["find"], path, "-mindepth", "1", "-delete"]),
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300, check=False)
    if rc.returncode != 0:
        raise Failed("could not empty %s as the box: %s" % (path, rc.stderr.decode()[-200:]))
    del st
    os.rmdir(path)


# ------------------------------------------------------------------ the run's places


def places(cfg, req):
    run_dir = os.path.join(cfg["runs"], req["run"])
    return {
        "run": run_dir,
        "conv": os.path.join(cfg["conversations"], req["conversation"]),
        "lock": os.path.join(cfg["locks"], req["conversation"] + ".lock"),
        "tree": os.path.join(cfg["trees"], req["run"]),
        "parked": os.path.join(cfg["parked"], req["conversation"]),
    }


def instance_file(cfg, instance):
    if not INSTANCE.match(instance):
        raise Failed("instance %r is not the shape systemd gives" % instance)
    return os.path.join(cfg["instances"], instance + ".json")


def write_json(path, obj, mode):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    try:
        os.write(fd, json.dumps(obj).encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(tmp, path)


def write_file(path, data, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        while data:
            data = data[os.write(fd, data):]
    finally:
        os.close(fd)


def lock_conversation(path):
    """The conversation's lock, held while the run lives (ADR-0095 §7: one run at a time within a
    conversation); released by the kernel when this process ends, however it ends."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise Refused("the conversation has a run open")
    return fd


def own_folder(cfg, path, what):
    """An existing folder of the box's own — never a link, never another's — or Failed."""
    uid, _gid = box_ids(cfg)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid:
        raise Failed("%s is not a folder of the box's — not used" % what)


def make_storage(cfg, conv_dir, kind):
    """The conversation's storage, its home and its /tmp. Returns whether this run made it. A link or
    a folder of another owner is refused, never followed; a self-test's storage is always new."""
    try:
        st = os.lstat(conv_dir)
    except FileNotFoundError:
        st = None
    if st is not None:
        if kind == "selftest":
            raise Refused("a self-test's storage is its own, and this conversation's exists")
        own_folder(cfg, conv_dir, "the conversation's storage")
        made = False
    else:
        os.mkdir(conv_dir, 0o700)
        give(cfg, conv_dir)
        made = True
    # home/ and tmp/ are made by the box's uid, inside the box's own folder
    rc = subprocess.run(as_box(cfg, [cfg["tools"]["mkdir"], "-p", "-m", "0700",
                                     os.path.join(conv_dir, "home"), os.path.join(conv_dir, "tmp")]),
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30, check=False)
    if rc.returncode != 0:
        raise Failed("could not make the storage's home and tmp: %s" % rc.stderr.decode()[-200:])
    return made


# ------------------------------------------------------------------ the tree, in and back


def tree_parts(name):
    """A member's name as plain parts of a relative path, or None."""
    if not isinstance(name, str) or not name or "\x00" in name or name.startswith("/"):
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or ".." in parts or len(parts) > 64:
        return None
    return parts


def kind_of(member):
    for test, name in ((member.issym, "link"), (member.islnk, "hard link"), (member.isfifo, "fifo"),
                       (member.ischr, "device"), (member.isblk, "device")):
        if test():
            return name
    return "member of type %r" % member.type


def make_dirs(dest, parts):
    path = dest
    for p in parts:
        path = os.path.join(path, p)
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            os.mkdir(path, 0o755)
            continue
        if not stat.S_ISDIR(st.st_mode):
            raise ValueError("%s is in the way of a folder" % "/".join(parts))


def unpack(dest, src, within=None, what="the tree"):
    """A tar the asker sent, into `dest` — as the box's uid on msa2: regular files and folders
    alone, each name a plain relative path, nothing written twice. With `within` — for the mounts'
    copy, the paths its profile mounts — every member lies under one of them (a folder above one is
    let be), and each is made a folder, empty when the copy holds nothing of it. Returns None, or why
    not."""
    roots = [tree_parts(w) for w in within or ()]
    if None in roots:
        return "%s is to go under a path that is not plain" % what
    count = 0
    try:
        with tarfile.open(fileobj=src, mode="r|") as tar:
            for m in tar:
                count += 1
                if count > MEMBERS_MAX:
                    return "%s has more than %d members" % (what, MEMBERS_MAX)
                parts = tree_parts(m.name)
                if parts is None:
                    return "%s holds a member named %r" % (what, m.name[:120])
                if within is not None and not any(parts[:len(r)] == r for r in roots) \
                        and not (m.isdir() and any(r[:len(parts)] == parts for r in roots)):
                    return "%s holds %s, outside the profile's mounts" % (what, "/".join(parts))
                if m.isdir():
                    make_dirs(dest, parts)
                elif m.isreg():
                    make_dirs(dest, parts[:-1])
                    fd = os.open(os.path.join(dest, *parts), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o755 if m.mode & 0o100 else 0o644)
                    with os.fdopen(fd, "wb") as out:
                        shutil.copyfileobj(tar.extractfile(m), out, 1 << 16)
                else:
                    return "%s holds a %s at %s" % (what, kind_of(m), "/".join(parts))
        for r in roots:
            make_dirs(dest, r)
    except (tarfile.TarError, OSError, ValueError, EOFError) as exc:
        return "%s is not a tar this takes: %s: %s" % (what, type(exc).__name__, str(exc)[:200])
    return None


def mount_points(tree, paths):
    """The folder of the tree each read-only mount is mounted on — as the box's uid on msa2: made when
    it is not there, and refused when the tree holds anything there, which the mount would hide from
    the run and from nobody else. Returns None, or why not."""
    for path in paths:
        parts = tree_parts(path)
        if parts is None:
            return "the mount %r is not a plain path" % path
        try:
            make_dirs(tree, parts)
            if os.listdir(os.path.join(tree, *parts)):
                return "the tree holds files at %s, where the profile's read-only mount goes" % path
        except (OSError, ValueError) as exc:
            return "the tree has no place for the mount %s: %s" % (path, exc)
    return None


class TooLarge(Exception):
    pass


class Budget:
    """A writer that counts what passes and stops at `cap`."""

    def __init__(self, out, cap):
        self.out, self.cap, self.n = out, cap, 0

    def write(self, data):
        self.n += len(data)
        if self.n > self.cap:
            raise TooLarge()
        self.out.write(data)
        return len(data)

    def flush(self):
        self.out.flush()


def pack(src, cap, out):
    """The whole of `src` as a tar on `out` — as the box's uid on msa2, after the box is off: every
    folder, file, link and fifo by its name and type, a regular file with its bytes, nothing followed.
    What cannot be read is named in the summary and left out. Returns (summary, exit code)."""
    skipped = []
    members = 0

    def note(err):
        skipped.append({"path": os.path.relpath(getattr(err, "filename", src) or src, src), "why": err.strerror or str(err)})

    try:
        with tarfile.open(fileobj=Budget(out, cap), mode="w|", format=tarfile.PAX_FORMAT) as tar:
            for root, dirs, files in os.walk(src, topdown=True, onerror=note, followlinks=False):
                dirs.sort()
                for name in dirs + sorted(files):
                    full = os.path.join(root, name)
                    rel = os.path.relpath(full, src)
                    try:
                        info = tar.gettarinfo(full, arcname=rel)
                    except OSError as exc:
                        skipped.append({"path": rel, "why": exc.strerror or str(exc)})
                        continue
                    if info is None:
                        skipped.append({"path": rel, "why": "a socket"})
                        continue
                    members += 1
                    if info.isreg():
                        try:
                            fd = os.open(full, os.O_RDONLY | os.O_NOFOLLOW)
                        except OSError as exc:
                            members -= 1
                            skipped.append({"path": rel, "why": exc.strerror or str(exc)})
                            continue
                        with os.fdopen(fd, "rb") as fh:
                            tar.addfile(info, fh)
                    else:
                        info.size = 0
                        tar.addfile(info)
    except TooLarge:
        return {"error": "too-large", "cap": cap}, 4
    return {"members": members, "skipped": skipped[:100]}, 0


def unpack_tree(cfg, dest, body, n, within=()):
    """The asker's tar, `n` bytes of `body`, unpacked into `dest` by the box's own hand — every member
    under one of `within`, when it names any (the mounts' copy)."""
    p = subprocess.Popen(as_box(cfg, own_hand("unpack", dest, *within)), stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        try:
            for piece in body.chunks(n):
                p.stdin.write(piece)
        except BrokenPipeError:
            pass        # the hand refused early; its own line says why
        finally:
            try:
                p.stdin.close()
            except BrokenPipeError:
                pass
        rc = p.wait(timeout=BODY_WAIT_S)
        err = p.stderr.read().decode("utf-8", "replace").strip()
    except Refused:
        p.kill()
        p.wait()
        raise
    finally:
        p.stderr.close()
    if rc != 0:
        raise Refused(err.splitlines()[-1] if err else "the tree was not taken (exit %d)" % rc)


def make_mount_points(cfg, tree_dir, mounts):
    """The empty folder of the tree each mount goes on, made by the box's own hand (`mount_points`)."""
    rc = subprocess.run(as_box(cfg, own_hand("mountpoints", tree_dir, *mounts)), stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE, timeout=60, check=False)
    if rc.returncode != 0:
        err = rc.stderr.decode("utf-8", "replace").strip()
        raise Refused(err.splitlines()[-1] if err else "the tree's mount points were not made (exit %d)" % rc.returncode)


def hand_back(cfg, asker, tree_dir):
    """The whole tree, packed by the box's own hand, said as {"tree"} lines and one {"tree_end"}.
    Returns whether it all reached the asker."""
    p = subprocess.Popen(as_box(cfg, own_hand("pack", tree_dir, cfg.get("tree_max", 1 << 30))),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    digest = hashlib.sha256()
    n = 0
    err = b""
    try:
        while True:
            piece = p.stdout.read(CHUNK)
            if not piece:
                break
            n += len(piece)
            digest.update(piece)
            asker.say({"tree": base64.b64encode(piece).decode("ascii")})
            if asker.gone:
                p.kill()
                break
        rc = p.wait(timeout=300)
        err = p.stderr.read()
    finally:
        p.stdout.close()
        p.stderr.close()
    try:
        summary = json.loads(err.decode("utf-8", "replace").strip().splitlines()[-1])
    except (ValueError, IndexError):
        summary = {"error": "the pack said nothing (exit %s)" % rc}
    if rc != 0 or "error" in summary:
        asker.say({"tree_end": {"error": summary.get("error") or "the pack failed (exit %s)" % rc}})
        return False
    asker.say({"tree_end": {"bytes": n, "sha256": digest.hexdigest(), "members": summary.get("members"),
                            "skipped": summary.get("skipped", [])}})
    return not asker.gone


def park(cfg, req, tree_dir):
    """A turn's tree that is not handed back, into parked/<conversation>/<run> — out of every box's
    view, deleted with the conversation (ADR-0095 §6). One rename: both are on the same disk."""
    p = places(cfg, req)
    try:
        os.lstat(p["parked"])
    except FileNotFoundError:
        os.mkdir(p["parked"], 0o700)
        give(cfg, p["parked"])
    own_folder(cfg, p["parked"], "the conversation's parked trees")
    os.rename(tree_dir, os.path.join(p["parked"], req["run"]))


# ------------------------------------------------------------------ the doors


def apr1(cfg, password):
    done = subprocess.run([cfg["tools"]["openssl"], "passwd", "-apr1", "-stdin"],
                          input=password.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=20, check=False)
    out = done.stdout.decode().strip()
    if done.returncode != 0 or not out.startswith("$apr1$"):
        raise Failed("openssl made no apr1 hash")
    return out


def owner(cfg, door):
    """The owner and group a door's file is written with — root and the door's uid for squid's
    logins, the gateway's uid for its map (hosts/msa2/obsidianai-doors.nix); the launcher's own
    where it runs without root."""
    if not is_root():
        return os.getuid(), os.getgid()
    d = cfg["doors"][door]
    return (0, d["uid"]) if door == "squid" else (d["uid"], d["uid"])


# How the gateway is asked whether it lists a stand-in, without anything reaching the API or Todoist: a
# method the path does not take, refused 403 when the stand-in is listed and 401 when it is not
# (app/obsidianai-gateway/config/forward.conf and nginx.conf).
LISTED_BY = {"model": ("GET", "/v1/messages"), "todoist": ("DELETE", "/todoist/api/v1/tasks")}


def gateway_lists(cfg, standin, timeout=3.0, which="model"):
    """Does the gateway list this stand-in, a run's model stand-in or its Todoist one? (LISTED_BY)"""
    d = cfg["doors"]["gateway"]
    method, path = LISTED_BY[which]
    try:
        conn = http.client.HTTPConnection(d["address"], d["port"], timeout=timeout)
        conn.request(method, path, headers={"Authorization": "Bearer " + standin})
        status = conn.getresponse().status
        conn.close()
        return status
    except (OSError, http.client.HTTPException):
        return None


def wait_listed(cfg, standin, limit, done, sleep=0.1, todoist=None):
    """Three answers running that list the stand-in — and the run's Todoist stand-in, when it has one
    — a reload's outgoing worker answers on the old list for a moment (doors_files' writer rule) —
    within `limit` seconds; sets `done` with the verdict."""
    deadline = time.monotonic() + limit
    streak = 0
    while time.monotonic() < deadline:
        listed = gateway_lists(cfg, standin) == 403 and (
            todoist is None or gateway_lists(cfg, todoist, which="todoist") == 403)
        streak = streak + 1 if listed else 0
        if streak >= 3:
            done["listed"] = True
            break
        time.sleep(sleep)
    done.setdefault("listed", False)
    done["event"].set()


def squid_mark(path):
    """Where squid's log stands: its file and size, so a run reads only what came after."""
    try:
        st = os.stat(path)
        return [st.st_ino, st.st_size]
    except OSError:
        return None


def read_from(path, offset):
    with open(path, "rb") as fh:
        fh.seek(offset)
        return fh.read().decode("utf-8", "replace").splitlines()


def squid_lines_since(path, mark):
    """The lines squid wrote since `mark` — across a rotation: the file it was then, renamed beside
    the new one by logrotate's dateext (delaycompress leaves it plain for a day), read on from the
    mark, then the new file whole. None when the log cannot be read."""
    if mark is None:
        return None
    ino, size = mark
    try:
        st = os.stat(path)
    except OSError:
        st = None
    try:
        if st is not None and st.st_ino == ino:
            return read_from(path, size)
        lines, found = [], False
        folder = os.path.dirname(path)
        for name in sorted(os.listdir(folder)):
            old = os.path.join(folder, name)
            try:
                if os.stat(old).st_ino == ino:
                    lines += read_from(old, size)
                    found = True
                    break
            except OSError:
                continue
        if st is None and not found:
            return None
        if st is not None:
            lines += read_from(path, 0)
        return lines
    except OSError:
        return None


def fetched(path, mark, run, sleep=time.sleep, clock=time.monotonic):
    """The run's own lines in squid's log, as {method, url, status, verdict, server} — squid writes a
    tunnel's line when it closes, so they are read until two looks agree."""
    deadline = clock() + SQUID_WAIT_S
    last = None
    while True:
        lines = squid_lines_since(path, mark)
        if lines is None:
            return None
        mine = [p for p in map(doors_check.parse_log_line, lines) if p and p["user"] == run]
        if mine == last or clock() >= deadline:
            return [{k: p[k] for k in ("method", "url", "status", "verdict", "server")} for p in mine]
        last = mine
        sleep(SQUID_SETTLE_S)


# ------------------------------------------------------------------ the box


class Box:
    def __init__(self, cfg, req, run_dir, conv_dir, tree_dir, way_out):
        self.cfg, self.req, self.dir, self.conv, self.tree, self.way_out = cfg, req, run_dir, conv_dir, tree_dir, way_out
        self.procs = []
        self.monitor = None

    def spawn(self, name, argv):
        out = open(os.path.join(self.dir, "log", name + ".log"), "wb")
        p = subprocess.Popen(as_box(self.cfg, argv), cwd=self.dir, stdin=subprocess.DEVNULL,
                             stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        out.close()
        self.procs.append((name, p))
        return p

    def wait_socket(self, rel, proc, what, wait=5.0):
        path = os.path.join(self.dir, rel)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if os.path.exists(path):
                return
            if proc.poll() is not None:
                break
            time.sleep(0.01)
        raise Failed("%s made no socket (%s)" % (what, self.tail("log/%s.log" % what, 3)))

    def tail(self, rel, n):
        try:
            with open(os.path.join(self.dir, rel), "rb") as fh:
                lines = fh.read()[-8192:].decode("utf-8", "replace").strip().splitlines()
            return " | ".join(lines[-n:]) or "empty"
        except OSError:
            return "unread"

    def start_shares_and_relays(self):
        t = self.cfg["tools"]
        uid, gid = box_ids(self.cfg)
        idmap = ["--translate-uid", "map:1000:%d:1" % uid, "--translate-gid", "map:1000:%d:1" % gid]
        # `ro`, the run's read-only mounts (ADR-0095 §2) — empty for a profile with none, so the guest's
        # share is always there — through a daemon that refuses the guest every write, whatever its
        # mount says
        for tag, shared, readonly in (("work", "work", False), ("conv", self.conv, False),
                                      ("tree", self.tree, False), ("ro", "ro", True)):
            name = "virtiofsd-" + tag
            p = self.spawn(name, [t["virtiofsd"], "--socket-path", "run/virtiofs-%s.sock" % tag,
                                  "--shared-dir", shared, "--sandbox", "namespace"] + idmap
                           + (["--readonly"] if readonly else []))
            self.wait_socket("run/virtiofs-%s.sock" % tag, p, name)
        doors = ["gateway"] + (["squid"] if self.way_out else [])
        for door in doors:
            d = self.cfg["doors"][door]
            port = self.cfg["door_ports"][door]
            name = "relay-" + door
            p = self.spawn(name, [t["socat"], "UNIX-LISTEN:run/vsock.sock_%d,fork" % port,
                                  "TCP:%s:%d" % (d["address"], d["port"])])
            self.wait_socket("run/vsock.sock_%d" % port, p, name)

    def start_monitor(self):
        g = self.cfg["guest"]
        with open(os.path.join(g, "cmdline"), encoding="utf-8") as fh:
            cmdline = fh.read().strip()
        self.monitor = self.spawn("monitor", [
            self.cfg["tools"]["monitor"],
            "--kernel", os.path.join(g, "kernel"), "--initramfs", os.path.join(g, "initrd"),
            "--cmdline", cmdline,
            "--cpus", "boot=%d" % self.cfg["cpus"],
            "--memory", "size=%s,shared=on" % self.cfg["memory"],
            # the type named: cloud-hypervisor 52 warns that guessing it goes in a later release
            "--disk", "path=%s,readonly=on,image_type=raw" % os.path.join(g, "store.erofs"),
            "--fs", "tag=work,socket=run/virtiofs-work.sock", "tag=conv,socket=run/virtiofs-conv.sock",
            "tag=tree,socket=run/virtiofs-tree.sock", "tag=ro,socket=run/virtiofs-ro.sock",
            "--vsock", "cid=3,socket=run/vsock.sock",
            "--serial", "file=log/serial.log", "--console", "off"])

    def stop(self):
        """Every process of the run, the monitor first; what does not leave is killed."""
        order = sorted(self.procs, key=lambda np: np[0] != "monitor")
        for _name, p in order:
            if p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass
        deadline = time.monotonic() + 10
        for _name, p in order:
            try:
                p.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                try:
                    p.kill()
                except OSError:
                    pass
                p.wait()


# ------------------------------------------------------------------ serve


class Asker:
    """The connection: JSON lines out. A write that fails means the asker has gone, and so does a
    hangup seen while nothing is written (`hung_up`)."""

    def __init__(self, out):
        self.out = out
        self.gone = False

    def hung_up(self):
        """Whether the asker has gone, without writing: a box that writes nothing — a run held open by
        a command it left running, a long command in the foreground — would otherwise learn of it only
        at its backstop or its ceiling, holding its conversation's lock and a place on the socket the
        while (a worker that restarts asks again, and is refused). The worker shuts its writing side
        once its request is sent, which shows as POLLRDHUP alone; a socket it has closed shows POLLHUP,
        and a pipe whose reader has gone POLLERR (measured 2026-10-24)."""
        if self.gone:
            return True
        try:
            fd = self.out.fileno()
        except (AttributeError, OSError, ValueError):
            return False
        poller = select.poll()
        poller.register(fd, 0)          # POLLHUP, POLLERR and POLLNVAL are reported unasked
        if any(ev & (select.POLLHUP | select.POLLERR | select.POLLNVAL) for _, ev in poller.poll(0)):
            self.gone = True
        return self.gone

    def say(self, obj):
        if self.gone:
            return
        try:
            self.out.write((json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8"))
            self.out.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            self.gone = True


def end_conversation(cfg, req, p, state, ifile):
    """`end`: the conversation's storage and its parked trees, deleted as the box's uid — refused
    while a run of it is open. The lock goes with them."""
    fd = lock_conversation(p["lock"])
    try:
        gone = []
        for what in ("conv", "parked"):
            if os.path.lexists(p[what]):
                delete_as_box(cfg, p[what])
                gone.append("storage" if what == "conv" else "parked")
        os.unlink(p["lock"])
    finally:
        os.close(fd)
    state["ended"] = gone
    write_json(ifile, state, 0o600)
    return {"end": "ended", "deleted": gone}


def serve(cfg, instance, stdin, stdout, clock=time.monotonic):
    asker = Asker(stdout)
    t0 = clock()
    try:
        with open(cfg["profiles"], encoding="utf-8") as fh:
            profiles = json.load(fh)
        raw, first = read_request(stdin)
        req = parse_request(raw, profiles, cfg["kinds"], cfg)
    except Refused as why:
        asker.say({"end": "refused", "why": str(why)})
        log("refused: %s" % why)
        return 0
    way_out = bool(profiles[req["profile"]].get("way_out"))
    todoist = bool(profiles[req["profile"]].get("todoist"))
    mounts = list(profiles[req["profile"]].get("mounts") or [])
    p = places(cfg, req)
    state = {"run": req["run"], "conversation": req["conversation"], "kind": req["kind"],
             "conv_made": False, "squid": way_out and req["kind"] != "end",
             "todoist": todoist and req["kind"] != "end"}
    ifile = instance_file(cfg, instance)
    write_json(ifile, state, 0o600)
    if req["kind"] == "end":
        try:
            end = end_conversation(cfg, req, p, state, ifile)
        except Refused as why:
            asker.say({"end": "refused", "why": str(why)})
            log("end of %s refused: %s" % (req["conversation"], why))
            return 0
        except (Failed, OSError) as why:
            asker.say({"end": "failed", "why": str(why)})
            log("end of %s failed: %s" % (req["conversation"], why))
            return 1
        end["seconds"] = round(clock() - t0, 3)
        asker.say(end)
        log("conversation %s ended: %s" % (req["conversation"], ", ".join(end["deleted"]) or "nothing there"))
        return 0
    held = []
    try:
        return serve_box(cfg, req, p, state, ifile, asker, stdin, first, way_out, todoist, mounts, t0, clock, held)
    finally:
        for fd in held:
            os.close(fd)


def serve_box(cfg, req, p, state, ifile, asker, stdin, first, way_out, todoist, mounts, t0, clock, held):
    """A self-test's or a turn's run, from the conversation's lock — kept in `held`, for serve to let
    go of once the run is over, however it ended — to its end line."""
    box = None
    has_tree = "tree_bytes" in req
    try:
        held.append(lock_conversation(p["lock"]))
        try:
            os.mkdir(p["run"], 0o700)
        except FileExistsError:
            raise Refused("run %s was used before" % req["run"])
        state["run_made"] = True
        write_json(ifile, state, 0o600)
        state["conv_made"] = make_storage(cfg, p["conv"], req["kind"])
        write_json(ifile, state, 0o600)
        for sub in ("work", "run", "log"):
            os.mkdir(os.path.join(p["run"], sub), 0o700)

        # the run's tree, on disk; and what the asker sent after its request — the prompt, the tree
        try:
            os.mkdir(p["tree"], 0o700)
        except FileExistsError:
            raise Refused("run %s has a tree already" % req["run"])
        give(cfg, p["tree"])
        state["tree"] = "made"
        write_json(ifile, state, 0o600)
        body = Body(stdin, first)
        if req["kind"] == "turn":
            prompt = body.read(req["prompt_bytes"])
            try:
                prompt.decode("utf-8")
            except UnicodeDecodeError:
                raise Refused("the prompt is not UTF-8")
            write_file(os.path.join(p["run"], "work", "prompt.txt"), prompt, 0o400)
            write_json(os.path.join(p["run"], "work", "turn.json"), req["turn"], 0o400)
        if has_tree:
            unpack_tree(cfg, p["tree"], body, req["tree_bytes"])
        say_fetched = way_out and req["kind"] == "turn"
        mark = squid_mark(cfg["squid_log"]) if say_fetched else None

        # the run's credentials, the doors' own files written the one way (doors_files)
        standin = "sk-ant-oat01-BOX-%s-%s" % (req["run"], secrets.token_hex(24))
        login = None
        if way_out:
            password = secrets.token_hex(16)
            uid, gid = owner(cfg, "squid")
            doors_files.set_login(cfg["doors"]["squid"]["logins"], req["run"], apr1(cfg, password), uid, gid)
            login = "%s:%s" % (req["run"], password)
        uid, gid = owner(cfg, "gateway")
        reload_flag = cfg["doors"]["gateway"]["reload_flag"]
        doors_files.set_standin(cfg["doors"]["gateway"]["standins"], req["run"], standin, uid, gid,
                                reload_flag=reload_flag)
        # a profile that names Todoist: a stand-in of the Todoist list besides, which opens the three
        # calls the `todoist` command makes and nothing else (app/obsidianai-gateway/config/nginx.conf)
        todoist_standin = None
        if todoist:
            todoist_standin = "todoist-BOX-%s-%s" % (req["run"], secrets.token_hex(24))
            doors_files.set_standin(cfg["doors"]["gateway"]["todoist_standins"], req["run"], todoist_standin,
                                    uid, gid, reload_flag=reload_flag)

        # the run's folder: made and written by root, then given to the box whole
        write_json(os.path.join(p["run"], "work", "request.json"),
                   {"kind": req["kind"], "run": req["run"], "profile": req["profile"],
                    "conversation": req["conversation"],
                    "doors": {"squid": way_out, "gateway": True, "todoist": todoist},
                    "tree": has_tree, "mounts": mounts}, 0o400)
        write_json(os.path.join(p["run"], "work", "doors.json"),
                   {"squid": login, "standin": standin, "todoist": todoist_standin}, 0o400)
        stream_path = os.path.join(p["run"], "run", "vsock.sock_%d" % cfg["stream_port"])
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        cwd = os.getcwd()
        os.chdir(p["run"])
        try:
            listener.bind("run/vsock.sock_%d" % cfg["stream_port"])
        finally:
            os.chdir(cwd)
        listener.listen(1)
        os.chmod(stream_path, 0o600)
        os.mkdir(os.path.join(p["run"], "ro"), 0o700)
        given = ["work/request.json", "work/doors.json"]
        if req["kind"] == "turn":
            given += ["work/prompt.txt", "work/turn.json"]
        for rel in given + ["run/vsock.sock_%d" % cfg["stream_port"], "work", "run", "log", "ro", "."]:
            give(cfg, os.path.join(p["run"], rel))

        # the run's read-only mounts (ADR-0095 §2): their copy, the last of what the asker sent, unpacked
        # by the box's own hand into the run's folder — the share the guest mounts each from — and in the
        # tree the empty folder each is mounted on. Never handed back: of a mount, the tree's own share
        # holds that empty folder and nothing more.
        if mounts:
            unpack_tree(cfg, os.path.join(p["run"], "ro"), body, req["mounts_bytes"], within=mounts)
            make_mount_points(cfg, p["tree"], mounts)

        box = Box(cfg, req, p["run"], p["conv"], p["tree"], way_out)
        log("run %s: %s for %s, doors %s%s%s%s" % (req["run"], req["kind"], req["profile"],
                                                    "squid and gateway" if way_out else "gateway alone",
                                                    ", Todoist through the gateway" if todoist else "",
                                                    ", a tree of %d bytes" % req["tree_bytes"] if has_tree else "",
                                                    ", read-only %s (%d bytes)" % (", ".join(mounts), req["mounts_bytes"])
                                                    if mounts else ""))
        box.start_shares_and_relays()
        listed = {"event": threading.Event()}
        threading.Thread(target=wait_listed, args=(cfg, standin, cfg["listed_limit"], listed),
                         kwargs={"todoist": todoist_standin}, daemon=True).start()
        t_boot = clock()
        box.start_monitor()
        asker.say({"event": "booting", "run": req["run"], "profile": req["profile"],
                   "doors": (["squid", "gateway"] if way_out else ["gateway"]) + (["todoist"] if todoist else [])})
        end = run_box(cfg, req, box, listener, listed, asker, t_boot, clock)
    except (Refused, Failed) as why:
        if box is not None:
            box.stop()
        if state.get("tree"):
            state["tree"] = "dropped"       # the agent never had it: nothing of a run to keep
            write_json(ifile, state, 0o600)
        if isinstance(why, Refused):
            asker.say({"end": "refused", "why": str(why)})
            log("run %s refused: %s" % (req["run"], why))
            return 0
        asker.say({"end": "failed", "why": str(why), "seconds": round(clock() - t0, 3)})
        log("run %s failed: %s" % (req["run"], why))
        return 1

    # the box is off: what squid saw of it (None when its log could not be read), and its tree —
    # handed back, or parked when the agent had it and did not run to the end
    if say_fetched:
        got = fetched(cfg["squid_log"], mark, req["run"])
        asker.say({"fetched": got[:FETCHED_MAX] if got is not None else None,
                   "more": max(0, len(got) - FETCHED_MAX) if got is not None else 0})
    if has_tree:
        finished = end["end"] == "itself" and (end.get("job") or "").split()[:1] == ["success"]
        if finished and hand_back(cfg, asker, p["tree"]):
            state["tree"] = "handed-back"
        elif req["kind"] == "turn" and end.get("to_start") is not None:
            park(cfg, req, p["tree"])
            state["tree"] = "parked"
        else:
            state["tree"] = "dropped"
        write_json(ifile, state, 0o600)
        end["tree"] = state["tree"]
    end["seconds"] = round(clock() - t0, 3)
    asker.say(end)
    log("run %s ended %s after %.1f s%s%s" % (req["run"], end["end"], end["seconds"],
                                               ", job " + end["job"] if end.get("job") else "",
                                               ", its tree " + end["tree"] if end.get("tree") else ""))
    if end["end"] != "itself" or (end.get("job") or "").split()[:1] != ["success"]:
        log("run %s: the guest's console ends: %s" % (req["run"], box.tail("log/serial.log", 6)))
    return 1 if end["end"] == "no-start" else 0


def is_answer(line):
    """Whether a line of the box's is its CLI's answer: a stream-json `result` with text. Read for the
    backstop's clock alone (the header's THE CLOCKS) — the line is still data, handed on as it came."""
    if '"result"' not in line:
        return False
    try:
        obj = json.loads(line)
    except ValueError:
        return False
    return (isinstance(obj, dict) and obj.get("type") == "result"
            and isinstance(obj.get("result"), str) and obj["result"].strip() != "")


def run_box(cfg, req, box, listener, listed, asker, t_boot, clock):
    """The run from the monitor's start to its end: the job's start mark, the go once the doors know
    the run, every line handed on, and the clocks."""
    ceiling = cfg["kinds"][req["kind"]]["ceiling"]
    backstop = cfg["kinds"][req["kind"]].get("backstop")
    start_limit = cfg["start_limit"]
    conn = None
    try:
        while conn is None:
            left = start_limit - (clock() - t_boot)
            if box.monitor.poll() is not None:
                box.stop()
                return {"end": "no-start", "why": "the monitor left (%s) before the job started" % box.monitor.returncode}
            if left <= 0:
                box.stop()
                return {"end": "no-start", "why": "no job within %d s" % start_limit}
            if select.select([listener], [], [], min(left, 0.2))[0]:
                conn, _ = listener.accept()
    finally:
        listener.close()
    stream = LineReader(conn)
    first = stream.next(max(0.1, start_limit - (clock() - t_boot)))
    if not (isinstance(first, str) and '"started"' in first):
        box.stop()
        conn.close()
        return {"end": "no-start", "why": "the job connected but did not say it started"}
    to_start = round(clock() - t_boot, 3)
    asker.say({"event": "started", "seconds": to_start})

    if not listed["event"].wait(timeout=max(0.0, cfg["listed_limit"] - (clock() - t_boot))) or not listed["listed"]:
        box.stop()
        conn.close()
        raise Failed("the gateway never listed the run's stand-in within %d s" % cfg["listed_limit"])
    try:
        conn.sendall(b'{"go":true}\n')
    except OSError:
        pass

    ended = None
    answered = None          # when the CLI's first answer came — the backstop counts from it
    while True:
        if asker.hung_up():
            ended = ("outside", "the asker has gone", None)
            break
        if clock() - t_boot > ceiling:
            ended = ("outside", "the run's ceiling of %d s" % ceiling, "ceiling")
            break
        if answered is not None and clock() - answered > backstop:
            ended = ("outside", "its backstop, %d s after its first answer" % backstop, "backstop")
            break
        line = stream.next(0.5)
        if line is None:
            if stream.closed:
                break
            if box.monitor.poll() is not None:
                break
            continue
        if answered is None and backstop is not None and is_answer(line):
            answered = clock()
        asker.say({"out": line})
    if ended is None:
        # the job is over: the guest powers off by itself
        try:
            box.monitor.wait(timeout=POWEROFF_GRACE_S)
            ended = ("itself", "", None)
        except subprocess.TimeoutExpired:
            ended = ("outside", "the guest did not power off within %d s of its job" % POWEROFF_GRACE_S, None)
    box.stop()
    try:
        conn.close()
    except OSError:
        pass
    job = None
    try:
        with open(os.path.join(box.dir, "work", "job.exit"), encoding="utf-8") as fh:
            job = fh.read().strip()[:80] or None
    except OSError:
        pass
    end = {"end": ended[0], "job": job, "to_start": to_start}
    if ended[1]:
        end["why"] = ended[1]
    if ended[2]:
        end["clock"] = ended[2]
        if ended[2] == "backstop":
            end["backstop"] = backstop
    return end


class LineReader:
    """Lines from the box's stream, each at most LINE_MAX bytes; `closed` once the box hung up."""

    def __init__(self, conn):
        self.conn = conn
        self.buf = b""
        self.closed = False

    def next(self, timeout):
        deadline = time.monotonic() + timeout
        while b"\n" not in self.buf:
            if self.closed:
                if self.buf:
                    line, self.buf = self.buf, b""
                    return line.decode("utf-8", "replace")
                return None
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.conn], [], [], left)[0]:
                return None
            chunk = self.conn.recv(65536)
            if not chunk:
                self.closed = True
                continue
            self.buf += chunk
            if len(self.buf) > LINE_MAX and b"\n" not in self.buf:
                line, self.buf = self.buf[:LINE_MAX], b""
                return line.decode("utf-8", "replace") + " [cut at %d bytes]" % LINE_MAX
        line, _, self.buf = self.buf.partition(b"\n")
        return line.decode("utf-8", "replace")


# ------------------------------------------------------------------ cleanup


def cleanup(cfg, instance):
    """After every run, however it ended (ExecStopPost): both credentials dropped, the run's folder
    gone, its tree gone — or parked, for a turn whose tree was never handed back — and a self-test's
    storage and lock gone. Idempotent; a step that cannot be done fails the unit. An `end` wrote no
    credentials and made no folder, and its cleanup touches neither."""
    ifile = instance_file(cfg, instance)
    try:
        with open(ifile, encoding="utf-8") as fh:
            state = json.load(fh)
    except FileNotFoundError:
        return 0
    run, conv = state["run"], state["conversation"]
    if not (ID.match(run) and ID.match(conv)):
        log("cleanup: %s names no run of the fixed shape — left for a person" % ifile)
        return 1
    bad = []
    if state.get("kind") != "end":
        try:
            uid, gid = owner(cfg, "gateway")
            doors_files.drop_standin(cfg["doors"]["gateway"]["standins"], run, uid, gid,
                                     reload_flag=cfg["doors"]["gateway"]["reload_flag"])
        except (OSError, ValueError) as exc:
            bad.append("the gateway's stand-in (%s)" % type(exc).__name__)
    if state.get("todoist"):
        try:
            uid, gid = owner(cfg, "gateway")
            doors_files.drop_standin(cfg["doors"]["gateway"]["todoist_standins"], run, uid, gid,
                                     reload_flag=cfg["doors"]["gateway"]["reload_flag"])
        except (OSError, ValueError) as exc:
            bad.append("the gateway's Todoist stand-in (%s)" % type(exc).__name__)
    if state.get("squid"):
        try:
            uid, gid = owner(cfg, "squid")
            doors_files.drop_login(cfg["doors"]["squid"]["logins"], run, uid, gid)
        except (OSError, ValueError) as exc:
            bad.append("squid's login (%s)" % type(exc).__name__)
    p = places(cfg, state)
    if state.get("run_made"):
        try:
            delete_as_box(cfg, p["run"])
        except (Failed, OSError) as exc:
            bad.append("the run's folder (%s)" % exc)
    if state.get("tree") and os.path.lexists(p["tree"]):
        try:
            if state.get("kind") == "turn" and state["tree"] not in ("handed-back", "dropped"):
                park(cfg, state, p["tree"])     # a turn that died before its tree was handed back
                log("cleanup: run %s's tree parked" % run)
            else:
                delete_as_box(cfg, p["tree"])
        except (Failed, OSError) as exc:
            bad.append("the run's tree (%s)" % exc)
    if state.get("kind") == "selftest" and state.get("conv_made"):
        try:
            delete_as_box(cfg, p["conv"])
        except (Failed, OSError) as exc:
            bad.append("the self-test's storage (%s)" % exc)
        # its conversation was this run's alone, so its lock is too — the kernel let go of it with serve
        try:
            os.unlink(p["lock"])
        except FileNotFoundError:
            pass
        except OSError as exc:
            bad.append("the self-test's lock (%s)" % exc)
    if bad:
        log("cleanup of run %s left: %s" % (run, "; ".join(bad)))
        return 1
    os.unlink(ifile)
    return 0


# ------------------------------------------------------------------ main


def hand(argv):
    """`unpack <dest> [<mount>…]` (a tar on stdin: the tree, or with its mounts named the mounts'
    copy), `mountpoints <tree> <mount>…` and `pack <src> <cap>` (a tar on stdout): the hands as_box
    runs as the box's uid. A refusal is one line on stderr; pack's last line is its summary."""
    if argv[0] == "unpack" and len(argv) >= 2:
        within = argv[2:] or None
        why = unpack(argv[1], sys.stdin.buffer, within, "the mounts' copy" if within else "the tree")
        if why:
            sys.stderr.write(why + "\n")
            return 3
        return 0
    if argv[0] == "mountpoints" and len(argv) >= 3:
        why = mount_points(argv[1], argv[2:])
        if why:
            sys.stderr.write(why + "\n")
            return 3
        return 0
    if argv[0] == "pack" and len(argv) == 3:
        summary, rc = pack(argv[1], int(argv[2]), sys.stdout.buffer)
        sys.stdout.buffer.flush()
        sys.stderr.write(json.dumps(summary) + "\n")
        return rc
    sys.stderr.write("usage: unpack <dest> [<mount>...] | mountpoints <tree> <mount>... | pack <src> <cap>\n")
    return 2


def main(argv):
    if argv and argv[0] in ("unpack", "mountpoints", "pack"):
        return hand(argv)
    ap = argparse.ArgumentParser(prog="obsidianai-box")
    ap.add_argument("--config", required=True)
    ap.add_argument("action", choices=("serve", "cleanup"))
    ap.add_argument("instance")
    a = ap.parse_args(argv)
    with open(a.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    if a.action == "cleanup":
        return cleanup(cfg, a.instance)
    return serve(cfg, a.instance, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
