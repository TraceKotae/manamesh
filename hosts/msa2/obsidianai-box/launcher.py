#!/usr/bin/env python3
"""obsidianai-box — msa2's launcher of the agent box (ADR-0095 §5; hosts/msa2/obsidianai-box.nix).

systemd starts one of these per connection on the box's socket (Accept=yes) — `serve <instance>`,
the connection on its stdin and stdout — and runs `cleanup <instance>` after it, however it ended
(ExecStopPost). It runs as root for three things alone: the run's two credential files, the run's
folders, and the uid it drops to; everything of the box itself — the share daemons, the relays to
the two doors, the monitor — runs as the box's uid, which has no account, no capability and
/dev/kvm alone.

THE REQUEST is one line of JSON with exactly these four keys, each a string:

  kind          what the box does — `selftest` (asks no model; ./box_check.py asks for it)
  profile       a profile of the static list the flake renders from obsidianai's vault profiles;
                it says which doors the box gets: a chat room squid and the gateway, a headless lane
                the gateway alone (ADR-0095 §4)
  conversation  whose storage the box gets: /var/lib/obsidianai-box/conversations/<conversation> —
                its home and /tmp. A self-test's is new, and goes with it
  run           this run's name — squid's login and the gateway's map name it, its folder is
                /run/obsidianai-box/runs/<run>, and it is never used twice

The two ids have the shape of a run's name in the doors' files (lowercase letters, digits, dashes).
Anything else — a key it does not know, a path, a profile not on the list — is refused, and why.

THE ANSWER is JSON lines: {"event": …} for the launcher's own steps; {"out": "<a line>"} for each line
the box writes, carried as data — no line of the box's can pass for the launcher's; and last, one
{"end": …} that says how the run ended:

  itself    the guest powered off after its job (its job's own ending in "job")
  outside   the launcher ended it: its clock, the asker gone, or a guest that did not power off
  no-start  the job never started within the start limit — the box could not be given
  failed    the box's own machinery failed: a share daemon, a relay, a door that never listed the run
  refused   the request, and why

The unit fails only on `no-start` and `failed` (and on a crash), so a failed instance is msa2's fault
and nothing else, and its failed-unit row shows it; a refused or served request exits 0.
"""

import argparse
import fcntl
import http.client
import json
import os
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import threading
import time

import doors_files

ID = doors_files.NAME
INSTANCE = re.compile(r"[0-9A-Za-z][0-9A-Za-z_.@-]{0,127}\Z")
REQUEST_MAX = 65536
REQUEST_WAIT_S = 10
POWEROFF_GRACE_S = 30
LINE_MAX = 1 << 20
KEYS = ("kind", "profile", "conversation", "run")


class Refused(Exception):
    """The request, not the box: answered `refused`, and the unit does not fail."""


class Failed(Exception):
    """The box's own machinery: answered `failed`, and the unit fails."""


def log(msg):
    sys.stderr.write("obsidianai-box: %s\n" % msg)
    sys.stderr.flush()


# ------------------------------------------------------------------ the request


def parse_request(raw, profiles, kinds):
    try:
        req = json.loads(raw)
    except ValueError:
        raise Refused("the request is not one line of JSON")
    if not isinstance(req, dict):
        raise Refused("the request is not a JSON object")
    unknown = sorted(set(req) - set(KEYS))
    if unknown:
        raise Refused("the request names what this launcher does not know: %s" % ", ".join(unknown))
    missing = [k for k in KEYS if k not in req]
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
    return req


def read_request(stream, wait=None):
    """One line from the asker, at most REQUEST_MAX bytes, within REQUEST_WAIT_S seconds."""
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
    return buf.split(b"\n", 1)[0].decode("utf-8", "replace")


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


