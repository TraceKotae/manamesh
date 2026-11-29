#!/usr/bin/env python3
"""press-prepare — the press's part 1 (ADR-0102): msa2 reads each repo's `main`, decides what
an update moves — every flake input once, and every pin by the old press's rules — writes it
into each repo as a commit of its own, builds every box's system from those commits, reads
what each box would build and fetch itself, fetches what this store lacked of that, and keeps
the run.

    press-prepare --roster FILE

FILE is the roster the NixOS module renders (hosts/msa2/press.nix, from press/roster.nix): the
repos to read, each with a read-only token, the boxes to build, in the press's order, and the
program that decides the pins. This program names no repo, no box, no input and no pin.

WHAT A RUN LEAVES. One folder per run under <state>/runs, named by the run's start in UTC
(20261115T064500Z — a day can hold several runs):
    record.json          the run's record, renamed into place after every step
    systems/<box>        the system built for that box: the out-link, which is its GC root
    needs/<box>          what that box would fetch and this store holds for it: a link to one
                         store file that lists those paths and so has them as its
                         references — the one link keeps them all from the collector
    inputs/<repo>        what that repo's flake is evaluated from — every input its lock holds,
                         at the `main` that was read and at the run's own commit — kept by one
                         link the same way (WHAT A FLAKE IS EVALUATED FROM)
    logs/moves.log       what nix said while the inputs were decided and the locks written
    logs/pins.log        what the pins' program said while it walked
    logs/<box>.log       what nix said while it built
    logs/<box>.view.log  what nix said while the box's view was read and fetched
    logs/inputs.log      what nix said while the flakes' inputs were fetched and kept
and under <state>/repos one bare mirror per repo, where refs/prepared/<run> keeps the commit a
run made and built from for as long as the run is kept — and with it the `main` it sits on. Beside the two folders, <state>/status.json says
where part 1 stands without a reader listing the runs (THE STATUS, below), and
<state>/feed.json is the press's entry on the hub's feed, which a run writes anew when it
starts, at every station and when it ends (feed.py, beside this file, is its home and says
what it holds).

THE WALK. A run walks part 1's stations — the repos, what moves, a station per box in the
roster's order, the views — and the wall's band draws them. The stations and the way a walk moves are
walk.py's, beside this file, and this program names no station that file does not have. The
walk is in the record as `walk`, moved after every step: a station's state, the second it
began, how long it took, what it counted, and its usual length — the median of what it took
in the kept runs that ended prepared, where three of them have it. A box that will not build
and a repo that was not read leave their station bad and the run goes on, as before; a run
that is stopped or crashes leaves the station it stood at bad.

A record that says `prepared` is a prepared update (ADR-0102's amendments of 2026-11-14): per
repo a commit, per box the system built from it. `base` is the tip of `main` as it was read
and `commit` is what was built: the run's own commit on top of `base`, which moves the repo's
lock and its pins or, where nothing moved, nothing (WHAT MOVES, below). A commit and its
system paths hold for that `base` alone: once a repo's `main` has moved, the same moves go
onto the new tip and give another commit and other paths, so a prepared update is known by
its run and by what it moves — the record's `decided` and `pins`.

WHAT MOVES. After the repos are read, the run decides what an update moves, in two halves.
THE INPUTS: every flake input the repos' locks name — once per source and branch asked for,
so repos on one release line get one revision and repos on two get one each — written into
every lock that names it. THE PINS: every version that is typed into a file of a repo and
not held by its lock — an image recipe, an image line, a build's upstream source, GitLab's
hop, the sidecar, nixci's runner — decided by the old press's rules, which the pins' program
runs as they are (pins.py, beside this file: a program of its own, started here as a child
and handed each repo's files with the lock just written). The record says it so:
    decided   one entry per input per branch asked for: its `source` and `ref`, who names it
              (`named_by`: the repo, the input's name there, the address it is read `at` and
              the commit its lock held it at, `from`), and how it ended as `state` —
                  decided   `rev` is the branch's tip, `hash` its content, `moves` whether
                            any lock held it at another commit
                  pinned    its flake names one commit: not asked, not moved
                  unread    its tip could not be read, or a copy it is read from does not
                            hold the commit, or it is of a kind this program does not move;
                            `reason` says which, in Nix's words where Nix said it
                  held      a hand holds the whole update (WHAT A HAND HOLDS BACK, below):
                            not asked, not moved; `reason` is the hand's
    pins      `state` — `decided`; `undecided`, with the `reason`, when the pins' program
              could not walk or what it left could not be read; `skipped` when the update
              was undecided before it; `held`, with the hand's `reason`, when a hand holds
              the whole update and no walk was started — and what the program found, as it
              wrote it:
              `subjects`, every subject once as moved, current or held with its reason
              (pins.py's header has a row's fields), `kernels`, `downloads`, `asked`, the
              requests it sent, by host, and — WHAT A RUN REMEMBERS, below — `images`,
              every image whose hash the rules asked for, as `known` or `fetched`, and
              `memory`, what the answer for a known one was taken from
    moves     how many subjects move — inputs and pins together, each counted once however
              many repos name it (Daniel, 2026-11-16); null when the update was not decided
    counts    the same apart: `inputs` and `pins` that move, and `held`, the subjects a rule
              held where they stand
    holds     what a hand held back when the run started, as the roster said it: `update`
              and `gitlab`, each null or its reason (WHAT A HAND HOLDS BACK, below)
    repos.<repo>: `lock` — `moved`, `same`, or why there is no commit: `unread` (the lock on
              main could not be read), `undecided` (an input was unread), `unwritten` (Nix
              would not write it, or what it wrote is not what was decided), each with
              `lock_reason` — `moved`, what moved in this repo's lock, from where to where,
              `inputs`, what the run's commit locks, `pins`, the files the walk changed in
              this repo and the lines its commit's message carries for them, and `changed`,
              every file the commit changes. A repo whose lock stands and that still has no
              commit says why in `commit_reason`. `kept_inputs` is what its flake is
              evaluated from (WHAT A FLAKE IS EVALUATED FROM): `state` `kept`, with the link
              (`kept`), how many `paths` and the commits it was read `at`; `unkept` or
              `skipped`, with the `reason`; `none`, with why, where no box of the repo
              evaluates its flake from this store.
WHAT A RUN REMEMBERS (Daniel, 2026-11-16: a run fetches an image once). The rules learn an
image's hash by downloading the image, and an image that moved stays moved, morning after
morning, until a later part merges it. The newest prepared update has that image already:
its commit holds the recipe with the hash, and msa2's store the archive, kept with that
run's systems. So a run lays out each repo's commit of the newest kept run that ended
`prepared` with its pins decided, out of its bare copy, beside the trees it hands the pins'
program, and names them in the plan as `known`. (An update a hand held whole decided no pin:
it is no memory, and the run before it still is.) That program answers a hash from there when the image is the
same in all it is made of and the store still holds the archive, and downloads it as before
when not (pins.py's header says how the store is asked). Nothing is a file of its own: the
memory is the commit, and it lives as long as its run does. A repo whose commit of that run
cannot be laid out is named as lacking, and what it would have answered is downloaded.

A HELD SUBJECT LEAVES THE RUN PREPARED (Daniel, 2026-11-16): a pin the rules could not read,
or hold on purpose, stays where it is, by name, and the rest move — the rules' own way, and
ADR-0102's decision 11. It pages nobody and reds nothing; the wall counts it.

WHAT A HAND HOLDS BACK (ADR-0102, decisions 10 and 11; Daniel, 2026-11-21). The roster says
it, as `holds`: two lines of the repo, each null or the reason — so it is said where every
run reads it, and stands until a merge takes it out again.
    update   the whole update. The run asks nobody — no input's tip, no registry, no GitHub
             — writes no lock and starts no walk of the pins: every input its flake does not
             pin is `held` in `decided`, `pins.state` is `held`, and `moves` is 0. Each repo
             still gets its commit — the empty one a morning with nothing new makes, with
             the stage marker, so the hold is in the record and never in a commit — the
             systems are built from it, the views are read, and the run ends `prepared`: an
             update that moves nothing, for a later part to take.
    gitlab   GitLab whole: both instances and both runners stay where they are. The pins'
             program is told so in its plan and puts itself in the place of the rules'
             picker (pins.py): the subjects `gitlab` and `runner` are `held` with the hand's
             reason and nothing is asked for them; every other subject is decided as on any
             day.
A hand's hold reds nothing and pages nobody, as a subject a rule holds does not. A reason is
one line, and a hold without one is refused with the roster.

AN UPDATE IS DECIDED WHOLE OR NOT AT ALL. One input that is unread leaves the whole update
undecided: no lock is written and nothing is built (Daniel, 2026-11-16) — a run never
prepares an update with one input left behind. The same goes for the pins' program: one that
could not walk, or crashed, or left a result this program cannot read, has decided nothing
this program may use — no commit is made in any repo and nothing is built, and the run is
`not prepared` by name. A repo whose own lock could not be read or written, or whose files
the walk left in a state no rule accounts for, gets no commit and its boxes are passed over;
the other repos and boxes are still done. The section «what moves», below, says how an input
is decided, how the pins are walked and how a commit is made.

EACH BOX'S OWN VIEW. That msa2 built a box's system does not show that msa2 holds what the
box needs. A box trusts cache.nixos.org's key alone: it passes over whatever msa2 built and
builds that itself, and to build it, it needs tools that are in no finished system. So after
the builds the run asks, for every box that takes from this store:
  1. Nix, what the box would do from an empty store with this store away: a dry run in a
     scratch store that holds the system's derivations and nothing else, with the one cache
     every box trusts (`upstream` in the roster) and that cache's key alone. Its two lists
     are what the box would build and what it would fetch. This store's own cache is NOT
     named in that question: Nix plans a dry run without checking a signature, so it counts
     what msa2 built — which a box refuses — as something the box would fetch (measured
     2026-11-15: 307 builds for wallbee that way, 408 in truth, its one compile among the
     missing).
  2. this store, about each of those paths, with Nix's own checks: is the path held
     (`nix-store --check-validity`), and in a form a box accepts — signed by that key, or
     named by its own content (`nix store verify --sigs-needed 1`)? Among what Nix says the
     box would build are fetches at an origin — an image, a vendored source — which no cache
     signs and a box takes from this store by content: a fixed-output derivation, told by
     its `outputHash`. Those count as fetched, not as built.
  3. Then the run fetches what this store lacked — a cache's path from the cache, an
     origin's by running its fetch — and
  4. keeps the whole list from the weekly collection with one root, needs/<box>.
The box that IS this store has no view (`own_store` in the roster): it takes nothing from
itself, and what its system needed it fetched when it built that system, here. Nor has a box
that takes this store's own build whole (`prebuilt` in the roster — probepi, a Pi 3 that
builds nothing, ADR-0078; [[probepi-in-the-press]]): what it needs is the system this run built
for it here, which harmonia serves it under msa2's key, and which the run keeps with the others.

A view ends as its `state`:
    read       the read was taken, and this store holds everything the box would fetch but
               what `left_named` names: a path msa2 holds only as its own build, whose copy
               a box refuses, stays with the internet — named, and it fails no run
    short      the read was taken, and msa2 could not fetch some of it: `left_named` has each
    unkept     the list could not be kept from the collector
    unread     the read could not be taken: `reason` holds why, in Nix's own words
    own store  this box is the store
    ready-built  this box takes the system this run built for it whole, msa2-signed
    skipped    the box's system was not built, so there is nothing to read

HOW A RUN ENDS — each ending is the record's `outcome`:
    prepared      every repo read, every system built, every view read with this
                  store holding all a box would fetch, each list kept, and every
                  flake's inputs kept where a box evaluates it from this store      exit 0
    not prepared  a repo was not read, an input or the pins were not decided, a lock
                  was not read or written, a commit was not made, a system did not
                  build, a view is short, unkept or unread (Daniel, 2026-11-15 and
                  2026-11-16), or a flake's inputs are unkept (Daniel, 2026-11-29):
                  `why` names each one, and whatever could still be
                  done was done — or the run never had msa2's build lock, and then
                  nothing was read or built                                        exit 0
    crashed       the program met something it has no name for                    exit 1
    stopped       it was told to stop (SIGTERM, SIGINT)                           exit 1
    died          it ended without a word: written by the NEXT start, which finds
                  the record still `running`
A stop ends the run `stopped` wherever it lands: in a sleep, in a child's wait, or in a
finalizer, where Python drops the exception and this program says the stop again a moment
later (A STOP REACHES THE RUN WHEREVER IT LANDS, near the end). Part 2 hears stops the same
way.
A start while a part is running is refused by name, writes nothing and exits 0: the check is
the press's one lock (feed.py), and its words are the ones the wall's menu shows before a tap.

MSA2'S BUILD LOCK. Before a run reads or builds anything it takes msa2's one build lock
(`build_lock` in the roster; hosts/msa2/nixcache.nix says why there is one): the cache
builder builds on this box under the same memory caps, and the two take turns. A run that
finds the lock held waits for its holder, at its first station and saying whom it waits
for, up to `build_wait_s`; then it goes on and holds the lock until it ends. Its record
says how long it waited and for whom (`build_lock`). A wait that ran out, or a lock that
could not be asked, ends the run `not prepared` by name with nothing read or built — a
run never builds beside another build because it could not find out.
An argument or a roster this program does not understand is refused before anything is read or
written, exit 2.

Exit 0 for a run that is not prepared is on purpose: nothing is broken on msa2 that day, and a
failed unit pages through hosts_msa2. What says that a run left no prepared update is part 1's
own Gatus row: report.py, beside this file, reads the status and pushes it after every run. What
a view counts — how much a box would build, how much it would fetch — fails no run: the numbers
have no bound until a week of runs gives a baseline (Daniel, 2026-11-14).

THE STATUS. <state>/status.json is written when a run starts, at every station and when it
ends, renamed into place, for the readers that must not list the runs themselves — the row's
reporter and the press's entry on the hub's feed:
    newest    the run that started last: its id, start, end, outcome and why — and, once it
              has decided them, `moves` and `held`, the wall's two counts, and `by_hand`, the
              reason of a hand that held its whole update back
    finished  the newest run that has ended, however it ended — what is still true while a
              run is in flight
    prepared  the newest run that is prepared: the update a later part would take
    process   while `newest` is running, the one name of its process — the boot it runs in,
              its pid and the tick the kernel started it at; null once the run has ended
    walk      the walk of `newest`, under that run's own name: `run`, the station it stands
              at (`point`) and its stations (`acts`); null for a run whose record has none
A run that ended without a word leaves `newest` as `running`, as it leaves its record, until
the next start. A reader tells the two apart with `alive()`, on `process`: that boot, that
pid, started at that tick — a name no later process can take. A record that cannot be read
is in the status as `unread`, with the reason: a run a reader could not look at is never
passed over for the one before it.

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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed  # noqa: E402 — what every part shares: the press's lock, and its entry on the hub's feed
import walk  # noqa: E402 — each part's stations, and the one way a walk moves

SCHEMA = "press-prepared/v9"
STATUS_SCHEMA = feed.STATUS_SCHEMA
ROSTER_SCHEMA = "press-roster/v11"
# What this program hands the pins' program, and what it takes back (pins.py, beside this
# file, is the home of both).
PINS_PLAN_SCHEMA = "press-pins-plan/v3"
PINS_SCHEMA = "press-pins/v2"
TAG = "[press-prepare]"
USAGE = "usage: press-prepare --roster FILE"
ID_FMT = "%Y%m%dT%H%M%SZ"
ID_RE = re.compile(r"^\d{8}T\d{6}Z$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
ATTR_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.'-]*$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
# The state folder's path is written into a Nix expression as a path (keep()), so it holds
# nothing Nix would read as anything else.
STATE_RE = re.compile(r"^(/[A-Za-z0-9._+-]+)+$")
CACHE_URL_RE = re.compile(r"^(https?|file)://[A-Za-z0-9._~:/?&=%@+-]+$")
# What this program writes into an address it asks Nix a source at: an owner, a repo and a
# branch on GitHub, each one plain word; a git repo's address, and its branch. Anything else
# is refused by name — an address is never built from a name Nix could read as two.
WORD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
GIT_URL_RE = re.compile(r"^(https?|ssh|git|file)://[A-Za-z0-9._~:/@+-]+$")
HASH_RE = re.compile(r"^sha256-[A-Za-z0-9+/]{43}=$")
# The stage marker is one line of a commit's message, and a committer's name and e-mail are
# handed to git: one line each, and nothing git or a shell would read as more.
LINE_RE = re.compile(r"^[^\x00-\x1f\x7f]+$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$")
# What a lock's node may say of a source for this program to write its address: any other
# key is something an address would have to carry and this program does not know how.
SOURCE_KEYS = {"github": {"type", "owner", "repo", "ref"}, "git": {"type", "url", "ref"}}
PUBLIC_KEY_RE = re.compile(r"^[A-Za-z0-9._-]+:[A-Za-z0-9+/]+=*$")
# A repo's GitLab, as part 2 asks it (gitlab.py): its API's address, and the project's path
# there — which goes into that address as one word, so it holds nothing an address reads as
# more.
API_URL_RE = re.compile(r"^https?://[A-Za-z0-9._:\[\]-]+(/[A-Za-z0-9._~-]+)*/?$")
PROJECT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)+$")
UTC = datetime.timezone.utc

ROSTER_KEYS = {"schema", "state_dir", "keep_days", "cores", "fetch_retries", "fetch_wait_s",
               "build_lock", "build_wait_s", "build_ceiling_s", "marker", "committer", "copies",
               "copy_wait_s", "copy_poll_s", "pins", "holds", "upstream", "gates", "through",
               "merge", "stage", "repos", "boxes"}
# Part 2's wait for the gates (stage.py; this program reads none of it): the branch it pushes
# in every repo, how often it reads a gate, how long nothing may run or change, how long a
# run may wait in all, and how often an update is taken before a `main` that keeps moving
# ends the run.
GATES_KEYS = {"branch", "poll_s", "quiet_s", "ceiling_s", "rounds"}
# How far a run of part 2 walks on this roster (stage.py; this program reads none of it): the
# station it stops after. The stations part 2 is built to stop after, in their order — the
# roster msa2 renders says `stage`, the part's last — every box read as staged — since the
# first run (D3 of [[pi-consolidation]] #13), `gates` before it; a drill's says `merge` or
# `stage`.
THROUGH = ("gates", "merge", "stage")
# Part 2's merge (stage.py): how long, in all, it waits for a GitLab that does not answer
# between its first call and its last, and the command a hand opens `main` with again — the
# module's to name, and what a hold says lifts it.
MERGE_KEYS = {"away_s", "lift"}
# Part 2's read of every box (stage.py, boxes.py; this program reads none of it): how often
# each box is asked, how long one ask may take, how long from the merge a box may take to
# stage, at which failed try of the update's commit a box that keeps trying holds the
# press, and the command a hand asks every box with — the module's to name, as the lift is.
STAGE_KEYS = {"poll_s", "ask_s", "ceiling_s", "tries", "boxes"}
# What the roster declares for a repo's `main` while it is open, as its GitLab's rule has
# it: who may push, who may merge — GitLab's levels, 0 for no one, 30 for Developers, 40 for
# Maintainers. The press's own token is a Maintainer, so an open `main` lets one merge.
OPEN_KEYS = {"push", "merge"}
OPEN_PUSH = (0, 30, 40)
OPEN_MERGE = (30, 40)
COMMITTER_KEYS = {"name", "email"}
PINS_KEYS = {"command", "same"}
SAME_KEYS = {"repo", "path", "as"}
AS_KEYS = {"repo", "path"}
# What a hand holds back (the header, WHAT A HAND HOLDS BACK): the whole update, GitLab —
# each null, or the reason, one line of at most this many characters. It goes into every
# record made while the hold stands and into the pins' program's plan.
HOLDS_KEYS = {"update", "gitlab"}
REASON_MAX = 200
# How a record words a hold that is a hand's, ahead of the hand's own reason: what tells it,
# in a subject's `reason`, from a hold a rule made.
BY_HAND = "held by hand — %s"
# A commit's subject is what a merge request is titled with when a later part opens one, and
# the forge refuses a title longer than this.
SUBJECT_MAX = 255
UPSTREAM_KEYS = {"url", "public_key"}
# A repo: where it is read (`url`, `branch`, with the read-only pair) and, for part 2, how
# its GitLab is asked — `api`, `project` — the file of the token that merges there, the
# rule its `main` has there while it is open (`open`), and whether its boxes take a merge
# only once the repo's own gate has passed on `main` (`gated_main`: the estate's own repo,
# whose gate moves the branch its boxes read).
REPO_KEYS = {"url", "branch", "token_user_file", "token_file", "api", "project",
             "merge_token_file", "open", "gated_main"}
# A box: its name, its repo, what is built for it, whether it is the store itself — and, for
# part 2, `lane`: the command that asks it what it booted, staged and applied (boxes.py); for
# part 3, `reboot`: the command that sends it its reboot through the same lane, null for the
# box the press runs on, whose reboot is part 3's own (live.py, THE REBOOTS); and for the wall,
# `away`: what its reboot takes away, in the band's few words, or null; `wall` and `watch`:
# whether it is the box the wall's kiosk runs on, and the box Gatus runs on — at most one each,
# never the press's own (walk.py, THE BOXES; live.py, THE WALL'S OWN BOX).
# `prebuilt`: whether it takes the system msa2 builds for it whole, under msa2's key, and builds
# none of its own — so it has no view to read (VIEWS, above; ADR-0078).
BOX_KEYS = {"name", "repo", "attr", "own_store", "prebuilt", "lane", "reboot", "away", "wall", "watch"}
# The band's line under a station is short: a box's `away` words at most this long.
AWAY_MAX = 40

# What a view's record names of the paths left for the internet; the count is beside it.
LEFT_NAMED = 20
# How often a run that waits for msa2's build lock asks again.
BUILD_POLL_S = 2
# The holder of a lock who wrote no line about itself: said so, never given a name.
NO_NAME = "a build that has not said who it is"


class Refusal(Exception):
    """An argument or a roster this program does not understand: exit 2, nothing touched."""


class Unread(Exception):
    """A repo could not be read; the message is the reason the record carries."""


class Unreadable(Exception):
    """A box's view could not be taken; the message is the reason its record carries."""


