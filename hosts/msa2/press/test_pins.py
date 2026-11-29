#!/usr/bin/env python3
"""The suite of press-pins (pins.py, beside this file): every ending the program has, fired
once. It runs where msa2's system is built (hosts/msa2/press.nix), on the unit's own PATH, so
a broken ending — or an edit to the press's rules that this program no longer fits —
fails the gate and the box's converge, never the first run that meets it. By hand:
`python3 hosts/msa2/press/test_pins.py`.

Two halves. THE RULES AS THEY ARE: the press's rules (rules.py) are loaded as they are and walk
trees made here, with its surroundings replaced at the seams a walk leaves the box by — the
registries and GitHub (the rules' two clients), the door every other request goes through,
`manamesh-follow`, `nix` and `nix-store`, the last three as stand-ins written into a folder
ahead of the real ones on PATH. THE PROGRAM'S OWN ENDINGS: the command itself, handed a small rules file
written here, for what the real rules cannot be made to do on purpose — a rule that raises,
that calls the old press's exit, that ends the process.

What no stand-in can show — a registry's real answer, a real download under the stall rule,
GitHub's patience, nixpkgs naming an archive's store path and the store saying whether it
holds it — is proven on msa2 and recorded in the folder's README. The text nixpkgs is asked
with (image-paths.nix) is evaluated for real where msa2's system is (hosts/msa2/press.nix).
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import warnings
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = os.path.join(HERE, "pins.py")
# The press's rules: beside this file, in the repo and where the build copies the suite.
RULES = next((path for path in (os.environ.get("PRESS_RULES") or "",
                                os.path.join(HERE, "rules.py"))
              if path and os.path.exists(path)), None)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pins = load(PINS, "press_pins")


def digest(word):
    return "sha256:" + (word * 64)[:64]


def sri(word):
    return "sha256-%s=" % (word * 43)[:43]


def recipe(image, name, tag, word, tracking="", hashed=None, os_="linux"):
    """A pullImage recipe in the layout the rules read: one attr per line, each once. Its
    hash is its digest's word unless `hashed` names another — a download here answers the
    digest's word (FAKE_FOLLOW), so another one shows where a hash was had from."""
    return ('{ pkgs }:\nlet\n%s  unused = null;\nin\npkgs.dockerTools.pullImage {\n'
            '  imageName = "%s";\n  imageDigest = "%s";\n'
            '  hash = "%s";\n  finalImageName = "%s";\n'
            '  finalImageTag = "%s-%s";\n  os = "%s";\n  arch = "amd64";\n}\n'
            % (tracking, image, digest(word), sri(hashed or word), name, tag, (word * 12)[:12],
               os_))


def tracked(tag, version_from):
    return '  trackedTag = "%s";\n  versionFrom = "%s";\n' % (tag, version_from)


SOURCE_PIN = '''{ pkgs }:
let
  toolSource = {
    trackedSource = "github:acme/tool";
    trackedRef = "tags:v*.*.*";
    versionAttr = "toolVersion";
    hashAttr = "toolHash";
  };
  toolVersion = "1.2.3";
  toolHash = "sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";
in
pkgs.hello
'''

RUNNER_PIN = '''{ lib, stdenvNoCC, fetchurl }:
let
  version = "19.5.3";
  hash = "sha256-zVhqIXsLpNM5s/PWRbhPj14cxxHnMUjDCj7sD4x4N4s=";
in
stdenvNoCC.mkDerivation { pname = "gitlab-runner"; inherit version; }
'''

UPGRADE_PATH = "- major: 17\n  minor: 5\n- major: 18\n  minor: 2\n"

FAKE_NIX = r'''#!%s
import json, os, re, sys
plan = json.load(open(os.environ["FAKE_TOOLS_PLAN"]))
args = sys.argv[1:]
with open(plan["calls"], "a") as f:
    f.write(json.dumps(["nix"] + args) + "\n")
if args[:2] == ["eval", "--raw"] and args[2].endswith("pkgs.netbird.version"):
    if plan.get("netbird") is None:
        sys.stderr.write("error: attribute 'netbird' missing\n")
        sys.exit(1)
    sys.stdout.write(plan["netbird"])
    sys.exit(0)
if args[:3] == ["eval", "--read-only", "--json"] and args[3] == "--expr":
    # The archives' store paths (pins.py, A RUN FETCHES AN IMAGE ONCE). What nixpkgs would
    # be asked is read back out of the expression, the way Nix reads a string: a name here
    # is made of the pin's hash, final name and final tag, as a real one is.
    expr = args[4]
    if "dockerTools.pullImage" not in expr:
        sys.stderr.write("the stand-in nix was handed an expression without the press's function\n")
        sys.exit(97)
    strings = [re.sub(r"\\(.)", lambda m: m.group(1), found, flags=re.S)
               for found in re.findall(r'builtins\.fromJSON "((?:[^"\\]|\\.)*)"', expr, flags=re.S)]
    locked, pins_asked = json.loads(strings[0]), json.loads(strings[1])
    with open(plan["calls"], "a") as f:
        f.write(json.dumps(["nix-paths", json.dumps({"locked": locked, "pins": pins_asked})]) + "\n")
    how = plan.get("paths")
    if how == "hang":
        import time
        time.sleep(5)
    if how == "fail":
        sys.stderr.write("error:\n       … while calling the 'fetchTree' builtin\n\n"
                         "       error: unable to download 'https://github.com/NixOS/nixpkgs/…': HTTP error 503\n")
        sys.exit(1)
    if how == "garbage":
        sys.stdout.write("not json")
        sys.exit(0)
    paths = ["/nix/store/%%s-docker-image-%%s.tar" %% (
        (re.sub("[^0-9a-z]", "", pin["hash"].split("-", 1)[1].lower()) + "0" * 32)[:32],
        re.sub("[/:]", "-", "%%s-%%s" %% (pin["finalImageName"], pin["finalImageTag"])))
             for pin in pins_asked]
    sys.stdout.write(json.dumps(paths[:-1] if how == "short" else paths))
    sys.exit(0)
if args[:1] == ["eval"] and "--expr" in args:
    rev = re.search(r"nixpkgs/([0-9a-f]{40})", args[args.index("--expr") + 1]).group(1)
    if rev not in plan.get("kernels", {}):
        sys.stderr.write("error: unable to download 'https://api.github.com/…': HTTP error 403\n")
        sys.exit(1)
    sys.stdout.write(json.dumps(plan["kernels"][rev]))
    sys.exit(0)
sys.stderr.write("the stand-in nix was asked something no test plans: %%r\n" %% (args,))
sys.exit(97)
'''

FAKE_NIX_STORE = r'''#!%s
import json, os, sys
plan = json.load(open(os.environ["FAKE_TOOLS_PLAN"]))
args = sys.argv[1:]
with open(plan["calls"], "a") as f:
    f.write(json.dumps(["nix-store"] + args) + "\n")
if len(args) == 2 and args[0] == "--check-validity":
    if plan.get("store_hangs"):
        import time
        time.sleep(5)
    if plan.get("store_fails"):
        sys.stderr.write("error: opening lock file '/nix/var/nix/db/big-lock': Permission denied\n")
        sys.exit(1)
    # The store holds an archive when a test says so, by a word of its name. The words of a
    # path it does not hold are Nix's own, read on msa2 on 2026-11-17.
    if any(word in os.path.basename(args[1]) for word in plan.get("store", [])):
        sys.exit(0)
    sys.stderr.write("error: path '%%s' is not valid\n" %% args[1])
    sys.exit(1)
sys.stderr.write("the stand-in nix-store was asked something no test plans: %%r\n" %% (args,))
sys.exit(97)
'''

FAKE_FOLLOW = r'''#!%s
import json, os, sys
plan = json.load(open(os.environ["FAKE_TOOLS_PLAN"]))
args = sys.argv[1:]
what = args[args.index("--what") + 1]
report = args[args.index("--report") + 1]
cmd = args[args.index("--") + 1:]
with open(plan["calls"], "a") as f:
    f.write(json.dumps(["follow", what] + cmd) + "\n")
rep = {"what": what, "seconds": 3, "bytes": 4096, "longest_quiet_s": 1, "stall_s": 600,
       "unread": None}
if any(word in what for word in plan.get("stall", [])):
    rep.update(outcome="stalled", line="%%s: download STALLED — under 1 MiB in 600 s" %% what)
    json.dump(rep, open(report, "w"))
    sys.exit(1)
if cmd[0] == "nix-prefetch-docker":
    wanted = cmd[cmd.index("--image-digest") + 1]
    sys.stdout.write('{\n  imageDigest = "%%s";\n  hash = "sha256-%%s=";\n}\n'
                     %% (wanted, (wanted[-1] * 43)))
    rep.update(outcome="done", rc=0, line="%%s: done, 4096 bytes in 3 s" %% what)
    json.dump(rep, open(report, "w"))
    sys.exit(0)
sys.stderr.write("the stand-in follow was handed a download no test plans: %%r\n" %% (cmd,))
sys.exit(97)
'''


class Answer:
    """What the door every plain request goes through hands back."""

    def __init__(self, body):
        self.body, self.headers = body.encode(), {}

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def read(self):
        return self.body


