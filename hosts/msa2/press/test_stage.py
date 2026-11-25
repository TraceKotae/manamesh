#!/usr/bin/env python3
"""The suite of press-stage (stage.py, beside this file): part 2's first three stations,
`take`, `gates` and `merge`, and the lift, with every ending they have fired once. It runs
where msa2's system is built
(hosts/msa2/press.nix), on the unit's own PATH, so a broken ending fails the gate and the
box's converge — never the first run that meets it. By hand:
`python3 hosts/msa2/press/test_stage.py`, with git on PATH.

A prepared update is not made up here: each test first runs part 1 itself (prepare.py) over
the rig of its own suite (test_prepare.py — real git over repos made there, and that suite's
stand-ins for `nix` and for the pins' program), so what part 2 takes is a record and a
commit exactly as part 1 leaves them. Then `main` moves, or does not, by real commits in
the repos' homes, and part 2 is started. What no stand-in can show — a real lock under a
real `nix build`, a real box's system path — is proven on msa2 and recorded in the folder's
README.

The gates are read off a stand-in for a GitLab's API (`FakeGitlab`), on this process's
loopback. The program's own `git push` goes to the repos' homes, which are folders here,
and the stand-in reads the press's branch out of them — so a merge request there is at the
commit that was really pushed, and a branch it is told to delete is really gone. What a
gate says, and when, is each test's script. What it cannot show — that a real GitLab opens
a merge request for an empty commit, makes a pipeline for it, and takes these calls from a
project's own token — is proven on the forge's drill project (the README).

The merge is fired against the same stand-in, which merges for real: a merge it takes moves
`main` in the repo's home — fast-forward, or with a merge commit where a test says the
project merges so — and takes the press's branch with it. It refuses a draft, a head that
is not the commit named, a branch that fell behind and a `main` no rule lets a Maintainer
merge into, each with the number a GitLab answers; and it keeps each project's rules for
its branches, which the program reads, adds and removes as it would on a GitLab. What it
cannot show — that a GitLab lets the most permissive of two rules decide, that `No one`
holds for a project's Owner, that a commit merged fast-forward keeps its hash — was read
off both GitLabs on 2026-11-18, and is the drill projects' to show again (the README).
"""
import contextlib
import datetime
import fcntl
import http.server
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
import urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import boxes  # noqa: E402 — what the press asks a box, and how a box stands to an update
import feed  # noqa: E402
import gitlab  # noqa: E402 — the press's calls of a GitLab, and a gate's verdict
import test_prepare as part1  # noqa: E402 — its rig, and its stand-ins

STAGE = os.path.join(HERE, "stage.py")
MARKER = part1.MARKER
NEW_NIXPKGS = part1.NEW_NIXPKGS
OLD_NIXPKGS = part1.HELD[part1.NIXPKGS]
STOPS_HERE = ("the update is taken, pushed and gated — every gate is green on a main that stood "
              "— and nothing was merged: this roster has a run stop after `gates`, its merge "
              "requests closed. The merge is proven on the drill projects and not on these "
              "repos yet")
LIFT = part1.MERGE["lift"]
MERGED_STOPS_HERE = ("the update is merged — each repo's commit is its main's tip — and main is "
                     "closed, in the press's entry and on each repo's GitLab; this roster has "
                     "a run stop after `merge`, so the boxes' stage was not read. main stays "
                     "closed until a hand opens it, on msa2: " + LIFT)
BRANCH = part1.GATES["branch"]
DRAFT = gitlab.DRAFT
# What a box runs before an update reaches it, as its lane says it: a commit and a system
# that are no update's.
OLD_COMMIT = "0" * 40
ANOTHER = "f" * 40


def old_system(box):
    return "/nix/store/%s-nixos-system-%s-before" % ("0" * 32, box)


def lane_text(box, **said):
    """A lane's answer for a box (estate-lib's reboot-lane.nix): the box as it stands before
    an update reaches it, with these lines said otherwise."""
    lines = dict(booted=old_system(box), profile=old_system(box), boot_id="boot-1-of-" + box,
                 staged="", staged_top="", applied=OLD_COMMIT, quarantined="", failed="",
                 pool="none")
    lines.update(said)
    return "".join("%s=%s\n" % (key, value) for key, value in lines.items())
CLOSED_RULE = {"name": "main*", "push": [0], "merge": [0]}

# A file a pin lives in: twenty lines, the pin in the middle, so that a landing can change a
# line of the same file that is not the pin's and not beside it.
PIN_AT = 10


def pin_file(tag="0.82.0", **other):
    lines = ["# line %d" % n for n in range(1, 21)]
    lines[PIN_AT - 1] = 'finalImageTag = "%s";' % tag
    for at, text in other.items():
        lines[int(at[1:]) - 1] = text
    return "\n".join(lines) + "\n"


# A lock as Nix writes one: a key a line, so that two changes to it are two places in a file.
def lock_text(**revs):
    lock = json.loads(json.dumps(part1.LOCK))
    for name, rev in revs.items():
        lock["nodes"][name]["locked"]["rev"] = rev
    return json.dumps(lock, indent=2, sort_keys=True) + "\n"


def load_stage():
    spec = importlib.util.spec_from_file_location("press_stage", STAGE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

class FakeGitlab:
    """A stand-in for a GitLab's API (the header): merge requests and pipelines for the rig's
    repos, each under a project and behind that project's token.
        script[project]   what every NEW pipeline of the project goes through, one step per
                          read of its merge request, the last one for good: a status, or
                          {"status": …, "jobs": [...]}. `["success"]` when a test says nothing
        main_script[project]  the same for the pipeline a project's `main` gets once a
                          commit is its tip — a merge's own gate, read by commit and
                          branch. None for a GitLab that makes none
        hooks             functions (method, project, rest, body) → None, or (status, what to
                          answer) in place of the stand-in's own answer: a test's faults
        calls             every call it took: (method, project, rest)
    A pipeline is made when a merge request is first read at a commit, as GitLab makes one
    for a merge request's new head, and the one it replaces is cancelled.
        rules[project]    the rules that protect its branches, as GitLab answers them — at
                          first one, for `main`, with the levels a test's roster declares
        method[project]   how the project merges: `ff` unless a test says `merge`
        status[project]   what GitLab calls a merge request there that it would otherwise
                          call mergeable — one word per read, the last one for good
        cannot            the projects whose token may not merge: GitLab says so of a merge
                          request it reads (`user.can_merge`) and answers the merge 401 —
                          while it calls the merge request mergeable all the same
        says_who          False for a GitLab that does not say who may merge"""

    def __init__(self, homes, tokens, env, levels):
        self.homes, self.tokens, self.env = homes, tokens, env
        self.script, self.main_script, self.hooks, self.calls = {}, {}, [], []
        self.cannot, self.says_who = set(), True
        # …and what each call that changes something was sent: (method, project, rest, body).
        self.sent = []
        self.requests = {project: [] for project in homes}
        self.pipelines = {}
        self.rules = {project: [self.rule("main", levels[project]["push"], levels[project]["merge"])]
                      for project in homes}
        self.method = {project: "ff" for project in homes}
        self.status = {}
        self.lock = threading.RLock()
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _serve(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                with fake.lock:
                    status, answer = fake.answer(self.command, self.path,
                                                 self.headers.get("PRIVATE-TOKEN"), body)
                data = (b"" if answer is None
                        else answer.encode() if isinstance(answer, str) else json.dumps(answer).encode())
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = _serve

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/api/v4" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def head(self, project, branch):
        p = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/" + branch],
                           cwd=self.homes[project], env=self.env, capture_output=True, text=True)
        return p.stdout.strip() or None

    @staticmethod
    def rule(name, push, merge, **more):
        def levels(level):
            return [{"id": 1, "access_level": level, "access_level_description": "a level",
                     "user_id": None, "group_id": None, "deploy_key_id": None}]
        return dict({"id": 1, "name": name, "push_access_levels": levels(push),
                     "merge_access_levels": levels(merge), "allow_force_push": False}, **more)

    def lets(self, project, branch, key="merge_access_levels"):
        """Whether the rules let a Maintainer — what a token that merges is — into a branch:
        the most permissive of the rules that cover it decides, and with none it is open."""
        covering = [rule for rule in self.rules[project] if gitlab.covers(rule["name"], branch)]
        return not covering or any(entry["access_level"] in (30, 40) for rule in covering
                                   for entry in rule[key])

    def git(self, project, *args):
        return subprocess.run(["git", "-c", "user.name=gitlab", "-c", "user.email=gitlab@example",
                               *args], cwd=self.homes[project], env=self.env, capture_output=True,
                              text=True)

    def judged(self, project, mr, seen):
        """What GitLab calls a merge request, about whether it can merge."""
        if seen["draft"]:
            return "draft_status"
        pipe = seen["head_pipeline"]
        if pipe is None or pipe["status"] not in gitlab.ENDED:
            return "ci_still_running"
        if pipe["status"] != "success":
            return "ci_must_pass"
        if self.method[project] == "ff" and self.git(
                project, "merge-base", "--is-ancestor", "refs/heads/" + mr["target_branch"],
                seen["sha"]).returncode != 0:
            return "need_rebase"
        said = self.status.get(project)
        if said:
            return said.pop(0) if len(said) > 1 else said[0]
        return "mergeable"

    def step(self, pipe):
        step = pipe["script"][min(pipe["reads"], len(pipe["script"]) - 1)]
        return step if isinstance(step, dict) else {"status": step}

    def view(self, project, mr, read=True):
        """A merge request as GitLab answers it: at its branch's head, with that head's
        pipeline, a draft while its title says so, and with GitLab's word on whether it can
        merge."""
        draft = mr["title"].startswith(gitlab.DRAFT)
        seen = dict(mr, sha=self.head(project, mr["source_branch"]) or mr.get("merged_sha"),
                    head_pipeline=None, draft=draft, work_in_progress=draft,
                    detailed_merge_status="not_open")
        if mr["state"] != "opened" or seen["sha"] is None:
            return seen
        mine = [pipe for pipe in self.pipelines.values()
                if (pipe["project"], pipe["iid"]) == (project, mr["iid"])]
        pipe = next((pipe for pipe in mine if pipe["sha"] == seen["sha"]), None)
        if pipe is None:
            for old in mine:
                if self.step(old)["status"] not in gitlab.ENDED:
                    old["script"], old["reads"] = ["canceled"], 0
            pipe = {"id": 100 + len(self.pipelines), "project": project, "iid": mr["iid"],
                    "sha": seen["sha"], "reads": 0,
                    "script": list(self.script.get(project, ["success"]))}
            self.pipelines[pipe["id"]] = pipe
        elif read:
            pipe["reads"] += 1
        seen["head_pipeline"] = {"id": pipe["id"], "sha": pipe["sha"],
                                 "status": self.step(pipe)["status"],
                                 "web_url": "http://gitlab.example/%s/-/pipelines/%d" % (project, pipe["id"])}
        seen["detailed_merge_status"] = self.judged(project, mr, seen) if read else "unchecked"
        if self.says_who:
            # Its word on the one who asks, beside its word on the merge request.
            seen["user"] = {"can_merge": project not in self.cannot
                            and self.lets(project, mr["target_branch"])}
        return seen

    def merge(self, project, mr, body):
        """Merge a merge request, for real, as a GitLab would — or say why not, with its
        number: 405 for one it cannot merge, 409 for a head that is not the commit named, 401
        where no rule lets a Maintainer merge."""
        seen = self.view(project, mr, read=False)
        if mr["state"] != "opened" or seen["draft"]:
            return 405, {"message": "405 Method Not Allowed"}
        if (body or {}).get("sha") != seen["sha"]:
            return 409, {"message": "SHA does not match HEAD of source branch: %s" % seen["sha"]}
        if not self.lets(project, mr["target_branch"]) or project in self.cannot:
            return 401, {"message": "401 Unauthorized"}
        if self.judged(project, mr, seen) != "mergeable" or (body or {}).get("squash"):
            return 405, {"message": "405 Method Not Allowed"}
        how = ["merge", "--quiet", "--ff-only", seen["sha"]] if self.method[project] == "ff" else \
            ["merge", "--quiet", "--no-ff", "-m", "Merge branch 'press/update' into 'main'", seen["sha"]]
        if self.git(project, *how).returncode != 0:
            return 405, {"message": "405 Method Not Allowed"}
        mr.update(state="merged", merged_sha=seen["sha"])
        if (body or {}).get("should_remove_source_branch"):
            self.git(project, "branch", "--quiet", "-D", mr["source_branch"])
        return 200, self.view(project, mr, read=False)

    def answer(self, method, path, token, body):
        found = re.match(r"^/api/v4/projects/([^/]+)(/.*)?$", path)
        if not found:
            return 404, {"message": "404 Not Found"}
        project, rest = urllib.parse.unquote(found.group(1)), found.group(2) or ""
        self.calls.append((method, project, rest))
        if method != "GET":
            self.sent.append((method, project, rest, body))
        for hook in list(self.hooks):
            said = hook(method, project, rest, body)
            if said is not None:
                return said
        if project not in self.homes or token != self.tokens[project]:
            # GitLab answers a project a token may not see as one that is not there.
            return (401, {"message": "401 Unauthorized"}) if project in self.homes \
                else (404, {"message": "404 Project Not Found"})
        route, _, query = rest.partition("?")
        asked = dict(urllib.parse.parse_qsl(query))
        mrs = self.requests[project]
        if route == "" and method == "GET":
            return 200, {"path_with_namespace": project, "merge_method": self.method[project],
                         "squash_option": "default_on"}
        if route == "/protected_branches" and method == "GET":
            return 200, self.rules[project]
        if route == "/protected_branches" and method == "POST":
            if any(rule["name"] == body["name"] for rule in self.rules[project]):
                return 409, {"message": "Protected branch '%s' already exists" % body["name"]}
            if not self.lets(project, "any-branch"):
                return 403, {"message": "403 Forbidden"}
            made = self.rule(body["name"], body["push_access_level"], body["merge_access_level"],
                             allow_force_push=body.get("allow_force_push", False))
            self.rules[project].append(made)
            return 201, made
        found = re.match(r"^/protected_branches/(.+)$", route)
        if found and method == "DELETE":
            name = urllib.parse.unquote(found.group(1))
            if not any(rule["name"] == name for rule in self.rules[project]):
                return 404, {"message": "404 Not found"}
            self.rules[project] = [rule for rule in self.rules[project] if rule["name"] != name]
            return 204, None
        found = re.match(r"^/merge_requests/(\d+)/merge$", route)
        if found and method == "PUT":
            mr = next((mr for mr in mrs if mr["iid"] == int(found.group(1))), None)
            return (404, {"message": "404 Not found"}) if mr is None else self.merge(project, mr, body)
        if route == "/merge_requests" and method == "GET":
            return 200, [self.view(project, mr, read=False) for mr in mrs
                         if mr["state"] == asked.get("state", mr["state"])
                         and mr["source_branch"] == asked.get("source_branch", mr["source_branch"])
                         and mr["target_branch"] == asked.get("target_branch", mr["target_branch"])]
        if route == "/merge_requests" and method == "POST":
            if any(mr["state"] == "opened" and mr["source_branch"] == body["source_branch"]
                   for mr in mrs):
                return 409, {"message": ["Another open merge request already exists for this "
                                         "source branch: !%d" % mrs[-1]["iid"]]}
            if self.head(project, body["source_branch"]) is None:
                return 400, {"message": {"source_branch": ["is invalid"]}}
            mr = dict(body, iid=len(mrs) + 1, state="opened",
                      web_url="http://gitlab.example/%s/-/merge_requests/%d" % (project, len(mrs) + 1))
            mrs.append(mr)
            return 201, self.view(project, mr, read=False)
        found = re.match(r"^/merge_requests/(\d+)$", route)
        if found:
            mr = next((mr for mr in mrs if mr["iid"] == int(found.group(1))), None)
            if mr is None:
                return 404, {"message": "404 Not found"}
            if method == "PUT":
                if (body or {}).get("state_event") == "close":
                    mr["state"] = "closed"
                if "title" in (body or {}):
                    mr["title"] = body["title"]
                return 200, self.view(project, mr, read=False)
            return 200, self.view(project, mr)
        found = re.match(r"^/repository/branches/(.+)$", route)
        if found and method == "GET":
            branch = urllib.parse.unquote(found.group(1))
            if self.head(project, branch) is None:
                return 404, {"message": "404 Branch Not Found"}
            return 200, {"name": branch, "commit": {"id": self.head(project, branch)},
                         "protected": any(gitlab.covers(rule["name"], branch)
                                          for rule in self.rules[project])}
        if found and method == "DELETE":
            branch = urllib.parse.unquote(found.group(1))
            if self.head(project, branch) is None:
                return 404, {"message": "404 Branch Not Found"}
            subprocess.run(["git", "branch", "--quiet", "-D", branch], cwd=self.homes[project],
                           env=self.env, check=True, capture_output=True)
            return 204, None
        if route == "/pipelines" and method == "GET":
            # The pipelines of one commit on one branch: made when the commit is that
            # branch's tip, as GitLab makes one for a push — and read once more at each ask.
            sha, ref = asked.get("sha"), asked.get("ref")
            steps = self.main_script.get(project, ["success"])
            if not sha or not ref or steps is None or self.head(project, ref) != sha:
                return 200, []
            pipe = next((pipe for pipe in self.pipelines.values()
                         if (pipe["project"], pipe.get("ref"), pipe["sha"]) == (project, ref, sha)), None)
            if pipe is None:
                pipe = {"id": 500 + len(self.pipelines), "project": project, "iid": None,
                        "ref": ref, "sha": sha, "reads": 0, "script": list(steps)}
                self.pipelines[pipe["id"]] = pipe
            else:
                pipe["reads"] += 1
            return 200, [{"id": pipe["id"], "sha": sha, "ref": ref,
                          "status": self.step(pipe)["status"],
                          "web_url": "http://gitlab.example/%s/-/pipelines/%d" % (project, pipe["id"])}]
        found = re.match(r"^/pipelines/(\d+)/(jobs|cancel)$", route)
        if found and int(found.group(1)) in self.pipelines:
            pipe = self.pipelines[int(found.group(1))]
            if found.group(2) == "cancel":
                if self.step(pipe)["status"] not in gitlab.ENDED:
                    pipe["script"], pipe["reads"] = ["canceled"], 0
                return 200, {"id": pipe["id"], "status": self.step(pipe)["status"]}
            step = self.step(pipe)
            return 200, step.get("jobs", [{"id": pipe["id"] * 10, "name": "flake-check",
                                           "status": step["status"], "allow_failure": False}])
        return 404, {"message": "404 Not Found"}

    # -- what a test asks of it ------------------------------------------------------------

    def open(self, project):
        return [mr for mr in self.requests[project] if mr["state"] == "opened"]

    def asked(self, method, project=None, rest=None):
        """The calls it took of one kind, as their paths under the project."""
        return [r for m, p, r in self.calls if m == method and project in (None, p)
                and (rest is None or re.search(rest, r))]

    def status_of(self, pipeline):
        return self.step(self.pipelines[pipeline])["status"]

    def stands(self, project):
        """A project's rules, as one comparable line each: name, who pushes, who merges."""
        return sorted(({"name": rule["name"],
                        "push": [entry["access_level"] for entry in rule["push_access_levels"]],
                        "merge": [entry["access_level"] for entry in rule["merge_access_levels"]]}
                       for rule in self.rules[project]), key=lambda rule: rule["name"])


def rec_commit(rig, name):
    """The commit a run took for a repo, read off its newest record."""
    return rig.record2()["repos"][name]["commit"]


class Rig(part1.Rig):
    """Part 1's rig — two repos, three boxes — with a pin's file and a lock of many lines on
    both repos' `main`, and what part 2 adds: its own starts, runs and reads, and a GitLab
    for the two repos, each with a token of its own that merges."""

    def __init__(self, tmp):
        super().__init__(tmp)
        for name in ("one", "two"):
            self.land(name, {"pins/sidecar.nix": pin_file(), "flake.lock": lock_text()}, "a pin")
            with open(os.path.join(tmp, "merge-" + name), "w") as f:
                f.write("the-token-that-merges-in-%s\n" % name)
        self.gitlab = FakeGitlab({"group/" + name: self.url(name) for name in ("one", "two")},
                                 {"group/" + name: "the-token-that-merges-in-%s" % name
                                  for name in ("one", "two")}, self.env,
                                 {"group/" + name: part1.OPEN[name] for name in ("one", "two")})

    def default(self):
        roster = super().default()
        for name, repo in roster["repos"].items():
            repo.update(api=self.gitlab.url, merge_token_file=os.path.join(self.tmp, "merge-" + name))
        return roster

    def gates(self, **change):
        """A roster's `gates` with some of it changed: a test's own bounds."""
        return dict(part1.GATES, **change)

    def heads(self, name):
        """The branches a repo's home holds."""
        return self.git("for-each-ref", "--format=%(refname:short)", "refs/heads/",
                        cwd=self.url(name)).split()

    def station(self, which, run_id=None):
        return {act["id"]: act for act in self.record2(run_id)["walk"]}[which]

    def land(self, name, files, text="a landing"):
        """A landing on a repo's `main`, at its home: these files, as one commit."""
        work = self.url(name)
        for path, body in files.items():
            full = os.path.join(work, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(body)
        self.git("add", "-A", cwd=work)
        self.git("commit", "--quiet", "-m", text, cwd=work)
        self.tips[name] = self.git("rev-parse", "HEAD", cwd=work)
        return self.tips[name]

    def prepared(self, moving=True):
        """Part 1, run once: an update that moves nixpkgs in both repos and the pin in `one`
        — or, with `moving` false, one that moves nothing. Returns its record."""
        if moving:
            self.plan(tips={part1.NIXPKGS: NEW_NIXPKGS},
                      pins={"write": {"one": {"pins/sidecar.nix": pin_file("0.83.0")}},
                            "say": {"one": {"suffix": "; sidecar 0.82.0 → 0.83.0",
                                            "suffix_compact": "; sidecar",
                                            "lines": ["sidecar 0.82.0 → 0.83.0"]}},
                            "subjects": [{"key": "sidecar", "outcome": "moved"}]})
        p = self.start()
        if p.returncode != 0 or self.record()["outcome"] != "prepared":
            raise AssertionError("part 1 did not prepare an update: %s" % (p.stdout + p.stderr))
        self.plan()
        return self.record()

    def stage(self, update="newest", roster=None, args=None):
        if args is None:
            args = ["--roster", roster or self.roster(), "--update", update]
        return subprocess.run([sys.executable, STAGE] + args, env=self.env, capture_output=True,
                              text=True, timeout=120)

    def spawn_stage(self, update="newest", roster=None, in_a_finalizer=False):
        """A run in flight. `in_a_finalizer`: started so that its stop lands in a finalizer
        once `self.trigger` exists (part1.IN_A_FINALIZER)."""
        how = [self.in_a_finalizer, self.trigger] if in_a_finalizer else []
        return subprocess.Popen([sys.executable] + how + [STAGE, "--roster", roster or self.roster(),
                                                          "--update", update],
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)

    def merging(self, **change):
        """A roster that lets a run walk through its merge, as a drill's does."""
        return self.roster(through="merge", **change)

    def staging(self, **change):
        """A roster that lets a run walk the whole part: the merge, then every box's stage."""
        return self.roster(through="stage", **change)

    def whole(self, **change):
        """Part 2, on a roster that lets it walk to its last station."""
        return self.stage(roster=self.staging(**change))

    def says(self, box, *answers):
        """What a box's lane answers from now on: one answer per ask, the last for good."""
        with open(os.path.join(self.lanes, box), "w") as f:
            f.write("\n---\n".join(answers))

    def away(self, box):
        """A box whose lane does not answer: no file, which the stand-in takes for ssh's 255."""
        path = os.path.join(self.lanes, box)
        if os.path.exists(path):
            os.remove(path)

    def asks(self, box=None):
        """How often the lanes were asked — one box's, or each box's."""
        path = os.path.join(self.lanes, "asks.log")
        asked = []
        if os.path.exists(path):
            with open(path) as f:
                asked = f.read().split()
        return asked.count(box) if box else {name: asked.count(name) for name in sorted(set(asked))}

    def update_of(self, prep):
        """What an update holds each box to while every `main` stands where it was prepared:
        {box: (its repo's commit, its system)}, read off part 1's record — part 2 takes that
        very commit, and the same commit builds the same system."""
        return {name: (prep["repos"][box["repo"]]["commit"], box["system"])
                for name, box in prep["boxes"].items()}

    def staged_text(self, prep, box, **said):
        """What a box's lane says once it staged the update: the commit, msa2's system for it,
        and that system as its next boot."""
        commit, system = self.update_of(prep)[box]
        return lane_text(box, **dict(dict(staged=commit, staged_top=system, profile=system), **said))

    def booted_text(self, prep, box, **said):
        """What a box's lane says once it booted the update and its next tick recorded it."""
        commit, system = self.update_of(prep)[box]
        return lane_text(box, **dict(dict(booted=system, profile=system, applied=commit,
                                          boot_id="boot-2-of-" + box), **said))

    def all_stage(self, prep, **other):
        """Every box staged the update — but the ones a test answers for otherwise."""
        for box in ("a", "b", "c"):
            answers = other.get(box, self.staged_text(prep, box))
            self.says(box, *(answers if isinstance(answers, (list, tuple)) else [answers]))

    def boxes_cmd(self, roster=None):
        return subprocess.run([sys.executable, STAGE, "--roster", roster or self.staging(), "--boxes"],
                              env=self.env, capture_output=True, text=True, timeout=120)

    def lift_whole(self, *more, roster=None):
        return subprocess.run([sys.executable, STAGE, "--roster", roster or self.staging(), "--lift",
                               *more], env=self.env, capture_output=True, text=True, timeout=120)

    def merge(self, **change):
        """Part 2, on a roster that lets it merge."""
        return self.stage(roster=self.merging(**change))

    def lift(self, roster=None):
        return subprocess.run([sys.executable, STAGE, "--roster", roster or self.merging(), "--lift"],
                              env=self.env, capture_output=True, text=True, timeout=120)

    def stands(self):
        """Where the press stands, as its file has it — nothing, while no part has written it."""
        path = os.path.join(self.state, "stands.json")
        if not os.path.exists(path):
            return {}
        with open(path) as f:
            return json.load(f)

    def seed(self, **stands):
        """Where the press stands, as msa2's module seeds it before any part writes it."""
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, "stands.json"), "w") as f:
            json.dump(dict({"schema": "press-stands/v1",
                            "live": {"at": "2026-11-09T00:27:50Z", "run": None, "by": "the old press"}},
                           **stands), f)

    def home_tip(self, name):
        return self.git("rev-parse", "refs/heads/main", cwd=self.url(name))

    def runs2(self):
        folder = os.path.join(self.state, "runs-2")
        return sorted(entry for entry in os.listdir(folder) if entry[:1].isdigit()) \
            if os.path.isdir(folder) else []

    def record2(self, run_id=None):
        with open(os.path.join(self.state, "runs-2", run_id or self.runs2()[-1], "record.json")) as f:
            return json.load(f)

    def status2(self):
        with open(os.path.join(self.state, "status-2.json")) as f:
            return json.load(f)

    def take(self, run_id=None):
        """The `take` station of a run's walk."""
        return {act["id"]: act for act in self.record2(run_id)["walk"]}["take"]

    def taken(self, name):
        return self.git("--git-dir", self.mirror(name), "for-each-ref",
                        "--format=%(refname) %(objectname)", "refs/taken/").splitlines()

    def builds_since(self, mark):
        """The systems built since a count of the stand-in's calls: (box, commit) each."""
        return [(call[2].split("#", 1)[1].split(".")[1], call[2].split("rev=")[1].split("#")[0])
                for call in self.calls_of()[mark:] if call[:2] == ["nix", "build"]]

    def entry(self):
        with open(os.path.join(self.state, "feed.json")) as f:
            return json.load(f)


