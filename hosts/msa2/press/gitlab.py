#!/usr/bin/env python3
"""press-gitlab — what the press says to a GitLab, and the one judgment it takes from the
answers: a gate's verdict (ADR-0102's amendment of 2026-11-17 on the merge requests and
their gates). Part 2 imports it (stage.py); it is no program of its own.

The estate has TWO GitLabs — the forge, and msa2's own — and a repo of the press lives on
one of them. Nothing here knows which: every call is handed the repo as the roster has it,
with the address of its GitLab's API (`api`), its project there (`project`) and the file
that holds the token that merges (`merge_token_file`). The token is read at each call and
sent as a header: it reaches no command line and no environment.

AN ANSWER, OR NONE. A call ends one of three ways, and no caller may take one for another:
    it returns   what the GitLab said, parsed
    Refused      the GitLab answered with an error: `.status`, and its own words, one line
                 of them. A token it does not take is this (401, 403); so is a project it
                 does not know (404) and a request it will not carry out (400, 405, 409, 422)
    Away         it did not answer: no connection, no reply in time, a reply cut off, one
                 that is no JSON, or 502, 503, 504 — what a GitLab that is starting, or the
                 door in front of it, says. Whoever asked has read NOTHING: a gate that
                 could not be read is unread, never red and never green
The old press learned the difference the hard way (2026-09-23: a merge that met `Connection
refused` crashed the run, a minute before GitLab answered again), and learned to keep an
error's words to one line (2026-09-24: a booting GitLab answers 502 with a whole page).

A GATE'S VERDICT (`verdict`) is read off the merge request, and counts for ONE commit: the
one the run pushed. Right after a push GitLab still shows the pipeline of the branch's old
head, so a verdict is taken only when the merge request's head and its pipeline are both at
that commit (the old press, 2026-08-21: a stale failed pipeline red an entire run).
    green   its pipeline ended `success`
    red     its pipeline ended any other way — `failed`, `canceled`, `skipped` — or one of
            its jobs has failed while the others still run (the old press, 2026-09-13: two
            failed jobs sat behind a 45-minute wait for the pipeline to conclude). A job
            that may fail does not count, nor one the runner lost: GitLab runs that again
    wait    anything else — no pipeline for the commit yet, or one that has not ended
    gone    the merge request is no longer open: another hand merged or closed it

HOW A BRANCH STANDS (`door`) is the second judgment, read off the rules that protect
branches in a project (ADR-0102's amendment of 2026-11-18 on the merge and the closing of
`main`). The press closes `main` on a GitLab by those rules, and opens it by them:
    open      one rule named for the branch, with the levels the roster declares for an
              open `main` — who may push, who may merge
    closed    no rule named for the branch, and the press's covering rule alone: the
              branch's name with `*` behind it, push and merge at `No one`. The branch is
              protected by it, and no account can push or merge — a project's Owner neither
              (measured on both GitLabs, 2026-11-18)
    between   both rules. GitLab lets the most permissive of the rules that cover a branch
              decide, so this is open — the state a closing or an opening passes through,
              and where one that was cut short is found
    other     anything else, in words: a rule of its own with other levels, a third rule
              that covers the branch, an entry that names a person, or no rule at all — the
              branch is then not protected. The press changes nothing it did not make
The covering rule is why `main` is never unprotected: it is added before the branch's own
rule is removed, and removed after that rule is back. The two other ways were weighed and
not taken. Removing a branch's only rule and adding another leaves the branch open to
every Developer in between — and for good when the second call is lost, which a line that
drops for a few minutes makes of it. Changing a rule in place is one call, and GitLab's own
page marks it as needing a licence: it went through on the forge on 2026-11-18 all the
same, and the press does not build on what its page says it may take away.

A BRANCH'S OWN GATE (`branch_verdict`) is the third judgment (ADR-0102's amendment of
2026-11-21 on the read of every box). After its merge a repo's `main` gets a pipeline of
its own, and in the estate's own repo that pipeline is what hands the merge to the boxes:
its last job moves the branch they read. A red one means no box of that repo ever stages,
so the press reads it while it waits for the boxes. It is the newest pipeline GitLab made
for the commit on that branch, judged by the words of a gate's verdict: green, red — at
its first failed job, or however else it ended — or wait, while there is none yet or it
has not ended. It never says `gone`: a branch is not a merge request.
"""
import http.client
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

