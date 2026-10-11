"""A SilverBullet space and the repository it is kept equal with: are they level — and if not, tell
SilverBullet (ADR-0091 decision 10; hosts/msa2/silverbullet-users.nix, the `silverbullet-spaces` unit).

Runs ON msa2 as root: `python3 watch.py < bundle.json`, every five minutes and whenever silverbullet-sync
has finished a pass that did something (a path unit on the file it appends to — the file is never read).
stdin is the bundle the unit built from the repo: {"spaces": {name: {"folder", "sync": {"vault", "url",
"branch"}}}, "seat": <the command that runs a program inside the server's seat>, "password_file",
"address": <the pod's address>, "state_file"}; a rig adds "port" (the TLS front's, where the pod's is 443)
and "data_dir" (the data folder, where the pod's is /data).

WHY IT EXISTS. SilverBullet does not know that its repository has moved until it fetches, and by itself
it fetches once an hour (2.11.1 compares HEAD with FETCH_HEAD; measured in a rig, 2026-10-05). Its
member's "sync now" needs a writer's token, which cannot be narrowed to that one call, and is dropped
without a word while a sync runs. So nobody is given a token (Daniel, 2026-10-05: "host as recommended
provided the isolation remains as described."): this unit asks GitLab where the repository stands, from
inside the server's seat and with the server's own credential, and when the space is not level it signs
in as the administrator and calls the Dashboard's own sync, which waits and says what it did. The same
look is the space's failure signal: what it finds is pushed to Gatus.

WHAT IT READS — the work's own state, never a log and nothing silverbullet-sync wrote:
  * the repository, asked from the seat: `git ls-remote` — which also proves the route, the grant and
    the token, every time;
  * the space's own repository, from the seat, as the server's user: HEAD, a merge left open
    (MERGE_HEAD), files not committed. git is run with GIT_OPTIONAL_LOCKS=0, as the server runs it, so a
    look never takes the lock a commit of the server's needs. NEVER as root on the host: a repository's
    own config names programs git runs;
  * the space's own sync status, from the Dashboard as the administrator (`sync.state` of
    GET /.dashboard/api/admin/spaces/<id>/git): the server tries one sync when it starts, and a start that
    comes before the pod has its interface fails and STAYS the status — "Sync failed" in the Dashboard,
    the space level all the while — until something syncs, which nothing did for up to an hour
    ([[silverbullet-sync-failed-after-start]]). So a status in error is told to sync like a repository
    that moved, and one still in error after being asked is a finding.

The last line on stdout is the verdict the unit hands to Gatus; every line before it is for the journal:
  green              nothing a person should look at
  red <tokens>       one token per finding, space-separated. A token is the vault's name, a kind and a
                     number — never a file's name or git's words, which would travel on to ntfy and mail:
      <vault>:not-a-clone        the space's folder is not there, or is no repository
      <vault>:route-refused      GitLab refused the server's credential, or no longer knows the repository
      <vault>:route-away-<n>m    GitLab has not answered for n minutes — more than twenty, which is longer
                                 than it is away at a press
      <vault>:behind-<n>m        the repository holds commits the space does not, for n minutes
      <vault>:unpushed-<n>m      the space holds commits the repository does not, for n minutes
      <vault>:uncommitted-<n>m   files changed in the space and were not committed, for n minutes —
                                 more than 75, which is longer than SilverBullet's own hourly sweep
                                 for what its auto-commit missed: its history has stopped
      <vault>:conflict-open-<n>m a merge has been waiting in the space for n minutes — more than an hour;
                                 under that it is a clash waiting in the page, not a fault
      <vault>:sync-error-<n>m    the space's own sync has been in error for n minutes — more than twenty —
                                 though the repository answers and the look has told it to sync: a push
                                 or a merge the server cannot make, which the Dashboard shows as failed
      <vault>:dashboard-unread-<n>m the Dashboard could not be asked for n minutes — the sign-in or the
                                 status — so the space's own sync status is unknown
      <vault>:unread-<n>m        the seat could not be asked for n minutes
  unread <why>       it could not look, and has not been unable to for long: the pod is restarting, the
                     nightly backup has it stopped, the Dashboard did not answer. The unit pushes
                     nothing; the bound is the twenty minutes after which it is `unread-<n>m` or
                     `dashboard-unread-<n>m`, and the row's own heartbeat.

Exit 0 with one of those lines; anything else is a crash, which the unit pushes as red.

`--self-test` (no SilverBullet — the forge gate runs it, ci/forge-gate.yml `silverbullet-users`): fires
every branch of the pure verdicts below on seeded inputs and exits 1 naming any that misbehaves.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HOST = "silverbullet.manamesh.org"
# How long a space may be not level before it is a finding: longer than msa2's GitLab is away at a press
# (silverbullet-sync's own bound), and four looks of this unit.
PATIENCE = 1200
# A merge left open is a clash waiting in the page; after an hour nobody is resolving it.
CONFLICT_PATIENCE = 3600
# Files not committed are given longer than SilverBullet's own net for them, its hourly sweep. Its
# auto-commit misses files that are written while a commit and its sync run: on the space's first day
# three of twenty-six files of two library installs stayed uncommitted until they were touched
# (2026-10-05, [[silverbullet-research-space]]). A page for what the sweep heals teaches nothing; files
# still uncommitted after it mean the history has stopped.
UNCOMMITTED_PATIENCE = 4500
# The space's own push follows its commit within seconds; before this it is not helped along.
OWN_PUSH = 60
# The Dashboard's sync answers `idle` at once when the server is already syncing — and that sync may
# have fetched before the repository moved. So a space still not level after the first ask is asked
# once more, a moment later, and no more in one look.
ASKS = 2
ASK_AGAIN_AFTER = 3
SINCE = ("unread", "away", "behind", "unpushed", "uncommitted", "merging", "error", "dashboard")


def log(line: str) -> None:
    print(line, flush=True)


# ---- the pure verdicts (fired by --self-test) --------------------------------------------------------

def route_class(returncode: int, stdout: str, stderr: str) -> tuple[str, str]:
    """`git ls-remote <url> refs/heads/<branch>` -> ("ok", sha) | ("refused" | "away" | "failed", "")."""
    if returncode == 0:
        sha = stdout.split()[0] if stdout.split() else ""
        if len(sha) in (40, 64) and all(c in "0123456789abcdef" for c in sha):
            return "ok", sha
        return "refused", ""  # the repository answers and has no such branch: not what was declared
    said = stderr.lower()
    if any(w in said for w in ("authentication failed", "access denied", "could not be found",
                               "returned error: 401", "returned error: 403", "returned error: 404",
                               "not found")):
        return "refused", ""
    if any(w in said for w in ("could not resolve host", "failed to connect", "timed out", "connection refused",
                               "operation too slow", "returned error: 502", "returned error: 503",
                               "returned error: 504", "no route to host", "connection reset")):
        return "away", ""
    return "failed", ""


def conditions(obs: dict) -> dict[str, bool]:
    """One look at a space -> what is true of it now. `behind` when the repository's head is not in the
    space; `unpushed` when the space holds commits the repository's head does not. While a merge is open
    the server neither commits, fetches nor pushes, so the open merge is the one thing said: the other
    three would only be its echo, and would turn a clash waiting in the page red after twenty minutes.
    `error` is the space's own sync status, and is said only while the repository answers: when it does
    not, `away` is the one thing to say. `dashboard` is a status that could not be read."""
    ok = obs.get("route") == "ok"
    known = obs.get("known") == "yes"
    merging = obs.get("merging") == "yes"
    return {
        "unread": obs.get("read") != "yes",
        "away": obs.get("route") in ("away", "failed"),
        "behind": ok and not merging and (not known or int(obs.get("behind") or 0) > 0),
        "unpushed": ok and not merging and known and int(obs.get("ahead") or 0) > 0,
        "uncommitted": not merging and int(obs.get("dirty") or 0) > 0,
        "merging": merging,
        "error": ok and obs.get("status") == "error",
        "dashboard": obs.get("status") == "unread",
    }


def stamps(before: dict, now_true: dict[str, bool], now: int) -> dict:
    """Since when each condition has held: kept while it holds, dropped the moment it does not."""
    return {key: (before.get(key) or now) if now_true[key] else None for key in SINCE}


def wants_sync(obs: dict, since: dict, now: int) -> bool:
    """Is SilverBullet told to sync now? When the repository has moved, at once; when its own status says
    its last sync failed, at once — a start's attempt before the pod had its interface, or anything
    else the next sync would mend; when the space's own commits were not pushed, once its own push has
    had its time. Never while a merge is open — the server works on that by itself — and never when
    GitLab did not answer the look."""
    if obs.get("route") != "ok" or since.get("merging"):
        return False
    if since.get("behind") or since.get("error"):
        return True
    return bool(since.get("unpushed")) and now - since["unpushed"] >= OWN_PUSH


def deferred(since: dict, now: int) -> bool:
    """The seat or the Dashboard could not be asked, and not for long yet: neither a finding nor fine."""
    return any(bool(since.get(key)) and now - since[key] <= PATIENCE for key in ("unread", "dashboard"))


def verdict(vault: str, obs: dict, since: dict, now: int) -> list[str]:
    """What a person should look at for one space. Empty: nothing — or nothing yet (`deferred`)."""
    if obs.get("read") != "yes":
        unread = since.get("unread") or now
        return [f"{vault}:unread-{(now - unread) // 60}m"] if now - unread > PATIENCE else []
    if obs.get("repo") != "yes":
        return [f"{vault}:not-a-clone"]
    found = []
    if obs.get("route") == "refused":
        found.append(f"{vault}:route-refused")
    for key, token, patience in (("away", "route-away", PATIENCE), ("behind", "behind", PATIENCE),
                                 ("unpushed", "unpushed", PATIENCE),
                                 ("uncommitted", "uncommitted", UNCOMMITTED_PATIENCE),
                                 ("merging", "conflict-open", CONFLICT_PATIENCE),
                                 ("error", "sync-error", PATIENCE),
                                 ("dashboard", "dashboard-unread", PATIENCE)):
        if since.get(key) and now - since[key] > patience:
            found.append(f"{vault}:{token}-{(now - since[key]) // 60}m")
    return found


def self_test() -> int:
    bad = []

    def expect(name, got, want):
        ok = got == want
        print(f"{'PASS' if ok else 'FAIL'} {name}" + ("" if ok else f" — got {got!r}, want {want!r}"), flush=True)
        if not ok:
            bad.append(name)

    sha = "a" * 40
    expect("route: a head -> ok", route_class(0, f"{sha}\trefs/heads/main\n", ""), ("ok", sha))
    expect("route: answered, no such branch -> refused", route_class(0, "", "")[0], "refused")
    expect("route: answered with something that is no head -> refused", route_class(0, "warning: redirecting\n", "")[0], "refused")
    expect("route: the token refused -> refused", route_class(128, "", "remote: HTTP Basic: Access denied\nfatal: Authentication failed for 'https://g/'")[0], "refused")
    expect("route: the repository gone, or the grant -> refused", route_class(128, "", "remote: The project you were looking for could not be found or you don't have permission to view it.")[0], "refused")
    expect("route: 403 -> refused", route_class(128, "", "fatal: unable to access 'https://g/': The requested URL returned error: 403")[0], "refused")
    expect("route: GitLab starting -> away", route_class(128, "", "fatal: unable to access 'https://g/': The requested URL returned error: 502")[0], "away")
    expect("route: nobody there -> away", route_class(128, "", "fatal: unable to access 'https://g/': Failed to connect to g port 443 after 3 ms")[0], "away")
    expect("route: a silent connection -> away", route_class(128, "", "fatal: unable to access 'https://g/': Operation too slow. Less than 1 bytes/sec transferred the last 30 seconds")[0], "away")
    expect("route: the name gone -> away", route_class(128, "", "fatal: unable to access 'https://g/': Could not resolve host: g")[0], "away")
    expect("route: words this does not know -> failed", route_class(1, "", "fatal: something new")[0], "failed")

    level = {"read": "yes", "repo": "yes", "route": "ok", "known": "yes", "ahead": "0", "behind": "0",
             "dirty": "0", "merging": "no"}
    cond = lambda **over: conditions({**level, **over})  # noqa: E731
    none = dict.fromkeys(SINCE, False)
    expect("now: level -> nothing", cond(), none)
    expect("now: the repository's head is not in the space -> behind", cond(known="no"), {**none, "behind": True})
    expect("now: the space lacks commits it knows of -> behind", cond(behind="2"), {**none, "behind": True})
    expect("now: commits not pushed -> unpushed", cond(ahead="1"), {**none, "unpushed": True})
    expect("now: both -> both", cond(ahead="1", behind="1"), {**none, "behind": True, "unpushed": True})
    expect("now: pages not committed -> uncommitted", cond(dirty="3"), {**none, "uncommitted": True})
    expect("now: a merge open -> merging", cond(merging="yes"), {**none, "merging": True})
    expect("now: a merge open, with all it brings -> merging alone", cond(merging="yes", dirty="4", ahead="1", known="no"), {**none, "merging": True})
    expect("now: the seat gave no answer -> unread", conditions({}), {**none, "unread": True})
    expect("now: the seat could not be asked -> unread", conditions({"read": "no"}), {**none, "unread": True})
    expect("now: GitLab away -> away, and nothing said of level", cond(route="away", known="", ahead="", behind=""), {**none, "away": True})
    expect("now: the look failed in words unknown -> away", cond(route="failed", known="", ahead="", behind=""), {**none, "away": True})
    expect("now: refused -> not away, and nothing said of level", cond(route="refused", known="", ahead="", behind=""), none)
    expect("now: the space's own sync failed -> error", cond(status="error"), {**none, "error": True})
    expect("now: its sync failed while GitLab is away -> away alone", cond(route="away", known="", ahead="", behind="", status="error"), {**none, "away": True})
    expect("now: its sync failed while refused -> refused is said elsewhere, error not", cond(route="refused", known="", ahead="", behind="", status="error"), none)
    expect("now: the Dashboard could not be asked -> dashboard", cond(status="unread"), {**none, "dashboard": True})
    expect("now: a status this does not know -> nothing", cond(status="syncing"), none)

    expect("since: a condition that begins is stamped now", stamps({}, {**none, "behind": True}, 100)["behind"], 100)
    expect("since: one that holds keeps its stamp", stamps({"behind": 40}, {**none, "behind": True}, 100)["behind"], 40)
    expect("since: one that ended is dropped", stamps({"behind": 40}, none, 100), dict.fromkeys(SINCE))
    expect("since: a state file of another shape is read as nothing held", stamps({"old": 1}, {**none, "away": True}, 7)["away"], 7)

    held = lambda **s: {**dict.fromkeys(SINCE), **s}  # noqa: E731
    expect("sync: level -> no", wants_sync(level, held(), 1000), False)
    expect("sync: the repository moved -> at once", wants_sync(level, held(behind=1000), 1000), True)
    expect("sync: the space's own commit, just made -> not yet", wants_sync(level, held(unpushed=990), 1000), False)
    expect("sync: its own commit a minute old -> yes", wants_sync(level, held(unpushed=940), 1000), True)
    expect("sync: a merge open -> no", wants_sync(level, held(behind=900, merging=900), 1000), False)
    expect("sync: GitLab away -> no", wants_sync({**level, "route": "away"}, held(away=900), 1000), False)
    expect("sync: refused -> no", wants_sync({**level, "route": "refused"}, held(), 1000), False)
    expect("sync: pages not committed alone -> no", wants_sync(level, held(uncommitted=10), 1000), False)
    expect("sync: the space's own sync failed -> at once", wants_sync({**level, "status": "error"}, held(error=1000), 1000), True)
    expect("sync: its sync failed, a merge open -> no", wants_sync({**level, "status": "error"}, held(error=900, merging=900), 1000), False)
    expect("sync: the Dashboard unread -> no", wants_sync({**level, "status": "unread"}, held(dashboard=900), 1000), False)

    now = 100000
    ago = lambda minutes: now - 60 * minutes  # noqa: E731
    v = lambda obs=level, **s: verdict("x", obs, held(**s), now)  # noqa: E731
    expect("verdict: level -> nothing", v(), [])
    expect("verdict: the seat could not be asked, just now -> no token", v({"read": "no"}, unread=ago(1)), [])
    expect("verdict: … and that is deferred, never green", deferred(held(unread=ago(1)), now), True)
    expect("verdict: the seat could not be asked for long -> unread", v({"read": "no"}, unread=ago(21)), ["x:unread-21m"])
    expect("verdict: … and that is no longer deferred", deferred(held(unread=ago(21)), now), False)
    expect("verdict: nothing read back at all, for long -> unread", v({}, unread=ago(30)), ["x:unread-30m"])
    expect("verdict: a space that was read is not deferred", deferred(held(behind=ago(1)), now), False)
    expect("verdict: no repository in the folder -> not-a-clone", v({"read": "yes", "repo": "no"}), ["x:not-a-clone"])
    expect("verdict: refused -> at once", v({**level, "route": "refused"}), ["x:route-refused"])
    expect("verdict: GitLab away for a press -> nothing yet", v({**level, "route": "away"}, away=ago(15)), [])
    expect("verdict: GitLab away for longer -> route-away", v({**level, "route": "away"}, away=ago(25)), ["x:route-away-25m"])
    expect("verdict: behind for a moment -> nothing", v(behind=ago(1)), [])
    expect("verdict: behind at exactly the patience -> nothing yet", v(behind=now - PATIENCE), [])
    expect("verdict: behind for long -> behind", v(behind=ago(21)), ["x:behind-21m"])
    expect("verdict: unpushed for long -> unpushed", v(unpushed=ago(40)), ["x:unpushed-40m"])
    expect("verdict: uncommitted for half an hour -> nothing: the hourly sweep has not had its turn", v(uncommitted=ago(30)), [])
    expect("verdict: uncommitted past the sweep -> uncommitted", v(uncommitted=ago(80)), ["x:uncommitted-80m"])
    expect("verdict: a merge open half an hour -> nothing: a clash waiting in the page", v(merging=ago(30)), [])
    expect("verdict: a merge open past the hour -> conflict-open", v(merging=ago(61)), ["x:conflict-open-61m"])
    expect("verdict: refused and unpushed for long -> both", v({**level, "route": "refused"}, unpushed=ago(22)),
           ["x:route-refused", "x:unpushed-22m"])
    expect("verdict: its own sync failed a moment ago -> nothing: the look asks for a sync first", v({**level, "status": "error"}, error=ago(1)), [])
    expect("verdict: its own sync still failed after long -> sync-error", v({**level, "status": "error"}, error=ago(25)), ["x:sync-error-25m"])
    expect("verdict: the Dashboard unread for a moment -> no token", v({**level, "status": "unread"}, dashboard=ago(1)), [])
    expect("verdict: … and that is deferred, never green", deferred(held(dashboard=ago(1)), now), True)
    expect("verdict: the Dashboard unread for long -> dashboard-unread", v({**level, "status": "unread"}, dashboard=ago(21)), ["x:dashboard-unread-21m"])
    expect("verdict: … and that is no longer deferred", deferred(held(dashboard=ago(21)), now), False)
    expect("verdict: a token carries no blank, so the row's line splits back", all(" " not in t for t in v(behind=ago(99), merging=ago(99))), True)

    print(f"self-test: {len(bad) and 'FAIL' or 'OK'} — {len(bad)} failure(s) {bad}", flush=True)
    return 1 if bad else 0


# ---- the live part --------------------------------------------------------------------------------

# What the seat is asked about a space's own repository: one `key=value` line each. `read=yes` is its
# first word, so an answer that never came is told from one that says "no".
FACTS = r"""
d=$1
echo read=yes
git -C "$d" rev-parse --git-dir >/dev/null 2>&1 && [ "$(git -C "$d" rev-parse --show-toplevel 2>/dev/null)" = "$d" ] \
  || { echo repo=no; exit 0; }
