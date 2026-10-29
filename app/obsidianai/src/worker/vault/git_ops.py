"""Vault git plumbing — clone / pull / push the campaign repos the worker
operates on, with the GitLab write token injected from the environment at
runtime (never stored on disk).

Token injection (the estate's proven approach — app/dnd-worker/app/gitrepo.py):

  - The vault `git_url` (from the vault-profiles YAML) is a CLEAN https URL
    with NO embedded credential — e.g.
    https://gitlab.manamesh.org/campaigns/obsidianbuddy.git.
  - The write token lives ONLY in the env var OBSIDIANAI_GITLAB_TOKEN
    (a sops secret reaching the pod's environment) — never in the URL,
    never in the YAML, never persisted into a clone's .git/config.
  - Every network operation (clone/fetch/pull/push/ls-remote) is run
    against an explicitly-constructed `https://oauth2:<token>@host/…` URL
    built at call time, and origin is reset to the CLEAN url right after
    clone — so the token never lands in .git/config (where a stray
    `git remote -v` or a backup would expose it).

    The dnd-worker pipeline embeds the token in the URL because the
    gitlab-runner-19 `url.<job-token>.insteadOf` rewrite would otherwise
    silently swap any clean host URL for the unpushable CI_JOB_TOKEN. The
    worker is NOT a CI job (no runner rewrite), so here the only reason to
    inject-at-call-time is to keep the token off disk; same mechanism,
    simpler motive.

  - sanitize_git_error() scrubs any `https://user:secret@` that leaks into
    git stderr before it reaches a log line or a Matrix reply — the token
    is never logged.

A push that does not land has three answers:

  - It LOST A RACE (`! [rejected]` — someone pushed main first): the work is put
    on top of the forge's new main and pushed again, MAX_PUSH_REBASES times at
    most ([[obsidianai-push-rebase]], 2026-10-03). Until then every lost race
    parked the whole run on `ai/conflict-*`; with SilverBullet, Obsidian and the
    worker all writing a vault's main that stops being rare.
  - It cannot be put there — both sides changed the same lines — or GitLab itself
    REFUSED it (`! [remote rejected]`: a hook, a protected branch): the work is
    branched off as `ai/conflict-*` for a human to merge, and the reply says why.
  - It never REACHED GitLab: the commit stays on local main, the reply says so,
    and the next job (or the worker's next start) pushes it. Measured 2026-09-04,
    a message that arrived as gitlab went down for a press: before this split
    every failure took the conflict-branch path, whose own push then failed the
    same way, and the job died between `checkout -b` and `checkout main` — the
    clone sat on the conflict branch, the next job found the note already
    written, committed nothing, and reported success with nothing pushed.

The clone keeps `refs/remotes/origin/main` as the one record of what the forge
holds (pull() fetches into it; a successful push moves it by hand — a push to a
URL updates no tracking ref), so "unpushed work" is a local question:
`origin/main..HEAD`.

git never downloads an LFS file here (`_run_git`). The download git-lfs starts
inside a checkout, a merge or a reset asks GitLab on its own, and the token rides
only on the URL a git command is handed — so on these private repos it has no
credential, the move dies halfway (`smudge filter lfs failed`) and so does every
move after it. That was the 2026-09-06 meetings wedge, and it waited in every
vault for the first PDF someone other than the worker pushed (2026-10-03: in a
rig the pull died the same way, and on the box the worker had committed every
LFS file of the chat vaults itself, so nothing had ever asked). LFS content
comes through one door, `git lfs pull <authed url>` (`_lfs_pull`), in the vaults
that want it.
"""
import itertools
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

GIT_TIMEOUT = 60
# Clones (and LFS pulls) — especially the read-only book mirrors like
# descent-into-avernus — far exceed the per-op default. A one-time cost (the mount
# persists), so allow generously rather than time out into a half-cloned state.
CLONE_TIMEOUT = 900

TOKEN_ENV = "OBSIDIANAI_GITLAB_TOKEN"
# Read-only MOUNTS (e.g. the manamesh config mounted at _config/ / _infra/)
# authenticate with a separate, least-privilege read token named here. A mount
# selects its env via ReadOnlyMount.git_token_env; sanitize_git_error scrubs
# every known token.
INFRA_TOKEN_ENV = "OBSIDIANAI_INFRA_GITLAB_TOKEN"
_TOKEN_ENVS = (TOKEN_ENV, INFRA_TOKEN_ENV)


@dataclass
class PushResult:
    success: bool
    # The branch on the forge that holds work main could not take, for a human to merge.
    conflict_branch: str | None = None
    # Such a branch that never reached the forge: it is in this clone alone (`_branch_off`).
    kept_branch: str | None = None
    message: str = ""
    # True when THIS call made a commit (False: only earlier stranded commits, or
    # nothing at all, were pushed).
    committed: bool = False
    # Commits a FAILED push had left on local main that this call pushed along.
    pushed_pending: int = 0
    # Commits someone else pushed to main while this work was being made, which it was
    # put on top of before it landed (0: main had not moved).
    rebased: int = 0
    # Repo-relative {action, path} for everything this push carried (the commit
    # just made plus any stranded ones) — what the reply footers list.
    changes: list[dict] = field(default_factory=list)


# The clone's record of the forge's main. Every network op names the remote by
# URL (token injected at call time), which leaves git's tracking refs untouched —
# so pull() fetches into this ref explicitly and a successful push moves it.
REMOTE_MAIN = "refs/remotes/origin/main"
_MAIN_REFSPEC = "+refs/heads/main:" + REMOTE_MAIN
# Local commits are put on top of a moved origin/main only up to this many; more is
# not a failed push, it is a diverged history (a force-pushed re-seed), and that keeps
# the old answers — pull() resets to the forge, a push branches the work off.
MAX_STRANDED_REBASE = 20
# How many times in a row one push may lose the race for main and be put on top of it
# again; the push after the last of them, refused too, branches the work off
# (Daniel, 2026-10-03: "conflict branch").
MAX_PUSH_REBASES = 3
# The LFS smudge skip EVERY git command here runs under (module docstring; `_run_git` is
# where it is set, so no caller can forget it). pull(lfs=False) had carried it since
# ADR-0038 Stage 3 and the conflict-branch return to main since the 2026-09-06 wedge
# ([[obsidianai-recording-clone-heal]]) — one call site at a time, each after it wedged.
_NO_SMUDGE = {"GIT_LFS_SKIP_SMUDGE": "1"}


def _authed(url: str, token_env: str = TOKEN_ENV) -> str:
    """Return `url` with the named env GitLab token embedded as oauth2 userinfo.

    `token_env` names the environment variable holding the token (defaults to
    OBSIDIANAI_GITLAB_TOKEN). Read-only profiles pass a different name (e.g.
    OBSIDIANAI_INFRA_GITLAB_TOKEN) so they authenticate with a least-privilege
    read token. Without the token in the environment the clean URL passes
    through — which is also what keeps the local-bare test fixtures working.
    Only https URLs are rewritten.
    """
    token = os.environ.get(token_env, "")
    if token and url.startswith("https://"):
        return url.replace("https://", f"https://oauth2:{token}@", 1)
    return url


def _origin_url(path: str) -> str:
    """The clean origin URL recorded in this clone's .git/config."""
    return _run_git(path, "remote", "get-url", "origin").strip()


