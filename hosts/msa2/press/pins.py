#!/usr/bin/env python3
"""press-pins — the pins an update moves, decided by the press's rules as they are
(ADR-0102, decision 11, and its amendments of 2026-11-16 on the pins and of 2026-11-17 on
what a run remembers).

    press-pins --rules FILE --plan FILE --out FILE

A PIN is a version that is typed into a file of a repo and not held by its flake.lock: an
image recipe's tag, digest and hash; an image line in a CI file, the runner's config or a
Kestra flow; a build's upstream source at a commit; GitLab's own version, which moves along
its upgrade path; the NetBird sidecar, which follows the host's agent; nixci's runner binary.
What moves each of them, how far, and that a subject which cannot be read is HELD by name
while the rest go on, are the press's rules (press/rules.py, `prefetch_pins` and
`nixci_runner_write`; update-guide.md says them in words), which the old press ran until its
file went and which moved out of it unchanged (2026-11-28). This program restates none of
them. It loads that file as it is, stands in for what the file assumes of its surroundings,
runs its rules over the trees it is handed, and says what they found:

    --rules FILE   the press's rules, press/rules.py
    --plan FILE    what to walk (THE PLAN, below): part 1 writes one for every run
                   (prepare.py), and a hand writes one for a drill
    --out FILE     what was found (THE RESULT, below), renamed into place

It runs as a program of its own, never inside part 1's process: the rules are thousands of
lines written for another program, with a state of their own, and whatever they do — raise,
exit, hang on a download — ends here, where part 1 reads an exit code and a file.

WHAT IT STANDS IN FOR — and it touches nothing else of the rules' file:
    WORK_DIR           the rules walk one checkout, named by a global of their module:
                       here the plan's tree of the repo the rules call their own
                       (`GITLAB_RUNNER_RECIPE["repo"]`)
    write_state        a rule's line as it goes, which the old press wrote into its record
                       and the rules print as their own: here one line of this program's on
                       stdout
    ntfy               a page. The old press paged when its stall rule stopped a download;
                       here that is a line on stdout and the subject's hold, by name, in
                       the result — a hold pages nobody (Daniel, 2026-11-16)
    red                the old press's exit with a page. No rule calls it; here it raises,
                       so a path that did would end this program by name and not quietly
    read_kernel_moves  it read `git show HEAD:flake.lock`, which a tree that is no checkout
                       does not have: here the lock before the move is a file the plan
                       names, and the rest of that function is done as it did it
    prefetch_image     the rules learn an image's hash by downloading the image: here the
                       newest prepared update is asked first, and the rules' own function
                       downloads what that cannot answer (A RUN FETCHES AN IMAGE ONCE)
    resolve_gitlab     the rules' picker for GitLab and its runners — ONLY while a hand holds
                       GitLab (`holds` in the plan; A HAND HOLDS GITLAB, below). With no hold
                       the rules' own picker runs, untouched
    SIBLING_DIRS       the other repos' trees the rules read or write beside WORK_DIR: here the
                       plan's trees of every repo but their own. They read the forge's GitLab
                       version in forgebee's and write the forge's move there (THE FORGE'S
                       GITLAB, below)
    the forge's token  the rules ask the forge's API once a walk for nixci's runner's running
                       version, the floor GitLab's hop is held to (`nixci_runner_version`): here
                       the token in the file PRESS_RUNNER_TOKEN_FILE names, read-only (read_api),
                       which msa2's system hands the wrapper. A token that cannot be had, or
                       that the forge refuses, holds GitLab by name — the file and why — never
                       by the forge's bare 401
Everything else runs as it ran under the old press: the registries and GitHub are asked
without a login, every download runs under manamesh-follow, GitLab's signature on a runner
release is checked by gpgv against the keyring RUNNER_KEYRING names, and the host agent's
version is evaluated in the tree.

A RUN FETCHES AN IMAGE ONCE — `known` in the plan (Daniel, 2026-11-16: a run remembers what
the newest prepared update already fetched). An image that moved and is not on `main` yet
moves again at every walk, and the rules would download it every time. The newest prepared
update has it already: its commit holds the recipe with the hash, and msa2's store the
archive. So before the rules walk, every recipe in the trees `known` names is read with the
rules' own parser — the image, its digest, its arch, its final name and its final tag, and
the hash that commit holds for them: the five things an image's hash is made of (the rules'
`prefetch_image` says why), with `os` the `linux` the rules always fetch. When the rules ask
for the hash of exactly those five, the answer is that hash and nothing is downloaded — IF
the store still holds the archive:
    its path  is named by nixpkgs' own `pullImage` (image-paths.nix, beside this file),
              evaluated at most once per walk, on the first such question, over every
              remembered recipe, with the nixpkgs the walk's own tree locks — the one the
              update is built from. Read-only: nothing is written into the store for it.
              (Daniel, 2026-11-17: the evaluation over a restated name.)
    the store is asked with `nix-store --check-validity`, which asks nobody but msa2.
Whatever is not a plain yes is the rules' own download, under the stall rule as ever: an
image nothing is remembered of, a path that could not be named, a store that does not hold
the archive or could not be asked. So the worst a fault here can do is what every walk did
before it: fetch. The result says of every image the rules asked for which of the two it
was (`images`), and what the memory was made of (`memory`). A source pin is fetched as
before: its rule needs the tree it downloads, not a hash alone.

ONE RULE IS THIS PROGRAM'S OWN — `same` in the plan: a recipe that is ONE pin in two repos.
wallbee's Gatus pod runs the NetBird sidecar manamesh's pods run, as a recipe of its own in
wallbee's repo, which nothing moved (Daniel, 2026-11-16: one sidecar pin estate-wide). After
the rules have walked, each such recipe is given the three pin lines of the recipe it
follows — as that file then stands, moved or not — when the two name one image under one
final name. It is never moved backwards: a follower that holds a newer version than what it
follows is held by name. Nothing is downloaded for it: the hash of a recipe is made of the
image, its digest and its final name and tag, and those are then the same.

A HAND HOLDS GITLAB — `holds.gitlab` in the plan (ADR-0102, decisions 10 and 11; Daniel,
2026-11-21: GitLab whole, as the rules hold it when they cannot read it). The rules pick
GitLab's version and, as a pair, the runners' — msa2's runner image moves with msa2's GitLab,
nixci's runner follows the minor GitLab stands on. A recipe and an image line can be held by
a line of their own; the picker has no such line, so the hold is said to this program and
kept here: the rules' `resolve_gitlab` is not called, nothing is asked of GitLab's upgrade
path, a registry or a runner for it, and the rules are left the two words their own hold
leaves — GitLab `held`, and no version for nixci's runner to pair with, which the rules' own
`nixci_runner_write` then holds by name. So the subjects `gitlab` and `runner` are `held`
with the hand's reason, in a dry walk too, and every other subject is decided as on any day.

THE FORGE'S GITLAB (since 2026-11-29, [[press-reads-forge-pin]]). The rules decide GitLab once
for both instances: msa2's in their own repo, the forge's in forgebee's, where the forge runs.
They read the forge's version in forgebee's tree and, when the forge moves, write its recipe
there — the very image msa2's is, x86_64 both. A walk with no tree of forgebee leaves the forge's
version unread, which holds GitLab whole by name, as any input the rules cannot read does.
GitLab stays ONE subject, in the rules' own repo, counted once whichever instance moves; each
repo's commit says its own instance's move — manamesh's msa2's, forgebee's the forge's — and the
forge's file is among forgebee's `paths`, or part 1 would refuse forgebee's commit as a change
no rule accounts for.

THE PLAN (`press-pins-plan/v3`):
    trees   {repo: {"tree": DIR, "lock_before": FILE or null}} — every repo this walk has a
            tree of: DIR holds the repo's files as the update will have them, its moved
            flake.lock among them; FILE is that repo's flake.lock before the move (the
            kernels are read from the two). A repo the rules name and the plan does not
            hold leaves its subjects held by name.
    same    [{"repo", "path", "as": {"repo", "path"}}] — the rule above, as the press's
            roster declares it
    dry     true decides and writes nothing, downloads nothing, and says what would move
    known   null, or what the newest prepared update holds (above): {"run": its run,
            "trees": {repo: DIR}, each repo's files as that run's commit has them, and
            "lacking": {repo: why}, the repos whose commit could not be laid out — said
            again in the result, never passed over}
    holds   {"gitlab": null or the reason} — what a hand holds back of the pins (A HAND
            HOLDS GITLAB, above), as the press's roster says it

THE RESULT (`press-pins/v2`), when `state` is `walked`:
    subjects  every subject once: `key`, `kind` (gitlab, runner, sidecar, recipe, image,
              source, same), `repo`, `name`, `outcome` — moved, current, held, or dry —
              `from` and `to`, the `reason` of a hold, `notes` (what the rules warn of
              beside it), `files` (where it lives), `follows` (for a `same`: the subject
              whose pin it takes, so that the two count as one move), `line` (a moved
              subject's line for a commit's message: what moved, from where to where, and
              nothing that could differ between two runs that move the same), and `detail`,
              the rules' own row as they wrote it
    repos     per tree: `paths`, the files the walk changed; `suffix` and `suffix_compact`,
              what the rules add to a commit's subject for what moved there (the compact
              one counts its lists); `lines`, the moved subjects' lines
    kernels   what the lock's move does to the two kernel lines, as the rules read it —
              null when nixpkgs did not move, `unread` with the reason when it could not
              be read (which stops nothing)
    moved, held, current
              how many subjects, a follower counted with what it follows when both move
    downloads what manamesh-follow said of each download
    images    every image the rules asked the hash of, in their order: `image`, `digest`,
              `arch`, `name` and `tag` (the five), its `hash`, and `how` it was had —
              `known`, from the update prepared in `run`, nothing downloaded; `fetched`,
              downloaded, with `why` when the memory held it and it was fetched all the
              same; `failed`, with `why`: the download did not end well, and the rules
              hold that subject
    memory    what was remembered: the `run`, how many `recipes` it gave, `unread` — what
              of it could not be read, by name — and `paths`: `named`, `not asked` (no
              question needed them) or `unnamed`, with the `reason`
    asked     how many requests went to each host — GitHub answers sixty an hour without
              a login, to the whole house
A `state` of `crashed` carries `why`: the rules, or this program, met something neither has
a name for. What the trees then hold is not to be used.

Exit 0: walked — whatever was held. Exit 1: crashed, and the result says why. Exit 2: an
argument, a plan or a rules file this program does not understand, or a tool the walk
calls that is not on PATH (WALK_TOOLS and OWN_TOOLS, below); nothing was touched.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request

SCHEMA = "press-pins/v2"
PLAN_SCHEMA = "press-pins-plan/v3"
TAG = "[press-pins]"
USAGE = "usage: press-pins --rules FILE --plan FILE --out FILE"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# A path inside a tree, as the plan may name one: plain words between slashes, never one
# that climbs out.
PART_RE = re.compile(r"^[A-Za-z0-9._+-]+$")
PLAN_KEYS = {"schema", "trees", "same", "dry", "known", "holds"}
# What a hand can hold back of the pins: GitLab, whole. Null, or the reason — one line.
HOLDS_KEYS = {"gitlab"}
REASON_RE = re.compile(r"^[^\x00-\x1f\x7f]+$")
REASON_MAX = 200
TREE_KEYS = {"tree", "lock_before"}
KNOWN_KEYS = {"run", "trees", "lacking"}
# A run of part 1, as it names itself (prepare.py, ID_FMT).
RUN_RE = re.compile(r"^\d{8}T\d{6}Z$")
HASH_RE = re.compile(r"^sha256-[A-Za-z0-9+/]{43}=$")
STORE_PATH_RE = re.compile(r"^/[A-Za-z0-9._+/-]+/[0-9a-z]{32}-[A-Za-z0-9._+?=-]+$")
SAME_KEYS = {"repo", "path", "as"}
AS_KEYS = {"repo", "path"}

# Everything of the rules' file this program uses. A file that lacks one is refused before
# anything is walked: a rule that was renamed must never read as a rule that found nothing.
NEEDS = ("prefetch_pins", "nixci_runner_write", "_state", "WORK_DIR", "write_state", "ntfy",
         "red", "nixpkgs_rev", "kernels_at", "kernel_title_suffix", "gitlab_title_suffix",
         "recipes_title_suffix", "images_title_suffix", "sources_title_suffix",
         "sibling_title_suffix", "gitlab_summary", "recipes_summary", "images_summary",
         "sources_summary", "_recipe_line", "_image_line", "_source_line", "parse_recipe",
         "rewrite_recipe", "_recipe_attr", "recipe_version", "recipe_label", "_vt",
         "GITLAB_RUNNER_RECIPE", "GITLAB_SERVER_RECIPES", "NIXCI_RUNNER_PIN", "SIDECAR_RECIPE",
         "REQUIRED_TOOLS", "prefetch_image", "find_recipes", "split_recipes",
         "resolve_gitlab", "SIBLING_DIRS", "FORGE_RECIPE", "nixci_runner_version")

# What a row of the rules says beside its outcome that could differ between two runs which
# move the same: a warning about what else a registry holds. In the result's `notes`, never
# in a line a commit's message carries.
WARNINGS = ("successor", "successor_pending", "outside", "line_pending")

# The tools a walk calls, by the names the rules' own list gives them (`REQUIRED_TOOLS`, which
# says what each is for). The suite holds this list to the rules', so that a tool the rules
# come to require is one somebody placed; the old press's own four — its workspace's and its
# ladder's — left that list with its file (2026-11-28). A walk that lacks one is refused
# before anything is touched: a missing tool is a fault of the configuration, never a hold.
# A dry walk downloads nothing and needs `nix` alone.
WALK_TOOLS = ("nix", "nix-prefetch-docker", "nix-prefetch-git", "prefetch-yarn-deps", "tar",
              "nix-hash", "manamesh-follow", "gpgv", "nix-prefetch-url")
DRY_TOOLS = ("nix",)
# What this program's own rule calls beside them, and what for (A RUN FETCHES AN IMAGE ONCE):
# no tool of the rules', so in no list of theirs. A walk that lacks one is refused the same.
OWN_TOOLS = {"nix-store": "asking msa2's store whether it still holds an image's archive"}

# The function nixpkgs' pullImage is asked with, as text: beside this file, where the build
# puts it and where the repo keeps it.
PATHS_EXPR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "image-paths.nix")
# The system nixpkgs is evaluated for. A path is made of the archive's name and its hash, so
# any system nixpkgs evaluates gives the same answer; this is the one every box here runs.
EVAL_SYSTEM = "x86_64-linux"
# One evaluation took half a second on msa2 (2026-11-17), and a question of the store 18 ms.
# The bounds are for a nixpkgs Nix has to fetch first, which the rules' own evaluations wait
# for as long, and for a store that does not answer.
EVAL_S = 5 * 60
STORE_ASK_S = 60


class Refusal(Exception):
    """An argument, a plan or a rules file this program does not understand: exit 2."""


class RulesExit(Exception):
    """The rules called the old press's exit."""


