#!/usr/bin/env python3
"""The press's rules — what an update moves, how far, and that a subject which cannot be
read is held by name while the rest go on (ADR-0102 decision 11; ADR-0075, whose press first
ran them; update-guide.md says them in words).

    python3 rules.py --self-test

A module, not a program. Part 1's pins program loads it and runs its rules over the trees
part 1 hands it (press/pins.py, which says what it stands in for and why), and the
declared-pin lint imports its recipe parser and its scan set (ci/declared-pin-lint.py). Its
one command is its self-test, which the press's build runs beside the other suites, on the
PATH a walk runs on (hosts/msa2/press.nix): a rule an edit broke fails the forge's gate and
msa2's converge, never the morning run that meets it.

THE RULES, by subject. Each resolver walks the tree in WORK_DIR, writes into it the moves it
decides, and records every subject's outcome in `_state`, a hold with its reason:
    resolve_gitlab      GitLab's own version along its upgrade path, one legal hop at a
                        time, both instances as one, msa2's runner image paired to it
                        ([[gitlab-update-path]], [[gitlab-runner-floor]])
    resolve_netbird     the NetBird sidecar, paired to the host agent's version
    resolve_recipes     every image recipe with a tracked tag, a version-tag shape, a release
                        line or a major hop ([[press-recipe-versions]], [[press-release-lines]])
    resolve_images      every marked image line in the CI, runner and Kestra homes
    resolve_sources     every build that fetches upstream source at a declared ref
                        ([[craig-upstream-on-press]])
prefetch_pins runs the five over one tree. resolve_gitlab also reads the forge's recipe in
forgebee's tree and writes the forge's move there (GITLAB_SERVER_RECIPES). nixci_runner_write
takes GitLab's decision to nixci's runner binary, on GitLab's signed checksum, in nixci's tree.

WHAT THEY STILL NAME OF THE PRESS THEY CAME FROM — the seams their caller stands in for
(press/pins.py, WHAT IT STANDS IN FOR):
    write_state   a rule's line as it goes: here the point in `_state` and a line on stdout
    ntfy          the page the stall rule sent when it stopped a download: here a line on
                  stdout — a hold pages nobody (Daniel, 2026-11-16)
    red           that press's exit. No rule calls it; here it ends the process by name and
                  pages nobody
    WORK_DIR      the one tree the rules walk, which their caller names
    SIBLING_DIRS  the other repos' trees a rule reads or writes beside it, by repo: forgebee's,
                  where the forge's GitLab recipe lives
    the token     the forge's API, asked once a walk for nixci's runner's running version
                  (nixci_runner_version): what prefetch_pins is handed, a read-only token
                  since 2026-11-29 ([[press-reads-forge-pin]])
`[update-press]` at the head of a rule's own lines is that press's name, kept with the rules.

Until 2026-11-28 the rules lived in the old press's file, hosts/msa2/update-press/
update-press.py, whose units went on 2026-11-15 and whose ladder — the merge, the backups,
the reboots, the resume after msa2's own — the rebuilt press had replaced part by part, while
part 1 ran the rules from there unchanged. They moved here with their checks, every rule as it
was, and the rest of that file was deleted ([[press-rules-own-file]], [[pi-consolidation]] #33;
ADR-0102's amendment of that day). Their history before that day is that file's:
`git log -- hosts/msa2/update-press/update-press.py`.
"""

import base64
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

# The forge and the project an API call names when its caller names none (`_api`).
FORGE_URL = os.environ.get("FORGE_URL", "https://forge.manamesh.org").rstrip("/")
PROJECT = os.environ.get("FORGE_PROJECT", "architecture/manamesh")
# The one tree the rules walk. Their caller names it — press/pins.py, the plan's tree of the
# repo the rules call their own (`GITLAB_RUNNER_RECIPE["repo"]`) — and the self-test's blocks
# name their scratch trees; nothing is walked before one has.
WORK_DIR = os.environ.get("WORK_DIR", "")
# The other repos' trees a rule reads or writes beside WORK_DIR, by repo name: forgebee's, where
# the forge's GitLab recipe lives (GITLAB_SERVER_RECIPES). Their caller names them — press/pins.py,
# the plan's trees — and the self-test its scratch trees. A repo named here by no tree is a pin
# nobody can read, which holds its subject by name.
SIBLING_DIRS = {}

# What the rules found, subject by subject, and the line each wrote last. The resolvers fill
# their own keys: `gitlab`, `nixci_runner`, `netbird`, `recipes`, `images`, `sources`, and
# `downloads`, every download the stall rule followed; their caller adds `kernels`.
_state = {"point": None, "points": {}, "detail": "", "verdict": None,
          "netbird": None, "recipes": None, "images": None, "gitlab": None}

SELF_TEST = False   # set for the self-test's duration; see write_state


def write_state(point: str, detail: str = "", verdict=None, skip: bool = False,
                k: int = None, n: int = None):
    """A rule's line as it goes: its point and its line in `_state`, and the line on stdout.
    The press the rules came from wrote it into its run record and drew it on the wall; their
    caller now stands in for this with a line of its own (press/pins.py). `skip`, `k` and `n`
    are what the old ladder's stations took, and are ignored."""
    _state["point"] = point
    _state["points"][point] = detail or "ok"
    _state["detail"] = detail
    if verdict is not None:
        _state["verdict"] = verdict
    # The self-test's fixtures are production-shaped by design, so its lines carry a marker:
    # in a journal they cannot pass for a real walk's.
    print("[press-rules]%s %s%s" % (" [self-test]" if SELF_TEST else "", point,
                                    ": " + detail if detail else ""))


def ntfy(msg: str):
    """The page the stall rule sends when it stops a download (run_fetch). The rules page
    nobody — a hold is named in the result and pages nobody (Daniel, 2026-11-16) — so this is
    a line on stdout, and their caller stands in for it with its own (press/pins.py)."""
    print("[press-rules]%s no page: %s" % (" [self-test]" if SELF_TEST else "", msg))


def red(point: str, reason: str, cancelled: bool = False):
    """The old press's exit. No rule calls it: it stays as the seam a caller stands in for
    (press/pins.py raises there), so that a rule which came to call it would end the walk by
    name and not quietly. Here it ends the process by name, and pages nobody."""
    verdict = "cancelled" if cancelled else "red"
    write_state(point, reason, verdict=verdict)
    sys.exit("press rules: %s at %s — %s" % (verdict, point, reason))


def _api(path: str, token: str, data: dict | None = None, method: str | None = None,
         base: str | None = None, project: str | None = None):
    """One GitLab API call. base/project default to the forge + manamesh; sibling
    repos pass their own (TWO GitLabs exist — the host is explicit per call, never
    a trusted default: the glab-host lesson, ADR-0070's trap (b))."""
    url = "%s/api/v4/projects/%s%s" % (
        base or FORGE_URL, urllib.parse.quote(project or PROJECT, safe=""), path)
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"},
        method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode()
    except urllib.error.HTTPError as e:
        # [[pin-bot-mr-race]]'s lesson, kept: say what the server actually said — in the
        # journal, and on the exception for a caller that reds with GitLab's own words
        # (the body reads once; [[press-mr-title-length]]). The journal gets ONE line: a
        # booting GitLab answers 502 with a whole HTML page, and a merge polling it every
        # 15 s wrote ~50 journal lines a poll (measured 2026-09-24, the live proof of
        # [[press-merge-forge-restarting]]); its <title> survives the cut.
        e.forge_body = e.read().decode()[:800]
        sys.stderr.write("%s %s %s -> %d: %s\n"
                         % (base or FORGE_URL, method or "GET", path, e.code,
                            " ".join(e.forge_body.split())[:300]))
        raise
    return json.loads(body) if body else {}


# The two kernel lines a nixpkgs revision offers (ADR-0097): `latest` is what msa2 runs and `default`
# what nas, kopia and nixci run, so a press can carry a new line to msa2 a day or two after its release.
KERNELS_EXPR = ('let p = (builtins.getFlake "github:NixOS/nixpkgs/%s")'
                '.legacyPackages.x86_64-linux; in { default = p.linuxPackages.kernel.version; '
                'latest = p.linuxPackages_latest.kernel.version; }')


def nixpkgs_rev(lock: dict) -> str:
    """Pure: the revision of a flake.lock's root `nixpkgs` input. Raises on any other shape."""
    nodes = lock["nodes"]
    return nodes[nodes[lock["root"]]["inputs"]["nixpkgs"]]["locked"]["rev"]


def kernels_at(rev: str) -> dict:
    """What the two lines are at a nixpkgs revision. Raises when it could not be read."""
    p = subprocess.run(["nix", "eval", "--impure", "--json", "--expr", KERNELS_EXPR % rev],
                       capture_output=True, text=True, timeout=5 * 60)
    if p.returncode != 0:
        raise ValueError("nix eval rc=%d: %s" % (p.returncode, (p.stderr or "")[-200:]))
    return json.loads(p.stdout)


def read_kernel_moves(cwd: str | None = None) -> dict | None:
    """What this press's lock does to the two lines: None when nixpkgs did not move, else
    {"old": …, "new": …}, or {"unread": why}. It only names what moved, so what it could not
    read must never stop the run: the title says so, and the kernels land the same."""
    cwd = cwd or WORK_DIR
    try:
        head = subprocess.run(["git", "show", "HEAD:flake.lock"], capture_output=True, text=True,
                              cwd=cwd, timeout=60, check=True).stdout
        before = nixpkgs_rev(json.loads(head))
        with open(os.path.join(cwd, "flake.lock")) as fh:
            after = nixpkgs_rev(json.load(fh))
        if before == after:
            return None
        return {"old": kernels_at(before), "new": kernels_at(after)}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        return {"unread": "%s: %s" % (type(e).__name__, str(e)[:200])}


def kernel_title_suffix() -> str:
    """'; kernels: latest 7.3 → 7.3.1, default 6.18.59 → 6.18.60', with `(new line)` when a
    line changes, and `; kernels unread` when the read failed. Nothing when neither moved.
    Pure over _state."""
    k = _state.get("kernels")
    if not k:
        return ""
    if k.get("unread"):
        return "; kernels unread"
    line = lambda v: ".".join(str(v).split(".")[:2])  # noqa: E731
    parts = ["%s %s → %s%s" % (t, k["old"].get(t), k["new"].get(t),
                               "" if line(k["old"].get(t)) == line(k["new"].get(t))
                               else " (new line)")
             for t in ("latest", "default") if k["old"].get(t) != k["new"].get(t)]
    return "; kernels: %s" % ", ".join(parts) if parts else ""


def moved_clause(label: str, names: list, compact: bool) -> str:
    """'; recipes: nginx, redis', or '; recipes: 2 moved' when compact — a list the title
    has no room for is counted, never cut mid-name. Pure."""
    if not names:
        return ""
    return "; %s: %s" % (label, "%d moved" % len(names) if compact and len(names) > 1
                         else ", ".join(names))


# Every binary the rules shell out to, and — the half that bit — every binary THEIR tools
# shell out to and do not carry themselves. A wrapper is not a dependency closure:
# `prefetch-yarn-deps` prefixes only nix-prefetch-git + coreutils, so `tar` (its git-dep
# branch) and `nix-hash` (its hashing step) are inherited from whoever runs it, and a lock
# whose deps are all registry tarballs never reaches the tar branch at all — the gap is
# invisible until one lock entry resolves to a git repo. Their caller refuses a walk that
# lacks one before anything is touched, and its suite holds this list to the caller's own
# and to the walk's PATH where the system is built (press/pins.py, WALK_TOOLS): a missing tool
# is a fault of the configuration, never a wait. The old press's other four — git, systemctl,
# ssh and journalctl, for its workspace and its ladder — went with them (2026-11-28).
REQUIRED_TOOLS = {
    "nix": "eval: the host agent's version, the kernels",
    "nix-prefetch-docker": "the path-ruled picker's image prefetch",
    "nix-prefetch-git": "the source walk's tree prefetch",
    "prefetch-yarn-deps": "a source pin's yarn offline cache",
    "tar": "prefetch-yarn-deps' git-dep branch — NOT in its own wrapper",
    "nix-hash": "prefetch-yarn-deps' hashing step — NOT in its own wrapper",
    "manamesh-follow": "every download's wait — result, stall or ceiling (modules/follow)",
    "gpgv": "nixci's runner: GitLab's signature on the release's release.sha256",
    "nix-prefetch-url": "nixci's runner: the release binary's bytes against that checksum",
}


# --- point 2, the path-ruled picker ([[gitlab-update-path]] MR 4) -----------------
# The press's ONE version-discovery exception (ADR-0075 amendment, 2026-08-21):
# services whose upgrades carry PATH RULES get their versions chosen here, one legal
# hop per press. gitlab is the first entry; the next path-ruled service (nextcloud's
# no-major-skip) adds a rule function and recipes, not a redesign. Everything else
# keeps riding flake.lock, and version discovery for ordinary services stays
# deliberately unbuilt ([[update-one-press]]'s ⭐).
#
# Fail-closed the SOFT way: any unreadable input (stop list, tag list, the nixci
# runner version, a prefetch) HOLDS gitlab by name and the rest of the press
# proceeds — a gitlab problem must never cancel the kernel's update. The admission
# tickets stay the merge backstop; the one-way doors stay the switch backstop.
#
# nixci's runner floor is one of the path's rules ([[gitlab-runner-floor]]): it decides
# which versions are candidates, and never vetoes the pick after it. Until 2026-10-26 it
# vetoed — the pick took 19.5.1, the floor failed it, and both GitLabs stood on 19.4.2
# for two weeks while 19.4.3, a critical patch release inside the floor, went untaken. A
# newer version the floor keeps out rides the receipt with the runner version it needs.
#
# And since 2026-10-27 the picker MOVES that runner ([[gitlab-runner-floor]] part 2, Daniel's
# call): nixci's pin is GitLab's own release binary, and each press moves GitLab and it as a
# PAIR — GitLab to the newest legal step whose runner GitLab has published and the running
# runner allows, nixci's runner to the newest patch of that same minor. Only a new major
# turns the order around (`runner_plan`). nixpkgs' source build, the runner's home until
# then, stood on 19.2.1 from 2026-08-11 while GitLab shipped 19.5 — a required stop.
#
# The picker moves VERSIONS only. A same-tag digest refresh is deliberately not
# watched (gitlab's -ee.0 tags are immutable in practice), so a no-hop press
# downloads nothing; a vendor re-tag, if it ever happens, rides a hand MR.

UPGRADE_PATH_URL = os.environ.get(
    "UPGRADE_PATH_URL",
    "https://gitlab.com/gitlab-org/gitlab/-/raw/master/config/upgrade_path.yml")


HUB_TAGS_URL = "https://hub.docker.com/v2/repositories/%s/tags?page_size=100&name=%s"


RUNNER_MINOR_LAG_MAX = 2  # lockstep with ci/gitlab-upgrade-ticket.sh

# The gitlab pair's recipes, both read and written by resolve_gitlab: manamesh's in WORK_DIR,
# the forge's in forgebee's tree (SIBLING_DIRS), where the forge runs since 2026-11-09 — x86_64,
# as msa2 is, so its half is the very image msa2's is ([[press-reads-forge-pin]]).
GITLAB_SERVER_RECIPES = [
    {"repo": "manamesh", "path": "app/gitlab/image.nix", "arch": "amd64"},
    {"repo": "forgebee", "path": "app/forge/image.nix", "arch": "amd64"},
]
FORGE_RECIPE = GITLAB_SERVER_RECIPES[1]


GITLAB_RUNNER_RECIPE = {"repo": "manamesh", "path": "app/gitlab-runner/image.nix",
                        "arch": "amd64"}

# nixci's runner pin (nixci modules/gitlab-runner-release.nix), written by nixci_runner_write into
# nixci's tree, as resolve_gitlab writes the forge's recipe into forgebee's. Its contract is two
# lines, `version` and `hash`, each exactly once. The hash is GitLab's own, from the release's
# release.sha256, taken only when GitLab's signature on that file checks out against the pinned
# release key, and written only when the downloaded bytes hash to it.
NIXCI_RUNNER_PIN = {"repo": "nixci", "path": "modules/gitlab-runner-release.nix"}


RUNNER_RELEASE_URL = ("https://s3.dualstack.us-east-1.amazonaws.com/gitlab-runner-downloads/"
                      "v%s/%s")


RUNNER_BINARY = "binaries/gitlab-runner-linux-amd64"
# GitLab's package signing key, which also signs every release.sha256
# (docs.gitlab.com/runner/install/linux-repository, read 2026-10-27). The armored key ships
# beside this file (gitlab-runner-release-key.asc) and hosts/msa2/press.nix dearmors it
# into RUNNER_KEYRING. It expires 2027-02-26: once GitLab extends or replaces it, the key file
# needs a hand MR, and until then the runner's move holds by name — it never passes unchecked.
RUNNER_KEY_FPR = "931DA69CFA3AFEBBC97DAA8C6C57C29C6BA75A4E"


RUNNER_KEYRING = os.environ.get("RUNNER_KEYRING", "")


def parse_runner_pin(text: str) -> dict:
    """nixci's runner pin → {version, hash}: each attr exactly once, a literal double-quoted
    string, the version X.Y.Z — the contract nixci's file and rewrite_runner_pin share. Pure."""
    out = {}
    for field in ("version", "hash"):
        m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
        if len(m) != 1:
            raise ValueError("runner pin %s: %d matches (want exactly 1)" % (field, len(m)))
        out[field] = m[0]
    if not re.fullmatch(r"\d+\.\d+\.\d+", out["version"]):
        raise ValueError("runner pin version %r is not X.Y.Z" % out["version"])
    return out


def rewrite_runner_pin(text: str, version: str, hash_: str) -> str:
    """Line-targeted rewrite of the pin's two lines; anything but one replacement each means
    the file left the contract — refuse. Pure."""
    for field, val in (("version", version), ("hash", hash_)):
        pat = re.compile(r'^(\s*%s\s*=\s*")[^"]*(";)' % field, re.M)
        text, n = pat.subn(lambda m, v=val: m.group(1) + v + m.group(2), text)
        if n != 1:
            raise ValueError("runner pin %s: %d replacements (want exactly 1)" % (field, n))
    return text


def hex_to_sri(hexdigest: str) -> str:
    """A sha256 in hex, as release.sha256 lists it → the SRI string the pin holds. Pure."""
    if not re.fullmatch(r"[0-9a-f]{64}", hexdigest):
        raise ValueError("sha256 %r is not 64 lowercase hex digits" % hexdigest)
    return "sha256-" + base64.b64encode(bytes.fromhex(hexdigest)).decode()


def release_sha256_entry(sums: str, name: str = RUNNER_BINARY) -> str:
    """release.sha256 → the hex digest of `name`: exactly one `<hex> <name>` line, or refuse —
    a missing or doubled entry is a checksum file that does not say what the pin needs. Pure."""
    hits = [f[0] for f in (ln.split() for ln in sums.splitlines())
            if len(f) == 2 and f[1] == name]
    if len(hits) != 1:
        raise ValueError("release.sha256 lists %s %d times (want exactly 1)"
                         % (name, len(hits)))
    return hits[0]


def gpg_status_verdict(status: str, fpr: str):
    """gpgv's --status-fd output → None when the signature is GOOD and VALID and the key's
    primary fingerprint is `fpr`, else the reason to refuse. A bad signature, an expired,
    revoked or unknown key, and a valid signature by any other key are all refusals. Pure."""
    lines = [ln.split() for ln in status.splitlines() if ln.startswith("[GNUPG:] ")]
    kinds = {ln[1] for ln in lines if len(ln) > 1}
    for bad in ("BADSIG", "EXPKEYSIG", "EXPSIG", "REVKEYSIG", "ERRSIG", "NO_PUBKEY"):
        if bad in kinds:
            return "signature %s" % bad
    if "GOODSIG" not in kinds:
        return "no good signature in gpgv's status"
    valid = [ln for ln in lines if len(ln) > 2 and ln[1] == "VALIDSIG"]
    if len(valid) != 1:
        return "%d VALIDSIG lines in gpgv's status (want exactly 1)" % len(valid)
    primary = valid[0][-1]   # the line closes on the signing key's PRIMARY fingerprint
    if primary.upper() != fpr.upper():
        return "signed by %s, not GitLab's release key %s" % (primary, fpr)
    return None


def parse_recipe(text: str) -> dict:
    """The recipe contract (one attr per line, literal double-quoted strings — the
    same contract both tickets and both doors parse): each field exactly once."""
    out = {}
    for field in ("imageName", "imageDigest", "finalImageTag"):
        m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
        if len(m) != 1:
            raise ValueError("recipe %s: %d matches (want exactly 1)" % (field, len(m)))
        out[field] = m[0]
    return out


def recipe_version(tag: str) -> str:
    """`19.2.2-ee.0-<digest12>` / `v19.2.1-<digest12>` / `19.3.0-ee.0` → X.Y.Z —
    the tickets' strip chain."""
    v = tag.split("-")[0].lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", v):
        raise ValueError("unparsable version in tag %r" % tag)
    return v


def _mm(v: str) -> tuple:
    p = v.split(".")
    return (int(p[0]), int(p[1]))


def _vt(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def parse_stops(yml: str) -> list:
    """upgrade_path.yml → ['17.5', …]: the ticket's fail-closed parse, ported — a
    minor binds only to the immediately-preceding unbound major, and the 17.5 canary
    guards schema drift (absence = the stop list is UNKNOWN, never an empty green)."""
    stops, pending = [], None
    for ln in yml.splitlines():
        m = re.match(r"^-\s+major:\s*(\d+)\s*$", ln)
        if m:
            pending = m.group(1)
            continue
        m = re.match(r"^\s+minor:\s*(\d+)\s*$", ln)
        if m and pending is not None:
            stops.append("%s.%s" % (pending, m.group(1)))
            pending = None
    if "17.5" not in stops:
        raise ValueError("parsed %d stops without the 17.5 canary — schema drift; "
                         "the stop list is UNKNOWN" % len(stops))
    return stops


def pick_target(current: str, stops: list, available: list) -> tuple:
    """The gitlab path rule, pure: the highest available version reachable in ONE
    legal jump — never below current, never across an unvisited required stop
    (landing ON a stop is legal). Returns (target, reason); target == current means
    nothing to do (the reason says why)."""
    cur_v, cur_mm = _vt(current), _mm(current)
    legal = [v for v in available
             if _vt(v) > cur_v
             and not any(cur_mm < _mm(s) < _mm(v) for s in stops)]
    if not legal:
        newest = max(available, key=_vt) if available else current
        if _vt(newest) > cur_v:
            return (current, "newer %s exists but no published version lands on or "
                             "before the next required stop — held" % newest)
        return (current, "%s is the newest published version" % current)
    target = max(legal, key=_vt)
    at_stop = _mm(target) in [_mm(s) for s in stops]
    behind = [v for v in available if _vt(v) > _vt(target)]
    note = ("the next required stop (%d newer version(s) wait behind it)"
            % len(behind) if at_stop and behind else "the newest in one legal hop")
    return (target, "%s → %s — %s" % (current, target, note))


def runner_floor(target: str, runner_v: str) -> tuple:
    """The pairing floor for the ONE gitlab-runner daemon (nixci) that gates BOTH
    instances' repos: same major hard, at most 2 minors behind the target, ahead
    allowed — the tickets' rule, checked BEFORE any MR opens. It decides which
    versions are candidates at all (`floor_cap`), so a version it fails waits for a
    later press instead of becoming a press-cancelling gate red."""
    t, r = _mm(target), _mm(runner_v)
    if r[0] != t[0]:
        return (False, "nixci runner %s vs target %s: MAJOR mismatch" % (runner_v, target))
    lag = t[1] - r[1]
    if lag > RUNNER_MINOR_LAG_MAX:
        return (False, "nixci runner %s is %d minors behind target %s (floor %d)"
                % (runner_v, lag, target, RUNNER_MINOR_LAG_MAX))
    return (True, "nixci runner %s paired (lag %d ≤ %d)"
            % (runner_v, max(lag, 0), RUNNER_MINOR_LAG_MAX))


def runner_needed(version: str) -> str:
    """Pure: the oldest runner major.minor `version` pairs with — the receipt's
    'waits until nixci's runner reaches X.Y'."""
    t = _mm(version)
    return "%d.%d" % (t[0], max(t[1] - RUNNER_MINOR_LAG_MAX, 0))


def floor_cap(base: str, stops: list, available: list, runner_v: str,
              runner_versions: list) -> tuple:
    """Pure: the pick under nixci's runner floor and the pair rule. The candidates are the
    versions the RUNNING runner pairs with (the floor) whose own runner GitLab has published
    (the pair: nixci's runner takes that minor in the same press), so the target is the
    highest of THEM one legal hop allows — ADR-0075's rule, the floor and the pair among the
    path's rules. Returns (target, reason, waits): `reason` is the pick's own over the
    candidates; `waits` names the hop kept out and what it waits for, or '' when nothing is
    kept out. What nixci's runner does about it this press is its own clause
    (runner_clause)."""
    target, reason = pick_target(base, stops,
                                 [v for v in available if runner_floor(v, runner_v)[0]
                                  and pick_runner(v, runner_versions)])
    free = pick_target(base, stops, available)[0]
    if _vt(free) <= _vt(target):
        return (target, reason, "")
    if not runner_floor(free, runner_v)[0]:
        return (target, reason, "%s waits until nixci's runner (%s) reaches %s"
                % (free, runner_v, runner_needed(free)))
    return (target, reason, "%s waits for GitLab's %d.%d runner, not published yet"
            % ((free,) + _mm(free)))


def runner_plan(target: str, free: str, daemon, runner_versions: list) -> tuple:
    """Pure: nixci's runner for this press — (version or None, why). The pair: the newest
    runner patch in the minor GitLab stands on after this press (`target`). The one
    exception is a new major: the floor lets no GitLab of a newer major pass a runner of the
    old one, so when the next legal step (`free`, the path's pick before the floor) is in a
    newer major than the running runner (`daemon`), the runner crosses first, into that
    step's minor, and GitLab follows on the next press. None = GitLab has published no runner
    in that minor yet."""
    if daemon and _mm(free)[0] > _mm(daemon)[0]:
        return (pick_runner(free, runner_versions),
                "crosses to %d.%d ahead of GitLab %s — no %d.x GitLab passes a %d.x runner"
                % (_mm(free) + (free, _mm(free)[0], _mm(daemon)[0])))
    v = pick_runner(target, runner_versions)
    return (v, ("pairs with GitLab %s" % target) if v
            else "GitLab has published no %d.%d runner yet" % _mm(target))


def pick_runner(target: str, runner_versions: list):
    """Newest runner patch inside the target's major.minor (runner patch numbers do
    not mirror the server's), or None — no tag published yet = hold."""
    cands = [v for v in runner_versions if _mm(v) == _mm(target)]
    return max(cands, key=_vt) if cands else None


def rewrite_recipe(text: str, tag: str, digest: str, hash_: str) -> str:
    """Line-targeted rewrite of exactly the three pin fields; anything but exactly
    one replacement per field means the recipe left the contract — refuse."""
    for field, val in (("finalImageTag", tag), ("imageDigest", digest),
                       ("hash", hash_)):
        pat = re.compile(r'^(\s*%s\s*=\s*")[^"]*(";)' % field, re.M)
        text, n = pat.subn(lambda m, v=val: m.group(1) + v + m.group(2), text)
        if n != 1:
            raise ValueError("recipe %s: %d replacements (want exactly 1)" % (field, n))
    return text


def _pin_tag(vendor_tag: str, digest: str) -> str:
    """finalImageTag = vendor tag + the digest's first 12 hex — the tag IS the pin
    (ADR-0075); the tickets RED a stale suffix, so writer and checker agree here."""
    return "%s-%s" % (vendor_tag, digest.removeprefix("sha256:")[:12])


def gitlab_title_suffix() -> str:
    """A title names what its MR carries: here msa2's GitLab move, which manamesh's carries.
    The forge's move is forgebee's to name (sibling_title_suffix)."""
    g = _state.get("gitlab") or {}
    if g.get("outcome") != "hop" or not (g.get("moves") or {}).get("msa2"):
        return ""
    return "; gitlab %s → %s" % (g["current"], g["target"])


def forge_title_suffix() -> str:
    """forgebee's half of the same: the forge's GitLab move, which forgebee's MR carries."""
    g = _state.get("gitlab") or {}
    if g.get("outcome") != "hop" or not (g.get("moves") or {}).get("forge"):
        return ""
    return "; gitlab %s → %s" % (g["forge_current"], g["target"])


def gitlab_summary() -> str:
    """Instance-honest: says which instance actually moves THIS run — msa2's in manamesh,
    the forge's in forgebee — and closes on nixci's runner clause."""
    g = _state.get("gitlab") or {}
    o = g.get("outcome")
    if o == "hop":
        mv, parts = g.get("moves") or {}, []
        if mv.get("msa2"):
            parts.append("msa2 %s → %s (runner %s)"
                         % (g["current"], g["target"], g["runner"]))
        if mv.get("forge"):
            parts.append("forge %s → %s" % (g["forge_current"], g["target"]))
        if g.get("waits"):
            parts.append(g["waits"])
        out = "gitlab: " + "; ".join(parts)
    elif o == "held":
        out = "gitlab: HELD — %s" % g.get("reason", "")
        if g.get("waits"):
            out += "; " + g["waits"]
    elif o in ("current", "dry"):
        out = "gitlab: %s" % g.get("reason", o)
    else:
        out = "gitlab: not resolved this run"
    rc = runner_clause()
    return out + ("; " + rc if rc else "")


def runner_clause() -> str:
    """The receipt's clause for nixci's runner — EMPTY when it stays where it is, so a press
    that moves nothing reads as it did. Pure over the state."""
    r = _state.get("nixci_runner") or {}
    if r.get("outcome") == "moved":
        return "nixci's runner %s → %s (%s)" % (r.get("from"), r.get("to"), r.get("why"))
    if r.get("outcome") == "held":
        return "nixci's runner HELD — %s" % r.get("reason", "")
    return ""


def _http_get(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url), timeout=30) as r:
        return r.read().decode()


def _api_raw(path: str, token: str, base: str = None):
    """Instance-level GET (no /projects prefix) — the runner managers endpoint."""
    req = urllib.request.Request("%s/api/v4%s" % (base or FORGE_URL, path),
                                 headers={"PRIVATE-TOKEN": token})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def parse_hub_page(page: dict, tag_re: str) -> dict:
    """One Docker Hub tags page → {version: {tag, digest}}. Entries without a digest
    are skipped (a digestless target is unbuildable fail-closed downstream). The
    digest is load-bearing twice: it prefixes the pin tag, and the tag must be KNOWN
    BEFORE the prefetch because pullImage embeds finalImageName:finalImageTag in the
    archive it hashes — prefetching without them is the hash-mismatch bug the first
    picker press red'd on (2026-08-21, caught at the gate, nothing touched)."""
    out = {}
    for t in page.get("results", []):
        name, digest = t.get("name", ""), t.get("digest", "")
        if digest and re.fullmatch(tag_re, name):
            out.setdefault(recipe_version(name), {"tag": name, "digest": digest})
    return out


def hub_versions(image: str, name_filter: str, tag_re: str) -> dict:
    """Docker Hub tag sweep → {version: {tag, digest}}. Two pages of 100 newest — a
    hop target is always near the present."""
    url = HUB_TAGS_URL % (image, name_filter)
    out = {}
    for _ in range(2):
        page = json.loads(_http_get(url))
        for v, info in parse_hub_page(page, tag_re).items():
            out.setdefault(v, info)
        url = page.get("next")
        if not url:
            break
    if not out:
        raise ValueError("no %s tags matched %s on Docker Hub — tag scheme drift?"
                         % (image, tag_re))
    return out


def nixci_runner_version(token: str):
    """The daemon's REAL version, via the forge's runner MANAGERS endpoint (measured
    2026-08-21: the runner record itself carries version=null; the live manager row
    carries it). Newest-contacted non-null manager wins; None = unreadable = hold."""
    best = (None, "")
    for r in _api("/runners", token):
        for m in _api_raw("/runners/%d/managers" % r["id"], token):
            if m.get("version") and (m.get("contacted_at") or "") > best[1]:
                best = (m["version"], m["contacted_at"])
    return best[0]


# --- the downloads' wait ([[press-one-run]] session 2) -----------------------------------
# Every prefetch runs under manamesh-follow (modules/follow): it ends on its own result, on
# a STALL — under 1 MiB in 10 min on this unit's own received-bytes counter, the numbers
# spelled once there (Daniel, 2026-09-14: "your definition makes sense") — or on
# FETCH_MAX_S, the ceiling for a trickle that never finishes (Daniel, 2026-09-13: "the
# prefetch can get a longer timeout, say 2h. and yes a 'this fetch timed out' loud
# warning"). The 30-min clock it replaces was sized for a line msa2 does not have: kokoro's
# prefetch took 28 min 59 s of it on 2026-09-13, and the same fetch took 167 s on a faster
# line. A stopped download takes its whole process group with it (the old timeout killed
# only nix-prefetch-docker and left skopeo downloading), holds its recipe with a reason that
# LEADS with the verdict (the old one began with the command list, so the [:300] and [:200]
# cuts dropped "timed out" — [[press-fetch-timeout-unnamed]]), and pages.
FETCH_MAX_S = 2 * 60 * 60


FOLLOW_BIN = os.environ.get("FOLLOW_BIN", "manamesh-follow")


class FetchStopped(ValueError):
    """A download the follow rule stopped — stalled or past its ceiling. A ValueError, so
    every resolver's existing hold path takes it unchanged; its message leads with the
    verdict."""