class Unkept(Exception):
    """What a box would fetch could not be kept from the collector; the message says why."""


class Stopped(BaseException):
    """SIGTERM or SIGINT arrived. No Exception, as Python's own KeyboardInterrupt and
    SystemExit are none: an `except Exception` that takes a fault and goes on never takes a
    stop with it. A place that is to catch a stop names it — a run's own ending, and the
    writes after its record (stage.py, `hurried` and `hold_it`, too)."""


class Undecided(Exception):
    """An input's revision could not be decided: its source could not be read, or it is of a
    kind this program does not move. The message is the reason the record carries."""


class Unwritten(Exception):
    """A repo's lock could not be written, or does not hold what was decided — or its commit
    could not be made, or would carry what no rule accounts for; the message says which."""


class Unpinned(Exception):
    """The pins were not decided: their program could not walk, or what it left cannot be
    read. The message is the reason the record carries."""


class Held(Exception):
    """msa2's build lock was not free within the wait. `holder` is the holder's own line,
    `waited` the seconds this run waited."""

    def __init__(self, holder, waited):
        super().__init__("held by %s" % holder)
        self.holder, self.waited = holder, waited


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
    if not (isinstance(roster["state_dir"], str) and STATE_RE.match(roster["state_dir"])):
        raise Refusal("state_dir is not an absolute path of plain characters")
    upstream = roster["upstream"]
    if not isinstance(upstream, dict) or set(upstream) != UPSTREAM_KEYS:
        raise Refusal("upstream is not {%s}" % ", ".join(sorted(UPSTREAM_KEYS)))
    if not (isinstance(upstream["url"], str) and CACHE_URL_RE.match(upstream["url"])):
        raise Refusal("upstream names no cache address this program can ask")
    if not (isinstance(upstream["public_key"], str) and PUBLIC_KEY_RE.match(upstream["public_key"])):
        raise Refusal("upstream names no public key")
    for key, least in (("keep_days", 1), ("cores", 1), ("fetch_retries", 0), ("fetch_wait_s", 0),
                       ("build_wait_s", 0), ("build_ceiling_s", 1)):
        if not _is_int(roster[key], least):
            raise Refusal("%s is not a whole number of at least %d" % (key, least))
    if not (isinstance(roster["build_lock"], str) and STATE_RE.match(roster["build_lock"])):
        raise Refusal("build_lock is not an absolute path of plain characters")
    for key in ("copy_wait_s", "copy_poll_s"):
        if not _is_int(roster[key], 0):
            raise Refusal("%s is not a whole number of at least 0" % key)
    if not (isinstance(roster["marker"], str) and LINE_RE.match(roster["marker"])
            and roster["marker"] == roster["marker"].strip()):
        raise Refusal("marker is not one line a commit's message can carry as a line of its own")
    committer = roster["committer"]
    if not isinstance(committer, dict) or set(committer) != COMMITTER_KEYS:
        raise Refusal("committer is not {%s}" % ", ".join(sorted(COMMITTER_KEYS)))
    if not (isinstance(committer["name"], str) and LINE_RE.match(committer["name"])
            and "<" not in committer["name"] and ">" not in committer["name"]):
        raise Refusal("committer names nobody git can take as a name")
    if not (isinstance(committer["email"], str) and EMAIL_RE.match(committer["email"])):
        raise Refusal("committer has no e-mail address git can take")
    copies = roster["copies"]
    if not isinstance(copies, dict):
        raise Refusal("copies is not a list of sources, each with its home")
    for copy, home in copies.items():
        for what, source in (("a copy", copy), ("a copy's home", home)):
            if not (isinstance(source, str) and source.startswith("git+")
                    and GIT_URL_RE.match(source[len("git+"):])):
                raise Refusal("%s is no git source this program can ask: %r" % (what, source))
        if copy == home or home in copies:
            raise Refusal("the copy %s has no home that is not itself a copy" % copy)
    gates = roster["gates"]
    if not isinstance(gates, dict) or set(gates) != GATES_KEYS:
        raise Refusal("gates is not {%s}" % ", ".join(sorted(GATES_KEYS)))
    if not (isinstance(gates["branch"], str) and BRANCH_RE.match(gates["branch"])):
        raise Refusal("gates names no branch a push can make")
    for key, least in (("poll_s", 0), ("quiet_s", 0), ("ceiling_s", 0), ("rounds", 1)):
        if not _is_int(gates[key], least):
            raise Refusal("gates.%s is not a whole number of at least %d" % (key, least))
    if roster["through"] not in THROUGH:
        raise Refusal("through names no station part 2 is built to stop after: %r is not one of %s"
                      % (roster["through"], ", ".join(THROUGH)))
    merge = roster["merge"]
    if not isinstance(merge, dict) or set(merge) != MERGE_KEYS:
        raise Refusal("merge is not {%s}" % ", ".join(sorted(MERGE_KEYS)))
    if not _is_int(merge["away_s"], 0):
        raise Refusal("merge.away_s is not a whole number of at least 0")
    if not (isinstance(merge["lift"], str) and LINE_RE.match(merge["lift"])
            and merge["lift"] == merge["lift"].strip()):
        raise Refusal("merge.lift is not one line a hand can type")
    stage = roster["stage"]
    if not isinstance(stage, dict) or set(stage) != STAGE_KEYS:
        raise Refusal("stage is not {%s}" % ", ".join(sorted(STAGE_KEYS)))
    for key, least in (("poll_s", 0), ("ask_s", 1), ("ceiling_s", 0), ("tries", 1)):
        if not _is_int(stage[key], least):
            raise Refusal("stage.%s is not a whole number of at least %d" % (key, least))
    if not (isinstance(stage["boxes"], str) and LINE_RE.match(stage["boxes"])
            and stage["boxes"] == stage["boxes"].strip()):
        raise Refusal("stage.boxes is not one line a hand can type")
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
        if repo["branch"] == gates["branch"]:
            raise Refusal("repo %s is read at %s, which is the branch part 2 pushes: its merge "
                          "request would be from a branch into itself" % (name, repo["branch"]))
        for key in ("token_user_file", "token_file", "merge_token_file"):
            if not (isinstance(repo[key], str) and os.path.isabs(repo[key])):
                raise Refusal("repo %s: %s is not an absolute path" % (name, key))
        if not (isinstance(repo["api"], str) and API_URL_RE.match(repo["api"])):
            raise Refusal("repo %s: api is no address of a GitLab's API" % name)
        if not (isinstance(repo["project"], str) and PROJECT_RE.match(repo["project"])):
            raise Refusal("repo %s: project is no path of a project on a GitLab" % name)
        door = repo["open"]
        if (not isinstance(door, dict) or set(door) != OPEN_KEYS
                or not _is_int(door["push"], 0) or door["push"] not in OPEN_PUSH
                or not _is_int(door["merge"], 0) or door["merge"] not in OPEN_MERGE):
            raise Refusal("repo %s: open is not {push: one of %s, merge: one of %s} — who may push "
                          "to its main and who may merge into it while it is open, as GitLab's "
                          "levels" % (name, "/".join(str(n) for n in OPEN_PUSH),
                                      "/".join(str(n) for n in OPEN_MERGE)))
        if not isinstance(repo["gated_main"], bool):
            raise Refusal("repo %s: gated_main is neither true nor false" % name)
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
        if not isinstance(box["own_store"], bool):
            raise Refusal("box %s: own_store is neither true nor false" % box["name"])
        if not isinstance(box["prebuilt"], bool):
            raise Refusal("box %s: prebuilt is neither true nor false" % box["name"])
        if box["prebuilt"] and box["own_store"]:
            raise Refusal("box %s: the store itself is marked prebuilt — it builds what it takes, "
                          "and takes nothing from itself" % box["name"])
        lane = box["lane"]
        if not (isinstance(lane, list) and lane and all(isinstance(word, str) and word
                                                       for word in lane)
                and os.path.isabs(lane[0])):
            raise Refusal("box %s names no lane to ask it through: its command is a list of "
                          "words, the first an absolute path" % box["name"])
        reboot = box["reboot"]
        if reboot is not None and not (isinstance(reboot, list) and reboot
                                       and all(isinstance(word, str) and word for word in reboot)
                                       and os.path.isabs(reboot[0])):
            raise Refusal("box %s names no way to send it its reboot: its `reboot` is null or a "
                          "list of words, the first an absolute path" % box["name"])
        away = box["away"]
        if away is not None and not (isinstance(away, str) and LINE_RE.match(away)
                                     and away == away.strip() and len(away) <= AWAY_MAX):
            raise Refusal("box %s: away is neither null nor a few words of at most %d characters "
                          "— what its reboot takes away, as the band says it" % (box["name"], AWAY_MAX))
        for flag in ("wall", "watch"):
            if not isinstance(box[flag], bool):
                raise Refusal("box %s: %s is neither true nor false" % (box["name"], flag))
            if box[flag] and box["own_store"]:
                raise Refusal("box %s: the press's own box is marked %s — its reboot takes the hub "
                              "with it already, and part 3 waits no beat before it" % (box["name"], flag))
    for flag, what in (("wall", "the wall's kiosk"), ("watch", "Gatus")):
        marked = [box["name"] for box in boxes if box[flag]]
        if len(marked) > 1:
            raise Refusal("%s runs on one box, and the roster marks %d %s: %s"
                          % (what, len(marked), flag, ", ".join(marked)))
    holds = roster["holds"]
    if not isinstance(holds, dict) or set(holds) != HOLDS_KEYS:
        raise Refusal("holds is not {%s}" % ", ".join(sorted(HOLDS_KEYS)))
    for what, reason in sorted(holds.items()):
        # A hold is said with its reason or not at all: an empty one is refused, never read
        # as no hold — and never as a hold nobody can account for.
        if reason is not None and not (isinstance(reason, str) and LINE_RE.match(reason)
                                       and reason == reason.strip()
                                       and len(reason) <= REASON_MAX):
            raise Refusal("holds.%s is neither null nor a reason: one line of at most %d "
                          "characters, said by the hand that holds it" % (what, REASON_MAX))
    pins = roster["pins"]
    if not isinstance(pins, dict) or set(pins) != PINS_KEYS:
        raise Refusal("pins is not {%s}" % ", ".join(sorted(PINS_KEYS)))
    command = pins["command"]
    if not (isinstance(command, list) and command and all(isinstance(word, str) and word
                                                         for word in command)
            and os.path.isabs(command[0])):
        raise Refusal("pins names no program to start: its command is a list of words, the "
                      "first an absolute path")
    if not isinstance(pins["same"], list):
        raise Refusal("pins.same is not a list")
    for item in pins["same"]:
        # What a path may be is the pins' program's to say, and it refuses the rest; here it
        # is only held that each end names a repo this roster has.
        lead = item.get("as") if isinstance(item, dict) else None
        if (not isinstance(item, dict) or set(item) != SAME_KEYS
                or not isinstance(lead, dict) or set(lead) != AS_KEYS
                or not all(isinstance(end.get(key), str) for end in (item, lead)
                           for key in ("repo", "path"))):
            raise Refusal("an entry of pins.same is not {repo, path, as: {repo, path}}: %r"
                          % (item,))
        for end in (item, lead):
            if end["repo"] not in repos:
                raise Refusal("pins.same names a repo the roster does not hold: %r" % end["repo"])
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
            if walk_of(rec) is not None:
                rec["walk"] = walk.stop(rec["walk"], time.time(), "ended without a word")
            write_record(run_dir, rec)
            say("run %s: found still `running` with nothing running — recorded as died" % run_id)


