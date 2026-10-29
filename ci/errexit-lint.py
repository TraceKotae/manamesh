#!/usr/bin/env python3
"""errexit-lint — a guard errexit never lets run, an errexit that never fires, and a count it
could not read that passes as fine.

NixOS starts every unit script (`script`, `preStart`, `postStart`, `reload`, `preStop`,
`postStop`) with `set -e`. Three shapes go wrong under it, and all look like careful code:

  skip    a plain assignment from a command substitution, then a statement written for the
          command's failure — `rc=$?`, `[ -z "$x" ]`, `${x:-0}`. When the command fails,
          errexit ends the script AT the assignment, so the line written for the failure
          never runs: its diagnostic is lost, the exit code is the command's own, and a
          health publisher dies before its push (unit-script-set-e-lint, 2026-10-08: six
          units). Fix: keep the status out of errexit's reach — `x=$(…) || x=<sentinel>` that
          the next line can fail on, `rc=0; x=$(…) || rc=$?`, or `if x=$(…); then`.
  ignore  `set -e` inside a condition — `if ( set -e; a; b )`, `( set -e; …) && …`, `! ( … )`.
          Bash ignores errexit in a command run as a condition, a subshell included, so only
          the last command decides (deploy-health-check-last-line: the deploy loop's health
          check, 2026-06-08 to 2026-10-27). Fix: run the lines as a script of their own, or
          chain them with `&&`.
  pass    a read whose failure is caught or swallowed leaves a value that a later line reads as
          a number before anything tests for the failure — `nf=$(…) || nf=0` then
          `[ "$nf" -gt 0 ]`, `|| pct=""` or `|| true` then `${pct:-0}`, a pipe without pipefail
          that ends in `wc -l`. The count nobody read is pushed as none: four box publishers
          pushed green on a systemd that could not answer, until 2026-10-28
          (box-publishers-green-on-unread). Fix: a sentinel the check reds — `|| nf=unread`,
          then a `case` whose non-numeric arm says so.

A substitution fails only as its last command does — bash turns errexit off inside it unless
`inherit_errexit` is set — and without pipefail a pipe's status is its last command's. So the
walk keeps pipefail beside errexit, and holds as unable to fail: `echo`, `true`, `printf` of a
plain format, a stdin filter that reads no file (`tr`, `sed`, `awk`, `head`, `cut`, `sort`,
`wc`, …), and a function of the same script whose every way out is `return 0`.

Every shape is read from the parsed script (shfmt's syntax tree), errexit and pipefail as the
script has them: a unit script starts with errexit on, a tracked .sh file with both off. The
ignore shape is also read as text from every tracked .nix file — the deploy loop's was in a
writeShellScript, which no unit attribute holds. Limits: a library a .sh file sources is read
as its own file, without its caller's errexit; a number a `case` arm compares is not read as
one.

A hit that is meant — the failure SHOULD end the unit, and the line after handles an empty
answer only — carries `errexit-ok: <reason>` in a comment on its line or the line above.

  errexit-lint.py [--units UNITS.json] [--source ROOT]   UNITS.json: [{"where", "text"}, …]
  errexit-lint.py --self-test                            every rule fired both ways
Exit 0 clean, 1 hits, 2 a usage error or a text the parser could not read (unread is red).
"""
import json
import os
import re
import subprocess
import sys

SHFMT = os.environ.get("SHFMT", "shfmt")
WAIVER = re.compile(r"errexit-ok:\s*(\S.{9,})")
NUMBER = re.compile(r"-?[0-9]+")

# Stdin filters that cannot fail while they read no file, each with its short options that take
# a value; sed and awk read their first word as the script unless an option brought it.
FILTERS = {
    "tr": "", "sed": "ef", "awk": "Fvf", "gawk": "Fvf", "mawk": "Fvf", "head": "nc",
    "tail": "ncs", "cut": "bcdf", "sort": "kotST", "uniq": "fsw", "wc": "", "cat": "",
    "tac": "s", "rev": "", "paste": "d", "fold": "w",
}
SCRIPT_OPTS = {"sed": "ef", "awk": "f", "gawk": "f", "mawk": "f", "grep": "ef"}
GREP_OPTS = "efmABCdD"
AWK_EXIT = re.compile(r"\bexit\b\s*\(?\s*([^\s;})]*)")
SED_QUIT = re.compile(r"(?:^|[;{}\s'\"])[qQ]\s*0*[1-9]")


class Unread(Exception):
    pass


def parse(text):
    p = subprocess.run([SHFMT, "--to-json"], input=text, capture_output=True, text=True)
    if p.returncode != 0:
        raise Unread((p.stderr.strip().splitlines() or ["shfmt exit %d" % p.returncode])[0])
    return json.loads(p.stdout)


def calibrate():
    """shfmt's operator numbers are its own; read them off known snippets once."""
    ops = {}
    for src, name in (("a && b", "and"), ("a || b", "or"), ("a | b", "pipe"), ("a |& b", "pipe")):
        ops[parse(src)["Stmts"][0]["Cmd"]["Op"]] = name
    ops["<"] = parse("a < b")["Stmts"][0]["Redirs"][0]["Op"]
    return ops