def ensure_vault(
    url: str,
    path: str,
    *,
    latest_branch: bool = False,
    token_env: str = TOKEN_ENV,
    sparse_exclude: tuple[str, ...] = (),
    skip_lfs: bool = False,
) -> None:
    """Clone the vault if it doesn't exist, otherwise pull.

    `url` is the CLEAN repo URL (no token). The clone runs against the
    token-injected URL (from `token_env`) but origin is then reset to the
    clean URL, so the token never persists in .git/config.

    If *latest_branch* is True, checks out whichever of main/develop is
    ahead instead of always tracking main.  Used for read-only mounts.

    If *sparse_exclude* is non-empty, a non-cone sparse-checkout keeps those
    paths out of the worktree (a read-only config mirror must never materialise
    secret files), re-asserted on every call and backed by a scrub. Read-only
    profiles call this both at startup AND per-job (the single clone-or-refresh
    entry point + the one auditable place for the secret-exclusion invariant),
    so the first job self-heals a clone the startup mesh race never made.

    If *skip_lfs* is True, LFS content is never fetched — the worktree keeps LFS
    files as pointer text. The agentic recording-notes content vaults use this:
    the agent reads/writes markdown and never the campaign's LFS map blobs
    (descent-into-avernus carries ~466 MB of them), so fetching them on every
    clone is pure waste. No clone here downloads LFS content while git checks
    files out (module docstring); a vault that wants it gets it from `_lfs_pull`.
    """
    no_lfs = skip_lfs or bool(sparse_exclude)
    if os.path.isdir(os.path.join(path, ".git")):
        # Existing clone. Re-assert sparse BEFORE pulling so a clone made before
        # this config (or with stale patterns) can't re-materialise excluded
        # paths on the pull.
        if sparse_exclude:
            _apply_sparse(path, sparse_exclude)
        if latest_branch:
            pull_latest_branch(path, token_env=token_env)
        else:
            pull(path, token_env=token_env, lfs=not no_lfs)
        if sparse_exclude:
            _scrub_excluded(path, sparse_exclude)
        return

    logger.info("Cloning vault to %s", path)
    clone_args = ["clone"]
    if sparse_exclude:
        # --no-checkout so sparse is configured BEFORE any worktree write — so
        # excluded (secret) paths never materialise, not even transiently.
        clone_args.append("--no-checkout")
    clone_args += [_authed(url, token_env), path]
    try:
        _run_git(None, *clone_args, timeout=CLONE_TIMEOUT)
    except GitError:
        # A timed-out / partial clone leaves origin at the AUTHED url (the
        # set-url reset below never ran). The next pull would _authed() it a
        # SECOND time -> a malformed double-injected URL that also slips past
        # single-pass error scrubbing (the 2026-06-13 leak). Remove the
        # partial so the retry is a clean re-clone.
        shutil.rmtree(path, ignore_errors=True)
        raise
    # Scrub the token: point origin at the clean URL. Network ops below
    # re-inject the token at call time against this stored clean URL.
    _run_git(path, "remote", "set-url", "origin", url)
    # Set git identity for this repo
    _run_git(path, "config", "user.name", "ObsidianAI")
    _run_git(path, "config", "user.email", "bot@obsidianai")
    if sparse_exclude:
        # Configure sparse, do the first checkout (excluded paths skipped), then
        # scrub as belt-and-braces against any sparse edge case.
        _apply_sparse(path, sparse_exclude)
        _run_git(path, "checkout", "main")
        _scrub_excluded(path, sparse_exclude)
        return
    # Writable vaults need LFS (e.g. obsidianbuddy attachments); ro-mounts and
    # skip_lfs vaults keep their pointers. `lfs install --local` gives the clone
    # the pre-push hook that uploads what the worker commits; the content of what
    # is already there comes from _lfs_pull, the clone having checked out pointers.
    if not latest_branch and not no_lfs:
        try:
            _run_git(path, "lfs", "install", "--local")
        except GitError:
            logger.warning("git lfs setup failed (LFS may not be installed)")
        _lfs_pull(path, token_env=token_env)
    # Fresh clone defaults to main; switch if develop is ahead
    if latest_branch:
        pull_latest_branch(path, token_env=token_env)


def sparse_patterns(sparse_exclude) -> list[str]:
    """Build non-cone sparse-checkout patterns: include everything at the top
    level, then negate each exclude. A bare name (no '/') is left UNANCHORED so
    it excludes that name at any depth (e.g. 'secrets.yaml' -> every
    app/*/secrets.yaml); anything with a '/' (incl. a trailing one) is anchored
    to the repo root (e.g. 'secrets/' -> '/secrets/'). Pure + unit-testable.
    The copy of a read-only mount an agent box is handed is cut by the same
    rules (handlers/ask_claude.py), so a box is shown what the clone keeps."""
    patterns = ["/*"]
    for raw in sparse_exclude:
        e = raw.strip()
        if not e:
            continue
        if "/" in e.rstrip("/"):
            patterns.append("!/" + e.lstrip("/"))   # nested path, root-anchored
        elif e.endswith("/"):
            patterns.append("!/" + e)               # root dir, e.g. 'secrets/'
        else:
            patterns.append("!" + e)                # bare name, any depth
    return patterns


def _apply_sparse(path: str, sparse_exclude) -> None:
    """(Re-)assert a non-cone sparse-checkout that excludes `sparse_exclude`.
    Idempotent — safe to call on every job. `set --no-cone` enables
    sparse-checkout and writes the patterns in one step (git >= 2.37)."""
    _run_git(path, "sparse-checkout", "set", "--no-cone", *sparse_patterns(sparse_exclude))


def set_sparse(path: str, patterns: list[str]) -> None:
    """Set a clone's non-cone sparse-checkout to exactly `patterns` — the case isolation's
    shape (vault/cases.py isolation_patterns). Files the patterns leave out go from the disk
    and stay in git.

    The index is refreshed first. git takes a left-out file off the disk only when it knows
    the file is unchanged, and it has never looked at one that was written behind its back:
    `git lfs pull` writes EVERY LFS file of the tree, a hidden case's included, and a PDF
    that reached the clone while its case was hidden then stayed on the agent's disk — git
    left it, said so on stderr and exited 0 (measured 2026-10-03, git 2.54, git-lfs 3.7.1).
    What it still leaves after the refresh is a file that really is modified
    ([[obsidianai-isolation-left-files]])."""
    _run_git(path, "update-index", "-q", "--refresh")
    _run_git(path, "sparse-checkout", "set", "--no-cone", *patterns)


def _remove(p: str) -> None:
    """Remove a file, symlink, or directory tree; ignore if absent."""
    try:
        if os.path.islink(p) or os.path.isfile(p):
            os.remove(p)
        elif os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
    except OSError:
        logger.warning("scrub: failed to remove %s", p)


def _scrub_excluded(path: str, sparse_exclude) -> None:
    """Defence-in-depth: ensure excluded paths are absent from the worktree,
    even if a sparse-checkout edge case materialised them. Never touches .git.

    For each exclude entry, removes the anchored path under the worktree root
    (root dir/file case) and any matching basename at any depth (the unanchored
    'secrets.yaml' case)."""
    names: set[str] = set()
    for raw in sparse_exclude:
        e = raw.strip().strip("/")
        if not e or any(part == ".." for part in e.split("/")):
            continue
        _remove(os.path.join(path, e))
        names.add(os.path.basename(e))
    if not names:
        return
    for root, dirs, files in os.walk(path):
        if ".git" in root.split(os.sep):
            dirs[:] = []
            continue
        for name in list(dirs) + list(files):
            if name in names:
                _remove(os.path.join(root, name))


