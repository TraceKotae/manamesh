"""Read-only profile guards in the ask_claude handler.

Import note: ask_claude is a WORKER module that imports worker-only
``vault.context`` / ``vault.entities`` / ``vault.git_ops``. Under the test
path the backend's ``src/vault`` (empty __init__, has only ``indexer``) wins the
``vault`` package name, so those worker submodules aren't importable as
``vault.*`` — the same shadow that makes test_git_ops load by file path. We keep
``vault`` = the backend package (so the backend tests' ``vault.indexer`` still
resolves) and ADD lightweight stand-ins for the three worker submodules ask_claude
needs. The tests monkeypatch the git_ops calls they actually exercise, so the
stand-ins only need to make the import succeed.

Hermetic: no network, no clone, no subprocess (all monkeypatched).
"""
import sys
import types

import pytest

import vault  # noqa: F401 — pin `vault` to the backend pkg; we only ADD submodules


def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


_stub(
    "vault.context",
    build_vault_context=lambda *a, **k: [],
    extract_search_terms_with_claude=lambda *a, **k: {},
    get_recent_notes=lambda *a, **k: [],
)
_stub(
    "vault.entities",
    build_entity_index_from_vault=lambda *a, **k: {},
    format_entity_index=lambda *a, **k: "",
)
_stub(
    "vault.git_ops",
    TOKEN_ENV="OBSIDIANAI_GITLAB_TOKEN",
    add_local_exclude=lambda *a, **k: None,
    check_remote=lambda *a, **k: True,
    commit_and_push=lambda *a, **k: None,
    ensure_vault=lambda *a, **k: None,
    get_changed_files=lambda *a, **k: [],
    has_uncommitted_changes=lambda *a, **k: False,
    pull=lambda *a, **k: None,
)

from handlers import ask_claude  # noqa: E402 — must follow the stub injection
from vault_profiles import VaultProfile  # noqa: E402


def _profile(**overrides):
    base = dict(
        id="infra",
        display_name="Infra",
        matrix_room_id="!r:matrix.manamesh.org",
        git_url="https://gitlab.manamesh.org/manamesh/manamesh.git",
        worker_vault_path="/data/vaults/infra/work",
        index_path="/data/vaults/infra/index",
        system_prompt_file="infra.md",
        read_only=True,
        git_token_env="OBSIDIANAI_INFRA_GITLAB_TOKEN",
        sparse_exclude=["secrets/", "secrets.yaml"],
    )
    base.update(overrides)
    return VaultProfile(**base)


def _writable(**overrides):
    return _profile(
        id="daily", display_name="Daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/w", read_only=False, git_token_env=None,
        sparse_exclude=[], **overrides,
    )


def test_commit_and_push_noop_for_read_only(monkeypatch):
    called = {"huc": False, "cap": False, "reindex": False}
    monkeypatch.setattr(ask_claude, "has_uncommitted_changes",
                        lambda *a, **k: called.__setitem__("huc", True) or True)
    monkeypatch.setattr(ask_claude, "commit_and_push",
                        lambda *a, **k: called.__setitem__("cap", True))

    class FakeClient:
        def trigger_reindex(self, **k):
            called["reindex"] = True

    changes, conflict = ask_claude._commit_and_push(
        "/data/vaults/infra/work", "explain backups", None, FakeClient(), _profile(),
    )
    assert changes == [] and conflict is None
    # The early return fires BEFORE any of these are touched.
    assert called == {"huc": False, "cap": False, "reindex": False}


def test_commit_and_push_inspects_worktree_for_writable(monkeypatch):
    seen = {"huc": False}
    monkeypatch.setattr(ask_claude, "has_uncommitted_changes",
                        lambda *a, **k: seen.__setitem__("huc", True) or False)
    changes, conflict = ask_claude._commit_and_push(
        "/w", "x", None, object(), _writable(),
    )
    assert seen["huc"] is True            # control: writable path is NOT short-circuited
    assert changes == [] and conflict is None


def test_sync_vault_read_only_uses_ensure_vault_with_infra_token(monkeypatch):
    rec = {}
    monkeypatch.setattr(ask_claude, "ensure_vault",
                        lambda url, path, **k: rec.update(url=url, path=path, **k))
    monkeypatch.setattr(ask_claude, "pull",
                        lambda *a, **k: rec.setdefault("pull_called", True))
    out = ask_claude._sync_vault(_profile(), "/data/vaults/infra/work", [], "hi")
    assert out == "hi"
    assert "pull_called" not in rec                         # writable pull NOT used
    # ensure_vault (clone-if-missing) so the first job self-heals a clone the
    # startup mesh race never made — it needs the git_url, not just the path.
    assert rec["url"] == "https://gitlab.manamesh.org/manamesh/manamesh.git"
    assert rec["path"] == "/data/vaults/infra/work"
    assert rec["token_env"] == "OBSIDIANAI_INFRA_GITLAB_TOKEN"
    assert rec["sparse_exclude"] == ("secrets/", "secrets.yaml")


