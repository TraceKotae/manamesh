#!/usr/bin/env python3
"""The suite of press-prepare (prepare.py, beside this file): every ending the program has,
fired once. It runs where msa2's system is built (hosts/msa2/press.nix), on the unit's own
PATH, so a broken ending fails the gate and the box's converge — never the first run that
meets it. By hand: `python3 hosts/msa2/press/test_prepare.py`, with git on PATH.

Real git over repos made here; `nix` and `nix-store` are one stand-in written into a folder
ahead of the real ones on PATH. It builds nothing: it records the arguments it was called
with, makes the out-link to a folder that plays the store, and fails, waits or succeeds as
the test's plan says. For a box's view it plays a small store: what a box would build and
fetch, which of that the store holds, which it built itself, and what a fetch brings — in
Nix 2.34.9's own words, as read on msa2 on 2026-11-15. What no stand-in can show — a token
read through the credential helper, a real build's path, what a real box takes from the
store — is proven on msa2 and recorded in the folder's README.
"""
import contextlib
import datetime
import fcntl
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PREPARE = os.path.join(HERE, "prepare.py")
UTC = datetime.timezone.utc

# Part 2's wait for its gates, as a roster has it: short, so that a suite whose stand-in is
# scripted wrong waits seconds and not the real bound (test_stage.py reads it).
GATES = {"branch": "press/update", "poll_s": 0, "quiet_s": 8, "ceiling_s": 20, "rounds": 3}
# Part 2's merge, and what each of the rig's repos declares for an open `main`: `one` takes
# pushes from no one, as the estate's own repo does, and `two` from Maintainers.
MERGE = {"away_s": 4, "lift": "manamesh-press lift"}
OPEN = {"one": {"push": 0, "merge": 40}, "two": {"push": 40, "merge": 40}}
# Part 2's read of every box: asked without a pause, one ask bounded at a few seconds, the
# wait for the boxes short, and a box held at its second failed try, as msa2's roster has it.
STAGE = {"poll_s": 0, "ask_s": 5, "ceiling_s": 6, "tries": 2, "boxes": "manamesh-press boxes"}

# A stand-in for a box's lane (boxes.py): it answers what the test wrote for that box, as
# the lane's `key=value` lines. A box no test has written for is away — ssh's own exit, 255
# — so a box is never read as anything by default. A file may hold several answers, a line
# `---` between them: one per ask, the last one for good. An answer whose first line is
# `!away` is that box away for that ask; `!exit N` ends it with that code and the rest on
# stderr; `!sleep N` answers late. Every ask is counted, by box.
#
# Its second word, `reboot` (part 3's, live.py): what the test wrote in `<box>.reboot` —
# `!exit N` and its words, `!away` for ssh's 255 with nothing taken, `!dropped` for ssh's 255
# with the reboot taken, `!sleep N` first — or, with nothing written, taken at once, exit 0.
# A reboot taken makes the box answer from `<box>.after` from then on, its asks counted
# afresh: what it says on its way down and back up.
FAKE_LANE = r'''#!%s
import os, sys, time
folder, box = sys.argv[1], sys.argv[2]
verb = sys.argv[3] if len(sys.argv) > 3 else "status"
log = os.path.join(folder, "asks.log")


def away():
    sys.stderr.write("ssh: connect to host 192.0.2.1 port 22: Connection timed out\n")
    sys.exit(255)


if verb == "reboot":
    with open(log, "a") as f:
        f.write("reboot " + box + "\n")
    try:
        with open(os.path.join(folder, box + ".reboot")) as f:
            script = f.read()
    except FileNotFoundError:
        script = ""
    first, _, rest = script.partition("\n")
    if first.startswith("!sleep "):
        time.sleep(float(first.split()[1]))
        first, _, rest = rest.partition("\n")
    if first.strip() == "!away":
        away()
    if first.startswith("!exit "):
        sys.stderr.write(rest)
        sys.exit(int(first.split()[1]))
    open(os.path.join(folder, box + ".rebooted"), "w").close()
    if first.strip() == "!dropped":
        away()
    sys.exit(0)
key = box + ".after" if os.path.exists(os.path.join(folder, box + ".rebooted")) else box
with open(log, "a") as f:
    f.write(key + "\n")
with open(log) as f:
    nth = sum(1 for line in f if line.strip() == key)
try:
    with open(os.path.join(folder, key)) as f:
        steps = f.read().split("\n---\n")
except FileNotFoundError:
    away()
said = steps[min(nth, len(steps)) - 1]
first, _, rest = said.partition("\n")
if first.strip() == "!away":
    away()
if first.startswith("!exit "):
    sys.stderr.write(rest)
    sys.exit(int(first.split()[1]))
if first.startswith("!sleep "):
    time.sleep(float(first.split()[1]))
    said = rest
sys.stdout.write(said)
'''

FAKE_NIX = r'''#!%s
import base64, hashlib, json, os, re, subprocess, sys, time, urllib.parse
plan = json.load(open(os.environ["FAKE_NIX_PLAN"]))
tool = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open(plan["calls"], "a") as f:
    f.write(json.dumps([tool] + args) + "\n")


def sp(name):
    return "/nix/store/%%s-%%s" %% (hashlib.sha256(name.encode()).hexdigest()[:32], name)


def name_of(path):
    return os.path.basename(path)[33:]


def fetched():
    try:
        with open(plan["fetched"]) as f:
            return set(json.load(f))
    except OSError:
        return set()


def held(path):
    # The store this plays: a compiler, a vendored source and a build's own stub are what it
    # lacks until a fetch brings them; everything else it holds.
    name = name_of(path)
    if name in fetched():
        return True
    return not (name == "go" or name.startswith(("vendor-", "stub-")) or name in plan.get("lacking", []))


def own_build(path):
    name = name_of(path)
    return name.startswith(("unit-", "nixos-system-")) or name in plan.get("own_builds", [])


def die(text, code=1):
    sys.stderr.write(text)
    sys.exit(code)


def view_mode(box):
    return plan.get("view_fail", {}).get(box)


if tool == "nix-store":
    if args[:2] == ["--query", "--deriver"]:
        box = re.search(r"nixos-system-(.+)$", args[2]).group(1)
        print("unknown-deriver" if view_mode(box) == "deriver" else sp("nixos-system-%%s.drv" %% box))
    elif args[:2] == ["--query", "--outputs"]:
        for drv in args[2:]:
            print(sp(name_of(drv)[:-len(".drv")]))
    elif args[:2] == ["--check-validity", "--print-invalid"]:
        for path in args[2:]:
            if not held(path):
                print(path)
    elif args[:2] == ["--query", "--valid-derivers"]:
        # Two derivations make the same result: an older one that is in no plan, and the plan's.
        print(sp("older-" + name_of(args[2]) + ".drv"))
        print(sp(name_of(args[2]) + ".drv"))
    elif args[:2] == ["--query", "--binding"]:
        binding, drv = args[2], args[3]
        is_fetch = name_of(drv).startswith(("vendor-", "image-"))
        structured = name_of(drv) in plan.get("structured", [])
        if binding == "outputHash" and is_fetch and not structured:
            print("sha256-rdiuCTl92biIdCdRouCbqUgjqM50Gi/oY3k5oOWKd9E=")
        elif binding == "__json" and structured:
            print(json.dumps({"name": name_of(drv), "outputHash": "sha256-rdiu", "outputHashMode": "recursive"}))
        else:
            die("error: derivation '%%s' has no environment binding named '%%s'\n" %% (drv, binding))
    elif args[0] == "--realise" and "--dry-run" in args:
        drv = args[-1]
        builds = [sp("tool-%%d.drv" %% n) for n in range(plan.get("fetch_builds", {}).get(name_of(drv), 0))]
        builds.append(drv)
        sys.stderr.write("this derivation will be built:\n" if len(builds) == 1
                         else "these %%d derivations will be built:\n" %% len(builds))
        sys.stderr.write("".join("  %%s\n" %% path for path in builds))
        sys.stderr.write("this path will be fetched (0.1 MiB download, 0.4 MiB unpacked):\n  %%s\n" %% sp("cacert"))
    elif args[0] == "--realise":
        got, failed = fetched(), False
        for arg in args[1:]:
            if arg.startswith("--"):
                continue
            name = name_of(arg)
            name = name[:-len(".drv")] if name.endswith(".drv") else name
            if name in plan.get("unfetchable", []):
                sys.stderr.write("error: unable to download 'https://cache.example/%%s.nar': HTTP error 500\n" %% name)
                failed = True
            else:
                sys.stderr.write("copying path '%%s' from 'https://cache.example'...\n" %% sp(name))
                got.add(name)
                print(sp(name))
        with open(plan["fetched"], "w") as f:
            json.dump(sorted(got), f)
        sys.exit(1 if failed else 0)
    elif args[:2] == ["--query", "--references"]:
        with open(os.path.realpath(args[2]) + ".refs") as f:
            for path in json.load(f):
                print(path)
    else:
        die("the stand-in has no answer for: nix-store %%r\n" %% (args,), 99)
    sys.exit(0)

def commit_in(addr):
    # An address as the program writes it: (the source, the branch asked for, the commit named).
    m = re.match(r"^github:([^/?]+)/([^/?]+)(?:/([^?]+))?$", addr)
    if m:
        last = m.group(3)
        rev = last if last and re.fullmatch(r"[0-9a-f]{40}", last) else None
        return "github:%%s/%%s" %% m.group(1, 2), None if rev else last, rev
    base, _, query = addr.partition("?")
    asked = dict(part.split("=", 1) for part in query.split("&") if part)
    return base, asked.get("ref"), asked.get("rev")


def content_hash(rev, source):
    # A commit's content: the same at every source, unless the plan says a source is no copy.
    text = rev + plan.get("other_content", {}).get(source, "")
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


if args[:2] == ["flake", "prefetch"]:
    addr = args[-1]
    if "--json" not in args or "--refresh" not in args:
        die("the stand-in is asked a tip only with --json and --refresh: %%r\n" %% (args,), 99)
    source, ref, rev = commit_in(addr)
    key = source + ("#" + ref if ref else "")
    time.sleep(plan.get("sleep_prefetch", {}).get(key, 0))
    if key in plan.get("unreadable", []):
        # nix 2.34.9's own words for a source it could not fetch, as read on 2026-11-16.
        die("error:\n       … while fetching the input '%%s'\n\n"
            "       error: Failed to fetch git repository '%%s'\n" %% (addr, source))
    if rev is None:
        rev = plan.get("tips", {}).get(key) or hashlib.sha1(("tip of " + key).encode()).hexdigest()
    else:
        # A commit asked of a source: a copy that trails does not hold it yet.
        lacks = plan.get("copy_lacks", {}).get(source)
        count = os.path.join(os.path.dirname(plan["calls"]), "asked-" + hashlib.sha1(source.encode()).hexdigest())
        asked = int(open(count).read()) if os.path.exists(count) else 0
        with open(count, "w") as f:
            f.write(str(asked + 1))
        if lacks is not None and (lacks == "always" or asked < lacks):
            die("error: Failed to fetch git repository '%%s'\n"
                "warning: could not update local clone of Git repository '%%s'; continuing with the most recent version\n"
                "error:\n       … while fetching the input '%%s'\n\n"
                "       error: Cannot find Git revision '%%s' in ref '%%s' of repository '%%s'! Please make sure "
                "that the rev exists on the ref you've specified or add allRefs = true; to fetchGit.\n"
                %% (source, source, addr, rev, ref, source))
    if key in plan.get("says_nothing", []):
        print("{}")
        sys.exit(0)
    print(json.dumps({"hash": content_hash(rev, source),
                      "locked": {"lastModified": 1794756927, "rev": rev},
                      "original": {}, "storePath": sp("source")}))
    sys.exit(0)

if args[:2] == ["flake", "lock"]:
    folder = args[2]
    repo = os.path.basename(folder)
    pairs = [(args[i + 1], args[i + 2]) for i, arg in enumerate(args) if arg == "--override-input"]
    if not os.path.exists(os.path.join(folder, "flake.nix")):
        die("error: path '%%s' does not contain a 'flake.nix'\n" %% folder)
    if sorted(os.listdir(folder)) != ["flake.lock", "flake.nix"]:
        die("the stand-in locks a folder that holds the two files and nothing else: %%r\n"
            %% (sorted(os.listdir(folder)),), 99)
    if repo in plan.get("lock_fail", {}):
        die("error: %%s\n" %% plan["lock_fail"][repo])
    path = os.path.join(folder, "flake.lock")
    with open(path) as f:
        lock = json.load(f)
    root = lock["nodes"][lock["root"]]["inputs"]
    changed = False
    for name, addr in pairs:
        source, _ref, rev = commit_in(addr)
        if rev is None:
            die("the stand-in writes a commit into a lock, and was handed none: %%s\n" %% addr, 99)
        if name in plan.get("lock_lies", []):
            rev = "f" * 40
        node = lock["nodes"][root[name]]
        if node["locked"].get("rev") != rev:
            sys.stderr.write("• Updated input '%%s':\n    '%%s'\n  → '%%s'\n" %% (name, node["locked"].get("rev"), rev))
            node["locked"] = dict(node["locked"], rev=rev, narHash=content_hash(rev, source),
                                  lastModified=1794756927)
            changed = True
        if name in plan.get("lock_forgets_branch", []):
            node["original"] = dict(node["original"], ref="another")
            changed = True
    if repo in plan.get("lock_adds", []):
        # An input the flake asks for and the lock did not hold: Nix takes it at its tip.
        lock["nodes"]["extra"] = {"locked": {"type": "github", "owner": "x", "repo": "extra", "rev": "e" * 40},
                                  "original": {"type": "github", "owner": "x", "repo": "extra"}}
        root["extra"] = "extra"
        changed = True
    if changed:
        # Nix leaves a lock it has nothing to write into byte for byte (read 2026-11-16).
        sys.stderr.write("warning: updating lock file \"%%s\"\n" %% path)
        with open(path, "w") as f:
            json.dump(lock, f, indent=2, sort_keys=True)
            f.write("\n")
    sys.exit(0)

if args[:2] == ["flake", "archive"]:
    # What a flake at a commit is evaluated from, as nix 2.34.9's `nix flake archive --json`
    # says it (read on NixMain and msa2 on 2026-11-29): the flake's own source as `path`, and
    # every input its lock holds under `inputs`, each with its `path` and its own `inputs` — an
    # input that follows another is no input of its own and has no entry. A path is named by
    # the revision the lock holds the input at, so two commits whose locks differ name two.
    ref = args[-1]
    if "--json" not in args or "--no-update-lock-file" not in args:
        die("the stand-in archives a flake only with --json and --no-update-lock-file: %%r\n" %% (args,), 99)
    m = re.match(r"^git\+file://(.+)\?rev=([0-9a-f]{40})$", ref)
    if not m:
        die("the stand-in archives a commit out of a mirror, and was handed: %%s\n" %% ref, 99)
    mirror, rev = urllib.parse.unquote(m.group(1)), m.group(2)
    repo = os.path.basename(mirror)[:-len(".git")]
    time.sleep(plan.get("sleep_archive", {}).get(repo, 0))
    if repo in plan.get("archive_fail", {}):
        # nix 2.34.9's words for an input it could not fetch, as read on 2026-11-16.
        die("error:\n       … while fetching the input '%%s'\n\n       error: %%s\n"
            %% (ref, plan["archive_fail"][repo]))
    if repo in plan.get("archive_says", {}):
        print(plan["archive_says"][repo])
        sys.exit(0)
    lock = json.loads(subprocess.run(["git", "--git-dir", mirror, "show", rev + ":flake.lock"],
                                     capture_output=True, text=True, check=True).stdout)
    nodes = lock["nodes"]

    def tree(node):
        return {name: {"path": sp("source-" + nodes[target]["locked"]["rev"][:12]),
                       "inputs": tree(nodes[target])}
                for name, target in node.get("inputs", {}).items() if isinstance(target, str)}
    print(json.dumps({"path": sp("self-%%s-%%s" %% (repo, rev[:12])), "inputs": tree(nodes[lock["root"]])}))
    sys.exit(0)

if args[0] == "copy":
    scratch, drv = args[args.index("--to") + 1], args[-1]
    box = re.search(r"nixos-system-(.+)\.drv$", drv).group(1)
    if view_mode(box) == "copy":
        die("error: path '%%s' is not valid\n" %% drv)
    # A store's folders are read-only: the program has to delete through that.
    folder = os.path.join(scratch, "nix", "store", "source-" + box)
    os.makedirs(folder)
    with open(os.path.join(folder, "flake.nix"), "w") as f:
        f.write("# a source\n")
    os.chmod(folder, 0o555)
    sys.stderr.write("copying path '%%s' from 'local'...\n" %% drv)
    sys.exit(0)

if args[:2] == ["store", "verify"]:
    asked, code = sys.stdin.read().split(), 0
    for path in asked:
        sys.stderr.write("checking '%%s'...\n" %% path)
        if not held(path):
            sys.stderr.write("error: path '%%s' is not valid\n" %% path)
            code |= 4
        elif own_build(path):
            sys.stderr.write("path '%%s' is untrusted\n" %% path)
            code |= 2
    sys.exit(code)

if args[0] == "build" and "--dry-run" in args:
    drv = args[-1].rsplit("^", 1)[0]
    box = re.search(r"nixos-system-(.+)\.drv$", drv).group(1)
    time.sleep(plan.get("sleep_view", {}).get(box, 0))
    mode = view_mode(box)
    builds = [sp("unit-%%s.drv" %% box), sp("stub-%%s.drv" %% box), sp("vendor-%%s.drv" %% box),
              sp("image-%%s.drv" %% box), drv]
    fetches = [sp("glibc"), sp("pkg-" + box), sp("go")]
    said = []
    if mode == "plan":
        die("warning: unable to download 'https://cache.example/x.narinfo': HTTP error 500; "
            "retrying in 250 ms (attempt 1/5)\n"
            "error: unable to download 'https://cache.example/x.narinfo': HTTP error 500\n")
    if mode == "unasked":
        # What nix 2.34.9 does with a cache nothing serves (fired 2026-11-15): its last
        # warning, exit 0, and a plan that builds everything from source.
        said.append("warning: unable to download 'https://cache.example/nix-cache-info': Could not "
                    "connect to server (7) Failed to connect to cache.example: Could not connect to server")
        builds, fetches = [sp("bootstrap-tools.drv")] + builds, []
    if mode == "nofetch":
        fetches = []
    if mode == "nosystem":
        builds.remove(drv)
    if mode == "retried":
        said.append("warning: unable to download 'https://cache.example/x.narinfo': HTTP error 503; "
                    "retrying in 281 ms (attempt 1/5)")
    said.append("these %%d derivations will be built:" %% (len(builds) + (1 if mode == "count" else 0)))
    said += ["  " + path for path in builds]
    if fetches:
        said.append("these %%d paths will be fetched (1.5 MiB download, 4.0 MiB unpacked):" %% len(fetches))
        said += ["  " + path for path in fetches]
    sys.stderr.write("\n".join(said) + "\n")
    sys.exit(0)

if args[0] == "build" and "--expr" in args:
    expr, link = args[args.index("--expr") + 1], args[args.index("--out-link") + 1]
    name = re.search(r'builtins\.toFile "([^"]+)"', expr).group(1)
    # A box's list (needs) or a repo's inputs: keep_fail and keep_lies name either.
    box = re.sub(r"^press-(needs|inputs)-", "", name)
    with open(re.search(r"builtins\.readFile (\S+?)\)", expr).group(1)) as f:
        paths = json.load(f)
    for path in paths:
        if not held(path):
            die("error: path '%%s' is required, but there is no substituter that can build it\n" %% path)
    if box in plan.get("keep_fail", []):
        die("error: writing to file: No space left on device\n")
    text = "\n".join(paths) + "\n"
    path = os.path.join(plan["store"], "%%s-%%s" %% (hashlib.sha256(text.encode()).hexdigest()[:32], name))
    with open(path, "w") as f:
        f.write(text)
    with open(path + ".refs", "w") as f:
        json.dump(paths[1:] if box in plan.get("keep_lies", []) else paths, f)
    if os.path.lexists(link):
        os.unlink(link)
    os.symlink(path, link)
    sys.exit(0)

ref = args[1]
link = args[args.index("--out-link") + 1]
box = ref.split("#", 1)[1].split(".")[1]
rev = ref.split("rev=", 1)[1].split("#", 1)[0]
print("evaluating derivation '%%s'" %% ref, flush=True)
# git's progress as nix passes it through: one line, redrawn with carriage returns.
sys.stderr.write("Receiving objects:   1%% (1/100)\rReceiving objects:  50%% (50/100)\r"
                 "Receiving objects: 100%% (100/100), done.\n")
sys.stderr.flush()
time.sleep(plan.get("sleep", {}).get(box, 0))
if box in plan.get("fail", []):
    # nix 2.34.9's own words for a failed build, as read on 2026-11-14.
    sys.stderr.write(
        "error: Cannot build '/nix/store/aaaa-%%s-units.drv'.\n"
        "       Reason: builder failed with exit code 1.\n"
        "       Output paths:\n         /nix/store/cccc-%%s-units\n"
        "       Last 25 log lines:\n       > boom\n"
        "       For full logs, run:\n         nix log /nix/store/aaaa-%%s-units.drv\n"
        "error: Cannot build '/nix/store/bbbb-nixos-system-%%s.drv'.\n"
        "       Reason: 1 dependency failed.\n"
        %% (box, box, box, box))
    sys.exit(1)
if box in plan.get("no_attr", []):
    sys.stderr.write(
        "error:\n       … while evaluating the flake\n"
        "       error: flake '%%s' does not provide attribute '%%s'\n" %% tuple(ref.split("#", 1)))
    sys.exit(1)
if box in plan.get("no_link", []):
    sys.exit(0)
# The same commit gives the same system — unless the plan says a box's build is not what it
# was (`drift`): a system that depends on something the commit does not hold.
path = os.path.join(plan["store"], "%%s-nixos-system-%%s"
                    %% (hashlib.sha256((rev + box + plan.get("drift", {}).get(box, "")).encode()).hexdigest()[:32], box))
os.makedirs(path, exist_ok=True)
# An out-link that is there is replaced, as nix replaces one: part 2 builds a box again into
# the same run's folder when a main moved under its gates (stage.py).
if os.path.islink(link):
    os.unlink(link)
os.symlink(path, link)
''' % sys.executable

