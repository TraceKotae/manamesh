#!/usr/bin/env python3
"""flake.lock's press-only MR bot (ADR-0071 amendment 2026-08-15, [[flake-lock-press-job]]).

Renovate's `lockFileMaintenance` retired in favour of this. Renovate could propose the
lockfile on a SCHEDULE but never on a PRESS: renovate.json cannot see
`CI_PIPELINE_SOURCE`, so every in-flow pump reopened the MR the moment the last one
merged, and the Friday window existed only to hide that treadmill. (The window is an
instantaneous check — an update happens iff a run lands inside it, with no missed-window
tracking — so it never had the "first session on/after a Friday" property the docs
claimed.)

A CI job CAN see the source — but the source alone is not enough, because train-start's
press and update-train §2b's in-flow pump make the SAME trigger call with the same token
on the same ref. So the press is marked where the difference actually exists: train-start
sends `variables[PRESS]=1`, the pump does not, and this job is admitted by `web` (the
forge UI) or `trigger && $PRESS == "1"` (the hub / train-start). Reopen cadence therefore
equals press cadence, structurally: the pump cannot fire this job, so merging the lockfile
MR mid-session cannot spawn a successor behind it.

At a press it:

  1. runs `nix flake update` in the checkout (ref `main`),
  2. exits 0 having opened nothing if flake.lock did not move,
  3. otherwise force-pushes ONE branch `flake-lock/nixpkgs` and opens-or-refreshes ONE
     MR labelled `update/t1` — the TRAIN's since 2026-08-16.

The MR body carries `nix flake update`'s own per-input old→new summary, which the
lockFileMaintenance MR never did. That mattered when a human read it before merging and
it still matters now that one mostly reads it afterwards: the receipt names an all-host
rebuild, and "which inputs moved" is the first question a red raises.

⚠ THE LABEL IS MACHINERY TOO ([[nixpkgs-lane]], ADR-0065 amendment 2026-08-16). It was
`update/t2` until the class was promoted, and the promotion moved the LABEL rather than
carving a hole in the veto — `update/t2` is an ABSOLUTE veto in the train (both
`eligible()` and `train_class()`), and all four classes promoted before this one left t2
the same way. Two consequences worth stating where the label is set:

  * `update/t1` is what makes the MR train-class, and train-class is what takes it OUT of
    the train's residue sweep — which was its only rebaser. The train rebases
    `flake-lock/` itself now (the pin lane in §4); Renovate cannot, because it does not
    manage this branch. Drop the label and the MR does not merely stay human — it stops
    being rebased by anything that knows how.
  * The train ranks it LAST regardless of tier (`4-lock`, behind t1-manual), because this
    job runs at the top of the press and a created_at tiebreak inside t1 would otherwise
    land the estate's broadest change first.

⚠ THE BRANCH PREFIX IS MACHINERY, NOT TASTE. `flake-lock/` is declared in `BOT_BRANCHES`
in all three kestra flows (train-start, update-train, updates-briefing) by the same change
that added this file. Without it the MR is invisible to the morning briefing and is never
rebased by the train's residue sweep — it would silently rot between presses. A `pin/`
name was rejected on measurement: ~12 pin-specific paths in update-train (the stranded-pin
collector §0c, §1's pin_shape, the debt watchdog) key on that prefix, and BOTH bucket
tests read `pin/` BEFORE they read `update/t2` — so a `pin/flake-lock` MR would be
announced every morning as the train's while it waited for a human forever.

⚠ And because it is a declared prefix, `flake-lock/` is now a RESERVED NAMESPACE: a human
working branch named `flake-lock/…` is swept by the train and announced by the briefing as
a bot MR. Use `arc/…` for work on this lane. (Written down because the very session that
added the prefix pushed its own branch into it first.)

IDENTITY (Daniel's call, 2026-08-15): pushes as `RENOVATE_TOKEN`, deliberately NOT a
fourth bot token. The renovate account is the estate's declarative update PROPOSER at
Developer — `main` is `push: No one` / `merge: Maintainers`, so it is platform-prevented
from merging what it proposes, which is exactly this job's required power. One purpose,
two programs. ⚠ The accepted cost: **RENOVATE_TOKEN now has two consumers** — rotating it
breaks this job too, and the same warning sits on the `renovate` job in ci/forge-gate.yml.
The COMMIT identity stays this job's own, so the audit trail still names the author even
though the push authenticates as renovate.

Local dry run (no credentials, no push — but it DOES rewrite your flake.lock; `git
checkout flake.lock` afterwards):

    python3 ci/flake-lock/open-lock-mr.py --dry-run
"""