def _lfs_pull(path: str, token_env: str = TOKEN_ENV) -> None:
    """Fetch the vault's LFS files and put them where their pointers are — the one LFS
    request that carries the token (module docstring). A failure is the caller's: every
    git move leaves pointer text, so a vault whose fetch failed holds a pointer where a
    run expects a PDF, and until 2026-10-03 that was a warning nobody read."""
    try:
        _run_git(path, "lfs", "pull", _authed(_origin_url(path), token_env), timeout=CLONE_TIMEOUT)
    except GitError as e:
        raise GitError(
            f"the files kept in Git LFS could not be fetched ({short_reason(e)})"
        ) from None


def _fetch_main(path: str, authed: str) -> None:
    """Fetch the forge's main into REMOTE_MAIN (see the module docstring)."""
    _run_git(path, "fetch", authed, _MAIN_REFSPEC)


def _has_remote_main(path: str) -> bool:
    try:
        _run_git(path, "rev-parse", "--verify", "-q", REMOTE_MAIN + "^{commit}")
        return True
    except GitError:
        return False


def unpushed_commits(path: str) -> int:
    """Commits on HEAD that origin/main lacks — the work a failed push stranded.
    0 when the clone has no tracking ref yet (only a hand-made clone lacks one)."""
    if not _has_remote_main(path):
        return 0
    out = _run_git(path, "rev-list", "--count", f"{REMOTE_MAIN}..HEAD").strip()
    return int(out or 0)


def has_unpushed_commits(path: str) -> bool:
    return unpushed_commits(path) > 0


def _leave_stranded_branch(path: str) -> None:
    """Self-heal a clone a dead job left off main. `_create_conflict_branch` used to
    die between `checkout -b ai/conflict-*` and `checkout main` when the branch push
    failed too (2026-09-04), and every later job then committed on that branch. Put
    HEAD back on main; drop the branch if main already holds everything on it."""
    branch = _run_git(path, "branch", "--show-current").strip()
    if branch in ("", "main"):
        return
    logger.warning("Clone %s was left on branch %s; returning to main", path, branch)
    _run_git(path, "checkout", "main")
    try:
        _run_git(path, "merge-base", "--is-ancestor", branch, "main")
    except GitError:
        return  # the branch holds commits main lacks — leave it for a human
    _run_git(path, "branch", "-D", branch)


class _Conflict(Exception):
    """The local commits cannot be put on top of the forge's main: both sides changed
    `paths`, or (no paths) the history is not one this code replays."""

    def __init__(self, paths: list[str]):
        super().__init__(", ".join(paths))
        self.paths = paths


def _rebase_onto_forge(path: str) -> None:
    """Put what local main holds beyond the forge's main (REMOTE_MAIN..HEAD) on top of
    REMOTE_MAIN. Raises _Conflict when it does not apply — with nothing changed.

    The rebase is computed in git's object store (`merge-tree`, `commit-tree`) and the
    clone moves once, at the end, by `reset --keep`. `git rebase` does the same work in
    the clone's files, which is why it is not used: stopped — by a conflict, or by the
    worker's restart — it leaves the clone mid-rebase, one more half-done move of the
    kind both 2026-09 wedges were; and it writes every file of the replayed commits
    again, so under the smudge skip a PDF the run itself had just committed came back as
    pointer text (measured 2026-10-03, git 2.54). Here a conflict leaves the clone as it
    was, only the files someone else changed are rewritten, and a case the isolation
    keeps off the disk stays off it (measured the same day).
    The caller sees to a clean tree: `reset --keep` refuses over local changes."""
    commits = _run_git(path, "rev-list", "--reverse", f"{REMOTE_MAIN}..HEAD").split()
    if len(commits) > MAX_STRANDED_REBASE:
        raise _Conflict([])
    tip = _run_git(path, "rev-parse", REMOTE_MAIN).strip()
    for commit in commits:
        parents = _run_git(path, "rev-list", "--parents", "-n", "1", commit).split()[1:]
        if len(parents) != 1:
            raise _Conflict([])   # a merge or a root commit is not something a run makes
        try:
            # -z: each conflicting path as it is on disk (git quotes a non-ASCII name).
            merged = _run_git(path, "merge-tree", "--write-tree", "--name-only", "-z",
                              f"--merge-base={parents[0]}", tip, commit)
        except GitError as e:
            if e.returncode != 1:   # 1 is merge-tree's "conflicts"; anything else is a fault
                raise
            # stdout: the tree, the conflicting paths, an empty field, then git's messages
            fields = e.stdout.split("\0")
            raise _Conflict(list(itertools.takewhile(bool, fields[1:]))) from None
        tree = merged.split("\0", 1)[0].strip()
        if tree == _run_git(path, "rev-parse", f"{tip}^{{tree}}").strip():
            continue              # the forge's main already holds this change
        name, email, date, body = _run_git(
            path, "log", "-1", "--format=%an%x00%ae%x00%aI%x00%B", commit).split("\0", 3)
        tip = _run_git(
            path, "commit-tree", tree, "-p", tip, "-m", body.rstrip("\n"),
            env_extra={"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": date},
        ).strip()
    _run_git(path, "reset", "--keep", tip)


