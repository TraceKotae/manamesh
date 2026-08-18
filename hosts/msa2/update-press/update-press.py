#!/usr/bin/env python3
"""manamesh-update.service — the one-press update job, points 0-4 ([[update-one-press]]).

MR 1 of the arc: press -> one commit -> gated -> merged -> deploy advanced. The
orchestration ladder (points 5-6: stop/backup/reboot waves) is MR 2; this version's
landing rides the normal deploy machinery, so it costs no downtime and needs no reboot.

The sequence this implements, in the task file's easy words:

    0  preflight   kopia reachable? forge reachable?     -> else cancel + ntfy the reason
    1  press       systemctl start (the hub button is MR 3; until then, by hand)
    2  resolve     nix flake update -> one MR   (prefetch pass: 0 pullImage sets today)
    3  gate        poll the MR pipeline                   -> red: cancel, MR left open
    4  merge       sha-pinned squash merge -> wait for `deploy` to advance -> receipt

Every exit path writes WHICH point it exited at and why into the state file (the
CLAUDE.md which-exit rule) — hoststats relays that file to the hub, and the unit's own
failure reds `hosts_msa2` through the failed-units count (the decided failure channel:
no dedicated dead-man row, Daniel 2026-08-18).

Descended from the retired `ci/flake-lock/open-lock-mr.py` (recover:
`git show 0275c69^:ci/flake-lock/open-lock-mr.py`); its scars carried over: the
always-on self-test (a press job's dangerous state is a silent no-op), `_api` surfacing
HTTP error bodies, the 400-only create retry with the 401 counter-assertion, and the
commit identity staying the job's own. Its label machinery retired with the train;
`$PRESS` retired with the pump (ADR-0073).

Environment contract (set by hosts/msa2/update-press.nix): FORGE_URL, FORGE_PROJECT,
FORGE_REPO_URL, TOKEN_FILE, STATE_FILE, WORK_DIR, NTFY_TOPIC, KOPIA_SERVER — plus the
GIT_CONFIG_* lazy credential helper (the deploy-pull idiom: the token never enters argv).

Local dry run (no credentials, no push; DOES rewrite the workspace's flake.lock):
    update-press --dry-run       # or --self-test for just the teeth
"""

import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

FORGE_URL = os.environ.get("FORGE_URL", "https://forge.manamesh.org").rstrip("/")
PROJECT = os.environ.get("FORGE_PROJECT", "architecture/manamesh")
REPO_URL = os.environ.get("FORGE_REPO_URL",
                          "https://forge.manamesh.org/architecture/manamesh.git")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/run/secrets/forge_update_token")
STATE_FILE = os.environ.get("STATE_FILE", "/var/lib/manamesh-update/state.json")
WORK_DIR = os.environ.get("WORK_DIR", "/var/lib/manamesh-update/repo")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "https://ntfy.manamesh.org/manamesh-update")
KOPIA_SERVER = os.environ.get("KOPIA_SERVER", "https://100.94.4.51:51515")
BRANCH = "press/update"

GATE_POLL_S, GATE_MAX_S = 20, 45 * 60
DEPLOY_POLL_S, DEPLOY_MAX_S = 15, 20 * 60

_state = {"schema": "update-press/v1", "started": None, "updated": None,
          "point": None, "points": {}, "verdict": None, "detail": "", "mr": None}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_state(point: str, detail: str = "", verdict=None):
    """Atomic state write — every point transition lands here; hoststats relays it."""
    _state["started"] = _state["started"] or _now()
    _state["updated"] = _now()
    _state["point"] = point
    _state["points"][point] = detail or "ok"
    _state["detail"] = detail
    if verdict is not None:
        _state["verdict"] = verdict
    tmp = STATE_FILE + ".tmp"
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(tmp, "w") as f:
        json.dump(_state, f, indent=1)
    os.replace(tmp, STATE_FILE)
    print("[update-press] %s%s" % (point, ": " + detail if detail else ""))