import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

FORGE_URL = os.environ.get("CI_SERVER_URL", "https://forge.manamesh.org").rstrip("/")
PROJECT = os.environ.get("CI_PROJECT_PATH", "architecture/manamesh")
BRANCH = "flake-lock/nixpkgs"
LABEL = "update/t1"       # see the docstring: t1 is what makes it train-class, and
                          # train-class is what makes the train rebase it


def _api(path: str, token: str, data: dict | None = None, method: str | None = None):
    url = "%s/api/v4/projects/%s%s" % (
        FORGE_URL, urllib.parse.quote(PROJECT, safe=""), path)
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"},
        method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode()
    except urllib.error.HTTPError as e:
        # [[pin-bot-mr-race]]: the pin-bot swallows this body, so its one real failure —
        # a 400 on an MR create 420 ms after the branch push — reads as a bare status
        # code inside an allow_failure job. Say what the server actually said.
        sys.stderr.write("forge %s %s -> %d: %s\n"
                         % (method or "GET", path, e.code, e.read().decode()[:800]))
        raise
    return json.loads(body) if body else {}


def title_for(summary: str) -> str:
    inputs = re.findall(r"Updated input '([^']+)'", summary)
    named = ", ".join(inputs[:4]) + (", +%d more" % (len(inputs) - 4) if len(inputs) > 4 else "")
    return "chore(flake): flake.lock — %s" % (named or "refresh")


def flake_update() -> str:
    """`nix flake update`, returning its own per-input summary (nix writes it to stderr)."""
    p = subprocess.run(["nix", "flake", "update"], capture_output=True, text=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout + p.stderr)
        sys.exit("flake-lock: `nix flake update` failed (rc=%d)" % p.returncode)
    return (p.stderr.strip() or p.stdout.strip())


def lock_moved() -> bool:
    return subprocess.run(["git", "diff", "--quiet", "--", "flake.lock"]).returncode != 0


def _git(*args):
    subprocess.run(["git", *args], check=True)


def push_url(token: str) -> str:
    scheme, _, rest = FORGE_URL.partition("://")
    return "%s://renovate:%s@%s/%s.git" % (
        scheme, urllib.parse.quote(token, safe=""), rest, PROJECT)