def run_fetch(cmd: list, what: str) -> subprocess.CompletedProcess:
    """Run one download under manamesh-follow and return it like subprocess.run would — the
    command's own code, stdout, and stderr without the tool's `[follow]` line (the callers
    excerpt stderr's tail for their errors). Every download is recorded in the state file
    under `downloads` — its bytes, time and longest quiet stretch, the receipt that says
    whether the 10-min window is ever cut close. A stopped one raises FetchStopped."""
    fd, report = tempfile.mkstemp(prefix="press-follow-", suffix=".json")
    os.close(fd)
    try:
        p = subprocess.run([FOLLOW_BIN, "--what", what, "--max", str(FETCH_MAX_S),
                            "--report", report, "--", *cmd],
                           capture_output=True, text=True)
        try:
            with open(report) as f:
                rep = json.load(f)
        except (OSError, ValueError):
            rep = None
    finally:
        os.unlink(report)
    if not isinstance(rep, dict) or rep.get("outcome") not in ("done", "stalled", "timed-out"):
        raise ValueError("%s: manamesh-follow left no report (rc=%d): %s"
                         % (what, p.returncode, (p.stderr or "")[-300:]))
    if not isinstance(_state.get("downloads"), list):
        _state["downloads"] = []
    _state["downloads"].append(
        {k: rep.get(k) for k in ("what", "outcome", "seconds", "bytes", "longest_quiet_s",
                                 "stall_s", "unread")})
    print("[update-press]%s %s" % (" [self-test]" if SELF_TEST else "", rep.get("line", "")))
    if rep["outcome"] != "done":
        verdict = str(rep.get("line", "")).split(": ", 1)[-1]   # "download STALLED — …"
        if not SELF_TEST:
            ntfy("update press: %s — %s. That update is held; the press goes on." % (what, verdict))
        raise FetchStopped("%s (%s)" % (verdict, what))
    err = "\n".join(ln for ln in (p.stderr or "").splitlines()
                    if not ln.startswith("[follow] "))
    return subprocess.CompletedProcess(p.args, rep["rc"], p.stdout, err)


def prefetch_image(image: str, digest: str, arch: str,
                   final_name: str, final_tag: str) -> str:
    """nix-prefetch-docker → the fixed-output hash. Fetches by DIGEST and passes the
    FINAL name:tag — both load-bearing: pullImage embeds finalImageName:finalImageTag
    in the archive it hashes, so a prefetch without them hashes different bytes (the
    2026-08-21 first-press red, caught at the gate). The echoed digest is asserted
    back against the requested one."""
    p = run_fetch(
        ["nix-prefetch-docker", "--image-name", image, "--image-digest", digest,
         "--os", "linux", "--arch", arch,
         "--final-image-name", final_name, "--final-image-tag", final_tag,
         "--quiet"],
        "nix-prefetch-docker %s@%s" % (image, digest[:19]))
    if p.returncode != 0:
        raise ValueError("nix-prefetch-docker %s@%s (%s) rc=%d: %s"
                         % (image, digest[:19], arch, p.returncode,
                            (p.stderr or "")[-300:]))

    def field(name):
        m = re.search(r'%s\s*=\s*"([^"]+)"' % name, p.stdout)
        if not m:
            raise ValueError("prefetch output missing %s: %s" % (name, p.stdout[-300:]))
        return m.group(1)
    if field("imageDigest") != digest:
        raise ValueError("prefetch echoed digest %s for requested %s — refusing"
                         % (field("imageDigest"), digest))
    return field("hash")


def forge_current_version() -> str:
    """The forge instance's CURRENT pin, read in forgebee's tree (SIBLING_DIRS), where the
    forge runs since 2026-11-09: its recipe's tag, by the contract both GitLabs' recipes keep
    (parse_recipe). Raises with the reason when it cannot be read — no tree of forgebee in
    this walk, or a recipe that breaks the contract — and resolve_gitlab holds the whole hop
    by name on any unreadable input, so msa2's half never moves without the forge's and the
    pair stays one version (Daniel, 2026-11-13; [[press-reads-forge-pin]])."""
    tree = SIBLING_DIRS.get(FORGE_RECIPE["repo"])
    if not tree:
        raise ValueError("the forge's GitLab pin is unread: this walk has no tree of %s"
                         % FORGE_RECIPE["repo"])
    try:
        with open(os.path.join(tree, FORGE_RECIPE["path"])) as f:
            return recipe_version(parse_recipe(f.read())["finalImageTag"])
    except (OSError, ValueError) as e:
        raise ValueError("the forge's GitLab pin is unread in %s's %s: %s"
                         % (FORGE_RECIPE["repo"], FORGE_RECIPE["path"], e))


def instance_moves(msa2_cur: str, forge_cur: str, target: str) -> dict:
    """Pure: which instances are behind the target (the same-version rule's healing
    half — a previously held forge hop moves alone on the next unheld press)."""
    return {"msa2": _vt(msa2_cur) < _vt(target),
            "forge": _vt(forge_cur) < _vt(target)}


def _write_recipe(full_path: str, tag: str, digest: str, hash_: str):
    """Rewrite via temp + rename — a failed write must never leave a truncated
    recipe (the sops `>`-truncation class)."""
    text = rewrite_recipe(open(full_path).read(), tag, digest, hash_)
    tmp = full_path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, full_path)


def resolve_gitlab(token: str, dry: bool = False):
    """The run's ONE gitlab decision: read BOTH instances' current versions (msa2's
    from the workspace recipe, the forge's from forgebee's tree — `forge_current_version`),
    pick the target from the lower one among the versions nixci's runner
    pairs with and whose own runner GitLab has published (`floor_cap`), plan nixci's
    runner for the same press (`runner_plan`; nixci_runner_write writes it into nixci's
    tree), prefetch everything — and only then write, msa2's recipes in WORK_DIR and the
    forge's in forgebee's tree (all-or-nothing: a failed prefetch leaves every recipe
    untouched). A dry walk reads both pins and names the target, and asks neither the
    runner nor a registry for an image. Each instance behind the target moves
    independently, so a hop held on one side heals on the next unheld press. A version
    kept out is named as `waits` — beside the hop, or as the hold when nothing inside
    is newer. Every exit names its outcome in state (the which-exit rule): hop |
    current | held | dry — and leaves nixci's runner a plan: the version that pairs
    with where GitLab stands after this run, or None with the reason."""
    def held(reason, **extra):
        _state["gitlab"] = {"outcome": "held", "reason": str(reason)[:300], **extra}
        write_state("2-resolve", "gitlab: HELD — %s%s"
                    % (reason, "; " + extra["waits"] if extra.get("waits") else ""))

    def plan(version, why):
        _state["nixci_runner"] = {"target": version, "why": why}

    try:
        srv = parse_recipe(open(os.path.join(WORK_DIR, "app/gitlab/image.nix")).read())
        msa2_cur = recipe_version(srv["finalImageTag"])
        stops = parse_stops(_http_get(UPGRADE_PATH_URL))
        server_avail = hub_versions("gitlab/gitlab-ee", "-ee.0",
                                    r"\d+\.\d+\.\d+-ee\.0")
        forge_cur = forge_current_version()
        base = min((msa2_cur, forge_cur), key=_vt)
        free, reason = pick_target(base, stops, sorted(server_avail))
        if dry:
            _state["gitlab"] = {"outcome": "dry", "current": msa2_cur,
                                "forge_current": forge_cur, "target": free,
                                "moves": instance_moves(msa2_cur, forge_cur, free),
                                "reason": ("would target %s (msa2 %s, forge %s; the runner's "
                                           "floor and the prefetch run only in a real walk)"
                                           % (free, msa2_cur, forge_cur))}
            plan(None, "dry run — nixci's runner is resolved only in a real press")
            write_state("2-resolve", "gitlab (dry): msa2 %s, forge %s, target %s"
                        % (msa2_cur, forge_cur, free))
            return
        runner_avail = hub_versions("gitlab/gitlab-runner", "v", r"v\d+\.\d+\.\d+")
    except Exception as e:  # noqa: BLE001 — every unreadable input is the same hold
        held("inputs unreadable: %s" % e)
        plan(None, "GitLab's inputs unreadable — nothing to pair with")
        return
    runner_versions = sorted(runner_avail)
    # Nothing newer is legal on the path: current, and the running runner is not asked —
    # nixci's runner pairs with the minor GitLab stays on, so a runner patch still moves.
    moves = instance_moves(msa2_cur, forge_cur, free)
    if not moves["msa2"] and not moves["forge"]:
        _state["gitlab"] = {"outcome": "current", "reason": reason,
                            "current": msa2_cur, "forge_current": forge_cur}
        plan(*runner_plan(base, base, None, runner_versions))
        write_state("2-resolve", "gitlab: current — %s (msa2 %s, forge %s)"
                    % (reason, msa2_cur, forge_cur))
        return
    daemon, target = None, free
    try:
        daemon = nixci_runner_version(token)
        if not daemon:
            raise ValueError("no live runner manager reported a version")
        target, reason, waits = floor_cap(base, stops, sorted(server_avail), daemon,
                                          runner_versions)
        plan(*runner_plan(target, free, daemon, runner_versions))
        moves = instance_moves(msa2_cur, forge_cur, target)
        if not moves["msa2"] and not moves["forge"]:
            held("at %s" % base, current=msa2_cur, forge_current=forge_cur,
                 target=target, waits=waits)
            return
        floor_reason = runner_floor(target, daemon)[1]
        srv_info = server_avail[target]
        pin = _pin_tag(srv_info["tag"], srv_info["digest"])
        writes, runner_target = {}, None
        if moves["msa2"]:
            # floor_cap takes only versions whose runner minor is published, so a pick
            # always has one; the raise is the contract's last line, not a path.
            runner_target = pick_runner(target, runner_versions)
            if not runner_target:
                raise ValueError("no gitlab-runner tag published in %d.%d yet"
                                 % _mm(target))
            run_info = runner_avail[runner_target]
            run_pin = _pin_tag(run_info["tag"], run_info["digest"])
            write_state("2-resolve", "gitlab: prefetching %s (amd64)…" % pin)
            writes["app/gitlab/image.nix"] = (
                pin, srv_info["digest"],
                prefetch_image("gitlab/gitlab-ee", srv_info["digest"], "amd64",
                               "gitlab-ee", pin))
            write_state("2-resolve", "gitlab: prefetching runner %s…" % run_pin)
            writes[GITLAB_RUNNER_RECIPE["path"]] = (
                run_pin, run_info["digest"],
                prefetch_image("gitlab/gitlab-runner", run_info["digest"], "amd64",
                               "gitlab-runner", run_pin))
        forge_recipe = None
        if moves["forge"]:
            # The forge's half in forgebee's tree. Where msa2's moves too it is the very
            # image msa2's is — digest, arch, final name and tag, the five a hash is made of —
            # so msa2's hash is its hash, and nothing is downloaded twice.
            twin = moves["msa2"] and FORGE_RECIPE["arch"] == "amd64"
            if not twin:
                write_state("2-resolve", "gitlab: prefetching %s (%s) for the forge…"
                            % (pin, FORGE_RECIPE["arch"]))
            forge_recipe = {
                "path": FORGE_RECIPE["path"], "tag": pin,
                "digest": srv_info["digest"],
                "hash": (writes["app/gitlab/image.nix"][2] if twin else
                         prefetch_image("gitlab/gitlab-ee", srv_info["digest"],
                                        FORGE_RECIPE["arch"], "gitlab-ee", pin))}
    except Exception as e:  # noqa: BLE001 — hold, never cancel the press
        held(e, current=msa2_cur, forge_current=forge_cur, target=target)
        # GitLab stays where it stands this run, so nixci's runner pairs with THAT — or
        # still crosses first at a new major, when the running runner was read.
        plan(*runner_plan(base, free, daemon, runner_versions))
        return
    for path, (t, d, h) in writes.items():
        _write_recipe(os.path.join(WORK_DIR, path), t, d, h)
    if forge_recipe:
        _write_recipe(os.path.join(SIBLING_DIRS[FORGE_RECIPE["repo"]], FORGE_RECIPE["path"]),
                      forge_recipe["tag"], forge_recipe["digest"], forge_recipe["hash"])
    _state["gitlab"] = {
        "outcome": "hop", "current": msa2_cur, "forge_current": forge_cur,
        "target": target, "moves": moves, "runner": runner_target,
        "floor": floor_reason, "waits": waits, "paths": sorted(writes),
        "forge_recipe": forge_recipe}
    write_state("2-resolve", "gitlab: target %s — moves: %s (runner %s; %s)%s"
                % (target,
                   ", ".join(n for n, m in sorted(moves.items()) if m) or "none",
                   runner_target or "unchanged", floor_reason,
                   "; " + waits if waits else ""))


# --- point 2, the WALKER ([[press-recipe-versions]] part 1) and the sidecar's PAIRING ------
# ADR-0075's 2026-09-02 amendment names three homes for a version: flake.lock, a pullImage
# recipe with a declared TRACKED TAG, or a picker where a path rule exists. This is the second
# home's mover. Every recipe that declares `trackedTag` is a customer: the press asks the
# registry which digest that tag points to NOW. Same digest as the recipe's = current. A new
# one IS the version move for a floating tag (upstream chose; the estate follows): read the
# version from the image's own config — the recipe says where (`versionFrom`) — prefetch by
# digest with the final name:tag, rewrite the three pin lines. Any unreadable input HOLDS that
# one recipe by name and the walk continues (the picker's fail-closed-soft rule). Opt-in by
# construction: a recipe with no `trackedTag` is never touched (minecraft, by decision — its
# header; the exact-tag class until part 2, session 32).
#
# The contract's two extra lines live in a `let` ABOVE the pullImage call — its argument set
# is closed at this nixpkgs pin (no `...`), so nothing extra fits inside — and nix never reads
# them: this file and the declared-pin lint do, by the same regex every pin line obeys (one
# attr per line, a literal double-quoted string, exactly once).
#
# The registry read is the plain OCI distribution API: an anonymous bearer token from the
# WWW-Authenticate challenge, a manifest HEAD for the tag's digest, the platform manifest and
# its config blob for the version — one client for Docker Hub, ghcr and quay. The digest the
# recipes hold is the INDEX digest (measured 2026-09-03: postgres:18-alpine's recipe digest ==
# the tag's Docker-Content-Digest), which is what a HEAD on the tag returns and what pullImage
# resolves through `--override-arch`. skopeo was weighed and left out: `skopeo inspect`'s
# Digest is the platform manifest's, not the index's, and a subprocess cannot be stubbed the
# way every other fetch in this file is.
#
# A major-bounded tag (`18-alpine`, `18` — postgres, whose major is a dump-and-restore by
# mechanism) keeps refreshing INSIDE its major and REPORTS its successor in the receipt the
# moment `19-alpine` exists — never a hold, which would freeze patches for as long as a newer
# major existed (Daniel, 2026-09-03: the runbook is triggered by a receipt line, not by luck).
#
# A major-bounded tag WITH the `majors = "hop"` rider (nextcloud's `<N>-fpm` — the path-ruled
# picker's second customer, ADR-0075's 2026-08-21 amendment, [[nextcloud-major-picker]],
# session 26) HOPS instead: the press `<N+1>-fpm` exists, the walk takes it as the tracked
# tag — the version from the new image's env, the three pin lines AND the `trackedTag` line
# rewritten in one write, the receipt naming the hop. Nextcloud forbids skipping a major (its
# entrypoint refuses a two-major jump before it touches data) and the rule holds by
# construction: `successor_tag` computes exactly N+1, so N+2 takes a second press and is never
# asked about; an unreadable successor probe HOLDS the recipe by name (the picker's
# fail-closed-soft rule — the no-rider class only warns, because for postgres the probe decides
# nothing). The merge backstop is ci/nextcloud-upgrade-ticket.sh (a hand MR cannot skip
# either); the switch-side door stays unbuilt — a press landing is stage-only, so `occ upgrade`
# runs at boot with no switch in flight ([[nextcloud-upgrade-rollback-door]]'s answer).
#
# A release-LINE tag WITH the `majors = "line"` rider (authentik's `2026.8` — the path-ruled
# picker's third customer, [[press-release-lines]]) walks its line like any floating tag and
# moves to the NEXT line only from the newest patch of its own: upstream's rule
# (`upgrade.mdx` — the newest patch of each line, then the next line, never a skip), and the
# image refuses a skipped line at start. Lines are READ from the tag list, never computed —
# Authentik's are not arithmetic (2025.12 → 2026.2 → 2026.5 → 2026.8) — and `pick_line` takes
# the SMALLEST listed line above the tracked one, only when the recipe already holds the
# digest its line's tag points to and no newer patch of the line is tagged; otherwise the
# press takes the patch and the receipt says the hop waits. One step per press either way.
# The hop's target must carry a released version at or above the running one — never a
# pre-release, never backwards (`line_target_refusal`); an unreadable tag list holds the
# recipe by name, like every other input. The merge backstop is
# ci/authentik-upgrade-ticket.sh (no hand MR moves the recipe backwards or its trackedTag
# line apart from its pin).

REGISTRY_ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json"])


RECIPE_DIRS = ("app", "modules")


SIDECAR_RECIPE = "modules/netbird-sidecar-image.nix"


def registry_split(image: str) -> tuple:
    """'nginx' → ('registry-1.docker.io', 'library/nginx'); 'factoriotools/factorio' → the
    Hub too; 'ghcr.io/felddy/foundryvtt' → ('ghcr.io', 'felddy/foundryvtt'); an explicit
    docker.io prefix → the Hub's registry host. Pure."""
    parts = image.split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        host, repo = parts[0], "/".join(parts[1:])
        if host in ("docker.io", "index.docker.io"):
            host = "registry-1.docker.io"
    else:
        host, repo = "registry-1.docker.io", image
    if host == "registry-1.docker.io" and "/" not in repo:
        repo = "library/" + repo
    return (host, repo)


def parse_challenge(header: str) -> dict:
    """`Bearer realm="…",service="…",scope="…"` → {realm, service, scope}. Pure."""
    if not header.lower().startswith("bearer "):
        raise ValueError("no Bearer challenge in %r" % header[:80])
    return dict(re.findall(r'(\w+)="([^"]*)"', header))


class Registry:
    """One image's registry, anonymous pull scope. Every read raises on anything but a
    clean answer — the walker turns that into a hold by name."""
    def __init__(self, image: str):
        self.host, self.repo = registry_split(image)
        self.token = None

    def _open(self, path: str, accept: str = None, head: bool = False):
        url = "https://%s/v2/%s/%s" % (self.host, self.repo, path)
        for attempt in (1, 2):
            req = urllib.request.Request(url, method="HEAD" if head else "GET")
            if accept:
                req.add_header("Accept", accept)
            if self.token:
                req.add_header("Authorization", "Bearer " + self.token)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 1 and not self.token:
                    ch = parse_challenge(e.headers.get("WWW-Authenticate", "") or "")
                    q = urllib.parse.urlencode(
                        {k: v for k, v in ch.items() if k != "realm"})
                    tok = json.loads(_http_get("%s?%s" % (ch["realm"], q)))
                    self.token = tok.get("token") or tok.get("access_token")
                    if not self.token:
                        raise ValueError("token endpoint %s returned no token" % ch["realm"])
                    continue
                raise
        raise ValueError("registry %s: no answer after the token round" % self.host)

    def tag_digest(self, tag: str) -> str:
        """The digest the tag points to NOW — the index for a multi-arch tag (what the
        recipes hold) — by HEAD, which Docker Hub does not count as a pull."""
        try:
            headers, _ = self._open("manifests/" + tag, REGISTRY_ACCEPT, head=True)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise ValueError("%s:%s not found on %s — tracked tag gone?"
                                 % (self.repo, tag, self.host)) from None
            raise
        d = {k.lower(): v for k, v in headers.items()}.get("docker-content-digest", "")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", d):
            raise ValueError("no Docker-Content-Digest for %s:%s" % (self.repo, tag))
        return d

    def tag_exists(self, tag: str):
        """True / False — or the ERROR STRING when the probe itself failed: a successor
        check that could not look must say so, never read as 'absent' (the rollup rule)."""
        try:
            self._open("manifests/" + tag, REGISTRY_ACCEPT, head=True)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            return "HTTP %d" % e.code
        except Exception as e:  # noqa: BLE001 — the probe's own failure, named
            return str(e)[:80]

    def config(self, digest: str, arch: str) -> dict:
        """The linux/<arch> image's config blob (Env, Labels) behind an index or a plain
        manifest — the same bytes pullImage will store, by content address."""
        _, body = self._open("manifests/" + digest, REGISTRY_ACCEPT)
        man = json.loads(body)
        if "manifests" in man:  # an index: pick the one platform manifest
            hits = [m for m in man["manifests"]
                    if (m.get("platform") or {}).get("os") == "linux"
                    and (m.get("platform") or {}).get("architecture") == arch]
            if len(hits) != 1:
                raise ValueError("index %s has %d linux/%s manifests"
                                 % (digest[:19], len(hits), arch))
            _, body = self._open("manifests/" + hits[0]["digest"], REGISTRY_ACCEPT)
            man = json.loads(body)
        cfg = (man.get("config") or {}).get("digest")
        if not cfg:
            raise ValueError("manifest %s carries no config digest" % digest[:19])
        _, body = self._open("blobs/" + cfg)
        return json.loads(body)

    def tags(self, max_pages: int = 20) -> list:
        """Every tag the registry lists — ALL pages (the Link header's rel="next"; Docker
        Hub cuts at 1000 and sorts lexically, so the newest release sits on a later page —
        measured 2026-09-03 on kestra/kestra: 1081 tags, two pages), or raise: a truncated
        list would make the highest version tag look absent."""
        out, query, pages = [], "?n=1000", 0
        while True:
            headers, body = self._open("tags/list" + query)
            pages += 1
            out += json.loads(body).get("tags") or []
            link = {k.lower(): v for k, v in headers.items()}.get("link", "")
            m = re.search(r'<([^>]+)>\s*;\s*rel="next"', link)
            if not m:
                return out
            if pages >= max_pages:
                raise ValueError("%s lists more than %d pages of tags — not walking further"
                                 % (self.repo, max_pages))
            nxt = m.group(1)
            query = nxt[nxt.index("tags/list") + len("tags/list"):] if "tags/list" in nxt else nxt


def raw_version(config: dict, route: tuple) -> str:
    """The version string exactly as the image's own metadata spells it, by the recipe's
    route — ('env', 'NGINX_VERSION') from Config.Env or ('label',
    'org.opencontainers.image.version') from Config.Labels; "" when absent. Pure."""
    kind, key = route
    cfg = config.get("config") or {}
    if kind == "env":
        vals = [e.partition("=")[2] for e in (cfg.get("Env") or [])
                if e.startswith(key + "=")]
        return vals[0] if vals else ""
    if kind == "label":
        return (cfg.get("Labels") or {}).get(key) or ""
    raise ValueError("unknown versionFrom route %r" % kind)


def image_version(config: dict, route: tuple) -> str:
    """The version string the image's own metadata carries (`raw_version`), reduced to its
    leading numeric run (Debian's `PG_VERSION=18.6-1.pgdg13+2` → `18.6`; a `v` prefix
    dropped). Anything else raises and the recipe holds by name: the label is what makes a
    pin READABLE, and a pin whose version nobody could read is the state lane 2 was migrated
    out of. Pure."""
    kind, key = route
    raw = raw_version(config, route)
    m = re.match(r"v?(\d+(?:\.\d+)+)", raw)
    if not m:
        raise ValueError("version unreadable via %s:%s (got %r)" % (kind, key, raw[:40]))
    return m.group(1)


def config_drift(old: dict, new: dict) -> list:
    """The keys of the image config (everything but Env) whose value changed between two
    config blobs — the pre-check for a recipe that RESTATES its base's config (nextcloud,
    ADR-0075 §Config overlay, gate tooth `checks.nextcloud-image-config-parity`): a drift
    here would red the gate on the press's OWN MR and pause every deploy for a one-recipe
    cause, so the recipe holds by name instead and the press proceeds. Pure."""
    o = {k: v for k, v in (old.get("config") or {}).items() if k != "Env"}
    n = {k: v for k, v in (new.get("config") or {}).items() if k != "Env"}
    return sorted(k for k in set(o) | set(n) if o.get(k) != n.get(k))


CALL_RE = re.compile(r'^[^#\n]*dockerTools\.pullImage\s*\{', re.M)


def split_recipes(text: str) -> list:
    """A recipe file holds ONE OR MORE pullImage calls (the ytqueue pair file holds two —
    Daniel's call, 2026-09-01: the major-match invariant is the file's reason). Cut the text
    at every call: parts[0] is everything before the first call, parts[k] runs from call k to
    the next. Recipe k's PIN lines are in parts[k]; its CONTRACT lines (the `let` above the
    call) are in parts[k-1]. The two line families share no field name, so each part parses
    its own. A call named in a comment never cuts (every header names the mold). Pure."""
    cuts = [m.start() for m in CALL_RE.finditer(text)]
    if not cuts:
        raise ValueError("no dockerTools.pullImage call")
    return [text[:cuts[0]]] + [text[a:b] for a, b in zip(cuts, cuts[1:] + [len(text)])]


TRACK_FIELDS = ("trackedTag", "versionFrom", "lockstep", "landingBar", "baseConfig",
                "majors")
# A release line's floating tag: numeric runs joined by dots (`2026.8`) — its patches carry one
# run more (`2026.8.3`), and a pre-release (`2026.8.0-rc5`) is neither by construction.
LINE_TAG_RE = re.compile(r"\d+(?:\.\d+)+")


def parse_tracking(text: str):
    """The walker's contract lines, or None when the recipe declares no tracked tag (the
    opt-out — minecraft). `trackedTag` is a NAME (`alpine`, `18-alpine`, `stable` — the
    floating class, part 1) or a SHAPE with one `*` per numeric run (`v*.*.*`, `*.*.*` — the
    version-tag class, part 2). `versionFrom` is `env:<NAME>` / `label:<key>` for a name and
    exactly `tag` for a shape. Optional, exactly once when present: `lockstep = "<path>"`
    (a file carrying one literal `image:label@digest` copy, moved in the same commit or the
    recipe holds), `landingBar = "<gatus key>"` (a row that must produce a fresh green after
    the landing — ADR-0065's landing bar), `baseConfig = "restated"` (hold on any non-Env
    drift of the base's config), `majors = "hop"` (a major-bounded NAME tag hops to its
    successor the press it exists — nextcloud; refused on a shape or a floating name, which
    have no successor to hop to) or `majors = "line"` (a release-LINE name tag, numeric runs
    joined by dots, moves to the next listed line from its own newest patch — authentik;
    refused on anything else, whose next line cannot be read from its tags)."""
    f = {}
    for field in TRACK_FIELDS:
        m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
        if len(m) > 1:
            raise ValueError("recipe %s: %d matches (want at most 1)" % (field, len(m)))
        f[field] = m[0] if m else None
    if f["trackedTag"] is None:
        return None
    if f["versionFrom"] is None:
        raise ValueError("recipe trackedTag without versionFrom")
    shape = "*" in f["trackedTag"]
    if shape:
        shape_version_atoms(f["trackedTag"])  # one run of numbers holds every *, or raise
    kind, _, key = f["versionFrom"].partition(":")
    if shape and f["versionFrom"] != "tag":
        raise ValueError('recipe trackedTag %r is a shape — versionFrom must be "tag"'
                         % f["trackedTag"])
    if not shape and (kind not in ("env", "label") or not key):
        raise ValueError("recipe versionFrom %r: want env:<NAME> or label:<key>"
                         % f["versionFrom"])
    if f["baseConfig"] not in (None, "restated"):
        raise ValueError('recipe baseConfig %r: want "restated"' % f["baseConfig"])
    if f["majors"] not in (None, "hop", "line"):
        raise ValueError('recipe majors %r: want "hop" or "line"' % f["majors"])
    if f["majors"] == "hop" and (shape or successor_tag(f["trackedTag"]) is None):
        raise ValueError('recipe majors = "hop" needs a major-bounded name tag (`34-fpm`), '
                         'got %r' % f["trackedTag"])
    if f["majors"] == "line" and not LINE_TAG_RE.fullmatch(f["trackedTag"]):
        raise ValueError('recipe majors = "line" needs a release-line name tag (`2026.8`), '
                         'got %r' % f["trackedTag"])
    return {"tag": f["trackedTag"], "route": ("tag", "") if shape else (kind, key),
            "lockstep": f["lockstep"], "bar": f["landingBar"],
            "base_config": f["baseConfig"], "majors": f["majors"]}


def _recipe_attr(text: str, field: str, default: str = None) -> str:
    m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
    if len(m) == 1:
        return m[0]
    if not m and default is not None:
        return default
    raise ValueError("recipe %s: %d matches (want exactly 1)" % (field, len(m)))


def recipe_label(tag: str) -> str:
    """finalImageTag minus its `-<digest12>` pin suffix: `1.31.3-alpine-4a73073bd557` →
    `1.31.3-alpine`. Pure."""
    m = re.fullmatch(r"(.+)-[0-9a-f]{12}", tag)
    if not m:
        raise ValueError("finalImageTag %r carries no -<digest12> suffix" % tag)
    return m.group(1)


def next_label(current: str, version: str) -> str:
    """The new label keeps the old label's PREFIX and SUFFIX, so the shape a recipe chose
    survives every move without a table: `1.31.3-alpine` + 1.31.5 → `1.31.5-alpine`;
    `2.0.77-stable` → `2.0.78-stable`; `v1.3.33` + 1.3.37 → `v1.3.37` (the `v` is the
    label's, not the vendor's — lk-jwt's tags carry none, its label does). Pure."""
    m = re.match(r"(v?)\d+(?:\.\d+)*", current)
    if not m:
        raise ValueError("label %r does not start with a version" % current)
    return m.group(1) + version + current[m.end():]


def successor_tag(tracked: str):
    """A major-bounded tag's successor to probe: `18-alpine` → `19-alpine`, `18` → `19`,
    `34-fpm` → `35-fpm`; a floating name (`alpine`, `latest`, `stable`, `release`) has
    none. Pure."""
    m = re.fullmatch(r"(\d+)(-.*)?", tracked)
    return "%d%s" % (int(m.group(1)) + 1, m.group(2) or "") if m else None


def pick_major(tracked: str, exists) -> tuple:
    """The nextcloud path rule, pure ([[nextcloud-major-picker]]): ONE major per press,
    never a skip. `exists(tag)` is the registry probe (True / False / the error string —
    `Registry.tag_exists`'s contract). Returns (tag, hop): the successor and `"34 → 35"`
    when it exists; the tracked tag and None when it does not. N+2 is never asked about —
    a skip cannot be proposed, only taken twice. An unreadable probe raises: a picker whose
    input is unknown holds by name (the rollup rule — what it could not look at is not a
    state it learned)."""
    succ = successor_tag(tracked)
    if succ is None:
        raise ValueError('majors = "hop" on %r, which has no successor' % tracked)
    seen = exists(succ)
    if seen is True:
        return (succ, "%s → %s" % (tracked.split("-")[0], succ.split("-")[0]))
    if seen is False:
        return (tracked, None)
    raise ValueError("successor probe %s failed: %s — the hop decision is unknown"
                     % (succ, seen))


def pick_line(tracked: str, tags: list, current: str, on_tag: bool) -> tuple:
    """The release-line rule, pure ([[press-release-lines]]): the newest patch of the line
    first, then the next line, never a skip — Authentik's upgrade path (upstream's
    `upgrade.mdx`), whose image refuses a skipped line at start. `tracked` is the line's
    floating tag (`2026.8`), `tags` the registry's whole list, `current` the recipe's label
    (`2026.8.3`), `on_tag` whether the recipe already holds the digest the line's tag points
    to now. Returns (tag, hop, pending):
      - the next line, `"2026.8 → 2026.11"`, None — the recipe is on its line's newest patch
        (it holds the tag's digest AND no newer `2026.8.P` is tagged) and a line above is
        listed: the SMALLEST such line, so a skip cannot be proposed, only taken twice;
      - the tracked tag, None, a note — a line above is listed but the patch comes first:
        the tag moved (this press takes the patch), or it lags a newer patch tag (the hop
        waits for the vendor to move it);
      - the tracked tag, None, None — no line above.
    Lines are READ from the list, never computed: Authentik's are not arithmetic (2025.12 →
    2026.2 → 2026.5 → 2026.8). A line has the tracked tag's shape (`*.*`), a patch one run
    more (`2026.8.*`); a pre-release (`2026.11.0-rc1`) is neither. The patch count is read
    only when a hop is in question. A recipe whose version is not in its line, or sits
    above every listed patch, raises: what the rule cannot place holds, never a guess."""
    if not LINE_TAG_RE.fullmatch(tracked):
        raise ValueError('majors = "line" on %r, which is not a release-line tag' % tracked)
    line = tuple(int(x) for x in tracked.split("."))
    rx = shape_re(re.sub(r"\d+", "*", tracked))
    above = sorted(t for t in (tuple(int(g) for g in m.groups())
                               for tg in tags for m in [rx.fullmatch(tg)] if m) if t > line)
    if not above:
        return (tracked, None, None)
    nxt = ".".join(str(x) for x in above[0])
    have = _loose_tuple(current)
    if not have or len(have) != len(line) + 1 or have[:len(line)] != line:
        raise ValueError("the recipe's %s is not a patch of line %s — the hop decision is "
                         "unknown" % (current, tracked))
    patch_rx = shape_re(tracked + ".*")
    patches = [int(m.group(1)) for tg in tags for m in [patch_rx.fullmatch(tg)] if m]
    newest = line + (max(patches),) if patches else None
    if newest is None or have > newest:
        raise ValueError("the recipe's %s is above every listed %s.* tag — the hop decision "
                         "is unknown" % (current, tracked))
    if not on_tag:
        return (tracked, None, "line %s is out — the newest %s patch comes first"
                % (nxt, tracked))
    if have < newest:
        return (tracked, None, "line %s is out — %s is tagged but %s still points at %s; "
                "the hop waits for it" % (nxt, ".".join(map(str, newest)), tracked, current))
    return (nxt, "%s → %s" % (tracked, nxt), None)


def line_target_refusal(version: str, raw: str, current: str):
    """Why a move under the line rule must not be taken, or None — pure. `version` is the
    target's version as the walker reads it (`image_version`), `raw` the same metadata as
    spelled (`raw_version`, where a pre-release suffix survives), `current` the recipe's
    label. Never a pre-release (the reduction to the numeric run would hide one), never
    backwards: an older image only warns on a newer database, so a move down is a restore,
    never a press."""
    if PRERELEASE_RE.search(raw or ""):
        return "the target carries a pre-release version (%r) — never taken" % raw[:40]
    have, want = _loose_tuple(current), _loose_tuple(version)
    if have is None or want is None:
        return "the versions %r → %r cannot be compared — never taken" % (current, version)
    if want < have:
        return ("the target %s is older than the running %s — never backwards; the way back "
                "is a restore" % (version, current))
    return None


