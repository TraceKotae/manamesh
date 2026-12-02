"""Local-git plumbing for the pipeline stages (the repo IS the checkpoint store).

Conventions this module owns:

  - Stage commits carry machine-readable subjects ``<stage>(<session>): ...``
    (transcribe). Per-track transcribe checkpoints let a cancelled job redo only
    the track that was in flight. (The old commit-subject stage-done detection
    retired with the LLM stages in ADR-0038 — only transcribe + land-enqueue run
    here now.)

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
import re
import subprocess
from pathlib import Path

from app import config

logger = logging.getLogger(__name__)

TOKEN_ENV = "CAMPAIGNS_BOT_TOKEN"

# The credential in a write URL (`https://oauth2:<token>@host/…`, module docstring). A push
# names that URL among its first arguments, which GitError's message quotes: without this,
# only the CI variable's masking kept the token out of a failed push's job log.
_URL_CREDENTIAL = re.compile(r"(?<=://)[^/@\s]+@")


class GitError(Exception):
    """A git invocation failed; message carries the command and stderr."""


class PushRaceLost(GitError):
    """git's own `! [rejected]`: the branch moved on the remote after this clone was made
    (`fetch first`, `non-fast-forward`), so the same change made again on a fresh copy of
    it answers it. GitLab's own no is `! [remote rejected]` — a hook, a protected branch —
    which no second try changes: that stays a plain GitError."""


def lost_race(said: str) -> bool:
    """True when git's words say the push lost the race for its branch. `[remote rejected]`
    does not contain `[rejected]`, so GitLab's refusal never reads as a race — the split
    obsidianai's worker makes for its own pushes to these repos (app/obsidianai/src/worker/
    vault/git_ops.py `_lost_race`, ADR-0030's 2026-10-03 amendment)."""
    return "[rejected]" in said


def _redacted(text: str) -> str:
    return _URL_CREDENTIAL.sub("***@", text)


def run_git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    """Run one git command, captured; raise GitError on failure when check."""
    proc = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True,
    )
    if check and proc.returncode != 0:
        raise GitError(
            f"git {_redacted(' '.join(args[:4]))}... exit {proc.returncode}: "
            f"{_redacted((proc.stderr or proc.stdout).strip()[:2000])}"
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


# The first line git-lfs writes into a pointer file (the spec's version stamp). Every
# file `lfs_pull` was asked for is read against it AFTER the pull, because git-lfs answers
# a repository whose filter config is missing with "Skipping object checkout, Git LFS is
# not installed for this repository" and EXIT 0 — the nix-image incident of 2026-09-03 →
# 09-06, four days of whisper transcribing 131-byte pointer text as 0.0 s of silence
# ([[dnd-worker-lfs-filter]]). A pointer handed on as audio is an error nowhere
# downstream; this is the one place every shape of the run passes through.
LFS_POINTER_HEADER = b"version https://git-lfs.github.com/spec/v1"


def is_lfs_pointer(path: Path) -> bool:
    """True when `path` holds LFS pointer text rather than the object's content.

    Absent is the caller's question (find_audio_tracks / the info.txt guard), so an
    unreadable path is not a pointer; pointer-or-content is the only question here.
    """
    try:
        with path.open("rb") as fh:
            return fh.read(len(LFS_POINTER_HEADER)) == LFS_POINTER_HEADER
    except OSError:
        return False


def lfs_pull(repo: Path, include: str, exclude: str = "") -> None:
    """Targeted LFS object fetch (reads via origin = the runner's job-token URL).

    Post-condition, enforced: no file the include/exclude pair names is still a
    pointer afterwards (LFS_POINTER_HEADER). The audit asks git-lfs's own `ls-files`
    with the SAME pair, so it sees exactly what the pull was asked for.
    """
    args = ["lfs", "pull", "--include", include]
    audit = ["lfs", "ls-files", "--name-only", "--include", include]
    if exclude:
        args += ["--exclude", exclude]
        audit += ["--exclude", exclude]
    proc = run_git(args, cwd=repo)
    if proc.stderr.strip():
        # git-lfs talks on stderr even when it exits 0 ("Skipping object checkout…"):
        # a run with many exits records which one it took.
        logger.warning(f"git lfs pull said: {proc.stderr.strip()[:500]}")
    requested = [
        line.strip() for line in run_git(audit, cwd=repo).stdout.splitlines() if line.strip()
    ]
    still = [name for name in requested if is_lfs_pointer(repo / name)]
    if still:
        raise GitError(
            f"git lfs pull left {len(still)} of {len(requested)} requested file(s) as "
            f"pointers ({', '.join(still[:3])}) — LFS fetched nothing; is `filter.lfs` "
            f"configured in this image (`git lfs env`)?"
        )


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
    """Push HEAD to the branch as the bot (token-in-URL beats the insteadOf).

    A push the branch's move turned away raises PushRaceLost; every other failure —
    GitLab refusing it, a push that never reached GitLab — raises GitError."""
    args = ["push"]
    if ci_skip:
        args += ["-o", "ci.skip"]
    args += [authed_url(project_path), f"HEAD:refs/heads/{branch}"]
    try:
        run_git(args, cwd=repo)
    except GitError as e:
        if lost_race(str(e)):
            raise PushRaceLost(str(e)) from None
        raise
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