def lit(word):
    """The literal value of a word made of plain parts only, else None."""
    out = []
    for p in (word or {}).get("Parts") or []:
        if p.get("Type") in ("Lit", "SglQuoted"):
            out.append(p.get("Value", ""))
        elif p.get("Type") == "DblQuoted" and all(q.get("Type") == "Lit" for q in p.get("Parts") or []):
            out.append("".join(q.get("Value", "") for q in p.get("Parts") or []))
        else:
            return None
    return "".join(out)


def empty_word(word):
    """A word that is the empty string: `""`, `''`."""
    parts = (word or {}).get("Parts") or []
    return bool(parts) and all(
        (p.get("Type") == "DblQuoted" and not p.get("Parts"))
        or (p.get("Type") in ("SglQuoted", "Lit") and not p.get("Value"))
        for p in parts)


def substs(node):
    """Every command substitution in a word, outermost first."""
    if isinstance(node, dict):
        if node.get("Type") == "CmdSubst":
            return [node]
        return [s for v in node.values() for s in substs(v)]
    if isinstance(node, list):
        return [s for v in node for s in substs(v)]
    return []


def whole_subst(word):
    """The substitution a word is made of alone, quoted or not — `$(…)`, `"$(…)"` — else None."""
    parts = (word or {}).get("Parts") or []
    if len(parts) == 1 and parts[0].get("Type") == "DblQuoted":
        parts = parts[0].get("Parts") or []
    return parts[0] if len(parts) == 1 and parts[0].get("Type") == "CmdSubst" else None


