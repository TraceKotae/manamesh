#!/usr/bin/env python3
"""press-prepare — the press's part 1 (ADR-0102), its first piece: msa2 reads each repo's
`main`, builds every box's system from it, and keeps the run.

    press-prepare --roster FILE

FILE is the roster the NixOS module renders (hosts/msa2/press.nix, from press/roster.nix): the
repos to read, each with a read-only token, and the boxes to build, in the press's order. This
program names no repo and no box.

WHAT A RUN LEAVES. One folder per run under <state>/runs, named by the run's start in UTC
(20261115T064500Z — a day can hold several runs):
    record.json     the run's record, renamed into place after every step
    systems/<box>   the system built for that box: the out-link, which is its GC root
    logs/<box>.log  what nix said while it built
and under <state>/repos one bare mirror per repo, where refs/prepared/<run> keeps the commit a
run built from for as long as the run is kept.

A record that says `prepared` is a prepared update (ADR-0102's amendments of 2026-11-14): per
repo a commit, per box the system built from it. `base` is the tip of `main` as it was read
and `commit` is what was built. They are the same until part 1 decides what moves; from then on
`commit` is part 1's own, on top of `base`. A commit and its system paths hold for that `base`
alone: once a repo's `main` has moved, the same moves go onto the new tip and give another
commit and other paths, so a prepared update is known by its run and by what it moves.

HOW A RUN ENDS — each ending is the record's `outcome`:
    prepared      every repo read and every system built                          exit 0
    not prepared  a repo was not read or a system did not build: `why` names each
                  one, and every other repo and box was still done                exit 0
    crashed       the program met something it has no name for                    exit 1
    stopped       it was told to stop (SIGTERM, SIGINT)                           exit 1
    died          it ended without a word: written by the NEXT start, which finds
                  the record still `running`
A start while a run is in flight is refused by name, writes nothing and exits 0. An argument or
a roster this program does not understand is refused before anything is read or written, exit 2.

Exit 0 for a run that is not prepared is on purpose: nothing is broken on msa2 that day, and a
failed unit pages through hosts_msa2. Until part 1 has a timer and a Gatus row of its own
([[press-on-its-timer]]) a hand starts each run, and that hand reads the record.

WHY THE BUILD HAS NO WATCHDOG OF ITS OWN. `manamesh-follow` (modules/follow) ends a download
that brings its unit under 1 MiB in ten minutes, which is every compile: it would stop a
healthy build. So `nix build` runs bare. A dead download from a cache is Nix's own to end
(`stalled-download-timeout`, 300 s, five tries); a build that hangs is ended by the unit's
TimeoutStartSec. What has no signal of its own is an image that a build fetches and that
trickles: only that ceiling bounds it.
"""
import datetime
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import traceback
import urllib.parse