# The pins' program, as a stand-in: it is handed a plan and leaves a result, as pins.py does
# (that file's header has both). It walks no rules. It writes what a test plans into the
# trees, says what the test has it say, and ends as the test has it end — and records what
# it was handed and what it saw in the trees, so a test can hold the run to both.
FAKE_PINS = r'''#!%s
import json, os, signal, sys, time
plan = json.load(open(os.environ["FAKE_NIX_PLAN"]))
mine = plan.get("pins", {})
args = sys.argv[1:]
handed = json.load(open(args[args.index("--plan") + 1]))
out = args[args.index("--out") + 1]
seen = {}
for name, tree in handed["trees"].items():
    files = sorted(os.path.relpath(os.path.join(root, entry), tree["tree"])
                   for root, _dirs, entries in os.walk(tree["tree"]) for entry in entries)
    seen[name] = {"files": files, "lock": open(os.path.join(tree["tree"], "flake.lock")).read(),
                  "before": open(tree["lock_before"]).read()}
# What it was handed to remember: per repo of `known`, every file's text.
known = handed["known"]
remembered = {}
for name, tree in (known or {"trees": {}})["trees"].items():
    remembered[name] = {os.path.relpath(os.path.join(root, entry), tree): open(os.path.join(root, entry)).read()
                        for root, _dirs, entries in os.walk(tree) for entry in entries}
with open(plan["calls"], "a") as f:
    f.write(json.dumps(["pins", json.dumps({"handed": handed, "seen": seen, "remembered": remembered,
                                            "pid": os.getpid()})]) + "\n")
print("[press-pins] walking %%s by the rules" %% ", ".join(sorted(handed["trees"])), flush=True)
def stopped(_signum, _frame):
    # What a stop finds: a run ends this program BEFORE it deletes the trees it was handed.
    with open(plan["calls"], "a") as f:
        f.write(json.dumps(["pins-stopped", json.dumps(
            {"trees": all(os.path.isdir(tree["tree"]) for tree in handed["trees"].values())})]) + "\n")
    sys.exit(143)


signal.signal(signal.SIGTERM, stopped)
time.sleep(mine.get("sleep", 0))
if mine.get("refuse"):
    sys.stderr.write("[press-pins] refused: %%s — nothing touched\n" %% mine["refuse"])
    sys.exit(2)
repos = {name: {"paths": [], "suffix": "", "suffix_compact": "", "lines": []}
         for name in handed["trees"]}
for said, key in ((True, "write"), (False, "stray")):
    for name, files in mine.get(key, {}).items():
        for path, text in files.items():
            full = os.path.join(handed["trees"][name]["tree"], path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(text)
            if said:
                repos[name]["paths"].append(path)
for name, more in mine.get("say", {}).items():
    repos[name].update(more)
if mine.get("crash"):
    print("[press-pins] crashed — %%s; what the trees hold now is not to be used" %% mine["crash"],
          flush=True)
    json.dump({"schema": "press-pins/v2", "state": "crashed", "why": mine["crash"]}, open(out, "w"))
    sys.exit(1)
if mine.get("die"):
    print("Killed", flush=True)
    sys.exit(mine["die"])
subjects = mine.get("subjects", [])
result = {"schema": "press-pins/v2", "state": "walked", "dry": False, "subjects": subjects,
          "repos": repos, "kernels": None, "would_move": 0, "downloads": [],
          "asked": {"api.github.com": 20}, "images": mine.get("images", []),
          "memory": {"run": known["run"] if known else None, "recipes": 0,
                     "unread": sorted("%%s: %%s" %% pair for pair in (known or {"lacking": {}})["lacking"].items()),
                     "paths": "not asked", "reason": None},
          "moved": len({s.get("follows") or s["key"] for s in subjects if s["outcome"] == "moved"}),
          "held": sum(1 for s in subjects if s["outcome"] == "held"),
          "current": sum(1 for s in subjects if s["outcome"] == "current")}
result.update(mine.get("result", {}))
for key in mine.get("drop", []):
    del result[key]
if mine.get("garbage"):
    with open(out, "w") as f:
        f.write("{ not json")
elif not mine.get("no_out"):
    json.dump(result, open(out, "w"))
print("[press-pins] %%d moved, %%d held, %%d current" %% (result.get("moved", 0), result.get("held", 0),
                                                       result.get("current", 0)), flush=True)
'''

# A part of the press started as its unit starts it, with one change: once the file named
# first exists, the next finalizer of a subprocess.Popen object that runs in the run's own
# thread sends the run SIGTERM. The handler's raise then lands inside that finalizer, where
# Python prints it and drops it — the moment a stop was lost on 2026-11-21, in part 2's
# suite ([[press-stop-lost-in-finalizer]]). Popen's own finalizer runs first, untouched.
IN_A_FINALIZER = r'''
import os, runpy, signal, subprocess, sys, threading
trigger, program = sys.argv[1], sys.argv[2]
sys.argv = [program] + sys.argv[3:]
sys.path[0] = os.path.dirname(os.path.abspath(program))
finalize, sent = subprocess.Popen.__del__, []


def __del__(self, *args, **kwargs):
    finalize(self, *args, **kwargs)
    if not sent and threading.current_thread() is threading.main_thread() and os.path.exists(trigger):
        sent.append(True)
        os.kill(os.getpid(), signal.SIGTERM)


subprocess.Popen.__del__ = __del__
runpy.run_path(program, run_name="__main__")
'''


def in_process(env, main, args):
    """A program's main() run in this process under the rig's environment: (its exit, all it
    printed). For a test that changes a function of the program before it runs."""
    old = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    said = io.StringIO()
    try:
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = main(args)
    finally:
        os.environ.clear()
        os.environ.update(old)
    return code, said.getvalue()


MARKER = "Manamesh-Press: stage-only"
# What each of the rig's inputs is asked at, and the commit its lock holds: the stand-in's
# answer for a tip unless a test plans another, so that by default nothing moves.
NIXPKGS = "github:NixOS/nixpkgs#nixos-26.05"
ESTATE_LIB = "git+https://forge.example/estate-lib#main"
DISKO = "github:nix-community/disko"
HELD = {NIXPKGS: "c56a87d8e41ce69bd2af57eb35dcc117a9dfca33",
        ESTATE_LIB: "0f7b8365bad5f23510caff7b8b9986fa800d83bc",
        DISKO: "cedd626e11b635470fa6f9fdb8ad79b0075dd7f9"}
NEW_NIXPKGS = "b349185bb79c7cf7ad8ea8c097931730bf473c71"
NEW_ESTATE_LIB = "a4a53a1c93d2450ac034129da05dfdbb385072ed"
COPY = "git+https://gitlab.example/estate-lib"

LOCK = {
    "nodes": {
        "root": {"inputs": {"nixpkgs": "nixpkgs", "estate-lib": "estate-lib", "disko": "disko",
                            "also": ["disko", "nixpkgs"]}},
        "nixpkgs": {"locked": {"type": "github", "owner": "NixOS", "repo": "nixpkgs",
                               "rev": "c56a87d8e41ce69bd2af57eb35dcc117a9dfca33"},
                    "original": {"type": "github", "owner": "NixOS", "repo": "nixpkgs",
                                 "ref": "nixos-26.05"}},
        "estate-lib": {"flake": False,
                       "locked": {"type": "git", "url": "https://forge.example/estate-lib",
                                  "rev": "0f7b8365bad5f23510caff7b8b9986fa800d83bc"},
                       "original": {"type": "git", "url": "https://forge.example/estate-lib",
                                    "ref": "main"}},
        "disko": {"inputs": {"nixpkgs": ["nixpkgs"]},
                  "locked": {"type": "github", "owner": "nix-community", "repo": "disko",
                             "rev": "cedd626e11b635470fa6f9fdb8ad79b0075dd7f9"},
                  "original": {"type": "github", "owner": "nix-community", "repo": "disko"}},
    },
    "root": "root", "version": 7,
}