def say(msg):
    print("%s %s" % (TAG, msg), flush=True)


def clip(text, n=400):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


# ---------------------------------------------------------------- what it is handed

def parse_args(argv):
    want = ("--rules", "--plan", "--out")
    if len(argv) != 6 or tuple(argv[0::2]) != want or not all(argv[1::2]):
        raise Refusal("it takes --rules FILE --plan FILE --out FILE, in that order and "
                      "nothing else, not: %s" % (" ".join(argv) or "(no argument)"))
    return argv[1], argv[3], argv[5]


def _inside(path):
    """Is `path` a relative path of plain parts that stays inside the tree it is read in?"""
    return (isinstance(path, str) and bool(path)
            and all(PART_RE.match(part) and part not in (".", "..") for part in path.split("/")))


def load_plan(path):
    """The plan, or a Refusal that says what is wrong with it. An unknown key is refused
    too: a plan with a typo must never walk as if the line were not there."""
    try:
        with open(path) as f:
            plan = json.load(f)
    except (OSError, ValueError) as e:
        raise Refusal("the plan %s was not read: %s" % (path, e))
    if not isinstance(plan, dict) or plan.get("schema") != PLAN_SCHEMA:
        raise Refusal("the plan %s is not a %s" % (path, PLAN_SCHEMA))
    if set(plan) != PLAN_KEYS:
        raise Refusal("the plan's keys are not the ones this program reads: %s"
                      % ", ".join(sorted(set(plan) ^ PLAN_KEYS)))
    if not isinstance(plan["dry"], bool):
        raise Refusal("dry is neither true nor false")
    trees = plan["trees"]
    if not isinstance(trees, dict) or not trees:
        raise Refusal("the plan names no tree")
    for name, tree in trees.items():
        if not NAME_RE.match(name) or not isinstance(tree, dict) or set(tree) != TREE_KEYS:
            raise Refusal("tree %r is not {%s}" % (name, ", ".join(sorted(TREE_KEYS))))
        if not (isinstance(tree["tree"], str) and os.path.isabs(tree["tree"])
                and os.path.isdir(tree["tree"])):
            raise Refusal("tree %s: %r is no folder at an absolute path" % (name, tree["tree"]))
        before = tree["lock_before"]
        if before is not None and not (isinstance(before, str) and os.path.isabs(before)):
            raise Refusal("tree %s: lock_before is neither null nor an absolute path" % name)
    if not isinstance(plan["same"], list):
        raise Refusal("same is not a list")
    seen = set()
    for item in plan["same"]:
        if not isinstance(item, dict) or set(item) != SAME_KEYS:
            raise Refusal("an entry of same is not {%s}: %r" % (", ".join(sorted(SAME_KEYS)), item))
        lead = item["as"]
        if not isinstance(lead, dict) or set(lead) != AS_KEYS:
            raise Refusal("an entry of same follows no {%s}: %r"
                          % (", ".join(sorted(AS_KEYS)), lead))
        for what in (item, lead):
            if not (isinstance(what["repo"], str) and NAME_RE.match(what["repo"])):
                raise Refusal("an entry of same names no repo: %r" % (what["repo"],))
            if not _inside(what["path"]):
                raise Refusal("an entry of same names no path inside a tree: %r" % (what["path"],))
        mine = (item["repo"], item["path"])
        if mine == (lead["repo"], lead["path"]):
            raise Refusal("%s:%s follows itself" % mine)
        if mine in seen:
            raise Refusal("%s:%s is named twice in same" % mine)
        seen.add(mine)
    holds = plan["holds"]
    if not isinstance(holds, dict) or set(holds) != HOLDS_KEYS:
        raise Refusal("holds is not {%s}" % ", ".join(sorted(HOLDS_KEYS)))
    for what, reason in holds.items():
        # A hold comes with its reason or is none: an empty one is refused, never walked as
        # if nothing were held.
        if reason is not None and not (isinstance(reason, str) and REASON_RE.match(reason)
                                       and reason == reason.strip()
                                       and len(reason) <= REASON_MAX):
            raise Refusal("holds.%s is neither null nor a reason: one line of at most %d "
                          "characters" % (what, REASON_MAX))
    known = plan["known"]
    if known is not None:
        if not isinstance(known, dict) or set(known) != KNOWN_KEYS:
            raise Refusal("known is neither null nor {%s}" % ", ".join(sorted(KNOWN_KEYS)))
        if not (isinstance(known["run"], str) and RUN_RE.match(known["run"])):
            raise Refusal("known names no run: %r" % (known["run"],))
        if not isinstance(known["trees"], dict) or not isinstance(known["lacking"], dict):
            raise Refusal("known's trees and lacking are not each {repo: …}")
        for name, tree in known["trees"].items():
            if not (isinstance(name, str) and NAME_RE.match(name) and isinstance(tree, str)
                    and os.path.isabs(tree) and os.path.isdir(tree)):
                raise Refusal("known tree %r: %r is no folder at an absolute path" % (name, tree))
        for name, why in known["lacking"].items():
            if not (isinstance(name, str) and NAME_RE.match(name) and isinstance(why, str) and why):
                raise Refusal("known lacks %r and does not say why" % (name,))
            if name in known["trees"]:
                raise Refusal("known both holds and lacks %s" % name)
    return plan


