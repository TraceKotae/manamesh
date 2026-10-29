#!/usr/bin/env python3
"""unit-path-lint — a program a unit's PATH does not reach.

A service runs its shell scripts with the PATH systemd gives it: on NixOS, the unit's `path`
packages and coreutils, findutils, grep, sed and systemd. A script that calls a program outside
that PATH fails at that line — or, where the call sits in a guarded read or mid-pipe, says
nothing at all: msa2's health publisher swept its lane-1 containers blind from the day it
landed, because awk was never on its PATH and the guarded read turned "command not found" into
"no containers found" (unit-script-set-e-lint, 2026-08-28).

The check reads the built systems the way systemd will: each flake host's toplevel and its
lane-1 containers'. For every service the configuration declares it takes the unit file and its
drop-ins, the PATH they set, and every Exec line that runs a shell — the script NixOS wraps from
`script`, an ExecStart script of its own, a shell's `-c` string — and every command word of the
parsed text (shfmt's syntax tree, as the errexit lint reads it) must resolve:

  a name        to a bash builtin, a function of the script or of a file it sources, or a
                program on the PATH: the unit's, and every directory the script puts on PATH
                itself (`PATH=${pkgs.jq}/bin:$PATH`) — `/run/current-system/sw/bin` is that
                system's own packages, `/run/wrappers/bin` its setuid wrappers
  a store path  to a file that is there; whether it runs may be a `[ -x … ]` test's call — the
                pod loaders run an image only when it is a program
  the command   `exec`, `command`, `timeout`, `env`, `nice`, `nohup`, `setsid`, `stdbuf`,
  of a wrapper  `ionice`, `flock` and `xargs` run, `find -exec`'s, and a `bash -c` or `trap`
                string, read as the script it is

A file the script sources runs in the same shell: its top level is read with the script, and a
function of it only when the script names that function, as a command or as an argument — a
library serves many units, and a function a unit never calls needs nothing on that unit's PATH
(forge-retry.sh's ls_remote_sha needs git; pibuilder-fetch never calls it).

Not read, and counted in the summary: units the configuration does not declare — a package
ships units nothing starts (zfs-volume-wait has no PATH of its own and cannot reach wc, tr or
sleep; nothing wants it) — and Exec programs outside the store. Not read at all: a command word
built from an expansion, or a path outside the store (`/usr/bin/env`, a state directory's
program); a long option a wrapper takes with its value apart (`--signal KILL`),
after which its command is not read; what runs elsewhere or as someone else (`docker exec`,
`ssh`, `nsenter`, `systemd-run`, `sudo`, `runuser`); a command a function runs from its
arguments (`"$@"`); a PATH set by an EnvironmentFile.

A hit that is meant — the program is optional and the script asks for it first — carries
`path-ok: <reason>` in a comment on its line or the line above.

  unit-path-lint.py --systems SYSTEMS.json   [{"name", "toplevel", "units", "wrappers"}, …],
                                             as ci/unit-path.nix writes it
  unit-path-lint.py --self-test              every rule fired both ways, on systems it lays out
Exit 0 clean, 1 hits, 2 a usage error or something it could not read — unread is red: a bash
that lists no builtins, a declared unit the system holds nothing of, a text the parser cannot
read, a sourced file that is not there, a shell run with no PATH of its own, a name that a
directory it cannot list might hold.
"""
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile


