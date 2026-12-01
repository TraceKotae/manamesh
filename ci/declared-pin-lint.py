#!/usr/bin/env python3
"""declared-pin lint ([[update-one-press]]; ADR-0075) — no image reference without a home.

The red this exists to prevent is Renovate's: SILENCE THAT MEANS "NEVER LOOKED". Every
version the estate runs lives in one of three homes — `flake.lock`, a `pullImage` recipe
with a tracked tag, or a picker — and the image lines OUTSIDE a recipe (CI job images, the
runner config's floor images, the Kestra flows' task images) are the press's fourth
surface since 2026-09-04 ([[press-recipe-versions]] part 3): digests the walker rewrites
in place, each line DECLARED by a marker in its trailing comment. This lint makes the
undeclared state loud:

  * every image line in the declared homes (`IMAGE_HOMES` in the press's rules,
    hosts/msa2/press/rules.py — the SAME
    scan set and the SAME parser the walker uses, imported from there, so "every line is
    declared" here and "every declared line moves" there are one enumeration) carries
    exactly one of three markers, each naming where its version lives:
      # tracked: <tag|shape>   the registry — the press re-resolves it (a name tag by
                               manifest HEAD, a shape by the tag list); the line MUST
                               carry a digest — a marker is not a pin;
      # lockstep: <recipe>     a recipe's literal copy (the gate's kestra job): the line
                               must equal the recipe's image:label@digest, or red —
                               the press moves both in one commit;
      # loaded: <recipe>       a store-built image's FIXED tag re-pointed by the loader
                               (hosts/msa2/ci-images.nix): the recipe must declare that
                               name and tag; no digest belongs on the line;
      # held: <reason>         a digest a NAMED mechanism limit stops from moving — the
                               press never resolves it but names it HELD with the reason
                               in every receipt (the gate's own image under nixci's
                               image-seeded /nix volume, 2026-09-04); the reason is
                               required and a held bare tag is still "pin it";
    a line with NO marker — bare tag or digest — is a VIOLATION unless its file is waived
    (ci/declared-pins-waiver.txt, the honest residue list, EMPTY since 2026-09-04);
    an `${…}` interpolation (compose) is not a reference; an unparsable value fails closed;
  * a `@sha256:<64 hex>` anywhere else in the repo is a VIOLATION unless waived —
    `pullImage` argument sets never trip it (imageName/imageDigest are separate attrs);
  * every SOURCE hash under `app/` and `modules/` — a `hash =`/`sha256 =` literal that is
    not part of a `pullImage` recipe, i.e. a build fetching somebody else's source — is
    either a pin attr some source contract DECLARES (`revAttr`/`hashAttr`/`versionAttr`/
    `yarnHashAttr`, session 33's git-rev shape) or carries `# lockstep: <what>` naming what
    it moves with; anything else is a VIOLATION. This is the class craig and quartz-builder
    were the last members of, and the rule is what stops it growing back: a new
    `fetchFromGitHub` with a typed rev reds the gate on the day it is written, not at the
    press that silently skips it;
  * every `tags:` source contract's version attr holds the whole version of a tag the shape
    matches — the shape's one dotted run of numbers, its fixed numbers in it — because the press
    writes nothing else into it: an attr spelled around a fixed major, as the press's reading of
    the stars alone made the rule until 2026-12-01, would be rewritten by the next press
    ([[press-shape-literal-runs]]); a declared attr the file does not carry exactly once, which
    the press would hold every run, is a VIOLATION too;
  * a waived file with no digest and no image line left is a VIOLATION (stale waiver);
  * `ci/*-fixture/` trees are seeded input for the gate's lints, never customers: skipped.

Widened 2026-09-04 ([[declared-pin-bare-tags]]): before, a bare `name:tag` produced no
hit at all — neither counted nor waivable — and two Kestra probes sat in exactly that
state; the hardcoded kestra_lockstep became the `# lockstep:` marker's general check.

The forge gate runs `--self-test` (every rule against a seeded root, teeth proven before
the repo is read), then the repo (must be green), then ci/declared-pin-fixture (must be
RED, naming BOTH an unwaived digest and a bare tag — the needs-lint idiom).
"""