def nodes(node):
    """Every syntax node under NODE."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from nodes(v)
    elif isinstance(node, list):
        for v in node:
            yield from nodes(v)


def set_changes(cmd):
    """What a simple command turns on or off among errexit and pipefail: {name: on}."""
    if not cmd or cmd.get("Type") != "CallExpr" or cmd.get("Assigns"):
        return {}
    args = [lit(a) for a in cmd.get("Args") or []]
    if not args or args[0] != "set":
        return {}
    out, i = {}, 1
    while i < len(args):
        a = args[i]
        i += 1
        if a is None or a == "--" or len(a) < 2 or a[0] not in "-+":
            break  # what follows are positional parameters
        for ch in a[1:]:
            if ch == "e":
                out["errexit"] = a[0] == "-"
            elif ch == "o":
                name = args[i] if i < len(args) else None
                i += 1
                if name in ("errexit", "pipefail"):
                    out[name] = a[0] == "-"
    return out


def ref(v):
    return r"(?:\$%s(?![A-Za-z0-9_])|\$\{%s\})" % (v, v)


def number_use(src, v):
    """The offset of the first place SRC reads $V as a number — a numeric test, arithmetic, a
    number filling it in when empty — else None."""
    r = ref(v)
    found = [m.start() for p in (r'%s"?\s+-(?:gt|ge|lt|le|eq|ne)\b' % r,
                                 r'-(?:gt|ge|lt|le|eq|ne)\s+"?%s' % r,
                                 r"\$\{%s:?[-=]\s*-?[0-9]+\}" % v)
             for m in re.finditer(p, src)]
    for m in re.finditer(r"\(\((.*?)\)\)", src, re.S):
        if re.search(r"(?<![A-Za-z0-9_])\$?\{?%s(?![A-Za-z0-9_])" % v, m.group(1)):
            found.append(m.start())
    return min(found) if found else None


def unread_test(src, v):
    """The offset of the first place SRC tests $V for a read that left it empty, else None."""
    r = ref(v)
    found = [m.start() for p in (r'-[zn]\s+"?%s' % r,
                                 r'%s"?\s*!?==?\s*(?:""|\'\')' % r,
                                 r'(?:""|\'\')\s*!?==?\s*"?%s' % r,
                                 r'%s"?\s*=~' % r,
                                 r"\$\{%s:?\?" % v)
             for m in re.finditer(p, src)]
    return min(found) if found else None


class Linter:
    def __init__(self, ops):
        self.ops = ops
        self.hits = []

    def run(self, where, text, errexit, pipefail=False):
        self.where, self.raw = where, text.encode("utf-8")
        self.lines = text.split("\n")
        tree = parse(text)
        self.funcs, self.inherit = {}, False
        for n in nodes(tree):
            if n.get("Type") == "FuncDecl":
                self.funcs.setdefault(n["Name"]["Value"], []).append(n["Body"])
            elif n.get("Type") == "CallExpr":
                w = [lit(a) for a in n.get("Args") or []]
                if (w[:1] == ["shopt"] and "-s" in w and "inherit_errexit" in w) or (
                        w[:1] == ["set"] and "-o" in w and "posix" in w):
                    self.inherit = True
        self.walk(tree.get("Stmts") or [], (errexit, pipefail), False)

    def cut(self, start, end):
        """shfmt's offsets count bytes, not characters."""
        return self.raw[start:end].decode("utf-8", "replace")

    def src(self, node):
        return self.cut(node["Pos"]["Offset"], node["End"]["Offset"])

    def waived(self, line):
        for n in (line, line - 1):
            if 1 <= n <= len(self.lines) and WAIVER.search(self.lines[n - 1]):
                return True
        return False

    def hit(self, shape, node, why):
        line = node["Pos"]["Line"]
        if self.waived(line):
            return
        stmt = " ".join(self.src(node).split())
        self.hits.append("%s:%d: %s — %s — %s" % (self.where, line, shape, stmt[:160], why))

    def pipe(self, st):
        """A pipe's commands in order; a statement that is no pipe, alone."""
        cmd = st.get("Cmd") or {}
        if cmd.get("Type") == "BinaryCmd" and self.ops.get(cmd.get("Op")) == "pipe":
            return self.pipe(cmd["X"]) + self.pipe(cmd["Y"])
        return [st]

    def can_fail(self, subst, pipefail):
        """Whether a substitution can return a failure: its last statement's status is its own
        (`$(cmd || echo MISSING)` has its failure handled inside)."""
        stmts = subst.get("Stmts") or []
        return bool(stmts) and not self.cannot_fail(stmts[-1], pipefail)

    def cannot_fail(self, st, pipefail, seen=frozenset()):
        """Whether a statement's status is 0 whatever it reads."""
        if st.get("Negated") or any(r.get("Op") == self.ops["<"] for r in st.get("Redirs") or []):
            return False  # `! a` fails when a works; a file read in may be missing
        cmd = st.get("Cmd") or {}
        if cmd.get("Type") == "BinaryCmd":
            op = self.ops.get(cmd.get("Op"))
            if op == "or":
                return self.cannot_fail(cmd["Y"], pipefail, seen)
            if op == "and":
                return self.cannot_fail(cmd["X"], pipefail, seen) and self.cannot_fail(cmd["Y"], pipefail, seen)
            elems = self.pipe(st)
            return all(self.cannot_fail(e, pipefail, seen) for e in (elems if pipefail else elems[-1:]))
        if cmd.get("Type") != "CallExpr" or not cmd.get("Args"):
            return False
        args = cmd["Args"]
        words = [lit(a) for a in args]
        name = words[0]
        if name in ("echo", "true", ":"):
            return True
        if name == "printf":
            return len(words) > 1 and words[1] is not None and not re.search(r"%[^sb]", words[1].replace("%%", ""))
        if name in self.funcs:
            return self.func_cannot_fail(name, pipefail, seen)
        base = (name or "").rsplit("/", 1)[-1]
        return base in FILTERS and self.reads_no_file(base, words[1:], st)

    def reads_no_file(self, base, words, st):
        """A filter given no file to read and no script that exits with a status of its own."""
        if base == "tr":
            return True
        text = self.src(st)
        if base in ("awk", "gawk", "mawk") and any(m.group(1) not in ("", "0") for m in AWK_EXIT.finditer(text)):
            return False
        if base == "sed" and SED_QUIT.search(text):
            return False
        takes, brings = GREP_OPTS if base == "grep" else FILTERS[base], SCRIPT_OPTS.get(base, "")
        pos, given, value_next = [], False, False
        for w in words:
            if value_next:
                value_next = False
                continue
            if w is None or w == "-" or not w.startswith("-"):
                pos.append(w)
                continue
            if base == "sed" and w.startswith(("-i", "--in-place")):
                return False
            if w.startswith("--"):
                continue
            for i, ch in enumerate(w[1:], 1):
                if ch in takes:
                    given = given or ch in brings
                    value_next = i == len(w) - 1
                    break
        if base in SCRIPT_OPTS and not given:
            pos = pos[1:]  # the first word is the script
        if base in ("awk", "gawk", "mawk"):
            pos = [w for w in pos if not (w and re.match(r"[A-Za-z_][A-Za-z0-9_]*=", w))]
        return all(w == "-" for w in pos)

    def counts_always(self, st):
        """A pipe that ends in `grep -c` reading no file, after commands that cannot fail: it
        prints its count whether or not anything matched, and the exit 1 a `|| true` beside it
        takes is the count 0."""
        elems = self.pipe(st)
        cmd = elems[-1].get("Cmd") or {}
        words = [lit(a) for a in cmd.get("Args") or []] if cmd.get("Type") == "CallExpr" else []
        if (not words or (words[0] or "").rsplit("/", 1)[-1] != "grep"
                or any(r.get("Op") == self.ops["<"] for r in elems[-1].get("Redirs") or [])):
            return False
        count = "--count" in words
        for w in words[1:]:
            if w and w.startswith("-") and not w.startswith("--"):
                for ch in w[1:]:
                    if ch in GREP_OPTS:
                        break  # the rest of the word is that option's value
                    count = count or ch == "c"
        return (count and self.reads_no_file("grep", words[1:], elems[-1])
                and all(self.cannot_fail(e, True) for e in elems[:-1]))

    def func_cannot_fail(self, name, pipefail, seen):
        """A function's status inside a substitution, where errexit is off: only its ways out
        decide, so every `return` and `exit` must say 0, and so must its last statement."""
        bodies = self.funcs.get(name) or []
        if self.inherit or len(bodies) != 1 or name in seen:
            return False
        body = bodies[0]
        for n in nodes(body):
            if n.get("Type") != "CallExpr":
                continue
            w = [lit(a) for a in n.get("Args") or []]
            if w[:1] in (["return"], ["exit"]) and w[1:] != ["0"]:
                return False
            if set_changes(n).get("errexit"):
                return False
        cmd = body.get("Cmd") or {}
        stmts = cmd.get("Stmts") if cmd.get("Type") in ("Block", "Subshell") else [body]
        if not stmts:
            return True
        last = stmts[-1]
        if [lit(a) for a in (last.get("Cmd") or {}).get("Args") or []] == ["return", "0"]:
            return True
        return self.cannot_fail(last, pipefail, seen | {name})

    def head(self, stmt):
        """The part of a statement that runs first: what a guard right after an
        assignment is made of."""
        cmd = stmt.get("Cmd") or {}
        t = cmd.get("Type")
        if t == "FuncDecl":
            return ""  # its body runs when it is called, not here
        if t in ("IfClause", "WhileClause"):
            cond = cmd.get("Cond") or []
            return self.cut(cond[0]["Pos"]["Offset"], cond[-1]["End"]["Offset"]) if cond else ""
        if t == "CaseClause":
            return self.src(cmd["Word"])
        if t == "BinaryCmd":
            return self.head(cmd["X"])
        return self.src(stmt)

    def guard(self, stmt, names):
        h = self.head(stmt)
        if re.search(r"\$\?", h):
            return "reads $? — always 0 here: errexit ended the script at the assignment when the command failed"
        for v in names:
            r = r'"?\$\{?%s\}?"?' % re.escape(v)
            if ((self.tests_empty(stmt, v) and re.fullmatch(r, h.strip()))
                    or re.search(r"-[zn]\s+" + r, h)
                    or re.search(r"\$\{%s:?[-=?]" % re.escape(v), h)
                    or re.search(r + r'\s*!?==?\s*""', h)
                    or re.search(r'""\s*!?==?\s*' + r, h)):
                return ("tests $%s for a missing value — written for the command's failure, "
                        "which errexit never lets reach it" % v)
        return None

    def tests_empty(self, st, v):
        """A `case` on $V with an arm for the empty string."""
        cmd = st.get("Cmd") or {}
        return (cmd.get("Type") == "CaseClause"
                and re.fullmatch(r'"?\$\{?%s\}?"?' % re.escape(v), self.src(cmd["Word"]).strip()) is not None
                and any(empty_word(p) for item in cmd.get("Items") or [] for p in item.get("Patterns") or []))

    def given(self, y, names):
        """What a fallback leaves for a failed read: (variable, "number"|"empty", how), or None
        for a sentinel or anything that is no plain value. NAMES are the variables a caught
        read assigns (`x=$(…) || x=0`); None reads a fallback inside the substitution
        (`$(… || echo 0)`)."""
        cmd = y.get("Cmd") or {}
        if cmd.get("Type") == "Block" and len(cmd.get("Stmts") or []) == 1:
            return self.given(cmd["Stmts"][0], names)
        if cmd.get("Type") != "CallExpr":
            return None
        args = cmd.get("Args") or []
        words = [lit(a) for a in args]
        if words == ["true"] or words == [":"]:
            return (names[0] if names else None), "empty", "drops the read's failure with `|| %s`" % words[0]
        if names and cmd.get("Assigns") and not args:
            for a in cmd["Assigns"]:
                v = a.get("Name", {}).get("Value")
                if v in names:
                    value = a.get("Value")
                    if value is None or empty_word(value):
                        return v, "empty", "falls back to an empty $%s" % v
                    n = lit(value)
                    return (v, "number", "falls back to %s" % n) if n is not None and NUMBER.fullmatch(n) else None
            return None
        if names is None and words[:1] in (["echo"], ["printf"]) and len(args) == 2:
            if empty_word(args[1]):
                return None, "empty", "prints nothing in its place when the read fails"
            if words[1] is not None and NUMBER.fullmatch(words[1]):
                return None, "number", "prints %s in its place when the read fails" % words[1]
        return None

    def swallowed(self, subst, var, caught, errexit, pipefail):
        """What a read leaves when its substitution's own status cannot carry the failure — a
        fallback inside it, a pipe without pipefail whose last command cannot fail — as
        ("number"|"empty", how), else None. A plain read counts only under errexit: without
        it every failure is the next line's to read from $?."""
        stmts = subst.get("Stmts") or []
        if not stmts:
            return None
        last = stmts[-1]
        cmd = last.get("Cmd") or {}
        if cmd.get("Type") == "BinaryCmd" and self.ops.get(cmd.get("Op")) == "or":
            if self.counts_always(cmd["X"]):
                return None  # the count is printed either way
            k = self.given(cmd["Y"], None)
            return k[1:] if k else None
        elems = self.pipe(last)
        if (pipefail or not (errexit or caught) or len(elems) < 2
                or not self.cannot_fail(elems[-1], False)
                or all(self.cannot_fail(e, False) for e in elems[:-1])):
            return None
        tail = (lit(((elems[-1].get("Cmd") or {}).get("Args") or [None])[0]) or "").rsplit("/", 1)[-1]
        if tail == "wc":
            return "number", "has no pipefail, so the pipe's status is wc's and a failed read counts 0"
        return "empty", "has no pipefail, so the pipe's status is %s's and a failed read leaves $%s empty" % (tail, var)

    def sets(self, st, v):
        """Whether a statement gives $V a new value: an assignment, a caught read, `read`."""
        cmd = st.get("Cmd") or {}
        if cmd.get("Type") == "BinaryCmd" and self.ops.get(cmd.get("Op")) in ("and", "or"):
            return self.sets(cmd["X"], v)
        if cmd.get("Type") != "CallExpr":
            return False
        if not cmd.get("Args"):
            return any(a.get("Name", {}).get("Value") == v for a in cmd.get("Assigns") or [])
        w = [lit(a) for a in cmd["Args"]]
        return w[0] == "read" and v in w[1:]

    def follow(self, st, v, what, how, rest):
        """The pass shape: after the read, the first line that reads $V as a number — unless a
        test for the empty read comes first. A number in the read's place cannot be told from a
        real one, so no test helps it."""
        for later in rest:
            if (later.get("Cmd") or {}).get("Type") == "FuncDecl":
                continue
            src = self.src(later)
            num = number_use(src, v)
            test = 0 if self.tests_empty(later, v) else unread_test(src, v)
            if num is not None and (what == "number" or test is None or num < test):
                line = later["Pos"]["Line"] + src[:num].count("\n")
                self.hit("pass", st, "%s, and line %d reads $%s as a number%s — a count it could not read passes as fine"
                         % (how, line, v, "" if what == "number" else " before anything tests for empty"))
                return
            if (what == "empty" and test is not None) or self.sets(later, v):
                return

    def walk(self, stmts, state, cond):
        for i, st in enumerate(stmts):
            state = self.stmt(st, state, cond, stmts[i + 1:])

    def stmt(self, st, state, cond, rest):
        """Visit one statement; return (errexit, pipefail) as they stand after it."""
        errexit, pipefail = state
        cmd = st.get("Cmd") or {}
        t = cmd.get("Type")
        cond = cond or bool(st.get("Negated"))
        if t == "CallExpr":
            turn = set_changes(cmd)
            if turn.get("errexit") and cond:
                self.hit("ignore", st, "errexit turned on inside a condition, where bash ignores it: only the last command decides")
            if turn:
                return turn.get("errexit", errexit), turn.get("pipefail", pipefail)
            if cmd.get("Assigns") and not cmd.get("Args") and not cond:
                self.read(st, cmd, state, rest)
            return state
        if t == "IfClause":
            while cmd:
                self.walk(cmd.get("Cond") or [], state, True)
                self.walk(cmd.get("Then") or [], state, cond)
                cmd = cmd.get("Else")
                if cmd and not cmd.get("Cond"):
                    self.walk(cmd.get("Then") or [], state, cond)
                    break
        elif t == "WhileClause":
            self.walk(cmd.get("Cond") or [], state, True)
            self.walk(cmd.get("Do") or [], state, cond)
        elif t == "ForClause":
            self.walk(cmd.get("Do") or [], state, cond)
        elif t == "CaseClause":
            for item in cmd.get("Items") or []:
                self.walk(item.get("Stmts") or [], state, cond)
        elif t in ("Block", "Subshell"):
            self.walk(cmd.get("Stmts") or [], state, cond)
        elif t == "BinaryCmd":
            if self.ops.get(cmd.get("Op")) in ("and", "or"):
                self.stmt(cmd["X"], state, True, [])
                self.stmt(cmd["Y"], state, cond, [])
                if self.ops.get(cmd.get("Op")) == "or" and not cond:
                    self.caught(st, cmd, state, rest)
            else:
                self.stmt(cmd["X"], state, cond, [])
                self.stmt(cmd["Y"], state, cond, [])
        elif t == "FuncDecl":
            self.stmt(cmd["Body"], state, False, [])
        return state

    def read(self, st, cmd, state, rest):
        """A plain assignment: the skip shape, and the pass shape of a read that cannot fail."""
        errexit, pipefail = state
        names = [a["Name"]["Value"] for a in cmd["Assigns"] if a.get("Name")]
        if errexit and rest and any(self.can_fail(s, pipefail) for a in cmd["Assigns"] for s in substs(a.get("Value"))):
            why = self.guard(rest[0], names)
            if why:
                self.hit("skip", st, why)
        for a in cmd["Assigns"]:
            s = whole_subst(a.get("Value"))
            k = s and a.get("Name") and self.swallowed(s, a["Name"]["Value"], False, errexit, pipefail)
            if k:
                self.follow(st, a["Name"]["Value"], k[0], k[1], rest)

    def caught(self, st, cmd, state, rest):
        """`x=$(…) || <fallback>`: what the fallback leaves, or — when the substitution cannot
        fail and the fallback never runs — what the substitution does."""
        x = cmd["X"].get("Cmd") or {}
        if x.get("Type") != "CallExpr" or not x.get("Assigns") or x.get("Args"):
            return
        reads = {a["Name"]["Value"]: whole_subst(a.get("Value")) for a in x["Assigns"] if a.get("Name")}
        reads = {v: s for v, s in reads.items()
                 if s and not self.counts_always((s.get("Stmts") or [{}])[-1])}
        if not reads:
            return
        for v, s in reads.items():
            k = self.swallowed(s, v, True, *state)
            if k:
                self.follow(st, v, k[0], k[1], rest)
                return
        k = self.given(cmd["Y"], list(reads))
        if k and k[0] in reads:
            self.follow(st, k[0], k[1], k[2], rest)