# ---------------------------------------------------------------- the status

def process_of(pid):
    """The one name of a process that no later one can take: the boot it runs in, its pid and
    the tick the kernel started it at (/proc/<pid>/stat, field 22). None when there is no such
    process, or when this box does not say."""
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            boot = f.read().strip()
        with open("/proc/%d/stat" % pid) as f:
            # The second field is the command, in brackets, and may hold anything: the fields
            # are counted from its end, where the third begins.
            ticks = int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None
    return {"boot": boot, "pid": pid, "ticks": ticks} if boot else None


def alive(process):
    """Is the process a status names still running? A reader's question, answered here so that
    the writer and its readers cannot come to differ: the same boot, the same pid, started at
    the same tick. Anything that is not such a name is not alive."""
    if not isinstance(process, dict):
        return False
    pid = process.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid < 1:
        return False
    return process == process_of(pid)


def started_of(run_id):
    """A run is named by its start, so its name says when it started — also for a record that
    was written before records carried the time, or one that cannot be read."""
    return iso(datetime.datetime.strptime(run_id, ID_FMT).replace(tzinfo=UTC))


def write_status(state, process=None):
    """Where part 1 stands, in one file, renamed into place: the run that started last, the
    newest that has ended and the newest that is prepared. `process` is the caller's own name
    while its run is in flight, and is written only then. A record that cannot be read is
    `unread` by name and counts as the newest and as ended — never passed over."""
    runs_dir = os.path.join(state, "runs")
    newest = finished = prepared = acts = None
    for run_id in sorted(os.listdir(runs_dir)):
        path = os.path.join(runs_dir, run_id, "record.json")
        if not ID_RE.match(run_id) or not os.path.exists(path):
            continue  # not a run of this program's, or a start that never wrote a record
        try:
            started = started_of(run_id)
        except ValueError:
            continue  # shaped like a run's name and no moment in time: not a run either
        entry = {"id": run_id, "started": started, "ended": None, "outcome": "unread", "why": []}
        acts = None
        try:
            with open(path) as f:
                rec = json.load(f)
            outcome, why = rec.get("outcome"), rec.get("why") or []
            if not isinstance(outcome, str) or not isinstance(why, list):
                raise ValueError("it names no outcome this program wrote")
            entry.update(outcome=outcome, why=[clip(line) for line in why], ended=rec.get("ended"))
            # How many subjects the run moves, inputs and pins together, once it has decided
            # them, and how many pins a rule held where they stand: the wall's two counts.
            if _is_int(rec.get("moves"), 0):
                entry["moves"] = rec["moves"]
            held = (rec.get("counts") or {}).get("held") if isinstance(rec.get("counts"), dict) else None
            if _is_int(held, 0):
                entry["held"] = held
            # An update a hand held whole says so, with the hand's reason: it moves nothing
            # because a hand said so, and the wall's words for that are not `nothing to move`.
            holds = rec.get("holds")
            if isinstance(holds, dict) and isinstance(holds.get("update"), str) and holds["update"]:
                entry["by_hand"] = holds["update"]
            acts = walk_of(rec)
        except (OSError, ValueError, AttributeError) as e:
            entry["why"] = ["its record was not read: %s" % clip(e, 200)]
        newest = entry
        if entry["outcome"] != "running":
            finished = entry
        if entry["outcome"] == "prepared":
            prepared = entry
    in_flight = newest is not None and newest["outcome"] == "running"
    # The walk is the newest run's own and says so by that run's name, so that no reader can
    # draw one run's stations under another's: `acts` above is the last record's the loop read.
    status = {"schema": STATUS_SCHEMA, "written": iso(now()), "newest": newest,
              "finished": finished, "prepared": prepared,
              "process": process if in_flight else None,
              "walk": ({"run": newest["id"], "point": walk.point(acts), "acts": acts}
                       if newest is not None and acts is not None else None)}
    tmp = feed.status_path(state) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(status, f, indent=1)
        f.write("\n")
    os.replace(tmp, feed.status_path(state))


def walk_of(rec):
    """A record's walk when it is one — a list of stations, each with its name and its state —
    and None otherwise: a record from before runs walked, or one whose walk is not a walk."""
    acts = rec.get("walk") if isinstance(rec, dict) else None
    if isinstance(acts, list) and all(isinstance(act, dict) and isinstance(act.get("id"), str)
                                      and act.get("st") in walk.STATES for act in acts):
        return acts
    return None


def earlier_walks(runs_dir):
    """The walks of the kept runs that ended prepared: what a station's usual length is taken
    from (walk.usual). A record that cannot be read gives none — a usual length helps the wall
    say when, and no run stands on it."""
    walks = []
    for run_id in sorted(os.listdir(runs_dir)):
        try:
            with open(os.path.join(runs_dir, run_id, "record.json")) as f:
                rec = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("outcome") == "prepared" and walk_of(rec) is not None:
            walks.append(rec["walk"])
    return walks


def told(state, run_dir, rec, moved):
    """The run's walk has moved: write the record, then the status and the press's entry on the
    hub's feed, which carry the walk to the wall. The record is what a run stands on, and a
    record that cannot be written ends the run as it always did. The status and the entry are
    the wall's picture here: one that could not be written is said, and the run goes on."""
    rec["walk"] = moved
    write_record(run_dir, rec)
    try:
        write_status(state, process_of(os.getpid()))
        _SAID["status"] = None
    except Exception as e:  # noqa: BLE001 — the wall's picture is not what a run stands on
        words = clip("%s: %s" % (type(e).__name__, e))
        if _SAID["status"] != words:
            say("the status was not written at a station, and the wall is not told where "
                "the run stands: %s" % words)
        _SAID["status"] = words
    tell_feed(state, "running", station=True)


# What a write for the wall last said it could not do. A run has a dozen stations, and one
# that cannot write its picture says so once, and again when the reason is another — not at
# every station. The start's and the end's are said whatever came before.
_SAID = {"status": None, "feed": None}


def tell_feed(state, mine, station=False, part=1):
    """The press's entry on the hub's feed, written anew (feed.py). `mine` is this run's own
    word about the lock it holds, and `part` the part the run is of — part 2's run writes its
    entry through here too (stage.py). An entry that could not be written is said and fails no
    run: the row's reporter writes it again after every ending, and reds the row when it cannot.
    `station` is a write at one of the run's stations, where a failure already said is not
    said again. A stop that arrives while it is written is still a stop: Stopped is no
    Exception."""
    try:
        feed.write(state, mine, part=part)
        _SAID["feed"] = None
    except Exception as e:  # noqa: BLE001 — the wall's picture is not what a run stands on
        words = clip("%s: %s" % (type(e).__name__, e))
        if not (station and _SAID["feed"] == words):
            say("the press's entry on the hub's feed was not written: %s" % words)
        _SAID["feed"] = words


# ---------------------------------------------------------------- msa2's build lock

def take_build_lock(path, wait_s, who, waiting):
    """Take msa2's one build lock, waiting up to `wait_s` seconds for a holder. Returns (the
    descriptor that holds it, the seconds waited, the holder waited for or None). The lock is
    the kernel's and this process's own: it goes when the process does, however that ends,
    and no child inherits it. `waiting(holder)` is called once, when the lock is first found
    held. Raises Held when the wait ran out, and OSError when the lock could not be asked —
    neither is ever taken for a free lock."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        began, holder = time.monotonic(), None
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                # The holder's own line, read while the lock is held: only then is it true.
                seen = clip(os.pread(fd, 200, 0).decode("utf-8", "replace"), 200) or NO_NAME
                waited = time.monotonic() - began
                if waited >= wait_s:
                    raise Held(seen, int(waited))
                if holder is None:
                    waiting(seen)
                holder = seen
                time.sleep(min(BUILD_POLL_S, wait_s - waited))
        os.ftruncate(fd, 0)
        os.pwrite(fd, ("%s, pid %d\n" % (who, os.getpid())).encode(), 0)
        return fd, int(time.monotonic() - began), holder
    except BaseException:
        os.close(fd)
        raise


def take_turn(roster, run_id, rec, moved, who="the press's part 1"):
    """Before anything is read or built: this run's turn on msa2's build lock. Returns (the
    descriptor that holds the lock, None), or (None, why the run did not get its turn) — the
    one line the record's `why` and the row then carry. A run that has to wait stands at its
    first station meanwhile and says whom it waits for; the station begins anew once the
    lock is had, so the wait is not counted into what the station usually takes. `who` is
    what the holder's line calls this run, which the cache builder and the next run read
    while they wait: part 2 builds under the same lock and says it is part 2 (stage.py)."""
    first = rec["walk"][0]["id"]

    def waiting(holder):
        say("msa2's build lock is held by %s — waiting up to %d s"
            % (holder, roster["build_wait_s"]))
        moved(walk.begin(rec["walk"], first, time.time(), doing="waiting for msa2's build lock"))

    try:
        fd, waited, holder = take_build_lock(roster["build_lock"], roster["build_wait_s"],
                                             "%s, run %s" % (who, run_id), waiting)
    except Held as e:
        rec["build_lock"] = {"waited_s": e.waited, "held_by": e.holder, "had": False}
        why = ("msa2's build lock was not free after %d s — held by %s; nothing was read or built"
               % (e.waited, e.holder))
    except OSError as e:
        rec["build_lock"] = {"waited_s": 0, "held_by": None, "had": False}
        why = ("msa2's build lock could not be asked (%s) — nothing was read or built"
               % clip("%s: %s" % (type(e).__name__, e), 200))
    else:
        rec["build_lock"] = {"waited_s": waited, "held_by": holder, "had": True}
        if holder is not None:
            say("msa2's build lock was free after %d s" % waited)
        return fd, None
    say(why)
    moved(walk.fail(rec["walk"], first, time.time(), "msa2's build lock was not had"))
    return None, why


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


def run_git(args, mirror=None, repo=None, env=None):
    cmd = ["git"]
    if repo is not None:
        # The empty value clears every helper that came before it; then the one helper.
        cmd += ["-c", "credential.helper=", "-c", "credential.helper=" + credential_helper(repo)]
    if mirror is not None:
        cmd += ["--git-dir", mirror]
    p = subprocess.run(cmd + args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       errors="replace", env=dict(git_env(), **(env or {})))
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


def show(mirror, commit, path):
    """A file of the repo at a commit, as text, or ValueError with git's own reason."""
    rc, out, err = run_git(["show", "%s:%s" % (commit, path)], mirror=mirror)
    if rc != 0:
        raise ValueError("%s was not read at %s: %s" % (path, commit[:12], clip(err, 160)))
    return out


def lock_roots(lock):
    """The flake's own inputs out of a parsed flake.lock, as {name: …}: the revision each is
    locked at, the ref the flake asks for (its release line), where it comes from, and the
    node's `original` and `locked` as they stand. `own` is False for an input that is no
    node of its own but follows another's: it moves when that one does."""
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
        target = root["inputs"][name]
        node = node_of(target)
        locked, original = node.get("locked", {}), node.get("original", {})
        found[name] = {"rev": locked.get("rev"), "ref": original.get("ref"),
                       "source": _source_of(original or locked),
                       "own": isinstance(target, str), "original": original, "locked": locked}
    return found


def lock_inputs(mirror, commit):
    """What the commit locks each of the flake's own inputs at, from its flake.lock: the
    revision, the ref the flake asks for (its release line) and where it comes from. Raises
    when the lock cannot be read that way; the caller records that it is unread."""
    return {name: {"rev": node["rev"], "ref": node["ref"], "source": node["source"]}
            for name, node in lock_roots(json.loads(show(mirror, commit, "flake.lock"))).items()}


# ---------------------------------------------------------------- nix, asked