def load_rules(path):
    """The rules' file as a module, exactly as it is. Refused when it cannot be loaded, or
    lacks something this program uses of it."""
    try:
        spec = importlib.util.spec_from_file_location("press_rules", path)
        rules = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rules)
    except Exception as e:  # noqa: BLE001 — whatever it was, the rules were not loaded
        raise Refusal("the rules %s were not loaded: %s"
                      % (path, clip("%s: %s" % (type(e).__name__, e), 240)))
    missing = [name for name in NEEDS if not hasattr(rules, name)]
    if missing:
        raise Refusal("the rules %s lack what this program uses of them: %s"
                      % (path, ", ".join(missing)))
    return rules


def lacking(rules, dry, which=shutil.which):
    """The tools this walk would call that are not on PATH, each with what the rules say it
    is for — or, for this program's own, what this program says."""
    return ["%s (%s)" % (tool, OWN_TOOLS.get(tool) or rules.REQUIRED_TOOLS.get(
                tool, "the rules do not say what for"))
            for tool in (DRY_TOOLS if dry else WALK_TOOLS + tuple(OWN_TOOLS)) if which(tool) is None]


# ---------------------------------------------------------------- the stand-ins

def stand_in(rules, asked, memory):
    """Put this program in the place of what the rules assume of their surroundings (the
    header says each), and count every request the walk sends, by host."""
    def write_state(point, detail="", verdict=None, skip=False, k=None, n=None):
        say(detail or point)

    def ntfy(msg):
        say("no page is sent for it — %s" % clip(msg, 300))

    def red(point, reason, cancelled=False):
        raise RulesExit("the rules called the old press's exit at %s: %s" % (point, reason))

    rules.write_state, rules.ntfy, rules.red = write_state, ntfy, red

    fetch = rules.prefetch_image

    def prefetch_image(image, digest, arch, final_name, final_tag):
        """An image's hash: from the newest prepared update when it holds exactly these five
        things and the store its archive, else the rules' own download. Whatever that
        download raises is the rules' to hold their subject by, as it always was."""
        key = (image, digest, arch, final_name, final_tag)
        row = {"image": image, "digest": digest, "arch": arch, "name": final_name,
               "tag": final_tag, "hash": None, "how": "failed",
               "run": memory.run if key in memory.held else None, "why": None}
        memory.rows.append(row)
        known, why = memory.answer(key)
        if known is not None:
            row.update(how="known", hash=known)
            say("%s:%s — its hash is known from the update run %s prepared, and the store "
                "holds its archive: nothing is downloaded" % (final_name, final_tag, memory.run))
            return known
        if why:
            say("%s:%s — known from the update run %s prepared, and downloaded all the same: "
                "%s" % (final_name, final_tag, memory.run, why))
        try:
            got = fetch(image, digest, arch, final_name, final_tag)
        except BaseException as e:
            row["why"] = clip("%sits download did not end well: %s" % (why + "; " if why else "", e), 300)
            raise
        row.update(how="fetched", hash=got, why=why)
        return got

    # The rules call it by the module's name at every use: the picker, the pairing, the walk.
    rules.prefetch_image = prefetch_image

    real = urllib.request.urlopen

    def urlopen(req, *args, **kwargs):
        url = req if isinstance(req, str) else getattr(req, "full_url", "")
        host = urllib.parse.urlsplit(url).hostname or "?"
        asked[host] = asked.get(host, 0) + 1
        return real(req, *args, **kwargs)

    # The rules ask through this one door, by the module's name at every call.
    urllib.request.urlopen = urlopen


