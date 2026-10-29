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
    assert git_ops.sparse_patterns(["secrets/", ".sops.yaml", "secrets.yaml"]) == [
        "/*", "!/secrets/", "!.sops.yaml", "!secrets.yaml",
    ]


def test_sparse_patterns_anchors_nested_but_not_bare():
    assert git_ops.sparse_patterns(["app/foo/secrets", "bare.txt", "  "]) == [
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
def test_put_back_makes_a_file_what_the_last_commit_holds(tmp_path):
    """The page the worker draws for a run and must not commit ([[research-tree-follows-main]]):
    whatever was done to it — written over, staged, deleted — it is the committed file again,
    and nothing else in the clone is touched."""
    repo = tmp_path / "r"
    (repo / "vault").mkdir(parents=True)
    page, note = repo / "vault" / "tree.md", repo / "vault" / "note.md"
    page.write_text("committed\n")
    note.write_text("n\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    note.write_text("the run's work\n")

    page.write_text("drawn for the run\n")                 # written over
    git_ops.put_back(str(repo), "vault/tree.md")
    assert page.read_text() == "committed\n"
    page.write_text("the agent wrote here\n")              # written over and staged
    _git(repo, "add", "-A")
    git_ops.put_back(str(repo), "vault/tree.md")
    assert page.read_text() == "committed\n"
    page.unlink()                                          # deleted
    git_ops.put_back(str(repo), "vault/tree.md")
    assert page.read_text() == "committed\n"
    assert git_ops.changed_paths(str(repo)) == ["vault/note.md"]   # the run's work is all that is left
    assert note.read_text() == "the run's work\n"


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_put_back_takes_away_a_file_the_last_commit_does_not_hold(tmp_path):
    """A vault whose `main` has no tree page yet: the drawing is not this worker's to add."""
    repo = tmp_path / "r"
    (repo / "vault").mkdir(parents=True)
    (repo / "vault" / "note.md").write_text("n\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    page = repo / "vault" / "tree.md"

    git_ops.put_back(str(repo), "vault/tree.md")           # nothing there: nothing to do
    page.write_text("drawn\n")                             # untracked
    git_ops.put_back(str(repo), "vault/tree.md")
    assert not page.exists()
    page.write_text("drawn\n")                             # and staged
    _git(repo, "add", "-A")
    git_ops.put_back(str(repo), "vault/tree.md")
    assert not page.exists() and git_ops.changed_paths(str(repo)) == []


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_put_back_names_a_fault_instead_of_reading_it_as_no_such_file(tmp_path):
    """Only git's own "the commit holds no such path" takes the file away."""
    not_a_repo = tmp_path / "plain"
    (not_a_repo / "vault").mkdir(parents=True)
    page = not_a_repo / "vault" / "tree.md"
    page.write_text("kept\n")
    with pytest.raises(git_ops.GitError):
        git_ops.put_back(str(not_a_repo), "vault/tree.md")
    assert page.read_text() == "kept\n"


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


# --- no git command downloads LFS content; pull()'s dirty-tree self-heal -----------
# The token rides on the URL a git command is handed, so the download git-lfs starts
# inside a checkout has no credential and the move dies halfway (the 2026-09-06 meetings
# wedge). The skip was carried call site by call site until 2026-10-03; now `_run_git`
# sets it for every command, and the real-LFS tests further down prove what it buys.


def test_every_git_command_runs_with_the_lfs_smudge_skipped(monkeypatch):
    seen = []

    def fake_run(cmd, **kwargs):
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(git_ops.subprocess, "run", fake_run)
    monkeypatch.setenv("GIT_LFS_SKIP_SMUDGE", "0")           # even a unit that says otherwise
    monkeypatch.setenv("OBSIDIANAI_KEPT", "yes")
    git_ops._run_git("/clone", "reset", "--hard", "x")
    git_ops._run_git("/clone", "commit-tree", "t", env_extra={"GIT_AUTHOR_NAME": "ObsidianAI"})
    assert [e["GIT_LFS_SKIP_SMUDGE"] for e in seen] == ["1", "1"]
    assert seen[1]["GIT_AUTHOR_NAME"] == "ObsidianAI"         # what a caller adds is added
    assert seen[0]["OBSIDIANAI_KEPT"] == "yes"                # and the unit's own env is kept


def test_a_failed_git_command_keeps_its_exit_code_and_stdout(monkeypatch):
    # merge-tree answers a conflict with exit 1 and names the files on stdout.
    monkeypatch.setattr(git_ops.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(
        cmd, 1, stdout="tree\0vault/a.md\0\0", stderr="conflict"))
    with pytest.raises(git_ops.GitError) as failed:
        git_ops._run_git("/clone", "merge-tree", "--write-tree")
    assert failed.value.returncode == 1 and failed.value.stdout == "tree\0vault/a.md\0\0"


_TREE_OPS = ("fetch", "merge", "reset", "rebase")   # the ops that touch the worktree/network


def _stub_pull_git(monkeypatch, fail_ff: bool):
    calls = []

    def fake_run_git(cwd, *args, timeout=None, env_extra=None):
        calls.append(args)
        if fail_ff and args[:2] == ("merge", "--ff-only"):
            raise git_ops.GitError(
                "error: The following untracked working tree files would be "
                "overwritten by merge:\n\ttranscripts/x/transcript.txt\nAborting"
            )
        if args[:2] == ("branch", "--show-current"):
            return "main\n"
        if args[:2] == ("rev-list", "--count"):
            return "0\n"
        if args[:2] == ("lfs", "pull"):
            raise git_ops.GitError("git lfs pull https://***@host/x.git failed (rc=2): "
                                   "error: failed to fetch some objects from 'https://***@host/x.git'")
        return ""

    monkeypatch.setattr(git_ops, "_run_git", fake_run_git)
    monkeypatch.setattr(git_ops, "_authed", lambda url, env: "https://AUTH@host/x.git")
    monkeypatch.setattr(git_ops, "_origin_url", lambda p: "https://host/x.git")
    return calls


def test_pull_no_lfs_resets_a_dirty_tree_and_fetches_no_lfs(monkeypatch):
    calls = _stub_pull_git(monkeypatch, fail_ff=True)
    monkeypatch.setattr(git_ops, "_lfs_pull",
                        lambda *a, **k: pytest.fail("lfs pull must be skipped when lfs=False"))

    git_ops.pull("/clone", token_env="OBSIDIANAI_GITLAB_TOKEN", lfs=False)

    assert [a[0] for a in calls if a[0] in _TREE_OPS] == ["fetch", "merge", "reset"]  # ff failed -> reset
    # reset_clean: the hard reset, then the untracked debris swept (2026-09-06)
    assert [a[:2] for a in calls[-2:]] == [("reset", "--hard"), ("clean", "-fd")]


def test_pull_clean_ff_no_reset(monkeypatch):
    calls = _stub_pull_git(monkeypatch, fail_ff=False)
    monkeypatch.setattr(git_ops, "_lfs_pull", lambda *a, **k: None)
    git_ops.pull("/clone", lfs=False)
    assert [a[0] for a in calls if a[0] in _TREE_OPS] == ["fetch", "merge"]   # clean ff -> no reset


def test_pull_with_lfs_fetches_the_lfs_files_after_the_move(monkeypatch):
    calls = _stub_pull_git(monkeypatch, fail_ff=False)
    pulled = []
    monkeypatch.setattr(git_ops, "_lfs_pull", lambda *a, **k: pulled.append(len(calls)))
    git_ops.pull("/clone", lfs=True)
    assert pulled == [len(calls)]     # once, and after the fetch and the merge


def test_an_lfs_fetch_that_fails_is_the_pulls_failure(monkeypatch):
    # It was a warning ("LFS may not be configured yet"), and the vault kept a pointer where a
    # run expects a PDF with nothing said. Now the pull fails by name, scrubbed.
    _stub_pull_git(monkeypatch, fail_ff=False)
    with pytest.raises(git_ops.GitError) as failed:
        git_ops.pull("/clone", lfs=True)
    assert "the files kept in Git LFS could not be fetched" in str(failed.value)
    assert "failed to fetch some objects" in str(failed.value) and "AUTH" not in str(failed.value)


# --- a push that does not land has three answers ---------------------------------
# It lost a race (`! [rejected]`): the work goes on top of the forge's new main and is
# pushed again (2026-10-03, [[obsidianai-push-rebase]]). It cannot go there, or GitLab
# itself refused it (`! [remote rejected]`): ai/conflict-*. It never REACHED GitLab: the
# commit stays on local main for the next call (2026-09-04 — measured live: a message
# that arrived as gitlab went down for a press took the conflict-branch path, whose own
# push failed the same way, and the clone was left parked on the conflict branch with
# the note committed but never pushed).

_LOST_RACE = "! [rejected]        HEAD -> main (fetch first)\nerror: failed to push some refs"
_REFUSED = ("remote: GitLab: You are not allowed to push code to protected branches on this project.\n"
            "To https://gitlab.manamesh.org/campaigns/x.git\n"
            " ! [remote rejected] HEAD -> main (pre-receive hook declined)\n"
            "error: failed to push some refs to 'https://gitlab.manamesh.org/campaigns/x.git'")


def test_is_rejected_tells_a_verdict_from_no_answer():
    assert git_ops._is_rejected(_LOST_RACE)
    assert git_ops._is_rejected("! [remote rejected] HEAD -> main (pre-receive hook declined)")
    assert not git_ops._is_rejected(
        "fatal: unable to access 'https://gitlab.manamesh.org/x.git/': "
        "Failed to connect to gitlab.manamesh.org:443 after 18 ms: Could not connect to server"
    )
    assert not git_ops._is_rejected("error: failed to push some refs to 'x'\nLFS: upload failed")


def test_a_lost_race_is_told_from_gitlabs_own_refusal():
    # Only the first is won by putting the work on top of the new main; a retry of the
    # second would run to its bound every time.
    assert git_ops._lost_race(_LOST_RACE)
    assert git_ops._lost_race("! [rejected]        HEAD -> main (non-fast-forward)")
    assert not git_ops._lost_race(_REFUSED)
    assert git_ops._gitlab_words(_REFUSED) == (
        "GitLab: You are not allowed to push code to protected branches on this project.")
    assert git_ops._gitlab_words(" ! [remote rejected] HEAD -> main (pre-receive hook declined)") == (
        "! [remote rejected] HEAD -> main (pre-receive hook declined)")


def test_short_reason_is_the_last_line_without_the_git_prefix(monkeypatch):
    e = git_ops.GitError(
        "git push https://***@host/x.git HEAD:refs/heads/main failed (rc=128): "
        "fatal: unable to access 'https://host/x.git/': Could not connect to server"
    )
    assert git_ops.short_reason(e) == (
        "fatal: unable to access 'https://host/x.git/': Could not connect to server"
    )
    # It is about to be posted in a room: scrubbed here too, whoever built the message.
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", _TOK)
    leaked = RuntimeError(f"boom\nfatal: unable to access 'https://oauth2:{_TOK}@host/x.git/'")
    assert _TOK not in git_ops.short_reason(leaked)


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


def _someone_else_pushes(other, message, files):
    """Another writer of the vault's main — Obsidian, SilverBullet's worker, a pipeline."""
    for rel, content in files.items():
        target = other / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content)
    _git(other, "add", "-A"); _git(other, "commit", "-q", "-m", message)
    _git(other, "push", "-q", "origin", "main")


def _racing(monkeypatch, other, times):
    """Someone else pushes main again just ahead of each of the worker's first `times`
    pushes to it. Returns the count of pushes to main the worker made."""
    real = git_ops._run_git
    seen = {"pushes": 0}

    def run(cwd, *args, **kw):
        if args[:1] == ("push",) and args[-1] == "HEAD:refs/heads/main":
            seen["pushes"] += 1
            if seen["pushes"] <= times:
                n = seen["pushes"]
                _someone_else_pushes(other, f"someone else {n}", {f"vault/theirs-{n}.md": "theirs\n"})
        return real(cwd, *args, **kw)

    monkeypatch.setattr(git_ops, "_run_git", run)
    return seen


def _clean_on_main(work):
    """The clone as the next job must find it: on main, nothing uncommitted, no rebase or
    merge left half done."""
    return (_current_branch(work) == "main" and git_ops.changed_paths(str(work)) == []
            and not any((work / ".git" / d).exists() for d in ("rebase-merge", "rebase-apply", "MERGE_HEAD")))


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_lost_race_is_put_on_top_of_the_new_main_and_lands(cloned_repo):
    # Until 2026-10-03 this parked the whole run on ai/conflict-* for a human to merge,
    # although nothing conflicted — and a recording job's hours of agent work were run again.
    work, bare, other = cloned_repo
    _someone_else_pushes(other, "someone else", {"vault/theirs.md": "theirs\n"})
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success and res.conflict_branch is None and res.committed
    assert res.rebased == 1
    assert res.message == "Pushed to main, on top of 1 change(s) made elsewhere while I worked"
    assert _bare_log(bare)[:2] == ["AI: mine", "someone else"]   # theirs first, ours on top
    assert res.changes == [{"action": "create", "path": "vault/mine.md"}]   # ours, not theirs
    assert (work / "vault" / "theirs.md").exists() and (work / "vault" / "mine.md").exists()
    assert git_ops.unpushed_commits(str(work)) == 0 and _clean_on_main(work)
    assert _branches(work) == ["main"]


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_real_conflict_still_branches_the_work_off_and_names_the_note(cloned_repo):
    work, bare, other = cloned_repo
    _someone_else_pushes(other, "someone else", {"vault/index.md": "# home (theirs)\n",
                                                 "vault/Über Größe.md": "theirs\n"})
    (work / "vault" / "index.md").write_text("# home (mine)\n")
    (work / "vault" / "Über Größe.md").write_text("mine\n")
    (work / "vault" / "fine.md").write_text("no clash here\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success is False and res.conflict_branch.startswith("ai/conflict-")
    # each path as it is on disk, and in the reply
    assert res.message.startswith(
        "I couldn't push to main: `vault/index.md`, `vault/Über Größe.md` changed there while I worked.")
    assert f"branch `{res.conflict_branch}`" in res.message
    assert "AI: mine" in _bare_log(bare, res.conflict_branch)   # the work is on the forge
    assert _bare_log(bare)[0] == "someone else"                 # main untouched
    assert git_ops.unpushed_commits(str(work)) == 0 and _clean_on_main(work)   # local main == the forge's
    assert (work / "vault" / "index.md").read_text() == "# home (theirs)\n"
    assert not (work / "vault" / "fine.md").exists()
    # the forge holds the branch, so the clone keeps no copy (git_ops.open_conflict_branches)
    assert _branches(work) == ["main"]
    assert git_ops.open_conflict_branches(str(bare), [str(work)]) == ([res.conflict_branch], [])


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_conflict_changes_nothing_in_the_clone(cloned_repo):
    # The rebase is computed in git's object store: a conflict is an answer, not a state the
    # clone is left in — no `rebase --abort` to fail, nothing half-written on disk.
    work, bare, other = cloned_repo
    _someone_else_pushes(other, "someone else", {"vault/index.md": "# home (theirs)\n"})
    (work / "vault" / "index.md").write_text("# home (mine)\n")
    _git(work, "add", "-A"); _git(work, "commit", "-q", "-m", "AI: mine")
    head = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"],
                          check=True, capture_output=True, text=True).stdout
    git_ops._fetch_main(str(work), str(bare))
    with pytest.raises(git_ops._Conflict) as conflict:
        git_ops._rebase_onto_forge(str(work))
    assert conflict.value.paths == ["vault/index.md"]
    assert subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"],
                          check=True, capture_output=True, text=True).stdout == head
    assert (work / "vault" / "index.md").read_text() == "# home (mine)\n" and _clean_on_main(work)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_main_moving_again_before_the_second_push_is_followed(cloned_repo, monkeypatch):
    work, bare, other = cloned_repo
    pushes = _racing(monkeypatch, other, times=2)
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success and res.rebased == 2 and pushes["pushes"] == 3
    assert _bare_log(bare)[:3] == ["AI: mine", "someone else 2", "someone else 1"]
    assert git_ops.unpushed_commits(str(work)) == 0 and _clean_on_main(work)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_main_that_never_stops_moving_branches_the_work_off(cloned_repo, monkeypatch):
    # The bound (Daniel, 2026-10-03: "conflict branch"): the work is on the forge at once,
    # already on top of an almost-current main, and a human merges it.
    work, bare, other = cloned_repo
    pushes = _racing(monkeypatch, other, times=99)
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success is False and res.conflict_branch
    assert pushes["pushes"] == git_ops.MAX_PUSH_REBASES + 1
    assert res.message.startswith("I couldn't push to main: it changed 4 times in a row while I tried.")
    assert _bare_log(bare, res.conflict_branch)[:2] == ["AI: mine", "someone else 3"]
    assert "AI: mine" not in _bare_log(bare)
    assert git_ops.unpushed_commits(str(work)) == 0 and _clean_on_main(work)


def _gitlab_refuses(bare, *, only_main):
    """A pre-receive hook in the forge's seat, speaking GitLab's words for a protected branch."""
    hook = bare / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(
        "#!/bin/sh\n"
        "while read old new ref; do\n"
        + ('  [ "$ref" = refs/heads/main ] || continue\n' if only_main else "")
        + '  echo "GitLab: You are not allowed to push code to protected branches on this project." >&2\n'
        "  exit 1\n"
        "done\n")
    hook.chmod(0o755)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_gitlabs_own_refusal_is_not_retried_and_the_reply_names_it(cloned_repo, monkeypatch):
    work, bare, _ = cloned_repo
    _gitlab_refuses(bare, only_main=True)
    monkeypatch.setattr(git_ops, "_rebase_onto_forge",
                        lambda path: pytest.fail("a refusal by GitLab itself is not a race"))
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success is False and res.conflict_branch
    assert res.message.startswith(
        "GitLab refused my push to main (GitLab: You are not allowed to push code to "
        "protected branches on this project.). I've saved my changes to branch `ai/conflict-")
    assert "AI: mine" in _bare_log(bare, res.conflict_branch)
    assert _clean_on_main(work)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_refusal_of_the_branch_too_keeps_the_commit_and_says_who_refused(cloned_repo):
    # Before, this read "I couldn't reach GitLab" — which GitLab had just disproved.
    work, bare, _ = cloned_repo
    _gitlab_refuses(bare, only_main=False)
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success is False and res.conflict_branch is None
    assert res.message.startswith("GitLab refused to take this (GitLab: You are not allowed")
    assert "committed here and will be pushed with the next request" in res.message
    assert git_ops.unpushed_commits(str(work)) == 1 and _clean_on_main(work)
    assert _branches(work) == ["main"]


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_gitlab_going_away_after_its_refusal_keeps_the_commit(cloned_repo, monkeypatch):
    work, bare, other = cloned_repo
    _someone_else_pushes(other, "someone else", {"vault/theirs.md": "theirs\n"})
    real = git_ops._run_git

    def run(cwd, *args, **kw):
        if args[:1] == ("fetch",):
            raise git_ops.GitError("git fetch failed (rc=128): fatal: unable to access "
                                   "'https://host/x.git/': Could not connect to server")
        return real(cwd, *args, **kw)

    monkeypatch.setattr(git_ops, "_run_git", run)
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success is False and res.conflict_branch is None
    assert res.message.startswith("I couldn't reach GitLab to save this (fatal: unable to access")
    assert git_ops.unpushed_commits(str(work)) == 1 and _clean_on_main(work)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_rebase_that_fails_falls_back_to_the_branch_and_says_why(cloned_repo, monkeypatch):
    # The replacement's own failure signal: if the machinery breaks (a git that words
    # merge-tree differently after a press), the work still reaches the forge, by name.
    work, bare, other = cloned_repo
    _someone_else_pushes(other, "someone else", {"vault/theirs.md": "theirs\n"})

    def broken(path):
        raise git_ops.GitError("git merge-tree failed (rc=129): usage: git merge-tree ...\nfatal: unknown option")

    monkeypatch.setattr(git_ops, "_rebase_onto_forge", broken)
    (work / "vault" / "mine.md").write_text("mine\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success is False and res.conflict_branch
    assert "putting my changes on top of it failed (fatal: unknown option)" in res.message
    assert "AI: mine" in _bare_log(bare, res.conflict_branch) and _clean_on_main(work)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_clone_with_debris_is_not_rebased(cloned_repo, monkeypatch):
    # push_pending at the worker's start can meet a died job's files. `reset --keep` moves
    # only a clean tree, so this keeps the old answer, whose return to main sweeps the debris.
    work, bare, other = cloned_repo
    _unreachable(work)
    (work / "vault" / "mine.md").write_text("mine\n")
    assert git_ops.commit_and_push(str(work), "AI: mine").success is False   # stranded
    _git(work, "remote", "set-url", "origin", str(bare))
    _someone_else_pushes(other, "someone else", {"vault/theirs.md": "theirs\n"})
    (work / "vault" / "debris.md").write_text("a died job's\n")
    monkeypatch.setattr(git_ops, "_rebase_onto_forge",
                        lambda path: pytest.fail("a dirty clone is not moved"))
    res = git_ops.push_pending(str(work))
    assert res.success is False and res.conflict_branch
    assert "holds files that were never committed" in res.message
    assert "AI: mine" in _bare_log(bare, res.conflict_branch)
    assert _clean_on_main(work) and not (work / "vault" / "debris.md").exists()


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_rebased_commit_keeps_its_author_date_and_whole_message(cloned_repo):
    work, bare, other = cloned_repo
    (work / "vault" / "mine.md").write_text("mine\n")
    _git(work, "add", "-A")
    subprocess.run(["git", "-C", str(work), "-c", "user.name=Earlier Run", "commit", "-q",
                    "--date=2026-09-04T07:19:04+02:00", "-m", "AI: first line\n\nsecond paragraph"],
                   check=True, capture_output=True, text=True)
    _someone_else_pushes(other, "someone else", {"vault/theirs.md": "theirs\n"})
    res = git_ops.push_pending(str(work))
    assert res.success and res.rebased == 1 and res.pushed_pending == 1
    landed = subprocess.run(["git", "-C", str(bare), "log", "-1", "--format=%an|%aI|%B", "main"],
                            check=True, capture_output=True, text=True).stdout
    assert landed == "Earlier Run|2026-09-04T07:19:04+02:00|AI: first line\n\nsecond paragraph\n\n"


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_change_main_already_holds_is_not_sent_again(cloned_repo):
    work, bare, other = cloned_repo
    _someone_else_pushes(other, "someone else wrote it too", {"vault/same.md": "same\n"})
    (work / "vault" / "same.md").write_text("same\n")
    res = git_ops.commit_and_push(str(work), "AI: mine")
    assert res.success and res.message == "Nothing left to push: main already holds these changes"
    assert _bare_log(bare)[0] == "someone else wrote it too" and "AI: mine" not in _bare_log(bare)
    assert git_ops.unpushed_commits(str(work)) == 0 and _clean_on_main(work)


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_a_lost_race_in_an_isolated_clone_keeps_the_other_cases_off_the_disk(origin_repo, tmp_path, monkeypatch):
    # The Research clone: only the focused case's files are on the agent's disk. Someone else
    # changes a hidden case and adds a file to it; the run's push is put on top of that, and
    # neither appears on disk.
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    seed, bare = origin_repo
    for rel in ("vault/cases/a/case-a.md", "vault/cases/a/a-note.md",
                "vault/cases/b/case-b.md", "vault/cases/b/b-note.md"):
        (seed / rel).parent.mkdir(parents=True, exist_ok=True)
        (seed / rel).write_text("one\ntwo\nthree\n")
    _git(seed, "add", "-A"); _git(seed, "commit", "-q", "-m", "cases"); _git(seed, "push", "-q", "origin", "main")
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(bare), str(work)], check=True, capture_output=True, text=True)
    _git(work, "config", "user.email", "t@t"); _git(work, "config", "user.name", "t")
    git_ops.set_sparse(str(work), ["/*", "!/vault/cases/*/*", "/vault/cases/*/case-*.md",
                                   "/vault/cases/a/**"])
    assert not (work / "vault/cases/b/b-note.md").exists()
    _someone_else_pushes(seed, "someone else, in case b", {
        "vault/cases/b/b-note.md": "one\ntwo (theirs)\nthree\n", "vault/cases/b/b-new.md": "new\n"})
    (work / "vault/cases/a/a-note.md").write_text("one\ntwo (the run)\nthree\n")
    res = git_ops.commit_and_push(str(work), "AI: in case a")
    assert res.success and res.rebased == 1
    assert _bare_log(bare)[:2] == ["AI: in case a", "someone else, in case b"]
    on_disk = sorted(str(p.relative_to(work / "vault/cases")) for p in (work / "vault/cases").rglob("*.md"))
    assert on_disk == ["a/a-note.md", "a/case-a.md", "b/case-b.md"]
    assert (work / "vault/cases/a/a-note.md").read_text() == "one\ntwo (the run)\nthree\n"
    assert _clean_on_main(work)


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