def first_error(text, otherwise):
    """Nix's own word for what went wrong: its first `error:` line that says something, else
    its last line."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines:
        if line.startswith("error:") and len(line) > len("error:"):
            return line
    return lines[-1] if lines else otherwise


def tool(cmd, child, log, paths=(), feed=None, quiet=False, fine=(0,)):
    """One call of nix or nix-store for a view. Its process is the one a stop ends. The view's
    log gets the question and the exit, and the answer too — unless the answer is a list this
    program reads back (`quiet`) and the exit is one it expects (`fine`)."""
    shown = " ".join(shlex.quote(c) for c in cmd)
    if paths:
        shown += " … %d paths" % len(paths)
    log.write(("$ %s\n" % shown).encode())
    log.flush()
    proc = subprocess.Popen(list(cmd) + list(paths),
                            stdin=subprocess.DEVNULL if feed is None else subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    child["proc"] = proc
    out, err = proc.communicate(None if feed is None else feed.encode())
    child["proc"] = None
    if not quiet or proc.returncode not in fine:
        log.write(out)
        log.write(err)
    log.write(("= exit %d\n" % proc.returncode).encode())
    log.flush()
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


# ---------------------------------------------------------------- what moves: the locks
#
# ONE REVISION PER INPUT, PER RELEASE LINE (ADR-0102's amendments of 2026-11-14 and
# 2026-11-16). The first thing an update moves is the repos' locks: which revision of NixOS
# and of each other input a box builds from. Until 2026-11-16 a press ran `nix flake update`
# in each repo by itself, at its own moment, and nothing held the repos to one revision. A
# run now decides every input ONCE — the tip of the branch the flakes ask for, read at one
# moment — and writes that revision into every lock that names the input at that branch.
# Repos that ask for different branches of one source sit on different release lines and
# get a revision each. An input its flake pins to one commit is not moved.
#
# AN INPUT READ FROM TWO PLACES is one input (`copies` in the roster: estate-lib, whose home
# is the forge and whose read-only copy msa2's GitLab keeps for the repos that live there).
# It is decided at its home, and each copy must hold that commit with the same content
# before a lock that reads the copy is written: a copy trails its home for the moments
# after a change lands there, and is waited for, bounded.
#
# WHAT IS ASKED OF NIX, each measured on msa2 with nix 2.34.9 on 2026-11-16:
#   `nix flake prefetch --json --refresh <address>`  names a branch's tip — its commit, its
#       content hash, when it was last changed — or, at an address that names a commit,
#       fetches exactly that one; a commit a copy does not hold is `Cannot find Git
#       revision`, exit 1
#   `nix flake lock <folder> --override-input <input> <address at the commit> …`  writes
#       those revisions into the folder's flake.lock, keeps each input's `original` — the
#       branch it asks for — and leaves every other input as it was; handed the revisions
#       a lock already holds, it leaves the file byte for byte
# The folder holds the repo's flake.nix and flake.lock and nothing else: a lock is made from
# those two alone, so no checkout of the repo is needed, and none is made.
#
# THE COMMIT a run makes for a repo sits on top of the `main` it read and changes
# flake.lock and the files the pins' walk rewrote («what moves: the pins», below) — or
# nothing, where nothing moved: an empty commit, so that every press
# takes one way through its later parts (Daniel, 2026-11-14). Its message carries the stage
# marker as a line of its own, which is what makes a box stage the landing and not switch
# to it. It is made in the repo's bare copy with git's plumbing, kept by the run's ref and
# pushed nowhere. Nothing in it names the run or the hour: its date is the date of the
# commit it sits on, so the same `main` with the same moves is the same commit — and, since
# three of the boxes stamp their commit into their system, the same six systems. A morning
# with nothing new builds nothing.

def address(spec, rev=None):
    """The address Nix is asked a source at, from what a lock says of it (`original`): its
    branch's tip, or with `rev` that one commit. Undecided when the source is of a kind this
    program does not move, or says something an address would have to carry and this
    program does not know how to write — never an address with a part left out."""
    kind = spec.get("type")
    if kind not in SOURCE_KEYS:
        raise Undecided("a source of the kind %r is not one this program moves" % (kind,))
    more = sorted(set(spec) - SOURCE_KEYS[kind])
    if more:
        raise Undecided("its lock says %s of it, which this program does not write into an "
                        "address" % ", ".join(more))
    ref = spec.get("ref")
    if kind == "github":
        for part in (spec.get("owner"), spec.get("repo")) + ((ref,) if ref is not None else ()):
            if not (isinstance(part, str) and WORD_RE.match(part)):
                raise Undecided("%r is no name this program writes into an address" % (part,))
        last = rev or ref
        return "github:%s/%s%s" % (spec["owner"], spec["repo"], "/" + last if last else "")
    url = spec.get("url")
    if not (isinstance(url, str) and GIT_URL_RE.match(url)):
        raise Undecided("%r is no git address this program can ask" % (url,))
    if ref is not None and not (isinstance(ref, str) and BRANCH_RE.match(ref)):
        raise Undecided("%r is no branch this program writes into an address" % (ref,))
    query = (["ref=" + ref] if ref else []) + (["rev=" + rev] if rev else [])
    return "git+" + url + ("?" + "&".join(query) if query else "")


def prefetch(addr, child, log):
    """Ask Nix what a source holds at an address: its commit, its content hash and when it
    was last changed. `--refresh`, so that the answer is the source's own of this moment
    and never one Nix remembered. Undecided, in Nix's words, when it could not be read."""
    rc, out, err = tool(["nix", "flake", "prefetch", "--json", "--refresh", addr], child, log)
    if rc != 0:
        raise Undecided(clip(first_error(err, "nix flake prefetch exited %d" % rc), 240))
    try:
        got = json.loads(out)
        rev, hash_ = got["locked"]["rev"], got["hash"]
        modified = got["locked"].get("lastModified")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Undecided("nix flake prefetch ended well and named no commit this program can read")
    if not (isinstance(rev, str) and COMMIT_RE.match(rev) and isinstance(hash_, str)
            and HASH_RE.match(hash_)):
        raise Undecided("nix flake prefetch named no commit and content hash: %s"
                        % clip(out, 160))
    return {"rev": rev, "hash": hash_,
            "modified": modified if _is_int(modified, 0) else None}


def named_of(group):
    """An input in a sentence: the name the repos give it, and the branch they ask for."""
    names = sorted({entry["input"] for entry in group["named_by"]})
    return "/".join(names) + (" (%s)" % group["ref"] if group["ref"] else "")


def gather(copies, locks):
    """Every input the read repos name, once per source and branch asked for: who names it,
    at which of its addresses, and the revision each lock holds it at. `locks` is
    {repo: lock_roots(…)}. An input its flake pins to one commit stands by itself — it is
    not moved — and so does each branch of one source: a release line of its own."""
    groups = {}
    for repo in sorted(locks):
        for name, node in sorted(locks[repo].items()):
            if not node["own"]:
                continue
            source, spec = node["source"], node["original"]
            pinned = spec.get("rev") if isinstance(spec.get("rev"), str) else None
            key = (copies.get(source, source), node["ref"] or "", pinned or "")
            group = groups.setdefault(key, {
                "source": key[0], "ref": node["ref"], "pinned": pinned, "state": "pending",
                "rev": None, "hash": None, "modified": None, "reason": None, "moves": None,
                "named_by": [], "specs": {}})
            group["named_by"].append({"repo": repo, "input": name, "at": source,
                                      "from": node["rev"]})
            # What each lock says of the source, kept per repo: two repos may name one source
            # and say different things of it, and neither is dropped for the other's.
            group["specs"][(repo, name)] = spec
    return [groups[key] for key in sorted(groups)]


def await_copy(source, spec, group, wait_s, poll_s, child, log):
    """A copy of an input must hold the commit decided at its home, with the same content,
    before a lock that reads the copy is written. A copy that does not hold it yet trails
    its home and is asked again, `poll_s` apart, for `wait_s`; past that, and for a copy
    whose content is another, Undecided — the repos would lock different things."""
    began, said = time.monotonic(), False
    while True:
        try:
            got = prefetch(address(spec, rev=group["rev"]), child, log)
            break
        except Undecided as e:
            waited = time.monotonic() - began
            if waited >= wait_s:
                raise Undecided("its copy at %s did not hold %s after %d s, and its home %s "
                                "does — %s" % (source, group["rev"][:12], waited,
                                               group["source"], e))
            if not said:
                say("%s: its copy at %s does not hold %s yet — asking again for up to %d s"
                    % (named_of(group), source, group["rev"][:12], wait_s))
                said = True
            time.sleep(min(poll_s, wait_s - waited))
    if (got["rev"], got["hash"]) != (group["rev"], group["hash"]):
        raise Undecided("its copy at %s holds %s with other content than its home %s (%s "
                        "against %s) — a copy that is not its source"
                        % (source, got["rev"][:12], group["source"], got["hash"], group["hash"]))


def decide_one(group, roster, child, log):
    """Decide one input: the tip of the branch asked for, read at its home once, and every
    copy it is read from holding that commit. An input its flake pins stays where it is."""
    if group["pinned"]:
        group.update(state="pinned", rev=group["pinned"], moves=False)
        return
    # Every address the input is read at must be one this program can write, in every repo:
    # one that is not leaves the input undecided, never a repo's lock written without it.
    at = {}
    for use in group["named_by"]:
        spec = group["specs"][(use["repo"], use["input"])]
        address(spec)
        at.setdefault(use["at"], spec)
    home = at.get(group["source"])
    if home is None:
        # Every repo reads it from a copy: the home's address is a copy's, at the home.
        home = dict(next(iter(at.values())), url=group["source"][len("git+"):])
    group.update(prefetch(address(home), child, log))
    for source, spec in sorted(at.items()):
        if source != group["source"]:
            await_copy(source, spec, group, roster["copy_wait_s"], roster["copy_poll_s"],
                       child, log)
    group.update(state="decided",
                 moves=any(entry["from"] != group["rev"] for entry in group["named_by"]))


def write_lock(work, mirror, base, wanted, child, log):
    """Write a repo's lock: `wanted` is {input: (the address of its source at the decided
    commit, that commit)}. The folder `work` is made anew and holds the repo's flake.nix and
    flake.lock at `base` and nothing else. Returns (the new flake.lock's path, or None where
    Nix left the lock as it was; the inputs as the lock then holds them). Read back from the
    file Nix wrote: every input at the commit that was decided, and asking for the branch
    it asked for before — else Unwritten, by name."""
    remove_tree(work)
    os.makedirs(work)
    try:
        before = show(mirror, base, "flake.lock")
        for name, text in (("flake.nix", show(mirror, base, "flake.nix")), ("flake.lock", before)):
            with open(os.path.join(work, name), "w") as f:
                f.write(text)
    except ValueError as e:
        raise Unwritten(clip(e, 240))
    if wanted:
        cmd = ["nix", "flake", "lock", work]
        for name in sorted(wanted):
            cmd += ["--override-input", name, wanted[name][0]]
        rc, _, err = tool(cmd, child, log)
        if rc != 0:
            raise Unwritten(clip(first_error(err, "nix flake lock exited %d" % rc), 240))
    path = os.path.join(work, "flake.lock")
    try:
        with open(path) as f:
            after = f.read()
        roots, was = lock_roots(json.loads(after)), lock_roots(json.loads(before))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Unwritten("the lock Nix left could not be read: %s"
                        % clip("%s: %s" % (type(e).__name__, e), 200))
    for name, (_addr, rev) in sorted(wanted.items()):
        if name not in roots or roots[name]["rev"] != rev:
            raise Unwritten("the lock holds %s at %s where %s was decided"
                            % (name, (roots.get(name, {}).get("rev") or "nothing")[:12], rev[:12]))
    for name in sorted(was):
        if name not in roots or roots[name]["original"] != was[name]["original"]:
            raise Unwritten("the lock no longer asks for %s as the flake does" % name)
    return (None if after == before else path), roots


def subject_of(moved, suffix, compact):
    """A commit's subject: the lock's inputs where the lock moved, then what the pins' walk
    adds for what moved in this repo, in the rules' own words — the kernels, GitLab, the
    sidecar, the recipes, the image lines, the sources. A subject is what a merge request is
    titled with when a later part opens one: where it runs past what a title may hold, the
    walk's lists are counted (`compact`), and what is still too long is cut, never sent
    whole. Nothing of the run or the hour."""
    if moved:
        names = [move["input"] for move in moved]
        base = "press: flake.lock — " + ", ".join(names[:4]) + (
            ", +%d more" % (len(names) - 4) if len(names) > 4 else "")
    else:
        base = "press"
    subject = base
    for tail in (suffix, compact):
        subject = base + tail
        if subject.startswith("press; "):
            subject = "press: " + subject[len("press; "):]
        if len(subject) <= SUBJECT_MAX:
            break
    if subject == "press":
        subject = "press: nothing moved in this repo"
    return subject if len(subject) <= SUBJECT_MAX else subject[:SUBJECT_MAX - 1] + "…"


def commit_message(moved, pins, marker):
    """The message of a run's commit: what it moves in this repo — its lock's inputs, then
    its pins, a line each — and the stage marker as a line of its own. `pins` is the walk's
    word for this repo: its `suffix` and `suffix_compact` for the subject, its `lines`.
    Nothing of the run or the hour — the same moves are the same message."""
    lines = ["%s%s: %s → %s" % (move["input"], " (%s)" % move["ref"] if move["ref"] else "",
                                (move["from"] or "nothing")[:12], move["to"][:12])
             for move in moved] + list(pins["lines"])
    subject = subject_of(moved, pins["suffix"], pins["suffix_compact"])
    return "\n".join([subject, ""] + lines + ([""] if lines else []) + [marker]) + "\n"


# ---------------------------------------------------------------- what moves: the pins
#
# THE PINS ARE THE OLD PRESS'S RULES', RUN AS THEY ARE (ADR-0102, decision 11, and its
# amendment of 2026-11-16 on the pins). What moves a recipe, an image line, a source pin,
# GitLab, the sidecar and nixci's runner — how far, and that a subject which cannot be read
# is held by name while the rest go on — is decided by the pins' program (pins.py, beside
# this file), which loads those rules unchanged. This program restates none of them and
# never loads them: it starts that program as a child, once per run, after the locks are
# written, and reads an exit code and a file.
#
# WHAT THE WALK IS HANDED: one tree per repo whose lock stands — the repo's files at the
# `main` the run read, laid out of the bare copy into a folder made anew, with the lock the
# run just wrote. The sidecar follows the host's agent, whose version is read out of that
# lock, which is why the pins come after the locks. Beside each tree goes the lock as `main`
# had it: the rules name the kernels a moved nixpkgs brings from the two.
#
# WHAT IT HANDS BACK: every subject once, as moved, current or held with its reason, and per
# repo the files it changed, the words a commit's subject gets for them and a line each for
# its message. A HELD SUBJECT LEAVES THE RUN PREPARED (Daniel, 2026-11-16): it is in the
# record by name and on the wall as a count, and it pages nobody. A program that could not
# walk, crashed, or left a result this program cannot read has decided nothing: the update
# is then undecided as a whole — no commit in any repo, nothing built, the run `not
# prepared` by name. What a crashed walk left in the trees is never committed.
#
# THE COMMIT IS MADE FROM WHAT THE TREE HOLDS, and held against what was said: git itself
# says which files differ from `main`, and every one of them must be the lock or a path the
# walk named. A file that differs and that no rule accounts for — a half-written file, a
# rule that wrote more than it said — leaves that repo without a commit, by name. So does a
# file the walk left that the repo ignores, which a commit would silently leave out.
# (Measured on NixMain with git 2.54 on 2026-11-16: a bare copy takes `--work-tree`, an
# index of its own lays 3,335 files out in 0.12 s and reads them back in as much, an
# untouched tree writes `main`'s own tree, and a new file the repo ignores is in no diff.)