import argparse
import importlib.util
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PRESS_PY = os.path.normpath(os.path.join(HERE, "..", "hosts", "msa2", "press", "rules.py"))
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}")
WAIVER = "ci/declared-pins-waiver.txt"
SELF_SKIP = {WAIVER, "ci/declared-pin-lint.py"}
FIXTURE_RE = re.compile(r"^ci/[^/]+-fixture(?:/|$)")
REMEDY = ("mark it (`# tracked: <tag|shape>` for a registry image the press moves, "
          "`# lockstep: <recipe>` for a recipe's literal copy, `# loaded: <recipe>` for a "
          "store-built tag the loader re-points, `# held: <reason>` for a digest a named "
          "mechanism limit stops from moving) or waive the file with a reason in %s"
          % WAIVER)


def load_press():
    """The walker's parser and scan set, from the press's rules themselves (import is
    side-effect free: module-level env reads with defaults, measured 2026-09-04)."""
    spec = importlib.util.spec_from_file_location("press_rules", PRESS_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_digests(root: str) -> dict:
    """path (relative to root) -> line numbers carrying a full digest reference."""
    hits = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            if rel in SELF_SKIP or FIXTURE_RE.match(rel):
                continue
            try:
                with open(full, errors="ignore") as fh:
                    for n, line in enumerate(fh, 1):
                        if DIGEST.search(line):
                            hits.setdefault(rel, []).append(n)
            except OSError:
                continue
    return hits


def load_waivers(root: str) -> list:
    try:
        with open(os.path.join(root, WAIVER)) as fh:
            return [ln.strip() for ln in fh
                    if ln.strip() and not ln.strip().startswith("#")]
    except OSError:
        return []


def lockstep_check(root: str, ln: dict, press) -> str:
    """The line is a recipe's literal copy: image:label@digest must equal the recipe's
    (label = finalImageTag minus its -<digest12> suffix). Unreadable = fail closed."""
    where, recipe = "%s:%d" % (ln["path"], ln["line"]), ln["marker"][1]
    try:
        rec = press.parse_recipe(open(os.path.join(root, recipe)).read())
        want = "%s:%s@%s" % (rec["imageName"], press.recipe_label(rec["finalImageTag"]),
                             rec["imageDigest"])
    except Exception as e:  # noqa: BLE001 — any unreadable side is a red
        return "%s: lockstep recipe %s unreadable (%s) — fail closed" % (where, recipe, e)
    have = "%s:%s@%s" % (ln["image"], ln["tag"], ln["digest"])
    if have != want:
        return ("%s: lockstep copy BROKEN — %s says %s, the line carries %s; bump both in "
                "one MR (the recipe is the source; the press moves the copy with it)"
                % (where, recipe, want, have))
    return ""


def loaded_check(root: str, ln: dict) -> str:
    """The line names a store-built image's fixed tag: the recipe declares that name and
    tag (dockerTools' `name = "…"; tag = "…";`), and no digest sits on the line."""
    where, recipe = "%s:%d" % (ln["path"], ln["line"]), ln["marker"][1]
    if ln["digest"]:
        return ("%s: a loaded image is a fixed tag the loader re-points — no digest "
                "belongs on it" % where)
    try:
        text = open(os.path.join(root, recipe)).read()
    except OSError as e:
        return "%s: loaded recipe %s unreadable (%s) — fail closed" % (where, recipe, e)
    name_ok = re.search(r'^\s*name\s*=\s*"%s"\s*;' % re.escape(ln["image"]), text, re.M)
    tag_ok = re.search(r'^\s*tag\s*=\s*"%s"\s*;' % re.escape(ln["tag"] or ""), text, re.M)
    if not (name_ok and tag_ok):
        return ("%s: loaded recipe %s does not declare name = \"%s\" and tag = \"%s\""
                % (where, recipe, ln["image"], ln["tag"]))
    return ""


# sha512 too: an npm file is pinned by the `dist.integrity` npm publishes, and that is a sha512
# (app/quartz/site-libs.nix, 2026-10-02) — a source hash the sha256-only pattern could not see.
SOURCE_HASH_RE = re.compile(
    r'^\s*(?P<attr>[A-Za-z_][A-Za-z0-9_\'-]*)\s*=\s*"(?P<val>sha(?:256|512)-[A-Za-z0-9+/=]+)"\s*;'
    r'(?P<rest>.*)$')
SOURCE_MARKER_RE = re.compile(r"#\s*lockstep:\s*(?P<what>.+)$")


def source_pins(root: str, press) -> dict:
    """Every source contract's declared pin attrs, by file — read with the PRESS's own
    parser and scan set, so 'every source hash is declared' here and 'every declared source
    moves' there are one enumeration (the image homes' rule, applied to the fourth shape)."""
    out = {}
    for rel in press.find_sources(root):
        names, bad = set(), []
        try:
            text = open(os.path.join(root, rel)).read()
            parts = press.split_sources(text)
        except OSError as e:
            out[rel] = (set(), ["%s: unreadable (%s) — fail closed" % (rel, e)])
            continue
        for part in parts:
            try:
                c = press.parse_source(part)
            except ValueError as e:
                bad.append("%s: source contract refused by the press's own parser (%s) — "
                           "the press would HOLD this pin every run" % (rel, e))
                continue
            names |= {c[k] for k in ("rev_attr", "hash_attr", "version_attr", "yarn_attr")
                      if c[k]}
            bad += tags_version_check(rel, text, c, press)
        out[rel] = (names, bad)
    return out


def tags_version_check(rel: str, text: str, c: dict, press) -> list:
    """A `tags:` route's version is the tag's WHOLE version — the shape's one dotted run of
    numbers with its fixed numbers in it (press.pick_version_tag) — and the press writes nothing
    else, so a version attr the press would not read back from a tag the shape matches is
    rewritten by the next press into a version the build was never written for: a pin spelled
    around a fixed major — `bpmnlintMinorPatch = "2.0"` beside `version = "12.${…}"`, the rule
    while the press read the stars alone (2026-10-26, [[obsidianai-bpmn-layout]]) — would take
    its next tag as 12.12.2.1 ([[press-shape-literal-runs]], 2026-12-01). The check is the press's
    own reading run backwards: the tag the attr makes (press.shape_tag) must match the shape, and
    the press must read the attr back from it. Pure."""
    kind, _, shape = c["ref"].partition(":")
    if kind != "tags" or not c["version_attr"]:
        return []
    try:
        have = press.read_attr(text, c["version_attr"])
    except ValueError as e:
        return ["%s: source pin %s: %s — the press would HOLD it every run" % (rel, c["name"], e)]
    tag = press.shape_tag(shape, have)
    if not press.shape_re(shape).fullmatch(tag) or press.pick_version_tag([tag], shape)[1] != have:
        return ["%s: source pin %s: its %s holds %r, which is not the whole version of a tag the "
                "shape %s matches — the press writes the tag's whole version, a fixed number and "
                "all, so the next press would rewrite it; write the whole version"
                % (rel, c["name"], c["version_attr"], have, shape)]
    return []


def source_check(root: str, press) -> tuple:
    """(violations, count) over every source hash under app/ and modules/. A hash inside a
    `pullImage` recipe belongs to the image lint above and is skipped here — the two rules
    must not both own a line, or a recipe would need two markers."""
    violations, seen = [], 0
    pins = source_pins(root, press)
    for rel, (_, bad) in sorted(pins.items()):
        violations += bad
    for d in press.RECIPE_DIRS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(root, d)):
            dirnames[:] = [x for x in dirnames if x != ".git"]
            for name in sorted(filenames):
                if not name.endswith(".nix"):
                    continue
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, root)
                if FIXTURE_RE.match(rel):
                    continue
                try:
                    text = open(full, errors="ignore").read()
                except OSError:
                    continue
                declared = pins.get(rel, (set(), []))[0]
                # A recipe file's own pin lines are the image lint's business.
                recipe_spans = []
                try:
                    parts = press.split_recipes(text)
                    off = len(parts[0])
                    for part in parts[1:]:
                        recipe_spans.append((off, off + len(part)))
                        off += len(part)
                except ValueError:
                    pass
                pos, lineno = 0, 0
                for line in text.splitlines(keepends=True):
                    lineno += 1
                    start, pos = pos, pos + len(line)
                    m = SOURCE_HASH_RE.match(line.rstrip("\n"))
                    if not m:
                        continue
                    if any(a <= start < b for a, b in recipe_spans):
                        continue
                    seen += 1
                    where = "%s:%d" % (rel, lineno)
                    mk = SOURCE_MARKER_RE.search(m.group("rest"))
                    if mk and mk.group("what").strip():
                        continue
                    if mk:
                        violations.append("%s: a lockstep source hash names what it moves "
                                          "with (`# lockstep: <attr or file>`)" % where)
                        continue
                    if m.group("attr") in declared:  # a contract's own pin line
                        continue
                    violations.append(
                        "%s: undeclared source hash %s — give its build a source contract "
                        "(`trackedSource`/`trackedRef` + the pin attrs the press rewrites, "
                        "session 33) or mark the line `# lockstep: <what it moves with>`"
                        % (where, m.group("val")[:24]))
    return violations, seen