class RulesAsTheyAre(unittest.TestCase):
    """The press's rules, loaded as they are, walking trees made here."""

    def setUp(self):
        self.assertIsNotNone(RULES, "the press's rules were not found beside the suite")
        # The rules read files without closing them by hand, as they always did. That is
        # their file's, which this suite leaves as it is.
        warnings.simplefilter("ignore", ResourceWarning)
        self.tmp = tempfile.mkdtemp(prefix="press-pins-suite-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.trees = {name: os.path.join(self.tmp, "trees", name)
                      for name in ("manamesh", "nixci", "wallbee")}
        self.make_trees()
        self.lock_before = os.path.join(self.tmp, "manamesh.lock.before")
        self.lock(self.lock_before, "a" * 40)

        # What the registries and GitHub answer, by image and by repo.
        self.registry = {
            "netbirdio/netbird": {"tags": {"0.83.0": digest("f")}},
            "redis": {"tags": {"8": digest("9")},
                      "configs": {digest("9"): {"config": {"Env": ["REDIS_VERSION=8.10.4"]}}}},
            "nginx": {"tags": {"alpine": digest("c")}},
            "acme/broken": {"fails": "HTTP Error 503: Service Unavailable"},
            "python": {"tags": {"3.12-alpine": digest("7")}},
        }
        self.forge = {"acme/tool": {"tags": ["v1.2.3", "v1.2.2"], "commits": {"v1.2.3": "1" * 40}}}
        self.asked_of_door = []
        # What else the door answers, for a test that plans it: {url prefix: answer(request)}.
        self.doors = {}

        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        for name, text in (("nix", FAKE_NIX), ("manamesh-follow", FAKE_FOLLOW),
                           ("nix-store", FAKE_NIX_STORE)):
            path = os.path.join(bin_dir, name)
            with open(path, "w") as f:
                f.write(text % sys.executable)
            os.chmod(path, 0o755)
        self.tools = {"calls": os.path.join(self.tmp, "calls"), "netbird": "0.83.0",
                      "kernels": {"a" * 40: {"default": "6.18.59", "latest": "7.3"},
                                  "b" * 40: {"default": "6.18.59", "latest": "7.4.1"}},
                      "stall": [], "store": [], "store_fails": False, "paths": None}
        self.tools_plan = os.path.join(self.tmp, "tools.json")
        env = mock.patch.dict(os.environ, {
            "PATH": bin_dir + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_TOOLS_PLAN": self.tools_plan})
        env.start()
        self.addCleanup(env.stop)
        door = urllib.request.urlopen
        self.addCleanup(setattr, urllib.request, "urlopen", door)

    # -- the fixture

    def make_trees(self):
        """The three repos as a walk finds them: the rules' own, the runner's, a follower's."""
        own = self.trees["manamesh"]
        self.put(own, "app/gitlab/image.nix", recipe("gitlab/gitlab-ee", "gitlab-ee", "19.5.3-ee.0", "1"))
        self.put(own, "app/gitlab-runner/image.nix",
                 recipe("gitlab/gitlab-runner", "gitlab-runner", "v19.5.3", "2"))
        self.put(own, "modules/netbird-sidecar-image.nix",
                 recipe("netbirdio/netbird", "netbird", "0.82.0", "a"))
        # A tag bounded to its major: the rules probe its successor, and warn when it exists.
        self.put(own, "modules/redis-image.nix",
                 recipe("redis", "redis", "8.10.3", "b", tracked("8", "env:REDIS_VERSION")))
        self.put(own, "modules/nginx-image.nix",
                 recipe("nginx", "nginx", "1.31.8-alpine", "c", tracked("alpine", "env:NGINX_VERSION")))
        self.put(own, "app/broken/image.nix",
                 recipe("acme/broken", "broken", "2.0.1", "d", tracked("stable", "env:VERSION")))
        self.put(own, "ci/gate.yml", "job:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
                 % digest("e"))
        self.put(own, "app/tool/default.nix", SOURCE_PIN)
        self.lock(os.path.join(own, "flake.lock"), "b" * 40)
        self.put(self.trees["nixci"], "modules/gitlab-runner-release.nix", RUNNER_PIN)
        self.put(self.trees["wallbee"], "app/gatus/sidecar-image.nix",
                 recipe("netbirdio/netbird", "netbird", "0.82.0", "a"))

    def put(self, tree, path, text):
        full = os.path.join(tree, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)

    def lock(self, path, rev):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump({"root": "root", "nodes": {"root": {"inputs": {"nixpkgs": "nixpkgs"}},
                                                "nixpkgs": {"locked": {"rev": rev}}}}, f)

    def read(self, name, path):
        with open(os.path.join(self.trees[name], path)) as f:
            return f.read()

    def snapshot(self):
        found = {}
        for name, tree in self.trees.items():
            for root, _dirs, files in os.walk(tree):
                for entry in files:
                    full = os.path.join(root, entry)
                    with open(full) as f:
                        found[os.path.relpath(full, self.tmp)] = f.read()
        return found

    RUN = "20261117T064500Z"

    def known(self, lacking=None, **trees):
        """What the newest prepared update holds, as a run lays it out: per repo a folder of
        its own with the files given, {path: text}."""
        found = {}
        for name, files in trees.items():
            found[name] = os.path.join(self.tmp, "known", name)
            os.makedirs(found[name])
            for path, text in files.items():
                self.put(found[name], path, text)
        return {"run": self.RUN, "trees": found, "lacking": lacking or {}}

    # The two images this fixture's registries have moved, as an update prepared before
    # this walk holds them — each under a hash no download here would answer.
    REDIS_MOVED = recipe("redis", "redis", "8.10.4", "9", tracked("8", "env:REDIS_VERSION"), hashed="K")
    SIDECAR_MOVED = recipe("netbirdio/netbird", "netbird", "0.83.0", "f", hashed="S")

    def both_known(self, **more):
        return self.known(manamesh={"modules/redis-image.nix": self.REDIS_MOVED,
                                    "modules/netbird-sidecar-image.nix": self.SIDECAR_MOVED}, **more)

    def calls(self, kind):
        try:
            with open(self.tools["calls"]) as f:
                return [call for call in map(json.loads, f) if call[0] == kind]
        except OSError:
            return []

    def image(self, result, name):
        found = [row for row in result["images"] if row["name"] == name]
        self.assertEqual(len(found), 1, "%s is among the images %d times" % (name, len(found)))
        return found[0]

    def plan(self, trees=("manamesh", "nixci", "wallbee"), dry=False, same=True, known=None,
             hold=None):
        return {"schema": pins.PLAN_SCHEMA, "dry": dry, "known": known,
                "holds": {"gitlab": hold},
                "trees": {name: {"tree": self.trees[name],
                                 "lock_before": self.lock_before if name == "manamesh" else None}
                          for name in trees},
                "same": [{"repo": "wallbee", "path": "app/gatus/sidecar-image.nix",
                          "as": {"repo": "manamesh",
                                 "path": "modules/netbird-sidecar-image.nix"}}] if same else []}

    # -- the walk, with the rules' surroundings replaced

    def walk(self, plan, tweak=None):
        with open(self.tools_plan, "w") as f:
            json.dump(self.tools, f)
        rules = pins.load_rules(RULES)
        registry, forge, test = self.registry, self.forge, self

        class Registry:
            def __init__(self, image):
                self.image = image
                self.mine = registry.get(image)
                if self.mine is None:
                    raise AssertionError("the walk asked a registry about %r, which no test plans" % image)

            def _fails(self):
                if self.mine.get("fails"):
                    raise ValueError(self.mine["fails"])

            def tag_digest(self, tag):
                self._fails()
                return self.mine["tags"][tag]

            def tag_exists(self, tag):
                self._fails()
                return tag in self.mine["tags"]

            def tags(self):
                self._fails()
                return list(self.mine["tags"])

            def config(self, wanted, _arch):
                self._fails()
                return self.mine["configs"][wanted]

        class Forge:
            def __init__(self, owner, repo):
                self.mine = forge["%s/%s" % (owner, repo)]

            def tags(self, max_pages=5):
                return list(self.mine["tags"])

            def commit(self, ref):
                return (self.mine["commits"][ref], "2026-11-01T00:00:00Z")

            def ahead_by(self, _base, _head):
                return None

        def door(req, *_args, **_kwargs):
            url = req if isinstance(req, str) else req.full_url
            test.asked_of_door.append(url)
            if url == rules.UPGRADE_PATH_URL:
                return Answer(UPGRADE_PATH)
            if url.startswith("https://hub.docker.com/v2/repositories/gitlab/gitlab-ee/tags"):
                return Answer(json.dumps({"next": None, "results": [
                    {"name": "19.5.3-ee.0", "digest": digest("1")},
                    {"name": "19.5.5-ee.0", "digest": digest("3")}]}))
            for prefix, answer in test.doors.items():
                if url.startswith(prefix):
                    return answer(req)
            raise AssertionError("the walk asked %s, which no test plans" % url)

        rules.Registry, rules.Forge = Registry, Forge
        urllib.request.urlopen = door
        if tweak:
            tweak(rules)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            result = pins.walk(rules, plan)
        return result, said.getvalue()

    def subject(self, result, key):
        found = [row for row in result["subjects"] if row["key"] == key]
        self.assertEqual(len(found), 1, "%s is in the result %d times" % (key, len(found)))
        return found[0]

    # -- the tests

    def test_a_walk_moves_holds_and_says_each_by_name(self):
        result, said = self.walk(self.plan())
        self.assertEqual((result["state"], result["dry"]), ("walked", False))
        outcomes = {row["key"]: row["outcome"] for row in result["subjects"]}
        self.assertEqual(outcomes, {
            "gitlab": "held", "sidecar": "moved",
            "recipe:app/broken/image.nix": "held", "recipe:modules/nginx-image.nix": "current",
            "recipe:modules/redis-image.nix": "moved", "image:python:3.12-alpine": "moved",
            "source:app/tool/default.nix": "current", "runner": "held",
            "same:wallbee:app/gatus/sidecar-image.nix": "moved"})
        # GitLab is held by the rules' own word, and nixci's runner with it: this walk has no
        # tree of forgebee, so the forge's pin is unread.
        gitlab = self.subject(result, "gitlab")
        self.assertIn("this walk has no tree of forgebee", gitlab["reason"])
        self.assertEqual(gitlab["repo"], "manamesh")
        runner = self.subject(result, "runner")
        self.assertEqual((runner["repo"], runner["from"]), ("nixci", "19.5.3"))
        self.assertIn("nothing to pair with", runner["reason"])
        self.assertIn("503", self.subject(result, "recipe:app/broken/image.nix")["reason"])
        # What moved, from where to where.
        redis = self.subject(result, "recipe:modules/redis-image.nix")
        self.assertEqual((redis["from"], redis["to"], redis["line"]),
                         ("8.10.3", "8.10.4", "redis 8.10.3 → 8.10.4"))
        sidecar = self.subject(result, "sidecar")
        self.assertEqual((sidecar["from"], sidecar["to"], sidecar["line"]),
                         ("0.82.0", "0.83.0", "sidecar 0.82.0 → 0.83.0"))
        # A follower counts with what it follows: three subjects moved, in four files.
        self.assertEqual((result["moved"], result["held"], result["current"]), (3, 3, 2))
        self.assertEqual(result["repos"]["manamesh"]["paths"],
                         ["ci/gate.yml", "modules/netbird-sidecar-image.nix",
                          "modules/redis-image.nix"])
        self.assertEqual(result["repos"]["wallbee"]["paths"], ["app/gatus/sidecar-image.nix"])
        self.assertEqual(result["repos"]["nixci"]["paths"], [])
        # The trees hold it: the recipe rewritten by the rules, the image line in place, and
        # wallbee's recipe line for line what manamesh's now holds.
        self.assertIn('finalImageTag = "8.10.4-999999999999";', self.read("manamesh", "modules/redis-image.nix"))
        self.assertIn("python:3.12-alpine@%s  # tracked: 3.12-alpine" % digest("7"),
                      self.read("manamesh", "ci/gate.yml"))
        lead = self.read("manamesh", "modules/netbird-sidecar-image.nix")
        self.assertIn('finalImageTag = "0.83.0-ffffffffffff";', lead)
        self.assertEqual(self.read("wallbee", "app/gatus/sidecar-image.nix"), lead)
        self.assertEqual(self.read("nixci", "modules/gitlab-runner-release.nix"), RUNNER_PIN)
        # The subject's suffix is the rules' own, kernels first; a commit's lines say what
        # moved and nothing else.
        self.assertEqual(result["repos"]["manamesh"]["suffix"],
                         "; kernels: latest 7.3 → 7.4.1 (new line); sidecar 0.82.0 → 0.83.0; "
                         "recipes: redis; images: python:3.12-alpine")
        self.assertEqual(result["repos"]["wallbee"]["suffix"], "; sidecar 0.82.0 → 0.83.0")
        self.assertEqual(result["repos"]["nixci"]["suffix"], "")
        self.assertEqual(result["repos"]["manamesh"]["lines"], [
            "sidecar 0.82.0 → 0.83.0", "redis 8.10.3 → 8.10.4",
            "python 3.12-alpine digest refresh (1 line in ci/gate.yml)"])
        self.assertEqual(result["repos"]["wallbee"]["lines"], [
            "sidecar 0.82.0 → 0.83.0, as manamesh's modules/netbird-sidecar-image.nix holds it"])
        self.assertEqual(result["kernels"]["new"]["latest"], "7.4.1")
        # Every request is counted by its host, and every download is in the result.
        self.assertEqual(result["asked"], {"gitlab.com": 1, "hub.docker.com": 1})
        self.assertEqual([d["outcome"] for d in result["downloads"]], ["done", "done"])
        # No update was prepared before this walk: both images are downloaded, each said so,
        # and neither the archives' names nor the store were asked for.
        self.assertEqual([(row["name"], row["tag"], row["how"], row["hash"], row["run"], row["why"])
                          for row in result["images"]],
                         [("netbird", "0.83.0-ffffffffffff", "fetched", sri("f"), None, None),
                          ("redis", "8.10.4-999999999999", "fetched", sri("9"), None, None)])
        self.assertEqual(result["memory"], {"run": None, "recipes": 0, "unread": [],
                                            "paths": "not asked", "reason": None})
        self.assertEqual((self.calls("nix-paths"), self.calls("nix-store")), ([], []))
        self.assertIn("the images' hashes: 0 known, 2 fetched", said)
        # The rules' own narration is stood in for — no line of their write_state reaches
        # stdout — and their words are this program's.
        self.assertIn("[press-pins] gitlab: HELD", said)
        self.assertNotIn("[press-rules]", said)
        self.assertIn("3 moved, 3 held, 2 current", said)

    def test_two_walks_that_move_the_same_write_the_same_lines(self):
        first, _ = self.walk(self.plan())
        self.assertEqual(self.subject(first, "recipe:modules/redis-image.nix")["notes"], [])
        # A second walk over fresh trees, on a day the registry holds the next major too: the
        # rules warn of it, the warning is in the notes, and no line a commit's message
        # carries has changed — so the same moves are the same commit.
        shutil.rmtree(os.path.join(self.tmp, "trees"))
        self.make_trees()
        self.registry["redis"]["tags"]["9"] = digest("8")
        second, _ = self.walk(self.plan())
        notes = self.subject(second, "recipe:modules/redis-image.nix")["notes"]
        self.assertEqual(len(notes), 1)
        self.assertIn("redis:9 exists", notes[0])
        for key in ("lines", "suffix", "suffix_compact", "paths"):
            self.assertEqual({name: repo[key] for name, repo in first["repos"].items()},
                             {name: repo[key] for name, repo in second["repos"].items()})
        self.assertNotIn("exists", " ".join(second["repos"]["manamesh"]["lines"]))

    def test_a_dry_walk_writes_and_downloads_nothing(self):
        before = self.snapshot()
        result, _ = self.walk(self.plan(dry=True))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(result["downloads"], [])
        self.assertEqual((result["moved"], result["would_move"]), (0, 4))
        # A dry walk reads the forge's pin too, and holds GitLab where it cannot.
        self.assertIn("this walk has no tree of forgebee", self.subject(result, "gitlab")["reason"])
        self.assertEqual(self.subject(result, "sidecar")["outcome"], "dry")
        self.assertEqual(self.subject(result, "recipe:modules/redis-image.nix")["to"], "8.10.4")
        # A follower of something that would move would move with it.
        follower = self.subject(result, "same:wallbee:app/gatus/sidecar-image.nix")
        self.assertEqual((follower["outcome"], follower["to"]), ("dry", "0.83.0"))
        self.assertEqual({name: repo["paths"] for name, repo in result["repos"].items()},
                         {"manamesh": [], "nixci": [], "wallbee": []})
        with open(self.tools["calls"]) as f:
            self.assertNotIn("follow", f.read())
        # And a follower that is behind what it follows, where that one stays: it would be
        # levelled, and a dry walk leaves its file as it is.
        self.tools["netbird"] = "0.82.0"
        behind = recipe("netbirdio/netbird", "netbird", "0.81.1", "5")
        self.put(self.trees["wallbee"], "app/gatus/sidecar-image.nix", behind)
        result, _ = self.walk(self.plan(dry=True))
        follower = self.subject(result, "same:wallbee:app/gatus/sidecar-image.nix")
        self.assertEqual((follower["outcome"], follower["from"], follower["to"]),
                         ("dry", "0.81.1", "0.82.0"))
        self.assertEqual(self.read("wallbee", "app/gatus/sidecar-image.nix"), behind)
        self.assertEqual(result["repos"]["wallbee"]["paths"], [])

    # -- a hand holds GitLab

    HOLD = "its hop is a step of its own in the press's first run"

    def test_a_hand_that_holds_gitlab_holds_its_runners_too_and_asks_nobody_for_them(self):
        unheld, _ = self.walk(self.plan())
        asked_unheld = list(self.asked_of_door)
        self.make_trees()
        del self.asked_of_door[:]
        before = self.snapshot()
        result, said = self.walk(self.plan(hold=self.HOLD))
        gitlab, runner = self.subject(result, "gitlab"), self.subject(result, "runner")
        self.assertEqual((gitlab["outcome"], gitlab["reason"], gitlab["to"], gitlab["line"]),
                         ("held", "held by hand — " + self.HOLD, None, None))
        # nixci's runner is the rules' own to hold, by the word the hold left them: it read
        # the pin where it stands, and found no version to pair with.
        self.assertEqual((runner["outcome"], runner["repo"], runner["from"], runner["reason"]),
                         ("held", "nixci", "19.5.3",
                          "GitLab is held by hand — %s — nothing to pair with" % self.HOLD))
        # THE PICKER WAS NOT RUN. Without the hold the rules read GitLab's upgrade path and
        # its registry before they hold it themselves; under it nobody is asked for GitLab.
        self.assertEqual(len(asked_unheld), 2)
        self.assertEqual((self.asked_of_door, result["asked"]), ([], {}))
        self.assertIn("this walk has no tree of forgebee", self.subject(unheld, "gitlab")["reason"])
        # Nothing of GitLab's is written: both recipes and nixci's pin are as main has them.
        after = self.snapshot()
        for name, path in (("manamesh", "app/gitlab/image.nix"),
                           ("manamesh", "app/gitlab-runner/image.nix"),
                           ("nixci", "modules/gitlab-runner-release.nix")):
            self.assertEqual(self.read(name, path), before[os.path.join("trees", name, path)])
        # Every other subject is decided as on any day: the same outcomes, the same counts,
        # the same files and the same words for a commit as the walk without the hold.
        self.assertEqual({row["key"]: row["outcome"] for row in result["subjects"]},
                         {row["key"]: row["outcome"] for row in unheld["subjects"]})
        self.assertEqual((result["moved"], result["held"], result["current"]), (3, 3, 2))
        self.assertEqual(result["repos"], unheld["repos"])
        self.assertNotEqual(after, before)
        self.assertIn("[press-pins] GitLab is held by hand — %s: its picker is not asked" % self.HOLD, said)
        self.assertIn("[press-pins] gitlab: HELD — held by hand — " + self.HOLD, said)
        self.assertIn("[press-pins] nixci: runner HELD — GitLab is held by hand", said)
        self.assertIn("3 moved, 3 held, 2 current", said)

    @staticmethod
    def hopping(rules):
        """A picker that hops GitLab whenever it is asked, and pairs nixci's runner with the
        hop: what the rules' own does once it can read both instances."""
        def resolve_gitlab(token, dry=False):
            rules._write_recipe(os.path.join(rules.WORK_DIR, "app/gitlab/image.nix"),
                                "19.5.5-ee.0-333333333333", digest("3"), sri("3"))
            rules._state["gitlab"] = {
                "outcome": "hop", "current": "19.5.3", "forge_current": "19.5.3",
                "target": "19.5.5", "moves": {"msa2": True, "forge": False}, "runner": None,
                "floor": None, "waits": None, "paths": ["app/gitlab/image.nix"],
                "forge_recipe": None}
            rules._state["nixci_runner"] = {"target": "19.5.3", "why": "pairs with GitLab 19.5.5"}

        rules.resolve_gitlab = resolve_gitlab

    def test_the_hold_takes_the_pickers_place_whatever_the_picker_would_do(self):
        main = self.read("manamesh", "app/gitlab/image.nix")
        # The control: this picker, asked, moves GitLab — its recipe, its line, its count.
        result, _ = self.walk(self.plan(), tweak=self.hopping)
        gitlab = self.subject(result, "gitlab")
        self.assertEqual((gitlab["outcome"], gitlab["from"], gitlab["to"], gitlab["line"]),
                         ("moved", "19.5.3", "19.5.5", "gitlab 19.5.3 → 19.5.5"))
        self.assertIn('finalImageTag = "19.5.5-ee.0-333333333333";',
                      self.read("manamesh", "app/gitlab/image.nix"))
        self.assertIn("app/gitlab/image.nix", result["repos"]["manamesh"]["paths"])
        self.assertEqual(self.subject(result, "runner")["outcome"], "current")
        self.assertEqual((result["moved"], result["held"]), (4, 1))
        # The same picker over the same trees, and one thing more: a hand's hold. It is not
        # asked, GitLab stays where main has it, and the runner has nothing to pair with.
        self.make_trees()
        result, _ = self.walk(self.plan(hold=self.HOLD), tweak=self.hopping)
        gitlab = self.subject(result, "gitlab")
        self.assertEqual((gitlab["outcome"], gitlab["reason"]), ("held", "held by hand — " + self.HOLD))
        self.assertEqual(self.read("manamesh", "app/gitlab/image.nix"), main)
        self.assertNotIn("app/gitlab/image.nix", result["repos"]["manamesh"]["paths"])
        self.assertNotIn("gitlab", result["repos"]["manamesh"]["suffix"])
        self.assertEqual(self.subject(result, "runner")["outcome"], "held")
        self.assertEqual((result["moved"], result["held"]), (3, 3))

    def test_a_dry_walk_under_the_hold_says_held_and_not_what_would_move(self):
        result, _ = self.walk(self.plan(dry=True, hold=self.HOLD), tweak=self.hopping)
        gitlab, runner = self.subject(result, "gitlab"), self.subject(result, "runner")
        self.assertEqual((gitlab["outcome"], gitlab["to"], gitlab["reason"]),
                         ("held", None, "held by hand — " + self.HOLD))
        self.assertEqual((runner["outcome"], runner["to"]), ("held", None))
        self.assertIn("nothing to pair with", runner["reason"])
        self.assertEqual(self.asked_of_door, [])

    # -- the forge's GitLab, in forgebee's tree ([[press-reads-forge-pin]])

    FORGE = "app/forge/image.nix"
    TOKEN = "tok-read"

    def with_forgebee(self, token=TOKEN):
        """forgebee's tree as its repo holds it — the forge's recipe, the very pin msa2's is —
        and what the rules' own picker asks beyond GitLab's path and registry: the runner's
        tags, and the forge's API for nixci's runner's running version, with the token the
        file names. Returns the forge's recipe as written."""
        self.trees["forgebee"] = os.path.join(self.tmp, "trees", "forgebee")
        text = recipe("gitlab/gitlab-ee", "gitlab-ee", "19.5.3-ee.0", "1")
        self.put(self.trees["forgebee"], self.FORGE, text)
        token_file = os.path.join(self.tmp, "runner-token")
        if token is not None:
            with open(token_file, "w") as f:
                f.write(token + "\n")
        env = mock.patch.dict(os.environ, {pins.TOKEN_ENV: token_file})
        env.start()
        self.addCleanup(env.stop)
        self.forge_tokens = []

        def forge_api(body):
            def answer(req):
                self.forge_tokens.append(req.get_header("Private-token"))
                return Answer(json.dumps(body))
            return answer
        self.doors.update({
            "https://hub.docker.com/v2/repositories/gitlab/gitlab-runner/tags":
                lambda req: Answer(json.dumps({"next": None, "results": [
                    {"name": "v19.5.3", "digest": digest("2")}]})),
            "https://forge.manamesh.org/api/v4/projects/architecture%2Fmanamesh/runners":
                forge_api([{"id": 1}]),
            "https://forge.manamesh.org/api/v4/runners/1/managers":
                forge_api([{"version": "19.5.3", "contacted_at": "2026-11-29T00:00:00Z"},
                           {"version": None, "contacted_at": "2026-11-29T00:01:00Z"}])})
        return text

    def forge_plan(self, **kwargs):
        return self.plan(trees=("manamesh", "nixci", "wallbee", "forgebee"), **kwargs)

    def test_the_forges_gitlab_is_read_and_moved_in_forgebees_tree(self):
        self.with_forgebee()
        result, said = self.walk(self.forge_plan())
        gitlab = self.subject(result, "gitlab")
        # ONE subject, in the rules' own repo, counted once, whichever instance moves.
        self.assertEqual((gitlab["outcome"], gitlab["repo"], gitlab["from"], gitlab["to"],
                          gitlab["line"]),
                         ("moved", "manamesh", "19.5.3", "19.5.5",
                          "gitlab 19.5.3 → 19.5.5 (runner 19.5.3)"))
        self.assertIn("the forge's GitLab moves 19.5.3 → 19.5.5, in forgebee's repo",
                      gitlab["notes"])
        # The forge's recipe moved in forgebee's tree as x86_64 — its pin lines msa2's, its arch
        # line as the repo has it — and it is among forgebee's paths, with forgebee's own words.
        forge = self.read("forgebee", self.FORGE)
        self.assertIn('finalImageTag = "19.5.5-ee.0-333333333333";', forge)
        self.assertIn('imageDigest = "%s";' % digest("3"), forge)
        self.assertIn('hash = "%s";' % sri("3"), forge)
        self.assertIn('arch = "amd64";', forge)
        for line in ("imageDigest", "hash", "finalImageTag"):
            mine = [l for l in forge.splitlines() if l.strip().startswith(line)]
            msa2 = [l for l in self.read("manamesh", "app/gitlab/image.nix").splitlines()
                    if l.strip().startswith(line)]
            self.assertEqual(mine, msa2)
        self.assertEqual(result["repos"]["forgebee"],
                         {"paths": [self.FORGE], "suffix": "; gitlab 19.5.3 → 19.5.5",
                          "suffix_compact": "; gitlab 19.5.3 → 19.5.5",
                          "lines": ["gitlab 19.5.3 → 19.5.5"]})
        self.assertIn("app/gitlab/image.nix", result["repos"]["manamesh"]["paths"])
        self.assertIn("gitlab 19.5.3 → 19.5.5 (runner 19.5.3)", result["repos"]["manamesh"]["lines"])
        self.assertNotIn(self.FORGE, result["repos"]["manamesh"]["paths"])
        # One image for both instances: downloaded once, as amd64.
        image = self.image(result, "gitlab-ee")
        self.assertEqual((image["arch"], image["how"], image["tag"]),
                         ("amd64", "fetched", "19.5.5-ee.0-333333333333"))
        # The runner's version was read with the token the file names, and nothing else.
        self.assertEqual(self.forge_tokens, [self.TOKEN, self.TOKEN])
        self.assertEqual(self.subject(result, "runner")["outcome"], "current")
        self.assertIn("[press-pins] gitlab: msa2 19.5.3 → 19.5.5 (runner 19.5.3); forge 19.5.3 → 19.5.5",
                      said)

    def test_a_token_that_cannot_be_had_holds_gitlab_by_the_files_name(self):
        main = self.with_forgebee(token=None)
        result, _ = self.walk(self.forge_plan())
        gitlab = self.subject(result, "gitlab")
        self.assertEqual(gitlab["outcome"], "held")
        self.assertIn("the forge's token for nixci's runner is unreadable at %s"
                      % os.path.join(self.tmp, "runner-token"), gitlab["reason"])
        self.assertEqual(self.forge_tokens, [])
        self.assertEqual(self.read("forgebee", self.FORGE), main)
        self.assertEqual(result["repos"]["forgebee"]["paths"], [])
        self.assertNotIn("app/gitlab/image.nix", result["repos"]["manamesh"]["paths"])

    def test_a_token_the_forge_refuses_holds_gitlab_saying_so(self):
        main = self.with_forgebee()

        def refused(req):
            self.forge_tokens.append(req.get_header("Private-token"))
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {},
                                         io.BytesIO(b'{"message":"401 Unauthorized"}'))
        self.doors["https://forge.manamesh.org/api/v4/projects/architecture%2Fmanamesh/runners"] = refused
        result, _ = self.walk(self.forge_plan())
        gitlab = self.subject(result, "gitlab")
        self.assertEqual(gitlab["outcome"], "held")
        self.assertIn("the forge refused the token for nixci's runner at %s (HTTP 401): expired "
                      "or revoked?" % os.path.join(self.tmp, "runner-token"), gitlab["reason"])
        self.assertEqual(self.forge_tokens, [self.TOKEN])
        self.assertEqual(self.read("forgebee", self.FORGE), main)
        self.assertEqual(result["repos"]["forgebee"]["paths"], [])

    def test_a_hand_that_holds_gitlab_leaves_the_forges_recipe_alone(self):
        main = self.with_forgebee()
        result, _ = self.walk(self.forge_plan(hold=self.HOLD), tweak=self.hopping)
        self.assertEqual(self.subject(result, "gitlab")["outcome"], "held")
        self.assertEqual(self.read("forgebee", self.FORGE), main)
        self.assertEqual(result["repos"]["forgebee"],
                         {"paths": [], "suffix": "", "suffix_compact": "", "lines": []})
        self.assertEqual(self.forge_tokens, [])

    def test_a_dry_walk_names_the_forges_move_and_writes_nothing(self):
        main = self.with_forgebee()
        result, _ = self.walk(self.forge_plan(dry=True))
        gitlab = self.subject(result, "gitlab")
        self.assertEqual((gitlab["outcome"], gitlab["from"], gitlab["to"]),
                         ("dry", "19.5.3", "19.5.5"))
        self.assertIn("the forge's GitLab would move 19.5.3 → 19.5.5, in forgebee's repo",
                      gitlab["notes"])
        self.assertEqual(self.read("forgebee", self.FORGE), main)
        self.assertEqual(result["repos"]["forgebee"]["paths"], [])
        self.assertEqual(self.forge_tokens, [])

    def test_a_download_the_stall_rule_stopped_is_a_hold_and_pages_nobody(self):
        self.tools["stall"] = ["redis"]
        result, said = self.walk(self.plan())
        redis = self.subject(result, "recipe:modules/redis-image.nix")
        self.assertEqual(redis["outcome"], "held")
        self.assertIn("download STALLED", redis["reason"])
        self.assertIn('finalImageTag = "8.10.3-bbbbbbbbbbbb";', self.read("manamesh", "modules/redis-image.nix"))
        # The old press paged here. The page is a line on stdout, and no request left for
        # the pager's address.
        self.assertIn("no page is sent for it", said)
        self.assertFalse([url for url in self.asked_of_door if "ntfy" in url])
        self.assertEqual(sorted(d["outcome"] for d in result["downloads"]), ["done", "stalled"])
        # The rest went on: the sidecar still moved.
        self.assertEqual(self.subject(result, "sidecar")["outcome"], "moved")
        # And the image is in the result as one whose hash was not had, with the reason.
        stalled = self.image(result, "redis")
        self.assertEqual((stalled["how"], stalled["hash"]), ("failed", None))
        self.assertIn("its download did not end well: download STALLED", stalled["why"])
        self.assertIn("the images' hashes: 0 known, 1 fetched, 1 not had", said)

    def test_the_host_agents_version_unread_holds_the_sidecar_and_its_follower_stays(self):
        self.tools["netbird"] = None
        result, _ = self.walk(self.plan())
        sidecar = self.subject(result, "sidecar")
        self.assertEqual(sidecar["outcome"], "held")
        self.assertIn("inputs unreadable", sidecar["reason"])
        self.assertEqual(self.subject(result, "same:wallbee:app/gatus/sidecar-image.nix")["outcome"],
                         "current")

    def test_a_follower_is_levelled_to_what_it_follows_and_never_moved_backwards(self):
        self.tools["netbird"] = "0.82.0"  # the sidecar is current: the follower still follows
        self.put(self.trees["wallbee"], "app/gatus/sidecar-image.nix",
                 recipe("netbirdio/netbird", "netbird", "0.81.1", "5"))
        result, _ = self.walk(self.plan())
        follower = self.subject(result, "same:wallbee:app/gatus/sidecar-image.nix")
        self.assertEqual((follower["outcome"], follower["from"], follower["to"], follower["follows"]),
                         ("moved", "0.81.1", "0.82.0", "sidecar"))
        self.assertEqual(self.read("wallbee", "app/gatus/sidecar-image.nix"),
                         self.read("manamesh", "modules/netbird-sidecar-image.nix"))
        # It moved and what it follows did not: that is one move, its own.
        self.assertEqual(self.subject(result, "sidecar")["outcome"], "current")
        self.assertEqual(result["moved"], 3)

        newer = recipe("netbirdio/netbird", "netbird", "0.90.0", "6")
        self.put(self.trees["wallbee"], "app/gatus/sidecar-image.nix", newer)
        result, _ = self.walk(self.plan())
        follower = self.subject(result, "same:wallbee:app/gatus/sidecar-image.nix")
        self.assertEqual(follower["outcome"], "held")
        self.assertIn("not moving backwards", follower["reason"])
        self.assertEqual(self.read("wallbee", "app/gatus/sidecar-image.nix"), newer)

        other = recipe("acme/other", "netbird", "0.82.0", "a")
        self.put(self.trees["wallbee"], "app/gatus/sidecar-image.nix", other)
        result, _ = self.walk(self.plan())
        follower = self.subject(result, "same:wallbee:app/gatus/sidecar-image.nix")
        self.assertEqual(follower["outcome"], "held")
        self.assertIn("it is not the image it follows", follower["reason"])
        self.assertEqual(self.read("wallbee", "app/gatus/sidecar-image.nix"), other)

    def test_a_repo_the_rules_name_with_no_tree_leaves_its_subjects_held_by_name(self):
        result, said = self.walk(self.plan(trees=("nixci", "wallbee")))
        for key in ("gitlab", "sidecar", "recipes", "images", "sources"):
            row = self.subject(result, key)
            self.assertEqual(row["outcome"], "held")
            self.assertIn("manamesh, has no tree in this walk", row["reason"])
        self.assertIn("not planned this run", self.subject(result, "runner")["reason"])
        self.assertIn("manamesh has no tree in this walk",
                      self.subject(result, "same:wallbee:app/gatus/sidecar-image.nix")["reason"])
        self.assertEqual(result["moved"], 0)
        self.assertIn("this walk has no tree of it", said)
        self.assertEqual(self.asked_of_door, [])

        result, _ = self.walk(self.plan(trees=("manamesh", "wallbee")))
        self.assertIn("nixci, has no tree in this walk", self.subject(result, "runner")["reason"])

    def test_a_rule_that_left_no_word_is_held_and_never_nothing_to_move(self):
        result, _ = self.walk(self.plan(same=False),
                              tweak=lambda rules: setattr(rules, "prefetch_pins",
                                                          lambda token, dry=False: []))
        self.assertEqual({row["key"]: (row["outcome"], row["reason"]) for row in result["subjects"]
                          if row["repo"] == "manamesh"},
                         {key: ("held", "the rules left no word of it")
                          for key in ("gitlab", "sidecar", "recipes", "images", "sources")})

    def test_the_kernels_unread_stop_nothing_and_are_said(self):
        del self.tools["kernels"]["b" * 40]
        result, _ = self.walk(self.plan())
        self.assertIn("unread", result["kernels"])
        self.assertTrue(result["repos"]["manamesh"]["suffix"].startswith("; kernels unread; sidecar"))
        self.assertEqual(self.subject(result, "sidecar")["outcome"], "moved")

    def test_a_nixpkgs_that_did_not_move_has_no_kernels_to_name(self):
        self.lock(self.lock_before, "b" * 40)
        result, _ = self.walk(self.plan())
        self.assertIsNone(result["kernels"])
        self.assertTrue(result["repos"]["manamesh"]["suffix"].startswith("; sidecar"))

    # -- a run fetches an image once -------------------------------------------------------

    def test_an_image_the_newest_prepared_update_holds_is_answered_and_not_downloaded(self):
        self.tools["store"] = ["redis", "netbird"]
        result, said = self.walk(self.plan(known=self.both_known()))
        # Both moved, as in any walk — and each recipe now holds the hash the prepared
        # update held, which no download here would have answered.
        self.assertEqual((self.subject(result, "sidecar")["outcome"],
                          self.subject(result, "recipe:modules/redis-image.nix")["outcome"]),
                         ("moved", "moved"))
        self.assertEqual(self.read("manamesh", "modules/redis-image.nix"), self.REDIS_MOVED)
        lead = self.read("manamesh", "modules/netbird-sidecar-image.nix")
        self.assertEqual(lead, self.SIDECAR_MOVED)
        self.assertEqual(self.read("wallbee", "app/gatus/sidecar-image.nix"), lead)
        self.assertEqual([(row["image"], row["digest"], row["arch"], row["name"], row["tag"],
                           row["hash"], row["how"], row["run"], row["why"]) for row in result["images"]],
                         [("netbirdio/netbird", digest("f"), "amd64", "netbird", "0.83.0-ffffffffffff",
                           sri("S"), "known", self.RUN, None),
                          ("redis", digest("9"), "amd64", "redis", "8.10.4-999999999999",
                           sri("K"), "known", self.RUN, None)])
        # Nothing was downloaded: no download ran, and none is in the result.
        self.assertEqual((result["downloads"], self.calls("follow")), ([], []))
        self.assertEqual(result["memory"], {"run": self.RUN, "recipes": 2, "unread": [],
                                            "paths": "named", "reason": None})
        # nixpkgs was asked once, for every remembered recipe at once, with the nixpkgs the
        # walk's own tree locks and the arguments pullImage takes; the store once per image.
        asked = [json.loads(call[1]) for call in self.calls("nix-paths")]
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0]["locked"], {"rev": "b" * 40})
        self.assertEqual(asked[0]["pins"], [
            {"imageName": "netbirdio/netbird", "imageDigest": digest("f"), "arch": "amd64",
             "finalImageName": "netbird", "finalImageTag": "0.83.0-ffffffffffff", "os": "linux",
             "hash": sri("S")},
            {"imageName": "redis", "imageDigest": digest("9"), "arch": "amd64",
             "finalImageName": "redis", "finalImageTag": "8.10.4-999999999999", "os": "linux",
             "hash": sri("K")}])
        self.assertEqual([os.path.basename(call[2]) for call in self.calls("nix-store")],
                         ["ssssssssssssssssssssssssssssssss-docker-image-netbird-0.83.0-ffffffffffff.tar",
                          "kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk-docker-image-redis-8.10.4-999999999999.tar"])
        self.assertIn("its hash is known from the update run %s prepared" % self.RUN, said)
        self.assertIn("the images' hashes: 2 known, 0 fetched", said)
        self.assertIn("remembered from the update run %s prepared: 2 recipes" % self.RUN, said)

        # What a commit's message carries is what a walk that downloaded both would write:
        # the same moves are the same lines, whichever way a hash was had.
        shutil.rmtree(os.path.join(self.tmp, "trees"))
        self.make_trees()
        fetched, _ = self.walk(self.plan())
        for key in ("lines", "suffix", "suffix_compact", "paths"):
            self.assertEqual({name: repo[key] for name, repo in result["repos"].items()},
                             {name: repo[key] for name, repo in fetched["repos"].items()})
        self.assertEqual([row["key"] for row in result["subjects"]],
                         [row["key"] for row in fetched["subjects"]])

    def test_an_image_the_store_does_not_hold_is_downloaded_and_the_result_says_why(self):
        self.tools["store"] = ["redis"]
        result, said = self.walk(self.plan(known=self.both_known()))
        redis, sidecar = self.image(result, "redis"), self.image(result, "netbird")
        self.assertEqual((redis["how"], redis["hash"]), ("known", sri("K")))
        # The sidecar was remembered, its archive is gone: downloaded, and its hash is the
        # download's.
        self.assertEqual((sidecar["how"], sidecar["hash"], sidecar["run"]),
                         ("fetched", sri("f"), self.RUN))
        self.assertEqual(sidecar["why"], "the store does not hold its archive, "
                         "ssssssssssssssssssssssssssssssss-docker-image-netbird-0.83.0-ffffffffffff.tar")
        self.assertIn('hash = "%s";' % sri("f"), self.read("manamesh", "modules/netbird-sidecar-image.nix"))
        self.assertEqual([d["what"] for d in result["downloads"]],
                         ["nix-prefetch-docker netbirdio/netbird@%s" % digest("f")[:19]])
        self.assertIn("downloaded all the same: the store does not hold its archive", said)
        self.assertIn("the images' hashes: 1 known, 1 fetched", said)

    def test_a_store_that_could_not_be_asked_is_never_a_store_that_holds_it(self):
        self.tools.update(store=["redis", "netbird"], store_fails=True)
        result, _ = self.walk(self.plan(known=self.both_known()))
        for name, word in (("redis", "9"), ("netbird", "f")):
            row = self.image(result, name)
            self.assertEqual((row["how"], row["hash"], row["run"]), ("fetched", sri(word), self.RUN))
            self.assertEqual(row["why"], "the store could not be asked: nix-store exited 1: error: "
                             "opening lock file '/nix/var/nix/db/big-lock': Permission denied")
        self.assertEqual(len(result["downloads"]), 2)

    def test_an_image_that_is_not_the_one_remembered_is_downloaded_without_a_question(self):
        self.tools["store"] = ["redis", "netbird"]
        # The update prepared before held redis at another digest, and the sidecar for
        # another arch: neither is the image this walk asks for.
        other = recipe("redis", "redis", "8.10.4", "8", tracked("8", "env:REDIS_VERSION"), hashed="K")
        result, _ = self.walk(self.plan(known=self.known(manamesh={
            "modules/redis-image.nix": other,
            "modules/netbird-sidecar-image.nix": self.SIDECAR_MOVED.replace('"amd64"', '"arm64"')})))
        self.assertEqual([(row["name"], row["how"], row["hash"], row["run"], row["why"])
                          for row in result["images"]],
                         [("netbird", "fetched", sri("f"), None, None),
                          ("redis", "fetched", sri("9"), None, None)])
        # Nothing remembered was asked about, so neither nixpkgs nor the store was.
        self.assertEqual((self.calls("nix-paths"), self.calls("nix-store")), ([], []))
        self.assertEqual(result["memory"], {"run": self.RUN, "recipes": 2, "unread": [],
                                            "paths": "not asked", "reason": None})

    def test_archives_that_could_not_be_named_are_downloaded_and_named_once(self):
        self.tools["store"] = ["redis", "netbird"]
        for how, words in (
                ("fail", "ValueError: nix eval exited 1: error: unable to download "
                         "'https://github.com/NixOS/nixpkgs/…': HTTP error 503"),
                ("short", "ValueError: nix eval did not name 2 store paths: "),
                ("garbage", "JSONDecodeError: ")):
            with self.subTest(how):
                shutil.rmtree(os.path.join(self.tmp, "trees"))
                self.make_trees()
                shutil.rmtree(os.path.join(self.tmp, "known"), ignore_errors=True)
                if os.path.exists(self.tools["calls"]):
                    os.unlink(self.tools["calls"])
                self.tools["paths"] = how
                result, said = self.walk(self.plan(known=self.both_known()))
                for name, word in (("redis", "9"), ("netbird", "f")):
                    row = self.image(result, name)
                    self.assertEqual((row["how"], row["hash"], row["run"]),
                                     ("fetched", sri(word), self.RUN))
                    self.assertIn("its archive could not be named: " + words, row["why"])
                # Asked once, for the first image; the second is not a second evaluation.
                self.assertEqual(len(self.calls("nix-paths")), 1)
                self.assertEqual(self.calls("nix-store"), [])
                self.assertEqual(result["memory"]["paths"], "unnamed")
                self.assertIn(words, result["memory"]["reason"])
                self.assertIn("the remembered archives could not be named", said)
                self.assertEqual(self.subject(result, "sidecar")["outcome"], "moved")

    def test_a_lock_that_names_no_nixpkgs_names_no_archive(self):
        self.tools["store"] = ["redis", "netbird"]
        with open(os.path.join(self.trees["manamesh"], "flake.lock"), "w") as f:
            json.dump({"root": "root", "nodes": {"root": {"inputs": {}}}}, f)
        result, _ = self.walk(self.plan(known=self.both_known()))
        self.assertEqual(result["memory"]["paths"], "unnamed")
        self.assertIn("KeyError: 'nixpkgs'", result["memory"]["reason"])
        self.assertEqual(self.calls("nix-paths"), [])
        self.assertEqual(self.image(result, "redis")["how"], "fetched")
        # Nor does a lock whose nixpkgs follows another input's: a path where a name belongs.
        shutil.rmtree(os.path.join(self.tmp, "trees"))
        self.make_trees()
        shutil.rmtree(os.path.join(self.tmp, "known"))
        with open(os.path.join(self.trees["manamesh"], "flake.lock"), "w") as f:
            json.dump({"root": "root", "nodes": {"root": {"inputs": {"nixpkgs": ["other", "nixpkgs"]}}}}, f)
        result, _ = self.walk(self.plan(known=self.both_known()))
        self.assertEqual(result["memory"]["paths"], "unnamed")
        self.assertIn("TypeError", result["memory"]["reason"])
        self.assertEqual((self.calls("nix-paths"), self.image(result, "redis")["how"]), ([], "fetched"))

    def test_an_evaluation_or_a_store_that_does_not_answer_is_waited_for_a_bounded_time(self):
        self.tools.update(store=["redis", "netbird"], paths="hang")
        with mock.patch.object(pins, "EVAL_S", 0.3):
            result, _ = self.walk(self.plan(known=self.both_known()))
        self.assertEqual(result["memory"]["paths"], "unnamed")
        self.assertIn("TimeoutExpired", result["memory"]["reason"])
        self.assertEqual([row["how"] for row in result["images"]], ["fetched", "fetched"])

        shutil.rmtree(os.path.join(self.tmp, "trees"))
        self.make_trees()
        shutil.rmtree(os.path.join(self.tmp, "known"))
        self.tools.update(paths=None, store_hangs=True)
        with mock.patch.object(pins, "STORE_ASK_S", 0.3):
            result, _ = self.walk(self.plan(known=self.both_known()))
        self.assertEqual(result["memory"]["paths"], "named")
        for row in result["images"]:
            self.assertEqual((row["how"], row["run"]), ("fetched", self.RUN))
            self.assertIn("the store could not be asked: TimeoutExpired", row["why"])

    def test_a_tree_whose_recipes_cannot_be_found_is_named_and_stops_no_walk(self):
        def broken(rules):
            real = rules.find_recipes
            rules.find_recipes = lambda root: (_ for _ in ()).throw(RuntimeError("the finder broke")) \
                if os.sep + "known" + os.sep in root else real(root)
        result, _ = self.walk(self.plan(known=self.both_known()), tweak=broken)
        self.assertEqual(result["memory"]["unread"],
                         ["manamesh: its recipes were not found — RuntimeError: the finder broke"])
        self.assertEqual((result["memory"]["recipes"], self.image(result, "redis")["how"],
                          self.subject(result, "recipe:modules/redis-image.nix")["outcome"]),
                         (0, "fetched", "moved"))

    def test_a_nixpkgs_the_rules_read_otherwise_names_no_archive(self):
        self.tools["store"] = ["redis", "netbird"]
        # This program reads the lock's nixpkgs to evaluate with, and the rules read it for
        # the kernels: where the two reads part, neither is trusted to name a path.
        result, _ = self.walk(self.plan(known=self.both_known()),
                              tweak=lambda rules: setattr(rules, "nixpkgs_rev", lambda lock: "c" * 40))
        self.assertEqual(result["memory"]["paths"], "unnamed")
        self.assertIn("the lock's nixpkgs is not the one the rules read", result["memory"]["reason"])
        self.assertEqual((self.calls("nix-paths"), self.image(result, "redis")["how"]), ([], "fetched"))

    def test_what_of_the_memory_could_not_be_read_is_named_and_the_rest_is_used(self):
        self.tools["store"] = ["redis"]
        twice = self.SIDECAR_MOVED.replace('  os = "linux";', '  imageDigest = "%s";\n  os = "linux";' % digest("f"))
        result, said = self.walk(self.plan(known=self.known(
            lacking={"nixci": "run %s holds no commit of it" % self.RUN},
            manamesh={"modules/redis-image.nix": self.REDIS_MOVED,
                      "modules/netbird-sidecar-image.nix": twice,
                      "app/nocall/image.nix": '  imageDigest = "%s";\n' % digest("3"),
                      "app/other/image.nix": recipe("acme/other", "other", "1.0.0", "4", os_="windows"),
                      "app/odd/image.nix": recipe("acme/odd", "odd", "1.0.0", "5").replace(sri("5"), "sha256-short")})))
        memory = result["memory"]
        self.assertEqual((memory["run"], memory["recipes"]), (self.RUN, 1))
        self.assertEqual(memory["unread"], [
            "nixci: run %s holds no commit of it" % self.RUN,
            "manamesh:app/nocall/image.nix — no dockerTools.pullImage call",
            "manamesh:app/odd/image.nix — its hash 'sha256-short' is no sha256 in SRI form",
            "manamesh:app/other/image.nix — its os is 'windows', and the rules fetch linux",
            "manamesh:modules/netbird-sidecar-image.nix — recipe imageDigest: 2 matches (want exactly 1)"])
        # What could be read is used; what could not is downloaded like anything unknown.
        self.assertEqual((self.image(result, "redis")["how"], self.image(result, "netbird")["how"]),
                         ("known", "fetched"))
        self.assertIsNone(self.image(result, "netbird")["run"])
        self.assertIn("1 recipe, 5 things unread", said)

    def test_one_image_under_two_hashes_is_not_known_and_under_one_it_is(self):
        self.tools["store"] = ["netbird", "redis"]
        elsewhere = recipe("netbirdio/netbird", "netbird", "0.83.0", "f", hashed="T")
        result, _ = self.walk(self.plan(known=self.known(
            manamesh={"modules/netbird-sidecar-image.nix": self.SIDECAR_MOVED},
            wallbee={"app/gatus/sidecar-image.nix": elsewhere})))
        sidecar = self.image(result, "netbird")
        self.assertEqual((sidecar["how"], sidecar["hash"], sidecar["run"]), ("fetched", sri("f"), None))
        self.assertEqual(result["memory"]["recipes"], 0)
        self.assertEqual(result["memory"]["unread"], [
            "wallbee:app/gatus/sidecar-image.nix — netbird:0.83.0-ffffffffffff has another hash "
            "here than in manamesh:modules/netbird-sidecar-image.nix"])

        shutil.rmtree(os.path.join(self.tmp, "trees"))
        self.make_trees()
        shutil.rmtree(os.path.join(self.tmp, "known"))
        result, _ = self.walk(self.plan(known=self.known(
            manamesh={"modules/netbird-sidecar-image.nix": self.SIDECAR_MOVED},
            wallbee={"app/gatus/sidecar-image.nix": self.SIDECAR_MOVED})))
        self.assertEqual((self.image(result, "netbird")["how"], result["memory"]["recipes"],
                          result["memory"]["unread"]), ("known", 1, []))

    def test_a_dry_walk_asks_for_no_hash_whatever_is_remembered(self):
        self.tools["store"] = ["redis", "netbird"]
        before = self.snapshot()
        result, _ = self.walk(self.plan(dry=True, known=self.both_known()))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((result["images"], result["downloads"]), ([], []))
        self.assertEqual((result["memory"]["recipes"], result["memory"]["paths"]), (2, "not asked"))
        self.assertEqual((self.calls("nix-paths"), self.calls("nix-store"), self.calls("follow")),
                         ([], [], []))

    def test_a_string_handed_to_nix_reads_back_as_it_was(self):
        for text in ('plain', 'a "quoted" word', 'a\\backslash', '${not} an antiquotation',
                     json.dumps({"k": 'v"\\${x}\n'})):
            written = pins.nix_string(text)
            self.assertEqual((written[0], written[-1]), ('"', '"'))
            # Read the way Nix reads it: a backslash gives the character after it.
            inner, out, at = written[1:-1], [], 0
            while at < len(inner):
                self.assertFalse(inner[at] == '"' or inner.startswith("${", at),
                                 "an unescaped %r at %d in %r" % (inner[at], at, written))
                if inner[at] == "\\":
                    at += 1
                out.append(inner[at])
                at += 1
            self.assertEqual("".join(out), text)

    def test_the_rules_have_everything_this_program_uses_of_them(self):
        rules = pins.load_rules(RULES)
        self.assertEqual([name for name in pins.NEEDS if not hasattr(rules, name)], [])
        # The two repos the rules name are the ones the press's roster names.
        self.assertEqual((rules.GITLAB_RUNNER_RECIPE["repo"], rules.NIXCI_RUNNER_PIN["repo"]),
                         ("manamesh", "nixci"))
        # Every tool the rules require is one this program has placed, and no other. A tool
        # the rules come to require reds this until it is placed.
        self.assertEqual(sorted(pins.WALK_TOOLS), sorted(rules.REQUIRED_TOOLS))
        self.assertLessEqual(set(pins.DRY_TOOLS), set(pins.WALK_TOOLS))
        # This program's own tool is none of the rules', so their list cannot place it.
        self.assertEqual(set(pins.OWN_TOOLS) & set(rules.REQUIRED_TOOLS), set())
        # The function nixpkgs is asked with is a file beside the program, in the repo and
        # where the build puts both.
        self.assertTrue(os.path.isfile(pins.PATHS_EXPR), pins.PATHS_EXPR)
        with open(pins.PATHS_EXPR) as f:
            self.assertIn("dockerTools.pullImage", f.read())