def _git(mirror, args, env=None):
    """git in a repo's bare copy; its answer as it gave it, or Unwritten with git's reason."""
    rc, out, err = run_git(args, mirror=mirror, env=env)
    if rc != 0:
        raise Unwritten("git %s: %s" % (next((arg for arg in args if not arg.startswith("-")
                                              and not os.path.isabs(arg)), args[0]),
                                        clip(err, 200)))
    return out


def _some(paths, most=5):
    paths = sorted(paths)
    return ", ".join(paths[:most]) + (" and %d more" % (len(paths) - most) if len(paths) > most else "")


def make_tree(mirror, base, work, lock_path):
    """A repo's files as the run's commit will have them before the pins: `base`'s, in a
    folder made anew, with the lock the run just wrote where it wrote one. Laid out of the
    bare copy with git's plumbing over an index of its own — the index its commit is later
    made from. Returns (the tree's folder, `base`'s flake.lock as a file beside it, the
    index's environment); Unwritten when it could not be laid out."""
    tree = os.path.join(work, "tree")
    index = {"GIT_INDEX_FILE": os.path.join(work, "index")}
    before = os.path.join(work, "flake.lock.before")
    try:
        remove_tree(work)
        os.makedirs(tree)
        _git(mirror, ["read-tree", base], env=index)
        _git(mirror, ["--work-tree", tree, "checkout-index", "--all", "--force"], env=index)
        shutil.copyfile(os.path.join(tree, "flake.lock"), before)
        if lock_path is not None:
            shutil.copyfile(lock_path, os.path.join(tree, "flake.lock"))
    except OSError as e:
        raise Unwritten("its files could not be laid out for the pins: %s"
                        % clip("%s: %s" % (type(e).__name__, e), 200))
    return tree, before, index


def _word(value):
    return isinstance(value, str) and (value == "" or bool(LINE_RE.match(value)))


def check_pins(result, trees):
    """What the pins' program left, held to what this program takes from it — Unpinned by
    name where it is anything else. A line or a subject's words go into a commit's message:
    each is one line, or nothing is taken."""
    if not isinstance(result, dict) or result.get("schema") != PINS_SCHEMA:
        raise Unpinned("what the pins' program left is not a %s" % PINS_SCHEMA)
    if result.get("state") != "walked" or result.get("dry") is not False:
        raise Unpinned("the pins' program did not walk for real: its result says %r%s"
                       % (result.get("state"), ", dry" if result.get("dry") else ""))
    repos, subjects = result.get("repos"), result.get("subjects")
    if not isinstance(repos, dict) or set(repos) != set(trees):
        raise Unpinned("the pins' program answered for %s where it was handed %s"
                       % (", ".join(sorted(repos)) if isinstance(repos, dict) and repos
                          else "no repo", ", ".join(sorted(trees)) or "no repo"))
    for name, mine in repos.items():
        if not (isinstance(mine, dict)
                and isinstance(mine.get("paths"), list)
                and all(isinstance(path, str) and path for path in mine["paths"])
                and _word(mine.get("suffix")) and _word(mine.get("suffix_compact"))
                and isinstance(mine.get("lines"), list)
                and all(_word(line) and line for line in mine["lines"])):
            raise Unpinned("what the pins' program says of %s is not paths, a subject's words "
                           "and lines, each one line" % name)
    if not (isinstance(subjects, list)
            and all(isinstance(row, dict) and isinstance(row.get("key"), str)
                    and row.get("outcome") in ("moved", "current", "held") for row in subjects)):
        raise Unpinned("the pins' program named a subject without its name or with an outcome "
                       "that is not moved, current or held")
    for count in ("moved", "held", "current"):
        if not _is_int(result.get(count), 0):
            raise Unpinned("the pins' program did not count what it %s" % count)
    images, memory = result.get("images"), result.get("memory")
    if not (isinstance(images, list)
            and all(isinstance(row, dict) and row.get("how") in ("known", "fetched", "failed")
                    for row in images)
            and isinstance(memory, dict)):
        raise Unpinned("the pins' program did not say of each image whether its hash was "
                       "known, fetched or not had, or what it remembered")


def remembered(state, mirrors, root):
    """What the newest prepared update holds, laid out for the pins' program (the header,
    WHAT A RUN REMEMBERS): {"run", "trees": {repo: a folder}, "lacking": {repo: why}}, or
    None when no kept run ended prepared — this run's own record says `running` while it is
    asked, so it is never its own memory. Each folder holds a repo's files as
    that run's commit has them, out of the repo's bare copy, where refs/prepared/<run> keeps
    the commit for as long as its run is kept. A repo whose commit could not be laid out is
    `lacking`, by name: the walk then downloads what that repo would have answered."""
    runs_dir = os.path.join(state, "runs")
    for other in sorted(os.listdir(runs_dir), reverse=True):
        if not ID_RE.match(other):
            continue
        try:
            with open(os.path.join(runs_dir, other, "record.json")) as f:
                was = json.load(f)
        except (OSError, ValueError):
            continue
        # A run a hand held whole decided no pin: its commits hold `main`'s recipes, and a
        # walk that remembered them would download every image that moved once more. The
        # update before it is still the memory, for as long as its run is kept.
        pins = was.get("pins") if isinstance(was, dict) else None
        if (isinstance(was, dict) and was.get("outcome") == "prepared"
                and not (isinstance(pins, dict) and pins.get("state") == "held")):
            break
    else:
        return None
    known = {"run": other, "trees": {}, "lacking": {}}
    for name in sorted(mirrors):
        tree = os.path.join(root, name)
        index = {"GIT_INDEX_FILE": os.path.join(root, name + ".index")}
        try:
            entry = was.get("repos", {}).get(name)
            commit = entry.get("commit") if isinstance(entry, dict) else None
            if not (isinstance(commit, str) and COMMIT_RE.match(commit)):
                raise Unwritten("run %s holds no commit of it" % other)
            os.makedirs(tree)
            _git(mirrors[name], ["read-tree", commit], env=index)
            _git(mirrors[name], ["--work-tree", tree, "checkout-index", "--all", "--force"],
                 env=index)
        except (Unwritten, OSError, AttributeError) as e:
            known["lacking"][name] = clip("%s" % e if isinstance(e, Unwritten)
                                          else "%s: %s" % (type(e).__name__, e), 200)
            say("%s: what run %s prepared of it is not remembered — %s"
                % (name, other, known["lacking"][name]))
            continue
        known["trees"][name] = tree
    return known


def walk_pins(roster, root, trees, known, child, log):
    """Start the pins' program over the trees and return what it found (its result: pins.py's
    header). `trees` is {repo: (the tree's folder, the lock `main` had)}, and `known` what
    the newest prepared update holds (`remembered`, above), or None. What it says goes
    into the run's pins.log and the journal as it says it, and its process is the one a stop
    ends — its own downloads with it, since a unit's stop reaches every process of the unit.
    Unpinned, by name, when it could not be started, did not end well, or left nothing this
    program can read: never taken for a walk that found nothing to move."""
    plan_path, out_path = os.path.join(root, "plan.json"), os.path.join(root, "out.json")
    with open(plan_path, "w") as f:
        json.dump({"schema": PINS_PLAN_SCHEMA, "dry": False, "same": roster["pins"]["same"],
                   "known": known, "holds": {"gitlab": roster["holds"]["gitlab"]},
                   "trees": {name: {"tree": tree, "lock_before": before}
                             for name, (tree, before) in sorted(trees.items())}}, f, indent=1)
    cmd = roster["pins"]["command"] + ["--plan", plan_path, "--out", out_path]
    log.write(("$ %s\n" % " ".join(shlex.quote(c) for c in cmd)).encode())
    log.flush()
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
    except OSError as e:
        raise Unpinned("the pins' program could not be started: %s"
                       % clip("%s: %s" % (type(e).__name__, e), 200))
    child["proc"] = proc
    last = ""
    for raw in proc.stdout:
        log.write(raw)
        log.flush()
        line = raw.decode("utf-8", "replace").rstrip()
        print("[pins] %s" % line, flush=True)
        last = line.strip() or last
    rc = proc.wait()
    child["proc"] = None
    log.write(("= exit %d\n" % rc).encode())
    log.flush()
    result = unread = None
    try:
        with open(out_path) as f:
            result = json.load(f)
    except (OSError, ValueError) as e:
        unread = clip("%s: %s" % (type(e).__name__, e), 160)
    if rc != 0:
        said = result.get("why") if isinstance(result, dict) else None
        raise Unpinned("the pins' program exited %d — %s"
                       % (rc, clip(said or last or "and said nothing", 300)))
    if result is None:
        raise Unpinned("the pins' program ended well and left no result this program can "
                       "read: %s" % unread)
    check_pins(result, trees)
    return result