# The ignore shape as text, for the shell that no unit attribute holds (writeShellScript):
# errexit switched on as the first thing inside a group a condition runs.
IGNORE_TEXT = re.compile(
    r"(?:\bif|\belif|\bwhile|\buntil|&&|\|\||!)\s*[({]\s*(?:#[^\n]*\n\s*)*"
    r"set\s+(?:-[A-Za-z]*e[A-Za-z]*\b|-o\s+errexit)")


def ignore_in_text(where, text):
    """The ignore shape in source text; a match that starts inside a comment is prose."""
    hits = []
    lines = text.split("\n")
    for m in IGNORE_TEXT.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        if "#" in text[text.rfind("\n", 0, m.start()) + 1:m.start()]:
            continue
        if any(WAIVER.search(lines[n - 1]) for n in (line, line - 1) if 1 <= n <= len(lines)):
            continue
        hits.append("%s:%d: ignore — %s — errexit turned on inside a condition, where bash "
                    "ignores it: only the last command decides" % (where, line, " ".join(m.group(0).split())))
    return hits


def scan_source(root, ops):
    """Every .sh file under ROOT (the flake's source: the files git tracks), read whole with
    errexit and pipefail as it sets them; every .nix file for the ignore shape as text — the
    shape no unit attribute holds when a writeShellScript carries it. Returns (hits, files read)."""
    lt, hits, n = Linter(ops), [], 0
    for top, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not d.startswith("result"))
        for name in sorted(files):
            if not name.endswith((".nix", ".sh")):
                continue
            path = os.path.join(top, name)
            rel = os.path.relpath(path, root)
            if rel.startswith("ci/errexit-lint-fixture" + os.sep):
                continue
            try:
                text = open(path, encoding="utf-8").read()
                if name.endswith(".sh"):
                    lt.run(rel, text, errexit=False)
                else:
                    hits += ignore_in_text(rel, text)
            except (OSError, UnicodeDecodeError, Unread) as e:
                raise Unread("%s: %s" % (rel, e))
            n += 1
    if not n:
        raise Unread("no .nix or .sh file under %s" % root)
    return hits + lt.hits, n