def pull(path: str, token_env: str = TOKEN_ENV, *, lfs: bool = True) -> None:
    """Bring local main up to the forge's main (token injected at call time).

    Fetches into REMOTE_MAIN and fast-forwards onto it. No move downloads LFS
    content (module docstring): what the forge's new commits bring arrives as
    pointer text, and when ``lfs`` is True the vault's LFS files are then fetched
    with the token (`_lfs_pull`), whose failure is this pull's. ``lfs`` False
    leaves the pointers — the recording vaults, whose agent reads markdown only
    (the UNSPLIT meeting-minutes vault still carries recordings/ audio).

    Three things a fast-forward cannot do, three answers:
      - HEAD off main (a job died mid conflict-branch): back onto main first.
      - Local commits a failed push stranded AND the forge moved on: put them on
        top of origin/main so the push at the end of the job fast-forwards; when
        they do not apply nothing is changed, and the push branches the work off
        as ai/conflict-* the usual way. Bounded (MAX_STRANDED_REBASE).
      - A worktree the checkout would clobber (a recording clone left dirty by
        an earlier failed pull, with the landed transcript / job-file as
        untracked files), or a diverged history with nothing of ours on it:
        reset HARD to origin/main rather than fail — the job that follows needs
        a clean fresh-main tree for the diff-scope guard to be true.
    """
    authed = _authed(_origin_url(path), token_env)
    _leave_stranded_branch(path)
    _fetch_main(path, authed)
    try:
        _run_git(path, "merge", "--ff-only", REMOTE_MAIN)
    except GitError as e:
        msg = str(e)
        stranded = unpushed_commits(path)
        dirty = changed_paths(path)
        # Stranded commits go on top of the moved main ONLY on a clean tree. A dirty one
        # is a died job's debris: on 2026-09-06 git refused to rebase over it and every
        # pull of the meetings clone raised from here for good
        # ([[obsidianai-recording-clone-heal]]) — it takes the reset below instead.
        if "Not possible to fast-forward" in msg and 0 < stranded <= MAX_STRANDED_REBASE and not dirty:
            logger.warning(
                "Pull: %s holds %d unpushed commit(s) and origin/main moved; rebasing",
                path, stranded,
            )
            try:
                _rebase_onto_forge(path)
            except (_Conflict, GitError) as why:
                # Left to the push, which tries once more and then branches the work off —
                # a pull that raised from here would stop a recording job before any push,
                # for good (the 2026-09-06 shape).
                logger.warning(
                    "Pull: the stranded commits in %s were not put on the new main (%s); "
                    "the push will branch them off as ai/conflict-*",
                    path, short_reason(why) or "they do not apply",
                )
        else:
            recoverable = (
                "not something we can merge" in msg
                or "Not possible to fast-forward" in msg
                or "divergent" in msg
                or "would be overwritten" in msg     # untracked/local files block the ff
                or "Your local changes" in msg
            )
            if not recoverable:
                raise
            if stranded and dirty:
                # A died job's debris on top of commits a push left behind: park the commits
                # on a local branch (never deleted — _leave_stranded_branch's rule) and say
                # so. The tree is scratch; the job-file queue on main is the intent.
                park = f"ai/stranded-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
                _run_git(path, "branch", park, "HEAD")
                logger.warning("Pull: %s holds %d unpushed commit(s) on a dirty tree; parked on %s",
                               path, stranded, park)
            logger.warning(
                "Pull --ff-only failed; resetting %s to origin/main (dropping %d local commit(s), "
                "%d dirty path(s))", path, stranded, len(dirty),
            )
            reset_clean(path)
    if lfs:
        _lfs_pull(path, token_env=token_env)


def pull_latest_branch(path: str, token_env: str = TOKEN_ENV) -> None:
    """Fetch and check out whichever of main/develop has the most recent commit.

    For read-only mounts where we want the freshest content regardless
    of branch.  Falls back to main if develop doesn't exist or on any
    error during branch comparison.
    """
    authed = _authed(_origin_url(path), token_env)
    _run_git(path, "fetch", authed, "+refs/heads/*:refs/remotes/origin/*")

    # Check if develop exists on the remote
    try:
        _run_git(path, "rev-parse", "--verify", "origin/develop")
    except GitError:
        logger.info("Read-only mount %s: no develop branch, using main", path)
        _run_git(path, "reset", "--hard", "origin/main")
        return

    # Compare tip commit timestamps — pick the branch with the newest content.
    # Tie-break: prefer develop (Obsidian Sync pushes there first).
    try:
        main_ts = int(_run_git(
            path, "log", "-1", "--format=%ct", "origin/main",
        ).strip())
        dev_ts = int(_run_git(
            path, "log", "-1", "--format=%ct", "origin/develop",
        ).strip())
        target = "origin/develop" if dev_ts >= main_ts else "origin/main"
    except (GitError, ValueError) as exc:
        logger.warning(
            "Read-only mount %s: failed to compare branches (%s), "
            "falling back to main", path, exc,
        )
        target = "origin/main"

    logger.info(
        "Read-only mount %s: checking out %s", path, target,
    )
    _run_git(path, "reset", "--hard", target)


def commit_and_push(
    path: str, message: str, token_env: str = TOKEN_ENV,
    force_paths: tuple[str, ...] = (),
) -> PushResult:
    """Stage all changes, commit, and push — along with any commit an earlier
    failed push left stranded on local main. A push that loses the race for main
    is put on top of the new main and pushed again; one that cannot be, or that
    GitLab itself refuses, branches the work off (ai/conflict-*); one that cannot
    REACH GitLab keeps it here for the next call (module docstring).

    `token_env` names the env var holding the push token (defaults to the
    global OBSIDIANAI_GITLAB_TOKEN). Recording-notes jobs write the campaign
    content repos and pass OBSIDIANAI_CAMPAIGNS_TOKEN.

    `force_paths` are repo-relative dirs/files force-staged (`git add -f`)
    BEFORE the regular `git add .`, so they commit even if the repo's .gitignore
    would skip them. The recording handler passes ("recording-jobs",): that
    queue is portal infrastructure (the pending->done archive) that must always
    commit regardless of whether the content repo whitelisted recording-jobs/ in
    its ignore-all .gitignore — `git add .` silently skips an ignored NEW file
    (the done/ archive copy), which would otherwise drop the archive. Only pure
    infra dirs belong here: vault/ is NOT force-staged (it has deliberately-
    ignored sub-paths like .obsidian/workspace.json that must stay ignored).

    A run in the agent's box is not committed here: its work lands on the main it was shown
    (land_run).
    """
    # Force-stage infra/queue paths first so the porcelain gate below sees them
    # and the ignore-all whitelist can't silently skip an ignored new file.
    for fp in force_paths:
        if os.path.exists(os.path.join(path, fp)):
            _run_git(path, "add", "-f", "--", fp)

    committed = False
    # Check if there are any changes (now including any force-staged paths)
    status = _run_git(path, "status", "--porcelain")
    if status.strip():
        # --sparse: in a clone whose cases are isolated, a file the run wrote where the
        # sparse-checkout leaves nothing makes a plain `add .` exit 1 (measured, git 2.54)
        # and would cost the commit; it stages the file instead. No-op in a full clone.
        _run_git(path, "add", "--sparse", ".")
        _run_git(path, "commit", "-m", message)
        committed = True

    stranded = unpushed_commits(path) - (1 if committed else 0)
    if not committed and stranded <= 0:
        return PushResult(success=True, message="No changes to commit")
    authed = _authed(_origin_url(path), token_env)
    return _push_main(path, authed, committed=committed, stranded=max(stranded, 0))


def push_pending(path: str, token_env: str = TOKEN_ENV) -> PushResult | None:
    """Push commits a failed push left on local main (origin/main..HEAD); None when
    there are none. The worker calls this for every vault at start, so stranded
    work reaches the forge without waiting for the next message."""
    stranded = unpushed_commits(path)
    if stranded == 0:
        return None
    logger.warning("%s holds %d unpushed commit(s); pushing", path, stranded)
    authed = _authed(_origin_url(path), token_env)
    return _push_main(path, authed, committed=False, stranded=stranded)


def head(path: str) -> str:
    """The commit local main is at — a boxed run's base, read as its copy is cut (land_run)."""
    return _run_git(path, "rev-parse", "HEAD").strip()