def load_program():
    spec = importlib.util.spec_from_file_location("press_prepare", PREPARE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


UPSTREAM = {"url": "https://cache.example",
            "public_key": "cache.example-1:6NCHdD59X431o0gWypbMrAURkbJ16ZPMQFGspcDShjY="}


def sp(name):
    """A store path as the stand-in names it."""
    return "/nix/store/%s-%s" % (hashlib.sha256(name.encode()).hexdigest()[:32], name)


class Rig:
    """Two repos and three boxes on a state folder of their own: `one` has boxes a and b,
    `two` has box c — so a repo that is not read leaves a box to skip and boxes to build.
    Every box is the store itself unless a test says which ones take from it (`taking`), so
    the tests of reading and building ask nothing of a view."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.state = os.path.join(tmp, "state")
        self.store = os.path.join(tmp, "store")
        self.calls = os.path.join(tmp, "nix-calls.jsonl")
        self.plan_file = os.path.join(tmp, "plan.json")
        # msa2's build lock, which the program shares with the cache builder: free in every
        # test but the ones that hold it.
        self.build_lock = os.path.join(tmp, "build.lock")
        self.bin = os.path.join(tmp, "bin")
        os.makedirs(self.bin)
        os.makedirs(self.store)
        for tool in ("nix", "nix-store"):
            with open(os.path.join(self.bin, tool), "w") as f:
                f.write(FAKE_NIX)
            os.chmod(os.path.join(self.bin, tool), 0o755)
        self.pins = os.path.join(tmp, "fake-pins")
        with open(self.pins, "w") as f:
            f.write(FAKE_PINS % sys.executable)
        # What each box's lane answers (FAKE_LANE): a file per box, written by a test.
        self.lanes = os.path.join(tmp, "lanes")
        os.makedirs(self.lanes)
        self.lane = os.path.join(tmp, "fake-lane")
        with open(self.lane, "w") as f:
            f.write(FAKE_LANE % sys.executable)
        # A run whose stop lands in a finalizer (IN_A_FINALIZER), once `self.trigger` exists.
        self.in_a_finalizer = os.path.join(tmp, "in-a-finalizer.py")
        with open(self.in_a_finalizer, "w") as f:
            f.write(IN_A_FINALIZER)
        self.trigger = os.path.join(tmp, "stop-in-a-finalizer")
        for name in ("user", "token"):
            with open(os.path.join(tmp, name), "w") as f:
                f.write("unused-by-a-local-path\n")
        self.env = dict(os.environ, HOME=tmp, FAKE_NIX_PLAN=self.plan_file,
                        PATH=self.bin + os.pathsep + os.environ["PATH"],
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        self.rosters = 0
        self.tips = {"one": self.remote("one"), "two": self.remote("two")}
        self.plan()

    def git(self, *args, cwd=None):
        p = subprocess.run(["git", "-c", "user.name=suite", "-c", "user.email=suite@example",
                            "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false", *args],
                           cwd=cwd, env=self.env, capture_output=True, text=True)
        if p.returncode != 0:
            raise AssertionError("git %s: %s" % (" ".join(args), p.stderr))
        return p.stdout.strip()

    def url(self, name):
        return os.path.join(self.tmp, "remotes", name)

    def remote(self, name, lock=LOCK):
        work = self.url(name)
        os.makedirs(work)
        self.git("init", "--quiet", work)
        with open(os.path.join(work, "flake.lock"), "w") as f:
            f.write(lock if isinstance(lock, str) else json.dumps(lock))
        return self.commit(name, "first")

    def commit(self, name, text):
        work = self.url(name)
        with open(os.path.join(work, "flake.nix"), "w") as f:
            f.write("# %s\n" % text)
        self.git("add", "-A", cwd=work)
        self.git("commit", "--quiet", "-m", text, cwd=work)
        return self.git("rev-parse", "HEAD", cwd=work)

    def plan(self, **plan):
        plan["tips"] = dict(HELD, **plan.get("tips", {}))
        plan.update(calls=self.calls, store=self.store, fetched=os.path.join(self.tmp, "fetched.json"))
        with open(self.plan_file, "w") as f:
            json.dump(plan, f)

    def default(self):
        return {
            "schema": "press-roster/v11", "state_dir": self.state, "keep_days": 7, "cores": 16,
            "fetch_retries": 1, "fetch_wait_s": 0, "upstream": dict(UPSTREAM),
            "build_lock": self.build_lock, "build_wait_s": 20, "build_ceiling_s": 60,
            "marker": MARKER, "committer": {"name": "the press", "email": "press@example.org"},
            "copies": {COPY: "git+https://forge.example/estate-lib"},
            "copy_wait_s": 20, "copy_poll_s": 0,
            "pins": {"command": [sys.executable, self.pins],
                     "same": [{"repo": "two", "path": "follower.nix",
                               "as": {"repo": "one", "path": "leader.nix"}}]},
            # What a hand holds back: nothing, unless a test says so.
            "holds": {"update": None, "gitlab": None},
            # Part 2's, which this program is handed and reads none of: how long it waits
            # for its gates, and each repo's GitLab with the token that merges there.
            "gates": dict(GATES),
            # …how far it walks — to its gates, as msa2's own roster has it — and its merge.
            "through": "gates",
            "merge": dict(MERGE),
            # …and its read of every box: `one` is the repo whose boxes take a merge only
            # after its own gate on main, as the estate's own repo is.
            "stage": dict(STAGE),
            "repos": {name: {"url": self.url(name), "branch": "main",
                             "token_user_file": os.path.join(self.tmp, "user"),
                             "token_file": os.path.join(self.tmp, "token"),
                             "api": "http://127.0.0.1:9/api/v4", "project": "group/" + name,
                             "merge_token_file": os.path.join(self.tmp, "token"),
                             "open": dict(OPEN[name]), "gated_main": name == "one"}
                      for name in ("one", "two")},
            "boxes": [{"name": box, "repo": repo, "own_store": True, "prebuilt": False,
                       "attr": "nixosConfigurations.%s.config.system.build.toplevel" % box,
                       "lane": [sys.executable, self.lane, self.lanes, box],
                       "reboot": [sys.executable, self.lane, self.lanes, box, "reboot"],
                       # For the wall (walk.py, THE BOXES): what its reboot takes away, and
                       # whether it is the wall's box or the watch-tower's — none here.
                       "away": None, "wall": False, "watch": False}
                      for box, repo in (("a", "one"), ("b", "one"), ("c", "two"))],
        }

    def taking(self, *names, more=()):
        """The roster's boxes, with these taking from the store — and `more` boxes beside
        them, in repo `one`, taking too."""
        boxes = self.default()["boxes"]
        boxes += [dict(boxes[0], name=name, attr=boxes[0]["attr"].replace(".a.", ".%s." % name))
                  for name in more]
        for box in boxes:
            box["own_store"] = box["name"] not in names + tuple(more)
        return boxes

    def roster(self, **change):
        """The roster as a file: the default one, with whole keys replaced, or dropped (None)."""
        roster = self.default()
        for key, value in change.items():
            if value is None:
                del roster[key]
            else:
                roster[key] = value
        self.rosters += 1  # a file of its own each time: a test may hold several at once
        path = os.path.join(self.tmp, "roster-%d.json" % self.rosters)
        with open(path, "w") as f:
            json.dump(roster, f)
        return path

    def start(self, roster=None, args=None):
        if args is None:
            args = ["--roster", roster or self.roster()]
        return subprocess.run([sys.executable, PREPARE] + args, env=self.env,
                              capture_output=True, text=True, timeout=120)

    def spawn(self, in_a_finalizer=False):
        """A run in flight. `in_a_finalizer`: started so that its stop lands in a finalizer
        once `self.trigger` exists (IN_A_FINALIZER)."""
        how = [self.in_a_finalizer, self.trigger] if in_a_finalizer else []
        return subprocess.Popen([sys.executable] + how + [PREPARE, "--roster", self.roster()],
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)

    def entries(self):
        runs_dir = os.path.join(self.state, "runs")
        return sorted(os.listdir(runs_dir)) if os.path.isdir(runs_dir) else []

    def runs(self):
        return [entry for entry in self.entries() if entry[:1].isdigit()]

    def record(self, run_id=None):
        with open(os.path.join(self.state, "runs", run_id or self.runs()[-1], "record.json")) as f:
            return json.load(f)

    def status(self):
        with open(os.path.join(self.state, "status.json")) as f:
            return json.load(f)

    def walk(self, run_id=None):
        """A run's walk, as {station: the station}."""
        return {act["id"]: act for act in self.record(run_id)["walk"]}

    def calls_of(self):
        """Every call of the stand-in: [tool, argument, …]."""
        if not os.path.exists(self.calls):
            return []
        with open(self.calls) as f:
            return [json.loads(line) for line in f]

    def nix_calls(self):
        """The builds of a system, as their arguments."""
        return [call[1:] for call in self.calls_of()
                if call[:2] == ["nix", "build"] and "--dry-run" not in call and "--expr" not in call]

    def asked(self, *head):
        """The stand-in's calls that begin with these words."""
        return [call for call in self.calls_of() if call[:len(head)] == list(head)]

    def pins_walks(self):
        """Each start of the pins' stand-in: what it was `handed`, what it `seen` in the
        trees, and its `pid`."""
        return [json.loads(call[1]) for call in self.calls_of() if call[0] == "pins"]

    def changed_by(self, name, commit):
        """The files a commit of a repo changes, by git's own word."""
        return self.in_mirror(name, "diff-tree", "--no-commit-id", "--name-only", "-r",
                              commit).split()

    def add_file(self, name, path, text):
        """One more file on a repo's main, beside its flake: something a pin can live in."""
        work = self.url(name)
        full = os.path.join(work, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)
        self.git("add", "-A", cwd=work)
        self.git("commit", "--quiet", "-m", "add %s" % path, cwd=work)
        self.tips[name] = self.git("rev-parse", "HEAD", cwd=work)
        return self.tips[name]

    def view(self, box, run_id=None):
        return self.record(run_id)["boxes"][box]["view"]

    def kept(self, name, folder="needs"):
        """What the link of a box's list leads to — or, with folder `inputs`, the link of a
        repo's inputs: (the file's lines, its references)."""
        link = os.path.join(self.state, "runs", self.runs()[-1], folder, name)
        with open(link) as f:
            lines = f.read().split()
        with open(os.path.realpath(link) + ".refs") as f:
            return lines, json.load(f)

    def mirror(self, name):
        return os.path.join(self.state, "repos", name + ".git")

    def in_mirror(self, name, *args):
        """git, asked of msa2's bare copy of a repo."""
        return self.git("--git-dir", self.mirror(name), *args)

    def lock_at(self, name, commit):
        """The flake.lock a commit of a repo holds, as {input: its commit}."""
        lock = json.loads(self.in_mirror(name, "show", "%s:flake.lock" % commit))
        root = lock["nodes"][lock["root"]]["inputs"]
        return {inp: lock["nodes"][node]["locked"]["rev"] for inp, node in root.items()
                if isinstance(node, str)}

    def flake_calls(self, verb):
        """The stand-in's calls of `nix flake <verb>`, as their arguments after the verb."""
        return [call[3:] for call in self.calls_of() if call[:3] == ["nix", "flake", verb]]

    def refs(self, name):
        return self.git("--git-dir", self.mirror(name), "for-each-ref",
                        "--format=%(refname) %(objectname)", "refs/prepared/").splitlines()

    def wait_for(self, what, seconds=30):
        """Until what() is true: a state the program writes, never a sleep sized by guess."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if what():
                    return
            except (OSError, ValueError, IndexError, KeyError):
                pass
            time.sleep(0.05)
        raise AssertionError("waited %d s for a state the program never wrote" % seconds)

    def old_run(self, days, outcome):
        """A run as an earlier start left it, `days` ago, with a ref in every mirror."""
        when = datetime.datetime.now(UTC) - datetime.timedelta(days=days)
        run_id = when.strftime("%Y%m%dT%H%M%SZ")
        run_dir = os.path.join(self.state, "runs", run_id)
        os.makedirs(os.path.join(run_dir, "systems"))
        with open(os.path.join(run_dir, "record.json"), "w") as f:
            json.dump({"schema": "press-prepared/v1", "id": run_id, "outcome": outcome}, f)
        for name, tip in self.tips.items():
            self.git("--git-dir", self.mirror(name), "update-ref", "refs/prepared/" + run_id, tip)
        return run_id

    def walked_run(self, days, took, outcome="prepared"):
        """A run as an earlier start left it, `days` ago, whose walk took `took` seconds at
        every station — what a later run takes a station's usual length from."""
        run_id = self.old_run(days, outcome)
        acts = [{"id": sid, "name": sid, "ph": "x", "say": sid, "st": "done", "since": 1, "took_s": took}
                for sid in ("repos", "moves", "build-a", "build-b", "build-c", "views")]
        with open(os.path.join(self.state, "runs", run_id, "record.json"), "w") as f:
            json.dump({"schema": "press-prepared/v3", "id": run_id, "outcome": outcome, "walk": acts}, f)
        return run_id


class Suite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="press-prepare-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.rig = Rig(self.tmp)

    # -- prepared ------------------------------------------------------------------------

    def test_every_repo_read_and_every_system_built_is_prepared(self):
        rig = self.rig
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual(rec["schema"], "press-prepared/v9")
        # No hand holds anything back, and the record says so, not nothing.
        self.assertEqual(rec["holds"], {"update": None, "gitlab": None})
        self.assertEqual(rec["outcome"], "prepared")
        # msa2's build lock was free: had at once, and nobody was waited for.
        self.assertEqual(rec["build_lock"], {"waited_s": 0, "held_by": None, "had": True})
        self.assertEqual(rec["why"], [])
        self.assertEqual(rec["id"], rig.runs()[-1])
        self.assertRegex(rec["started"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertRegex(rec["ended"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for name in ("one", "two"):
            repo = rec["repos"][name]
            self.assertEqual((repo["read"], repo["base"]), ("ok", rig.tips[name]))
            # Every input stands at its branch's tip already, so nothing moves — and the repo
            # still gets the run's commit: an empty one, on top of the tip that was read.
            self.assertEqual((repo["lock"], repo["moved"], repo["lock_reason"]), ("same", [], None))
            self.assertNotEqual(repo["commit"], rig.tips[name])
            self.assertEqual(rig.in_mirror(name, "rev-parse", repo["commit"] + "^"), rig.tips[name])
            self.assertEqual(rig.in_mirror(name, "rev-parse", repo["commit"] + "^{tree}"),
                             rig.in_mirror(name, "rev-parse", rig.tips[name] + "^{tree}"))
            # The commit is kept by a ref of the run's own name in the repo's mirror.
            self.assertEqual(rig.refs(name), ["refs/prepared/%s %s" % (rec["id"], repo["commit"])])
        self.assertEqual(rec["moves"], 0)
        self.assertEqual([(d["source"], d["ref"], d["state"], d["moves"]) for d in rec["decided"]],
                         [("git+https://forge.example/estate-lib", "main", "decided", False),
                          ("github:NixOS/nixpkgs", "nixos-26.05", "decided", False),
                          ("github:nix-community/disko", None, "decided", False)])
        run_dir = os.path.join(rig.state, "runs", rec["id"])
        for box in ("a", "b", "c"):
            entry = rec["boxes"][box]
            self.assertEqual(entry["state"], "built")
            self.assertTrue(entry["system"].endswith("-nixos-system-" + box))
            # The record's path is where the out-link points: the root and the word agree.
            self.assertEqual(os.path.realpath(os.path.join(run_dir, "systems", box)), entry["system"])
            self.assertTrue(os.path.getsize(os.path.join(run_dir, entry["log"])) > 0)
            self.assertIsInstance(entry["seconds"], int)
            # The box that is the store has no view, and says so.
            self.assertEqual(entry["view"]["state"], "own store")
            self.assertIn("takes nothing from itself", entry["view"]["reason"])
        self.assertEqual(os.listdir(os.path.join(run_dir, "needs")), [])
        self.assertEqual(rig.asked("nix-store"), [])
        self.assertIn("run %s: prepared" % rec["id"], p.stdout)
        # The status names this run three times — the newest, the newest that ended, the newest
        # prepared — in the record's own words, and no process: nothing is running.
        status = rig.status()
        this = {"id": rec["id"], "started": rec["started"], "ended": rec["ended"],
                "outcome": "prepared", "why": [], "moves": 0, "held": 0}
        self.assertEqual(status["schema"], "press-status/v1")
        self.assertEqual((status["newest"], status["finished"], status["prepared"]), (this, this, this))
        self.assertIsNone(status["process"])
        self.assertRegex(status["written"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual([e for e in os.listdir(rig.state) if e.endswith(".tmp")], [])
        # The run walked its stations: the repos, what moves, a box each in the roster's
        # order, the views — which no box of this roster has, each being the store itself.
        self.assertEqual([(act["id"], act["st"]) for act in rec["walk"]],
                         [("repos", "done"), ("moves", "done"), ("build-a", "done"),
                          ("build-b", "done"), ("build-c", "done"), ("views", "skip")])
        repos = rig.walk()["repos"]
        self.assertEqual((repos["k"], repos["n"], repos["did"]), (2, 2, "2 of 2"))
        moves = rig.walk()["moves"]
        self.assertEqual((moves["k"], moves["n"], moves["did"]), (3, 3, "0 moves"))
        for act in rec["walk"][:5]:
            self.assertIs(type(act["since"]), int)
            self.assertIs(type(act["took_s"]), int)
            self.assertNotIn("doing", act)
            self.assertNotIn("typical_s", act)      # no earlier run to take a usual length from
        self.assertEqual([act["id"] for act in rec["walk"] if act.get("box")],
                         ["build-a", "build-b", "build-c"])
        # The status carries that walk under this run's name, with the station it stands at.
        self.assertEqual(status["walk"], {"run": rec["id"], "point": "views", "acts": rec["walk"]})

    def test_each_box_is_one_nix_build_at_the_exact_commit_in_the_rosters_order(self):
        rig = self.rig
        rig.start()
        rec, calls = rig.record(), rig.nix_calls()
        self.assertEqual(len(calls), 3)
        for call, (box, repo) in zip(calls, (("a", "one"), ("b", "one"), ("c", "two"))):
            self.assertEqual(call[0], "build")
            # …the run's own commit, which the box's repo does not hold: out of msa2's copy.
            self.assertEqual(call[1], "git+file://%s?rev=%s#nixosConfigurations.%s.config.system.build.toplevel"
                             % (rig.mirror(repo), rec["repos"][repo]["commit"], box))
            self.assertEqual(call[call.index("--out-link") + 1],
                             os.path.join(rig.state, "runs", rec["id"], "systems", box))
            self.assertEqual(call[call.index("--cores") + 1], "16")
            self.assertIn("--no-update-lock-file", call)

    def test_a_progress_line_redrawn_with_carriage_returns_is_kept_as_its_last_state(self):
        rig = self.rig
        p = rig.start()
        with open(os.path.join(rig.state, "runs", rig.runs()[-1], "logs", "a.log"), "rb") as f:
            log = f.read()
        self.assertIn(b"Receiving objects: 100% (100/100), done.\n", log)
        self.assertNotIn(b"\r", log)
        self.assertNotIn(b"50% (50/100)", log)
        self.assertIn("[a] Receiving objects: 100% (100/100), done.\n", p.stdout)
        self.assertNotIn("\r", p.stdout)

    def test_the_locks_inputs_are_in_the_record(self):
        rec = (self.rig.start(), self.rig.record())[1]
        inputs = rec["repos"]["one"]["inputs"]
        self.assertEqual(inputs["nixpkgs"], {"rev": "c56a87d8e41ce69bd2af57eb35dcc117a9dfca33",
                                             "ref": "nixos-26.05", "source": "github:NixOS/nixpkgs"})
        self.assertEqual(inputs["estate-lib"], {"rev": "0f7b8365bad5f23510caff7b8b9986fa800d83bc",
                                                "ref": "main",
                                                "source": "git+https://forge.example/estate-lib"})
        self.assertEqual(inputs["disko"]["ref"], None)
        # An input that follows another's is read where it leads.
        self.assertEqual(inputs["also"], inputs["nixpkgs"])
        self.assertNotIn("inputs_unread", rec["repos"]["one"])

    def test_a_lock_that_cannot_be_read_is_named_its_box_skipped_and_the_others_built(self):
        # A lock is what a run decides: one it cannot read gets no commit, and nothing is
        # built from a repo with none. The repos whose locks were read are done all the same.
        rig = self.rig
        rig.tips["three"] = rig.remote("three", lock="not json")
        roster = rig.default()
        roster["repos"]["three"] = dict(roster["repos"]["one"], url=rig.url("three"))
        roster["boxes"].append({"name": "d", "repo": "three", "own_store": True, "prebuilt": False,
                                "attr": "nixosConfigurations.d.config.system.build.toplevel",
                                "lane": [sys.executable, rig.lane, rig.lanes, "d"],
                                "reboot": None, "away": None, "wall": False, "watch": False})
        p = rig.start(rig.roster(repos=roster["repos"], boxes=roster["boxes"]))
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"))
        three = rec["repos"]["three"]
        self.assertIsNone(three["inputs"])
        self.assertIn("JSONDecodeError", three["inputs_unread"])
        self.assertEqual((three["lock"], three["commit"]), ("unread", None))
        self.assertIn("JSONDecodeError", three["lock_reason"])
        self.assertEqual(len(rec["why"]), 1)
        self.assertRegex(rec["why"][0], r"^three: its lock was not read — JSONDecodeError")
        self.assertEqual(rec["boxes"]["d"]["state"], "skipped")
        self.assertIn("its repo, three, has no commit of this run's", rec["boxes"]["d"]["reason"])
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["built"] * 3)
        self.assertEqual((rig.walk()["moves"]["st"], rig.walk()["moves"]["failed"]),
                         ("bad", "1 of 3 locks not written: three"))
        self.assertEqual(rig.walk()["build-d"]["st"], "skip")
        # The ref still keeps the tip that was read: nothing of this run's sits on it.
        self.assertEqual(rig.refs("three"), ["refs/prepared/%s %s" % (rec["id"], rig.tips["three"])])

    def test_a_second_run_reads_the_new_tip_and_the_first_runs_commit_is_still_kept(self):
        rig = self.rig
        rig.start()
        first = rig.record()
        new_tip = rig.commit("one", "second")
        time.sleep(1.1)  # a run is named by its second
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        second = rig.record()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["repos"]["one"]["base"], new_tip)
        self.assertEqual(second["repos"]["two"]["base"], rig.tips["two"])
        # Each run's own commit is kept by its ref, the first run's although main moved on.
        self.assertEqual(rig.refs("one"),
                         ["refs/prepared/%s %s" % (first["id"], first["repos"]["one"]["commit"]),
                          "refs/prepared/%s %s" % (second["id"], second["repos"]["one"]["commit"])])
        self.assertEqual(rig.in_mirror("one", "rev-parse", second["repos"]["one"]["commit"] + "^"),
                         new_tip)
        self.assertNotEqual(first["boxes"]["a"]["system"], second["boxes"]["a"]["system"])
        # Repo two's main did not move and nothing else did: the second run's commit there IS
        # the first run's — nothing of a run or an hour is in a commit — and so is its system.
        self.assertEqual(first["repos"]["two"]["commit"], second["repos"]["two"]["commit"])
        self.assertEqual(first["boxes"]["c"]["system"], second["boxes"]["c"]["system"])

    # -- not prepared --------------------------------------------------------------------

    def test_a_box_that_will_not_build_is_named_and_the_others_are_built(self):
        rig = self.rig
        rig.plan(fail=["b"])
        p = rig.start()
        rec = rig.record()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rec["outcome"], "not prepared")
        # The derivation that broke, with nix's reason, and then what it cost: the system.
        self.assertEqual(rec["why"], [
            "b: will not build — error: Cannot build '/nix/store/aaaa-b-units.drv'. Reason: "
            "builder failed with exit code 1. — error: Cannot build "
            "'/nix/store/bbbb-nixos-system-b.drv'. Reason: 1 dependency failed."])
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["built", "failed", "built"])
        self.assertIsNone(rec["boxes"]["b"]["system"])
        self.assertEqual(len(rig.nix_calls()), 3)
        self.assertIn("not prepared — b: will not build", p.stdout)
        with open(os.path.join(rig.state, "runs", rec["id"], "logs", "b.log")) as f:
            self.assertIn("> boom", f.read())

    def test_a_system_that_does_not_evaluate_is_named_with_the_one_line_under_its_trace(self):
        rig = self.rig
        rig.plan(no_attr=["c"])
        rig.start()
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["why"], [
            "c: will not build — error: flake 'git+file://%s?rev=%s' does not provide attribute "
            "'nixosConfigurations.c.config.system.build.toplevel'"
            % (rig.mirror("two"), rec["repos"]["two"]["commit"])])

    def test_a_build_that_ends_well_and_leaves_no_system_has_not_built(self):
        rig = self.rig
        rig.plan(no_link=["a"])
        rig.start()
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["boxes"]["a"]["state"], "failed")
        self.assertIn("ended well and left no system", rec["boxes"]["a"]["reason"])

    def test_a_repo_that_cannot_be_read_is_named_its_box_skipped_and_the_others_built(self):
        rig = self.rig
        roster = rig.default()
        roster["repos"]["two"]["url"] = os.path.join(rig.tmp, "remotes", "nowhere")
        p = rig.start(rig.roster(repos=roster["repos"]))
        rec = rig.record()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["repos"]["two"]["read"], "unread")
        self.assertIsNone(rec["repos"]["two"]["commit"])
        # fetch_retries is 1: two tries, and the reason says so.
        self.assertIn("failed 2 times", rec["repos"]["two"]["reason"])
        self.assertEqual(p.stdout.count("two: fetch failed"), 1)
        self.assertEqual(len(rec["why"]), 1)
        self.assertTrue(rec["why"][0].startswith("two: unread — "))
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["built", "built", "skipped"])
        self.assertEqual(rec["boxes"]["c"]["reason"], "its repo, two, was not read")
        self.assertEqual(len(rig.nix_calls()), 2)
        # The walk: the repos' station bad and naming the one, its box passed over.
        walk = rig.walk()
        self.assertEqual((walk["repos"]["st"], walk["repos"]["failed"], walk["repos"]["k"], walk["repos"]["n"]),
                         ("bad", "1 of 2 unread: two", 2, 2))
        self.assertEqual([walk["build-" + box]["st"] for box in "abc"], ["done", "done", "skip"])
        self.assertEqual(rig.status()["walk"]["point"], "repos")

    # -- each box's own view -------------------------------------------------------------
    # The store the stand-in plays, for a box X: the box would build unit-X, stub-X and its
    # system, and fetch glibc, pkg-X and go from the cache, vendor-X and image-X at an origin.
    # The store holds glibc, pkg-X and image-X in a form a box accepts, unit-X and the system
    # as its own builds, and lacks go, vendor-X and stub-X.

    def test_a_box_that_takes_from_the_store_gets_its_view_fetched_and_kept(self):
        rig = self.rig
        p = rig.start(rig.roster(boxes=rig.taking("a", "b")))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("prepared", []))
        a, b, c = (rec["boxes"][box]["view"] for box in "abc")
        self.assertEqual(
            {key: a[key] for key in ("state", "reason", "would_build", "would_fetch", "from_msa2",
                                     "from_internet", "fetched_now", "left", "left_named",
                                     "kept", "kept_paths", "nix_said", "log")},
            {"state": "read", "reason": None, "would_build": 3, "would_fetch": 5, "from_msa2": 3,
             "from_internet": 2, "fetched_now": 2, "left": 0, "left_named": [], "kept": "needs/a",
             "kept_paths": 5, "nix_said": {"download": "1.5 MiB", "unpacked": "4.0 MiB"},
             "log": "logs/a.view.log"})
        self.assertIsInstance(a["seconds"], int)
        # go came with a's fetch: b finds it in the store.
        self.assertEqual((b["state"], b["from_msa2"], b["from_internet"], b["fetched_now"]),
                         ("read", 4, 1, 1))
        self.assertEqual((c["state"], c["log"], c["would_build"]), ("own store", None, None))
        self.assertFalse(any("nixos-system-c" in " ".join(call) for call in rig.calls_of()[3:]))
        # The one link keeps the list: its file is the list, and its references are the list.
        wanted = sorted(sp(name) for name in ("glibc", "pkg-a", "go", "vendor-a", "image-a"))
        self.assertEqual(rig.kept("a"), (wanted, wanted))
        run_dir = os.path.join(rig.state, "runs", rec["id"])
        self.assertEqual(sorted(os.listdir(os.path.join(run_dir, "needs"))), ["a", "b"])
        self.assertFalse(os.path.exists(os.path.join(rig.state, "view-store")))
        with open(os.path.join(run_dir, "logs", "a.view.log")) as f:
            log = f.read()
        self.assertIn("$ nix build --dry-run --store", log)
        self.assertIn("these 3 paths will be fetched (1.5 MiB download, 4.0 MiB unpacked):", log)
        self.assertIn("copying path '%s' from 'https://cache.example'..." % sp("go"), log)
        # A list the program reads back is not copied into the log: the question and the exit.
        self.assertIn("$ nix-store --check-validity --print-invalid … 3 paths\n= exit 0\n", log)
        self.assertNotIn("checking '", log)
        self.assertIn("a: would build 3 and fetch 5 — 3 from msa2, 2 from the internet; "
                      "fetched 2 now, 0 left; 5 kept by needs/a", p.stdout)
        # The walk's last station counted the two boxes that take from the store, not the third.
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["k"], views["n"], views["did"]), ("done", 2, 2, "2 of 2"))
        self.assertIs(type(views["took_s"]), int)
        self.assertNotIn("doing", views)

    def test_a_view_is_asked_of_the_one_cache_under_its_key_alone_in_an_empty_store(self):
        rig = self.rig
        rig.start(rig.roster(boxes=rig.taking("a")))
        scratch = os.path.join(rig.state, "view-store")
        (copy,) = rig.asked("nix", "copy")
        self.assertEqual(copy[2:-1], ["--derivation", "--no-check-sigs", "--to", scratch])
        (dry,) = rig.asked("nix", "build", "--dry-run")
        self.assertEqual(dry[3:5], ["--store", scratch])
        self.assertEqual(dry[-1], sp("nixos-system-a.drv") + "^*")
        options = dict(zip(dry[6:-1:3], dry[7:-1:3]))
        self.assertEqual(dry[5:-1:3], ["--option"] * len(options))
        self.assertEqual(options, {
            "substituters": UPSTREAM["url"], "extra-substituters": "",
            "trusted-public-keys": UPSTREAM["public_key"], "extra-trusted-public-keys": "",
            "require-sigs": "true", "fallback": "false"})
        for verify in rig.asked("nix", "store", "verify"):
            self.assertEqual(verify[3:6], ["--no-contents", "--sigs-needed", "1"])
            self.assertEqual(verify[verify.index("trusted-public-keys") + 1], UPSTREAM["public_key"])
            self.assertEqual(verify[verify.index("secret-key-files") + 1], "")
            self.assertEqual(verify[-1], "--stdin")
        # Fetched: the cache's path as a path, the origin's by its derivation, asked first what
        # it would build — and never what a box builds itself, held here or not.
        realised = [[arg for arg in call[2:] if not arg.startswith("--")]
                    for call in rig.asked("nix-store", "--realise") if "--dry-run" not in call]
        self.assertEqual(realised, [[sp("go")], [sp("vendor-a.drv")]])
        self.assertEqual(rig.asked("nix-store", "--realise", "--dry-run"),
                         [["nix-store", "--realise", "--dry-run", sp("vendor-a.drv")]])

    def test_a_fetch_whose_hash_sits_in_structured_attributes_is_still_a_fetch(self):
        rig = self.rig
        rig.plan(structured=["vendor-a.drv"])
        rig.start(rig.roster(boxes=rig.taking("a")))
        view = rig.view("a")
        self.assertEqual((view["state"], view["would_build"], view["would_fetch"], view["fetched_now"]),
                         ("read", 3, 5, 2))
        self.assertEqual(rig.asked("nix-store", "--query", "--binding", "__json")[0][-1],
                         sp("vendor-a.drv"))

    def test_a_retry_nix_recovered_from_is_still_a_read(self):
        rig = self.rig
        rig.plan(view_fail={"a": "retried"})
        rig.start(rig.roster(boxes=rig.taking("a")))
        self.assertEqual((rig.record()["outcome"], rig.view("a")["state"]), ("prepared", "read"))

    def test_a_view_that_could_not_be_taken_is_unread_by_name_and_never_a_number(self):
        rig = self.rig
        modes = {"a": "plan", "b": "unasked", "d": "nofetch", "e": "count", "f": "nosystem",
                 "g": "copy", "h": "deriver"}
        rig.plan(view_fail=modes)
        p = rig.start(rig.roster(boxes=rig.taking("a", "b", "c", more=tuple("defgh"))))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        said = {
            "a": "nix could not say what it would build and fetch — error: unable to download "
                 "'https://cache.example/x.narinfo': HTTP error 500",
            "b": "nix said something beside its two lists — warning: unable to download "
                 "'https://cache.example/nix-cache-info': Could not connect to server (7) Failed to "
                 "connect to cache.example: Could not connect to server",
            "d": "nix would fetch nothing from https://cache.example, and from an empty store every "
                 "system fetches — that cache was not asked",
            "e": "nix announced 6 to build and listed 5",
            "f": "nix would not build the system itself, from an empty store",
            "g": "its derivations were not copied into the empty store — error: path '%s' is not valid"
                 % sp("nixos-system-g.drv"),
            "h": "this store does not know the derivation of its system — unknown-deriver",
        }
        for box, reason in said.items():
            view = rec["boxes"][box]["view"]
            self.assertEqual((view["state"], view["reason"]), ("unread", reason), box)
            self.assertEqual((view["would_build"], view["would_fetch"], view["from_msa2"], view["kept"]),
                             (None, None, None, None), box)
            self.assertEqual(rec["boxes"][box]["state"], "built")
        # The box beside them is read, and every system was built.
        self.assertEqual(rec["boxes"]["c"]["view"]["state"], "read")
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["why"], ["%s: its view is unread — %s" % (box, said[box]) for box in "abdefgh"])
        self.assertIn("a: its view is unread — nix could not say", p.stdout)
        self.assertFalse(os.path.exists(os.path.join(rig.state, "view-store")))
        # The walk's station for the views is bad and counts them: every box was still asked.
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["failed"], views["k"], views["n"]),
                         ("bad", "7 of 8 not whole", 8, 8))
        self.assertEqual(rig.status()["walk"]["point"], "views")

    def test_what_msa2_cannot_fetch_is_short_named_and_the_rest_is_kept(self):
        rig = self.rig
        rig.plan(unfetchable=["go", "vendor-b"])
        p = rig.start(rig.roster(boxes=rig.taking("a", "b")))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        a, b = rec["boxes"]["a"]["view"], rec["boxes"]["b"]["view"]
        self.assertEqual((a["state"], a["from_internet"], a["fetched_now"], a["left"], a["kept_paths"]),
                         ("short", 2, 1, 1, 4))
        self.assertEqual(a["left_named"], [{"path": sp("go"), "why": "msa2 could not fetch it"}])
        self.assertEqual(a["reason"], "msa2 could not fetch 1 of what it would take: go")
        self.assertEqual((b["state"], b["fetched_now"], b["left"]), ("short", 0, 2))
        self.assertEqual(b["reason"], "msa2 could not fetch 2 of what it would take: go, vendor-b")
        # What is held is kept all the same: the list without what could not be fetched.
        wanted = sorted(sp(name) for name in ("glibc", "pkg-a", "vendor-a", "image-a"))
        self.assertEqual(rig.kept("a"), (wanted, wanted))
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["why"], [
            "a: its view is short — msa2 could not fetch 1 of what it would take: go",
            "b: its view is short — msa2 could not fetch 2 of what it would take: go, vendor-b"])
        with open(os.path.join(rig.state, "runs", rec["id"], "logs", "a.view.log")) as f:
            self.assertIn("error: unable to download 'https://cache.example/go.nar': HTTP error 500", f.read())

    def test_a_fetch_that_would_have_msa2_build_its_own_tools_is_not_run(self):
        rig = self.rig
        rig.plan(fetch_builds={"vendor-a.drv": 2})
        rig.start(rig.roster(boxes=rig.taking("a")))
        rec = rig.record()
        view = rec["boxes"]["a"]["view"]
        self.assertEqual((view["state"], view["fetched_now"], view["left"]), ("short", 1, 1))
        self.assertEqual(view["left_named"], [
            {"path": sp("vendor-a"),
             "why": "fetching it would have msa2 build 2 derivations beside the fetch"}])
        self.assertEqual(rec["outcome"], "not prepared")
        # Asked, and then not run.
        self.assertEqual([call for call in rig.asked("nix-store", "--realise")
                          if sp("vendor-a.drv") in call],
                         [["nix-store", "--realise", "--dry-run", sp("vendor-a.drv")]])

    def test_a_path_msa2_holds_only_as_its_own_build_is_left_named_and_fails_no_run(self):
        rig = self.rig
        rig.plan(own_builds=["pkg-a"])
        rig.start(rig.roster(boxes=rig.taking("a")))
        rec = rig.record()
        view = rec["boxes"]["a"]["view"]
        self.assertEqual((rec["outcome"], rec["why"]), ("prepared", []))
        self.assertEqual((view["state"], view["from_msa2"], view["from_internet"], view["fetched_now"],
                          view["left"], view["kept_paths"]), ("read", 2, 3, 2, 1, 4))
        self.assertEqual(view["left_named"], [
            {"path": sp("pkg-a"), "why": "msa2 holds its own build of it, which a box refuses"}])
        self.assertNotIn(sp("pkg-a"), rig.kept("a")[0])

    def test_a_list_that_cannot_be_kept_is_unkept_and_the_run_is_not_prepared(self):
        rig = self.rig
        rig.plan(keep_fail=["a"], keep_lies=["b"])
        rig.start(rig.roster(boxes=rig.taking("a", "b")))
        rec = rig.record()
        a, b = rec["boxes"]["a"]["view"], rec["boxes"]["b"]["view"]
        self.assertEqual((a["state"], a["reason"], a["kept"], a["kept_paths"]),
                         ("unkept", "error: writing to file: No space left on device", None, None))
        self.assertEqual(a["would_fetch"], 5)
        # A link whose file does not have the list as its references keeps less than it says.
        self.assertEqual((b["state"], b["kept"]), ("unkept", None))
        self.assertIn("has 4 references where the list has 5 paths", b["reason"])
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual([line.split(" — ")[0] for line in rec["why"]],
                         ["a: its view is unkept", "b: its view is unkept"])
        needs = os.path.join(rig.state, "runs", rec["id"], "needs")
        self.assertFalse(any(name.endswith(".list") for name in os.listdir(needs)))

    def test_a_box_that_takes_msa2s_build_whole_has_no_view_and_counts_none(self):
        # probepi (ADR-0078): its system is built here like any other, and what it needs is
        # that very system, which harmonia serves it under msa2's key — so no view is asked for
        # it, none is kept, and the views' station counts the boxes that build their own.
        rig = self.rig
        boxes = rig.taking("a", "b")
        boxes[1]["prebuilt"] = True
        p = rig.start(rig.roster(boxes=boxes))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("prepared", []))
        self.assertEqual(rec["boxes"]["b"]["state"], "built")
        b = rec["boxes"]["b"]["view"]
        self.assertEqual((b["state"], b["log"], b["would_build"], b["kept"]), ("ready-built", None, None, None))
        self.assertIn("harmonia serves it under msa2's key", b["reason"])
        self.assertEqual(rec["boxes"]["a"]["view"]["state"], "read")
        self.assertEqual(len(rig.asked("nix", "build", "--dry-run")), 1)
        run_dir = os.path.join(rig.state, "runs", rec["id"])
        self.assertEqual(sorted(os.listdir(os.path.join(run_dir, "needs"))), ["a"])
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["did"], views["k"], views["n"]), ("done", "1 of 1", 1, 1))

    def test_a_box_whose_system_did_not_build_has_no_view_to_read(self):
        rig = self.rig
        rig.plan(fail=["a"])
        rig.start(rig.roster(boxes=rig.taking("a", "b")))
        rec = rig.record()
        self.assertEqual((rec["boxes"]["a"]["view"]["state"], rec["boxes"]["a"]["view"]["reason"]),
                         ("skipped", "its system was not built"))
        self.assertEqual(rec["boxes"]["b"]["view"]["state"], "read")
        self.assertEqual(len(rec["why"]), 1)
        self.assertTrue(rec["why"][0].startswith("a: will not build — "))
        self.assertEqual(len(rig.asked("nix", "build", "--dry-run")), 1)
        # The box is what is bad on the walk. The views' station is not: no view was broken,
        # and it says how many of the two were read.
        walk = rig.walk()
        self.assertEqual((walk["build-a"]["st"], walk["build-a"]["failed"]), ("bad", "will not build"))
        self.assertEqual((walk["views"]["st"], walk["views"]["did"], walk["views"]["k"], walk["views"]["n"]),
                         ("done", "1 of 2", 2, 2))

    def test_the_last_box_having_no_view_still_brings_the_views_station_to_its_count(self):
        # The count is the boxes asked, not the views read: with the last box's system not
        # built, nothing after it would move the count to its end.
        rig = self.rig
        rig.plan(fail=["b"])
        rig.start(rig.roster(boxes=rig.taking("a", "b")))
        views = rig.walk()["views"]
        self.assertEqual(rig.view("b")["state"], "skipped")
        self.assertEqual((views["st"], views["did"], views["k"], views["n"]), ("done", "1 of 2", 2, 2))

    def test_a_stop_while_a_view_is_read_ends_nix_and_deletes_the_scratch_store(self):
        rig = self.rig
        rig.plan(sleep_view={"b": 60})
        proc = subprocess.Popen([sys.executable, PREPARE, "--roster",
                                 rig.roster(boxes=rig.taking("a", "b"))], env=rig.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        rig.wait_for(lambda: rig.view("b")["state"] == "reading")
        rig.wait_for(lambda: len(rig.asked("nix", "build", "--dry-run")) == 2)
        # While it reads: one of the two views is done, and the station says whose it is on.
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["k"], views["n"], views["doing"]),
                         ("on", 1, 2, "reading b's"))
        began = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertLess(time.monotonic() - began, 20)
        rec = rig.record()
        self.assertEqual(proc.returncode, 1, out)
        self.assertEqual((rec["outcome"], rec["why"]), ("stopped", ["stopped by SIGTERM"]))
        self.assertEqual([rec["boxes"][box]["view"]["state"] for box in "abc"],
                         ["read", "reading", "own store"])
        self.assertFalse(os.path.exists(os.path.join(rig.state, "view-store")))
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["failed"], views["k"]), ("bad", "stopped", 1))
        self.assertNotIn("doing", views)

    # -- what each flake is evaluated from ---------------------------------------------

    def test_a_flake_a_box_evaluates_here_has_its_inputs_kept_at_main_and_at_the_commit(self):
        rig = self.rig
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS})
        p = rig.start(rig.roster(boxes=rig.taking("a")))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("prepared", []))
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        kept = one["kept_inputs"]
        self.assertEqual({key: kept[key] for key in ("state", "reason", "kept", "paths", "at")},
                         {"state": "kept", "reason": None, "kept": "inputs/one", "paths": 4,
                          "at": [one["base"], one["commit"]]})
        self.assertIsInstance(kept["seconds"], int)
        # `two`'s one box is the store: nothing of it is evaluated here, and it says why.
        self.assertEqual((two["kept_inputs"]["state"], two["kept_inputs"]["reason"]),
                         ("none", "no box of two evaluates its flake from this store: c is the store"))
        # One archive at each commit, out of msa2's copy, refusing a lock it would have to write…
        self.assertEqual(rig.flake_calls("archive"), [
            ["--json", "--no-update-lock-file", "git+file://%s?rev=%s" % (rig.mirror("one"), rev)]
            for rev in (one["base"], one["commit"])])
        # …and one link keeps both: nixpkgs at each commit, estate-lib and disko once — never the
        # flake's own source, and nothing for an input that only follows another.
        wanted = sorted(sp("source-" + rev[:12])
                        for rev in (HELD[NIXPKGS], NEW_NIXPKGS, HELD[ESTATE_LIB], HELD[DISKO]))
        self.assertEqual(rig.kept("one", folder="inputs"), (wanted, wanted))
        run_dir = os.path.join(rig.state, "runs", rec["id"])
        self.assertEqual(os.listdir(os.path.join(run_dir, "inputs")), ["one"])
        with open(os.path.join(run_dir, "logs", "inputs.log")) as f:
            log = f.read()
        self.assertIn("$ nix flake archive --json --no-update-lock-file 'git+file://%s?rev=%s'"
                      % (rig.mirror("one"), one["commit"]), log)
        # The tree the program reads back is not copied into the log: the question and the exit.
        self.assertNotIn('"inputs"', log)
        self.assertIn("one: 4 inputs at %s and %s kept by inputs/one"
                      % (one["base"][:12], one["commit"][:12]), p.stdout)
        # The views' station still counts the boxes, and its words are what they were.
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["k"], views["n"], views["did"]), ("done", 1, 1, "1 of 1"))
        self.assertNotIn("doing", views)

    def test_a_repo_whose_boxes_take_msa2s_build_whole_has_no_inputs_kept(self):
        # probepi (ADR-0078) evaluates nothing: it takes the system this run built for it.
        rig = self.rig
        boxes = rig.taking("a", "c")
        boxes[2]["prebuilt"] = True
        p = rig.start(rig.roster(boxes=boxes))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("prepared", []))
        self.assertEqual((rec["repos"]["two"]["kept_inputs"]["state"], rec["repos"]["two"]["kept_inputs"]["reason"]),
                         ("none", "no box of two evaluates its flake from this store: "
                                  "c takes its system ready-built"))
        self.assertEqual(rec["repos"]["one"]["kept_inputs"]["state"], "kept")
        self.assertEqual({call[-1].split("?")[0] for call in rig.flake_calls("archive")},
                         {"git+file://" + rig.mirror("one")})

    def test_inputs_nix_cannot_fetch_are_unkept_by_name_and_the_run_is_not_prepared(self):
        rig = self.rig
        rig.plan(archive_fail={"one": "Failed to fetch git repository 'https://forge.example/estate-lib'"})
        p = rig.start(rig.roster(boxes=rig.taking("a")))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        one = rec["repos"]["one"]
        kept = one["kept_inputs"]
        self.assertEqual((kept["state"], kept["kept"], kept["paths"], kept["at"]),
                         ("unkept", None, None, [one["base"], one["commit"]]))
        reason = ("nix flake archive at %s: error: Failed to fetch git repository "
                  "'https://forge.example/estate-lib'" % one["base"][:12])
        self.assertEqual(kept["reason"], reason)
        self.assertEqual((rec["outcome"], rec["why"]),
                         ("not prepared", ["one: its flake's inputs are unkept — " + reason]))
        # The box's own view is whole: what is bad is said apart, on the station and in the log.
        self.assertEqual(rec["boxes"]["a"]["view"]["state"], "read")
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["failed"]), ("bad", "the inputs of one not kept"))
        self.assertEqual(os.listdir(os.path.join(rig.state, "runs", rec["id"], "inputs")), [])
        with open(os.path.join(rig.state, "runs", rec["id"], "logs", "inputs.log")) as f:
            self.assertIn("error: Failed to fetch git repository", f.read())
        self.assertIn("one: its inputs are unkept — " + reason, p.stdout)

    def test_what_the_archive_says_that_is_no_tree_of_inputs_is_unkept_by_name(self):
        rig = self.rig
        rig.plan(archive_says={
            "one": "warning: not what was asked",
            "two": json.dumps({"path": sp("self"), "inputs": {"nixpkgs": {"path": "/tmp/x", "inputs": {}}}})})
        rig.start(rig.roster(boxes=rig.taking("a", "c")))
        rec = rig.record()
        one, two = (rec["repos"][name]["kept_inputs"] for name in ("one", "two"))
        self.assertEqual(one["state"], "unkept")
        self.assertRegex(one["reason"], r"^nix flake archive at [0-9a-f]{12} said what is no tree of inputs: ")
        self.assertEqual(two["state"], "unkept")
        self.assertIn("the input nixpkgs has no store path: {'path': '/tmp/x'", two["reason"])
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual([line.split(" — ")[0] for line in rec["why"]],
                         ["one: its flake's inputs are unkept", "two: its flake's inputs are unkept"])
        self.assertEqual(rig.walk()["views"]["failed"], "the inputs of one, two not kept")

    def test_inputs_whose_list_cannot_be_kept_are_unkept_and_a_broken_view_is_said_beside_them(self):
        rig = self.rig
        rig.plan(keep_fail=["one"], keep_lies=["two"], view_fail={"a": "plan"})
        rig.start(rig.roster(boxes=rig.taking("a", "c")))
        rec = rig.record()
        one, two = (rec["repos"][name]["kept_inputs"] for name in ("one", "two"))
        self.assertEqual((one["state"], one["reason"], one["kept"]),
                         ("unkept", "error: writing to file: No space left on device", None))
        self.assertEqual((two["state"], two["kept"]), ("unkept", None))
        self.assertIn("has 2 references where the list has 3 paths", two["reason"])
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual([line.split(" — ")[0] for line in rec["why"]],
                         ["a: its view is unread", "one: its flake's inputs are unkept",
                          "two: its flake's inputs are unkept"])
        self.assertEqual(rig.walk()["views"]["failed"], "1 of 2 not whole; the inputs of one, two not kept")
        inputs = os.path.join(rig.state, "runs", rec["id"], "inputs")
        self.assertFalse(any(name.endswith(".list") for name in os.listdir(inputs)))

    def test_a_stop_while_the_inputs_are_kept_ends_nix_and_the_run(self):
        rig = self.rig
        rig.plan(sleep_archive={"one": 60})
        proc = subprocess.Popen([sys.executable, PREPARE, "--roster", rig.roster(boxes=rig.taking("a"))],
                                env=rig.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        rig.wait_for(lambda: len(rig.flake_calls("archive")) == 1)
        # While it keeps them: the box's view is done, and the station says whose inputs it keeps.
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["k"], views["n"], views["doing"]),
                         ("on", 1, 1, "keeping one's inputs"))
        began = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertLess(time.monotonic() - began, 20)
        rec = rig.record()
        self.assertEqual(proc.returncode, 1, out)
        self.assertEqual((rec["outcome"], rec["why"]), ("stopped", ["stopped by SIGTERM"]))
        self.assertEqual(rec["repos"]["one"]["kept_inputs"]["state"], "pending")
        views = rig.walk()["views"]
        self.assertEqual((views["st"], views["failed"]), ("bad", "stopped"))

    def test_the_inputs_in_the_archives_tree_are_every_input_however_deep_and_never_the_flake(self):
        mod = load_program()
        tree = {"path": sp("self"), "inputs": {
            "nixpkgs": {"path": sp("nixpkgs"), "inputs": {}},
            "sops-nix": {"path": sp("sops-nix"), "inputs": {"utils": {"path": sp("utils"), "inputs": {}}}}}}
        self.assertEqual(mod.input_paths(tree), {sp("nixpkgs"), sp("sops-nix"), sp("utils")})
        self.assertEqual(mod.input_paths({"path": sp("self"), "inputs": {}}), set())
        for bad in ([], {"path": sp("self")}, {"inputs": {"x": "/nix/store/short"}},
                    {"inputs": {"x": {"inputs": {}}}}, {"inputs": {"x": {"path": sp("x")}}}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                mod.input_paths(bad)

    def test_a_scratch_store_a_dead_run_left_is_deleted_before_anything_is_read(self):
        rig = self.rig
        left = os.path.join(rig.state, "view-store", "nix", "store", "source-x")
        os.makedirs(left)
        with open(os.path.join(left, "flake.nix"), "w") as f:
            f.write("# left by a run that died\n")
        os.chmod(left, 0o555)
        p = rig.start()
        self.assertEqual((p.returncode, rig.record()["outcome"]), (0, "prepared"), p.stdout + p.stderr)
        self.assertFalse(os.path.exists(os.path.join(rig.state, "view-store")))

    def test_the_dry_runs_words_are_read_as_nix_2_34_says_them(self):
        mod = load_program()
        url = "https://cache.example"
        a, b, c = sp("a.drv"), sp("b"), sp("c")
        builds, fetches, sizes = mod.parse_plan(
            "these 2 derivations will be built:\n  %s\n  %s.drv\n"
            "these 2 paths will be fetched (2.4 GiB download, 5.7 GiB unpacked):\n  %s\n  %s\n"
            % (a, b, b, c), url)
        self.assertEqual((builds, fetches, sizes),
                         ([a, b + ".drv"], [b, c], {"download": "2.4 GiB", "unpacked": "5.7 GiB"}))
        # One of each is worded apart.
        builds, fetches, sizes = mod.parse_plan(
            "this derivation will be built:\n  %s\n"
            "this path will be fetched (0.1 MiB download, 0.3 MiB unpacked):\n  %s\n" % (a, b), url)
        self.assertEqual((builds, fetches, sizes["unpacked"]), ([a], [b], "0.3 MiB"))
        for label, text, word in (
                ("a path nix knows no way to", "don't know how to build these paths:\n  %s\n" % b,
                 "something beside its two lists — don't know how to build these paths:"),
                ("a list announced twice", "this derivation will be built:\n  %s\n" * 2 % (a, a)
                 + "this path will be fetched (1 MiB download, 1 MiB unpacked):\n  %s\n" % b,
                 "something beside its two lists — this derivation will be built:"),
                ("a path under no list", "  %s\nthis path will be fetched (1 MiB download, 1 MiB "
                 "unpacked):\n  %s\n" % (a, b), "something beside its two lists"),
                ("a list one short", "these 3 paths will be fetched (1 MiB download, 1 MiB unpacked):\n"
                 "  %s\n  %s\n" % (b, c), "announced 3 to fetch and listed 2"),
                ("nothing at all", "", "would fetch nothing from https://cache.example"),
        ):
            with self.subTest(label):
                with self.assertRaises(mod.Unreadable) as caught:
                    mod.parse_plan(text, url)
                self.assertIn(word, str(caught.exception))

    # -- refused -------------------------------------------------------------------------

    def test_a_start_while_a_run_is_in_flight_is_refused_and_writes_nothing(self):
        rig = self.rig
        os.makedirs(rig.state)
        fd = os.open(os.path.join(rig.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, b"run 20261114T064500Z, pid 4242\n")
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # In the words the wall's menu shows before a tap (feed.py): one check, two readers.
        self.assertIn("refused: part 1 is running (run 20261114T064500Z, pid 4242)", p.stdout)
        self.assertEqual(rig.runs(), [])
        self.assertEqual(rig.nix_calls(), [])
        # Nothing at all: no status, and no entry on the hub's feed either.
        self.assertEqual(sorted(os.listdir(rig.state)), ["lock", "repos", "runs"])

    def test_a_question_asked_at_the_instant_of_a_start_does_not_turn_the_run_away(self):
        # The wall's menu and the row's reporter ask the lock with a shared hold of an instant
        # (feed.py, `held`). One kept for a third of a second here: the start waits it out.
        rig = self.rig
        os.makedirs(rig.state)
        fd = os.open(os.path.join(rig.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_SH)
        threading.Timer(0.3, lambda: fcntl.flock(fd, fcntl.LOCK_UN)).start()
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("refused", p.stdout)
        self.assertEqual(rig.record()["outcome"], "prepared")

    # -- what moves: the locks ------------------------------------------------------------
    # The rig's two repos hold one lock: nixpkgs at the branch nixos-26.05, estate-lib at main
    # of its home, disko at its default branch, and `also`, which follows nixpkgs. A tip the
    # plan does not name is the commit the lock holds, so only what a test moves, moves.

    def repo_two(self, change):
        """Repo `two` with another lock: `change(lock)` edits a copy of the rig's own."""
        lock = json.loads(json.dumps(LOCK))
        change(lock)
        work = self.rig.url("two")
        with open(os.path.join(work, "flake.lock"), "w") as f:
            json.dump(lock, f)
        self.rig.tips["two"] = self.rig.commit("two", "another lock")

    def decided(self, source, ref=None, pinned=None):
        found = [d for d in self.rig.record()["decided"]
                 if (d["source"], d["ref"], d["pinned"]) == (source, ref, pinned)]
        self.assertEqual(len(found), 1, self.rig.record()["decided"])
        return found[0]

    def test_an_input_is_decided_once_and_written_into_every_lock_that_names_it(self):
        rig = self.rig
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS, ESTATE_LIB: NEW_ESTATE_LIB})
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"], rec["moves"]), ("prepared", [], 2))
        # Each input was asked ONCE, at its branch's tip, however many repos name it …
        self.assertEqual(sorted(call[-1] for call in rig.flake_calls("prefetch")),
                         ["git+https://forge.example/estate-lib?ref=main", "github:NixOS/nixpkgs/nixos-26.05",
                          "github:nix-community/disko"])
        # … and each repo's lock was written once, with every decided input at its commit.
        locks = rig.flake_calls("lock")
        self.assertEqual([os.path.basename(call[0]) for call in locks], ["one", "two"])
        for call in locks:
            self.assertEqual(call[1:], [
                "--override-input", "disko", "github:nix-community/disko/" + HELD[DISKO],
                "--override-input", "estate-lib",
                "git+https://forge.example/estate-lib?ref=main&rev=" + NEW_ESTATE_LIB,
                "--override-input", "nixpkgs", "github:NixOS/nixpkgs/" + NEW_NIXPKGS])
        nixpkgs = self.decided("github:NixOS/nixpkgs", "nixos-26.05")
        self.assertEqual((nixpkgs["state"], nixpkgs["rev"], nixpkgs["moves"]), ("decided", NEW_NIXPKGS, True))
        self.assertRegex(nixpkgs["hash"], r"^sha256-")
        self.assertEqual(nixpkgs["modified"], 1794756927)
        self.assertEqual(nixpkgs["named_by"], [
            {"repo": repo, "input": "nixpkgs", "at": "github:NixOS/nixpkgs", "from": HELD[NIXPKGS]}
            for repo in ("one", "two")])
        self.assertEqual(self.decided("github:nix-community/disko")["moves"], False)
        self.assertNotIn("specs", nixpkgs)
        moved = [{"input": "estate-lib", "ref": "main", "from": HELD[ESTATE_LIB], "to": NEW_ESTATE_LIB},
                 {"input": "nixpkgs", "ref": "nixos-26.05", "from": HELD[NIXPKGS], "to": NEW_NIXPKGS}]
        for name in ("one", "two"):
            repo = rec["repos"][name]
            self.assertEqual((repo["lock"], repo["moved"]), ("moved", moved))
            # The commit sits on the tip that was read and changes flake.lock alone …
            self.assertEqual(rig.in_mirror(name, "rev-parse", repo["commit"] + "^"), rig.tips[name])
            self.assertEqual(rig.in_mirror(name, "diff", "--name-only", rig.tips[name], repo["commit"]),
                             "flake.lock")
            # … which holds what was decided, and the input nobody moved where it was.
            self.assertEqual(rig.lock_at(name, repo["commit"]),
                             {"nixpkgs": NEW_NIXPKGS, "estate-lib": NEW_ESTATE_LIB, "disko": HELD[DISKO]})
            self.assertEqual(repo["inputs"]["nixpkgs"], {"rev": NEW_NIXPKGS, "ref": "nixos-26.05",
                                                         "source": "github:NixOS/nixpkgs"})
            self.assertEqual(repo["inputs"]["also"], repo["inputs"]["nixpkgs"])
            # Its message says what it moves, and carries the stage marker as a line of its own.
            self.assertEqual(rig.in_mirror(name, "log", "-1", "--format=%B", repo["commit"]),
                             "press: flake.lock — estate-lib, nixpkgs\n\n"
                             "estate-lib (main): 0f7b8365bad5 → a4a53a1c93d2\n"
                             "nixpkgs (nixos-26.05): c56a87d8e41c → b349185bb79c\n\n" + MARKER)
            self.assertEqual(rig.refs(name), ["refs/prepared/%s %s" % (rec["id"], repo["commit"])])
        # The systems are built from those commits, and the wall is told how many inputs move.
        self.assertEqual([call[1].split("rev=")[1].split("#")[0] for call in rig.nix_calls()],
                         [rec["repos"]["one"]["commit"]] * 2 + [rec["repos"]["two"]["commit"]])
        self.assertEqual(rig.status()["prepared"]["moves"], 2)
        self.assertEqual(self.feed_entry()["stands"]["prepared"],
                         {"run": rec["id"], "at": rec["ended"], "moves": 2, "held": 0,
                          "by_hand": None})
        self.assertNotIn("by_hand", rig.status()["prepared"])
        moves = rig.walk()["moves"]
        self.assertEqual((moves["st"], moves["k"], moves["n"], moves["did"]), ("done", 3, 3, "2 moves"))
        self.assertNotIn("doing", moves)
        # Nothing is left of the folder the locks were written in.
        self.assertFalse(os.path.exists(os.path.join(rig.state, "lock-work")))
        self.assertTrue(os.path.getsize(os.path.join(rig.state, "runs", rec["id"], "logs", "moves.log")) > 0)

    def test_the_commit_is_the_roster_committers_dated_as_its_parent_and_the_same_for_the_same_moves(self):
        rig = self.rig
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS})
        rig.start()
        first = rig.record()
        commit = first["repos"]["one"]["commit"]
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%an <%ae>|%cn <%ce>", commit),
                         "the press <press@example.org>|the press <press@example.org>")
        # Its date is the date of the commit it sits on: nothing of the run's hour is in it.
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%at %ct", commit),
                         " ".join([rig.in_mirror("one", "log", "-1", "--format=%ct", rig.tips["one"])] * 2))
        time.sleep(1.1)  # a run is named by its second
        rig.start()
        second = rig.record()
        self.assertNotEqual(first["id"], second["id"])
        # The same main and the same moves: the same commits, and the same systems.
        for name in ("one", "two"):
            self.assertEqual(first["repos"][name]["commit"], second["repos"][name]["commit"])
        for box in "abc":
            self.assertEqual(first["boxes"][box]["system"], second["boxes"][box]["system"])
        # Another move is another commit.
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS, ESTATE_LIB: NEW_ESTATE_LIB})
        time.sleep(1.1)
        rig.start()
        self.assertNotEqual(rig.record()["repos"]["one"]["commit"], commit)

    def test_a_repo_where_nothing_moved_gets_an_empty_commit_with_the_marker(self):
        # Repo two holds nixpkgs at its tip already; repo one is behind. One input moves, in
        # one repo — and both get their commit.
        rig = self.rig
        self.repo_two(lambda lock: lock["nodes"]["nixpkgs"]["locked"].update(rev=NEW_NIXPKGS))
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS})
        p = rig.start()
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["moves"]), ("prepared", 1))
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["lock"], [move["input"] for move in one["moved"]]), ("moved", ["nixpkgs"]))
        self.assertEqual((two["lock"], two["moved"]), ("same", []))
        self.assertEqual(rig.in_mirror("two", "rev-parse", two["commit"] + "^"), rig.tips["two"])
        self.assertEqual(rig.in_mirror("two", "diff", "--name-only", rig.tips["two"], two["commit"]), "")
        self.assertEqual(rig.in_mirror("two", "log", "-1", "--format=%B", two["commit"]),
                         "press: nothing moved in this repo\n\n" + MARKER)
        # The marker is a whole line in both messages: what a box looks for, as it looks.
        for name, repo in (("one", one), ("two", two)):
            lines = rig.in_mirror(name, "log", "-1", "--format=%B", repo["commit"]).splitlines()
            self.assertEqual(lines.count(MARKER), 1)
        # Both locks now hold nixpkgs at one commit.
        self.assertEqual(rig.lock_at("one", one["commit"])["nixpkgs"], rig.lock_at("two", two["commit"])["nixpkgs"])
        self.assertIn("two: nothing moved", p.stdout)
        self.assertIn("one: moves nixpkgs", p.stdout)

    def test_two_branches_of_one_source_are_two_release_lines_with_a_revision_each(self):
        rig = self.rig
        self.repo_two(lambda lock: lock["nodes"]["nixpkgs"]["original"].update(ref="nixos-26.11"))
        new_2611 = "2611" * 10
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS, "github:NixOS/nixpkgs#nixos-26.11": new_2611})
        rig.start()
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["moves"]), ("prepared", 2))
        line_05 = self.decided("github:NixOS/nixpkgs", "nixos-26.05")
        line_11 = self.decided("github:NixOS/nixpkgs", "nixos-26.11")
        self.assertEqual(([use["repo"] for use in line_05["named_by"]], line_05["rev"]), (["one"], NEW_NIXPKGS))
        self.assertEqual(([use["repo"] for use in line_11["named_by"]], line_11["rev"]), (["two"], new_2611))
        self.assertEqual(rig.lock_at("one", rec["repos"]["one"]["commit"])["nixpkgs"], NEW_NIXPKGS)
        self.assertEqual(rig.lock_at("two", rec["repos"]["two"]["commit"])["nixpkgs"], new_2611)
        self.assertIn("nixpkgs (nixos-26.11): c56a87d8e41c → 261126112611",
                      rig.in_mirror("two", "log", "-1", "--format=%B", rec["repos"]["two"]["commit"]))
        # Four inputs were decided, each once: the two lines, estate-lib and disko.
        self.assertEqual(len(rig.flake_calls("prefetch")), 4)

    def copy_in_repo_two(self):
        """Repo `two` reads estate-lib from its copy, as nixci and forgebee do."""
        def change(lock):
            for part in ("locked", "original"):
                lock["nodes"]["estate-lib"][part]["url"] = COPY[len("git+"):]
        self.repo_two(change)

    def test_an_input_read_from_a_copy_is_decided_at_its_home_and_the_copy_must_hold_it(self):
        rig = self.rig
        self.copy_in_repo_two()
        rig.plan(tips={ESTATE_LIB: NEW_ESTATE_LIB})
        p = rig.start()
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"], rec["moves"]), (0, "prepared", 1))
        # One input, named at two addresses: decided at its home, then asked of the copy at
        # exactly that commit.
        lib = self.decided("git+https://forge.example/estate-lib", "main")
        self.assertEqual([(use["repo"], use["at"]) for use in lib["named_by"]],
                         [("one", "git+https://forge.example/estate-lib"), ("two", COPY)])
        asked = [call[-1] for call in rig.flake_calls("prefetch") if "estate-lib" in call[-1]]
        self.assertEqual(asked, ["git+https://forge.example/estate-lib?ref=main",
                                 COPY + "?ref=main&rev=" + NEW_ESTATE_LIB])
        # Each lock is written at the address its flake reads the input from.
        written = {os.path.basename(call[0]): call[call.index("estate-lib") + 1]
                   for call in rig.flake_calls("lock")}
        self.assertEqual(written, {"one": "git+https://forge.example/estate-lib?ref=main&rev=" + NEW_ESTATE_LIB,
                                   "two": COPY + "?ref=main&rev=" + NEW_ESTATE_LIB})
        for name in ("one", "two"):
            self.assertEqual(rig.lock_at(name, rec["repos"][name]["commit"])["estate-lib"], NEW_ESTATE_LIB)

    def test_a_copy_that_trails_its_home_is_waited_for_and_then_the_locks_are_written(self):
        rig = self.rig
        self.copy_in_repo_two()
        rig.plan(tips={ESTATE_LIB: NEW_ESTATE_LIB}, copy_lacks={COPY: 2})
        p = rig.start()
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "prepared"), p.stdout + p.stderr)
        self.assertEqual(p.stdout.count("its copy at %s does not hold a4a53a1c93d2 yet" % COPY), 1)
        self.assertEqual(len([c for c in rig.flake_calls("prefetch") if c[-1].startswith(COPY)]), 3)
        self.assertEqual(rig.lock_at("two", rec["repos"]["two"]["commit"])["estate-lib"], NEW_ESTATE_LIB)

    def test_a_copy_that_never_holds_the_commit_leaves_the_update_undecided_and_nothing_is_written(self):
        rig = self.rig
        self.copy_in_repo_two()
        rig.plan(tips={ESTATE_LIB: NEW_ESTATE_LIB, NIXPKGS: NEW_NIXPKGS}, copy_lacks={COPY: "always"})
        p = rig.start(rig.roster(copy_wait_s=1))
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"), p.stdout + p.stderr)
        self.assertEqual(len(rec["why"]), 1)
        self.assertRegex(rec["why"][0], r"^estate-lib \(main\): unread — its copy at %s did not hold "
                                        r"a4a53a1c93d2 after \d+ s, and its home "
                                        r"git\+https://forge\.example/estate-lib does — error: Failed to fetch"
                                        % re.escape(COPY))
        self.assertIsNone(rec["moves"])
        lib = self.decided("git+https://forge.example/estate-lib", "main")
        self.assertEqual((lib["state"], lib["moves"]), ("unread", None))
        # One input undecided is the whole update undecided: no lock is written and nothing
        # is built — not even from the repo that never reads the copy, nor for the input
        # that was decided.
        self.assertEqual(self.decided("github:NixOS/nixpkgs", "nixos-26.05")["state"], "decided")
        self.assertEqual(rig.flake_calls("lock"), [])
        self.assertEqual(rig.nix_calls(), [])
        for name in ("one", "two"):
            repo = rec["repos"][name]
            self.assertEqual((repo["lock"], repo["commit"], repo["moved"]), ("undecided", None, None))
            self.assertIn("the update was not decided: estate-lib (main) unread", repo["lock_reason"])
            self.assertEqual(rig.refs(name), ["refs/prepared/%s %s" % (rec["id"], rig.tips[name])])
        self.assertEqual({rec["boxes"][box]["state"] for box in "abc"}, {"skipped"})
        self.assertIn("has no commit of this run's: the update was not decided",
                      rec["boxes"]["a"]["reason"])
        walk = rig.walk()
        self.assertEqual((walk["moves"]["st"], walk["moves"]["failed"]),
                         ("bad", "1 of 3 unread: estate-lib (main)"))
        self.assertEqual([walk["build-" + box]["st"] for box in "abc"], ["skip"] * 3)
        self.assertIsNone(rig.status()["prepared"])
        self.assertNotIn("moves", rig.status()["newest"])

    def test_a_copy_with_other_content_than_its_home_is_no_copy_and_nothing_is_written(self):
        rig = self.rig
        self.copy_in_repo_two()
        rig.plan(tips={ESTATE_LIB: NEW_ESTATE_LIB}, other_content={COPY: "tampered"})
        p = rig.start()
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"))
        self.assertRegex(rec["why"][0], r"^estate-lib \(main\): unread — its copy at %s holds a4a53a1c93d2 "
                                        r"with other content than its home .* — a copy that is not its source$"
                                        % re.escape(COPY))
        self.assertEqual(rig.flake_calls("lock"), [])
        self.assertEqual(rig.nix_calls(), [])

    def test_an_input_that_cannot_be_read_is_named_in_nixs_words_and_nothing_is_written(self):
        rig = self.rig
        rig.plan(tips={ESTATE_LIB: NEW_ESTATE_LIB}, unreadable=[NIXPKGS])
        p = rig.start()
        rec = rig.record()
        # Nothing is broken on the box: the unit ends clean, and the row says the rest.
        self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"))
        self.assertEqual(rec["why"], ["nixpkgs (nixos-26.05): unread — error: Failed to fetch git "
                                      "repository 'github:NixOS/nixpkgs'"])
        self.assertEqual(self.decided("github:NixOS/nixpkgs", "nixos-26.05")["rev"], None)
        # The other inputs were still asked — the record says where each stands — and no
        # lock was written, the one that moves included.
        self.assertEqual(self.decided("git+https://forge.example/estate-lib", "main")["rev"], NEW_ESTATE_LIB)
        self.assertEqual(rig.flake_calls("lock"), [])
        self.assertEqual(rig.nix_calls(), [])
        self.assertEqual(rig.status()["newest"]["why"], rec["why"])

    def test_what_nix_says_of_a_tip_is_taken_only_as_a_commit_and_a_content_hash(self):
        rig = self.rig
        rig.plan(says_nothing=[DISKO])
        rig.start()
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["why"], ["disko: unread — nix flake prefetch ended well and named no "
                                      "commit this program can read"])
        rig.plan(tips={DISKO: "not-a-commit"})
        time.sleep(1.1)
        rig.start()
        self.assertRegex(rig.record()["why"][0], r"^disko: unread — nix flake prefetch named no commit "
                                                 r"and content hash: ")

    def test_a_source_this_program_cannot_write_an_address_for_is_undecided_by_name(self):
        cases = [
            ("a kind it does not move",
             lambda lock: lock["nodes"]["disko"].update(
                 original={"type": "tarball", "url": "https://example.org/disko.tar.gz"},
                 locked={"type": "tarball", "url": "https://example.org/disko.tar.gz", "narHash": "sha256-x"}),
             r"^disko: unread — a source of the kind 'tarball' is not one this program moves$"),
            ("something an address would have to carry",
             lambda lock: lock["nodes"]["estate-lib"]["original"].update(submodules=True),
             r"^estate-lib \(main\): unread — its lock says submodules of it, which this program does "
             r"not write into an address$"),
            ("a branch an address would read as two",
             lambda lock: lock["nodes"]["nixpkgs"]["original"].update(ref="release/26.05"),
             r"^nixpkgs \(release/26.05\): unread — 'release/26.05' is no name this program writes into "
             r"an address$"),
        ]
        for label, change, why in cases:
            with self.subTest(label):
                tmp = tempfile.mkdtemp(prefix="press-prepare-")
                self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
                self.rig = rig = Rig(tmp)
                self.repo_two(change)
                p = rig.start()
                rec = rig.record()
                self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"), label)
                self.assertEqual(len(rec["why"]), 1, rec["why"])
                self.assertRegex(rec["why"][0], why)
                self.assertEqual(rig.flake_calls("lock"), [])
                self.assertEqual(rig.nix_calls(), [])

    def test_an_input_its_flake_pins_to_one_commit_is_not_asked_and_not_moved(self):
        rig = self.rig
        pin = "1dd30c29c88d" + "0" * 28
        self.repo_two(lambda lock: (lock["nodes"]["disko"]["original"].update(rev=pin),
                                    lock["nodes"]["disko"]["locked"].update(rev=pin)))
        rig.plan(tips={DISKO: NEW_NIXPKGS, NIXPKGS: NEW_NIXPKGS})
        p = rig.start()
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"], rec["moves"]), (0, "prepared", 2))
        pinned = self.decided("github:nix-community/disko", pinned=pin)
        self.assertEqual((pinned["state"], pinned["rev"], pinned["moves"]), ("pinned", pin, False))
        self.assertEqual([use["repo"] for use in pinned["named_by"]], ["two"])
        self.assertIn("disko: pinned at 1dd30c29c88d", p.stdout)
        # Repo one asks for the branch and moves with it; repo two's pin is not handed to Nix.
        written = {os.path.basename(call[0]): call[1:] for call in rig.flake_calls("lock")}
        self.assertIn("disko", written["one"])
        self.assertNotIn("disko", written["two"])
        self.assertEqual(rig.lock_at("two", rec["repos"]["two"]["commit"])["disko"], pin)
        self.assertEqual(rig.lock_at("one", rec["repos"]["one"]["commit"])["disko"], NEW_NIXPKGS)

    def test_a_lock_nix_would_not_write_is_named_its_boxes_skipped_and_the_other_repo_built(self):
        rig = self.rig
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, lock_fail={"one": "cannot write lock file of flake"})
        p = rig.start()
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"))
        self.assertEqual(rec["why"], ["one: its lock was not written — error: cannot write lock file of flake"])
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["lock"], one["commit"]), ("unwritten", None))
        self.assertEqual(rig.refs("one"), ["refs/prepared/%s %s" % (rec["id"], rig.tips["one"])])
        self.assertEqual((two["lock"], rig.lock_at("two", two["commit"])["nixpkgs"]), ("moved", NEW_NIXPKGS))
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["skipped", "skipped", "built"])
        self.assertEqual((rig.walk()["moves"]["st"], rig.walk()["moves"]["failed"]),
                         ("bad", "1 of 2 locks not written: one"))
        # The update was decided, and says how much it moves; it is not a prepared one.
        self.assertEqual(rec["moves"], 1)
        self.assertIsNone(rig.status()["prepared"])

    def test_a_lock_is_read_back_and_one_that_does_not_hold_what_was_decided_is_not_committed(self):
        cases = [
            ("another commit than the one decided", dict(lock_lies=["nixpkgs"]),
             r"^one: its lock was not written — the lock holds nixpkgs at ffffffffffff where b349185bb79c "
             r"was decided$"),
            ("another branch asked for than before", dict(lock_forgets_branch=["nixpkgs"]),
             r"^one: its lock was not written — the lock no longer asks for (also|nixpkgs) as the flake does$"),
            ("an input nobody decided", dict(lock_adds=["one", "two"], tips={}),
             r"^one: its lock was not written — Nix changed the lock although none of its inputs moved"),
        ]
        for label, plan, why in cases:
            with self.subTest(label):
                tmp = tempfile.mkdtemp(prefix="press-prepare-")
                self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
                self.rig = rig = Rig(tmp)
                rig.plan(**dict({"tips": {NIXPKGS: NEW_NIXPKGS}}, **plan))
                p = rig.start()
                rec = rig.record()
                self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"), label)
                self.assertRegex(rec["why"][0], why)
                self.assertIsNone(rec["repos"]["one"]["commit"])
                self.assertEqual(rig.refs("one"), ["refs/prepared/%s %s" % (rec["id"], rig.tips["one"])])
                self.assertNotIn("a", [call[1].split("#")[1].split(".")[1] for call in rig.nix_calls()])

    def test_a_stop_while_an_input_is_decided_ends_nix_and_leaves_no_folder(self):
        rig = self.rig
        rig.plan(sleep_prefetch={NIXPKGS: 60})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.walk()["moves"].get("doing") == "deciding"
                     and len(rig.flake_calls("prefetch")) == 2)
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, out)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("stopped", ["stopped by SIGTERM"]))
        self.assertEqual((rig.walk()["moves"]["st"], rig.walk()["moves"]["failed"]), ("bad", "stopped"))
        self.assertFalse(os.path.exists(os.path.join(rig.state, "lock-work")))
        self.assertEqual(rig.nix_calls(), [])

    def test_a_folder_a_dead_run_left_is_made_anew_before_a_lock_is_written_in_it(self):
        rig = self.rig
        left = os.path.join(rig.state, "lock-work", "one")
        os.makedirs(left)
        with open(os.path.join(left, "flake.lock"), "w") as f:
            f.write("what a run that died had written")
        with open(os.path.join(left, "index"), "w") as f:
            f.write("its index")
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS})
        p = rig.start()
        # The stand-in refuses a folder that holds anything but the two files.
        self.assertEqual((p.returncode, rig.record()["outcome"]), (0, "prepared"), p.stdout + p.stderr)
        self.assertEqual(rig.lock_at("one", rig.record()["repos"]["one"]["commit"])["nixpkgs"], NEW_NIXPKGS)

    # -- what moves: the pins -------------------------------------------------------------
    #
    # The pins' program is a stand-in here (FAKE_PINS): what it is handed, what a run makes
    # of what it leaves, and every way it can fail to leave anything. What the real program
    # does with the old press's rules is its own suite's, test_pins.py.

    SIDECAR = {"key": "sidecar", "kind": "sidecar", "repo": "one", "name": "sidecar",
               "outcome": "moved", "from": "0.82.0", "to": "0.83.0", "reason": None, "notes": [],
               "files": ["pins/sidecar.nix"], "follows": None, "line": "sidecar 0.82.0 → 0.83.0"}
    FOLLOWER = dict(SIDECAR, key="same:two:pins/sidecar.nix", kind="same", repo="two",
                    follows="sidecar")
    GITLAB = {"key": "gitlab", "kind": "gitlab", "repo": "one", "name": "gitlab", "outcome": "held",
              "from": "19.5.3", "to": None, "reason": "the forge's GitLab pin is not read",
              "notes": [], "files": ["app/gitlab/image.nix"], "follows": None, "line": None}
    SAID = {"suffix": "; sidecar 0.82.0 → 0.83.0", "suffix_compact": "; sidecar 0.82.0 → 0.83.0",
            "lines": ["sidecar 0.82.0 → 0.83.0"]}

    def pinned_repos(self):
        """Both repos with a file a pin lives in, as their main has it."""
        for name in ("one", "two"):
            self.rig.add_file(name, "pins/sidecar.nix", 'finalImageTag = "0.82.0";\n')

    def test_the_walk_is_handed_each_repos_files_with_the_lock_just_written(self):
        rig = self.rig
        self.pinned_repos()
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS})
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        walks = rig.pins_walks()
        self.assertEqual(len(walks), 1)  # one walk over every repo, not one per repo
        handed, seen = walks[0]["handed"], walks[0]["seen"]
        self.assertEqual((handed["schema"], handed["dry"]), ("press-pins-plan/v3", False))
        # No hand holds GitLab, and the walk is told so.
        self.assertEqual(handed["holds"], {"gitlab": None})
        # No update was prepared before this run: there is nothing to remember, said as such.
        self.assertIsNone(handed["known"])
        self.assertEqual(handed["same"], rig.default()["pins"]["same"])
        self.assertEqual(sorted(handed["trees"]), ["one", "two"])
        for name in ("one", "two"):
            # The repo's files as its main has them, and nothing else in the folder …
            self.assertEqual(seen[name]["files"], ["flake.lock", "flake.nix", "pins/sidecar.nix"])
            # … with the lock the run just wrote, and the lock main had beside it.
            self.assertEqual(json.loads(seen[name]["lock"])["nodes"]["nixpkgs"]["locked"]["rev"],
                             NEW_NIXPKGS)
            self.assertEqual(json.loads(seen[name]["before"])["nodes"]["nixpkgs"]["locked"]["rev"],
                             HELD[NIXPKGS])
        # Nothing is left of the folder the trees were laid out in, and what it said is kept.
        self.assertFalse(os.path.exists(os.path.join(rig.state, "pin-work")))
        self.assertFalse(os.path.exists(os.path.join(rig.state, "known-work")))
        with open(os.path.join(rig.state, "runs", rig.runs()[-1], "logs", "pins.log")) as f:
            log = f.read()
        self.assertIn("[press-pins] walking one, two by the rules", log)
        self.assertIn("= exit 0", log)
        self.assertIn("[pins] [press-pins] walking one, two by the rules", p.stdout)

    def test_a_pin_that_moves_is_in_its_repos_commit_and_counted_with_the_inputs(self):
        rig = self.rig
        self.pinned_repos()
        moved = 'finalImageTag = "0.83.0";\n'
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS},
                 pins={"write": {"one": {"pins/sidecar.nix": moved}, "two": {"pins/sidecar.nix": moved}},
                       "say": {"one": self.SAID, "two": self.SAID},
                       "subjects": [self.SIDECAR, self.FOLLOWER, self.GITLAB]})
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        # A held subject leaves the run prepared (Daniel, 2026-11-16).
        self.assertEqual((rec["outcome"], rec["why"]), ("prepared", []))
        # One count: the input and the pin, the pin once though two repos carry it.
        self.assertEqual((rec["moves"], rec["counts"]), (2, {"inputs": 1, "pins": 1, "held": 1}))
        pins = rec["pins"]
        self.assertEqual((pins["state"], pins["reason"], pins["moved"], pins["held"], pins["current"]),
                         ("decided", None, 1, 1, 0))
        self.assertEqual([row["key"] for row in pins["subjects"]],
                         ["sidecar", "same:two:pins/sidecar.nix", "gitlab"])
        self.assertEqual(pins["subjects"][2]["reason"], "the forge's GitLab pin is not read")
        self.assertEqual(pins["asked"], {"api.github.com": 20})
        for name in ("one", "two"):
            repo = rec["repos"][name]
            # The commit changes the lock and the pin's file, and nothing else …
            self.assertEqual(rig.changed_by(name, repo["commit"]), ["flake.lock", "pins/sidecar.nix"])
            self.assertEqual(repo["changed"], ["flake.lock", "pins/sidecar.nix"])
            self.assertEqual(repo["pins"], {"paths": ["pins/sidecar.nix"],
                                            "lines": ["sidecar 0.82.0 → 0.83.0"]})
            self.assertEqual(rig.in_mirror(name, "show", repo["commit"] + ":pins/sidecar.nix"),
                             moved.strip())
            self.assertEqual(rig.lock_at(name, repo["commit"])["nixpkgs"], NEW_NIXPKGS)
            self.assertEqual(rig.in_mirror(name, "rev-parse", repo["commit"] + "^"), rig.tips[name])
            # … and its message says both, the pins in the walk's own words.
            self.assertEqual(rig.in_mirror(name, "log", "-1", "--format=%B", repo["commit"]),
                             "press: flake.lock — nixpkgs; sidecar 0.82.0 → 0.83.0\n\n"
                             "nixpkgs (nixos-26.05): c56a87d8e41c → b349185bb79c\n"
                             "sidecar 0.82.0 → 0.83.0\n\n" + MARKER)
        # The systems are built from those commits, and the wall is told both counts.
        self.assertEqual([call[1].split("rev=")[1].split("#")[0] for call in rig.nix_calls()],
                         [rec["repos"]["one"]["commit"]] * 2 + [rec["repos"]["two"]["commit"]])
        self.assertEqual((rig.status()["prepared"]["moves"], rig.status()["prepared"]["held"]), (2, 1))
        self.assertEqual(self.feed_entry()["stands"]["prepared"],
                         {"run": rec["id"], "at": rec["ended"], "moves": 2, "held": 1,
                          "by_hand": None})
        moves = rig.walk()["moves"]
        self.assertEqual((moves["st"], moves["did"]), ("done", "2 moves, 1 held"))
        self.assertNotIn("doing", moves)
        self.assertIn("the pins: 1 move, 1 held, 0 current", p.stdout)

    def test_a_pin_that_moves_alone_names_itself_in_the_subject_and_the_same_moves_are_the_same_commit(self):
        rig = self.rig
        self.pinned_repos()
        plan = {"write": {"one": {"pins/sidecar.nix": 'finalImageTag = "0.83.0";\n'}},
                "say": {"one": self.SAID}, "subjects": [self.SIDECAR]}
        rig.plan(pins=plan)
        rig.start()
        first = rig.record()
        one, two = first["repos"]["one"], first["repos"]["two"]
        self.assertEqual((first["outcome"], first["moves"], one["lock"]), ("prepared", 1, "same"))
        self.assertEqual(rig.changed_by("one", one["commit"]), ["pins/sidecar.nix"])
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%B", one["commit"]),
                         "press: sidecar 0.82.0 → 0.83.0\n\nsidecar 0.82.0 → 0.83.0\n\n" + MARKER)
        # The repo the walk changed nothing in gets its empty commit, as before.
        self.assertEqual(rig.changed_by("two", two["commit"]), [])
        self.assertEqual(rig.in_mirror("two", "log", "-1", "--format=%B", two["commit"]),
                         "press: nothing moved in this repo\n\n" + MARKER)
        self.assertEqual(rig.walk()["moves"]["did"], "1 move")
        # The same main and the same moves: the same commits, on another morning.
        time.sleep(1.1)
        rig.start()
        second = rig.record()
        self.assertNotEqual(first["id"], second["id"])
        for name in ("one", "two"):
            self.assertEqual(first["repos"][name]["commit"], second["repos"][name]["commit"])
        # A file the walk named and left as it was is no change: the walk may name more than
        # it moved, and never less.
        rig.plan(pins={"write": {"one": {"pins/sidecar.nix": 'finalImageTag = "0.82.0";\n'}}})
        time.sleep(1.1)
        rig.start()
        third = rig.record()["repos"]["one"]
        self.assertEqual((rig.record()["outcome"], third["changed"], third["pins"]["paths"]),
                         ("prepared", [], ["pins/sidecar.nix"]))

    # -- what a run remembers ---------------------------------------------------------------

    MOVED = 'finalImageTag = "0.83.0";\n'
    IMAGES = [{"image": "netbirdio/netbird", "digest": "sha256:" + "f" * 64, "arch": "amd64",
               "name": "netbird", "tag": "0.83.0-ffffffffffff", "hash": "sha256-" + "S" * 43 + "=",
               "how": "known", "run": "20261117T064500Z", "why": None}]

    def moving(self, **more):
        return dict({"write": {"one": {"pins/sidecar.nix": self.MOVED}}, "say": {"one": self.SAID},
                     "subjects": [self.SIDECAR]}, **more)

    def test_a_run_hands_the_walk_what_the_newest_prepared_update_holds(self):
        rig = self.rig
        self.pinned_repos()
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, pins=self.moving())
        rig.start()
        first = rig.record()
        self.assertEqual(first["outcome"], "prepared")
        self.assertIsNone(rig.pins_walks()[0]["handed"]["known"])
        self.assertEqual(first["pins"]["memory"]["run"], None)

        # The next run: the same main, the same moves. It hands the walk each repo's files as
        # the first run's COMMIT has them — the pin moved, the lock moved — in folders of
        # their own, beside the trees of main it is to walk.
        time.sleep(1.1)
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, pins=self.moving(images=self.IMAGES))
        p = rig.start()
        second = rig.record()
        self.assertEqual((second["outcome"], second["id"] != first["id"]), ("prepared", True))
        walked = rig.pins_walks()[1]
        known = walked["handed"]["known"]
        self.assertEqual((known["run"], sorted(known["trees"]), known["lacking"]),
                         (first["id"], ["one", "two"], {}))
        for name, tree in known["trees"].items():
            self.assertEqual(tree, os.path.join(rig.state, "known-work", name))
            self.assertNotEqual(tree, walked["handed"]["trees"][name]["tree"])
        self.assertEqual(sorted(walked["remembered"]["one"]), ["flake.lock", "flake.nix", "pins/sidecar.nix"])
        self.assertEqual(walked["remembered"]["one"]["pins/sidecar.nix"], self.MOVED)
        self.assertEqual(walked["remembered"]["two"]["pins/sidecar.nix"], 'finalImageTag = "0.82.0";\n')
        self.assertEqual(json.loads(walked["remembered"]["one"]["flake.lock"])["nodes"]["nixpkgs"]["locked"]["rev"],
                         NEW_NIXPKGS)
        # What it walks is still main: the pin where main has it.
        self.assertEqual(walked["seen"]["one"]["files"], ["flake.lock", "flake.nix", "pins/sidecar.nix"])
        # The record says of each image how its hash was had, and what was remembered — the
        # walk's own words, as it left them.
        self.assertEqual(second["pins"]["images"], self.IMAGES)
        self.assertEqual(second["pins"]["memory"], {"run": first["id"], "recipes": 0, "unread": [],
                                                    "paths": "not asked", "reason": None})
        self.assertIn("the images: 1 known from run %s, 0 downloaded" % first["id"], p.stdout)
        # The same main and the same moves are the same commits, remembered or not.
        for name in ("one", "two"):
            self.assertEqual(first["repos"][name]["commit"], second["repos"][name]["commit"])
        self.assertFalse(os.path.exists(os.path.join(rig.state, "known-work")))

    def test_what_is_remembered_is_the_newest_run_that_ended_prepared(self):
        rig = self.rig
        self.pinned_repos()
        rig.plan(pins=self.moving())
        rig.start()
        prepared = rig.record()
        self.assertEqual(prepared["outcome"], "prepared")
        # A run after it that is not prepared — its pins' program crashed — is not a memory.
        time.sleep(1.1)
        rig.plan(pins={"crash": "RuntimeError: a rule broke"})
        rig.start()
        failed = rig.record()
        self.assertEqual(failed["outcome"], "not prepared")
        time.sleep(1.1)
        rig.plan(pins=self.moving())
        rig.start()
        third = rig.record()
        self.assertEqual(third["outcome"], "prepared")
        handed = [walk["handed"]["known"] for walk in rig.pins_walks()]
        self.assertEqual([known and known["run"] for known in handed],
                         [None, prepared["id"], prepared["id"]])
        # Nor is a run that was never this program's, or one whose record cannot be read.
        os.makedirs(os.path.join(rig.state, "runs", "notes"))
        unread = os.path.join(rig.state, "runs", "29990101T000000Z")
        os.makedirs(unread)
        with open(os.path.join(unread, "record.json"), "w") as f:
            f.write("{ not json")
        time.sleep(1.1)
        rig.start()
        self.assertEqual(rig.pins_walks()[-1]["handed"]["known"]["run"], third["id"])

    def test_a_commit_that_cannot_be_laid_out_is_named_and_the_rest_is_remembered(self):
        rig = self.rig
        self.pinned_repos()
        rig.plan(pins=self.moving())
        rig.start()
        first = rig.record()
        # The record of that run loses its commit for one repo, and names one git does not
        # hold for the other... and then only for one, so that the other is still laid out.
        path = os.path.join(rig.state, "runs", first["id"], "record.json")
        for doctor, lacking, held in (
                (lambda repos: (repos["one"].update(commit=None), repos["two"].update(commit="0" * 40)),
                 {"one": "run %s holds no commit of it" % first["id"], "two": "git read-tree: "}, []),
                (lambda repos: repos["two"].update(commit="0" * 40),
                 {"two": "git read-tree: "}, ["one"]),
                (lambda repos: repos.pop("two"),
                 {"two": "run %s holds no commit of it" % first["id"]}, ["one"])):
            rec = json.loads(json.dumps(first))
            doctor(rec["repos"])
            with open(path, "w") as f:
                json.dump(rec, f)
            time.sleep(1.1)
            p = rig.start()
            self.assertEqual(rig.record()["outcome"], "prepared", p.stdout)
            known = rig.pins_walks()[-1]["handed"]["known"]
            self.assertEqual((known["run"], sorted(known["trees"]), sorted(known["lacking"])),
                             (first["id"], held, sorted(lacking)))
            for name, words in lacking.items():
                self.assertTrue(known["lacking"][name].startswith(words), known["lacking"][name])
                self.assertIn("%s: what run %s prepared of it is not remembered — %s"
                              % (name, first["id"], words), p.stdout)
            # The walk's own word of it reaches the record.
            self.assertEqual(len(rig.record()["pins"]["memory"]["unread"]), len(lacking))
            # The doctored run is the newest prepared one again for the next round.
            for later in rig.runs():
                if later != first["id"]:
                    shutil.rmtree(os.path.join(rig.state, "runs", later))

    # -- what a hand holds back ------------------------------------------------------------

    WHY = "the rebuilt press's first run is an empty landing"

    def held(self, update=None, gitlab=None):
        return self.rig.roster(holds={"update": update, "gitlab": gitlab})

    def test_an_update_a_hand_holds_asks_nobody_moves_nothing_and_is_prepared(self):
        rig = self.rig
        self.pinned_repos()
        # Everything would move: two inputs' tips are new, and the pins' walk would move one.
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS, ESTATE_LIB: NEW_ESTATE_LIB}, pins=self.moving())
        p = rig.start(self.held(update=self.WHY))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("prepared", []))
        self.assertEqual(rec["holds"], {"update": self.WHY, "gitlab": None})
        self.assertEqual((rec["moves"], rec["counts"]), (0, {"inputs": 0, "pins": 0, "held": 0}))
        # NOBODY WAS ASKED: no input's tip, no lock of Nix, and the pins' program never started.
        self.assertEqual((rig.flake_calls("prefetch"), rig.flake_calls("lock"), rig.pins_walks()),
                         ([], [], []))
        # Every input is in the record, held where each lock has it, with the hand's reason.
        by_hand = "held by hand — " + self.WHY
        self.assertEqual(sorted((d["source"], d["state"], d["moves"], d["rev"], d["reason"])
                                for d in rec["decided"]),
                         [(source, "held", False, None, by_hand)
                          for source in ("git+https://forge.example/estate-lib",
                                         "github:NixOS/nixpkgs", "github:nix-community/disko")])
        self.assertEqual([use["from"] for use in self.decided("github:NixOS/nixpkgs", "nixos-26.05")["named_by"]],
                         [HELD[NIXPKGS]] * 2)
        pins = rec["pins"]
        self.assertEqual((pins["state"], pins["reason"], pins["subjects"], pins["asked"]),
                         ("held", by_hand, None, None))
        for name in ("one", "two"):
            repo = rec["repos"][name]
            # Its commit sits on the tip that was read, changes nothing, and is the one a
            # morning with nothing new makes: the hold is in the record, never in a commit.
            self.assertEqual((repo["lock"], repo["moved"], repo["changed"], repo["commit_reason"]),
                             ("same", [], [], None))
            self.assertEqual(repo["pins"], {"paths": [], "lines": []})
            self.assertEqual(rig.in_mirror(name, "rev-parse", repo["commit"] + "^"), rig.tips[name])
            self.assertEqual(rig.in_mirror(name, "diff", "--name-only", rig.tips[name], repo["commit"]), "")
            self.assertEqual(rig.in_mirror(name, "log", "-1", "--format=%B", repo["commit"]),
                             "press: nothing moved in this repo\n\n" + MARKER)
            self.assertEqual(rig.lock_at(name, repo["commit"])["nixpkgs"], HELD[NIXPKGS])
            self.assertEqual(rig.refs(name), ["refs/prepared/%s %s" % (rec["id"], repo["commit"])])
        # The systems are built from those commits, all three, and the run is the prepared one.
        self.assertEqual([call[1].split("rev=")[1].split("#")[0] for call in rig.nix_calls()],
                         [rec["repos"]["one"]["commit"]] * 2 + [rec["repos"]["two"]["commit"]])
        self.assertEqual([box["state"] for box in rec["boxes"].values()], ["built"] * 3)
        self.assertEqual((rig.status()["prepared"]["id"], rig.status()["prepared"]["moves"]), (rec["id"], 0))
        # THE WALL IS TOLD THAT A HAND HOLDS IT, with the hand's reason: the status carries
        # it and the entry says it, so the chip reads `held by hand`, not `nothing to move`.
        self.assertEqual(rig.status()["prepared"]["by_hand"], self.WHY)
        self.assertEqual(self.feed_entry()["stands"]["prepared"],
                         {"run": rec["id"], "at": rec["ended"], "moves": 0, "held": 0,
                          "by_hand": self.WHY})
        moves = rig.walk()["moves"]
        self.assertEqual((moves["st"], moves["did"]), ("done", "nothing, held by hand"))
        self.assertNotIn("doing", moves)
        self.assertIn("the update is %s: no input and no pin is asked, and nothing moves" % by_hand, p.stdout)
        self.assertIn("nixpkgs (nixos-26.05): held where each lock has it", p.stdout)
        with open(os.path.join(rig.state, "runs", rec["id"], "logs", "moves.log")) as f:
            self.assertEqual(f.read(), "# the update is %s — nothing is asked of nix\n" % by_hand)
        with open(os.path.join(rig.state, "runs", rec["id"], "logs", "pins.log")) as f:
            self.assertEqual(f.read(), "# no walk: the update is %s\n" % by_hand)
        for folder in ("lock-work", "pin-work", "known-work"):
            self.assertFalse(os.path.exists(os.path.join(rig.state, folder)), folder)

        # THE SAME MAIN WITH NOTHING NEW gives those very commits, with no hold at all: a
        # held update is the empty landing, not a landing of its own kind.
        time.sleep(1.1)
        rig.plan()
        p = rig.start()
        plain = rig.record()
        self.assertEqual((plain["outcome"], plain["moves"], plain["holds"]),
                         ("prepared", 0, {"update": None, "gitlab": None}))
        self.assertEqual(plain["pins"]["state"], "decided")
        # … and of that one the wall is told `nothing to move`, by no hand's word.
        self.assertNotIn("by_hand", rig.status()["prepared"])
        self.assertIsNone(self.feed_entry()["stands"]["prepared"]["by_hand"])
        for name in ("one", "two"):
            self.assertEqual(plain["repos"][name]["commit"], rec["repos"][name]["commit"])
        self.assertEqual(len(rig.flake_calls("prefetch")), 3)

        # AND THE HOLD TAKEN OUT AGAIN lets the same things move that it held back.
        time.sleep(1.1)
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS, ESTATE_LIB: NEW_ESTATE_LIB}, pins=self.moving())
        rig.start()
        after = rig.record()
        self.assertEqual((after["outcome"], after["moves"], after["counts"]),
                         ("prepared", 3, {"inputs": 2, "pins": 1, "held": 0}))

    def test_an_input_its_flake_pins_stays_pinned_under_a_hold(self):
        rig = self.rig
        pin = "1dd30c29c88d" + "0" * 28
        self.repo_two(lambda lock: (lock["nodes"]["disko"]["original"].update(rev=pin),
                                    lock["nodes"]["disko"]["locked"].update(rev=pin)))
        rig.plan(tips={DISKO: NEW_NIXPKGS, NIXPKGS: NEW_NIXPKGS})
        p = rig.start(self.held(update=self.WHY))
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"], rec["moves"]), (0, "prepared", 0))
        # What its flake says of it is no hand's: pinned, as on any day, and not asked either.
        pinned = self.decided("github:nix-community/disko", pinned=pin)
        self.assertEqual((pinned["state"], pinned["rev"], pinned["moves"], pinned["reason"]),
                         ("pinned", pin, False, None))
        self.assertEqual(self.decided("github:nix-community/disko")["state"], "held")
        self.assertEqual(rig.flake_calls("prefetch"), [])
        self.assertIn("disko: pinned at 1dd30c29c88d", p.stdout)

    def test_a_held_update_whose_lock_cannot_be_read_is_still_not_prepared(self):
        # The hold asks nobody; it does not make a repo whole. A lock on main that cannot be
        # read leaves that repo without a commit and its box unbuilt, as on any day.
        rig = self.rig
        work = rig.url("two")
        with open(os.path.join(work, "flake.lock"), "w") as f:
            f.write("{ not json")
        rig.tips["two"] = rig.commit("two", "a broken lock")
        p = rig.start(self.held(update=self.WHY))
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"))
        self.assertEqual((rec["repos"]["two"]["lock"], rec["repos"]["two"]["commit"]), ("unread", None))
        self.assertEqual(rec["boxes"]["c"]["state"], "skipped")
        self.assertEqual(rec["repos"]["one"]["lock"], "same")
        self.assertEqual([rec["boxes"][box]["state"] for box in ("a", "b")], ["built", "built"])
        self.assertEqual(rec["pins"]["state"], "held")

    def test_a_hand_that_holds_gitlab_is_said_to_the_walk_and_everything_else_moves(self):
        rig = self.rig
        self.pinned_repos()
        why = "its hop is a step of its own"
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, pins=self.moving())
        p = rig.start(self.held(gitlab=why))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["holds"]), ("prepared", {"update": None, "gitlab": why}))
        # GitLab's hold is a held pin among the others on the wall, and no word of its own.
        self.assertNotIn("by_hand", rig.status()["prepared"])
        # The walk is started, as on any day, and handed the hold: keeping it is that
        # program's (pins.py, which the pins' own suite holds to it).
        walks = rig.pins_walks()
        self.assertEqual(len(walks), 1)
        self.assertEqual(walks[0]["handed"]["holds"], {"gitlab": why})
        # The inputs are asked and the pins move: this hold holds GitLab and nothing else.
        self.assertEqual(len(rig.flake_calls("prefetch")), 3)
        self.assertEqual((rec["moves"], rec["counts"], rec["pins"]["state"]),
                         (2, {"inputs": 1, "pins": 1, "held": 0}, "decided"))
        self.assertEqual(self.decided("github:NixOS/nixpkgs", "nixos-26.05")["state"], "decided")

    def test_both_holds_at_once_ask_nobody_and_the_record_names_both(self):
        rig = self.rig
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, pins=self.moving())
        rig.start(self.held(update=self.WHY, gitlab="its hop is a step of its own"))
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["moves"]), ("prepared", 0))
        self.assertEqual(rec["holds"], {"update": self.WHY, "gitlab": "its hop is a step of its own"})
        self.assertEqual((rig.flake_calls("prefetch"), rig.pins_walks()), ([], []))

    def test_a_held_update_is_no_memory_and_the_update_before_it_still_is(self):
        rig = self.rig
        self.pinned_repos()
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, pins=self.moving())
        rig.start()
        first = rig.record()
        self.assertEqual((first["outcome"], first["pins"]["state"]), ("prepared", "decided"))
        # A hand holds the next run's update: prepared, the newest — and it decided no pin.
        time.sleep(1.1)
        rig.start(self.held(update=self.WHY))
        held = rig.record()
        self.assertEqual((held["outcome"], held["pins"]["state"]), ("prepared", "held"))
        self.assertEqual(rig.status()["prepared"]["id"], held["id"])
        # The run after the hold is taken out remembers the update BEFORE the hold: the held
        # one's commits hold main's recipes, and a walk that remembered those would download
        # every image that moved once more.
        time.sleep(1.1)
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, pins=self.moving())
        rig.start()
        third = rig.record()
        self.assertEqual(third["outcome"], "prepared")
        handed = [walk["handed"]["known"] for walk in rig.pins_walks()]
        self.assertEqual([known and known["run"] for known in handed], [None, first["id"]])
        self.assertEqual(third["pins"]["memory"]["run"], first["id"])

    def test_a_subject_longer_than_a_title_holds_is_counted_and_then_cut_never_sent_whole(self):
        prog = load_program()
        moved = [{"input": "nixpkgs", "ref": "nixos-26.05", "from": "a" * 40, "to": "b" * 40}]
        long_list = "; recipes: " + ", ".join("recipe-%02d" % n for n in range(40))
        self.assertGreater(len("press: flake.lock — nixpkgs" + long_list), prog.SUBJECT_MAX)
        self.assertEqual(prog.subject_of(moved, long_list, "; recipes: 40 moved"),
                         "press: flake.lock — nixpkgs; recipes: 40 moved")
        cut = prog.subject_of(moved, long_list, long_list)
        self.assertEqual((len(cut), cut[-1]), (prog.SUBJECT_MAX, "…"))
        self.assertEqual(prog.subject_of([], "; sidecar 1 → 2", "; sidecar 1 → 2"), "press: sidecar 1 → 2")
        self.assertEqual(prog.subject_of([], "", ""), "press: nothing moved in this repo")
        self.assertEqual(prog.subject_of(moved, "", ""), "press: flake.lock — nixpkgs")

    def test_a_pins_program_that_did_not_walk_leaves_no_commit_anywhere_and_the_run_not_prepared(self):
        self.pinned_repos()
        stray = {"one": {"pins/sidecar.nix": "half-written"}}
        for plan, words in (
                ({"refuse": "the walk's tools are not all on PATH: tar"},
                 "the pins' program exited 2 — [press-pins] refused: the walk's tools are not all on PATH: tar — nothing touched"),
                ({"crash": "RuntimeError: a rule broke", "stray": stray},
                 "the pins' program exited 1 — RuntimeError: a rule broke"),
                ({"die": 137, "stray": stray}, "the pins' program exited 137 — Killed"),
                ({"no_out": True}, "ended well and left no result this program can read: FileNotFoundError"),
                ({"garbage": True}, "ended well and left no result this program can read: JSONDecodeError"),
                ({"result": {"schema": "press-pins/v1"}}, "what the pins' program left is not a press-pins/v2"),
                ({"result": {"state": "crashed"}}, "did not walk for real: its result says 'crashed'"),
                ({"result": {"dry": True}}, "did not walk for real: its result says 'walked', dry"),
                ({"result": {"repos": {"one": {"paths": [], "suffix": "", "suffix_compact": "", "lines": []}}}},
                 "answered for one where it was handed one, two"),
                ({"say": {"one": {"lines": ["two\nlines"]}}},
                 "what the pins' program says of one is not paths, a subject's words and lines, each one line"),
                ({"say": {"one": {"suffix": "; a subject\nwith a body"}}},
                 "what the pins' program says of one is not paths"),
                ({"subjects": [dict(self.SIDECAR, outcome="dry")]},
                 "named a subject without its name or with an outcome that is not moved, current or held"),
                ({"drop": ["held"]}, "did not count what it held"),
                ({"drop": ["images"]}, "did not say of each image whether its hash was known, fetched or not had"),
                ({"drop": ["memory"]}, "did not say of each image whether its hash was known, fetched or not had"),
                ({"images": [{"name": "redis", "how": "guessed"}]},
                 "did not say of each image whether its hash was known, fetched or not had")):
            with self.subTest(plan=plan):
                tmp = tempfile.mkdtemp(prefix="press-prepare-", dir=self.tmp)
                rig = self.rig = Rig(tmp)
                self.pinned_repos()
                rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, pins=plan)
                p = rig.start()
                rec = rig.record()
                # The unit ends clean, and the run says by name why it is not prepared.
                self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"))
                self.assertEqual(len(rec["why"]), 1)
                self.assertTrue(rec["why"][0].startswith("the pins were not decided — "), rec["why"])
                self.assertIn(words, rec["why"][0])
                self.assertEqual((rec["pins"]["state"], rec["moves"], rec["counts"]),
                                 ("undecided", None, None))
                self.assertIn(words, rec["pins"]["reason"])
                self.assertIsNone(rec["pins"]["subjects"])
                # No commit in any repo — the lock that was written is in none — and what a
                # walk that broke left in its trees is nowhere.
                for name in ("one", "two"):
                    repo = rec["repos"][name]
                    self.assertEqual((repo["commit"], repo["lock"]), (None, "moved"))
                    self.assertEqual(rig.refs(name), ["refs/prepared/%s %s" % (rec["id"], rig.tips[name])])
                self.assertEqual(rig.nix_calls(), [])
                for box in "abc":
                    self.assertEqual((rec["boxes"][box]["state"], rec["boxes"][box]["reason"]),
                                     ("skipped", "its repo, %s, has no commit of this run's: the pins "
                                                 "were not decided" % rec["boxes"][box]["repo"]))
                walk = rig.walk()
                self.assertEqual((walk["moves"]["st"], walk["moves"]["failed"]),
                                 ("bad", "the pins were not decided"))
                self.assertEqual([walk["build-" + box]["st"] for box in "abc"], ["skip"] * 3)
                self.assertFalse(os.path.exists(os.path.join(rig.state, "pin-work")))
                self.assertFalse(os.path.exists(os.path.join(rig.state, "lock-work")))
                self.assertFalse(os.path.exists(os.path.join(rig.state, "known-work")))

    def test_a_pins_program_that_cannot_be_started_is_said_by_name(self):
        rig = self.rig
        roster = rig.default()
        roster["pins"]["command"] = [os.path.join(self.tmp, "no-such-program")]
        p = rig.start(rig.roster(pins=roster["pins"]))
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "not prepared"))
        self.assertIn("the pins were not decided — the pins' program could not be started: "
                      "FileNotFoundError", rec["why"][0])
        self.assertEqual(rig.nix_calls(), [])

    def test_a_file_the_walk_changed_and_did_not_name_leaves_that_repo_without_a_commit(self):
        rig = self.rig
        self.pinned_repos()
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS},
                 pins={"write": {"one": {"pins/sidecar.nix": "moved\n"}},
                       "stray": {"one": {"flake.nix": "# rewritten by nobody\n",
                                         "pins/sidecar.nix.tmp": "half\n"}}})
        p = rig.start()
        rec = rig.record()
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        reason = ("its files differ from the main that was read in flake.nix, pins/sidecar.nix.tmp, "
                  "which no rule said it moved")
        self.assertEqual((p.returncode, rec["outcome"], rec["why"]),
                         (0, "not prepared", ["one: its commit was not made — " + reason]))
        self.assertEqual((one["commit"], one["commit_reason"], one["lock"]), (None, reason, "moved"))
        self.assertEqual(rig.refs("one"), ["refs/prepared/%s %s" % (rec["id"], rig.tips["one"])])
        # The pins were decided, and the other repo is committed and its box built.
        self.assertEqual((rec["pins"]["state"], two["commit_reason"]), ("decided", None))
        self.assertEqual(rig.changed_by("two", two["commit"]), ["flake.lock"])
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["skipped", "skipped", "built"])
        self.assertEqual(rec["boxes"]["a"]["reason"],
                         "its repo, one, has no commit of this run's: " + reason)
        self.assertEqual((rig.walk()["moves"]["st"], rig.walk()["moves"]["failed"]),
                         ("bad", "1 of 2 commits not made: one"))

    def test_a_file_the_walk_left_that_the_repo_ignores_is_named_and_not_left_out_quietly(self):
        rig = self.rig
        rig.add_file("one", ".gitignore", "result\n")
        rig.plan(pins={"write": {"one": {"result": "a build's link\n"}}})
        rig.start()
        rec = rig.record()
        one = rec["repos"]["one"]
        self.assertEqual((rec["outcome"], one["commit"]), ("not prepared", None))
        self.assertEqual(one["commit_reason"],
                         "the walk left result, which the repo ignores — a commit would leave it out")

    def test_a_repo_whose_lock_does_not_stand_is_not_walked_and_the_rest_is(self):
        rig = self.rig
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS}, lock_fail={"one": "cannot write lock file of flake"})
        rig.start()
        rec = rig.record()
        self.assertEqual(sorted(rig.pins_walks()[0]["handed"]["trees"]), ["two"])
        self.assertEqual((rec["pins"]["state"], rec["repos"]["two"]["lock"]), ("decided", "moved"))
        self.assertIsNotNone(rec["repos"]["two"]["commit"])
        self.assertEqual((rig.walk()["moves"]["st"], rig.walk()["moves"]["failed"]),
                         ("bad", "1 of 2 locks not written: one"))
        # With no lock standing anywhere there is nothing to walk: the locks' own reasons are
        # what the run is not prepared for, and the pins' program is not started.
        tmp = tempfile.mkdtemp(prefix="press-prepare-", dir=self.tmp)
        rig = Rig(tmp)
        rig.plan(tips={NIXPKGS: NEW_NIXPKGS},
                 lock_fail={name: "cannot write lock file of flake" for name in ("one", "two")})
        rig.start()
        rec = rig.record()
        self.assertEqual(rig.pins_walks(), [])
        self.assertEqual((rec["pins"]["state"], rec["pins"]["reason"]), ("skipped", "no repo's lock stands"))
        self.assertEqual(len(rec["why"]), 2)
        self.assertEqual((rig.walk()["moves"]["st"], rig.walk()["moves"]["failed"]),
                         ("bad", "2 of 2 locks not written: one, two"))

    def test_an_update_undecided_before_the_pins_does_not_walk_them(self):
        rig = self.rig
        rig.plan(unreadable=[NIXPKGS])
        rig.start()
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rig.pins_walks(), [])
        self.assertEqual((rec["pins"]["state"], rec["pins"]["reason"]),
                         ("skipped", "the update was not decided before them"))

    def test_a_stop_while_the_pins_are_walked_ends_their_program_and_leaves_no_folder(self):
        rig = self.rig
        rig.plan(pins={"sleep": 60})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.walk()["moves"].get("doing") == "deciding the pins" and rig.pins_walks())
        pid = rig.pins_walks()[0]["pid"]
        self.assertTrue(os.path.isdir(os.path.join(rig.state, "pin-work", "one", "tree")))
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        rec = rig.record()
        self.assertEqual((proc.returncode, rec["outcome"], rec["why"]), (1, "stopped", ["stopped by SIGTERM"]))
        self.assertEqual((rig.walk()["moves"]["st"], rig.walk()["moves"]["failed"]), ("bad", "stopped"))
        self.assertFalse(os.path.exists(os.path.join(rig.state, "pin-work")))
        self.assertFalse(os.path.exists(os.path.join(rig.state, "known-work")))
        self.assertFalse(os.path.exists("/proc/%d" % pid), "the pins' program outlived the stop")
        # It was ended before its trees were deleted, never left running in a folder that is
        # going or gone.
        self.assertEqual([json.loads(call[1]) for call in rig.calls_of() if call[0] == "pins-stopped"],
                         [{"trees": True}])
        self.assertEqual(rig.nix_calls(), [])

    def test_a_folder_a_dead_run_left_is_made_anew_before_the_pins_are_walked(self):
        rig = self.rig
        left = os.path.join(rig.state, "pin-work", "one", "tree", "pins")
        os.makedirs(left)
        with open(os.path.join(left, "leftover.nix"), "w") as f:
            f.write("a dead run's\n")
        rig.start()
        rec = rig.record()
        self.assertEqual(rec["outcome"], "prepared")
        self.assertEqual(rig.pins_walks()[0]["seen"]["one"]["files"], ["flake.lock", "flake.nix"])
        self.assertEqual(rig.changed_by("one", rec["repos"]["one"]["commit"]), [])

    # -- msa2's build lock ----------------------------------------------------------------

    def hold_build_lock(self, line="nixcache-build, pid 4711\n"):
        """Another build on this box: it holds msa2's build lock and has said who it is."""
        fd = os.open(self.rig.build_lock, os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, line.encode())
        return fd

    def build_lock_free(self):
        fd = os.open(self.rig.build_lock, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        finally:
            os.close(fd)
        return True

    def test_a_run_holds_the_build_lock_while_it_builds_says_who_it_is_and_lets_go(self):
        rig = self.rig
        rig.plan(sleep={"b": 60})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.record()["boxes"]["b"]["state"] == "building")
        self.assertFalse(self.build_lock_free())
        with open(rig.build_lock) as f:
            self.assertRegex(f.read(), r"^the press's part 1, run %s, pid %d\n$"
                             % (rig.runs()[-1], proc.pid))
        # nix, the run's child, does not hold it: when the run is gone the lock is free,
        # whatever became of what it had started.
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=30)
        self.assertTrue(self.build_lock_free())
        # …and so it is after a run that ended by itself.
        rig.plan()
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record()["outcome"], "prepared")
        self.assertTrue(self.build_lock_free())

    def test_a_run_waits_for_the_build_locks_holder_says_whom_for_and_then_goes_on(self):
        rig = self.rig
        fd = self.hold_build_lock()
        proc = rig.spawn()
        # It stands at its first station meanwhile, and the wall is told what it is doing.
        rig.wait_for(lambda: rig.walk()["repos"].get("doing") == "waiting for msa2's build lock")
        self.assertEqual(rig.status()["walk"]["point"], "repos")
        self.assertEqual(rig.record()["repos"]["one"]["read"], "pending")
        self.assertFalse(os.path.exists(rig.mirror("one")))
        self.assertEqual(rig.calls_of(), [])
        time.sleep(3.1)  # a wait of whole seconds, which the station's own time must not hold
        let_go = time.time()
        fcntl.flock(fd, fcntl.LOCK_UN)
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn("msa2's build lock is held by nixcache-build, pid 4711 — waiting up to 20 s", out)
        self.assertRegex(out, r"msa2's build lock was free after \d+ s")
        rec = rig.record()
        self.assertEqual(rec["outcome"], "prepared")
        self.assertEqual((rec["build_lock"]["held_by"], rec["build_lock"]["had"]),
                         ("nixcache-build, pid 4711", True))
        self.assertGreaterEqual(rec["build_lock"]["waited_s"], 3)
        # The station began anew once the lock was had — at a second no earlier than the one
        # the holder let go in — so the wait is not in what it took, and a morning that
        # waited does not move what the wall takes for the station's usual. (Held to the
        # second it began at, not to how fast two repos are read on a busy box.)
        repos = rig.walk()["repos"]
        self.assertEqual((repos["st"], repos["did"]), ("done", "2 of 2"))
        self.assertNotIn("doing", repos)
        self.assertGreaterEqual(repos["since"], int(let_go))

    def test_a_build_lock_held_past_the_wait_is_not_prepared_by_name_and_nothing_is_read(self):
        rig = self.rig
        self.hold_build_lock()
        p = rig.start(rig.roster(build_wait_s=1))
        # Nothing is broken on the box: the unit ends clean, and the row says the rest.
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(len(rec["why"]), 1)
        self.assertRegex(rec["why"][0], r"^msa2's build lock was not free after \d+ s — held by "
                                        r"nixcache-build, pid 4711; nothing was read or built$")
        self.assertEqual((rec["build_lock"]["held_by"], rec["build_lock"]["had"]),
                         ("nixcache-build, pid 4711", False))
        # Nothing was read and nothing built — and the holder's own line is as it was.
        self.assertEqual({entry["read"] for entry in rec["repos"].values()}, {"pending"})
        self.assertEqual({entry["state"] for entry in rec["boxes"].values()}, {"pending"})
        self.assertFalse(os.path.exists(rig.mirror("one")))
        self.assertEqual(rig.calls_of(), [])
        with open(rig.build_lock) as f:
            self.assertEqual(f.read(), "nixcache-build, pid 4711\n")
        # The first station says why, and the ones after it were never walked.
        walk = rig.walk()
        self.assertEqual((walk["repos"]["st"], walk["repos"]["failed"]),
                         ("bad", "msa2's build lock was not had"))
        self.assertEqual({walk[sid]["st"] for sid in walk if sid != "repos"}, {"wait"})
        # The status and the row's reason are that one line; no update is prepared by it.
        status = rig.status()
        self.assertEqual((status["newest"]["outcome"], status["newest"]["why"]),
                         ("not prepared", rec["why"]))
        self.assertIsNone(status["prepared"])

    def test_a_holder_that_left_no_line_is_waited_for_and_given_no_name(self):
        rig = self.rig
        self.hold_build_lock(line="")
        p = rig.start(rig.roster(build_wait_s=0))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertIn("held by a build that has not said who it is", rec["why"][0])

    def test_a_build_lock_that_cannot_be_asked_is_never_taken_for_a_free_one(self):
        rig = self.rig
        p = rig.start(rig.roster(build_lock=os.path.join(rig.tmp, "no-such-folder", "build.lock")))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertRegex(rec["why"][0], r"^msa2's build lock could not be asked \(FileNotFoundError: "
                                        r".*\) — nothing was read or built$")
        self.assertEqual(rec["build_lock"], {"waited_s": 0, "held_by": None, "had": False})
        self.assertEqual(rig.calls_of(), [])
        self.assertEqual(rig.walk()["repos"]["st"], "bad")

    def test_a_stop_while_it_waits_for_the_build_lock_is_a_stop(self):
        rig = self.rig
        self.hold_build_lock()
        proc = rig.spawn()
        rig.wait_for(lambda: rig.walk()["repos"].get("doing") == "waiting for msa2's build lock")
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, out)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("stopped", ["stopped by SIGTERM"]))
        self.assertEqual((rig.walk()["repos"]["st"], rig.walk()["repos"]["failed"]), ("bad", "stopped"))
        self.assertEqual(rig.calls_of(), [])

    # -- a stop, wherever it lands -------------------------------------------------------

    def test_a_stop_that_lands_in_a_finalizer_still_stops_the_run(self):
        # The stop arrives while Python runs Popen's finalizer after the run's first git
        # call, and the handler's raise is dropped there (IN_A_FINALIZER). It is said again
        # outside it: the run ends stopped where it stands — held at its inputs by a
        # prefetch of a minute, so nothing is built — and not a minute later, by itself.
        rig = self.rig
        rig.plan(sleep_prefetch={NIXPKGS: 60})
        open(rig.trigger, "w").close()
        began = time.monotonic()
        proc = rig.spawn(in_a_finalizer=True)
        self.addCleanup(proc.kill)
        out, _ = proc.communicate(timeout=30)
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual(proc.returncode, 1, out)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("stopped", ["stopped by SIGTERM"]))
        self.assertIn("the stop (SIGTERM) landed in a finalizer, where Python drops it — it is "
                      "said again in 0.1 s", out)
        self.assertIn([act["id"] for act in rec["walk"] if act.get("failed") == "stopped"],
                      (["repos"], ["moves"]))
        self.assertEqual(rig.nix_calls(), [])
        self.assertFalse(os.path.exists(os.path.join(rig.state, "lock-work")))

    def quiet_alarm(self, mod):
        """The program's alarm, set in this process by a test: too far off to come, harmless
        if it did, and taken back after — with the stop the program remembers."""
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, lambda *_: None))
        self.addCleanup(signal.setitimer, signal.ITIMER_REAL, 0)
        for patcher in (mock.patch.object(mod, "AGAIN_S", 3600),
                        mock.patch.dict(mod._STOP, {"by": None})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_stop_python_dropped_is_said_again_and_nothing_else_is(self):
        mod = load_program()
        self.quiet_alarm(mod)
        mod._STOP["by"] = "SIGTERM"
        printed, said = [], io.StringIO()
        with mock.patch.object(sys, "__unraisablehook__", printed.append), \
                contextlib.redirect_stdout(said):
            mod._dropped(mock.Mock(exc_value=ValueError("a finalizer's own fault")))
            self.assertEqual(signal.getitimer(signal.ITIMER_REAL)[0], 0)
            mod._dropped(mock.Mock(exc_value=mod.Stopped("SIGTERM")))
            self.assertGreater(signal.getitimer(signal.ITIMER_REAL)[0], 0)
        # Each is printed as Python prints it, and the stop is said once more by the run.
        self.assertEqual(len(printed), 2)
        self.assertEqual(said.getvalue(), "[press-prepare] the stop (SIGTERM) landed in a "
                                          "finalizer, where Python drops it — it is said again "
                                          "in 3600 s\n")

    def test_the_alarm_raises_the_stop_it_was_set_for_and_no_other(self):
        mod = load_program()
        self.quiet_alarm(mod)
        # With no stop behind it, an alarm is nothing.
        self.assertIsNone(mod._stop(signal.SIGALRM, sys._getframe()))
        # A stop raises at once wherever it lands, and is remembered by its signal…
        with self.assertRaises(mod.Stopped) as caught:
            mod._stop(signal.SIGINT, sys._getframe())
        self.assertEqual((str(caught.exception), mod._STOP["by"]), ("SIGINT", "SIGINT"))
        # …which is the stop an alarm says again.
        with self.assertRaises(mod.Stopped) as caught:
            mod._stop(signal.SIGALRM, sys._getframe())
        self.assertEqual(str(caught.exception), "SIGINT")
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL)[0], 0)

    def test_a_stop_that_comes_while_the_hook_runs_is_put_off_not_raised(self):
        # Raised inside the hook, a stop would be dropped with the report the hook writes:
        # the handler finds the hook in the code the signal interrupted and sets the alarm.
        mod = load_program()
        self.quiet_alarm(mod)
        seen = []

        def python_prints(_unraisable):
            for signum in (signal.SIGTERM, signal.SIGALRM):
                signal.setitimer(signal.ITIMER_REAL, 0)
                seen.append((signum, mod._stop(signum, sys._getframe()),
                             signal.getitimer(signal.ITIMER_REAL)[0] > 0))
        with mock.patch.object(sys, "__unraisablehook__", python_prints):
            mod._dropped(mock.Mock(exc_value=ValueError("a finalizer's own fault")))
        self.assertEqual(seen, [(signal.SIGTERM, None, True), (signal.SIGALRM, None, True)])
        self.assertEqual(mod._STOP["by"], "SIGTERM")

    def test_a_stop_is_no_fault_and_a_station_does_not_take_it_for_one(self):
        mod = load_program()
        self.assertFalse(issubclass(mod.Stopped, Exception))
        run_dir = os.path.join(self.tmp, "run")
        os.makedirs(run_dir)
        with mock.patch.object(mod, "write_status", side_effect=mod.Stopped("SIGTERM")):
            with self.assertRaises(mod.Stopped):
                mod.told(self.rig.state, run_dir, {"walk": []}, [])

    def test_a_stop_while_the_status_is_written_after_the_record_is_said(self):
        # It comes after the record: the run's own ending stands, and the stop is said as a
        # fault there is.
        rig = self.rig
        mod = load_program()
        real = mod.write_status

        def stopped_at_the_end(state, process=None):
            if process is None:
                raise mod.Stopped("SIGTERM")
            return real(state, process)
        with mock.patch.object(mod, "write_status", stopped_at_the_end):
            code, said = in_process(rig.env, mod.main, ["--roster", rig.roster()])
        self.assertEqual(code, 1, said)
        self.assertEqual(rig.record()["outcome"], "prepared")
        self.assertIn("the status was not written, and still names this run as running: "
                      "Stopped: SIGTERM", said)

    def test_a_stop_while_the_old_runs_are_deleted_is_said(self):
        rig = self.rig
        mod = load_program()
        with mock.patch.object(mod, "prune", side_effect=mod.Stopped("SIGTERM")):
            code, said = in_process(rig.env, mod.main, ["--roster", rig.roster()])
        self.assertEqual(code, 1, said)
        self.assertEqual(rig.record()["outcome"], "prepared")
        self.assertIn("the old runs were not all deleted: Stopped: SIGTERM", said)

    # -- the entry on the hub's feed -----------------------------------------------------

    def feed_entry(self):
        with open(os.path.join(self.rig.state, "feed.json")) as f:
            return json.load(f)

    def test_a_run_writes_the_feeds_entry_when_it_starts_and_when_it_ends(self):
        rig = self.rig
        rig.plan(sleep={"a": 3})
        proc = rig.spawn()
        # The record is written first and the entry after it (prepare.py, `told`): a read
        # between the two found the entry a station behind once, in msa2's build (2026-11-22).
        rig.wait_for(lambda: rig.record()["boxes"]["a"]["state"] == "building"
                     and self.feed_entry()["run"]["point"] == "build-a")
        flying = self.feed_entry()
        run_id = rig.runs()[-1]
        self.assertEqual((flying["run"]["part"], flying["run"]["id"], flying["run"]["outcome"]),
                         (1, run_id, "running"))
        self.assertEqual((flying["parts"][0]["live"], flying["parts"][0]["why"]),
                         (False, "part 1 is running"))
        self.assertIsNone(flying["stands"]["prepared"])
        self.assertIsNone(flying["unread"])
        # And at its stations: the entry has the run's walk as it stands — the repos read, the
        # first box building since a second given as a number, the rest still ahead.
        self.assertEqual(flying["run"]["point"], "build-a")
        self.assertEqual([(act["id"], act["st"]) for act in flying["run"]["acts"]],
                         [("repos", "done"), ("moves", "done"), ("build-a", "on"),
                          ("build-b", "wait"), ("build-c", "wait"), ("views", "wait")])
        building = flying["run"]["acts"][2]
        self.assertEqual(building["doing"], "building")
        self.assertIs(type(building["since"]), int)
        self.assertLess(abs(building["since"] - time.time()), 30)
        self.assertEqual(flying["run"]["update"], {"prepared": None, "staged": None, "live": None})
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, out)
        ended = self.feed_entry()
        rec = rig.record()
        self.assertEqual(ended["run"]["acts"], rec["walk"])
        self.assertEqual([act["st"] for act in ended["run"]["acts"]], ["done"] * 5 + ["skip"])
        self.assertGreaterEqual(ended["run"]["acts"][2]["took_s"], 2)     # the build slept three
        self.assertEqual(ended["run"]["update"]["prepared"], rec["ended"])
        self.assertEqual((ended["run"]["id"], ended["run"]["outcome"], ended["run"]["ended"]),
                         (run_id, "prepared", rec["ended"]))
        # Written while this process still held the lock, and part 1 would start all the same.
        self.assertEqual((ended["parts"][0]["live"], ended["parts"][0]["why"]), (True, None))
        self.assertEqual(ended["parts"][0]["last"], {"at": rec["ended"], "outcome": "prepared"})
        self.assertEqual(ended["stands"]["prepared"],
                         {"run": run_id, "at": rec["ended"], "moves": 0, "held": 0,
                          "by_hand": None})
        self.assertNotIn("was not written", out)

    def test_a_run_that_is_not_prepared_says_so_in_the_entry_and_part_1_would_start_again(self):
        rig = self.rig
        rig.plan(fail=["b"])
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        entry = self.feed_entry()
        self.assertEqual(entry["run"]["outcome"], "not prepared")
        self.assertEqual(entry["run"]["why"], rig.record()["why"])
        self.assertEqual(entry["parts"][0]["last"]["outcome"], "not prepared")
        self.assertTrue(entry["parts"][0]["live"])
        self.assertIsNone(entry["stands"]["prepared"])
        # The walk went on past the box that would not build, and says which one it was.
        self.assertEqual([(act["id"], act["st"], act.get("failed")) for act in entry["run"]["acts"]],
                         [("repos", "done", None), ("moves", "done", None),
                          ("build-a", "done", None), ("build-b", "bad", "will not build"),
                          ("build-c", "done", None), ("views", "skip", None)])
        self.assertEqual(entry["run"]["point"], "build-b")
        self.assertEqual(entry["run"]["update"]["prepared"], None)

    def test_a_run_that_was_stopped_still_writes_its_ending_to_the_entry(self):
        rig = self.rig
        rig.plan(sleep={"a": 30})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.record()["boxes"]["a"]["state"] == "building")
        rig.wait_for(lambda: len(rig.nix_calls()) == 1)
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1)
        entry = self.feed_entry()
        self.assertEqual((entry["run"]["outcome"], entry["run"]["why"]),
                         ("stopped", ["stopped by SIGTERM"]))
        self.assertTrue(entry["parts"][0]["live"])
        # The station it stood at is bad, with the one word of why; the rest still wait.
        self.assertEqual([(act["id"], act["st"], act.get("failed")) for act in entry["run"]["acts"]],
                         [("repos", "done", None), ("moves", "done", None),
                          ("build-a", "bad", "stopped"), ("build-b", "wait", None),
                          ("build-c", "wait", None), ("views", "wait", None)])
        self.assertNotIn("doing", entry["run"]["acts"][2])

    def test_a_run_that_was_killed_leaves_its_entry_until_a_writer_comes_round(self):
        rig = self.rig
        rig.plan(sleep={"a": 30})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.record()["boxes"]["a"]["state"] == "building")
        proc.kill()
        proc.communicate(timeout=30)
        # A killed run writes no ending: its entry still says running. That is the gap the
        # unit's ExecStopPost closes — it starts the reporter, which writes the entry anew.
        self.assertEqual(self.feed_entry()["run"]["outcome"], "running")
        feed = load_program().feed
        feed.write(rig.state)
        entry = self.feed_entry()
        self.assertEqual((entry["run"]["outcome"], entry["run"]["why"]), ("died", [feed.DIED]))
        self.assertTrue(entry["parts"][0]["live"])
        self.assertEqual(entry["parts"][0]["last"]["outcome"], "died")
        # The wall is told where it died: the box it was building, bad.
        self.assertEqual([(act["id"], act["st"]) for act in entry["run"]["acts"]][:4],
                         [("repos", "done"), ("moves", "done"), ("build-a", "bad"),
                          ("build-b", "wait")])
        self.assertEqual(entry["run"]["acts"][2]["failed"], "ended without a word")

    def test_a_stop_that_arrives_while_the_entry_is_written_is_still_a_stop(self):
        # The write says whatever it met and goes on — but not a stop: one swallowed there
        # would leave a run building after it was told to end.
        mod = load_program()
        with mock.patch.object(mod.feed, "write", side_effect=mod.Stopped("SIGTERM")):
            with self.assertRaises(mod.Stopped):
                mod.tell_feed(self.rig.state, "running")
        with mock.patch.object(mod.feed, "write", side_effect=OSError(28, "No space left on device")):
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                mod.tell_feed(self.rig.state, "running")
        self.assertIn("was not written: OSError: [Errno 28] No space left on device", said.getvalue())

    def test_an_entry_that_cannot_be_written_is_said_and_fails_no_run(self):
        rig = self.rig
        os.makedirs(os.path.join(rig.state, "feed.json", "in-the-way"))
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record()["outcome"], "prepared")
        self.assertEqual(rig.status()["newest"]["outcome"], "prepared")
        # Said twice: at the start and at the end — and not once more at each of the run's
        # stations, which all met the same thing.
        self.assertEqual(p.stdout.count("the press's entry on the hub's feed was not written"), 2)

    def test_a_status_that_cannot_be_written_at_a_station_is_said_once_and_the_run_goes_on(self):
        rig = self.rig
        mod = load_program()
        real, calls = mod.write_status, []

        def at_stations_only(state, process=None):
            calls.append(process)
            # The start's write is the first, and the end's has no process: both go through.
            if process is not None and len(calls) > 1:
                raise OSError(28, "No space left on device")
            return real(state, process)
        mod.write_status = at_stations_only
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                code = mod.main(["--roster", rig.roster()])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(code, 0, said.getvalue())
        rec = rig.record()
        self.assertEqual(rec["outcome"], "prepared")
        self.assertEqual([act["st"] for act in rec["walk"]], ["done"] * 5 + ["skip"])
        self.assertGreater(len(calls), 5)
        self.assertEqual(said.getvalue().count("the status was not written at a station"), 1)
        self.assertIn("No space left on device", said.getvalue())
        # The end's write went through, so the status has the whole walk after all.
        self.assertEqual(rig.status()["walk"]["acts"], rec["walk"])

    def test_a_stations_usual_length_is_the_median_of_the_kept_runs_that_ended_prepared(self):
        rig = self.rig
        os.makedirs(os.path.join(rig.state, "repos"), exist_ok=True)
        for name in ("one", "two"):
            rig.git("init", "--quiet", "--bare", rig.mirror(name))
            rig.git("--git-dir", rig.mirror(name), "fetch", "--quiet", rig.url(name), "main")
        # Three that ended prepared, and one that did not and took far longer: it is no sample.
        for days, took in ((1, 40), (2, 300), (3, 60)):
            rig.walked_run(days, took)
        rig.walked_run(4, 9000, outcome="not prepared")
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        walk = rig.walk()
        self.assertEqual({sid: act.get("typical_s") for sid, act in walk.items()},
                         {"repos": 60, "moves": 60, "build-a": 60, "build-b": 60, "build-c": 60,
                          "views": 60})
        # The entry carries it to the wall.
        self.assertEqual(self.feed_entry()["run"]["acts"][1]["typical_s"], 60)

    def test_two_kept_runs_are_not_yet_a_usual_length(self):
        rig = self.rig
        os.makedirs(os.path.join(rig.state, "repos"), exist_ok=True)
        for name in ("one", "two"):
            rig.git("init", "--quiet", "--bare", rig.mirror(name))
            rig.git("--git-dir", rig.mirror(name), "fetch", "--quiet", rig.url(name), "main")
        for days, took in ((1, 40), (2, 300)):
            rig.walked_run(days, took)
        rig.start()
        self.assertEqual([act for act in rig.record()["walk"] if "typical_s" in act], [])

    def test_what_it_does_not_understand_is_refused_before_anything_is_written(self):
        rig = self.rig
        boxes = rig.default()["boxes"]
        cases = [
            ("no argument", dict(args=[])),
            ("an unknown argument", dict(args=["--roster", rig.roster(), "--force"])),
            ("a flag that is not --roster", dict(args=["--config", rig.roster()])),
            ("a roster that is not there", dict(args=["--roster", os.path.join(rig.tmp, "none.json")])),
            ("a key the program does not read", dict(roster=rig.roster(dry_run=True))),
            ("a key that is missing", dict(roster=rig.roster(cores=None))),
            ("a count that is not a number", dict(roster=rig.roster(keep_days="7"))),
            ("a box whose repo the roster does not hold",
             dict(roster=rig.roster(boxes=boxes + [{"name": "z", "repo": "nine", "attr": "x"}]))),
            ("a box named twice", dict(roster=rig.roster(boxes=boxes + [boxes[0]]))),
            ("a box with a key too many", dict(roster=rig.roster(boxes=[dict(boxes[0], skip=True)]))),
            ("a box that does not say whether it is the store",
             dict(roster=rig.roster(boxes=[dict(boxes[0], own_store="no")]))),
            ("a box that does not say whether it takes msa2's build whole",
             dict(roster=rig.roster(boxes=[dict(boxes[1], own_store=False, prebuilt="yes")]))),
            ("the store itself marked as taking msa2's build",
             dict(roster=rig.roster(boxes=[dict(boxes[0], prebuilt=True)]))),
            ("a box with no word on what its reboot takes away",
             dict(roster=rig.roster(boxes=[{k: v for k, v in boxes[0].items() if k != "away"}]))),
            ("a box whose away words are two lines",
             dict(roster=rig.roster(boxes=[dict(boxes[0], away="ci\naway")]))),
            ("a box whose away words are empty", dict(roster=rig.roster(boxes=[dict(boxes[0], away="")]))),
            ("a box whose away words run past the band's line",
             dict(roster=rig.roster(boxes=[dict(boxes[0], away="x" * 41)]))),
            ("a box that does not say whether it is the wall's",
             dict(roster=rig.roster(boxes=[dict(boxes[1], own_store=False, wall="yes")]))),
            ("a box that does not say whether it is the watch-tower's",
             dict(roster=rig.roster(boxes=[dict(boxes[1], own_store=False, watch=1)]))),
            ("the press's own box marked the wall's",
             dict(roster=rig.roster(boxes=[dict(boxes[0], wall=True)]))),
            ("two boxes marked the watch-tower's",
             dict(roster=rig.roster(boxes=[dict(b, own_store=b["name"] == "a", watch=b["name"] != "a")
                                           for b in boxes]))),
            ("no cache to ask a view of", dict(roster=rig.roster(upstream=None))),
            ("a cache with a key too many",
             dict(roster=rig.roster(upstream=dict(UPSTREAM, trusted=True)))),
            ("a cache address with an option on it",
             dict(roster=rig.roster(upstream=dict(UPSTREAM, url="https://cache.example --option x")))),
            ("a key that is no key", dict(roster=rig.roster(upstream=dict(UPSTREAM, public_key="none")))),
            ("a state folder Nix would read as something else",
             dict(roster=rig.roster(state_dir=os.path.join(rig.tmp, "a state")))),
            ("no build lock", dict(roster=rig.roster(build_lock=None))),
            ("a build lock that is no absolute path", dict(roster=rig.roster(build_lock="build.lock"))),
            ("a wait for the build lock that is not a number",
             dict(roster=rig.roster(build_wait_s="20"))),
            ("no wait for the build lock", dict(roster=rig.roster(build_wait_s=None))),
            ("no word on what a hand holds", dict(roster=rig.roster(holds=None))),
            ("holds that are a list", dict(roster=rig.roster(holds=[]))),
            ("holds with a line too few", dict(roster=rig.roster(holds={"update": None}))),
            ("holds with a line too many",
             dict(roster=rig.roster(holds={"update": None, "gitlab": None, "nixpkgs": "a reason"}))),
            ("a hold with an empty reason", dict(roster=rig.roster(holds={"update": "", "gitlab": None}))),
            ("a hold whose reason is true", dict(roster=rig.roster(holds={"update": True, "gitlab": None}))),
            ("a hold whose reason is two lines",
             dict(roster=rig.roster(holds={"update": None, "gitlab": "one\ntwo"}))),
            ("a hold whose reason starts with a blank",
             dict(roster=rig.roster(holds={"update": None, "gitlab": " a reason"}))),
            ("a hold whose reason is longer than a record's line",
             dict(roster=rig.roster(holds={"update": "x" * 201, "gitlab": None}))),
            ("no stage marker", dict(roster=rig.roster(marker=None))),
            ("a stage marker of two lines", dict(roster=rig.roster(marker=MARKER + "\nmore"))),
            ("a stage marker that is not a line by itself", dict(roster=rig.roster(marker=" " + MARKER))),
            ("an empty stage marker", dict(roster=rig.roster(marker=""))),
            ("nobody the commits are by", dict(roster=rig.roster(committer=None))),
            ("a committer with a key too many",
             dict(roster=rig.roster(committer={"name": "the press", "email": "p@example.org", "key": "x"}))),
            ("a committer whose name git would read as two",
             dict(roster=rig.roster(committer={"name": "the press <root@msa2>", "email": "p@example.org"}))),
            ("a committer with no e-mail address",
             dict(roster=rig.roster(committer={"name": "the press", "email": "nobody"}))),
            ("copies that are no list of sources", dict(roster=rig.roster(copies=[COPY]))),
            ("a copy that is no git source", dict(roster=rig.roster(copies={"github:x/y": COPY}))),
            ("a copy whose home is a flag",
             dict(roster=rig.roster(copies={COPY: "git+https://forge.example/x --option y"}))),
            ("a copy that is its own home", dict(roster=rig.roster(copies={COPY: COPY}))),
            ("a copy whose home is a copy",
             dict(roster=rig.roster(copies={COPY: "git+https://b.example/x",
                                            "git+https://b.example/x": "git+https://c.example/x"}))),
            ("a wait for a copy that is not a number", dict(roster=rig.roster(copy_wait_s="600"))),
            ("no pause between two asks of a copy", dict(roster=rig.roster(copy_poll_s=None))),
            ("no program for the pins", dict(roster=rig.roster(pins=None))),
            ("pins with a key too many",
             dict(roster=rig.roster(pins=dict(rig.default()["pins"], dry=True)))),
            ("a pins' program that is one string",
             dict(roster=rig.roster(pins={"command": rig.pins, "same": []}))),
            ("a pins' program found on PATH and not at a path",
             dict(roster=rig.roster(pins={"command": ["press-pins"], "same": []}))),
            ("no command for the pins at all",
             dict(roster=rig.roster(pins={"command": [], "same": []}))),
            ("a pin in two repos that names no path",
             dict(roster=rig.roster(pins={"command": [rig.pins],
                                          "same": [{"repo": "two", "as": {"repo": "one", "path": "a"}}]}))),
            ("a pin in two repos that follows a repo the roster does not hold",
             dict(roster=rig.roster(pins={"command": [rig.pins], "same": [
                 {"repo": "two", "path": "a", "as": {"repo": "nine", "path": "a"}}]}))),
            ("a pin in two repos that is no entry", dict(roster=rig.roster(
                pins={"command": [rig.pins], "same": ["two:a=one:a"]}))),
            # What part 2 reads of the roster is held where the roster is loaded, so part 1
            # refuses it too: one roster, and a mistake in it stops at the first start.
            ("no wait for the gates", dict(roster=rig.roster(gates=None))),
            ("gates with a key too many", dict(roster=rig.roster(gates=dict(GATES, retries=3)))),
            ("gates with a key too few",
             dict(roster=rig.roster(gates={k: v for k, v in GATES.items() if k != "quiet_s"}))),
            ("a branch for the press that is a flag",
             dict(roster=rig.roster(gates=dict(GATES, branch="--force")))),
            ("the press's branch the branch a repo is read at",
             dict(roster=rig.roster(gates=dict(GATES, branch="main")))),
            ("a wait for the gates that is not a number",
             dict(roster=rig.roster(gates=dict(GATES, ceiling_s="3h")))),
            ("an update that may not be taken once",
             dict(roster=rig.roster(gates=dict(GATES, rounds=0)))),
            ("a repo with no token that merges", dict(roster=rig.roster(repos={
                name: {k: v for k, v in repo.items() if k != "merge_token_file"}
                for name, repo in rig.default()["repos"].items()}))),
            ("a token that merges at no absolute path", dict(roster=rig.roster(repos={
                name: dict(repo, merge_token_file="token")
                for name, repo in rig.default()["repos"].items()}))),
            ("a GitLab's API at an address with an option on it", dict(roster=rig.roster(repos={
                name: dict(repo, api="https://forge.example/api/v4 --insecure")
                for name, repo in rig.default()["repos"].items()}))),
            ("a GitLab's API that is no http address", dict(roster=rig.roster(repos={
                name: dict(repo, api="file:///etc")
                for name, repo in rig.default()["repos"].items()}))),
            ("a project that is one word", dict(roster=rig.roster(repos={
                name: dict(repo, project=name)
                for name, repo in rig.default()["repos"].items()}))),
            ("a project an address would read as more", dict(roster=rig.roster(repos={
                name: dict(repo, project="group/%s?x=1" % name)
                for name, repo in rig.default()["repos"].items()}))),
            ("no word on how far part 2 walks", dict(roster=rig.roster(through=None))),
            ("a walk to a station that is not built", dict(roster=rig.roster(through="live"))),
            ("a walk that stops before the gates", dict(roster=rig.roster(through="take"))),
            ("no settings for the merge", dict(roster=rig.roster(merge=None))),
            ("a merge with a key too many", dict(roster=rig.roster(merge=dict(MERGE, retries=3)))),
            ("a wait at the merge that is not a number",
             dict(roster=rig.roster(merge=dict(MERGE, away_s="15m")))),
            ("a lift of two lines", dict(roster=rig.roster(merge=dict(MERGE, lift="a\nb")))),
            ("a lift that is no line", dict(roster=rig.roster(merge=dict(MERGE, lift="")))),
            ("a repo that does not say how its main stands open", dict(roster=rig.roster(repos={
                name: {k: v for k, v in repo.items() if k != "open"}
                for name, repo in rig.default()["repos"].items()}))),
            ("an open main nobody may merge into", dict(roster=rig.roster(repos={
                name: dict(repo, open={"push": 0, "merge": 0})
                for name, repo in rig.default()["repos"].items()}))),
            ("an open main at a level GitLab does not have", dict(roster=rig.roster(repos={
                name: dict(repo, open={"push": 20, "merge": 40})
                for name, repo in rig.default()["repos"].items()}))),
            ("an open main with a key too many", dict(roster=rig.roster(repos={
                name: dict(repo, open={"push": 40, "merge": 40, "force": True})
                for name, repo in rig.default()["repos"].items()}))),
            ("an open main whose level is a word", dict(roster=rig.roster(repos={
                name: dict(repo, open={"push": "maintainer", "merge": 40})
                for name, repo in rig.default()["repos"].items()}))),
            ("no settings for the read of the boxes", dict(roster=rig.roster(stage=None))),
            ("a read of the boxes with a key too many",
             dict(roster=rig.roster(stage=dict(STAGE, retries=3)))),
            ("a read of the boxes with a key too few",
             dict(roster=rig.roster(stage={k: v for k, v in STAGE.items() if k != "tries"}))),
            ("a wait for the boxes that is not a number",
             dict(roster=rig.roster(stage=dict(STAGE, ceiling_s="5h")))),
            ("a box held at no failed try", dict(roster=rig.roster(stage=dict(STAGE, tries=0)))),
            ("an ask of a box that may take no time",
             dict(roster=rig.roster(stage=dict(STAGE, ask_s=0)))),
            ("a command for the boxes of two lines",
             dict(roster=rig.roster(stage=dict(STAGE, boxes="a\nb")))),
            ("no bound for a run's builds", dict(roster=rig.roster(build_ceiling_s=None))),
            ("a bound for a run's builds that is not a number",
             dict(roster=rig.roster(build_ceiling_s="6h"))),
            ("a repo that does not say whether its boxes wait for its gate on main",
             dict(roster=rig.roster(repos={
                 name: {k: v for k, v in repo.items() if k != "gated_main"}
                 for name, repo in rig.default()["repos"].items()}))),
            ("a gate on main that is a word", dict(roster=rig.roster(repos={
                name: dict(repo, gated_main="yes")
                for name, repo in rig.default()["repos"].items()}))),
            ("a box with no lane", dict(roster=rig.roster(boxes=[
                {k: v for k, v in box.items() if k != "lane"} for box in rig.default()["boxes"]]))),
            ("a lane that is one string", dict(roster=rig.roster(boxes=[
                dict(box, lane="ssh box status") for box in rig.default()["boxes"]]))),
            ("a lane found on PATH and not at a path", dict(roster=rig.roster(boxes=[
                dict(box, lane=["ssh", "box", "status"]) for box in rig.default()["boxes"]]))),
            ("a lane with an empty word", dict(roster=rig.roster(boxes=[
                dict(box, lane=[rig.lane, ""]) for box in rig.default()["boxes"]]))),
            ("a box with no word on its reboot", dict(roster=rig.roster(boxes=[
                {k: v for k, v in box.items() if k != "reboot"} for box in rig.default()["boxes"]]))),
            ("a reboot that is one string", dict(roster=rig.roster(boxes=[
                dict(box, reboot="ssh box reboot") for box in rig.default()["boxes"]]))),
            ("a reboot found on PATH and not at a path", dict(roster=rig.roster(boxes=[
                dict(box, reboot=["ssh", "box", "reboot"]) for box in rig.default()["boxes"]]))),
            ("a reboot that is an empty list", dict(roster=rig.roster(boxes=[
                dict(box, reboot=[]) for box in rig.default()["boxes"]]))),
        ]
        for label, how in cases:
            with self.subTest(label):
                p = rig.start(**how)
                self.assertEqual(p.returncode, 2, label + ": " + p.stdout + p.stderr)
                self.assertIn("refused:", p.stderr)
                self.assertIn("usage: press-prepare --roster FILE", p.stderr)
                self.assertFalse(os.path.exists(rig.state), label)
                self.assertFalse(os.path.exists(os.path.join(rig.tmp, "a state")), label)

    # -- crashed, stopped, died ----------------------------------------------------------

    def test_a_crash_is_in_the_record_and_fails_the_start(self):
        rig = self.rig
        mod = load_program()

        def boom(*_args):
            raise RuntimeError("the store is gone")
        mod.build_box = boom
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        try:
            code = mod.main(["--roster", rig.roster()])
        finally:
            os.environ.clear()
            os.environ.update(old)
        rec = rig.record()
        self.assertEqual(code, 1)
        self.assertEqual(rec["outcome"], "crashed")
        self.assertEqual(rec["why"], ["RuntimeError: the store is gone"])
        self.assertIsNotNone(rec["ended"])
        self.assertEqual(rec["boxes"]["a"]["state"], "building")
        # The walk says where: the box it was building, bad, and nothing after it walked.
        self.assertEqual([(act["id"], act["st"], act.get("failed")) for act in rec["walk"]],
                         [("repos", "done", None), ("moves", "done", None),
                          ("build-a", "bad", "crashed"), ("build-b", "wait", None),
                          ("build-c", "wait", None), ("views", "wait", None)])
        self.assertEqual(rig.status()["walk"]["point"], "build-a")
        status = rig.status()
        self.assertEqual((status["newest"]["outcome"], status["finished"]["why"]),
                         ("crashed", ["RuntimeError: the store is gone"]))
        self.assertIsNone(status["prepared"])
        self.assertIsNone(status["process"])

    def test_a_stop_is_in_the_record_ends_the_build_and_fails_the_start(self):
        rig = self.rig
        rig.plan(sleep={"b": 60})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.record()["boxes"]["b"]["state"] == "building")
        rig.wait_for(lambda: len(rig.nix_calls()) == 2)
        # In flight, the status says so and names the run's own process: a reader that asks
        # whether that process is alive is answered yes.
        mod = load_program()
        flying = rig.status()
        self.assertEqual((flying["newest"]["id"], flying["newest"]["outcome"], flying["newest"]["ended"]),
                         (rig.runs()[-1], "running", None))
        self.assertIsNone(flying["finished"])
        self.assertIsNone(flying["prepared"])
        self.assertEqual(flying["process"]["pid"], proc.pid)
        self.assertTrue(mod.alive(flying["process"]))
        began = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        # It ended its nix build and did not sit out the 60 s that build had left.
        self.assertLess(time.monotonic() - began, 20)
        rec = rig.record()
        self.assertEqual(proc.returncode, 1, out)
        self.assertEqual(rec["outcome"], "stopped")
        self.assertEqual(rec["why"], ["stopped by SIGTERM"])
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["built", "building", "pending"])
        # A run that was stopped wrote its own ending into the status, and its process is gone
        # from it.
        status = rig.status()
        self.assertEqual((status["newest"]["outcome"], status["newest"]["why"], status["newest"]["ended"]),
                         ("stopped", ["stopped by SIGTERM"], rec["ended"]))
        self.assertEqual(status["finished"], status["newest"])
        self.assertIsNone(status["process"])
        self.assertFalse(mod.alive(flying["process"]))

    def test_a_run_that_was_killed_is_recorded_as_died_by_the_next_start_which_runs(self):
        rig = self.rig
        rig.plan(sleep={"a": 3})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.record()["boxes"]["a"]["state"] == "building")
        rig.wait_for(lambda: len(rig.nix_calls()) == 1)
        proc.kill()
        proc.communicate(timeout=30)
        killed = rig.runs()[-1]
        self.assertEqual(rig.record(killed)["outcome"], "running")
        # The status still says `running`, as the record does — and a reader is not taken in:
        # the process it names is gone.
        mod = load_program()
        left = rig.status()
        self.assertEqual((left["newest"]["id"], left["newest"]["outcome"]), (killed, "running"))
        self.assertEqual(left["process"]["pid"], proc.pid)
        self.assertFalse(mod.alive(left["process"]))
        rig.plan()
        time.sleep(1.1)  # a run is named by its second
        # The killed run's nix is still alive here, and holds no lock: this start is not refused.
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(rig.runs()), 2)
        self.assertEqual(rig.record(killed)["outcome"], "died")
        self.assertIn("ended without writing its outcome", rig.record(killed)["why"][0])
        # Its record's walk says where it died too, for whoever reads the kept run.
        self.assertEqual([(act["st"], act.get("failed")) for act in rig.record(killed)["walk"]][:4],
                         [("done", None), ("done", None), ("bad", "ended without a word"),
                          ("wait", None)])
        self.assertEqual(rig.record()["outcome"], "prepared")
        self.assertIn("run %s: found still `running`" % killed, p.stdout)
        status = rig.status()
        self.assertEqual((status["newest"]["id"], status["newest"]["outcome"]),
                         (rig.runs()[-1], "prepared"))
        self.assertEqual(status["prepared"], status["newest"])
        self.assertIsNone(status["process"])

    def test_a_record_that_cannot_be_read_is_left_and_said(self):
        rig = self.rig
        os.makedirs(os.path.join(rig.state, "runs", "20200101T000000Z"))
        with open(os.path.join(rig.state, "runs", "20200101T000000Z", "record.json"), "w") as f:
            f.write("{half a rec")
        p = rig.start(rig.roster(keep_days=9999))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("run 20200101T000000Z: its record was not read", p.stdout)
        with open(os.path.join(rig.state, "runs", "20200101T000000Z", "record.json")) as f:
            self.assertEqual(f.read(), "{half a rec")

    # -- the status ----------------------------------------------------------------------

    def test_a_process_is_named_so_that_no_later_one_is_taken_for_it(self):
        mod = load_program()
        me = mod.process_of(os.getpid())
        # This box says all three, here as on msa2: without them a reader could tell nothing.
        self.assertEqual(sorted(me), ["boot", "pid", "ticks"])
        self.assertEqual(me["pid"], os.getpid())
        self.assertTrue(me["boot"])
        self.assertTrue(mod.alive(me))
        # The same pid started at another tick, or in another boot, is another process.
        self.assertFalse(mod.alive(dict(me, ticks=me["ticks"] + 1)))
        self.assertFalse(mod.alive(dict(me, boot="another-boot")))
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        self.assertIsNone(mod.process_of(gone.pid))
        for no_name in (None, {}, "4242", {"pid": True}, {"pid": 0}, {"pid": gone.pid},
                        {"boot": me["boot"], "pid": str(me["pid"]), "ticks": me["ticks"]}):
            self.assertFalse(mod.alive(no_name), repr(no_name))

    def test_a_record_that_cannot_be_read_is_in_the_status_and_never_passed_over(self):
        rig = self.rig
        mod = load_program()
        runs = os.path.join(rig.state, "runs")

        def leave(run_id, text):
            os.makedirs(os.path.join(runs, run_id))
            if text is not None:
                with open(os.path.join(runs, run_id, "record.json"), "w") as f:
                    f.write(text)

        leave("20200101T000000Z", json.dumps({"outcome": "prepared", "ended": "2020-01-01T00:01:00Z"}))
        leave("20200102T000000Z", "{half a rec")
        leave("20200103T000000Z", None)                                # a start that wrote no record
        leave("20209940T000000Z", json.dumps({"outcome": "prepared"}))  # a name that is no moment
        leave("notes", json.dumps({"outcome": "prepared"}))
        me = mod.process_of(os.getpid())
        mod.write_status(rig.state, me)
        status = rig.status()
        self.assertEqual((status["newest"]["id"], status["newest"]["outcome"]),
                         ("20200102T000000Z", "unread"))
        self.assertIn("its record was not read", status["newest"]["why"][0])
        self.assertEqual(status["finished"], status["newest"])
        self.assertEqual(status["prepared"],
                         {"id": "20200101T000000Z", "started": "2020-01-01T00:00:00Z",
                          "ended": "2020-01-01T00:01:00Z", "outcome": "prepared", "why": []})
        # No run is in flight, so no process is named, whatever the caller handed over.
        self.assertIsNone(status["process"])
        # A record that names no outcome is as unread as one that is no record.
        leave("20200104T000000Z", json.dumps({"schema": "press-prepared/v2"}))
        mod.write_status(rig.state)
        self.assertEqual((rig.status()["newest"]["id"], rig.status()["newest"]["outcome"]),
                         ("20200104T000000Z", "unread"))
        # A run in flight is the newest, and what had ended before it is still said beside it.
        leave("20200105T000000Z", json.dumps({"outcome": "running", "why": []}))
        mod.write_status(rig.state, me)
        status = rig.status()
        self.assertEqual((status["newest"]["id"], status["newest"]["outcome"]),
                         ("20200105T000000Z", "running"))
        self.assertEqual((status["finished"]["id"], status["finished"]["outcome"]),
                         ("20200104T000000Z", "unread"))
        self.assertEqual(status["prepared"]["id"], "20200101T000000Z")
        self.assertEqual(status["process"], me)

    # -- what is kept --------------------------------------------------------------------

    def test_runs_older_than_the_days_kept_go_with_their_refs_and_younger_ones_stay(self):
        rig = self.rig
        rig.start()
        first = rig.runs()[-1]
        old_prepared = rig.old_run(9, "prepared")
        old_failed = rig.old_run(8, "not prepared")
        young = rig.old_run(3, "not prepared")
        os.makedirs(os.path.join(rig.state, "runs", "notes"))
        time.sleep(1.1)  # a run is named by its second
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        new = rig.runs()[-1]
        self.assertEqual(rig.runs(), sorted([young, first, new]))
        self.assertEqual(rig.entries()[-1], "notes")
        for name in ("one", "two"):
            self.assertEqual(sorted(ref.split()[0] for ref in rig.refs(name)),
                             sorted("refs/prepared/" + run for run in (young, first, new)))
        self.assertIn("run %s deleted — older than 7 days" % old_prepared, p.stdout)
        self.assertIn("run %s deleted — older than 7 days" % old_failed, p.stdout)
        self.assertIn("notes under", p.stdout)

    def test_the_newest_prepared_run_stays_whatever_its_age(self):
        rig = self.rig
        rig.start()
        shutil.rmtree(os.path.join(rig.state, "runs", rig.runs()[-1]))
        older = rig.old_run(30, "prepared")
        newest = rig.old_run(20, "prepared")
        rig.plan(fail=["a"])
        time.sleep(1.1)  # a run is named by its second
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record()["outcome"], "not prepared")
        self.assertEqual(rig.runs(), sorted([newest, rig.record()["id"]]))
        self.assertNotIn(older, rig.runs())
        # The status keeps the two apart: the run that just ended is not prepared and says why,
        # and the update a later part would take is the older one — whose start is read off its
        # name, since its record is from before records carried the time.
        status = rig.status()
        self.assertEqual((status["finished"]["id"], status["finished"]["outcome"]),
                         (rig.record()["id"], "not prepared"))
        self.assertEqual(status["finished"]["why"], rig.record()["why"])
        self.assertEqual(status["newest"], status["finished"])
        self.assertEqual((status["prepared"]["id"], status["prepared"]["outcome"], status["prepared"]["ended"]),
                         (newest, "prepared", None))
        self.assertEqual(status["prepared"]["started"],
                         "%s-%s-%sT%s:%s:%sZ" % (newest[0:4], newest[4:6], newest[6:8],
                                                 newest[9:11], newest[11:13], newest[13:15]))
        # The first run's folder was deleted by hand above; its ref went with this run's sweep.
        self.assertEqual(sorted(ref.split()[0] for ref in rig.refs("one")),
                         sorted("refs/prepared/" + run for run in (newest, rig.record()["id"])))


if __name__ == "__main__":
    unittest.main(verbosity=2)
