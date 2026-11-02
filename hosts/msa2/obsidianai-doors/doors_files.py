"""The doors' two credential files, written the one way both doors can read safely.

hosts/msa2/obsidianai-doors.nix: squid reads each run's name and apr1 hash from a htpasswd file and
reads it again by itself when it changes; the gateway reads each run's stand-in from an nginx map and
is reloaded when a write leaves the flag beside it. Root writes both — the doors' check on every look,
and the box's launcher for every run (../obsidianai-box/launcher.py) — so a writer:

  * takes the lock beside the file (`.lock` in its folder) for the whole read-change-write, so two
    writers never lose each other's lines;
  * writes a whole new file beside it, with the owner and mode the door reads it by, and renames it
    into place — a door never reads half a file, and a folder bound into a seat sees the new file
    (a bind of the FILE would keep the old one, the reason both seats bind the folder);
  * gives the new file an mtime a whole second past the old one's: squid's helper reads its file
    again only when that second changes, so a line written in the second of its last read stayed
    unseen — a run's login refused 407 until some later write (msa2's drill, 2026-10-23; reproduced
    on NixMain five times in five);
  * leaves the reload's flag after a stand-in write that changed a list, after the rename, so the
    reload it starts reads that write — an argument every stand-in write must name, so no writer can
    forget it (why a flag and not a watch on the lists: obsidianai-doors.nix);
  * never prints a password, a hash or a stand-in.

A name is lowercase letters, digits and dashes — the shape every run's name has, and the one that
cannot break either format (a colon in htpasswd, a quote or a semicolon in the map).
"""

import fcntl
import os
import re
import time

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")


def _name(name):
    if not NAME.match(name):
        raise ValueError("a run's name is lowercase letters, digits and dashes")
    return name


def _rewrite(path, keep, add, uid, gid, mode):
    """Under the folder's lock: every line `keep` keeps, then `add` (a line or None), written to a new
    file renamed onto `path`, its mtime a second past the old file's. Returns whether the file's text
    changed."""
    folder = os.path.dirname(path) or "."
    with open(os.path.join(folder, ".lock"), "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with open(path, encoding="utf-8") as fh:
                old = fh.read()
                was = int(os.fstat(fh.fileno()).st_mtime)
        except FileNotFoundError:
            old, was = "", 0
        lines = [line for line in old.splitlines() if line.strip() and keep(line)]
        if add is not None:
            lines.append(add)
        new = "".join(line + "\n" for line in lines)
        if new == old:
            return False
        tmp = "%s.%d.tmp" % (path, os.getpid())
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, new.encode("utf-8"))
            os.fchown(fd, uid, gid)
            os.fchmod(fd, mode)
            when = max(int(time.time()), was + 1)  # the second moves on, even past the clock
            os.utime(fd, (when, when))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, path)
        return True


def _login_of(line):
    return line.split(":", 1)[0]


def set_login(path, name, apr1_hash, uid, gid, mode=0o640):
    """squid's file: `name:hash`, one a run. The hash is openssl's apr1 (squid's basic_ncsa_auth
    takes apr1 and $1$, never {SHA} — measured on NixMain, 2026-10-19)."""
    _name(name)
    if not apr1_hash.startswith("$apr1$") or any(c in apr1_hash for c in ":\n "):
        raise ValueError("not an apr1 hash")
    return _rewrite(path, lambda line: _login_of(line) != name, "%s:%s" % (name, apr1_hash),
                    uid, gid, mode)


def drop_login(path, name, uid, gid, mode=0o640):
    _name(name)
    return _rewrite(path, lambda line: _login_of(line) != name, None, uid, gid, mode)


def logins(path):
    """The names in squid's file, and nothing of their hashes."""
    try:
        with open(path, encoding="utf-8") as fh:
            return [_login_of(line) for line in fh.read().splitlines() if line.strip()]
    except FileNotFoundError:
        return []


STANDIN_LINE = re.compile(r'"Bearer ([^"\\\s;]+)" ([a-z0-9][a-z0-9-]*);\Z')


def _standin_of(line):
    m = STANDIN_LINE.match(line.strip())
    return m.group(2) if m else None


def _flag_reload(changed, reload_flag):
    """Leave the gateway's reload flag when a list changed; a flag already there stays one flag."""
    if changed:
        os.close(os.open(reload_flag, os.O_WRONLY | os.O_CREAT, 0o600))
    return changed


def set_standin(path, name, standin, uid, gid, mode=0o400, *, reload_flag):
    """The gateway's map: `"Bearer <stand-in>" <name>;`, one a run. A stand-in that nginx would read
    differently — a quote, a backslash, a space, a semicolon — is refused here, never written."""
    _name(name)
    if not standin or not re.match(r"[A-Za-z0-9._~+/=-]+\Z", standin):
        raise ValueError("a stand-in is letters, digits and -._~+/= alone")
    return _flag_reload(_rewrite(path, lambda line: _standin_of(line) != name,
                                 '"Bearer %s" %s;' % (standin, name), uid, gid, mode), reload_flag)


def drop_standin(path, name, uid, gid, mode=0o400, *, reload_flag):
    _name(name)
    return _flag_reload(_rewrite(path, lambda line: _standin_of(line) != name, None, uid, gid, mode),
                        reload_flag)


def standins(path):
    """The names in the gateway's map, and nothing of their stand-ins. A line this cannot read is
    named "?" — a map nginx may refuse at its next reload."""
    try:
        with open(path, encoding="utf-8") as fh:
            return [_standin_of(line) or "?" for line in fh.read().splitlines() if line.strip()]
    except FileNotFoundError:
        return []