def ntfy(msg: str):
    """Best-effort page. Never fails the run (the backup-reporter discipline: a dead
    reporter must not inflate the run's verdict) — but the miss is recorded in state."""
    try:
        urllib.request.urlopen(urllib.request.Request(
            NTFY_TOPIC, data=msg.encode(), method="POST"), timeout=15).read()
    except Exception as e:  # noqa: BLE001 — deliberate: reporting is best-effort
        _state["points"]["ntfy-miss"] = "%s: %s" % (type(e).__name__, e)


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
        # [[pin-bot-mr-race]]'s lesson, kept: say what the server actually said.
        sys.stderr.write("forge %s %s -> %d: %s\n"
                         % (method or "GET", path, e.code, e.read().decode()[:800]))
        raise
    return json.loads(body) if body else {}


def title_for(summary: str) -> str:
    inputs = re.findall(r"Updated input '([^']+)'", summary)
    named = ", ".join(inputs[:4]) + (", +%d more" % (len(inputs) - 4) if len(inputs) > 4 else "")
    return "press: flake.lock — %s" % (named or "refresh")


def _git(*args, cwd=None):
    # cwd resolves at CALL time — a def-time default would freeze WORK_DIR before
    # main()'s dry-run redirect.
    subprocess.run(["git", *args], check=True, cwd=cwd or WORK_DIR)


def red(point: str, reason: str, cancelled: bool = False) -> "NoReturn":
    verdict = "cancelled" if cancelled else "red"
    write_state(point, reason, verdict=verdict)
    ntfy("update run %s at point %s: %s" % (verdict.upper(), point, reason))
    sys.exit("update-press: %s at %s — %s" % (verdict, point, reason))


# --- point 0 ---------------------------------------------------------------------

def preflight(token: str):
    write_state("0-preflight", "checking kopia + forge")
    host_port = urllib.parse.urlparse(KOPIA_SERVER)
    try:
        socket.create_connection((host_port.hostname, host_port.port or 443),
                                 timeout=10).close()
    except OSError as e:
        red("0-preflight", "kopia unreachable at %s (%s) — no kopia, no update "
            "(ADR-0073 rule 12)" % (KOPIA_SERVER, e), cancelled=True)
    try:
        _api("", token)  # project GET: proves forge reachability AND the credential
    except Exception as e:  # noqa: BLE001 — any failure here is the same verdict
        red("0-preflight", "forge unreachable or token rejected (%s)" % e, cancelled=True)


# --- point 2 ---------------------------------------------------------------------

def ensure_workspace():
    if not os.path.isdir(os.path.join(WORK_DIR, ".git")):
        os.makedirs(os.path.dirname(WORK_DIR), exist_ok=True)
        subprocess.run(["git", "clone", "--branch", "main", REPO_URL, WORK_DIR],
                       check=True)
    _git("remote", "set-url", "origin", REPO_URL)
    _git("fetch", "origin", "main")
    _git("checkout", "-B", BRANCH, "origin/main")


def flake_update() -> str:
    p = subprocess.run(["nix", "flake", "update"], capture_output=True, text=True,
                       cwd=WORK_DIR)
    if p.returncode != 0:
        red("2-resolve", "`nix flake update` failed (rc=%d): %s"
            % (p.returncode, (p.stderr or p.stdout)[-400:]))
    return (p.stderr.strip() or p.stdout.strip())


def prefetch_pins() -> list[str]:
    """The ADR-0075 half of the resolve pass: refresh every declared `pullImage`
    argument set via nix-prefetch-docker. ZERO sets are declared today — the seam is
    here so each [[service-shape-migrate-rest]] landing enlarges what a press covers
    without touching the sequence. Never writes compose lines (ADR-0075)."""
    return []


def lock_moved() -> bool:
    return subprocess.run(["git", "diff", "--quiet", "--", "flake.lock"],
                          cwd=WORK_DIR).returncode != 0


def open_or_refresh_mr(token: str, title: str, body: str):
    q = urllib.parse.urlencode({"source_branch": BRANCH, "target_branch": "main",
                                "state": "opened"})
    existing = _api("/merge_requests?%s" % q, token)
    if existing:
        iid = existing[0]["iid"]
        _api("/merge_requests/%d" % iid, token,
             data={"title": title, "description": body}, method="PUT")
        return iid, existing[0]["web_url"], "refreshed"
    payload = {"source_branch": BRANCH, "target_branch": "main", "title": title,
               "description": body, "remove_source_branch": True}
    # [[pin-bot-mr-race]]: GitLab can 400 when the create lands a few hundred ms after
    # the push. Retry the RACE only — a 401 must fail on the first attempt, loudly.
    for attempt in range(4):
        try:
            mr = _api("/merge_requests", token, data=payload, method="POST")
            return mr["iid"], mr["web_url"], "opened"
        except urllib.error.HTTPError as e:
            if e.code != 400 or attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