def lint(root: str, press) -> tuple:
    """(violations, stats) for one root."""
    violations, seen = [], set()  # seen: image lines — each owns its own verdict below
    stats = {"tracked": 0, "lockstep": 0, "loaded": 0, "held": 0}
    waived = load_waivers(root)
    lines = press.find_image_lines(root)
    for ln in lines:
        rel, where = ln["path"], "%s:%d" % (ln["path"], ln["line"])
        if ln.get("interp"):
            continue
        seen.add((rel, ln["line"]))
        if ln.get("error"):
            violations.append("%s: %s — fail closed" % (where, ln["error"]))
            continue
        mk = ln.get("marker")
        if mk is None:
            if rel in waived:
                continue
            kind = "unmarked @sha256: reference" if ln["digest"] else "bare tag"
            violations.append("%s: %s %s — %s" % (where, kind, ln["value"], REMEDY))
            continue
        word, val = mk
        if word == "tracked":
            if not ln["digest"]:
                violations.append("%s: marked bare tag %s — pin it (a marker is not a "
                                  "pin; the press moves pins, it does not create them)"
                                  % (where, ln["value"]))
                continue
            if not ln["tag"]:
                violations.append("%s: a tracked line names its tag (image:tag@digest)" % where)
                continue
            stats["tracked"] += 1
        elif word == "lockstep":
            if not ln["digest"]:
                violations.append("%s: a lockstep copy carries the recipe's digest" % where)
                continue
            err = lockstep_check(root, ln, press)
            if err:
                violations.append(err)
            stats["lockstep"] += 1
        elif word == "held":
            if not ln["digest"]:
                violations.append("%s: held bare tag %s — pin it (a hold is not a pin either)"
                                  % (where, ln["value"]))
                continue
            if not val:
                violations.append("%s: a hold names its reason (`# held: <why, and the "
                                  "task>`)" % where)
                continue
            stats["held"] += 1
        else:
            err = loaded_check(root, ln)
            if err:
                violations.append(err)
            stats["loaded"] += 1
    pins = find_digests(root)
    for rel in sorted(pins):
        if rel in waived:
            continue
        stray = [n for n in pins[rel] if (rel, n) not in seen]
        if stray:
            violations.append(
                "%s:%d: unwaived @sha256: reference — declare it as a pullImage recipe "
                "(ADR-0075) or a marked image line in a CI, runner or Kestra home, or "
                "waive it with a reason in %s" % (rel, stray[0], WAIVER))
    homes = {ln["path"] for ln in lines}
    for rel in waived:
        if rel not in pins and rel not in homes:
            violations.append(
                "%s: STALE WAIVER for %s — the file carries no digest and no image line "
                "any more (migrated or deleted); remove its line so the list stays honest"
                % (WAIVER, rel))
    src_violations, src_seen = source_check(root, press)
    violations += src_violations
    return violations, {**stats, "waived": len(waived),
                        "lines": len([ln for ln in lines if not ln.get("interp")]),
                        "sources": src_seen}


