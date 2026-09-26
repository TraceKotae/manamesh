#!/usr/bin/env python3
"""sops recipient lint ([[sops-recipient-guard]]; ADR-0009) — WHO can decrypt, asserted.

`sops-guard` used to ask one question: is the file at this path scrambled? Ciphertext with
the WRONG recipients answers yes. On 2026-08-10 ([[nixci-github-runner-retire]]) sweeping two
dead entries out of nixci's `secrets/nixci.yaml` from manamesh's devShell re-encrypted it
against THIS repo's creation_rules — sops resolves `.sops.yaml` from the working directory,
not from the file — dropping `host_nixci` and adding two manamesh host keys. Correct
ciphertext, wrong recipients: green through every gate, and nixci — the box that runs the
estate's gate — could not have decrypted its own netbird setup key at activation. `nix flake
check` cannot see it either; recipients are runtime data.

This asserts the other half: for every file `.sops.yaml` governs, the recipient set in the
file equals the set its matching `creation_rule` declares, exactly. It needs no key and no
YubiKey — a recipient is a PUBLIC key, carried in the file's own `sops:` metadata, so this
reads it in CI the same way a host reads it at boot.

The rule-matching model, MEASURED 2026-09-26 against sops 3.13.3 rather than assumed (four
invocations against one anchored rule set, from three working directories, with relative and
absolute paths — all four picked the same rule):

  * `path_regex` matches the file's path RELATIVE TO THE DIRECTORY HOLDING `.sops.yaml`,
    whatever the cwd is, and whether the path given is relative or absolute;
  * the FIRST matching rule wins, in file order — which is why `.sops.yaml` warns three
    times that a specific rule must stay above the catch-all;
  * a rule with no `path_regex` matches every path;
  * when no rule matches, sops REFUSES to encrypt ("no matching creation rules found").

So `--root DIR` is the whole model: the directory holding `.sops.yaml`, every path relative
to it. That makes `ci/sops-recipient-fixture/` — its own `.sops.yaml`, its own throwaway
keys, no private half anywhere — an exact miniature of the repo, and it is what the gate
proves the teeth on. Other lints' fixture trees are seeded input, never customers, so
`ci/*-fixture/` is skipped when the root is the repo (the declared-pin-lint precedent); that
skip is load-bearing here, because this repo's catch-all rule is unanchored and would
otherwise claim the fixture's own files.

Three verdicts, and never a silent pass:

  * a file a creation_rule matches that is NOT sops ciphertext — the old check, now
    enumerated by POLICY instead of by a hand-written glob list. The globs
    (`secrets/*.yaml`, `app/*/secrets.yaml`, …) missed all seven
    `app/*/secrets-container.yaml` files — the container-decrypted half of ADR-0080 — from
    the day the first one landed;
  * sops ciphertext NO creation_rule governs: nothing re-keys it and no policy states who
    may open it;
  * a recipient set that differs from its rule's, named key by key in both directions.

It REFUSES rather than passing on anything it cannot model: a missing, unreadable or
ruleless `.sops.yaml`, an unusable `path_regex`, a rule with several key groups or a Shamir
threshold, a non-age key source in a rule or in a file (the estate is age-only, ADR-0009), a
rule field it does not know — an unknown field may name recipients — and an enumeration that
came back EMPTY, because zero sops-managed files is "could not look", not "fine".

`--self-test` fires every verdict against a seeded temp root before the repo is read, on
hand-written metadata; the committed fixture then proves the same rules against REAL sops
output. Run it by hand after any sops edit (docs/runbook-sops.md):

    nix shell --inputs-from . nixpkgs#python3 nixpkgs#yq-go --command python3 tools/sops-recipients.py
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

CONFIG = ".sops.yaml"
# Seeded roots belong to the lints that own them (the declared-pin-lint precedent).
FIXTURE_RE = re.compile(r"^ci/[^/]*-fixture/")
SKIP_DIRS = {".git", "result", ".direnv"}
# sops writes its metadata at the END of the document, so the marker is not in the head. A
# rule-matched file is policy's own set and tiny by construction, so it is read in full; for
# a file no rule matches, 1 MiB is the honest bound on how far we look for one.
SCAN_BYTES = 1 << 20
SOPS_MARKER = re.compile(rb"^sops:", re.M)
ENC_MARKER = b"ENC[AES256_GCM"

AGE = "age"
# Key sources sops understands but this estate does not use; named so one is refused BY NAME
# rather than ignored.
OTHER_KEY_SOURCES = ("pgp", "kms", "gcp_kms", "azure_kv", "azure_keyvault", "hc_vault",
                     "hc_vault_transit_uri")
# Creation-rule fields that name no recipients. Anything outside this set (and `age`) is a
# refusal: a field this check does not know may add a recipient.
RULE_NON_KEY_FIELDS = {
    "path_regex", "key_groups", "shamir_threshold",
    "encrypted_regex", "unencrypted_regex", "encrypted_suffix", "unencrypted_suffix",
    "encrypted_comment_regex", "unencrypted_comment_regex", "mac_only_encrypted",
}
NEVER = re.compile(r"(?!)")  # an unusable path_regex matches nothing, and is reported


def yq(path, expr="."):
    """(value, error) — YAML through yq into stdlib json (the gatus-config/needs-lint idiom)."""
    try:
        res = subprocess.run(["yq", "eval", "-o=json", expr, path],
                             capture_output=True, text=True)
    except FileNotFoundError:
        print("ERROR: yq is not on PATH — this check cannot read YAML without it", file=sys.stderr)
        sys.exit(2)
    if res.returncode != 0:
        return None, (res.stderr.strip().replace("\n", " ") or "yq failed without a message")
    try:
        return json.loads(res.stdout or "null"), None
    except json.JSONDecodeError as exc:
        return None, "yq output is not json: %s" % exc


def as_set(value):
    """A recipient list, list-form or sops' comma-separated shorthand."""
    items = value if isinstance(value, list) else str(value).split(",")
    return {str(item).strip() for item in items if str(item).strip()}