def test_conflict_branch_return_to_main_resets_and_sweeps(monkeypatch):
    # The exact step that wedged the meetings clone: the return to main after parking the
    # work leaves a clean tree on the forge's main. That it never smudges is `_run_git`'s
    # rule now, for this step as for every other (the tests under "real LFS" below).
    calls = []

    def fake_run_git(cwd, *args, timeout=None, env_extra=None):
        calls.append(args)
        return ""
    monkeypatch.setattr(git_ops, "_run_git", fake_run_git)
    res = git_ops._create_conflict_branch("/clone", "https://AUTH@host/x.git", changes=[])
    assert res.success is False and res.conflict_branch.startswith("ai/conflict-")
    assert [a[0] for a in calls if a[0] in ("fetch", "reset", "clean")] == ["fetch", "reset", "clean"]
    # pushed, the branch is the forge's: back on main, the clone's copy goes before the sweep
    assert calls.index(("checkout", "main")) < calls.index(("branch", "-D", res.conflict_branch)) \
        < [a[0] for a in calls].index("fetch")


@pytest.mark.skipif(not _HAS_GIT, reason="git not installed")
def test_pull_leaves_a_rebase_that_fails_to_the_push(cloned_repo, monkeypatch):
    # A pull that raised from here would stop a recording job before any push, on every
    # retry — the 2026-09-06 shape. The stranded commit stays; the push decides.
    work, bare, other = cloned_repo
    _unreachable(work)
    (work / "vault" / "mine.md").write_text("mine\n")
    git_ops.commit_and_push(str(work), "AI: mine")               # stranded
    _git(work, "remote", "set-url", "origin", str(bare))
    _someone_else_pushes(other, "someone else", {"vault/theirs.md": "theirs\n"})

    def broken(path):
        raise git_ops.GitError("git merge-tree failed (rc=129): fatal: unknown option")

    monkeypatch.setattr(git_ops, "_rebase_onto_forge", broken)
    git_ops.pull(str(work), lfs=False)                           # does not raise
    assert git_ops.unpushed_commits(str(work)) == 1 and _clean_on_main(work)