SCHEMA = "press-prepared/v1"
ROSTER_SCHEMA = "press-roster/v1"
TAG = "[press-prepare]"
USAGE = "usage: press-prepare --roster FILE"
ID_FMT = "%Y%m%dT%H%M%SZ"
ID_RE = re.compile(r"^\d{8}T\d{6}Z$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
ATTR_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.'-]*$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
UTC = datetime.timezone.utc

ROSTER_KEYS = {"schema", "state_dir", "keep_days", "cores", "fetch_retries", "fetch_wait_s",
               "repos", "boxes"}
REPO_KEYS = {"url", "branch", "token_user_file", "token_file"}
BOX_KEYS = {"name", "repo", "attr"}


class Refusal(Exception):
    """An argument or a roster this program does not understand: exit 2, nothing touched."""


class Unread(Exception):
    """A repo could not be read; the message is the reason the record carries."""


class Stopped(Exception):
    """SIGTERM or SIGINT arrived."""


def say(msg):
    print("%s %s" % (TAG, msg), flush=True)


def clip(text, n=400):
    """One line, sized for the sentence a record or a row carries."""
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def now():
    return datetime.datetime.now(UTC).replace(microsecond=0)


def iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- the roster

def parse_args(argv):
    if len(argv) != 2 or argv[0] != "--roster":
        raise Refusal("it takes --roster FILE and nothing else, not: %s"
                      % (" ".join(argv) or "(no argument)"))
    return argv[1]


def _is_int(value, least):
    return isinstance(value, int) and not isinstance(value, bool) and value >= least


def load_roster(path):
    """The roster, or a Refusal that says what is wrong with it. An unknown key is refused too:
    a doctored roster with a typo must never run as if the line were not there."""
    try:
        with open(path) as f:
            roster = json.load(f)
    except (OSError, ValueError) as e:
        raise Refusal("the roster %s was not read: %s" % (path, e))
    if not isinstance(roster, dict) or roster.get("schema") != ROSTER_SCHEMA:
        raise Refusal("the roster %s is not a %s" % (path, ROSTER_SCHEMA))
    if set(roster) != ROSTER_KEYS:
        raise Refusal("the roster's keys are not the ones this program reads: %s"
                      % ", ".join(sorted(set(roster) ^ ROSTER_KEYS)))
    if not (isinstance(roster["state_dir"], str) and os.path.isabs(roster["state_dir"])):
        raise Refusal("state_dir is not an absolute path")
    for key, least in (("keep_days", 1), ("cores", 1), ("fetch_retries", 0), ("fetch_wait_s", 0)):
        if not _is_int(roster[key], least):
            raise Refusal("%s is not a whole number of at least %d" % (key, least))
    repos, boxes = roster["repos"], roster["boxes"]
    if not isinstance(repos, dict) or not repos:
        raise Refusal("the roster names no repo")
    for name, repo in repos.items():
        if not NAME_RE.match(name) or not isinstance(repo, dict) or set(repo) != REPO_KEYS:
            raise Refusal("repo %r is not {%s}" % (name, ", ".join(sorted(REPO_KEYS))))
        if not (isinstance(repo["url"], str) and repo["url"]):
            raise Refusal("repo %s has no url" % name)
        if not (isinstance(repo["branch"], str) and BRANCH_RE.match(repo["branch"])):
            raise Refusal("repo %s names no branch this program can read" % name)
        for key in ("token_user_file", "token_file"):
            if not (isinstance(repo[key], str) and os.path.isabs(repo[key])):
                raise Refusal("repo %s: %s is not an absolute path" % (name, key))
    if not isinstance(boxes, list) or not boxes:
        raise Refusal("the roster names no box")
    seen = set()
    for box in boxes:
        if not isinstance(box, dict) or set(box) != BOX_KEYS:
            raise Refusal("a box is not {%s}: %r" % (", ".join(sorted(BOX_KEYS)), box))
        if not (isinstance(box["name"], str) and NAME_RE.match(box["name"])):
            raise Refusal("a box has no name this program can use: %r" % (box["name"],))
        if box["name"] in seen:
            raise Refusal("box %s is named twice" % box["name"])
        seen.add(box["name"])
        if box["repo"] not in repos:
            raise Refusal("box %s names a repo the roster does not hold: %r"
                          % (box["name"], box["repo"]))
        if not (isinstance(box["attr"], str) and ATTR_RE.match(box["attr"])):
            raise Refusal("box %s names no flake attribute this program can build" % box["name"])
    return roster


# ---------------------------------------------------------------- the record

def write_record(run_dir, rec):
    """Renamed into place, so a reader never sees half a record."""
    tmp = os.path.join(run_dir, "record.json.tmp")
    with open(tmp, "w") as f:
        json.dump(rec, f, indent=1)
        f.write("\n")
    os.replace(tmp, os.path.join(run_dir, "record.json"))


def read_outcome(run_dir):
    """A run's outcome, or None when its record cannot be read — never a guess."""
    try:
        with open(os.path.join(run_dir, "record.json")) as f:
            return json.load(f).get("outcome")
    except (OSError, ValueError, AttributeError):
        return None


def sweep_dead(runs_dir):
    """A record still `running` while this start holds the lock is a run that ended without a
    word — killed, or the box went down under it. Say so in its record, where a reader looks."""
    for run_id in sorted(os.listdir(runs_dir)):
        run_dir = os.path.join(runs_dir, run_id)
        path = os.path.join(run_dir, "record.json")
        if not os.path.exists(path):
            continue  # a start that never wrote a record: nothing to correct, the age takes it
        try:
            with open(path) as f:
                rec = json.load(f)
            running = rec.get("outcome") == "running"
        except (OSError, ValueError, AttributeError) as e:
            say("run %s: its record was not read (%s) — left as it is" % (run_id, clip(e, 120)))
            continue
        if running:
            rec["outcome"] = "died"
            rec["why"] = ["the run ended without writing its outcome — killed, or the box went "
                          "down under it; found by the next start"]
            write_record(run_dir, rec)
            say("run %s: found still `running` with nothing running — recorded as died" % run_id)


# ---------------------------------------------------------------- git

def git_env():
    """Neither root's own git config nor the system's may answer for a repo or rewrite its
    address: the token the roster names is the one credential a read uses."""
    env = dict(os.environ)
    env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    return env


def credential_helper(repo):
    """git runs the helper and reads what it prints, so the token reaches neither a command
    line nor the environment — only the two paths do (hosts/msa2/nixcache.nix's idiom)."""
    return '!f() { echo "username=$(cat %s)"; echo "password=$(cat %s)"; }; f' % (
        shlex.quote(repo["token_user_file"]), shlex.quote(repo["token_file"]))


def run_git(args, mirror=None, repo=None):
    cmd = ["git"]
    if repo is not None:
        # The empty value clears every helper that came before it; then the one helper.
        cmd += ["-c", "credential.helper=", "-c", "credential.helper=" + credential_helper(repo)]
    if mirror is not None:
        cmd += ["--git-dir", mirror]
    p = subprocess.run(cmd + args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       errors="replace", env=git_env())
    return p.returncode, p.stdout, p.stderr


def read_repo(state, name, repo, retries, wait_s):
    """Fetch the repo's branch into its mirror and return (mirror, tip). A read that fails
    waits out a dark forge, bounded: `retries` more tries, `wait_s` apart — the bound the
    hosts' own pulls wait (modules/deploy-pull/forge-retry.sh). Past it: Unread, by name."""
    mirror = os.path.join(state, "repos", name + ".git")
    if not os.path.exists(os.path.join(mirror, "HEAD")):
        rc, _, err = run_git(["-c", "init.defaultBranch=main", "init", "--quiet", "--bare", mirror])
        if rc != 0:
            raise Unread("its mirror on this box could not be made: %s" % clip(err, 200))
    branch = repo["branch"]
    fetch = ["fetch", "--quiet", "--no-tags", "--force", repo["url"],
             "+refs/heads/%s:refs/heads/%s" % (branch, branch)]
    failed = 0
    while True:
        rc, _, err = run_git(fetch, mirror=mirror, repo=repo)
        if rc == 0:
            break
        failed += 1
        if failed > retries:
            raise Unread("the fetch of %s failed %d times, %d s waited — %s"
                         % (branch, failed, retries * wait_s, clip(err, 240)))
        say("%s: fetch failed (%s) — again in %d s (%d/%d)"
            % (name, clip(err, 160), wait_s, failed, retries))
        time.sleep(wait_s)
    rc, out, _ = run_git(["rev-parse", "--verify", "--quiet", "refs/heads/%s^{commit}" % branch],
                         mirror=mirror)
    tip = out.strip()
    if rc != 0 or not COMMIT_RE.match(tip):
        raise Unread("the fetch ended well and left no %s in the mirror" % branch)
    return mirror, tip


def _source_of(spec):
    kind = spec.get("type")
    if kind in ("github", "gitlab", "sourcehut"):
        return "%s:%s/%s" % (kind, spec.get("owner"), spec.get("repo"))
    if spec.get("url"):
        return "%s+%s" % (kind, spec["url"]) if kind in ("git", "hg") else spec["url"]
    return kind


def lock_inputs(mirror, commit):
    """What the commit locks each of the flake's own inputs at, from its flake.lock: the
    revision, the ref the flake asks for (its release line) and where it comes from. Raises
    when the lock cannot be read that way; the caller records that it is unread."""
    rc, out, err = run_git(["show", "%s:flake.lock" % commit], mirror=mirror)
    if rc != 0:
        raise ValueError("flake.lock was not read at %s: %s" % (commit[:12], clip(err, 160)))
    lock = json.loads(out)
    nodes = lock["nodes"]
    root = nodes[lock["root"]]

    def node_of(ref, depth=0):
        if depth > 16:
            raise ValueError("an input follows itself")
        if isinstance(ref, str):
            return nodes[ref]
        node = root  # a list is a path of input names from the root: `follows`
        for step in ref:
            node = node_of(node["inputs"][step], depth + 1)
        return node

    found = {}
    for name in sorted(root.get("inputs", {})):
        node = node_of(root["inputs"][name])
        locked, original = node.get("locked", {}), node.get("original", {})
        found[name] = {"rev": locked.get("rev"), "ref": original.get("ref"),
                       "source": _source_of(original or locked)}
    return found


# ---------------------------------------------------------------- the build

def build_box(run_dir, box, mirror, commit, cores, child):
    """One `nix build` for one box, at the exact commit, out of the mirror — no checkout, so
    there is no tree to be dirty, and a clean tree at a commit is what gives a box and msa2 the
    same system path. One call per system: nix 2.34's scheduler holds memory that grows with
    what one call realises ([[host-nix-scheduler-memory]]). Returns (system, None) or
    (None, the reason)."""
    name = box["name"]
    link = os.path.join(run_dir, "systems", name)
    ref = "git+file://%s?rev=%s#%s" % (urllib.parse.quote(mirror), commit, box["attr"])
    # --no-update-lock-file: an input the commit's lock does not hold is a failure by name,
    # never a revision msa2 picks for itself that the box would not build from.
    cmd = ["nix", "build", ref, "--out-link", link, "--cores", str(cores),
           "--no-update-lock-file"]
    # What nix 2.34 says of a failure, read on 2026-11-14: `error: Cannot build '<drv>'.` and,
    # on the next line, `Reason: builder failed with exit code 1.` — once for the derivation
    # that broke and once more for each that needed it, the system last. An evaluation's
    # failure is one `error:` line under a trace whose own first line is a bare `error:`.
    errors, after_error = [], False
    with open(os.path.join(run_dir, "logs", name + ".log"), "ab") as log:
        log.write(("$ %s\n" % " ".join(shlex.quote(c) for c in cmd)).encode())
        log.flush()
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        child["proc"] = proc
        for raw in proc.stdout:
            # nix fetches the commit out of the mirror with git, and git redraws its progress
            # on one line with carriage returns: the first run's log for one box held 404 of
            # them, in lines of up to 5 KB (2026-11-14). The last state of a line is the line.
            raw = raw.rstrip(b"\r\n").rsplit(b"\r", 1)[-1] + b"\n"
            log.write(raw)
            log.flush()
            line = raw.decode("utf-8", "replace").rstrip()
            print("[%s] %s" % (name, line), flush=True)
            text = line.strip()
            if text.startswith("error:") and len(text) > len("error:"):
                errors.append(text)
                after_error = True
                continue
            if after_error and text.startswith("Reason:"):
                errors[-1] += " " + text
            after_error = False
        rc = proc.wait()
        child["proc"] = None
    system = os.path.realpath(link) if os.path.islink(link) else None
    if rc == 0 and system and os.path.exists(system):
        return system, None
    if rc == 0:
        return None, "nix build ended well and left no system at %s" % link
    if errors:
        # The first names the cause, the last what it cost; between them is the trace.
        return None, errors[0] if errors[0] == errors[-1] else "%s — %s" % (errors[0], errors[-1])
    return None, "nix build exited %d and named no error" % rc


def end_child(child):
    proc = child.get("proc")
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


# ---------------------------------------------------------------- what is kept

def prune(state, keep_days, current, when):
    """Runs older than keep_days go, with their roots (the out-links) and the refs that kept
    their commits. Two stay whatever their age: the run that just ended, and the newest one
    that is prepared — so msa2's store never loses the last set that built to the weekly
    collection, and whether a later part may still take a run that old is that part's rule."""
    runs_dir = os.path.join(state, "runs")
    outcomes = {}
    for run_id in sorted(os.listdir(runs_dir)):
        if not ID_RE.match(run_id):
            say("%s under %s is no run of this program's — left as it is" % (run_id, runs_dir))
            continue
        outcomes[run_id] = read_outcome(os.path.join(runs_dir, run_id))
    prepared = [run_id for run_id, outcome in outcomes.items() if outcome == "prepared"]
    newest_prepared = max(prepared) if prepared else None
    cutoff = when - datetime.timedelta(days=keep_days)
    for run_id in sorted(outcomes):
        started = datetime.datetime.strptime(run_id, ID_FMT).replace(tzinfo=UTC)
        if run_id in (current, newest_prepared) or started >= cutoff:
            continue
        shutil.rmtree(os.path.join(runs_dir, run_id))
        say("run %s deleted — older than %d days" % (run_id, keep_days))
    # A ref whose run is gone keeps nothing anybody will take: every mirror is swept, so one
    # left behind by a delete that died midway goes at the next run.
    repos_dir = os.path.join(state, "repos")
    for entry in sorted(os.listdir(repos_dir)):
        mirror = os.path.join(repos_dir, entry)
        if not os.path.exists(os.path.join(mirror, "HEAD")):
            continue
        rc, out, err = run_git(["for-each-ref", "--format=%(refname)", "refs/prepared/"],
                               mirror=mirror)
        if rc != 0:
            raise RuntimeError("%s: its refs were not listed: %s" % (entry, clip(err, 200)))
        for ref in out.split():
            if os.path.isdir(os.path.join(runs_dir, ref.rsplit("/", 1)[1])):
                continue
            rc, _, err = run_git(["update-ref", "-d", ref], mirror=mirror)
            if rc != 0:
                raise RuntimeError("%s: %s was not deleted: %s" % (entry, ref, clip(err, 200)))


# ---------------------------------------------------------------- a run

def prepare(roster, state, run_id, run_dir, rec, child):
    """Read every repo, build every box, and write the record after every step. A repo that
    cannot be read and a box that will not build are each named, and the rest go on."""
    mirrors = {}
    for name, repo in roster["repos"].items():
        entry = rec["repos"][name]
        say("%s: reading %s of %s" % (name, repo["branch"], repo["url"]))
        try:
            mirror, tip = read_repo(state, name, repo, roster["fetch_retries"],
                                    roster["fetch_wait_s"])
        except Unread as e:
            entry.update(read="unread", reason=clip(e))
            say("%s: unread — %s" % (name, entry["reason"]))
            write_record(run_dir, rec)
            continue
        # The ref is what keeps the commit in the mirror while the run is kept, and what lets
        # nix fetch it by its hash once it is no longer the branch's tip.
        rc, _, err = run_git(["update-ref", "refs/prepared/%s" % run_id, tip], mirror=mirror)
        if rc != 0:
            raise RuntimeError("%s: the run's ref was not written: %s" % (name, clip(err, 200)))
        entry.update(read="ok", base=tip, commit=tip)
        try:
            entry["inputs"] = lock_inputs(mirror, tip)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            entry["inputs_unread"] = clip("%s: %s" % (type(e).__name__, e), 200)
            say("%s: its lock's inputs are unread — %s" % (name, entry["inputs_unread"]))
        mirrors[name] = mirror
        say("%s: %s at %s" % (name, repo["branch"], tip))
        write_record(run_dir, rec)

    for box in roster["boxes"]:
        name = box["name"]
        entry = rec["boxes"][name]
        if box["repo"] not in mirrors:
            entry.update(state="skipped", reason="its repo, %s, was not read" % box["repo"])
            say("%s: skipped — %s" % (name, entry["reason"]))
            write_record(run_dir, rec)
            continue
        commit = rec["repos"][box["repo"]]["commit"]
        entry["state"] = "building"
        write_record(run_dir, rec)
        say("%s: building %s at %s" % (name, box["attr"], commit))
        began = time.monotonic()
        system, reason = build_box(run_dir, box, mirrors[box["repo"]], commit, roster["cores"],
                                   child)
        entry["seconds"] = int(time.monotonic() - began)
        if system:
            entry.update(state="built", system=system)
            say("%s: built %s in %d s" % (name, system, entry["seconds"]))
        else:
            entry.update(state="failed", reason=clip(reason))
            say("%s: will not build — %s" % (name, entry["reason"]))
        write_record(run_dir, rec)

    why = ["%s: unread — %s" % (name, entry["reason"])
           for name, entry in rec["repos"].items() if entry["read"] != "ok"]
    why += ["%s: will not build — %s" % (name, entry["reason"])
            for name, entry in rec["boxes"].items() if entry["state"] == "failed"]
    return why


def run(roster, state, lock_fd):
    runs_dir = os.path.join(state, "runs")
    started = now()
    run_id = started.strftime(ID_FMT)
    os.ftruncate(lock_fd, 0)
    os.pwrite(lock_fd, ("run %s, pid %d\n" % (run_id, os.getpid())).encode(), 0)
    sweep_dead(runs_dir)
    run_dir = os.path.join(runs_dir, run_id)
    os.makedirs(os.path.join(run_dir, "systems"))
    os.makedirs(os.path.join(run_dir, "logs"))
    rec = {
        "schema": SCHEMA, "id": run_id, "started": iso(started), "ended": None,
        "outcome": "running", "why": [],
        "repos": {name: {"url": repo["url"], "branch": repo["branch"], "read": "pending",
                         "reason": None, "base": None, "commit": None, "inputs": None}
                  for name, repo in roster["repos"].items()},
        "boxes": {box["name"]: {"repo": box["repo"], "attr": box["attr"], "state": "pending",
                                "system": None, "seconds": None, "reason": None,
                                "log": "logs/%s.log" % box["name"]}
                  for box in roster["boxes"]},
    }
    child = {"proc": None}
    code = 0
    try:
        write_record(run_dir, rec)
        say("run %s: started, kept in %s" % (run_id, run_dir))
        rec["why"] = prepare(roster, state, run_id, run_dir, rec, child)
        rec["outcome"] = "not prepared" if rec["why"] else "prepared"
    except Stopped as e:
        end_child(child)
        rec["outcome"], rec["why"], code = "stopped", ["stopped by %s" % e], 1
    except Exception as e:  # noqa: BLE001 — whatever it was, the record says the run ended on it
        end_child(child)
        traceback.print_exc()
        rec["outcome"], rec["why"], code = "crashed", [clip("%s: %s" % (type(e).__name__, e))], 1
    rec["ended"] = iso(now())
    write_record(run_dir, rec)
    say("run %s: %s%s" % (run_id, rec["outcome"],
                          " — " + "; ".join(rec["why"]) if rec["why"] else ""))
    if code == 0:
        try:
            prune(state, roster["keep_days"], run_id, started)
        except Exception as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
            traceback.print_exc()
            say("the old runs were not all deleted: %s" % clip("%s: %s" % (type(e).__name__, e)))
            return 1
    return code


def main(argv):
    try:
        roster = load_roster(parse_args(argv))
    except Refusal as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    state = roster["state_dir"]
    os.makedirs(os.path.join(state, "runs"), exist_ok=True)
    os.makedirs(os.path.join(state, "repos"), exist_ok=True)
    # The lock is the kernel's: it goes when this process does, however it ends, and no child
    # inherits it — so a run that died never holds the next one off.
    lock_fd = os.open(os.path.join(state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        holder = os.pread(lock_fd, 200, 0).decode("utf-8", "replace").strip()
        say("refused: a run is in flight (%s) — this start did nothing"
            % (holder or "it has not said which"))
        return 0
    return run(roster, state, lock_fd)


def _stop(signum, _frame):
    raise Stopped(signal.Signals(signum).name)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    sys.exit(main(sys.argv[1:]))
