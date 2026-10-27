#!/usr/bin/env python3
"""errexit-lint — a guard errexit never lets run, and an errexit that never fires.

NixOS starts every unit script (`script`, `preStart`, `postStart`, `reload`, `preStop`,
`postStop`) with `set -e`. Two shapes go wrong under it, and both look like careful code:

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
          check, 2026-06-08 to 2026-10-27). Fix: run the lines as a script of their own.

The skip shape is read from the parsed script (shfmt's syntax tree); the ignore shape from
the parsed unit scripts and, as text, from every tracked .nix and .sh file — the deploy
loop's was in a writeShellScript, which no unit attribute holds.

A hit that is meant — the failure SHOULD end the unit, and the line after handles an empty
answer only — carries `errexit-ok: <reason>` in a comment on its line or the line above.

  errexit-lint.py --units UNITS.json [--source ROOT]   UNITS.json: [{"where", "text"}, …]
  errexit-lint.py --self-test                          every rule fired both ways
Exit 0 clean, 1 hits, 2 a usage error or a text the parser could not read (unread is red).
"""
import json
import os
import re
import subprocess
import sys

SHFMT = os.environ.get("SHFMT", "shfmt")
WAIVER = re.compile(r"errexit-ok:\s*(\S.{9,})")
ERREXIT_ON = re.compile(r"^-[A-Za-z]*e[A-Za-z]*$")
ERREXIT_OFF = re.compile(r"^\+[A-Za-z]*e[A-Za-z]*$")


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
    for src, name in (("a && b", "and"), ("a || b", "or")):
        ops[parse(src)["Stmts"][0]["Cmd"]["Op"]] = name
    return ops


def lit(word):
    """The literal value of a word made of plain parts only, else None."""
    out = []
    for p in (word or {}).get("Parts") or []:
        if p.get("Type") == "Lit":
            out.append(p.get("Value", ""))
        elif p.get("Type") == "SglQuoted":
            out.append(p.get("Value", ""))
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


def errexit_toggle(cmd):
    """+1 when this simple command turns errexit on, -1 off, 0 neither."""
    if not cmd or cmd.get("Type") != "CallExpr" or cmd.get("Assigns"):
        return 0
    args = [lit(a) for a in cmd.get("Args") or []]
    if not args or args[0] != "set":
        return 0
    turn = 0
    for i, a in enumerate(args[1:], 1):
        if a is None:
            continue
        if ERREXIT_ON.match(a):
            turn = 1
        elif ERREXIT_OFF.match(a):
            turn = -1
        elif a in ("-o", "+o") and i + 1 < len(args) and args[i + 1] == "errexit":
            turn = 1 if a == "-o" else -1
    return turn


class Linter:
    def __init__(self, ops):
        self.ops = ops
        self.hits = []

    def run(self, where, text, errexit):
        self.where, self.raw = where, text.encode("utf-8")
        self.lines = text.split("\n")
        self.walk(parse(text).get("Stmts") or [], errexit, False)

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

    def can_fail(self, subst):
        """A substitution whose own last statement is an `||` list (`$(cmd || echo MISSING)`)
        has its failure handled inside: its status is the fallback's."""
        last = (subst.get("Stmts") or [{}])[-1]
        cmd = last.get("Cmd") or {}
        return not (cmd.get("Type") == "BinaryCmd" and self.ops.get(cmd.get("Op")) == "or")

    def head(self, stmt):
        """The part of a statement that runs first: what a guard right after an
        assignment is made of."""
        cmd = stmt.get("Cmd") or {}
        t = cmd.get("Type")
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
        cmd = stmt.get("Cmd") or {}
        empty_arm = cmd.get("Type") == "CaseClause" and any(
            empty_word(p) for item in cmd.get("Items") or [] for p in item.get("Patterns") or [])
        for v in names:
            ref = r'"?\$\{?%s\}?"?' % re.escape(v)
            if ((empty_arm and re.fullmatch(ref, h.strip()))
                    or re.search(r"-[zn]\s+" + ref, h)
                    or re.search(r"\$\{%s:?[-=?]" % re.escape(v), h)
                    or re.search(ref + r'\s*!?==?\s*""', h)
                    or re.search(r'""\s*!?==?\s*' + ref, h)):
                return ("tests $%s for a missing value — written for the command's failure, "
                        "which errexit never lets reach it" % v)
        return None

    def walk(self, stmts, errexit, cond):
        for i, st in enumerate(stmts):
            errexit = self.stmt(st, errexit, cond, stmts[i + 1] if i + 1 < len(stmts) else None)

    def stmt(self, st, errexit, cond, nxt):
        """Visit one statement; return errexit as it stands after it."""
        cmd = st.get("Cmd") or {}
        t = cmd.get("Type")
        cond = cond or bool(st.get("Negated"))
        if t == "CallExpr":
            turn = errexit_toggle(cmd)
            if turn == 1 and cond:
                self.hit("ignore", st, "errexit turned on inside a condition, where bash ignores it: only the last command decides")
            if turn:
                return turn == 1
            if (errexit and not cond and cmd.get("Assigns") and not cmd.get("Args")
                    and any(self.can_fail(s) for a in cmd["Assigns"] for s in substs(a.get("Value")))
                    and nxt):
                why = self.guard(nxt, [a["Name"]["Value"] for a in cmd["Assigns"] if a.get("Name")])
                if why:
                    self.hit("skip", st, why)
            return errexit
        if t == "IfClause":
            while cmd:
                self.walk(cmd.get("Cond") or [], errexit, True)
                self.walk(cmd.get("Then") or [], errexit, cond)
                cmd = cmd.get("Else")
                if cmd and not cmd.get("Cond"):
                    self.walk(cmd.get("Then") or [], errexit, cond)
                    break
        elif t == "WhileClause":
            self.walk(cmd.get("Cond") or [], errexit, True)
            self.walk(cmd.get("Do") or [], errexit, cond)
        elif t == "ForClause":
            self.walk(cmd.get("Do") or [], errexit, cond)
        elif t == "CaseClause":
            for item in cmd.get("Items") or []:
                self.walk(item.get("Stmts") or [], errexit, cond)
        elif t in ("Block", "Subshell"):
            self.walk(cmd.get("Stmts") or [], errexit, cond)
        elif t == "BinaryCmd":
            if self.ops.get(cmd.get("Op")) in ("and", "or"):
                self.stmt(cmd["X"], errexit, True, None)
                self.stmt(cmd["Y"], errexit, cond, None)
            else:
                self.stmt(cmd["X"], errexit, cond, None)
                self.stmt(cmd["Y"], errexit, cond, None)
        elif t == "FuncDecl":
            self.stmt(cmd["Body"], errexit, False, None)
        return errexit