echo repo=yes
echo "head=$(git -C "$d" rev-parse -q --verify HEAD 2>/dev/null)"
if [ -e "$d/.git/MERGE_HEAD" ]; then echo merging=yes; else echo merging=no; fi
echo "dirty=$(GIT_OPTIONAL_LOCKS=0 git -C "$d" status --porcelain 2>/dev/null | wc -l)"
"""

# Where the repository's head stands against the space's: is it in the space at all, and how many
# commits each side has that the other lacks.
RELATION = r"""
d=$1; remote=$2
if git -C "$d" cat-file -e "$remote^{commit}" 2>/dev/null; then
  echo known=yes
  echo "ahead=$(git -C "$d" rev-list --count "$remote..HEAD" 2>/dev/null)"
  echo "behind=$(git -C "$d" rev-list --count "HEAD..$remote" 2>/dev/null)"
else
  echo known=no
fi
"""

# The repository itself, asked from outside any repository, so that no repository's config has a say:
# the seat's environment alone gives git its credential. A connection that carries nothing is given up
# after half a minute (curl's low-speed rule).
LS_REMOTE = r"""
cd / && exec git -c http.lowSpeedLimit=1 -c http.lowSpeedTime=30 ls-remote "$1" "refs/heads/$2"
"""


def in_seat(seat: list, script: str, *args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([*seat, "env", "GIT_TERMINAL_PROMPT=0", "sh", "-c", script, "sh", *args],
                          capture_output=True, text=True, timeout=timeout)


def pairs(text: str) -> dict:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def observe(seat: list, name: str, space: dict, data_dir: str, dash: "Dashboard") -> dict:
    path = f"{data_dir}/{space['folder']}"
    try:
        obs = pairs(in_seat(seat, FACTS, path).stdout)
        if obs.get("read") != "yes" or obs.get("repo") != "yes":
            return obs
        r = in_seat(seat, LS_REMOTE, space["sync"]["url"], space["sync"]["branch"])
        obs["route"], obs["remote"] = route_class(r.returncode, r.stdout, r.stderr)
        if obs["route"] == "ok":
            obs.update(pairs(in_seat(seat, RELATION, path, obs["remote"]).stdout))
        obs["status"], obs["status_said"] = dash.status(name)
        return obs
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"read": "no", "why": type(exc).__name__}


def said(obs: dict) -> str:
    """One look, for the journal: heads cut short, no file's name."""
    if obs.get("read") != "yes":
        return f"the seat could not be asked ({obs.get('why', 'no answer')})"
    if obs.get("repo") != "yes":
        return "its folder is no repository"
    here = (obs.get("head") or "none")[:8]
    if obs.get("route") != "ok":
        there = f"the repository: {obs.get('route')}"
    else:
        there = (f"the repository at {obs['remote'][:8]}, "
                 + (f"{obs.get('behind')} behind and {obs.get('ahead')} ahead" if obs.get("known") == "yes"
                    else "a head the space does not hold"))
    return (f"the space at {here}, {there}; {obs.get('dirty')} not committed"
            + ("; a merge open" if obs.get("merging") == "yes" else "")
            + f"; its own sync: {obs.get('status_said', 'not asked')}")