# --- real LFS: a PDF someone else pushed ------------------------------------------
# Until 2026-10-03 the worker had committed every LFS file of the chat vaults itself, so
# its clones never had to fetch one. The first PDF pushed from Obsidian, or by
# SilverBullet's worker, would have stopped a vault's clone from syncing for good: git-lfs
# downloads inside the checkout, through origin's URL, which carries no token.

_HAS_LFS = _HAS_GIT and subprocess.run(
    ["git", "lfs", "version"], capture_output=True).returncode == 0

# The container's /etc/gitconfig (container.nix `programs.git.lfs.enable`): every clone
# smudges, and a smudge that fails fails the checkout.
_SYSTEM_GITCONFIG = (
    '[filter "lfs"]\n'
    "\tclean = git-lfs clean -- %f\n"
    "\tsmudge = git-lfs smudge -- %f\n"
    "\tprocess = git-lfs filter-process\n"
    "\trequired = true\n"
    "[user]\n\tname = t\n\temail = t@t\n"
)


def _pdf(tag: bytes) -> bytes:
    return b"%PDF-1.7\n" + tag + b"\n" + bytes(range(256)) * 16


def _is_pointer(path) -> bool:
    return path.read_bytes().startswith(b"version https://git-lfs.github.com/spec/v1")


