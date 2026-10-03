"""git_ops credential-scrubbing tests — the 2026-06-13 token-leak regression.

A timed-out read-only-mount clone left origin pointing at the AUTHED url, so the
next pull double-injected the token (`https://oauth2:T@oauth2:T@host`). The
anchored URL regex only scrubs the cred right after `https://`, so the second
copy leaked into the pod log. sanitize_git_error now scrubs the LITERAL token
value first, so no URL shape can leak it.

git_ops lives under worker/vault/, but the backend's src/vault/ shadows the
`vault` package under the test's src-first sys.path — so load the module by file
path to test it unambiguously.
"""
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

_GITOPS = Path(__file__).resolve().parents[1] / "worker" / "vault" / "git_ops.py"
_spec = importlib.util.spec_from_file_location("obsidianai_git_ops", _GITOPS)
git_ops = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(git_ops)
sanitize_git_error = git_ops.sanitize_git_error

_TOK = "glpat-SECRET123456789abcdef"


def test_scrubs_normal_token_url(monkeypatch):
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", _TOK)
    msg = f"fatal: unable to access 'https://oauth2:{_TOK}@gitlab.manamesh.org/x.git/'"
    out = sanitize_git_error(msg)
    assert _TOK not in out
    assert "***" in out


def test_scrubs_double_injected_token(monkeypatch):
    # The exact shape that leaked: the anchored regex collapses only the FIRST
    # `https://user:pass@`, so the literal-token pass must catch the second copy.
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", _TOK)
    msg = (
        "fatal: unable to access "
        f"'https://oauth2:{_TOK}@oauth2:{_TOK}@gitlab.manamesh.org/x.git/'"
    )
    assert _TOK not in sanitize_git_error(msg)


def test_scrubs_any_glpat_token_even_when_not_env(monkeypatch):
    # 2026-06-13 residual: a stale clone's origin held an OLD (rotated) token that
    # the env-token scrub (now the NEW token) missed. The glpat- regex catches any.
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", "glpat-CURRENTtokenvalue00")
    old = "glpat-OLDrevoked0123456789ab"
    msg = f"fatal: unable to access 'https://oauth2:{old}@gitlab.manamesh.org/x.git/'"
    assert old not in sanitize_git_error(msg)


def test_noop_without_token(monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    monkeypatch.delenv("OBSIDIANAI_INFRA_GITLAB_TOKEN", raising=False)
    msg = "fatal: some unrelated git error with no credentials"
    assert sanitize_git_error(msg) == msg


def test_timeout_does_not_chain_the_raw_command(monkeypatch):
    # 2026-08-30 (the container cutover): every GitError MESSAGE was scrubbed, and the token
    # still reached msa2's journal — through the CHAINED subprocess.TimeoutExpired, whose repr
    # is the raw command, token-in-URL and all, and which logger.exception prints after the
    # scrubbed message. The property that matters is the FORMATTED traceback, not str(exc).
    import traceback

    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", _TOK)
    url = f"https://oauth2:{_TOK}@gitlab.manamesh.org/campaigns/x.git"

    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=60)

    monkeypatch.setattr(git_ops.subprocess, "run", fake_run)
    with pytest.raises(git_ops.GitError) as ei:
        git_ops._run_git("/tmp/nowhere", "pull", "--ff-only", url, "main")
    rendered = "".join(traceback.format_exception(ei.value))
    assert _TOK not in rendered, rendered
    assert "***" in str(ei.value)
    assert ei.value.__cause__ is None and ei.value.__suppress_context__


# --- per-profile token selection ---------------------------------------------

_URL = "https://gitlab.manamesh.org/manamesh/manamesh.git"


def test_authed_uses_named_token_env(monkeypatch):
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", "WRITE_TOK")
    monkeypatch.setenv("OBSIDIANAI_INFRA_GITLAB_TOKEN", "READ_TOK")
    assert git_ops._authed(_URL) == f"https://oauth2:WRITE_TOK@{_URL[len('https://'):]}"
    assert (
        git_ops._authed(_URL, "OBSIDIANAI_INFRA_GITLAB_TOKEN")
        == f"https://oauth2:READ_TOK@{_URL[len('https://'):]}"
    )