def rewrite_tracked(text: str, old: str, new: str) -> str:
    """The contract's `trackedTag = "<old>";` line moved to the successor — exactly one
    line, or refuse (the pin-line rule, applied to the one contract line a major hop
    moves). Pure."""
    pat = re.compile(r'^(\s*trackedTag\s*=\s*")%s(";)' % re.escape(old), re.M)
    text, n = pat.subn(lambda m: m.group(1) + new + m.group(2), text)
    if n != 1:
        raise ValueError("trackedTag %r: %d replacements (want exactly 1)" % (old, n))
    return text


def shape_re(shape: str):
    """`v*.*.*` → a regex with one group per numeric run, matched IN FULL. Pure."""
    if "*" not in shape:
        raise ValueError("tag shape %r has no *" % shape)
    return re.compile("".join(r"(\d+)" if c == "*" else re.escape(c) for c in shape))


# A shape's VERSION is its one dotted run of numbers that holds every `*`, its fixed numbers
# included ([[press-shape-literal-runs]]): `6.*.*` reads Font Awesome's 6.7.2 as 6.7.2 — the
# stars alone read it as 7.2, which named another major and kept every 7.x out of the newer-tag
# warning (measured 2026-12-01); `v*.*.*` and `*.*.*-slim` read their stars as they always did;
# `v2.0.0-alpha.*` reads its pre-release number alone, the one run its star stands in. A shape
# whose stars sit in two runs (`*.*-r*`), or with a star that touches a digit or another star
# (`v1*`), has no one version to read, and is refused.
SHAPE_RUN_RE = re.compile(r"(?:\*|\d+)(?:\.(?:\*|\d+))*")


def shape_version_atoms(shape: str) -> list:
    """The dotted run of numbers in `shape` that holds every `*`, split at its dots:
    `6.*.*` → ['6', '*', '*'], `v*.*.*` → ['*', '*', '*'], `v2.0.0-alpha.*` → ['*']. Raises
    on a shape with no `*`, a star that touches a digit or another star, or stars in more
    than one run. Pure."""
    if "*" not in shape:
        raise ValueError("tag shape %r has no *" % shape)
    if re.search(r"\d\*|\*\d|\*\*", shape):
        raise ValueError("tag shape %r: a * touches a digit or another * — a * stands for a "
                         "whole run of digits" % shape)
    runs = [m.group() for m in SHAPE_RUN_RE.finditer(shape) if "*" in m.group()]
    if len(runs) != 1:
        raise ValueError("tag shape %r: its *s sit in %d runs of numbers — a shape's version "
                         "is the one dotted run that holds them all" % (shape, len(runs)))
    return runs[0].split(".")


def shape_tag(shape: str, version: str) -> str:
    """The tag a version makes under a shape — the shape's one run of numbers replaced by the
    version: `6.*.*` + 6.7.2 → `6.7.2`, `v2.0.0-alpha.*` + 2 → `v2.0.0-alpha.2`. The pin lint
    runs the press's reading backwards with it: an attr is a version the press writes only if
    the tag it makes matches the shape and `pick_version_tag` reads the attr back. Pure."""
    shape_version_atoms(shape)
    run = next(m for m in SHAPE_RUN_RE.finditer(shape) if "*" in m.group())
    return shape[:run.start()] + version + shape[run.end():]


PRERELEASE_RE = re.compile(
    r"(?<![a-z])(rc|alpha|beta|dev|nightly|snapshot|pre|canary|edge|test)", re.I)


LOOSE_VERSION_RE = re.compile(r"\d+(?:\.\d+)+")


def _loose_tuple(tag: str):
    m = LOOSE_VERSION_RE.search(tag)
    return tuple(int(x) for x in m.group().split(".")) if m else None


def pick_version_tag(tags: list, shape: str) -> tuple:
    """The version-tag class's pick: among the tags matching the recipe's shape IN FULL,
    the highest by numeric tuple — nothing else is read into a tag (a pre-release
    `v2.0.0-rc14`, a variant `-no-plugins`, a platform `-amd64` all fail the full match by
    construction; the same list always gives the same answer, page order is irrelevant).
    Returns (tag, version, outside): `version` is the tag's WHOLE version, the shape's one
    dotted run of numbers with its fixed numbers in it (`shape_version_atoms`) — `6.*.*`
    gives 6.7.2, never 7.2 — and `outside` names up to three tags that do NOT match
    the shape yet carry a NEWER version of the SAME arity (pre-release words excluded) — the
    receipt's warning for a vendor that changed its tag scheme (a `v` dropped, a suffix
    added), which would otherwise read "current" forever, and for a newer major beyond a
    shape's fixed number (Font Awesome's 7.x beside `6.*.*`). A different arity is a different
    scheme living beside ours, not a newer version: mautrix publishes `v26.08` as an alias of
    `v0.2608.0` (same digest, measured 2026-09-03) and it must not nag every receipt. Zero
    matches raises: a scheme change is a hold, never a wrong pick. Pure."""
    rx, atoms = shape_re(shape), shape_version_atoms(shape)
    hits = []
    for tg in tags:
        m = rx.fullmatch(tg)
        if m:
            stars = iter(m.groups())
            hits.append((tuple(int(next(stars)) if a == "*" else int(a) for a in atoms), tg))
    if not hits:
        raise ValueError("no tag matches shape %s (%d tags listed)" % (shape, len(tags)))
    best, tag = max(hits)
    outside = [tg for tg in tags if not rx.fullmatch(tg) and not PRERELEASE_RE.search(tg)
               and len(_loose_tuple(tg) or ()) == len(best) and _loose_tuple(tg) > best]
    outside = sorted(set(outside), key=_loose_tuple, reverse=True)[:3]
    return (tag, ".".join(str(x) for x in best), outside)


def lockstep_rewrite(text: str, old_ref: str, new_ref: str) -> str:
    """The one literal copy a lockstep file carries (`image:label@digest`, e.g. the gate
    job's kestra image) moved to the new pin — exactly one occurrence, or the recipe holds:
    a copy the lint reds on drift is moved in the same commit or not at all. Pure."""
    n = text.count(old_ref)
    if n != 1:
        raise ValueError("lockstep copy %s found %d times (want exactly 1)" % (old_ref, n))
    return text.replace(old_ref, new_ref)


def find_recipes(root: str) -> list:
    """Every pullImage recipe FILE under app/ and modules/ (relative paths, sorted) — the
    same grep the goal's Briefing counts with (`imageDigest = `); a file may hold several."""
    out = []
    for d in RECIPE_DIRS:
        for dirpath, _, files in os.walk(os.path.join(root, d)):
            for f in files:
                if not f.endswith(".nix"):
                    continue
                full = os.path.join(dirpath, f)
                try:
                    text = open(full).read()
                except OSError:
                    continue
                if re.search(r'^\s*imageDigest\s*=', text, re.M):
                    out.append(os.path.relpath(full, root))
    return sorted(out)


def _write_text(full_path: str, text: str):
    """temp + rename — a failed write must never leave a truncated file."""
    tmp = full_path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, full_path)


def _write_block(full_path: str, k: int, tag: str, digest: str, hash_: str,
                 tracked: tuple = None):
    """Rewrite recipe k's three pin lines inside a one-or-many recipe file — and, on a
    major hop, its `trackedTag` line in the `let` above the call (parts[k-1]) — re-read so
    an earlier block's write in the same walk is never clobbered."""
    parts = split_recipes(open(full_path).read())
    parts[k] = rewrite_recipe(parts[k], tag, digest, hash_)
    if tracked:
        parts[k - 1] = rewrite_tracked(parts[k - 1], *tracked)
    _write_text(full_path, "".join(parts))


def resolve_recipes(dry: bool = False) -> list:
    """The walk. Returns the paths it rewrote (a lockstep file beside its recipe); every
    recipe's exit is recorded in _state['recipes'][key] as moved | current | held | dry (the
    which-exit rule) — key = the path, or `path#name` in a file that holds several recipes
    (the ytqueue pair) — with a bounded tag's successor, a shape's newer-looking outsiders,
    its lockstep file and its landing bar beside it."""
    out, wrote = {}, []
    for path in find_recipes(WORK_DIR):
        full = os.path.join(WORK_DIR, path)
        try:
            parts = split_recipes(open(full).read())
        except Exception as e:  # noqa: BLE001 — an unparsable FILE holds by its name
            out[path] = {"name": os.path.basename(path), "file": path, "outcome": "held",
                         "reason": str(e)[:300]}
            write_state("2-resolve", "recipes: %s HELD — %s" % (path, str(e)[:200]))
            continue
        many = len(parts) > 2
        for k in range(1, len(parts)):
            name, key = os.path.basename(path), path
            try:
                track = parse_tracking(parts[k - 1])
                if track is None:
                    continue  # opt-out by construction
                rec = parse_recipe(parts[k])
                name = _recipe_attr(parts[k], "finalImageName")
                key = "%s#%s" % (path, name) if many else path
                arch = _recipe_attr(parts[k], "arch", "amd64")
                image, cur_digest = rec["imageName"], rec["imageDigest"]
                cur_label = recipe_label(rec["finalImageTag"])
                reg = Registry(image)
                row = {"name": name, "current": cur_label, "file": path}
                if track["bar"]:
                    row["bar"] = track["bar"]
                if track["route"][0] == "tag":
                    tag, version, outside = pick_version_tag(reg.tags(), track["tag"])
                    if outside:
                        row["outside"] = ("newer-looking tag(s) outside shape %s: %s"
                                          % (track["tag"], ", ".join(outside)))
                else:
                    tag, version = track["tag"], None
                    succ = successor_tag(tag)
                    if track["majors"] == "line":
                        # the tag's digest and the whole tag list, read first: either one
                        # unreadable holds this recipe by name
                        on_tag = reg.tag_digest(tag) == cur_digest
                        tag, hop, pending = pick_line(tag, reg.tags(), cur_label, on_tag)
                        if hop:
                            row["line_hop"] = hop
                        if pending:
                            row["line_pending"] = pending
                    elif succ and track["majors"] == "hop":
                        tag, hop = pick_major(tag, reg.tag_exists)  # unreadable → hold
                        if hop:
                            row["major_hop"] = hop
                    elif succ:
                        seen = reg.tag_exists(succ)
                        if seen is True:
                            row["successor"] = ("%s:%s exists — this tag stays inside its "
                                                "major by mechanism; the major hop is the "
                                                "runbook's" % (image, succ))
                        elif seen is not False:
                            row["successor"] = "successor probe %s failed: %s" % (succ, seen)
                row["tracked"] = "%s:%s" % (image, tag)
                digest = reg.tag_digest(tag)
                if digest == cur_digest:
                    out[key] = {**row, "outcome": "current"}
                    continue
                cfg = None
                if version is None:
                    cfg = reg.config(digest, arch)
                    version = image_version(cfg, track["route"])
                if track["majors"] == "line":
                    why = line_target_refusal(version, raw_version(cfg, track["route"]),
                                              cur_label)
                    if why:
                        raise ValueError("%s:%s — %s" % (image, tag, why))
                if track["base_config"]:
                    drift = config_drift(reg.config(cur_digest, arch),
                                         cfg or reg.config(digest, arch))
                    if drift:
                        raise ValueError("base config drifted (%s) — restate the config in "
                                         "%s; the parity check is the tooth"
                                         % (", ".join(drift), path))
                label = next_label(cur_label, version)
                pin = _pin_tag(label, digest)
                row.update({"target": label, "digest": digest})
                ls_text = ls_full = None
                if track["lockstep"]:
                    ls_full = os.path.join(WORK_DIR, track["lockstep"])
                    ls_text = lockstep_rewrite(open(ls_full).read(),
                                               "%s:%s@%s" % (image, cur_label, cur_digest),
                                               "%s:%s@%s" % (image, label, digest))
                    row["lockstep"] = track["lockstep"]
                if dry:
                    out[key] = {**row, "outcome": "dry"}
                    continue
                write_state("2-resolve", "recipes: %s %s → %s — prefetching…"
                            % (name, cur_label, label))
                h = prefetch_image(image, digest, arch, name, pin)
                _write_block(full, k, pin, digest, h,
                             tracked=(track["tag"], tag)
                             if row.get("major_hop") or row.get("line_hop") else None)
                if ls_text is not None:
                    _write_text(ls_full, ls_text)
                    wrote.append(track["lockstep"])
                wrote.append(path)
                out[key] = {**row, "outcome": "moved"}
            except Exception as e:  # noqa: BLE001 — every unreadable input holds THIS recipe by name
                out[key] = {"name": name, "file": path, "outcome": "held",
                            "reason": str(e)[:300]}
                write_state("2-resolve", "recipes: %s HELD — %s" % (name, str(e)[:200]))
    _state["recipes"] = out
    return sorted(set(wrote))


# --- point 2, the image-line homes ([[press-recipe-versions]] part 3) ----------------
# The YAML/TOML homes — CI job images, the runner config's floor images, the Kestra flows'
# task images — are digests the walker rewrites IN PLACE: no recipe, no prefetch (nothing is
# hashed; the runner and the exec sandbox pull by digest). A line opts in with a MARKER in its
# trailing comment, one of three words, each naming where that line's version lives:
#   # tracked: <tag|shape>   the registry — THIS walk moves it (a name tag re-resolved, or
#                            the highest full match of a shape, exactly the recipe classes)
#   # lockstep: <recipe>     a recipe's literal copy — moved WITH the recipe by
#                            `lockstep_rewrite`; the lint holds the copy to the recipe
#   # loaded: <recipe>       a store-built image's FIXED tag, re-pointed by the loader
#                            (hosts/msa2/ci-images.nix) — moves with nixpkgs, never here
#   # held: <reason>         a line a NAMED mechanism limit stops from moving — never
#                            resolved, but named HELD with its reason in every receipt, so
#                            the gap stays visible (the gate's own image under nixci's
#                            image-seeded /nix volume, 2026-09-04 — [[gate-image-nix-cache]])
# The declared-pin lint (ci/declared-pin-lint.py) imports THIS parser and THIS scan set, so
# "every image line is declared" (the lint) and "every declared line moves" (the walk) are
# one enumeration — parser and trigger are one capability
# (a parser and its trigger changed together).
# The GitLab CI files among them are the homes where a job's `services:` list carries images
# too — a scratch database beside a job (the gate's authentik-walk, [[authentik-walk-in-gate]]).
# One form is read there, `- name: <image>` with its marker on that line; any other form is a
# refusal by name, so no service can sit where the lint does not look.
CI_HOMES = ("ci/*.yml", ".gitlab-ci.yml", "sites/*/.gitlab-ci.yml", "app/*/.gitlab-ci.yml")


IMAGE_HOMES = CI_HOMES + ("app/gitlab-runner/config.toml", "app/kestra-flows/*.yaml",
                          "app/*/compose.yaml")


SERVICES_RE = re.compile(r"^(?P<indent>\s*)services:(?P<rest>.*)$")


SERVICE_ITEM_RE = re.compile(r"^(?P<indent>\s*)-\s+(?P<body>.*)$")


SERVICE_FORM = ("a service is written `- name: <image>:<tag>@<digest>` with its marker on that "
                "line — the one form the declared-pin lint reads")


MARKER_WORDS = ("tracked", "lockstep", "loaded", "held")


MARKER_RE = re.compile(r"#\s*(%s):\s*(.*)$" % "|".join(MARKER_WORDS))


IMAGE_REF_RE = re.compile(
    r"^(?P<image>[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*)"
    r"(?::(?P<tag>[A-Za-z0-9_][A-Za-z0-9._-]{0,127}))?"
    r"(?:@(?P<digest>sha256:[0-9a-f]{64}))?$")


YAML_KEY_RE = re.compile(r"^(?P<indent>\s*)(?P<key>image|containerImage|name):(?P<rest>.*)$")


TOML_KEY_RE = re.compile(r'^(?P<indent>\s*)image\s*=\s*"(?P<value>[^"]*)"(?P<rest>.*)$')


def parse_image_line(line: str, toml: bool = False):
    """One line of a YAML or TOML home → None when it carries no image key, else a dict:
    `key`, `indent`, `value` (the raw reference text), `empty` (a valueless `image:` — the
    block form's opener), `interp` (a `${…}` value — compose's interpolation, never a
    reference), `image`/`tag`/`digest` (parsed, or `error` naming why not), `marker`
    ((word, value) or None — two words is an `error`). A comment line never parses; a TOML
    file reads `image = "…"` alone (a runner's `name = "…"` is a runner, not an image). Pure."""
    if line.lstrip().startswith("#"):
        return None
    if toml:
        m = TOML_KEY_RE.match(line)
        if not m:
            return None
        key, value, rest = "image", m.group("value"), m.group("rest")
    else:
        m = YAML_KEY_RE.match(line)
        if not m:
            return None
        key, rest = m.group("key"), m.group("rest").strip()
        if not rest or rest.startswith("#"):
            return {"key": key, "indent": len(m.group("indent")), "value": "", "empty": True,
                    "interp": False, "marker": None}
        if rest[0] in "\"'":
            q = rest[0]
            end = rest.find(q, 1)
            if end < 0:
                return {"key": key, "indent": len(m.group("indent")), "value": rest,
                        "empty": False, "interp": False, "marker": None,
                        "error": "unterminated quote"}
            value, rest = rest[1:end], rest[end + 1:]
        elif rest.startswith("$"):
            value, rest = rest, ""  # compose's `${X:?…}` — spaces and all, never a reference
        else:
            cut = re.match(r"(\S+)(.*)$", rest)
            value, rest = cut.group(1), cut.group(2)
    out = {"key": key, "indent": len(m.group("indent")), "value": value, "empty": False,
           "interp": value.startswith("$"), "marker": None}
    rest = rest.strip()
    if rest and not rest.startswith("#"):
        out["error"] = "text after the reference: %r" % rest[:40]
    words = re.findall(r"#\s*(%s):" % "|".join(MARKER_WORDS), rest)
    if len(words) > 1:
        out["error"] = "two markers on one line (%s)" % ", ".join(words)
    elif words:
        mk = MARKER_RE.search(rest)
        mval = mk.group(2).strip()
        # a hold carries a REASON (free text, to the end of the line); the others a token
        out["marker"] = (mk.group(1), mval if mk.group(1) == "held" else mval.split()[0]
                         if mval else "")
        if out["marker"][0] == "tracked" and "*" in out["marker"][1]:
            try:
                shape_version_atoms(out["marker"][1])
            except ValueError as e:
                out.setdefault("error", str(e))
    if out["interp"]:
        return out
    r = IMAGE_REF_RE.match(value)
    if not r:
        out.setdefault("error", "not an image reference: %r" % value[:60])
        return out
    out.update({"image": r.group("image"), "tag": r.group("tag"), "digest": r.group("digest")})
    return out


def find_image_lines(root: str) -> list:
    """Every image line in the declared homes under `root`, by path then line — each
    `parse_image_line` result plus `path` and `line`. A `name:` counts only inside the block
    form (directly under a valueless `image:`, more indented); anywhere else it is a name.
    In a CI home a `services:` list's items are images too: an item written `- name: <ref>`
    reads like any image line; any other item (a bare string, a map opening with another
    key, an empty name) and a list written inline come back with `error` (SERVICE_FORM), so
    the lint reds them by line; an item's other keys are its own. Files are read as text;
    an unreadable home is skipped (the lint walks the same set and reds what it cannot
    read)."""
    out = []
    for pat in IMAGE_HOMES:
        ci = pat in CI_HOMES
        for full in sorted(glob.glob(os.path.join(root, pat))):
            rel = os.path.relpath(full, root)
            try:
                lines = open(full).read().splitlines()
            except OSError:
                continue
            block = None  # the indent of an open valueless `image:`
            svc = None  # an open `services:` list in a CI home: [its indent, its items' indent]
            for n, raw in enumerate(lines, 1):
                if ci:
                    text, indent = raw.strip(), len(raw) - len(raw.lstrip())
                    if svc is not None and text and not text.startswith("#"):
                        item = SERVICE_ITEM_RE.match(raw)
                        if indent < svc[0] or (indent == svc[0] and not item):
                            svc = None  # the list ended; this line is read below
                        else:
                            if item and svc[1] is None:
                                svc[1] = indent  # YAML lets the items sit at the key's indent
                            if item and indent == svc[1]:
                                p = None
                                if re.match(r"name:(\s|$)", item.group("body")):
                                    p = parse_image_line(raw.replace("-", " ", 1))
                                if p is None or p.get("empty"):
                                    p = {"key": "services", "indent": indent,
                                         "value": item.group("body")[:60], "empty": False,
                                         "interp": False, "marker": None, "error": SERVICE_FORM}
                                out.append({**p, "path": rel, "line": n})
                            continue
                    m = SERVICES_RE.match(raw)
                    if m:
                        if block is not None and indent <= block:
                            block = None
                        rest = m.group("rest").strip()
                        if not rest or rest.startswith("#"):
                            svc = [indent, None]
                        else:
                            out.append({"key": "services", "indent": indent, "value": rest[:60],
                                        "empty": False, "interp": False, "marker": None,
                                        "error": "services written inline — " + SERVICE_FORM,
                                        "path": rel, "line": n})
                        continue
                p = parse_image_line(raw, toml=rel.endswith(".toml"))
                if p is None:
                    if raw.strip() and not raw.lstrip().startswith("#") and block is not None \
                            and len(raw) - len(raw.lstrip()) <= block:
                        block = None
                    continue
                if p.get("empty"):
                    block = p["indent"] if p["key"] == "image" else None
                    continue
                if p["key"] == "name":
                    if block is None or p["indent"] <= block:
                        block = None
                        continue
                block = None
                out.append({**p, "path": rel, "line": n})
    return sorted(out, key=lambda ln: (ln["path"], ln["line"]))


def rewrite_image_lines(text: str, nums: list, old_ref: str, new_ref: str) -> str:
    """The listed lines (1-based) each carry `old_ref` exactly once and get `new_ref`
    there — comment, marker, quoting and indentation untouched; every other line is left
    alone. A listed line without the reference refuses (the pin-line rule). Pure."""
    lines = text.split("\n")
    for n in nums:
        if n < 1 or n > len(lines) or lines[n - 1].count(old_ref) != 1:
            raise ValueError("line %d does not carry %s exactly once" % (n, old_ref))
        lines[n - 1] = lines[n - 1].replace(old_ref, new_ref)
    return "\n".join(lines)


def _files_clause(r: dict) -> str:
    files = r.get("files") or []
    if len(files) > 2 and len({os.path.dirname(f) for f in files}) == 1:
        where = "%d files under %s" % (len(files), os.path.dirname(files[0]))
    else:
        where = ", ".join(files)
    return "%d line%s in %s" % (r.get("lines", 0), "" if r.get("lines") == 1 else "s", where)


def resolve_images(dry: bool = False) -> list:
    """The image-line walk: every `# tracked:` line in the homes, grouped by image and
    tracked tag (the four python:3.12-alpine lines are ONE pin), each group resolved once —
    a name tag by manifest HEAD, a shape by the tag list — and rewritten on every line of the
    group in one commit, or HELD by name (a bare tag, lines that disagree, an unreadable
    registry); `dry` decides and writes nothing. Returns the paths rewritten; every group's
    exit lands in _state['images'] (the which-exit rule)."""
    groups, out, wrote = {}, {}, []
    for ln in find_image_lines(WORK_DIR):
        mk = ln.get("marker")
        if ln.get("interp") or not mk or mk[0] not in ("tracked", "held"):
            continue
        if mk[0] == "held":  # named, never resolved — the receipt carries the reason
            key = "%s:%s" % (ln.get("image") or ln.get("value", "?"), ln.get("tag") or "?")
            out[key] = {"name": key, "image": ln.get("image"), "files": [ln["path"]],
                        "lines": 1, "outcome": "held", "reason": mk[1] or "no reason given"}
            continue
        if ln.get("error") or not ln.get("image"):
            key = "%s:%d" % (ln["path"], ln["line"])
            out[key] = {"name": key, "image": ln.get("value", "?"), "files": [ln["path"]],
                        "lines": 1, "outcome": "held",
                        "reason": "unparsable marked line — %s" % ln.get("error", "no image")}
            continue
        groups.setdefault((ln["image"], mk[1]), []).append(ln)
    for (image, tracked), ls in sorted(groups.items()):
        key = "%s:%s" % (image, tracked)
        files = sorted({ln["path"] for ln in ls})
        row = {"name": key, "image": image, "files": files, "lines": len(ls)}
        try:
            refs = sorted({(ln["tag"] or "", ln["digest"] or "") for ln in ls})
            if len(refs) != 1:
                raise ValueError("its %d lines carry %d different references — align them "
                                 "by hand, then the walk moves them together" % (len(ls), len(refs)))
            cur_tag, cur_digest = refs[0]
            if not cur_digest:
                raise ValueError("bare tag at %s — pin it (a marker is not a pin; the press "
                                 "moves pins, it does not create them)"
                                 % ", ".join("%s:%d" % (ln["path"], ln["line"]) for ln in ls))
            row["current"] = cur_tag
            reg = Registry(image)
            if "*" in tracked:
                tag, _, outside = pick_version_tag(reg.tags(), tracked)
                if outside:
                    row["outside"] = ("newer-looking tag(s) outside shape %s: %s"
                                      % (tracked, ", ".join(outside)))
            else:
                tag = tracked
            row["tracked"] = "%s:%s" % (image, tag)
            digest = reg.tag_digest(tag)
            if digest == cur_digest and tag == cur_tag:
                out[key] = {**row, "outcome": "current"}
                continue
            row.update({"target": tag, "digest": digest})
            if dry:
                out[key] = {**row, "outcome": "dry"}
                continue
            old_ref = "%s:%s@%s" % (image, cur_tag, cur_digest)
            new_ref = "%s:%s@%s" % (image, tag, digest)
            for path in files:
                full = os.path.join(WORK_DIR, path)
                nums = [ln["line"] for ln in ls if ln["path"] == path]
                _write_text(full, rewrite_image_lines(open(full).read(), nums, old_ref, new_ref))
            wrote += files
            out[key] = {**row, "outcome": "moved"}
            write_state("2-resolve", "images: " + _image_line(out[key]))
        except Exception as e:  # noqa: BLE001 — every unreadable input holds THIS group by name
            out[key] = {**row, "outcome": "held", "reason": str(e)[:300]}
            write_state("2-resolve", "images: %s HELD — %s" % (key, str(e)[:200]))
    _state["images"] = out
    return sorted(set(wrote))


def _image_line(r: dict) -> str:
    """One image group's clause: its exit, where its lines live, and a shape's outsider
    warning. Pure."""
    o = r.get("outcome")
    if o in ("moved", "dry"):
        if r.get("current") == r.get("target"):
            s = "%s %s digest refresh%s" % (r["image"], r.get("current"),
                                             " (dry)" if o == "dry" else "")
        else:
            s = "%s %s → %s%s" % (r["image"], r.get("current"), r.get("target"),
                                   " (dry)" if o == "dry" else "")
        s += " (%s)" % _files_clause(r)
    elif o == "current":
        s = "%s current" % r["name"]
    else:
        s = "%s HELD (%s)" % (r["name"], r.get("reason", "?"))
    if r.get("outside"):
        s += " ⚠ " + r["outside"]
    return s


def images_summary() -> str:
    """The receipt's clause for the image-line homes — every tracked group as moved,
    current, dry, or HELD with its reason (the goal's Done means: a receipt that names
    every surface). A run that never resolved says so."""
    im = _state.get("images")
    if im is None:
        return "images: not resolved this run"
    if not im:
        return "images: no line declares a tracked tag"
    return "images: " + "; ".join(_image_line(r) for _, r in sorted(im.items()))


def images_title_suffix(compact: bool = False) -> str:
    """'; images: nixos/nix, python:3.12-alpine' — only what MOVED, by name (`compact`
    counts them)."""
    moved = [r["name"] for _, r in sorted((_state.get("images") or {}).items())
             if r.get("outcome") == "moved"]
    return moved_clause("images", moved, compact)


# --- point 2, the SOURCE pins ([[craig-upstream-on-press]], session 33) ---------------
# The fourth shape, and the last hand-typed version class: a build that fetches somebody
# else's SOURCE at a pinned rev with fixed-output hashes beside it — craig's upstream tree
# and its fdkaac helper, quartz-builder's Quartz tree. There is no registry to ask and no
# tag to re-resolve, so each pin declares its own ROUTE, exactly as a recipe declares
# `versionFrom` because kestra's OCI label reads `nightly` and factorio has none:
#   trackedRef = "branch:<name>"   the head of that branch IS the target. Upstream practice,
#                                  not a fallback: quartz's own upgrade path is a branch pull
#                                  (Daniel, 2026-09-03 — app/quartz-builder/image.nix's
#                                  version rule), and craig publishes NO version at all —
#                                  0 releases, 0 tags, `package.json` version `0.0.0` on the
#                                  live line, no OCI labels on its ghcr image, and images
#                                  tagged by branch name (measured 2026-09-04). A declared
#                                  `versionAttr` takes nixpkgs' own shape for this case:
#                                  `<base>-unstable-<commit date>`.
#   trackedRef = "tags:<shape>"    the highest tag matching the shape IN FULL — the recipe
#                                  walker's `pick_version_tag`, unchanged, over the forge's
#                                  tag list instead of a registry's (fdkaac, whose upstream
#                                  publishes tags and no releases). The version it writes
#                                  is the tag's whole version, a fixed major and all: a line
#                                  held to a major by its shape (`6.*.*`) writes 6.7.2, and
#                                  a newer major shows as an outsider, never taken.
# `successorRef` is REPORTED in every receipt and NEVER taken — the postgres-major rule at a
# source pin: craig's `master` is v3 (a migration, [[craig-v3-hop]]) and quartz's `v5` is a
# hold with named blockers, and a press that silently hopped either would be a service
# migration nobody asked for.
#
# What moves is NAMED, never positional: the contract states the attr holding the rev, the
# hash, the version and (craig) the yarn-deps hash, and each of those names must appear
# EXACTLY ONCE in the file as a literal double-quoted line — the same pin-line law every
# recipe obeys. `coupledFiles` are refreshed FROM THE FETCHED TREE in the same write
# (quartz vendors upstream's `package.json` + `package-lock.json`, and its build fails when
# they differ from the rev's — so moving the rev without them is a red gate by construction).
#
# ⚠ A source move is a REBUILD, not a pull: its failure mode is a red gate that stops the
# whole press, where a bad digest would only hold one line. That is why both branch-routed
# pins track a line whose shape the build is written for, and why the successor is a report.
SOURCE_FIELDS = ("trackedSource", "trackedRef", "successorRef", "revAttr", "hashAttr",
                 "versionAttr", "yarnHashAttr", "coupledFiles", "submodules")


SOURCE_RE = re.compile(r'^\s*trackedSource\s*=\s*"', re.M)


FORGE_RE = re.compile(r"^github:([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)$")


ATTR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_'-]*$")


UNSTABLE_RE = re.compile(r"-unstable-\d{4}-\d{2}-\d{2}$")


def split_sources(text: str) -> list:
    """A file's source-pin CONTRACT blocks: one part per `trackedSource` line, each running
    to the next (parts[0] is everything before the first). A file with none returns []. The
    pin ATTRS are looked up in the whole file by name, not in the part — craig's yarn-deps
    hash sits 130 lines below its contract, inside the tree derivation. Pure."""
    cuts = [m.start() for m in SOURCE_RE.finditer(text)]
    if not cuts:
        return []
    return [text[a:b] for a, b in zip(cuts, cuts[1:] + [len(text)])]


def parse_source(part: str) -> dict:
    """One contract block → its fields, validated. Raises on anything the writer cannot
    move safely — an unknown forge, a route that is neither `branch:` nor `tags:`, a missing
    required attr name, a `tags:` shape with no versionAttr to write the version into (the
    tag IS the version there, and dropping it would leave the derivation's version lying).
    Pure."""
    f = {}
    for field in SOURCE_FIELDS:
        m = re.findall(r'^\s*%s\s*=\s*"([^"]*)"\s*;' % field, part, re.M)
        if len(m) > 1:
            raise ValueError("source pin %s: %d matches (want at most 1)" % (field, len(m)))
        f[field] = m[0] if m else None
    if not FORGE_RE.match(f["trackedSource"] or ""):
        raise ValueError("trackedSource %r: want github:<owner>/<repo>" % f["trackedSource"])
    for field in ("trackedRef", "hashAttr"):
        if not f[field]:
            raise ValueError("source pin declares no %s" % field)
    for ref in (f["trackedRef"], f["successorRef"]):
        if ref is None:
            continue
        kind, _, key = ref.partition(":")
        if kind not in ("branch", "tags") or not key:
            raise ValueError("ref %r: want branch:<name> or tags:<shape>" % ref)
        if kind == "tags" and "*" not in key:
            raise ValueError("tags ref %r is not a shape (no *)" % ref)
        if kind == "tags":
            shape_version_atoms(key)  # one run of numbers holds every *, or raise
    kind = f["trackedRef"].split(":", 1)[0]
    if kind == "branch" and not f["revAttr"]:
        raise ValueError("a branch ref moves a rev — declare revAttr")
    if kind == "tags" and not f["versionAttr"]:
        raise ValueError("a tags ref moves a version — declare versionAttr")
    for field in ("revAttr", "hashAttr", "versionAttr", "yarnHashAttr"):
        if f[field] is not None and not ATTR_NAME_RE.match(f[field]):
            raise ValueError("%s %r is not an attr name" % (field, f[field]))
    if f["submodules"] not in (None, "true"):
        raise ValueError('submodules %r: want "true" or the line omitted' % f["submodules"])
    owner, repo = FORGE_RE.match(f["trackedSource"]).groups()
    return {"source": f["trackedSource"], "owner": owner, "repo": repo,
            "name": repo, "ref": f["trackedRef"], "successor": f["successorRef"],
            "rev_attr": f["revAttr"], "hash_attr": f["hashAttr"],
            "version_attr": f["versionAttr"], "yarn_attr": f["yarnHashAttr"],
            "coupled": (f["coupledFiles"] or "").split(),
            "submodules": f["submodules"] == "true"}