def _errexit_lint():
    """The errexit lint beside this file: its shell reading is this one's."""
    spec = importlib.util.spec_from_file_location(
        "errexit_lint", os.path.join(os.path.dirname(os.path.abspath(__file__)), "errexit-lint.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sh = _errexit_lint()
Unread = sh.Unread

STORE = "/nix/store"
ROOT = ""  # the directory a system's paths are read under: the self-test's, else /
WAIVER = re.compile(r"path-ok:\s*(\S.{9,})")
HASH = re.compile(r"^[0-9a-z]{32}-")
EXEC_KEYS = ("ExecCondition", "ExecStartPre", "ExecStart", "ExecStartPost", "ExecReload",
             "ExecStop", "ExecStopPost")
SHELLS = ("bash", "sh", "dash")
# Commands that run a command of their arguments on the same PATH: (short options that take a
# value, words between the options and the command, short options with which none runs).
WRAPPERS = {
    "exec": ("a", 0, ""), "command": ("", 0, "vV"), "nohup": ("", 0, ""), "setsid": ("", 0, ""),
    "nice": ("n", 0, ""), "timeout": ("ks", 1, ""), "env": ("uCS", 0, "S"),
    "stdbuf": ("ioe", 0, ""), "ionice": ("cn", 0, "pPu"), "flock": ("wE", 1, "c"),
    "xargs": ("aEdILnPs", 0, ""),
}
LONG_NONE = ("split-string", "command", "pid", "pgid", "uid")
FIND_EXEC = ("-exec", "-execdir", "-ok", "-okdir")


def at(p):
    return ROOT + p


def bash_builtins():
    """The builtins of the bash on PATH — the one the units run — read from it, never spelled."""
    try:
        p = subprocess.run(["bash", "-c", "enable -a"], capture_output=True, text=True)
    except OSError as e:
        raise Unread("no bash to list its builtins: %s" % e)
    names = {line.split()[-1] for line in p.stdout.splitlines() if line.startswith("enable ")}
    if p.returncode != 0 or "echo" not in names:
        raise Unread("bash listed no builtins: %s" % (p.stderr.strip() or "exit %d" % p.returncode))
    return names


def label_of(path):
    """A script's name as its store path carries it: unit-script-x-start/bin/x-start → x-start."""
    return HASH.sub("", os.path.basename(path))


def mapped(p, top):
    """Where the built system TOP holds a path of the running one: /run/current-system and
    /run/booted-system are TOP, a store path is itself; anything else is not in the build."""
    for pre in ("/run/current-system", "/run/booted-system"):
        if p == pre or p.startswith(pre + "/"):
            return top + p[len(pre):]
    return p if p.startswith(STORE + "/") else None


def in_build(p):
    """A store path whose package the sandbox holds: a store path is checked as a whole, so a
    missing subdirectory is an empty one, and a missing package is unread."""
    return os.path.exists(at(STORE + "/" + p[len(STORE) + 1:].split("/")[0]))


def service_lines(text):
    """The [Service] settings of a unit file, continued lines joined as systemd joins them."""
    out, section, held = [], None, ""
    for raw in text.split("\n"):
        line = held + raw
        if line.endswith("\\"):
            held = line[:-1] + " "
            continue
        held = ""
        s = line.strip()
        if not s or s[0] in "#;":
            continue
        if s[0] == "[" and s[-1] == "]":
            section = s[1:-1]
        elif section == "Service" and "=" in s:
            k, v = s.split("=", 1)
            out.append((k.strip(), v.strip()))
    return out


def unit_config(top, unit):
    """UNIT's [Service] settings in the order systemd applies them — its file, an instance's
    template when it has none of its own, then the drop-ins by name, an instance's over its
    template's. A declared override of a unit the system ships no file for is its drop-ins
    alone (a container's systemd-makefs@): systemd loads it only if a generator makes the
    unit, and then they apply. None when the system holds neither."""
    d = top + "/etc/systemd/system/"
    m = re.match(r"^([^@]+@)(.+)(\.[a-z]+)$", unit)
    template = m.group(1) + m.group(3) if m else None
    main = next((d + f for f in (unit, template) if f and os.path.isfile(at(d + f))), None)
    drop = {}
    for f in (template, unit):
        if f and os.path.isdir(at(d + f + ".d")):
            for c in os.listdir(at(d + f + ".d")):
                if c.endswith(".conf"):
                    drop[c] = d + f + ".d/" + c
    if main is None and not drop:
        return None
    pairs = []
    for f in ([main] if main else []) + [drop[c] for c in sorted(drop)]:
        with open(at(f), encoding="utf-8", errors="replace") as fh:
            pairs += service_lines(fh.read())
    return pairs


def path_and_execs(pairs):
    """The PATH the unit sets — None without one — and its Exec lines, an empty one clearing
    those of its key before it."""
    path, execs = None, []
    for k, v in pairs:
        if k == "Environment":
            if not v:
                path = None
            for a in shlex.split(v):
                if a.startswith("PATH="):
                    path = a[5:]
        elif k in EXEC_KEYS:
            execs = [e for e in execs if e[0] != k] if not v else execs + [(k, v)]
    return path, execs


def exec_argv(v):
    """The program and arguments of an Exec value; with `@` the second word is argv[0]'s name."""
    prefixes = re.match(r"^[-@:+!]*", v).group(0)
    argv = shlex.split(v[len(prefixes):])
    return [argv[0]] + argv[2:] if "@" in prefixes and len(argv) > 1 else argv


def dash_c(args):
    """The string a shell's `-c` runs, from the shell's arguments (literal, or None where a word
    is not); None without a -c."""
    i, c = 0, False
    while i < len(args) and args[i] is not None:
        a = args[i]
        if a in ("-", "--"):
            i += 1
            break
        if a.startswith("--"):
            i += 1
        elif len(a) > 1 and a[0] in "-+":
            c = c or "c" in a[1:]
            i += 2 if ("o" in a[1:] or "O" in a[1:]) else 1
        else:
            break
    return args[i] if c and i < len(args) else None


def operand(words, i):
    """The index of the word the wrapper at I runs as a command, else None."""
    takes, before, none = WRAPPERS[os.path.basename(words[i])]
    j = i + 1
    while j < len(words):
        a = words[j]
        if a is None:
            return None
        if a == "--":
            j += 1
            break
        if a.startswith("--"):
            if "=" not in a or a[2:].split("=")[0] in LONG_NONE:
                return None
            j += 1
        elif len(a) > 1 and a[0] == "-":
            for k, ch in enumerate(a[1:]):
                if ch in none:
                    return None
                if ch in takes:
                    j += 1 if k == len(a) - 2 else 0
                    break
            j += 1
        elif a == "-" or ("=" in a and os.path.basename(words[i]) == "env"):
            j += 1
        else:
            break
    j += before
    return j if j < len(words) and words[j] is not None else None


def path_dirs(word):
    """The literal directories of a PATH value; a part built from an expansion is none."""
    s = ""
    for p in (word or {}).get("Parts") or []:
        if p.get("Type") in ("Lit", "SglQuoted"):
            s += p.get("Value", "")
        elif p.get("Type") == "DblQuoted":
            s += "".join(q.get("Value", "") if q.get("Type") == "Lit" else "\0" for q in p.get("Parts") or [])
        else:
            s += "\0"
    return [d for d in s.split(":") if d.startswith("/") and "\0" not in d]


class Text:
    """One shell text, read once: per function it sits in (None, the top level), the command
    words it runs, the words it names, its sourced files and the strings it runs as scripts."""

    def __init__(self, text):
        self.lines = text.split("\n")
        self.funcs, self.pathdirs = set(), []
        self.calls, self.named, self.sourced, self.nested = {}, {}, {}, {}
        self.read(sh.parse(text), None)

    def read(self, node, fn):
        if isinstance(node, list):
            for v in node:
                self.read(v, fn)
            return
        if not isinstance(node, dict):
            return
        if node.get("Type") == "FuncDecl":
            self.funcs.add(node["Name"]["Value"])
            self.read(node.get("Body"), node["Name"]["Value"])
            return
        if node.get("Type") == "CallExpr":
            self.call(node, fn)
        elif node.get("Type") == "DeclClause":  # export PATH=…, declare -x PATH=…
            for a in node.get("Args") or []:
                if (a.get("Name") or {}).get("Value") == "PATH":
                    self.pathdirs += path_dirs(a.get("Value"))
        for v in node.values():
            if isinstance(v, (dict, list)):
                self.read(v, fn)

    def call(self, node, fn):
        for a in node.get("Assigns") or []:
            if (a.get("Name") or {}).get("Value") == "PATH":
                self.pathdirs += path_dirs(a.get("Value"))
        args = node.get("Args") or []
        if not args:
            return
        words = [sh.lit(w) for w in args]
        line = args[0]["Pos"]["Line"]
        self.named.setdefault(fn, set()).update(w for w in words if w)
        calls = self.calls.setdefault(fn, [])
        i = 0
        while i < len(words) and words[i]:
            w = words[i]
            calls.append((w, line))
            base = os.path.basename(w)
            nxt = words[i + 1] if i + 1 < len(words) else None
            if w in (".", "source"):
                if nxt:
                    self.sourced.setdefault(fn, []).append((nxt, line))
            elif w == "trap":
                if nxt and nxt != "-" and not nxt.startswith("-"):
                    self.nested.setdefault(fn, []).append(("trap", nxt, line))
            elif base in SHELLS:
                s = dash_c(words[i + 1:])
                if s:
                    self.nested.setdefault(fn, []).append(("-c", s, line))
            elif base == "find":
                calls += [(words[j + 1], line) for j in range(i + 1, len(words) - 1)
                          if words[j] in FIND_EXEC and words[j + 1]]
            elif base in WRAPPERS:
                i = operand(words, i)
                if i is not None:
                    continue
            break

    def waived(self, line):
        return any(1 <= n <= len(self.lines) and WAIVER.search(self.lines[n - 1]) for n in (line, line - 1))


class Lint:
    def __init__(self, builtins):
        self.builtins = builtins
        self.hits, self.unread = [], []
        self.n = dict(systems=0, units=0, texts=0, words=0, undeclared=0, elsewhere=0)
        self.parsed = {}

    def text(self, src):
        if src not in self.parsed:
            try:
                self.parsed[src] = Text(src)
            except Unread as e:
                self.parsed[src] = e
        if isinstance(self.parsed[src], Unread):
            raise self.parsed[src]
        return self.parsed[src]

    def system(self, s):
        name, top = s["name"], s["toplevel"]
        self.n["systems"] += 1
        d = top + "/etc/systemd/system"
        if not os.path.isdir(at(d)):
            self.unread.append("%s: UNREAD — no etc/systemd/system in %s" % (name, top))
            return
        declared = set(s["units"])
        self.n["undeclared"] += len({f for f in os.listdir(at(d)) if f.endswith(".service")} - declared)
        for unit in sorted(declared):
            self.unit("%s:%s" % (name, unit), top, unit, set(s.get("wrappers") or ()))

    def unit(self, where, top, unit, wrappers):
        try:
            pairs = unit_config(top, unit)
            if pairs is None:
                self.unread.append("%s: UNREAD — the configuration declares it and the system holds "
                                   "neither a file nor a drop-in for it" % where)
                return
            path, execs = path_and_execs(pairs)
        except (OSError, ValueError) as e:
            self.unread.append("%s: UNREAD — %s" % (where, e))
            return
        self.n["units"] += 1
        for key, value in execs:
            head = "%s %s" % (where, key)
            try:
                for label, src in self.shell_of(exec_argv(value), top):
                    self.n["texts"] += 1
                    if path is None:
                        self.unread.append("%s %s: UNREAD — a shell run with no PATH of its own: the "
                                           "manager's applies, which the check does not read" % (head, label))
                    else:
                        self.script("%s %s" % (head, label), src, path.split(":"), top, wrappers)
            except (OSError, ValueError, Unread) as e:
                self.unread.append("%s: UNREAD — %s" % (head, e))

    def shell_of(self, argv, top):
        """(label, text) for the shell an Exec line runs: a shell's -c string or script, or a
        script whose #! names a shell. [] for a program that is no shell's."""
        exe = argv[0] if argv else ""
        if os.path.basename(exe) in SHELLS:
            s = dash_c(argv[1:])
            if s is not None:
                return [("-c", s)]
            rest = [a for a in argv[1:] if not a.startswith("-")]
            exe = rest[0] if rest else ""
        path = mapped(exe, top)
        if path is None:
            self.n["elsewhere"] += 1
            return []
        if not in_build(path):
            raise Unread("%s is not in the build" % exe)
        with open(at(path), "rb") as f:
            first = f.readline(512).decode("utf-8", "replace")
            if not first.startswith("#!"):
                return []
            shebang = [os.path.basename(w) for w in first[2:].split()[:2]]
            if not shebang or not (shebang[0] in SHELLS or shebang[:1] == ["env"] and shebang[1:] and shebang[1] in SHELLS):
                return []
            return [(label_of(exe), first + f.read().decode("utf-8", "replace"))]

    def script(self, head, src, dirs, top, wrappers):
        try:
            main = self.text(src)
        except Unread as e:
            self.unread.append("%s: UNREAD — the parser could not read it: %s" % (head, e))
            return
        # What runs in this shell, each as (text, where a word of it is reported, whether a line
        # is waived, the functions whose words count — None for all): the script; every -c or
        # trap string in it, a script of its own on the same PATH, reported at its line; and the
        # files it sources.
        reads = [(main, lambda line: "%s:%d" % (head, line), main.waived, None)]
        todo = [(s, line, kind) for fn in main.nested for kind, s, line in main.nested[fn]]
        while todo:
            s, line, kind = todo.pop(0)
            try:
                t = self.text(s)
            except Unread as e:
                self.unread.append("%s:%d: UNREAD — the parser could not read its %s string: %s" % (head, line, kind, e))
                continue
            reads.append((t, lambda _, o=line, k=kind: "%s:%d (%s)" % (head, o, k), lambda _, o=line: main.waived(o), None))
            todo += [(s2, line, k2) for fn in t.nested for k2, s2, _ in t.nested[fn]]
        libs, seen = [], set()
        sourced = [p for t, *_ in reads for fn in t.sourced for p in t.sourced[fn]]
        while sourced:
            lib, line = sourced.pop(0)
            if lib in seen:
                continue
            seen.add(lib)
            path = mapped(lib, top)
            try:
                if path is None or not os.path.isfile(at(path)):
                    raise Unread("%s is not there" % lib)
                with open(at(path), encoding="utf-8", errors="replace") as f:
                    t = self.text(f.read())
            except (OSError, Unread) as e:
                self.unread.append("%s:%d: UNREAD — a file it sources: %s" % (head, line, e))
                continue
            libs.append((t, lib))
            sourced += [p for fn in t.sourced for p in t.sourced[fn]]
        # A sourced file's top level runs; a function of it only once something names it.
        named = set().union(*(w for t, *_ in reads for w in t.named.values()),
                            *(t.named.get(None, set()) for t, _ in libs))
        lib_funcs, used = set().union(*(t.funcs for t, _ in libs)), set()
        while (lib_funcs & named) - used:
            more = (lib_funcs & named) - used
            used |= more
            named = named.union(*(t.named.get(f, set()) for t, _ in libs for f in more))
        for t, lib in libs:
            reads.append((t, lambda line, n=label_of(lib): "%s → %s:%d" % (head, n, line), t.waived, {None} | used))
        resolve = Resolver(self.builtins, set().union(*(t.funcs for t, *_ in reads)),
                           dirs + [d for t, *_ in reads for d in t.pathdirs], top, wrappers)
        for t, where, waived, only in reads:
            for fn, calls in t.calls.items():
                if only is not None and fn not in only:
                    continue
                for word, line in calls:
                    self.n["words"] += 1
                    why = resolve(word)
                    if why is None or waived(line):
                        continue
                    if why == "unread":
                        self.unread.append("%s: UNREAD — %s: a directory on its PATH that the check "
                                           "cannot list might hold it" % (where(line), word))
                    else:
                        self.hits.append("%s: path — %s — %s" % (where(line), word, why))

    def report(self):
        for line in self.hits + self.unread:
            print(line)
        n = self.n
        tail = ("%d systems, %d services declared, %d shell texts, %d command words; not read: %d units "
                "the configuration does not declare, %d Exec programs outside the store"
                % (n["systems"], n["units"], n["texts"], n["words"], n["undeclared"], n["elsewhere"]))
        if self.unread:
            print("unit-path-lint: %d unread — %s" % (len(self.unread), tail))
            return 2
        if self.hits:
            print("unit-path-lint: %d hit(s) — %s" % (len(self.hits), tail))
            return 1
        print("unit-path-lint: OK — %s, no hit" % tail)
        return 0


class Resolver:
    """Where a command word goes: None when it resolves, else why not — or "unread"."""

    def __init__(self, builtins, funcs, dirs, top, wrappers):
        self.known = builtins | funcs
        self.dirs, self.top, self.wrappers = [d for d in dirs if d], top, wrappers

    def __call__(self, word):
        if "/" in word:
            return self.path(word)
        if word in self.known:
            return None
        unlisted = False
        for d in self.dirs:
            if d == "/run/wrappers/bin":
                if word in self.wrappers:
                    return None
                continue
            m = mapped(d, self.top)
            if m is None or not in_build(m):
                unlisted = True
                continue
            p = at(m + "/" + word)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return None
        if unlisted:
            return "unread"
        return "no program of that name on the unit's PATH, and no builtin or function of the script"

    def path(self, word):
        if word.startswith("/run/wrappers/bin/"):
            return None if word[len("/run/wrappers/bin/"):] in self.wrappers else "no setuid wrapper of that name"
        m = mapped(word, self.top) if word.startswith("/") else None
        if m is None:
            return None  # a relative path, or one outside the store: not in the build
        if not in_build(m):
            return "unread"
        return None if os.path.exists(at(m)) else "no such file in the store"


# ------------------------------------------------------------------ self-test

S = STORE
B = S + "/b-bash/bin/bash"
P = ":".join(S + d for d in ("/c-coreutils/bin", "/c-coreutils/sbin", "/g-grep/bin"))
TOOLS = {S + "/c-coreutils/bin/" + n: "" for n in
         ("cat", "sleep", "wc", "env", "nice", "xargs", "find", "flock", "timeout")}
TOOLS.update({p: "" for p in (B, S + "/g-grep/bin/grep", S + "/j-jq/bin/jq", S + "/t-tar/bin/tar",
                              S + "/w-gawk/bin/awk")})
LIB = S + "/l-lib/lib.sh"
LIB_TEXT = 'lib_echo() { echo "$@"; }\nlib_tar() { tar x; }\nlib_git() { git status; }\n'
EXE = S + "/s-unit-script-a-start/bin/a-start"


def svc(*execs, path=P):
    """A unit file as NixOS writes one."""
    env = ['Environment="PATH=%s"' % path] if path is not None else []
    return "\n".join(["[Unit]", "Description=self-test", "", "[Service]"] + env + list(execs)) + "\n"


def run(text, unit="a.service", path=P, more=None, store=None):
    """A unit whose ExecStart is the script NixOS wraps from `script`, TEXT its body."""
    st = dict(TOOLS, **{EXE: "#!%s\nset -e\n\n%s\n" % (B, text)})
    st.update(store or {})
    units = {unit: svc("ExecStart=" + EXE, path=path)}
    units.update(more or {})
    return units, st


SELF_TEST = [
    # (name, (unit files, store files), hit words in order, unread count[, declared, wrappers])
    ("hit: a program off the PATH", run("n=$(printf 'a b' | awk '{print $2}') || n=unread"), ["awk"], 0),
    ("ok: on the PATH, a builtin, a function of the script",
     run("cat /x | wc -l\necho y; printf '%s' z; read -r v < /x || true\nf() { sleep 1; }\nf\n[ -e x ] && test -n y"), [], 0),
    ("ok: the script puts the program on PATH", run('PATH="%s/j-jq/bin:$PATH"\njq -n 1' % S), [], 0),
    ("ok: export, and declare -x",
     run('export PATH=%s/t-tar/bin:$PATH\ndeclare -x PATH="%s/j-jq/bin:${PATH}"\ntar x; jq -n 1' % (S, S)), [], 0),
    ("ok: the system's own packages",
     run("export PATH=/run/current-system/sw/bin:$PATH\nhello", store={S + "/t-system/sw/bin/hello": ""}), [], 0),
    ("ok: a setuid wrapper", run("PATH=/run/wrappers/bin:$PATH\nsudo -n true\n/run/wrappers/bin/sudo -n true"), [], 0, None, ["sudo"]),
    ("hit: a setuid wrapper the system does not have", run("/run/wrappers/bin/sudo -n true"), ["/run/wrappers/bin/sudo"], 0),
    ("hit: the command a wrapper runs", run("timeout 5 jq -n 1\nenv -i A=1 nice -n 5 tar x\nxargs -r -n1 awk 1 < /x"),
     ["jq", "tar", "awk"], 0),
    ("ok: a query is no call, a lock no command, a long option apart stops the read",
     run("command -v jq >/dev/null || exit 0\nflock -n 9\nflock -c 'tar x' /x\ntimeout --signal KILL 5 jq"), [], 0),
    ("hit: find -exec", run("find /x -name y -exec tar x {} \\;"), ["tar"], 0),
    ("hit: a store path that is not there", run("%s/c-coreutils/bin/nope" % S), ["%s/c-coreutils/bin/nope" % S], 0),
    ("ok: an image run only when it is a program",
     run("if [ -x {0}/i-image.tar ]; then {0}/i-image.tar | cat; fi".format(S), store={S + "/i-image.tar": "data"}), [], 0),
    ("ok: a function of a sourced file, and one the script never names", run(". %s\nlib_echo x" % LIB, store={LIB: LIB_TEXT}), [], 0),
    ("hit: a function of a sourced file the script calls", run("source %s\nlib_tar" % LIB, store={LIB: LIB_TEXT}), ["tar"], 0),
    ("hit: a function of a sourced file named as an argument",
     run('. %s\nretry() { "$@"; }\nretry lib_git' % LIB, store={LIB: LIB_TEXT}), ["git"], 0),
    ("hit: a sourced file's top level runs", run(". %s" % LIB, store={LIB: "jq -n 1\n"}), ["jq"], 0),
    ("hit: a shell's -c string on the Exec line", ({"a.service": svc("ExecStart=%s -c 'jq -n 1'" % B)}, TOOLS), ["jq"], 0),
    ("hit: a continued line, and the @ and - prefixes",
     ({"a.service": svc("ExecStart=-@/bin/sh sh -c '\\", "if true; then\\", "tar x; fi'")}, TOOLS), ["tar"], 0),
    ("hit: a bash -c and a trap string inside the script", run("%s -c 'jq -n 1'\ntrap 'tar x' EXIT\ntrap - EXIT" % B),
     ["jq", "tar"], 0),
    ("hit: an ExecStart script of its own",
     ({"a.service": svc("ExecStart=%s/x-seed" % S)}, dict(TOOLS, **{S + "/x-seed": "#!%s\njq -n 1\n" % B})), ["jq"], 0),
    ("ok: a program that is no shell's",
     ({"a.service": svc("ExecStart=%s/p-prog/bin/prog --x" % S)}, dict(TOOLS, **{S + "/p-prog/bin/prog": "\x7fELF"})), [], 0),
    ("ok: waived with a reason", run("# path-ok: optional; the script asks command -v first\njq -n 1"), [], 0),
    ("hit: a waiver without a reason is no waiver", run("jq -n 1  # path-ok:"), ["jq"], 0),
    ("drop-in: the override's PATH is the one",
     run("jq -n 1", more={"a.service.d/overrides.conf": '[Service]\nEnvironment="PATH=%s/j-jq/bin"\n' % S}), [], 0),
    ("drop-in: an empty ExecStart= clears the file's",
     run("tar x", more={"a.service.d/overrides.conf": "[Service]\nExecStart=\nExecStart=%s/p-prog/bin/prog\n" % S},
         store={S + "/p-prog/bin/prog": "\x7fELF"}), [], 0),
    ("instance: the template's file", run("jq -n 1", unit="x@.service"), ["jq"], 0, ["x@y.service"]),
    ("drop-in: a unit the system ships no file for is its drop-ins",
     ({"z.service.d/overrides.conf": svc("ExecStartPre=" + EXE)}, run("jq -n 1")[1]), ["jq"], 0, ["z.service"]),
    ("ok: a unit the configuration does not declare is not read", run("jq -n 1"), [], 0, []),
    ("unread: a declared unit the system does not hold", run("true"), [], 1, ["a.service", "b.service"]),
    ("unread: a text the parser cannot read", run("if then fi ("), [], 1),
    ("unread: a shell run with no PATH of its own", run("true", path=None), [], 1),
    ("unread: a name a directory outside the store might hold", run("PATH=/opt/x/bin:$PATH\nzzz"), [], 1),
    ("unread: a sourced file that is not there", run(". %s/q-gone/lib.sh" % S), [], 1),
]


def lay(root, units, store):
    """Write a system under ROOT: its unit files, and store files — a program unless it is a
    tarball or a library."""
    top = S + "/t-system"
    files = {top + "/etc/systemd/system/" + rel: text for rel, text in units.items()}
    files.update(store)
    for p, text in files.items():
        os.makedirs(os.path.dirname(root + p), exist_ok=True)
        with open(root + p, "w", encoding="utf-8") as f:
            f.write(text)
        if p.startswith(S) and not p.endswith((".tar", ".sh")) and "/etc/" not in p:
            os.chmod(root + p, 0o755)
    os.makedirs(root + top + "/etc/systemd/system", exist_ok=True)
    return top


def self_test():
    global ROOT
    fails, builtins = 0, bash_builtins()
    for name, (units, store), want, want_unread, *rest in SELF_TEST:
        declared = rest[0] if rest and rest[0] is not None else [u for u in units if "/" not in u]
        with tempfile.TemporaryDirectory() as root:
            ROOT = root
            try:
                lt = Lint(builtins)
                lt.system({"name": "t", "toplevel": lay(root, units, store), "units": declared,
                           "wrappers": rest[1] if len(rest) > 1 else []})
            finally:
                ROOT = ""
        got = [h.split(" — ")[1] for h in lt.hits]
        if got == want and len(lt.unread) == want_unread:
            print("ok   %s" % name)
        else:
            fails += 1
            print("FAIL %s — got %s and %d unread, want %s and %d" % (name, got, len(lt.unread), want, want_unread))
            for line in lt.unread:
                print("       %s" % line)
    print("unit-path-lint self-test: %d failed" % fails)
    return 1 if fails else 0


def main(argv):
    args = argv[1:]
    if args != ["--self-test"] and (len(args) != 2 or args[0] != "--systems"):
        print(__doc__.split("\n\n")[-1], file=sys.stderr)
        print("unit-path-lint: arguments it does not take: %s" % " ".join(args), file=sys.stderr)
        return 2
    try:
        if args == ["--self-test"]:
            return self_test()
        with open(args[1], encoding="utf-8") as f:
            systems = json.load(f)
        if not systems:
            raise Unread("no systems in %s" % args[1])
        lt = Lint(bash_builtins())
    except Unread as e:
        print("unit-path-lint: UNREAD — %s" % e)
        return 2
    for s in systems:
        lt.system(s)
    return lt.report()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