def test_authed_noop_when_named_env_absent(monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_INFRA_GITLAB_TOKEN", raising=False)
    assert git_ops._authed(_URL, "OBSIDIANAI_INFRA_GITLAB_TOKEN") == _URL


def test_sanitize_scrubs_infra_token_literal(monkeypatch):
    # A non-glpat token, double-injected (the 2026-06-13 shape): only the
    # literal-value scrub over EVERY token env catches the second copy.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    tok = "infra-NoGlpat-Secret-123"
    monkeypatch.setenv("OBSIDIANAI_INFRA_GITLAB_TOKEN", tok)
    msg = (
        "fatal: unable to access "
        f"'https://oauth2:{tok}@oauth2:{tok}@gitlab.manamesh.org/manamesh/manamesh.git/'"
    )
    assert tok not in sanitize_git_error(msg)


# --- sparse-checkout pattern builder (pure) ----------------------------------


def test_sparse_patterns_builder():
    assert git_ops._sparse_patterns(["secrets/", ".sops.yaml", "secrets.yaml"]) == [
        "/*", "!/secrets/", "!.sops.yaml", "!secrets.yaml",
    ]


def test_sparse_patterns_anchors_nested_but_not_bare():
    assert git_ops._sparse_patterns(["app/foo/secrets", "bare.txt", "  "]) == [
        "/*", "!/app/foo/secrets", "!bare.txt",
    ]


# --- add_local_exclude: keep mount symlinks out of git (no git binary needed) -


def test_add_local_exclude_writes_anchored(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git" / "info").mkdir(parents=True)
    git_ops.add_local_exclude(str(repo), "_infra")
    lines = (repo / ".git" / "info" / "exclude").read_text().splitlines()
    assert "/_infra" in lines            # root-anchored so it matches the dir exactly


def test_add_local_exclude_idempotent_and_preserves_existing(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git" / "info").mkdir(parents=True)
    (repo / ".git" / "info" / "exclude").write_text("# pre-existing\n")
    for _ in range(3):
        git_ops.add_local_exclude(str(repo), "_infra")
    lines = (repo / ".git" / "info" / "exclude").read_text().splitlines()
    assert lines.count("/_infra") == 1   # added once, not thrice
    assert "# pre-existing" in lines      # existing content untouched


def test_add_local_exclude_preserves_leading_slash(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git" / "info").mkdir(parents=True)
    git_ops.add_local_exclude(str(repo), "/_player")
    lines = (repo / ".git" / "info" / "exclude").read_text().splitlines()
    assert lines.count("/_player") == 1   # not double-slashed


def test_add_local_exclude_creates_info_dir(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)   # .git exists but info/ doesn't yet
    git_ops.add_local_exclude(str(repo), "_infra")
    assert "/_infra" in (repo / ".git" / "info" / "exclude").read_text().splitlines()


# --- sparse-checkout behaviour against a real local repo ---------------------

_HAS_GIT = shutil.which("git") is not None


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True,
                   capture_output=True, text=True)


@pytest.fixture
def origin_repo(tmp_path):
    """A bare origin (single-branch main) with secret + non-secret files, and a
    seed worktree wired to push to it. Returns (work, bare)."""
    work = tmp_path / "seed"
    (work / "app" / "foo").mkdir(parents=True)
    (work / "app" / "bar" / "deep").mkdir(parents=True)
    (work / "README.md").write_text("hello\n")
    (work / "flake.nix").write_text("{}\n")
    (work / ".sops.yaml").write_text("keys: []\n")
    (work / "secrets").mkdir()
    (work / "secrets" / "cloudflare.yaml").write_text("ENC[AES256_GCM,data:xxx]\n")
    (work / "app" / "foo" / "compose.yaml").write_text("services: {}\n")
    (work / "app" / "foo" / "secrets.yaml").write_text("ENC[AES256_GCM,data:yyy]\n")
    (work / "app" / "bar" / "deep" / "secrets.yaml").write_text("ENC[AES256_GCM,data:zzz]\n")
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "t@t")
    _git(work, "config", "user.name", "t")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "seed")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(bare)],
                   check=True, capture_output=True, text=True)
    _git(work, "remote", "add", "origin", str(bare))
    return work, bare


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_sparse_clone_excludes_secrets(origin_repo, tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    monkeypatch.delenv("OBSIDIANAI_INFRA_GITLAB_TOKEN", raising=False)
    _work, bare = origin_repo
    clone = tmp_path / "clone"
    git_ops.ensure_vault(
        f"file://{bare}", str(clone),
        sparse_exclude=("secrets/", ".sops.yaml", "secrets.yaml"),
    )
    assert (clone / "README.md").exists()
    assert (clone / "flake.nix").exists()
    assert (clone / "app" / "foo" / "compose.yaml").exists()
    assert not (clone / "secrets").exists()
    assert not (clone / ".sops.yaml").exists()
    assert not (clone / "app" / "foo" / "secrets.yaml").exists()
    assert not (clone / "app" / "bar" / "deep" / "secrets.yaml").exists()


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_sparse_persists_across_reensure(origin_repo, tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    monkeypatch.delenv("OBSIDIANAI_INFRA_GITLAB_TOKEN", raising=False)
    work, bare = origin_repo
    clone = tmp_path / "clone"
    excl = ("secrets/", ".sops.yaml", "secrets.yaml")
    git_ops.ensure_vault(f"file://{bare}", str(clone), sparse_exclude=excl)
    # Upstream rotates a secret AND updates a normal file, then pushes.
    (work / "secrets" / "cloudflare.yaml").write_text("ENC[AES256_GCM,data:ROT]\n")
    (work / "README.md").write_text("hello v2\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "rotate")
    _git(work, "push", "-q", "origin", "main")
    # A second ensure_vault on the existing clone (the per-job read-only path):
    # re-assert sparse -> pull -> scrub. Secrets stay gone across the pull.
    git_ops.ensure_vault(f"file://{bare}", str(clone), sparse_exclude=excl)
    assert (clone / "README.md").read_text() == "hello v2\n"   # non-secret updated
    assert not (clone / "secrets").exists()                    # secret still gone
    assert not (clone / "app" / "foo" / "secrets.yaml").exists()


# --- changed_paths: the recording diff-scope guard's input ---------------------


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_changed_paths_reports_every_state(tmp_path):
    repo = tmp_path / "r"
    (repo / "vault").mkdir(parents=True)
    (repo / "vault" / "a.md").write_text("a\n")
    (repo / "vault" / "gone.md").write_text("g\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    (repo / "vault" / "a.md").write_text("a2\n")          # modified
    (repo / "vault" / "b.md").write_text("b\n")           # untracked, in scope
    (repo / "quartz.config.ts").write_text("x\n")         # untracked, OUT of scope
    (repo / "vault" / "gone.md").unlink()                 # deleted
    paths = set(git_ops.changed_paths(str(repo)))
    assert {"vault/a.md", "vault/b.md", "quartz.config.ts", "vault/gone.md"} <= paths


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_changed_paths_rename_takes_destination(tmp_path):
    repo = tmp_path / "r"
    (repo / "recording-jobs" / "pending").mkdir(parents=True)
    (repo / "recording-jobs" / "pending" / "s__notes.json").write_text("{}\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    (repo / "recording-jobs" / "done").mkdir()
    _git(repo, "mv", "recording-jobs/pending/s__notes.json",
         "recording-jobs/done/s__notes.json")
    paths = git_ops.changed_paths(str(repo))
    # the destination side of the rename is what the guard checks
    assert "recording-jobs/done/s__notes.json" in paths


# --- commit_and_push token_env + ensure_scan_clone (recording, ADR-0038) -------


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_commit_and_push_with_token_env_pushes_to_main(origin_repo, tmp_path, monkeypatch):
    # No token in env -> the clean file:// URL passes through and the push lands;
    # this exercises the token_env plumbing end-to-end against a real bare remote.
    monkeypatch.delenv("OBSIDIANAI_CAMPAIGNS_TOKEN", raising=False)
    work, bare = origin_repo
    (work / "vault").mkdir()
    (work / "vault" / "note.md").write_text("hi\n")
    res = git_ops.commit_and_push(
        str(work), "notes: session X", token_env="OBSIDIANAI_CAMPAIGNS_TOKEN",
    )
    assert res.success
    # the bare origin now has the commit on main
    log = subprocess.run(
        ["git", "-C", str(bare), "log", "--oneline", "-1", "main"],
        check=True, capture_output=True, text=True,
    ).stdout
    assert "notes: session X" in log


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_commit_and_push_force_paths_commits_ignored_queue_archive(tmp_path, monkeypatch):
    """ADR-0038 hardening: a content repo whose ignore-all .gitignore forgot
    `!recording-jobs/**` must NOT silently drop the pending->done archive.
    `force_paths=("recording-jobs",)` force-stages the queue so the done/ copy
    (an ignored NEW file) still commits, while the vault note lands normally and
    no deliberately-ignored path is dragged in."""
    monkeypatch.delenv("OBSIDIANAI_CAMPAIGNS_TOKEN", raising=False)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "t@t")
    _git(work, "config", "user.name", "t")
    # ignore-all whitelist WITHOUT recording-jobs/ — the trap.
    (work / ".gitignore").write_text("*\n!*/\n!.gitignore\n!vault/\n!vault/**/*.md\n")
    (work / "vault").mkdir()
    (work / "recording-jobs" / "pending").mkdir(parents=True)
    (work / "recording-jobs" / "done").mkdir(parents=True)
    (work / "recording-jobs" / "pending" / ".gitkeep").write_text("")
    (work / "recording-jobs" / "done" / ".gitkeep").write_text("")
    (work / "recording-jobs" / "pending" / "s__notes.json").write_text('{"session":"s"}\n')
    _git(work, "add", "-f", ".gitignore", "recording-jobs/pending/.gitkeep",
         "recording-jobs/done/.gitkeep", "recording-jobs/pending/s__notes.json")
    _git(work, "commit", "-q", "-m", "seed queue")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(bare)],
                   check=True, capture_output=True, text=True)
    _git(work, "remote", "add", "origin", str(bare))

    # Portal job: write a vault note (whitelisted) + archive pending -> done
    # (the done copy is an ignored NEW file that plain `git add .` would skip).
    (work / "vault" / "Session.md").write_text("# Session\n")
    (work / "recording-jobs" / "done" / "s__notes.json").write_text(
        (work / "recording-jobs" / "pending" / "s__notes.json").read_text()
    )
    (work / "recording-jobs" / "pending" / "s__notes.json").unlink()

    res = git_ops.commit_and_push(
        str(work), "notes: session s", force_paths=("recording-jobs",)
    )
    assert res.success
    tree = subprocess.run(
        ["git", "-C", str(bare), "ls-tree", "-r", "--name-only", "main"],
        check=True, capture_output=True, text=True,
    ).stdout
    assert "vault/Session.md" in tree                              # note committed
    assert "recording-jobs/done/s__notes.json" in tree            # archive committed despite ignore
    assert "recording-jobs/pending/s__notes.json" not in tree     # archived out of pending


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_ensure_scan_clone_materializes_then_refreshes(origin_repo, tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_CAMPAIGNS_TOKEN", raising=False)
    work, bare = origin_repo
    (work / "recording-jobs" / "pending").mkdir(parents=True)
    (work / "recording-jobs" / "pending" / "s1__notes.json").write_text('{"session":"s1"}\n')
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "queue s1")
    _git(work, "push", "-q", "origin", "main")

    scan = tmp_path / "scan"
    git_ops.ensure_scan_clone(str(scan), f"file://{bare}", token_env="OBSIDIANAI_CAMPAIGNS_TOKEN")
    # working tree present + the pending file readable off disk
    assert (scan / "recording-jobs" / "pending" / "s1__notes.json").read_text().strip() == '{"session":"s1"}'

    # upstream queues another, then a refresh hard-resets the scan clone to it.
    (work / "recording-jobs" / "pending" / "s2__notes.json").write_text('{"session":"s2"}\n')
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "queue s2")
    _git(work, "push", "-q", "origin", "main")
    git_ops.ensure_scan_clone(str(scan), f"file://{bare}", token_env="OBSIDIANAI_CAMPAIGNS_TOKEN")
    assert (scan / "recording-jobs" / "pending" / "s2__notes.json").is_file()


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_sparse_reasserted_on_nonsparse_existing_clone(origin_repo, tmp_path, monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    monkeypatch.delenv("OBSIDIANAI_INFRA_GITLAB_TOKEN", raising=False)
    _work, bare = origin_repo
    clone = tmp_path / "clone"
    # A PRE-feature full clone: secrets materialised on disk.
    subprocess.run(["git", "clone", "-q", f"file://{bare}", str(clone)],
                   check=True, capture_output=True, text=True)
    assert (clone / "secrets" / "cloudflare.yaml").exists()
    # ensure_vault on the existing clone must re-assert sparse + scrub.
    git_ops.ensure_vault(
        f"file://{bare}", str(clone),
        sparse_exclude=("secrets/", ".sops.yaml", "secrets.yaml"),
    )
    assert (clone / "README.md").exists()
    assert not (clone / "secrets").exists()
    assert not (clone / "app" / "foo" / "secrets.yaml").exists()


# --- pull(): LFS-smudge skip + dirty-tree self-heal (ADR-0038 Stage 3) ----------
# The unsplit meeting-minutes recording vault still carries recordings/ audio
# (recordings/** filter=lfs). pull(lfs=False) must SKIP the smudge (the per-command
# token has no separate LFS credential) and, if a leftover-dirty worktree blocks the
# fast-forward, reset HARD to fresh origin/main so the next job's diff-scope is true.

_TREE_OPS = ("fetch", "merge", "reset", "rebase")   # the ops that touch the worktree/network


def _stub_pull_git(monkeypatch, fail_ff: bool):
    calls = []

    def fake_run_git(cwd, *args, timeout=None, env_extra=None):
        calls.append((args, env_extra))
        if fail_ff and args[:2] == ("merge", "--ff-only"):
            raise git_ops.GitError(
                "error: The following untracked working tree files would be "
                "overwritten by merge:\n\ttranscripts/x/transcript.txt\nAborting"
            )
        if args[:2] == ("branch", "--show-current"):
            return "main\n"
        if args[:2] == ("rev-list", "--count"):
            return "0\n"
        return ""

    monkeypatch.setattr(git_ops, "_run_git", fake_run_git)
    monkeypatch.setattr(git_ops, "_authed", lambda url, env: "https://AUTH@host/x.git")
    monkeypatch.setattr(git_ops, "_origin_url", lambda p: "https://host/x.git")
    return calls


def test_pull_no_lfs_skips_smudge_and_resets_dirty_tree(monkeypatch):
    calls = _stub_pull_git(monkeypatch, fail_ff=True)
    monkeypatch.setattr(git_ops, "_lfs_pull",
                        lambda *a, **k: pytest.fail("lfs pull must be skipped when lfs=False"))

    git_ops.pull("/clone", token_env="OBSIDIANAI_GITLAB_TOKEN", lfs=False)

    skip = {"GIT_LFS_SKIP_SMUDGE": "1"}
    tree = [(a, env) for (a, env) in calls if a[0] in _TREE_OPS]
    assert all(env == skip for (_, env) in tree), tree     # every worktree/network op skips smudge
    assert [a[0] for (a, _) in tree] == ["fetch", "merge", "reset"]  # ff failed -> reset
    # reset_clean: the hard reset, then the untracked debris swept (2026-09-06)
    assert [a[:2] for (a, _) in calls[-2:]] == [("reset", "--hard"), ("clean", "-fd")]


def test_pull_clean_ff_no_reset(monkeypatch):
    calls = _stub_pull_git(monkeypatch, fail_ff=False)
    monkeypatch.setattr(git_ops, "_lfs_pull", lambda *a, **k: None)
    git_ops.pull("/clone", lfs=False)
    tree = [a[0] for (a, _) in calls if a[0] in _TREE_OPS]
    assert tree == ["fetch", "merge"]                       # clean ff -> no reset


def test_pull_with_lfs_does_not_skip_smudge(monkeypatch):
    calls = _stub_pull_git(monkeypatch, fail_ff=False)
    pulled = {"lfs": False}
    monkeypatch.setattr(git_ops, "_lfs_pull", lambda *a, **k: pulled.__setitem__("lfs", True))
    git_ops.pull("/clone", lfs=True)
    fetch = next(env for (a, env) in calls if a[0] == "fetch")
    assert fetch is None              # lfs=True keeps the smudge filter (env_extra=None)
    assert pulled["lfs"] is True      # and pulls the LFS blobs


# --- two push failures, two answers (2026-09-04) -------------------------------
# A push GitLab REFUSES (`! [rejected]`) parks the work on ai/conflict-*; a push
# that never REACHES GitLab keeps the commit on local main for the next call.
# Measured live: a message that arrived as gitlab went down for a press took the
# conflict-branch path, whose own push failed the same way, and the clone was
# left parked on the conflict branch with the note committed but never pushed.


def test_is_rejected_tells_a_verdict_from_no_answer():
    assert git_ops._is_rejected("! [rejected]        HEAD -> main (fetch first)\nerror: failed to push some refs")
    assert git_ops._is_rejected("! [remote rejected] HEAD -> main (pre-receive hook declined)")
    assert not git_ops._is_rejected(
        "fatal: unable to access 'https://gitlab.manamesh.org/x.git/': "
        "Failed to connect to gitlab.manamesh.org:443 after 18 ms: Could not connect to server"
    )
    assert not git_ops._is_rejected("error: failed to push some refs to 'x'\nLFS: upload failed")


def test_short_reason_is_the_last_line_without_the_git_prefix():
    e = git_ops.GitError(
        "git push https://***@host/x.git HEAD:refs/heads/main failed (rc=128): "
        "fatal: unable to access 'https://host/x.git/': Could not connect to server"
    )
    assert git_ops._short_reason(e) == (
        "fatal: unable to access 'https://host/x.git/': Could not connect to server"
    )


@pytest.fixture
def cloned_repo(tmp_path, monkeypatch):
    """The production shape: a bare origin and a `git clone` of it (so the clone
    carries refs/remotes/origin/main from birth), plus a second clone to play
    'someone else'. Returns (work, bare, other)."""
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    seed = tmp_path / "seed"
    (seed / "vault").mkdir(parents=True)
    (seed / "vault" / "index.md").write_text("# home\n")
    (seed / "README.md").write_text("seed\n")
    _git(seed, "init", "-q", "-b", "main")
    _git(seed, "config", "user.email", "t@t")
    _git(seed, "config", "user.name", "t")
    _git(seed, "add", "-A")
    _git(seed, "commit", "-q", "-m", "seed")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(bare)],
                   check=True, capture_output=True, text=True)
    clones = []
    for name in ("work", "other"):
        c = tmp_path / name
        subprocess.run(["git", "clone", "-q", str(bare), str(c)],
                       check=True, capture_output=True, text=True)
        _git(c, "config", "user.email", "t@t")
        _git(c, "config", "user.name", "t")
        clones.append(c)
    return clones[0], bare, clones[1]


