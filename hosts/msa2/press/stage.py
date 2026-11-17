#!/usr/bin/env python3
"""press-stage — the press's part 2 (ADR-0102), as far as it is built: its first two
stations, `take` and `gates`. msa2 takes a prepared update — the newest, or the one a hand
names — reads each repo's `main` as it stands now, puts the update's moves onto it where it
has moved since and builds every box's system from the result once more. Then it pushes
each repo's commit to a branch of the press's own, opens a merge request in every repo,
waits for their gates, and stops. Nothing is merged, so no box is touched.

    press-stage --roster FILE --update RUN|newest

FILE is the roster part 1 is handed (hosts/msa2/press.nix): the same repos, boxes, state
folder and build lock, and for each repo its GitLab and the token that merges there. RUN is
the name of the run that prepared the update, `20261117T064500Z`; `newest` is the newest
run that ended prepared. This program names no repo, no box and no update.

WHAT IS BUILT, AND WHAT IS NOT. Part 2 is built along its walk, a session a station
(ADR-0102's amendments of 2026-11-17): take, the gates, the merge, every box's stage. These
are the first two. A run ends where the second ends, and so it never ends `staged`: its
outcome is `not staged`, with `taken` and `gated` beside it — whether each station made
what the next one takes. The wall's menu says `not built yet` of part 2 until the part is
whole ([[press-stage]]); a run is started by hand (the README, «A run of part 2»).

THE UPDATE IS TAKEN, NEVER DECIDED AGAIN (Daniel, 2026-11-14: «We explicitly use what part
1 delivered and not more»). A prepared update is one commit per repo, kept in msa2's bare
copy under refs/prepared/<run>, on top of the `main` part 1 read (`base`). This program
asks no source for a tip and walks no rule; what it takes is that commit:
    * `main` stands where it stood: the commit is part 1's own, hash for hash, and the
      systems part 1 built from it are the systems (`own`).
    * `main` has moved — the usual case, several times a day: the same moves go onto the
      new tip. git does it (Daniel, 2026-11-17: «lets keep it as simple as possible - git
      sounds good»): a three-way merge of the prepared commit onto today's tip, with the
      commit the update was prepared on as their common ancestor, in the bare copy and
      with no checkout (`git merge-tree --write-tree --merge-base`). The result is a commit
      of its own on today's tip, with part 1's message byte for byte — the stage marker in
      it — the roster's committer, and the date of the tip it sits on: the same update on
      the same `main` is the same commit, whoever makes it and whenever (`made`).
    * A landing changed the very lines the update moves (Daniel, 2026-11-14): git says so
      as a conflict and names the file, the prepared update is refused, and a new one is
      prepared (`clash`). A merge that went through is held to the same rule before it is
      believed: what the new commit changes on today's `main` must be, file by file and
      line by line, what the prepared commit changed on its own. So a landing that made
      one of the update's changes itself is a clash too — git merges two sides that made
      the same change without a word, and the update would no longer move what its record
      says it moves. The record's `again_reason` says which of the two it was.
A merged flake.lock is text git put together, not a lock Nix wrote. It is therefore read
back by meaning: every input the update moves stands at the update's revision, and every
other input where today's `main` has it. And each system is built with
--no-update-lock-file (prepare.py, `build_box`), under which Nix refuses a lock that does
not fit its flake.

THE GATES (Daniel's calls of 2026-11-17, [[pi-consolidation]] #41). What `take` made is
taken to the repos, and each repo's own gate judges it:
    * One branch, one merge request. Each repo's commit is pushed to the roster's
      `gates.branch` there — the press's own branch, pushed with force, with the token that
      merges — and one merge request is opened from it into `main`, titled as the commit
      is, unsquashed, its branch to go with its merge. A gate runs for a merge request and
      for nothing else, in all four repos, so the push alone starts none.
    * What an earlier run left is taken over first: a run that was killed cannot close what
      it opened, so before a repo's first push every open merge request from that branch is
      closed — its pipeline cancelled where it still runs — and the branch deleted. Every
      run's merge request is its own, and no verdict of another run's pipeline is read.
    * A verdict counts for the commit this run pushed and for no other, and is read off the
      merge request (gitlab.py, A GATE'S VERDICT): green when its pipeline passed, red when
      it ended any other way or one of its jobs has failed. One red gate ends the wait: the
      run names it, with its pipeline's address, and what the other gates had said by then.
    * `main` is read again before the push and at every read of the gates. When it has
      moved in any repo, the commit taken for that repo can no longer become its `main`: the
      run goes BACK TO `take` by itself — the same moves onto the new tip, every system
      built again — and pushes and waits again, `gates.rounds` times at most in all. A
      repo whose `main` stood keeps its commit, its merge request and its verdict.
    * A GitLab that does not answer is UNREAD and waited for, never red and never green. So
      is a `main` that could not be read. What bounds every wait is the same two numbers:
      `gates.quiet_s` with nothing running and nothing changing in any of the run's gates
      — a runner that is not there — and `gates.ceiling_s` from the first push, across
      every round. Past either the run ends by name.
    * Between runs nothing of the press is open on the repos. A run that ends without a
      merge — every run, until the merge is built — closes its merge requests and deletes
      its branches, cancelling a pipeline it leaves running; so does one that is stopped
      or crashes, as far as it gets in a few seconds. What it could not close it says, and
      the next start takes over. A gate stays readable at its pipeline's address.
msa2's build lock is held while a run builds and given back while it waits on gates, which
build nothing on this box: the cache builder does not wait an hour behind a waiting run.

WHAT A RUN LEAVES. One folder per run under <state>/runs-2, named by the run's start in
UTC — part 1's are under <state>/runs, and neither program lists the other's:
    record.json      the run's record, renamed into place after every step
    systems/<box>    the system built for that box: the out-link, which is its GC root
    logs/<box>.log   what nix said while it built
In each repo's bare copy, refs/taken/<run> keeps the commit the run took for as long as
the run is kept. <state>/status-2.json says where part 2 stands, in part 1's shape, and the
press's entry on the hub's feed carries the run's walk to the wall (feed.py).

THE RECORD, a `press-stage/v2`:
    update    the update that was taken: `run`, the run that prepared it; `asked`, the name
              the start was handed — a run's, or `newest`; when it was `prepared`, and its
              `moves` and `held` as part 1 counted them
    repos.<repo>: `prepared`, the `base` and `commit` of part 1's record; `base`, the tip
              of `main` as this run last read it; `moved`, whether that is another commit;
              `commit`, the commit this run took and pushed; `again` — `own`, `made`,
              `clash` or `unmade` — with `again_reason`, and for a clash the files in
              `clash`; `changed`, every file the commit changes. And of its gate:
              `pushed`, the commit it pushed to the press's branch there, and
              `pushed_at`, the second it did; `request`, its merge request — `iid`, `url`;
              `pipeline`, the one that judges the commit — `id`, `url`, `status`; `gate`
              — `pending`, `waiting`, `green`, `red`, `gone` or `unread` — with
              `gate_reason`, and `gate_s`, how long its verdict took from the push;
              `swept`, the merge requests of an earlier run it closed first; `tidied`,
              whether the run closed its merge request and deleted its branch when it
              ended, with `tidied_reason` where it could not
    boxes.<box>: `system`, what this run built; `prepared_system`, what part 1 built; and
              `same`, whether they are one path. From a commit of part 1's own they must
              be: the same commit gives the same system (measured 2026-11-14), and a box
              whose system is another is `failed`, by name. From a commit made again they
              differ wherever the system holds something a landing changed, and always on
              the boxes that stamp their commit into their system
    taken     whether `take` made what the next station takes: every repo's commit, and
              every box's system built from it
    gated     whether `gates` did: every repo's commit pushed and its gate green, on a
              `main` that stood through it. None for a run that never reached the gates
    rounds    how often the update was taken: 1 when no `main` moved under the run
    turned    each time a `main` moved under it: the `round`, the `repo`, the tip the run
              had read (`from`) and the one it found (`to`), and `where` — before the
              push, or under the gates
    detail    the run's sentence, which the wall says under the walk: which update it
              carries and, once it has ended, how — gated, and in which repos the commit was
              made again; not gated, or not taken, and why. The wall's band shows a part's
              sentence in place of a run's reasons (app/hub/site/app.js, `words`), so the
              reasons are in it
    walk      the run's stations (walk.py): `take` and `gates` are walked, the others
              wait. The one line the band has under a station is what it did and how long
              it took, in about 27 characters: `take` says how many systems it built and
              `gates` how many are green, and when one is bad the count or the kind first
              and the names after

HOW A RUN ENDS — the record's `outcome`:
    not staged   the only ending of a run that ended by itself while the part's later
                 stations are not built. `taken` and `gated` say how far it came, and
                 `why` what stood in the way — or, when it is gated, that the run stops
                 here                                                              exit 0
    crashed      the program met something it has no name for                      exit 1
    stopped      it was told to stop (SIGTERM, SIGINT)                             exit 1
    died         it ended without a word: written by the NEXT start
An update is taken whole or not at all: a repo that cannot be read, a clash, a commit that
cannot be made again and a box that will not build each leave it not taken, by name. Every
repo is read, and every clash named, before the first build: nothing is built from a part
of an update. And it is gated whole or not at all: a push or a merge request a GitLab
refuses, a red gate, a merge request another hand closed, a wait that ran out and a `main`
that moved once too often each leave it not gated, by name. Exit 0 for those is on
purpose, as it is for a run of part 1 that is not prepared: nothing is broken on msa2, and
a failed unit pages through hosts_msa2. Part 2 has no Gatus row (Daniel, 2026-08-18): what
says how a run ended is its last line, its record and the wall's band, which draws any run
that did not end `staged` in red for three minutes.

A START THAT IS REFUSED writes no record, starts no run and exits 0 (ADR-0102's amendment
of 2026-11-14: the refusal is the part's own, at its start, the same for the button, a
timer and a hand). The check is feed.py's (PART 2'S CHECK) — a part is running, the name
is no update's, the press is held, an update is staged, `main` is closed, nothing is
prepared, the named run is not kept or did not end prepared — and one more here, which
needs the roster: an update that was prepared for other repos or boxes than the press has
today. Not among them yet: the hosts' quiet hours, which are refused with the merge they
protect ([[press-merges-and-closes]]; Daniel, 2026-11-17).

IT BUILDS UNDER MSA2'S BUILD LOCK and the press's one lock, as part 1 does (prepare.py,
MSA2'S BUILD LOCK; feed.py): one build at a time on this box, and one part of the press.
While it runs, a start of part 1 is told `part 2 is running`.

WHAT IT SHARES WITH PART 1 is imported from prepare.py and not written twice: the roster,
the read of a repo, the build of a box, the build lock, the record's write, the sweep of
dead runs and the prune. What those say is said under this program's name.
"""
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed  # noqa: E402 — the press's lock, part 2's check, and the entry on the hub's feed
import gitlab  # noqa: E402 — what the press says to a GitLab, and a gate's verdict
import prepare  # noqa: E402 — what part 1 and this part do alike (the header's last paragraph)
import walk  # noqa: E402 — each part's stations, and the one way a walk moves