def test_sync_vault_writable_uses_pull(monkeypatch):
    rec = {}
    monkeypatch.setattr(ask_claude, "ensure_vault",
                        lambda *a, **k: rec.setdefault("ensure_called", True))
    monkeypatch.setattr(ask_claude, "pull",
                        lambda path, *a, **k: rec.update(pull_path=path))
    ask_claude._sync_vault(_writable(), "/w", [], "hey")
    assert "ensure_called" not in rec
    assert rec["pull_path"] == "/w"


def test_preflight_uses_infra_token(monkeypatch):
    rec = {}

    def fake_check_remote(path, token_env="OBSIDIANAI_GITLAB_TOKEN"):
        rec["token_env"] = token_env
        return False  # force the "unreachable" bail before any heavy work

    monkeypatch.setattr(ask_claude, "check_remote", fake_check_remote)
    job = {"id": "j1", "type": "ask_claude",
           "payload": {"text": "hi"}, "conversation_id": "c1"}
    with pytest.raises(RuntimeError, match="unreachable"):
        ask_claude.handle_ask_claude(job, object(), object(), _profile())
    assert rec["token_env"] == "OBSIDIANAI_INFRA_GITLAB_TOKEN"


def test_run_claude_code_allowed_tools_read_only(monkeypatch):
    tools = ["Bash(git log*)", "Bash(cat*)", "Read", "Glob", "Grep", "WebSearch"]
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return types.SimpleNamespace(
            stdout='{"type":"result","result":"ok"}\n', stderr="", returncode=0,
        )

    monkeypatch.setattr(ask_claude.subprocess, "run", fake_run)
    config = types.SimpleNamespace(claude_code_path="claude")
    out = ask_claude._run_claude_code(
        "prompt", config, _profile(allowed_tools=tools), "/tmp/fetch.log",
    )
    assert out == "ok"
    cmd = captured["cmd"]
    val = cmd[cmd.index("--allowedTools") + 1]
    assert val == ",".join(tools)
    assert "Edit" not in val and "Write" not in val


def test_sync_vault_refreshes_config_mount_read_only(monkeypatch, tmp_path):
    """A WRITABLE profile with a config read_only_mount (daily + _infra, ADR-0034):
    the mount refreshes via ensure_vault (clone-if-missing) with the
    least-privilege read token + sparse exclusion + single-branch main, and its
    symlink is excluded from the writable vault's git (never committed/published)."""
    calls = []
    monkeypatch.setattr(ask_claude, "ensure_vault",
                        lambda url, path, **k: calls.append((url, path, k)))
    monkeypatch.setattr(ask_claude, "pull", lambda *a, **k: None)
    excludes = []
    monkeypatch.setattr(ask_claude, "add_local_exclude",
                        lambda repo, pat: excludes.append((repo, pat)))

    work = tmp_path / "work"; work.mkdir()
    ro = tmp_path / "ro" / "manamesh-config"
    prof = _profile(
        id="daily", read_only=False, git_token_env=None, sparse_exclude=[],
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path=str(work),
        read_only_mounts=[{
            "git_url": "https://gitlab.manamesh.org/manamesh/manamesh.git",
            "local_path": str(ro),
            "mount_into": "_infra",
            "git_token_env": "OBSIDIANAI_INFRA_GITLAB_TOKEN",
            "sparse_exclude": ["secrets/", ".sops.yaml", "secrets.yaml"],
            "latest_branch": False,
        }],
    )
    ask_claude._sync_vault(prof, str(work), [], "hi")

    assert len(calls) == 1                      # the vault used pull(), only the MOUNT used ensure_vault
    url, path, k = calls[0]
    assert url == "https://gitlab.manamesh.org/manamesh/manamesh.git"
    assert path == str(ro)
    assert k["token_env"] == "OBSIDIANAI_INFRA_GITLAB_TOKEN"
    assert k["sparse_exclude"] == ("secrets/", ".sops.yaml", "secrets.yaml")
    assert k["latest_branch"] is False
    # symlink created AND excluded from the writable vault's git.
    assert (work / "_infra").is_symlink()
    assert (str(work), "_infra") in excludes