def _bare_log(bare, ref="main"):
    return subprocess.run(
        ["git", "-C", str(bare), "log", "--format=%s", ref],
        check=True, capture_output=True, text=True,
    ).stdout.splitlines()


def _current_branch(repo):
    return subprocess.run(["git", "-C", str(repo), "branch", "--show-current"],
                          check=True, capture_output=True, text=True).stdout.strip()


def _unreachable(repo):
    _git(repo, "remote", "set-url", "origin", str(repo.parent / "nowhere" / "x.git"))


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_unreachable_push_keeps_the_commit_on_main(cloned_repo):
    work, bare, _ = cloned_repo
    _unreachable(work)
    (work / "vault" / "test.md").write_text("Test\n")
    res = git_ops.commit_and_push(str(work), "AI: rendering test")
    assert res.success is False and res.conflict_branch is None
    assert res.committed is True
    assert "couldn't reach GitLab" in res.message and "next request" in res.message
    assert res.changes == [{"action": "create", "path": "vault/test.md"}]
    assert _current_branch(work) == "main"                  # never parked on a conflict branch
    assert git_ops.unpushed_commits(str(work)) == 1         # the work is stranded, and known to be
    assert "AI: rendering test" not in _bare_log(bare)
    assert not any(b.startswith("ai/conflict") for b in
                   subprocess.run(["git", "-C", str(bare), "branch", "--format=%(refname:short)"],
                                  check=True, capture_output=True, text=True).stdout.split())


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_next_push_carries_the_stranded_commit(cloned_repo):
    work, bare, _ = cloned_repo
    _unreachable(work)
    (work / "vault" / "one.md").write_text("1\n")
    assert git_ops.commit_and_push(str(work), "AI: one").success is False
    _git(work, "remote", "set-url", "origin", str(bare))    # GitLab is back
    (work / "vault" / "two.md").write_text("2\n")
    res = git_ops.commit_and_push(str(work), "AI: two")
    assert res.success and res.committed and res.pushed_pending == 1
    assert "1 earlier change" in res.message
    assert {c["path"] for c in res.changes} == {"vault/one.md", "vault/two.md"}
    assert _bare_log(bare)[:2] == ["AI: two", "AI: one"]
    assert git_ops.unpushed_commits(str(work)) == 0         # origin/main moved with the push


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_push_pending_at_worker_start(cloned_repo):
    work, bare, _ = cloned_repo
    _unreachable(work)
    (work / "vault" / "one.md").write_text("1\n")
    git_ops.commit_and_push(str(work), "AI: one")
    _git(work, "remote", "set-url", "origin", str(bare))
    res = git_ops.push_pending(str(work))
    assert res is not None and res.success and res.pushed_pending == 1
    assert res.committed is False and res.changes == [{"action": "create", "path": "vault/one.md"}]
    assert "AI: one" in _bare_log(bare)
    assert git_ops.push_pending(str(work)) is None          # nothing left behind


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_rejected_push_parks_the_work_on_a_conflict_branch(cloned_repo):
    work, bare, other = cloned_repo
    (other / "vault" / "theirs.md").write_text("theirs\n")
    _git(other, "add", "-A"); _git(other, "commit", "-q", "-m", "someone else")
    _git(other, "push", "-q", "origin", "main")
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success is False and res.conflict_branch.startswith("ai/conflict-")
    assert "someone else changed it" in res.message
    assert "AI: mine" in _bare_log(bare, res.conflict_branch)   # the work is on the forge
    assert _bare_log(bare)[0] == "someone else"                 # main untouched
    assert _current_branch(work) == "main"
    assert git_ops.unpushed_commits(str(work)) == 0             # local main == origin/main
    assert (work / "vault" / "theirs.md").exists() and not (work / "vault" / "mine.md").exists()


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_pull_self_heals_a_clone_parked_on_a_conflict_branch(cloned_repo):
    # The 2026-09-04 state: commit on main, `checkout -b ai/conflict-*` done, the
    # branch push failed, the job died, HEAD left on the branch.
    work, bare, _ = cloned_repo
    (work / "vault" / "test.md").write_text("Test\n")
    _git(work, "add", "-A"); _git(work, "commit", "-q", "-m", "AI: stranded")
    _git(work, "checkout", "-q", "-b", "ai/conflict-20260904-071904")
    git_ops.pull(str(work))
    assert _current_branch(work) == "main"
    branches = subprocess.run(["git", "-C", str(work), "branch", "--format=%(refname:short)"],
                              check=True, capture_output=True, text=True).stdout.split()
    assert branches == ["main"]                                 # the parked branch is gone
    assert git_ops.unpushed_commits(str(work)) == 1             # the commit survived, on main
    res = git_ops.commit_and_push(str(work), "unused")          # no edits — the stranded one goes
    assert res.success and res.pushed_pending == 1
    assert "AI: stranded" in _bare_log(bare)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_pull_rebases_a_stranded_commit_onto_a_moved_origin(cloned_repo):
    work, bare, other = cloned_repo
    _unreachable(work)
    (work / "vault" / "mine.md").write_text("mine\n")
    git_ops.commit_and_push(str(work), "AI: mine")               # stranded
    _git(work, "remote", "set-url", "origin", str(bare))
    (other / "vault" / "briefing.md").write_text("morning\n")   # the nightly bot moved main
    _git(other, "add", "-A"); _git(other, "commit", "-q", "-m", "briefing")
    _git(other, "push", "-q", "origin", "main")
    git_ops.pull(str(work))
    assert (work / "vault" / "briefing.md").exists() and (work / "vault" / "mine.md").exists()
    assert git_ops.unpushed_commits(str(work)) == 1             # ours, now on top of theirs
    res = git_ops.commit_and_push(str(work), "unused")
    assert res.success and res.pushed_pending == 1 and res.conflict_branch is None
    assert _bare_log(bare)[:2] == ["AI: mine", "briefing"]


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_pull_rebase_conflict_leaves_the_push_to_branch_the_work(cloned_repo):
    work, bare, other = cloned_repo
    _unreachable(work)
    (work / "vault" / "index.md").write_text("# home (mine)\n")
    git_ops.commit_and_push(str(work), "AI: mine")
    _git(work, "remote", "set-url", "origin", str(bare))
    (other / "vault" / "index.md").write_text("# home (theirs)\n")   # same file, other content
    _git(other, "add", "-A"); _git(other, "commit", "-q", "-m", "theirs")
    _git(other, "push", "-q", "origin", "main")
    git_ops.pull(str(work))                                     # rebase conflicts -> aborted
    assert _current_branch(work) == "main"
    assert not (work / ".git" / "rebase-merge").exists()
    assert (work / "vault" / "index.md").read_text() == "# home (mine)\n"   # ours intact
    res = git_ops.commit_and_push(str(work), "unused")
    assert res.success is False and res.conflict_branch                     # a human merges
    assert "AI: mine" in _bare_log(bare, res.conflict_branch)
    assert (work / "vault" / "index.md").read_text() == "# home (theirs)\n"  # main follows the forge


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_pull_leaves_a_stranded_branch_with_commits_main_lacks(cloned_repo):
    work, _bare, _ = cloned_repo
    _git(work, "checkout", "-q", "-b", "ai/conflict-x")
    (work / "vault" / "only-here.md").write_text("x\n")
    _git(work, "add", "-A"); _git(work, "commit", "-q", "-m", "only on the branch")
    git_ops.pull(str(work))
    assert _current_branch(work) == "main"
    branches = subprocess.run(["git", "-C", str(work), "branch", "--format=%(refname:short)"],
                              check=True, capture_output=True, text=True).stdout.split()
    assert "ai/conflict-x" in branches                          # kept for a human, never deleted