def lint_units(units, ops):
    lt = Linter(ops)
    unread = []
    for u in units:
        try:
            lt.run(u["where"], u["text"], errexit=True)
        except Unread as e:
            unread.append("%s: UNREAD — the parser could not read it: %s" % (u["where"], e))
    return lt.hits, unread


SELF_TEST = [
    # (name, text, expected shapes in order[, errexit at the start: a unit's, unless False])
    ("skip: rc=$? after the assignment", 'set -uo pipefail\nerr="$(sh -c "exit 3")"\nrc=$?\n', ["skip"]),
    ("skip: an emptiness test inside an if", 'addr=$(docker inspect x 2>/dev/null)\nif [ "$(docker inspect y)" != true ] || [ -z "$addr" ]; then exit 0; fi\n', ["skip"]),
    ("skip: a default for the missing value", 'set -o pipefail\ncap=$(zpool list -H -o capacity tank | tr -dc 0-9)\n[ "${cap:-0}" -ge 85 ] && err=x\n', ["skip"]),
    ("skip: a case arm for the empty string", 'set -o pipefail\ncap=$(zpool list -H -o capacity tank | tr -dc 0-9)\ncase "$cap" in\n  "" | *[!0-9]*) echo unread ;;\nesac\n', ["skip"]),
    ("ok: a case on the variable with no empty arm", 'v=$(cmd)\ncase "$v" in a) echo a ;; *) echo other ;; esac\n', []),
    ("skip: -n … || exit", 'x=$(git ls-remote o)\n[ -n "$x" ] || { echo failed; exit 1; }\n', ["skip"]),
    ("skip: inside a function and a case arm", 'f() {\n  case "$1" in\n    a) v=$(cmd)\n       [ -z "$v" ] && return 1 ;;\n  esac\n}\n', ["skip"]),
    ("ok: the sentinel shape", 'x=$(cmd) || x=unread\n[ "$x" = unread ] && echo unread\n', []),
    ("ok: rc kept beside the assignment", 'rc=0\nerr="$(cmd)" || rc=$?\ncase $rc in 0) ;; esac\n', []),
    ("ok: the assignment as an if condition", 'if err="$(cmd)"; then echo ok; else echo "$?"; fi\n', []),
    ("ok: an assignment whose next line does not guard it", 'tok="$(cat /run/secrets/t)"\ncurl -H "$tok" x\n', []),
    ("ok: errexit turned off first", 'set +e\nx=$(cmd)\nrc=$?\n', []),
    ("ok: the failure handled inside the substitution", 'fixed=$(find d -exec chmod g+w {} + || true)\n[ -n "$fixed" ] && echo "$fixed"\n', []),
    ("skip: an || before the substitution's last statement is no fallback", 'x=$(a || true; c)\n[ -z "$x" ] && exit 0\n', ["skip"]),
    ("skip: a fallback that can fail itself is no fallback", 'x=$(cat a || cat b)\n[ -z "$x" ] && exit 0\n', ["skip"]),
    ("ok: local masks the status (another fault, not this one)", 'f() { local x=$(cmd); [ -z "$x" ] && return 1; }\n', []),
    ("ok: waived with a reason", 'x=$(cmd)  # errexit-ok: a failed cmd should end the unit, empty is the only case\n[ -z "$x" ] && exit 0\n', []),
    ("skip: a waiver without a reason is no waiver", 'x=$(cmd)  # errexit-ok:\n[ -z "$x" ] && exit 0\n', ["skip"]),
    ("ignore: if ( set -e …)", 'if ( set -e\n  false\n  true\n) >/dev/null 2>&1; then healthy=1; fi\n', ["ignore"]),
    ("ignore: ( set -e …) && …", '( set -euo pipefail; a; b ) && echo ok\n', ["ignore"]),
    ("ignore: ! { set -o errexit; … }", '! { set -o errexit; a; b; }\n', ["ignore"]),
    ("ok: set -e in a subshell that is no condition", '( set -e; a; b )\n', []),
    ("skip: the status read after a guarded line is fine, after an unguarded one is not",
     'a=$(x) || a=""\nb=$(y)\nrc=$?\n', ["skip"]),
    # what cannot fail
    ("ok: without pipefail a pipe ending in a filter cannot fail", 'ip="$(ip addr show dev wt0 2>/dev/null | awk \'/inet /{print $2; exit}\')"\n[ -n "$ip" ] || exit 1\n', []),
    ("skip: the same pipe under pipefail", 'set -o pipefail\nip="$(ip addr show dev wt0 2>/dev/null | awk \'/inet /{print $2; exit}\')"\n[ -n "$ip" ] || exit 1\n', ["skip"]),
    ("skip: a filter that reads a file can fail", 'v=$(printf x | sed -n 1p /etc/x)\n[ -z "$v" ] && exit 0\n', ["skip"]),
    ("skip: a filter that reads a redirected file can fail", 'v=$(a | wc -l < f)\n[ -z "$v" ] && exit 0\n', ["skip"]),
    ("skip: an awk that exits 1 can fail", 'v=$(a | awk \'/y/{exit 1} {print}\')\n[ -z "$v" ] && exit 0\n', ["skip"]),
    ("skip: grep at the end of a pipe can fail", 'v=$(a | grep -v b)\n[ -z "$v" ] && exit 0\n', ["skip"]),
    ("ok: a function whose every way out is return 0", 'f() {\n  for n in a b; do\n    if [ "$n" = b ]; then printf \'%s\' "$n"; return 0; fi\n  done\n  return 0\n}\nn=$(f)\n[ -z "$n" ] && echo none\n', []),
    ("ok: a function that ends in a plain printf", 'g() {\n  l=$(tail -n 1 log 2>/dev/null) || l=""\n  printf \'%s\' "$l"\n}\nline=$(g)\nif [ -z "$line" ]; then echo unread; fi\n', []),
    ("skip: a function that can return 1", 'f() { [ -e x ] || return 1; printf \'%s\' x; }\nn=$(f)\n[ -z "$n" ] && echo none\n', ["skip"]),
    ("skip: inherit_errexit lets a failure out of a function", 'shopt -s inherit_errexit\nf() { cat x; return 0; }\nn=$(f)\n[ -z "$n" ] && echo none\n', ["skip"]),
    ("ok: a function after the assignment is no guard", 'B=$(mktemp -d)\ncleanup() { rc=$?; rm -rf "$B"; exit "$rc"; }\ntrap cleanup EXIT\n', []),
    # pass: the four box publishers' shapes, and what is no pass
    ("pass: a count that falls back to 0", 'set -o pipefail\nnf=$(systemctl list-units --state=failed --no-legend | wc -l) || nf=0\n[ "$nf" -gt 0 ] && err="${err}${nf}-failed-units,"\n', ["pass"]),
    ("pass: a disk read that falls back to 0", 'set -o pipefail\npct=$(df --output=pcent / | tail -n 1 | tr -dc 0-9) || pct=0\n[ "$pct" -ge 90 ] && err="${err}disk-${pct}pct,"\n', ["pass"]),
    ("pass: an empty fallback that a default fills", 'pct=$(df --output=pcent /) || pct=""\n[ "${pct:-0}" -ge 90 ] && err=x\n', ["pass"]),
    ("pass: || true, then a default", 'nf=$(systemctl list-units --failed) || true\n[ "${nf:-0}" -gt 0 ] && err=x\n', ["pass"]),
    ("pass: a pipe whose status is wc's", 'nf=$(systemctl list-units --failed --no-legend | wc -l)\n[ "$nf" -gt 0 ] && err=x\n', ["pass"]),
    ("pass: without pipefail a sentinel after wc never runs", 'nf=$(systemctl list-units --failed --no-legend | wc -l) || nf=unread\n[ "$nf" -gt 0 ] && err=x\n', ["pass"]),
    ("pass: a number printed inside the substitution", 'cap=$(zpool list -H -o capacity tank || echo 0)\n[ "$cap" -ge 85 ] && err=x\n', ["pass"]),
    ("pass: arithmetic reads it as a number", 'n=$(cat count 2>/dev/null) || n=""\ntotal=$((total + n))\n', ["pass"]),
    ("ok: grep -c prints its count whether or not it matched", "set -o pipefail\nn=$(printf '%s\\n' \"$lines\" | grep -c '^..*$' || true)\nif [ \"$n\" -ne 1 ]; then echo UNPARSABLE; fi\n", []),
    ("pass: grep -c on a file it may not read", 'n=$(grep -c x /var/log/f || true)\n[ "$n" -gt 0 ] && err=x\n', ["pass"]),
    ("pass: grep -c after a read that can fail", 'set -o pipefail\nn=$(cat /var/log/f | grep -vc x || true)\n[ "$n" -gt 0 ] && err=x\n', ["pass"]),
    ("ok: the sentinel a case reds",'set -o pipefail\nnf=$(systemctl list-units --failed --no-legend | wc -l) || nf=unread\ncase "$nf" in\n  \'\' | *[!0-9]*) err="${err}failed-units-unread," ;;\n  0) ;;\n  *) err="${err}${nf}-failed-units," ;;\nesac\n', []),
    ("ok: an empty fallback tested before it is read as a number", 'cap=$(zpool list -H -o capacity tank) || cap=""\nif [ -z "$cap" ]; then err=unread; elif [ "$cap" -ge 85 ]; then err=full; fi\n', []),
    ("ok: a number fallback that is never read as a number", 'gen=$(stat -c %Y /run/current-system) || gen=0\njournalctl -b --since "@${gen}"\n', []),
    ("pass: a new value made from the read's own", 'n=$(cat c) || n=""\nn=$((n + 1))\n', ["pass"]),
    ("ok: a new value ends the read's own",'n=$(cat c) || n=0\nn=$(cat d) || n=unread\ncase "$n" in \'\' | *[!0-9]*) echo unread ;; esac\n', []),
    ("ok: with pipefail the pipe carries the failure", 'set -o pipefail\nnf=$(systemctl list-units --failed --no-legend | wc -l)\ncurl -fsS "x?nf=$nf"\n', []),
    # a .sh file: errexit and pipefail as the file sets them
    ("sh: no errexit, so no skip", 'x=$(cmd)\n[ -z "$x" ] && exit 0\n', [], False),
    ("sh: the file's own set -e", 'set -euo pipefail\nx=$(cmd)\n[ -z "$x" ] && exit 0\n', ["skip"], False),
    ("sh: a plain read without errexit is the next line's to judge", 'nf=$(systemctl list-units --failed | wc -l)\n[ "$nf" -gt 0 ] && err=x\n', [], False),
]