def land_run(
    path: str, base: str, writes: dict[str, tuple[bytes, bool]], deletes: list[str],
    message: str, token_env: str = TOKEN_ENV, force_paths: tuple[str, ...] = (),
    whole: bool = False,
) -> tuple[PushResult, list[tuple[str, str]]]:
    """A boxed run's work onto main (ADR-0095 §6, §7).

    Runs of one vault happen side by side, each on a copy of the main it was shown — its `base` —
    so what one hands back cannot be written over the clone as it stands once another has landed:
    that would put back whatever the other changed. The work becomes a commit on `base`, made in
    git's object store with a scratch index — each file hashed through the vault's own filters, as
    `git add` would, git-lfs's among them — and git's three-way merge puts it onto local main the
    way a push that lost its race is put onto the forge's (`_rebase_onto_forge`): computed in the
    object store, the clone moved once, by `reset --keep`, so a case the isolation keeps off the
    disk stays off it, and a file the move brings is written as every move here writes it (an LFS
    file as its pointer, until the next pull fetches it). The push is `_push_main`'s, as every
    run's. When both changed the same lines, or the clone holds files that were never committed
    where the move would write, the run's commit goes to an `ai/conflict-*` branch of its own and
    local main stays as it was.

    A path is taken as handback's commit always took it: a regular file, through folders that are
    folders in the run's base and on the clone's disk — never through a link there, a read-only
    mount's among them — and never over anything but a regular file; a deletion of a regular file
    alone; a new file .gitignore keeps out left out unsaid, as commit_and_push leaves it — unless it
    lies under `force_paths`, which go in as commit_and_push force-stages them: a headless job's
    queue archive and the briefing's section, under a content repository's ignore-all .gitignore.
    The caller holds the vault's lock (handlers/ask_claude.py). Returns the push's result and what
    was left out on the way, (path, why), for the reply. With `whole`, a run that cannot land every
    path lands none: nothing is committed, and the result fails naming them — a headless job has no
    reply to name them in (handlers/recording.py)."""
    refused: list[tuple[str, str]] = []
    entries = _tree_modes(path, base)
    root = os.path.realpath(path)
    with tempfile.TemporaryDirectory(prefix="obsidianai-land-") as scratch:
        index = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
        _run_git(path, "read-tree", base, env_extra=index)
        for rel in deletes:                      # first: a folder the run made a file of is gone
            if entries.get(rel) in _REGULAR:
                _run_git(path, "update-index", "--force-remove", "--", rel, env_extra=index)
        blob = os.path.join(scratch, "blob")
        for rel, (data, executable) in sorted(writes.items()):
            why = _why_not_here(root, rel, entries)
            if why is not None:
                refused.append((rel, why))
                continue
            forced = any(rel == p or rel.startswith(p + "/") for p in force_paths)
            if rel not in entries and not forced and _ignored(path, rel):
                logger.info("Left out of the run's commit, as .gitignore keeps it out: %s", rel)
                continue
            with open(blob, "wb") as fh:
                fh.write(data)
            sha = _run_git(path, "hash-object", "-w", f"--path={rel}", blob).strip()
            try:
                _run_git(path, "update-index", "--add", "--cacheinfo",
                         f"{'100755' if executable else '100644'},{sha},{rel}", env_extra=index)
            except GitError as e:
                refused.append((rel, f"git would not take it there ({short_reason(e)})"))
        tree = _run_git(path, "write-tree", env_extra=index).strip()
    if whole and refused:
        logger.warning("A run's work does not land whole in %s, so none of it lands: %s", path, refused)
        return PushResult(success=False, message="nothing of the run landed, as " + "; ".join(
            f"{rel} {why}" for rel, why in refused[:5])), refused

    authed = _authed(_origin_url(path), token_env)
    committed, on_top_of = False, 0
    if tree != _run_git(path, "rev-parse", f"{base}^{{tree}}").strip():
        run = _run_git(path, "commit-tree", tree, "-p", base, "-m", message).strip()
        local = head(path)
        new = run
        if local != base:
            try:
                merged = _run_git(path, "merge-tree", "--write-tree", "--name-only", "-z",
                                  f"--merge-base={base}", local, run)
            except GitError as e:
                if e.returncode != 1:   # 1 is merge-tree's "conflicts"; anything else is a fault
                    raise
                fields = e.stdout.split("\0")
                paths = list(itertools.takewhile(bool, fields[1:]))
                logger.warning("A run's work does not go onto main in %s (%s); branching it off",
                               path, ", ".join(paths))
                return _branch_off(path, authed, run, base, why=(
                    f"I couldn't put my changes on main: {_named(paths)} changed there while I "
                    "worked." if paths else
                    "I couldn't put my changes on main: it changed while I worked, in a way I "
                    "could not follow.")), refused
            merged_tree = merged.split("\0", 1)[0].strip()
            on_top_of = int(_run_git(path, "rev-list", "--count", f"{base}..{local}").strip() or 0)
            new = None
            if merged_tree != _run_git(path, "rev-parse", f"{local}^{{tree}}").strip():
                new = _run_git(path, "commit-tree", merged_tree, "-p", local, "-m", message).strip()
        if new is not None:
            try:
                _run_git(path, "reset", "--keep", new)
            except GitError as e:
                logger.warning("A run's work could not be moved onto main in %s: %s", path, e)
                return _branch_off(path, authed, run, base, why=(
                    "I couldn't put my changes on main: this clone holds files that were never "
                    "committed where they go.")), refused
            committed = True

    stranded = unpushed_commits(path) - (1 if committed else 0)
    if not committed and stranded <= 0:
        return PushResult(success=True, message="No changes to commit"), refused
    return _push_main(path, authed, committed=committed, stranded=max(stranded, 0),
                      on_top_of=on_top_of), refused


_REGULAR = ("100644", "100755")


def _tree_modes(path: str, rev: str) -> dict[str, str]:
    """Every entry of `rev`'s tree that is not a folder — a file, a link, a nested repository —
    by its path, with its mode."""
    out = _run_git(path, "ls-tree", "-r", "-z", "--full-tree", rev)
    modes = {}
    for line in filter(None, out.split("\0")):
        meta, _, rel = line.partition("\t")
        modes[rel] = meta.split(" ", 1)[0]
    return modes


def _why_not_here(root: str, rel: str, entries: dict[str, str]) -> str | None:
    """Why a run's file cannot go to `rel`: a folder on its way that is not a folder — in the run's
    base, or on the clone's disk, where a read-only mount's link stands — or a thing there that is
    not a regular file. None when it can go."""
    parts = rel.split("/")
    here = root
    for i, part in enumerate(parts[:-1], 1):
        prefix = "/".join(parts[:i])
        here = os.path.join(here, part)
        if prefix in entries:
            return f"{prefix} in the clone is not a folder"
        try:
            if not stat.S_ISDIR(os.lstat(here).st_mode):
                return f"{prefix} in the clone is not a folder"
        except FileNotFoundError:
            pass
    if rel in entries and entries[rel] not in _REGULAR:
        return "in the clone it is not a regular file"
    try:
        if not stat.S_ISREG(os.lstat(os.path.join(here, parts[-1])).st_mode):
            return "in the clone it is not a regular file"
    except FileNotFoundError:
        pass
    return None


def _ignored(path: str, rel: str) -> bool:
    """Whether .gitignore keeps out `rel`, a path the run's base does not hold — read off git's exit
    alone, so no name has to be read back out of git's quoting. Asked only of a path whose folders
    are folders (`_why_not_here`): git refuses one beyond a link outright."""
    try:
        _run_git(path, "check-ignore", "-q", "--", rel)
    except GitError as e:
        if e.returncode == 1:          # check-ignore's "not ignored"
            return False
        raise
    return True


