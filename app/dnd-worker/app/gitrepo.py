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

  - Writes authenticate by EMBEDDING the bot token in the URL
    (https://oauth2:<token>@...). Not negotiable, verified live (pipeline 34):
    gitlab-runner 19 includes a ``url.<job-token-embedded>.insteadOf =
    https://<host>`` rewrite into the checkout's git config, so ANY clean
    https URL — and any credential helper behind it — is silently replaced
    with CI_JOB_TOKEN credentials, and the job token cannot push. A
    credential-prefixed URL does not match the insteadOf prefix and survives.
    The token therefore appears in argv/.git/config INSIDE the single-tenant
    throwaway job container only — never in job logs (subprocess, not script
    echo; the CI variable is masked besides). Host-side units (recording-
    ingest) keep the credential-helper pattern; this trade is jobs-only.
    Always ``-o ci.skip`` for session-branch pushes (commit-message tags
    would survive merges; the push option dies with the push — plan decision
    #8) — CI_JOB_TOKEN reads (fetch/lfs via origin) stay on the runner's
    rewrite, which is exactly what it is for.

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
    """Clean https URL for a project."""
    host = os.environ.get("CI_SERVER_HOST", "gitlab.manamesh.org")
    return f"https://{host}/{project_path}.git"


def authed_url(project_path: str) -> str:
    """The write URL: bot token embedded (see module docstring for why).

    Without the token in the environment the clean URL passes through —
    which is also what keeps the local-bare test fixtures working.
    """
    token = os.environ.get(TOKEN_ENV, "")
    base = remote_url(project_path)
    if token and base.startswith("https://"):
        return base.replace("https://", f"https://oauth2:{token}@", 1)
    return base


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


def commit(repo: Path, message: str, paths: list[str] | None = None,
           *, force: bool = False) -> bool:
    """Stage `paths` (or everything) and commit. False when nothing changed.

    `force` adds ``-f`` so paths a .gitignore would exclude are staged anyway —
    used for the recording-jobs/ queue files (ADR-0038), which are portal
    infrastructure that must commit regardless of a content repo's ignore-all
    whitelist. Without it, ``git add`` of an explicitly-named ignored path exits
    1, so a forgotten ``!recording-jobs/**`` would crash land+enqueue on a
    cryptic error instead of the file simply landing. ``-f`` is inert once the
    path is whitelisted (the live repos) or already tracked (the idempotent
    re-run), so it is safe to pass unconditionally for the queue."""
    add_args = ["add", "-A"]
    if force:
        add_args.append("-f")
    add_args += ["--", *(paths or ["."])]
    run_git(add_args, cwd=repo)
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


def is_tracked(repo: Path, path: str) -> bool:
    """True if `path` is tracked (in the index) of `repo`.

    The land+enqueue post-condition: after committing the job-file, assert it
    actually landed in git — so a content repo that somehow still drops it (a
    pathological .gitignore the force-add didn't cover) fails LOUD with an
    actionable message instead of leaving the portal with an empty queue."""
    return run_git(
        ["ls-files", "--error-unmatch", "--", path], cwd=repo, check=False
    ).returncode == 0


def push(repo: Path, project_path: str, branch: str, ci_skip: bool = True) -> None:
    """Push HEAD to the branch as the bot (token-in-URL beats the insteadOf)."""
    args = ["push"]
    if ci_skip:
        args += ["-o", "ci.skip"]
    args += [authed_url(project_path), f"HEAD:refs/heads/{branch}"]
    run_git(args, cwd=repo)
    logger.info(f"Pushed {branch} -> {project_path}{' (ci.skip)' if ci_skip else ''}")


def clone_shallow(project_path: str, dest: Path, branch: str = "main") -> Path:
    """Depth-1, smudge-skipped clone as the bot; returns the repo path.

    The embedded credential persists in the clone's origin URL — confined to
    the throwaway job container, and it is what lets the later push() inside
    this clone work from a directory the runner's rewrite never touched.
    """
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
    proc = subprocess.run(
        [
            "git", "clone", "-q", "--depth", "1", "-b", branch,
            authed_url(project_path), str(dest),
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