# --- the 2026-09-06 wedge: a stranded commit on a dirty tree ----------------------
# A push GitLab refused, then the conflict-branch reset died halfway (an LFS smudge
# asking for a credential nobody has): local main one commit ahead of a moved origin,
# the tree dirty. The rebase git refuses; the old code raised from `rebase --abort` on
# every pull for good, and the recording handler ran on the stale tree regardless.


def _branches(repo):
    return subprocess.run(["git", "-C", str(repo), "branch", "--format=%(refname:short)"],
                          check=True, capture_output=True, text=True).stdout.split()


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_pull_heals_a_dirty_clone_with_a_stranded_commit(cloned_repo, caplog):
    work, bare, other = cloned_repo
    _unreachable(work)
    (work / "recording-jobs" / "done").mkdir(parents=True)
    (work / "recording-jobs" / "done" / "s__meeting.json").write_text("{}\n")
    assert git_ops.commit_and_push(str(work), "meeting: session s").success is False   # stranded
    _git(work, "remote", "set-url", "origin", str(bare))
    (other / "vault" / "next.md").write_text("theirs\n")               # origin/main moved on
    _git(other, "add", "-A"); _git(other, "commit", "-q", "-m", "someone else")
    _git(other, "push", "-q", "origin", "main")
    (work / "vault" / "index.md").write_text("# dirtied\n")             # modified
    (work / "README.md").unlink()                                       # deleted
    (work / "transcripts" / "s").mkdir(parents=True)
    (work / "transcripts" / "s" / "transcript.txt").write_text("debris\n")   # untracked

    with caplog.at_level("WARNING"):
        git_ops.pull(str(work), lfs=False)

    assert git_ops.changed_paths(str(work)) == []                       # clean
    assert git_ops.unpushed_commits(str(work)) == 0                     # == origin/main
    assert _current_branch(work) == "main"
    assert (work / "vault" / "next.md").exists() and (work / "README.md").exists()
    assert (work / "vault" / "index.md").read_text() == "# home\n"
    assert not (work / "transcripts").exists()                         # debris swept
    parked = [b for b in _branches(work) if b.startswith("ai/stranded-")]
    assert len(parked) == 1                                             # the commit, kept
    assert "meeting: session s" in subprocess.run(
        ["git", "-C", str(work), "log", "--format=%s", parked[0]],
        check=True, capture_output=True, text=True).stdout
    assert any("parked on ai/stranded-" in r.getMessage() for r in caplog.records)
    # and the next pull is an ordinary fast-forward: the clone is healed, not just patched
    git_ops.pull(str(work), lfs=False)
    assert git_ops.changed_paths(str(work)) == []


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_pull_still_rebases_a_stranded_commit_on_a_clean_tree(cloned_repo):
    # The 2026-09-04 answer stays for the case it was written for.
    work, bare, other = cloned_repo
    _unreachable(work)
    (work / "vault" / "mine.md").write_text("mine\n")
    git_ops.commit_and_push(str(work), "AI: mine")
    _git(work, "remote", "set-url", "origin", str(bare))
    (other / "vault" / "theirs.md").write_text("theirs\n")
    _git(other, "add", "-A"); _git(other, "commit", "-q", "-m", "theirs")
    _git(other, "push", "-q", "origin", "main")
    git_ops.pull(str(work), lfs=False)
    assert git_ops.unpushed_commits(str(work)) == 1                     # rebased, not dropped
    assert not [b for b in _branches(work) if b.startswith("ai/stranded-")]