def _branch_off(path: str, authed: str, commit: str, base: str, why: str) -> PushResult:
    """A run's commit that cannot go onto main, on an `ai/conflict-*` branch of its own on the forge
    for a human to merge, main left as it was — `_create_conflict_branch`'s answer, for a commit
    main never held. The branch is made here first, so the work is kept when the push fails too;
    once the forge holds it, the clone's own copy goes, so a branch here is one that never got there
    (open_conflict_branches)."""
    changes = _changes_since(path, base, commit)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    branch = f"ai/conflict-{stamp}-{commit[:7]}"
    _run_git(path, "branch", branch, commit)
    try:
        _run_git(path, "push", authed, f"{commit}:refs/heads/{branch}")
    except GitError as e:
        logger.warning("Conflict-branch push failed too; the run's commit is kept on %s here: %s",
                       branch, e)
        said = (f"GitLab refused to take this ({_gitlab_words(str(e))})" if _is_rejected(str(e))
                else f"I couldn't reach GitLab to save this ({short_reason(e)})")
        return PushResult(
            success=False, kept_branch=branch, changes=changes,
            message=(f"{why} {said}. My changes are kept on branch `{branch}` in the worker's "
                     "clone, and need a hand to reach GitLab."),
        )
    _drop_local_copy(path, branch)
    return PushResult(
        success=False, conflict_branch=branch, changes=changes,
        message=(f"{why} I've saved my changes to branch `{branch}`. "
                 "You can merge it manually when ready."),
    )


def _drop_local_copy(path: str, branch: str) -> None:
    """The clone's copy of a conflict branch the forge now holds: a copy left here would read as one
    that never got there (open_conflict_branches). The work is on the forge, so a failure here
    costs the landing nothing — it is named, for the copy to be deleted by hand."""
    try:
        _run_git(path, "branch", "-D", branch)
    except GitError as e:
        logger.warning("The clone keeps a copy of %s, which GitLab holds; the briefing will list it as "
                       "never having got there until it is deleted here: %s", branch, e)


def _is_rejected(msg: str) -> bool:
    """GitLab answered and said no: `! [rejected]` (non-fast-forward — someone
    pushed first) or `! [remote rejected]` (a pre-receive hook). Anything else —
    connection refused, DNS, TLS, a pre-push hook such as an LFS upload — never
    reached the forge's verdict and is not a race."""
    return "[rejected]" in msg or "[remote rejected]" in msg


def _lost_race(msg: str) -> bool:
    """`! [rejected]` alone: main moved under the push (`fetch first`,
    `non-fast-forward`), which putting the work on top of the new main answers.
    `! [remote rejected]` is GitLab's own no — a hook, a protected branch — and a
    retry would run to its bound every time."""
    return "[rejected]" in msg


def _gitlab_words(msg: str) -> str:
    """What GitLab said when it refused a push: its `remote:` lines, else git's own
    verdict line."""
    lines = [ln.strip() for ln in msg.splitlines()]
    # anywhere in a line: the first one follows GitError's own "git push … failed (rc=1): "
    said = [m.group(1).strip() for ln in lines if (m := re.search(r"(?:^|\s)remote:(.*)$", ln))]
    said = [s for s in said if s] or [ln for ln in lines if "rejected]" in ln]
    return " ".join(said)[:200] if said else short_reason(msg)


def short_reason(exc: Exception | str) -> str:
    """The last line of a git failure, for a reply — scrubbed again here, because what it
    is handed is about to be posted in a room."""
    lines = [ln.strip() for ln in str(exc).splitlines() if ln.strip()]
    tail = lines[-1] if lines else str(exc)
    tail = re.sub(r"^git .*? failed \(rc=\d+\): ", "", tail)
    return sanitize_git_error(tail)[:200]


def _named(paths: list[str]) -> str:
    """Up to three paths for a reply, and how many more."""
    shown = ", ".join(f"`{p}`" for p in paths[:3])
    return shown + (f" and {len(paths) - 3} more" if len(paths) > 3 else "")


def _push_main(path: str, authed: str, *, committed: bool, stranded: int,
               on_top_of: int = 0) -> PushResult:
    def kept_here(e: GitError, changes: list[dict]) -> PushResult:
        logger.warning("Push to main failed without a verdict from GitLab: %s", e)
        return PushResult(
            success=False, committed=committed, changes=changes,
            message=(
                f"I couldn't reach GitLab to save this ({short_reason(e)}). "
                "Your changes are committed here and will be pushed with the "
                "next request."
            ),
        )

    # someone else's commits this push was put on top of — `on_top_of` the ones a boxed run's
    # landing put it on top of in the clone, before it was pushed (land_run)
    lost = 0        # races lost in a row
    while True:
        changes = _changes_since(path, REMOTE_MAIN if _has_remote_main(path) else "HEAD~1")
        try:
            _run_git(path, "push", authed, "HEAD:refs/heads/main")
            break
        except GitError as e:
            msg = str(e)
            if not _is_rejected(msg):
                return kept_here(e, changes)
            if not _lost_race(msg):
                logger.warning("Push to main refused by GitLab itself: %s", _gitlab_words(msg))
                return _create_conflict_branch(
                    path, authed, changes=changes,
                    why=f"GitLab refused my push to main ({_gitlab_words(msg)}).")
        lost += 1
        if lost > MAX_PUSH_REBASES:
            logger.warning("Push to main lost the race %d times in a row; creating conflict branch", lost)
            return _create_conflict_branch(
                path, authed, changes=changes,
                why=f"I couldn't push to main: it changed {lost} times in a row while I tried.")
        if changed_paths(path):
            # Only a clean tree is moved (`reset --keep`); a clone with a died job's debris
            # keeps the old answer, whose return to main sweeps it.
            logger.warning("Push to main lost a race and %s is not clean; creating conflict branch", path)
            return _create_conflict_branch(
                path, authed, changes=changes,
                why="I couldn't push to main: it changed while I worked, and this clone "
                    "holds files that were never committed.")
        before = _run_git(path, "rev-parse", REMOTE_MAIN).strip() if _has_remote_main(path) else None
        try:
            _fetch_main(path, authed)
        except GitError as e:   # GitLab went away between its refusal and the fetch
            return kept_here(e, changes)
        try:
            _rebase_onto_forge(path)
        except _Conflict as conflict:
            logger.warning("Push to main lost a race and the work does not apply to the new main "
                           "(%s); creating conflict branch",
                           ", ".join(conflict.paths) or "not a history to replay")
            why = (f"I couldn't push to main: {_named(conflict.paths)} changed there while I worked."
                   if conflict.paths else
                   "I couldn't push to main: it changed while I worked, in a way I could not follow.")
            return _create_conflict_branch(path, authed, changes=changes, why=why)
        except GitError as e:
            # The rebase itself failed. The old answer still holds the work, and names why.
            logger.warning("Push to main lost a race and the rebase failed: %s; creating conflict branch", e)
            return _create_conflict_branch(
                path, authed, changes=changes,
                why="I couldn't push to main: it changed while I worked, and putting my "
                    f"changes on top of it failed ({short_reason(e)}).")
        if before is not None:
            on_top_of += int(_run_git(path, "rev-list", "--count", f"{before}..{REMOTE_MAIN}").strip() or 0)
        logger.warning("Push to main lost a race (attempt %d); the work is on top of the new main, "
                       "pushing again", lost)
        if unpushed_commits(path) == 0:
            # Someone else pushed the very same change: nothing of ours is left to send.
            return PushResult(success=True, committed=committed, rebased=on_top_of,
                              message="Nothing left to push: main already holds these changes")
    _run_git(path, "update-ref", REMOTE_MAIN, "HEAD")
    message = "Pushed to main"
    if on_top_of:
        message += f", on top of {on_top_of} change(s) made elsewhere while I worked"
    if stranded:
        message += (f", including {stranded} earlier change(s) an "
                    "unreachable GitLab had left behind")
    return PushResult(
        success=True, committed=committed, pushed_pending=stranded, rebased=on_top_of,
        changes=changes, message=message,
    )