def self_test(press) -> int:
    """Every rule against a seeded root — proven before the repo is read."""
    D1 = "sha256:" + "1" * 64
    root = tempfile.mkdtemp(prefix="declared-pin-")
    fails = []

    def seed(rel, text):
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            fh.write(text)

    seed("ci/a.yml", "\n".join([
        "ok:", "  image: python:3.12-alpine@%s  # tracked: 3.12-alpine" % D1,
        "unmarked:", "  image: python:3.12-alpine@%s" % D1,
        "bare:", "  image: node:22",
        "markedbare:", "  image: node:22  # tracked: 22",
        "loaded:", "  image:", "    name: dnd-worker:ci  # loaded: app/dnd-worker/image.nix",
        "    pull_policy: never",
        "loadedmissing:", "  image:", "    name: ghost:ci  # loaded: app/ghost/image.nix",
        "loadeddigest:", "  image:", "    name: dnd-worker:ci@%s  # loaded: app/dnd-worker/image.nix" % D1,
        "lock:", "  image:", "    name: kestra/kestra:v1.3.37@%s  # lockstep: app/kestra/image.nix" % D1,
        "    entrypoint: [\"\"]",
        "lockbad:", "  image:", "    name: kestra/kestra:v1.3.36@%s  # lockstep: app/kestra/image.nix" % D1,
        "junk:", "  image: nginx:alpine junk",
        "held:", "  image: nixos/nix:2.34.8@%s  # held: the volume is seeded from this image" % D1,
        "heldbare:", "  image: nixos/nix:2.34.8  # held: no digest here",
        "heldmute:", "  image: nixos/nix:2.34.8@%s  # held:" % D1,
        # a job's services list ([[authentik-walk-in-gate]]): the `- name:` form is declared like
        # any line (counted, silent); a bare string, a map opening with another key and an inline
        # list are refused by line — even when the name further down carries no digest
        "svc:", "  services:", "    - name: postgres:18-alpine@%s  # tracked: 18-alpine" % D1,
        "      alias: db", "svcbad:", "  services:", "    - postgres:18", "    - alias: x",
        "      name: redis:8", "svcinline:", "  services: [postgres:18]", ""]))
    seed("app/dnd-worker/image.nix", 'pkgs.dockerTools.streamLayeredImage {\n  name = "dnd-worker";\n'
                                     '  tag = "ci";\n}\n')
    seed("app/kestra/image.nix", 'pkgs.dockerTools.pullImage {\n  imageName = "kestra/kestra";\n'
                                 '  imageDigest = "%s";\n  hash = "sha256-x=";\n'
                                 '  finalImageName = "kestra";\n  finalImageTag = "v1.3.37-%s";\n}\n'
                                 % (D1, "1" * 12))
    seed("app/kestra-flows/f.yaml",
         "tasks:\n  - id: x\n    containerImage: docker.io/library/python:3.13-alpine@%s  # tracked: 3.13-alpine\n" % D1)
    seed("app/gitlab-runner/config.toml",
         '[[runners]]\n  name = "manamesh-ci"\n  [runners.docker]\n'
         '    image = "moby/buildkit:rootless@%s"  # tracked: rootless\n' % D1)
    seed("app/x/compose.yaml", "services:\n  app:\n    image: ${X_IMAGE:?store-loaded}\n")
    seed("docs/note.md", "pinned at foo@%s once\n" % D1)
    seed("ci/some-fixture/x.yml", "job:\n  image: a:b@%s\n" % D1)
    seed(WAIVER, "# header\ndocs/note.md\ngone/file.yml\n")
    # session 33's source-pin rule: a declared pin (silent), a lockstep-marked hash
    # (silent), an empty marker, an undeclared hash, and a contract the PRESS's own parser
    # refuses — which is a violation here because the press would hold that pin every run.
    seed("app/src/good.nix", "\n".join([
        "let", '  s = {', '    trackedSource = "github:o/r";',
        '    trackedRef = "branch:v1";', '    revAttr = "goodRev";',
        '    hashAttr = "goodHash";', "  };",
        '  goodRev = "0123456789abcdef0123456789abcdef01234567";',
        '  goodHash = "sha256-AAA=";',
        '  nodeHash = "sha256-BBB="; # lockstep: goodRev (upstream install.config)',
        "in 1", ""]))
    seed("app/src/bad.nix", 'let\n  h = "sha256-CCC=";\nin 1\n')
    seed("app/src/empty.nix", 'let\n  h = "sha256-DDD="; #  lockstep:   \nin 1\n')
    # An npm file's sha512 integrity is a source hash like any other: marked, silent; bare, red.
    seed("app/src/npm.nix", "\n".join([
        "let",
        '  a = { url = "u";',
        '    hash = "sha512-EEE=="; # lockstep: the version a plugin names',
        "  };",
        '  b = { url = "u";',
        '    hash = "sha512-FFF==";',
        "  };",
        "in 1", ""]))
    seed("app/src/refused.nix", "\n".join([
        "let", "  s = {", '    trackedSource = "github:o/r";',
        '    trackedRef = "branch:v1";', '    revAttr = "r";', "  };", "in 1", ""]))
    # A tags route's version is the tag's whole version: one holding it (silent), and one spelled
    # around a fixed major, which the next press would rewrite — the rule the other way round
    # until 2026-12-01 ([[press-shape-literal-runs]]).
    seed("app/src/tags.nix", "\n".join([
        "let", "  s = {", '    trackedSource = "github:o/r";', '    trackedRef = "tags:v12.*.*";',
        '    versionAttr = "tMinorPatch";', '    hashAttr = "tHash";', "  };",
        '  tMinorPatch = "0.0";', '  tHash = "sha256-GGG=";', "in 1", ""]))
    seed("app/src/tagswhole.nix", "\n".join([
        "let", "  s = {", '    trackedSource = "github:o/w";', '    trackedRef = "tags:v12.*.*";',
        '    versionAttr = "wVersion";', '    hashAttr = "wHash";', "  };",
        '  wVersion = "12.0.0";', '  wHash = "sha256-HHH=";', "in 1", ""]))

    def expect(name, got, want):
        if got != want:
            fails.append("%s\n      got:  %r\n      want: %r" % (name, got, want))

    v, stats = lint(root, press)
    want = ["ci/a.yml:4: unmarked @sha256: reference python:3.12-alpine@%s — mark it" % D1,
            "ci/a.yml:6: bare tag node:22 — mark it",
            "ci/a.yml:8: marked bare tag node:22 — pin it (a marker is not a pin",
            "ci/a.yml:15: loaded recipe app/ghost/image.nix unreadable",
            "ci/a.yml:18: a loaded image is a fixed tag",
            "ci/a.yml:25: lockstep copy BROKEN — app/kestra/image.nix says kestra/kestra:v1.3.37@%s, the line carries kestra/kestra:v1.3.36@%s" % (D1, D1),
            "ci/a.yml:27: text after the reference: 'junk' — fail closed",
            "ci/a.yml:31: held bare tag nixos/nix:2.34.8 — pin it",
            "ci/a.yml:33: a hold names its reason",
            "ci/a.yml:40: a service is written `- name: <image>:<tag>@<digest>`",
            "ci/a.yml:41: a service is written `- name: <image>:<tag>@<digest>`",
            "ci/a.yml:44: services written inline",
            "%s: STALE WAIVER for gone/file.yml" % WAIVER,
            "app/src/bad.nix:2: undeclared source hash sha256-CCC=",
            "app/src/empty.nix:2: a lockstep source hash names what it moves with",
            "app/src/npm.nix:6: undeclared source hash sha512-FFF==",
            "app/src/refused.nix: source contract refused by the press's own parser "
            "(source pin declares no hashAttr)",
            "app/src/tags.nix: source pin r: its tMinorPatch holds '0.0', which is not the whole "
            "version of a tag the shape v12.*.* matches"]
    expect("every rule fires exactly once on the seeded root (%d violations)" % len(v),
           [any(x.startswith(w) for x in v) for w in want] + [len(v)], [True] * len(want) + [len(want)])
    expect("the declared lines are counted by marker",
           (stats["tracked"], stats["lockstep"], stats["loaded"], stats["held"], stats["waived"]),
           (4, 2, 3, 1, 2))
    # A declared pin line and a `# lockstep:`-marked one are SILENT and still counted — the
    # rule is "every source hash has a home", not "every source hash moves".
    expect("source hashes: all eight seen (two sha512), only the undeclared ones and the empty marker red",
           stats["sources"], 8)
    seed(WAIVER, "# header\n")
    v2, _ = lint(root, press)
    expect("an unwaived digest in prose reds by file and line",
           any(x.startswith("docs/note.md:1: unwaived @sha256: reference") for x in v2), True)
    expect("the fixture tree is skipped as a class",
           any("some-fixture" in x for x in v + v2), False)
    seed("ci/a.yml", "ok:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n" % D1)
    seed("docs/note.md", "clean\n")
    for rel in ("app/src/bad.nix", "app/src/empty.nix", "app/src/refused.nix", "app/src/npm.nix",
                "app/src/tags.nix"):
        seed(rel, 'let\n  h = "sha256-CCC="; # lockstep: goodRev\nin 1\n')
    v3, s3 = lint(root, press)
    expect("a clean root is green with the arc's floor (0 waived)", (v3, s3["waived"]), ([], 0))
    shutil.rmtree(root, ignore_errors=True)
    if fails:
        print("declared-pin lint self-test: FAILED %d" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("declared-pin lint self-test: OK — every rule fired once on the seeded root")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    press = load_press()
    if args.self_test:
        return self_test(press)
    violations, stats = lint(args.root, press)
    if violations:
        print("declared-pin lint: %d violation(s)" % len(violations))
        for v in violations:
            print("  - " + v)
        return 1
    print("declared-pin lint: OK — %d image line(s) declared (%d tracked, %d lockstep, "
          "%d loaded, %d held) and %d source hash(es) declared or lockstep, %d waived "
          "file(s); the arc's floor is 0"
          % (stats["lines"], stats["tracked"], stats["lockstep"], stats["loaded"],
             stats["held"], stats["sources"], stats["waived"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