def make_storage(cfg, conv_dir, kind):
    """The conversation's storage, its home and its /tmp. Returns whether this run made it. A link or
    a folder of another owner is refused, never followed; a self-test's storage is always new."""
    uid, _gid = box_ids(cfg)
    try:
        st = os.lstat(conv_dir)
    except FileNotFoundError:
        st = None
    if st is not None:
        if kind == "selftest":
            raise Refused("a self-test's storage is its own, and this conversation's exists")
        if not os.path.isdir(conv_dir) or os.path.islink(conv_dir) or st.st_uid != uid:
            raise Failed("the conversation's storage is not a folder of the box's — not used")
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


def gateway_lists(cfg, standin, timeout=3.0):
    """Does the gateway list this stand-in? A GET is refused 403 for its method when it does and 401
    when it does not (app/obsidianai-gateway/config/forward.conf); nothing reaches the API."""
    d = cfg["doors"]["gateway"]
    try:
        conn = http.client.HTTPConnection(d["address"], d["port"], timeout=timeout)
        conn.request("GET", "/v1/messages", headers={"Authorization": "Bearer " + standin})
        status = conn.getresponse().status
        conn.close()
        return status
    except (OSError, http.client.HTTPException):
        return None


def wait_listed(cfg, standin, limit, done, sleep=0.1):
    """Three answers running that list the stand-in — a reload's outgoing worker answers on the old
    list for a moment (doors_files' writer rule) — within `limit` seconds; sets `done` with the verdict."""
    deadline = time.monotonic() + limit
    streak = 0
    while time.monotonic() < deadline:
        streak = streak + 1 if gateway_lists(cfg, standin) == 403 else 0
        if streak >= 3:
            done["listed"] = True
            break
        time.sleep(sleep)
    done.setdefault("listed", False)
    done["event"].set()


# ------------------------------------------------------------------ the box