# The ignore shape as text, for the shell that no unit attribute holds (writeShellScript,
# a .sh file): errexit switched on as the first thing inside a group a condition runs.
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


def scan_source(root):
    """Every .nix and .sh file under ROOT (the flake's source: the files git tracks) for the
    ignore shape as text — the shape no unit attribute holds when a writeShellScript carries
    it. Returns (hits, files read)."""
    hits, n = [], 0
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
            except (OSError, UnicodeDecodeError) as e:
                raise Unread("%s: %s" % (rel, e))
            n += 1
            hits += ignore_in_text(rel, text)
    if not n:
        raise Unread("no .nix or .sh file under %s" % root)
    return hits, n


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
    # (name, text, expected shapes in order)
    ("skip: rc=$? after the assignment", 'set -uo pipefail\nerr="$(sh -c "exit 3")"\nrc=$?\n', ["skip"]),
    ("skip: an emptiness test inside an if", 'addr=$(docker inspect x 2>/dev/null)\nif [ "$(docker inspect y)" != true ] || [ -z "$addr" ]; then exit 0; fi\n', ["skip"]),
    ("skip: a default for the missing value", 'cap=$(zpool list -H -o capacity tank | tr -dc 0-9)\n[ "${cap:-0}" -ge 85 ] && err=x\n', ["skip"]),
    ("skip: a case arm for the empty string", 'cap=$(zpool list -H -o capacity tank | tr -dc 0-9)\ncase "$cap" in\n  "" | *[!0-9]*) echo unread ;;\nesac\n', ["skip"]),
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
    ("ok: local masks the status (another fault, not this one)", 'f() { local x=$(cmd); [ -z "$x" ] && return 1; }\n', []),
    ("ok: waived with a reason", 'x=$(cmd)  # errexit-ok: a failed cmd should end the unit, empty is the only case\n[ -z "$x" ] && exit 0\n', []),
    ("skip: a waiver without a reason is no waiver", 'x=$(cmd)  # errexit-ok:\n[ -z "$x" ] && exit 0\n', ["skip"]),
    ("ignore: if ( set -e …)", 'if ( set -e\n  false\n  true\n) >/dev/null 2>&1; then healthy=1; fi\n', ["ignore"]),
    ("ignore: ( set -e …) && …", '( set -euo pipefail; a; b ) && echo ok\n', ["ignore"]),
    ("ignore: ! { set -o errexit; … }", '! { set -o errexit; a; b; }\n', ["ignore"]),
    ("ok: set -e in a subshell that is no condition", '( set -e; a; b )\n', []),
    ("skip: the status read after a guarded line is fine, after an unguarded one is not",
     'a=$(x) || a=""\nb=$(y)\nrc=$?\n', ["skip"]),
]


def self_test(ops):
    fails = 0
    for name, text, want in SELF_TEST:
        lt = Linter(ops)
        lt.run("self-test", text, errexit=True)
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
    if "--units" not in opts:
        print("errexit-lint: --units is required", file=sys.stderr)
        return 2
    ops = calibrate()
    with open(opts["--units"], encoding="utf-8") as f:
        units = json.load(f)
    if not units:
        print("errexit-lint: UNREAD — no unit scripts in %s" % opts["--units"])
        return 2
    hits, unread = lint_units(units, ops)
    n_src = 0
    if "--source" in opts:
        try:
            more, n_src = scan_source(opts["--source"])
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