PART = 2
SCHEMA = "press-stage/v2"
TAG = "[press-stage]"
USAGE = "usage: press-stage --roster FILE --update RUN|newest"
# The two stations this program walks, by their names in walk.py's list of part 2.
STATION = "take"
GATES = "gates"
# Where a run's commit is kept in a repo's bare copy for as long as the run is kept.
REFS = "refs/taken/"
# How a run that ended by itself ends while the part's later stations are not built.
NOT_STAGED = "not staged"
# …and its one `why` when both stations made what the next one takes.
STOPS_HERE = ("the update is taken, pushed and gated — every gate is green on a main that stood "
              "— and nothing was merged: the run stops after `gates`, its merge requests closed; "
              "the merge and the boxes' stage are not built yet")
# The name a push signs in with. A GitLab takes any name beside a project's access token:
# the token is the credential.
PUSH_USER = "update-press"
# How long one push may take. And how long each call may take while a run that was stopped
# or crashed tidies the repos behind it: its unit gives it two minutes (hosts/msa2/press.nix),
# and four repos take four calls each at most.
PUSH_TIMEOUT_S = 300
LEAVE_TIMEOUT_S = 6
# How often a merge request's opening is tried: GitLab can answer one that lands a few
# hundred milliseconds after its branch's push with 400 (the old press, 2026-08-13).
OPEN_TRIES = 4

# What the shared functions say is said under this program's name.
prepare.TAG = TAG
clip, say, now, iso = prepare.clip, prepare.say, prepare.now, prepare.iso


class Refusal(Exception):
    """Arguments this program does not understand: exit 2, nothing touched."""


class Clash(Exception):
    """A landing changed what the update moves. `files` names where; `why` is the sentence
    the record carries — git's own conflict, or a merge that went through and is not the
    update (the header, THE UPDATE IS TAKEN)."""

    def __init__(self, files, merged=False):
        self.files = list(files)
        self.why = (("on today's main the update would no longer change what it changed when "
                     "it was prepared, in %s: a landing made part of the same change"
                     if merged else "a landing changed the lines the update moves in %s")
                    % (prepare._some(self.files) or "a file git did not name"))
        super().__init__(self.why)


class Unmade(Exception):
    """The update's commit could not be put onto today's main, or what was made is not the
    update. The message is the reason the record carries."""


class Ungated(Exception):
    """A repo's commit could not be taken to its home. The message is the reason the record
    carries."""


def parse_args(argv):
    if len(argv) != 4 or argv[0] != "--roster" or argv[2] != "--update":
        raise Refusal("it takes --roster FILE --update RUN|newest and nothing else, not: %s"
                      % (" ".join(argv) or "(no argument)"))
    return argv[1], argv[3]


# ---------------------------------------------------------------- git, in a bare copy