class Suite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="press-stage-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.rig = Rig(self.tmp)
        self.addCleanup(self.rig.gitlab.close)

    def not_taken(self, p, *words):
        """A run that ended by itself with the update not taken: clean, and by name."""
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"]), ("not staged", False))
        for word in words:
            self.assertIn(word, " | ".join(rec["why"]))
        self.assertEqual(self.rig.take()["st"], "bad")
        return rec

    # -- main stands where the update was prepared ----------------------------------------

    def test_a_main_that_stands_is_part_1s_own_commit_and_its_own_systems(self):
        rig = self.rig
        was = rig.prepared()
        mark = len(rig.calls_of())
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual(rec["schema"], "press-stage/v5")
        # On a roster that has a run stop after its gates — msa2's own — the merge is never
        # reached, and the record says so: neither merged nor not, and the entry untouched.
        self.assertEqual((rec["through"], rec["merged"], rec["closed"], rec["entry"]),
                         ("gates", None, None, None))
        # Each station made what the next one takes, and the run stops there: never `staged`.
        self.assertEqual((rec["outcome"], rec["taken"], rec["gated"], rec["why"]),
                         ("not staged", True, True, [STOPS_HERE]))
        self.assertEqual((rec["rounds"], rec["turned"]), (1, []))
        self.assertEqual(rec["update"], {"run": was["id"], "asked": "newest", "prepared": was["ended"],
                                         "moves": 2, "held": 0})
        self.assertEqual(rec["build_lock"], {"waited_s": 0, "held_by": None, "had": True})
        for name in ("one", "two"):
            repo = rec["repos"][name]
            self.assertEqual((repo["read"], repo["base"], repo["moved"]), ("ok", rig.tips[name], False))
            self.assertEqual(repo["prepared"], {"base": was["repos"][name]["base"],
                                                "commit": was["repos"][name]["commit"]})
            # Part 1's own commit, hash for hash — kept by a ref of this run's own.
            self.assertEqual((repo["again"], repo["commit"], repo["again_reason"], repo["clash"]),
                             ("own", was["repos"][name]["commit"], None, None))
            self.assertEqual(repo["changed"], was["repos"][name]["changed"])
            self.assertEqual(rig.taken(name), ["refs/taken/%s %s" % (rec["id"], repo["commit"])])
        self.assertEqual(rec["repos"]["one"]["changed"], ["flake.lock", "pins/sidecar.nix"])
        run_dir = os.path.join(rig.state, "runs-2", rec["id"])
        for box in ("a", "b", "c"):
            entry = rec["boxes"][box]
            # The same commit gives the same system: the one part 1 built.
            self.assertEqual((entry["state"], entry["same"], entry["reason"]), ("built", True, None))
            self.assertEqual(entry["system"], was["boxes"][box]["system"])
            self.assertEqual(entry["prepared_system"], was["boxes"][box]["system"])
            self.assertEqual(os.path.realpath(os.path.join(run_dir, "systems", box)), entry["system"])
            self.assertTrue(os.path.getsize(os.path.join(run_dir, entry["log"])) > 0)
        # Every box is built once more, at exactly the commit that was taken, in the roster's
        # order — and nothing is decided again: no tip is asked, no lock written, no pin walked.
        self.assertEqual(rig.builds_since(mark),
                         [("a", rec["repos"]["one"]["commit"]), ("b", rec["repos"]["one"]["commit"]),
                          ("c", rec["repos"]["two"]["commit"])])
        self.assertEqual([call[:2] for call in rig.calls_of()[mark:]], [["nix", "build"]] * 3)
        for call in rig.calls_of()[mark:]:
            self.assertIn("--no-update-lock-file", call)
        # The walk: `take` and `gates` are done and say what they did; the stations that are
        # not built wait.
        self.assertEqual([(act["id"], act["st"]) for act in rec["walk"]],
                         [("take", "done"), ("gates", "done"), ("merge", "wait"),
                          ("stage-a", "wait"), ("stage-b", "wait"), ("stage-c", "wait")])
        take = rig.take()
        self.assertEqual((take["k"], take["n"], take["did"]),
                         (3, 3, "3 built"))
        self.assertNotIn("doing", take)
        # The run's sentence: which update and, at its end, how it ended.
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — gated: 2 gates green"
                         % was["id"])
        self.assertIn("run %s: started — taking the update of run %s: 2 moves, prepared at %s, kept in"
                      % (rec["id"], was["id"], was["ended"]), p.stdout)
        self.assertIn("run %s: not staged, the update taken and gated — " % rec["id"], p.stdout)
        self.assertIn("[press-stage] one: part 1's own commit", p.stdout)
        self.assertNotIn("[press-prepare]", p.stdout)
        # Part 2's status, in part 1's shape, with the update the run carries and its walk.
        status = rig.status2()
        this = {"id": rec["id"], "started": rec["started"], "ended": rec["ended"],
                "outcome": "not staged", "why": [STOPS_HERE],
                "update": {"prepared": was["ended"], "staged": None, "live": None}}
        self.assertEqual((status["schema"], status["newest"], status["finished"]),
                         ("press-status/v1", this, this))
        self.assertEqual((status["staged"], status["prepared"], status["process"]), (None, None, None))
        self.assertEqual(status["walk"], {"run": rec["id"], "point": "gates", "acts": rec["walk"],
                                          "detail": rec["detail"]})
        # The entry on the hub's feed: this run, as one that did not make its part's product;
        # part 1 would start again, and part 2's row would not: its own check would start,
        # and the roster's word, which the module hands every program and this rig does not,
        # is not there (feed.py, PART 2'S ANSWER).
        entry = rig.entry()
        self.assertEqual((entry["run"]["part"], entry["run"]["id"], entry["run"]["outcome"],
                          entry["run"]["ok"]), (2, rec["id"], "not staged", False))
        self.assertEqual(entry["run"]["update"], this["update"])
        self.assertEqual((entry["run"]["point"], entry["run"]["detail"]), ("gates", rec["detail"]))
        self.assertEqual([(part["live"], part["why"]) for part in entry["parts"][:2]],
                         [(True, None), (False, feed.THROUGH_UNREAD)])
        self.assertEqual(entry["parts"][1]["last"], {"at": rec["ended"], "outcome": "not staged"})
        self.assertEqual((entry["stands"]["prepared"]["run"], entry["stands"]["main"], entry["unread"]),
                         (was["id"], "open", None))
        # Part 1's own runs and its status are as they were: neither program lists the other's.
        self.assertEqual(rig.runs(), [was["id"]])
        self.assertEqual(rig.status()["prepared"]["id"], was["id"])
        self.assertEqual([e for e in os.listdir(rig.state) if e.endswith(".tmp")], [])

    def test_an_update_that_is_named_is_the_one_that_is_taken(self):
        rig = self.rig
        older = rig.prepared(moving=False)
        time.sleep(1.1)  # a run is named by its second
        newer = rig.prepared()
        p = rig.stage(older["id"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["update"]["run"], rec["update"]["asked"], rec["update"]["moves"]),
                         (older["id"], older["id"], 0))
        self.assertEqual(rec["repos"]["one"]["commit"], older["repos"]["one"]["commit"])
        self.assertNotEqual(rec["repos"]["one"]["commit"], newer["repos"]["one"]["commit"])
        self.assertEqual(rec["taken"], True)
        self.assertTrue(rec["detail"].startswith("the update of run %s: 0 moves — gated" % older["id"]))

    # -- main has moved --------------------------------------------------------------------

    def landings(self):
        """Landings that leave what the update moves alone: a file of their own, another
        line of the file the pin is in, and another input of the lock."""
        rig = self.rig
        rig.land("one", {"docs/notes.md": "a note\n"}, "docs: a note")
        rig.land("one", {"pins/sidecar.nix": pin_file(L2="# line 2, changed by a landing"),
                         "flake.lock": lock_text(**{"estate-lib": part1.NEW_ESTATE_LIB})},
                 "a landing beside the update")
        return rig.tips["one"]

    def test_a_main_that_moved_takes_the_same_moves_on_its_new_tip(self):
        rig = self.rig
        was = rig.prepared()
        tip = self.landings()
        mark = len(rig.calls_of())
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"], rec["gated"], rec["why"]),
                         ("not staged", True, True, [STOPS_HERE]))
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["base"], one["moved"], one["again"]), (tip, True, "made"))
        self.assertEqual((two["moved"], two["again"], two["commit"]),
                         (False, "own", was["repos"]["two"]["commit"]))
        commit, before = one["commit"], was["repos"]["one"]["commit"]
        self.assertNotEqual(commit, before)
        # A commit of its own on today's tip: part 1's message byte for byte, the roster's
        # committer, and the date of the tip it sits on.
        self.assertEqual(rig.in_mirror("one", "rev-parse", commit + "^"), tip)
        self.assertEqual(rig.in_mirror("one", "cat-file", "commit", commit).split("\n\n", 1)[1],
                         rig.in_mirror("one", "cat-file", "commit", before).split("\n\n", 1)[1])
        self.assertIn(MARKER, rig.in_mirror("one", "log", "-1", "--format=%B", commit).splitlines())
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%an <%ae> %cn <%ce>", commit),
                         "the press <press@example.org> the press <press@example.org>")
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%at %ct", commit),
                         " ".join([rig.in_mirror("one", "log", "-1", "--format=%ct", tip)] * 2))
        # It changes the files the prepared commit changed, and what the landings did stands:
        # their file, their line beside the pin's, their input beside the update's.
        self.assertEqual(one["changed"], ["flake.lock", "pins/sidecar.nix"])
        self.assertEqual(rig.changed_by("one", commit), ["flake.lock", "pins/sidecar.nix"])
        self.assertEqual(rig.in_mirror("one", "show", commit + ":pins/sidecar.nix") + "\n",
                         pin_file("0.83.0", L2="# line 2, changed by a landing"))
        self.assertEqual(rig.in_mirror("one", "show", commit + ":docs/notes.md"), "a note")
        lock = rig.lock_at("one", commit)
        self.assertEqual((lock["nixpkgs"], lock["estate-lib"]), (NEW_NIXPKGS, part1.NEW_ESTATE_LIB))
        self.assertEqual(rig.taken("one"), ["refs/taken/%s %s" % (rec["id"], commit)])
        # The boxes of the repo that moved are built from the commit made again and are
        # other systems; the box of the repo that stood is part 1's.
        self.assertEqual(rig.builds_since(mark), [("a", commit), ("b", commit),
                                                 ("c", two["commit"])])
        for box in ("a", "b"):
            self.assertEqual((rec["boxes"][box]["state"], rec["boxes"][box]["same"]), ("built", False))
            self.assertNotEqual(rec["boxes"][box]["system"], was["boxes"][box]["system"])
        self.assertEqual((rec["boxes"]["c"]["state"], rec["boxes"]["c"]["same"]), ("built", True))
        self.assertEqual(rig.take()["did"], "3 built")
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — gated: 2 gates green, made "
                                        "again on today's main in one" % was["id"])
        self.assertIn("one: the same moves on today's main — its commit is %s" % commit[:12], p.stdout)
        # Nothing was decided again, and nothing of the run is left at the repos' homes.
        self.assertEqual([call[:2] for call in rig.calls_of()[mark:]], [["nix", "build"]] * 3)
        self.assertEqual(rig.git("rev-parse", "HEAD", cwd=rig.url("one")), tip)
        self.assertEqual(rig.git("for-each-ref", "--format=%(refname)", cwd=rig.url("one")),
                         "refs/heads/main")
        # The same update on the same main is the same commit, whoever makes it and whenever.
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record2()["repos"]["one"]["commit"], commit)
        self.assertEqual(len(rig.runs2()), 2)

    def test_an_update_that_moves_nothing_is_an_empty_commit_on_todays_tip(self):
        rig = self.rig
        was = rig.prepared(moving=False)
        self.assertEqual(was["repos"]["one"]["changed"], [])
        tip = rig.land("one", {"docs/notes.md": "a note\n"})
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        one = rig.record2()["repos"]["one"]
        self.assertEqual((one["again"], one["changed"]), ("made", []))
        self.assertEqual(rig.in_mirror("one", "rev-parse", one["commit"] + "^{tree}"),
                         rig.in_mirror("one", "rev-parse", tip + "^{tree}"))
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%B", one["commit"]),
                         "press: nothing moved in this repo\n\n" + MARKER)
        self.assertEqual(rig.record2()["taken"], True)

    # -- a landing changed what the update moves --------------------------------------------

    def test_a_landing_that_changed_the_very_lines_is_a_clash_and_the_file_is_named(self):
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": pin_file("0.82.9")}, "the pin, by hand")
        rig.land("two", {"flake.lock": lock_text(nixpkgs="d" * 40)}, "nixpkgs, by hand")
        mark = len(rig.calls_of())
        p = rig.stage()
        rec = self.not_taken(p, "one: a landing changed the lines the update moves in pins/sidecar.nix",
                             "two: a landing changed the lines the update moves in flake.lock",
                             "this prepared update is refused, and a new one has to be prepared")
        # Every clash is named before anything is built, and nothing is built from a part.
        for name, files in (("one", ["pins/sidecar.nix"]), ("two", ["flake.lock"])):
            repo = rec["repos"][name]
            self.assertEqual((repo["again"], repo["clash"], repo["commit"]), ("clash", files, None))
            self.assertEqual(rig.taken(name), [])
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual([entry["state"] for entry in rec["boxes"].values()], ["pending"] * 3)
        self.assertEqual(rig.take()["failed"], "a clash in one, two")
        # The wall says the run's sentence in place of its reasons: they are in it.
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — not taken: %s"
                         % (rec["update"]["run"], " · ".join(rec["why"])))
        self.assertIn("one: a landing changed the lines the update moves in pins/sidecar.nix",
                      rig.entry()["run"]["detail"])
        self.assertIn("one: refused — a landing changed the lines the update moves in "
                      "pins/sidecar.nix", p.stdout)
        entry = rig.entry()
        self.assertEqual((entry["run"]["ok"], entry["run"]["point"]), (False, "take"))
        self.assertEqual(entry["parts"][0]["live"], True)

    def test_a_landing_that_made_one_of_the_updates_changes_itself_is_a_clash_too(self):
        # git merges two sides that made the same change without a word. The update would
        # then no longer move what its record says it moves: held to the lines, and refused.
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": pin_file("0.83.0")}, "the pin, by hand, to the same")
        mark = len(rig.calls_of())
        rec = self.not_taken(rig.stage(), "one: on today's main the update would no longer change "
                                          "what it changed when it was prepared, in pins/sidecar.nix: "
                                          "a landing made part of the same change",
                             "this prepared update is refused")
        self.assertEqual((rec["repos"]["one"]["again"], rec["repos"]["one"]["clash"]),
                         ("clash", ["pins/sidecar.nix"]))
        self.assertEqual(rec["repos"]["two"]["again"], "own")
        self.assertEqual(rig.calls_of()[mark:], [])

    def test_a_landing_that_changed_the_file_beside_the_updates_lines_is_held_to_the_lines(self):
        # The line right under the pin's: git may still put the two changes together, and then
        # what the update changes on today's main is read line by line, not taken on trust.
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": pin_file(**{"L%d" % (PIN_AT + 3): "# three lines below"})})
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["taken"], rec["repos"]["one"]["again"]), (True, "made"))
        self.assertEqual(rig.in_mirror("one", "show", rec["repos"]["one"]["commit"] + ":pins/sidecar.nix")
                         + "\n", pin_file("0.83.0", **{"L%d" % (PIN_AT + 3): "# three lines below"}))

    def test_a_landing_that_moved_the_updates_lines_down_the_file_is_no_clash(self):
        # Two lines more at the head of the pin's file: the pin now stands two lines lower,
        # and the update still takes away and adds the very same lines.
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": "# a new head\n# of two lines\n" + pin_file()})
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["taken"], rec["repos"]["one"]["again"], rec["repos"]["one"]["clash"]),
                         (True, "made", None))
        self.assertEqual(rig.in_mirror("one", "show", rec["repos"]["one"]["commit"] + ":pins/sidecar.nix")
                         + "\n", "# a new head\n# of two lines\n" + pin_file("0.83.0"))

    def test_the_moves_are_held_file_by_file_and_line_by_line(self):
        # stage.py's own question, asked directly: is what a merge made the update's change?
        rig = self.rig
        was = rig.prepared()
        stage = load_stage()
        mirror = rig.mirror("one")
        base, commit = was["repos"]["one"]["base"], was["repos"]["one"]["commit"]
        names = stage.changed(mirror, base, commit)
        self.assertEqual(names, ["flake.lock", "pins/sidecar.nix"])
        self.assertEqual(stage.not_the_same(mirror, base, commit, base, commit, names), [])
        # A clash always says where: git's files, or that git named none.
        self.assertIn("in pins/sidecar.nix", stage.Clash(["pins/sidecar.nix"]).why)
        self.assertTrue(stage.Clash([]).why.endswith("in a file git did not name"))
        # A file no landing touched must simply be the prepared commit's: a tree on the very
        # main the update was prepared on, in which the pin stands at another value.
        rig.git("clone", "--quiet", rig.url("one"), os.path.join(self.tmp, "stand"))
        with open(os.path.join(self.tmp, "stand", "pins/sidecar.nix"), "w") as f:
            f.write(pin_file("0.84.0"))
        with open(os.path.join(self.tmp, "stand", "flake.lock"), "w") as f:
            f.write(rig.in_mirror("one", "show", commit + ":flake.lock") + "\n")
        rig.git("commit", "--quiet", "-am", "a tree", cwd=os.path.join(self.tmp, "stand"))
        stood = rig.git("rev-parse", "HEAD", cwd=os.path.join(self.tmp, "stand"))
        rig.in_mirror("one", "fetch", "--quiet", os.path.join(self.tmp, "stand"), stood)
        self.assertEqual(stage.not_the_same(mirror, base, commit, base, stood, names),
                         ["pins/sidecar.nix"])
        tip = self.landings()
        rig.in_mirror("one", "fetch", "--quiet", rig.url("one"), "+refs/heads/main:refs/heads/main")

        def tree_with(files):
            """A tree on today's tip in which these files hold this text."""
            work = os.path.join(self.tmp, "tree-work")
            shutil.rmtree(work, ignore_errors=True)
            rig.git("clone", "--quiet", rig.url("one"), work)
            for path, text in files.items():
                with open(os.path.join(work, path), "w") as f:
                    f.write(text)
            rig.git("add", "-A", cwd=work)
            rig.git("commit", "--quiet", "--allow-empty", "-m", "a tree", cwd=work)
            made = rig.git("rev-parse", "HEAD", cwd=work)
            rig.in_mirror("one", "fetch", "--quiet", work, made)
            return made

        moved_lock = rig.in_mirror("one", "show", commit + ":flake.lock") + "\n"
        landed_lock = json.loads(rig.in_mirror("one", "show", tip + ":flake.lock"))
        landed_lock["nodes"]["nixpkgs"] = json.loads(moved_lock)["nodes"]["nixpkgs"]
        good_lock = json.dumps(landed_lock, indent=2, sort_keys=True) + "\n"
        good_pin = pin_file("0.83.0", L2="# line 2, changed by a landing")
        good = tree_with({"flake.lock": good_lock, "pins/sidecar.nix": good_pin})
        self.assertEqual(stage.not_the_same(mirror, base, commit, tip, good, names), [])
        stage.lock_holds(mirror, base, commit, tip, good)
        # The pin moved to another value; the pin's file left as the landing had it; one more
        # line changed in it; a file the update never touched.
        for label, files, differ in (
                ("another value", {"pins/sidecar.nix": pin_file("0.84.0", L2="# line 2, changed by a landing")},
                 ["pins/sidecar.nix"]),
                ("a file left out", {"pins/sidecar.nix": pin_file(L2="# line 2, changed by a landing")},
                 ["pins/sidecar.nix"]),
                ("a line more", {"pins/sidecar.nix": pin_file("0.83.0", L2="# line 2, changed by a landing",
                                                                 L15="# and one more")},
                 ["pins/sidecar.nix"]),
                ("a file more", {"pins/sidecar.nix": good_pin, "docs/notes.md": "another note\n"},
                 ["docs/notes.md"])):
            with self.subTest(label):
                tree = tree_with(dict({"flake.lock": good_lock}, **files))
                self.assertEqual(stage.not_the_same(mirror, base, commit, tip, tree, names), differ)
        # The lock, read back by what it means: an input the update moves that stands
        # elsewhere, and one it does not move that no longer stands where today's main has it.
        for label, change, word in (
                ("the moved input elsewhere", {"nixpkgs": "e" * 40},
                 "holds nixpkgs at eeeeeeeeeeee, where the update moves it to %s" % NEW_NIXPKGS[:12]),
                ("the moved input not moved", {"nixpkgs": OLD_NIXPKGS},
                 "holds nixpkgs at %s, where the update moves it to" % OLD_NIXPKGS[:12]),
                ("another input moved", {"estate-lib": "f" * 40},
                 "holds estate-lib at ffffffffffff, where today's main has it at %s"
                 % part1.NEW_ESTATE_LIB[:12])):
            with self.subTest(label):
                lock = json.loads(good_lock)
                for name, rev in change.items():
                    lock["nodes"][name]["locked"]["rev"] = rev
                tree = tree_with({"flake.lock": json.dumps(lock, indent=2, sort_keys=True) + "\n",
                                  "pins/sidecar.nix": good_pin})
                with self.assertRaises(stage.Unmade) as caught:
                    stage.lock_holds(mirror, base, commit, tip, tree)
                self.assertIn(word, str(caught.exception))
        # A revision that is the update's, with a content hash that is not: Nix would take it
        # for as long as its store holds that content, so the read-back holds the whole entry.
        lock = json.loads(good_lock)
        lock["nodes"]["nixpkgs"]["locked"]["narHash"] = "sha256-" + "A" * 43 + "="
        tree = tree_with({"flake.lock": json.dumps(lock, indent=2, sort_keys=True) + "\n",
                          "pins/sidecar.nix": good_pin})
        with self.assertRaises(stage.Unmade) as caught:
            stage.lock_holds(mirror, base, commit, tip, tree)
        self.assertIn("holds nixpkgs at %s with another content hash, where the update moves it to %s"
                      % (NEW_NIXPKGS[:12], NEW_NIXPKGS[:12]), str(caught.exception))
        tree = tree_with({"flake.lock": "{ no lock", "pins/sidecar.nix": good_pin})
        with self.assertRaises(stage.Unmade) as caught:
            stage.lock_holds(mirror, base, commit, tip, tree)
        self.assertIn("a lock could not be read back", str(caught.exception))
        # A commit that is made again is read back so, each time: the read-back's word ends it.
        asked = []

        def no(*args):
            asked.append(args)
            raise stage.Unmade("the lock made again holds nothing it should")
        real, stage.lock_holds = stage.lock_holds, no
        try:
            with self.assertRaises(stage.Unmade):
                stage.take_commit(mirror, base, commit, tip, rig.default())
        finally:
            stage.lock_holds = real
        self.assertEqual([args[:4] for args in asked], [(mirror, base, commit, tip)])
        self.assertEqual(rig.in_mirror("one", "rev-parse", asked[0][4] + "^"), tip)
        made, own, files = stage.take_commit(mirror, base, commit, tip, rig.default())
        self.assertEqual((made, own, files), (asked[0][4], False, names))

    def test_a_change_that_is_not_one_of_lines_is_never_taken_for_the_same(self):
        # A file git reads as binary, which a landing touched too: its change cannot be held
        # line by line, so it is not believed to be the update's.
        rig = self.rig
        stage = load_stage()
        work = rig.url("one")

        def commit(files, text, mode=None):
            for path, body in files.items():
                with open(os.path.join(work, path), "wb") as f:
                    f.write(body)
                if mode:
                    os.chmod(os.path.join(work, path), mode)
            rig.git("add", "-A", cwd=work)
            rig.git("commit", "--quiet", "--allow-empty", "-m", text, cwd=work)
            return rig.git("rev-parse", "HEAD", cwd=work)

        base = commit({"blob.bin": b"\x00\x01one\x00"}, "a binary file")
        moved = commit({"blob.bin": b"\x00\x01two\x00"}, "the update's change")
        rig.git("reset", "--quiet", "--hard", base, cwd=work)
        tip = commit({"blob.bin": b"\x00\x01one\x00"}, "a landing: its mode", mode=0o755)
        tree = commit({"blob.bin": b"\x00\x01two\x00"}, "what a merge would make")
        mirror = os.path.join(self.tmp, "bare.git")
        rig.git("clone", "--quiet", "--bare", work, mirror)
        rig.git("--git-dir", mirror, "fetch", "--quiet", work, moved)
        self.assertEqual(stage.lines_changed(mirror, base, moved, "blob.bin"), None)
        self.assertEqual(stage.not_the_same(mirror, base, moved, tip, tree, ["blob.bin"]), ["blob.bin"])
        # The same file with no landing on it is simply the prepared commit's: the same.
        self.assertEqual(stage.not_the_same(mirror, base, moved, base, moved, ["blob.bin"]), [])
        # A question git could not answer is never an answer.
        with self.assertRaises(stage.Unmade) as caught:
            stage.changed(mirror, base, "0" * 39 + "1")
        self.assertIn("git diff-tree", str(caught.exception))

    # -- a commit that cannot be taken -------------------------------------------------------

    def doctored(self, was, **change):
        """Part 1's record of a run, with one repo's entry changed."""
        path = os.path.join(self.rig.state, "runs", was["id"], "record.json")
        rec = json.loads(json.dumps(was))
        rec["repos"]["one"].update(change)
        with open(path, "w") as f:
            json.dump(rec, f)

    def test_a_main_whose_history_was_rewritten_is_refused_by_name(self):
        rig = self.rig
        was = rig.prepared()
        work = rig.url("one")
        rig.git("commit", "--quiet", "--amend", "-m", "the same files, another commit", cwd=work)
        rig.tips["one"] = rig.git("rev-parse", "HEAD", cwd=work)
        mark = len(rig.calls_of())
        rec = self.not_taken(rig.stage(), "one: the update could not be put onto today's main",
                             "no longer holds the commit the update was prepared on (%s)"
                             % was["repos"]["one"]["base"][:12])
        self.assertEqual(rec["repos"]["one"]["again"], "unmade")
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual(rig.take()["failed"], "not made again: one")

    def test_a_commit_without_the_stage_marker_is_never_taken(self):
        # The line that makes a box stage a landing and not switch to it: a commit without it
        # would go live on every box at the merge. Held where every run passes, whether main
        # moved or not.
        rig = self.rig
        rig.prepared()
        roster = rig.roster(marker="Another-Marker: stage-only")
        rig.land("two", {"docs/notes.md": "a note\n"})
        mark = len(rig.calls_of())
        rec = self.not_taken(rig.stage(roster=roster), "does not carry the stage marker, "
                                                       "`Another-Marker: stage-only`")
        self.assertEqual([rec["repos"][name]["again"] for name in ("one", "two")], ["unmade"] * 2)
        self.assertEqual(rig.calls_of()[mark:], [])

    def test_a_commit_the_copy_does_not_hold_or_that_sits_elsewhere_is_said_by_name(self):
        rig = self.rig
        was = rig.prepared()
        self.doctored(was, commit="1" * 40)
        self.not_taken(rig.stage(), "msa2's copy of the repo does not hold the commit the update "
                                    "names (111111111111)")
        # Another commit of the same repo than the one the prepared commit sits on.
        self.doctored(was, base=rig.in_mirror("one", "rev-parse", was["repos"]["one"]["base"] + "^"))
        time.sleep(1.1)
        self.not_taken(rig.stage(), "does not sit on the main its record names")

    def test_a_repo_that_cannot_be_read_leaves_the_update_not_taken_and_nothing_built(self):
        rig = self.rig
        rig.prepared()
        repos = rig.default()["repos"]
        repos["two"]["url"] = os.path.join(self.tmp, "remotes", "nowhere")
        mark = len(rig.calls_of())
        p = rig.stage(roster=rig.roster(repos=repos))
        rec = self.not_taken(p, "two: unread — the fetch of main failed")
        self.assertEqual((rec["repos"]["one"]["read"], rec["repos"]["two"]["read"]), ("ok", "unread"))
        # An update is taken whole or not at all: the repo that was read gets no commit either.
        self.assertEqual(rec["repos"]["one"]["again"], "pending")
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual(rig.take()["failed"], "1 of 2 repos unread: two")
        self.assertIn("[press-stage] two: fetch failed", p.stdout)

    # -- the builds --------------------------------------------------------------------------

    def test_a_box_that_will_not_build_is_named_and_the_others_are_built(self):
        rig = self.rig
        rig.prepared()
        rig.plan(fail=["b"])
        p = rig.stage()
        rec = self.not_taken(p, "b: will not build — error: Cannot build")
        self.assertEqual([rec["boxes"][box]["state"] for box in ("a", "b", "c")],
                         ["built", "failed", "built"])
        take = rig.take()
        self.assertEqual((take["k"], take["n"], take["failed"]), (2, 3, "1 of 3 will not build: b"))
        self.assertIn("run %s: not staged, the update not taken" % rec["id"], p.stdout)

    def test_part_1s_own_commit_that_builds_another_system_is_a_fault_by_name(self):
        rig = self.rig
        was = rig.prepared()
        rig.plan(drift={"a": "something the commit does not hold"})
        rec = self.not_taken(rig.stage(), "a: part 1's own commit built another system here than "
                                          "run %s recorded" % was["id"])
        a = rec["boxes"]["a"]
        self.assertEqual((a["state"], a["same"], a["prepared_system"]),
                         ("failed", False, was["boxes"]["a"]["system"]))
        self.assertNotEqual(a["system"], a["prepared_system"])
        self.assertIn(a["system"], a["reason"])
        self.assertEqual([rec["boxes"][box]["state"] for box in ("b", "c")], ["built", "built"])

    # -- the gates: pushed, opened, read ---------------------------------------------------------

    def not_gated(self, p, *words):
        """A run that ended by itself with the update taken and not gated: clean, and by name."""
        self.assertEqual(p.returncode, 0)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"], rec["gated"]), ("not staged", True, False))
        for word in words:
            self.assertIn(word, " | ".join(rec["why"]))
        self.assertEqual(self.rig.station("gates")["st"], "bad")
        # The run's sentence says it too — and, between the two, where the commit was made again.
        self.assertRegex(rec["detail"], r" — taken(, made again on today's main in [a-z, ]+)?, "
                                        r"not gated: " + re.escape(" · ".join(rec["why"])) + "$")
        return rec

    def nothing_left(self):
        """Nothing of the press is open at the repos' homes, and no `main` has moved."""
        rig = self.rig
        for name in ("one", "two"):
            self.assertEqual(rig.heads(name), ["main"])
            self.assertEqual(rig.gitlab.open("group/" + name), [])
            self.assertEqual(rig.git("rev-parse", "main", cwd=rig.url(name)), rig.tips[name])

    def at_gates(self, doing="waiting for"):
        """Whether the run in flight stands at its gates and says so."""
        try:
            return self.rig.station("gates").get("doing", "").startswith(doing)
        except (IndexError, KeyError, OSError, ValueError):
            return False

    def test_every_repos_commit_is_pushed_a_merge_request_opened_and_its_gate_read(self):
        rig = self.rig
        was = rig.prepared()
        rig.land("two", {"docs/notes.md": "a note\n"})
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["taken"], rec["gated"], rec["rounds"], rec["turned"]), (True, True, 1, []))
        for at, name in enumerate(("one", "two")):
            repo, project = rec["repos"][name], "group/" + name
            # What was pushed is the commit `take` took: part 1's own, or the one made again.
            self.assertEqual(repo["pushed"], repo["commit"])
            self.assertIsInstance(repo["pushed_at"], int)
            (mr,) = rig.gitlab.requests[project]
            subject = rig.in_mirror(name, "log", "-1", "--format=%s", repo["commit"])
            self.assertEqual(repo["request"], {"iid": 1, "url": mr["web_url"], "title": subject})
            # One merge request into `main`, titled as the commit is, unsquashed — a squash is
            # another commit than msa2 built from — and its branch to go with its merge. A
            # DRAFT, from its opening to its closing: GitLab merges no draft, so no hand
            # lands the press's commit while its gate runs, and a run that stops at its
            # gates never takes the word away.
            self.assertEqual((mr["source_branch"], mr["target_branch"], mr["squash"],
                              mr["remove_source_branch"]), (BRANCH, "main", False, True))
            self.assertEqual((mr["title"], repo["ready"]), (DRAFT + subject, False))
            self.assertEqual(rig.gitlab.asked("PUT", project, "/merge$"), [])
            self.assertIn("in its run %s on msa2, for the update that run %s prepared: 2 moves."
                          % (rec["id"], was["id"]), mr["description"])
            self.assertIn("never a hand's", mr["description"])
            pipe = 100 + at
            self.assertEqual(repo["pipeline"], {"id": pipe, "status": "success", "url":
                                                "http://gitlab.example/%s/-/pipelines/%d" % (project, pipe)})
            self.assertEqual((repo["gate"], repo["gate_reason"], repo["swept"]),
                             ("green", "pipeline %d passed" % pipe, None))
            self.assertIsInstance(repo["gate_s"], int)
            # The run closed what it opened and deleted its branch: between runs nothing of
            # the press is open on a repo.
            self.assertEqual((mr["state"], repo["tidied"], repo["tidied_reason"]), ("closed", True, None))
            self.assertEqual(rig.gitlab.calls.count(("POST", project, "/merge_requests")), 1)
            self.assertIn("%s: pushed %s to %s and opened !1, as a draft — %s"
                          % (name, repo["commit"][:12], BRANCH, mr["web_url"]), p.stdout)
            self.assertIn("%s: its gate is green — pipeline %d passed" % (name, pipe), p.stdout)
            self.assertIn("%s: closed !1 and deleted %s" % (name, BRANCH), p.stdout)
        self.assertEqual(rec["repos"]["two"]["again"], "made")
        self.nothing_left()
        # No pipeline was cancelled: every gate had ended.
        self.assertEqual(rig.gitlab.asked("POST", rest="/cancel$"), [])
        gates = rig.station("gates")
        self.assertEqual((gates["st"], gates["k"], gates["n"], gates["did"]), ("done", 2, 2, "2 green"))
        self.assertNotIn("doing", gates)
        # Neither token reached a command line, the environment or what the program said.
        self.assertNotIn("the-token-that-merges", p.stdout + p.stderr)

    def test_an_update_that_moves_nothing_opens_a_merge_request_for_its_empty_commit(self):
        rig = self.rig
        rig.prepared(moving=False)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["gated"], rec["repos"]["one"]["changed"]), (True, []))
        (mr,) = rig.gitlab.requests["group/one"]
        self.assertEqual(mr["title"], DRAFT + "press: nothing moved in this repo")
        self.assertEqual(rec["detail"], "the update of run %s: 0 moves — gated: 2 gates green"
                         % rec["update"]["run"])
        self.nothing_left()

    def test_a_verdict_counts_for_the_commit_that_was_pushed_and_for_no_other(self):
        sha, old = "a" * 40, "b" * 40

        def mr(pipe_sha=sha, status="running", head=sha, state="opened"):
            return {"state": state, "sha": head,
                    "head_pipeline": None if pipe_sha is None else
                    {"id": 7, "sha": pipe_sha, "status": status}}
        job = {"id": 1, "name": "flake-check", "status": "running"}
        failed = {"id": 2, "name": "tasks-lint", "status": "failed"}
        cases = [
            ("green", "pipeline 7 passed", mr(status="success"), None),
            ("red", "pipeline 7 failed — tasks-lint", mr(status="failed"), [job, failed]),
            ("red", "pipeline 7 canceled", mr(status="canceled"), []),
            ("red", "pipeline 7 skipped", mr(status="skipped"), None),
            # A job that failed is the verdict while the others still run…
            ("red", "tasks-lint failed in pipeline 7, which still runs", mr(), [job, failed]),
            # …unless it may fail, or the runner lost it: GitLab runs that one again.
            ("wait", "pipeline 7 is running", mr(), [job, dict(failed, allow_failure=True)]),
            ("wait", "pipeline 7 is running",
             mr(), [job, dict(failed, failure_reason="runner_system_failure")]),
            ("wait", "pipeline 7 is pending", mr(status="pending"), None),
            ("wait", "pipeline 7 is manual", mr(status="manual"), None),
            # The old head's pipeline, still shown right after a push: never this commit's.
            ("wait", "no pipeline for the pushed commit yet", mr(pipe_sha=old, status="failed"), None),
            ("wait", "no pipeline for the pushed commit yet", mr(head=old, status="success"), None),
            ("wait", "no pipeline for the pushed commit yet", mr(pipe_sha=None), None),
            ("gone", "its merge request is merged, not open", mr(status="success", state="merged"), None),
            ("gone", "its merge request is closed, not open", mr(state="closed"), None),
        ]
        for want, words, seen, jobs in cases:
            with self.subTest(words=words, seen=seen):
                self.assertEqual(gitlab.verdict(seen, jobs, sha), (want, words))
        # Whether anything moved between two reads, and whether a job is at work.
        self.assertEqual(gitlab.trace(mr(), [job, failed], sha),
                         ((7, "running", ((1, "running"), (2, "failed"))), True))
        self.assertEqual(gitlab.trace(mr(status="pending"), [dict(job, status="pending")], sha),
                         ((7, "pending", ((1, "pending"),)), False))
        self.assertEqual(gitlab.trace(mr(pipe_sha=old), None, sha), ((None, None, ()), False))
        # What a GitLab said is one line, whatever it sent.
        self.assertEqual(gitlab.one_line('{"message": "401 Unauthorized"}'), "401 Unauthorized")
        self.assertEqual(gitlab.one_line('{"message": {"title": ["is too long"]}}'),
                         '{"title": ["is too long"]}')
        page = "<html>\n <body>\n  502 Bad Gateway\n" + "x" * 900
        self.assertEqual(len(gitlab.one_line(page)), 300)
        self.assertNotIn("\n", gitlab.one_line(page))
        # …an error that is no text among it: a refused connection once crashed a run here.
        self.assertEqual(gitlab.one_line(ConnectionRefusedError(111, "Connection refused")),
                         "[Errno 111] Connection refused")

    def test_a_red_gate_ends_the_run_with_nothing_merged_and_names_its_pipeline(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.script["group/one"] = ["running", "failed"]
        rig.gitlab.script["group/two"] = ["running"]
        p = rig.stage()
        rec = self.not_gated(p, "one: its gate is red — pipeline 100 failed — flake-check "
                                "(http://gitlab.example/group/one/-/pipelines/100)")
        self.assertEqual(len(rec["why"]), 1)
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["gate"], one["gate_reason"]), ("red", "pipeline 100 failed — flake-check"))
        # The other gate had not ended: it is not waited for, and its pipeline is cancelled —
        # nothing waits for it, and it would hold the lane and every landing behind it.
        self.assertEqual((two["gate"], two["gate_reason"]), ("waiting", "pipeline 101 is running"))
        self.assertEqual(rig.gitlab.asked("POST", rest="/cancel$"), ["/pipelines/101/cancel"])
        self.assertEqual(rig.gitlab.status_of(101), "canceled")
        gates = rig.station("gates")
        self.assertEqual((gates["k"], gates["n"], gates["failed"]), (0, 2, "red: one"))
        self.assertEqual((one["tidied"], two["tidied"]), (True, True))
        self.nothing_left()
        self.assertIn("run %s: not staged, the update taken, not gated — " % rec["id"], p.stdout)
        entry = rig.entry()
        self.assertEqual((entry["run"]["ok"], entry["run"]["point"]), (False, "gates"))

    def test_a_job_that_failed_reds_its_gate_while_the_pipeline_still_runs(self):
        rig = self.rig
        rig.prepared()
        at_work = {"id": 2, "name": "flake-check", "status": "running"}
        rig.gitlab.script["group/one"] = [
            "pending", {"status": "running", "jobs": [
                {"id": 1, "name": "tasks-lint", "status": "failed", "allow_failure": False}, at_work]}]
        # A job that may fail and one the runner lost are not the gate's verdict: read twice
        # while the pipeline runs, and the gate is green when it has passed.
        tolerated = {"status": "running", "jobs": [
            {"id": 3, "name": "advice", "status": "failed", "allow_failure": True},
            {"id": 4, "name": "lost", "status": "failed", "failure_reason": "runner_system_failure"},
            dict(at_work, id=5)]}
        rig.gitlab.script["group/two"] = [tolerated, tolerated, "success"]
        # (A pipeline is made when its merge request is opened, and each read of the gate is
        # one step on: the first read sees the second step.)
        rig.gitlab.script["group/one"].insert(1, "running")
        rec = self.not_gated(rig.stage(), "one: its gate is red — tasks-lint failed in pipeline "
                                          "100, which still runs")
        self.assertEqual((rec["repos"]["one"]["gate"], rec["repos"]["two"]["gate"]), ("red", "green"))
        self.assertEqual(rig.gitlab.asked("POST", rest="/cancel$"), ["/pipelines/100/cancel"])
        self.assertEqual(rig.station("gates")["k"], 1)
        # The jobs of the gate that passed were read while it ran, the tolerated failures among them.
        self.assertGreaterEqual(len(rig.gitlab.asked("GET", "group/two", "/pipelines/101/jobs")), 1)
        self.nothing_left()

    # -- a main that moves under the run -----------------------------------------------------------

    def when(self, method, project, rest, nth, then):
        """At the nth call of a kind the stand-in takes, do something — and let it answer."""
        seen = []

        def hook(m, p, r, _body):
            if (m, p) == (method, project) and re.search(rest, r):
                seen.append(r)
                if len(seen) == nth:
                    then()
        self.rig.gitlab.hooks.append(hook)

    def test_a_main_that_moves_under_a_gate_sends_the_run_back_to_take(self):
        rig = self.rig
        was = rig.prepared()
        rig.gitlab.script["group/one"] = ["running", "running", "running", "success"]
        landed = []
        self.when("GET", "group/one", r"^/merge_requests/1$", 2,
                  lambda: landed.append(rig.land("one", {"docs/notes.md": "a note\n"})))
        mark = len(rig.calls_of())
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((rec["taken"], rec["gated"], rec["rounds"]), (True, True, 2))
        (turn,) = rec["turned"]
        self.assertEqual({k: turn[k] for k in ("round", "repo", "from", "to", "where")},
                         {"round": 1, "repo": "one", "from": was["repos"]["one"]["base"],
                          "to": landed[0], "where": "under the gates"})
        # The update was taken again on the new tip — the same moves, made again and built
        # again — and pushed under the same merge request, whose new head got a pipeline of
        # its own; the old head's was replaced, and its verdict never read.
        self.assertEqual((one["base"], one["again"], one["pushed"]), (landed[0], "made", one["commit"]))
        self.assertEqual(rig.in_mirror("one", "rev-parse", one["commit"] + "^"), landed[0])
        self.assertEqual(rig.taken("one"), ["refs/taken/%s %s" % (rec["id"], one["commit"])])
        self.assertEqual((one["request"]["iid"], one["pipeline"]["id"], one["gate"]), (1, 102, "green"))
        self.assertEqual(rig.gitlab.status_of(100), "canceled")
        self.assertEqual(rig.gitlab.calls.count(("POST", "group/one", "/merge_requests")), 1)
        # The repo whose main stood keeps its commit, its merge request and its verdict.
        self.assertEqual((two["again"], two["pushed"], two["pipeline"]["id"], two["gate"]),
                         ("own", was["repos"]["two"]["commit"], 101, "green"))
        self.assertEqual(rig.gitlab.calls.count(("POST", "group/two", "/merge_requests")), 1)
        self.assertNotIn("two: pushed %s to %s, under" % (two["commit"][:12], BRANCH), p.stdout)
        self.assertEqual(p.stdout.count("two: its gate is green"), 1)
        # Every system was built in each round, at that round's commits.
        self.assertEqual(rig.builds_since(mark),
                         [("a", was["repos"]["one"]["commit"]), ("b", was["repos"]["one"]["commit"]),
                          ("c", two["commit"]),
                          ("a", one["commit"]), ("b", one["commit"]), ("c", two["commit"])])
        self.assertEqual([(act["id"], act["st"]) for act in rec["walk"]][:3],
                         [("take", "done"), ("gates", "done"), ("merge", "wait")])
        self.assertEqual(rig.station("gates")["did"], "2 green")
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — gated: 2 gates green, made "
                                        "again on today's main in one, main having moved under the "
                                        "run once" % was["id"])
        self.assertIn("one: main moved under the gates — it stands at %s" % landed[0][:12], p.stdout)
        self.assertIn("one: pushed %s to %s, under !1" % (one["commit"][:12], BRANCH), p.stdout)
        self.nothing_left()

    def test_a_gate_whose_main_has_moved_is_not_read_its_verdict_is_for_a_commit_that_cannot_land(self):
        rig = self.rig
        rig.prepared()
        # The gate would say red at the very read after its repo's main moved.
        rig.gitlab.script["group/one"] = ["running", "running", "failed"]
        rig.gitlab.script["group/two"] = ["running"]

        def land():
            rig.land("one", {"docs/notes.md": "a note\n"})
            rig.gitlab.script["group/one"] = ["success"]   # for the pipeline of the commit made again
            rig.gitlab.pipelines[101]["script"] = ["success"]
        self.when("GET", "group/one", r"^/merge_requests/1$", 1, land)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["gated"], rec["rounds"], len(rec["turned"])), (True, 2, 1))
        # The old head's pipeline was read once, while it ran, and never at its red end: the
        # merge request was asked once in each round, and once more as the run closed it.
        self.assertEqual(len(rig.gitlab.asked("GET", "group/one", r"^/merge_requests/1$")), 3)
        self.assertNotIn("its gate is red", p.stdout)

    def test_a_main_that_moved_while_the_systems_were_built_is_found_before_anything_is_pushed(self):
        rig = self.rig
        rig.prepared()
        rig.plan(sleep={"c": 2})
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.runs2() and rig.record2()["boxes"]["c"]["state"] == "building")
        tip = rig.land("two", {"docs/notes.md": "a note\n"})
        self.assertEqual(rig.gitlab.calls, [])
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, out)
        rec = rig.record2()
        self.assertEqual((rec["gated"], rec["rounds"]), (True, 2))
        self.assertEqual([(turn["repo"], turn["to"], turn["where"]) for turn in rec["turned"]],
                         [("two", tip, "before the push")])
        self.assertIn("two: main moved before the push", out)
        # Nothing was pushed for a tip that had moved: each repo got one push, in the second
        # round, and its one merge request.
        for name in ("one", "two"):
            self.assertEqual(rig.gitlab.calls.count(("POST", "group/" + name, "/merge_requests")), 1)
            self.assertEqual(rig.gitlab.requests["group/" + name][0]["iid"], 1)
        self.assertEqual(rec["repos"]["two"]["base"], tip)
        self.nothing_left()

    def test_a_main_that_cannot_be_read_again_before_the_push_ends_the_run_with_nothing_pushed(self):
        rig = self.rig
        rig.prepared()
        rig.plan(sleep={"c": 2})
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.runs2() and rig.record2()["boxes"]["c"]["state"] == "building")
        os.rename(rig.url("two"), rig.url("two") + ".away")
        out, _ = proc.communicate(timeout=60)
        os.rename(rig.url("two") + ".away", rig.url("two"))
        rec = self.not_gated(proc, "two: ", "main was not read again before the push, in 2 tries")
        self.assertIn("main was not read again; once more in 0 s (1/1)", out)
        self.assertEqual(rig.station("gates")["failed"], "main unread")
        self.assertEqual([rec["repos"][name]["pushed"] for name in ("one", "two")], [None, None])
        self.assertEqual(rig.gitlab.calls, [])
        self.nothing_left()

    def test_gates_that_are_all_green_do_not_count_while_a_main_is_unread(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]
        away = rig.url("two") + ".away"

        def green_and_gone():
            # The last gate turns green in the very read in which a home stops answering.
            os.rename(rig.url("two"), away)
            rig.gitlab.pipelines[100]["script"] = ["success"]
            threading.Timer(1.5, os.rename, (away, rig.url("two"))).start()
        self.when("GET", "group/one", r"^/merge_requests/1$", 2, green_and_gone)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["gated"], rec["rounds"]), (True, 1))
        # Not gated on a main nobody had read: waited for, said once, and read again.
        self.assertEqual(p.stdout.count("main: unread — two: "), 1)
        self.assertEqual(p.stdout.count("main: read again"), 1)
        self.assertLess(p.stdout.index("one: its gate is green"), p.stdout.index("main: read again"))

    def test_a_main_that_keeps_moving_ends_the_run_by_name_after_its_rounds(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]
        count = []

        def move(method, project, rest, _body):
            # At every second read of the gate: one more landing, in the repo that stood so far.
            if (method, project, rest) == ("GET", "group/two", "/merge_requests/1"):
                count.append(rest)
                if len(count) % 2 == 0 and len(rig.record2()["turned"]) == len(count) // 2 - 1:
                    rig.land("two", {"docs/notes-%d.md" % len(count): "a note\n"})
        rig.gitlab.script["group/two"] = ["running"]
        rig.gitlab.hooks.append(move)
        p = rig.stage()
        rec = self.not_gated(p, "main moved under the run 3 times, in two: the update was taken 3 "
                                "times and is not taken again — start it once main stands")
        self.assertEqual((rec["rounds"], [turn["round"] for turn in rec["turned"]]), (3, [1, 2, 3]))
        self.assertEqual(rig.station("gates")["failed"], "main kept moving")
        self.assertEqual(rig.station("take")["st"], "done")
        self.nothing_left()

    def test_a_round_that_does_not_get_msa2s_build_lock_again_leaves_the_update_not_taken(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]
        held = []

        def land_and_hold():
            rig.land("one", {"docs/notes.md": "a note\n"})
            held.append(self.hold_build_lock())
        self.when("GET", "group/one", r"^/merge_requests/1$", 2, land_and_hold)
        p = rig.stage(roster=rig.roster(build_wait_s=0))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        # The lock was free for the first round's builds and given back for its gates —
        # which is how the test's own hand could take it — and not had again for the second.
        self.assertEqual((rec["taken"], rec["gated"], rec["rounds"]), (False, False, 1))
        self.assertIn("msa2's build lock was not free after 0 s — held by nixcache-build, pid 4711",
                      rec["why"][0])
        self.assertEqual((rig.station("take")["st"], rig.station("take")["failed"]),
                         ("bad", "msa2's build lock was not had"))
        self.assertEqual(rig.station("gates")["st"], "wait")
        self.assertTrue(rec["detail"].endswith(" — not taken: " + rec["why"][0]))
        self.nothing_left()

    def test_msa2s_build_lock_is_given_back_while_a_run_waits_on_its_gates(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]
        proc = rig.spawn_stage()
        rig.wait_for(self.at_gates)
        fd = os.open(rig.build_lock, os.O_RDWR)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)   # raises while the run holds it
        fcntl.flock(fd, fcntl.LOCK_UN)
        # The press's own lock is the run's for as long as it lives.
        self.assertEqual(feed.ask(rig.state), 2)
        gates = rig.station("gates")
        self.assertEqual((gates["st"], gates["k"], gates["n"], gates["doing"]),
                         ("on", 1, 2, "waiting for one"))
        self.assertEqual(rig.entry()["run"]["point"], "gates")
        with rig.gitlab.lock:
            rig.gitlab.pipelines[100]["script"] = ["success"]
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, out)
        self.assertEqual(rig.record2()["gated"], True)

    # -- what a home or a GitLab will not do --------------------------------------------------------

    def test_a_push_a_home_refuses_leaves_the_update_not_gated_and_starts_no_other_gate(self):
        rig = self.rig
        rig.prepared()
        hook = os.path.join(rig.url("one"), ".git", "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write("#!/bin/sh\necho 'no pushes today' >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        rec = self.not_gated(rig.stage(), "one: its commit was not taken to its repo — its push was "
                                          "refused", "no pushes today")
        self.assertEqual((rec["repos"]["one"]["pushed"], rec["repos"]["one"]["request"]), (None, None))
        # A gate that cannot count is not started: the repo after it was not pushed.
        self.assertEqual((rec["repos"]["two"]["pushed"], rec["repos"]["two"]["gate"]), (None, "pending"))
        self.assertEqual(rig.gitlab.asked("POST"), [])
        self.assertEqual(rig.station("gates")["failed"], "not pushed: one")
        self.nothing_left()
        # The other way round — the first repo pushed and its gate started, the second refused
        # — the run ends before it has read a gate once, and the pipeline it never read is
        # cancelled all the same: its merge request is asked for it.
        os.remove(hook)
        hook = os.path.join(rig.url("two"), ".git", "hooks", "pre-receive")
        with open(hook, "w") as f:
            f.write("#!/bin/sh\necho 'no pushes today' >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        rig.gitlab.script["group/one"] = ["running"]
        time.sleep(1.1)
        rec = self.not_gated(rig.stage(), "two: its commit was not taken to its repo")
        one = rec["repos"]["one"]
        self.assertEqual((one["gate"], one["pipeline"], one["tidied"]), ("waiting", None, True))
        self.assertEqual(rig.gitlab.asked("POST", rest="/cancel$"), ["/pipelines/100/cancel"])
        self.assertEqual(rig.gitlab.status_of(100), "canceled")
        self.nothing_left()

    def test_a_token_a_gitlab_does_not_take_is_refused_once_and_by_name(self):
        rig = self.rig
        rig.prepared()
        with open(os.path.join(self.tmp, "merge-one"), "w") as f:
            f.write("a-token-of-yesterday\n")
        rec = self.not_gated(rig.stage(), "one: its commit was not taken to its repo — its GitLab "
                                          "refused — 401: 401 Unauthorized")
        # Asked once, and nothing pushed: what an earlier run left is asked for before the push.
        self.assertEqual(len(rig.gitlab.asked("GET", "group/one")), 1)
        self.assertEqual(rig.gitlab.asked("POST"), [])
        self.assertEqual(rec["repos"]["one"]["gate"], "pending")
        self.nothing_left()
        # A token that is not there at all is said the same way, and asks no GitLab anything.
        os.remove(os.path.join(self.tmp, "merge-one"))
        mark = len(rig.gitlab.calls)
        time.sleep(1.1)
        p = rig.stage()
        self.not_gated(p, "one: its commit was not taken to its repo — the token that merges was "
                          "not read on this box")
        self.assertEqual(rig.gitlab.calls[mark:], [])
        # No GitLab was asked, so none is said to have refused (drilled on msa2, 2026-11-17).
        self.assertNotIn("GitLab refused", p.stdout)

    def test_a_merge_request_gitlab_answers_400_is_opened_again_and_one_it_keeps_refusing_is_not(self):
        rig = self.rig
        rig.prepared()
        refuse = {"left": 2}

        def too_soon(method, project, rest, _body):
            if (method, project, rest) == ("POST", "group/one", "/merge_requests") and refuse["left"]:
                refuse["left"] -= 1
                return 400, {"message": {"source_branch": ["is invalid"]}}
        rig.gitlab.hooks.append(too_soon)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record2()["gated"], True)
        self.assertEqual(rig.gitlab.calls.count(("POST", "group/one", "/merge_requests")), 3)
        # Four tries, and the last 400 is the refusal — in GitLab's own words, one line of them.
        refuse["left"] = 99
        mark = len(rig.gitlab.calls)
        time.sleep(1.1)
        p = rig.stage()
        rec = self.not_gated(p, "one: its commit was not taken to its repo — its GitLab refused — "
                                "400: {\"source_branch\": [\"is invalid\"]}")
        self.assertEqual(rig.gitlab.calls[mark:].count(("POST", "group/one", "/merge_requests")), 4)
        # The branch it had pushed is deleted again, though no merge request came of it.
        one = rec["repos"]["one"]
        self.assertEqual((one["pushed"], one["request"], one["tidied"]), (one["commit"], None, True))
        self.assertEqual(one["gate"], "pending")
        self.assertIn("one: deleted %s" % BRANCH, p.stdout)
        self.nothing_left()

    def test_a_gitlab_that_does_not_answer_is_unread_and_waited_for_never_red(self):
        rig = self.rig
        rig.prepared()
        page = {"left": 3}

        def starting(method, project, rest, _body):
            if ((method, project) == ("GET", "group/one") and re.match(r"^/merge_requests/\d+$", rest)
                    and page["left"]):
                page["left"] -= 1
                return 502, "<html>\n<head><title>502 Bad Gateway</title></head>\n" + "<p>x</p>\n" * 60
        rig.gitlab.hooks.append(starting)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record2()["gated"], True)
        # Said once, in one line, and once more when it was read again.
        self.assertEqual(p.stdout.count("one: unread — HTTP 502 from %s" % rig.gitlab.url), 1)
        self.assertEqual(p.stdout.count("one: read again"), 1)
        self.assertNotIn("<html>", p.stdout)
        # One that stays away is waited for until the run's time for its gates is over, and
        # is named as unread: never as red, and never as a gate in which nothing ran.
        page["left"] = 10 ** 9
        time.sleep(1.1)
        rec = self.not_gated(rig.stage(roster=rig.roster(gates=rig.gates(quiet_s=1, ceiling_s=2))),
                             "no verdict 2 s after the first push — still waited for: one; unread: one")
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["gate"], two["gate"]), ("unread", "green"))
        self.assertEqual(rig.station("gates")["failed"], "no verdict: one")
        # A merge request that cannot be asked cannot be closed either: said, and left — the
        # one whose GitLab answers is closed.
        self.assertEqual((one["tidied"], two["tidied"], len(rec["why"])), (False, True, 2))
        self.assertIn("one: what this run opened there was not closed — HTTP 502", rec["why"][1])
        self.assertEqual((rig.heads("one"), rig.heads("two")), (["main", BRANCH], ["main"]))
        # A GitLab nothing answers for at all: found at the first call, before any push —
        # after the repo before it has taken over what the last run left.
        page["left"] = 0
        repos = rig.default()["repos"]
        repos["two"]["api"] = "http://127.0.0.1:9/api/v4"
        time.sleep(1.1)
        rec = self.not_gated(rig.stage(roster=rig.roster(repos=repos)),
                             "two: its commit was not taken to its repo — its GitLab did not answer "
                             "— http://127.0.0.1:9/api/v4 did not answer")
        self.assertEqual((rec["repos"]["two"]["gate"], rec["repos"]["one"]["swept"]), ("unread", [2]))
        self.nothing_left()

    def test_gates_in_which_nothing_runs_end_the_run_by_name_and_one_at_work_is_never_quiet(self):
        rig = self.rig
        rig.prepared()
        # No runner takes the job: the pipeline is there, and nothing of it runs or changes.
        rig.gitlab.script["group/one"] = [{"status": "pending", "jobs": [
            {"id": 1, "name": "flake-check", "status": "pending"}]}]
        rec = self.not_gated(rig.stage(roster=rig.roster(gates=rig.gates(quiet_s=1))),
                             "nothing has run or changed in the gates of one for 1 s — one: "
                             "pipeline 100 is pending")
        self.assertEqual(rig.station("gates")["failed"], "nothing ran: one")
        self.assertEqual(rec["repos"]["one"]["gate_reason"], "pipeline 100 is pending")
        self.assertEqual(rig.gitlab.status_of(100), "canceled")
        self.nothing_left()
        # A job that runs is progress for as long as it runs: only the run's whole time ends it.
        rig.gitlab.script["group/one"] = ["running"]
        time.sleep(1.1)
        self.not_gated(rig.stage(roster=rig.roster(gates=rig.gates(quiet_s=1, ceiling_s=3))),
                       "no verdict 3 s after the first push — still waited for: one")
        self.assertEqual(rig.station("gates")["failed"], "no verdict: one")
        # A run whose time for its gates is over before it pushes pushes nothing.
        mark = len(rig.gitlab.calls)
        time.sleep(1.1)
        self.not_gated(rig.stage(roster=rig.roster(gates=rig.gates(ceiling_s=0))),
                       "the 0 s a run may wait on its gates were over before this round's push")
        self.assertEqual(rig.gitlab.calls[mark:], [])
        self.assertEqual(rig.station("gates")["failed"], "no time left")

    def test_a_merge_request_another_hand_closed_or_merged_cannot_count(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]

        def by_hand():
            rig.gitlab.requests["group/one"][0]["state"] = "merged"
        self.when("GET", "group/one", r"^/merge_requests/1$", 2, by_hand)
        rec = self.not_gated(rig.stage(), "one: its gate cannot count — its merge request is merged, "
                                          "not open (http://gitlab.example/group/one/-/pipelines/100)")
        self.assertEqual(rec["repos"]["one"]["gate"], "gone")
        self.assertEqual(rig.station("gates")["failed"], "closed by a hand: one")

    # -- between runs nothing of the press is open on the repos --------------------------------------

    def test_what_an_earlier_run_left_is_closed_before_this_run_opens_its_own(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]
        proc = rig.spawn_stage()
        rig.wait_for(self.at_gates)
        dead = rig.record2()["id"]
        proc.kill()
        proc.communicate(timeout=30)
        # A run that was killed closes nothing: its branches, its merge requests and a
        # pipeline that still runs are all there.
        self.assertEqual(rig.heads("one"), ["main", BRANCH])
        self.assertEqual([mr["iid"] for mr in rig.gitlab.open("group/one")], [1])
        self.assertEqual(rig.gitlab.status_of(100), "running")
        del rig.gitlab.script["group/one"]
        time.sleep(1.1)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual(rig.record2(dead)["outcome"], "died")
        # The next start takes over: the old merge requests closed, the pipeline that still
        # ran cancelled, the branch deleted — and a merge request of its own, whose pipeline
        # is the only one it reads.
        for name in ("one", "two"):
            repo = rec["repos"][name]
            self.assertEqual((repo["swept"], repo["request"]["iid"], repo["gate"]), ([1], 2, "green"))
            self.assertEqual([mr["state"] for mr in rig.gitlab.requests["group/" + name]],
                             ["closed", "closed"])
            self.assertIn("%s: an earlier run had left !1 open — closed, and its branch deleted" % name,
                          p.stdout)
        self.assertEqual(rig.gitlab.status_of(100), "canceled")
        self.assertEqual((rec["gated"], rec["repos"]["one"]["pipeline"]["id"]), (True, 102))
        self.nothing_left()

    def test_a_run_that_is_stopped_at_its_gates_closes_what_it_opened(self):
        rig = self.rig
        was = rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]
        proc = rig.spawn_stage()
        rig.wait_for(self.at_gates)
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1, out)
        rec = rig.record2()
        # How far it came is in the record of a run that was stopped, too: the update was
        # taken, and its gates had not said (drilled on msa2, 2026-11-17: the run's last line
        # said `not taken` of an update it had pushed).
        self.assertEqual((rec["outcome"], rec["why"], rec["taken"], rec["gated"]),
                         ("stopped", ["stopped by SIGTERM"], True, False))
        self.assertIn(": stopped, the update taken, not gated — stopped by SIGTERM", out)
        self.assertEqual((rig.station("gates")["st"], rig.station("gates")["failed"]), ("bad", "stopped"))
        self.assertEqual(rig.station("take")["st"], "done")
        self.assertEqual([rec["repos"][name]["tidied"] for name in ("one", "two")], [True, True])
        self.assertEqual(rig.gitlab.status_of(100), "canceled")
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — stopped by SIGTERM" % was["id"])
        self.nothing_left()

    def test_a_stop_that_lands_in_a_finalizer_at_its_gates_still_closes_what_it_opened(self):
        # The moment of 2026-11-21: the stop arrives while Python runs Popen's finalizer —
        # after a read of each main, at every poll of the gates — and the handler's raise is
        # dropped there (part1.IN_A_FINALIZER). It is said again outside it, so the run ends
        # stopped and closes what it opened, where it went on waiting and ended by itself.
        rig = self.rig
        was = rig.prepared()
        rig.gitlab.script["group/one"] = ["running"]
        proc = rig.spawn_stage(in_a_finalizer=True)
        self.addCleanup(proc.kill)
        rig.wait_for(self.at_gates)
        open(rig.trigger, "w").close()
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("the stop (SIGTERM) landed in a finalizer, where Python drops it — it is "
                      "said again in 0.1 s", out)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["why"], rec["taken"], rec["gated"]),
                         ("stopped", ["stopped by SIGTERM"], True, False))
        self.assertEqual((rig.station("gates")["st"], rig.station("gates")["failed"]), ("bad", "stopped"))
        self.assertEqual([rec["repos"][name]["tidied"] for name in ("one", "two")], [True, True])
        self.assertEqual(rig.gitlab.status_of(100), "canceled")
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — stopped by SIGTERM" % was["id"])
        self.nothing_left()

    def test_a_stop_is_no_fault_and_a_station_does_not_take_it_for_one(self):
        stage = load_stage()
        run_dir = os.path.join(self.tmp, "run")
        os.makedirs(run_dir)
        with mock.patch.object(stage, "write_status", side_effect=stage.prepare.Stopped("SIGTERM")):
            with self.assertRaises(stage.prepare.Stopped):
                stage.told(self.rig.state, run_dir, {"walk": []}, [])

    def test_a_second_stop_while_the_repos_are_tidied_is_said_and_the_run_ends_stopped(self):
        rig = self.rig
        rig.prepared()
        stage = load_stage()
        stopped = stage.prepare.Stopped
        with mock.patch.object(stage, "moved_mains", side_effect=stopped("SIGTERM")), \
                mock.patch.object(stage, "leave", side_effect=stopped("SIGINT")):
            code, said = part1.in_process(rig.env, stage.main,
                                          ["--roster", rig.roster(), "--update", "newest"])
        self.assertEqual(code, 1, said)
        self.assertEqual((rig.record2()["outcome"], rig.record2()["why"]),
                         ("stopped", ["stopped by SIGTERM"]))
        self.assertIn("the repos were not tidied behind this run (Stopped: SIGINT) — the next "
                      "start takes over what it left", said)

    def test_a_stop_while_the_hold_is_written_is_said_and_main_stays_closed(self):
        rig = self.rig
        rig.prepared()
        stage = load_stage()

        def boom(*_args):
            raise RuntimeError("a thing nobody named")
        with mock.patch.object(stage, "set_door", boom), \
                mock.patch.object(stage, "write_hold", side_effect=stage.prepare.Stopped("SIGTERM")):
            code, said = part1.in_process(rig.env, stage.main,
                                          ["--roster", rig.merging(), "--update", "newest"])
        self.assertEqual(code, 1, said)
        self.assertEqual(rig.record2()["outcome"], "crashed")
        self.assertIn("the hold was not written into the press's entry (Stopped: SIGTERM) — main "
                      "is closed there all the same, and this run's record says why", said)
        self.assertEqual(rig.stands()["main"], "closed")

    def test_a_stop_while_the_status_is_written_after_the_record_is_said(self):
        rig = self.rig
        rig.prepared()
        stage = load_stage()
        real = stage.write_status

        def stopped_at_the_end(state, process=None):
            if process is None:
                raise stage.prepare.Stopped("SIGTERM")
            return real(state, process)
        with mock.patch.object(stage, "write_status", stopped_at_the_end):
            code, said = part1.in_process(rig.env, stage.main,
                                          ["--roster", rig.roster(), "--update", "newest"])
        self.assertEqual(code, 1, said)
        self.assertEqual(rig.record2()["outcome"], "not staged")
        self.assertIn("part 2's status was not written, and still names this run as running: "
                      "Stopped: SIGTERM", said)

    def test_a_stop_while_the_old_runs_are_deleted_is_said(self):
        rig = self.rig
        rig.prepared()
        stage = load_stage()
        with mock.patch.object(stage.prepare, "prune", side_effect=stage.prepare.Stopped("SIGTERM")):
            code, said = part1.in_process(rig.env, stage.main,
                                          ["--roster", rig.roster(), "--update", "newest"])
        self.assertEqual(code, 1, said)
        self.assertEqual(rig.record2()["outcome"], "not staged")
        self.assertIn("the old runs were not all deleted: Stopped: SIGTERM", said)

    def test_what_a_gitlab_will_not_close_is_said_and_left_for_the_next_start(self):
        rig = self.rig
        rig.prepared()

        def away(method, project, rest, _body):
            if (method, project) == ("PUT", "group/one"):
                return 503, "<html>back soon</html>"
        rig.gitlab.hooks.append(away)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        # The update is gated all the same; what stayed is said beside it, by name.
        self.assertEqual((rec["gated"], rec["why"][0], len(rec["why"])), (True, STOPS_HERE, 2))
        self.assertTrue(rec["detail"].endswith(" — gated: 2 gates green · " + rec["why"][1]), rec["detail"])
        self.assertIn("one: what this run opened there was not closed — HTTP 503 from %s; the next "
                      "start takes it over" % rig.gitlab.url, rec["why"][1])
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["tidied"], two["tidied"]), (False, True))
        self.assertIn("HTTP 503", one["tidied_reason"])
        self.assertEqual((rig.heads("one"), rig.heads("two")), (["main", BRANCH], ["main"]))
        self.assertIn("one: !1 and %s stayed" % BRANCH, p.stdout)
        rig.gitlab.hooks.clear()
        time.sleep(1.1)
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((rig.record2()["repos"]["one"]["swept"], rig.record2()["repos"]["two"]["swept"]),
                         ([1], None))
        self.nothing_left()


    # -- a start that is refused -------------------------------------------------------------


    # -- the merge ------------------------------------------------------------------------

    def open_as_declared(self, *names):
        """Each repo's `main` stands on its GitLab as the roster declares it for an open one."""
        for name in names or ("one", "two"):
            self.assertEqual(self.rig.gitlab.stands("group/" + name),
                             [{"name": "main", "push": [part1.OPEN[name]["push"]],
                               "merge": [part1.OPEN[name]["merge"]]}], name)

    def merged(self, p, rounds=1):
        """A run that merged the update whole and closed `main`: clean, and by name."""
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"], rec["gated"], rec["merged"], rec["closed"],
                          rec["rounds"], rec["entry"], rec["through"], rec["why"]),
                         ("not staged", True, True, True, True, rounds, "closed", "merge",
                          [MERGED_STOPS_HERE]))
        for name in ("one", "two"):
            repo = rec["repos"][name]
            # The commit msa2 built every system from is `main`'s tip, under its own hash.
            self.assertEqual(self.rig.home_tip(name), repo["commit"])
            self.assertEqual((repo["merged"], repo["tip"], repo["door"], repo["ready"], repo["tidied"],
                              repo["may_merge"]), ("merged", repo["commit"], "closed", True, True, True))
            self.assertEqual(self.rig.heads(name), ["main"])
            self.assertEqual(self.rig.gitlab.stands("group/" + name), [CLOSED_RULE])
        stands = self.rig.stands()
        self.assertEqual((stands["main"], stands.get("hold")), ("closed", None))
        merge = self.rig.station("merge")
        self.assertEqual((merge["st"], merge["k"], merge["n"], merge["did"]),
                         ("done", 2, 2, "2 merged, main closed"))
        return rec

    def not_merged(self, p, *words, declared=True):
        """A run that reached its merge and ended with the repos as they were: clean, by
        name, nothing merged, nothing of the press open, and `main` open in the entry."""
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"], rec["gated"], rec["merged"], rec["closed"]),
                         ("not staged", True, True, False, False))
        for word in words:
            self.assertIn(word, " | ".join(rec["why"]))
        self.assertEqual(self.rig.station("merge")["st"], "bad")
        self.assertRegex(rec["detail"], r" — gated(, made again on today's main in [a-z, ]+)?, "
                                        r"not merged: " + re.escape(" · ".join(rec["why"])) + "$")
        self.nothing_left()
        if declared:
            self.open_as_declared()
        self.assertEqual(self.rig.stands().get("main", "open"), "open")
        self.assertIsNone(self.rig.stands().get("hold"))
        self.assertIn(rec["entry"], (None, "opened again"))
        return rec

    def held(self, p, *words, where="the merge"):
        """A run that stopped after it had closed `main` for its merge: the unit fails, and
        the hold is in the press's entry with the run that stopped, the reason and the lift —
        held at the merge, or at the gate on `main` the merge waited for."""
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["entry"]), ("held", "closed"))
        stands = self.rig.stands()
        hold = stands["hold"]
        self.assertEqual((stands["main"], hold["box"], hold["lift"], hold["at"]),
                         ("closed", where, LIFT, rec["ended"]))
        self.assertEqual((hold["run"]["part"], hold["run"]["id"], hold["run"]["outcome"],
                          hold["run"]["ok"]), (2, rec["id"], "held", False))
        for word in words:
            self.assertIn(word, " | ".join(rec["why"]))
        self.assertEqual(hold["why"], feed.clip("; ".join(rec["why"]), 300))
        self.assertEqual(self.rig.station("merge")["st"], "bad")
        self.assertRegex(rec["detail"], " — held at %s, main closed: " % re.escape(where))
        entry = self.rig.entry()
        self.assertEqual((entry["stands"]["main"], entry["stands"]["hold"]["box"],
                          entry["run"]["outcome"], entry["run"]["ok"]),
                         ("closed", where, "held", False))
        self.assertIn("the press is held at %s" % where, p.stdout)
        return rec

    def turned_away(self, p, *words):
        """A start that was refused after an earlier run: clean, in the part's own words, and
        no run was started."""
        runs = self.rig.runs2()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[press-stage] refused: ", p.stdout)
        for word in words:
            self.assertIn(word, p.stdout)
        self.assertIn("this start did nothing", p.stdout)
        return runs

    def merges(self):
        """The merges the stand-in was sent, in their order: (project, what was sent)."""
        return [(project, body) for method, project, rest, body in self.rig.gitlab.sent
                if method == "PUT" and rest.endswith("/merge")]

    def test_each_commit_becomes_its_mains_tip_unsquashed_and_main_is_closed_twice(self):
        rig = self.rig
        rig.seed()
        was = rig.prepared()
        rig.land("two", {"docs/notes.md": "a note\n"})
        at_first_merge = []
        self.when("PUT", "group/one", r"/merge$", 1, lambda: at_first_merge.append(
            (rig.stands().get("main"), rig.gitlab.stands("group/one"), rig.home_tip("one"))))
        p = rig.merge()
        rec = self.merged(p)
        # Closed in the press's entry BEFORE the first merge was sent, with `main` still open
        # on its GitLab and nothing merged.
        self.assertEqual(at_first_merge, [("closed", [{"name": "main", "push": [0], "merge": [40]}],
                                           was["repos"]["one"]["base"])])
        # The repos merge in the press's order — the order of their boxes — each pinned to the
        # commit this run pushed, unsquashed, its branch to go with it.
        self.assertEqual(self.merges(), [
            ("group/" + name, {"sha": rec["repos"][name]["commit"], "squash": False,
                               "should_remove_source_branch": True}) for name in ("one", "two")])
        calls = rig.gitlab.calls
        for name in ("one", "two"):
            repo, project = rec["repos"][name], "group/" + name
            (mr,) = rig.gitlab.requests[project]
            self.assertEqual((mr["state"], mr["title"]), ("merged", repo["request"]["title"]))
            self.assertIsNotNone(repo["merged_at"])
            # Taken out of its draft before any merge was sent; never closed, and the branch
            # its GitLab took with the merge is not there to delete. two, whose boxes take its
            # main themselves, is a draft again while the press waits for one's gate on main,
            # and readied once more for its own merge.
            changes = [body for method, proj, rest, body in rig.gitlab.sent
                       if (method, proj, rest) == ("PUT", project, "/merge_requests/1")]
            title = repo["request"]["title"]
            self.assertEqual(changes, [{"title": title}] if name == "one" else
                             [{"title": title}, {"title": DRAFT + title}, {"title": title}])
            self.assertLess(calls.index(("PUT", project, "/merge_requests/1")),
                            calls.index(("PUT", "group/one", "/merge_requests/1/merge")))
            # Its `main` is closed on its GitLab right after its own merge: the covering rule
            # on, and only then its own rule off — so it is never unprotected.
            order = [calls.index(call) for call in (
                ("PUT", project, "/merge_requests/1/merge"), ("POST", project, "/protected_branches"),
                ("DELETE", project, "/protected_branches/main"))]
            self.assertEqual(order, sorted(order))
            self.assertEqual([body for method, proj, rest, body in rig.gitlab.sent
                              if (method, proj, rest) == ("POST", project, "/protected_branches")],
                             [{"name": "main*", "push_access_level": 0, "merge_access_level": 0,
                               "allow_force_push": False}])
            self.assertIn("%s: merged !1 — its main is %s, the commit this run pushed, and is "
                          "closed on its GitLab" % (name, repo["commit"][:12]), p.stdout)
        # …and one's `main` was closed there before two's merge was sent, and its own gate on
        # main read green for the merged commit in between (Daniel, 2026-11-23). Each `main`
        # is closed only once GitLab has made the merged commit's pipeline there: it makes
        # none for a pusher who may no longer update the branch (the forge's log, 2026-11-23).
        for name in ("one", "two"):
            project = "group/" + name
            reads = [n for n, call in enumerate(calls) if call == (
                "GET", project, "/pipelines?sha=%s&ref=main&per_page=20" % rec["repos"][name]["commit"])]
            self.assertTrue(reads, name)
            self.assertLess(calls.index(("PUT", project, "/merge_requests/1/merge")), reads[0])
            self.assertLess(reads[0], calls.index(("POST", project, "/protected_branches")))
            self.assertEqual(rec["repos"][name]["main_pipeline"]["status"], "success", name)
        gate = [n for n, call in enumerate(calls)
                if call[:2] == ("GET", "group/one") and call[2].startswith("/pipelines?")][-1]
        self.assertLess(calls.index(("DELETE", "group/one", "/protected_branches/main")), gate)
        self.assertLess(gate, calls.index(("PUT", "group/two", "/merge_requests/1/merge")))
        self.assertEqual(rec["repos"]["one"]["main_gate"], "green")
        # Where `main` had moved, the commit that landed is the one made again on its tip.
        self.assertEqual((rec["repos"]["one"]["again"], rec["repos"]["two"]["again"]), ("own", "made"))
        self.assertEqual(rig.home_tip("one"), was["repos"]["one"]["commit"])
        # The entry keeps what it held beside `main`: when the estate last went live.
        self.assertEqual(rig.stands()["live"], {"at": "2026-11-09T00:27:50Z", "run": None,
                                                "by": "the old press"})
        entry = rig.entry()
        self.assertEqual((entry["stands"]["main"], entry["stands"]["hold"], entry["run"]["part"],
                          entry["run"]["outcome"], entry["run"]["ok"], entry["unread"]),
                         ("closed", None, 2, "not staged", False, None))
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — merged in 2 repos, made "
                                        "again on today's main in two, and main closed; the "
                                        "boxes' stage is not read" % was["id"])
        self.assertIn("main is closed in the press's entry; merging in the order one, two", p.stdout)
        self.assertIn("run %s: not staged, the update merged, and main closed" % rec["id"], p.stdout)
        self.assertNotIn("the-token-that-merges", p.stdout + p.stderr)
        # Until a hand lifts it no other run starts, and the refusal names the lift.
        mark, runs = len(rig.gitlab.calls), rig.runs2()
        self.turned_away(rig.merge(), "main is closed by the press and no update is staged — a run "
                                      "of part 2 ended after its merge, and a hand has to look "
                                      "before another starts; main is opened by hand on msa2: " + LIFT)
        self.assertEqual((rig.gitlab.calls[mark:], rig.runs2()), ([], runs))

    def test_the_repos_merge_in_the_order_of_their_boxes(self):
        rig = self.rig
        rig.prepared()
        boxes = rig.default()["boxes"]
        repos = rig.default()["repos"]
        repos["one"]["gated_main"] = False
        p = rig.merge(boxes=[boxes[2], boxes[0], boxes[1]], repos=repos)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([project for project, _body in self.merges()], ["group/two", "group/one"])
        self.assertIn("merging in the order two, one", p.stdout)

    def test_a_repo_whose_boxes_wait_for_its_own_gate_merges_first_wherever_its_boxes_stand(self):
        # The boxes' order would merge two first; one's boxes take a merge only after one's
        # own gate on main, and two's take theirs at once — so one merges first, and two once
        # that gate has passed (Daniel, 2026-11-23).
        rig = self.rig
        rig.prepared()
        boxes = rig.default()["boxes"]
        p = rig.merge(boxes=[boxes[2], boxes[0], boxes[1]])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([project for project, _body in self.merges()], ["group/one", "group/two"])
        self.assertIn("merging in the order one, two — two once one's own gate on main has passed",
                      p.stdout)

    def test_a_roster_whose_repos_wait_for_no_gate_merges_them_one_after_another(self):
        rig = self.rig
        rig.prepared()
        repos = rig.default()["repos"]
        repos["one"]["gated_main"] = False
        rec = self.merged(rig.merge(repos=repos))
        # No gate is waited for — but each `main` is closed only once its pipeline is there.
        self.assertEqual(sorted(rig.gitlab.asked("GET", None, r"^/pipelines\?")),
                         sorted("/pipelines?sha=%s&ref=main&per_page=20" % rec["repos"][name]["commit"]
                                for name in ("one", "two")))
        self.assertEqual([body for method, proj, rest, body in rig.gitlab.sent
                          if (method, proj, rest) == ("PUT", "group/two", "/merge_requests/1")],
                         [{"title": rec["repos"]["two"]["request"]["title"]}])
        self.assertEqual((rec["repos"]["one"]["main_gate"], rec["clock"]["ceiling_s"],
                          rec["clock"]["from"]),
                         (None, part1.STAGE["ceiling_s"], rec["repos"]["one"]["merged_at"]))

    def test_a_roster_that_stops_at_the_gates_merges_nothing_whatever_the_gates_say(self):
        rig = self.rig
        rig.prepared()
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["gated"], rec["through"], rec["merged"], rec["closed"], rec["entry"],
                          rec["why"]), (True, "gates", None, None, None, [STOPS_HERE]))
        # Not one call of the merge's was made: no project read, no rule read or changed, no
        # merge request taken out of its draft, none merged — and the entry was not written.
        self.assertEqual(self.merges(), [])
        self.assertEqual(rig.gitlab.asked("GET", rest=r"^$|^/protected_branches"), [])
        self.assertEqual([body for method, _p, rest, body in rig.gitlab.sent
                          if method == "PUT" and "title" in (body or {})], [])
        self.assertEqual(rig.stands(), {})
        self.assertEqual(rig.station("merge")["st"], "wait")
        self.nothing_left()
        self.open_as_declared()

    def test_the_lift_opens_main_again_as_the_roster_declares_it_and_a_merge_stays(self):
        rig = self.rig
        rig.seed()
        rig.prepared()
        rec = self.merged(rig.merge())
        mark = len(rig.gitlab.calls)
        p = rig.lift()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # Each `main` stands as the roster declares it — `one` takes no push, `two` a
        # Maintainer's — and what was merged is still `main`'s tip.
        self.open_as_declared()
        calls = rig.gitlab.calls[mark:]
        for name in ("one", "two"):
            project = "group/" + name
            self.assertEqual(rig.home_tip(name), rec["repos"][name]["commit"])
            # Its own rule back first, and only then the covering rule off: never unprotected.
            self.assertLess(calls.index(("POST", project, "/protected_branches")),
                            calls.index(("DELETE", project, "/protected_branches/main%2A")))
            self.assertIn("%s: main is open on its GitLab — the rule `main`:" % name, p.stdout)
        self.assertEqual([body for method, proj, rest, body in rig.gitlab.sent
                          if (method, rest) == ("POST", "/protected_branches") and body["name"] == "main"],
                         [{"name": "main", "push_access_level": 0, "merge_access_level": 40,
                           "allow_force_push": False},
                          {"name": "main", "push_access_level": 40, "merge_access_level": 40,
                           "allow_force_push": False}])
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"], stands["live"]["by"]),
                         ("open", None, "the old press"))
        self.assertEqual((rig.entry()["stands"]["main"], rig.entry()["parts"][0]["live"]), ("open", True))
        self.assertIn("lifted: main is open in one, two and in the press's entry — a merge the "
                      "press made stays merged", p.stdout)
        # Part 2's own check no longer turns a start away.
        self.assertIsNone(feed.stage_check(rig.state)[0])
        # A second lift finds every `main` open, changes nothing and says the same.
        mark = len(rig.gitlab.sent)
        p = rig.lift()
        self.assertEqual((p.returncode, rig.gitlab.sent[mark:]), (0, []), p.stdout + p.stderr)
        self.open_as_declared()

    def test_a_lift_is_not_run_beside_a_part_and_touches_no_rule_it_did_not_make(self):
        rig = self.rig
        rig.prepared()
        self.merged(rig.merge())
        fd = os.open(os.path.join(rig.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.ftruncate(fd, 0)
        os.pwrite(fd, b"run 20261117T064500Z, pid 4242\n", 0)
        mark = len(rig.gitlab.calls)
        p = rig.lift()
        self.assertEqual((p.returncode, rig.gitlab.calls[mark:]), (1, []), p.stdout + p.stderr)
        self.assertIn("not lifted: part 1 is running (run 20261117T064500Z, pid 4242)", p.stdout)
        self.assertEqual(rig.stands()["main"], "closed")
        fcntl.flock(fd, fcntl.LOCK_UN)
        # A rule of another hand's that covers `main` in one repo: that repo is left as it is,
        # by name; the other is opened; and nothing is said to be lifted — the entry stays.
        rig.gitlab.rules["group/two"].append(FakeGitlab.rule("m*", 40, 40))
        before = rig.gitlab.stands("group/two")
        p = rig.lift()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("two: main was not opened on its GitLab — a rule the press did not make "
                      "covers main: `m*`", p.stdout)
        self.assertIn("not lifted: main is not open in two — the press's entry is left as it was",
                      p.stdout)
        self.assertEqual(rig.gitlab.stands("group/two"), before)
        self.open_as_declared("one")
        self.assertEqual((rig.stands()["main"], rig.entry()["stands"]["main"]), ("closed", "closed"))

    def test_a_lift_waits_for_a_gitlab_that_is_away_and_says_what_it_could_not_open(self):
        rig = self.rig
        rig.prepared()
        self.merged(rig.merge())
        away = {"left": 3}

        def hook(method, project, rest, _body):
            if project == "group/one" and away["left"] > 0:
                away["left"] -= 1
                return 502, "<html>bad gateway</html>"
        rig.gitlab.hooks.append(hook)
        # A short silence is waited out…
        p = rig.lift()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("one: the rules of its main: unread — HTTP 502", p.stdout)
        self.open_as_declared()
        # …and one that lasts is what the lift could not do, by name, with the entry as it was.
        rig.gitlab.hooks.remove(hook)
        rig.gitlab.rules["group/one"] = [FakeGitlab.rule("main*", 0, 0)]
        feed.write_stands(rig.state, main="closed")
        rig.gitlab.hooks.append(lambda m, project, r, b: (502, "") if project == "group/one" else None)
        p = rig.lift(rig.merging(merge=dict(part1.MERGE, away_s=1)))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"one: main was not opened on its GitLab — one: the rules of its "
                                   r"main was not read — unanswered for \d+ s when the merge's wait "
                                   r"was over: HTTP 502")
        self.assertEqual(rig.stands()["main"], "closed")

    def test_a_lift_finishes_a_closing_or_an_opening_that_was_cut_short(self):
        rig = self.rig
        rig.prepared()
        # `one`: both rules — a closing stopped after its first step, or an opening before its
        # last. `two`: closed. The entry says closed, and holds a hold.
        rig.gitlab.rules["group/one"].append(FakeGitlab.rule("main*", 0, 0))
        rig.gitlab.rules["group/two"] = [FakeGitlab.rule("main*", 0, 0)]
        feed.write_stands(rig.state, main="closed", hold={"box": "the merge", "at": "2026-11-18T20:00:00Z",
                                                          "why": "a drill", "lift": LIFT, "run": None})
        p = rig.lift()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.open_as_declared()
        self.assertEqual([(method, project, rest) for method, project, rest, _b in rig.gitlab.sent], [
            ("DELETE", "group/one", "/protected_branches/main%2A"),
            ("POST", "group/two", "/protected_branches"),
            ("DELETE", "group/two", "/protected_branches/main%2A")])
        self.assertEqual((rig.stands()["main"], rig.stands()["hold"]), ("open", None))
        self.assertIn("and the hold at the merge is gone", p.stdout)

    def test_a_project_that_does_not_merge_fast_forward_is_refused_before_anything_is_merged(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.method["group/two"] = "merge"
        p = rig.merge()
        self.not_merged(p, "two: its project merges by `merge`, and the commit msa2 built every "
                           "system from would not be main's tip — it has to merge fast-forward, "
                           "unsquashed")
        # The repo before it in the order was not merged either: everything a wait cannot
        # change is read in every repo before anything is.
        self.assertEqual(self.merges(), [])
        self.assertEqual(rig.station("merge")["failed"], "two: not fast-forward")

    def test_a_main_that_does_not_stand_open_as_declared_is_refused_before_anything_is_merged(self):
        cover = FakeGitlab.rule("main*", 0, 0)
        cases = (
            ("its own rule with other levels", [FakeGitlab.rule("main", 40, 40)],
             "one: on its GitLab main does not stand open as the roster declares it — the rule "
             "`main` is not the one the roster declares for an open main: push by Maintainers, "
             "merge by Maintainers", "one: main is not as declared"),
            ("a closing that was cut short", [FakeGitlab.rule("main", 0, 40), cover],
             "both the rule `main` and the press's `main*` are there, so it is open: a closing or "
             "an opening was cut short; a hand opens it on msa2: " + LIFT, "one: main is between"),
            ("closed", [cover], "the press's rule `main*` alone: no account pushes or merges; a "
                                "hand opens it on msa2: " + LIFT, "one: main is closed"),
            ("a rule of another hand's that covers it", [FakeGitlab.rule("main", 0, 40),
                                                         FakeGitlab.rule("*", 40, 40)],
             "a rule the press did not make covers main: `*`", "one: main is not as declared"),
            ("no rule at all", [], "no rule protects main", "one: main is not as declared"),
            ("a rule that names a person", [dict(FakeGitlab.rule("main", 0, 40), merge_access_levels=[
                {"access_level": 40, "user_id": 7, "group_id": None, "deploy_key_id": None}])],
             "push by no one, merge by someone by name", "one: main is not as declared"),
            ("a rule that allows a force push", [FakeGitlab.rule("main", 0, 40, allow_force_push=True)],
             "push by no one, merge by Maintainers, force push allowed", "one: main is not as declared"),
        )
        for label, rules, words, line in cases:
            with self.subTest(label):
                self.setUp()
                rig = self.rig
                rig.prepared()
                rig.gitlab.rules["group/one"] = rules
                before = rig.gitlab.stands("group/one")
                p = rig.merge()
                self.not_merged(p, words, declared=False)
                # Nothing merged, and no rule touched: the press changes nothing it did not make.
                self.assertEqual((self.merges(), rig.gitlab.stands("group/one")), ([], before))
                self.assertEqual([call for call in rig.gitlab.sent if "protected_branches" in call[2]], [])
                self.assertEqual(rig.station("merge")["failed"], line)

    def test_a_merge_request_its_gitlab_would_not_merge_is_refused_by_gitlabs_own_word(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.status["group/two"] = ["discussions_not_resolved"]
        p = rig.merge()
        self.not_merged(p, "two: its GitLab would not merge !1 — it calls it `discussions_not_resolved`")
        self.assertEqual(self.merges(), [])

    def test_a_token_that_may_not_merge_is_found_by_gitlabs_own_word_before_anything_is_merged(self):
        rig = self.rig
        rig.prepared()
        # The second repo's token reads, pushes and opens, and may not merge: its GitLab calls
        # the merge request mergeable all the same, and would answer the merge 401 — after
        # the first repo had merged. It says so of the token, and that is asked first.
        rig.gitlab.cannot.add("group/two")
        p = rig.merge()
        rec = self.not_merged(p, "two: its GitLab says the token that merges may not merge !1 into "
                                 "main — it took that token for every read, and a merge with it "
                                 "would be refused; nothing was merged in any repo")
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["may_merge"], two["may_merge"], one["merged"], two["merged"]),
                         (True, False, "pending", "pending"))
        # No merge was sent anywhere, and `main` was never closed in the entry for one.
        self.assertEqual((self.merges(), rec["entry"], rig.station("merge")["failed"]),
                         ([], None, "two: its token may not merge"))
        self.assertEqual((rig.home_tip("one"), rig.home_tip("two")), (rig.tips["one"], rig.tips["two"]))

    def test_a_gitlab_that_does_not_say_who_may_merge_is_taken_for_no_answer_at_all(self):
        rig = self.rig
        rig.prepared()
        # Nothing said of the token is neither a yes nor a no: the run goes on, and the merge
        # itself is what refuses — after the first, so it is a hold, as before that word was
        # asked.
        rig.gitlab.says_who = False
        rig.gitlab.cannot.add("group/two")
        p = rig.merge()
        rec = self.held(p, "two: its GitLab refused the merge — 401: 401 Unauthorized; it calls the "
                           "merge request `mergeable` — merged: one; not merged: two")
        self.assertEqual((rec["repos"]["one"]["may_merge"], rec["repos"]["two"]["may_merge"],
                          rec["repos"]["one"]["merged"]), (None, None, "merged"))

    def test_a_gitlab_that_is_still_checking_is_asked_again(self):
        rig = self.rig
        rig.prepared()
        # Before the merge GitLab has not made up its mind about `one`'s merge request, three
        # reads long; and `two`'s merge it answers 405 while it calls it `checking`.
        self.when("GET", "group/one", r"^$", 1, lambda: rig.gitlab.status.update(
            {"group/one": ["checking", "unchecked", "preparing", "mergeable"]}))
        first = {"sent": False}

        def hook(method, project, rest, _body):
            if (method, project) == ("PUT", "group/two") and rest.endswith("/merge") and not first["sent"]:
                first["sent"] = True
                rig.gitlab.status["group/two"] = ["checking", "mergeable"]
                return 405, {"message": "405 Method Not Allowed"}
        rig.gitlab.hooks.append(hook)
        self.merged(rig.merge())
        self.assertEqual([project for project, _body in self.merges()],
                         ["group/one", "group/two", "group/two"])

    def test_a_gitlab_that_stays_silent_before_the_first_merge_leaves_the_repos_as_they_were(self):
        rig = self.rig
        rig.prepared()
        away = {"left": 2}

        def blink(method, project, rest, _body):
            if (method, project, rest) == ("GET", "group/one", "") and away["left"] > 0:
                away["left"] -= 1
                return 503, ""
        rig.gitlab.hooks.append(blink)
        # A blink is waited out, said once…
        p = rig.merge()
        self.merged(p)
        self.assertEqual(p.stdout.count("one: its project: unread — HTTP 503"), 1)

        self.setUp()
        rig = self.rig
        rig.prepared()
        rig.gitlab.hooks.append(lambda m, project, rest, b:
                                (503, "") if (m, project, rest) == ("GET", "group/one", "") else None)
        # …and one that outlasts the merge's wait ends the run by name, with nothing merged.
        p = rig.merge(merge=dict(part1.MERGE, away_s=1))
        rec = self.not_merged(p, "one: its project was not read — unanswered for")
        self.assertEqual((self.merges(), rig.station("merge")["failed"], rec["entry"]), ([], "unread", None))

    def test_a_main_that_moves_before_the_merge_sends_the_run_back_to_take(self):
        rig = self.rig
        was = rig.prepared()
        landed = []
        # `one`'s main moves once every gate is green, as the merge reads how `two` merges.
        self.when("GET", "group/two", r"^$", 1,
                  lambda: landed.append(rig.land("one", {"docs/notes.md": "a note\n"})))
        p = rig.merge()
        rec = self.merged(p, rounds=2)
        (turn,) = rec["turned"]
        self.assertEqual({k: turn[k] for k in ("round", "repo", "from", "to", "where")},
                         {"round": 1, "repo": "one", "from": was["repos"]["one"]["base"],
                          "to": landed[0], "where": "before the merge"})
        # No merge request was taken out of its draft in the round that turned back — each
        # `main` is read before any is — and nothing was merged in it: the commit that
        # landed is the one made again. In the round that merged, two was a draft again
        # while the press waited for one's gate on main, and readied for its own merge.
        title = {name: rec["repos"][name]["request"]["title"] for name in ("one", "two")}
        self.assertEqual([body["title"] for method, _p, _r, body in rig.gitlab.sent
                          if method == "PUT" and "title" in (body or {})],
                         [title["one"], title["two"], DRAFT + title["two"], title["two"]])
        self.assertEqual(rig.in_mirror("one", "rev-parse", rec["repos"]["one"]["commit"] + "^"), landed[0])
        self.assertEqual([project for project, _b in self.merges()], ["group/one", "group/two"])
        self.assertIn("one: main moved before the merge — it stands at %s" % landed[0][:12], p.stdout)
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — merged in 2 repos, made "
                                        "again on today's main in one, main having moved under "
                                        "the run once, and main closed; the boxes' stage is not "
                                        "read" % was["id"])

    def test_a_run_that_goes_back_to_its_gates_leaves_no_merge_request_out_of_its_draft(self):
        rig = self.rig
        rig.prepared()
        titles = []

        def land():
            rig.land("one", {"docs/notes.md": "a note\n"})
        # `one`'s main moves right after both merge requests were taken out of their drafts.
        self.when("PUT", "group/two", r"^/merge_requests/1$", 1, land)
        rig.gitlab.hooks.append(lambda m, project, rest, body: titles.append((project, body["title"]))
                                if m == "PUT" and "title" in (body or {}) else None)
        p = rig.merge()
        rec = self.merged(p, rounds=2)
        self.assertEqual(rec["turned"][0]["where"], "before the merge")
        subject = {name: rec["repos"][name]["request"]["title"] for name in ("one", "two")}
        # Out of their drafts; drafts again for the round that waits on a gate once more; and
        # out again right before the merge that went through — two a draft once more while
        # the press waited for one's gate on main, and out again for its own merge.
        self.assertEqual(titles, [("group/one", subject["one"]), ("group/two", subject["two"]),
                                  ("group/one", DRAFT + subject["one"]),
                                  ("group/two", DRAFT + subject["two"]),
                                  ("group/one", subject["one"]), ("group/two", subject["two"]),
                                  ("group/two", DRAFT + subject["two"]),
                                  ("group/two", subject["two"])])
        self.assertEqual(rig.stands()["main"], "closed")

    def test_a_main_that_moves_once_gitlab_has_called_its_merge_request_mergeable_is_still_found(self):
        rig = self.rig
        rig.prepared()
        reads = {"two": 0}

        def hook(method, project, rest, _body):
            # `one`'s main moves after GitLab has called its merge request mergeable, while
            # `two`'s is asked about: no word of GitLab's is asked again for `one`.
            if (method, project, rest) == ("GET", "group/two", "/merge_requests/1") and rig.record2()[
                    "repos"]["two"]["ready"]:
                reads["two"] += 1
                if reads["two"] == 1:
                    rig.land("one", {"docs/notes.md": "a note\n"})
        rig.gitlab.hooks.append(hook)
        p = rig.merge()
        rec = self.merged(p, rounds=2)
        # Found by the read of each `main` that comes last before the entry is closed: the
        # run went back with `main` never closed there and no merge sent in that round.
        self.assertEqual((rec["turned"][0]["where"], rec["turned"][0]["repo"]), ("before the merge", "one"))
        self.assertEqual([project for project, _b in self.merges()], ["group/one", "group/two"])
        self.assertNotIn("not merged", p.stdout)

    def test_a_first_merge_refused_because_its_main_moved_is_the_way_back_to_take(self):
        rig = self.rig
        was = rig.prepared()
        landed, seen = [], []

        def hook(method, project, rest, _body):
            if (method, project) == ("PUT", "group/one") and rest.endswith("/merge") and not landed:
                # A landing in the very second of the merge: GitLab refuses a branch that
                # fell behind, and says so only in the merge request's own word.
                landed.append(rig.land("one", {"docs/notes.md": "a note\n"}))
            if (method, project, rest) == ("GET", "group/one", "/merge_requests/1") and landed:
                seen.append(rig.stands().get("main"))
        rig.gitlab.hooks.append(hook)
        p = rig.merge()
        rec = self.merged(p, rounds=2)
        self.assertEqual(rec["turned"][0]["where"], "at the merge")
        # The entry was closed for the merge that was refused, and opened again for the round
        # that followed: nothing was merged, so nothing was left closed.
        self.assertEqual(seen[0], "closed")
        self.assertIn("one: not merged — its GitLab refused the merge — 405: 405 Method Not Allowed; "
                      "it calls the merge request `need_rebase`", p.stdout)
        self.assertEqual(rig.in_mirror("one", "rev-parse", rec["repos"]["one"]["commit"] + "^"), landed[0])
        self.assertNotEqual(rec["repos"]["one"]["commit"], was["repos"]["one"]["commit"])

    def test_a_first_merge_refused_with_every_main_standing_ends_with_nothing_merged(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.hooks.append(lambda m, project, rest, b: (405, {"message": "405 Method Not Allowed"})
                                if (m, project) == ("PUT", "group/one") and rest.endswith("/merge") else None)
        p = rig.merge()
        rec = self.not_merged(p, "one: its GitLab refused the merge — 405: 405 Method Not Allowed; it "
                                 "calls the merge request `mergeable` — nothing was merged in any repo")
        # `main` was closed in the entry for that merge, and is open there again.
        self.assertEqual((rec["entry"], rec["repos"]["one"]["merged"], rec["repos"]["two"]["merged"]),
                         ("opened again", "refused", "pending"))
        self.assertEqual((rig.entry()["stands"]["main"], rig.station("merge")["failed"]),
                         ("open", "refused: one"))
        self.assertEqual(len(self.merges()), 1)

    def test_a_merge_refused_after_the_first_is_a_hold_by_name_and_the_lift_takes_it_away(self):
        rig = self.rig
        rig.seed()
        rig.prepared()
        rig.gitlab.hooks.append(lambda m, project, rest, b: (405, {"message": "405 Method Not Allowed"})
                                if (m, project) == ("PUT", "group/two") and rest.endswith("/merge") else None)
        p = rig.merge()
        rec = self.held(p, "two: its GitLab refused the merge — 405: 405 Method Not Allowed; it calls "
                           "the merge request `mergeable` — merged: one; not merged: two")
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        # What merged stays merged, closed on its GitLab; what did not is as it was — its
        # `main` open as declared, its merge request closed and its branch gone.
        self.assertEqual((one["merged"], one["door"], rig.home_tip("one")), ("merged", "closed", one["commit"]))
        self.assertEqual(rig.gitlab.stands("group/one"), [CLOSED_RULE])
        self.assertEqual((two["merged"], two["tidied"], rig.home_tip("two")), ("refused", True, rig.tips["two"]))
        self.open_as_declared("two")
        self.assertEqual((rig.gitlab.open("group/two"), rig.heads("two")), ([], ["main"]))
        self.assertEqual((rec["merged"], rec["closed"], rig.station("merge")["failed"]),
                         (False, False, "refused: two"))
        # No other run starts while the press is held, and the refusal names the lift.
        runs = rig.runs2()
        self.turned_away(rig.merge(), "the press is held at the merge — two: its GitLab refused the merge",
                         "lifted by hand on msa2: " + LIFT)
        self.assertEqual(rig.runs2(), runs)
        # The lift opens `main` again and takes the hold away. It undoes no merge.
        p = rig.lift()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.open_as_declared()
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"], stands["live"]["by"], rig.home_tip("one")),
                         ("open", None, "the old press", one["commit"]))
        self.assertIsNone(rig.entry()["stands"]["hold"])

    def refusing_the_merge_and_the_read_after_it(self, name, merge=(401, {"message": "401 Unauthorized"})):
        """A GitLab that stops taking a repo's token between the checks and its merge: the
        merge is answered `merge`, and the read of the merge request after it 401."""
        project, since = "group/" + name, []

        def hook(method, project_, rest, _body):
            if project_ != project:
                return None
            if method == "PUT" and rest.endswith("/merge"):
                since.append(rest[:-len("/merge")])
                return merge
            if method == "GET" and since and rest == since[0]:
                return 401, {"message": "401 Unauthorized"}
        self.rig.gitlab.hooks.append(hook)
        return since

    def test_a_token_its_gitlab_stops_taking_under_a_later_merge_is_a_hold_by_name(self):
        rig = self.rig
        rig.prepared()
        since = self.refusing_the_merge_and_the_read_after_it("two")
        p = rig.merge()
        # Both refusals are the reason, and the run ends by itself: held, never crashed.
        rec = self.held(p, "two: its GitLab refused the merge — 401: 401 Unauthorized; the read of the "
                           "merge request after it was refused too — the same — merged: one; not merged: two")
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["merged"], one["door"], rig.home_tip("one")), ("merged", "closed", one["commit"]))
        self.assertEqual((two["merged"], rig.home_tip("two"), rig.station("merge")["failed"]),
                         ("refused", rig.tips["two"], "refused: two"))
        # It was sent once: a merge its GitLab refused is not sent again.
        self.assertEqual((len(self.merges()), len(since)), (2, 1))
        self.assertNotIn("Traceback", p.stdout + p.stderr)
        # What a token its GitLab no longer takes cannot close stays, and is said by name.
        self.assertEqual((two["tidied"], two["tidied_reason"], len(rig.gitlab.open("group/two"))),
                         (False, "401: 401 Unauthorized", 1))
        self.assertIn("two: what this run opened there was not closed — 401: 401 Unauthorized; the "
                      "next start takes it over", rec["why"])

    def test_a_token_its_gitlab_stops_taking_under_the_first_merge_leaves_nothing_merged(self):
        rig = self.rig
        rig.prepared()
        self.refusing_the_merge_and_the_read_after_it("one")
        p = rig.merge()
        # Nothing merged, so it is no hold: the run ends clean, `main` open again in the entry.
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["gated"], rec["merged"], rec["closed"], rec["entry"]),
                         ("not staged", True, False, False, "opened again"))
        self.assertEqual(rec["why"], [
            "one: its GitLab refused the merge — 401: 401 Unauthorized; the read of the merge request "
            "after it was refused too — the same — nothing was merged in any repo",
            "one: what this run opened there was not closed — 401: 401 Unauthorized; the next start "
            "takes it over"])
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["merged"], one["tidied"], two["merged"], two["tidied"]),
                         ("refused", False, "pending", True))
        self.assertEqual((rig.home_tip("one"), rig.home_tip("two")), (rig.tips["one"], rig.tips["two"]))
        self.assertEqual((len(self.merges()), rig.station("merge")["failed"]), (1, "refused: one"))
        stands = rig.stands()
        self.assertEqual((stands.get("main", "open"), stands.get("hold")), ("open", None))
        self.open_as_declared()

    def test_a_merge_nothing_answered_and_a_read_its_gitlab_refuses_is_unread_never_refused(self):
        rig = self.rig
        rig.prepared()
        # The merge's answer is lost — and here it had landed — and the read after it is
        # refused: nothing says how it ended, so it is a hold and no hand is told `refused`.
        lost = []

        def hook(method, project, rest, body):
            if project != "group/one":
                return None
            if method == "PUT" and rest.endswith("/merge"):
                lost.append(rig.gitlab.merge(project, rig.gitlab.requests[project][0], body))
                return 502, "<html>the door in front of it</html>"
            if method == "GET" and lost and re.match(r"^/merge_requests/\d+$", rest):
                return 401, {"message": "401 Unauthorized"}
        rig.gitlab.hooks.append(hook)
        p = rig.merge()
        rec = self.held(p, "one: its merge request was sent to merge, the answer did not come, and the "
                           "read of it was then refused — 401: 401 Unauthorized — whether one merged is "
                           "unread, and a hand reads it — merged: none; sent, and unread: one; not merged: two")
        one = rec["repos"]["one"]
        self.assertEqual((lost[0][0], one["merged"], one["tidied"], rig.home_tip("one")),
                         (200, "asked", False, one["commit"]))
        self.assertEqual((len(self.merges()), rig.station("merge")["failed"]), (1, "unread: one"))

    def test_a_landing_that_got_in_beside_a_merge_is_a_hold(self):
        rig = self.rig
        rig.prepared()
        landed = []

        def hook(method, project, rest, body):
            if (method, project) == ("PUT", "group/one") and rest.endswith("/merge"):
                said = rig.gitlab.merge(project, rig.gitlab.requests[project][0], body)
                landed.append(rig.land("one", {"docs/notes.md": "a note\n"}))
                return said
        rig.gitlab.hooks.append(hook)
        p = rig.merge()
        rec = self.held(p, "one: !1 is merged and its main is closed, and its main stands at %s where "
                           "the commit this run merged is %s — a landing got in beside the merge"
                           % (landed[0][:12], rec_commit(rig, "one")[:12]))
        # Its `main` was closed on its GitLab all the same, before its tip was read.
        self.assertEqual((rig.gitlab.stands("group/one"), rec["repos"]["one"]["tip"]),
                         ([CLOSED_RULE], landed[0]))
        self.assertEqual((rec["repos"]["two"]["merged"], rig.station("merge")["failed"]),
                         ("pending", "another tip: one"))

    def test_a_main_that_would_not_close_after_its_merge_is_a_hold(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.hooks.append(lambda m, project, rest, b: (403, {"message": "403 Forbidden"})
                                if (m, project, rest) == ("POST", "group/one", "/protected_branches") else None)
        p = rig.merge()
        rec = self.held(p, "one: !1 is merged, and its main was not closed on its GitLab — its GitLab "
                           "refused — 403: 403 Forbidden — merged: one; not merged: two")
        self.assertEqual((rec["repos"]["one"]["merged"], rec["repos"]["one"]["door"],
                          rig.station("merge")["failed"]), ("merged", "open", "not closed: one"))
        self.open_as_declared()
        self.assertEqual(len(self.merges()), 1)

    def test_a_covering_rule_that_does_not_cover_is_never_left_as_an_unprotected_main(self):
        rig = self.rig
        rig.prepared()
        # A GitLab on which the covering rule would not cover `main` — never seen, on either
        # GitLab: with its own rule gone the branch would be open to every Developer.
        rig.gitlab.hooks.append(
            lambda m, project, rest, b: (200, {"name": "main", "protected": False})
            if (m, project, rest) == ("GET", "group/one", "/repository/branches/main") else None)
        p = rig.merge()
        self.held(p, "one: !1 is merged, and its main was not closed on its GitLab — the press's "
                     "rule `main*` is there and its GitLab does not call main protected: a rule of "
                     "its own was put on it, closed")
        # A rule of its own, closed, is on it at once: no account pushes or merges.
        self.assertEqual(rig.gitlab.stands("group/one"),
                         [{"name": "main", "push": [0], "merge": [0]}, CLOSED_RULE])
        self.assertEqual(len(self.merges()), 1)

    def test_a_merge_whose_answer_was_lost_is_read_before_anything_is_sent_again(self):
        rig = self.rig
        rig.prepared()
        lost = []

        def hook(method, project, rest, body):
            if (method, project) == ("PUT", "group/one") and rest.endswith("/merge") and not lost:
                lost.append(rig.gitlab.merge(project, rig.gitlab.requests[project][0], body))
                return 502, "<html>the door in front of it</html>"
        rig.gitlab.hooks.append(hook)
        p = rig.merge()
        self.merged(p)
        # The merge had landed. It was read, and not sent a second time.
        self.assertEqual((lost[0][0], [project for project, _b in self.merges()]),
                         (200, ["group/one", "group/two"]))
        self.assertIn("one: its GitLab did not answer the merge — HTTP 502", p.stdout)

    def test_a_gitlab_that_goes_silent_under_a_merge_is_a_hold_and_what_it_was_sent_is_left_alone(self):
        rig = self.rig
        rig.prepared()
        silent = []

        def hook(method, project, rest, _body):
            if (method, project) == ("PUT", "group/one") and rest.endswith("/merge"):
                silent.append(True)
            if silent and project == "group/one":
                return 504, ""
        rig.gitlab.hooks.append(hook)
        p = rig.merge(merge=dict(part1.MERGE, away_s=1))
        rec = self.held(p, "whether one merged is unread, and a hand reads it — merged: none; sent, "
                           "and unread: one; not merged: two")
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        # Whether it merged is unread: its merge request is not closed under its own merge.
        self.assertEqual((one["merged"], one["tidied"], one["tidied_reason"]),
                         ("asked", False, "its merge was sent and how it ended is unread: nothing "
                                          "of it was closed"))
        self.assertEqual([call for call in rig.gitlab.sent if call[1] == "group/one"
                          and (call[3] or {}).get("state_event") == "close"], [])
        self.assertEqual((two["merged"], two["tidied"], rig.gitlab.open("group/two")), ("pending", True, []))
        self.assertEqual(rig.station("merge")["failed"], "unread: one")

    def test_a_run_stopped_under_its_merge_leaves_a_hold_and_says_what_it_had_merged(self):
        rig = self.rig
        rig.prepared()
        hang, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def hook(method, project, rest, _body):
            if (method, project) == ("PUT", "group/two") and rest.endswith("/merge"):
                hang.set()
                release.wait(30)
                return 503, ""
        rig.gitlab.hooks.append(hook)
        rig.gitlab.lock = contextlib.nullcontext()  # the call that hangs must not hold the others
        p = rig.spawn_stage(roster=rig.merging())
        self.addCleanup(p.kill)
        self.assertTrue(hang.wait(60), "the run did not reach its second merge")
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=60)
        release.set()
        self.assertEqual(p.returncode, 1, out)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["entry"], rec["repos"]["one"]["merged"],
                          rec["repos"]["two"]["merged"]), ("stopped", "closed", "merged", "asked"))
        self.assertEqual(rec["why"], ["stopped by SIGTERM",
                                      "it had closed main for its merge — merged: one; sent, and "
                                      "unread: two; not merged: none: main stays closed, and a hand "
                                      "lifts it on msa2: " + LIFT])
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"]["box"], stands["hold"]["lift"],
                          stands["hold"]["run"]["outcome"]), ("closed", "the merge", LIFT, "stopped"))
        self.assertEqual(rig.gitlab.stands("group/one"), [CLOSED_RULE])
        self.assertEqual(rig.station("merge")["failed"], "stopped")

    def test_a_crash_under_the_merge_leaves_a_hold_too(self):
        rig = self.rig
        rig.prepared()
        stage = load_stage()

        def boom(*_args):
            raise RuntimeError("a thing nobody named")
        stage.set_door = boom
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()):
                code = stage.main(["--roster", rig.merging(), "--update", "newest"])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(code, 1, said.getvalue())
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["why"][0], rec["repos"]["one"]["merged"], rec["merged"],
                          rec["closed"]), ("crashed", "RuntimeError: a thing nobody named", "merged",
                                           False, False))
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"]["box"], stands["hold"]["run"]["outcome"]),
                         ("closed", "the merge", "crashed"))
        self.assertIn("merged: one; not merged: two", stands["hold"]["why"])

    def test_how_a_branch_stands_is_read_off_its_rules_and_off_nothing_else(self):
        rule, levels = FakeGitlab.rule, {"push": 0, "merge": 40}
        own, cover = rule("main", 0, 40), rule("main*", 0, 0)
        for label, rules, want in (
                ("its own rule, as declared", [own], "open"),
                ("the covering rule alone", [cover], "closed"),
                ("both", [own, cover], "between"),
                ("a rule for another branch beside its own", [own, rule("deploy", 0, 0)], "open"),
                ("a rule for other branches beside the covering one", [cover, rule("release/*", 40, 40)], "closed"),
                ("no rule", [], "other"),
                ("a rule for another branch alone", [rule("deploy", 0, 0)], "other"),
                ("its own rule at other levels", [rule("main", 40, 40)], "other"),
                ("its own rule with two levels", [dict(own, merge_access_levels=own["merge_access_levels"] * 2)], "other"),
                ("a covering rule that lets someone in", [rule("main*", 0, 40)], "other"),
                ("a covering rule that lets a push in", [rule("main*", 40, 0)], "other"),
                ("a wider rule beside its own", [own, rule("ma*", 0, 0)], "other"),
                ("a rule for every branch beside the covering one", [cover, rule("*", 0, 0)], "other"),
                ("its own rule twice", [own, own], "other"),
                ("an entry that names a key", [dict(own, push_access_levels=[
                    {"access_level": 0, "user_id": None, "group_id": None, "deploy_key_id": 3}])], "other")):
            with self.subTest(label):
                self.assertEqual(gitlab.door(rules, "main", levels)[0], want)
        # GitLab's `*` is any run of characters, none included; everything else is itself.
        for pattern, name, want in (("main*", "main", True), ("main*", "main-2", True),
                                    ("main*", "domain", False), ("*", "main", True),
                                    ("m*n", "main", True), ("main", "main", True),
                                    ("main", "main2", False), ("ma.n", "main", False),
                                    ("release/*", "main", False), ("*-stable", "main", False)):
            with self.subTest(pattern=pattern, name=name):
                self.assertEqual(gitlab.covers(pattern, name), want)
        self.assertEqual(gitlab.cover_of("main"), "main*")

    def refused(self, p, word):
        """A refusal: clean, in the part's own words, and no run was started."""
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[press-stage] refused: ", p.stdout)
        self.assertIn(word, p.stdout)
        self.assertIn("this start did nothing", p.stdout)
        self.assertEqual(self.rig.runs2(), [])
        self.assertFalse(os.path.exists(os.path.join(self.rig.state, "status-2.json")))

    def stand(self, **stands):
        with open(os.path.join(self.rig.state, "stands.json"), "w") as f:
            json.dump(dict(stands, schema="press-stands/v1"), f)

    def test_a_start_is_refused_by_the_parts_own_check_and_writes_nothing(self):
        rig = self.rig
        os.makedirs(rig.state)
        self.refused(rig.stage(), "the press's status was not read")
        was = rig.prepared()
        feed_before = rig.entry()
        mark = len(rig.calls_of())
        self.refused(rig.stage("newst"), "'newst' names no update")
        self.refused(rig.stage("20200101T000000Z"), "run 20200101T000000Z is not kept on msa2")
        self.stand(hold={"box": "kopia", "why": "kopia fell back"})
        self.refused(rig.stage(), "the press is held at kopia — kopia fell back")
        self.stand(staged={"run": was["id"], "at": "2026-11-17T19:00:00Z"}, main="closed")
        self.refused(rig.stage(), "an update is staged already (run %s)" % was["id"])
        self.stand(main="closed")
        self.refused(rig.stage(), "main is closed by the press and no update is staged")
        os.remove(os.path.join(rig.state, "stands.json"))
        # None of them read a repo or built anything.
        self.assertEqual(rig.calls_of()[mark:], [])
        # A run that did not end prepared is no update, by its name.
        rig.plan(fail=["a"])
        time.sleep(1.1)
        rig.start()
        failed = rig.record()
        self.assertEqual(failed["outcome"], "not prepared")
        mark = len(rig.calls_of())
        self.refused(rig.stage(failed["id"]), "run %s is no prepared update: its record says "
                                              "not prepared" % failed["id"])
        # An update prepared for other boxes than the press has today.
        boxes = rig.default()["boxes"][:2]
        self.refused(rig.stage(roster=rig.roster(boxes=boxes)),
                     "run %s prepared its update for other repos or boxes than the press has "
                     "today — then the boxes a, b, c, in the repos one, two; today the boxes a, b, "
                     "in the repos one, two — a new update has to be prepared" % was["id"])
        # Nor did these — and the wall's picture is part 1's last word, as it was.
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual((rig.entry()["run"]["part"], rig.entry()["run"]["id"]), (1, failed["id"]))
        self.assertEqual(feed_before["run"]["id"], was["id"])

    def test_a_start_while_a_part_is_running_is_told_which_and_does_nothing(self):
        rig = self.rig
        rig.prepared()
        fd = os.open(os.path.join(rig.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.ftruncate(fd, 0)
        os.pwrite(fd, b"run 20261117T064500Z, pid 4242\n", 0)
        self.refused(rig.stage(), "part 1 is running (run 20261117T064500Z, pid 4242)")
        os.ftruncate(fd, 0)
        os.pwrite(fd, b"part 2, run 20261117T193100Z, pid 4243\n", 0)
        self.refused(rig.stage(), "part 2 is running (part 2, run 20261117T193100Z, pid 4243)")

    def test_what_it_does_not_understand_is_refused_before_anything_is_touched(self):
        rig = self.rig
        for args in ([], ["--roster", rig.roster()], ["--update", "newest", "--roster", rig.roster()],
                     ["--roster", rig.roster(), "--update", "newest", "--more"],
                     ["--roster", os.path.join(self.tmp, "no-roster.json"), "--update", "newest"],
                     ["--roster", rig.roster(keep_days=None), "--update", "newest"],
                     ["--roster", rig.roster(), "--lift", "--more"],
                     ["--lift", "--roster", rig.roster()],
                     ["--roster", rig.roster(through="live"), "--lift"]):
            with self.subTest(args=args[:1] + args[2:3]):
                p = rig.stage(args=args)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("[press-stage] refused: ", p.stderr)
                self.assertIn("usage: press-stage --roster FILE (--update RUN|newest | "
                              "--lift [--anyway] | --boxes)", p.stderr)
        self.assertFalse(os.path.exists(rig.state))

    # -- one part at a time, and one build -----------------------------------------------------

    def test_while_it_runs_part_1_is_told_part_2_is_running_and_the_wall_where_it_stands(self):
        rig = self.rig
        was = rig.prepared()
        rig.plan(sleep={"b": 60})
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.record2()["boxes"]["b"]["state"] == "building")
        rec = rig.record2()
        # The press's one lock and msa2's build lock both say who holds them.
        with open(os.path.join(rig.state, "lock")) as f:
            self.assertEqual(f.read(), "part 2, run %s, pid %d\n" % (rec["id"], proc.pid))
        with open(rig.build_lock) as f:
            self.assertEqual(f.read(), "the press's part 2, run %s, pid %d\n" % (rec["id"], proc.pid))
        self.assertEqual(feed.ask(rig.state), 2)
        # A start of part 1 — its timer's, a hand's — and a second start of part 2.
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[press-prepare] refused: part 2 is running (part 2, run %s, pid %d)"
                      % (rec["id"], proc.pid), p.stdout)
        self.assertEqual(rig.runs(), [was["id"]])
        p = rig.stage()
        self.assertIn("refused: part 2 is running", p.stdout)
        self.assertEqual(len(rig.runs2()), 1)
        # The wall: part 2 in flight at `take`, one box built of three, and which update.
        take = rig.take()
        self.assertEqual((take["st"], take["k"], take["n"], take["doing"]), ("on", 1, 3, "building b"))
        status = rig.status2()
        self.assertEqual((status["newest"]["outcome"], status["finished"], status["process"]["pid"]),
                         ("running", None, proc.pid))
        entry = rig.entry()
        self.assertEqual((entry["run"]["part"], entry["run"]["outcome"], entry["run"]["ok"],
                          entry["run"]["point"]), (2, "running", None, "take"))
        self.assertEqual(entry["run"]["detail"], "the update of run %s: 2 moves" % was["id"])
        self.assertEqual((entry["parts"][0]["live"], entry["parts"][0]["why"]),
                         (False, "part 2 is running"))
        # A stop: nix is ended with it, the record says so, and part 1 would start again.
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, out)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["why"], rec["taken"], rec["gated"]),
                         ("stopped", ["stopped by SIGTERM"], False, None))
        self.assertIn(": stopped, the update not taken — stopped by SIGTERM", out)
        self.assertEqual((rig.take()["st"], rig.take()["failed"]), ("bad", "stopped"))
        entry = rig.entry()
        self.assertEqual((entry["run"]["outcome"], entry["run"]["ok"], entry["parts"][0]["live"]),
                         ("stopped", False, True))
        self.assertEqual(entry["run"]["detail"], "the update of run %s: 2 moves — stopped by SIGTERM"
                         % was["id"])
        self.assertEqual(feed.ask(rig.state), False)

    def test_one_gate_is_not_called_gates(self):
        stage = load_stage()
        self.assertEqual([stage.gates_word(n) for n in (1, 2, 4)], ["1 gate", "2 gates", "4 gates"])

    def test_what_the_program_has_no_name_for_ends_the_run_crashed_and_fails_the_unit(self):
        rig = self.rig
        was = rig.prepared()
        stage = load_stage()

        def boom(*_args):
            raise RuntimeError("a thing nobody named")
        stage.take = boom
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()):
                code = stage.main(["--roster", rig.roster(), "--update", "newest"])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(code, 1, said.getvalue())
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["why"], rec["taken"], rec["gated"]),
                         ("crashed", ["RuntimeError: a thing nobody named"], False, None))
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — crashed: RuntimeError: a "
                                        "thing nobody named" % was["id"])
        self.assertIsNotNone(rec["ended"])
        # The status and the entry are told the ending, and part 1 would start again.
        self.assertEqual(rig.status2()["newest"]["outcome"], "crashed")
        entry = rig.entry()
        self.assertEqual((entry["run"]["part"], entry["run"]["outcome"], entry["run"]["ok"],
                          entry["parts"][0]["live"]), (2, "crashed", False, True))

    def test_a_status_that_cannot_be_written_at_a_station_is_said_once_and_the_run_goes_on(self):
        rig = self.rig
        rig.prepared()
        stage = load_stage()
        real, calls = stage.write_status, []

        def at_stations_only(state, process=None):
            calls.append(process)
            # The start's write is the first, and the end's has no process: both go through.
            if process is not None and len(calls) > 1:
                raise OSError(28, "No space left on device")
            return real(state, process)
        stage.write_status = at_stations_only
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                code = stage.main(["--roster", rig.roster(), "--update", "newest"])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(code, 0, said.getvalue())
        rec = rig.record2()
        self.assertEqual((rec["taken"], rig.take()["st"]), (True, "done"))
        self.assertGreater(len(calls), 4)
        self.assertEqual(said.getvalue().count("part 2's status was not written at a station"), 1)
        self.assertIn("No space left on device", said.getvalue())
        # The end's write went through, so the status has the whole walk after all.
        self.assertEqual(rig.status2()["walk"]["acts"], rec["walk"])

    def hold_build_lock(self, line="nixcache-build, pid 4711\n"):
        fd = os.open(self.rig.build_lock, os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.ftruncate(fd, 0)      # part 1 held it before, and left its own line
        os.pwrite(fd, line.encode(), 0)
        return fd

    def test_it_waits_for_msa2s_build_lock_at_its_station_and_gives_up_by_name(self):
        rig = self.rig
        rig.prepared()
        fd = self.hold_build_lock()
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.take().get("doing") == "waiting for msa2's build lock")
        fcntl.flock(fd, fcntl.LOCK_UN)
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, out)
        rec = rig.record2()
        self.assertEqual((rec["taken"], rec["build_lock"]["had"], rec["build_lock"]["held_by"]),
                         (True, True, "nixcache-build, pid 4711"))
        self.assertIn("msa2's build lock is held by nixcache-build, pid 4711", out)
        # Held past the wait: nothing is read or built, by name.
        fcntl.flock(fd, fcntl.LOCK_EX)
        mark = len(rig.calls_of())
        p = rig.stage(roster=rig.roster(build_wait_s=0))
        rec = self.not_taken(p, "msa2's build lock was not free after 0 s", "nothing was read or built")
        self.assertEqual(rec["build_lock"]["had"], False)
        self.assertEqual([repo["read"] for repo in rec["repos"].values()], ["pending"] * 2)
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual(rig.take()["failed"], "msa2's build lock was not had")

    # -- what is kept ------------------------------------------------------------------------

    def old_run2(self, days, outcome="not staged"):
        """A run of part 2 as an earlier start left it, `days` ago, with its ref in a mirror."""
        when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        run_id = when.strftime("%Y%m%dT%H%M%SZ")
        run_dir = os.path.join(self.rig.state, "runs-2", run_id)
        os.makedirs(os.path.join(run_dir, "systems"))
        acts = [{"id": "take", "name": "take", "ph": "land", "say": "taking", "st": "done",
                 "since": 1, "took_s": 40 + days}]
        with open(os.path.join(run_dir, "record.json"), "w") as f:
            json.dump({"schema": "press-stage/v1", "id": run_id, "outcome": outcome, "why": [],
                       "walk": acts}, f)
        self.rig.in_mirror("one", "update-ref", "refs/taken/" + run_id, self.rig.tips["one"])
        return run_id

    def test_its_runs_are_kept_as_part_1s_are_and_neither_part_touches_the_others(self):
        rig = self.rig
        was = rig.prepared()
        os.makedirs(os.path.join(rig.state, "runs-2"))
        old, young = self.old_run2(9), self.old_run2(3)
        between = self.old_run2(5)
        # Two that ended with the part's product, which no run of today can: the newest of
        # them stays whatever its age, as part 1's newest prepared run does.
        staged_long_ago, staged = self.old_run2(30, "staged"), self.old_run2(20, "staged")
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        new = rig.record2()["id"]
        self.assertEqual(rig.runs2(), sorted([staged, between, young, new]))
        for gone in (old, staged_long_ago):
            self.assertIn("run %s deleted — older than 7 days" % gone, p.stdout)
        self.assertEqual(sorted(ref.split()[0] for ref in rig.taken("one")),
                         sorted("refs/taken/" + run for run in (staged, between, young, new)))
        self.assertEqual(rig.status2()["staged"]["id"], staged)
        # Part 1's run and its ref are where they were, and a run of part 1 leaves part 2's.
        self.assertEqual((rig.runs(), [ref.split()[0] for ref in rig.refs("one")]),
                         ([was["id"]], ["refs/prepared/" + was["id"]]))
        # A station's usual length is the median of what it took in the kept runs: the five
        # that were there when the run started took 43, 45, 49, 60 and 70 seconds.
        self.assertEqual(rig.take(new)["typical_s"], 49)
        time.sleep(1.1)
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.runs2(), sorted([staged, between, young, new]))
        self.assertEqual(len(rig.taken("one")), 4)
        self.assertEqual(len(rig.runs()), 2)

    def test_a_run_that_ended_without_a_word_is_recorded_as_died_by_the_next_start(self):
        rig = self.rig
        rig.prepared()
        rig.plan(sleep={"a": 60})
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.record2()["boxes"]["a"]["state"] == "building")
        dead = rig.record2()["id"]
        proc.kill()
        proc.communicate(timeout=30)
        # Nothing wrote an ending: the status still says running, and the entry is told by
        # the next writer that the run is gone.
        self.assertEqual(rig.status2()["newest"]["outcome"], "running")
        self.assertEqual(feed.compose(rig.state)["run"]["outcome"], "died")
        # (The build it had started outlives it, as on msa2 a killed unit's would not: the
        # stand-in sleeps on and then finds its run's folder gone or swept.)
        rig.plan()
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record2(dead)["outcome"], "died")
        self.assertEqual({act["id"]: act for act in rig.record2(dead)["walk"]}["take"]["failed"],
                         "ended without a word")
        self.assertEqual(rig.record2()["taken"], True)
        self.assertIn("run %s: found still `running` with nothing running — recorded as died" % dead,
                      p.stdout)

    # -- the box repos after the estate's own gate on main ----------------------------------------

    def gate_says(self, status, project="group/one"):
        """What a project's gate on `main` says from now on, to a run that waits on it."""
        with self.rig.gitlab.lock:
            for pipe in self.rig.gitlab.pipelines.values():
                if pipe["project"] == project and pipe.get("ref") == "main":
                    pipe["script"], pipe["reads"] = [status], 0

    def waits_for_the_gate(self):
        """Until the run in flight has merged one, says it waits for one's gate on main, and has
        read that gate once: the station says it waits a write before the first read is in the
        record, and a test that reads the record between the two finds the gate `pending`
        (seen in msa2's build on a loaded NixMain, 2026-11-24)."""
        self.rig.wait_for(lambda: self.rig.runs2()
                          and self.rig.station("merge").get("doing") == "waiting for one's gate"
                          and self.rig.record2()["repos"]["one"]["main_gate"] != "pending")

    def finished(self, proc):
        """A run in flight, waited for to its end, as a finished process."""
        out, _ = proc.communicate(timeout=120)
        return subprocess.CompletedProcess(proc.args, proc.returncode, out, "")

    def test_the_box_repos_merge_only_once_the_estates_own_gate_on_main_has_passed(self):
        # Daniel, 2026-11-23 (D1 A): the press merges the estate's own repo, waits for its own
        # gate on main — which runs on nixci, beside nixci's own build — and only then merges
        # the repos whose boxes take their main by themselves.
        rig = self.rig
        rig.seed()
        prep = rig.prepared()
        rig.all_stage(prep)
        rig.gitlab.main_script["group/one"] = ["running"]
        proc = rig.spawn_stage(roster=rig.staging(stage=dict(part1.STAGE, ceiling_s=60)))
        self.addCleanup(proc.kill)
        self.waits_for_the_gate()
        rec = rig.record2()
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        # While it waits: one is merged and closed; two is neither — its merge request a draft
        # again, so that no hand merges it squashed — and no box has been asked.
        self.assertEqual((one["merged"], one["door"], rig.home_tip("one")),
                         ("merged", "closed", one["commit"]))
        self.assertEqual((two["merged"], two["ready"], rig.home_tip("two")),
                         ("pending", False, rig.tips["two"]))
        (mr,) = rig.gitlab.open("group/two")
        self.assertTrue(mr["title"].startswith(DRAFT), mr["title"])
        self.assertEqual(rig.gitlab.stands("group/one"), [CLOSED_RULE])
        self.open_as_declared("two")
        self.assertEqual((rig.stands()["main"], rig.asks(), one["main_gate"]), ("closed", {}, "wait"))
        merge = rig.station("merge")
        self.assertEqual((merge["st"], merge["k"], merge["n"]), ("on", 1, 2))
        self.assertEqual(rec["clock"], {"from": one["merged_at"], "ceiling_s": 60})
        # The wall says the same, from the press's entry: the band counts the merges under
        # the station, and the tile says what the run waits for.
        run_ = rig.entry()["run"]
        walk_ = {act["id"]: act for act in run_["acts"]}
        self.assertEqual((walk_["merge"]["k"], walk_["merge"]["n"], run_["headline"]),
                         (1, 2, "waiting for one's gate"))
        # The gate passes: two is readied, read again and merged, and every box is asked.
        self.gate_says("success")
        p = self.finished(proc)
        rec = self.staged(p)
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual(one["main_gate"], "green")
        self.assertTrue(one["merged_at"] <= one["main_gate_at"] <= two["merged_at"])
        calls = rig.gitlab.calls
        reads = [n for n, call in enumerate(calls)
                 if call[:2] == ("GET", "group/one") and call[2].startswith("/pipelines?")]
        self.assertGreater(len(reads), 1)
        self.assertLess(reads[-1], calls.index(("PUT", "group/two", "/merge_requests/1/merge")))
        title = two["request"]["title"]
        self.assertEqual([body for method, proj, rest, body in rig.gitlab.sent
                          if (method, proj, rest) == ("PUT", "group/two", "/merge_requests/1")],
                         [{"title": title}, {"title": DRAFT + title}, {"title": title}])
        self.assertIn("one: its own gate on main passed for the merged commit", p.stdout)
        self.assertIn("one: merged !1 — its main is %s" % one["commit"][:12], p.stdout)
        self.assertEqual(p.stdout.count("waiting for its own gate on main"), 1)

    def test_a_red_gate_on_main_holds_the_press_with_no_other_repo_merged(self):
        # Daniel, 2026-11-23 (D2): a gate that did not pass holds the press with the box repos
        # never merged — their merge requests closed by the run's ending, their mains as they
        # were. On a roster that stops after the merge, too: the wait is the merge's own.
        rig = self.rig
        rig.seed()
        rig.prepared()
        rig.gitlab.main_script["group/one"] = [
            "running", "running",
            {"status": "running", "jobs": [{"id": 1, "name": "flake-check", "status": "failed",
                                            "allow_failure": False},
                                           {"id": 2, "name": "lint", "status": "running"}]}]
        p = rig.merge()
        rec = self.held(p, "one: its own gate on main is red for the merged commit — flake-check "
                           "failed in pipeline", "which still runs",
                        "http://gitlab.example/group/one/-/pipelines/",
                        "so no box of that repo is handed the update, and no other repo is merged — "
                        "merged: one; not merged: two", where="one's gate on main")
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["main_gate"], one["main_pipeline"]["status"], one["merged"], one["door"]),
                         ("red", "running", "merged", "closed"))
        self.assertEqual((two["merged"], two["tidied"], rig.home_tip("two")),
                         ("pending", True, rig.tips["two"]))
        self.assertEqual((rig.gitlab.open("group/two"), rig.heads("two")), ([], ["main"]))
        self.open_as_declared("two")
        self.assertEqual((rec["merged"], rec["closed"], rec["stage"], rig.asks()), (False, False, None, {}))
        self.assertEqual(rig.station("merge")["failed"], "one's gate red")
        self.assertNotIn(("PUT", "group/two", "/merge_requests/1/merge"), rig.gitlab.calls)
        # The lift opens one's main and takes the hold away; two's rules it leaves as they are.
        mark = len(rig.gitlab.sent)
        p = rig.lift()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.open_as_declared()
        self.assertEqual([call for call in rig.gitlab.sent[mark:] if call[1] == "group/two"], [])
        self.assertEqual((rig.stands()["main"], rig.stands()["hold"]), ("open", None))

    def test_a_box_repo_whose_main_moved_while_the_press_waited_is_a_hold_by_name(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.main_script["group/one"] = ["running"]
        proc = rig.spawn_stage(roster=rig.staging(stage=dict(part1.STAGE, ceiling_s=60)))
        self.addCleanup(proc.kill)
        self.waits_for_the_gate()
        was = rig.tips["two"]
        landed = rig.land("two", {"docs/notes.md": "a note\n"})
        self.gate_says("success")
        rec = self.held(self.finished(proc),
                        "two: its main moved while the press waited for one's gate on main — it "
                        "stands at %s where the run read %s" % (landed[:12], was[:12]),
                        "merged: one; not merged: two")
        two = rec["repos"]["two"]
        self.assertEqual((two["merged"], two["tidied"], rig.home_tip("two")), ("pending", True, landed))
        self.assertEqual(rig.gitlab.open("group/two"), [])
        self.open_as_declared("two")
        self.assertEqual(rig.gitlab.stands("group/one"), [CLOSED_RULE])
        self.assertEqual((rig.station("merge")["failed"], rig.asks()), ("moved: two", {}))
        self.assertNotIn(("PUT", "group/two", "/merge_requests/1/merge"), rig.gitlab.calls)

    def test_one_clock_from_the_first_merge_bounds_the_wait_for_the_gate_and_every_box(self):
        # Daniel, 2026-11-23 (D3): the boxes' bound counts from the first merge, and the wait
        # for the estate's own gate comes out of it — part 2's unit keeps its hours.
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep, c=lane_text("c"))
        rig.gitlab.main_script["group/one"] = ["running"]
        proc = rig.spawn_stage(roster=rig.staging(stage=dict(part1.STAGE, ceiling_s=6)))
        self.addCleanup(proc.kill)
        self.waits_for_the_gate()
        time.sleep(3)
        self.gate_says("success")
        rec = self.held_at(self.finished(proc), "c", "c: did not stage within 6 s of the first merge")
        clock = rec["clock"]
        self.assertEqual(clock, {"from": rec["repos"]["one"]["merged_at"], "ceiling_s": 6})
        self.assertGreaterEqual(feed_seconds(rec["stage"]["began"]) - feed_seconds(clock["from"]), 2)
        self.assertLessEqual(feed_seconds(rec["ended"]) - feed_seconds(clock["from"]), 7)

    def test_a_run_stopped_while_it_waits_for_the_gate_leaves_a_hold_and_two_as_it_was(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.main_script["group/one"] = ["running"]
        proc = rig.spawn_stage(roster=rig.staging(stage=dict(part1.STAGE, ceiling_s=60)))
        self.addCleanup(proc.kill)
        self.waits_for_the_gate()
        proc.send_signal(signal.SIGTERM)
        p = self.finished(proc)
        self.assertEqual(p.returncode, 1, p.stdout)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["entry"], rec["repos"]["one"]["merged"],
                          rec["repos"]["two"]["merged"]), ("stopped", "closed", "merged", "pending"))
        self.assertEqual(rec["why"], ["stopped by SIGTERM",
                                      "it had closed main for its merge — merged: one; not merged: "
                                      "two: main stays closed, and a hand lifts it on msa2: " + LIFT])
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"]["box"], stands["hold"]["run"]["outcome"]),
                         ("closed", "the merge", "stopped"))
        # What it had not merged is closed behind it, and its main is as it was.
        self.assertEqual((rig.gitlab.open("group/two"), rig.home_tip("two"), rec["repos"]["two"]["tidied"]),
                         ([], rig.tips["two"], True))
        self.open_as_declared("two")
        self.assertEqual(rig.station("merge")["failed"], "stopped")

    # -- every box's stage ---------------------------------------------------------------------

    def staged(self, p):
        """A run that walked the whole part: every repo merged, `main` closed, every box read
        as staged — part 2's product, clean, and the press's entry says which update."""
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"], rec["gated"], rec["merged"], rec["closed"],
                          rec["staged"], rec["through"], rec["why"]),
                         ("staged", True, True, True, True, True, "stage", []))
        stands = self.rig.stands()
        self.assertEqual((stands["main"], stands.get("hold")), ("closed", None))
        self.assertEqual((stands["staged"]["run"], stands["staged"]["by"]),
                         (rec["update"]["run"], rec["id"]))
        self.assertTrue(rec["started"] <= stands["staged"]["at"] <= rec["ended"])
        for name in ("one", "two"):
            self.assertEqual(self.rig.gitlab.stands("group/" + name), [CLOSED_RULE])
        for box in ("a", "b", "c"):
            self.assertEqual(self.rig.station("stage-" + box)["st"], "done", box)
        self.assertEqual(rec["headline"], "3 of 3 staged")
        status = self.rig.status2()
        self.assertEqual((status["staged"]["id"], status["newest"]["update"]["staged"]),
                         (rec["id"], rec["ended"]))
        entry = self.rig.entry()
        self.assertEqual((entry["run"]["outcome"], entry["run"]["ok"], entry["run"]["headline"],
                          entry["stands"]["staged"]["run"], entry["stands"]["main"]),
                         ("staged", True, "3 of 3 staged", rec["update"]["run"], "closed"))
        self.assertIn("merged, main closed, and staged on every box", p.stdout)
        return rec

    def held_at(self, p, where, *words):
        """A run that stopped at the boxes: the unit fails, `main` stays closed, and the hold
        names what the press is held at — the boxes, or a repo's gate."""
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["merged"], rec["closed"], rec["staged"],
                          rec["stage"]["held_at"]), ("held", True, True, False, where))
        stands = self.rig.stands()
        hold = stands["hold"]
        self.assertEqual((stands["main"], stands.get("staged"), hold["box"], hold["lift"], hold["at"]),
                         ("closed", None, where, LIFT, rec["ended"]))
        self.assertEqual((hold["run"]["part"], hold["run"]["id"], hold["run"]["outcome"],
                          hold["run"]["ok"]), (2, rec["id"], "held", False))
        for word in words:
            self.assertIn(word, " | ".join(rec["why"]))
        self.assertIn(" — held at %s, main closed: " % where, rec["detail"])
        self.assertIn("the press is held at %s" % where, p.stdout)
        # Nothing the run walked is left looking as if it were still at work.
        self.assertNotIn("on", [act["st"] for act in rec["walk"]])
        return rec

    def test_every_box_that_staged_the_update_ends_the_run_staged_and_the_entry_says_which(self):
        rig = self.rig
        rig.seed()
        prep = rig.prepared()
        rig.all_stage(prep)
        rec = self.staged(rig.whole())
        want = rig.update_of(prep)
        for box in ("a", "b", "c"):
            got = rec["boxes"][box]
            self.assertEqual((got["stage"], got["stage_brief"], got["said"]["staged"],
                              got["said"]["staged_top"]), ("staged", "staged") + want[box])
            self.assertTrue(got["staged_at"] and got["read_at"])
            self.assertEqual(rig.station("stage-" + box)["did"], "staged")
        # Each box is asked through its own lane, and one that has staged is not asked again.
        self.assertEqual(rig.asks(), {"a": 1, "b": 1, "c": 1})
        # The repo whose boxes wait for its own gate on main had that gate read, for the
        # merged commit and on that branch; the other repo's gate was never waited for. Each
        # repo's pipeline on main was there before its main was closed.
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["main_gate"], one["main_pipeline"]["status"], two["main_gate"],
                          two["main_pipeline"]["status"]), ("green", "success", None, "success"))
        self.assertEqual(rig.gitlab.asked("GET", "group/one", r"^/pipelines\?"),
                         ["/pipelines?sha=%s&ref=main&per_page=20" % one["commit"]] * 2)
        self.assertEqual(rig.gitlab.asked("GET", "group/two", r"^/pipelines\?"),
                         ["/pipelines?sha=%s&ref=main&per_page=20" % two["commit"]])
        self.assertRegex(rec["detail"], " — merged in 2 repos and staged on all 3 boxes; main is "
                                        "closed until every box has booted it$")
        # What is staged is the press, and no update is taken beside it.
        runs = self.turned_away(rig.whole(), "an update is staged already (run %s) — part 3 takes "
                                             "it live" % rec["update"]["run"])
        self.assertEqual(runs, [rec["id"]])
        # The band's three teeth: the second is the moment the run ended staged.
        self.assertEqual(rig.entry()["run"]["update"],
                         {"prepared": prep["ended"], "staged": rec["ended"], "live": None})

    def test_a_box_the_update_changes_nothing_on_counts_as_running_it_already(self):
        # msa2, nas and kopia stamp no commit into their system: an update that changes
        # nothing there is recorded applied on a box that still runs what it booted, and is
        # never staged (modules/deploy-pull.nix). That box has the update all the same.
        rig = self.rig
        prep = rig.prepared()
        commit, system = rig.update_of(prep)["b"]
        rig.all_stage(prep, b=lane_text("b", booted=system, profile=system, applied=commit))
        rec = self.staged(rig.whole())
        self.assertEqual([(rec["boxes"][box]["stage"], rig.station("stage-" + box)["did"])
                          for box in ("a", "b", "c")],
                         [("staged", "staged"), ("running", "runs it already"), ("staged", "staged")])
        self.assertIn("staged on all 3 boxes (b runs it already)", rec["detail"])

    def test_a_failure_with_a_name_ends_the_wait_at_once_and_holds_the_press_at_that_box(self):
        cases = [
            ("a box that quarantined the commit", "quarantined",
             lambda rig, prep: lane_text("b", quarantined=rig.update_of(prep)["b"][0]),
             "b: it quarantined"),
            ("a box that staged the commit with another system than msa2 built", "another system",
             lambda rig, prep: rig.staged_text(prep, "b", staged_top=old_system("x"), profile=old_system("x")),
             "another system than msa2 built"),
            ("a box that boots another system next than the one it staged", "boots another system",
             lambda rig, prep: rig.staged_text(prep, "b", profile=old_system("x")),
             "boots another system next"),
            ("a box that took the commit live with no reboot", "took it live",
             lambda rig, prep: lane_text("b", applied=rig.update_of(prep)["b"][0],
                                         profile=rig.update_of(prep)["b"][1]),
             "it took the update live, with no reboot"),
            ("a box whose stage of the commit failed twice", "failed twice",
             lambda rig, prep: lane_text("b", failed="%s stage 2 2026-11-21T10:00:00Z exit-code/exited/1"
                                         % rig.update_of(prep)["b"][0]),
             "its stage of %s failed twice (exit-code/exited/1, 2026-11-21T10:00:00Z)"),
        ]
        for label, brief, said, words in cases:
            with self.subTest(label):
                tmp = tempfile.mkdtemp(prefix="press-stage-", dir=self.tmp)
                rig = self.rig = Rig(tmp)
                self.addCleanup(rig.gitlab.close)
                prep = rig.prepared()
                # The others have not got that far: a failure is not waited out behind them.
                rig.says("a", rig.staged_text(prep, "a"))
                rig.says("b", said(rig, prep))
                rig.says("c", lane_text("c"))
                began = time.monotonic()
                p = rig.whole(stage=dict(part1.STAGE, ceiling_s=60))
                self.assertLess(time.monotonic() - began, 30)
                if "%s" in words:
                    words = words % rig.update_of(prep)["b"][0][:12]
                rec = self.held_at(p, "b", "b: ", words,
                                   "not read to their end, since the press held first: c")
                self.assertEqual([(rig.station("stage-" + box)["st"], rig.station("stage-" + box).get("failed"))
                                  for box in ("a", "b", "c")],
                                 [("done", None), ("bad", brief), ("wait", None)])
                self.assertEqual((rec["boxes"]["b"]["stage"], rec["boxes"]["c"]["stage"]),
                                 ("failed", "waiting"))
                self.assertEqual(rec["headline"], "1 of 3 staged")
                # The lift takes the hold away and opens main; what a box staged stays staged.
                p = rig.lift_whole()
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertIn("the hold at b is gone — what a box staged stays staged, and "
                              "`manamesh-press boxes` says what each holds", p.stdout)
                self.assertEqual((rig.stands()["main"], rig.stands()["hold"]), ("open", None))
                self.open_as_declared()

    def test_every_failure_a_pass_found_is_named_not_the_first_alone(self):
        rig = self.rig
        prep = rig.prepared()
        want = rig.update_of(prep)
        rig.says("a", lane_text("a", quarantined=want["a"][0]))
        rig.says("b", rig.staged_text(prep, "b"))
        rig.says("c", lane_text("c", applied=want["c"][0], profile=want["c"][1]))
        rec = self.held_at(rig.whole(), "a, c", "a: it quarantined", "c: it names")
        self.assertEqual([rig.station("stage-" + box)["st"] for box in ("a", "b", "c")],
                         ["bad", "done", "bad"])
        self.assertEqual(rec["headline"], "1 of 3 staged")

    def test_a_first_failed_try_is_waited_on_and_the_second_holds(self):
        rig = self.rig
        prep = rig.prepared()
        commit = rig.update_of(prep)["c"][0]
        once = lane_text("c", failed="%s stage 1 2026-11-21T10:00:00Z exit-code/exited/1" % commit)
        twice = lane_text("c", failed="%s stage 2 2026-11-21T10:30:00Z exit-code/exited/1" % commit)
        rig.all_stage(prep, c=[once, once, once, twice])
        p = rig.whole(stage=dict(part1.STAGE, ceiling_s=60))
        rec = self.held_at(p, "c", "c: its stage of %s failed twice" % commit[:12])
        # Three passes waited on the first try; the fourth found the second.
        self.assertEqual(rig.asks("c"), 4)
        self.assertEqual(rig.station("stage-c")["failed"], "failed twice")
        self.assertEqual(rec["boxes"]["c"]["said"]["failed"].split()[2], "2")
        # The journal says the first failed try, and once, however many passes waited on
        # it: the box's next tick is up to half an hour on, and a silence would not say why.
        said = [line for line in p.stdout.splitlines() if "failed once" in line]
        self.assertEqual(len(said), 1, p.stdout)
        self.assertIn("c: its stage of %s failed once (exit-code/exited/1, 2026-11-21T10:00:00Z) — "
                      "it tries again at its next tick" % commit[:12], said[0])

    def test_a_try_that_failed_once_and_then_went_through_is_a_box_that_staged(self):
        # A download that broke fails one tick and passes the next (Daniel: the second).
        rig = self.rig
        prep = rig.prepared()
        commit = rig.update_of(prep)["c"][0]
        once = lane_text("c", failed="%s stage 1 2026-11-21T10:00:00Z exit-code/exited/1" % commit)
        rig.all_stage(prep, c=[once, once, rig.staged_text(prep, "c")])
        rec = self.staged(rig.whole(stage=dict(part1.STAGE, ceiling_s=60)))
        self.assertEqual(rig.asks("c"), 3)
        # A receipt of another commit's failed apply says nothing of this update.
        self.assertEqual(boxes.stage(boxes.parse(lane_text("c", failed="%s stage 9 t how" % ANOTHER)),
                                     commit, rec["boxes"]["c"]["system"], 2)[0], "waiting")

    def test_the_journal_says_each_failed_try_of_the_updates_commit_once_and_no_other(self):
        rig = self.rig
        prep = rig.prepared()
        commit = rig.update_of(prep)["c"][0]
        once = lane_text("c", failed="%s stage 1 2026-11-21T10:00:00Z exit-code/exited/1" % commit)
        twice = lane_text("c", failed="%s stage 2 2026-11-21T10:30:00Z exit-code/exited/1" % commit)
        # b carries the receipt of an older commit's failed apply: its past, not this update's.
        older = lane_text("b", failed="%s stage 5 2026-11-20T09:00:00Z exit-code/exited/1" % ANOTHER)
        rig.all_stage(prep, b=[older, older, rig.staged_text(prep, "b")],
                      c=[once, once, twice, twice, rig.staged_text(prep, "c")])
        p = rig.whole(stage=dict(part1.STAGE, tries=3, ceiling_s=60))
        self.staged(p)
        tries = [line for line in p.stdout.splitlines() if "it tries again at its next tick" in line]
        self.assertEqual(len(tries), 2, p.stdout)
        self.assertIn("c: its stage of %s failed once" % commit[:12], tries[0])
        self.assertIn("c: its stage of %s failed twice" % commit[:12], tries[1])
        self.assertNotIn("b: it runs", p.stdout)

    def test_a_tolerance_of_one_holds_at_the_first_failed_try(self):
        # The roster's number, not the program's: `tries` is where a box holds the press.
        rig = self.rig
        prep = rig.prepared()
        commit = rig.update_of(prep)["c"][0]
        rig.all_stage(prep, c=lane_text("c", failed="%s stage 1 t exit-code/exited/1" % commit))
        self.held_at(rig.whole(stage=dict(part1.STAGE, tries=1, ceiling_s=60)), "c", "failed once")
        self.assertEqual(rig.asks("c"), 1)

    def test_a_gate_on_main_that_ended_badly_is_red_and_holds_with_no_box_asked(self):
        rig = self.rig
        rig.prepared()
        rig.gitlab.main_script["group/one"] = ["running", "failed"]
        for box in ("a", "b", "c"):
            rig.says(box, lane_text(box))
        rec = self.held(rig.whole(stage=dict(part1.STAGE, ceiling_s=60)),
                        "one: its own gate on main is red for the merged commit — pipeline", "failed",
                        where="one's gate on main")
        self.assertEqual((rec["repos"]["one"]["main_gate"], rec["repos"]["two"]["merged"]),
                         ("red", "pending"))
        # The merge ended the run: the boxes' stage was never begun, and no box was asked.
        self.assertEqual((rec["staged"], rec["stage"], rig.asks()), (None, None, {}))
        self.assertEqual([rig.station("stage-" + box)["st"] for box in ("a", "b", "c")], ["wait"] * 3)

    def test_a_gate_on_main_that_cannot_be_read_is_asked_again_and_two_waits_for_it(self):
        rig = self.rig
        prep = rig.prepared()
        seen, away = [], []

        def hook(_method, _project, rest, _body):
            # The read before one's closing finds its pipeline; the gate's next three reads
            # meet a GitLab that is starting.
            if rest.startswith("/pipelines?"):
                seen.append(rest)
                if 2 <= len(seen) <= 4:
                    away.append(rest)
                    return 502, "<html>starting</html>"
        rig.gitlab.hooks.append(hook)
        rig.all_stage(prep)
        p = rig.whole()
        rec = self.staged(p)
        self.assertEqual((rec["repos"]["one"]["main_gate"], len(away)), ("green", 3))
        self.assertEqual(p.stdout.count("one: its own gate on main was not read"), 1)
        self.assertIn("HTTP 502", p.stdout)
        # …and one its GitLab will not show: nothing is read, so nothing is green, two is
        # never merged, and when the clock is out the press holds at that gate.
        rig2 = self.rig = Rig(tempfile.mkdtemp(prefix="press-stage-", dir=self.tmp))
        self.addCleanup(rig2.gitlab.close)
        prep = rig2.prepared()
        rig2.gitlab.hooks.append(lambda method, project, rest, body:
                                 (403, {"message": "403 Forbidden"}) if rest.startswith("/pipelines?") else None)
        rig2.all_stage(prep)
        rec = self.held(rig2.whole(stage=dict(part1.STAGE, ceiling_s=2)),
                        "one: its own gate on main did not pass within 2 s of the first merge — it "
                        "was not read: its GitLab would not show it — 403: 403 Forbidden",
                        "merged: one; not merged: two", where="one's gate on main")
        self.assertEqual((rec["repos"]["one"]["main_gate"], rec["repos"]["two"]["merged"], rig2.asks()),
                         ("unread", "pending", {}))
        self.assertEqual(rig2.station("merge")["failed"], "one's gate: no verdict")

    def gitlab_makes_pipelines_late(self, after_s=0.5):
        """GitLab as the forge showed it on 2026-11-23: it makes a merged commit's pipeline on
        `main` a moment after the merge — and none at all when by then its pusher may no
        longer update the branch («You do not have sufficient permission to run a pipeline
        on 'main'», its CreatePipelineWorker). Returns what it did, per project: True made,
        False refused."""
        rig, merged, made = self.rig, {}, {}

        def hook(method, project, rest, _body):
            if method == "PUT" and rest.endswith("/merge"):
                merged[project] = time.monotonic()
            elif method == "GET" and rest.startswith("/pipelines?") and project in merged:
                if project not in made:
                    if time.monotonic() - merged[project] < after_s:
                        return 200, []
                    made[project] = rig.gitlab.lets(project, "main")
                if not made[project]:
                    return 200, []
            return None
        rig.gitlab.hooks.append(hook)
        return made

    def test_main_is_closed_only_once_its_gitlab_has_made_the_merged_commits_pipeline(self):
        # A closing that comes first leaves the merged commit with no pipeline on main, ever:
        # the estate's own gate never runs, `deploy` never moves, and its boxes never stage.
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep)
        made = self.gitlab_makes_pipelines_late()
        rec = self.staged(rig.whole(stage=dict(part1.STAGE, ceiling_s=60)))
        self.assertEqual(made, {"group/one": True, "group/two": True})
        self.assertEqual((rec["repos"]["one"]["main_gate"], rec["repos"]["one"]["main_pipeline"]["status"],
                          rec["repos"]["two"]["main_pipeline"]["status"]), ("green", "success", "success"))

    def test_a_merged_commit_its_gitlab_makes_no_pipeline_for_holds_at_once_at_that_gate(self):
        # Where the boxes wait for the repo's own gate on main, a merged commit GitLab made no
        # pipeline for — and makes none for once main is closed — holds the press at once, by
        # name, and not when the clock runs out.
        rig = self.rig
        prep = rig.prepared()
        rig.gitlab.main_script["group/one"] = None
        rig.all_stage(prep)
        began = time.monotonic()
        rec = self.held(rig.whole(stage=dict(part1.STAGE, ceiling_s=60)),
                        "one: its GitLab made no pipeline for the merged commit on main while the "
                        "press waited to close it", "so no box of that repo is handed the update",
                        "merged: one; not merged: two", where="one's gate on main")
        self.assertLess(time.monotonic() - began, 40)
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["door"], one["tip"], one["main_pipeline"], two["merged"], rig.asks()),
                         ("closed", one["commit"], None, "pending", {}))
        self.assertEqual(rig.station("merge")["failed"], "one: no pipeline")

    def test_a_box_repo_its_gitlab_makes_no_pipeline_on_main_for_is_said_and_the_run_goes_on(self):
        # Nothing of the press waits for a box repo's own gate: a commit GitLab made no
        # pipeline for there is said, and the run goes on.
        rig = self.rig
        prep = rig.prepared()
        rig.gitlab.main_script["group/two"] = None
        rig.all_stage(prep)
        p = rig.whole(stage=dict(part1.STAGE, ceiling_s=60))
        rec = self.staged(p)
        self.assertIsNone(rec["repos"]["two"]["main_pipeline"])
        self.assertIn("two: its GitLab made no pipeline for the merged commit on main while the press "
                      "waited to close it", p.stdout)

    def test_a_lane_that_is_away_is_unread_and_asked_again_never_failed_and_never_staged(self):
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep, b=["!away", "!away", "!exit 2\nreboot-lane: rejected request 'x'\n",
                               lane_text("b").replace("staged=\n", "staged=unread\n", 1),
                               "booted=/nix/store/x\nprofile=/nix/store/x\n",
                               rig.staged_text(prep, "b")])
        p = rig.whole(stage=dict(part1.STAGE, ceiling_s=60))
        rec = self.staged(p)
        self.assertEqual(rig.asks("b"), 6)
        # Said once, however often the box was away.
        self.assertEqual(p.stdout.count("b: unread — "), 1)
        self.assertIn("b: unread — its lane ended 255 — ssh: connect to host 192.0.2.1 port 22: "
                      "Connection timed out; asked again at every pass", p.stdout)
        self.assertEqual(rec["boxes"]["b"]["stage"], "staged")

    def test_a_box_that_does_not_stage_holds_the_press_at_the_ceiling_with_its_last_word(self):
        rig = self.rig
        prep = rig.prepared()
        rig.says("a", rig.staged_text(prep, "a"))
        rig.says("c", lane_text("c"))
        rig.away("b")
        began = time.monotonic()
        rec = self.held_at(rig.whole(stage=dict(part1.STAGE, ceiling_s=2)), "b, c",
                           "b: did not stage within 2 s of the first merge — its lane ended 255",
                           "c: did not stage within 2 s of the first merge — it runs 000000000000 — the "
                           "update's %s has not reached it" % rig.update_of(prep)["c"][0][:12])
        self.assertGreater(time.monotonic() - began, 2)
        self.assertEqual([(rig.station("stage-" + box)["st"], rig.station("stage-" + box).get("failed"))
                          for box in ("a", "b", "c")],
                         [("done", None), ("bad", "did not stage"), ("bad", "did not stage")])
        self.assertEqual((rec["boxes"]["b"]["stage"], rec["boxes"]["c"]["stage"]), ("unread", "waiting"))
        # A box that was never read keeps nothing a reader could take for its words.
        self.assertIsNone(rec["boxes"]["b"]["said"])

    def test_a_lane_that_hangs_is_cut_at_its_bound_and_is_unread(self):
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep, c=["!sleep 30\n" + rig.staged_text(prep, "c"), rig.staged_text(prep, "c")])
        began = time.monotonic()
        p = rig.whole(stage=dict(part1.STAGE, ask_s=1, ceiling_s=60))
        self.staged(p)
        self.assertLess(time.monotonic() - began, 25)
        self.assertIn("c: unread — its lane did not answer in 1 s", p.stdout)

    def test_a_run_stopped_while_it_reads_the_boxes_leaves_a_hold_and_says_what_had_staged(self):
        rig = self.rig
        prep = rig.prepared()
        rig.says("a", rig.staged_text(prep, "a"))
        rig.says("b", lane_text("b"))
        rig.says("c", lane_text("c"))
        proc = rig.spawn_stage(roster=rig.staging(stage=dict(part1.STAGE, poll_s=1, ceiling_s=120)))
        rig.wait_for(lambda: rig.runs2() and rig.record2()["boxes"]["c"]["stage"] == "waiting")
        # The pass that wrote that has made all its writes — the record first, the wall's
        # entry after it — once c is asked again: only then is there a "before" to hold to.
        first = rig.asks("c")
        rig.wait_for(lambda: rig.asks("c") > first)
        # A pass that hears nothing new writes nothing: the boxes are asked again, and the
        # record and the wall's entry stay as they were.
        files = [os.path.join(rig.state, "runs-2", rig.runs2()[-1], "record.json"),
                 os.path.join(rig.state, "feed.json")]
        was, asked = [os.stat(path).st_mtime_ns for path in files], rig.asks("c")
        rig.wait_for(lambda: rig.asks("c") >= asked + 2)
        self.assertEqual([os.stat(path).st_mtime_ns for path in files], was)
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1, out)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["merged"], rec["staged"]), ("stopped", True, False))
        self.assertIn("it was reading the boxes' stage: a had staged — the others were not read "
                      "to their end", " | ".join(rec["why"]))
        hold = rig.stands()["hold"]
        self.assertEqual((rig.stands()["main"], hold["box"], hold["run"]["outcome"]),
                         ("closed", "the boxes' stage", "stopped"))
        self.assertEqual([rig.station("stage-" + box)["st"] for box in ("a", "b", "c")],
                         ["done", "bad", "bad"])
        self.assertIn("the press is held at the boxes' stage", out)

    def test_a_roster_that_stops_at_the_merge_asks_no_box(self):
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep)
        self.merged(rig.merge())
        self.assertEqual(rig.asks(), {})
        rec = rig.record2()
        self.assertEqual((rec["staged"], rec["stage"], rec["headline"]), (None, None, None))
        self.assertEqual([rig.station("stage-" + box)["st"] for box in ("a", "b", "c")], ["wait"] * 3)
        self.assertNotIn("staged", rig.stands())

    def test_an_entry_that_will_not_take_the_stage_is_a_hold_not_a_staged_update_nobody_names(self):
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep, c=[lane_text("c"), lane_text("c"), rig.staged_text(prep, "c")])
        mod = load_stage()
        real = mod.feed.write_stands

        def write(state, **changes):
            if "staged" in changes:
                raise OSError("the disk is full")
            return real(state, **changes)
        mod.feed.write_stands = write
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = mod.main(["--roster", rig.staging(stage=dict(part1.STAGE, ceiling_s=60)),
                                 "--update", "newest"])
        finally:
            os.environ.clear()
            os.environ.update(old)
            mod.feed.write_stands = real
        rec = rig.record2()
        self.assertEqual((code, rec["outcome"], rec["staged"]), (1, "held", True))
        self.assertIn("every box staged the update, and the press's entry was not told: the disk "
                      "is full", rec["why"][0])
        self.assertEqual((rig.stands()["main"], rig.stands()["hold"]["box"], rig.stands().get("staged")),
                         ("closed", "the boxes' stage", None))
        self.assertIn("the press is held at the boxes' stage", out.getvalue())

    # -- the lift, with an update staged ---------------------------------------------------------

    def staged_run(self, **change):
        """A run that ended staged, on a seeded entry: its preparation and its record."""
        rig = self.rig
        rig.seed()
        prep = rig.prepared()
        rig.all_stage(prep)
        return prep, self.staged(rig.whole(**change))

    def test_the_lift_marks_a_staged_update_live_once_every_box_has_booted_it(self):
        rig = self.rig
        prep, rec = self.staged_run()
        # A box that rebooted and whose tick has not come round yet still names the commit
        # as staged: it has booted the update all the same.
        commit, system = rig.update_of(prep)["b"]
        rig.says("a", rig.booted_text(prep, "a"))
        rig.says("b", lane_text("b", booted=system, profile=system, staged=commit, staged_top=system))
        rig.says("c", rig.booted_text(prep, "c"))
        before = time.time()
        p = rig.lift_whole()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"], stands["staged"]), ("open", None, None))
        self.assertEqual((stands["live"]["run"], stands["live"]["by"]),
                         (rec["update"]["run"], "the lift, by hand"))
        self.assertGreaterEqual(feed_seconds(stands["live"]["at"]), int(before))
        self.open_as_declared()
        for box, word in (("a", "runs"), ("b", "which it staged for"), ("c", "runs")):
            self.assertRegex(p.stdout, r"%s: booted — it booted \S+%s %s" % (box, "," if box == "b" else " and", word))
        self.assertIn("the update of run %s is live: every box booted what it staged"
                      % rec["update"]["run"], p.stdout)
        entry = rig.entry()
        self.assertEqual((entry["stands"]["staged"], entry["stands"]["live"]["run"],
                          entry["stands"]["main"]), (None, rec["update"]["run"], "open"))
        # Open again and nothing staged — and the update that went live is not taken again,
        # whether a start names it or says `newest` ([[press-refuses-live-update]]): refused
        # in the check's words, with no run started and nothing read or built.
        live = feed.WENT_LIVE % (rec["update"]["run"], stands["live"]["at"])
        self.assertEqual(feed.stage_check(rig.state), (live, None))
        runs, mark = rig.runs2(), len(rig.calls_of())
        for update in ("newest", rec["update"]["run"]):
            with self.subTest(update=update):
                p = rig.stage(update, roster=rig.staging())
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertIn("[press-stage] refused: %s — this start did nothing" % live, p.stdout)
        self.assertEqual((rig.runs2(), rig.calls_of()[mark:]), (runs, []))
        # The next update part 1 prepares is the one a start takes.
        time.sleep(1.1)
        after = rig.prepared(moving=False)
        self.assertNotEqual(after["id"], rec["update"]["run"])
        self.assertEqual(feed.stage_check(rig.state), (None, after))

    def test_the_lift_opens_nothing_while_a_box_has_not_booted_the_update_unless_told_anyway(self):
        rig = self.rig
        prep, rec = self.staged_run()
        rig.says("a", rig.booted_text(prep, "a"))
        rig.says("c", rig.booted_text(prep, "c"))
        was = rig.stands()
        for label, answer, word in (
                ("a box that still has it staged", rig.staged_text(prep, "b"),
                 "b: not booted — it has"),
                ("a box that booted another commit's system", lane_text("b", boot_id="boot-2"),
                 "b: not booted — it booted"),
                ("a box that cannot be asked", None, "b: unread — its lane ended 255")):
            with self.subTest(label):
                rig.says("b", answer) if answer is not None else rig.away("b")
                p = rig.lift_whole()
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn(word, p.stdout)
                self.assertIn("not lifted: the update of run %s is staged and has not booted on b "
                              "— nothing was opened, and main stays closed" % rec["update"]["run"],
                              p.stdout)
                self.assertIn("manamesh-press lift --anyway", p.stdout)
                self.assertEqual(rig.stands(), was)
                for name in ("one", "two"):
                    self.assertEqual(rig.gitlab.stands("group/" + name), [CLOSED_RULE])
        # Told anyway: main opens and the stage leaves the entry — and nothing is marked
        # live, so the days since the estate last took an update go on counting.
        p = rig.lift_whole("--anyway")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"], stands["staged"], stands["live"]),
                         ("open", None, None, was["live"]))
        self.open_as_declared()
        self.assertIn("is no longer staged in the entry — it was NOT marked live: not booted on b",
                      p.stdout)

    def test_a_lift_told_anyway_with_every_box_booted_marks_the_update_live_all_the_same(self):
        rig = self.rig
        prep, rec = self.staged_run()
        for box in ("a", "b", "c"):
            rig.says(box, rig.booted_text(prep, box))
        p = rig.lift_whole("--anyway")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.stands()["live"]["run"], rec["update"]["run"])

    def test_a_staged_update_whose_record_is_gone_is_not_lifted_unread_and_anyway_marks_nothing(self):
        rig = self.rig
        prep, rec = self.staged_run()
        for box in ("a", "b", "c"):
            rig.says(box, rig.booted_text(prep, box))
        was = rig.stands()
        shutil.move(os.path.join(rig.state, "runs-2", rec["id"]), os.path.join(rig.tmp, "gone"))
        p = rig.lift_whole()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("what each box was to boot was not read — the record of run %s was not read"
                      % rec["id"], p.stdout)
        self.assertEqual(rig.stands(), was)
        self.assertEqual(rig.asks("a"), 1)  # no box was asked for the lift
        p = rig.lift_whole("--anyway")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["staged"], stands["live"]), ("open", None, was["live"]))

    def test_a_hold_is_lifted_without_a_read_of_the_boxes_and_what_is_staged_stays_named(self):
        # No station of part 2 leaves a hold with an update staged; part 3 will be the first
        # that can. A hold is lifted as it always was: no box is asked, and the lift does not
        # decide what becomes of the staged update.
        rig = self.rig
        rig.prepared()
        rec = self.merged(rig.merge())
        staged = {"run": rec["update"]["run"], "at": "2026-11-21T10:00:00Z", "by": rec["id"]}
        feed.write_stands(rig.state, main="closed", staged=staged,
                          hold={"box": "nas", "at": "2026-11-21T10:05:00Z", "why": "a drill",
                                "lift": LIFT, "run": None})
        p = rig.lift_whole()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.asks(), {})
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"], stands["staged"]), ("open", None, staged))
        self.assertIn("the hold at nas is gone", p.stdout)
        self.open_as_declared()

    def test_a_hold_part_3_left_at_open_is_lifted_with_the_boxes_read_and_the_update_marked_live(self):
        # Daniel, D3 of [[pi-consolidation]] #59: where part 3 held at its last station, every box
        # had booted the update and `main` did not open. Lifted, it reads the boxes as a lift with
        # no hold does — marks the update live and opens `main` — so part 3 is not offered again.
        rig = self.rig
        prep, rec = self.staged_run()
        staged = rig.stands()["staged"]
        part3 = {"part": 3, "id": "20261125T200000Z", "outcome": "held", "ok": False}
        hold = {"box": "open", "at": "2026-11-25T20:40:00Z", "why": "main was not opened: …",
                "lift": LIFT, "run": part3}
        feed.write_stands(rig.state, hold=hold)
        # A box that has not booted it there: nothing opens and the hold stands — the lift says
        # which box, as without a hold.
        rig.says("a", rig.booted_text(prep, "a"))
        rig.says("b", rig.staged_text(prep, "b"))
        rig.says("c", rig.booted_text(prep, "c"))
        p = rig.lift_whole()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("has not booted on b", p.stdout)
        self.assertEqual((rig.stands()["hold"]["box"], rig.stands()["staged"]), ("open", staged))
        # Every box booted: the update marked live by the hand's lift, `main` open, the hold and
        # the stage gone — every box read once more.
        rig.says("b", rig.booted_text(prep, "b"))
        asked = rig.asks()
        p = rig.lift_whole()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        stands = rig.stands()
        self.assertEqual((stands["main"], stands["hold"], stands["staged"]), ("open", None, None))
        self.assertEqual((stands["live"]["run"], stands["live"]["by"]), (staged["run"], "the lift, by hand"))
        self.assertEqual({box: rig.asks(box) - asked.get(box, 0) for box in ("a", "b", "c")},
                         {"a": 1, "b": 1, "c": 1})
        self.assertIn("the update of run %s is live: every box booted what it staged" % staged["run"],
                      p.stdout)
        self.open_as_declared()

    def test_a_hold_at_open_of_another_part_or_with_nothing_staged_is_lifted_as_any_hold(self):
        load = load_stage()
        staged = {"run": "20261125T064500Z", "at": "2026-11-25T08:00:00Z", "by": "20261125T070000Z"}
        part3 = {"box": "open", "run": {"part": 3, "id": "x"}}
        self.assertTrue(load.reads_the_boxes(None, staged))
        self.assertTrue(load.reads_the_boxes(part3, staged))
        self.assertFalse(load.reads_the_boxes(part3, None))
        self.assertFalse(load.reads_the_boxes({"box": "open", "run": {"part": 2, "id": "x"}}, staged))
        self.assertFalse(load.reads_the_boxes({"box": "open", "run": None}, staged))
        self.assertFalse(load.reads_the_boxes({"box": "nas", "run": {"part": 3, "id": "x"}}, staged))
        self.assertFalse(load.reads_the_boxes(None, None))

    def test_a_lift_with_nothing_staged_reads_no_box(self):
        rig = self.rig
        rig.prepared()
        self.merged(rig.merge())
        p = rig.lift_whole()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.asks(), {})
        self.assertEqual(rig.stands()["main"], "open")
        self.assertNotIn("live", rig.stands())

    # -- what every box says ---------------------------------------------------------------------

    def test_the_boxes_are_shown_as_they_are_while_the_press_holds_them_to_nothing(self):
        rig = self.rig
        commit = "a" * 40
        rig.says("a", lane_text("a", applied=commit))
        rig.says("b", lane_text("b", applied=commit, staged=ANOTHER, staged_top=old_system("next"),
                                profile=old_system("next")))
        p = rig.boxes_cmd()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(lines[0], "nothing is staged by the press and nothing holds it — each "
                                   "box as it is:")
        self.assertRegex(lines[1], r"^a +booted 00000000…-nixos-system-a-before, runs aaaaaaaaaaaa$")
        self.assertRegex(lines[2], r"^b +booted 00000000…-nixos-system-b-before, runs aaaaaaaaaaaa, "
                                   r"staged ffffffffffff as 00000000…-nixos-system-next-before: a "
                                   r"reboot takes it live$")
        # A box that could not be asked is never shown as fine: the line says so, and so
        # does the exit.
        self.assertRegex(lines[3], r"^c +unread — its lane ended 255 — ssh: connect to host")
        # Read-only: no state folder was made, and no lock taken.
        self.assertFalse(os.path.exists(rig.state))
        rig.says("c", lane_text("c"))
        self.assertEqual(rig.boxes_cmd().returncode, 0)

    def test_the_boxes_are_held_to_the_update_that_is_staged_and_asked_beside_a_part(self):
        rig = self.rig
        prep, rec = self.staged_run()
        rig.says("a", rig.booted_text(prep, "a"))
        rig.says("c", lane_text("c", quarantined=ANOTHER))
        # Beside a part: the press's lock is another's, and the boxes are asked all the same.
        fd = os.open(os.path.join(rig.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        was = {name: os.stat(os.path.join(rig.state, name)).st_mtime_ns
               for name in ("stands.json", "feed.json", "status-2.json")}
        p = rig.boxes_cmd()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(lines[0], "held to the update of run %s, staged by run %s:"
                         % (rec["update"]["run"], rec["id"]))
        self.assertRegex(lines[1], r"^a +booted — it booted \S+ and runs [0-9a-f]{12}$")
        self.assertRegex(lines[2], r"^b +staged — it staged [0-9a-f]{12} as \S+, which it boots next$")
        self.assertRegex(lines[3], r"^c +waiting — it runs 000000000000 — the update's [0-9a-f]{12} "
                                   r"has not reached it$")
        self.assertEqual(was, {name: os.stat(os.path.join(rig.state, name)).st_mtime_ns for name in was})

    def test_the_boxes_are_held_to_the_update_a_hold_was_staging(self):
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep, b=lane_text("b", quarantined=rig.update_of(prep)["b"][0]))
        rec = self.held_at(rig.whole(), "b", "b: it quarantined")
        p = rig.boxes_cmd()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(lines[0], "held to the update run %s was staging when the press was held "
                                   "at b:" % rec["id"])
        self.assertRegex(lines[1], r"^a +staged — ")
        self.assertRegex(lines[2], r"^b +failed — it quarantined [0-9a-f]{12}")

    def test_the_boxes_say_first_why_the_press_holds_them_to_nothing(self):
        rig = self.rig
        for box in "abc":
            rig.says(box, lane_text(box))
        os.makedirs(rig.state)
        # `main` closed with neither a hold nor a stage, and no status of part 2 to say which
        # run closed it: that is said, the boxes are shown as they are, and the exit is 1.
        feed.write_stands(rig.state, main="closed")
        p = rig.boxes_cmd()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertRegex(lines[0], r"^main is closed by the press, its entry names neither a hold "
                                   r"nor a stage, and which run closed it was not read — part 2's "
                                   r"status was not read: .*; each box is shown as it is$")
        self.assertRegex(lines[1], r"^a +booted 00000000…-nixos-system-a-before, runs 000000000000$")
        self.assertEqual(len(lines), 4)
        # A hold that names no run of part 2: the hold is said, and no box is held to anything.
        feed.write_stands(rig.state, main="closed",
                          hold={"box": "nas", "at": "2026-11-21T10:05:00Z", "why": "a hand's",
                                "lift": LIFT, "run": None})
        p = rig.boxes_cmd()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(lines[0], "the press is held at nas, and that hold names no run of part 2 "
                                   "to hold the boxes to — each box as it is:")
        self.assertRegex(lines[1], r"^a +booted 00000000…-nixos-system-a-before, runs 000000000000$")
        # An entry that could not be read is not "nothing staged": one line says it was not
        # read, the exit says so too, and no line claims that nothing holds the press.
        with open(feed.stands_path(rig.state), "w") as f:
            f.write("{ this is no entry")
        p = rig.boxes_cmd()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertRegex(lines[0], r"^where the press stands was not read — .*; each box is shown "
                                   r"as it is$")
        self.assertRegex(lines[1], r"^a +booted ")
        self.assertNotIn("nothing holds it", p.stdout)
        self.assertEqual(len(lines), 4)

    def test_with_main_closed_and_no_hold_the_boxes_are_held_to_the_run_that_closed_it(self):
        # Asked beside a run that waits for its boxes — the hours this command is for — and
        # after that run died: the entry says `main` closed and names neither a hold nor a
        # stage, the part's status names the run, and its record what each box is to stage.
        rig = self.rig
        prep = rig.prepared()
        rig.says("a", rig.staged_text(prep, "a"))
        rig.says("b", lane_text("b"))
        rig.says("c", lane_text("c"))
        proc = rig.spawn_stage(roster=rig.staging(stage=dict(part1.STAGE, poll_s=1, ceiling_s=120)))
        self.addCleanup(proc.kill)
        rig.wait_for(lambda: rig.runs2() and rig.record2()["boxes"]["c"]["stage"] == "waiting")
        run = rig.runs2()[-1]
        first = ("held to the update of run %s, which closed main for its merge and has not ended, "
                 "or died there — the press's entry names neither a hold nor a stage, and `%s` "
                 "opens main once no part runs:" % (run, LIFT))
        for label in ("beside the run", "after it was killed"):
            with self.subTest(label):
                p = rig.boxes_cmd()
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                lines = p.stdout.splitlines()
                self.assertEqual(lines[0], first)
                self.assertRegex(lines[1], r"^a +staged — it staged [0-9a-f]{12} as \S+, which it boots next$")
                self.assertRegex(lines[2], r"^b +waiting — it runs 000000000000 — the update's "
                                           r"[0-9a-f]{12} has not reached it$")
            proc.kill()
            proc.communicate(timeout=60)
        self.assertEqual((rig.stands()["main"], rig.stands().get("hold"), rig.stands().get("staged")),
                         ("closed", None, None))

    def test_after_a_run_that_stops_at_its_merge_the_boxes_are_held_to_what_it_merged(self):
        rig = self.rig
        prep = rig.prepared()
        rig.all_stage(prep, c=lane_text("c"))
        self.merged(rig.merge())
        p = rig.boxes_cmd()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(lines[0], "held to the update of run %s, which closed main for its merge and "
                                   "ended `not staged` — the press's entry names neither a hold nor a "
                                   "stage, and `%s` opens main once no part runs:" % (rig.runs2()[-1], LIFT))
        self.assertRegex(lines[1], r"^a +staged — ")
        self.assertRegex(lines[3], r"^c +waiting — ")

    def test_what_a_box_says_of_itself_tells_a_stage_from_a_live_switch(self):
        new = "/nix/store/%s-nixos-system-b-new" % ("1" * 32)
        other = "/nix/store/%s-nixos-system-b-other" % ("2" * 32)

        def line(**said):
            return boxes.stands(boxes.parse(lane_text("b", **said)))

        was = "booted 00000000…-nixos-system-b-before"
        for label, said, want in (
                ("a box that runs what it booted", {}, was + ", runs 000000000000"),
                # Every landing without the press's marker leaves a box so: it waits for nothing.
                ("one that switched live since its boot", dict(profile=new, applied=ANOTHER),
                 was + ", switched live to 11111111…-nixos-system-b-new since, runs ffffffffffff"),
                ("one that staged what it boots next", dict(profile=new, staged=ANOTHER, staged_top=new),
                 was + ", runs 000000000000, staged ffffffffffff as 11111111…-nixos-system-b-new: a "
                       "reboot takes it live"),
                ("one that staged one system and boots another next",
                 dict(profile=other, staged=ANOTHER, staged_top=new),
                 was + ", boots 22222222…-nixos-system-b-other next, runs 000000000000, staged "
                       "ffffffffffff as 11111111…-nixos-system-b-new"),
                ("one that has booted its stage, its tick not yet round",
                 dict(booted=new, profile=new, staged=ANOTHER, staged_top=new),
                 "booted 11111111…-nixos-system-b-new, runs 000000000000, staged ffffffffffff, which "
                 "it has booted — its next tick records it applied"),
                # Neither a stage nor a live switch is claimed of a stage that was not read.
                ("one whose stage was not read", dict(profile=new, staged="unread", staged_top="unread"),
                 was + ", boots 11111111…-nixos-system-b-new next, runs 000000000000, its `staged` "
                       "was not read on the box"),
                ("one whose staged system alone was not read", dict(profile=new, staged_top="unread"),
                 was + ", boots 11111111…-nixos-system-b-new next, runs 000000000000"),
                ("a quarantine and a receipt",
                 dict(quarantined=ANOTHER, failed=ANOTHER + " switch 2 t how"),
                 was + ", runs 000000000000, quarantined ffffffffffff, its switch of ffffffffffff "
                       "failed twice")):
            with self.subTest(label):
                self.assertEqual(line(**said), want)

    # -- the judgments, by themselves ------------------------------------------------------------

    def test_how_a_box_stands_to_an_update_is_read_off_its_own_words_and_off_nothing_else(self):
        commit, system = "c" * 40, "/nix/store/%s-nixos-system-b-new" % ("1" * 32)

        def judged(**said):
            return boxes.stage(boxes.parse(lane_text("b", **said)), commit, system, 2)[:2]

        staged = dict(staged=commit, staged_top=system, profile=system)
        for label, said, want in (
                ("staged, as msa2 built it, and its next boot", staged, ("staged", "staged")),
                ("staged, with a stage of an earlier commit long applied",
                 dict(staged, applied=ANOTHER), ("staged", "staged")),
                ("applied, and booted on it", dict(applied=commit, booted=system, profile=system),
                 ("running", "runs it already")),
                ("applied and booted on it, with another system as its next boot",
                 dict(applied=commit, booted=system), ("failed", "took it live")),
                ("applied, live, on the system it booted before",
                 dict(applied=commit, profile=system), ("failed", "took it live")),
                ("staged as another system", dict(staged, staged_top=old_system("z")),
                 ("failed", "another system")),
                ("staged as msa2's, and another one boots next", dict(staged, profile=old_system("z")),
                 ("failed", "boots another system")),
                ("quarantined", dict(quarantined=commit), ("failed", "quarantined")),
                ("another commit quarantined", dict(quarantined=ANOTHER), ("waiting", "not there yet")),
                ("another commit staged", dict(staged=ANOTHER, staged_top=system, profile=system),
                 ("waiting", "not there yet")),
                ("one failed try", dict(failed=commit + " stage 1 t how"), ("waiting", "a try failed")),
                ("two failed tries", dict(failed=commit + " stage 2 t how"), ("failed", "failed twice")),
                ("seven failed tries", dict(failed=commit + " stage 7 t how"), ("failed", "failed 7 times")),
                ("a switch that failed twice", dict(failed=commit + " switch 2 t how"),
                 ("failed", "failed twice")),
                ("a receipt whose count is no number", dict(failed=commit + " stage many t how"),
                 ("unread", "unread on the box")),
                ("a receipt of another commit", dict(failed=ANOTHER + " stage 5 t how"),
                 ("waiting", "not there yet")),
                ("a state file the box could not read", dict(staged="unread"),
                 ("unread", "unread on the box")),
                ("a receipt the box could not read", dict(failed="unread"), ("unread", "unread on the box")),
                ("an applied the box could not read", dict(applied="unread"), ("unread", "unread on the box")),
                ("no system named as booted", dict(booted=""), ("unread", "unread on the box")),
                ("no system named as its next boot", dict(staged, profile=""), ("unread", "unread on the box")),
                ("nothing of the update at all", {}, ("waiting", "not there yet"))):
            with self.subTest(label):
                self.assertEqual(judged(**said), want)
        # Each of the wall's few words fits under a station.
        for said in (staged, dict(quarantined=commit), dict(failed=commit + " stage 12 t how")):
            self.assertLessEqual(len(judged(**said)[1]), 27)

    def test_whether_a_box_has_booted_an_update_is_read_off_its_own_words(self):
        commit, system = "c" * 40, "/nix/store/%s-nixos-system-b-new" % ("1" * 32)

        def judged(**said):
            return boxes.boot(boxes.parse(lane_text("b", **said)), commit, system)[0]

        for label, said, want in (
                ("booted on it and applied", dict(booted=system, profile=system, applied=commit), "booted"),
                ("booted on it, its tick not yet round",
                 dict(booted=system, profile=system, staged=commit, staged_top=system), "booted"),
                ("staged and not booted", dict(profile=system, staged=commit, staged_top=system),
                 "not booted"),
                ("booted on it and naming another commit", dict(booted=system, profile=system),
                 "not booted"),
                ("on another system altogether", {}, "not booted"),
                ("a state file the box could not read",
                 dict(booted=system, profile=system, applied="unread"), "unread"),
                ("no system named as booted", dict(booted=""), "unread")):
            with self.subTest(label):
                self.assertEqual(judged(**said), want)

    def test_a_lanes_answer_is_whole_or_it_is_no_answer(self):
        rig = self.rig
        box = rig.default()["boxes"][0]
        for label, answer, word in (
                ("a box that is away", None, "its lane ended 255 — ssh: connect to host"),
                ("a lane that refuses the word", "!exit 2\nreboot-lane: rejected request 'stat'\n",
                 "its lane ended 2 — reboot-lane: rejected request 'stat'"),
                ("an answer without a line", "booted=/nix/store/x\nprofile=/nix/store/x\n",
                 "its lane answered without boot_id, staged, staged_top, applied, quarantined, failed"),
                ("an answer of the older lane, which has no receipt's line",
                 lane_text("a").replace("failed=\n", ""), "its lane answered without failed"),
                ("an answer that comes too late", "!sleep 5\n" + lane_text("a"),
                 "its lane did not answer in 1 s")):
            with self.subTest(label):
                rig.says("a", answer) if answer is not None else rig.away("a")
                with self.assertRaises(boxes.Unread) as caught:
                    boxes.ask(box, 1)
                self.assertIn(word, str(caught.exception))
        with self.assertRaises(boxes.Unread) as caught:
            boxes.ask(dict(box, lane=[os.path.join(rig.tmp, "no-such-lane")]), 1)
        self.assertIn("its lane was not asked", str(caught.exception))
        rig.says("a", lane_text("a", pool="ONLINE") + "a line that says nothing\n")
        said = boxes.ask(box, 5)
        self.assertEqual((said["applied"], said["pool"], said["failed"]), (OLD_COMMIT, "ONLINE", ""))
        self.assertEqual(boxes.receipt("%s stage 2 2026-11-20T09:15:18Z exit-code/exited/1" % ANOTHER),
                         {"commit": ANOTHER, "kind": "stage", "tries": 2,
                          "when": "2026-11-20T09:15:18Z", "how": "exit-code/exited/1"})
        self.assertIsNone(boxes.receipt(""))

    def test_a_branchs_own_gate_is_read_off_its_newest_pipeline_and_its_jobs(self):
        failed = [{"name": "flake-check", "status": "failed", "allow_failure": False}]
        lost = [{"name": "flake-check", "status": "failed", "failure_reason": "runner_system_failure"}]
        for label, pipe, found, want in (
                ("no pipeline yet", None, None, "wait"),
                ("one that runs", {"id": 7, "status": "running"}, [], "wait"),
                ("one that passed", {"id": 7, "status": "success"}, None, "green"),
                ("one that failed", {"id": 7, "status": "failed"}, failed, "red"),
                ("one that was cancelled", {"id": 7, "status": "canceled"}, [], "red"),
                ("one whose job failed while it runs", {"id": 7, "status": "running"}, failed, "red"),
                ("one whose job the runner lost", {"id": 7, "status": "running"}, lost, "wait")):
            with self.subTest(label):
                self.assertEqual(gitlab.branch_verdict(pipe, found)[0], want)

    def test_a_pipeline_of_the_merge_request_or_of_another_commit_is_never_read_as_mains_gate(self):
        # The same commit has the merge request's own pipeline, under another ref, and a
        # GitLab that ignored the question's `ref` or `sha` would hand it over: a red one
        # there must not hold the press, and a green one must not stand in for main's.
        rig = self.rig
        repo = dict(rig.default()["repos"]["one"], branch="main")
        commit = "c" * 40
        rig.gitlab.hooks.append(lambda method, project, rest, body: (200, [
            {"id": 900, "sha": commit, "ref": "refs/merge-requests/7/head", "status": "failed"},
            {"id": 901, "sha": ANOTHER, "ref": "main", "status": "success"},
            {"id": "x", "sha": commit, "ref": "main", "status": "success"},
            "not a pipeline"]) if rest.startswith("/pipelines?") else None)
        self.assertEqual(gitlab.branch_pipelines(repo, commit), [])
        rig.gitlab.hooks[:] = [lambda method, project, rest, body: (200, [
            {"id": 41, "sha": commit, "ref": "main", "status": "failed"},
            {"id": 44, "sha": commit, "ref": "main", "status": "running"}])
            if rest.startswith("/pipelines?") else None]
        # Of several on the branch, the newest is the one that counts: a run started again.
        self.assertEqual([pipe["id"] for pipe in gitlab.branch_pipelines(repo, commit)], [44, 41])
        rig.gitlab.hooks[:] = [lambda method, project, rest, body: (200, {"message": "odd"})
                               if rest.startswith("/pipelines?") else None]
        with self.assertRaises(gitlab.Away):
            gitlab.branch_pipelines(repo, commit)

    # -- the builds' bound -----------------------------------------------------------------------

    def test_a_build_that_outlasts_the_runs_bound_is_ended_and_no_other_is_started(self):
        rig = self.rig
        rig.prepared()
        rig.plan(sleep={"a": 60})
        mark, began = len(rig.calls_of()), time.monotonic()
        p = rig.stage(roster=rig.roster(build_ceiling_s=2))
        self.assertLess(time.monotonic() - began, 40)
        rec = self.not_taken(p, "a: will not build — its build was ended after",
                             "the run's 2 s for its builds were over",
                             "b: not built — the run's 2 s for its builds were over")
        self.assertEqual([rec["boxes"][box]["state"] for box in ("a", "b", "c")], ["failed"] * 3)
        # Only the first was ever started, and msa2's build lock is free again.
        self.assertEqual([box for box, _ in rig.builds_since(mark)], ["a"])
        fd = os.open(rig.build_lock, os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def p_out(rig):
    """What a run said, as its record's own lines: the run's reasons."""
    return " | ".join(rig.record2()["why"])


def feed_seconds(stamp):
    """A moment the press wrote, as seconds."""
    return int(datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
               .replace(tzinfo=datetime.timezone.utc).timestamp())


if __name__ == "__main__":
    unittest.main(verbosity=2)