# How long one call may take. A call is never tried again here: what a caller makes of a
# GitLab that is away — wait, give up — is the caller's, and a retry inside would hide it.
TIMEOUT_S = 30
# The pipeline's own words for having ended, and the ones that are not `success`.
ENDED = ("success", "failed", "canceled", "skipped")
# A job that failed for this reason is run again by the gate itself (`retry: when` in the
# gates' own files): its failure is not yet the gate's.
RUNNER_LOST = "runner_system_failure"
# What a merge request's title begins with while it is a draft: GitLab reads the draft off
# the title and refuses to merge one, for every account (405; measured on both GitLabs,
# 2026-11-18). The press opens its merge requests so, and takes the word away right before
# its own merge: a hand cannot merge one while its gate runs.
DRAFT = "Draft: "
# GitLab's own words for "not yet, ask again" about whether a merge request can merge (the
# old press, 2026-09: a 405 says the same for a wait and for a wall, and only this word
# tells them apart). Every other word but MERGEABLE is a state a wait cannot change.
MERGEABLE = "mergeable"
NOT_YET = ("checking", "unchecked", "preparing", "ci_still_running", "approvals_syncing")
# GitLab's levels for who may push or merge: no one, Developers and up, Maintainers and up.
NO_ONE = 0
LEVELS = (NO_ONE, 30, 40)
# One read of a project's rules holds this many: more would be a second page nobody read.
RULES_PAGE = 100


class Refused(Exception):
    """The GitLab answered, and with an error. `status` is the HTTP status."""

    def __init__(self, status, words):
        self.status = status
        super().__init__("%s: %s" % (status, words) if status else words)


class Away(Exception):
    """The GitLab did not answer. Nothing was read."""


def one_line(text, n=300):
    """What a GitLab said, in one line: its `message` or `error` where it sent JSON, else the
    text itself with its whitespace folded — never a page of HTML down a journal."""
    text = text if isinstance(text, str) else str(text)  # an error's own words, say
    try:
        said = json.loads(text)
        if isinstance(said, dict):
            said = said.get("message", said.get("error", said))
        text = said if isinstance(said, str) else json.dumps(said, sort_keys=True)
    except ValueError:
        pass
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 1] + "…"