def self_test(ops):
    fails = 0
    for name, text, want, *errexit in SELF_TEST:
        lt = Linter(ops)
        lt.run("self-test", text, errexit=errexit[0] if errexit else True)
        got = [h.split(": ", 1)[1].split(" — ")[0] for h in lt.hits]
        if got == want:
            print("ok   %s" % name)
        else:
            fails += 1
            print("FAIL %s — got %s, want %s" % (name, got, want))
    for name, text, want in (
        ("source: the deploy loop's old shape", "    if ( set -e\n         ${cfg.healthCheckCommand}\n       ) >/dev/null; then", 1),
        ("source: waived", "if ( set -e  # errexit-ok: only the last line is meant to decide here\n a; b ); then", 0),
        ("source: a subshell that is no condition", "( set -e; a; b )", 0),
        ("source: a comment that names the shape", "# the `if ( set -e … )` this replaced", 0),
    ):
        got = len(ignore_in_text("self-test", text))
        if got == want:
            print("ok   %s" % name)
        else:
            fails += 1
            print("FAIL %s — got %d, want %d" % (name, got, want))
    try:
        parse("if then fi (")
        fails += 1
        print("FAIL unparsable text — the parser read it")
    except Unread:
        print("ok   an unparsable text is unread, never clean")
    print("errexit-lint self-test: %d failed" % fails)
    return 1 if fails else 0