def test_conflict_branch_return_to_main_skips_the_lfs_smudge(monkeypatch):
    # The exact step that wedged the meetings clone: the return to main after parking the
    # work must never smudge (no LFS credential exists per command) and leaves a clean tree.
    calls = []

    def fake_run_git(cwd, *args, timeout=None, env_extra=None):
        calls.append((args, env_extra))
        return ""
    monkeypatch.setattr(git_ops, "_run_git", fake_run_git)
    res = git_ops._create_conflict_branch("/clone", "https://AUTH@host/x.git", changes=[])
    assert res.success is False and res.conflict_branch.startswith("ai/conflict-")
    moves = [(a, env) for (a, env) in calls if a[0] in ("fetch", "reset", "clean")]
    assert [a[0] for (a, _) in moves] == ["fetch", "reset", "clean"]
    assert all(env == {"GIT_LFS_SKIP_SMUDGE": "1"} for (a, env) in moves if a[0] != "clean"), moves


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_file_written_into_a_hidden_case_still_commits(origin_repo, monkeypatch):
    # Case isolation leaves other cases off disk; a plain `add .` then exits 1 on a file the
    # run wrote there (measured, git 2.54) and would cost the whole commit. It lands instead.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, bare = origin_repo
    for rel in ("vault/cases/a/case-a.md", "vault/cases/b/case-b.md", "vault/cases/b/b-y.md"):
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text("x\n")
    assert git_ops.commit_and_push(str(work), "seed cases").success
    git_ops.set_sparse(str(work), ["/*", "!/vault/cases/*/*", "/vault/cases/*/case-*.md",
                                   "/vault/cases/a/**"])
    assert not (work / "vault/cases/b/b-y.md").exists()
    (work / "vault/cases/b/b-new.md").write_text("written where nothing is\n")
    (work / "vault/cases/a/a-note.md").write_text("in the focused case\n")
    res = git_ops.commit_and_push(str(work), "one run")
    assert res.success
    files = subprocess.run(["git", "-C", str(bare), "ls-tree", "-r", "--name-only", "main"],
                           check=True, capture_output=True, text=True).stdout.split()
    assert {"vault/cases/b/b-new.md", "vault/cases/a/a-note.md", "vault/cases/b/b-y.md"} <= set(files)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_tracked_files_lists_the_index_not_the_disk(origin_repo, monkeypatch):
    # The notes an answer may link are what the publish job builds: every file git tracks below
    # the vault — a case the sparse checkout keeps off the disk included, an untracked file not,
    # and a name git would quote in its plain listing as it is.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    work, _bare = origin_repo
    for rel in ("vault/cases/a/case-a.md", "vault/cases/b/b-y.md", "vault/Über uns.md"):
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text("x\n")
    assert git_ops.commit_and_push(str(work), "seed notes").success
    git_ops.set_sparse(str(work), ["/*", "!/vault/cases/*/*", "/vault/cases/*/case-*.md",
                                   "/vault/cases/a/**"])
    assert not (work / "vault/cases/b/b-y.md").exists()
    (work / "vault" / "not-added.md").write_text("x\n")
    assert set(git_ops.tracked_files(str(work), "vault")) == {
        "vault/cases/a/case-a.md", "vault/cases/b/b-y.md", "vault/Über uns.md"}
    assert {"README.md", "vault/Über uns.md"} <= set(git_ops.tracked_files(str(work)))


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_changes_are_paths_as_on_disk(tmp_path):
    # What a reply's footer is built from. Git's plain listing QUOTES a name with a non-ASCII byte
    # ("vault/\303\234ber Gr\303\266\303\237e.md"), and the quoted form read as a path outside
    # the vault: the note got "outside the vault (not published)" and no link (measured
    # 2026-10-03 in the dnd room). And a rename came out as one line holding both paths. Now:
    # every path as it is on disk, and a rename as its two halves.
    repo = tmp_path / "r"
    (repo / "vault").mkdir(parents=True)
    for name in ("Über Größe.md", "old name.md", "gone.md"):
        (repo / "vault" / name).write_text("x\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    (repo / "vault" / "Über Größe.md").write_text("changed\n")
    (repo / "vault" / "R&D 100%.md").write_text("new\n")
    (repo / "vault" / "Ünï \"quoted\".md").write_text("new\n")
    _git(repo, "mv", "vault/old name.md", "vault/new name.md")
    (repo / "vault" / "gone.md").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "one run")
    changes = {(c["action"], c["path"]) for c in git_ops.get_changed_files(str(repo))}
    assert changes == {
        ("modify", "vault/Über Größe.md"),
        ("create", "vault/R&D 100%.md"),
        ("create", 'vault/Ünï "quoted".md'),
        ("delete", "vault/old name.md"),
        ("create", "vault/new name.md"),
        ("delete", "vault/gone.md"),
    }


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_changed_paths_are_paths_as_on_disk(tmp_path):
    # The same quoting in `git status`: an untracked or modified file with a non-ASCII name came
    # back with its bytes spelled as octal escapes. As on disk now, a rename's destination still.
    repo = tmp_path / "r"
    (repo / "vault").mkdir(parents=True)
    (repo / "vault" / "Größe.md").write_text("x\n")
    (repo / "vault" / "old name.md").write_text("x\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    (repo / "vault" / "Größe.md").write_text("changed\n")
    (repo / "vault" / "Über uns.md").write_text("new\n")
    _git(repo, "mv", "vault/old name.md", "vault/new name.md")
    assert set(git_ops.changed_paths(str(repo))) == {
        "vault/Größe.md", "vault/Über uns.md", "vault/new name.md"}