def rule_recipients(rule):
    """(recipients, refusal) — the exact age set a creation_rule declares."""
    if not isinstance(rule, dict):
        return None, "a creation_rule that is not a mapping"
    unknown = sorted(set(rule) - RULE_NON_KEY_FIELDS - {AGE})
    if unknown:
        return None, "rule field(s) this check does not model: %s" % ", ".join(unknown)
    if rule.get("shamir_threshold"):
        return None, "a Shamir threshold (decryption then needs several key groups)"
    groups = rule.get("key_groups")
    if groups is None:
        if AGE not in rule:
            return None, "a rule naming no age recipients"
        return as_set(rule[AGE]), None
    if not isinstance(groups, list) or len(groups) != 1:
        count = len(groups) if isinstance(groups, list) else "non-list"
        return None, "%s key groups (this check models exactly one)" % count
    group = groups[0]
    if not isinstance(group, dict):
        return None, "a key group that is not a mapping"
    carried = [k for k in OTHER_KEY_SOURCES if group.get(k)]
    if carried:
        return None, "non-age key source(s) in the rule: %s" % ", ".join(carried)
    extra = sorted(set(group) - {AGE} - set(OTHER_KEY_SOURCES))
    if extra:
        return None, "key-group field(s) this check does not model: %s" % ", ".join(extra)
    if AGE not in group:
        return None, "a key group naming no age recipients"
    return as_set(group[AGE]), None