def _changes_since(path: str, base: str, tip: str = "HEAD") -> list[dict]:
    """{action, path} for every file that differs between `base` and `tip`, each path as it
    is on disk. `-z`, because git's plain listing QUOTES a name with a non-ASCII byte
    (`"vault/\\303\\234ber.md"`): read as a path, that lies outside the vault, and the reply's
    footer said so and gave the note no link (measured 2026-10-03). `--no-renames`, so a
    renamed note is its two halves — the old path deleted, the new one created — and not
    one line holding both paths."""
    try:
        output = _run_git(path, "diff", "--name-status", "-z", "--no-renames", base, tip)
    except GitError:
        return []
    fields = output.split("\0")
    changes = []
    for status_code, filepath in zip(fields[::2], fields[1::2]):
        action = {"A": "create", "M": "modify", "D": "delete"}.get(
            status_code, "modify"
        )
        changes.append({"action": action, "path": filepath})
    return changes


def get_changed_files(path: str) -> list[dict]:
    """Get list of files changed in the last commit."""
    return _changes_since(path, "HEAD~1")


def has_uncommitted_changes(path: str) -> bool:
    """Check if there are uncommitted changes in the vault."""
    status = _run_git(path, "status", "--porcelain")
    return bool(status.strip())


def reset_clean(path: str) -> None:
    """Make the worktree origin/main exactly: tracked files reset hard, untracked files
    and directories removed (`clean -fd`; ignored paths — the read-only mount symlinks
    under .git/info/exclude — stay). Between jobs a vault's tree is scratch: anything
    uncommitted is a died job's debris, and left in place it blocks the next fast-forward
    and fails the next recording job's diff-scope guard as if the agent had written it
    (measured 2026-09-06). LFS files it rewrites are left as pointers, like every move."""
    _run_git(path, "reset", "--hard", REMOTE_MAIN)
    _run_git(path, "clean", "-fd")


def file_landed_at(path: str, relpath: str) -> int | None:
    """Epoch of the commit that last touched `relpath` in the clone at `path` — a
    job-file's CURRENT landing. None when the clone cannot say (not a repository, a
    path outside history): the caller then counts all-time, as before."""
    try:
        out = _run_git(path, "log", "-1", "--format=%ct", "--", relpath).strip()
    except GitError:
        return None
    return int(out) if out.isdigit() else None


def changed_paths(path: str) -> list[str]:
    """Repo-relative paths with uncommitted changes (modified, added, deleted,
    untracked, renamed). Used by the recording diff-scope guard to assert the
    agent only wrote inside the allowed roots before committing. A rename
    `old -> new` contributes the NEW path. .git/info/exclude'd entries (the
    read-only mount symlinks) never appear here — `git status` honours it.
    `-z`: each path as it is on disk — the plain listing quotes a name with a
    non-ASCII byte and spells its bytes as octal escapes."""
    fields = _run_git(path, "status", "--porcelain", "-z").split("\0")
    paths: list[str] = []
    i = 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if len(entry) < 4:
            continue
        if "R" in entry[:2] or "C" in entry[:2]:
            i += 1  # rename/copy: this field is the destination, the next one its source
        paths.append(entry[3:])  # strip the two XY status columns + the separating space
    return paths


def put_back(path: str, relpath: str) -> None:
    """Make one file what the clone's last commit holds — in the index and on disk —
    whatever was written over it since; a file that commit does not hold is taken off the
    disk and out of the index. For a page the worker draws for a run and must not commit
    (handlers/ask_claude.py `_put_tree_back`)."""
    try:
        _run_git(path, "cat-file", "-e", f"HEAD:{relpath}")
    except GitError as e:
        if e.returncode != 128:   # 128 is git's "HEAD holds no such path"; a timeout is a fault
            raise
        _run_git(path, "rm", "-q", "--cached", "--ignore-unmatch", "--", relpath)
        try:
            os.remove(os.path.join(path, relpath))
        except FileNotFoundError:
            pass
        return
    _run_git(path, "checkout", "HEAD", "--", relpath)


def tracked_files(path: str, under: str = "") -> list[str]:
    """Repo-relative paths of every file git tracks below `under` (the whole clone when
    empty) — read from the index, so a file a sparse checkout keeps off the disk is listed
    too, and nothing untracked or excluded is. What the publish job builds a site from."""
    out = _run_git(path, "ls-files", "-z", "--", under or ".")
    return [p for p in out.split("\0") if p]


def check_remote(path: str, token_env: str = TOKEN_ENV) -> bool:
    """Return True if the git remote is reachable and authenticated.

    Runs ``git ls-remote --exit-code <authed-url> HEAD`` which verifies
    network connectivity, TLS, auth, and repo existence without
    transferring objects.  Returns False on any failure.
    """
    try:
        _run_git(path, "ls-remote", "--exit-code", _authed(_origin_url(path), token_env), "HEAD")
        return True
    except GitError:
        return False


CONFLICT_PREFIX = "ai/conflict-"


def open_conflict_branches(url: str, clones: list[str],
                           token_env: str = TOKEN_ENV) -> tuple[list[str], list[str]]:
    """The work that waits for a human to merge it into the repository at `url`: the
    `ai/conflict-*` branches GitLab holds, and those in the worker's `clones` of it alone — kept
    there when their push failed. GitLab's list is read with ls-remote, so a branch merged or
    deleted there is gone from it; a clone keeps no copy of one GitLab holds (`_branch_off`,
    `_create_conflict_branch`). A read that fails raises GitError — never an empty list."""
    out = _run_git(None, "ls-remote", "--heads", _authed(url, token_env),
                   f"refs/heads/{CONFLICT_PREFIX}*")
    on_forge = sorted(line.split("\t", 1)[1].removeprefix("refs/heads/")
                      for line in out.splitlines() if "\t" in line)
    here: set[str] = set()
    for clone in clones:
        if os.path.isdir(os.path.join(clone, ".git")):
            listed = _run_git(clone, "for-each-ref", "--format=%(refname:short)",
                              f"refs/heads/{CONFLICT_PREFIX}*")
            here.update(b for b in listed.split() if b not in on_forge)
    return on_forge, sorted(here)


