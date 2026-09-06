"""GitLab REST helpers for the finalize/analysis merge door.

Auto-merge mechanics (plan decision #8): stage commits push with -o ci.skip,
so the MR has no head pipeline for merge-when-pipeline-succeeds to wait on —
instead the pipeline itself creates the MR and immediately PUTs /merge.

The immediate PUT races GitLab's async mergeability check and 405s — verified
live 2026-06-12 (the campaign .gitignore-fix MRs) — so merge_mr retries ~6×5s.
A conflict stays 4xx after the retries ⇒ the job fails ⇒ Mailgun email; the MR
sits open as the conflict gate, exactly the ratified intent.

Auth: CAMPAIGNS_BOT_TOKEN (the campaigns group bot, api scope). Endpoints and
project ids come from the CI-provided environment.
"""

import logging
import os
import time
from urllib.parse import quote

import requests

logger = logging.getLogger(__name__)

MERGE_ATTEMPTS = 6
MERGE_RETRY_DELAY = 5
# Status codes the mergeability race produces; anything else is a real error.
_RETRYABLE_MERGE = {405, 406, 409, 422}


class MergeRequestError(Exception):
    """An MR could not be created or merged; message carries the API detail."""


def _api() -> str:
    return os.environ.get("CI_API_V4_URL", "https://gitlab.manamesh.org/api/v4")


def _headers() -> dict:
    return {"PRIVATE-TOKEN": os.environ["CAMPAIGNS_BOT_TOKEN"]}


def _project(project_path: str) -> str:
    return quote(project_path, safe="")


def list_mrs(project_path: str, source_branch: str, state: str) -> list[dict]:
    r = requests.get(
        f"{_api()}/projects/{_project(project_path)}/merge_requests",
        headers=_headers(),
        params={"source_branch": source_branch, "state": state},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()


def create_mr(project_path: str, source_branch: str, target_branch: str, title: str) -> dict:
    """Create the MR. remove_source_branch stays FALSE: deleting the source
    branch would cancel the very pipeline running this job."""
    r = requests.post(
        f"{_api()}/projects/{_project(project_path)}/merge_requests",
        headers=_headers(),
        data={
            "source_branch": source_branch,
            "target_branch": target_branch,
            "title": title,
            "remove_source_branch": "false",
        },
        timeout=60,
    )
    if r.status_code not in (200, 201):
        raise MergeRequestError(
            f"MR create {project_path} {source_branch}->{target_branch}: "
            f"HTTP {r.status_code}: {r.text[:1000]}"
        )
    return r.json()


def merge_mr(
    project_path: str,
    iid: int,
    attempts: int = MERGE_ATTEMPTS,
    delay: int = MERGE_RETRY_DELAY,
) -> dict:
    """PUT /merge with the mergeability-race retry. Raises after the budget."""
    last = None
    for attempt in range(1, attempts + 1):
        r = requests.put(
            f"{_api()}/projects/{_project(project_path)}/merge_requests/{iid}/merge",
            headers=_headers(),
            timeout=60,
        )
        if r.status_code == 200:
            logger.info(f"MR !{iid} merged (attempt {attempt})")
            return r.json()
        last = f"HTTP {r.status_code}: {r.text[:500]}"
        if r.status_code not in _RETRYABLE_MERGE:
            break
        logger.info(f"MR !{iid} not mergeable yet (attempt {attempt}/{attempts}): {last}")
        if attempt < attempts:
            time.sleep(delay)
    raise MergeRequestError(
        f"MR !{iid} in {project_path} did not merge after {attempts} attempts "
        f"(conflict or block — resolve in the GitLab UI): {last}"
    )


def branch_tip(project_path: str, branch: str) -> str | None:
    """The branch's current head sha, or None when the branch does not exist."""
    r = requests.get(
        f"{_api()}/projects/{_project(project_path)}/repository/branches/{quote(branch, safe='')}",
        headers=_headers(),
        timeout=60,
    )
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()["commit"]["id"]


def contained_in_main(project_path: str, sha: str) -> bool:
    """Is `sha` reachable from main? Exactly when the merge-base of the two is `sha`."""
    r = requests.get(
        f"{_api()}/projects/{_project(project_path)}/repository/merge_base",
        headers=_headers(),
        params={"refs[]": ["main", sha]},
        timeout=60,
    )
    r.raise_for_status()
    return r.json().get("id") == sha


def ensure_merged(project_path: str, source_branch: str, title: str) -> str:
    """Idempotent finalize: make sure source_branch is merged into main.

    Re-run safe in every state: the branch tip already on main -> no-op; an open
    MR (from a previous attempt) is reused; otherwise the MR is created fresh.
    Returns a short outcome string for the job log.

    Decided by CONTAINMENT of the tip, never by an MR's state: a re-created branch
    (the runbook's re-transcribe route) carries a MERGED MR from its first run under
    the same name, and answering "already merged" from that left the real transcript
    on the branch while main kept none — measured 2026-09-06 on the first re-run
    after [[dnd-worker-lfs-filter]] ([[meetings-retranscribe]]).
    """
    tip = branch_tip(project_path, source_branch)
    if tip and contained_in_main(project_path, tip):
        logger.info(f"{source_branch}: tip {tip[:8]} already on main")
        return f"already merged ({tip[:8]} on main)"

    opened = list_mrs(project_path, source_branch, "opened")
    if opened:
        mr = opened[0]
        logger.info(f"{source_branch}: reusing open MR !{mr['iid']}")
    else:
        mr = create_mr(project_path, source_branch, "main", title)
        logger.info(f"{source_branch}: created MR !{mr['iid']}")

    merge_mr(project_path, mr["iid"])
    return f"merged (!{mr['iid']})"
