#!/usr/bin/env python3
"""estate-graph — declared doc edges, materialized backlinks, netbird cross-check.

Docs declare OUTBOUND references in YAML-frontmatter lists (the law lives in
docs/README.md "The estate graph"):

    ---
    consumes: [whisper, craig (files)]   # bare = a mesh edge, checked below
    part-of: [kestra]
    see-also: [media-rescan]
    adr: [0064]
    ---

Slug identity: `whisper` means app/whisper/ and its front door app/whisper/README.md.
This script derives the REVERSE edges and materializes them into each referenced
front door as a generated block between `<!-- graph:begin -->` / `<!-- graph:end -->`
markers — full regeneration every run (removals propagate, hand-edits self-heal;
the tasks-board pattern). Prose links are never edges: declared edges only.

Checks (any hit = exit 1):
  - every app/<slug>/ has a front-door README.md
  - every declared slug resolves; every adr: entry matches docs/adr/NNNN-*.md
  - a BARE `consumes:` entry claims a MESH dependency and must match a netbird
    grant (source-group membership x policy destination, parsed from netbird/*.tf);
    non-mesh consumption names its channel: `craig (files)`. Both directions red:
    a bare edge with no grant, and a service-to-service grant with no bare edge.
    Scope: pairs where BOTH endpoints are app/<slug>/ services — hosts, humans
    (acc_*), the watch-tower and foreign-repo pods drop out of the slug set
    naturally. Host-resident services (games-control etc.) are therefore
    UNCHECKED v1 — open question in docs/README.md.
  - a front door's `forbids: [gitlab, forge]` names mesh identities (a `scar_<x>` group)
    that must have NO mesh path to or from this service, either way — any policy whose
    source members and destination join the two is red, with the policy as evidence.
    Membership follows computed groups (`peers = ... netbird_group.X.peers ...`), so a
    path through a group that another group decides is still a path. One-way like
    `adr:`, never materialized (the authentik no-GitLab rule, ADR-0090).
  - generated blocks on disk match the computed ones (stale = red; --write fixes)

Modes:  estate-graph.py            check only (the gate's mode)
        estate-graph.py --write    regenerate blocks in place
        estate-graph.py --root DIR run against DIR (the fixture inversion)
        estate-graph.py --self-test  prove the walk's pruning and path rules

stdlib only (the declared-pin-lint idiom); the frontmatter dialect is the strict
subset above, hand-parsed — an unparseable frontmatter line is a red, not a skip.
"""

import argparse
import os
import re
import sys

# An argument this does not know is refused (argparse: usage, exit 2), never dropped —
# membership tests used to run check mode on a mistyped `--wirte` and report on a run
# nobody asked for.
_ap = argparse.ArgumentParser(prog="estate-graph.py",
                              description="declared doc edges: check (default) or regenerate")
_ap.add_argument("--write", action="store_true", help="regenerate the generated blocks in place")
_ap.add_argument("--self-test", action="store_true", help="prove the walk's pruning and path rules")
_ap.add_argument("--root", default=".", metavar="DIR", help="run against DIR (the fixture inversion)")
_args = _ap.parse_args()
WRITE, SELF_TEST, ROOT = _args.write, _args.self_test, _args.root

MARK_BEGIN = "<!-- graph:begin -->"
MARK_END = "<!-- graph:end -->"
EDGE_KEYS = ("consumes", "part-of", "see-also")
REVERSE_LABEL = {"consumes": "Consumed by", "part-of": "Components", "see-also": "Related"}
SKIP_DIRS = {".git", ".terraform", "node_modules", ".pytest_cache", "done"}

errors = []


def err(msg):
    errors.append(msg)
    print(f"ERROR: {msg}")


def doc_path(rel, name):
    """A walked file's repo-relative path.

    ⭐ `removeprefix`, never `lstrip("./")`. lstrip takes a SET of characters and eats
    EVERY leading `.` and `/`, so a path under a dot-directory came back with its dot
    gone — `.claude/x/CLAUDE.md` became `claude/x/CLAUDE.md` — and the open() below died
    on a file that was plainly there (measured 2026-08-28). The prefix is what we mean,
    so say prefix.
    """
    return os.path.join(rel, name).replace("\\", "/").removeprefix("./") if rel != "." else name


def skipped_dir(rel, name):
    """Is this directory pruned from the walk?

    ⭐ DOT-DIRECTORIES ARE SKIPPED AS A CLASS, not by name. They are where tools park
    working copies of the whole repo — `.claude/worktrees/` holds one per parked session
    — and a copy's docs declare the same edges as the originals, so walking them turns
    every real edge into a duplicate. Measured 2026-08-28: six stale worktrees put 2157
    extra .md files in the walk and the check reported 418 problems, not one of them
    real. Safe as a blanket rule because this repo keeps no tracked markdown inside a
    dot-directory (checked: zero); SKIP_DIRS keeps the entries that are not dotted.
    """
    return (name in SKIP_DIRS or name.startswith(".") or name.endswith("-fixture")
            or doc_path(rel, name) in ("docs/tasks", "docs/adr"))