class Dashboard:
    """The administrator's session on the Dashboard — signed in at the first question of a look, out at
    its end — for the two things only it can answer: a space's own sync status, and the Dashboard's own
    sync for the space, which waits and says what it did. What it could not do is journal words and a
    status of `unread`, never a finding by itself: the next look sees whether the space is level, and that
    is what the row reports."""

    def __init__(self, bundle: dict):
        self.bundle = bundle
        self.tmp = tempfile.mkdtemp()
        self.jar = os.path.join(self.tmp, "jar")
        self.signed_in = None  # None: not asked yet; True; or why the sign-in failed (str)
        self.ids: dict = {}

    def call(self, method: str, path: str, body=None, timeout: int = 30):
        args = ["curl", "-sS", "--connect-to", f"{HOST}:443:{self.bundle['address']}:{self.bundle.get('port', 443)}",
                "-b", self.jar, "-c", self.jar, "-o", "-", "-w", "\n%{http_code}",
                "--max-time", str(timeout), "-X", method, f"https://{HOST}{path}"]
        data = None
        if body is not None:
            args += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
            data = json.dumps(body)
        r = subprocess.run(args, input=data, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"curl exited {r.returncode}: {r.stderr.strip()[:160]}")
        text, _, code = r.stdout.rpartition("\n")
        try:
            return int(code), json.loads(text) if text.strip() else None
        except ValueError:
            return int(code), text[:160]

    def _sign_in(self):
        """-> None once signed in, else why not (kept: one failed sign-in is not tried again in a look)."""
        if self.signed_in is True:
            return None
        if isinstance(self.signed_in, str):
            return self.signed_in
        try:
            with open(self.bundle["password_file"]) as f:
                password = f.read().strip()
            code, answer = self.call("POST", "/.dashboard/api/login",
                                     {"username": "admin", "password": password, "rememberMe": False})
            if code != 200 or not isinstance(answer, dict) or answer.get("status") != "ok":
                self.signed_in = f"the administrator's sign-in answered {code}"
                return self.signed_in
            code, spaces = self.call("GET", "/.dashboard/api/admin/spaces")
            if code != 200 or not isinstance(spaces, dict):
                self.signed_in = f"the spaces could not be listed ({code})"
                return self.signed_in
            self.ids = {}
            for sid, space in spaces.items():
                self.ids.setdefault(space.get("name"), []).append(sid)
            self.signed_in = True
            return None
        except (RuntimeError, OSError) as exc:
            self.signed_in = f"the Dashboard could not be asked ({exc})"
            return self.signed_in

    def _space(self, name: str):
        """-> (id, None) | (None, why)."""
        why = self._sign_in()
        if why:
            return None, why
        ids = self.ids.get(name) or []
        if len(ids) != 1:
            return None, f"the space is not exactly one space ({len(ids)} of that name)"
        return ids[0], None

    def status(self, name: str) -> tuple[str, str]:
        """The space's own sync status -> ("idle" | "error" | <another state the server names> | "unread",
        words for the journal: the state, an error's kind beside it — never its message, which names
        files and hosts)."""
        sid, why = self._space(name)
        if not sid:
            return "unread", why
        try:
            code, answer = self.call("GET", f"/.dashboard/api/admin/spaces/{sid}/git")
        except (RuntimeError, OSError) as exc:
            return "unread", f"the status could not be asked for ({exc})"
        sync = answer.get("sync") if isinstance(answer, dict) else None
        if code != 200 or not isinstance(sync, dict) or not isinstance(sync.get("state"), str):
            return "unread", f"the status answered {code} without a sync state"
        state = sync["state"]
        kind = sync.get("kind")
        return state, state + (f" ({kind})" if state == "error" and isinstance(kind, str) else "")

    def sync(self, name: str) -> str:
        """The Dashboard's own sync for the space, which waits for it -> what it said, for the journal."""
        sid, why = self._space(name)
        if not sid:
            return f"the sync could not be asked for ({why})"
        try:
            # each git command of a sync is ended by the server after a minute: fetch, merge, push
            code, answer = self.call("POST", f"/.dashboard/api/admin/spaces/{sid}/git/sync", {}, timeout=240)
        except (RuntimeError, OSError) as exc:
            return f"the sync could not be asked for ({exc})"
        if code == 200 and isinstance(answer, dict) and "outcome" in answer:
            return f"SilverBullet synced: {answer['outcome']}"
        kind = answer.get("kind") if isinstance(answer, dict) else None
        return f"SilverBullet's sync answered {code}" + (f", {kind}" if kind else "")

    def close(self) -> None:
        if self.signed_in is True:
            try:
                self.call("GET", "/.dashboard/api/logout")
            except (RuntimeError, OSError):
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)