def main(argv):
    args = argv[1:]
    if args == ["--self-test"]:
        return self_test(calibrate())
    opts = {}
    while args:
        if args[0] in ("--units", "--source") and len(args) > 1:
            opts[args[0]] = args[1]
            args = args[2:]
        else:
            print(__doc__.split("\n\n")[-1], file=sys.stderr)
            print("errexit-lint: an argument it does not take: %s" % args[0], file=sys.stderr)
            return 2
    if not opts:
        print("errexit-lint: --units or --source is required", file=sys.stderr)
        return 2
    ops = calibrate()
    hits, unread, units, n_src = [], [], [], 0
    if "--units" in opts:
        with open(opts["--units"], encoding="utf-8") as f:
            units = json.load(f)
        if not units:
            print("errexit-lint: UNREAD — no unit scripts in %s" % opts["--units"])
            return 2
        hits, unread = lint_units(units, ops)
    if "--source" in opts:
        try:
            more, n_src = scan_source(opts["--source"], ops)
            hits += more
        except Unread as e:
            unread.append("source: UNREAD — %s" % e)
    for h in hits + unread:
        print(h)
    if unread:
        print("errexit-lint: %d text(s) unread" % len(unread))
        return 2
    if hits:
        print("errexit-lint: %d hit(s) — %d unit scripts, %d source files" % (len(hits), len(units), n_src))
        return 1
    print("errexit-lint: OK — %d unit scripts, %d source files, no hit" % (len(units), n_src))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