def kernel_moves(rules, tree):
    """What this update's lock does to the two kernel lines, as the rules' own
    `read_kernel_moves` reads it — None when nixpkgs did not move, else {"old", "new"}, or
    {"unread": why}, which stops nothing — with the lock before the move read from the file
    the plan names, since the tree is no checkout with a HEAD."""
    if tree["lock_before"] is None:
        return None
    try:
        with open(tree["lock_before"]) as f:
            before = rules.nixpkgs_rev(json.load(f))
        with open(os.path.join(tree["tree"], "flake.lock")) as f:
            after = rules.nixpkgs_rev(json.load(f))
        if before == after:
            return None
        return {"old": rules.kernels_at(before), "new": rules.kernels_at(after)}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        return {"unread": "%s: %s" % (type(e).__name__, str(e)[:200])}


# ---------------------------------------------------------------- a hand holds GitLab

BY_HAND = "held by hand — %s"


def hold_gitlab(rules, reason):
    """Put this program in the place of the rules' picker for GitLab and its runners (the
    header, A HAND HOLDS GITLAB): GitLab is held, with the hand's reason, and nixci's runner
    has no version to pair with — the two words the rules' own hold leaves, so everything
    that reads them afterwards (their summary, their titles, `nixci_runner_write`, this
    program's rows) reads a hold as it always did. Nothing is read and nothing is asked."""
    why = BY_HAND % reason

    def resolve_gitlab(token, dry=False):
        rules._state["gitlab"] = {"outcome": "held", "reason": why}
        rules._state["nixci_runner"] = {
            "target": None, "why": "GitLab is %s — nothing to pair with" % why}
        rules.write_state("2-resolve", "gitlab: HELD — %s" % why)

    # The rules call it by the module's name, once a walk, at the head of `prefetch_pins`.
    rules.resolve_gitlab = resolve_gitlab