def main(bundle: dict) -> None:
    now = int(time.time())
    try:
        with open(bundle["state_file"], encoding="utf-8") as fh:
            state = json.load(fh)
        if not isinstance(state, dict):
            state = {}
    except (OSError, ValueError):
        state = {}  # the first look after a boot: every condition's time starts now
    found, waiting = [], []
    data_dir = bundle.get("data_dir", "/data")
    dash = Dashboard(bundle)
    try:
        for name in sorted(bundle["spaces"]):
            space = bundle["spaces"][name]
            vault = space["sync"]["vault"]
            obs = observe(bundle["seat"], name, space, data_dir, dash)
            since = stamps(state.get(vault) if isinstance(state.get(vault), dict) else {}, conditions(obs), now)
            log(f"{name!r}: {said(obs)}")
            for ask in range(ASKS):
                if obs.get("repo") != "yes" or not wants_sync(obs, since, now):
                    break
                if ask:
                    time.sleep(ASK_AGAIN_AFTER)
                why = "not level with its repository" if since.get("behind") or since.get("unpushed") else "its own sync failed"
                log(f"{name!r}: {why} — {dash.sync(name)}")
                obs = observe(bundle["seat"], name, space, data_dir, dash)
                since = stamps(since, conditions(obs), now)
                log(f"{name!r}: {said(obs)}")
            state[vault] = since
            found += verdict(vault, obs, since, now)
            if deferred(since, now):
                waiting.append(vault)
    finally:
        dash.close()
    tmp = bundle["state_file"] + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, bundle["state_file"])
    if found:
        log("red " + " ".join(found))
    elif waiting:
        log("unread " + ",".join(waiting))
    else:
        log("green")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--self-test"]:
        sys.exit(self_test())
    if args:
        print(f"silverbullet-spaces: refused — arguments {args!r}, expected none or --self-test", flush=True)
        sys.exit(2)
    main(json.load(sys.stdin))