class TheWalksTools(unittest.TestCase):
    """Where the system is built, the suite runs on the PATH a run starts the walk with
    (hosts/msa2/press.nix, `pinsPath`), and says so with PRESS_UNIT_PATH: there, every tool
    the walk calls must be found, and the keyring the rules read must be a file — so a tool
    the unit lacks fails the build and never the first walk. By hand the PATH is a
    station's, and this is passed over."""

    @unittest.skipUnless(os.environ.get("PRESS_UNIT_PATH"),
                         "not on the unit's PATH: run where the system is built")
    def test_every_tool_the_walk_calls_is_on_the_units_path(self):
        self.assertEqual([tool for tool in pins.WALK_TOOLS if shutil.which(tool) is None], [])
        rules = pins.load_rules(RULES)
        self.assertEqual(pins.lacking(rules, dry=False), [])
        self.assertTrue(rules.RUNNER_KEYRING and os.path.isfile(rules.RUNNER_KEYRING),
                        "RUNNER_KEYRING names no file: %r" % rules.RUNNER_KEYRING)


FAKE_RULES = r'''
import json, os, sys
WORK_DIR = ""
MODE = os.environ.get("FAKE_RULES_MODE", "ok")
_state = {"gitlab": None, "netbird": None, "recipes": None, "images": None, "sources": None}
GITLAB_RUNNER_RECIPE = {"repo": "own", "path": "runner.nix"}
GITLAB_SERVER_RECIPES = [{"repo": "own", "path": "gitlab.nix"},
                         {"repo": "forge", "path": "forge.nix"}]
FORGE_RECIPE = GITLAB_SERVER_RECIPES[1]
SIBLING_DIRS = {}
NIXCI_RUNNER_PIN = {"repo": "ci", "path": "pin.nix"}
SIDECAR_RECIPE = "sidecar.nix"
REQUIRED_TOOLS = {"nix": "evaluating", "tar": "yarn's git branch"}


def write_state(*_a, **_k):
    raise AssertionError("the old press's record was written")


def ntfy(_msg):
    raise AssertionError("a page was sent")


def red(point, reason, cancelled=False):
    sys.exit("update-press: red at %s" % point)


def prefetch_pins(token, dry=False):
    if MODE == "raise":
        raise RuntimeError("a rule broke")
    if MODE == "red":
        red("2-resolve", "a rule gave up")
    if MODE == "exit":
        sys.exit(3)
    resolve_gitlab(token, dry=dry)
    _state.update(netbird={"outcome": "current", "current": "0.1.0", "reason": "same"},
                  recipes={}, images={}, sources={})
    return []


def resolve_gitlab(token, dry=False):
    write_state("2-resolve", "gitlab: current — newest")
    _state.update(gitlab={"outcome": "current", "current": "1.0.0", "reason": "newest"},
                  nixci_runner={"target": None, "why": "nothing planned"})


def nixci_runner_version(token):
    raise AssertionError("the forge's API was asked")


def nixci_runner_write(repo):
    plan = _state["nixci_runner"]
    plan.update(outcome="held", reason=plan["why"])
    return []


def nixpkgs_rev(lock):
    return lock["nodes"]["nixpkgs"]["locked"]["rev"]


def kernels_at(rev):
    return {"default": "1", "latest": "2"}


def _nothing(*_a, **_k):
    return ""


kernel_title_suffix = gitlab_title_suffix = recipes_title_suffix = _nothing
images_title_suffix = sources_title_suffix = sibling_title_suffix = _nothing
gitlab_summary = recipes_summary = images_summary = sources_summary = _nothing
_recipe_line = _image_line = _source_line = _nothing
parse_recipe = rewrite_recipe = _recipe_attr = recipe_version = recipe_label = _vt = _nothing
split_recipes = _nothing


def find_recipes(root):
    return []


def prefetch_image(*_a, **_k):
    raise AssertionError("an image was fetched")
'''