def open_or_refresh_mr(token: str, title: str, body: str):
    q = urllib.parse.urlencode({"source_branch": BRANCH, "target_branch": "main",
                                "state": "opened"})
    existing = _api("/merge_requests?%s" % q, token)
    if existing:
        iid = existing[0]["iid"]
        # `add_labels`, never `labels`: a plain `labels` PUT REPLACES the set, which would
        # silently strip a hand-added `update/extra-soak` — Daniel's one knob for putting a
        # lock bump on the long soak, and the only thing that survives a refresh press.
        # (Until 2026-08-16 the sentence here named the `update/t2` veto instead; the
        # promotion moved the label to `update/t1`, so what a replacement would now strip is
        # the ADMISSION rather than the veto — same rule, opposite failure. A stripped t1 is
        # the quieter one: the MR just sits, unmergeable by the train and unrebased by the
        # sweep it no longer belongs to.)
        _api("/merge_requests/%d" % iid, token,
             data={"title": title, "description": body, "add_labels": LABEL},
             method="PUT")
        return existing[0]["web_url"], "refreshed"

    payload = {"source_branch": BRANCH, "target_branch": "main", "title": title,
               "description": body, "labels": LABEL, "remove_source_branch": True}
    # [[pin-bot-mr-race]]: GitLab can 400 here when the create lands a few hundred ms
    # after the push — the branch is not yet visible to the MR API. Retry, don't fail.
    for attempt in range(4):
        try:
            return _api("/merge_requests", token, data=payload, method="POST")["web_url"], "opened"
        except urllib.error.HTTPError as e:
            if e.code != 400 or attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def _self_test():
    """Prove this job's teeth on seeded input, on EVERY run.

    The `renovate-validate` shape, and for the same reason: this job is
    `allow_failure: true`, so a red is seen only by whoever pressed — which makes a
    SILENT SUCCESS THAT DID NOTHING the dangerous state, not a loud failure. A one-off
    drill proves nothing about the next press. These seven assertions guard the paths
    where "did nothing" and "did the wrong thing" would otherwise look identical to
    "there was no lockfile change".
    """
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append("%s\n      got:  %r\n      want: %r" % (name, got, want))

    # 1+2. The title regex is the only thing standing between a reviewer and an MR
    # called "refresh" that hides a nixpkgs jump. Seeded with nix's real output shape.
    seeded = ("warning: updating lock file:\n"
              "• Updated input 'nixpkgs':\n    'github:NixOS/nixpkgs/aaa' (2026-08-07)\n"
              "  → 'github:NixOS/nixpkgs/bbb' (2026-08-14)\n"
              "• Updated input 'sops-nix':\n    'github:Mic92/sops-nix/ccc' (2026-07-04)\n")
    check("title_for(two inputs)", title_for(seeded),
          "chore(flake): flake.lock — nixpkgs, sops-nix")
    check("title_for(no inputs)", title_for("nothing moved"),
          "chore(flake): flake.lock — refresh")

    # 3. [[pin-bot-mr-race]]'s actual lesson: the pin-bot swallows the error BODY, so its
    # one real failure reads as a bare status code. Assert we print it AND re-raise.
    class _FakeErr(urllib.error.HTTPError):
        def __init__(self):
            super().__init__("u", 400, "Bad Request", {}, None)
        def read(self):
            return b"Branch not found - refs/heads/flake-lock/nixpkgs"

    real_urlopen, buf = urllib.request.urlopen, io.StringIO()
    urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(_FakeErr())
    raised = False
    try:
        err = sys.stderr
        sys.stderr = buf
        try:
            _api("/merge_requests", "tok", data={}, method="POST")
        finally:
            sys.stderr = err
    except urllib.error.HTTPError:
        raised = True
    finally:
        urllib.request.urlopen = real_urlopen
    check("_api re-raises HTTPError", raised, True)
    check("_api surfaces the response body",
          "Branch not found" in buf.getvalue(), True)

    # 4. The retry exists for ONE thing: the 400 race against branch visibility
    # ([[pin-bot-mr-race]]). It must not paper over a dead credential — a 401 has to fail
    # on the first attempt, loudly, not after four sleeps that read like a slow race.
    #
    # ⚠ The stub must let the "is one already open?" GET SUCCEED and fail only the POST.
    # A stub that throws on every call never reaches the retry loop, so the assertion
    # passes whether the retry is right or wrong. That is not hypothetical: the first
    # version of this test did exactly that and stayed green against a seeded regression.
    posts = {"n": 0}

    class _Auth(urllib.error.HTTPError):
        def __init__(self):
            super().__init__("u", 401, "Unauthorized", {}, None)
        def read(self):
            return b"401 Unauthorized"

    class _Empty:                      # the GET: a well-formed "no MR open yet"
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b"[]"

    def _stub(req, *a, **k):
        if req.get_method() == "POST":
            posts["n"] += 1
            raise _Auth()
        return _Empty()

    urllib.request.urlopen = _stub
    try:
        err = sys.stderr
        sys.stderr = io.StringIO()
        try:
            open_or_refresh_mr("tok", "t", "b")
        except urllib.error.HTTPError:
            pass
        finally:
            sys.stderr = err
    finally:
        urllib.request.urlopen = real_urlopen
    check("401 is not retried (exactly one POST)", posts["n"], 1)

    # 5. THE LABEL IS ADMISSION ([[nixpkgs-lane]] 2026-08-16). Since the promotion, this
    # one string is what makes the train merge the MR at all — and, through train-class,
    # what makes the train rebase the branch. Both failure directions are silent: a create
    # that omits it leaves an MR nothing merges and nothing rebases, and a refresh that
    # sends `labels` instead of `add_labels` REPLACES the set, stripping a hand-added
    # `update/extra-soak` (and, if the label ever moves again, the admission with it).
    # Neither shows up in the job log, which is why they are asserted rather than reviewed.
    sent = {}

    class _Body:
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps(self.payload).encode()

    def _capture(open_mrs):
        def _s(req, *a, **k):
            m = req.get_method()
            if m in ("POST", "PUT"):
                sent[m] = json.loads(req.data.decode())
                return _Body({"web_url": "u"})
            return _Body(open_mrs)
        return _s

    urllib.request.urlopen = _capture([])           # nothing open -> the CREATE path
    try:
        open_or_refresh_mr("tok", "t", "b")
    finally:
        urllib.request.urlopen = real_urlopen
    check("create carries the admission label", (sent.get("POST") or {}).get("labels"), LABEL)

    sent.clear()
    urllib.request.urlopen = _capture([{"iid": 7, "web_url": "u"}])   # the REFRESH path
    try:
        open_or_refresh_mr("tok", "t", "b")
    finally:
        urllib.request.urlopen = real_urlopen
    check("refresh ADDS the label", (sent.get("PUT") or {}).get("add_labels"), LABEL)
    check("refresh never REPLACES the label set", "labels" in (sent.get("PUT") or {}), False)

    if fails:
        print("flake-lock self-test: FAILED %d of 7" % len(fails), file=sys.stderr)
        for f in fails:
            print("  - " + f, file=sys.stderr)
        sys.exit(1)
    print("flake-lock self-test: 7/7 — title parsing, error-body surfacing, "
          "no-retry-on-401, label admission (create adds, refresh never replaces)")