def md_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel = os.path.relpath(dirpath, ROOT)
        dirnames[:] = [d for d in dirnames if not skipped_dir(rel, d)]
        for f in sorted(filenames):
            if f.endswith(".md"):
                yield doc_path(rel, f)


def _self_test():
    """Prove the two rules above, because THE GATE CANNOT SEE THEM otherwise.

    A CI checkout is clean: no `.claude/worktrees/`, no dot-directory of any kind, so
    the walk's pruning rule has nothing to prune and a regression in it would pass every
    pipeline green and only break on the operator's own box. This is the
    `gitlab-preflight --self-test` idiom for exactly that reason — the assertions run
    where the condition can be constructed rather than where it happens to occur.
    """
    fails = []

    def check(what, got, want):
        ok = got == want
        print(f"  {'ok  ' if ok else 'FAIL'}  {what}" + ("" if ok else f"  got {got!r}, want {want!r}"))
        if not ok:
            fails.append(what)

    # the pruning rule — the dot-directory class, and the named exceptions beside it
    check("a dot-directory is pruned", skipped_dir(".", ".claude"), True)
    check("so is one nested deeper", skipped_dir("app/hub", ".direnv"), True)
    check("a named skip is pruned", skipped_dir(".", "node_modules"), True)
    check("a fixture tree is pruned", skipped_dir("ci", "estate-graph-fixture"), True)
    check("docs/tasks is pruned", skipped_dir("docs", "tasks"), True)
    check("docs/adr is pruned", skipped_dir("docs", "adr"), True)
    check("an ordinary directory is NOT", skipped_dir(".", "docs"), False)
    check("nor is one that merely contains a dot", skipped_dir(".", "a.b"), False)
    check("nor a hosts subdirectory", skipped_dir("hosts", "msa2"), False)

    # the path rule — the lstrip trap, asserted from both sides
    check("a root file keeps its bare name", doc_path(".", "README.md"), "README.md")
    check("a nested file gets its directory", doc_path("docs", "README.md"), "docs/README.md")
    check("a dotted path KEEPS its dot", doc_path(".claude/worktrees/x", "CLAUDE.md"),
          ".claude/worktrees/x/CLAUDE.md")
    # the anti-case, stated so the trap cannot come back unnoticed
    check("lstrip would have eaten it (this is the bug)",
          ".claude/worktrees/x/CLAUDE.md".lstrip("./"), "claude/worktrees/x/CLAUDE.md")

    if fails:
        print(f"FAIL: estate-graph self-test — {len(fails)} assertion(s)")
        return 1
    print("OK: estate-graph self-test — pruning and path rules hold")
    return 0


if SELF_TEST:
    sys.exit(_self_test())


ENTRY_RE = re.compile(r"^([a-z0-9][a-z0-9-]*)(?: \(([a-z-]+)\))?$")
ADR_RE = re.compile(r"^\d{4}$")


