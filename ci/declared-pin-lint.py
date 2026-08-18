#!/usr/bin/env python3
"""declared-pin lint ([[update-one-press]]; ADR-0075) — no raw image digest without a home.

The red this exists to prevent is Renovate's: SILENCE THAT MEANS "NEVER LOOKED". The
one-press resolve pass refreshes only what is declared (pullImage argument sets in nix
— never compose lines), so a raw `tag@sha256:` reference anywhere else is an update
surface no machinery covers. This lint makes that state loud:

  * a `@sha256:<64 hex>` occurrence is a VIOLATION unless its file is listed in
    ci/declared-pins-waiver.txt (today's unmigrated residue — the list only shrinks:
    each [[service-shape-migrate-rest]] landing deletes its lines);
  * a waived file with NO digest left in it is a VIOLATION too (stale waiver) — the
    migration MR that removes the pins removes the waiver line, so the list stays honest;
  * `pullImage` argument sets never trip it: they carry imageName/imageDigest as
    separate attrs, not the `@sha256:` reference form (measured, ADR-0075).

Plus the one live unenforced lockstep, checked directly (missed once before —
2026-08-02, server v1.3.29 / CLI v1.3.28): app/kestra/compose.yaml's server image must
equal hosts/msa2/services.nix's `kestraImage` (CLI). Unparsable = violation, fail
closed (the upgrade-ticket discipline: unknown parks).

The forge gate runs this on the repo (must be green) AND on ci/declared-pin-fixture
(must be RED — teeth proven every run, the needs-lint idiom).
"""

import argparse
import os
import re
import sys

DIGEST = re.compile(r"@sha256:[0-9a-f]{64}")
WAIVER = "ci/declared-pins-waiver.txt"
SELF_SKIP = {WAIVER, "ci/declared-pin-lint.py"}
FIXTURE_DIR = "ci/declared-pin-fixture"


def find_pins(root: str) -> dict[str, list[int]]:
    """path (relative to root) -> line numbers carrying a full digest reference."""
    hits: dict[str, list[int]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            if rel in SELF_SKIP or rel.startswith(FIXTURE_DIR + os.sep):
                continue
            try:
                with open(full, errors="ignore") as fh:
                    for n, line in enumerate(fh, 1):
                        if DIGEST.search(line):
                            hits.setdefault(rel, []).append(n)
            except OSError:
                continue
    return hits


def load_waivers(root: str) -> list[str]:
    try:
        with open(os.path.join(root, WAIVER)) as fh:
            return [ln.strip() for ln in fh
                    if ln.strip() and not ln.strip().startswith("#")]
    except OSError:
        return []


def kestra_lockstep(root: str) -> list[str]:
    """The server<->CLI pair, compared as full literal strings. Only runs where both
    files exist (the fixture root has neither)."""
    compose = os.path.join(root, "app/kestra/compose.yaml")
    services = os.path.join(root, "hosts/msa2/services.nix")
    if not (os.path.exists(compose) and os.path.exists(services)):
        return []
    try:
        server = re.search(r'image:\s*["\']?(kestra/kestra:[^\s"\']+)',
                           open(compose).read())
        cli = re.search(r'kestraImage\s*=\s*"([^"]+)"', open(services).read())
    except OSError as e:
        return ["kestra lockstep: unreadable input (%s) — fail closed" % e]
    if not server or not cli:
        return ["kestra lockstep: pin not found where expected "
                "(app/kestra/compose.yaml image / services.nix kestraImage) — "
                "fail closed; re-point this check in the MR that moved it"]
    if server.group(1) != cli.group(1):
        return ["kestra server<->CLI lockstep BROKEN: compose has %s, "
                "services.nix kestraImage has %s — bump both in one MR "
                "(missed once before: v1.3.29/v1.3.28, 2026-08-02)"
                % (server.group(1), cli.group(1))]
    return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    args = ap.parse_args()

    pins = find_pins(args.root)
    waived = load_waivers(args.root)
    violations: list[str] = []

    for rel in sorted(pins):
        if rel not in waived:
            violations.append(
                "%s:%d: unwaived @sha256: reference — declare it as a pullImage "
                "argument set (ADR-0075) or waive it with a reason in %s"
                % (rel, pins[rel][0], WAIVER))
    for rel in waived:
        if rel not in pins:
            violations.append(
                "%s: STALE WAIVER for %s — the file carries no digest any more "
                "(migrated or deleted); remove its line so the list stays honest"
                % (WAIVER, rel))
    violations += kestra_lockstep(args.root)

    if violations:
        print("declared-pin lint: %d violation(s)" % len(violations))
        for v in violations:
            print("  - " + v)
        return 1
    print("declared-pin lint: OK — %d file(s) with digests, all waived; "
          "kestra lockstep intact; the waiver list only shrinks from here"
          % len(pins))
    return 0


if __name__ == "__main__":
    sys.exit(main())