def read_attr(text: str, attr: str) -> str:
    """The one literal line an attr name owns. Exactly one, or raise — the pin-line law."""
    m = re.findall(r'^\s*%s\s*=\s*"([^"]*)"\s*;' % re.escape(attr), text, re.M)
    if len(m) != 1:
        raise ValueError("attr %s: %d literal lines (want exactly 1)" % (attr, len(m)))
    return m[0]


def rewrite_attr(text: str, attr: str, new: str) -> str:
    """That same line, moved. Exactly one replacement, or raise. Pure."""
    pat = re.compile(r'^(\s*%s\s*=\s*")[^"]*(";)' % re.escape(attr), re.M)
    text, n = pat.subn(lambda m: m.group(1) + new + m.group(2), text)
    if n != 1:
        raise ValueError("attr %s: %d replacements (want exactly 1)" % (attr, n))
    return text


def unstable_version(current: str, date: str) -> str:
    """nixpkgs' own shape for a branch-tracked pin: `<base>-unstable-<YYYY-MM-DD>`, the base
    being whatever the version was before any previous `-unstable-` suffix (so the date is
    replaced, never stacked). A rev-shaped or empty base becomes `0`. Pure."""
    base = UNSTABLE_RE.sub("", current or "")
    if not base or re.fullmatch(r"[0-9a-f]{7,40}", base):
        base = "0"
    return "%s-unstable-%s" % (base, date[:10])


def find_sources(root: str) -> list:
    """Every file under app/ and modules/ carrying at least one source-pin contract
    (relative paths, sorted) — the scan set the declared-pin lint imports, so "every source
    hash is declared" and "every declared source moves" are one enumeration."""
    out = []
    for d in RECIPE_DIRS:
        for dirpath, _, files in os.walk(os.path.join(root, d)):
            for fn in files:
                if not fn.endswith(".nix"):
                    continue
                full = os.path.join(dirpath, fn)
                try:
                    text = open(full).read()
                except OSError:
                    continue
                if SOURCE_RE.search(text):
                    out.append(os.path.relpath(full, root))
    return sorted(out)


NIX32 = "0123456789abcdfghijklmnpqrsvwxyz"


def nix32_to_sri(h: str) -> str:
    """nix's base32 (what `prefetch-yarn-deps` prints) → the SRI string the recipes hold.
    Done here rather than by `nix hash convert` because a pure function is provable in the
    self-test against a measured pair, and the press then owes one fewer subprocess whose
    CLI surface moves between nix releases. Pure."""
    n = len(h) * 5 // 8
    out = bytearray(n)
    for i, c in enumerate(reversed(h)):
        d = NIX32.find(c)
        if d < 0:
            raise ValueError("nix32 %r: bad character %r" % (h, c))
        idx, off = (i * 5) // 8, (i * 5) % 8
        out[idx] |= (d << off) & 0xFF
        carry = d >> (8 - off) if off else 0
        if idx + 1 < n:
            out[idx + 1] |= carry
        elif carry:
            raise ValueError("nix32 %r: overflow past the digest" % h)
    if n != 32:
        raise ValueError("nix32 %r decodes to %d bytes, want 32" % (h, n))
    return "sha256-" + base64.b64encode(bytes(out)).decode()


class Forge:
    """One GitHub repo, anonymous. Every read raises on anything but a clean answer — the
    walk turns that into a hold by name (and the anonymous rate limit, 60/h per IP, is one
    of the things it can raise about; the press makes ~3 calls per pin)."""

    def __init__(self, owner: str, repo: str):
        self.owner, self.repo = owner, repo

    def _get(self, path: str):
        url = "https://api.github.com/repos/%s/%s/%s" % (self.owner, self.repo, path)
        try:
            return json.loads(_http_get(url))
        except urllib.error.HTTPError as e:
            raise ValueError("%s → HTTP %d %s" % (url, e.code, e.reason)) from None

    def commit(self, ref: str) -> tuple:
        """(sha, committer date) for a branch, tag or rev."""
        d = self.commit_raw(ref)
        return (d["sha"], d["commit"]["committer"]["date"])

    def commit_raw(self, ref: str) -> dict:
        d = self._get("commits/" + urllib.parse.quote(ref, safe=""))
        if not d.get("sha") or not (d.get("commit") or {}).get("committer", {}).get("date"):
            raise ValueError("commit %s: no sha/date in the answer" % ref)
        return d

    def tags(self, max_pages: int = 5) -> list:
        out = []
        for page in range(1, max_pages + 1):
            got = self._get("tags?per_page=100&page=%d" % page)
            out += [t["name"] for t in got if t.get("name")]
            if len(got) < 100:
                break
        if not out:
            raise ValueError("%s/%s lists no tags" % (self.owner, self.repo))
        return out

    def ahead_by(self, base: str, head: str):
        """How far `head` is past `base`, or None when the compare cannot be read — a
        successor's DISTANCE is decoration on a warning, never a reason to hold."""
        try:
            return self._get("compare/%s...%s" % (base, head)).get("ahead_by")
        except Exception:  # noqa: BLE001 — decoration only
            return None


def prefetch_source(owner: str, repo: str, rev: str, submodules: bool) -> tuple:
    """nix-prefetch-git → (SRI hash, the fetched tree's store path). `rev` is always a
    full sha — the caller resolves a branch or a tag to one first, so this can assert the
    echoed rev EXACTLY. `--fetch-submodules`
    is declared per pin and is load-bearing: craig fetches its `locale/` submodule, and a
    prefetch without the flag hashes a different tree (fetchFromGitHub with
    fetchSubmodules = true resolves through fetchgit, so the NAR hashes match by
    construction only when the flag does)."""
    cmd = ["nix-prefetch-git", "--url", "https://github.com/%s/%s" % (owner, repo),
           "--rev", rev, "--quiet"]
    if submodules:
        cmd.append("--fetch-submodules")
    p = run_fetch(cmd, "nix-prefetch-git %s/%s@%s" % (owner, repo, rev[:12]))
    if p.returncode != 0:
        raise ValueError("nix-prefetch-git %s/%s@%s rc=%d: %s"
                         % (owner, repo, rev[:12], p.returncode, (p.stderr or "")[-300:]))
    try:
        got = json.loads(p.stdout)
    except ValueError:
        raise ValueError("nix-prefetch-git output is not JSON: %s"
                         % (p.stdout or "")[-300:]) from None
    for field in ("hash", "path", "rev"):
        if not got.get(field):
            raise ValueError("prefetch output missing %s: %s" % (field, p.stdout[-300:]))
    if got["rev"] != rev:
        raise ValueError("prefetch echoed rev %s for requested %s — refusing"
                         % (got["rev"], rev))
    return (got["hash"], got["path"])


YARN_MASK_RE = re.compile(r"rm: cannot remove '[^']*': Directory not empty")


def yarn_err(stderr: str) -> str:
    """Pure (self-tested): prefetch-yarn-deps' failure text, with its own MASKING named.
    The tool runs four download workers under one `Promise.all` and cleans up in a
    `finally`: when a worker throws, Promise.all rejects at once but the other three
    keep writing into the temp dir, so the finally's `rm -rf` fails ENOTEMPTY — and a
    throw inside `finally` REPLACES the pending exception, so node prints the CLEANUP
    error and discards the cause. Measured 2026-09-04: the real error was
    `spawn tar ENOENT`, and not one byte of it reached stderr; the receipt pointed a
    reader at /tmp for a missing package. Keep the HEAD of the text (node's `Error:`
    line leads; the stack and the object dump follow) and drop node's deprecation
    noise, which would otherwise be the only thing a short excerpt showed."""
    lines = [ln for ln in (stderr or "").strip().splitlines()
             if not ln.startswith("(node:") and not ln.startswith("(Use `node")
             and not re.match(r"\s+at \S", ln)]
    err = "\n".join(lines).strip()[:1200]
    if YARN_MASK_RE.search(err):
        err += ("  [NOTE: this is the tool's cleanup racing its own still-running "
                "workers — the REAL error was discarded. Re-run "
                "`prefetch-yarn-deps <lock> --builder` in a scratch dir to see it.]")
    return err


def prefetch_yarn(tree: str) -> str:
    """prefetch-yarn-deps over the FETCHED tree's yarn.lock → the offline cache's SRI hash.
    The lock is read from the tree the rev just produced, never from the workspace: the two
    hashes are one move (craig's `yarn.lock` changed in +107 −1 lines across its 3-commit v2
    hop, so a rev written without this is a build that cannot resolve)."""
    lock = os.path.join(tree, "yarn.lock")
    if not os.path.exists(lock):
        raise ValueError("no yarn.lock in the fetched tree (%s)" % tree)
    p = run_fetch(["prefetch-yarn-deps", lock], "prefetch-yarn-deps %s" % tree)
    if p.returncode != 0:
        raise ValueError("prefetch-yarn-deps rc=%d: %s"
                         % (p.returncode, yarn_err(p.stderr)))
    out = [ln.strip() for ln in p.stdout.splitlines() if ln.strip()]
    if not out:
        raise ValueError("prefetch-yarn-deps printed no hash")
    return nix32_to_sri(out[-1])


def copy_coupled(tree: str, dest_dir: str, rels: list) -> list:
    """The vendored files a rev owns, refreshed FROM the fetched tree (quartz's
    `package.json` + `package-lock.json`, whose build fails when they differ from the rev's
    — so the pair moves with the rev or the gate reds). Returns what it wrote.

    EVERY source is checked before ANY is copied: these files are not the pin file, so a
    failure half-way through would leave the workspace carrying one refreshed file against
    an unmoved rev — a skew the press does not commit (it commits only what the walk
    returns) but that the workspace's own `checkout -B` does not reliably discard either.
    Validate, then write."""
    missing = [rel for rel in rels if not os.path.exists(os.path.join(tree, rel))]
    if missing:
        raise ValueError("coupled file(s) not in the fetched tree: %s" % ", ".join(missing))
    done = []
    for rel in rels:
        dst = os.path.join(dest_dir, rel)
        shutil.copyfile(os.path.join(tree, rel), dst)
        os.chmod(dst, 0o644)  # the store's copy is read-only; the workspace's must not be
        done.append(rel)
    return done


def source_successor(c: dict, forge: Forge, cur_rev: str) -> tuple:
    """The declared successor's line for the receipt — REPORTED, never taken (craig's
    `master` is v3, quartz's `v5` is a hold with named blockers) — and whether it is still
    PENDING: a `tags:` successor no tag matches yet, which the receipt says plainly and
    without a warning — bpmn-auto-layout follows its 2.0.0 pre-releases, and the final 2.0.0
    is the successor nobody has published ([[obsidianai-bpmn-layout]]). The tag list was
    read, so "not published yet" is a reading, never a probe that could not look. A probe
    that cannot be read WARNS with its reason: a successor decides nothing here, so holding
    the pin on it would freeze a line that is otherwise perfectly resolvable (the recipe
    walker's no-rider rule, same reasoning as postgres)."""
    kind, _, key = c["successor"].partition(":")
    try:
        if kind == "branch":
            sha, date = forge.commit(key)
            ahead = forge.ahead_by(cur_rev, sha) if cur_rev else None
            return ("successor %s exists (%s, %s%s) — reported, never taken: the hop is a "
                    "migration with its own session"
                    % (c["successor"], sha[:8], date[:10],
                       ", %d ahead" % ahead if ahead is not None else ""), False)
        tags = forge.tags()
        if not any(shape_re(key).fullmatch(tg) for tg in tags):
            return ("successor %s not published yet (%d tags listed)"
                    % (c["successor"], len(tags)), True)
        tag, version, _ = pick_version_tag(tags, key)
        return ("successor %s exists (%s) — reported, never taken: the hop is a migration "
                "with its own session" % (c["successor"], tag), False)
    except Exception as e:  # noqa: BLE001 — a successor probe never holds the pin
        return "successor probe %s failed: %s" % (c["successor"], str(e)[:160]), False


def resolve_sources(dry: bool = False) -> list:
    """The source-pin walk — the fifth resolver. Returns the paths it rewrote (the coupled
    files beside their recipe); every pin's exit lands in _state['sources'][key] as
    moved | current | held | dry, key = the path or `path#name` in a file holding several
    (craig's tree and its fdkaac helper). Any unreadable input holds THAT pin by name and
    the walk continues."""
    out, wrote = {}, []
    for path in find_sources(WORK_DIR):
        full = os.path.join(WORK_DIR, path)
        try:
            parts = split_sources(open(full).read())
        except Exception as e:  # noqa: BLE001 — an unreadable FILE holds by its name
            out[path] = {"name": os.path.basename(path), "file": path, "outcome": "held",
                         "reason": str(e)[:300]}
            write_state("2-resolve", "sources: %s HELD — %s" % (path, str(e)[:200]))
            continue
        many = len(parts) > 1
        for part in parts:
            name, key = os.path.basename(path), path
            try:
                c = parse_source(part)
                name = c["name"]
                key = "%s#%s" % (path, name) if many else path
                # Re-read: an earlier pin in the SAME file may have written already.
                text = open(full).read()
                # Every declared attr is read BEFORE anything is fetched, so the
                # exactly-once law holds the pin at once rather than after a 30-minute
                # prefetch whose write could never land (the self-test forces this branch
                # by deleting a declared hash line).
                for role in ("rev_attr", "hash_attr", "version_attr", "yarn_attr"):
                    if c[role]:
                        read_attr(text, c[role])
                cur_rev = read_attr(text, c["rev_attr"]) if c["rev_attr"] else None
                cur_ver = read_attr(text, c["version_attr"]) if c["version_attr"] else None
                kind, _, want = c["ref"].partition(":")
                forge = Forge(c["owner"], c["repo"])
                row = {"name": name, "file": path, "ref": c["ref"],
                       "current": cur_ver or (cur_rev or "?")[:8]}
                # `fetch_rev` is ALWAYS a 40-hex sha, whichever route named it: the
                # prefetch is then pinned to a commit rather than to a name that can move
                # between the two reads, and the echo assertion below is exact. The tags
                # route learned this the hard way — nix-prefetch-git echoes the RESOLVED
                # sha for a tag, so an echo check against the tag name refused a perfectly
                # good fdkaac v1.0.9 (measured 2026-09-04, on the walk's first real run).
                if kind == "branch":
                    target_rev, date = forge.commit(want)
                    fetch_rev = target_rev
                    target_ver = unstable_version(cur_ver, date) if c["version_attr"] else None
                    label = target_ver or target_rev[:8]
                    current = (target_rev == cur_rev)
                else:
                    tag, target_ver, outside = pick_version_tag(forge.tags(), want)
                    fetch_rev, _ = forge.commit(tag)
                    target_rev, label = tag, target_ver
                    if outside:
                        row["outside"] = ("newer-looking tag(s) outside shape %s: %s"
                                          % (want, ", ".join(outside)))
                    current = (target_ver == cur_ver)
                if c["successor"]:
                    line, pending = source_successor(c, forge, cur_rev)
                    row["successor_pending" if pending else "successor"] = line
                if current:
                    out[key] = {**row, "outcome": "current"}
                    continue
                row["target"] = label
                if dry:
                    out[key] = {**row, "outcome": "dry"}
                    continue
                write_state("2-resolve", "sources: %s %s → %s — prefetching…"
                            % (name, row["current"], label))
                h, tree = prefetch_source(c["owner"], c["repo"], fetch_rev, c["submodules"])
                new = text
                if c["rev_attr"]:
                    new = rewrite_attr(new, c["rev_attr"], target_rev)
                new = rewrite_attr(new, c["hash_attr"], h)
                if c["version_attr"]:
                    new = rewrite_attr(new, c["version_attr"], target_ver)
                if c["yarn_attr"]:
                    new = rewrite_attr(new, c["yarn_attr"], prefetch_yarn(tree))
                    row["yarn"] = c["yarn_attr"]
                if c["coupled"]:
                    got = copy_coupled(tree, os.path.dirname(full), c["coupled"])
                    wrote += [os.path.join(os.path.dirname(path), r) for r in got]
                    row["coupled"] = ", ".join(got)
                _write_text(full, new)
                wrote.append(path)
                out[key] = {**row, "outcome": "moved"}
            except Exception as e:  # noqa: BLE001 — every unreadable input holds THIS pin
                # 800/500, not 300/200: the first real hold cut its own reason off
                # mid-sentence — `rm: cannot remove '/tmp/tmp.XXXX': ` and nothing
                # after it, i.e. the receipt named a file and hid the verb. A held
                # pin is rare and its whole text is the only thing a reader gets.
                out[key] = {"name": name, "file": path, "outcome": "held",
                            "reason": str(e)[:800]}
                write_state("2-resolve", "sources: %s HELD — %s" % (name, str(e)[:500]))
    _state["sources"] = out
    return sorted(set(wrote))


def sources_summary() -> str:
    """The receipt's clause for every source pin — moved, current, dry or HELD with its
    reason, its declared successor's report beside it. A run that never resolved says so
    (the goal's Done means: a receipt that names every surface, and 'not resolved' is not
    the same fact as 'nothing to do')."""
    ss = _state.get("sources")
    if ss is None:
        return "sources: not resolved this run"
    lines = [_source_line(r) for _, r in sorted(ss.items())]
    return "sources: " + ("; ".join(lines) if lines else "none declare a tracked ref")


def _source_line(r: dict) -> str:
    """One source pin's clause: its exit, the route it took, the coupled files that moved
    with it, and any warning. Pure."""
    o = r.get("outcome")
    if o in ("moved", "dry"):
        s = "%s %s → %s%s" % (r["name"], r.get("current"), r.get("target"),
                              " (dry)" if o == "dry" else "")
        notes = [r.get("ref")]
        if r.get("yarn"):
            notes.append("+%s" % r["yarn"])
        if r.get("coupled"):
            notes.append("+%s" % r["coupled"])
        s += " (%s)" % ", ".join(n for n in notes if n)
    elif o == "current":
        s = "%s current (%s, %s)" % (r["name"], r.get("current"), r.get("ref"))
    else:
        s = "%s HELD (%s)" % (r["name"], r.get("reason", "?"))
    for w in ("successor", "outside"):
        if r.get(w):
            s += " ⚠ " + r[w]
    if r.get("successor_pending"):
        s += " · " + r["successor_pending"]
    return s


def sources_title_suffix(compact: bool = False) -> str:
    """'; sources: craig, fdkaac' — only what MOVED, by name (`compact` counts them)."""
    moved = [r["name"] for _, r in sorted((_state.get("sources") or {}).items())
             if r.get("outcome") == "moved"]
    return moved_clause("sources", moved, compact)


def host_netbird_version() -> str:
    """`pkgs.netbird.version` from the workspace flake — the version nixpkgs chose for the
    HOST agent through the ADR-0019 overlay, read AFTER `nix flake update` (main() orders it
    so) out of the lock the press just moved. Unreadable → raises → hold."""
    p = subprocess.run(["nix", "eval", "--raw",
                        ".#nixosConfigurations.msa2.pkgs.netbird.version"],
                       capture_output=True, text=True, cwd=WORK_DIR, timeout=15 * 60)
    v = (p.stdout or "").strip()
    if p.returncode != 0 or not re.fullmatch(r"\d+\.\d+\.\d+", v):
        raise ValueError("nix eval pkgs.netbird.version rc=%d: %r %s"
                         % (p.returncode, v[:40], (p.stderr or "")[-200:]))
    return v


def netbird_decision(current: str, target: str) -> tuple:
    """Pure: (outcome, reason) — equal → current; host newer → hop; host OLDER → held:
    derived means "the host's number", but a machine never moves a sidecar backwards — a
    nixpkgs regression is a human's question."""
    if current == target:
        return ("current", "sidecar %s == host agent" % current)
    if _vt(target) > _vt(current):
        return ("hop", "%s → %s (host agent)" % (current, target))
    return ("held", "host agent %s is OLDER than the sidecar %s — not moving backwards"
            % (target, current))


def resolve_netbird(dry: bool = False) -> list:
    """The sidecar's PAIRING resolver ([[netbird-sidecar-version-picker]]; ADR-0075's
    2026-08-29 amendment): the target is DERIVED from the host agent's version, so the press
    discovers nothing — the registry is asked for one thing only, the digest of a version
    already chosen. Every unreadable input holds netbird by name; nothing cancels the press."""
    def held(reason, **extra):
        _state["netbird"] = {"outcome": "held", "reason": str(reason)[:300], **extra}
        write_state("2-resolve", "netbird: HELD — %s" % str(reason)[:200])

    try:
        text = open(os.path.join(WORK_DIR, SIDECAR_RECIPE)).read()
        rec = parse_recipe(text)
        current = recipe_version(rec["finalImageTag"])
        target = host_netbird_version()
    except Exception as e:  # noqa: BLE001 — every unreadable input is the same hold
        held("inputs unreadable: %s" % e)
        return []
    outcome, reason = netbird_decision(current, target)
    if outcome != "hop":
        _state["netbird"] = {"outcome": outcome, "current": current, "target": target,
                             "reason": reason}
        write_state("2-resolve", "netbird: %s — %s" % (outcome, reason))
        return []
    try:
        digest = Registry(rec["imageName"]).tag_digest(target)
        pin = _pin_tag(target, digest)
        if dry:
            _state["netbird"] = {"outcome": "dry", "current": current, "target": target,
                                 "digest": digest, "reason": reason}
            write_state("2-resolve", "netbird (dry): would move %s" % reason)
            return []
        write_state("2-resolve", "netbird: prefetching %s…" % pin)
        h = prefetch_image(rec["imageName"], digest, _recipe_attr(text, "arch", "amd64"),
                           _recipe_attr(text, "finalImageName"), pin)
        _write_recipe(os.path.join(WORK_DIR, SIDECAR_RECIPE), pin, digest, h)
    except Exception as e:  # noqa: BLE001 — hold, never cancel the press
        held(e, current=current, target=target)
        return []
    _state["netbird"] = {"outcome": "hop", "current": current, "target": target,
                         "reason": reason}
    write_state("2-resolve", "netbird: %s" % reason)
    return [SIDECAR_RECIPE]


def recipes_summary() -> str:
    """The receipt's clause for the sidecar and every walked recipe — each named as moved,
    current, dry, or HELD with its reason, a bounded tag's successor beside it (the goal's
    Done means: a receipt that names every surface). A run that never resolved says so."""
    nb, rs = _state.get("netbird"), _state.get("recipes")
    if nb is None and rs is None:
        return "recipes: not resolved this run"
    parts = []
    if nb:
        o = nb.get("outcome")
        if o in ("hop", "dry"):
            parts.append("sidecar %s%s" % (nb.get("reason", "?"), " (dry)" if o == "dry" else ""))
        elif o == "current":
            parts.append("sidecar current (%s)" % nb.get("current", "?"))
        else:
            parts.append("sidecar HELD (%s)" % nb.get("reason", "?"))
    groups = {}  # file → its recipes' lines: a file holding two recipes IS the pair
    for key, r in sorted((rs or {}).items()):
        groups.setdefault(r.get("file") or key, []).append(_recipe_line(r))
    for f, lines in groups.items():
        if len(lines) > 1:
            parts.append("pair(%s): %s" % (os.path.basename(os.path.dirname(f)),
                                           ", ".join(lines)))
        else:
            parts.append(lines[0])
    return "recipes: " + ("; ".join(parts) if parts else "none declare a tracked tag")


def _recipe_line(r: dict) -> str:
    """One recipe's clause: its exit, a major or line hop, its lockstep file, its landing
    bar's state, and any warning (a bounded tag's successor, a shape's newer-looking
    outsiders, a line hop that waits for its patch). Pure."""
    o = r.get("outcome")
    if o in ("moved", "dry"):
        # A rebuild under the same version (the glibc postgres, 2026-08-26) is a digest
        # refresh: say so rather than printing `18.6 → 18.6`.
        if r.get("current") == r.get("target"):
            s = "%s %s digest refresh%s" % (r["name"], r.get("current"),
                                             " (dry)" if o == "dry" else "")
        else:
            s = "%s %s → %s%s" % (r["name"], r.get("current"), r.get("target"),
                                   " (dry)" if o == "dry" else "")
        notes = []
        if r.get("major_hop"):
            notes.append("major hop %s" % r["major_hop"])
        if r.get("line_hop"):
            notes.append("line hop %s" % r["line_hop"])
        if r.get("lockstep"):
            notes.append("+%s" % r["lockstep"])
        if r.get("bar"):
            notes.append("bar %s %s" % (r["bar"], "met %s" % r["bar_met"]
                                        if r.get("bar_met") else "pending"))
        if notes:
            s += " (%s)" % ", ".join(notes)
    elif o == "current":
        s = "%s current (%s)" % (r["name"], r.get("current"))
    else:
        s = "%s HELD (%s)" % (r["name"], r.get("reason", "?"))
    for w in ("successor", "outside", "line_pending"):
        if r.get(w):
            s += " ⚠ " + r[w]
    return s


def recipes_title_suffix(compact: bool = False) -> str:
    """'; sidecar 0.77.0 → 0.77.1; recipes: nginx, redis' — only what MOVED (the title is
    a git subject; the body carries every outcome); `compact` counts the list."""
    parts = []
    nb = _state.get("netbird") or {}
    if nb.get("outcome") == "hop":
        parts.append("; sidecar %s → %s" % (nb["current"], nb["target"]))
    moved = [r["name"] for _, r in sorted((_state.get("recipes") or {}).items())
             if r.get("outcome") == "moved"]
    parts.append(moved_clause("recipes", moved, compact))
    return "".join(parts)


def prefetch_pins(token: str, dry: bool = False) -> list:
    """The ADR-0075 resolve half — five resolvers over one seat, each holding its own
    subject by name and none writing compose lines: the path-ruled PICKER (gitlab, both
    instances, one legal hop), the derived PAIRING (the netbird sidecar to the host agent's
    version), the WALKER (every recipe that declares a tracked tag), the image-line walk
    (every `# tracked:` line in the CI, runner and Kestra homes — part 3) and the SOURCE-pin
    walk (every build that fetches upstream source at a declared ref — session 33). Returns
    the paths this run rewrote, for the commit."""
    resolve_gitlab(token, dry=dry)
    paths = list((_state.get("gitlab") or {}).get("paths") or [])
    paths += resolve_netbird(dry=dry)
    paths += resolve_recipes(dry=dry)
    paths += resolve_images(dry=dry)
    paths += resolve_sources(dry=dry)
    return paths


# --- nixci's runner: GitLab's signed release, the pair's other half ([[gitlab-runner-floor]]) ---


def verify_runner_release(version: str) -> str:
    """GitLab's release.sha256 for `version`, its signature checked by gpgv against the
    pinned release key → the binary's SRI hash; raises with the reason on anything else.
    gpgv runs with an empty home of its own, so it consults no keyring but RUNNER_KEYRING,
    and the verdict still names the key (gpg_status_verdict) — never "any key it holds"."""
    if not RUNNER_KEYRING or not os.path.isfile(RUNNER_KEYRING):
        raise ValueError("no release keyring at RUNNER_KEYRING=%r" % RUNNER_KEYRING)
    sums = _http_get(RUNNER_RELEASE_URL % (version, "release.sha256"))
    sig = _http_get(RUNNER_RELEASE_URL % (version, "release.sha256.asc"))
    with tempfile.TemporaryDirectory(prefix="press-runner-sig-") as d:
        for name, body in (("release.sha256", sums), ("release.sha256.asc", sig)):
            with open(os.path.join(d, name), "w", encoding="utf-8", newline="") as f:
                f.write(body)
        p = subprocess.run(["gpgv", "--homedir", d, "--status-fd", "1",
                            "--keyring", RUNNER_KEYRING,
                            os.path.join(d, "release.sha256.asc"),
                            os.path.join(d, "release.sha256")],
                           capture_output=True, text=True)
    why = gpg_status_verdict(p.stdout, RUNNER_KEY_FPR)
    if why or p.returncode != 0:
        raise ValueError("GitLab's release.sha256 for v%s: %s (gpgv rc=%d)"
                         % (version, why or "gpgv refused", p.returncode))
    return hex_to_sri(release_sha256_entry(sums))


def prefetch_runner_binary(version: str) -> str:
    """The release binary's bytes, downloaded into msa2's store under the follow rule →
    their SRI hash. nix-prefetch-url names the path after the URL's file, as nixci's
    fetchurl does, so msa2's cache builder finds it there when it builds nixci's main."""
    url = RUNNER_RELEASE_URL % (version, RUNNER_BINARY)
    p = run_fetch(["nix-prefetch-url", "--type", "sha256", url],
                  "nix-prefetch-url gitlab-runner v%s" % version)
    out = (p.stdout or "").split()
    if p.returncode != 0 or not out:
        raise ValueError("nix-prefetch-url %s rc=%d: %s"
                         % (url, p.returncode, (p.stderr or "")[-300:]))
    return nix32_to_sri(out[-1])


def nixci_runner_write(repo: dict) -> list:
    """nixci's half of the pair: move the runner pin to resolve_gitlab's plan, never down —
    GitLab's signed checksum first, then the bytes, and only then the write (temp + rename).
    Every exit names its outcome in state (the which-exit rule): moved | current | held;
    a hold never stops the press, and GitLab's own hop does not wait on it. Returns the
    written paths."""
    r = _state.get("nixci_runner")
    if not isinstance(r, dict):
        r = _state["nixci_runner"] = {"target": None, "why": "not planned this run"}
    path = os.path.join(repo["workdir"], NIXCI_RUNNER_PIN["path"])

    def hold(why):
        r.update(outcome="held", reason=str(why)[:300])
        write_state("2-resolve", "nixci: runner HELD — %s" % why)
        return []
    try:
        pin = parse_runner_pin(open(path).read())
    except (OSError, ValueError) as e:
        return hold("its pin unreadable at %s: %s" % (NIXCI_RUNNER_PIN["path"], e))
    want = r.get("target")
    r["from"] = pin["version"]
    if not want:
        return hold(r.get("why") or "no runner planned")
    if _vt(want) <= _vt(pin["version"]):
        r.update(outcome="current", to=pin["version"])
        return []
    try:
        write_state("2-resolve", "nixci: runner %s → %s — GitLab's signed checksum…"
                    % (pin["version"], want))
        sri = verify_runner_release(want)
        write_state("2-resolve", "nixci: runner v%s — downloading the binary…" % want)
        got = prefetch_runner_binary(want)
        if got != sri:
            raise ValueError("the downloaded binary hashes %s, GitLab's signed checksum "
                             "says %s" % (got, sri))
        text = rewrite_runner_pin(open(path).read(), want, sri)
    except Exception as e:  # noqa: BLE001 — hold, never cancel the press
        return hold("v%s: %s" % (want, e))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    r.update(outcome="moved", to=want, hash=sri)
    write_state("2-resolve", "nixci: runner %s → %s (%s)" % (pin["version"], want, r["why"]))
    return [NIXCI_RUNNER_PIN["path"]]


def sibling_title_suffix(name: str) -> str:
    """Pure over the state: a sibling MR title's suffix for what the picker wrote in it —
    nixci's runner move in nixci's, the forge's GitLab move in forgebee's, nothing in any
    other repo."""
    if name == NIXCI_RUNNER_PIN["repo"]:
        r = _state.get("nixci_runner") or {}
        return ("; gitlab-runner %s → %s" % (r.get("from"), r.get("to"))
                if r.get("outcome") == "moved" else "")
    if name == FORGE_RECIPE["repo"]:
        return forge_title_suffix()
    return ""