def main():
    if "--self-test" in sys.argv:
        return _self_test()
    dry = "--dry-run" in sys.argv
    token = os.environ.get("RENOVATE_TOKEN")
    if not token and not dry:
        sys.exit("flake-lock: RENOVATE_TOKEN is unset — nothing was attempted.")

    summary = flake_update()
    print(summary)

    if not lock_moved():
        print("flake-lock: flake.lock is already current — no MR. "
              "(The no-op press: nixpkgs has not moved since the last one.)")
        return

    title = title_for(summary)

    if dry:
        print("flake-lock (dry-run): would open/refresh %s as %r" % (BRANCH, title))
        subprocess.run(["git", "--no-pager", "diff", "--stat", "--", "flake.lock"])
        return

    body = "\n".join([
        "Lockfile refresh proposed at a **press** (ADR-0071 amendment; "
        "[[flake-lock-press-job]]). Opened by `ci/flake-lock/open-lock-mr.py` from "
        "%s." % os.environ.get("CI_PIPELINE_URL", "CI"),
        "",
        "```",
        summary,
        "```",
        "",
        "**t1 — the train's** since 2026-08-16 ([[nixpkgs-lane]], ADR-0065 amendment). "
        "It rides LAST in this press, behind every other item, because every host "
        "rebuilds on it and a red after it should be attributable to it. The landing bar "
        "is per-host: every rostered host carrying this sha as `applied` or "
        "ADR-0021-staged. A kernel move stages a reboot rather than switching — the "
        "landing counts that as accounted, and the round itself is still attended "
        "(`docs/runbook-reboot-round.md`). Add `update/extra-soak` if you want it on the "
        "long soak. A press while this is open refreshes this same MR rather than "
        "opening a second one.",
    ])

    _git("config", "user.name", "manamesh flake-lock bot")
    _git("config", "user.email", "flake-lock@manamesh.org")
    _git("checkout", "-B", BRANCH)
    _git("commit", "-m", title, "--", "flake.lock")
    _git("remote", "add", "forge-push", push_url(token))
    _git("push", "-f", "forge-push", BRANCH)

    url, verb = open_or_refresh_mr(token, title, body)
    print("flake-lock: %s %s" % (verb, url))


if __name__ == "__main__":
    main()
