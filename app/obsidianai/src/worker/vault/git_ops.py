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

Two push failures, two answers (measured 2026-09-04, a message that arrived as
gitlab went down for a press): a push GitLab REFUSES (`! [rejected]` — someone
pushed main first) branches the work off as `ai/conflict-*` for a human to merge;
a push that never REACHES GitLab keeps the commit on local main, tells the user,
and the next job (or the worker's next start) pushes it. Before the split every
failure took the conflict-branch path, whose own push then failed the same way,
and the job died between `checkout -b` and `checkout main` — the clone sat on
the conflict branch, the next job found the note already written, committed
nothing, and reported success with nothing pushed. The clone keeps
`refs/remotes/origin/main` as the one record of what the forge holds (pull()
fetches into it; a successful push moves it by hand — a push to a URL updates no
tracking ref), so "unpushed work" is a local question: `origin/main..HEAD`.
"""
import logging
import os
import re
import shutil
import subprocess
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
    conflict_branch: str | None = None
    message: str = ""
    # True when THIS call made a commit (False: only earlier stranded commits, or
    # nothing at all, were pushed).
    committed: bool = False
    # Commits a FAILED push had left on local main that this call pushed along.
    pushed_pending: int = 0
    # Repo-relative {action, path} for everything this push carried (the commit
    # just made plus any stranded ones) — what the reply footers list.
    changes: list[dict] = field(default_factory=list)


# The clone's record of the forge's main. Every network op names the remote by
# URL (token injected at call time), which leaves git's tracking refs untouched —
# so pull() fetches into this ref explicitly and a successful push moves it.
REMOTE_MAIN = "refs/remotes/origin/main"
_MAIN_REFSPEC = "+refs/heads/main:" + REMOTE_MAIN
# pull() rebases stranded commits onto a moved origin/main only up to this many;
# more is not a failed push, it is a diverged history (a force-pushed re-seed),
# and that keeps the old answer — reset to the forge.
MAX_STRANDED_REBASE = 20
# The LFS smudge skip every worktree move in a vault the worker only ever writes MARKDOWN
# into runs under: the per-command token is git's, never git-lfs's, so a checkout that
# tries to smudge (the unsplit meeting-minutes vault carries recordings/** audio) asks for
# a credential nobody has and dies halfway. pull(lfs=False) has carried it since ADR-0038
# Stage 3; the conflict-branch return to main did not — the 2026-09-06 wedge
# ([[obsidianai-recording-clone-heal]]).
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

    If *skip_lfs* is True, LFS blobs are never smudged/pulled — the worktree
    keeps LFS files as pointer text. The agentic recording-notes content vaults
    use this: the agent reads/writes markdown and never the campaign's LFS map
    blobs (descent-into-avernus carries ~466 MB of them), so smudging them on
    every clone is pure waste.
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
    # Read-only mounts (latest_branch), sparse read-only mirrors, and the
    # recording content vaults (skip_lfs) all skip LFS — the text agent reads
    # markdown, never the LFS blobs, and smudging them on clone is what blew
    # past the old timeout.
    clone_env = (
        {"GIT_LFS_SKIP_SMUDGE": "1"}
        if (latest_branch or no_lfs) else None
    )
    clone_args = ["clone"]
    if sparse_exclude:
        # --no-checkout so sparse is configured BEFORE any worktree write — so
        # excluded (secret) paths never materialise, not even transiently.
        clone_args.append("--no-checkout")
    clone_args += [_authed(url, token_env), path]
    try:
        _run_git(None, *clone_args, timeout=CLONE_TIMEOUT, env_extra=clone_env)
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
    # skip_lfs vaults skip it (clone_env above). Best-effort — git-lfs may not
    # be installed in dev.
    if not latest_branch and not no_lfs:
        try:
            _run_git(path, "lfs", "install", "--local")
        except GitError:
            logger.warning("git lfs setup failed (LFS may not be installed)")
        _lfs_pull(path, token_env=token_env)
    # Fresh clone defaults to main; switch if develop is ahead
    if latest_branch:
        pull_latest_branch(path, token_env=token_env)


def _sparse_patterns(sparse_exclude) -> list[str]:
    """Build non-cone sparse-checkout patterns: include everything at the top
    level, then negate each exclude. A bare name (no '/') is left UNANCHORED so
    it excludes that name at any depth (e.g. 'secrets.yaml' -> every
    app/*/secrets.yaml); anything with a '/' (incl. a trailing one) is anchored
    to the repo root (e.g. 'secrets/' -> '/secrets/'). Pure + unit-testable."""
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
    _run_git(path, "sparse-checkout", "set", "--no-cone", *_sparse_patterns(sparse_exclude))


def set_sparse(path: str, patterns: list[str]) -> None:
    """Set a clone's non-cone sparse-checkout to exactly `patterns` — the case isolation's
    shape (vault/tree.py isolation_patterns). Files the patterns leave out go from the disk
    and stay in git."""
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
    """Best-effort git lfs pull; warn on failure."""
    try:
        _run_git(path, "lfs", "pull", _authed(_origin_url(path), token_env), timeout=CLONE_TIMEOUT)
    except GitError:
        logger.warning("git lfs pull failed (LFS may not be configured yet)")


def _fetch_main(path: str, authed: str, env_extra: dict | None = None) -> None:
    """Fetch the forge's main into REMOTE_MAIN (see the module docstring)."""
    _run_git(path, "fetch", authed, _MAIN_REFSPEC, env_extra=env_extra)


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


def pull(path: str, token_env: str = TOKEN_ENV, *, lfs: bool = True) -> None:
    """Bring local main up to the forge's main (token injected at call time).

    Fetches into REMOTE_MAIN and fast-forwards onto it. When ``lfs`` is False
    the checkout SKIPS the LFS smudge filter (GIT_LFS_SKIP_SMUDGE) so an
    LFS-bearing repo keeps its LFS files as pointer text instead of downloading
    them. This matters for the UNSPLIT meeting-minutes recording vault, which
    still carries recordings/ audio under a `recordings/** filter=lfs`
    .gitattributes: the bot injects its token per git command, so LFS's SEPARATE
    credential request has none and a smudge aborts the whole pull. (The split
    player content repos have no audio, so only meetings exercised this.)

    Three things a fast-forward cannot do, three answers:
      - HEAD off main (a job died mid conflict-branch): back onto main first.
      - Local commits a failed push stranded AND the forge moved on: rebase them
        onto origin/main so the push at the end of the job fast-forwards; a
        rebase conflict is aborted and left to the push, which branches the work
        off as ai/conflict-* the usual way. Bounded (MAX_STRANDED_REBASE).
      - A worktree the checkout would clobber (a recording clone left dirty by
        an earlier failed pull, with the landed transcript / job-file as
        untracked files), or a diverged history with nothing of ours on it:
        reset HARD to origin/main rather than fail — the job that follows needs
        a clean fresh-main tree for the diff-scope guard to be true.
    """
    authed = _authed(_origin_url(path), token_env)
    env_extra = None if lfs else {"GIT_LFS_SKIP_SMUDGE": "1"}
    _leave_stranded_branch(path)
    _fetch_main(path, authed, env_extra=env_extra)
    try:
        _run_git(path, "merge", "--ff-only", REMOTE_MAIN, env_extra=env_extra)
    except GitError as e:
        msg = str(e)
        stranded = unpushed_commits(path)
        dirty = changed_paths(path)
        # Stranded commits rebase onto the moved main ONLY on a clean tree: git refuses a
        # rebase over local changes ("cannot rebase: You have unstaged changes"), and the
        # abort that followed had nothing to abort — the 2026-09-06 wedge, every pull of
        # the meetings clone raising from here for good ([[obsidianai-recording-clone-heal]]).
        if "Not possible to fast-forward" in msg and 0 < stranded <= MAX_STRANDED_REBASE and not dirty:
            logger.warning(
                "Pull: %s holds %d unpushed commit(s) and origin/main moved; rebasing",
                path, stranded,
            )
            try:
                _run_git(path, "rebase", REMOTE_MAIN, env_extra=env_extra)
            except GitError:
                try:
                    _run_git(path, "rebase", "--abort", env_extra=env_extra)
                except GitError as abort_err:  # nothing in progress: the rebase never started
                    logger.warning("Pull: rebase --abort in %s: %s", path, _short_reason(abort_err))
                logger.warning(
                    "Pull: rebase of the stranded commits in %s conflicted; "
                    "the push will branch them off as ai/conflict-*", path,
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
            reset_clean(path, lfs=lfs)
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
    failed push left stranded on local main. A push GitLab REFUSES branches the
    work off (ai/conflict-*); a push that cannot REACH GitLab keeps it here for
    the next call (module docstring).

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
    """
    # Force-stage infra/queue paths first so the porcelain gate below sees them
    # and the ignore-all whitelist can't silently skip an ignored new file.
    for fp in force_paths:
        if os.path.exists(os.path.join(path, fp)):
            _run_git(path, "add", "-f", "--", fp)

    # Check if there are any changes (now including any force-staged paths)
    status = _run_git(path, "status", "--porcelain")
    committed = False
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


def _is_rejected(msg: str) -> bool:
    """GitLab answered and said no: `! [rejected]` (non-fast-forward — someone
    pushed first) or `! [remote rejected]` (a pre-receive hook). Anything else —
    connection refused, DNS, TLS, a pre-push hook such as an LFS upload — never
    reached the forge's verdict and is not a race."""
    return "[rejected]" in msg or "[remote rejected]" in msg


def _short_reason(exc: Exception) -> str:
    """The last line of a (scrubbed) GitError, for a reply footer."""
    lines = [ln.strip() for ln in str(exc).splitlines() if ln.strip()]
    tail = lines[-1] if lines else str(exc)
    tail = re.sub(r"^git .*? failed \(rc=\d+\): ", "", tail)
    return tail[:200]


def _push_main(path: str, authed: str, *, committed: bool, stranded: int) -> PushResult:
    changes = _changes_since(path, REMOTE_MAIN if _has_remote_main(path) else "HEAD~1")
    try:
        _run_git(path, "push", authed, "HEAD:refs/heads/main")
    except GitError as e:
        if _is_rejected(str(e)):
            logger.warning("Push to main rejected (someone else pushed first); creating conflict branch")
            return _create_conflict_branch(path, authed, changes=changes)
        logger.warning("Push to main failed without a verdict from GitLab: %s", e)
        return PushResult(
            success=False, committed=committed, changes=changes,
            message=(
                f"I couldn't reach GitLab to save this ({_short_reason(e)}). "
                "Your changes are committed here and will be pushed with the "
                "next request."
            ),
        )
    _run_git(path, "update-ref", REMOTE_MAIN, "HEAD")
    if stranded:
        message = (
            f"Pushed to main, including {stranded} earlier change(s) an "
            "unreachable GitLab had left behind"
        )
    else:
        message = "Pushed to main"
    return PushResult(
        success=True, committed=committed, pushed_pending=stranded,
        changes=changes, message=message,
    )


def _changes_since(path: str, base: str) -> list[dict]:
    """{action, path} for every file that differs between `base` and HEAD, each path as it
    is on disk. `-z`, because git's plain listing QUOTES a name with a non-ASCII byte
    (`"vault/\\303\\234ber.md"`): read as a path, that lies outside the vault, and the reply's
    footer said so and gave the note no link (measured 2026-10-03). `--no-renames`, so a
    renamed note is its two halves — the old path deleted, the new one created — and not
    one line holding both paths."""
    try:
        output = _run_git(path, "diff", "--name-status", "-z", "--no-renames", base, "HEAD")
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


def reset_clean(path: str, *, lfs: bool = True) -> None:
    """Make the worktree origin/main exactly: tracked files reset hard, untracked files
    and directories removed (`clean -fd`; ignored paths — the read-only mount symlinks
    under .git/info/exclude — stay). Between jobs a vault's tree is scratch: anything
    uncommitted is a died job's debris, and left in place it blocks the next fast-forward
    and fails the next recording job's diff-scope guard as if the agent had written it
    (measured 2026-09-06). `lfs=False` skips the smudge, as pull(lfs=False) does."""
    _run_git(path, "reset", "--hard", REMOTE_MAIN, env_extra=None if lfs else _NO_SMUDGE)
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


def ensure_scan_clone(path: str, url: str, token_env: str = TOKEN_ENV) -> None:
    """Clone (or refresh) a dedicated, LFS-skipped, single-branch-main working
    clone and hard-reset its worktree to fresh origin/main.

    This is the recording scanner's OWN clone, separate from the worker's
    read-write job clone — the scanner thread and the job thread must never
    touch the same .git. With the worktree synced to main the scanner reads the
    recording-jobs/ queue with plain filesystem ops and moves an escalated
    job-file with commit_and_push, no git plumbing needed.

    GIT_LFS_SKIP_SMUDGE keeps it light: the queue is tiny JSON; the vault's LFS
    blobs (maps) are never needed and stay as pointer files. Raises GitError on
    failure — the caller (the scanner) catches and retries next cycle.
    """
    no_smudge = {"GIT_LFS_SKIP_SMUDGE": "1"}
    authed = _authed(url, token_env)
    if not os.path.isdir(os.path.join(path, ".git")):
        parent = os.path.dirname(path.rstrip("/"))
        if parent:
            os.makedirs(parent, exist_ok=True)
        logger.info("Creating recording-scan clone at %s", path)
        _run_git(
            None, "clone", "--single-branch", "--branch", "main", authed, path,
            timeout=CLONE_TIMEOUT, env_extra=no_smudge,
        )
        # Scrub the token from .git/config; network ops re-inject at call time.
        _run_git(path, "remote", "set-url", "origin", url)
        _run_git(path, "config", "user.name", "ObsidianAI")
        _run_git(path, "config", "user.email", "bot@obsidianai")
        return
    _fetch_main(path, authed, env_extra=no_smudge)
    _run_git(path, "reset", "--hard", REMOTE_MAIN, env_extra=no_smudge)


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
) -> PushResult:
    """GitLab refused main: park the work on ai/conflict-<stamp> for a human and
    bring local main back to the forge's. If even the branch push fails, GitLab is
    unreachable, not racing — go back to main WITH the commits (the next push
    carries them) and drop the branch, so no clone is ever left parked on it."""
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
        return PushResult(
            success=False, changes=changes,
            message=(
                f"I couldn't reach GitLab to save this ({_short_reason(e)}). "
                "Your changes are committed here and will be pushed with the "
                "next request."
            ),
        )
    # Go back to main — smudge skipped (_NO_SMUDGE): this return is bookkeeping, never a
    # content fetch, and a smudge here asked for an LFS credential nobody has and died
    # halfway through the reset (2026-09-06, the meetings wedge). The next job's own
    # pull() decides about LFS content.
    _run_git(path, "checkout", "main")
    _fetch_main(path, authed_url, env_extra=_NO_SMUDGE)
    reset_clean(path, lfs=False)

    return PushResult(
        success=False,
        conflict_branch=branch_name,
        changes=changes,
        message=(
            f"I couldn't push to main (someone else changed it). "
            f"I've saved my changes to branch `{branch_name}`. "
            f"You can merge it manually when ready."
        ),
    )


class GitError(Exception):
    pass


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
            env={**os.environ, **env_extra} if env_extra else None,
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
            )
        )
    return result.stdout
