#!/usr/bin/env python3
"""needs-lint — the update-guide §CI-caveat invariant as a merge gate.

Checks the monorepo-mirror CI (root .gitlab-ci.yml + its local includes) for the
class that killed pipelines 674/871/876 at creation: **a `needs` target must be
selected by a superset of the needer's `rules:changes` paths, or the need must be
`optional: true`** — otherwise a push touching only the needer's extra paths
creates the needer without its target, which GitLab rejects at pipeline creation,
killing EVERY job in that push (zero jobs, no rebuild, no pin; REST shows no
reason, only GraphQL errorMessages does).

Static YAML + set logic, no GitLab API, no runner assumptions: YAML is read via
`yq` (the gatus-config gate's idiom) into stdlib json. Deliberately CONSERVATIVE:
constructs this model does not understand (non-local includes, rule keys beyond
if/changes/when, `compare_to`, duplicate job names, unresolvable extends) fail
the gate loudly rather than pass silently — teach the script or restructure.

Coverage between glob patterns is decided by a SOUND sufficient rule, not full
glob implication: a target pattern covers a needer pattern when they are equal,
or when the target is `<prefix>/**/*` and the needer lies under `<prefix>/`
(GitLab evaluates these with Ruby fnmatch FNM_PATHNAME, where `**` spans
directory levels, so `app/x/**/*` matches everything under app/x/). Anything the
rule cannot prove counts as uncovered — false reds are possible, false greens are
not.

Usage: needs-lint.py [--root DIR]   (DIR holds .gitlab-ci.yml; default .)
Exit 0 = invariant holds; exit 1 = violations (listed); exit 2 = unmodeled/parse.
"""

import argparse
import json
import os
import subprocess
import sys

# GitLab reserved top-level keywords — everything else at top level is a job
# (dot-prefixed = template). `pages` is deliberately NOT here: it is a job name.
RESERVED = {
    "include", "stages", "workflow", "default", "variables", "image",
    "services", "before_script", "after_script", "cache", "types",
}

MODELED_RULE_KEYS = {"if", "changes", "when"}


