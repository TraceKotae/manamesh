"""Local-git plumbing for the pipeline stages (the repo IS the checkpoint store).

Conventions this module owns:

  - Stage commits carry machine-readable subjects ``<stage>(<session>): ...``
    (transcribe/notes/wikilink). Stage-done detection reads recent subjects
    from HEAD — never a main..HEAD range, which a shallow CI clone cannot
    resolve reliably — and only looks ABOVE the session's ingest commit
    (subject ``session <session>: ...``). That ingest-commit slicing is what
    makes a deliberate re-ingest work: delete the remote branch, re-ingest the
    same id, and the fresh ingest commit at the tip hides the previous run's
    stage commits that are now part of main's history.

  - Checkpoint pushes go over a one-shot credential helper that reads
    CAMPAIGNS_BOT_TOKEN from the environment at helper-run time, so the token
    never appears in argv or in any .git/config. Always ``-o ci.skip`` for
    session-branch pushes (commit-message tags would survive merges; the push
    option dies with the push — plan decision #8) — the CI_JOB_TOKEN the
    runner cloned with cannot push, which is why the bot token exists.

  - GitLab checks out the pipeline's SHA, but earlier stages have pushed
    since: every stage starts with fetch_checkout_tip().
"""

import logging
import os
import subprocess
from pathlib import Path

from app import config

logger = logging.getLogger(__name__)

TOKEN_ENV = "CAMPAIGNS_BOT_TOKEN"

# The token expands inside the helper subshell git spawns — from the job
# environment, at run time. It is never an argument to git itself.
_CREDENTIAL_HELPER = (
    '!f() { echo username=oauth2; echo "password=${' + TOKEN_ENV + '}"; }; f'
)


class GitError(Exception):
    """A git invocation failed; message carries the command and stderr."""


def run_git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    """Run one git command, captured; raise GitError on failure when check."""
    proc = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True,
    )
    if check and proc.returncode != 0:
        raise GitError(
            f"git {' '.join(args[:4])}... exit {proc.returncode}: "
            f"{(proc.stderr or proc.stdout).strip()[:2000]}"
        )
    return proc


def remote_url(project_path: str) -> str:
    """Clean https URL for a project (credentials come from the helper)."""
    host = os.environ.get("CI_SERVER_HOST", "gitlab.manamesh.org")
    return f"https://{host}/{project_path}.git"


def fetch_checkout_tip(repo: Path, branch: str) -> None:
    """Move the working tree to the CURRENT remote tip of `branch`."""
    run_git(["fetch", "origin", branch], cwd=repo)
    run_git(["checkout", "-B", branch, "FETCH_HEAD"], cwd=repo)
    logger.info(f"On {branch} @ {head_sha(repo)[:8]}")


def head_sha(repo: Path) -> str:
    return run_git(["rev-parse", "HEAD"], cwd=repo).stdout.strip()


def lfs_pull(repo: Path, include: str, exclude: str = "") -> None:
    """Targeted LFS object fetch (reads via origin = the runner's job-token URL)."""
    args = ["lfs", "pull", "--include", include]
    if exclude:
        args += ["--exclude", exclude]
    run_git(args, cwd=repo)


def commit(repo: Path, message: str, paths: list[str] | None = None) -> bool:
    """Stage `paths` (or everything) and commit. False when nothing changed."""
    run_git(["add", "-A", "--", *(paths or ["."])], cwd=repo)
    if not run_git(["status", "--porcelain"], cwd=repo).stdout.strip():
        logger.info(f"Nothing to commit for: {message}")
        return False
    run_git(
        [
            "-c", f"user.name={config.GIT_USER_NAME}",
            "-c", f"user.email={config.GIT_USER_EMAIL}",
            "commit", "-q", "-m", message,
        ],
        cwd=repo,
    )
    logger.info(f"Committed: {message}")
    return True


def push(repo: Path, project_path: str, branch: str, ci_skip: bool = True) -> None:
    """Push HEAD to the branch via the bot-token credential helper."""
    args = ["-c", f"credential.helper={_CREDENTIAL_HELPER}", "push"]
    if ci_skip:
        args += ["-o", "ci.skip"]
    args += [remote_url(project_path), f"HEAD:refs/heads/{branch}"]
    run_git(args, cwd=repo)
    logger.info(f"Pushed {branch} -> {project_path}{' (ci.skip)' if ci_skip else ''}")


def clone_shallow(project_path: str, dest: Path, branch: str = "main") -> Path:
    """Depth-1, smudge-skipped clone via the bot token; returns the repo path."""
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
    proc = subprocess.run(
        [
            "git", "-c", f"credential.helper={_CREDENTIAL_HELPER}",
            "clone", "-q", "--depth", "1", "-b", branch,
            remote_url(project_path), str(dest),
        ],
        capture_output=True, text=True, env=env,
    )
    if proc.returncode != 0:
        raise GitError(f"clone {project_path} failed: {proc.stderr.strip()[:2000]}")
    return dest


def checkout_new_branch(repo: Path, branch: str) -> None:
    run_git(["checkout", "-q", "-b", branch], cwd=repo)


# ---------------------------------------------------------------------------
# Stage-commit markers
# ---------------------------------------------------------------------------

def _recent_commits(repo: Path, limit: int = 50) -> list[tuple[str, str]]:
    """[(sha, subject), ...] newest first, bounded (shallow-clone safe)."""
    out = run_git(
        ["log", "-n", str(limit), "--format=%H%x09%s"], cwd=repo
    ).stdout
    rows = []
    for line in out.splitlines():
        sha, _, subject = line.partition("\t")
        rows.append((sha, subject))
    return rows


def _session_window(rows: list[tuple[str, str]], session: str) -> list[tuple[str, str]]:
    """Commits ABOVE the session's ingest commit (newest-first input).

    Without an ingest marker in the window (hand-pushed branch) the whole
    window is searched.
    """
    for i, (_, subject) in enumerate(rows):
        if subject.startswith(f"session {session}:"):
            return rows[:i]
    return rows


def stage_done(repo: Path, stage: str, session: str) -> bool:
    """Has `stage` already committed on this branch since the ingest commit?"""
    prefix = f"{stage}({session}):"
    return any(
        subject.startswith(prefix)
        for _, subject in _session_window(_recent_commits(repo), session)
    )


def find_stage_commit(repo: Path, stage: str, session: str) -> str | None:
    """Newest commit sha of `stage` for this session's run, if any."""
    prefix = f"{stage}({session}):"
    for sha, subject in _session_window(_recent_commits(repo), session):
        if subject.startswith(prefix):
            return sha
    return None


def changed_files_of_commit(repo: Path, sha: str) -> list[str]:
    """Repo-relative paths touched by one commit."""
    out = run_git(
        ["diff-tree", "--no-commit-id", "--name-only", "-r", sha], cwd=repo
    ).stdout
    return [line for line in out.splitlines() if line.strip()]