@pytest.fixture
def lfs_vault(tmp_path, monkeypatch):
    """A vault that keeps its PDFs in LFS, another writer of its main, and the worker's
    clone as ensure_vault makes it — with production's handicap. There, origin is the
    clean URL, which GitLab serves no LFS to without a credential, and only the URL a
    command is handed carries the token; here, origin points nowhere and only the URL
    `_authed` returns is the real one. Returns (work, bare, other)."""
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    monkeypatch.delenv("GIT_LFS_SKIP_SMUDGE", raising=False)
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text(_SYSTEM_GITCONFIG)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)],
                   check=True, capture_output=True, text=True)
    real, nowhere = f"file://{bare}", f"file://{tmp_path}/nowhere.git"
    other = tmp_path / "other"
    (other / "vault").mkdir(parents=True)
    _git(other, "init", "-q", "-b", "main")
    _git(other, "lfs", "install", "--local")                 # its pre-push hook uploads
    _git(other, "remote", "add", "origin", real)
    (other / ".gitattributes").write_text("*.pdf filter=lfs diff=lfs merge=lfs -text\n")
    _someone_else_pushes(other, "seed", {"vault/index.md": "# home\n",
                                         "vault/laws/seeded.pdf": _pdf(b"seeded")})
    monkeypatch.setattr(git_ops, "_authed",
                        lambda url, token_env=git_ops.TOKEN_ENV: real if url == nowhere else url)
    work = tmp_path / "work"
    git_ops.ensure_vault(nowhere, str(work))
    return work, bare, other


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_a_fresh_clone_of_an_lfs_vault_holds_its_files(lfs_vault):
    # The clone checks out pointers like every move here; the content comes from the one
    # request that carries the token.
    work, _bare, _other = lfs_vault
    assert (work / "vault" / "laws" / "seeded.pdf").read_bytes() == _pdf(b"seeded")
    assert git_ops.changed_paths(str(work)) == []
    assert git_ops._origin_url(str(work)).endswith("/nowhere.git")   # no working URL on disk


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_with_the_smudge_on_the_same_move_dies(lfs_vault):
    # The control: this fixture really is the wedge. The move pull() makes, run the way it
    # ran before the rule, dies as the meetings clone did on 2026-09-06 — and so does the
    # reset the old code then fell back to.
    work, bare, other = lfs_vault
    _someone_else_pushes(other, "a PDF from Obsidian", {"vault/laws/new.pdf": _pdf(b"new")})
    git_ops._fetch_main(str(work), f"file://{bare}")
    smudging = {"GIT_LFS_SKIP_SMUDGE": "0"}
    for move in (("merge", "--ff-only", git_ops.REMOTE_MAIN), ("reset", "--hard", git_ops.REMOTE_MAIN)):
        with pytest.raises(git_ops.GitError, match="smudge filter lfs failed"):
            git_ops._run_git(str(work), *move, env_extra=smudging)
    assert not (work / "vault" / "laws" / "new.pdf").exists()        # and the clone never advanced


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_pull_takes_a_pdf_someone_else_pushed(lfs_vault):
    work, _bare, other = lfs_vault
    _someone_else_pushes(other, "a PDF from Obsidian", {"vault/laws/new.pdf": _pdf(b"new"),
                                                        "vault/note.md": "beside it\n"})
    git_ops.pull(str(work))
    assert (work / "vault" / "laws" / "new.pdf").read_bytes() == _pdf(b"new")
    assert (work / "vault" / "note.md").read_text() == "beside it\n"
    assert git_ops.changed_paths(str(work)) == [] and _clean_on_main(work)


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_pull_without_lfs_leaves_the_pointer(lfs_vault):
    # The recording vaults: the agent reads markdown, and the campaign's maps stay pointers.
    work, _bare, other = lfs_vault
    _someone_else_pushes(other, "a map", {"vault/laws/map.pdf": _pdf(b"map")})
    git_ops.pull(str(work), lfs=False)
    assert _is_pointer(work / "vault" / "laws" / "map.pdf")
    assert git_ops.changed_paths(str(work)) == []


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_a_pdf_the_forge_cannot_serve_fails_the_pull_by_name(lfs_vault):
    work, bare, other = lfs_vault
    _someone_else_pushes(other, "a PDF", {"vault/laws/gone.pdf": _pdf(b"gone")})
    for obj in (bare / "lfs" / "objects").rglob("*"):
        if obj.is_file() and obj.read_bytes() == _pdf(b"gone"):
            obj.unlink()                                             # the forge lost the object
    with pytest.raises(git_ops.GitError, match="the files kept in Git LFS could not be fetched"):
        git_ops.pull(str(work))
    assert (work / "vault" / "laws" / "seeded.pdf").read_bytes() == _pdf(b"seeded")   # the rest stands


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_a_lost_race_with_pdfs_on_both_sides_lands(lfs_vault, tmp_path):
    # The collision the Research goal expects: a run that filed a PDF, and a PDF dropped into
    # SilverBullet while it ran.
    work, bare, other = lfs_vault
    _someone_else_pushes(other, "a PDF from SilverBullet", {"vault/laws/theirs.pdf": _pdf(b"theirs")})
    (work / "vault" / "laws" / "mine.pdf").write_bytes(_pdf(b"mine"))
    (work / "vault" / "mine.md").write_text("filed mine.pdf\n")
    res = git_ops.commit_and_push(str(work), "AI: filed a law")
    assert res.success and res.rebased == 1 and res.conflict_branch is None
    assert _bare_log(bare)[:2] == ["AI: filed a law", "a PDF from SilverBullet"]
    # The run's own PDF was never rewritten; someone else's is a pointer until the next pull.
    assert (work / "vault" / "laws" / "mine.pdf").read_bytes() == _pdf(b"mine")
    assert _is_pointer(work / "vault" / "laws" / "theirs.pdf")
    assert git_ops.changed_paths(str(work)) == [] and _clean_on_main(work)
    git_ops.pull(str(work))
    assert (work / "vault" / "laws" / "theirs.pdf").read_bytes() == _pdf(b"theirs")
    # And the forge holds both files whole: a second clone gets them.
    fresh = tmp_path / "fresh"
    git_ops.ensure_vault(f"file://{tmp_path}/nowhere.git", str(fresh))
    assert (fresh / "vault" / "laws" / "mine.pdf").read_bytes() == _pdf(b"mine")
    assert (fresh / "vault" / "laws" / "theirs.pdf").read_bytes() == _pdf(b"theirs")


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_a_boxed_runs_pdf_lands_through_lfs(lfs_vault, tmp_path):
    # A run in the agent's box hands its PDF back as bytes, and its landing hashes it through the
    # vault's own filters as `git add` would (land_run, [[obsidianai-rooms-in-parallel]]): the forge
    # holds a pointer and the file whole, and the clone, moved as every move here moves it, holds
    # the pointer until its next pull fetches the file.
    work, bare, _other = lfs_vault
    base = git_ops.head(str(work))
    res, refused = git_ops.land_run(
        str(work), base, {"vault/laws/boxed.pdf": (_pdf(b"boxed"), False)}, [], "AI: a pdf")
    assert res.success and res.committed and refused == []
    shown = subprocess.run(["git", "-C", str(bare), "show", "main:vault/laws/boxed.pdf"],
                           check=True, capture_output=True).stdout
    assert shown.startswith(b"version https://git-lfs.github.com/spec/v1")
    assert _is_pointer(work / "vault" / "laws" / "boxed.pdf")
    assert git_ops.changed_paths(str(work)) == [] and _clean_on_main(work)
    git_ops.pull(str(work))
    assert (work / "vault" / "laws" / "boxed.pdf").read_bytes() == _pdf(b"boxed")
    fresh = tmp_path / "fresh"
    git_ops.ensure_vault(f"file://{tmp_path}/nowhere.git", str(fresh))
    assert (fresh / "vault" / "laws" / "boxed.pdf").read_bytes() == _pdf(b"boxed")


