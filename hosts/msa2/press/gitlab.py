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
"""
import http.client
import json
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
    """Open the merge request from `branch`, and return it. Unsquashed, by its own setting:
    the projects squash by default, and a squash is another commit than msa2 built from
    ([[press-merges-and-closes]]). Its branch goes with its merge."""
    return call(repo, "POST", "/merge_requests", {
        "source_branch": branch, "target_branch": repo["branch"], "title": title,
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


def trace(mr, found, commit):
    """What a gate looked like at one read, for telling whether anything moved since: its
    pipeline, that pipeline's state, and each job's. And whether a job of it is running."""
    pipe = pipeline_of(mr, commit)
    rows = sorted((job.get("id") or 0, str(job.get("status"))) for job in (found or [])
                  if isinstance(job, dict))
    seen = (pipe.get("id"), pipe.get("status"), tuple(rows)) if pipe else (None, None, ())
    return seen, any(status == "running" for _id, status in rows)