# ---------------------------------------------------------------- the forge's token

TOKEN_ENV = "PRESS_RUNNER_TOKEN_FILE"


def runner_token(rules):
    """The token the rules ask the forge's API with, once a walk, for nixci's runner's running
    version (the header, WHAT IT STANDS IN FOR): the content of the file TOKEN_ENV names. One
    that cannot be had is said where the rules hold by it: their read of the runner raises
    with the file's name and why, and GitLab is held by name. So is one the forge refuses —
    the token expires on a date — where the rules would say only the forge's 401. Returns the
    token, or ""."""
    path, why = os.environ.get(TOKEN_ENV), None
    if not path:
        why = "no file names the forge's token for nixci's runner (%s is unset)" % TOKEN_ENV
    else:
        try:
            with open(path) as f:
                token = f.read().strip()
            if token:
                asks = rules.nixci_runner_version

                def refused_by_name(token):
                    try:
                        return asks(token)
                    except urllib.error.HTTPError as e:
                        if e.code not in (401, 403):
                            raise
                        raise ValueError("the forge refused the token for nixci's runner at %s "
                                         "(HTTP %d): expired or revoked?" % (path, e.code))

                rules.nixci_runner_version = refused_by_name
                return token
            why = "the forge's token for nixci's runner is empty at %s" % path
        except OSError as e:
            why = "the forge's token for nixci's runner is unreadable at %s: %s" % (
                path, e.strerror or e)

    def nixci_runner_version(_token):
        raise ValueError(why)

    rules.nixci_runner_version = nixci_runner_version
    return ""


# ---------------------------------------------------------------- what a run remembers