def ensure_scan_clone(path: str, url: str, token_env: str = TOKEN_ENV) -> None:
    """Clone (or refresh) a dedicated, LFS-skipped, single-branch-main working
    clone and hard-reset its worktree to fresh origin/main.

    This is the recording scanner's OWN clone, separate from the worker's
    read-write job clone — the scanner thread and the job thread must never
    touch the same .git. With the worktree synced to main the scanner reads the
    recording-jobs/ queue with plain filesystem ops and moves an escalated
    job-file with commit_and_push, no git plumbing needed.

    It stays light: the queue is tiny JSON, and the vault's LFS blobs (maps) are
    never fetched — pointer files, as in every clone here. Raises GitError on
    failure — the caller (the scanner) catches and retries next cycle.
    """
    authed = _authed(url, token_env)
    if not os.path.isdir(os.path.join(path, ".git")):
        parent = os.path.dirname(path.rstrip("/"))
        if parent:
            os.makedirs(parent, exist_ok=True)
        logger.info("Creating recording-scan clone at %s", path)
        _run_git(
            None, "clone", "--single-branch", "--branch", "main", authed, path,
            timeout=CLONE_TIMEOUT,
        )
        # Scrub the token from .git/config; network ops re-inject at call time.
        _run_git(path, "remote", "set-url", "origin", url)
        _run_git(path, "config", "user.name", "ObsidianAI")
        _run_git(path, "config", "user.email", "bot@obsidianai")
        return
    _fetch_main(path, authed)
    _run_git(path, "reset", "--hard", REMOTE_MAIN)


def add_local_exclude(repo_path: str, pattern: str) -> None:
    """Idempotently add `pattern` to a clone's .git/info/exclude — a LOCAL
    gitignore that is never committed.

    Used to keep a read-only mount's symlink out of ``git add .``, so it is
    never committed, pushed, or Quartz-published, WITHOUT modifying the upstream
    repo's tracked .gitignore. The pattern is root-anchored (a leading '/' is
    added) so it matches the mount dir exactly. Best-effort: a failure here only
    risks the symlink showing up in ``git status``, so it warns, never raises."""
    line = pattern if pattern.startswith("/") else "/" + pattern
    exclude_file = os.path.join(repo_path, ".git", "info", "exclude")
    try:
        existing = ""
        if os.path.exists(exclude_file):
            with open(exclude_file, encoding="utf-8") as fh:
                existing = fh.read()
        if line in existing.splitlines():
            return
        os.makedirs(os.path.dirname(exclude_file), exist_ok=True)
        with open(exclude_file, "a", encoding="utf-8") as fh:
            if existing and not existing.endswith("\n"):
                fh.write("\n")
            fh.write(line + "\n")
        logger.info("Added local git exclude %s to %s", line, repo_path)
    except OSError:
        logger.warning("Failed to add local git exclude %s to %s", pattern, repo_path)


def _create_conflict_branch(
    path: str, authed_url: str, changes: list[dict] | None = None,
    why: str = "I couldn't push to main (someone else changed it).",
) -> PushResult:
    """The work cannot go onto main (`why`, the reply's first sentence): park it on
    ai/conflict-<stamp> for a human and bring local main back to the forge's. If the
    branch push fails too, go back to main WITH the commits (the next push carries
    them) and drop the branch, so no clone is ever left parked on it."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    branch_name = f"ai/conflict-{timestamp}"
    changes = list(changes or [])
    _run_git(path, "checkout", "-b", branch_name)
    try:
        _run_git(path, "push", authed_url, f"HEAD:refs/heads/{branch_name}")
    except GitError as e:
        _run_git(path, "checkout", "main")
        _run_git(path, "branch", "-D", branch_name)
        logger.warning("Conflict-branch push failed too; commits kept on main: %s", e)
        # GitLab unreachable, not racing — or GitLab refusing the branch as it refused main.
        said = (f"GitLab refused to take this ({_gitlab_words(str(e))})" if _is_rejected(str(e))
                else f"I couldn't reach GitLab to save this ({short_reason(e)})")
        return PushResult(
            success=False, changes=changes,
            message=(
                f"{said}. Your changes are committed here and will be pushed with the "
                "next request."
            ),
        )
    # Go back to main. This return is bookkeeping, never a content fetch: the reset leaves
    # LFS files as pointers like every move here, and the next job's own pull() decides
    # about LFS content. Run with the smudge on, it asked for an LFS credential nobody has
    # and died halfway through the reset (2026-09-06, the meetings wedge).
    _run_git(path, "checkout", "main")
    _drop_local_copy(path, branch_name)
    _fetch_main(path, authed_url)
    reset_clean(path)

    return PushResult(
        success=False,
        conflict_branch=branch_name,
        changes=changes,
        message=(
            f"{why} "
            f"I've saved my changes to branch `{branch_name}`. "
            f"You can merge it manually when ready."
        ),
    )


class GitError(Exception):
    """A git command that failed; the message is its stderr, scrubbed. `returncode` and
    `stdout` are kept for the caller that reads a verdict off them: `merge-tree` answers
    a conflict with exit 1 and names the files on stdout."""

    def __init__(self, message: str, returncode: int | None = None, stdout: str = ""):
        super().__init__(message)
        self.returncode = returncode
        self.stdout = stdout


_GIT_URL_CRED_RE = re.compile(r"(https?://)[^@/]+:[^@/]+@")
_GITLAB_TOKEN_RE = re.compile(r"glpat-[A-Za-z0-9._-]+")


def sanitize_git_error(message: str) -> str:
    """Strip embedded credentials from git error messages.

    The worker injects the GitLab token as ``https://oauth2:TOKEN@host/…``
    at call time. When git commands fail, stderr often includes the full
    URL.  This replaces the credentials portion with ``***@`` to prevent
    token leaks in Matrix error messages and log output.
    """
    # Scrub the LITERAL token value(s) first — bulletproof against any URL
    # shape, including the double-injected `…@oauth2:TOKEN@…` (a partial-clone
    # retry bug) that the anchored regex below, matching only right after
    # `https://`, misses. Scrub EVERY known token env (write + read-only),
    # not just the default — a leaked infra read token must be scrubbed too.
    for env_name in _TOKEN_ENVS:
        token = os.environ.get(env_name, "")
        if token:
            message = message.replace(token, "***")
    message = _GITLAB_TOKEN_RE.sub("***", message)  # any glpat- token, env or not (defense)
    return _GIT_URL_CRED_RE.sub(r"\1***@", message)


def _run_git(cwd: str | None, *args: str, timeout: int = GIT_TIMEOUT,
             env_extra: dict | None = None) -> str:
    cmd = ["git"]
    if cwd:
        cmd.extend(["-C", cwd])
    cmd.extend(args)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            # _NO_SMUDGE on every command: the one place every git call here passes
            # through, so no move of a clone's files can start an LFS download (module
            # docstring). `git lfs pull` is not a smudge and is not affected by it.
            env={**os.environ, **_NO_SMUDGE, **(env_extra or {})},
        )
    except subprocess.TimeoutExpired as e:
        # `from None`, deliberately: the chained TimeoutExpired carries the RAW command —
        # token-in-URL and all — and logger.exception prints the whole chain. Measured
        # 2026-08-30 at the container cutover: a scrubbed GitError message followed by the
        # unscrubbed cause in the same journal entry. Scrub what we keep, drop the rest
        # (test_git_ops: test_timeout_does_not_chain_the_raw_command).
        raise GitError(
            sanitize_git_error(f"git {' '.join(args)} timed out after {e.timeout:g}s")
        ) from None

    if result.returncode != 0:
        raise GitError(
            sanitize_git_error(
                f"git {' '.join(args)} failed (rc={result.returncode}): "
                f"{result.stderr}"
            ),
            returncode=result.returncode,
            stdout=sanitize_git_error(result.stdout),
        )
    return result.stdout