def git(mirror, args, fine=(0,), stdin=None, env=None, raw=False):
    """git in a repo's bare copy: (its exit, what it printed). An exit that is not among
    `fine` is Unmade, in git's own words — a question git could not answer is never taken
    for an answer. `stdin` is bytes handed to it; `raw` returns what it printed as bytes."""
    handed = {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
    p = subprocess.run(["git", "--git-dir", mirror] + list(args), capture_output=True,
                       env=dict(prepare.git_env(), **(env or {})), **handed)
    if p.returncode not in fine:
        said = (p.stderr or p.stdout).decode("utf-8", "replace")
        raise Unmade("git %s: %s" % (args[0], clip(said or "exit %d, and it said nothing"
                                                   % p.returncode, 200)))
    return p.returncode, p.stdout if raw else p.stdout.decode("utf-8", "replace")


def changed(mirror, before, after):
    """The files that differ between two commits or trees, by git's own word."""
    _, out = git(mirror, ["diff-tree", "-r", "--no-renames", "--name-only", "-z", before, after])
    return sorted(path for path in out.split("\0") if path)


def entries(mirror, rev, paths):
    """{path: (its mode, its content's name)} of these files at a commit or a tree, for the
    ones that are there."""
    found = {}
    if paths:
        _, out = git(mirror, ["ls-tree", "-z", rev, "--"] + list(paths))
        for row in out.split("\0"):
            if row:
                meta, path = row.split("\t", 1)
                mode, _kind, name = meta.split()
                found[path] = (mode, name)
    return found


def lines_changed(mirror, before, after, path):
    """What one file's change is made of: the lines it takes away and the lines it adds, in
    order, with nothing of where in the file they stand — or None for a change that is not
    one of lines (a file's mode, a file git reads as binary)."""
    _, out = git(mirror, ["diff-tree", "-p", "-U0", "--no-renames", before, after, "--", path])
    lines = out.split("\n")
    first = next((at for at, line in enumerate(lines) if line.startswith("@@")), None)
    if first is None:
        return None
    return [line for line in lines[first:] if not line.startswith("@@")]


def message_of(mirror, commit):
    """A commit's message, as the bytes git keeps: what follows the first empty line."""
    _, text = git(mirror, ["cat-file", "commit", commit], raw=True)
    return text.partition(b"\n\n")[2]


# ---------------------------------------------------------------- the update, on today's main

def not_the_same(mirror, was_base, was_commit, tip, tree, names):
    """The files in which the update, put onto today's `main`, does not change what it
    changed when it was prepared — none, when the moves are the same moves. `names` is what
    the prepared commit changes; `tree` is what git's merge made of it on `tip`. A file no
    landing touched must simply be the prepared commit's; one a landing touched too must
    take away and add the very same lines — which also names a file that only one of the
    two changes."""
    paths = sorted(set(names) | set(changed(mirror, tip, tree)))
    then, then_moved = entries(mirror, was_base, paths), entries(mirror, was_commit, paths)
    today, today_moved = entries(mirror, tip, paths), entries(mirror, tree, paths)
    differ = []
    for path in paths:
        if today.get(path) == then.get(path):
            same = today_moved.get(path) == then_moved.get(path)
        else:
            was = lines_changed(mirror, was_base, was_commit, path)
            same = was is not None and was == lines_changed(mirror, tip, tree, path)
        if not same:
            differ.append(path)
    return differ


def locked(mirror, rev):
    """What a commit's or a tree's flake.lock holds each of the flake's own inputs at: the
    whole of what it locks — the revision, its content's hash, when it was changed. An
    input that follows another is left out: it stands wherever that one does."""
    return {name: node["locked"] for name, node in prepare.lock_roots(
        json.loads(prepare.show(mirror, rev, "flake.lock"))).items() if node["own"]}


def _at(node):
    """Where a lock holds an input, in a sentence: its revision, cut short."""
    return (node.get("rev") or "no revision")[:12] if isinstance(node, dict) else "nothing"


def lock_holds(mirror, was_base, was_commit, tip, commit):
    """The lock of the commit made again, read back by what it means (the header): every
    input the update moves stands where the update moves it, and every other where today's
    `main` has it — else Unmade, by name. Held to the whole of what a lock says of an
    input, never to its revision alone: Nix itself takes a revision whose content hash is
    another's without a word, for as long as the store holds that content (measured with
    nix 2.34.9 on 2026-11-17: the README, «The same moves on today's `main`»)."""
    try:
        was, will, has, got = (locked(mirror, rev) for rev in (was_base, was_commit, tip, commit))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Unmade("a lock could not be read back: %s"
                     % clip("%s: %s" % (type(e).__name__, e), 200))
    for name in sorted(set(has) | set(got) | set(will)):
        moves = name in was and name in will and will[name] != was[name]
        want = will[name] if moves else has.get(name)
        have = got.get(name)
        if have != want:
            raise Unmade("the lock made again holds %s at %s%s, where %s %s"
                         % (name, _at(have),
                            " with another content hash" if _at(have) == _at(want) else "",
                            "the update moves it to" if moves else "today's main has it at",
                            _at(want)))


def take_commit(mirror, was_base, was_commit, tip, roster):
    """The commit this run takes for one repo (the header, THE UPDATE IS TAKEN): part 1's
    own where `main` stands where the update was prepared, else the same moves on today's
    tip. Returns (the commit, whether it is part 1's own, the files it changes). Clash when
    a landing changed what the update moves; Unmade when the commit could not be made, or
    what was made is not the update."""
    rc, _ = git(mirror, ["rev-parse", "--verify", "--quiet", was_commit + "^{commit}"], fine=(0, 1))
    if rc != 0:
        raise Unmade("msa2's copy of the repo does not hold the commit the update names (%s)"
                     % was_commit[:12])
    rc, parent = git(mirror, ["rev-parse", "--verify", "--quiet", was_commit + "^"], fine=(0, 1))
    if rc != 0 or parent.strip() != was_base:
        raise Unmade("the commit the update names (%s) does not sit on the main its record "
                     "names (%s)" % (was_commit[:12], was_base[:12]))
    body = message_of(mirror, was_commit)
    if roster["marker"].encode() not in body.split(b"\n"):
        # The line that makes a box stage a landing and not switch to it: without it the
        # merge of this commit would go live on every box at once.
        raise Unmade("the commit the update names (%s) does not carry the stage marker, `%s`, "
                     "as a line of its own" % (was_commit[:12], roster["marker"]))
    names = changed(mirror, was_base, was_commit)
    if tip == was_base:
        return was_commit, True, names
    rc, _ = git(mirror, ["merge-base", "--is-ancestor", was_base, tip], fine=(0, 1))
    if rc != 0:
        raise Unmade("today's main (%s) no longer holds the commit the update was prepared "
                     "on (%s): its history was rewritten" % (tip[:12], was_base[:12]))
    rc, out = git(mirror, ["merge-tree", "--write-tree", "--no-messages", "--name-only", "-z",
                           "--merge-base=" + was_base, tip, was_commit], fine=(0, 1))
    fields = [field for field in out.split("\0") if field]
    if rc == 1:
        raise Clash(sorted(set(fields[1:])))
    if not fields or not prepare.COMMIT_RE.match(fields[0]):
        raise Unmade("git merge-tree ended well and named no tree")
    tree = fields[0]
    differ = not_the_same(mirror, was_base, was_commit, tip, tree, names)
    if differ:
        raise Clash(differ, merged=True)
    when = "@%s +0000" % git(mirror, ["show", "-s", "--format=%ct", tip])[1].strip()
    who = roster["committer"]
    _, out = git(mirror, ["commit-tree", tree, "-p", tip, "-F", "-"], stdin=body,
                 env={"GIT_AUTHOR_NAME": who["name"], "GIT_AUTHOR_EMAIL": who["email"],
                      "GIT_COMMITTER_NAME": who["name"], "GIT_COMMITTER_EMAIL": who["email"],
                      "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})
    commit = out.strip()
    if not prepare.COMMIT_RE.match(commit):
        raise Unmade("git commit-tree ended well and named no commit")
    lock_holds(mirror, was_base, was_commit, tip, commit)
    return commit, False, names


# ---------------------------------------------------------------- the status, and the wall

def write_status(state, process=None):
    """Where part 2 stands, in one file and in part 1's shape (feed.py reads both alike),
    renamed into place: the run that started last and the newest that has ended, each with
    the update it carries, and the newest run's walk and sentence under that run's own
    name. `process` is the caller's own name while its run is in flight. A record that
    cannot be read is `unread` by name and counts as the newest and as ended."""
    runs_dir = feed.runs_path(state, PART)
    newest = finished = staged = acts = detail = None
    for run_id in sorted(os.listdir(runs_dir)):
        path = os.path.join(runs_dir, run_id, "record.json")
        if not prepare.ID_RE.match(run_id) or not os.path.exists(path):
            continue  # not a run of this program's, or a start that never wrote a record
        try:
            started = prepare.started_of(run_id)
        except ValueError:
            continue  # shaped like a run's name and no moment in time: not a run either
        entry = {"id": run_id, "started": started, "ended": None, "outcome": "unread",
                 "why": [], "update": None}
        acts = detail = None
        try:
            with open(path) as f:
                rec = json.load(f)
            outcome, why = rec.get("outcome"), rec.get("why") or []
            if not isinstance(outcome, str) or not isinstance(why, list):
                raise ValueError("it names no outcome this program wrote")
            update = rec.get("update") if isinstance(rec.get("update"), dict) else {}
            # When each of the three products of the update this run carries was made: the
            # first is part 1's, the second this part's once it is whole, the third part 3's.
            entry.update(outcome=outcome, why=[clip(line) for line in why], ended=rec.get("ended"),
                         update={"prepared": update.get("prepared"), "staged": None, "live": None})
            acts = prepare.walk_of(rec)
            detail = rec.get("detail") if isinstance(rec.get("detail"), str) else None
        except (OSError, ValueError, AttributeError) as e:
            entry["why"] = ["its record was not read: %s" % clip(e, 200)]
        newest = entry
        if entry["outcome"] != "running":
            finished = entry
        if entry["outcome"] == feed.PRODUCT[PART]:
            staged = entry
    in_flight = newest is not None and newest["outcome"] == "running"
    status = {"schema": feed.STATUS_SCHEMA, "written": iso(now()), "newest": newest,
              "finished": finished, "prepared": None, "staged": staged,
              "process": process if in_flight else None,
              "walk": ({"run": newest["id"], "point": walk.point(acts), "acts": acts,
                        "detail": detail}
                       if newest is not None and acts is not None else None)}
    tmp = feed.status_path(state, PART) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(status, f, indent=1)
        f.write("\n")
    os.replace(tmp, feed.status_path(state, PART))


# What a write of the status last said it could not do: said once, and again when the
# reason is another (prepare.py's rule for a run's writes for the wall).
_SAID = {"status": None}


def told(state, run_dir, rec, acts):
    """The run's walk has moved: write the record, then the status and the press's entry on
    the hub's feed, which carry the walk to the wall. The record is what a run stands on; a
    status or an entry that could not be written is said, and the run goes on."""
    rec["walk"] = acts
    prepare.write_record(run_dir, rec)
    try:
        write_status(state, prepare.process_of(os.getpid()))
        _SAID["status"] = None
    except prepare.Stopped:
        raise
    except Exception as e:  # noqa: BLE001 — the wall's picture is not what a run stands on
        words = clip("%s: %s" % (type(e).__name__, e))
        if _SAID["status"] != words:
            say("part 2's status was not written at a station, and the wall is not told "
                "where the run stands: %s" % words)
        _SAID["status"] = words
    tell_feed(state, "running", station=True)


def tell_feed(state, mine, station=False):
    """The press's entry on the hub's feed, written anew as a run of this part's (prepare.py,
    `tell_feed`, says what a failure to write it costs: nothing of the run)."""
    prepare.tell_feed(state, mine, station=station, part=PART)


def earlier_walks(runs_dir):
    """The walks of the kept runs of this part: what a station's usual length is taken from.
    A station counts only where it ended well (walk.usual), however its run ended."""
    walks = []
    for run_id in sorted(os.listdir(runs_dir)):
        try:
            with open(os.path.join(runs_dir, run_id, "record.json")) as f:
                acts = prepare.walk_of(json.load(f))
        except (OSError, ValueError):
            continue
        if acts is not None:
            walks.append(acts)
    return walks


# ---------------------------------------------------------------- the station

def fits(roster, prepared):
    """Why an update is not one for the press as it is today, or None: it was prepared for
    the repos and the boxes the roster holds, each box in the repo it is in today."""
    was = {name: box.get("repo") for name, box in prepared["boxes"].items()}
    today = {box["name"]: box["repo"] for box in roster["boxes"]}
    if set(prepared["repos"]) != set(roster["repos"]) or was != today:
        def listed(boxes, repos):
            return "the boxes %s, in the repos %s" % (", ".join(sorted(boxes)), ", ".join(sorted(repos)))

        return ("run %s prepared its update for other repos or boxes than the press has today "
                "— then %s; today %s — a new update has to be prepared"
                % (prepared["id"], listed(was, prepared["repos"]), listed(today, roster["repos"])))
    return None


def take(roster, state, run_id, run_dir, rec, child, moved):
    """The station: read every repo's `main`, take each repo's commit — part 1's own, or
    the same moves on today's tip — and build every box's system from it. Returns why the
    update was not taken, a line each; nothing, when it was."""
    boxes = roster["boxes"]
    moved(walk.begin(rec["walk"], STATION, time.time(), doing="reading the repos", n=len(boxes)))
    mirrors = {}
    for name, repo in roster["repos"].items():
        entry = rec["repos"][name]
        say("%s: reading %s of %s" % (name, repo["branch"], repo["url"]))
        try:
            mirror, tip = prepare.read_repo(state, name, repo, roster["fetch_retries"],
                                            roster["fetch_wait_s"])
        except prepare.Unread as e:
            entry.update(read="unread", reason=clip(e))
            say("%s: unread — %s" % (name, entry["reason"]))
            continue
        entry.update(read="ok", base=tip, moved=tip != entry["prepared"]["base"])
        mirrors[name] = mirror
        say("%s: %s at %s — %s" % (name, repo["branch"], tip,
                                   "it has moved since the update was prepared on %s"
                                   % entry["prepared"]["base"][:12] if entry["moved"]
                                   else "where the update was prepared"))
    prepare.write_record(run_dir, rec)
    unread = [name for name, entry in rec["repos"].items() if entry["read"] != "ok"]
    if unread:
        moved(walk.fail(rec["walk"], STATION, time.time(), "%d of %d repos unread: %s"
                        % (len(unread), len(rec["repos"]), ", ".join(unread))))
        return ["%s: unread — %s" % (name, rec["repos"][name]["reason"]) for name in unread]

    moved(walk.count(rec["walk"], STATION, 0, doing="putting the update onto today's main"))
    for name in sorted(mirrors):
        entry = rec["repos"][name]
        was = entry["prepared"]
        try:
            commit, own, files = take_commit(mirrors[name], was["base"], was["commit"],
                                             entry["base"], roster)
            # The ref is what keeps the commit in the bare copy while the run is kept, and
            # what lets nix fetch it by its hash (prepare.py's rule for part 1's commits).
            git(mirrors[name], ["update-ref", REFS + run_id, commit])
        except Clash as e:
            entry.update(again="clash", clash=e.files, again_reason=e.why)
            say("%s: refused — %s" % (name, entry["again_reason"]))
            continue
        except Unmade as e:
            entry.update(again="unmade", again_reason=clip(e))
            say("%s: its commit was not made again — %s" % (name, entry["again_reason"]))
            continue
        entry.update(again="own" if own else "made", commit=commit, changed=files)
        say("%s: %s" % (name, "part 1's own commit, %s" % commit[:12] if own
                        else "the same moves on today's main — its commit is %s, where part "
                             "1's was %s" % (commit[:12], was["commit"][:12])))
    prepare.write_record(run_dir, rec)
    clashes = sorted(name for name, entry in rec["repos"].items() if entry["again"] == "clash")
    unmade = sorted(name for name, entry in rec["repos"].items() if entry["again"] == "unmade")
    if clashes or unmade:
        # The band's line under a station is short: the kind first, the repos after. Which
        # files, and why, is the run's sentence and its record.
        failed = (["a clash in %s" % ", ".join(clashes)] if clashes else []) + (
            ["not made again: %s" % ", ".join(unmade)] if unmade else [])
        moved(walk.fail(rec["walk"], STATION, time.time(), "; ".join(failed)))
        return (["%s: %s — this prepared update is refused, and a new one has to be prepared"
                 % (name, rec["repos"][name]["again_reason"]) for name in clashes]
                + ["%s: the update could not be put onto today's main — %s"
                   % (name, rec["repos"][name]["again_reason"]) for name in unmade])

    why = []
    for box in boxes:
        name = box["name"]
        entry, repo = rec["boxes"][name], rec["repos"][box["repo"]]
        entry["state"] = "building"
        moved(walk.count(rec["walk"], STATION,
                         sum(1 for other in rec["boxes"].values() if other["state"] == "built"),
                         doing="building %s" % name))
        say("%s: building %s at %s" % (name, box["attr"], repo["commit"]))
        began = time.monotonic()
        system, reason = prepare.build_box(run_dir, box, mirrors[box["repo"]], repo["commit"],
                                           roster["cores"], child)
        entry["seconds"] = int(time.monotonic() - began)
        if not system:
            entry.update(state="failed", reason=clip(reason))
            say("%s: will not build — %s" % (name, entry["reason"]))
            why.append("%s: will not build — %s" % (name, entry["reason"]))
            continue
        entry.update(system=system, same=system == entry["prepared_system"])
        if repo["again"] == "own" and not entry["same"]:
            entry.update(state="failed", reason=(
                "part 1's own commit built another system here than run %s recorded: %s, where "
                "the update holds %s" % (rec["update"]["run"], system, entry["prepared_system"])))
            say("%s: %s" % (name, entry["reason"]))
            why.append("%s: %s" % (name, entry["reason"]))
            continue
        entry["state"] = "built"
        say("%s: built %s in %d s — %s" % (name, system, entry["seconds"],
                                           "the system part 1 built" if entry["same"]
                                           else "another system than part 1's, from a commit "
                                                "made again"))
    failed = [name for name, entry in rec["boxes"].items() if entry["state"] == "failed"]
    done = len(boxes) - len(failed)
    if failed:
        moved(walk.fail(walk.count(rec["walk"], STATION, done), STATION, time.time(),
                        "%d of %d will not build: %s" % (len(failed), len(boxes), ", ".join(failed))))
    else:
        # The band appends how long the station took, and the line holds about 27
        # characters (read off the wall twice on 2026-11-17, each time cut short).
        moved(walk.end(walk.count(rec["walk"], STATION, done), STATION, time.time(),
                       did="%d built" % done))
    return why


# ---------------------------------------------------------------- the gates

def mirror_of(state, name):
    """msa2's bare copy of a repo: where prepare.py's `read_repo` keeps it."""
    return os.path.join(state, "repos", name + ".git")


def remote_tip(repo):
    """The tip of a repo's branch at its home, read now, with the read-only pair — the door
    every read of `main` goes through. Unread, in git's own words, when the home did not
    say. A transfer that stalls is given up after half a minute, not held for ever."""
    rc, out, err = prepare.run_git(
        ["ls-remote", "--refs", repo["url"], "refs/heads/" + repo["branch"]], repo=repo,
        env={"GIT_HTTP_LOW_SPEED_LIMIT": "1000", "GIT_HTTP_LOW_SPEED_TIME": "30"})
    tip = out.split()[0] if rc == 0 and out.split() else ""
    if not prepare.COMMIT_RE.match(tip):
        raise prepare.Unread(clip(err.strip() or "its home named no %s" % repo["branch"], 200))
    return tip


def moved_mains(roster, rec):
    """Each repo whose `main` no longer stands where this run read it: {repo: its tip now}.
    Unread, with the repo's name, when a home did not say — which is no answer."""
    found = {}
    for name in sorted(roster["repos"]):
        try:
            tip = remote_tip(roster["repos"][name])
        except prepare.Unread as e:
            raise prepare.Unread("%s: %s" % (name, e))
        if tip != rec["repos"][name]["base"]:
            found[name] = tip
    return found


def push(mirror, repo, commit, branch):
    """Push one commit to the press's branch at a repo's home: with force, since the branch
    is the press's own and a round's commit does not sit on the last one's, and with the
    token that merges. git runs the helper and reads what it prints, so the token reaches
    neither a command line nor the environment (prepare.py, `credential_helper`)."""
    helper = '!f() { echo "username=%s"; echo "password=$(cat %s)"; }; f' % (
        PUSH_USER, shlex.quote(repo["merge_token_file"]))
    cmd = ["git", "-c", "credential.helper=", "-c", "credential.helper=" + helper,
           "--git-dir", mirror, "push", "--quiet", "--force", repo["url"],
           "%s:refs/heads/%s" % (commit, branch)]
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           errors="replace", env=prepare.git_env(), timeout=PUSH_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise Ungated("its push did not end in %d s" % PUSH_TIMEOUT_S)
    if p.returncode != 0:
        raise Ungated("its push was refused — %s"
                      % clip(p.stderr.strip() or "git exited %d and said nothing" % p.returncode, 240))


def cancelled(repo, pipeline, timeout):
    """Cancel a pipeline nothing waits for any more, so that it does not hold the gate's lane
    and every landing behind it. A GitLab that will not — the pipeline ended meanwhile — is
    said and stands in nobody's way; one that does not answer is the caller's to hear."""
    try:
        gitlab.cancel(repo, pipeline, timeout)
        return True
    except gitlab.Refused as e:
        say("pipeline %d was not cancelled: %s" % (pipeline, clip(e, 160)))
        return False


def closed(repo, iid, timeout):
    """Close a merge request of the press, and first cancel its pipeline where that has not
    ended. The merge request is asked which pipeline it has now: what a run last read of a
    gate is not what the gate is, and one it never read — it ended right after its push —
    has a pipeline all the same."""
    pipe = (gitlab.request(repo, iid, timeout) or {}).get("head_pipeline")
    if (isinstance(pipe, dict) and isinstance(pipe.get("id"), int)
            and pipe.get("status") not in gitlab.ENDED):
        cancelled(repo, pipe["id"], timeout)
    gitlab.close_request(repo, iid, timeout)


def sweep(repo, branch, timeout=gitlab.TIMEOUT_S):
    """What an earlier run left at a repo's home goes before this run opens its own (the
    header, THE GATES): every open merge request from the press's branch is closed, its
    pipeline cancelled where it has not ended, and the branch is deleted. Returns the merge
    requests it closed."""
    swept = []
    for found in gitlab.open_requests(repo, branch, timeout):
        iid = found.get("iid") if isinstance(found, dict) else None
        if not isinstance(iid, int):
            continue
        closed(repo, iid, timeout)
        swept.append(iid)
    gitlab.delete_branch(repo, branch, timeout)
    return swept


def open_request(repo, branch, title, description, pause):
    """Open a repo's merge request, trying a 400 again (OPEN_TRIES): the last one is the
    refusal, since a refusal no try can change — a title GitLab will not take — reads the
    same. Any other answer is one at once: a token that is refused is refused once."""
    for attempt in range(OPEN_TRIES):
        try:
            made = gitlab.open_request(repo, branch, title, description)
        except gitlab.Refused as e:
            if e.status != 400 or attempt + 1 == OPEN_TRIES:
                raise
            time.sleep(min(2 * (attempt + 1), pause))
            continue
        if not (isinstance(made, dict) and isinstance(made.get("iid"), int)):
            raise gitlab.Away("%s opened a merge request and did not say which" % repo["api"])
        return made


def described(rec, run_id):
    """What a merge request of the press says of itself."""
    update = rec["update"]
    moves = ("" if update.get("moves") is None else ": %s%s" % (
        prepare.moves_word(update["moves"]),
        ", %d held" % update["held"] if update.get("held") else ""))
    return ("The press's part 2 opened this in its run %s on msa2, for the update that run %s "
            "prepared%s.\n\nIt is the press's to merge, never a hand's: a run that ends "
            "without a merge closes it and deletes its branch (hosts/msa2/press/README.md)."
            % (run_id, update["run"], moves))


def leave(roster, rec, timeout=gitlab.TIMEOUT_S):
    """Nothing of the press stays open on the repos (the header, THE GATES): close every
    merge request this run opened, delete its branch, and cancel a pipeline it leaves
    running. Each repo by itself — what one GitLab will not do is said in that repo's
    record (`tidied`, `tidied_reason`) and keeps no other from being tidied; the next start
    takes over what is left. Returns the repos something was left in."""
    branch, left = roster["gates"]["branch"], []
    for name in sorted(rec["repos"]):
        entry, repo = rec["repos"][name], roster["repos"][name]
        req = entry.get("request")
        if not entry.get("pushed") or entry.get("tidied"):
            continue  # nothing of this run's is there, or it is gone already
        what = "!%d and %s" % (req["iid"], branch) if req is not None else branch
        try:
            if req is not None:
                closed(repo, req["iid"], timeout)
            gitlab.delete_branch(repo, branch, timeout)
        except (gitlab.Away, gitlab.Refused) as e:
            entry.update(tidied=False, tidied_reason=clip(e, 200))
            left.append(name)
            say("%s: %s stayed — %s; the next start takes it over" % (name, what, clip(e, 200)))
            continue
        entry.update(tidied=True, tidied_reason=None)
        say("%s: %s" % (name, "closed !%d and deleted %s" % (req["iid"], branch)
                        if req is not None else "deleted %s" % branch))
    return left


def gates(roster, state, run_id, run_dir, rec, moved, deadline):
    """The station (the header, THE GATES): hold every commit against its `main`, push it,
    open its merge request, and wait for every gate. Returns (why the update is not gated,
    a line each — nothing when it is; whether a `main` moved — then nothing else is said,
    and the caller takes the update again)."""
    conf, repos = roster["gates"], roster["repos"]
    branch, names = conf["branch"], sorted(roster["repos"])

    def flush():
        prepare.write_record(run_dir, rec)

    def green():
        return sum(1 for name in names if rec["repos"][name]["gate"] == "green")

    def bad(line, why):
        moved(walk.fail(walk.count(rec["walk"], GATES, green()), GATES, time.time(), line))
        return why, False

    def turn(found, where):
        for name in sorted(found):
            entry = rec["repos"][name]
            rec["turned"].append({"round": rec["rounds"], "repo": name, "from": entry["base"],
                                  "to": found[name], "where": where, "at": iso(now())})
            say("%s: main moved %s — it stands at %s, and the commit this run took sits on "
                "%s: the update is taken again" % (name, where, found[name][:12],
                                                   entry["base"][:12]))
        flush()
        return [], True

    moved(walk.count(walk.begin(rec["walk"], GATES, time.time(), doing="reading each main again",
                                n=len(names)), GATES, green()))
    # Before anything is pushed: a commit is good for the tip it was taken on, and the
    # builds since then took minutes. A home that does not say is asked again, as often and
    # as far apart as a read of a repo is (prepare.py, `read_repo`): the gates' own wait has
    # not begun, and a forge that blinks must not cost a round's builds.
    failed = 0
    while True:
        try:
            found = moved_mains(roster, rec)
            break
        except prepare.Unread as e:
            failed += 1
            if failed > roster["fetch_retries"]:
                return bad("main unread", ["%s — main was not read again before the push, in %d "
                                           "tries" % (e, failed)])
            say("%s — main was not read again; once more in %d s (%d/%d)"
                % (clip(e, 200), roster["fetch_wait_s"], failed, roster["fetch_retries"]))
            time.sleep(roster["fetch_wait_s"])
    if found:
        return turn(found, "before the push")
    if time.monotonic() >= deadline:
        return bad("no time left", ["the %d s a run may wait on its gates were over before "
                                    "this round's push" % conf["ceiling_s"]])

    moved(walk.count(rec["walk"], GATES, green(), doing="pushing"))
    for name in names:
        entry, repo = rec["repos"][name], repos[name]
        if entry["request"] is not None and entry["pushed"] == entry["commit"]:
            continue  # its main stood through the last round: its merge request and verdict stand
        try:
            if entry["request"] is None:
                swept = sweep(repo, branch)
                if swept:
                    entry["swept"] = swept
                    say("%s: an earlier run had left %s open — closed, and its branch deleted"
                        % (name, ", ".join("!%d" % iid for iid in swept)))
            push(mirror_of(state, name), repo, entry["commit"], branch)
            entry.update(pushed=entry["commit"], pushed_at=int(time.time()), gate="waiting",
                         gate_reason=None, pipeline=None, gate_s=None, tidied=None,
                         tidied_reason=None)
            if entry["request"] is None:
                made = open_request(repo, branch, git(mirror_of(state, name), [
                    "show", "-s", "--format=%s", entry["commit"]])[1].strip()[:prepare.SUBJECT_MAX],
                    described(rec, run_id), conf["poll_s"])
                entry["request"] = {"iid": made["iid"], "url": made.get("web_url")}
                say("%s: pushed %s to %s and opened !%d — %s"
                    % (name, entry["commit"][:12], branch, made["iid"], made.get("web_url")))
            else:
                say("%s: pushed %s to %s, under !%d" % (name, entry["commit"][:12], branch,
                                                       entry["request"]["iid"]))
        except (Ungated, Unmade, gitlab.Away, gitlab.Refused) as e:
            words = ("its GitLab did not answer — %s" % e if isinstance(e, gitlab.Away)
                     else refusal(e) if isinstance(e, gitlab.Refused) else str(e))
            # No gate is there to judge anything: `pending`, with why — or `unread`.
            entry.update(gate="unread" if isinstance(e, gitlab.Away) else "pending",
                         gate_reason=clip(words))
            flush()
            say("%s: not taken to its repo — %s" % (name, entry["gate_reason"]))
            # The others are not pushed for nothing: a gate that cannot count is not started.
            return bad("not pushed: %s" % name,
                       ["%s: its commit was not taken to its repo — %s" % (name, entry["gate_reason"])])
        flush()

    seen, said, quiet_from = {}, {}, time.monotonic()
    while True:
        unread, red, running, changed = {}, [], False, False
        # Whether every gate was green before this read of each `main`: only then is that
        # read one that came after the last verdict.
        all_green = green() == len(names)
        # `main` first: a gate whose commit can no longer become `main` is not read.
        try:
            found = moved_mains(roster, rec)
        except prepare.Unread as e:
            found, unread["main"] = {}, str(e)
        for name in names:
            entry, repo = rec["repos"][name], repos[name]
            if entry["gate"] == "green" or name in found:
                continue
            try:
                mr = gitlab.request(repo, entry["request"]["iid"])
                pipe = gitlab.pipeline_of(mr, entry["commit"])
                jobs = (gitlab.jobs(repo, pipe["id"])
                        if pipe is not None and pipe.get("status") != "success" else None)
            except gitlab.Away as e:
                unread[name] = str(e)
                entry.update(gate="unread", gate_reason=clip(e))
                continue
            except gitlab.Refused as e:
                entry.update(gate="unread", gate_reason=clip(refusal(e, "refused the read")))
                red.append("%s: its gate was not read — %s" % (name, clip(refusal(e), 200)))
                continue
            state_, words = gitlab.verdict(mr, jobs, entry["commit"])
            sign, runs = gitlab.trace(mr, jobs, entry["commit"])
            changed = changed or seen.get(name) != sign
            seen[name], running = sign, running or runs
            if pipe is not None:
                entry["pipeline"] = {"id": pipe["id"], "url": pipe.get("web_url"),
                                     "status": pipe.get("status")}
            took = max(0, int(time.time()) - entry["pushed_at"])
            if state_ == "green":
                entry.update(gate="green", gate_reason=words, gate_s=took)
                say("%s: its gate is green — %s, %d s after its push" % (name, words, took))
            elif state_ in ("red", "gone"):
                entry.update(gate=state_, gate_reason=words, gate_s=took)
                at = (entry["pipeline"] or {}).get("url") or entry["request"]["url"]
                red.append("%s: %s — %s%s" % (
                    name, "its gate is red" if state_ == "red" else "its gate cannot count",
                    words, " (%s)" % at if at else ""))
            else:
                entry.update(gate="waiting", gate_reason=words)
        flush()
        for key in list(said):
            if key not in unread:
                say("%s: read again" % key)
                del said[key]
        for key, words in unread.items():
            if said.get(key) != words:
                said[key] = words
                say("%s: unread — %s; waited for, and counted as nothing" % (key, clip(words, 200)))
        waiting = [name for name in names if rec["repos"][name]["gate"] != "green"]
        if red:
            for line in red:
                say(line)
            kinds = []
            for kind, word in (("red", "red"), ("gone", "closed by a hand")):
                which = sorted(name for name in names if rec["repos"][name]["gate"] == kind)
                if which:
                    kinds.append("%s: %s" % (word, ", ".join(which)))
            return bad("; ".join(kinds) or "a gate was not read", red)
        if found:
            return turn(found, "under the gates")
        if all_green and "main" not in unread:
            moved(walk.end(walk.count(rec["walk"], GATES, len(names)), GATES, time.time(),
                           did="%d green" % len(names)))
            return [], False
        doing = ("waiting for %s" % ", ".join(waiting) if waiting
                 else "every gate is green — reading each main once more")
        here = next(act for act in rec["walk"] if act["id"] == GATES)
        if here.get("k") != green() or here.get("doing") != doing:
            moved(walk.count(rec["walk"], GATES, green(), doing=doing))
        at = time.monotonic()
        if unread or changed or running:
            quiet_from = at  # what cannot be seen is never called quiet
        what = ", ".join(waiting) or "each main, which was not read"
        if at >= deadline:
            return bad("no verdict: %s" % ", ".join(waiting or ["main unread"]),
                       ["no verdict %d s after the first push — still waited for: %s%s"
                        % (conf["ceiling_s"], what,
                           "; unread: %s" % ", ".join(sorted(unread)) if unread else "")])
        if at - quiet_from >= conf["quiet_s"]:
            # Each gate's own last word says which it is: no pipeline was made for the
            # commit, or one waits for a runner that is not there.
            return bad("nothing ran: %s" % ", ".join(waiting),
                       ["nothing has run or changed in the gates of %s for %d s — %s"
                        % (what, conf["quiet_s"], "; ".join(
                            "%s: %s" % (name, rec["repos"][name]["gate_reason"]) for name in waiting))])
        if waiting or unread:
            time.sleep(conf["poll_s"])
        # …and with every gate green and nothing unread, each `main` is read once more at
        # once: a run is gated on a `main` that stood when its last verdict was in, not on one
        # read before it.


# ---------------------------------------------------------------- a run

def count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def refusal(e, what="refused"):
    """A `gitlab.Refused` in a run's words: what its GitLab said — or, where nothing was asked
    of it because this box holds no token to ask with, only that."""
    return "its GitLab %s — %s" % (what, e) if e.status else str(e)


def gates_word(n):
    return "1 gate" if n == 1 else "%d gates" % n


def times(n):
    return "once" if n == 1 else "twice" if n == 2 else "%d times" % n


def run(roster, state, lock_fd, asked, prepared):
    runs_dir = feed.runs_path(state, PART)
    os.makedirs(runs_dir, exist_ok=True)
    os.makedirs(os.path.join(state, "repos"), exist_ok=True)
    # A run is named by the second it started in, as part 1's are (prepare.py, `run`).
    while True:
        started = now()
        run_id = started.strftime(prepare.ID_FMT)
        run_dir = os.path.join(runs_dir, run_id)
        if not os.path.lexists(run_dir):
            break
        time.sleep(0.1)
    os.ftruncate(lock_fd, 0)
    os.pwrite(lock_fd, ("part %d, run %s, pid %d\n" % (PART, run_id, os.getpid())).encode(), 0)
    prepare.sweep_dead(runs_dir)
    os.makedirs(os.path.join(run_dir, "systems"))
    os.makedirs(os.path.join(run_dir, "logs"))
    moves, held = count(prepared.get("moves")), count((prepared.get("counts") or {}).get("held"))
    rec = {
        "schema": SCHEMA, "id": run_id, "started": iso(started), "ended": None,
        "outcome": "running", "why": [],
        # Whether each station made what the next one takes: None until `take` has ended,
        # and for `gated` in a run that never reached the gates.
        "taken": None,
        "gated": None,
        # How often the update was taken, and each `main` that moved under the run.
        "rounds": 0,
        "turned": [],
        "update": {"run": prepared["id"], "asked": asked, "prepared": prepared.get("ended"),
                   "moves": moves, "held": held},
        "build_lock": None,
        "repos": {name: {"url": repo["url"], "branch": repo["branch"], "read": "pending",
                         "reason": None,
                         "prepared": {"base": prepared["repos"][name]["base"],
                                      "commit": prepared["repos"][name]["commit"]},
                         "base": None, "moved": None, "commit": None, "again": "pending",
                         "again_reason": None, "clash": None, "changed": None,
                         "pushed": None, "pushed_at": None, "request": None,
                         "pipeline": None, "gate": "pending", "gate_reason": None,
                         "gate_s": None, "swept": None, "tidied": None, "tidied_reason": None}
                  for name, repo in roster["repos"].items()},
        "boxes": {box["name"]: {"repo": box["repo"], "attr": box["attr"], "state": "pending",
                                "system": None,
                                "prepared_system": prepared["boxes"][box["name"]]["system"],
                                "same": None, "seconds": None, "reason": None,
                                "log": "logs/%s.log" % box["name"]}
                  for box in roster["boxes"]},
        # Which update, by the name a hand starts it with. When it was prepared is the
        # band's own to say, from `update.prepared` in the status.
        "detail": "the update of run %s%s" % (
            prepared["id"],
            ": %s%s" % (prepare.moves_word(moves), ", %d held" % held if held else "")
            if moves is not None else ""),
        "walk": walk.usual(walk.stations(PART, roster["boxes"]), earlier_walks(runs_dir)),
    }
    child = {"proc": None}
    code = 0
    # msa2's build lock while this run holds it: had for a round's builds and given back for
    # its gates, which build nothing on this box (the header, THE GATES).
    lock, reached = {"fd": None}, False

    def moved(acts):
        told(state, run_dir, rec, acts)

    def how_far(why):
        """`taken` and `gated`, read off the walk however the run ended — by itself, stopped
        or crashed: whether `take` stands done, and, once the gates were reached, whether
        nothing stood in their way."""
        last = next(act for act in rec["walk"] if act["id"] == STATION)
        rec["taken"] = last["st"] == walk.DONE
        rec["gated"] = (rec["taken"] and not why) if reached else None

    def turn_at_the_lock(wait_s):
        lock["fd"], no_turn = prepare.take_turn(dict(roster, build_wait_s=wait_s), run_id, rec,
                                                moved, who="the press's part 2")
        return no_turn

    def hurried():
        """Tidy the repos behind a run that was stopped or crashed, in the seconds it has."""
        try:
            leave(roster, rec, LEAVE_TIMEOUT_S)
        except Exception as e:  # noqa: BLE001 — a second stop, or the fault that ended the run
            say("the repos were not tidied behind this run (%s) — the next start takes over "
                "what it left" % clip("%s: %s" % (type(e).__name__, e), 200))

    try:
        prepare.write_record(run_dir, rec)
        write_status(state, prepare.process_of(os.getpid()))
        tell_feed(state, "running")
        say("run %s: started — taking %s%s, kept in %s" % (
            run_id, rec["detail"],
            ", prepared at %s" % prepared["ended"] if prepared.get("ended") else "", run_dir))
        conf, deadline = roster["gates"], None
        no_turn = turn_at_the_lock(roster["build_wait_s"])
        why = [no_turn] if no_turn else []
        while not why:
            # One round: the update taken on each `main` as it stands, then its gates.
            rec["rounds"] += 1
            why = take(roster, state, run_id, run_dir, rec, child, moved)
            if why:
                break
            os.close(lock["fd"])
            lock["fd"] = None
            if deadline is None:
                # One wait for all of a run's gates, counted from its first push.
                deadline = time.monotonic() + conf["ceiling_s"]
            reached = True
            why, turned = gates(roster, state, run_id, run_dir, rec, moved, deadline)
            if why or not turned:
                break
            if rec["rounds"] >= conf["rounds"]:
                where = ", ".join(sorted({turn["repo"] for turn in rec["turned"]}))
                why = ["main moved under the run %d times, in %s: the update was taken %d times "
                       "and is not taken again — start it once main stands"
                       % (len(rec["turned"]), where, rec["rounds"])]
                moved(walk.fail(rec["walk"], GATES, time.time(), "main kept moving"))
                break
            # Back to `take`: the gates wait again, and the builds have msa2's lock again —
            # for no longer than the run has left for its gates.
            moved(walk.wait(rec["walk"], GATES))
            no_turn = turn_at_the_lock(
                max(0, min(roster["build_wait_s"], int(deadline - time.monotonic()))))
            if no_turn:
                why = [no_turn]
        how_far(why)
        # Every ending but a merge leaves nothing of the press open on the repos.
        left = ["%s: what this run opened there was not closed — %s; the next start takes "
                "it over" % (name, rec["repos"][name]["tidied_reason"])
                for name in leave(roster, rec)]
        rec["why"] = (why or [STOPS_HERE]) + left
        rec["outcome"] = NOT_STAGED
        # How it ended goes into the run's sentence: the wall says that in place of `why`.
        made = sorted(name for name, entry in rec["repos"].items() if entry["again"] == "made")
        again = ", made again on today's main in %s" % ", ".join(made) if made else ""
        if rec["gated"]:
            rec["detail"] += " — gated: %s green%s%s%s" % (
                gates_word(len(rec["repos"])), again,
                ", main having moved under the run %s" % times(len(rec["turned"]))
                if rec["turned"] else "", "".join(" · " + line for line in left))
        elif rec["taken"]:
            rec["detail"] += " — taken%s, not gated: %s" % (again, " · ".join(why + left))
        else:
            rec["detail"] += " — not taken: %s" % " · ".join(why + left)
    except prepare.Stopped as e:
        prepare.end_child(child)
        rec["outcome"], rec["why"], code = "stopped", ["stopped by %s" % e], 1
        how_far(rec["why"])
        rec["walk"] = walk.stop(rec["walk"], time.time(), "stopped")
        rec["detail"] += " — %s" % rec["why"][0]
        hurried()
    except Exception as e:  # noqa: BLE001 — whatever it was, the record says the run ended on it
        prepare.end_child(child)
        traceback.print_exc()
        rec["outcome"], rec["why"], code = "crashed", [clip("%s: %s" % (type(e).__name__, e))], 1
        how_far(rec["why"])
        rec["walk"] = walk.stop(rec["walk"], time.time(), "crashed")
        rec["detail"] += " — crashed: %s" % rec["why"][0]
        hurried()
    rec["ended"] = iso(now())
    prepare.write_record(run_dir, rec)
    say("run %s: %s, the update %s — %s" % (
        run_id, rec["outcome"],
        "taken and gated" if rec["gated"] else "taken, not gated" if rec["taken"] else "not taken",
        "; ".join(rec["why"])))
    try:
        write_status(state)
    except Exception as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
        traceback.print_exc()
        say("part 2's status was not written, and still names this run as running: %s"
            % clip("%s: %s" % (type(e).__name__, e)))
        return 1
    if code == 0:
        try:
            prepare.prune(state, roster["keep_days"], run_id, started,
                          runs=os.path.basename(runs_dir), refs=REFS, product=feed.PRODUCT[PART])
        except Exception as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
            traceback.print_exc()
            say("the old runs were not all deleted: %s" % clip("%s: %s" % (type(e).__name__, e)))
            return 1
    return code


def main(argv):
    try:
        roster_path, asked = parse_args(argv)
        roster = prepare.load_roster(roster_path)
    except (Refusal, prepare.Refusal) as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    state = roster["state_dir"]
    os.makedirs(state, exist_ok=True)
    # The press's one lock (feed.py): the kernel's, gone with this process however it ends.
    lock_fd, holder = feed.claim(state)
    if lock_fd is None:
        say("refused: %s (%s) — this start did nothing"
            % (feed.running_words(feed.part_of(holder)), holder or "it has not said which"))
        return 0
    # The part's own check, then the one that needs the roster: a refusal writes no record.
    why, prepared = feed.stage_check(state, asked)
    if why is None:
        why = fits(roster, prepared)
    if why is not None:
        say("refused: %s — this start did nothing" % why)
        return 0
    try:
        return run(roster, state, lock_fd, asked, prepared)
    finally:
        # Last, and however the run ended: the entry says again what would start. A run that
        # was killed never gets here; its unit's ExecStopPost starts the reporter, which
        # writes the entry in its place.
        tell_feed(state, "ended")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, prepare._stop)
    signal.signal(signal.SIGINT, prepare._stop)
    sys.exit(main(sys.argv[1:]))