class TheProgramItself(unittest.TestCase):
    """The command, handed a rules file written here: what it refuses, and how it ends."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="press-pins-suite-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.rules = os.path.join(self.tmp, "rules.py")
        with open(self.rules, "w") as f:
            f.write(FAKE_RULES)
        self.tree = os.path.join(self.tmp, "own")
        os.makedirs(self.tree)
        self.plan_path = os.path.join(self.tmp, "plan.json")
        self.out = os.path.join(self.tmp, "out.json")
        self.plan = {"schema": pins.PLAN_SCHEMA, "dry": False, "same": [], "known": None,
                     "holds": {"gitlab": None},
                     "trees": {"own": {"tree": self.tree, "lock_before": None}}}
        # A PATH that holds every tool a walk calls and nothing else: each a file that would
        # fail if it were run, since these rules call none.
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for tool in pins.WALK_TOOLS + tuple(pins.OWN_TOOLS):
            path = os.path.join(self.bin, tool)
            with open(path, "w") as f:
                f.write("#!/bin/false\n")
            os.chmod(path, 0o755)

    def run_pins(self, argv=None, mode="ok", plan=True):
        if plan:
            with open(self.plan_path, "w") as f:
                json.dump(self.plan, f)
        if argv is None:
            argv = ["--rules", self.rules, "--plan", self.plan_path, "--out", self.out]
        return subprocess.run([sys.executable, PINS] + argv, capture_output=True, text=True,
                              env={"PATH": self.bin, "FAKE_RULES_MODE": mode,
                                   "PYTHONDONTWRITEBYTECODE": "1"})

    def result(self):
        with open(self.out) as f:
            return json.load(f)

    def refused(self, proc, words):
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("refused", proc.stderr)
        self.assertIn(words, proc.stderr)
        self.assertIn("nothing touched", proc.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_a_walk_ends_clean_and_leaves_its_result(self):
        proc = self.run_pins()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.result()
        self.assertEqual((result["schema"], result["state"]), (pins.SCHEMA, "walked"))
        self.assertEqual({row["key"]: row["outcome"] for row in result["subjects"]},
                         {"gitlab": "current", "sidecar": "current",
                          # The rules name a repo this plan has no tree of.
                          "runner": "held"})
        self.assertIn("ci, has no tree in this walk",
                      [row for row in result["subjects"] if row["key"] == "runner"][0]["reason"])
        # The stand-ins were in place: the rules' own would have raised.
        self.assertIn("[press-pins] gitlab: current — newest", proc.stdout)
        self.assertFalse(os.path.exists(self.out + ".tmp"))
        # No image was asked for and nothing was remembered: both are said, not left out.
        self.assertEqual((result["images"], result["memory"]),
                         ([], {"run": None, "recipes": 0, "unread": [], "paths": "not asked",
                               "reason": None}))
        # A plan that names a run to remember is taken, and its trees read by the rules' own
        # finder — which here finds no recipe.
        self.plan["known"] = {"run": "20261117T064500Z", "trees": {"own": self.tree},
                              "lacking": {"ci": "run 20261117T064500Z holds no commit of it"}}
        proc = self.run_pins()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.result()["memory"], {
            "run": "20261117T064500Z", "recipes": 0, "paths": "not asked", "reason": None,
            "unread": ["ci: run 20261117T064500Z holds no commit of it"]})

    def test_a_plan_that_says_a_hand_holds_gitlab_keeps_the_picker_from_speaking(self):
        why = "the first run takes its hop by itself"
        self.plan["holds"] = {"gitlab": why}
        proc = self.run_pins()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        gitlab = [row for row in self.result()["subjects"] if row["key"] == "gitlab"][0]
        self.assertEqual((gitlab["outcome"], gitlab["reason"]), ("held", "held by hand — " + why))
        # The rules' picker did not speak — its line is the one a walk without the hold
        # prints — and the hold did, through the stand-in for the old press's record.
        self.assertNotIn("gitlab: current — newest", proc.stdout)
        self.assertIn("[press-pins] gitlab: HELD — held by hand — " + why, proc.stdout)
        self.assertIn("[press-pins] GitLab is held by hand — %s: its picker is not asked" % why,
                      proc.stdout)
        # The rest of the rules walked as ever.
        self.assertEqual([row["outcome"] for row in self.result()["subjects"] if row["key"] == "sidecar"],
                         ["current"])

    def test_an_argument_it_does_not_understand_is_refused(self):
        for argv in ([], ["--plan", self.plan_path, "--rules", self.rules, "--out", self.out],
                     ["--rules", self.rules, "--plan", self.plan_path, "--out", self.out, "--dry"],
                     ["--rules", self.rules, "--plan", self.plan_path, "--out", ""]):
            self.refused(self.run_pins(argv), "it takes --rules FILE --plan FILE --out FILE")

    def test_a_plan_it_does_not_understand_is_refused(self):
        good = json.dumps(self.plan)
        for change, words in (
                (lambda p: p.update(schema="press-pins-plan/v2"), "is not a press-pins-plan/v3"),
                (lambda p: p.pop("holds"), "the plan's keys are not the ones this program reads: holds"),
                (lambda p: p.update(holds=None), "holds is not {gitlab}"),
                (lambda p: p.update(holds={}), "holds is not {gitlab}"),
                (lambda p: p.update(holds={"gitlab": None, "update": None}), "holds is not {gitlab}"),
                (lambda p: p.update(holds={"gitlab": ""}), "holds.gitlab is neither null nor a reason"),
                (lambda p: p.update(holds={"gitlab": True}), "holds.gitlab is neither null nor a reason"),
                (lambda p: p.update(holds={"gitlab": "two\nlines"}), "holds.gitlab is neither null nor a reason"),
                (lambda p: p.update(holds={"gitlab": " no reason starts with a blank"}),
                 "holds.gitlab is neither null nor a reason"),
                (lambda p: p.update(holds={"gitlab": "x" * 201}),
                 "holds.gitlab is neither null nor a reason: one line of at most 200 characters"),
                (lambda p: p.pop("known"), "the plan's keys are not the ones this program reads: known"),
                (lambda p: p.update(known=[]), "known is neither null nor {lacking, run, trees}"),
                (lambda p: p.update(known={"run": "20261117T064500Z", "trees": {}}),
                 "known is neither null nor {lacking, run, trees}"),
                (lambda p: p.update(known={"run": "yesterday", "trees": {}, "lacking": {}}),
                 "known names no run: 'yesterday'"),
                (lambda p: p.update(known={"run": "20261117T064500Z", "trees": [], "lacking": {}}),
                 "known's trees and lacking are not each {repo: …}"),
                (lambda p: p.update(known={"run": "20261117T064500Z", "lacking": {},
                                           "trees": {"own": self.tree + "-gone"}}),
                 "known tree 'own': %r is no folder at an absolute path" % (self.tree + "-gone")),
                (lambda p: p.update(known={"run": "20261117T064500Z", "lacking": {},
                                           "trees": {"own": "relative"}}),
                 "known tree 'own': 'relative' is no folder at an absolute path"),
                (lambda p: p.update(known={"run": "20261117T064500Z", "trees": {},
                                           "lacking": {"own": ""}}),
                 "known lacks 'own' and does not say why"),
                (lambda p: p.update(known={"run": "20261117T064500Z", "trees": {"own": self.tree},
                                           "lacking": {"own": "its commit is gone"}}),
                 "known both holds and lacks own"),
                (lambda p: p.update(drill=True), "the plan's keys are not the ones this program reads: drill"),
                (lambda p: p.pop("same"), "the plan's keys are not the ones this program reads: same"),
                (lambda p: p.update(dry="no"), "dry is neither true nor false"),
                (lambda p: p.update(trees={}), "the plan names no tree"),
                (lambda p: p["trees"]["own"].update(tree="relative"), "is no folder at an absolute path"),
                (lambda p: p["trees"]["own"].update(tree=self.tree + "-gone"), "is no folder at an absolute path"),
                (lambda p: p["trees"]["own"].update(lock_before="flake.lock"), "lock_before is neither null nor an absolute path"),
                (lambda p: p["trees"].update(Own={"tree": self.tree, "lock_before": None}), "tree 'Own' is not"),
                (lambda p: p.update(same=[{"repo": "own", "path": "a.nix"}]), "an entry of same is not"),
                (lambda p: p.update(same=[{"repo": "own", "path": "../a.nix",
                                           "as": {"repo": "ci", "path": "b.nix"}}]),
                 "names no path inside a tree: '../a.nix'"),
                (lambda p: p.update(same=[{"repo": "own", "path": "/etc/passwd",
                                           "as": {"repo": "ci", "path": "b.nix"}}]),
                 "names no path inside a tree: '/etc/passwd'"),
                (lambda p: p.update(same=[{"repo": "own", "path": "a.nix",
                                           "as": {"repo": "own", "path": "a.nix"}}]), "follows itself"),
                (lambda p: p.update(same=[{"repo": "own", "path": "a.nix", "as": {"repo": "ci", "path": "b.nix"}},
                                          {"repo": "own", "path": "a.nix", "as": {"repo": "ci", "path": "c.nix"}}]),
                 "is named twice in same")):
            self.plan = json.loads(good)
            change(self.plan)
            self.refused(self.run_pins(), words)
        with open(self.plan_path, "w") as f:
            f.write("{ not json")
        self.refused(self.run_pins(plan=False), "was not read")

    def test_a_rules_file_it_cannot_use_is_refused(self):
        with open(self.rules, "w") as f:
            f.write(FAKE_RULES.replace("def kernels_at", "def kernels_formerly_at"))
        self.refused(self.run_pins(), "lack what this program uses of them: kernels_at")
        with open(self.rules, "w") as f:
            f.write("raise RuntimeError('broken at import')\n")
        self.refused(self.run_pins(), "were not loaded: RuntimeError: broken at import")
        os.unlink(self.rules)
        self.refused(self.run_pins(), "were not loaded")

    def test_a_walk_that_lacks_a_tool_is_refused_before_anything_is_touched(self):
        os.unlink(os.path.join(self.bin, "tar"))
        os.unlink(os.path.join(self.bin, "gpgv"))
        self.refused(self.run_pins(),
                     "the walk's tools are not all on PATH: tar (yarn's git branch); "
                     "gpgv (the rules do not say what for)")
        # This program's own tool is asked for as the rules' are, with what it is for.
        for tool in ("tar", "gpgv"):
            with open(os.path.join(self.bin, tool), "w") as f:
                f.write("#!/bin/false\n")
            os.chmod(os.path.join(self.bin, tool), 0o755)
        os.unlink(os.path.join(self.bin, "nix-store"))
        self.refused(self.run_pins(),
                     "the walk's tools are not all on PATH: nix-store (asking msa2's store "
                     "whether it still holds an image's archive)")
        # A dry walk downloads nothing and checks no signature: it needs `nix` alone.
        self.plan["dry"] = True
        proc = self.run_pins()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.result()["state"], "walked")
        os.unlink(self.out)
        os.unlink(os.path.join(self.bin, "nix"))
        self.refused(self.run_pins(), "the walk's tools are not all on PATH: nix (evaluating)")

    def test_a_rule_that_raises_ends_it_crashed_by_name(self):
        proc = self.run_pins(mode="raise")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.result(), {"schema": pins.SCHEMA, "state": "crashed",
                                         "why": "RuntimeError: a rule broke"})
        self.assertIn("what the trees hold now is not to be used", proc.stdout)

    def test_the_old_presss_exit_ends_it_by_name_and_never_quietly(self):
        proc = self.run_pins(mode="red")
        self.assertEqual(proc.returncode, 1)
        result = self.result()
        self.assertEqual(result["state"], "crashed")
        self.assertIn("the rules called the old press's exit at 2-resolve: a rule gave up", result["why"])

    def test_a_rule_that_ends_the_process_still_leaves_a_result(self):
        proc = self.run_pins(mode="exit")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self.result()["state"], "crashed")
        self.assertIn("SystemExit", self.result()["why"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