def file_recipients(meta):
    """(recipients, refusal) — the age set a sops file's own metadata lists."""
    if not isinstance(meta, dict):
        return None, "no sops: metadata block"
    carried = [k for k in OTHER_KEY_SOURCES if meta.get(k)]
    if carried:
        return None, "non-age key material in the file: %s" % ", ".join(carried)
    if meta.get("shamir_threshold"):
        return None, "a Shamir threshold in the file"
    entries = meta.get(AGE)
    if not isinstance(entries, list) or not entries:
        return None, "no age recipients in the file"
    out = set()
    for entry in entries:
        recipient = entry.get("recipient") if isinstance(entry, dict) else None
        if not recipient:
            return None, "an age entry carrying no recipient"
        out.add(str(recipient).strip())
    return out, None


def is_ciphertext(path, whole):
    """True / False / None (unreadable)."""
    try:
        with open(path, "rb") as fh:
            blob = fh.read() if whole else fh.read(SCAN_BYTES)
    except OSError:
        return None
    return bool(SOPS_MARKER.search(blob)) and ENC_MARKER in blob


def walk(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        # Symlinks are followed on open, deliberately: skipping them would let a link at a
        # governed path pass in silence, which is the one thing this check must never do.
        # A dangling one cannot be read, and that is a verdict of its own.
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            if rel == CONFIG or FIXTURE_RE.match(rel):
                continue
            yield rel, full


def lint(root):
    """(violations, stats) — every file the root's .sops.yaml governs, checked."""
    violations = []
    stats = {"rules": 0, "governed": 0, "ciphertext": 0}
    config = os.path.join(root, CONFIG)
    if not os.path.isfile(config):
        return ["%s: no sops config — nothing declares who may decrypt what" % config], stats
    # explode() resolves the anchor set the rules are written with.
    cfg, err = yq(config, "explode(.)")
    if err:
        return ["%s: cannot be read: %s" % (config, err)], stats
    rules = (cfg or {}).get("creation_rules")
    if not isinstance(rules, list) or not rules:
        return ["%s: no creation_rules — no file here has a declared recipient set" % config], stats
    stats["rules"] = len(rules)

    matchers = []
    for number, rule in enumerate(rules, 1):
        pattern = rule.get("path_regex") if isinstance(rule, dict) else None
        if pattern is None:
            matchers.append((number, "(every path)", re.compile("")))
            continue
        try:
            matchers.append((number, str(pattern), re.compile(str(pattern))))
        except re.error as exc:
            violations.append("%s: creation_rule %d cannot be modelled — an unusable "
                              "path_regex (%s): %s" % (CONFIG, number, pattern, exc))
            matchers.append((number, str(pattern), NEVER))

    for rel, full in walk(root):
        hit = next(((n, p) for n, p, rx in matchers if rx.search(rel)), None)
        ciphertext = is_ciphertext(full, whole=hit is not None)
        if ciphertext:
            stats["ciphertext"] += 1
        if hit is None:
            if ciphertext:
                violations.append("%s: sops ciphertext no creation_rule governs — nothing "
                                  "re-keys it and no policy states who may open it" % rel)
            continue
        number, pattern = hit
        stats["governed"] += 1
        if ciphertext is None:
            violations.append("%s: matches creation_rule %d (%s) but cannot be read"
                              % (rel, number, pattern))
            continue
        if not ciphertext:
            violations.append("%s: matches creation_rule %d (%s) but is not sops ciphertext"
                              % (rel, number, pattern))
            continue
        want, refusal = rule_recipients(rules[number - 1])
        if refusal:
            violations.append("%s: creation_rule %d (%s) cannot be modelled — %s"
                              % (rel, number, pattern, refusal))
            continue
        meta, err = yq(full, ".sops")
        if err:
            violations.append("%s: its sops metadata cannot be read: %s" % (rel, err))
            continue
        have, refusal = file_recipients(meta)
        if refusal:
            violations.append("%s: its sops metadata cannot be modelled — %s" % (rel, refusal))
            continue
        if have != want:
            violations.append(
                "%s: recipients differ from creation_rule %d (%s) — missing: %s; extra: %s"
                % (rel, number, pattern,
                   ", ".join(sorted(want - have)) or "none",
                   ", ".join(sorted(have - want)) or "none"))

    if stats["governed"] == 0:
        violations.append("%s: no file matches any of the %d creation_rule(s) — the check "
                          "found nothing to check" % (root, stats["rules"]))
    return violations, stats


def self_test():
    """Every verdict against a seeded root — teeth proven before the repo is read."""
    root = tempfile.mkdtemp(prefix="sops-recipients-")
    fails = []
    a, b, c = ("age1" + letter * 55 for letter in "abc")

    def expect(label, got, want):
        if got != want:
            fails.append("%s\n      got:  %r\n      want: %r" % (label, got, want))

    def seed(rel, text):
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            fh.write(text)

    def ciphertext(*recipients, **kw):
        lines = ["k: ENC[AES256_GCM,data:Zm9v,iv:YmFy,tag:YmF6,type:str]", "sops:"]
        if kw.get("pgp"):
            lines += ["    pgp:", "        - fp: DEADBEEF", "          enc: |", "            x"]
        lines.append("    age:")
        for recipient in recipients:
            lines += ["        - recipient: %s" % recipient, "          enc: |",
                      "            -----BEGIN AGE ENCRYPTED FILE-----", "            x",
                      "            -----END AGE ENCRYPTED FILE-----"]
        lines += ["    version: 3.13.3", ""]
        return "\n".join(lines)

    # First match wins, so the specific rules sit above the catch-all — the ordering
    # .sops.yaml warns about three times.
    seed(CONFIG, "\n".join([
        "keys:",
        "  - &a %s" % a, "  - &b %s" % b, "  - &c %s" % c,
        "creation_rules:",
        "  - path_regex: ^secrets/ordered\\.yaml$",
        "    key_groups:", "      - age: [*a]",
        "  - path_regex: ^secrets/drift\\.yaml$",
        "    key_groups:", "      - age: [*a, *b]",
        "  - path_regex: ^secrets/plain\\.yaml$",
        "    key_groups:", "      - age: [*a]",
        "  - path_regex: ^secrets/shamir\\.yaml$",
        "    key_groups:", "      - age: [*a]", "      - age: [*b]",
        "  - path_regex: ^secrets/pgpfile\\.yaml$",
        "    key_groups:", "      - age: [*a]",
        "  - path_regex: ^secrets/unknown\\.yaml$",
        "    hc_vault_transit_uri: https://vault.example/x",
        "    key_groups:", "      - age: [*a]",
        "  - path_regex: ^secrets/short\\.yaml$",
        "    age: \"%s,%s\"" % (a, b),
        "  - path_regex: ^secrets/.*\\.yaml$",
        "    key_groups:", "      - age: [*a, *b]", ""]))
    seed("secrets/ordered.yaml", ciphertext(a, b))   # the catch-all's set, not rule 1's
    seed("secrets/drift.yaml", ciphertext(a, c))     # b missing, c extra
    seed("secrets/plain.yaml", "password: hunter2\n")
    seed("secrets/shamir.yaml", ciphertext(a))
    seed("secrets/pgpfile.yaml", ciphertext(a, pgp=True))
    seed("secrets/unknown.yaml", ciphertext(a))
    seed("secrets/short.yaml", ciphertext(a, b))     # the shorthand rule, satisfied
    seed("secrets/clean.yaml", ciphertext(a, b))     # the catch-all, satisfied
    seed("stray/loose.yaml", ciphertext(a))          # ciphertext no rule matches
    seed("docs/note.md", "prose, not a secret\n")
    # A governed path may be a symlink: one resolving to the right ciphertext is silent, a
    # dangling one is read as unreadable — never skipped.
    os.symlink("clean.yaml", os.path.join(root, "secrets", "link-ok.yaml"))
    os.symlink("gone.yaml", os.path.join(root, "secrets", "link-broken.yaml"))

    violations, stats = lint(root)
    want = [
        "secrets/ordered.yaml: recipients differ from creation_rule 1 "
        "(^secrets/ordered\\.yaml$) — missing: none; extra: %s" % b,
        "secrets/drift.yaml: recipients differ from creation_rule 2 (^secrets/drift\\.yaml$) "
        "— missing: %s; extra: %s" % (b, c),
        "secrets/plain.yaml: matches creation_rule 3 (^secrets/plain\\.yaml$) but is not "
        "sops ciphertext",
        "secrets/shamir.yaml: creation_rule 4 (^secrets/shamir\\.yaml$) cannot be modelled "
        "— 2 key groups (this check models exactly one)",
        "secrets/pgpfile.yaml: its sops metadata cannot be modelled — non-age key material "
        "in the file: pgp",
        "secrets/unknown.yaml: creation_rule 6 (^secrets/unknown\\.yaml$) cannot be modelled "
        "— rule field(s) this check does not model: hc_vault_transit_uri",
        "stray/loose.yaml: sops ciphertext no creation_rule governs — nothing re-keys it and "
        "no policy states who may open it",
        "secrets/link-broken.yaml: matches creation_rule 8 (^secrets/.*\\.yaml$) but cannot "
        "be read",
    ]
    expect("every verdict fires once on the seeded root", sorted(violations), sorted(want))
    expect("a satisfied rule, its shorthand form, a good symlink and prose are silent",
           (stats["governed"], stats["ciphertext"]), (10, 9))

    # The one that must not be quiet: an enumeration that found nothing.
    seed("secrets/clean.yaml", ciphertext(a, b))
    for rel in ("ordered", "drift", "plain", "shamir", "pgpfile", "unknown", "short", "clean",
                "link-ok", "link-broken"):
        os.remove(os.path.join(root, "secrets", "%s.yaml" % rel))
    empty, _ = lint(root)
    expect("an empty enumeration is a violation, not a pass",
           any("found nothing to check" in v for v in empty), True)

    # A root whose config is unreadable, and one with no config at all.
    seed(CONFIG, "creation_rules:\n  - [unclosed\n")
    broken, _ = lint(root)
    expect("an unparsable .sops.yaml refuses", len(broken) == 1 and "cannot be read" in broken[0], True)
    os.remove(os.path.join(root, CONFIG))
    missing, _ = lint(root)
    expect("a root with no .sops.yaml refuses",
           any("no sops config" in v for v in missing), True)

    # A clean root is green — including the fixture-skip, which this repo's unanchored
    # catch-all depends on.
    os.remove(os.path.join(root, "stray", "loose.yaml"))
    seed(CONFIG, "creation_rules:\n  - path_regex: ^secrets/.*\\.yaml$\n"
                 "    key_groups:\n      - age: [%s]\n" % a)
    seed("secrets/only.yaml", ciphertext(a))
    seed("ci/other-fixture/secrets/seeded.yaml", ciphertext(c))
    clean, clean_stats = lint(root)
    expect("a clean root is green and another lint's fixture is skipped",
           (clean, clean_stats["governed"]), ([], 1))

    shutil.rmtree(root, ignore_errors=True)
    if fails:
        print("sops recipient lint self-test: FAILED %d" % len(fails))
        for fail in fails:
            print("  - " + fail)
        return 1
    print("sops recipient lint self-test: OK — every verdict fired once on the seeded root")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="the directory holding .sops.yaml")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    violations, stats = lint(args.root)
    if violations:
        print("sops recipient lint: %d violation(s)" % len(violations))
        for violation in violations:
            print("  - " + violation)
        return 1
    print("sops recipient lint: OK — %d sops-managed file(s) carry exactly the recipients "
          "their creation_rule declares (%d rules), and no ciphertext outside the policy"
          % (stats["governed"], stats["rules"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