def _self_test():
    """Prove the rules' teeth where the press is built — a rule's dangerous state is a
    silent no-op (the flake-lock mold's rule, kept verbatim in spirit)."""
    fails = []
    ran = {"n": 0}  # counted, never hardcoded — a stale total is its own silent lie
    globals()["SELF_TEST"] = True   # main's finally clears it, whatever happens
    # Compared as TEXT at the end: a saved dict shares its nested objects with the live one,
    # so a check against it cannot see a leak into them ([[press-crash-overwrites-record]]).
    state_at_start = json.dumps(_state, sort_keys=True)

    def check(name, got, want):
        ran["n"] += 1
        if got != want:
            fails.append("%s\n      got:  %r\n      want: %r" % (name, got, want))

    # The kernels a press moves (ADR-0097): only what moved, a new line said plainly, a read that
    # failed said too.
    _saved_kernels = _state.pop("kernels", None)
    check("kernels: no read at all → no clause", kernel_title_suffix(), "")
    _state["kernels"] = None
    check("kernels: nixpkgs did not move → no clause", kernel_title_suffix(), "")
    _state["kernels"] = {"old": {"latest": "7.3", "default": "6.18.59"},
                         "new": {"latest": "7.3.1", "default": "6.18.60"}}
    check("kernels: both moved inside their lines", kernel_title_suffix(),
          "; kernels: latest 7.3 → 7.3.1, default 6.18.59 → 6.18.60")
    _state["kernels"] = {"old": {"latest": "7.3.2", "default": "6.18.60"},
                         "new": {"latest": "7.4", "default": "6.18.60"}}
    check("kernels: a new line is said, and what did not move is not", kernel_title_suffix(),
          "; kernels: latest 7.3.2 → 7.4 (new line)")
    _state["kernels"] = {"old": {"latest": "7.3", "default": "6.18.60"},
                         "new": {"latest": "7.3", "default": "6.18.60"}}
    check("kernels: nixpkgs moved and the kernels did not → no clause", kernel_title_suffix(), "")
    _state["kernels"] = {"unread": "ValueError: nix eval rc=1"}
    check("kernels: a read that failed is said, never silence", kernel_title_suffix(),
          "; kernels unread")
    del _state["kernels"]
    if _saved_kernels is not None:
        _state["kernels"] = _saved_kernels
    _lock = {"root": "root", "nodes": {"root": {"inputs": {"nixpkgs": "nixpkgs_2"}},
                                       "nixpkgs_2": {"locked": {"rev": "abc"}}}}
    check("nixpkgs_rev: follows the root's name for the input", nixpkgs_rev(_lock), "abc")
    with tempfile.TemporaryDirectory() as _d:
        check("read_kernel_moves: a directory that is no repo is unread, and does not raise",
              set(read_kernel_moves(_d) or {}), {"unread"})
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
    boot = (b"<!DOCTYPE html>\n<html>\n<head>\n  <meta content=\"width=device-width, "
            b"initial-scale=1\" name=\"viewport\">\n  <title>Waiting for GitLab to boot"
            b"</title>\n  <style>\n" + b"    body {\n    }\n" * 60)
    buf = io.StringIO()
    urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(_FakeErr(502, boot))
    try:
        err, sys.stderr = sys.stderr, buf
        try:
            _api("/merge_requests/42", "tok")
        except urllib.error.HTTPError as e:
            kept = e.forge_body
        finally:
            sys.stderr = err
    finally:
        urllib.request.urlopen = real_urlopen
    check("_api: a booting GitLab's HTML page is ONE journal line, its title kept",
          (buf.getvalue().count("\n"), "Waiting for GitLab to boot" in buf.getvalue()),
          (1, True))
    check("_api: the exception still carries the body for a red", kept, boot.decode()[:800])

    # The path-ruled picker ([[gitlab-update-path]] MR 4) — every function that
    # decides a version move is pure and proven here; the fetches are the only
    # untested seam and every one of them holds on failure.
    seeded_recipe = ('{ pkgs }:\npkgs.dockerTools.pullImage {\n'
                     '  imageName = "gitlab/gitlab-ee";\n'
                     '  imageDigest = "sha256:aaaa11112222333344445555";\n'
                     '  hash = "sha256-oldhash=";\n'
                     '  finalImageName = "gitlab-ee";\n'
                     '  finalImageTag = "19.2.2-ee.0-aaaa11112222";\n'
                     '  os = "linux";\n  arch = "amd64";\n}\n')
    check("recipe: parse", parse_recipe(seeded_recipe),
          {"imageName": "gitlab/gitlab-ee",
           "imageDigest": "sha256:aaaa11112222333344445555",
           "finalImageTag": "19.2.2-ee.0-aaaa11112222"})
    dup = seeded_recipe + '  finalImageTag = "x";\n'
    try:
        parse_recipe(dup)
        check("recipe: duplicate field refuses", "no error", "ValueError")
    except ValueError:
        pass
    check("recipe: server version", recipe_version("19.2.2-ee.0-aaaa11112222"), "19.2.2")
    check("recipe: runner version", recipe_version("v19.2.1-bbbb"), "19.2.1")
    rewritten = rewrite_recipe(seeded_recipe, "19.3.0-ee.0-cccc55556666",
                               "sha256:cccc5555666677778888", "sha256-newhash=")
    check("recipe: rewrite roundtrip", parse_recipe(rewritten),
          {"imageName": "gitlab/gitlab-ee",
           "imageDigest": "sha256:cccc5555666677778888",
           "finalImageTag": "19.3.0-ee.0-cccc55556666"})
    try:
        rewrite_recipe("nothing here", "t", "d", "h")
        check("recipe: rewrite refuses off-contract text", "no error", "ValueError")
    except ValueError:
        pass

    seeded_yml = ("- major: 17\n  minor: 5\n  comments: |\n    minor: 99 in prose\n"
                  "- major: 19\n  minor: 2\n- major: 19\n  minor: 5\n")
    check("stops: parse (comment cannot mint a stop)", parse_stops(seeded_yml),
          ["17.5", "19.2", "19.5"])
    try:
        parse_stops("- major: 19\n  minor: 2\n")
        check("stops: missing canary refuses", "no error", "ValueError")
    except ValueError:
        pass

    stops = ["17.5", "19.2", "19.5"]
    avail = ["19.2.2", "19.2.4", "19.3.0", "19.5.1", "19.6.0"]
    check("pick: patch+minor inside the window",
          pick_target("19.2.2", stops, ["19.2.4", "19.3.0"])[0], "19.3.0")
    check("pick: refuses the illegal jump — lands ON the stop, not past it",
          pick_target("19.3.0", stops, avail)[0], "19.5.1")
    check("pick: from the stop the road is open",
          pick_target("19.5.1", stops, avail)[0], "19.6.0")
    check("pick: nothing newer → current",
          pick_target("19.6.0", stops, avail)[0], "19.6.0")
    held_t, held_r = pick_target("19.3.0", stops, ["19.6.0"])
    check("pick: newer exists but no tag lands on the stop → held at current",
          (held_t, "held" in held_r), ("19.3.0", True))

    check("floor: lag 2 passes", runner_floor("19.3.0", "19.1.1")[0], True)
    check("floor: lag 3 holds", runner_floor("19.4.0", "19.1.1")[0], False)
    check("floor: major mismatch holds", runner_floor("20.0.1", "19.9.0")[0], False)
    check("floor: runner ahead passes", runner_floor("19.2.9", "19.4.0")[0], True)
    check("runner pick: newest patch in the target minor",
          pick_runner("19.3.0", ["19.2.2", "19.3.0", "19.3.2", "19.4.0"]), "19.3.2")
    check("runner pick: none published yet", pick_runner("19.7.0", ["19.6.1"]), None)
    check("runner needed: two minors under the version", runner_needed("19.5.1"), "19.3")
    check("runner needed: a new major's first minors need its .0",
          runner_needed("20.1.0"), "20.0")
    # The press of 2026-10-22 ([[gitlab-runner-floor]]): 19.5.1 is legal on the path but not
    # for nixci's 19.2.1 — the floor bounds the pick to 19.4.3 and names what 19.5.1 waits
    # for, where it used to hold GitLab whole.
    wait_195 = "19.5.1 waits until nixci's runner (19.2.1) reaches 19.3"
    av = ["19.4.2", "19.4.3", "19.5.0", "19.5.1"]
    rv = ["19.2.6", "19.3.3", "19.4.1", "19.5.0", "19.5.1"]   # GitLab's runner releases
    check("floor cap: the newest the runner pairs with, the wait named",
          floor_cap("19.4.2", stops, av, "19.2.1", rv),
          ("19.4.3", "19.4.2 → 19.4.3 — the newest in one legal hop", wait_195))
    check("floor cap: nothing newer inside the floor — stays, the wait still named",
          floor_cap("19.4.3", stops, av, "19.2.1", rv)[0::2], ("19.4.3", wait_195))
    check("floor cap: a runner that caught up keeps nothing out",
          floor_cap("19.4.2", stops, av, "19.3.3", rv),
          ("19.5.1", "19.4.2 → 19.5.1 — the newest in one legal hop", ""))
    check("floor cap: a runner ahead pairs",
          floor_cap("19.4.2", stops, av, "19.5.1", rv)[0::2], ("19.5.1", ""))
    check("floor cap: a new major waits on the runner's major",
          floor_cap("19.11.2", ["17.5", "19.11"], ["19.11.3", "20.0.1"], "19.11.0",
                    ["19.11.1", "20.0.0"])[0::2],
          ("19.11.3", "20.0.1 waits until nixci's runner (19.11.0) reaches 20.0"))
    # The pair ([[gitlab-runner-floor]] part 2): a GitLab whose minor has no runner release
    # yet is no candidate — 19.5.1's runner came out a day after its server.
    check("floor cap: a minor with no runner release is no candidate — the newest pair "
          "is taken, the wait named",
          floor_cap("19.4.2", stops, av, "19.4.1", ["19.4.1"]),
          ("19.4.3", "19.4.2 → 19.4.3 — the newest in one legal hop",
           "19.5.1 waits for GitLab's 19.5 runner, not published yet"))
    check("runner plan: the pair — the newest runner patch of the minor GitLab lands on",
          runner_plan("19.5.1", "19.5.1", "19.4.1", rv),
          ("19.5.1", "pairs with GitLab 19.5.1"))
    check("runner plan: GitLab held by the floor — the runner pairs with where GitLab "
          "stays, and the next press finds the floor open",
          runner_plan("19.4.3", "19.5.1", "19.2.1", rv),
          ("19.4.1", "pairs with GitLab 19.4.3"))
    check("runner plan: a new major — the runner crosses first, GitLab follows",
          runner_plan("19.11.3", "20.0.1", "19.11.0", ["19.11.1", "20.0.0"]),
          ("20.0.0", "crosses to 20.0 ahead of GitLab 20.0.1 — no 20.x GitLab passes a "
                     "19.x runner"))
    check("runner plan: the running runner unread — no crossing guessed, it pairs",
          runner_plan("19.11.3", "20.0.1", None, ["19.11.1", "20.0.0"])[0], "19.11.1")
    check("runner plan: no runner release in the minor yet — None, and why",
          runner_plan("19.6.0", "19.6.0", "19.5.1", rv),
          (None, "GitLab has published no 19.6 runner yet"))

    # nixci's pin, GitLab's checksum and its signature ([[gitlab-runner-floor]] part 2). The
    # pin fixture is nixci's own file's shape: `inherit version;` and `inherit hash;` must not
    # count as the attrs.
    pin_text = ('{ lib, stdenvNoCC, fetchurl }:\nlet\n  version = "19.4.1";\n'
                '  hash = "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=";\nin\n'
                'stdenvNoCC.mkDerivation {\n  pname = "gitlab-runner";\n  inherit version;\n'
                '  src = fetchurl {\n    url = "https://x/v${version}/b";\n'
                '    inherit hash;\n  };\n}\n')
    check("runner pin: parsed",
          parse_runner_pin(pin_text),
          {"version": "19.4.1", "hash": "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY="})
    moved_pin = rewrite_runner_pin(pin_text, "19.5.1", "sha256-new=")
    check("runner pin: the rewrite moves its two lines and nothing else",
          (parse_runner_pin(moved_pin),
           moved_pin.replace('"19.5.1"', '"19.4.1"').replace(
               "sha256-new=", "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=")
           == pin_text),
          ({"version": "19.5.1", "hash": "sha256-new="}, True))
    for label, bad in (("a doubled version", pin_text.replace("in\n", '  version = "1.2.3";\nin\n')),
                       ("no hash attr", pin_text.replace("  hash = ", "  sha = ")),
                       ("a version that is not X.Y.Z", pin_text.replace('"19.4.1"', '"19.4"'))):
        try:
            parse_runner_pin(bad)
            check("runner pin: refuses %s" % label, "parsed", "ValueError")
        except ValueError:
            check("runner pin: refuses %s" % label, True, True)
    check("hex → SRI against the measured pair (v19.4.1's binary, 2026-10-27)",
          hex_to_sri("5a159b36c5ff54fda9248e00bb0cdfb62c1112ab3741f5282c04a41e94da1306"),
          "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=")
    sums_fx = ("5a159b36c5ff54fda9248e00bb0cdfb62c1112ab3741f5282c04a41e94da1306\t"
               "binaries/gitlab-runner-linux-amd64\n"
               "0f5c1c1d0e9a5c8b1f1d1f8e4a4b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d\t"
               "binaries/gitlab-runner-linux-amd64-fips\n")
    check("release.sha256: the exact name's line, never its -fips neighbour",
          release_sha256_entry(sums_fx)[:8], "5a159b36")
    for label, bad in (("a missing entry", sums_fx.splitlines()[1]),
                       ("a doubled entry", sums_fx + sums_fx.splitlines()[0] + "\n")):
        try:
            release_sha256_entry(bad)
            check("release.sha256: refuses %s" % label, "read", "ValueError")
        except ValueError:
            check("release.sha256: refuses %s" % label, True, True)
    # gpgv's status lines as v19.4.1's release.sha256 produced them (2026-10-27), and the ways
    # a verdict must refuse: a bad signature, an expired, revoked or unknown key, a valid
    # signature by another key, and no status at all.
    good_status = (
        "[GNUPG:] NEWSIG\n[GNUPG:] KEY_CONSIDERED %s 0\n"
        "[GNUPG:] SIG_ID KqFuHuSCHbJPsKsF4Lwy1+doaAM 2026-09-24 1790228197\n"
        "[GNUPG:] GOODSIG 6C57C29C6BA75A4E GitLab, Inc. <support@gitlab.com>\n"
        "[GNUPG:] VALIDSIG %s 2026-09-24 1790228197 0 4 0 1 8 00 %s\n"
        % (RUNNER_KEY_FPR, RUNNER_KEY_FPR, RUNNER_KEY_FPR))
    check("signature: GitLab's good, valid signature passes",
          gpg_status_verdict(good_status, RUNNER_KEY_FPR), None)
    other = "5B625A6314C24AA53829ACBDDA99C594BA114B18"
    for label, status, want in (
            ("a bad signature", good_status.replace("GOODSIG", "BADSIG"), "signature BADSIG"),
            ("an expired key", good_status.replace("GOODSIG", "EXPKEYSIG"),
             "signature EXPKEYSIG"),
            ("a revoked key", good_status.replace("GOODSIG", "REVKEYSIG"),
             "signature REVKEYSIG"),
            ("an unknown key",
             "[GNUPG:] NEWSIG\n[GNUPG:] ERRSIG 6C57C29C6BA75A4E 1 8 00 1790228197 9 -\n"
             "[GNUPG:] NO_PUBKEY 6C57C29C6BA75A4E\n", "signature ERRSIG"),
            ("another key's valid signature", good_status.replace(
                " 00 %s" % RUNNER_KEY_FPR, " 00 %s" % other),
             "signed by %s, not GitLab's release key %s" % (other, RUNNER_KEY_FPR)),
            ("no status at all", "", "no good signature in gpgv's status")):
        check("signature: refuses %s" % label, gpg_status_verdict(status, RUNNER_KEY_FPR), want)
    # The wiring, with gpgv itself: the release.sha256-shaped fixture above, signed by a key
    # made for this test (NOT a release key — its uid says so), served through the stubbed
    # fetch. verify_runner_release end to end: the good pair yields the binary's hash, one
    # changed byte is refused, and the fixture's own good signature is refused once the
    # pinned key is GitLab's.
    fx_key = base64.b64decode(
        "mDMEauCVcxYJKwYBBAHaRw8BAQdAlcP9GYlAZXs1aNrPBceExdgxkqYGolGbVc2/5NoK4A60MG1h"
        "bmFtZXNoIHByZXNzIHNlbGYtdGVzdCBrZXkgKE5PVCBhIHJlbGVhc2Uga2V5KYiQBBMWCgA4FiEE"
        "W2JaYxTCSqU4Kay92pnFlLoRSxgFAmrglXMCGwMFCwkIBwIGFQoJCAsCBBYCAwECHgECF4AACgkQ"
        "2pnFlLoRSxgELAD/U1BbhrbYGSdI9igTKGorfZBmFN4Q4p1JbGhbKzXW+pAA/1/DibBkWsCqwKeY"
        "kTzW8rQB5sKF5eb48r42uGpfo/sM")
    fx_sig = ("-----BEGIN PGP SIGNATURE-----\n\n"
              "iHUEABYKAB0WIQRbYlpjFMJKpTgprL3amcWUuhFLGAUCauCVcwAKCRDamcWUuhFL\n"
              "GJLDAP9fVBrHdZcahpFCUxowuDlF7VAyA+fL8f5LEYsj4xiJ9wD/UY9QQUNl2EWA\n"
              "gGVItYT0remtr69YL6m7KxvF+0pCCAQ=\n=nOor\n-----END PGP SIGNATURE-----\n")
    fxd = tempfile.mkdtemp(prefix="press-runner-fx-")
    with open(os.path.join(fxd, "key.gpg"), "wb") as f:
        f.write(fx_key)
    served = {"release.sha256": sums_fx, "release.sha256.asc": fx_sig}
    real_v = (_http_get, RUNNER_KEYRING, RUNNER_KEY_FPR)
    globals().update(_http_get=lambda url: served[url.rsplit("/", 1)[-1]],
                     RUNNER_KEYRING=os.path.join(fxd, "key.gpg"), RUNNER_KEY_FPR=other)
    try:
        check("gpgv: the signed fixture yields its binary's hash",
              verify_runner_release("19.4.1"),
              "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=")
        served["release.sha256"] = sums_fx.replace("5a159b36", "5a159b37")
        try:
            verify_runner_release("19.4.1")
            check("gpgv: one changed byte is refused", "verified", "ValueError")
        except ValueError as e:
            check("gpgv: one changed byte is refused", "signature BADSIG" in str(e), True)
        served["release.sha256"] = sums_fx
        globals()["RUNNER_KEY_FPR"] = real_v[2]
        try:
            verify_runner_release("19.4.1")
            check("gpgv: a good signature by any key but GitLab's is refused",
                  "verified", "ValueError")
        except ValueError as e:
            check("gpgv: a good signature by any key but GitLab's is refused",
                  "not GitLab's release key" in str(e), True)
    finally:
        (globals()["_http_get"], globals()["RUNNER_KEYRING"],
         globals()["RUNNER_KEY_FPR"]) = real_v
        shutil.rmtree(fxd, ignore_errors=True)
    # The keyring this build ships (hosts/msa2/press.nix dearmors the repo's key file
    # into it) holds GitLab's release key by its pinned fingerprint — read with gpg, never
    # assumed. An unset or unreadable keyring answers otherwise, and fails the check.
    try:
        with tempfile.TemporaryDirectory(prefix="press-gpg-") as gh:
            p = subprocess.run(["gpg", "--homedir", gh, "--show-keys", "--with-colons",
                                RUNNER_KEYRING], capture_output=True, text=True)
        shipped = (p.returncode, RUNNER_KEY_FPR in [ln.split(":")[9] for ln in
                                                    p.stdout.splitlines()
                                                    if ln.startswith("fpr:")])
    except (OSError, IndexError) as e:
        shipped = ("unread", str(e)[:80])
    check("the shipped release keyring holds GitLab's key %s (RUNNER_KEYRING=%r)"
          % (RUNNER_KEY_FPR, RUNNER_KEYRING), shipped, (0, True))
    check("pin tag embeds digest12",
          _pin_tag("19.3.0-ee.0", "sha256:cccc5555666677778888"),
          "19.3.0-ee.0-cccc55556666")

    check("hub page: digestless entries are skipped",
          parse_hub_page({"results": [
              {"name": "19.3.0-ee.0", "digest": "sha256:abc"},
              {"name": "19.2.9-ee.0", "digest": ""},
              {"name": "nightly", "digest": "sha256:zzz"}]},
              r"\d+\.\d+\.\d+-ee\.0"),
          {"19.3.0": {"tag": "19.3.0-ee.0", "digest": "sha256:abc"}})
    check("skew heal: only the behind instance moves",
          instance_moves("19.3.0", "19.2.2", "19.3.0"),
          {"msa2": False, "forge": True})
    check("both current: nothing moves",
          instance_moves("19.3.0", "19.3.0", "19.3.0"),
          {"msa2": False, "forge": False})

    saved_g = _state.get("gitlab")
    saved_r = _state.pop("nixci_runner", None)   # these clauses carry no runner move
    _state["gitlab"] = {"outcome": "hop", "current": "19.2.2",
                        "forge_current": "19.2.2", "target": "19.3.0",
                        "runner": "19.3.2",
                        "moves": {"msa2": True, "forge": True}}
    # Each half rides the title of the repo that carries it: msa2's manamesh's, the forge's
    # forgebee's ([[press-reads-forge-pin]]).
    check("gitlab summary is instance-honest: both halves move, each titled in its own repo",
          (gitlab_title_suffix(), sibling_title_suffix("forgebee"), gitlab_summary()),
          ("; gitlab 19.2.2 → 19.3.0", "; gitlab 19.2.2 → 19.3.0",
           "gitlab: msa2 19.2.2 → 19.3.0 (runner 19.3.2); forge 19.2.2 → 19.3.0"))
    _state["gitlab"].update(current="19.3.0", moves={"msa2": False, "forge": True})
    check("forge-only catch-up hop: forgebee's title claims it, no other repo's does",
          (gitlab_title_suffix(), sibling_title_suffix("forgebee"),
           sibling_title_suffix("wallbee"), gitlab_summary()),
          ("", "; gitlab 19.2.2 → 19.3.0", "", "gitlab: forge 19.2.2 → 19.3.0"))
    _state["gitlab"] = saved_g
    if saved_r is not None:
        _state["nixci_runner"] = saved_r

    # resolve_gitlab end to end, every input stubbed ([[gitlab-runner-floor]]): the shape of
    # the 2026-10-22 press takes 19.4.3 on both instances and names 19.5.1's wait; the next
    # press holds at 19.4.3 with that wait as its reason and writes nothing; a runner that
    # reports no version holds; and with nothing newer published the runner is never asked.
    gws = tempfile.mkdtemp(prefix="press-gitlab-")
    D = {v: "sha256:" + c * 64 for v, c in (("19.4.2", "2"), ("19.4.3", "3"),
                                            ("19.5.0", "5"), ("19.5.1", "6"))}
    R = {"19.4.1": "sha256:" + "a" * 64, "19.5.1": "sha256:" + "b" * 64}
    pub = {"gitlab/gitlab-ee": {v: {"tag": v + "-ee.0", "digest": d} for v, d in D.items()},
           "gitlab/gitlab-runner": {v: {"tag": "v" + v, "digest": d} for v, d in R.items()}}
    seen = {"forge": "19.4.2", "runner": "19.2.1", "asked": 0}

    def _runner_stub(token):
        seen["asked"] += 1
        return seen["runner"]
    for path, image, tag, digest in (
            ("app/gitlab/image.nix", "gitlab/gitlab-ee", "19.4.2-ee.0-222222222222",
             D["19.4.2"]),
            (GITLAB_RUNNER_RECIPE["path"], "gitlab/gitlab-runner", "v19.4.1-aaaaaaaaaaaa",
             R["19.4.1"])):
        os.makedirs(os.path.dirname(os.path.join(gws, path)), exist_ok=True)
        with open(os.path.join(gws, path), "w") as f:
            f.write('{ pkgs }:\npkgs.dockerTools.pullImage {\n  imageName = "%s";\n'
                    '  imageDigest = "%s";\n  hash = "sha256-old=";\n'
                    '  finalImageTag = "%s";\n}\n' % (image, digest, tag))
    # The forge's recipe in a forgebee tree of its own, beside the workspace, as a walk hands
    # it the plan's trees: read and written for real ([[press-reads-forge-pin]]).
    fws = os.path.join(gws, "forgebee")
    fpath = os.path.join(fws, FORGE_RECIPE["path"])
    os.makedirs(os.path.dirname(fpath))
    forge_text = ('{ pkgs }:\npkgs.dockerTools.pullImage {\n  imageName = "gitlab/gitlab-ee";\n'
                  '  imageDigest = "%s";\n  hash = "sha256-old=";\n  finalImageName = "gitlab-ee";\n'
                  '  finalImageTag = "19.4.2-ee.0-222222222222";\n  arch = "amd64";\n}\n'
                  % D["19.4.2"])
    with open(fpath, "w") as f:
        f.write(forge_text)
    fetched = []

    def _prefetch_stub(*a, **k):
        fetched.append(a)
        return "sha256-new="
    real_g = (WORK_DIR, _http_get, hub_versions, forge_current_version,
              nixci_runner_version, prefetch_image, verify_runner_release,
              prefetch_runner_binary, SIBLING_DIRS)
    saved_gstate = json.dumps(_state)
    globals().update(
        WORK_DIR=gws,
        SIBLING_DIRS={},
        _http_get=lambda url: seeded_yml,
        hub_versions=lambda image, *a: pub[image],
        nixci_runner_version=_runner_stub,
        prefetch_image=_prefetch_stub)
    try:
        # No tree of forgebee in the walk: the forge's pin is unread, so the whole hop holds
        # by name and nothing is written — msa2's half never moves without the forge's. A dry
        # walk reads both pins too, and holds alike.
        before_real = open(os.path.join(gws, "app/gitlab/image.nix")).read()
        for dry in (False, True):
            resolve_gitlab("t", dry=dry)
            check("gitlab e2e%s: no tree of forgebee holds the whole hop by name, nothing "
                  "written" % (" (dry)" if dry else ""),
                  (_state["gitlab"]["outcome"],
                   "this walk has no tree of forgebee" in _state["gitlab"]["reason"],
                   open(os.path.join(gws, "app/gitlab/image.nix")).read() == before_real,
                   _state["nixci_runner"]["target"]),
                  ("held", True, True, None))
        globals()["SIBLING_DIRS"] = {"forgebee": fws}
        with open(fpath, "w") as f:
            f.write(forge_text.replace("  finalImageTag", "  # finalImageTag"))
        resolve_gitlab("t")
        check("gitlab e2e: a forge recipe that breaks the contract holds the whole hop by name",
              (_state["gitlab"]["outcome"],
               "the forge's GitLab pin is unread in forgebee's app/forge/image.nix: recipe "
               "finalImageTag: 0 matches" in _state["gitlab"]["reason"],
               open(os.path.join(gws, "app/gitlab/image.nix")).read() == before_real),
              ("held", True, True))
        with open(fpath, "w") as f:
            f.write(forge_text)
        free_1942 = pick_target("19.4.2", parse_stops(seeded_yml),
                                sorted(pub["gitlab/gitlab-ee"]))[0]
        seen["asked"] = 0
        resolve_gitlab("t", dry=True)
        g = _state["gitlab"]
        check("gitlab e2e (dry): reads both pins in their trees, names the target, asks no "
              "runner, downloads and writes nothing",
              (g.get("outcome"), g.get("current"), g.get("forge_current"), g.get("target"),
               g.get("moves"), seen["asked"], fetched,
               open(os.path.join(gws, "app/gitlab/image.nix")).read() == before_real,
               open(fpath).read() == forge_text),
              ("dry", "19.4.2", "19.4.2", free_1942, {"msa2": True, "forge": True}, 0, [],
               True, True))
        resolve_gitlab("t")
        g = _state["gitlab"]
        forge_now = open(fpath).read()
        check("gitlab e2e: the 2026-10-22 shape takes 19.4.3 on both instances — the forge's "
              "recipe in forgebee's tree, as amd64, its hash msa2's with nothing fetched twice "
              "— and names the wait",
              (g.get("outcome"), g.get("target"), g.get("moves"), g.get("runner"),
               parse_recipe(open(os.path.join(gws, "app/gitlab/image.nix")).read())
               ["finalImageTag"], parse_recipe(forge_now)["finalImageTag"],
               '  hash = "sha256-new=";' in forge_now, '  arch = "amd64";' in forge_now,
               (g.get("forge_recipe") or {}).get("tag"),
               [(a[0], a[2]) for a in fetched], gitlab_summary(),
               sibling_title_suffix("forgebee")),
              ("hop", "19.4.3", {"msa2": True, "forge": True}, "19.4.1",
               "19.4.3-ee.0-333333333333", "19.4.3-ee.0-333333333333", True, True,
               "19.4.3-ee.0-333333333333",
               [("gitlab/gitlab-ee", "amd64"), ("gitlab/gitlab-runner", "amd64")],
               "gitlab: msa2 19.4.2 → 19.4.3 (runner 19.4.1); forge 19.4.2 → 19.4.3; "
               + wait_195, "; gitlab 19.4.2 → 19.4.3"))
        pair_1943 = {"target": "19.4.1", "why": "pairs with GitLab 19.4.3"}
        check("gitlab e2e: nixci's runner planned to pair with that 19.4.3",
              _state["nixci_runner"], pair_1943)
        before = open(os.path.join(gws, "app/gitlab/image.nix")).read()
        resolve_gitlab("t")
        check("gitlab e2e: the next press reads the forge at 19.4.3 in its tree and holds "
              "there with the wait as its reason, writing nothing — and the stuck runner is "
              "planned to pair with where GitLab stays, so the press after finds the floor open",
              (_state["gitlab"]["outcome"], _state["gitlab"].get("forge_current"),
               gitlab_summary(),
               open(os.path.join(gws, "app/gitlab/image.nix")).read() == before,
               open(fpath).read() == forge_now, _state["nixci_runner"]),
              ("held", "19.4.3", "gitlab: HELD — at 19.4.3; " + wait_195, True, True,
               pair_1943))
        seen["runner"] = None
        resolve_gitlab("t")
        check("gitlab e2e: a runner that reports no version holds by name, and nixci's "
              "runner still pairs with where GitLab stays",
              (_state["gitlab"]["outcome"],
               "no live runner manager reported a version" in _state["gitlab"]["reason"],
               _state["nixci_runner"]),
              ("held", True, pair_1943))
        pub["gitlab/gitlab-ee"] = {v: i for v, i in pub["gitlab/gitlab-ee"].items()
                                   if v in ("19.4.2", "19.4.3")}
        seen["asked"] = 0
        resolve_gitlab("t")
        check("gitlab e2e: nothing newer published — current, the runner is never asked, "
              "and a runner patch could still move",
              (_state["gitlab"]["outcome"], seen["asked"], _state["nixci_runner"]),
              ("current", 0, pair_1943))

        # The press this change exists for ([[gitlab-runner-floor]] part 2): nixci's runner on
        # 19.4.1, both GitLabs on 19.4.3, 19.5.1 and its runner published — GitLab and nixci's
        # runner move to 19.5.1 as a pair in one press, the forge's recipe with them.
        pub["gitlab/gitlab-ee"] = {v: {"tag": v + "-ee.0", "digest": d} for v, d in D.items()}
        seen["runner"] = "19.4.1"
        resolve_gitlab("t")
        nws = os.path.join(gws, "nixci")
        os.makedirs(os.path.join(nws, "modules"))
        npath = os.path.join(nws, NIXCI_RUNNER_PIN["path"])
        with open(npath, "w") as f:
            f.write(pin_text)
        nixci = {"name": "nixci", "workdir": nws}
        globals().update(verify_runner_release=lambda v: "sha256-good=",
                         prefetch_runner_binary=lambda v: "sha256-good=")
        wrote = nixci_runner_write(nixci)
        check("gitlab e2e: the pair — both GitLabs and nixci's runner to 19.5.1 in one press",
              (_state["gitlab"]["outcome"], _state["gitlab"]["target"], wrote,
               parse_runner_pin(open(npath).read()),
               parse_recipe(open(fpath).read())["finalImageTag"], gitlab_summary(),
               sibling_title_suffix("nixci"), sibling_title_suffix("forgebee")),
              ("hop", "19.5.1", [NIXCI_RUNNER_PIN["path"]],
               {"version": "19.5.1", "hash": "sha256-good="}, "19.5.1-ee.0-666666666666",
               "gitlab: msa2 19.4.3 → 19.5.1 (runner 19.5.1); forge 19.4.3 → 19.5.1; "
               "nixci's runner 19.4.1 → 19.5.1 (pairs with GitLab 19.5.1)",
               "; gitlab-runner 19.4.1 → 19.5.1", "; gitlab 19.4.3 → 19.5.1"))
        check("runner write: the pin already there — current, nothing written",
              (nixci_runner_write(nixci), _state["nixci_runner"]["outcome"]),
              ([], "current"))

        def runner_case(pin_version, verify, prefetch, plan=("19.5.1", "pairs")):
            """One nixci write against a pin at `pin_version`: (paths, outcome, reason,
            the pin file untouched)."""
            if pin_version:
                with open(npath, "w") as f:
                    f.write(pin_text.replace('"19.4.1"', '"%s"' % pin_version))
            elif os.path.exists(npath):
                os.unlink(npath)
            before = open(npath).read() if pin_version else None
            _state["nixci_runner"] = {"target": plan[0], "why": plan[1]}
            globals().update(verify_runner_release=verify, prefetch_runner_binary=prefetch)
            w = nixci_runner_write(nixci)
            r = _state["nixci_runner"]
            return (w, r.get("outcome"), r.get("reason") or "",
                    (open(npath).read() == before) if pin_version else None)

        def refuse(v):
            raise ValueError("GitLab's release.sha256 for v%s: signature EXPKEYSIG (gpgv rc=0)"
                             % v)
        w, o, why, same = runner_case("19.4.1", refuse, lambda v: "sha256-good=")
        check("runner write: a refused signature holds it by name, the pin untouched, "
              "GitLab's hop going on — the receipt says the pair is split",
              (w, o, "signature EXPKEYSIG" in why, same, _state["gitlab"]["outcome"],
               runner_clause().startswith("nixci's runner HELD — v19.5.1: ")),
              ([], "held", True, True, "hop", True))
        w, o, why, same = runner_case("19.4.1", lambda v: "sha256-good=",
                                      lambda v: "sha256-other=")
        check("runner write: bytes that do not hash to GitLab's checksum hold, untouched",
              (w, o, "the downloaded binary hashes sha256-other=" in why, same),
              ([], "held", True, True))
        w, o, why, same = runner_case("19.6.0", refuse, refuse)
        check("runner write: a pin ahead of the plan is never moved down — nothing fetched",
              (w, o, same), ([], "current", True))
        w, o, why, same = runner_case(None, refuse, refuse)
        check("runner write: an unreadable pin holds by name",
              (w, o, "its pin unreadable at %s" % NIXCI_RUNNER_PIN["path"] in why),
              ([], "held", True))
        w, o, why, same = runner_case("19.4.1", refuse, refuse,
                                      plan=(None, "GitLab's inputs unreadable — nothing "
                                                  "to pair with"))
        check("runner write: no plan holds with the plan's own reason, untouched",
              (w, o, why, same),
              ([], "held", "GitLab's inputs unreadable — nothing to pair with", True))
    finally:
        (globals()["WORK_DIR"], globals()["_http_get"],
         globals()["hub_versions"], globals()["forge_current_version"],
         globals()["nixci_runner_version"], globals()["prefetch_image"],
         globals()["verify_runner_release"], globals()["prefetch_runner_binary"],
         globals()["SIBLING_DIRS"]) = real_g
        _state.clear()
        _state.update(json.loads(saved_gstate))
        shutil.rmtree(gws, ignore_errors=True)

    # --- the walker ([[press-recipe-versions]] part 1) + the sidecar's pairing --------
    # Every decision is pure and proven here; the registry is stubbed the way every other
    # fetch in this file is, and the walk runs end to end in a scratch workspace.
    check("registry split: library image", registry_split("nginx"),
          ("registry-1.docker.io", "library/nginx"))
    check("registry split: hub user image", registry_split("factoriotools/factorio"),
          ("registry-1.docker.io", "factoriotools/factorio"))
    check("registry split: ghcr", registry_split("ghcr.io/felddy/foundryvtt"),
          ("ghcr.io", "felddy/foundryvtt"))
    check("registry split: quay", registry_split("quay.io/podman/stable"),
          ("quay.io", "podman/stable"))
    check("registry split: explicit docker.io", registry_split("docker.io/library/redis"),
          ("registry-1.docker.io", "library/redis"))
    check("challenge parse",
          parse_challenge('Bearer realm="https://auth.docker.io/token",'
                          'service="registry.docker.io",scope="repository:library/nginx:pull"'),
          {"realm": "https://auth.docker.io/token", "service": "registry.docker.io",
           "scope": "repository:library/nginx:pull"})
    check("label: strip the pin suffix", recipe_label("1.31.3-alpine-4a73073bd557"),
          "1.31.3-alpine")
    try:
        recipe_label("1.31.3-alpine")
        check("label: no pin suffix refuses", "no error", "ValueError")
    except ValueError:
        pass
    check("next label keeps the suffix", next_label("1.31.3-alpine", "1.31.5"), "1.31.5-alpine")
    check("next label: channel suffix", next_label("2.0.77-stable", "2.0.78"), "2.0.78-stable")
    check("next label: bare", next_label("14.365.0", "14.367.0"), "14.367.0")
    check("successor: bounded alpine", successor_tag("18-alpine"), "19-alpine")
    check("successor: bounded bare", successor_tag("8"), "9")
    check("successor: floating names have none",
          [successor_tag(t) for t in ("alpine", "latest", "stable", "release", "v5",
                                      "8.10-alpine")], [None] * 6)
    cfg = {"config": {"Env": ["PATH=/x", "GOSU_VERSION=1.19", "PG_VERSION=18.6-1.pgdg13+2"],
                      "Labels": {"org.opencontainers.image.version": "v14.367.0"}}}
    check("version: env route, Debian suffix stripped",
          image_version(cfg, ("env", "PG_VERSION")), "18.6")
    check("version: label route, v dropped",
          image_version(cfg, ("label", "org.opencontainers.image.version")), "14.367.0")
    try:
        image_version(cfg, ("env", "NGINX_VERSION"))
        check("version: missing env refuses", "no error", "ValueError")
    except ValueError:
        pass
    try:
        image_version({"config": {"Labels": {"org.opencontainers.image.version": "nightly"}}},
                      ("label", "org.opencontainers.image.version"))
        check("version: non-numeric label refuses (kestra's `nightly`)", "no error", "ValueError")
    except ValueError:
        pass
    tracked_recipe = ('{ pkgs }:\nlet\n  trackedTag = "alpine";\n'
                      '  versionFrom = "env:NGINX_VERSION";\nin\n'
                      'pkgs.dockerTools.pullImage {\n  imageName = "nginx";\n'
                      '  imageDigest = "sha256:old";\n  hash = "sha256-old=";\n'
                      '  finalImageName = "nginx";\n'
                      '  finalImageTag = "1.31.3-alpine-4a73073bd557";\n'
                      '  os = "linux";\n  arch = "amd64";\n}\n')
    check("tracking: parsed", parse_tracking(tracked_recipe),
          {"tag": "alpine", "route": ("env", "NGINX_VERSION"), "lockstep": None,
           "bar": None, "base_config": None, "majors": None})
    check("tracking: opt-out is None", parse_tracking(seeded_recipe), None)
    try:
        parse_tracking(tracked_recipe.replace('"env:NGINX_VERSION"', '"file:/x"'))
        check("tracking: bad route refuses", "no error", "ValueError")
    except ValueError:
        pass
    try:
        parse_tracking(tracked_recipe.replace("let\n", 'let\n  versionFrom = "env:X";\n'))
        check("tracking: duplicate versionFrom refuses", "no error", "ValueError")
    except ValueError:
        pass
    check("netbird decision: equal → current", netbird_decision("0.77.1", "0.77.1")[0], "current")
    check("netbird decision: host newer → hop", netbird_decision("0.77.0", "0.77.1")[0], "hop")
    check("netbird decision: host older → held", netbird_decision("0.77.1", "0.77.0")[0], "held")

    # --- the image-line homes ([[press-recipe-versions]] part 3): the parser, pure --------
    D1, D2 = "sha256:" + "1" * 64, "sha256:" + "2" * 64
    p = parse_image_line("  image: python:3.12-alpine@%s  # tracked: 3.12-alpine" % D1)
    check("image line: CI single-line, a tracked marker",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"], p.get("error")),
          ("image", "python", "3.12-alpine", D1, ("tracked", "3.12-alpine"), None))
    p = parse_image_line("    name: nixos/nix:2.34.8@%s  # tracked: *.*.*" % D1)
    check("image line: the block form's name: line, a shape",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"]),
          ("name", "nixos/nix", "2.34.8", D1, ("tracked", "*.*.*")))
    p = parse_image_line("  image: nixos/nix:2.34.8@%s  # tracked: *.*-r*" % D1)
    check("image line: a shape whose stars sit in two runs is an error — the lint fails "
          "closed and the walk holds it by name",
          (p["marker"], "2 runs" in (p.get("error") or "")), (("tracked", "*.*-r*"), True))
    p = parse_image_line('    image = "moby/buildkit:rootless@%s"  # tracked: rootless' % D1,
                         toml=True)
    check("image line: TOML image = \"…\", the marker after the quote",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"]),
          ("image", "moby/buildkit", "rootless", D1, ("tracked", "rootless")))
    check("image line: a TOML name = is a runner, never an image",
          parse_image_line('    name = "manamesh-ci"', toml=True), None)
    p = parse_image_line("    containerImage: docker.io/library/alpine:3")
    check("image line: a bare kestra tag parses with no digest and no marker",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"]),
          ("containerImage", "docker.io/library/alpine", "3", None, None))
    p = parse_image_line("    name: dnd-worker:ci   # loaded: app/dnd-worker/image.nix — store-built")
    check("image line: a loaded marker with prose after it",
          (p["image"], p["tag"], p["digest"], p["marker"]),
          ("dnd-worker", "ci", None, ("loaded", "app/dnd-worker/image.nix")))
    p = parse_image_line("    image: ${NGINX_IMAGE:?store-loaded image (modules/nginx-alpine-image.nix)}")
    check("image line: compose interpolation is never a reference",
          (p["interp"], p.get("image"), p.get("error")), (True, None, None))
    check("image line: a comment line never parses", parse_image_line("# image: nginx:alpine"), None)
    check("image line: a valueless image: opens the block form",
          parse_image_line("  image:")["empty"], True)
    check("image line: a quoted value",
          parse_image_line('  image: "python:3.12"  # tracked: 3.12')["tag"], "3.12")
    p = parse_image_line("  image: nginx:alpine  # tracked: alpine  # loaded: x")
    check("image line: two markers is an error", "two markers" in p.get("error", ""), True)
    p = parse_image_line("  image: nixos/nix:2.34.8@%s  # held: the volume is seeded from this image — [[x]]" % D1)
    check("image line: a hold carries its reason to the end of the line",
          (p["marker"], p["digest"]), (("held", "the volume is seeded from this image — [[x]]"), D1))
    check("image line: a marker with no value is empty, not a crash",
          parse_image_line("  image: a:b  # tracked:")["marker"], ("tracked", ""))
    p = parse_image_line("  image: nginx:alpine@sha256:abc  # tracked: alpine")
    check("image line: a short digest is not a reference",
          "not an image reference" in p.get("error", ""), True)
    p = parse_image_line("  image: nginx:alpine junk")
    check("image line: text after the reference is an error",
          "text after the reference" in p.get("error", ""), True)
    check("rewrite_image_lines: only the listed lines move, comment and quotes kept",
          rewrite_image_lines('a\n  image = "x:1@%s"  # tracked: 1\n  image = "x:1@%s"\n'
                              % (D1, D1), [2], "x:1@" + D1, "x:2@" + D2),
          'a\n  image = "x:2@%s"  # tracked: 1\n  image = "x:1@%s"\n' % (D2, D1))
    try:
        rewrite_image_lines("a\nb\n", [1], "x", "y")
        check("rewrite_image_lines: a line without the reference refuses", "no raise", "raise")
    except ValueError:
        check("rewrite_image_lines: a line without the reference refuses", "raise", "raise")
    check("images summary: an unresolved run says so", images_summary(),
          "images: not resolved this run")

    # The walk end to end against a stubbed registry (token challenge included), in a
    # scratch workspace: same digest → current (and a bounded tag reports its successor);
    # a moved tag → the target label from the config blob — dry writes nothing, a real run
    # prefetches (stubbed) and rewrites the three pin lines; an unreadable manifest holds
    # THAT recipe by name while its neighbours still resolve; an unreadable version holds;
    # a failed prefetch holds and leaves the file untouched; the opt-out is skipped.
    # --- the walker (part 1 + part 2): pure pieces first ---------------------------------
    check("shape_re: one group per numeric run, matched in full",
          (bool(shape_re("v*.*.*").fullmatch("v1.3.37")),
           bool(shape_re("v*.*.*").fullmatch("v1.3.37-no-plugins")),
           bool(shape_re("*.*.*").fullmatch("1.3.2")),
           bool(shape_re("v*.*.*").fullmatch("v1.161.0rc1"))),
          (True, False, True, False))
    kestra_tags = ["develop", "develop-slim", "v2.0.0-rc14", "v2.0.0-rc14-no-plugins",
                   "latest", "latest-lts", "v1.3", "v1.3.37", "v1.3.37-no-plugins",
                   "v1.3.37-slim", "v1.3.19", "v1.3.33"]
    check("pick: the highest full match — pre-releases, minors and variants fall out",
          pick_version_tag(kestra_tags, "v*.*.*"), ("v1.3.37", "1.3.37", []))
    check("pick: bgutil's shape without the v; sha and channel tags ignored",
          pick_version_tag(["sha-7511309-node", "1.3.2-node", "1.3.2", "node", "latest",
                            "master-node", "1.3.1", "1.3.0-deno"], "*.*.*"),
          ("1.3.2", "1.3.2", []))
    check("pick: calver sorts numerically; commit-hash tags never match",
          pick_version_tag(["39bc900ac930a060041bb819ecda0ffd8e502189-arm64", "v0.2607.0",
                            "v0.2608.0", "latest"], "v*.*.*"),
          ("v0.2608.0", "0.2608.0", []))
    check("pick: a newer-looking tag OUTSIDE the shape is warned, not picked (the scheme "
          "change that would otherwise read current forever); a different arity is a "
          "different scheme (mautrix's v26.08 alias), never a warning",
          pick_version_tag(["v1.3.37", "1.4", "26.08", "1.4.0-beta", "v2.0.0-rc1",
                            "1.3.38-node", "2.0.0"], "v*.*.*"),
          ("v1.3.37", "1.3.37", ["2.0.0", "1.3.38-node"]))
    try:
        pick_version_tag(["latest", "sha-abc", "1.2"], "v*.*.*")
        check("pick: zero matches raises (a hold, never a wrong pick)", "no raise", "raise")
    except ValueError as e:
        check("pick: zero matches raises (a hold, never a wrong pick)",
              "no tag matches shape v*.*.*" in str(e), True)
    # A shape with fixed numbers reads its WHOLE version ([[press-shape-literal-runs]]): Font
    # Awesome's `6.*.*`, whose 7.0.0 to 7.3.1 are tagged beside 6.7.2 — the stars alone read
    # 6.7.2 as 7.2 and warned of none (measured 2026-12-01) — and Jellyfin's old `10.11.*`,
    # whose move to 10.11.12 the stars alone would have labelled `12`.
    fa_tags = ["6.7.1", "6.7.2", "6.6.0", "7.0.0", "7.2.0", "7.3.0", "7.3.1", "7.1.0-beta1",
               "5.15.4", "v4.7.0"]
    check("pick: a shape with a fixed major reads its whole version, and the newer major "
          "outside it is warned",
          pick_version_tag(fa_tags, "6.*.*"), ("6.7.2", "6.7.2", ["7.3.1", "7.3.0", "7.2.0"]))
    jf_tags = ["10.11.10", "10.11.12", "10.11.11", "10.10.7", "10.11.12-amd64", "12.0.1",
               "12.4.1", "2.4"]
    jf_tag, jf_version, jf_outside = pick_version_tag(jf_tags, "10.11.*")
    check("pick: Jellyfin's old 10.11.* labels a move by its whole version, never by its last "
          "number, and warns of the majors beyond it",
          (jf_tag, jf_version, jf_outside, next_label("10.11.11", jf_version)),
          ("10.11.12", "10.11.12", ["12.4.1", "12.0.1"], "10.11.12"))
    check("pick: a pre-release line reads the one run its star stands in (bpmn-auto-layout)",
          pick_version_tag(["v2.0.0-alpha.0", "v2.0.0-alpha.2", "v1.3.0"], "v2.0.0-alpha.*"),
          ("v2.0.0-alpha.2", "2", []))
    check("shape_version_atoms: the one dotted run that holds every star",
          [shape_version_atoms(s) for s in ("v*.*.*", "*.*.*-slim", "6.*.*", "10.11.*",
                                            "v2.0.0-alpha.*", "*-alpine3.20")],
          [["*", "*", "*"], ["*", "*", "*"], ["6", "*", "*"], ["10", "11", "*"], ["*"], ["*"]])
    check("shape_tag: the tag a version makes, which the press reads the version back from",
          [(shape_tag(s, v), pick_version_tag([shape_tag(s, v)], s)[1])
           for s, v in (("6.*.*", "6.7.2"), ("v*.*.*", "1.3.37"), ("v2.0.0-alpha.*", "2"),
                        ("*.*.*-slim", "1.2.3"))],
          [("6.7.2", "6.7.2"), ("v1.3.37", "1.3.37"), ("v2.0.0-alpha.2", "2"),
           ("1.2.3-slim", "1.2.3")])
    check("shape_tag: a version spelled around a fixed major makes no tag the shape matches",
          bool(shape_re("v12.*.*").fullmatch(shape_tag("v12.*.*", "2.0"))), False)
    for bad, why in (("*.*-r*", "2 runs"), ("v1*", "touches"), ("**", "touches"),
                     ("latest", "has no *")):
        try:
            shape_version_atoms(bad)
            check("shape_version_atoms refuses %s" % bad, "no raise", "raise")
        except ValueError as e:
            check("shape_version_atoms refuses %s" % bad, why in str(e), True)
        try:
            pick_version_tag(["1.2.3"], bad)
            check("pick refuses the shape %s" % bad, "no raise", "raise")
        except ValueError as e:
            check("pick refuses the shape %s" % bad, why in str(e), True)
    check("next_label keeps the label's v and its suffix",
          (next_label("v1.3.33", "1.3.37"), next_label("1.31.3-alpine", "1.31.5"),
           next_label("34-fpm", "34.0.3"), next_label("v0.5.0", "0.6.0")),
          ("v1.3.37", "1.31.5-alpine", "34.0.3-fpm", "v0.6.0"))
    check("successor_tag: nextcloud's bounded name", successor_tag("34-fpm"), "35-fpm")
    # the major-hop rider ([[nextcloud-major-picker]], session 26): the rule is pure
    asked = []

    def _probe(tag, world=frozenset({"35-fpm", "36-fpm"})):
        asked.append(tag)
        return tag in world
    check("pick_major: the successor is this press's tag, the hop named",
          pick_major("34-fpm", _probe), ("35-fpm", "34 → 35"))
    check("pick_major: N+2 is never asked about — a skip cannot be proposed (36-fpm exists)",
          asked, ["35-fpm"])
    check("pick_major: no successor yet → the tracked tag, no hop",
          pick_major("34-fpm", lambda t: False), ("34-fpm", None))
    for probe, want in ((lambda t: "HTTP 500", "failed: HTTP 500"),
                        (lambda t: "timed out", "failed: timed out")):
        try:
            pick_major("34-fpm", probe)
            check("pick_major: an unreadable probe raises (a hold)", "no raise", "raise")
        except ValueError as e:
            check("pick_major: an unreadable probe raises (a hold)", want in str(e), True)
    try:
        pick_major("alpine", lambda t: True)
        check("pick_major: a floating name has no successor to hop to", "no raise", "raise")
    except ValueError as e:
        check("pick_major: a floating name has no successor to hop to",
              "no successor" in str(e), True)
    check("rewrite_tracked: the one contract line moves, the rest untouched",
          rewrite_tracked('let\n  trackedTag = "34-fpm";\n  versionFrom = "env:V";\n',
                          "34-fpm", "35-fpm"),
          'let\n  trackedTag = "35-fpm";\n  versionFrom = "env:V";\n')
    for txt, n in (('  trackedTag = "33-fpm";\n', 0),
                   ('  trackedTag = "34-fpm";\n  trackedTag = "34-fpm";\n', 2)):
        try:
            rewrite_tracked(txt, "34-fpm", "35-fpm")
            check("rewrite_tracked: %d matching lines refuse" % n, "no raise", "raise")
        except ValueError as e:
            check("rewrite_tracked: %d matching lines refuse" % n,
                  "%d replacements" % n in str(e), True)
    check("parse_tracking: the majors rider on a bounded name",
          parse_tracking('let\n  trackedTag = "34-fpm";\n  versionFrom = "env:NEXTCLOUD_VERSION";\n'
                         '  majors = "hop";\n')["majors"], "hop")
    for lead, why in (('  trackedTag = "v*.*.*";\n  versionFrom = "tag";\n  majors = "hop";\n',
                       "a shape"),
                      ('  trackedTag = "alpine";\n  versionFrom = "env:V";\n  majors = "hop";\n',
                       "a floating name"),
                      ('  trackedTag = "34-fpm";\n  versionFrom = "env:V";\n  majors = "walk";\n',
                       "an unknown value")):
        try:
            parse_tracking(lead)
            check("parse_tracking: majors refused on %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_tracking: majors refused on %s" % why, "majors" in str(e), True)
    # the release-line rule ([[press-release-lines]]), pure: lines READ from the list — the
    # measured shape of ghcr's goauthentik/server (2026-09-28), a pre-release and a branch tag
    # among them
    LINES = ["2025.12", "2025.12.6", "2026.2", "2026.2.7", "2026.5", "2026.5.0", "2026.5.7",
             "2026.8", "2026.8.0", "2026.8.0-rc5", "2026.8.1", "2026.8.3", "gh-main",
             "2026.11.0-rc1"]
    check("pick_line: no line above → the tracked tag, nothing pending (an RC is no line)",
          pick_line("2026.8", LINES, "2026.8.3", True), ("2026.8", None, None))
    AHEAD = LINES + ["2026.11", "2026.11.0", "2027.2", "2027.2.0"]
    check("pick_line: on the newest patch → the SMALLEST line above, never N+2",
          pick_line("2026.8", AHEAD, "2026.8.3", True), ("2026.11", "2026.8 → 2026.11", None))
    check("pick_line: the tag moved → the patch comes first, the hop named as waiting",
          pick_line("2026.8", AHEAD + ["2026.8.4"], "2026.8.3", False),
          ("2026.8", None, "line 2026.11 is out — the newest 2026.8 patch comes first"))
    check("pick_line: the tag lags a newer patch tag → no hop, the wait named",
          pick_line("2026.8", AHEAD + ["2026.8.4"], "2026.8.3", True),
          ("2026.8", None, "line 2026.11 is out — 2026.8.4 is tagged but 2026.8 still points "
                           "at 2026.8.3; the hop waits for it"))
    check("pick_line: an older line climbs one line per press (2026.5 → 2026.8, not 2026.11)",
          pick_line("2026.5", AHEAD, "2026.5.7", True), ("2026.8", "2026.5 → 2026.8", None))
    check("pick_line: lines compare by number, never by text (2025.12 → 2026.2)",
          pick_line("2025.12", AHEAD, "2025.12.6", True), ("2026.2", "2025.12 → 2026.2", None))
    for args, why in ((("2026.8", AHEAD, "2026.5.7", True), "not a patch of line 2026.8"),
                      (("2026.8", AHEAD, "2026.8.9", True), "above every listed 2026.8.* tag"),
                      (("2026.8", [t for t in AHEAD if not t.startswith("2026.8.")], "2026.8.3",
                        True), "above every listed 2026.8.* tag"),
                      (("alpine", AHEAD, "1.0.0", True), "not a release-line tag")):
        try:
            pick_line(*args)
            check("pick_line: raises (a hold) — %s" % why, "no raise", "raise")
        except ValueError as e:
            check("pick_line: raises (a hold) — %s" % why, why in str(e), True)
    check("line_target_refusal: a newer release passes, and so does its own digest refresh",
          (line_target_refusal("2026.11.0", "2026.11.0", "2026.8.3"),
           line_target_refusal("2026.8.3", "2026.8.3", "2026.8.3")), (None, None))
    check("line_target_refusal: a pre-release is refused though its numeric run is newer",
          line_target_refusal("2026.11.0", "2026.11.0-rc1", "2026.8.3"),
          "the target carries a pre-release version ('2026.11.0-rc1') — never taken")
    check("line_target_refusal: backwards is refused",
          line_target_refusal("2026.8.2", "2026.8.2", "2026.8.3"),
          "the target 2026.8.2 is older than the running 2026.8.3 — never backwards; the way "
          "back is a restore")
    check("parse_tracking: the line rider on a release-line tag",
          parse_tracking('  trackedTag = "2026.8";\n'
                         '  versionFrom = "label:org.opencontainers.image.version";\n'
                         '  majors = "line";\n')["majors"], "line")
    for lead, why in (('  trackedTag = "*.*";\n  versionFrom = "tag";\n  majors = "line";\n',
                       "a shape"),
                      ('  trackedTag = "alpine";\n  versionFrom = "env:V";\n  majors = "line";\n',
                       "a floating name"),
                      ('  trackedTag = "34-fpm";\n  versionFrom = "env:V";\n  majors = "line";\n',
                       "a major-bounded name")):
        try:
            parse_tracking(lead)
            check("parse_tracking: the line rider refused on %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_tracking: the line rider refused on %s" % why,
                  'majors = "line" needs a release-line name tag' in str(e), True)
    check("lockstep_rewrite: exactly one copy moves",
          lockstep_rewrite("  name: kestra/kestra:v1.3.33@sha256:aa\n", "kestra/kestra:v1.3.33@sha256:aa",
                           "kestra/kestra:v1.3.37@sha256:bb"),
          "  name: kestra/kestra:v1.3.37@sha256:bb\n")
    for txt, n in (("", 0), ("x kestra/kestra:v1@a\ny kestra/kestra:v1@a\n", 2)):
        try:
            lockstep_rewrite(txt, "kestra/kestra:v1@a", "z")
            check("lockstep_rewrite: %d copies refuse" % n, "no raise", "raise")
        except ValueError as e:
            check("lockstep_rewrite: %d copies refuse" % n, "found %d times" % n in str(e), True)
    check("config_drift: Env is the overlay's, everything else must agree",
          config_drift({"config": {"Env": ["A=1"], "WorkingDir": "/w", "Cmd": ["a"]}},
                       {"config": {"Env": ["A=2"], "WorkingDir": "/x", "Cmd": ["a"],
                                   "StopSignal": "SIGQUIT"}}),
          ["StopSignal", "WorkingDir"])
    two = ("{ pkgs }:\n# prose naming pkgs.dockerTools.pullImage never cuts\n{\n"
           "  a = let\n    trackedTag = \"v*.*.*\";\n    versionFrom = \"tag\";\n"
           "  in pkgs.dockerTools.pullImage {\n    imageName = \"x/a\";\n  };\n"
           "  b = pkgs.dockerTools.pullImage {\n    imageName = \"x/b\";\n  };\n}\n")
    parts = split_recipes(two)
    check("split_recipes: two calls → three parts, contract in the part before its call",
          (len(parts), parse_tracking(parts[0])["tag"], parse_tracking(parts[1]),
           _recipe_attr(parts[1], "imageName"), _recipe_attr(parts[2], "imageName")),
          (3, "v*.*.*", None, "x/a", "x/b"))
    try:
        split_recipes("{ pkgs }: 1")
        check("split_recipes: no call raises", "no raise", "raise")
    except ValueError:
        check("split_recipes: no call raises", "raise", "raise")
    check("parse_tracking: a shape takes versionFrom tag and the optional lines",
          parse_tracking('let\n  trackedTag = "v*.*.*";\n  versionFrom = "tag";\n'
                         '  lockstep = "ci/forge-gate.yml";\n'
                         '  landingBar = "services_exec-heartbeat";\n'
                         '  baseConfig = "restated";\nin\n'),
          {"tag": "v*.*.*", "route": ("tag", ""), "lockstep": "ci/forge-gate.yml",
           "bar": "services_exec-heartbeat", "base_config": "restated",
           "majors": None})
    check("parse_tracking: a shape with a fixed number is a shape like any other",
          parse_tracking('trackedTag = "10.11.*";\nversionFrom = "tag";\n')["route"],
          ("tag", ""))
    for bad, why in (('trackedTag = "v*.*.*";\nversionFrom = "env:X";', "shape"),
                     ('trackedTag = "*.*-r*";\nversionFrom = "tag";', "2 runs"),
                     ('trackedTag = "alpine";\nversionFrom = "tag";', "env:<NAME> or label"),
                     ('trackedTag = "alpine";\nversionFrom = "env:X";\nbaseConfig = "no";', "restated"),
                     ('trackedTag = "alpine";', "without versionFrom")):
        try:
            parse_tracking(bad)
            check("parse_tracking refuses: %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_tracking refuses: %s" % why, why in str(e), True)

    ws = tempfile.mkdtemp(prefix="press-walk-")
    os.makedirs(os.path.join(ws, "modules"))
    os.makedirs(os.path.join(ws, "app", "x"))
    os.makedirs(os.path.join(ws, "ci"))
    OLD, NEW = "sha256:" + "a" * 64, "sha256:" + "b" * 64

    def recipe_text(image, tag, route, digest, final, label, extra="", attr=None):
        """One recipe: the contract in a `let` above the call (`extra` adds contract
        lines), the argument set below — as an attribute of a pair file when `attr`."""
        lead = 'let\n  trackedTag = "%s";\n  versionFrom = "%s";\n%sin\n' % (tag, route, extra)
        call = ('pkgs.dockerTools.pullImage {\n  imageName = "%s";\n'
                '  imageDigest = "%s";\n  hash = "sha256-old=";\n'
                '  finalImageName = "%s";\n  finalImageTag = "%s-%s";\n'
                '  os = "linux";\n  arch = "amd64";\n}'
                % (image, digest, final, label, digest.removeprefix("sha256:")[:12]))
        if attr:
            return "  %s = %s%s;\n" % (attr, lead.replace("\n", "\n  "), call)
        return "{ pkgs }:\n" + lead + call + "\n"

    def seed(rel, *a, **k):
        with open(os.path.join(ws, rel), "w") as f:
            f.write(recipe_text(*a, **k))

    GATE_LINE = "    name: kestra/kestra:v1.3.33@%s\n" % OLD

    def seed_all(gate=GATE_LINE):
        seed("modules/nginx-alpine-image.nix", "nginx", "alpine", "env:NGINX_VERSION",
             OLD, "nginx", "1.31.3-alpine")
        seed("modules/postgres-alpine-image.nix", "postgres", "18-alpine",
             "env:PG_VERSION", NEW, "postgres-alpine", "18.6-alpine")
        seed("app/x/dark-image.nix", "ghcr.io/x/dark", "latest",
             "label:org.opencontainers.image.version", OLD, "dark", "1.0.0")
        seed("app/x/mute-image.nix", "quay.io/x/mute", "latest", "env:MUTE_VERSION",
             OLD, "mute", "1.0.0")
        seed("app/x/gone-image.nix", "gone", "vanished", "env:GONE_VERSION",
             OLD, "gone", "1.0.0")
        # part 2: a version-tag customer with a lockstep file and a landing bar (kestra)
        seed("app/x/kes-image.nix", "kestra/kestra", "v*.*.*", "tag", OLD, "kestra",
             "v1.3.33", extra='  lockstep = "ci/forge-gate.yml";\n'
                              '  landingBar = "services_exec-heartbeat";\n')
        with open(os.path.join(ws, "ci/forge-gate.yml"), "w") as f:
            f.write("kestra-validate:\n  image:\n" + gate + '    entrypoint: [""]\n')
        # a bounded name tag whose recipe RESTATES the base's config (nextcloud)
        seed("app/x/nc-image.nix", "nextcloud", "34-fpm", "env:NEXTCLOUD_VERSION", OLD,
             "nextcloud-base", "34-fpm", extra='  baseConfig = "restated";\n')
        # session 26: the major-hop rider — the successor exists (and so does N+2, which
        # must never be proposed), the base config agrees; and a rider whose successor
        # probe cannot be read: a hold by name, never a guess
        seed("app/x/nchop-image.nix", "x/nchop", "34-fpm", "env:NEXTCLOUD_VERSION", OLD,
             "nchop", "34.0.3-fpm", extra='  baseConfig = "restated";\n  majors = "hop";\n')
        seed("app/x/ncprobe-image.nix", "x/ncprobe", "34-fpm", "env:NEXTCLOUD_VERSION", OLD,
             "ncprobe", "34.0.3-fpm", extra='  majors = "hop";\n')
        # the pair: two recipes in ONE file (ytqueue), the second already current
        with open(os.path.join(ws, "app/x/pair-image.nix"), "w") as f:
            f.write("{ pkgs }:\n# one file for the pair — pkgs.dockerTools.pullImage twice\n{\n"
                    + recipe_text("ghcr.io/x/ytp", "v*.*.*", "tag", OLD, "ytptube",
                                  "v2.6.7", attr="ytptube")
                    + recipe_text("x/bg", "*.*.*", "tag", NEW, "bgutil", "1.3.2",
                                  attr="bgutil")
                    + "}\n")
        with open(os.path.join(ws, "app/x/minecraft-image.nix"), "w") as f:
            f.write(seeded_recipe)  # no trackedTag: the opt-out
        with open(os.path.join(ws, SIDECAR_RECIPE), "w") as f:
            f.write(seeded_recipe.replace("gitlab/gitlab-ee", "netbirdio/netbird")
                    .replace('"gitlab-ee"', '"netbird"')
                    .replace("19.2.2-ee.0-aaaa11112222", "0.77.0-aaaa11112222"))
    seed_all()

    class _Resp:
        def __init__(self, body=b"", headers=None):
            self.body, self.headers = body, headers or {}
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return self.body

    class _RegErr(urllib.error.HTTPError):
        def __init__(self, code, hdrs=None):
            super().__init__("u", code, "err", hdrs or {}, None)
        def read(self):
            return b""

    PLAT, CFG = "sha256:" + "e" * 64, "sha256:" + "f" * 64
    PLAT_OLD, CFG_OLD = "sha256:" + "c" * 64, "sha256:" + "0" * 64
    NBD = "sha256:" + "9" * 64
    HOP, PLAT_HOP, CFG_HOP = ("sha256:" + "5" * 64, "sha256:" + "7" * 64,
                              "sha256:" + "8" * 64)  # the 35-fpm hop's index/platform/config
    calls = {"auth": 0}
    drift = {"on": False}
    # tags/list per repo, in PAGES: a second page = a Link header on the first (Docker Hub
    # sorts lexically and cuts at 1000, so the newest release sits on a later page).
    TAGS = {"kestra/kestra": [["develop", "latest", "latest-lts", "v1.3", "v1.3.33",
                               "v2.0.0-rc14"],
                              ["1.4", "1.3.40-full", "v1.3.37", "v1.3.37-no-plugins"]],
            "x/ytp": [["latest", "master", "sha-abc", "v2.6.7", "v2.7.2", "v2.7.2-amd64"]],
            "x/bg": [["1.3.1", "1.3.2", "1.3.2-node", "latest", "master-node"]],
            "nixos/nix": [["2.34.8", "2.34.8-amd64", "2.35.2", "2.35.2-amd64", "latest",
                           "master"]]}

    def _tags_page(url):
        for repo, pages in TAGS.items():
            if "/v2/%s/tags/list" % repo in url:
                m = re.search(r"last=(\d+)", url)
                idx = int(m.group(1)) if m else 0
                hdr = ({"Link": '</v2/%s/tags/list?last=%d&n=1000>; rel="next"' % (repo, idx + 1)}
                       if idx + 1 < len(pages) else {})
                return _Resp(json.dumps({"tags": pages[idx]}).encode(), hdr)
        if "/v2/x/loop/tags/list" in url:
            return _Resp(json.dumps({"tags": ["1.0.0"]}).encode(),
                         {"Link": '</v2/x/loop/tags/list?last=z&n=1000>; rel="next"'})
        raise _RegErr(404)

    def _registry_stub(req, *a, **k):
        url, m = req.full_url, req.get_method()
        if url.startswith("https://auth.example/token?"):
            calls["auth"] += 1
            return _Resp(b'{"token": "tok"}')
        if not req.get_header("Authorization"):
            raise _RegErr(401, {"WWW-Authenticate":
                                'Bearer realm="https://auth.example/token",'
                                'service="reg",scope="repository:x:pull"'})
        if "/x/dark/" in url:
            raise _RegErr(500)
        if "/tags/list" in url:
            return _tags_page(url)
        if "/x/ncprobe/manifests/35-fpm" in url:
            raise _RegErr(500)
        if "/x/nchop/manifests/36-fpm" in url:
            return _Resp(headers={"Docker-Content-Digest": "sha256:" + "6" * 64})
        if "/x/nchop/manifests/35-fpm" in url:
            return _Resp(headers={"Docker-Content-Digest": HOP})
        if url.endswith("/manifests/" + HOP):
            return _Resp(json.dumps({"manifests": [
                {"digest": PLAT_HOP, "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
        if url.endswith("/manifests/" + PLAT_HOP):
            return _Resp(json.dumps({"config": {"digest": CFG_HOP}}).encode())
        if url.endswith("/blobs/" + CFG_HOP):
            return _Resp(json.dumps({"config": {
                "Env": ["NEXTCLOUD_VERSION=35.0.0"], "Labels": {},
                "WorkingDir": "/var/www/html"}}).encode())
        if url.endswith("/manifests/19-alpine"):
            return _Resp(headers={"Docker-Content-Digest": "sha256:" + "1" * 64})
        if url.endswith("/manifests/18-alpine"):
            return _Resp(headers={"Docker-Content-Digest": NEW})
        if url.endswith("/manifests/0.77.1"):
            return _Resp(headers={"Docker-Content-Digest": NBD})
        if any(url.endswith("/manifests/" + x) for x in
               ("alpine", "latest", "v1.3.37", "v2.7.2", "1.3.2", "34-fpm",
                "3.12-alpine", "3.13-alpine", "rootless", "2.35.2")):
            return _Resp(headers={"Docker-Content-Digest": NEW})
        if url.endswith("/manifests/" + NEW):
            return _Resp(json.dumps({"manifests": [
                {"digest": "sha256:" + "d" * 64, "platform": {"os": "linux", "architecture": "arm64"}},
                {"digest": PLAT, "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
        if url.endswith("/manifests/" + OLD):
            return _Resp(json.dumps({"manifests": [
                {"digest": PLAT_OLD, "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
        if url.endswith("/manifests/" + PLAT):
            return _Resp(json.dumps({"config": {"digest": CFG}}).encode())
        if url.endswith("/manifests/" + PLAT_OLD):
            return _Resp(json.dumps({"config": {"digest": CFG_OLD}}).encode())
        if url.endswith("/blobs/" + CFG):
            return _Resp(json.dumps({"config": {
                "Env": ["NGINX_VERSION=1.31.5", "NEXTCLOUD_VERSION=34.0.3"],
                "Labels": {}, "WorkingDir": "/var/www/html"}}).encode())
        if url.endswith("/blobs/" + CFG_OLD):
            return _Resp(json.dumps({"config": {
                "Env": ["NEXTCLOUD_VERSION=34.0.2"], "Labels": {},
                "WorkingDir": "/elsewhere" if drift["on"] else "/var/www/html"}}).encode())
        raise _RegErr(404)

    real_urlopen, real_prefetch, real_host_v = (urllib.request.urlopen, prefetch_image,
                                                host_netbird_version)
    saved_wd = WORK_DIR
    # The WHOLE run state is snapshotted and restored: this block's write_state calls land
    # in the in-memory `_state`, and under the old press a two-key restore let a self-test
    # "6-bar … green" point ride the real press's first flush onto the wall (measured
    # 2026-09-03 17:22Z, the first press after part 2 — the hub showed a landing bar met
    # before the resolve had finished).
    saved_state = json.loads(json.dumps(_state))
    globals()["WORK_DIR"] = ws
    urllib.request.urlopen = _registry_stub
    err = sys.stderr
    sys.stderr = io.StringIO()
    try:
        check("registry.tags walks every page (the Link header)",
              Registry("kestra/kestra").tags(),
              ["develop", "latest", "latest-lts", "v1.3", "v1.3.33", "v2.0.0-rc14",
               "1.4", "1.3.40-full", "v1.3.37", "v1.3.37-no-plugins"])
        try:
            Registry("x/loop").tags(max_pages=2)
            check("registry.tags: an endless Link hits the page cap", "no raise", "raise")
        except ValueError as e:
            check("registry.tags: an endless Link hits the page cap",
                  "more than 2 pages" in str(e), True)
        calls["auth"] = 0
        # dry: the decisions, nothing written
        wrote = resolve_recipes(dry=True)
        rs = _state["recipes"]
        check("walk (dry): nothing written", wrote, [])
        check("walk: the opt-out is skipped; eleven customers walked, the pair as two keys",
              sorted(rs), ["app/x/dark-image.nix", "app/x/gone-image.nix",
                           "app/x/kes-image.nix", "app/x/mute-image.nix",
                           "app/x/nc-image.nix", "app/x/nchop-image.nix",
                           "app/x/ncprobe-image.nix", "app/x/pair-image.nix#bgutil",
                           "app/x/pair-image.nix#ytptube", "modules/nginx-alpine-image.nix",
                           "modules/postgres-alpine-image.nix"])
        check("walk: the token challenge is answered once per image (pull scope is per "
              "repository on the Hub), never repeated inside one image's reads",
              calls["auth"], 11)
        check("walk: a vanished tracked tag holds by name and says which tag",
              (rs["app/x/gone-image.nix"]["outcome"],
               "library/gone:vanished not found" in rs["app/x/gone-image.nix"]["reason"]),
              ("held", True))
        check("walk (dry): moved tag → target label from the config blob",
              (rs["modules/nginx-alpine-image.nix"]["outcome"],
               rs["modules/nginx-alpine-image.nix"]["target"],
               rs["modules/nginx-alpine-image.nix"]["digest"]),
              ("dry", "1.31.5-alpine", NEW))
        check("walk: same digest → current, and the bounded tag names its successor",
              (rs["modules/postgres-alpine-image.nix"]["outcome"],
               "postgres:19-alpine exists" in rs["modules/postgres-alpine-image.nix"].get("successor", "")),
              ("current", True))
        check("walk: an unreadable manifest holds THAT recipe by name",
              (rs["app/x/dark-image.nix"]["outcome"], rs["app/x/dark-image.nix"]["name"],
               "500" in rs["app/x/dark-image.nix"]["reason"]),
              ("held", "dark", True))
        check("walk: an unreadable version holds by name",
              (rs["app/x/mute-image.nix"]["outcome"],
               "MUTE_VERSION" in rs["app/x/mute-image.nix"]["reason"]),
              ("held", True))
        k = rs["app/x/kes-image.nix"]
        check("walk (dry): the version-tag class picks the highest release tag across pages, "
              "keeps the v, names its lockstep file and its bar, warns about the outsider",
              (k["outcome"], k["tracked"], k["target"], k["digest"], k["lockstep"], k["bar"],
               k["outside"]),
              ("dry", "kestra/kestra:v1.3.37", "v1.3.37", NEW, "ci/forge-gate.yml",
               "services_exec-heartbeat", "newer-looking tag(s) outside shape v*.*.*: 1.3.40-full"))
        check("walk (dry): the pair — one recipe moves, the other is current, both keyed",
              (rs["app/x/pair-image.nix#ytptube"]["outcome"],
               rs["app/x/pair-image.nix#ytptube"]["target"],
               rs["app/x/pair-image.nix#bgutil"]["outcome"],
               rs["app/x/pair-image.nix#bgutil"]["tracked"]),
              ("dry", "v2.7.2", "current", "x/bg:1.3.2"))
        n = rs["app/x/nc-image.nix"]
        check("walk (dry): a bounded name tag with a restated base config moves when the "
              "config agrees, the label gaining the version",
              (n["outcome"], n["target"], n.get("successor")), ("dry", "34.0.3-fpm", None))
        hp = rs["app/x/nchop-image.nix"]
        check("walk (dry): the majors rider hops to the successor — never N+2 — the version "
              "from the new image, the label keeping its suffix, the hop named",
              (hp["outcome"], hp["tracked"], hp["target"], hp["digest"], hp["major_hop"],
               hp.get("successor")),
              ("dry", "x/nchop:35-fpm", "35.0.0-fpm", HOP, "34 → 35", None))
        check("walk: an unreadable successor probe holds the rider's recipe by name",
              (rs["app/x/ncprobe-image.nix"]["outcome"],
               "successor probe 35-fpm failed: HTTP 500" in rs["app/x/ncprobe-image.nix"]["reason"]),
              ("held", True))
        check("walk: recipes summary names every surface, the pair as one clause",
              recipes_summary(),
              "recipes: dark HELD (HTTP Error 500: err); "
              "gone HELD (library/gone:vanished not found on registry-1.docker.io — tracked tag gone?); "
              "kestra v1.3.33 → v1.3.37 (dry) (+ci/forge-gate.yml, bar services_exec-heartbeat pending) "
              "⚠ newer-looking tag(s) outside shape v*.*.*: 1.3.40-full; "
              "mute HELD (version unreadable via env:MUTE_VERSION (got '')); "
              "nextcloud-base 34-fpm → 34.0.3-fpm (dry); "
              "nchop 34.0.3-fpm → 35.0.0-fpm (dry) (major hop 34 → 35); "
              "ncprobe HELD (successor probe 35-fpm failed: HTTP 500 — the hop decision is "
              "unknown); "
              "pair(x): bgutil current (1.3.2), ytptube v2.6.7 → v2.7.2 (dry); "
              "nginx 1.31.3-alpine → 1.31.5-alpine (dry); "
              "postgres-alpine current (18.6-alpine) ⚠ postgres:19-alpine exists — this tag "
              "stays inside its major by mechanism; the major hop is the runbook's")
        # real: prefetch stubbed, the pin lines rewritten, the lockstep copy moved with them
        globals()["prefetch_image"] = lambda *a, **k: "sha256-new="
        wrote = resolve_recipes(dry=False)
        check("walk: the moved recipes and the lockstep file are returned for the commit",
              wrote, ["app/x/kes-image.nix", "app/x/nc-image.nix", "app/x/nchop-image.nix",
                      "app/x/pair-image.nix", "ci/forge-gate.yml",
                      "modules/nginx-alpine-image.nix"])
        got = parse_recipe(open(os.path.join(ws, "modules/nginx-alpine-image.nix")).read())
        check("walk: the recipe's three pin lines are rewritten, the contract lines kept",
              (got["imageDigest"], got["finalImageTag"],
               parse_tracking(open(os.path.join(ws, "modules/nginx-alpine-image.nix")).read())),
              (NEW, "1.31.5-alpine-bbbbbbbbbbbb",
               {"tag": "alpine", "route": ("env", "NGINX_VERSION"), "lockstep": None,
                "bar": None, "base_config": None, "majors": None}))
        gate = open(os.path.join(ws, "ci/forge-gate.yml")).read()
        check("walk: the lockstep file carries the new pin and not the old",
              (parse_recipe(open(os.path.join(ws, "app/x/kes-image.nix")).read())["finalImageTag"],
               "kestra/kestra:v1.3.37@%s" % NEW in gate, OLD in gate),
              ("v1.3.37-bbbbbbbbbbbb", True, False))
        pp = split_recipes(open(os.path.join(ws, "app/x/pair-image.nix")).read())
        check("walk: in the pair file only the moved recipe's block changed",
              (parse_recipe(pp[1])["finalImageTag"], parse_recipe(pp[2])["finalImageTag"],
               parse_recipe(pp[2])["imageDigest"]),
              ("v2.7.2-bbbbbbbbbbbb", "1.3.2-bbbbbbbbbbbb", NEW))
        check("walk: the restated-config recipe moved to the versioned label",
              parse_recipe(open(os.path.join(ws, "app/x/nc-image.nix")).read())["finalImageTag"],
              "34.0.3-fpm-bbbbbbbbbbbb")
        hop_txt = open(os.path.join(ws, "app/x/nchop-image.nix")).read()
        check("walk: the hop moved the three pin lines AND the trackedTag line, the other "
              "contract lines kept — the next press walks inside 35",
              (parse_recipe(hop_txt)["finalImageTag"], parse_recipe(hop_txt)["imageDigest"],
               parse_tracking(hop_txt)),
              ("35.0.0-fpm-555555555555", HOP,
               {"tag": "35-fpm", "route": ("env", "NEXTCLOUD_VERSION"), "lockstep": None,
                "bar": None, "base_config": "restated", "majors": "hop"}))
        check("walk: the title names only what moved", recipes_title_suffix(),
              "; recipes: kestra, nextcloud-base, nchop, ytptube, nginx")
        check("walk: the receipt after a landing shows the bar met",
              _recipe_line({"name": "kestra", "outcome": "moved", "current": "v1.3.33",
                            "target": "v1.3.37", "lockstep": "ci/forge-gate.yml",
                            "bar": "services_exec-heartbeat", "bar_met": "16:52Z"}),
              "kestra v1.3.33 → v1.3.37 (+ci/forge-gate.yml, bar services_exec-heartbeat met 16:52Z)")
        _state["recipes"] = {"m": {"name": "postgres", "outcome": "moved",
                                   "current": "18.6", "target": "18.6"}}
        check("walk: a same-version rebuild reads as a digest refresh",
              recipes_summary(), "recipes: postgres 18.6 digest refresh")
        # a failed prefetch holds and leaves the file untouched
        seed_all()

        def _boom(*a, **k):
            raise ValueError("nix-prefetch-docker rc=1: boom")
        globals()["prefetch_image"] = _boom
        wrote = resolve_recipes(dry=False)
        check("walk: a failed prefetch holds by name and writes nothing",
              (wrote, _state["recipes"]["modules/nginx-alpine-image.nix"]["outcome"],
               parse_recipe(open(os.path.join(ws, "modules/nginx-alpine-image.nix")).read())["imageDigest"],
               OLD in open(os.path.join(ws, "ci/forge-gate.yml")).read()),
              ([], "held", OLD, True))
        # a lockstep file without its copy holds the recipe BEFORE anything is written
        seed_all(gate="    name: kestra/kestra:v1.3.30@%s\n" % OLD)
        resolve_recipes(dry=True)
        check("walk: a missing lockstep copy holds by name, naming the count",
              (_state["recipes"]["app/x/kes-image.nix"]["outcome"],
               "found 0 times" in _state["recipes"]["app/x/kes-image.nix"]["reason"]),
              ("held", True))
        # a drifted base config holds the restated recipe, naming the field
        seed_all()
        drift["on"] = True
        resolve_recipes(dry=True)
        check("walk: a drifted base config holds by name and names the field",
              (_state["recipes"]["app/x/nc-image.nix"]["outcome"],
               "drifted (WorkingDir)" in _state["recipes"]["app/x/nc-image.nix"]["reason"]),
              ("held", True))
        drift["on"] = False
        # the sidecar: derived from the host agent, one registry read for the digest
        globals()["host_netbird_version"] = lambda: "0.77.1"
        check("sidecar (dry): host newer → would move to the host's version",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"],
               _state["netbird"]["target"], _state["netbird"]["digest"]),
              ([], "dry", "0.77.1", NBD))
        globals()["prefetch_image"] = lambda *a, **k: "sha256-nb="
        check("sidecar: hop rewrites the recipe at the host's version",
              (resolve_netbird(dry=False),
               parse_recipe(open(os.path.join(ws, SIDECAR_RECIPE)).read())["finalImageTag"]),
              ([SIDECAR_RECIPE], "0.77.1-999999999999"))
        check("sidecar title suffix", recipes_title_suffix().startswith("; sidecar 0.77.0 → 0.77.1"), True)
        check("sidecar: now current",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"]), ([], "current"))
        globals()["host_netbird_version"] = lambda: "0.76.0"
        check("sidecar: an OLDER host holds by name (never backwards)",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"]), ([], "held"))

        def _no_eval():
            raise ValueError("nix eval rc=1")
        globals()["host_netbird_version"] = _no_eval
        check("sidecar: an unreadable host version holds by name",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"],
               "nix eval" in _state["netbird"]["reason"]), ([], "held", True))

        # --- the release-line rider ([[press-release-lines]]): its own workspace and stub --
        # One image per case, the recipes all at 2026.8.3: a moved line tag with the next line
        # out (the patch first), the newest patch with two lines out (the smallest), the hop
        # target a pre-release, an unreadable tag list, nothing above, and a line tag moved
        # backwards. Then the real write, and a second press: each takes the next step.
        wsl = tempfile.mkdtemp(prefix="press-lines-")
        os.makedirs(os.path.join(wsl, "app", "x"))
        L83, L84, L110, LRC, L82, L272 = ("sha256:" + c * 64 for c in "234678")
        L_VER = {L83: "2026.8.3", L84: "2026.8.4", L110: "2026.11.0", LRC: "2026.11.0-rc1",
                 L82: "2026.8.2", L272: "2027.2.0"}
        L_REPOS = {  # repo: (tags/list, or None for a 500; the tags' digests now)
            "x/akpatch": (["2026.8", "2026.8.3", "2026.8.4", "2026.11", "2026.11.0"],
                          {"2026.8": L84, "2026.11": L110}),
            "x/akhop": (["2026.8", "2026.8.3", "2026.11", "2026.11.0", "2027.2", "2027.2.0"],
                        {"2026.8": L83, "2026.11": L110, "2027.2": L272}),
            "x/akrc": (["2026.8", "2026.8.3", "2026.11"], {"2026.8": L83, "2026.11": LRC}),
            "x/akdark": (None, {"2026.8": L83}),
            "x/akcur": (["2026.8", "2026.8.0-rc5", "2026.8.3", "gh-main"], {"2026.8": L83}),
            "x/akback": (["2026.8", "2026.8.2", "2026.8.3"], {"2026.8": L82}),
        }

        def _line_stub(req, *a, **k):
            url = req.full_url
            if url.startswith("https://auth.example/token?"):
                return _Resp(b'{"token": "tok"}')
            if not req.get_header("Authorization"):
                raise _RegErr(401, {"WWW-Authenticate":
                                    'Bearer realm="https://auth.example/token",'
                                    'service="reg",scope="repository:x:pull"'})
            for repo, (tags, heads) in L_REPOS.items():
                if "/v2/%s/tags/list" % repo in url:
                    if tags is None:
                        raise _RegErr(500)
                    return _Resp(json.dumps({"tags": tags}).encode())
                for tg, dg in heads.items():
                    if url.endswith("/v2/%s/manifests/%s" % (repo, tg)):
                        return _Resp(headers={"Docker-Content-Digest": dg})
            for dg, ver in L_VER.items():
                if url.endswith("/manifests/" + dg):
                    return _Resp(json.dumps({"manifests": [
                        {"digest": "sha256:plat-" + ver,
                         "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
                if url.endswith("/manifests/sha256:plat-" + ver):
                    return _Resp(json.dumps({"config": {"digest": "sha256:cfg-" + ver}}).encode())
                if url.endswith("/blobs/sha256:cfg-" + ver):
                    return _Resp(json.dumps({"config": {"Labels": {
                        "org.opencontainers.image.version": ver}}}).encode())
            raise _RegErr(404)

        LINE_LEAD = '  majors = "line";\n'
        # the patch and the hop each carry a lockstep copy, both in ONE gate file — Authentik's
        # shape ([[authentik-walk-in-gate]]): a label route and a line hop moving their copies
        LOCK_LEAD = '  lockstep = "ci/forge-gate.yml";\n'
        for nm in ("akpatch", "akhop", "akrc", "akdark", "akcur", "akback"):
            with open(os.path.join(wsl, "app/x/%s-image.nix" % nm), "w") as f:
                f.write(recipe_text("x/" + nm, "2026.8", "label:org.opencontainers.image.version",
                                    L83, nm, "2026.8.3",
                                    extra=LINE_LEAD + (LOCK_LEAD if nm in ("akpatch", "akhop")
                                                       else "")))
        os.makedirs(os.path.join(wsl, "ci"))
        with open(os.path.join(wsl, "ci/forge-gate.yml"), "w") as f:
            f.write("walk-patch:\n  image:\n    name: x/akpatch:2026.8.3@%s\n"
                    "walk-hop:\n  image:\n    name: x/akhop:2026.8.3@%s\n" % (L83, L83))
        globals()["WORK_DIR"] = wsl
        urllib.request.urlopen = _line_stub

        def lrow(nm, *fields):
            """One case's fields from the walk's rows — .get() all the way, so a regression
            is reported by the check's NAME and never ends the self-test in a KeyError."""
            got = {os.path.basename(kk).removesuffix("-image.nix"): v
                   for kk, v in (_state.get("recipes") or {}).items()}.get(nm, {})
            return tuple(got.get(f) if f != "reason" else got.get(f, "") for f in fields)

        try:
            check("line walk (dry): nothing written", resolve_recipes(dry=True), [])
            check("line walk (dry): the line tag moved → the patch first, the hop named as "
                  "waiting",
                  lrow("akpatch", "outcome", "tracked", "target", "digest", "line_hop",
                       "line_pending"),
                  ("dry", "x/akpatch:2026.8", "2026.8.4", L84, None,
                   "line 2026.11 is out — the newest 2026.8 patch comes first"))
            check("line walk (dry): on the newest patch → the smallest line above, its newest "
                  "patch, the hop named",
                  lrow("akhop", "outcome", "tracked", "target", "digest", "line_hop"),
                  ("dry", "x/akhop:2026.11", "2026.11.0", L110, "2026.8 → 2026.11"))
            outcome, reason = lrow("akrc", "outcome", "reason")
            check("line walk: a pre-release behind the next line's tag holds by name",
                  (outcome, "pre-release version ('2026.11.0-rc1')" in reason), ("held", True))
            outcome, reason = lrow("akdark", "outcome", "reason")
            check("line walk: an unreadable tag list holds by name — the hop is never guessed",
                  (outcome, "500" in reason), ("held", True))
            check("line walk: nothing above the line → current, nothing pending",
                  lrow("akcur", "outcome", "line_pending"), ("current", None))
            outcome, reason = lrow("akback", "outcome", "reason")
            check("line walk: a line tag moved backwards holds by name — never a downgrade",
                  (outcome, "never backwards" in reason), ("held", True))
            rows = {os.path.basename(kk).removesuffix("-image.nix"): v
                    for kk, v in (_state.get("recipes") or {}).items()}
            check("line walk: the receipt names the hop, the lockstep file and the wait",
                  (_recipe_line(rows.get("akhop", {})), _recipe_line(rows.get("akpatch", {}))),
                  ("akhop 2026.8.3 → 2026.11.0 (dry) (line hop 2026.8 → 2026.11, "
                   "+ci/forge-gate.yml)",
                   "akpatch 2026.8.3 → 2026.8.4 (dry) (+ci/forge-gate.yml) ⚠ line 2026.11 is "
                   "out — the newest 2026.8 patch comes first"))
            globals()["prefetch_image"] = lambda *a, **k: "sha256-line="
            check("line walk: the hop and the patch are written with their one lockstep file, "
                  "nothing else",
                  resolve_recipes(dry=False),
                  ["app/x/akhop-image.nix", "app/x/akpatch-image.nix", "ci/forge-gate.yml"])
            gate_txt = open(os.path.join(wsl, "ci/forge-gate.yml")).read()
            check("line walk: the shared lockstep file carries both new copies — the patch's and "
                  "the hop's, each read from its label — and neither old one",
                  ("x/akpatch:2026.8.4@%s" % L84 in gate_txt, "x/akhop:2026.11.0@%s" % L110 in gate_txt,
                   "2026.8.3@" in gate_txt), (True, True, False))
            hop_txt = open(os.path.join(wsl, "app/x/akhop-image.nix")).read()
            patch_txt = open(os.path.join(wsl, "app/x/akpatch-image.nix")).read()
            check("line walk: the hop moved the pins AND the trackedTag line; the patch kept "
                  "its line",
                  (parse_recipe(hop_txt)["finalImageTag"], parse_recipe(hop_txt)["imageDigest"],
                   parse_tracking(hop_txt)["tag"], parse_tracking(hop_txt)["majors"],
                   parse_recipe(patch_txt)["finalImageTag"], parse_tracking(patch_txt)["tag"]),
                  ("2026.11.0-444444444444", L110, "2026.11", "line",
                   "2026.8.4-333333333333", "2026.8"))
            check("line walk: the title names what moved", recipes_title_suffix(),
                  "; recipes: akhop, akpatch")
            # the next press: the patched recipe now holds its line's newest patch and hops;
            # the hopped one stands on 2026.11's newest patch and takes the NEXT line, 2027.2
            resolve_recipes(dry=True)
            check("line walk, next press: the patch first, and only then the next line; one "
                  "line per press",
                  (lrow("akpatch", "tracked", "target", "line_hop"),
                   lrow("akhop", "tracked", "target", "line_hop")),
                  (("x/akpatch:2026.11", "2026.11.0", "2026.8 → 2026.11"),
                   ("x/akhop:2027.2", "2027.2.0", "2026.11 → 2027.2")))
        finally:
            globals()["WORK_DIR"] = ws
            urllib.request.urlopen = _registry_stub
            shutil.rmtree(wsl, ignore_errors=True)

        # --- the image-line homes (part 3): the walk, same stub, same workspace ---------
        os.makedirs(os.path.join(ws, "app", "kestra-flows"), exist_ok=True)
        os.makedirs(os.path.join(ws, "app", "gitlab-runner"), exist_ok=True)

        def seed_homes(second=OLD):
            with open(os.path.join(ws, "ci/diagnostics.yml"), "w") as f:
                f.write("lane:probe:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
                        "claude:gate:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
                        "  script:\n    - echo image: not-a-key\n" % (OLD, second))
            with open(os.path.join(ws, "ci/gate2.yml"), "w") as f:
                f.write("flake-check:\n  image: nixos/nix:2.34.8@%s  # tracked: *.*.*\n"
                        "publish:\n  image:\n    name: dnd-worker:ci   # loaded: app/dnd-worker/image.nix\n"
                        "    pull_policy: never\n  name: foo\n"
                        "stuck:\n  image: x/stuck:1@%s  # held: its volume hides a moved image\n" % (OLD, OLD))
            with open(os.path.join(ws, "app/gitlab-runner/config.toml"), "w") as f:
                f.write('[[runners]]\n  name = "manamesh-ci"\n  [runners.docker]\n'
                        '    image = "moby/buildkit:rootless@%s"  # tracked: rootless\n'
                        '[[runners]]\n  name = "manamesh-pipeline"\n  [runners.docker]\n'
                        '    image = "moby/buildkit:rootless@%s"  # tracked: rootless\n' % (OLD, OLD))
            with open(os.path.join(ws, "app/kestra-flows/heartbeat.yaml"), "w") as f:
                f.write("tasks:\n  - id: x\n    containerImage: docker.io/library/python:3.13-alpine@%s"
                        "  # tracked: 3.13-alpine\n" % NEW)
            with open(os.path.join(ws, "app/kestra-flows/probe.yaml"), "w") as f:
                f.write("tasks:\n  - id: x\n    containerImage: docker.io/library/alpine:3  # tracked: 3\n")
            with open(os.path.join(ws, "app/x/compose.yaml"), "w") as f:
                f.write("services:\n  app:\n    image: ${NGINX_IMAGE:?store-loaded}\n"
                        "  dark:\n    image: ghcr.io/x/dark:1@%s  # tracked: 1\n" % OLD)
        seed_homes()
        found = find_image_lines(ws)
        check("find_image_lines: the homes' lines by path and line — the block form's name: "
              "counted, a top-level name: and the runners' name = not, the kestra copy seen",
              [(l["path"], l["line"], l["key"], l.get("marker")) for l in found],
              [("app/gitlab-runner/config.toml", 4, "image", ("tracked", "rootless")),
               ("app/gitlab-runner/config.toml", 8, "image", ("tracked", "rootless")),
               ("app/kestra-flows/heartbeat.yaml", 3, "containerImage", ("tracked", "3.13-alpine")),
               ("app/kestra-flows/probe.yaml", 3, "containerImage", ("tracked", "3")),
               ("app/x/compose.yaml", 3, "image", None),
               ("app/x/compose.yaml", 5, "image", ("tracked", "1")),
               ("ci/diagnostics.yml", 2, "image", ("tracked", "3.12-alpine")),
               ("ci/diagnostics.yml", 4, "image", ("tracked", "3.12-alpine")),
               ("ci/forge-gate.yml", 3, "name", None),
               ("ci/gate2.yml", 2, "image", ("tracked", "*.*.*")),
               ("ci/gate2.yml", 5, "name", ("loaded", "app/dnd-worker/image.nix")),
               ("ci/gate2.yml", 9, "image", ("held", "its volume hides a moved image"))])
        wrote = resolve_images(dry=True)
        im = _state["images"]
        check("images (dry): nothing written", wrote, [])
        check("images (dry): every group's exit — grouped by image and tag, the two "
              "diagnostics lines ONE pin, a shape picked, a current group, a bare tag held "
              "before any registry read, an unreadable registry held by name",
              {k: (r["outcome"], r.get("target"), r.get("digest"), r.get("lines"), r.get("files"))
               for k, r in im.items()},
              {"python:3.12-alpine": ("dry", "3.12-alpine", NEW, 2, ["ci/diagnostics.yml"]),
               "nixos/nix:*.*.*": ("dry", "2.35.2", NEW, 1, ["ci/gate2.yml"]),
               "moby/buildkit:rootless": ("dry", "rootless", NEW, 2, ["app/gitlab-runner/config.toml"]),
               "docker.io/library/python:3.13-alpine": ("current", None, None, 1,
                                                        ["app/kestra-flows/heartbeat.yaml"]),
               "docker.io/library/alpine:3": ("held", None, None, 1, ["app/kestra-flows/probe.yaml"]),
               "ghcr.io/x/dark:1": ("held", None, None, 1, ["app/x/compose.yaml"]),
               "x/stuck:1": ("held", None, None, 1, ["ci/gate2.yml"])})
        check("images: a held line carries its declared reason, no registry read",
              im["x/stuck:1"]["reason"], "its volume hides a moved image")
        check("images: the bare tag's hold says pin it and names the line",
              im["docker.io/library/alpine:3"]["reason"].startswith(
                  "bare tag at app/kestra-flows/probe.yaml:3 — pin it (a marker is not a pin"), True)
        check("images summary: every group named, its exit and where its lines live",
              images_summary(),
              "images: docker.io/library/alpine:3 HELD (bare tag at app/kestra-flows/probe.yaml:3 "
              "— pin it (a marker is not a pin; the press moves pins, it does not create them)); "
              "docker.io/library/python:3.13-alpine current; "
              "ghcr.io/x/dark:1 HELD (HTTP Error 500: err); "
              "moby/buildkit rootless digest refresh (dry) (2 lines in app/gitlab-runner/config.toml); "
              "nixos/nix 2.34.8 → 2.35.2 (dry) (1 line in ci/gate2.yml); "
              "python 3.12-alpine digest refresh (dry) (2 lines in ci/diagnostics.yml); "
              "x/stuck:1 HELD (its volume hides a moved image)")
        wrote = resolve_images(dry=False)
        check("images: the rewritten files are returned for the commit",
              wrote, ["app/gitlab-runner/config.toml", "ci/diagnostics.yml", "ci/gate2.yml"])
        check("images: both diagnostics lines moved, markers kept, the script line untouched",
              open(os.path.join(ws, "ci/diagnostics.yml")).read(),
              "lane:probe:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
              "claude:gate:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
              "  script:\n    - echo image: not-a-key\n" % (NEW, NEW))
        check("images: the shape's line moved to the picked tag, the loaded block untouched",
              open(os.path.join(ws, "ci/gate2.yml")).read(),
              "flake-check:\n  image: nixos/nix:2.35.2@%s  # tracked: *.*.*\n"
              "publish:\n  image:\n    name: dnd-worker:ci   # loaded: app/dnd-worker/image.nix\n"
              "    pull_policy: never\n  name: foo\n"
              "stuck:\n  image: x/stuck:1@%s  # held: its volume hides a moved image\n" % (NEW, OLD))
        check("images: the TOML floors moved inside their quotes, the runners' names kept",
              open(os.path.join(ws, "app/gitlab-runner/config.toml")).read().count(
                  '    image = "moby/buildkit:rootless@%s"  # tracked: rootless\n' % NEW), 2)
        check("images: the title names only what moved", images_title_suffix(),
              "; images: moby/buildkit:rootless, nixos/nix:*.*.*, python:3.12-alpine")
        # a CI home's services list ([[authentik-walk-in-gate]]) — its own root, so the homes
        # above keep their numbers: `- name:` items read with their markers (a compact list
        # too), an item's own keys skipped, every other form refused by line, and a compose
        # file's `services:` map left to the compose rules
        wss = tempfile.mkdtemp(prefix="press-svc-")
        try:
            os.makedirs(os.path.join(wss, "ci"))
            os.makedirs(os.path.join(wss, "app", "x"))
            with open(os.path.join(wss, "ci/svc.yml"), "w") as f:
                f.write("walk:\n  image:\n    name: x/app:1@%s  # lockstep: app/x/app-image.nix\n"
                        "  services:\n    - name: postgres:18-alpine@%s  # tracked: 18-alpine\n"
                        "      alias: db\n      command:\n        - postgres\n"
                        "    # a comment inside the list\n  script:\n    - echo services: none\n"
                        "compact:\n  services:\n  - name: redis:8@%s  # tracked: 8\n"
                        "    alias: cache\n  image: x/other:2@%s  # tracked: 2\n"
                        "refused:\n  services:\n    - postgres:18\n    - alias: x\n"
                        "      name: redis:8\n    - name:\n        docker: {}\n"
                        "inline:\n  services: [postgres:18]\n" % (OLD, OLD, OLD, OLD))
            with open(os.path.join(wss, "app/x/compose.yaml"), "w") as f:
                f.write("services:\n  app:\n    image: ${X_IMAGE:?store-loaded}\n"
                        "    cap_add:\n      - NET_ADMIN\n")
            found = find_image_lines(wss)
            check("find_image_lines: a CI home's services — `- name:` items read with their "
                  "markers, a compact list too, an item's own keys skipped, a bare string, a "
                  "map opening with another key, an empty name and an inline list refused by "
                  "line, compose's services map untouched",
                  [(l["path"], l["line"], l["key"], l.get("marker"), bool(l.get("error")))
                   for l in found],
                  [("app/x/compose.yaml", 3, "image", None, False),
                   ("ci/svc.yml", 3, "name", ("lockstep", "app/x/app-image.nix"), False),
                   ("ci/svc.yml", 5, "name", ("tracked", "18-alpine"), False),
                   ("ci/svc.yml", 14, "name", ("tracked", "8"), False),
                   ("ci/svc.yml", 16, "image", ("tracked", "2"), False),
                   ("ci/svc.yml", 19, "services", None, True),
                   ("ci/svc.yml", 20, "services", None, True),
                   ("ci/svc.yml", 22, "services", None, True),
                   ("ci/svc.yml", 25, "services", None, True)])
            got = {l["line"]: l for l in found if l["path"] == "ci/svc.yml"}
            check("find_image_lines: a service's reference parses like an image line's, and a "
                  "refusal names the one form read",
                  ((got.get(5) or {}).get("image"), (got.get(5) or {}).get("tag"),
                   (got.get(5) or {}).get("digest"), (got.get(19) or {}).get("error"),
                   (got.get(25) or {}).get("error", "").startswith("services written inline")),
                  ("postgres", "18-alpine", OLD, SERVICE_FORM, True))
        finally:
            shutil.rmtree(wss, ignore_errors=True)
        resolve_images(dry=True)
        check("images: after the move every walked group is current",
              [r["outcome"] for k, r in sorted(_state["images"].items())
               if k in ("python:3.12-alpine", "nixos/nix:*.*.*", "moby/buildkit:rootless")],
              ["current"] * 3)
        seed_homes(second=NEW)
        resolve_images(dry=True)
        check("images: a group whose lines disagree holds by name, writing nothing",
              (_state["images"]["python:3.12-alpine"]["outcome"],
               "2 different references" in _state["images"]["python:3.12-alpine"]["reason"]),
              ("held", True))
        check("images: a moved line is named in the receipt with where it lives",
              _image_line({"name": "python:3.12-alpine", "image": "python", "outcome": "moved",
                           "current": "3.12-alpine", "target": "3.12-alpine", "lines": 4,
                           "files": ["ci/diagnostics.yml", "sites/landing/.gitlab-ci.yml"]}),
              "python 3.12-alpine digest refresh (4 lines in ci/diagnostics.yml, "
              "sites/landing/.gitlab-ci.yml)")
        check("images: many files under one directory read as a count",
              _files_clause({"lines": 8, "files": ["app/kestra-flows/%s.yaml" % c for c in "abcdefgh"]}),
              "8 lines in 8 files under app/kestra-flows")
    finally:
        sys.stderr = err
        urllib.request.urlopen = real_urlopen
        globals()["prefetch_image"] = real_prefetch
        globals()["host_netbird_version"] = real_host_v
        globals()["WORK_DIR"] = saved_wd
        _state.clear()
        _state.update(saved_state)
        shutil.rmtree(ws, ignore_errors=True)
    check("walker self-test leaves the run state exactly as it found it (no stale point "
          "reaches the wall)", _state, saved_state)
    check("recipes summary: an unresolved run says so",
          recipes_summary(), "recipes: not resolved this run")

    # --- the SOURCE-pin walk (session 33) ------------------------------------------------
    # Pure pieces first, then the walk end to end against a stubbed forge and stubbed
    # prefetchers: a branch pin at its head stays current (and reports its successor), a
    # moved branch rewrites rev + hash + the yarn-deps hash together, a tags pin rewrites
    # version + hash, coupled files are refreshed FROM the fetched tree, a failed prefetch
    # holds THAT pin with the file untouched while its neighbour still resolves, and dry
    # writes nothing.
    check("nix32_to_sri: the measured pair (craig's v2 yarn cache, 2026-09-04)",
          nix32_to_sri("0lyghlzq6crmmdd5nvjg6yb49xl0ly9i3z2l8q69rpvsan6ry32p"),
          "sha256-VwyfjVV635wMRlT8EZOngPZEljdPbltaqzUzgz+Fz1M=")
    for bad, why in (("0lyghlzq6crmmdd5nvjg6yb49xl0ly9i3z2l8q69rpvsan6ry32u", "bad character"),
                     ("0lygh", "want 32")):
        try:
            nix32_to_sri(bad)
            check("nix32_to_sri refuses: %s" % why, "no raise", "raise")
        except ValueError as e:
            check("nix32_to_sri refuses: %s" % why, why in str(e), True)
    check("unstable_version: nixpkgs' shape, and the date is replaced not stacked",
          (unstable_version("4.5.2", "2026-04-20T09:37:30Z"),
           unstable_version("4.5.2-unstable-2026-01-01", "2026-04-20T09:37:30Z"),
           unstable_version("", "2026-04-20T09:37:30Z"),
           unstable_version("b03e1f51e8844dda0b236656c3ca0b959da03256", "2026-08-03T18:50:21Z")),
          ("4.5.2-unstable-2026-04-20", "4.5.2-unstable-2026-04-20",
           "0-unstable-2026-04-20", "0-unstable-2026-08-03"))
    SRC_BR = ('  trackedSource = "github:CraigChat/craig";\n  trackedRef = "branch:v2";\n'
              '  successorRef = "branch:master";\n  revAttr = "craigRev";\n'
              '  hashAttr = "craigHash";\n  yarnHashAttr = "craigYarnHash";\n'
              '  submodules = "true";\n')
    check("parse_source: a branch contract, every optional line read",
          {k: v for k, v in parse_source(SRC_BR).items()
           if k in ("owner", "repo", "ref", "successor", "rev_attr", "hash_attr",
                    "yarn_attr", "submodules", "coupled")},
          {"owner": "CraigChat", "repo": "craig", "ref": "branch:v2",
           "successor": "branch:master", "rev_attr": "craigRev", "hash_attr": "craigHash",
           "yarn_attr": "craigYarnHash", "submodules": True, "coupled": []})
    check("parse_source: a tags contract with coupled files",
          {k: v for k, v in parse_source(
              '  trackedSource = "github:jackyzha0/quartz";\n  trackedRef = "tags:v4.*.*";\n'
              '  versionAttr = "quartzVersion";\n  hashAttr = "quartzHash";\n'
              '  coupledFiles = "package.json package-lock.json";\n').items()
           if k in ("ref", "version_attr", "coupled", "submodules")},
          {"ref": "tags:v4.*.*", "version_attr": "quartzVersion",
           "coupled": ["package.json", "package-lock.json"], "submodules": False})
    for bad, why in (
            ('  trackedSource = "gitlab:x/y";\n  trackedRef = "branch:v";\n'
             '  revAttr = "r";\n  hashAttr = "h";\n', "github:<owner>/<repo>"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:v";\n'
             '  revAttr = "r";\n', "declares no hashAttr"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:v";\n'
             '  hashAttr = "h";\n', "declare revAttr"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "tags:v*.*.*";\n'
             '  hashAttr = "h";\n', "declare versionAttr"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "tags:v4";\n'
             '  versionAttr = "v";\n  hashAttr = "h";\n', "not a shape"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "tags:v*.*-r*";\n'
             '  versionAttr = "v";\n  hashAttr = "h";\n', "2 runs"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "tags:v*.*.*";\n'
             '  successorRef = "tags:v2*";\n  versionAttr = "v";\n  hashAttr = "h";\n',
             "touches"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "sha:abc";\n'
             '  hashAttr = "h";\n', "branch:<name> or tags:<shape>"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:v";\n'
             '  revAttr = "r";\n  hashAttr = "h";\n  submodules = "yes";\n', 'want "true"'),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:a";\n'
             '  trackedRef = "branch:b";\n  revAttr = "r";\n  hashAttr = "h";\n',
             "2 matches")):
        try:
            parse_source(bad)
            check("parse_source refuses: %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_source refuses: %s" % why, why in str(e), True)
    check("split_sources: one part per contract, a file with none is empty",
          (len(split_sources("x\n" + SRC_BR + "y\n" + SRC_BR)), len(split_sources("{ }\n"))),
          (2, 0))
    check("read_attr/rewrite_attr: the pin-line law — exactly one literal line",
          (read_attr('  a = 1;\n  craigRev = "old";\n', "craigRev"),
           rewrite_attr('  craigRev = "old";\n', "craigRev", "new")),
          ("old", '  craigRev = "new";\n'))
    for txt, n in (("", 0), ('  r = "a";\n  r = "b";\n', 2)):
        for fn, label in ((read_attr, "read_attr"), (lambda t, a: rewrite_attr(t, a, "z"),
                                                     "rewrite_attr")):
            try:
                fn(txt, "r")
                check("%s: %d lines refuses" % (label, n), "no raise", "raise")
            except ValueError as e:
                check("%s: %d lines refuses" % (label, n), "attr r: %d" % n in str(e), True)

    sws = tempfile.mkdtemp(prefix="press-sources-")
    os.makedirs(os.path.join(sws, "app", "two"))
    os.makedirs(os.path.join(sws, "app", "quartzish"))
    os.makedirs(os.path.join(sws, "app", "upcoming"))
    os.makedirs(os.path.join(sws, "app", "iconish"))
    os.makedirs(os.path.join(sws, "modules"))
    tree = tempfile.mkdtemp(prefix="press-tree-")
    for rel, body in (("yarn.lock", "# a lock\n"), ("package.json", '{"v":"new"}\n'),
                      ("package-lock.json", '{"lock":"new"}\n')):
        with open(os.path.join(tree, rel), "w") as f:
            f.write(body)
    OLDREV = "b03e1f51e8844dda0b236656c3ca0b959da03256"
    NEWREV = "1bad4848990914f2c6a132900191559a352c25c8"

    def seed_sources():
        # one file, TWO pins (craig's shape: a branch tree + a tags helper), the helper's
        # hash sitting far below its own contract — attrs are found by NAME, never by cut
        with open(os.path.join(sws, "app/two/image.nix"), "w") as f:
            f.write("{ pkgs }:\nlet\n" + SRC_BR
                    + '  craigRev = "%s";\n  craigHash = "sha256-old=";\n' % OLDREV
                    + '  trackedSource = "github:nu774/fdkaac";\n'
                      '  trackedRef = "tags:v*.*.*";\n'
                      '  versionAttr = "fdkaacVersion";\n  hashAttr = "fdkaacHash";\n'
                      '  fdkaacVersion = "1.0.6";\n  fdkaacHash = "sha256-fdk-old=";\n'
                    + "  filler = 1;\n" * 40
                    + '  craigYarnHash = "sha256-yarn-old=";\nin 1\n')
        with open(os.path.join(sws, "app/quartzish/image.nix"), "w") as f:
            f.write("{ pkgs }:\nlet\n"
                    '  trackedSource = "github:jackyzha0/quartz";\n'
                    '  trackedRef = "branch:v4";\n  successorRef = "branch:v5";\n'
                    '  revAttr = "quartzRev";\n  hashAttr = "quartzHash";\n'
                    '  versionAttr = "quartzVersion";\n'
                    '  coupledFiles = "package.json package-lock.json";\n'
                    '  quartzRev = "v4.5.2";\n  quartzHash = "sha256-q-old=";\n'
                    '  quartzVersion = "4.5.2";\nin 1\n')
        for rel in ("package.json", "package-lock.json"):
            with open(os.path.join(sws, "app/quartzish", rel), "w") as f:
                f.write("{}\n")
        # a line of pre-releases whose final is the successor nobody has published yet
        # (bpmn-auto-layout's shape): the shape's one number is the pre-release's
        with open(os.path.join(sws, "app/upcoming/default.nix"), "w") as f:
            f.write("{ pkgs }:\nlet\n"
                    '  trackedSource = "github:bpmn-io/bpmn-auto-layout";\n'
                    '  trackedRef = "tags:v2.0.0-alpha.*";\n  successorRef = "tags:v2.*.*";\n'
                    '  versionAttr = "alAlpha";\n  hashAttr = "alHash";\n'
                    '  alAlpha = "2";\n  alHash = "sha256-al=";\nin 1\n')
        # a line held to a major by its shape (Font Awesome's, [[press-shape-literal-runs]]):
        # its version is the tag's whole version, and the newer major is warned, never taken
        with open(os.path.join(sws, "app/iconish/default.nix"), "w") as f:
            f.write("{ pkgs }:\nlet\n"
                    '  trackedSource = "github:FortAwesome/Font-Awesome";\n'
                    '  trackedRef = "tags:6.*.*";\n'
                    '  versionAttr = "faVersion";\n  hashAttr = "faHash";\n'
                    '  faVersion = "6.7.1";\n  faHash = "sha256-fa-old=";\nin 1\n')
        with open(os.path.join(sws, "modules/plain.nix"), "w") as f:
            f.write("{ pkgs }: pkgs.hello  # no contract: never touched\n")

    class _StubForge:
        HEADS = {("CraigChat", "craig"): {"v2": (NEWREV, "2026-08-03T18:50:21-04:00"),
                                          "master": ("729c9f51f2487fc96c658dc757aedcbb57168392",
                                                     "2026-09-04T03:59:00Z")},
                 ("jackyzha0", "quartz"): {"v4": ("d25a6eabf9" + "0" * 30,
                                                  "2026-04-20T09:37:30Z"),
                                           "v5": ("075afd3f71" + "0" * 30,
                                                  "2026-08-12T12:27:29Z")}}
        TAGS = {("nu774", "fdkaac"): ["v1.0.6", "v1.0.9", "v1.0.8", "v0.6.3", "v2.0.0-rc1"],
                ("bpmn-io", "bpmn-auto-layout"): ["v2.0.0-alpha.0", "v2.0.0-alpha.2",
                                                  "v2.0.0-alpha.1", "v1.3.0"],
                ("FortAwesome", "Font-Awesome"): ["6.7.1", "6.7.2", "7.0.0", "7.3.1",
                                                  "5.15.4"]}
        # a TAG resolves to a sha too — the walk pins the prefetch to a commit, never to a
        # name (the 2026-09-04 refusal: nix-prefetch-git echoes the resolved sha)
        FDK_SHA = "1b311f7cda11ddabc11bb0e6230506796a6018c5"

        def __init__(self, owner, repo):
            self.owner, self.repo = owner, repo

        def commit(self, ref):
            if (self.owner, self.repo) in self.TAGS:
                if ref not in self.TAGS[(self.owner, self.repo)]:
                    raise ValueError("no such ref %s" % ref)
                return (self.FDK_SHA, "2026-08-03T12:37:42Z")
            try:
                return self.HEADS[(self.owner, self.repo)][ref]
            except KeyError:
                raise ValueError("no such ref %s" % ref) from None

        def tags(self, max_pages=5):
            return self.TAGS[(self.owner, self.repo)]

        def ahead_by(self, base, head):
            return 40 if base == OLDREV else None

    saved_wd2 = WORK_DIR
    saved_dump2 = json.dumps(_state, sort_keys=True)
    saved_state2 = json.loads(saved_dump2)   # deep: resolve_sources writes into `points`
    real_forge, real_pf, real_py = Forge, prefetch_source, prefetch_yarn
    globals()["WORK_DIR"] = sws
    globals()["Forge"] = _StubForge
    fetched = []
    globals()["prefetch_source"] = lambda o, r, rev, sub: (fetched.append((r, rev))
                                                           or ("sha256-new=", tree))
    globals()["prefetch_yarn"] = lambda t: "sha256-yarn-new="
    try:
        seed_sources()
        check("find_sources: only files carrying a contract",
              find_sources(sws), ["app/iconish/default.nix", "app/quartzish/image.nix",
                                  "app/two/image.nix", "app/upcoming/default.nix"])
        wrote = resolve_sources(dry=True)
        two = open(os.path.join(sws, "app/two/image.nix")).read()
        check("dry: nothing is written and nothing is prefetched",
              (wrote, OLDREV in two, "sha256-old=" in two), ([], True, True))
        check("dry: every pin still reports its exit and its successor",
              sorted((k.split("#")[-1], v["outcome"]) for k, v in _state["sources"].items()),
              [("app/iconish/default.nix", "dry"), ("app/quartzish/image.nix", "dry"),
               ("app/upcoming/default.nix", "current"), ("craig", "dry"), ("fdkaac", "dry")])
        _state.pop("sources", None)
        wrote = resolve_sources()
        two = open(os.path.join(sws, "app/two/image.nix")).read()
        check("branch route: rev, hash AND the yarn-deps hash move together",
              (read_attr(two, "craigRev"), read_attr(two, "craigHash"),
               read_attr(two, "craigYarnHash")),
              (NEWREV, "sha256-new=", "sha256-yarn-new="))
        check("tags route: the highest full match writes version + hash, pre-release and "
              "wrong-arity tags ignored",
              (read_attr(two, "fdkaacVersion"), read_attr(two, "fdkaacHash")),
              ("1.0.9", "sha256-new="))
        fa = _state["sources"]["app/iconish/default.nix"]
        check("tags route: a shape's fixed major is in the version it writes, and the newer "
              "major is an outsider, never taken",
              (read_attr(open(os.path.join(sws, "app/iconish/default.nix")).read(), "faVersion"),
               fa["outcome"], _source_line(fa)),
              ("6.7.2", "moved", "Font-Awesome 6.7.1 → 6.7.2 (tags:6.*.*) ⚠ newer-looking "
               "tag(s) outside shape 6.*.*: 7.3.1, 7.0.0"))
        check("every route hands the prefetch a SHA, never a name — a tag is resolved "
              "first (the 2026-09-04 refusal)",
              sorted(fetched),
              [("Font-Awesome", _StubForge.FDK_SHA), ("craig", NEWREV),
               ("fdkaac", _StubForge.FDK_SHA), ("quartz", "d25a6eabf9" + "0" * 30)])
        q = open(os.path.join(sws, "app/quartzish/image.nix")).read()
        check("branch route: a versionAttr takes nixpkgs' -unstable-<date> shape",
              (read_attr(q, "quartzRev")[:10], read_attr(q, "quartzVersion")),
              ("d25a6eabf9", "4.5.2-unstable-2026-04-20"))
        check("coupled files are refreshed FROM the fetched tree, and are in the commit",
              (open(os.path.join(sws, "app/quartzish/package.json")).read(),
               sorted(p for p in wrote if p.startswith("app/quartzish/"))),
              ('{"v":"new"}\n', ["app/quartzish/image.nix", "app/quartzish/package-lock.json",
                                 "app/quartzish/package.json"]))
        check("the successor is REPORTED, never taken",
              (_state["sources"]["app/quartzish/image.nix"].get("successor", "").split(" —")[0],
               read_attr(q, "quartzRev")[:10]),
              ("successor branch:v5 exists (075afd3f, 2026-08-12)", "d25a6eabf9"))
        check("craig's successor names v3's head and its distance",
              "successor branch:master exists (729c9f51, 2026-09-04, 40 ahead)"
              in _state["sources"]["app/two/image.nix#craig"].get("successor", ""), True)
        _state.pop("sources", None)
        resolve_sources()
        check("a pin already at its ref is current, not moved",
              sorted((k.split("#")[-1], v["outcome"]) for k, v in _state["sources"].items()),
              [("app/iconish/default.nix", "current"), ("app/quartzish/image.nix", "current"),
               ("app/upcoming/default.nix", "current"), ("craig", "current"),
               ("fdkaac", "current")])
        up = _state["sources"]["app/upcoming/default.nix"]
        check("a tags successor no tag matches yet is PENDING — said plainly, no warning",
              (up.get("successor_pending"), "successor" in up, _source_line(up)),
              ("successor tags:v2.*.* not published yet (4 tags listed)", False,
               "bpmn-auto-layout current (2, tags:v2.0.0-alpha.*) · successor tags:v2.*.* "
               "not published yet (4 tags listed)"))
        _StubForge.TAGS[("bpmn-io", "bpmn-auto-layout")].append("v2.0.0")
        try:
            _state.pop("sources", None)
            resolve_sources()
        finally:
            _StubForge.TAGS[("bpmn-io", "bpmn-auto-layout")].remove("v2.0.0")
        up = _state["sources"]["app/upcoming/default.nix"]
        check("...and once published it is REPORTED with its warning, never taken",
              (up["outcome"], up.get("successor", "").split(" —")[0], "successor_pending" in up,
               read_attr(open(os.path.join(sws, "app/upcoming/default.nix")).read(), "alAlpha")),
              ("current", "successor tags:v2.*.* exists (v2.0.0)", False, "2"))
        # the sad paths, each forced once: an unreadable ref, a failed prefetch, a
        # contract whose attr is not in the file, a shape nothing matches
        seed_sources()

        def _boom(o, r, rev, sub):
            raise ValueError("nix-prefetch-git %s/%s@%s rc=1: boom" % (o, r, rev[:12]))
        globals()["prefetch_source"] = _boom
        _state.pop("sources", None)
        wrote = resolve_sources()
        two = open(os.path.join(sws, "app/two/image.nix")).read()
        check("a failed prefetch holds THAT pin, writes nothing, and the file is untouched",
              (_state["sources"]["app/two/image.nix#craig"]["outcome"],
               "boom" in _state["sources"]["app/two/image.nix#craig"]["reason"],
               read_attr(two, "craigRev"), wrote),
              ("held", True, OLDREV, []))
        globals()["prefetch_source"] = lambda o, r, rev, sub: ("sha256-new=", tree)

        class _DarkForge(_StubForge):
            # ONE upstream unreadable, not the whole forge: the point of the hold-by-name
            # rule is that a neighbour still resolves in the same walk.
            def commit(self, ref):
                if self.repo == "craig":
                    raise ValueError("api.github.com → HTTP 403 rate limit exceeded")
                return super().commit(ref)
        globals()["Forge"] = _DarkForge
        _state.pop("sources", None)
        resolve_sources()
        craig = _state["sources"]["app/two/image.nix#craig"]
        check("an unreadable forge holds by name while its NEIGHBOUR still resolves",
              (craig["outcome"], "403" in craig["reason"],
               _state["sources"]["app/two/image.nix#fdkaac"]["outcome"]),
              ("held", True, "moved"))
        globals()["Forge"] = _StubForge
        # a coupled file the tree does not carry: the pin holds and NOTHING is copied —
        # the validate-then-write rule, forced once (the file that would have been written
        # first must not be on disk afterwards)
        seed_sources()
        os.rename(os.path.join(tree, "package-lock.json"),
                  os.path.join(tree, "package-lock.json.away"))
        before = open(os.path.join(sws, "app/quartzish/package.json")).read()
        _state.pop("sources", None)
        wrote = resolve_sources()
        q = _state["sources"]["app/quartzish/image.nix"]
        check("a missing coupled file holds the pin and copies NOTHING",
              (q["outcome"], "package-lock.json" in q.get("reason", ""),
               open(os.path.join(sws, "app/quartzish/package.json")).read(),
               read_attr(open(os.path.join(sws, "app/quartzish/image.nix")).read(),
                         "quartzRev"),
               [w for w in wrote if w.startswith("app/quartzish/")]),
              ("held", True, before, "v4.5.2", []))
        os.rename(os.path.join(tree, "package-lock.json.away"),
                  os.path.join(tree, "package-lock.json"))
        seed_sources()
        with open(os.path.join(sws, "app/two/image.nix")) as f:
            broken = f.read().replace('  craigHash = "sha256-old=";\n', "")
        with open(os.path.join(sws, "app/two/image.nix"), "w") as f:
            f.write(broken)
        _state.pop("sources", None)
        resolve_sources()
        check("a contract naming an attr the file does not carry holds by name",
              ("attr craigHash: 0" in
               _state["sources"]["app/two/image.nix#craig"].get("reason", "")), True)
        check("sources summary: every exit and its successor, in one clause",
              sources_summary().split("; ")[2],
              "craig HELD (attr craigHash: 0 literal lines (want exactly 1))")
        check("sources title suffix names only what moved",
              sources_title_suffix(), "; sources: Font-Awesome, quartz, fdkaac")
    finally:
        globals()["Forge"] = real_forge
        globals()["prefetch_source"] = real_pf
        globals()["prefetch_yarn"] = real_py
        globals()["WORK_DIR"] = saved_wd2
        _state.clear()
        _state.update(saved_state2)
        shutil.rmtree(sws, ignore_errors=True)
        shutil.rmtree(tree, ignore_errors=True)
    check("source self-test leaves the run state exactly as it found it",
          json.dumps(_state, sort_keys=True), saved_dump2)
    check("sources summary: an unresolved run says so", sources_summary(),
          "sources: not resolved this run")
    # The walk's PATH. A wrapper is not a dependency closure — the tool that bit was
    # not one the press names anywhere in this file (`tar`, reached only when a
    # yarn.lock entry resolves to a git repo), so the table is the only place the
    # requirement exists and these checks are what keep it honest.
    check("required tools: the inherited ones are declared, not assumed",
          [t for t in ("tar", "nix-hash") if t in REQUIRED_TOOLS], ["tar", "nix-hash"])
    check("required tools: every entry carries a why, for the refusal's own text",
          [t for t, why in REQUIRED_TOOLS.items() if not why], [])

    # prefetch-yarn-deps' masking. The receipt is the ONLY thing a reader gets for a
    # held pin, and for one press it pointed at /tmp for a missing package.
    _masked = ("(node:124723) [DEP0169] DeprecationWarning: `url.parse()` behavior\n"
               "(Use `node --trace-deprecation ...` to show where it was created)\n"
               "Error: Command failed: rm -rf /tmp/tmp.kMyzVLpQRP\n"
               "rm: cannot remove '/tmp/tmp.kMyzVLpQRP': Directory not empty\n\n"
               "    at genericNodeError (node:internal/errors:985:15)\n"
               "    at wrappedFn (node:internal/errors:539:14)\n"
               "{\n  code: 1,\n  cmd: 'rm -rf /tmp/tmp.kMyzVLpQRP',\n}")
    _m = yarn_err(_masked)
    check("yarn_err: node's deprecation noise is dropped", "DeprecationWarning" in _m,
          False)
    check("yarn_err: the stack frames are dropped", "at wrappedFn" in _m, False)
    check("yarn_err: the Error line and the object dump survive",
          _m.startswith("Error: Command failed: rm -rf") and "cmd: 'rm -rf" in _m, True)
    check("yarn_err: the cleanup race is NAMED as a mask, with the way to see the cause",
          ("REAL error was discarded" in _m and "--builder" in _m), True)
    check("yarn_err: an ordinary failure gets no mask note",
          yarn_err("Error: spawn tar ENOENT\n  syscall: 'spawn tar'"),
          "Error: spawn tar ENOENT\n  syscall: 'spawn tar'")
    check("yarn_err: an empty stderr is empty, never a note", yarn_err(""), "")
    check("yarn_err: the excerpt is bounded", len(yarn_err("Error: " + "x" * 5000)),
          1200)
    # The mask's own signature, at the boundary: a DIFFERENT rm failure is not it.
    check("yarn_err: a permission-denied rm is not the worker race",
          "REAL error" in yarn_err("rm: cannot remove '/tmp/x': Permission denied"),
          False)

    # The self-test's own journal marker — cleared by _press's finally, so what this
    # can prove here is that the flag is ON while the fixtures run.
    check("self-test: its own state lines are marked while it runs", SELF_TEST, True)
    # run_fetch: the real tool once (it must be on PATH wherever the press runs), then its
    # stopped ends through a stub that writes the report the tool would.
    had_downloads, saved_downloads, saved_follow = ("downloads" in _state,
                                                    _state.get("downloads"), FOLLOW_BIN)
    _state["downloads"] = []
    stub = os.path.join(tempfile.mkdtemp(prefix="press-follow-selftest-"), "stub")
    try:
        # The interpreter already running, never `sh`: the unit's PATH has no shell, and the
        # build runs this on the walk's PATH (press.nix, `pinsPath`).
        p = run_fetch([sys.executable, "-c", "import sys; print('out'); "
                       "sys.stderr.write('err\\n'); sys.exit(3)"], "t-real")
        check("run_fetch (real tool): the command's code, stdout, stderr without the tool's line",
              (p.returncode, p.stdout, p.stderr), (3, "out\n", "err"))
        check("run_fetch (real tool): recorded", [d["what"] for d in _state["downloads"]],
              ["t-real"])
        with open(stub, "w") as f:
            f.write("#!%s\nimport json, os, sys\na = sys.argv\n"
                    "open(os.environ['STUB_ARGV'], 'w').write(' '.join(a[1:]))\n"
                    "o = os.environ['STUB_OUTCOME']\n"
                    "o == 'none' or json.dump({'what': 't', 'outcome': o, 'rc': 124, "
                    "'seconds': 1440, 'bytes': 1181116006, 'longest_quiet_s': 600, "
                    "'stall_s': 600, 'unread': None, 'line': '[follow] t: download ' + "
                    "('STALLED — 0.2 MiB in the last 10 min (1.10 GiB over 24 min)' if o == "
                    "'stalled' else 'TIMED OUT after 2 h, still moving') + '; stopped its "
                    "process group'}, open(a[a.index('--report') + 1], 'w'))\n"
                    "sys.exit(124)\n" % sys.executable)
        os.chmod(stub, 0o755)
        globals()["FOLLOW_BIN"] = stub
        os.environ["STUB_ARGV"] = stub + ".argv"
        for outcome, lead in (("stalled", "download STALLED — 0.2 MiB"),
                              ("timed-out", "download TIMED OUT after 2 h")):
            os.environ["STUB_OUTCOME"] = outcome
            try:
                run_fetch(["nix-prefetch-docker", "--image-name", "x"], "nix-prefetch-docker x")
                got = "no exception"
            except FetchStopped as e:
                got = str(e)
            check("run_fetch: %s is a hold whose reason LEADS with the verdict" % outcome,
                  (got.startswith(lead), got[:200].count("download"), got.endswith(
                      "(nix-prefetch-docker x)")), (True, 1, True))
        check("run_fetch: the ceiling handed to the tool is FETCH_MAX_S",
              ("--max %d " % FETCH_MAX_S) in open(stub + ".argv").read() + " ", True)
        os.environ["STUB_OUTCOME"] = "none"
        try:
            run_fetch(["true"], "t-none")
            got = "no exception"
        except ValueError as e:
            got = str(e)
        check("run_fetch: a tool that left no report is an error, never a download",
              "left no report" in got, True)
        check("run_fetch: every stopped download is in the receipt",
              [d["outcome"] for d in _state["downloads"]], ["done", "stalled", "timed-out"])
    finally:
        globals()["FOLLOW_BIN"] = saved_follow
        if had_downloads:
            _state["downloads"] = saved_downloads
        else:
            _state.pop("downloads", None)   # the live run that follows starts with none
        for k in ("STUB_ARGV", "STUB_OUTCOME"):
            os.environ.pop(k, None)
        shutil.rmtree(os.path.dirname(stub), ignore_errors=True)   # runs at every build
    check("run_fetch: the self-test leaves the run's downloads as it found them",
          ("downloads" in _state, _state.get("downloads")), (had_downloads, saved_downloads))

    check("self-test: every block leaves the run state exactly as it found it",
          json.dumps(_state, sort_keys=True), state_at_start)
    if fails:
        print("press rules self-test: FAILED %d of %d" % (len(fails), ran["n"]),
              file=sys.stderr)
        for f in fails:
            print("  - " + f, file=sys.stderr)
        sys.exit(1)
    print("press rules self-test: %d/%d — the kernels a moved nixpkgs brings (only what moved, "
          "a new line said plainly, a read that failed said), the GitLab API's error body "
          "(re-raised and surfaced, a booting GitLab's page one journal line), the path-ruled "
          "picker (recipes, stops, one-legal-hop rule incl. the illegal-jump refusal, the runner "
          "floor bounding the pick with the wait named, the pair — a minor with no runner release "
          "no candidate — and nixci's runner plan: the pair, the stuck runner, a new major "
          "crossed first, none published; its pin contract, GitLab's checksum entry and "
          "signature verdicts, gpgv on a signed fixture — good, one changed byte, another key — "
          "and the shipped keyring's fingerprint; and resolve_gitlab end to end: the hop under "
          "the floor, the hold at it, an unreadable runner, the runner unasked when nothing is "
          "newer, the pair moved in one press with the forge's recipe written in forgebee's tree "
          "as amd64 on msa2's hash, the forge's pin read there — no tree of forgebee or a recipe "
          "that breaks the contract holding the whole hop by name — a dry walk reading both "
          "pins and fetching nothing, and the runner's write current, never "
          "down, held by name on a refused signature, a byte mismatch, an unreadable pin or no "
          "plan), the walker (registry split + token challenge, the version routes incl. the "
          "Debian suffix and a non-numeric label, label composition incl. the kept v, the "
          "successor probe, the version-tag class: the shape's full match, the highest pick, the "
          "newer-looking outsider warning, every tags/list page + the page cap; a dry and a real "
          "walk in a scratch workspace: current / moved / held-by-name ×3 / the opt-out / the "
          "pair file as two recipes / the lockstep copy moved with its recipe or held on a "
          "missing copy / the restated base config held on drift, the rewrite roundtrip, the "
          "receipt clause), the major-hop rider (the successor taken and N+2 never asked, an "
          "unreadable probe held by name, the trackedTag line moved with the pins — session 26), "
          "the release-line rider (lines read from the list and the smallest above taken, never "
          "N+2; the patch first, the wait named; a tag lagging a newer patch waits; a "
          "pre-release, a backwards tag and an unreadable list held by name; the trackedTag line "
          "moved with the pins, and the next press taking the next step — "
          "[[press-release-lines]]), the image lines (the line parser and its refusals, the "
          "rewrite in place, a dry and a real walk over the homes), the sidecar's pairing (equal "
          "/ newer / OLDER host, unreadable eval, the hop's rewrite), the SOURCE-pin walk "
          "(nix32→SRI against a measured pair, the -unstable-<date> version shape, the "
          "contract's eight refusals, the exactly-once attr law both ways; a dry and a real "
          "walk: a branch route moving rev + hash + the yarn-deps hash together, a tags route "
          "moving version + hash, coupled files refreshed from the fetched tree, the successor "
          "REPORTED and never taken, current on the second pass, and four sad paths — a failed "
          "prefetch, a dark forge whose neighbour still resolves, a missing coupled file that "
          "copies NOTHING, and a declared attr the file does not carry, held before anything is "
          "fetched), the walk's own PATH (every required tool carries its why, and the two "
          "INHERITED from prefetch-yarn-deps' branches are declared rather than assumed), that "
          "tool's MASKING (node noise and stack frames dropped, the Error line and object dump "
          "kept, the worker-race named with the way to see the cause, a different rm failure not "
          "mistaken for it, the excerpt bounded), the self-test's own journal marker, the "
          "downloads' wait (a download under the real follow tool keeps its code, stdout and "
          "stderr; a stall and a ceiling hold by a verdict-first reason and are recorded; a "
          "missing report is an error), and every block leaving the state as it found it"
          % (ran["n"], ran["n"]))


# --- main ------------------------------------------------------------------------

def main(argv) -> int:
    """The file's one command: its self-test. Anything else is refused, never guessed at:
    until 2026-11-28 this file was a press of its own, and a stale call of that press must
    not read as anything having run."""
    if argv[1:] != ["--self-test"]:
        print("press rules: refusing %s — this file's one command is --self-test; nothing "
              "touched" % (" ".join(argv[1:]) or "no argument"), file=sys.stderr)
        return 2
    try:
        _self_test()
    finally:
        # Cleared where no exit can skip it: a check that raises would leave the marker on.
        globals()["SELF_TEST"] = False
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