def nix_string(text):
    """`text` as a Nix string in double quotes: the three things such a string reads as
    something else — a backslash, a quote, and the opening of an antiquotation — escaped."""
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"').replace("${", "\\${")


def last_error(text, otherwise):
    """The line a tool's stderr ends its account on: Nix says the cause last, under what it
    was doing when it met it."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    said = [line for line in lines if line.startswith("error:") and line != "error:"]
    return (said or lines or [otherwise])[-1]


def _pin(rules, text):
    """What a recipe says of its image and its pin, each field exactly once."""
    pin = rules.parse_recipe(text)
    pin["hash"] = rules._recipe_attr(text, "hash")
    pin["finalImageName"] = rules._recipe_attr(text, "finalImageName")
    pin["os"] = rules._recipe_attr(text, "os", "linux")
    pin["arch"] = rules._recipe_attr(text, "arch", "amd64")
    return pin


class Memory:
    """What the newest prepared update holds of every image (the header, A RUN FETCHES AN
    IMAGE ONCE): `held` is {the five things: {"hash", "at"}}, read once from the plan's
    `known` with the rules' own parser. `answer` is what the stand-in for the rules' fetch
    asks; `rows` is every image the rules asked for, as the result's `images`."""

    def __init__(self, rules, known, lock):
        # `lock` is the walk's own tree's flake.lock. Only the rules ask for a hash, and they
        # walk only where their own repo has a tree, so a question always has one.
        self.rules, self.lock = rules, lock
        self.run = known["run"] if known else None
        self.held, self.unread, self.rows = {}, [], []
        self.paths = self.unnamed = None
        if not known:
            return
        split = set()
        for name, why in sorted(known["lacking"].items()):
            self.unread.append("%s: %s" % (name, why))
        for name, tree in sorted(known["trees"].items()):
            try:
                recipes = rules.find_recipes(tree)
            except Exception as e:  # noqa: BLE001 — whatever it was, that tree gave nothing
                self.unread.append("%s: its recipes were not found — %s"
                                   % (name, clip("%s: %s" % (type(e).__name__, e), 160)))
                continue
            for path in recipes:
                at = "%s:%s" % (name, path)
                try:
                    with open(os.path.join(tree, path)) as f:
                        parts = rules.split_recipes(f.read())
                except (OSError, ValueError) as e:
                    self.unread.append("%s — %s" % (at, clip(e, 160)))
                    continue
                for part in parts[1:]:
                    try:
                        pin = _pin(rules, part)
                        if pin["os"] != "linux":
                            raise ValueError("its os is %r, and the rules fetch linux" % pin["os"])
                        if not HASH_RE.match(pin["hash"]):
                            raise ValueError("its hash %r is no sha256 in SRI form" % pin["hash"])
                    except ValueError as e:
                        self.unread.append("%s — %s" % (at, clip(e, 160)))
                        continue
                    key = (pin["imageName"], pin["imageDigest"], pin["arch"],
                           pin["finalImageName"], pin["finalImageTag"])
                    seen = self.held.get(key)
                    if key in split or (seen and seen["hash"] != pin["hash"]):
                        # One image under two hashes: neither is known, and both are named.
                        self.unread.append("%s — %s:%s has another hash here than in %s"
                                           % (at, key[3], key[4],
                                              seen["at"] if seen else "a recipe read before"))
                        self.held.pop(key, None)
                        split.add(key)
                        continue
                    self.held.setdefault(key, {"hash": pin["hash"], "at": at})
        say("remembered from the update run %s prepared: %d recipe%s%s" % (
            self.run, len(self.held), "" if len(self.held) == 1 else "s",
            ", %d thing%s unread" % (len(self.unread), "" if len(self.unread) == 1 else "s")
            if self.unread else ""))

    def name_paths(self):
        """Have nixpkgs' own pullImage name the archive of every remembered recipe, in one
        evaluation with the nixpkgs the walk's tree locks. Sets `paths`, or `unnamed` with
        the reason — and is not asked again in this walk either way."""
        keys = sorted(self.held)
        try:
            with open(self.lock) as f:
                lock = json.load(f)
            nodes = lock["nodes"]
            locked = nodes[nodes[lock["root"]]["inputs"]["nixpkgs"]]["locked"]
            # The rules read the same input for the kernels: the two reads are one, or none.
            if not isinstance(locked, dict) or locked.get("rev") != self.rules.nixpkgs_rev(lock):
                raise ValueError("the lock's nixpkgs is not the one the rules read")
            with open(PATHS_EXPR) as f:
                function = f.read()
            asked = [{"imageName": key[0], "imageDigest": key[1], "arch": key[2],
                      "finalImageName": key[3], "finalImageTag": key[4], "os": "linux",
                      "hash": self.held[key]["hash"]} for key in keys]
            expr = ("(\n%s\n) { pkgs = import (builtins.fetchTree (builtins.fromJSON %s)) "
                    "{ system = %s; config = { }; overlays = [ ]; }; "
                    "pins = builtins.fromJSON %s; }"
                    % (function, nix_string(json.dumps(locked, sort_keys=True)),
                       nix_string(EVAL_SYSTEM), nix_string(json.dumps(asked))))
            p = subprocess.run(["nix", "eval", "--read-only", "--json", "--expr", expr],
                               capture_output=True, text=True, timeout=EVAL_S)
            if p.returncode != 0:
                raise ValueError("nix eval exited %d: %s"
                                 % (p.returncode, last_error(p.stderr, "and said nothing")))
            paths = json.loads(p.stdout)
            if not (isinstance(paths, list) and len(paths) == len(keys)
                    and all(isinstance(path, str) and STORE_PATH_RE.match(path) for path in paths)):
                raise ValueError("nix eval did not name %d store paths: %s"
                                 % (len(keys), clip(p.stdout, 160)))
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
            self.unnamed = clip("%s: %s" % (type(e).__name__, e), 300)
            say("the remembered archives could not be named — %s; every image this walk "
                "asks for is downloaded, as before" % self.unnamed)
            return
        self.paths = dict(zip(keys, paths))

    def answer(self, key):
        """(the hash, None) when the newest prepared update holds these five things and the
        store holds their archive. Else (None, why it is downloaded all the same) — the why
        None where nothing was remembered of it, which needs no reason."""
        entry = self.held.get(key)
        if entry is None:
            return None, None
        if self.paths is None and self.unnamed is None:
            self.name_paths()
        if self.unnamed is not None:
            return None, "its archive could not be named: %s" % self.unnamed
        try:
            p = subprocess.run(["nix-store", "--check-validity", self.paths[key]],
                               capture_output=True, text=True, timeout=STORE_ASK_S)
        except (OSError, subprocess.SubprocessError) as e:
            return None, "the store could not be asked: %s" % clip("%s: %s" % (type(e).__name__, e), 200)
        if p.returncode == 0:
            return entry["hash"], None
        said = last_error(p.stderr, "and said nothing")
        if "is not valid" in said:
            return None, "the store does not hold its archive, %s" % os.path.basename(self.paths[key])
        return None, "the store could not be asked: nix-store exited %d: %s" % (p.returncode, clip(said, 200))

    def summary(self):
        if self.paths is not None:
            paths, reason = "named", None
        elif self.unnamed is not None:
            paths, reason = "unnamed", self.unnamed
        else:
            paths, reason = "not asked", None
        return {"run": self.run, "recipes": len(self.held), "unread": list(self.unread),
                "paths": paths, "reason": reason}


# ---------------------------------------------------------------- the rules' rows, read

def _quiet(row):
    """A row of the rules without its warnings: what its line in a commit's message is made
    from, so that two runs which move the same write the same line."""
    return {key: value for key, value in row.items() if key not in WARNINGS}


def _notes(row, more=()):
    notes = [row[key] for key in WARNINGS if row.get(key)]
    return notes + [note for note in more if note]


def _subject(key, kind, repo, name, outcome, files, detail, **more):
    row = {"key": key, "kind": kind, "repo": repo, "name": name, "outcome": outcome,
           "from": None, "to": None, "reason": None, "notes": [], "files": sorted(files),
           "follows": None, "line": None, "detail": detail}
    row.update(more)
    return row


def forge_line(rules):
    """The forge's GitLab move, as forgebee's commit says it — or None where it does not move."""
    gitlab = rules._state.get("gitlab") or {}
    if gitlab.get("outcome") != "hop" or not (gitlab.get("moves") or {}).get("forge"):
        return None
    return "gitlab %s → %s" % (gitlab.get("forge_current"), gitlab.get("target"))


def rows_of(rules, own, runner, trees):
    """Every subject the rules decided, once, out of the state they keep (`_state`). A
    subject the rules left no word of is held by name: a rule that did not speak is never a
    rule that found nothing."""
    state, rows = rules._state, []
    unspoken = "the rules left no word of it"

    gitlab = state.get("gitlab")
    homes = [recipe["path"] for recipe in rules.GITLAB_SERVER_RECIPES if recipe["repo"] == own]
    homes.append(rules.GITLAB_RUNNER_RECIPE["path"])
    if not isinstance(gitlab, dict):
        rows.append(_subject("gitlab", "gitlab", own, "gitlab", "held", homes, None,
                             reason=unspoken))
    else:
        outcome = {"hop": "moved"}.get(gitlab.get("outcome"), gitlab.get("outcome"))
        moves = gitlab.get("moves") or {}
        # msa2's move is manamesh's commit's line; the forge's is forgebee's (forge_line).
        line = None
        if outcome == "moved" and moves.get("msa2"):
            line = "gitlab %s → %s%s" % (
                gitlab.get("current"), gitlab.get("target"),
                " (runner %s)" % gitlab["runner"] if gitlab.get("runner") else "")
        # From where the lower instance stands: the hop is picked from there.
        low = [v for v in (gitlab.get("current"), gitlab.get("forge_current")) if v]
        forge_moves = ("the forge's GitLab %s %s → %s, in %s's repo" % (
            "moves" if outcome == "moved" else "would move", gitlab.get("forge_current"),
            gitlab.get("target"), rules.FORGE_RECIPE["repo"])
                       if outcome in ("moved", "dry") and moves.get("forge") else None)
        rows.append(_subject(
            "gitlab", "gitlab", own, "gitlab", outcome, homes, gitlab,
            **{"from": min(low, key=rules._vt) if low else None,
               "to": gitlab.get("target") if outcome in ("moved", "dry") else None,
               "reason": gitlab.get("reason") if outcome == "held" else None,
               "notes": [note for note in (
                   gitlab.get("waits"), gitlab.get("floor"),
                   gitlab.get("reason") if outcome != "held" else None, forge_moves)
                         if note],
               "line": line}))

    netbird = state.get("netbird")
    if not isinstance(netbird, dict):
        rows.append(_subject("sidecar", "sidecar", own, "sidecar", "held",
                             [rules.SIDECAR_RECIPE], None, reason=unspoken))
    else:
        outcome = {"hop": "moved"}.get(netbird.get("outcome"), netbird.get("outcome"))
        rows.append(_subject(
            "sidecar", "sidecar", own, "sidecar", outcome, [rules.SIDECAR_RECIPE], netbird,
            **{"from": netbird.get("current"),
               "to": netbird.get("target") if outcome in ("moved", "dry") else None,
               "reason": netbird.get("reason") if outcome == "held" else None,
               "line": ("sidecar %s → %s" % (netbird.get("current"), netbird.get("target"))
                        if outcome == "moved" else None)}))

    for kind, lines in (("recipes", rules._recipe_line), ("images", rules._image_line),
                        ("sources", rules._source_line)):
        found = state.get(kind)
        one = kind[:-1]
        if not isinstance(found, dict):
            rows.append(_subject(one + "s", one, own, kind, "held", [], None, reason=unspoken))
            continue
        for key, row in sorted(found.items()):
            outcome = row.get("outcome")
            files = list(row.get("files") or ([row["file"]] if row.get("file") else []))
            if row.get("lockstep"):
                files.append(row["lockstep"])
            more = [("major hop %s" % row["major_hop"]) if row.get("major_hop") else None,
                    ("line hop %s" % row["line_hop"]) if row.get("line_hop") else None,
                    ("landing bar %s" % row["bar"]) if row.get("bar") else None]
            rows.append(_subject(
                "%s:%s" % (one, key), one, own, row.get("name") or key, outcome, files, row,
                **{"from": row.get("current"),
                   "to": row.get("target") if outcome in ("moved", "dry") else None,
                   "reason": row.get("reason") if outcome == "held" else None,
                   "notes": _notes(row, more),
                   "line": lines(_quiet(row)) if outcome == "moved" else None}))

    plan = state.get("nixci_runner")
    home = [rules.NIXCI_RUNNER_PIN["path"]]
    if not isinstance(plan, dict):
        rows.append(_subject("runner", "runner", runner, "gitlab-runner", "held", home, None,
                             reason=unspoken))
    elif runner not in trees:
        rows.append(_subject("runner", "runner", runner, "gitlab-runner", "held", home, plan,
                             reason="the repo that holds it, %s, has no tree in this walk"
                             % runner))
    else:
        outcome = plan.get("outcome")
        if outcome is None:  # a dry walk: the plan is all there is
            outcome = "dry" if plan.get("target") else "held"
        rows.append(_subject(
            "runner", "runner", runner, "gitlab-runner", outcome, home, plan,
            **{"from": plan.get("from"),
               "to": plan.get("to") if outcome == "moved" else (
                   plan.get("target") if outcome == "dry" else None),
               "reason": (plan.get("reason") or plan.get("why")) if outcome == "held" else None,
               "notes": [plan["why"]] if plan.get("why") and outcome != "held" else [],
               "line": ("gitlab-runner %s → %s" % (plan.get("from"), plan.get("to"))
                        if outcome == "moved" else None)}))
    return rows


# ---------------------------------------------------------------- one pin in two repos

def follow(rules, plan, rows):
    """The plan's `same`, after the rules have walked: each recipe takes the three pin lines
    of the recipe it follows, as that file then stands. Returns (its rows, {repo: the paths
    it wrote})."""
    trees, found, wrote = plan["trees"], [], {}
    for item in plan["same"]:
        repo, path = item["repo"], item["path"]
        lead_repo, lead_path = item["as"]["repo"], item["as"]["path"]
        leader = next((row for row in rows
                       if row["repo"] == lead_repo and lead_path in row["files"]), None)
        row = _subject("same:%s:%s" % (repo, path), "same", repo,
                       leader["name"] if leader else os.path.basename(path), "held", [path],
                       {"as": "%s:%s" % (lead_repo, lead_path)},
                       follows=leader["key"] if leader else None)
        found.append(row)
        try:
            for name in (repo, lead_repo):
                if name not in trees:
                    raise ValueError("%s has no tree in this walk" % name)
            mine_file = os.path.join(trees[repo]["tree"], path)
            with open(mine_file) as f:
                mine_text = f.read()
            with open(os.path.join(trees[lead_repo]["tree"], lead_path)) as f:
                lead = _pin(rules, f.read())
            mine = _pin(rules, mine_text)
            for field in ("imageName", "finalImageName", "os", "arch"):
                if mine[field] != lead[field]:
                    raise ValueError("it is not the image it follows: %s is %r here and %r in "
                                     "%s:%s" % (field, mine[field], lead[field], lead_repo,
                                                lead_path))
            was, now = (rules.recipe_label(pin["finalImageTag"]) for pin in (mine, lead))
            row.update({"from": was, "name": row["name"] if leader else mine["finalImageName"]})
            fields = ("finalImageTag", "imageDigest", "hash")
            if all(mine[field] == lead[field] for field in fields):
                # A dry walk writes nothing, so what it follows still stands where it stood.
                if leader is not None and leader["outcome"] == "dry":
                    row.update(outcome="dry", to=leader["to"],
                               notes=["moves with %s" % leader["key"]])
                else:
                    row["outcome"] = "current"
                continue
            if (rules._vt(rules.recipe_version(mine["finalImageTag"]))
                    > rules._vt(rules.recipe_version(lead["finalImageTag"]))):
                raise ValueError("it holds %s, NEWER than the %s it follows in %s:%s — not "
                                 "moving backwards" % (was, now, lead_repo, lead_path))
            row["to"] = now
            if plan["dry"]:
                row["outcome"] = "dry"
                continue
            text = rules.rewrite_recipe(mine_text, lead["finalImageTag"], lead["imageDigest"],
                                        lead["hash"])
            tmp = mine_file + ".tmp"
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, mine_file)
            wrote.setdefault(repo, []).append(path)
            row.update(outcome="moved", line="%s %s, as %s's %s holds it" % (
                row["name"], "%s → %s" % (was, now) if was != now else "%s digest refresh" % now,
                lead_repo, lead_path))
        except (OSError, ValueError, KeyError) as e:
            row.update(outcome="held", reason=clip("%s" % e, 300))
        finally:
            say("%s:%s: %s%s" % (repo, path, row["outcome"],
                                 " — " + row["reason"] if row["reason"] else ""))
    return found, wrote


# ---------------------------------------------------------------- the walk

def walk(rules, plan):
    """Run the rules over the plan's trees and return the result. The rules' own repo is
    walked by their five resolvers; the runner's repo gets its pin; then the plan's `same`."""
    trees, dry = plan["trees"], plan["dry"]
    own = rules.GITLAB_RUNNER_RECIPE["repo"]
    runner = rules.NIXCI_RUNNER_PIN["repo"]
    paths = {name: set() for name in trees}
    asked = {}
    memory = Memory(rules, plan["known"],
                    os.path.join(trees[own]["tree"], "flake.lock") if own in trees else None)
    stand_in(rules, asked, memory)
    if plan["holds"]["gitlab"] is not None:
        hold_gitlab(rules, plan["holds"]["gitlab"])
        say("GitLab is %s: its picker is not asked" % (BY_HAND % plan["holds"]["gitlab"]))

    kernels = None
    forge = rules.FORGE_RECIPE
    rules.SIBLING_DIRS = {name: entry["tree"] for name, entry in trees.items() if name != own}
    token = runner_token(rules)
    if own in trees:
        rules.WORK_DIR = trees[own]["tree"]
        say("walking %s by the rules%s" % (own, " — dry: nothing is downloaded or written"
                                           if dry else ""))
        paths[own].update(rules.prefetch_pins(token, dry=dry))
        if (rules._state.get("gitlab") or {}).get("forge_recipe") and forge["repo"] in paths:
            paths[forge["repo"]].add(forge["path"])
        kernels = kernel_moves(rules, trees[own])
        rules._state["kernels"] = kernels
    else:
        say("the rules walk the repo they call %s, and this walk has no tree of it: every "
            "subject of theirs is held" % own)
    if runner in trees and not dry:
        paths[runner].update(rules.nixci_runner_write({"name": runner,
                                                       "workdir": trees[runner]["tree"]}))
    rows = rows_of(rules, own, runner, trees)
    if own not in trees:
        why = "the repo the rules walk, %s, has no tree in this walk" % own
        for row in rows:
            if row["repo"] == own:
                row.update(outcome="held", reason=why)
    followers, wrote = follow(rules, plan, rows)
    rows += followers
    for name, more in wrote.items():
        paths[name].update(more)

    for summary in (rules.gitlab_summary, rules.recipes_summary, rules.images_summary,
                    rules.sources_summary):
        say(summary())

    repos = {}
    for name in trees:
        suffix = {}
        for compact in (False, True):
            text = ""
            if name == own:
                text += (rules.kernel_title_suffix() + rules.gitlab_title_suffix()
                         + rules.recipes_title_suffix(compact)
                         + rules.images_title_suffix(compact)
                         + rules.sources_title_suffix(compact))
            if name in (runner, forge["repo"]):
                text += rules.sibling_title_suffix(name)
            for row in followers:
                if row["repo"] == name and row["outcome"] == "moved":
                    text += "; %s %s" % (row["name"], "%s → %s" % (row["from"], row["to"])
                                         if row["from"] != row["to"] else "digest refresh")
            suffix[compact] = text
        lines = [row["line"] for row in rows
                 if row["repo"] == name and row["outcome"] == "moved" and row["line"]]
        if name == forge["repo"] and forge_line(rules):
            lines.append(forge_line(rules))
        repos[name] = {"paths": sorted(paths[name]), "suffix": suffix[False],
                       "suffix_compact": suffix[True], "lines": lines}

    moved = {row["follows"] or row["key"] for row in rows if row["outcome"] == "moved"}
    counts = {word: sum(1 for row in rows if row["outcome"] == word)
              for word in ("held", "current", "dry")}
    say("%d moved, %d held, %d current%s" % (len(moved), counts["held"], counts["current"],
                                             ", %d would move" % counts["dry"] if dry else ""))
    how = {word: sum(1 for row in memory.rows if row["how"] == word)
           for word in ("known", "fetched", "failed")}
    if memory.rows:
        say("the images' hashes: %d known, %d fetched%s" % (
            how["known"], how["fetched"], ", %d not had" % how["failed"] if how["failed"] else ""))
    return {"schema": SCHEMA, "state": "walked", "dry": dry, "subjects": rows, "repos": repos,
            "kernels": kernels, "moved": len(moved), "held": counts["held"],
            "current": counts["current"], "would_move": counts["dry"],
            "downloads": [d for d in rules._state.get("downloads") or [] if isinstance(d, dict)],
            "images": memory.rows, "memory": memory.summary(),
            "asked": dict(sorted(asked.items()))}


def write_out(path, result):
    """Renamed into place, so a reader never sees half a result."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(result, f, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def main(argv):
    try:
        rules_path, plan_path, out = parse_args(argv)
        plan = load_plan(plan_path)
        rules = load_rules(rules_path)
        missing = lacking(rules, plan["dry"])
        if missing:
            raise Refusal("the walk's tools are not all on PATH: %s" % "; ".join(missing))
    except Refusal as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    try:
        result = walk(rules, plan)
    except (Exception, SystemExit) as e:  # noqa: BLE001 — the rules are another program's
        traceback.print_exc()
        why = clip("%s: %s" % (type(e).__name__, e))
        say("crashed — %s; what the trees hold now is not to be used" % why)
        write_out(out, {"schema": SCHEMA, "state": "crashed", "why": why})
        return 1
    write_out(out, result)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