def call(repo, method, path, body=None, timeout=TIMEOUT_S):
    """One call of a repo's GitLab: `path` under its project, `body` as JSON. Returns what it
    answered, parsed — None for an answer with nothing in it. Refused, or Away (the header)."""
    try:
        with open(repo["merge_token_file"]) as f:
            token = f.read().strip()
    except OSError as e:
        raise Refused(None, "the token that merges was not read on this box: %s" % e)
    if not token:
        raise Refused(None, "the file of the token that merges is empty: %s" % repo["merge_token_file"])
    url = "%s/projects/%s%s" % (repo["api"].rstrip("/"),
                               urllib.parse.quote(repo["project"], safe=""), path)
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method, headers={
        "PRIVATE-TOKEN": token, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            text = answer.read()
    except urllib.error.HTTPError as e:
        try:
            said = e.read().decode("utf-8", "replace")
        except (OSError, http.client.HTTPException):
            said = ""
        if e.code in (502, 503, 504):
            raise Away("HTTP %d from %s" % (e.code, repo["api"]))
        raise Refused(e.code, one_line(said) or "it said nothing more")
    except (urllib.error.URLError, http.client.HTTPException, socket.timeout, ConnectionError,
            TimeoutError) as e:
        raise Away("%s did not answer: %s" % (repo["api"], one_line(getattr(e, "reason", e), 160)))
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except ValueError:
        raise Away("%s answered with something that is no JSON: %s"
                   % (repo["api"], one_line(text.decode("utf-8", "replace"), 120)))


def _branch(name):
    return urllib.parse.quote(name, safe="")


def open_requests(repo, branch, timeout=TIMEOUT_S):
    """The open merge requests from `branch` into the repo's own branch: GitLab allows one."""
    found = call(repo, "GET", "/merge_requests?state=opened&source_branch=%s&target_branch=%s&per_page=20"
                 % (_branch(branch), _branch(repo["branch"])), timeout=timeout)
    if not isinstance(found, list):
        raise Away("%s answered a list of merge requests with something else" % repo["api"])
    return found


def open_request(repo, branch, title, description, timeout=TIMEOUT_S):
    """Open the merge request from `branch`, as a DRAFT, and return it. Unsquashed, by its
    own setting: the projects squash by default, and a squash is another commit than msa2
    built from ([[press-merges-and-closes]]). Its branch goes with its merge."""
    return call(repo, "POST", "/merge_requests", {
        "source_branch": branch, "target_branch": repo["branch"], "title": DRAFT + title,
        "description": description, "remove_source_branch": True, "squash": False},
        timeout=timeout)


def request(repo, iid, timeout=TIMEOUT_S):
    return call(repo, "GET", "/merge_requests/%d" % iid, timeout=timeout)


def close_request(repo, iid, timeout=TIMEOUT_S):
    return call(repo, "PUT", "/merge_requests/%d" % iid, {"state_event": "close"}, timeout=timeout)


def delete_branch(repo, branch, timeout=TIMEOUT_S):
    """Delete a branch. One that is not there is deleted already: True when this call
    deleted it, False when there was none."""
    try:
        call(repo, "DELETE", "/repository/branches/%s" % _branch(branch), timeout=timeout)
    except Refused as e:
        if e.status == 404:
            return False
        raise
    return True


def jobs(repo, pipeline, timeout=TIMEOUT_S):
    found = call(repo, "GET", "/pipelines/%d/jobs?per_page=100" % pipeline, timeout=timeout)
    if not isinstance(found, list):
        raise Away("%s answered a list of jobs with something else" % repo["api"])
    return found


def cancel(repo, pipeline, timeout=TIMEOUT_S):
    return call(repo, "POST", "/pipelines/%d/cancel" % pipeline, timeout=timeout)


# ---------------------------------------------------------------- the merge

def project(repo, timeout=TIMEOUT_S):
    """The project itself: how it merges is in it (`merge_method`, `squash_option`)."""
    found = call(repo, "GET", "", timeout=timeout)
    if not isinstance(found, dict):
        raise Away("%s answered a project with something else" % repo["api"])
    return found


def ready(repo, iid, title, timeout=TIMEOUT_S):
    """Take a merge request out of its draft: its title, without the word."""
    return call(repo, "PUT", "/merge_requests/%d" % iid, {"title": title}, timeout=timeout)


def draft(repo, iid, title, timeout=TIMEOUT_S):
    """Make a merge request a draft again: a run that goes back to its gates leaves none of
    its merge requests where a hand could merge it."""
    return call(repo, "PUT", "/merge_requests/%d" % iid, {"title": DRAFT + title}, timeout=timeout)


def merge(repo, iid, commit, timeout=TIMEOUT_S):
    """Merge a merge request at exactly this commit — GitLab refuses when its head is
    another — unsquashed, its branch to go with it. In a project that merges fast-forward
    the commit itself becomes the branch's tip, under its own hash."""
    return call(repo, "PUT", "/merge_requests/%d/merge" % iid, {
        "sha": commit, "squash": False, "should_remove_source_branch": True}, timeout=timeout)


# ---------------------------------------------------------------- how a branch stands

def rules(repo, timeout=TIMEOUT_S):
    """The rules that protect branches in the repo's project, all of them."""
    found = call(repo, "GET", "/protected_branches?per_page=%d" % RULES_PAGE, timeout=timeout)
    if not isinstance(found, list):
        raise Away("%s answered a list of rules with something else" % repo["api"])
    if len(found) >= RULES_PAGE:
        raise Away("%s holds %d rules or more for this project: one read does not hold them "
                   "all, and a rule that was not read may cover the branch" % (repo["api"], RULES_PAGE))
    return found


def protect(repo, name, push, merge_, timeout=TIMEOUT_S):
    """Add a rule: who may push to the branches it names, and who may merge into them."""
    return call(repo, "POST", "/protected_branches", {
        "name": name, "push_access_level": push, "merge_access_level": merge_,
        "allow_force_push": False}, timeout=timeout)


def unprotect(repo, name, timeout=TIMEOUT_S):
    """Remove a rule. One that is not there is removed already: True when this call removed
    it, False when there was none."""
    try:
        call(repo, "DELETE", "/protected_branches/%s" % _branch(name), timeout=timeout)
    except Refused as e:
        if e.status == 404:
            return False
        raise
    return True


def branch(repo, name, timeout=TIMEOUT_S):
    """A branch as its GitLab has it: whether a rule protects it is `protected`."""
    found = call(repo, "GET", "/repository/branches/%s" % _branch(name), timeout=timeout)
    if not isinstance(found, dict):
        raise Away("%s answered a branch with something else" % repo["api"])
    return found


def cover_of(name):
    """The press's covering rule for a branch: the branch's name with `*` behind it, which
    covers the branch itself — GitLab's `*` stands for any run of characters, none included
    (read off both GitLabs on 2026-11-18: `main*` matched one branch, `main`) — and any
    branch whose name begins with it, for as long as the closing stands."""
    return name + "*"


def covers(pattern, name):
    """Whether a rule covers a branch, as GitLab reads a rule's name: `*` is any run of
    characters, and everything else is itself."""
    return re.fullmatch(".*".join(re.escape(part) for part in str(pattern).split("*")),
                        name) is not None


def _levels(rule, key):
    """Who a rule lets push or merge: its levels, sorted — or None where an entry names a
    person, a group or a key, which is no level and nothing the press ever writes."""
    found = []
    for entry in rule.get(key) or []:
        if not isinstance(entry, dict) or any(entry.get(k) is not None
                                              for k in ("user_id", "group_id", "deploy_key_id")):
            return None
        found.append(entry.get("access_level"))
    return sorted(found, key=lambda level: (not isinstance(level, int), level))


def _lets(rule):
    """A rule in a sentence: who it lets push and merge."""
    def named(key):
        levels = _levels(rule, key)
        return "someone by name" if levels is None else "/".join(
            {NO_ONE: "no one", 30: "Developers", 40: "Maintainers", 60: "administrators"}.get(
                level, "level %r" % (level,)) for level in levels) or "nobody it names"
    return "push by %s, merge by %s%s" % (named("push_access_levels"), named("merge_access_levels"),
                                          ", force push allowed" if rule.get("allow_force_push") else "")


def door(found, name, open_levels):
    """How a branch stands, from its project's rules (the header, HOW A BRANCH STANDS):
    (`open` | `closed` | `between` | `other`, the words for it). `found` is what `rules`
    answered, `name` the branch, and `open_levels` what the roster declares for an open
    branch: {"push": level, "merge": level}."""
    cover = cover_of(name)
    mine = [rule for rule in found if isinstance(rule, dict) and rule.get("name") == name]
    covering = [rule for rule in found if isinstance(rule, dict) and rule.get("name") == cover]
    others = sorted(str(rule.get("name")) for rule in found
                    if isinstance(rule, dict) and rule.get("name") not in (name, cover)
                    and covers(rule.get("name"), name))
    if others:
        return "other", ("a rule the press did not make covers %s: %s"
                         % (name, ", ".join("`%s`" % other for other in others)))
    if len(mine) > 1 or len(covering) > 1:
        return "other", "a rule is there twice"

    def is_(rule, push, merge_):
        return (_levels(rule, "push_access_levels") == [push]
                and _levels(rule, "merge_access_levels") == [merge_]
                and not rule.get("allow_force_push"))

    if mine and not is_(mine[0], open_levels["push"], open_levels["merge"]):
        return "other", ("the rule `%s` is not the one the roster declares for an open %s: %s"
                         % (name, name, _lets(mine[0])))
    if covering and not is_(covering[0], NO_ONE, NO_ONE):
        return "other", ("the rule `%s` is not the press's closing: %s"
                         % (cover, _lets(covering[0])))
    if mine and covering:
        return "between", ("both the rule `%s` and the press's `%s` are there, so it is open: "
                           "a closing or an opening was cut short" % (name, cover))
    if mine:
        return "open", "the rule `%s`: %s" % (name, _lets(mine[0]))
    if covering:
        return "closed", "the press's rule `%s` alone: no account pushes or merges" % cover
    return "other", "no rule protects %s" % name


# ---------------------------------------------------------------- a gate's verdict

def pipeline_of(mr, commit):
    """The pipeline that judges `commit` on this merge request, or None: its head pipeline,
    and only while the merge request's own head and that pipeline are both at the commit."""
    pipe = mr.get("head_pipeline") if isinstance(mr, dict) else None
    if (isinstance(pipe, dict) and isinstance(pipe.get("id"), int) and commit
            and mr.get("sha") == commit and pipe.get("sha") == commit):
        return pipe
    return None


def failed_jobs(found):
    """The jobs whose failure is the gate's verdict already (the header): failed, not allowed
    to fail, and not lost by the runner."""
    return [job for job in (found if isinstance(found, list) else [])
            if isinstance(job, dict) and job.get("status") == "failed"
            and not job.get("allow_failure") and job.get("failure_reason") != RUNNER_LOST]


def verdict(mr, found, commit):
    """One read of a gate: (`green` | `red` | `wait` | `gone`, the words for it). `mr` is the
    merge request as GitLab answered it, `found` its pipeline's jobs — None where they were
    not read — and `commit` the commit this run pushed."""
    state = mr.get("state") if isinstance(mr, dict) else None
    if state != "opened":
        return "gone", "its merge request is %s, not open" % (state or "in no state GitLab names")
    pipe = pipeline_of(mr, commit)
    if pipe is None:
        return "wait", "no pipeline for the pushed commit yet"
    status = pipe.get("status") or "created"
    failed = failed_jobs(found)
    names = ", ".join(sorted(str(job.get("name")) for job in failed))
    if status == "success":
        return "green", "pipeline %d passed" % pipe["id"]
    if status in ENDED:
        return "red", "pipeline %d %s%s" % (pipe["id"], status, " — %s" % names if names else "")
    if failed:
        return "red", "%s failed in pipeline %d, which still runs" % (names, pipe["id"])
    return "wait", "pipeline %d is %s" % (pipe["id"], status)


def branch_pipelines(repo, commit, timeout=TIMEOUT_S):
    """The pipelines GitLab made for `commit` on the repo's own branch — the push that put
    the commit there, and any run started again — newest first. None of a merge request's:
    those run for the same commit under another ref."""
    found = call(repo, "GET", "/pipelines?sha=%s&ref=%s&per_page=20"
                 % (urllib.parse.quote(commit, safe=""), _branch(repo["branch"])), timeout=timeout)
    if not isinstance(found, list):
        raise Away("%s answered a list of pipelines with something else" % repo["api"])
    mine = [pipe for pipe in found if isinstance(pipe, dict) and isinstance(pipe.get("id"), int)
            and pipe.get("sha") == commit and pipe.get("ref") == repo["branch"]]
    return sorted(mine, key=lambda pipe: pipe["id"], reverse=True)


def branch_verdict(pipe, found):
    """One read of a branch's own gate (the header): (`green` | `red` | `wait`, the words for
    it). `pipe` is the newest pipeline for the commit on that branch, or None while GitLab
    has made none; `found` its jobs — None where they were not read."""
    if pipe is None:
        return "wait", "no pipeline on the branch for the merged commit yet"
    status = pipe.get("status") or "created"
    failed = failed_jobs(found)
    names = ", ".join(sorted(str(job.get("name")) for job in failed))
    if status == "success":
        return "green", "pipeline %d passed" % pipe["id"]
    if status in ENDED:
        return "red", "pipeline %d %s%s" % (pipe["id"], status, " — %s" % names if names else "")
    if failed:
        return "red", "%s failed in pipeline %d, which still runs" % (names, pipe["id"])
    return "wait", "pipeline %d is %s" % (pipe["id"], status)


def trace(mr, found, commit):
    """What a gate looked like at one read, for telling whether anything moved since: its
    pipeline, that pipeline's state, and each job's. And whether a job of it is running."""
    pipe = pipeline_of(mr, commit)
    rows = sorted((job.get("id") or 0, str(job.get("status"))) for job in (found or [])
                  if isinstance(job, dict))
    seen = (pipe.get("id"), pipe.get("status"), tuple(rows)) if pipe else (None, None, ())
    return seen, any(status == "running" for _id, status in rows)
