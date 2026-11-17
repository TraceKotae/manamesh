#!/usr/bin/env python3
"""press-stage — the press's part 2 (ADR-0102), as far as it is built: its first station,
`take`. msa2 takes a prepared update — the newest, or the one a hand names — reads each
repo's `main` as it stands now, puts the update's moves onto it where it has moved since,
builds every box's system from the result once more, and stops. Nothing is pushed: its
tokens are part 1's, which cannot write.

    press-stage --roster FILE --update RUN|newest

FILE is the roster part 1 is handed (hosts/msa2/press.nix): the same repos, boxes, state
folder and build lock. RUN is the name of the run that prepared the update,
`20261117T064500Z`; `newest` is the newest run that ended prepared. This program names no
repo, no box and no update.

WHAT IS BUILT, AND WHAT IS NOT. Part 2 is built along its walk, a session a station
(ADR-0102's amendment of 2026-11-17): take, the gates, the merge, every box's stage. This
is the first. A run ends where that station ends, and so it never ends `staged`: its
outcome is `not staged`, with `taken` beside it — whether the station made what the next
one takes. The wall's menu says `not built yet` of part 2 until the part is whole
([[press-stage]]); a run is started by hand (the README, «A run of part 2»).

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

WHAT A RUN LEAVES. One folder per run under <state>/runs-2, named by the run's start in
UTC — part 1's are under <state>/runs, and neither program lists the other's:
    record.json      the run's record, renamed into place after every step
    systems/<box>    the system built for that box: the out-link, which is its GC root
    logs/<box>.log   what nix said while it built
In each repo's bare copy, refs/taken/<run> keeps the commit the run took for as long as
the run is kept. <state>/status-2.json says where part 2 stands, in part 1's shape, and the
press's entry on the hub's feed carries the run's walk to the wall (feed.py).

THE RECORD, a `press-stage/v1`:
    update    the update that was taken: `run`, the run that prepared it; `asked`, the name
              the start was handed — a run's, or `newest`; when it was `prepared`, and its
              `moves` and `held` as part 1 counted them
    repos.<repo>: `prepared`, the `base` and `commit` of part 1's record; `base`, the tip
              of `main` as this run read it; `moved`, whether that is another commit;
              `commit`, the commit this run took — the one a later station pushes;
              `again` — `own`, `made`, `clash` or `unmade` — with `again_reason`, and for a
              clash the files in `clash`; `changed`, every file the commit changes
    boxes.<box>: `system`, what this run built; `prepared_system`, what part 1 built; and
              `same`, whether they are one path. From a commit of part 1's own they must
              be: the same commit gives the same system (measured 2026-11-14), and a box
              whose system is another is `failed`, by name. From a commit made again they
              differ wherever the system holds something a landing changed, and always on
              the boxes that stamp their commit into their system
    taken     whether the station made what the next one takes: every repo's commit, and
              every box's system built from it
    detail    the run's sentence, which the wall says under the walk: which update it
              carries and, once it has ended, how — taken, and in which repos the commit was
              made again; or not taken, and why. The wall's band shows a part's sentence in
              place of a run's reasons (app/hub/site/app.js, `words`), so the reasons are in it
    walk      the run's stations (walk.py): `take` is walked, the others wait. The one
              line the band has under a station is what it did and how long it took, in
              about 27 characters: `take` says how many systems it built, and when it is
              bad the count or the kind first and the names after

HOW A RUN ENDS — the record's `outcome`:
    not staged   the only ending of a run that ended by itself while the part's later
                 stations are not built. `taken` says how far it came, and `why` what
                 stood in the way — or, when it is taken, that the run stops here   exit 0
    crashed      the program met something it has no name for                      exit 1
    stopped      it was told to stop (SIGTERM, SIGINT)                             exit 1
    died         it ended without a word: written by the NEXT start
An update is taken whole or not at all: a repo that cannot be read, a clash, a commit that
cannot be made again and a box that will not build each leave it not taken, by name. Every
repo is read, and every clash named, before the first build: nothing is built from a part
of an update. Exit 0 for an update that was not taken is on purpose, as it is for a run of
part 1 that is not prepared: nothing is broken on msa2, and a failed unit pages through
hosts_msa2. Part 2 has no Gatus row (Daniel, 2026-08-18): what says how a run ended is its
last line, its record and the wall's band, which draws any run that did not end `staged`
in red for three minutes.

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
import signal
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed  # noqa: E402 — the press's lock, part 2's check, and the entry on the hub's feed
import prepare  # noqa: E402 — what part 1 and this part do alike (the header's last paragraph)
import walk  # noqa: E402 — each part's stations, and the one way a walk moves

PART = 2
SCHEMA = "press-stage/v1"
TAG = "[press-stage]"
USAGE = "usage: press-stage --roster FILE --update RUN|newest"
# The station this program walks, by its name in walk.py's list of part 2.
STATION = "take"
# Where a run's commit is kept in a repo's bare copy for as long as the run is kept.
REFS = "refs/taken/"
# How a run that ended by itself ends while the part's later stations are not built.
NOT_STAGED = "not staged"
# …and its one `why` when the station made what the next one takes.
STOPS_HERE = ("the update is taken and built on today's main, and nothing was pushed — the run "
              "stops after `take`: the gates, the merge and the boxes' stage are not built yet")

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


# ---------------------------------------------------------------- a run

def count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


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
        # Whether the station made what the next one takes; None until the run has ended.
        "taken": None,
        "update": {"run": prepared["id"], "asked": asked, "prepared": prepared.get("ended"),
                   "moves": moves, "held": held},
        "build_lock": None,
        "repos": {name: {"url": repo["url"], "branch": repo["branch"], "read": "pending",
                         "reason": None,
                         "prepared": {"base": prepared["repos"][name]["base"],
                                      "commit": prepared["repos"][name]["commit"]},
                         "base": None, "moved": None, "commit": None, "again": "pending",
                         "again_reason": None, "clash": None, "changed": None}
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

    def moved(acts):
        told(state, run_dir, rec, acts)

    try:
        prepare.write_record(run_dir, rec)
        write_status(state, prepare.process_of(os.getpid()))
        tell_feed(state, "running")
        say("run %s: started — taking %s%s, kept in %s" % (
            run_id, rec["detail"],
            ", prepared at %s" % prepared["ended"] if prepared.get("ended") else "", run_dir))
        # The descriptor that holds msa2's build lock is never closed here: the lock is this
        # process's, and goes when the process does.
        _held, no_turn = prepare.take_turn(roster, run_id, rec, moved, who="the press's part 2")
        why = [no_turn] if no_turn else take(roster, state, run_id, run_dir, rec, child, moved)
        rec["taken"] = not why
        rec["why"] = why or [STOPS_HERE]
        rec["outcome"] = NOT_STAGED
        # How it ended goes into the run's sentence: the wall says that in place of `why`.
        made = sorted(name for name, entry in rec["repos"].items() if entry["again"] == "made")
        rec["detail"] += (" — not taken: %s" % " · ".join(why) if why
                          else " — taken: made again on today's main in %s" % ", ".join(made) if made
                          else " — taken: every main stood where it was prepared")
    except prepare.Stopped as e:
        prepare.end_child(child)
        rec["outcome"], rec["why"], code = "stopped", ["stopped by %s" % e], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "stopped")
        rec["detail"] += " — %s" % rec["why"][0]
    except Exception as e:  # noqa: BLE001 — whatever it was, the record says the run ended on it
        prepare.end_child(child)
        traceback.print_exc()
        rec["outcome"], rec["why"], code = "crashed", [clip("%s: %s" % (type(e).__name__, e))], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "crashed")
        rec["detail"] += " — crashed: %s" % rec["why"][0]
    rec["ended"] = iso(now())
    prepare.write_record(run_dir, rec)
    say("run %s: %s, the update %s — %s" % (
        run_id, rec["outcome"], {True: "taken", False: "not taken"}.get(rec["taken"], "not taken"),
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