# --- points 3 + 4 ----------------------------------------------------------------

def watch_gate(token: str, iid: int) -> str:
    """Poll the MR's head pipeline to a verdict. Returns the MR head sha on green."""
    deadline = time.monotonic() + GATE_MAX_S
    while time.monotonic() < deadline:
        mr = _api("/merge_requests/%d" % iid, token)
        pipe = mr.get("head_pipeline") or {}
        status = pipe.get("status", "created")
        write_state("3-gate", "pipeline %s (%s)" % (status, pipe.get("web_url", "queued")))
        if status == "success":
            return mr["sha"]
        if status in ("failed", "canceled", "skipped"):
            red("3-gate", "gate %s — MR left open for inspection: %s"
                % (status, mr["web_url"]))
        time.sleep(GATE_POLL_S)
    red("3-gate", "gate did not conclude within %d min" % (GATE_MAX_S // 60))


def merge(token: str, iid: int, head_sha: str) -> str:
    """sha-pinned squash merge (race-safe against a moved branch — the CLAUDE.md
    lesson). Retries ONLY GitLab's not-yet-mergeable 405/406 window."""
    payload = {"sha": head_sha, "squash": True, "should_remove_source_branch": True}
    for attempt in range(5):
        try:
            _api("/merge_requests/%d/merge" % iid, token, data=payload, method="PUT")
            break
        except urllib.error.HTTPError as e:
            if e.code not in (405, 406) or attempt == 4:
                raise
            time.sleep(10)
    mr = _api("/merge_requests/%d" % iid, token)
    return mr.get("squash_commit_sha") or mr.get("merge_commit_sha") or ""


def watch_deploy(token: str, landed_sha: str):
    """`advance-deploy` fast-forwards `deploy` after the main-branch gate; the press
    is NOT a second advancer (the FF gate stays the safety boundary) — it only waits."""
    deadline = time.monotonic() + DEPLOY_MAX_S
    while time.monotonic() < deadline:
        commits = _api("/repository/commits?ref_name=deploy&per_page=30", token)
        if any(c["id"] == landed_sha for c in commits):
            return
        write_state("4-merge", "landed %s; waiting for deploy to advance"
                    % landed_sha[:8])
        time.sleep(DEPLOY_POLL_S)
    red("4-merge", "merged %s but `deploy` did not advance within %d min — the main "
        "gate may be red (deploys PAUSED, ADR-0070 §7)"
        % (landed_sha[:8], DEPLOY_MAX_S // 60))


# --- self-test -------------------------------------------------------------------

def _self_test():
    """Prove the teeth on every run — a press job's dangerous state is a silent no-op
    (the flake-lock mold's rule, kept verbatim in spirit)."""
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append("%s\n      got:  %r\n      want: %r" % (name, got, want))

    seeded = ("warning: updating lock file:\n"
              "• Updated input 'nixpkgs':\n    'github:NixOS/nixpkgs/aaa' (2026-08-07)\n"
              "  → 'github:NixOS/nixpkgs/bbb' (2026-08-14)\n"
              "• Updated input 'sops-nix':\n    'github:Mic92/sops-nix/ccc' (2026-07-04)\n")
    check("title_for(two inputs)", title_for(seeded),
          "press: flake.lock — nixpkgs, sops-nix")
    check("title_for(no inputs)", title_for("nothing moved"),
          "press: flake.lock — refresh")

    class _FakeErr(urllib.error.HTTPError):
        def __init__(self, code=400, body=b"Branch not found"):
            super().__init__("u", code, "err", {}, None)
            self._body = body
        def read(self):
            return self._body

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
    check("_api surfaces the response body", "Branch not found" in buf.getvalue(), True)

    # 401 on MR create is not retried. ⚠ The stub must let the "already open?" GET
    # succeed and fail only the POST — a stub that throws on every call never reaches
    # the retry loop and passes whether the retry is right or wrong (measured on the
    # mold's first version).
    posts = {"n": 0}

    class _Empty:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b"[]"

    def _stub(req, *a, **k):
        if req.get_method() == "POST":
            posts["n"] += 1
            raise _FakeErr(401, b"401 Unauthorized")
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

    # The merge is sha-pinned + squash — the race-safety this job exists to keep.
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

    def _capture(req, *a, **k):
        if req.get_method() == "PUT":
            sent.update(json.loads(req.data.decode()))
        return _Body({"iid": 7, "squash_commit_sha": "s" * 40})

    urllib.request.urlopen = _capture
    try:
        merge("tok", 7, "h" * 40)
    finally:
        urllib.request.urlopen = real_urlopen
    check("merge is sha-pinned", sent.get("sha"), "h" * 40)
    check("merge squashes", sent.get("squash"), True)

    if fails:
        print("update-press self-test: FAILED %d of 7" % len(fails), file=sys.stderr)
        for f in fails:
            print("  - " + f, file=sys.stderr)
        sys.exit(1)
    print("update-press self-test: 7/7 — title parsing, error-body surfacing, "
          "no-retry-on-401, sha-pinned squash merge")


# --- main ------------------------------------------------------------------------

def main():
    if "--self-test" in sys.argv:
        return _self_test()
    _self_test()  # always-on: prove the teeth before trusting them

    global WORK_DIR, STATE_FILE
    dry = "--dry-run" in sys.argv
    token = ""
    if dry:
        # Dry run operates on the current checkout (the mold's behaviour): no
        # credentials, no push — but it DOES rewrite that checkout's flake.lock.
        WORK_DIR = os.getcwd()
        STATE_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"),
                                  "update-press-dry-state.json")
    else:
        try:
            token = open(TOKEN_FILE).read().strip()
        except OSError:
            red("0-preflight", "token file %s unreadable — mint the update-press "
                "project token first (see hosts/msa2/update-press.nix)" % TOKEN_FILE,
                cancelled=True)
        preflight(token)

    write_state("2-resolve", "nix flake update")
    if not dry:
        ensure_workspace()
    summary = flake_update()
    pins = prefetch_pins()
    print("[update-press] prefetch: %d pullImage argument sets declared "
          "(grows as services migrate — ADR-0075)" % len(pins))

    if not lock_moved() and not pins:
        write_state("2-resolve", "nothing to update — no-op press", verdict="green")
        ntfy("update press: nothing to update (flake inputs current, 0 pins declared)")
        return

    title = title_for(summary)
    if dry:
        print("update-press (dry-run): would open/refresh %s as %r" % (BRANCH, title))
        subprocess.run(["git", "--no-pager", "diff", "--stat", "--", "flake.lock"],
                       cwd=WORK_DIR)
        return

    body = "\n".join([
        "One-press update, points 2–4 of the sequence ([[update-one-press]] — every MR "
        "in the arc claims its points). Opened by `manamesh-update.service` on msa2.",
        "", "```", summary, "```", "",
        "v1 scope: flake inputs only — 0 `pullImage` sets are declared yet, and the "
        "press never writes compose lines (ADR-0075). The landing rides the normal "
        "deploy machinery; the orchestration ladder (points 5–6) is MR 2.",
    ])
    _git("config", "user.name", "manamesh update-press")
    _git("config", "user.email", "update-press@manamesh.org")
    _git("commit", "-m", title, "--", "flake.lock")
    _git("push", "-f", "origin", BRANCH)

    iid, url, verb = open_or_refresh_mr(token, title, body)
    _state["mr"] = url
    write_state("2-resolve", "%s %s" % (verb, url))

    head_sha = watch_gate(token, iid)
    write_state("4-merge", "gate green — merging %s" % head_sha[:8])
    landed = merge(token, iid, head_sha)
    watch_deploy(token, landed)

    write_state("4-merge", "landed %s, deploy advanced" % landed[:8], verdict="green")
    ntfy("update landed: %s (%s) — deploy advanced, hosts converge on the poke. "
         "v1: no orchestration; points 5-6 arrive with MR 2." % (title, landed[:8]))


if __name__ == "__main__":
    main()
