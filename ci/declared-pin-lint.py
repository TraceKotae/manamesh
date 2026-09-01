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

Plus the one live pin COPY, checked directly: the kestra engine's single source is
app/kestra/image.nix ([[service-shape-migrate-kestra]] — compose interpolates it and
the flows-sync CLI derives from the same import, so those cannot skew), but
ci/forge-gate.yml's kestra-validate job must carry a literal registry ref (the runner
pulls `image:` before any repo code runs — it cannot read the store). This check holds
that copy to the recipe: gate ref == kestra/kestra:<version>@<imageDigest>, version =
finalImageTag minus its -<digest12> suffix. Unparsable = violation, fail closed (the
upgrade-ticket discipline: unknown parks). Predecessor pairing, retired 2026-09-01:
compose ↔ services.nix literals (missed once by hand before it was checked —
2026-08-02, server v1.3.29 / CLI v1.3.28).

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
    """The recipe<->gate-job pair: the source (app/kestra/image.nix) against its one
    deliberate copy (ci/forge-gate.yml's kestra-validate image). Only runs where both
    files exist (the fixture root has neither)."""
    recipe = os.path.join(root, "app/kestra/image.nix")
    gate = os.path.join(root, "ci/forge-gate.yml")
    if not (os.path.exists(recipe) and os.path.exists(gate)):
        return []
    try:
        body = open(recipe).read()
        digest = re.search(r'imageDigest\s*=\s*"(sha256:[0-9a-f]{64})"', body)
        tag = re.search(r'finalImageTag\s*=\s*"([^"]+)-[0-9a-f]{12}"', body)
        job = re.search(r'name:\s*["\']?(kestra/kestra:[^\s"\']+)', open(gate).read())
    except OSError as e:
        return ["kestra lockstep: unreadable input (%s) — fail closed" % e]
    if not digest or not tag or not job:
        return ["kestra lockstep: pin not found where expected "
                "(app/kestra/image.nix imageDigest/finalImageTag / forge-gate.yml "
                "kestra-validate image) — fail closed; re-point this check in the "
                "MR that moved it"]
    want = "kestra/kestra:%s@%s" % (tag.group(1), digest.group(1))
    if job.group(1) != want:
        return ["kestra recipe<->gate-job lockstep BROKEN: app/kestra/image.nix "
                "says %s, the kestra-validate job image is %s — bump both files "
                "in one MR (the recipe is the source; the job carries the one "
                "registry copy the runner can pull)" % (want, job.group(1))]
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