@pytest.mark.skipif(not _HAS_LFS, reason="git-lfs not installed")
def test_the_isolation_that_follows_a_pull_takes_a_hidden_cases_pdf_off_the_disk(lfs_vault):
    # `git lfs pull` writes every LFS file of the tree, a hidden case's included (measured
    # 2026-10-03, git-lfs 3.7.1). The chat run isolates the cases AFTER it syncs
    # (handle_ask_claude), and that is what takes the file off the agent's disk again.
    work, _bare, other = lfs_vault
    _someone_else_pushes(other, "two cases", {
        "vault/cases/a/case-a.md": "a\n", "vault/cases/b/case-b.md": "b\n",
        "vault/cases/b/contract.pdf": _pdf(b"case b's")})
    patterns = ["/*", "!/vault/cases/*/*", "/vault/cases/*/case-*.md", "/vault/cases/a/**"]
    git_ops.pull(str(work))
    git_ops.set_sparse(str(work), patterns)
    assert not (work / "vault" / "cases" / "b" / "contract.pdf").exists()
    _someone_else_pushes(other, "more of case b", {"vault/cases/b/second.pdf": _pdf(b"second")})
    git_ops.pull(str(work))                                           # the pull writes them …
    git_ops.set_sparse(str(work), patterns)                           # … the isolation removes them
    hidden = [p.name for p in (work / "vault" / "cases" / "b").iterdir()]
    assert hidden == ["case-b.md"] and git_ops.changed_paths(str(work)) == []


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