def parse_frontmatter(path, text):
    """Return {key: [entries]} for the edge keys, or None if no frontmatter."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    fm, key = {}, None
    for i, line in enumerate(lines[1:], start=2):
        if line.strip() == "---":
            return fm
        m = re.match(r"^([A-Za-z0-9_-]+):(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if key not in EDGE_KEYS and key not in ("adr", "forbids"):
                key = None  # foreign key (title, status, ...) — ignored, incl. its block list
                continue
            if val.startswith("[") and val.endswith("]"):
                fm[key] = [v.strip().strip('"').strip("'") for v in val[1:-1].split(",") if v.strip()]
                key = None
            elif val == "":
                fm[key] = []
            else:
                err(f"{path}:{i}: edge key '{key}' takes a list ([a, b] or '- a' lines), got a scalar")
                key = None
        elif re.match(r"^\s*-\s+\S", line):
            if key is not None:
                fm[key].append(re.sub(r"^\s*-\s+", "", line).strip().strip('"').strip("'"))
        elif line.strip() == "" or line.lstrip().startswith("#"):
            continue
        elif key is None:
            continue  # continuation of a foreign key's value
        else:
            err(f"{path}:{i}: unparseable frontmatter line inside '{key}': {line!r}")
    err(f"{path}: frontmatter never closed (no terminating ---)")
    return fm


def parse_netbird(nb_dir):
    """(consumer_slug, target_slug) pairs + provenance, from groups/keys/policies."""

    def norm(name):
        return name.replace("_", "-")

    def read(name):
        p = os.path.join(nb_dir, name)
        return open(p, encoding="utf-8").read() if os.path.exists(p) else ""

    # membership: group -> {member slug}. scar_<x> implicitly contains x (the pod IS the peer).
    members = {}

    def blocks(text, kind):
        for m in re.finditer(
            r'resource "' + kind + r'" "([A-Za-z0-9_]+)"\s*\{', text
        ):
            depth, i = 1, m.end()
            while i < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[i], 0)
                i += 1
            yield m.group(1), text[m.end():i]

    for key_name, body in blocks(read("setup-keys.tf"), "netbird_setup_key"):
        for g in re.findall(r"netbird_group\.([A-Za-z0-9_]+)\.id", body):
            members.setdefault(g, set()).add(norm(key_name))
    computed = {}  # group -> {groups whose members it takes: `peers = ... netbird_group.X.peers ...`}
    for group_name, body in blocks(read("groups.tf"), "netbird_group"):
        for peer in re.findall(r"data\.netbird_peer\.([A-Za-z0-9_]+)\.id", body):
            members.setdefault(group_name, set()).add(norm(peer))
        for other in re.findall(r"netbird_group\.([A-Za-z0-9_]+)\.peers", body):
            computed.setdefault(group_name, set()).add(other)
    changed = True
    while changed:  # a computed group's members are its sources' members, transitively
        changed = False
        for group_name, others in computed.items():
            for other in others:
                new = members.get(other, set()) - members.get(group_name, set())
                if new:
                    members.setdefault(group_name, set()).update(new)
                    changed = True

    pairs = {}  # (consumer, target) -> provenance
    for pol_name, body in blocks(read("policies.tf"), "netbird_policy"):
        srcs = set()
        dsts = set()
        for what in ("sources", "destinations"):
            m = re.search(what + r"\s*=\s*\[(.*?)\]", body, re.S)
            if m:
                got = set(re.findall(r"netbird_group\.([A-Za-z0-9_]+)\.id", m.group(1)))
                (srcs if what == "sources" else dsts).update(got)
        for dst in dsts:
            if not dst.startswith("scar_"):
                continue
            target = norm(dst[len("scar_"):])
            for src in srcs:
                for member in members.get(src, set()) | (
                    {norm(src[len("scar_"):])} if src.startswith("scar_") else set()
                ):
                    if member != target:
                        pairs[(member, target)] = f"{src} -> {dst} ({pol_name}, policies.tf)"
    return pairs


# ---- discover slugs + shape-check front doors -------------------------------
app_dir = os.path.join(ROOT, "app")
slugs = set()
if os.path.isdir(app_dir):
    for d in sorted(os.listdir(app_dir)):
        if os.path.isdir(os.path.join(app_dir, d)):
            slugs.add(d)
            if not os.path.exists(os.path.join(app_dir, d, "README.md")):
                err(f"app/{d}/ has no front-door README.md (every service folder gets one)")

adrs = set()
adr_dir = os.path.join(ROOT, "docs", "adr")
if os.path.isdir(adr_dir):
    for f in os.listdir(adr_dir):
        m = re.match(r"^(\d{4})-.*\.md$", f)
        if m:
            adrs.add(m.group(1))

# ---- scan docs for declared edges -------------------------------------------
declared = []  # (src_path, key, target_slug, channel)
for path in md_files():
    text = open(os.path.join(ROOT, path), encoding="utf-8").read()
    fm = parse_frontmatter(path, text)
    if fm is None:
        continue
    is_front_door = bool(re.match(r"^app/[^/]+/README\.md$", path))
    for key in EDGE_KEYS:
        for entry in fm.get(key, []):
            m = ENTRY_RE.match(entry)
            if not m:
                err(f"{path}: bad {key} entry {entry!r} — want 'slug' or 'slug (channel)'")
                continue
            slug, channel = m.group(1), m.group(2)
            if slug not in slugs:
                err(f"{path}: {key} names '{slug}' but app/{slug}/ does not exist (dangling slug)")
                continue
            if key == "consumes" and channel is None and not is_front_door:
                err(f"{path}: bare consumes '{slug}' claims a mesh edge, but only app front "
                    f"doors are mesh-checkable — name the channel, e.g. '{slug} (files)'")
                continue
            declared.append((path, key, slug, channel))
    for entry in fm.get("adr", []):
        if not ADR_RE.match(entry) or entry not in adrs:
            err(f"{path}: adr entry {entry!r} matches no docs/adr/NNNN-*.md")

# ---- netbird cross-check, both directions -----------------------------------
mesh_pairs = parse_netbird(os.path.join(ROOT, "netbird"))
mesh_scoped = {(c, t): why for (c, t), why in mesh_pairs.items() if c in slugs and t in slugs}
declared_mesh = {
    (re.match(r"^app/([^/]+)/README\.md$", p).group(1), slug)
    for p, key, slug, ch in declared
    if key == "consumes" and ch is None and re.match(r"^app/[^/]+/README\.md$", p)
}
for (c, t), why in sorted(mesh_scoped.items()):
    if (c, t) not in declared_mesh:
        err(f"mesh grant with no declared edge: app/{c}/README.md must list "
            f"'consumes: {t}' — evidence: {why}")
for c, t in sorted(declared_mesh - set(mesh_scoped)):
    err(f"app/{c}/README.md declares bare 'consumes: {t}' but netbird/ grants no "
        f"{c} -> {t} path — annotate the channel ('{t} (files)') or add the policy")

# ---- forbidden mesh paths (a front door's `forbids:`), either way -------------
nb_text = "".join(
    open(os.path.join(ROOT, "netbird", f), encoding="utf-8").read()
    for f in sorted(os.listdir(os.path.join(ROOT, "netbird"))) if f.endswith(".tf")
) if os.path.isdir(os.path.join(ROOT, "netbird")) else ""
for path in md_files():
    m = re.match(r"^app/([^/]+)/README\.md$", path)
    if not m:
        continue
    fm = parse_frontmatter(path, open(os.path.join(ROOT, path), encoding="utf-8").read())
    if not fm or not fm.get("forbids"):
        continue
    me = m.group(1)
    for other in fm["forbids"]:
        if not re.match(r"^[a-z0-9][a-z0-9-]*$", other):
            err(f"{path}: forbids entry {other!r} — want a bare mesh identity, e.g. 'gitlab'")
            continue
        if f"scar_{other.replace('-', '_')}" not in nb_text:
            err(f"{path}: forbids '{other}' but netbird/ has no scar_{other.replace('-', '_')} "
                f"— a forbidden identity must exist to be checked (unread is not fine)")
            continue
        for a, b in ((other, me), (me, other)):
            if (a, b) in mesh_pairs:
                err(f"FORBIDDEN mesh path {a} -> {b}: {path} forbids it — evidence: {mesh_pairs[(a, b)]}")

# ---- materialize reverse blocks ---------------------------------------------
def doc_label(path):
    base = os.path.basename(path)
    return os.path.basename(os.path.dirname(path)) if base == "README.md" else base[:-3]


reverse = {}  # target front-door path -> {reverse_label: [(label, rellink, channel)]}
for src, key, slug, channel in declared:
    target = f"app/{slug}/README.md"
    rel = os.path.relpath(src, start=os.path.dirname(target)).replace("\\", "/")
    reverse.setdefault(target, {}).setdefault(REVERSE_LABEL[key], []).append(
        (doc_label(src), rel, channel)
    )


def render_block(sections):
    lines = [MARK_BEGIN, "## Estate graph", ""]
    for label in ("Consumed by", "Components", "Related"):
        if label in sections:
            refs = ", ".join(
                f"[{name}]({rel})" + (f" ({ch})" if ch else "")
                for name, rel, ch in sorted(set(sections[label]))
            )
            lines.append(f"- {label}: {refs}")
    lines.append(MARK_END)
    return "\n".join(lines)


# markers count only as WHOLE LINES — prose that mentions `<!-- graph:begin -->`
# inline (the law in docs/README.md does) is not a block (caught live, first run)
block_re = re.compile(
    r"^" + re.escape(MARK_BEGIN) + r"$.*?^" + re.escape(MARK_END) + r"$", re.S | re.M
)
stale = []
for target in sorted(set(reverse) | {
    p for p in md_files()
    if block_re.search(open(os.path.join(ROOT, p), encoding="utf-8").read())
}):
    full = os.path.join(ROOT, target)
    if not os.path.exists(full):
        continue  # dangling slug already reported
    text = open(full, encoding="utf-8").read()
    if target in reverse:
        block = render_block(reverse[target])
        if block_re.search(text):
            want = block_re.sub(lambda _: block, text)
        else:
            want = text.rstrip("\n") + "\n\n" + block + "\n"
    else:  # removals propagate: no reverse edges left -> the whole block goes
        want = re.sub(r"\n*" + block_re.pattern, "", text, flags=re.S).rstrip("\n") + "\n"
    if want != text:
        stale.append(target)
        if WRITE:
            open(full, "w", encoding="utf-8").write(want)
            print(f"regenerated: {target}")

if stale and not WRITE:
    for t in stale:
        err(f"{t}: generated graph block is stale — run tools/estate-graph.py --write")

if errors:
    print(f"FAIL: estate-graph — {len(errors)} problem(s)")
    sys.exit(1)
print("OK: estate-graph — slugs resolve, mesh edges match netbird/, blocks fresh")