def make_commit(mirror, base, tree, index, expected, message, committer, work):
    """A commit on top of `base` in the repo's bare copy, made from what `tree` now holds:
    every file that differs from `base` — the lock, and what the pins' walk rewrote — or
    nothing, where nothing differs: an empty commit. `expected` is what may differ: the lock
    where it moved, and the paths the walk named. A file that differs and is not among them
    is Unwritten by name, and so is one the walk left that the repo ignores. Made with git's
    plumbing over the index the tree was laid out from, so no checkout exists but the tree.
    Its name, e-mail and date are fixed — the date is `base`'s — so the same base, files and
    message are the same commit. Returns (its hash, the files it changes)."""
    at = ["--work-tree", tree]
    _git(mirror, at + ["add", "--all"], env=index)
    changed = sorted(path for path in _git(
        mirror, ["diff-index", "--cached", "--name-only", "-z", base], env=index).split("\0") if path)
    stray = [path for path in changed if path not in expected]
    if stray:
        raise Unwritten("its files differ from the main that was read in %s, which no rule "
                        "said it moved" % _some(stray))
    ignored = [path for path in _git(
        mirror, at + ["ls-files", "--others", "--ignored", "--exclude-standard", "-z"],
        env=index).split("\0") if path]
    if ignored:
        raise Unwritten("the walk left %s, which the repo ignores — a commit would leave it "
                        "out" % _some(ignored))
    wrote = _git(mirror, ["write-tree"], env=index).strip()
    when = "@%s +0000" % _git(mirror, ["show", "-s", "--format=%ct", base]).strip()
    with open(os.path.join(work, "message"), "w") as f:
        f.write(message)
    commit = _git(mirror, ["commit-tree", wrote, "-p", base, "-F", os.path.join(work, "message")],
                  env={"GIT_AUTHOR_NAME": committer["name"], "GIT_AUTHOR_EMAIL": committer["email"],
                       "GIT_COMMITTER_NAME": committer["name"],
                       "GIT_COMMITTER_EMAIL": committer["email"],
                       "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}).strip()
    if not COMMIT_RE.match(commit):
        raise Unwritten("git commit-tree ended well and named no commit")
    return commit, changed


def moves_word(count):
    return "%d move%s" % (count, "" if count == 1 else "s")


def decide(roster, state, run_id, run_dir, rec, mirrors, child, moved):
    """Between the repos and the builds: decide what moves — every input once, then the pins
    — and make each repo's commit, the record and the walk's `moves` station written as it
    goes. Returns the repos whose commit is made — the ones a box can be built from. An
    update is decided whole or not at all: an input that could not be decided leaves no lock
    written, and pins that could not be decided leave no commit made, in any repo (Daniel,
    2026-11-16, and the header). An update a hand holds whole is decided too — as one that
    moves nothing: no input and no pin is asked, and each repo gets the empty commit (the
    header, WHAT A HAND HOLDS BACK)."""
    locks = {}
    for name in sorted(mirrors):
        entry = rec["repos"][name]
        try:
            locks[name] = lock_roots(json.loads(show(mirrors[name], entry["base"], "flake.lock")))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            entry.update(lock="unread", lock_reason=clip("%s: %s" % (type(e).__name__, e), 200))
    groups = gather(roster["copies"], locks)

    def recorded():
        return [{key: value for key, value in group.items() if key != "specs"} for group in groups]

    rec["decided"] = recorded()
    moved(walk.begin(rec["walk"], "moves", time.time(), doing="deciding", n=len(groups)))
    lock_root, pin_root = os.path.join(state, "lock-work"), os.path.join(state, "pin-work")
    # A folder of its own, beside the trees': a repo may have any name a tree's folder has.
    known_root = os.path.join(state, "known-work")
    made = set()
    # What a hand holds back of this update: all of it, or nothing of it here — GitLab's hold
    # is the pins' program's to keep, which is told of it in its plan (walk_pins).
    hold = roster["holds"]["update"]
    try:
        with open(os.path.join(run_dir, "logs", "moves.log"), "ab") as log:
            if hold is not None:
                say("the update is %s: no input and no pin is asked, and nothing moves"
                    % (BY_HAND % hold))
                log.write(("# the update is %s — nothing is asked of nix\n"
                           % (BY_HAND % hold)).encode())
            for at, group in enumerate(groups, 1):
                try:
                    if hold is not None and not group["pinned"]:
                        # Not asked: it stays where each lock holds it, and no lock that
                        # names it is written.
                        group.update(state="held", moves=False, reason=BY_HAND % hold)
                    else:
                        decide_one(group, roster, child, log)
                except Undecided as e:
                    group.update(state="unread", reason=clip(e))
                    say("%s: unread — %s" % (named_of(group), group["reason"]))
                else:
                    if group["state"] == "held":
                        say("%s: held where each lock has it" % named_of(group))
                    else:
                        say("%s: %s %s%s" % (
                            named_of(group), "pinned at" if group["pinned"] else "at",
                            group["rev"][:12], " — moves" if group["moves"] else ""))
                rec["decided"] = recorded()
                moved(walk.count(rec["walk"], "moves", at))
            unread = [group for group in groups if group["state"] == "unread"]
            if unread:
                for name in locks:
                    rec["repos"][name].update(lock="undecided", lock_reason=(
                        "the update was not decided: %s unread"
                        % ", ".join(named_of(group) for group in unread)))
                rec["pins"].update(state="skipped", reason="the update was not decided before them")
                moved(walk.fail(rec["walk"], "moves", time.time(), "%d of %d unread: %s" % (
                    len(unread), len(groups), ", ".join(named_of(group) for group in unread))))
                return made
            moved(walk.count(rec["walk"], "moves", len(groups), doing="writing the locks"))
            written = {}
            for name in sorted(locks):
                entry = rec["repos"][name]
                mine = [(use["input"], group) for group in groups if group["state"] == "decided"
                        for use in group["named_by"] if use["repo"] == name]
                try:
                    wanted = {inp: (address(group["specs"][(name, inp)], rev=group["rev"]),
                                    group["rev"])
                              for inp, group in mine}
                    lock_path, roots = write_lock(os.path.join(lock_root, name), mirrors[name],
                                                  entry["base"], wanted, child, log)
                    changed = [{"input": inp, "ref": group["ref"],
                                "from": locks[name][inp]["rev"], "to": group["rev"]}
                               for inp, group in sorted(mine, key=lambda pair: pair[0])
                               if locks[name][inp]["rev"] != group["rev"]]
                    if lock_path is not None and not changed:
                        # Nix wrote something nobody decided: an input the lock did not hold,
                        # taken at whatever its tip was. That is not one revision per input.
                        raise Unwritten("Nix changed the lock although none of its inputs "
                                        "moved — the lock on main does not hold what its "
                                        "flake.nix asks for")
                except (Undecided, Unwritten) as e:
                    entry.update(lock="unwritten", lock_reason=clip(e))
                    say("%s: its lock was not written — %s" % (name, entry["lock_reason"]))
                    continue
                entry.update(lock="moved" if changed else "same", moved=changed,
                             inputs={inp: {"rev": node["rev"], "ref": node["ref"],
                                           "source": node["source"]}
                                     for inp, node in roots.items()})
                entry.pop("inputs_unread", None)
                written[name] = (lock_path, changed)

        # The pins: one tree per repo whose lock stands, one walk over them all.
        remove_tree(pin_root)
        os.makedirs(pin_root)
        trees = {}
        for name in sorted(written):
            try:
                trees[name] = make_tree(mirrors[name], rec["repos"][name]["base"],
                                        os.path.join(pin_root, name), written[name][0])
            except Unwritten as e:
                rec["repos"][name]["commit_reason"] = clip(e)
                say("%s: %s" % (name, rec["repos"][name]["commit_reason"]))
        if not trees:
            # No repo's lock stands, so no repo can take a pin: there is nothing to walk, and
            # the locks' own reasons are what the run is not prepared for.
            rec["pins"].update(state="skipped", reason="no repo's lock stands")
            moved(walk.fail(rec["walk"], "moves", time.time(), "%d of %d locks not written: %s"
                            % (len(mirrors), len(mirrors), ", ".join(sorted(mirrors)))))
            return made
        if hold is not None:
            # No walk is started: a held update asks no registry and no GitHub. What a walk
            # that found nothing to move would have said of each repo — no file changed, no
            # word for a commit's message — is all the commits below take from one.
            found = {"moved": 0, "held": 0, "current": 0,
                     "repos": {name: {"paths": [], "lines": [], "suffix": "",
                                      "suffix_compact": ""} for name in trees}}
            rec["pins"].update(state="held", reason=BY_HAND % hold, seconds=0)
            with open(os.path.join(run_dir, "logs", "pins.log"), "ab") as log:
                log.write(("# no walk: the update is %s\n" % (BY_HAND % hold)).encode())
        else:
            moved(walk.count(rec["walk"], "moves", len(groups), doing="deciding the pins"))
            began = time.monotonic()
            # What the newest prepared update holds, for the walk to answer a hash from.
            remove_tree(known_root)
            os.makedirs(known_root)
            known = remembered(state, mirrors, known_root)
            try:
                with open(os.path.join(run_dir, "logs", "pins.log"), "ab") as log:
                    found = walk_pins(roster, pin_root,
                                      {name: tree[:2] for name, tree in trees.items()}, known,
                                      child, log)
            except Unpinned as e:
                rec["pins"].update(state="undecided", reason=clip(e),
                                   seconds=int(time.monotonic() - began))
                say("the pins were not decided — %s" % rec["pins"]["reason"])
                moved(walk.fail(rec["walk"], "moves", time.time(), "the pins were not decided"))
                return made
            rec["pins"].update(
                state="decided", seconds=int(time.monotonic() - began),
                **{key: found.get(key) for key in ("subjects", "moved", "held", "current",
                                                   "kernels", "downloads", "asked", "images",
                                                   "memory")})
            say("the pins: %s, %d held, %d current (%d s)" % (
                moves_word(found["moved"]), found["held"], found["current"],
                rec["pins"]["seconds"]))
            if found["images"]:
                say("the images: %d known from run %s, %d downloaded" % (
                    sum(1 for row in found["images"] if row["how"] == "known"),
                    found["memory"].get("run"),
                    sum(1 for row in found["images"] if row["how"] == "fetched")))
        inputs = sum(1 for group in groups if group["moves"])
        rec["counts"] = {"inputs": inputs, "pins": found["moved"], "held": found["held"]}
        rec["moves"] = inputs + found["moved"]
        moved(walk.count(rec["walk"], "moves", len(groups), doing="writing the commits"))
        for name in sorted(trees):
            entry = rec["repos"][name]
            lock_path, changed = written[name]
            tree, _before, index = trees[name]
            mine = found["repos"][name]
            try:
                commit, files = make_commit(
                    mirrors[name], entry["base"], tree, index,
                    set(mine["paths"]) | ({"flake.lock"} if lock_path is not None else set()),
                    commit_message(changed, mine, roster["marker"]), roster["committer"],
                    os.path.join(pin_root, name))
                rc, _, err = run_git(["update-ref", "refs/prepared/%s" % run_id, commit],
                                     mirror=mirrors[name])
                if rc != 0:
                    raise Unwritten("the run's ref was not moved onto its commit: %s"
                                    % clip(err, 200))
            except Unwritten as e:
                entry["commit_reason"] = clip(e)
                say("%s: its commit was not made — %s" % (name, entry["commit_reason"]))
                continue
            entry.update(commit=commit, changed=files,
                         pins={"paths": sorted(mine["paths"]), "lines": list(mine["lines"])})
            made.add(name)
            what = [move["input"] for move in changed] + list(mine["lines"])
            say("%s: %s — its commit is %s" % (
                name, "moves " + ", ".join(what) if what else "nothing moved", commit[:12]))
        # Which repos have no commit, and for which of the two reasons: the lock, or the commit.
        failed = ["%d of %d %s: %s" % (len(names), len(mirrors), what, ", ".join(names))
                  for what, names in (
                      ("locks not written", sorted(set(mirrors) - set(written))),
                      ("commits not made", sorted(set(written) - made))) if names]
        if failed:
            moved(walk.fail(rec["walk"], "moves", time.time(), "; ".join(failed)))
        elif hold is not None:
            moved(walk.end(rec["walk"], "moves", time.time(), did="nothing, held by hand"))
        else:
            moved(walk.end(rec["walk"], "moves", time.time(), did=moves_word(rec["moves"]) + (
                ", %d held" % found["held"] if found["held"] else "")))
        return made
    finally:
        end_child(child)
        for root in (lock_root, pin_root, known_root):
            try:
                remove_tree(root)
            except OSError as e:
                say("the folder %s was not deleted (%s) — the next run makes it anew"
                    % (root, clip(e, 160)))


def why_no_commit(rec, repo):
    """Why a repo that was read has no commit of this run's: its lock, the pins, or the
    commit itself — in that order, since each comes before the next."""
    entry = rec["repos"][repo]
    if entry["lock"] in ("unread", "undecided", "unwritten"):
        return entry["lock_reason"]
    if rec["pins"]["state"] == "undecided":
        return "the pins were not decided"
    return entry["commit_reason"] or "its commit was not made"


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


# ---------------------------------------------------------------- each box's own view

BUILD_HEAD = re.compile(r"^(?:this derivation|these (\d+) derivations) will be built:$")
FETCH_HEAD = re.compile(r"^(?:this path|these (\d+) paths) will be fetched "
                        r"\((.+) download, (.+) unpacked\):$")
LISTED = re.compile(r"^  (/nix/store/[0-9a-z]{32}-\S+)$")
STORE_PATH_RE = re.compile(r"^/nix/store/[0-9a-z]{32}-[^/]+$")
UNTRUSTED = re.compile(r"^path '(/nix/store/[^']+)' is untrusted$")
# Nix saying it will ask once more. What it ends on is what counts: its last word on a cache it
# gave up on has no "retrying" in it, and is caught as something beside the lists.
RETRYING = re.compile(r"^warning: unable to download .*; retrying in \d+ ms \(attempt \d+/\d+\)$")
NO_BINDING = "has no environment binding named"
# The one root that keeps a box's list (keep()): a file Nix writes while it evaluates, whose
# text is the paths and whose references are therefore the paths.
KEEP_EXPR = ('builtins.toFile "%s" (builtins.concatStringsSep "\\n" '
             '(map (p: "${builtins.storePath p}") (builtins.fromJSON (builtins.readFile %s))) + "\\n")')


def short_name(path):
    """A store path's name without its hash: what a sentence can carry."""
    return os.path.basename(path)[33:] or path


def named(paths, most=5):
    names = sorted(short_name(p) for p in paths)
    return ", ".join(names[:most]) + (" and %d more" % (len(names) - most) if len(names) > most else "")


def chunked(items, size=400):
    """A list of paths as arguments, a few hundred at a time: a system's list is longer than
    one command line may be."""
    items = sorted(items)
    for at in range(0, len(items), size):
        yield items[at:at + size]


def plan_options(upstream):
    """What the dry run is asked under: the one cache every box trusts and that cache's key
    alone, spelled out, so that nothing msa2's own nix.conf holds or gains changes what a box
    would do. `fallback` is off: a cache that stops answering midway then ends the read
    (exit 1, fired 2026-11-15) instead of being disabled and planned around."""
    return ["--option", "substituters", upstream["url"], "--option", "extra-substituters", "",
            "--option", "trusted-public-keys", upstream["public_key"],
            "--option", "extra-trusted-public-keys", "", "--option", "require-sigs", "true",
            "--option", "fallback", "false"]


def parse_plan(text, url):
    """Nix's dry run, read back: (the derivations it would build, the paths it would fetch,
    what it said of their size). It prints those two lists and nothing else, so anything
    beside them ends the read and is never a number. The case that matters: a cache that
    cannot be reached is passed over with a warning and exit 0, and Nix then plans to build
    everything from source (fired 2026-11-15) — hence a warning, a count that does not match
    its list, and a plan with nothing to fetch are each `unread`. One line is let through:
    Nix saying that it asks again."""
    builds, fetches, announced, sizes, into = [], [], {}, None, None
    for line in text.splitlines():
        listed = LISTED.match(line)
        if listed and into is not None:
            into.append(listed.group(1))
            continue
        into = None
        if not line.strip() or RETRYING.match(line.strip()):
            continue
        head = BUILD_HEAD.match(line)
        if head and "build" not in announced:
            announced["build"], into = int(head.group(1) or 1), builds
            continue
        head = FETCH_HEAD.match(line)
        if head and "fetch" not in announced:
            announced["fetch"], into = int(head.group(1) or 1), fetches
            sizes = {"download": head.group(2), "unpacked": head.group(3)}
            continue
        raise Unreadable("nix said something beside its two lists — %s" % clip(line, 240))
    for what, listed in (("build", builds), ("fetch", fetches)):
        if announced.get(what, 0) != len(listed):
            raise Unreadable("nix announced %d to %s and listed %d"
                             % (announced.get(what, 0), what, len(listed)))
    if not fetches:
        raise Unreadable("nix would fetch nothing from %s, and from an empty store every "
                         "system fetches — that cache was not asked" % url)
    return builds, fetches, sizes


def not_held(paths, child, log):
    """Which of these paths this store does not hold: `nix-store --check-validity`, which with
    --print-invalid names each one it lacks and ends well."""
    lacking = set()
    for part in chunked(paths):
        rc, out, err = tool(["nix-store", "--check-validity", "--print-invalid"], child, log,
                            paths=part, quiet=True)
        answer = set(out.split())
        if rc != 0 or not answer <= set(part):
            raise Unreadable("nix-store --check-validity exited %d — %s"
                             % (rc, clip(first_error(err, "it named a path it was not asked about"), 240)))
        lacking |= answer
    return lacking


def refused(paths, upstream, child, log):
    """Which of these paths, all held here, a box would refuse from this store: neither signed
    by the one key every box trusts nor named by its own content. That is Nix's own check
    (`nix store verify --sigs-needed 1`), made on this store's records — `--no-contents`
    reads no file — under that key alone: neither a key msa2's nix.conf may gain nor one it
    may come to sign with can make a path pass."""
    paths = sorted(paths)
    if not paths:
        return set()
    rc, _, err = tool(["nix", "store", "verify", "--no-contents", "--sigs-needed", "1",
                       "--option", "trusted-public-keys", upstream["public_key"],
                       "--option", "extra-trusted-public-keys", "",
                       "--option", "secret-key-files", "", "--stdin"],
                      child, log, feed="\n".join(paths) + "\n", quiet=True, fine=(0, 2))
    answer = {m.group(1) for m in (UNTRUSTED.match(line.strip()) for line in err.splitlines()) if m}
    # Its exit is a sum — 1 a path's content is wrong, 2 a path is untrusted, 4 a path could
    # not be checked — so 2 and a list, or 0 and none, and nothing else.
    if rc not in (0, 2) or (rc == 2) != bool(answer) or not answer <= set(paths):
        raise Unreadable("nix store verify exited %d and named %d of %d paths untrusted — %s"
                         % (rc, len(answer), len(paths), clip(first_error(err, "it said nothing"), 200)))
    return answer


def is_fetch(drv, child, log, known):
    """Is this derivation a fetch at an origin — a fixed-output one, whose result is named by
    its content? Told by its `outputHash`: a binding of its own, or, in a derivation with
    structured attributes, a key of its `__json`. `known` holds the answers of this run."""
    if drv in known:
        return known[drv]
    answer = False
    for binding in ("outputHash", "__json"):
        rc, out, err = tool(["nix-store", "--query", "--binding", binding, drv], child, log,
                            quiet=True, fine=(0, 1))
        if rc == 0:
            try:
                answer = binding == "outputHash" or "outputHash" in json.loads(out)
            except ValueError:
                raise Unreadable("the structured attributes of %s were not read" % short_name(drv))
            break
        if NO_BINDING not in err:
            raise Unreadable("nix-store --query --binding exited %d for %s — %s"
                             % (rc, short_name(drv), clip(first_error(err, "it said nothing"), 200)))
    known[drv] = answer
    return answer


def origin_fetches(builds, upstream, child, log, known):
    """Of the derivations a box would build, the fetches at an origin, as {result: derivation},
    and which of those results this store lacks. Asked through the results, because few can be
    one: a fetch's result is either not held here, or held and named by its content — it is
    never held as a build of this store's own, which is what nearly all of the list is."""
    plan = set(builds)
    results = set()
    for part in chunked(plan):
        rc, out, err = tool(["nix-store", "--query", "--outputs"], child, log, paths=part, quiet=True)
        if rc != 0:
            raise Unreadable("nix-store --query --outputs exited %d — %s"
                             % (rc, clip(first_error(err, "it said nothing"), 240)))
        results |= set(out.split())
    lacking = not_held(results, child, log)
    own = refused(results - lacking, upstream, child, log)
    found = {}
    for path in sorted(results - own):
        rc, out, err = tool(["nix-store", "--query", "--valid-derivers", path], child, log, quiet=True)
        makers = sorted(set(out.split()) & plan)
        if rc != 0 or not makers:
            raise Unreadable("no derivation of the plan is known to make %s — %s"
                             % (short_name(path), clip(first_error(err, "nix-store named none"), 200)))
        if is_fetch(makers[0], child, log, known):
            found[path] = makers[0]
    return found, lacking & set(found)


def read_view(scratch, system, upstream, child, log, known):
    """What a box would do from an empty store with this store away, and what of it this store
    holds — the header's steps 1 and 2. Unreadable when any question got no answer."""
    rc, out, err = tool(["nix-store", "--query", "--deriver", system], child, log, quiet=True)
    drv = out.strip()
    if rc != 0 or not drv.endswith(".drv"):
        raise Unreadable("this store does not know the derivation of its system — %s"
                         % clip(first_error(err, drv or "it named none"), 240))
    # The copy says a line per derivation, six thousand for one system: kept out of the log.
    rc, _, err = tool(["nix", "copy", "--derivation", "--no-check-sigs", "--to", scratch, drv],
                      child, log, quiet=True)
    if rc != 0:
        raise Unreadable("its derivations were not copied into the empty store — %s"
                         % clip(first_error(err, "nix copy exited %d" % rc), 240))
    rc, _, err = tool(["nix", "build", "--dry-run", "--store", scratch] + plan_options(upstream)
                      + [drv + "^*"], child, log)
    if rc != 0:
        raise Unreadable("nix could not say what it would build and fetch — %s"
                         % clip(first_error(err, "nix build --dry-run exited %d" % rc), 240))
    builds, fetches, sizes = parse_plan(err, upstream["url"])
    if drv not in builds:
        raise Unreadable("nix would not build the system itself, from an empty store")
    origin, origin_lacking = origin_fetches(builds, upstream, child, log, known)
    cache = set(fetches)
    lacking = not_held(cache, child, log)
    return {"builds": set(builds) - set(origin.values()), "cache": cache, "origin": origin,
            "lacking": lacking | origin_lacking,
            "own": refused(cache - lacking, upstream, child, log), "sizes": sizes}


def planned_builds(text):
    """The derivations a dry run says it would build, or None when it names no such list."""
    builds, into = None, False
    for line in text.splitlines():
        listed = LISTED.match(line)
        if listed and into:
            builds.append(listed.group(1))
            continue
        into = False
        if builds is None and BUILD_HEAD.match(line):
            builds, into = [], True
    return builds


def fetch_lacking(found, child, log):
    """Step 3: fetch what this store lacked — a cache's path from the cache, as msa2 fetches
    anything, under its own settings; a fetch at an origin by realising its derivation.
    Returns {path: why} for each fetch at an origin that was not run.

    msa2 fetches for a view and never builds for one. With its cache away, realising a fetch
    would have Nix build the fetch's own tools from source — a compiler, then what compiles
    the compiler: asked on msa2 on 2026-11-15 with fetching cut off, the Go modules of
    sops-install-secrets came to 930 derivations, from the first seed up. So each fetch at an
    origin is first asked as a dry run, and runs only when the fetch itself is all that would
    be built. The cache's paths come first, so the tools a fetch needs are here by then; a
    fetch that waits on another fetch runs at the next run. Whether a fetch that ran also
    worked is not judged here: what is still lacking is read again after."""
    for part in chunked(found["lacking"] & found["cache"]):
        tool(["nix-store", "--realise", "--keep-going"], child, log, paths=part)
    not_run = {}
    for path in sorted(found["lacking"] & set(found["origin"])):
        drv = found["origin"][path]
        rc, _, err = tool(["nix-store", "--realise", "--dry-run", drv], child, log)
        builds = planned_builds(err)
        if rc != 0 or builds is None:
            not_run[path] = "nix did not say what fetching it would build"
        elif builds != [drv]:
            not_run[path] = ("fetching it would have msa2 build %d derivations beside the fetch"
                             % len(set(builds) - {drv}))
        else:
            tool(["nix-store", "--realise", drv], child, log)
    return not_run


def keep(run_dir, name, paths, child, log, folder="needs"):
    """Step 4: keep these paths, all held here, from the weekly collection with ONE root — a
    store file that lists them and so has them as its references, which the collector
    follows. Nix writes the file while it evaluates, with no build, and refuses a list that
    names a path this store does not hold; the same call makes the link, so the file is never
    without a root. Read back from the root itself: its references are the list. The link is
    `folder`/`name`: needs/<box> for a box's view, inputs/<repo> for what a repo's flake is
    evaluated from (WHAT A FLAKE IS EVALUATED FROM, below)."""
    listing = os.path.join(run_dir, folder, name + ".list")
    link = os.path.join(run_dir, folder, name)
    with open(listing, "w") as f:
        json.dump(sorted(paths), f)
    try:
        rc, _, err = tool(["nix", "build", "--impure", "--out-link", link, "--expr",
                           KEEP_EXPR % ("press-%s-%s" % (folder, name), listing)], child, log)
        if rc != 0 or not os.path.islink(link):
            raise Unkept(clip(first_error(err, "nix build exited %d and left no link" % rc), 300))
        rc, out, err = tool(["nix-store", "--query", "--references", link], child, log, quiet=True)
        if rc != 0 or set(out.split()) != set(paths):
            raise Unkept("the link's file has %d references where the list has %d paths — %s"
                         % (len(set(out.split())), len(paths),
                            clip(first_error(err, "nix-store ended well"), 200)))
    finally:
        os.unlink(listing)
    return "%s/%s" % (folder, name)


# WHAT A FLAKE IS EVALUATED FROM ([[press-keeps-flake-inputs]], ADR-0102's amendment of
# 2026-11-29). A box evaluates its flake before it builds anything, and for that it needs the
# flake's inputs — the nixpkgs trees, sops-nix, disko, estate-lib — which a box's view never
# lists: the view starts where Nix plans the build, after the evaluation. Each input is a source
# named by its own content (`fixed:r:sha256` in msa2's store, read 2026-11-29), so a box can take
# it from this store with no key. The store held them only until the weekly collection after the
# build of its own that fetched them, and every box collects at the same hour as msa2 does
# (estate-gc, Monday night): a box that evaluated after it fetched them from the internet again.
# So the run keeps them, as it keeps the lists: for every repo with a box that evaluates its
# flake from this store, every input its lock holds at the `main` that was read — what the boxes
# evaluate today — and at the run's own commit — what they evaluate once the update lands —
# fetched where this store lacked one and kept by one root, inputs/<repo>. The flake's own
# source is not kept: a box reads that from its own checkout. A repo whose boxes are all the
# store itself or take their system ready-built (probepi) has none kept: no box of it evaluates
# anything here. Inputs that could not be kept make the run `not prepared`, by name, as a view
# that is not whole does (Daniel, 2026-11-29: "D3 as recommended").

def input_paths(tree):
    """Every input's store path in what `nix flake archive --json` says — the inputs' own
    inputs among them, however deep — and never the flake's own: a box reads that from its own
    checkout. Raises ValueError for anything that is no such tree."""
    inputs = tree.get("inputs") if isinstance(tree, dict) else None
    if not isinstance(inputs, dict):
        raise ValueError("no inputs in %s" % clip(repr(tree), 120))
    found = set()
    for name, node in sorted(inputs.items()):
        path = node.get("path") if isinstance(node, dict) else None
        if not (isinstance(path, str) and STORE_PATH_RE.match(path)):
            raise ValueError("the input %s has no store path: %s" % (name, clip(repr(node), 120)))
        found.add(path)
        found |= input_paths(node)
    return found


def flake_inputs(mirror, rev, child, log):
    """What a repo's flake at one commit is evaluated from: every input its lock holds, out of
    the mirror, fetched into this store where it lacked one, as their store paths. Raises
    Unkept by name."""
    ref = "git+file://%s?rev=%s" % (urllib.parse.quote(mirror), rev)
    # --no-update-lock-file, as each box's build: an input the commit's lock does not hold is
    # a failure by name, never a revision msa2 picks for itself.
    rc, out, err = tool(["nix", "flake", "archive", "--json", "--no-update-lock-file", ref],
                        child, log, quiet=True)
    if rc != 0:
        raise Unkept("nix flake archive at %s: %s" % (
            rev[:12], clip(first_error(err, "it exited %d and named no error" % rc), 240)))
    try:
        return input_paths(json.loads(out))
    except ValueError as e:
        raise Unkept("nix flake archive at %s said what is no tree of inputs: %s"
                     % (rev[:12], clip(e, 200)))


def keep_inputs(run_dir, name, entry, mirror, child):
    """One repo's inputs, at the `main` that was read and at the run's own commit, fetched and
    kept; `entry` is the repo's entry in the record, whose `kept_inputs` this fills."""
    kept = entry["kept_inputs"]
    began = time.monotonic()
    at = [rev for rev in dict.fromkeys((entry["base"], entry["commit"])) if rev]
    if mirror is None or not at:
        kept.update(state="skipped", reason="its repo was not read")
        return
    with open(os.path.join(run_dir, "logs", "inputs.log"), "ab") as log:
        try:
            paths = set()
            for rev in at:
                paths |= flake_inputs(mirror, rev, child, log)
            kept.update(at=at, kept=keep(run_dir, name, paths, child, log, folder="inputs"),
                        paths=len(paths), state="kept")
        except Unkept as e:
            kept.update(at=at, state="unkept", reason=clip(e))
    kept["seconds"] = int(time.monotonic() - began)


def new_kept_inputs(name, roster):
    """A repo's `kept_inputs` as a run starts: `pending` where a box of it evaluates its flake
    from this store, and why none are kept where none does."""
    boxes = [box for box in roster["boxes"] if box["repo"] == name]
    kept = {"state": "pending", "reason": None, "kept": None, "paths": None, "at": None,
            "seconds": None}
    if not any(not (box["own_store"] or box["prebuilt"]) for box in boxes):
        why = ", ".join("%s %s" % (box["name"], "is the store" if box["own_store"]
                                   else "takes its system ready-built") for box in boxes)
        kept.update(state="none", reason="no box of %s evaluates its flake from this store: %s"
                    % (name, why or "it has no box"))
    return kept


def view_box(scratch, run_dir, name, system, view, upstream, child, known):
    """One box's view, read, fetched and kept; `view` is its entry in the record."""
    began = time.monotonic()
    with open(os.path.join(run_dir, view["log"]), "ab") as log:
        try:
            found = read_view(scratch, system, upstream, child, log, known)
            wanted = found["cache"] | set(found["origin"])
            missing = found["lacking"] | found["own"]
            view.update(would_build=len(found["builds"]), would_fetch=len(wanted),
                        from_msa2=len(wanted - missing), from_internet=len(missing),
                        nix_said=found["sizes"])
            not_run = fetch_lacking(found, child, log)
            lacking = not_held(wanted, child, log)
            own = refused(found["cache"] - lacking, upstream, child, log)
            left = ([{"path": path, "why": not_run.get(path, "msa2 could not fetch it")}
                     for path in sorted(lacking)]
                    + [{"path": path, "why": "msa2 holds its own build of it, which a box refuses"}
                       for path in sorted(own)])
            view.update(fetched_now=len(found["lacking"] - lacking), left=len(left),
                        left_named=left[:LEFT_NAMED])
            held = wanted - lacking - own
            view["kept"] = keep(run_dir, name, held, child, log)
            view["kept_paths"] = len(held)
            if lacking:
                view.update(state="short", reason="msa2 could not fetch %d of what it would take: %s"
                            % (len(lacking), named(lacking)))
            else:
                view["state"] = "read"
        except Unreadable as e:
            view.update(state="unread", reason=clip(e))
        except Unkept as e:
            view.update(state="unkept", reason=clip(e))
    view["seconds"] = int(time.monotonic() - began)


def remove_tree(path):
    """Delete a scratch store. Its folders are read-only, as a store's are: root deletes
    through that, and the suite's user does not."""
    if not os.path.lexists(path):
        return
    for root, dirs, _files in os.walk(path):
        for name in dirs:
            entry = os.path.join(root, name)
            if not os.path.islink(entry):
                os.chmod(entry, 0o700)
    shutil.rmtree(path)


def read_views(roster, state, run_dir, rec, child, moved, mirrors):
    """After the builds: every box that takes from this store gets its view, in the roster's
    order, the record written after each and the walk's `views` station counting them
    (`moved` writes both); then every repo with such a box gets what its flake is evaluated
    from kept, in the same station, which still counts the boxes (WHAT A FLAKE IS EVALUATED
    FROM). One scratch store serves the views — it holds derivations and never a built path,
    so every box still starts from nothing — and it is deleted before the first view and after
    the last: a run that died left one behind."""
    scratch = os.path.join(state, "view-store")
    remove_tree(scratch)
    known = {}
    taking = [box["name"] for box in roster["boxes"] if not (box["own_store"] or box["prebuilt"])]
    if not taking:
        moved(walk.skip(rec["walk"], "views"))  # every box is the store: there is no view to read
        return
    moved(walk.begin(rec["walk"], "views", time.time(), doing="reading", n=len(taking)))
    try:
        for box in roster["boxes"]:
            name = box["name"]
            entry = rec["boxes"][name]
            view = entry["view"]
            if box["own_store"] or box["prebuilt"]:
                continue
            if entry["state"] != "built":
                view.update(state="skipped", reason="its system was not built")
                moved(walk.count(rec["walk"], "views", taking.index(name) + 1))
                continue
            view["state"] = "reading"
            moved(walk.count(rec["walk"], "views", taking.index(name), doing="reading %s's" % name))
            say("%s: reading what it would build and fetch itself" % name)
            view_box(scratch, run_dir, name, entry["system"], view, roster["upstream"], child, known)
            if view["state"] in ("read", "short"):
                say("%s: would build %d and fetch %d — %d from msa2, %d from the internet; "
                    "fetched %d now, %d left; %d kept by %s (%d s)"
                    % (name, view["would_build"], view["would_fetch"], view["from_msa2"],
                       view["from_internet"], view["fetched_now"], view["left"],
                       view["kept_paths"], view["kept"], view["seconds"]))
            if view["state"] != "read":
                say("%s: its view is %s — %s" % (name, view["state"], view["reason"]))
            moved(walk.count(rec["walk"], "views", taking.index(name) + 1))
        keeping = [name for name, entry in rec["repos"].items()
                   if entry["kept_inputs"]["state"] == "pending"]
        for name in keeping:
            moved(walk.count(rec["walk"], "views", len(taking), doing="keeping %s's inputs" % name))
            say("%s: keeping what its flake is evaluated from" % name)
            kept = rec["repos"][name]["kept_inputs"]
            keep_inputs(run_dir, name, rec["repos"][name], mirrors.get(name), child)
            if kept["state"] == "kept":
                say("%s: %d inputs at %s kept by %s (%d s)"
                    % (name, kept["paths"], " and ".join(rev[:12] for rev in kept["at"]),
                       kept["kept"], kept["seconds"]))
            else:
                say("%s: its inputs are %s — %s" % (name, kept["state"], kept["reason"]))
            moved(walk.count(rec["walk"], "views", len(taking)))
        states = [rec["boxes"][name]["view"]["state"] for name in taking]
        broken = [state_ for state_ in states if state_ in ("short", "unkept", "unread")]
        unkept = [name for name in keeping
                  if rec["repos"][name]["kept_inputs"]["state"] == "unkept"]
        if broken or unkept:
            moved(walk.fail(rec["walk"], "views", time.time(), "; ".join(
                (["%d of %d not whole" % (len(broken), len(taking))] if broken else [])
                + (["the inputs of %s not kept" % ", ".join(unkept)] if unkept else []))))
        else:
            moved(walk.end(rec["walk"], "views", time.time(),
                           did="%d of %d" % (states.count("read"), len(taking))))
    finally:
        # A stop or a crash leaves a tool running: it ends before its store is deleted.
        end_child(child)
        try:
            remove_tree(scratch)
        except OSError as e:
            say("the scratch store %s was not deleted (%s) — the next run deletes it first"
                % (scratch, clip(e, 160)))


# ---------------------------------------------------------------- what is kept

def prune(state, keep_days, current, when, runs="runs", refs="refs/prepared/", product="prepared"):
    """Runs older than keep_days go, with their roots (the out-links, and the links that keep
    what each box would fetch) and the refs that kept their commits. Two stay whatever their age: the run that just ended, and the newest one
    that is prepared — so msa2's store never loses the last set that built to the weekly
    collection. A later part takes what is kept: it has no rule of its own for an update's
    age (feed.py, PART 2'S CHECK). The same rule keeps a later part's runs, handed where they
    are: `runs`, the folder; `refs`, where its commits are kept in the bare copies — None for
    a part that keeps none there (live.py, part 3's); `product`, the word its runs end well
    with (stage.py, for part 2)."""
    runs_dir = os.path.join(state, runs)
    outcomes = {}
    for run_id in sorted(os.listdir(runs_dir)):
        if not ID_RE.match(run_id):
            say("%s under %s is no run of this program's — left as it is" % (run_id, runs_dir))
            continue
        outcomes[run_id] = read_outcome(os.path.join(runs_dir, run_id))
    prepared = [run_id for run_id, outcome in outcomes.items() if outcome == product]
    newest_prepared = max(prepared) if prepared else None
    cutoff = when - datetime.timedelta(days=keep_days)
    for run_id in sorted(outcomes):
        started = datetime.datetime.strptime(run_id, ID_FMT).replace(tzinfo=UTC)
        if run_id in (current, newest_prepared) or started >= cutoff:
            continue
        shutil.rmtree(os.path.join(runs_dir, run_id))
        say("run %s deleted — older than %d days" % (run_id, keep_days))
    if refs is None:
        return
    # A ref whose run is gone keeps nothing anybody will take: every mirror is swept, so one
    # left behind by a delete that died midway goes at the next run.
    repos_dir = os.path.join(state, "repos")
    for entry in sorted(os.listdir(repos_dir)):
        mirror = os.path.join(repos_dir, entry)
        if not os.path.exists(os.path.join(mirror, "HEAD")):
            continue
        rc, out, err = run_git(["for-each-ref", "--format=%(refname)", refs], mirror=mirror)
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
    """Read every repo, build every box, read every box's view, and write the record after
    every step. A repo that cannot be read, a box that will not build and a view that is not
    whole are each named, and the rest go on."""
    def moved(acts):
        told(state, run_dir, rec, acts)

    mirrors = {}
    repos = len(roster["repos"])
    moved(walk.begin(rec["walk"], "repos", time.time(), doing="reading", n=repos))
    for read, (name, repo) in enumerate(roster["repos"].items(), 1):
        entry = rec["repos"][name]
        say("%s: reading %s of %s" % (name, repo["branch"], repo["url"]))
        try:
            mirror, tip = read_repo(state, name, repo, roster["fetch_retries"],
                                    roster["fetch_wait_s"])
        except Unread as e:
            entry.update(read="unread", reason=clip(e))
            say("%s: unread — %s" % (name, entry["reason"]))
            moved(walk.count(rec["walk"], "repos", read))
            continue
        # The ref is what keeps the commit in the mirror while the run is kept, and what lets
        # nix fetch it by its hash once it is no longer the branch's tip.
        rc, _, err = run_git(["update-ref", "refs/prepared/%s" % run_id, tip], mirror=mirror)
        if rc != 0:
            raise RuntimeError("%s: the run's ref was not written: %s" % (name, clip(err, 200)))
        # `commit` stays empty until the run has made its own, on top of this tip.
        entry.update(read="ok", base=tip)
        try:
            entry["inputs"] = lock_inputs(mirror, tip)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            entry["inputs_unread"] = clip("%s: %s" % (type(e).__name__, e), 200)
            say("%s: its lock's inputs are unread — %s" % (name, entry["inputs_unread"]))
        mirrors[name] = mirror
        say("%s: %s at %s" % (name, repo["branch"], tip))
        moved(walk.count(rec["walk"], "repos", read))
    unread = [name for name, entry in rec["repos"].items() if entry["read"] != "ok"]
    if unread:
        moved(walk.fail(rec["walk"], "repos", time.time(),
                        "%d of %d unread: %s" % (len(unread), repos, ", ".join(unread))))
    else:
        moved(walk.end(rec["walk"], "repos", time.time(), did="%d of %d" % (repos, repos)))

    made = decide(roster, state, run_id, run_dir, rec, mirrors, child, moved)

    for box in roster["boxes"]:
        name = box["name"]
        entry = rec["boxes"][name]
        station = "build-" + name
        if box["repo"] not in made:
            entry.update(state="skipped", reason=(
                "its repo, %s, was not read" % box["repo"] if box["repo"] not in mirrors
                else "its repo, %s, has no commit of this run's: %s"
                % (box["repo"], why_no_commit(rec, box["repo"]))))
            say("%s: skipped — %s" % (name, entry["reason"]))
            moved(walk.skip(rec["walk"], station))
            continue
        commit = rec["repos"][box["repo"]]["commit"]
        entry["state"] = "building"
        moved(walk.begin(rec["walk"], station, time.time(), doing="building"))
        say("%s: building %s at %s" % (name, box["attr"], commit))
        began = time.monotonic()
        system, reason = build_box(run_dir, box, mirrors[box["repo"]], commit, roster["cores"],
                                   child)
        entry["seconds"] = int(time.monotonic() - began)
        if system:
            entry.update(state="built", system=system)
            say("%s: built %s in %d s" % (name, system, entry["seconds"]))
            moved(walk.end(rec["walk"], station, time.time()))
        else:
            entry.update(state="failed", reason=clip(reason))
            say("%s: will not build — %s" % (name, entry["reason"]))
            moved(walk.fail(rec["walk"], station, time.time(), "will not build"))

    read_views(roster, state, run_dir, rec, child, moved, mirrors)

    why = ["%s: unread — %s" % (name, entry["reason"])
           for name, entry in rec["repos"].items() if entry["read"] != "ok"]
    why += ["%s: unread — %s" % (named_of(group), group["reason"])
            for group in rec["decided"] or () if group["state"] == "unread"]
    why += ["%s: its lock was %s — %s" % (name, "not read" if entry["lock"] == "unread"
                                         else "not written", entry["lock_reason"])
            for name, entry in rec["repos"].items() if entry["lock"] in ("unread", "unwritten")]
    if rec["pins"]["state"] == "undecided":
        why.append("the pins were not decided — %s" % rec["pins"]["reason"])
    why += ["%s: its commit was not made — %s" % (name, entry["commit_reason"])
            for name, entry in rec["repos"].items() if entry["commit_reason"]]
    why += ["%s: will not build — %s" % (name, entry["reason"])
            for name, entry in rec["boxes"].items() if entry["state"] == "failed"]
    why += ["%s: its view is %s — %s" % (name, entry["view"]["state"], entry["view"]["reason"])
            for name, entry in rec["boxes"].items()
            if entry["view"]["state"] in ("short", "unkept", "unread")]
    why += ["%s: its flake's inputs are unkept — %s" % (name, entry["kept_inputs"]["reason"])
            for name, entry in rec["repos"].items() if entry["kept_inputs"]["state"] == "unkept"]
    return why


def new_view(box):
    """A box's view as a run starts: every field a reader may ask for, none of them guessed."""
    view = {"state": "pending", "reason": None, "seconds": None,
            "log": "logs/%s.view.log" % box["name"],
            "would_build": None, "would_fetch": None, "from_msa2": None, "from_internet": None,
            "nix_said": None, "fetched_now": None, "left": None, "left_named": [],
            "kept": None, "kept_paths": None}
    if box["own_store"]:
        view.update(state="own store", log=None,
                    reason="this box is the store: it takes nothing from itself, and what its "
                           "system needed it fetched when it built that system, here")
    elif box["prebuilt"]:
        view.update(state="ready-built", log=None,
                    reason="this box builds nothing: it takes the system this run built for it "
                           "here whole, which harmonia serves it under msa2's key (ADR-0078)")
    return view


def run(roster, state, lock_fd):
    runs_dir = os.path.join(state, "runs")
    # A run is named by the second it started in. One that ended inside that second — refused
    # its turn, stopped at once — has the name, and a start that follows it at once waits for
    # the next second instead of writing into that run's folder.
    while True:
        started = now()
        run_id = started.strftime(ID_FMT)
        run_dir = os.path.join(runs_dir, run_id)
        if not os.path.lexists(run_dir):
            break
        time.sleep(0.1)
    os.ftruncate(lock_fd, 0)
    os.pwrite(lock_fd, ("run %s, pid %d\n" % (run_id, os.getpid())).encode(), 0)
    sweep_dead(runs_dir)
    os.makedirs(os.path.join(run_dir, "systems"))
    os.makedirs(os.path.join(run_dir, "needs"))
    os.makedirs(os.path.join(run_dir, "inputs"))
    os.makedirs(os.path.join(run_dir, "logs"))
    rec = {
        "schema": SCHEMA, "id": run_id, "started": iso(started), "ended": None,
        "outcome": "running", "why": [],
        # msa2's build lock: how long this run waited for it and for whom, once it is asked.
        "build_lock": None,
        # What a hand held back when this run started, as the roster said it.
        "holds": dict(roster["holds"]),
        # What the run decided: one entry per input per branch asked for, across the repos —
        # and how many of them move something. Empty until the repos are read.
        "decided": None, "moves": None, "counts": None,
        # What the pins' program found, once it has walked: every subject by name.
        "pins": {"state": "pending", "reason": None, "seconds": None, "log": "logs/pins.log",
                 "subjects": None, "moved": None, "held": None, "current": None,
                 "kernels": None, "downloads": None, "asked": None,
                 "images": None, "memory": None},
        "repos": {name: {"url": repo["url"], "branch": repo["branch"], "read": "pending",
                         "reason": None, "base": None, "commit": None, "inputs": None,
                         "lock": "pending", "lock_reason": None, "moved": None,
                         "pins": None, "changed": None, "commit_reason": None,
                         # What its flake is evaluated from, kept once the views are read
                         # (WHAT A FLAKE IS EVALUATED FROM).
                         "kept_inputs": new_kept_inputs(name, roster)}
                  for name, repo in roster["repos"].items()},
        "boxes": {box["name"]: {"repo": box["repo"], "attr": box["attr"], "state": "pending",
                                "system": None, "seconds": None, "reason": None,
                                "log": "logs/%s.log" % box["name"], "view": new_view(box)}
                  for box in roster["boxes"]},
        # The stations this run walks, each with its usual length where the kept runs give one.
        "walk": walk.usual(walk.stations(1, roster["boxes"]), earlier_walks(runs_dir)),
    }
    child = {"proc": None}
    code = 0
    try:
        write_record(run_dir, rec)
        # After the sweep above, so a run that died is in the status as that from here on, and
        # with this process's own name, which is how a reader tells this run from a dead one.
        write_status(state, process_of(os.getpid()))
        tell_feed(state, "running")
        say("run %s: started, kept in %s" % (run_id, run_dir))
        # The descriptor that holds msa2's build lock is never closed here: the lock is this
        # process's, and goes when the process does — a few moments after the last build.
        _held, no_turn = take_turn(roster, run_id, rec,
                                   lambda acts: told(state, run_dir, rec, acts))
        if no_turn:
            rec["why"] = [no_turn]
        else:
            rec["why"] = prepare(roster, state, run_id, run_dir, rec, child)
        rec["outcome"] = "not prepared" if rec["why"] else "prepared"
    except Stopped as e:
        end_child(child)
        rec["outcome"], rec["why"], code = "stopped", ["stopped by %s" % e], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "stopped")
    except Exception as e:  # noqa: BLE001 — whatever it was, the record says the run ended on it
        end_child(child)
        traceback.print_exc()
        rec["outcome"], rec["why"], code = "crashed", [clip("%s: %s" % (type(e).__name__, e))], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "crashed")
    rec["ended"] = iso(now())
    write_record(run_dir, rec)
    say("run %s: %s%s" % (run_id, rec["outcome"],
                          " — " + "; ".join(rec["why"]) if rec["why"] else ""))
    # Before the old runs go: none of the three the status names is among them — the run that
    # just ended and the newest prepared one stay whatever their age. A stop that comes while
    # these are written comes after the record: it is said here like any fault.
    try:
        write_status(state)
    except (Exception, Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
        traceback.print_exc()
        say("the status was not written, and still names this run as running: %s"
            % clip("%s: %s" % (type(e).__name__, e)))
        return 1
    if code == 0:
        try:
            prune(state, roster["keep_days"], run_id, started)
        except (Exception, Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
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
    # The lock is the press's, and the kernel's (feed.py): it goes when this process does,
    # however it ends, and no child inherits it — so a run that died never holds the next one
    # off. The refusal is in the words the wall's menu shows before a tap: one check, two readers.
    lock_fd, holder = feed.claim(state)
    if lock_fd is None:
        say("refused: %s (%s) — this start did nothing"
            % (feed.running_words(feed.part_of(holder)), holder or "it has not said which"))
        return 0
    try:
        return run(roster, state, lock_fd)
    finally:
        # Last, and however the run ended: from here on the first row of the wall's menu says
        # again that part 1 would start. A run that was killed never gets here; its unit's
        # ExecStopPost starts the reporter, which writes the entry in its place.
        tell_feed(state, "ended")


# ---------------------------------------------------------------- a stop

# A STOP REACHES THE RUN WHEREVER IT LANDS. The handler raises Stopped in whatever the run is
# doing, which cuts a sleep or a child's wait short at once. But Python drops an exception
# raised while it runs a finalizer — Popen's `__del__`, after every git and nix call, is
# where one was lost on 2026-11-21 ([[press-stop-lost-in-finalizer]]) — and reports it to
# `sys.unraisablehook` instead. There the stop is said again AGAIN_S later, by SIGALRM,
# outside the finalizer. Nothing else in the press sets that alarm. Both parts hear stops
# this way (`listen_for_stops`).
AGAIN_S = 0.1
# The stop as the run was told it: the signal's name, which a stop said again carries too.
_STOP = {"by": None}


def _stop(signum, frame):
    """SIGTERM or SIGINT: the run is told to stop. SIGALRM: a stop that was dropped is said
    again — with none to say, an alarm is nothing. Inside the hook (`frame` is the code the
    signal interrupted) a raise would be dropped once more, with the very report the hook
    writes: there the stop is put off by another AGAIN_S, whatever the signal."""
    if signum != signal.SIGALRM:
        _STOP["by"] = signal.Signals(signum).name
    elif _STOP["by"] is None:
        return
    while frame is not None:
        if frame.f_code is _dropped.__code__:
            signal.setitimer(signal.ITIMER_REAL, AGAIN_S)
            return
        frame = frame.f_back
    raise Stopped(_STOP["by"])


def _dropped(unraisable):
    """Python's report of an exception it could not raise (`sys.unraisablehook`): printed as
    Python prints it. A stop among them is said again — the alarm set first, so that nothing
    this hook prints after it can lose it."""
    if isinstance(unraisable.exc_value, Stopped):
        signal.setitimer(signal.ITIMER_REAL, AGAIN_S)
        say("the stop (%s) landed in a finalizer, where Python drops it — it is said again in "
            "%s s" % (_STOP["by"], AGAIN_S))
    sys.__unraisablehook__(unraisable)


def listen_for_stops():
    """SIGTERM and SIGINT end a run of either part as `stopped`, wherever they land: the
    handler, the alarm that says a dropped stop again, and Python's hook that sets it."""
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(signum, _stop)
    sys.unraisablehook = _dropped


if __name__ == "__main__":
    listen_for_stops()
    sys.exit(main(sys.argv[1:]))