def die(msg: str) -> None:
    print(f"needs-lint: UNMODELED/ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def yaml_to_obj(path: str):
    res = subprocess.run(
        ["yq", "eval", "-o=json", ".", path], capture_output=True, text=True
    )
    if res.returncode != 0:
        die(f"{path}: yq parse failed: {res.stderr.strip()}")
    try:
        return json.loads(res.stdout or "null")
    except json.JSONDecodeError as e:
        die(f"{path}: not a single YAML document ({e})")


def include_condition(root_rel: str, inc: dict):
    """The single `if:` an include's rules reduce to; None = included always.

    Include guards arrived 2026-08-13 ([[gitlab-pod-lane]]): the service includes are gated
    to PUSH pipelines because `rules:changes` evaluates TRUE off the push path, so an
    ungated trigger/web pipeline selects every service job at once (update-guide §CI
    caveat — 33 jobs, measured). Only the single-rule, if-only guard is modeled; anything
    richer dies rather than being silently ignored, because refusing to guess is this
    file's whole value.
    """
    raw = inc.get("rules")
    if raw is None:
        return None
    if (not isinstance(raw, list) or len(raw) != 1
            or not isinstance(raw[0], dict) or set(raw[0]) != {"if"}):
        die(f"{root_rel}: include {inc.get('local')!r} — only a single-rule, if-only "
            f"include guard is modeled, got {raw!r}")
    return normalize_if(raw[0]["if"])


def load_docs(root_dir: str):
    """Root .gitlab-ci.yml + its `include: local:` files, as (relpath, dict), plus each
    file's include-time condition as {relpath: if-string or None}."""
    root_rel = ".gitlab-ci.yml"
    root_path = os.path.join(root_dir, root_rel)
    if not os.path.isfile(root_path):
        die(f"{root_path} not found")
    root = yaml_to_obj(root_path) or {}
    docs = [(root_rel, root)]
    file_cond = {root_rel: None}
    for inc in root.get("include") or []:
        if not (isinstance(inc, dict) and "local" in inc and set(inc) <= {"local", "rules"}):
            die(f"{root_rel}: include entry {inc!r} — only 'local' (optionally with a "
                f"single if-only 'rules' guard) is modeled")
        rel = inc["local"].lstrip("/")
        path = os.path.join(root_dir, rel)
        if not os.path.isfile(path):
            die(f"{root_rel}: include {rel} does not exist — pipeline-fatal by itself")
        doc = yaml_to_obj(path) or {}
        if "include" in doc:
            die(f"{rel}: nested include is not modeled")
        docs.append((rel, doc))
        file_cond[rel] = include_condition(root_rel, inc)
    return docs, file_cond


def collect(docs):
    jobs, templates, origin = {}, {}, {}
    for fname, doc in docs:
        for key, val in doc.items():
            if key in RESERVED:
                continue
            if not isinstance(val, dict):
                die(f"{fname}: top-level {key} is not a mapping")
            if key in origin:
                die(f"job/template {key} defined in both {origin[key]} and {fname} — "
                    f"GitLab would merge them; not modeled")
            origin[key] = fname
            (templates if key.startswith(".") else jobs)[key] = val
    return jobs, templates, origin


def make_effective(jobs, templates):
    """Effective per-key lookup through extends chains (job's own key wins; with
    an extends list, later members take precedence — GitLab's merge order)."""

    def effective(name, jdef, key, seen=None):
        seen = seen or set()
        if name in seen:
            die(f"extends cycle through {name}")
        if key in jdef:
            return jdef[key]
        ext = jdef.get("extends")
        if ext is None:
            return None
        for parent in reversed([ext] if isinstance(ext, str) else list(ext)):
            pdef = templates.get(parent) or jobs.get(parent)
            if pdef is None:
                die(f"{name}: extends {parent!r} not found")
            val = effective(parent, pdef, key, seen | {name})
            if val is not None:
                return val
        return None

    return effective


def normalize_if(cond):
    return " ".join(cond.split()) if isinstance(cond, str) else None


def parse_needs(name, raw, fname):
    out = []
    for entry in raw:
        if isinstance(entry, str):
            out.append((entry, False))
        elif isinstance(entry, dict):
            extra = set(entry) - {"job", "optional", "artifacts"}
            if extra:
                die(f"{fname}:{name}: unmodeled needs keys {sorted(extra)}")
            out.append((entry["job"], bool(entry.get("optional", False))))
        else:
            die(f"{fname}:{name}: unmodeled needs entry {entry!r}")
    return out


def parse_rules(name, raw, fname):
    """rules -> list of creation 'worlds' {if, changes}; None = always created.
    A `when: never` rule creates nothing and is dropped; other `when` values do
    not change creation-time selection (a manual job is still in the pipeline)."""
    if raw is None:
        return None
    worlds = []
    for rule in raw:
        if not isinstance(rule, dict):
            die(f"{fname}:{name}: unmodeled rules entry {rule!r}")
        extra = set(rule) - MODELED_RULE_KEYS
        if extra:
            die(f"{fname}:{name}: unmodeled rule keys {sorted(extra)}")
        if rule.get("when") == "never":
            continue
        changes = rule.get("changes")
        if isinstance(changes, dict):
            extra = set(changes) - {"paths"}
            if extra:
                die(f"{fname}:{name}: unmodeled changes keys {sorted(extra)}")
            changes = changes.get("paths")
        worlds.append({"if": normalize_if(rule.get("if")), "changes": changes})
    return worlds


ALWAYS = [{"if": None, "changes": None}]


def pattern_covers(pt: str, pj: str) -> bool:
    if pt == pj:
        return True
    if pt in ("**/*", "**"):
        return True
    if pt.endswith("/**/*"):
        prefix = pt[: -len("/**/*")]
        return pj == prefix or pj.startswith(prefix + "/")
    return False


def uncovered_paths(t_changes, j_changes):
    """Needer paths not provably selected by the target's paths. None = any-change."""
    if t_changes is None:
        return []
    if j_changes is None:
        return ["<any change>"]
    return [pj for pj in j_changes
            if not any(pattern_covers(pt, pj) for pt in t_changes)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".",
                    help="directory holding the .gitlab-ci.yml to check")
    args = ap.parse_args()

    docs, file_cond = load_docs(args.root)
    jobs, templates, origin = collect(docs)
    effective = make_effective(jobs, templates)

    violations = []
    edges = 0
    for name, jdef in jobs.items():
        raw_needs = effective(name, jdef, "needs")
        if not raw_needs:
            continue
        j_worlds = parse_rules(name, effective(name, jdef, "rules"), origin[name])
        if j_worlds is None:
            j_worlds = ALWAYS
        for target, optional in parse_needs(name, raw_needs, origin[name]):
            if optional:
                continue
            edges += 1
            tdef = jobs.get(target)
            if tdef is None:
                violations.append(
                    f"{origin[name]}: {name} hard-needs {target!r}, which is not a job "
                    f"— an unknown needs target kills the pipeline at creation")
                continue
            # The include guards add a second way to be un-selectable: a target whose FILE
            # is not included in every pipeline that includes the needer's file. GitLab
            # refuses the whole pipeline at creation then — the same class as an unknown
            # target, one level up.
            t_cond, j_cond = file_cond[origin[target]], file_cond[origin[name]]
            if t_cond is not None and t_cond != j_cond:
                violations.append(
                    f"{origin[name]}: {name} hard-needs {target}, but {origin[target]} is "
                    f"included only when {t_cond!r} while {origin[name]} is included when "
                    f"{j_cond!r} — a pipeline that has the needer and not the target is "
                    f"refused at creation. Match the include guards, or needs:optional")
                continue
            t_worlds = parse_rules(target, effective(target, tdef, "rules"), origin[target])
            if t_worlds is None:
                t_worlds = ALWAYS
            for jw in j_worlds:
                candidates = [tw for tw in t_worlds
                              if tw["if"] is None or tw["if"] == jw["if"]]
                gaps = (min((uncovered_paths(tw["changes"], jw["changes"])
                             for tw in candidates), key=len)
                        if candidates else ["<no rule with a matching if:>"])
                if gaps:
                    violations.append(
                        f"{origin[name]}: {name} hard-needs {target} but can be created "
                        f"without it — not covered: {gaps} (needer rule if={jw['if']!r} "
                        f"changes={jw['changes']}). Make {target}'s rules:changes a "
                        f"superset, or mark the need optional "
                        f"(update-guide §CI caveat; pipelines 674/871/876)")

    if violations:
        for v in violations:
            print(f"needs-lint: VIOLATION: {v}")
        return 1
    print(f"needs-lint: OK — {len(jobs)} jobs, {edges} hard needs-edges, "
          f"all superset-gated or optional")
    return 0


if __name__ == "__main__":
    sys.exit(main())