class Box:
    def __init__(self, cfg, req, run_dir, conv_dir, way_out):
        self.cfg, self.req, self.dir, self.conv, self.way_out = cfg, req, run_dir, conv_dir, way_out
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
        for tag, shared in (("work", "work"), ("conv", self.conv)):
            name = "virtiofsd-" + tag
            p = self.spawn(name, [t["virtiofsd"], "--socket-path", "run/virtiofs-%s.sock" % tag,
                                  "--shared-dir", shared, "--sandbox", "namespace"] + idmap)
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
    """The connection: JSON lines out. A write that fails means the asker has gone."""

    def __init__(self, out):
        self.out = out
        self.gone = False

    def say(self, obj):
        if self.gone:
            return
        try:
            self.out.write((json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8"))
            self.out.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            self.gone = True


def serve(cfg, instance, stdin, stdout, clock=time.monotonic):
    asker = Asker(stdout)
    t0 = clock()
    try:
        with open(cfg["profiles"], encoding="utf-8") as fh:
            profiles = json.load(fh)
        req = parse_request(read_request(stdin), profiles, cfg["kinds"])
    except Refused as why:
        asker.say({"end": "refused", "why": str(why)})
        log("refused: %s" % why)
        return 0
    way_out = bool(profiles[req["profile"]].get("way_out"))
    p = places(cfg, req)
    state = {"run": req["run"], "conversation": req["conversation"], "kind": req["kind"],
             "conv_made": False, "squid": way_out}
    ifile = instance_file(cfg, instance)
    write_json(ifile, state, 0o600)
    box = None
    try:
        lock_conversation(p["lock"])
        try:
            os.mkdir(p["run"], 0o700)
        except FileExistsError:
            raise Refused("run %s was used before" % req["run"])
        state["run_made"] = True
        write_json(ifile, state, 0o600)
        state["conv_made"] = make_storage(cfg, p["conv"], req["kind"])
        write_json(ifile, state, 0o600)

        # the run's credentials, the doors' own files written the one way (doors_files)
        standin = "sk-ant-oat01-BOX-%s-%s" % (req["run"], secrets.token_hex(24))
        login = None
        if way_out:
            password = secrets.token_hex(16)
            uid, gid = owner(cfg, "squid")
            doors_files.set_login(cfg["doors"]["squid"]["logins"], req["run"], apr1(cfg, password), uid, gid)
            login = "%s:%s" % (req["run"], password)
        uid, gid = owner(cfg, "gateway")
        doors_files.set_standin(cfg["doors"]["gateway"]["standins"], req["run"], standin, uid, gid)

        # the run's folder: made and written by root, then given to the box whole
        for sub in ("work", "run", "log"):
            os.mkdir(os.path.join(p["run"], sub), 0o700)
        write_json(os.path.join(p["run"], "work", "request.json"),
                   {"kind": req["kind"], "run": req["run"], "profile": req["profile"],
                    "conversation": req["conversation"], "doors": {"squid": way_out, "gateway": True}}, 0o400)
        write_json(os.path.join(p["run"], "work", "doors.json"), {"squid": login, "standin": standin}, 0o400)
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
        for rel in ("work/request.json", "work/doors.json", "run/vsock.sock_%d" % cfg["stream_port"],
                    "work", "run", "log", "."):
            give(cfg, os.path.join(p["run"], rel))

        box = Box(cfg, req, p["run"], p["conv"], way_out)
        log("run %s: %s for %s, doors %s" % (req["run"], req["kind"], req["profile"],
                                              "squid and gateway" if way_out else "gateway alone"))
        box.start_shares_and_relays()
        listed = {"event": threading.Event()}
        threading.Thread(target=wait_listed, args=(cfg, standin, cfg["listed_limit"], listed),
                         daemon=True).start()
        t_boot = clock()
        box.start_monitor()
        asker.say({"event": "booting", "run": req["run"], "profile": req["profile"],
                   "doors": ["squid", "gateway"] if way_out else ["gateway"]})
        end = run_box(cfg, req, box, listener, listed, asker, t_boot, clock)
    except Refused as why:
        if box is not None:
            box.stop()
        asker.say({"end": "refused", "why": str(why)})
        log("run %s refused: %s" % (req["run"], why))
        return 0
    except Failed as why:
        if box is not None:
            box.stop()
        asker.say({"end": "failed", "why": str(why), "seconds": round(clock() - t0, 3)})
        log("run %s failed: %s" % (req["run"], why))
        return 1
    end["seconds"] = round(clock() - t0, 3)
    asker.say(end)
    log("run %s ended %s after %.1f s%s" % (req["run"], end["end"], end["seconds"],
                                             ", job " + end["job"] if end.get("job") else ""))
    if end["end"] != "itself" or (end.get("job") or "").split()[:1] != ["success"]:
        log("run %s: the guest's console ends: %s" % (req["run"], box.tail("log/serial.log", 6)))
    return 1 if end["end"] == "no-start" else 0


def run_box(cfg, req, box, listener, listed, asker, t_boot, clock):
    """The run from the monitor's start to its end: the job's start mark, the go once the doors know
    the run, every line handed on, and the clocks."""
    ceiling = cfg["kinds"][req["kind"]]["ceiling"]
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
    while True:
        if asker.gone:
            ended = ("outside", "the asker has gone")
            break
        if clock() - t_boot > ceiling:
            ended = ("outside", "the run's ceiling of %d s" % ceiling)
            break
        line = stream.next(0.5)
        if line is None:
            if stream.closed:
                break
            if box.monitor.poll() is not None:
                break
            continue
        asker.say({"out": line})
    if ended is None:
        # the job is over: the guest powers off by itself
        try:
            box.monitor.wait(timeout=POWEROFF_GRACE_S)
            ended = ("itself", "")
        except subprocess.TimeoutExpired:
            ended = ("outside", "the guest did not power off within %d s of its job" % POWEROFF_GRACE_S)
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
    gone, a self-test's storage and lock gone. Idempotent; a step that cannot be done fails the unit."""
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
    try:
        uid, gid = owner(cfg, "gateway")
        doors_files.drop_standin(cfg["doors"]["gateway"]["standins"], run, uid, gid)
    except (OSError, ValueError) as exc:
        bad.append("the gateway's stand-in (%s)" % type(exc).__name__)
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


def main(argv):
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
