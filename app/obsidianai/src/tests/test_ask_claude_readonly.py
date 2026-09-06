"""ask_claude handler: vault sync, read-only config mounts, and tool curation.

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
    has_unpushed_commits=lambda *a, **k: False,
    pull=lambda *a, **k: None,
    reset_clean=lambda *a, **k: None,
    file_landed_at=lambda *a, **k: None,
)

from claude import runner  # noqa: E402 — the lifted Claude Code runner
from handlers import ask_claude  # noqa: E402 — must follow the stub injection
from vault_profiles import VaultProfile  # noqa: E402


def _profile(**overrides):
    base = dict(
        id="infra",
        display_name="Infra",
        matrix_room_id="!r:matrix.manamesh.org",
        git_url="https://gitlab.manamesh.org/campaigns/manamesh-vault.git",
        worker_vault_path="/data/vaults/infra/work",
        index_path="/data/vaults/infra/index",
        system_prompt_file="infra.md",
    )
    base.update(overrides)
    return VaultProfile(**base)


def _writable(**overrides):
    return _profile(
        id="daily", display_name="Daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/w", **overrides,
    )


def test_commit_and_push_inspects_worktree(monkeypatch):
    seen = {"huc": False}
    monkeypatch.setattr(ask_claude, "has_uncommitted_changes",
                        lambda *a, **k: seen.__setitem__("huc", True) or False)
    changes, conflict = ask_claude._commit_and_push(
        "/w", "x", None, object(), _writable(),
    )
    assert seen["huc"] is True
    assert changes == [] and conflict is None


def test_sync_vault_uses_pull(monkeypatch):
    rec = {}
    monkeypatch.setattr(ask_claude, "ensure_vault",
                        lambda *a, **k: rec.setdefault("ensure_called", True))
    monkeypatch.setattr(ask_claude, "pull",
                        lambda path, *a, **k: rec.update(pull_path=path))
    ask_claude._sync_vault(_writable(), "/w", [], "hey")
    assert rec["pull_path"] == "/w"          # the vault is pulled
    assert "ensure_called" not in rec        # no mounts -> ensure_vault not called


def test_run_claude_code_allowed_tools(monkeypatch):
    # run_claude_code now lives in claude.runner (shared by ask_claude and the
    # recording handlers); the allowed-tools curation is unchanged.
    tools = ["Bash(git log*)", "Bash(cat*)", "Read", "Glob", "Grep", "WebSearch"]
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["timeout"] = kwargs.get("timeout")
        return types.SimpleNamespace(
            stdout='{"type":"result","result":"ok"}\n', stderr="", returncode=0,
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    config = types.SimpleNamespace(claude_code_path="claude")
    out = runner.run_claude_code(
        "prompt", config, _profile(allowed_tools=tools), "/tmp/fetch.log",
    )
    assert out == "ok"
    cmd = captured["cmd"]
    val = cmd[cmd.index("--allowedTools") + 1]
    assert val == ",".join(tools)
    assert "Edit" not in val and "Write" not in val
    assert captured["timeout"] == runner.DEFAULT_CLAUDE_TIMEOUT  # default when unset


def test_run_claude_code_honors_timeout(monkeypatch):
    # The recording handlers pass a multi-hour timeout; verify it reaches subprocess.
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["timeout"] = kwargs.get("timeout")
        return types.SimpleNamespace(
            stdout='{"type":"result","result":"ok"}\n', stderr="", returncode=0,
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    config = types.SimpleNamespace(claude_code_path="claude")
    runner.run_claude_code(
        "prompt", config, _profile(), "/tmp/fetch.log", timeout=14400,
    )
    assert captured["timeout"] == 14400


def test_sync_vault_refreshes_config_mount(monkeypatch, tmp_path):
    """A profile with a config read_only_mount (the _config/_infra mount, ADR-0034):
    the mount refreshes via ensure_vault (clone-if-missing) with the least-privilege
    read token + sparse exclusion + single-branch main, and its symlink is excluded
    from the writable vault's git (never committed/published)."""
    calls = []
    monkeypatch.setattr(ask_claude, "ensure_vault",
                        lambda url, path, **k: calls.append((url, path, k)))
    monkeypatch.setattr(ask_claude, "pull", lambda *a, **k: None)
    excludes = []
    monkeypatch.setattr(ask_claude, "add_local_exclude",
                        lambda repo, pat: excludes.append((repo, pat)))

    work = tmp_path / "work"; (work / "vault").mkdir(parents=True)
    ro = tmp_path / "ro" / "manamesh-config"
    prof = _profile(
        id="daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path=str(work),
        content_subdir="vault",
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
    # symlink created in the AGENT'S cwd (the vault inside the clone) AND
    # excluded from the writable vault's git by its clone-relative path.
    assert (work / "vault" / "_infra").is_symlink()
    assert not (work / "_infra").exists()
    assert (str(work), "vault/_infra") in excludes


# --- the vault inside the clone (2026-09-04): cwd, staging, reply paths ---------


def _vaulted(**overrides):
    base = dict(
        id="daily", display_name="Daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/w", content_subdir="vault",
        quartz_render=True, quartz_slug="buddy",
    )
    base.update(overrides)
    return _profile(**base)


def test_run_claude_code_stands_in_the_vault(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cwd"] = kwargs.get("cwd")
        return types.SimpleNamespace(
            stdout='{"type":"result","result":"ok"}\n', stderr="", returncode=0,
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    config = types.SimpleNamespace(claude_code_path="claude")
    runner.run_claude_code("prompt", config, _vaulted(), "/tmp/fetch.log")
    assert captured["cwd"] == "/w/vault"           # not the clone root
    runner.run_claude_code("prompt", config, _writable(), "/tmp/fetch.log")
    assert captured["cwd"] == "/w"                 # headless shape: unchanged


def test_attachments_are_staged_inside_the_vault(monkeypatch, tmp_path):
    monkeypatch.setattr(ask_claude, "pull", lambda *a, **k: None)
    work = tmp_path / "work"; (work / "vault").mkdir(parents=True)
    incoming = tmp_path / "incoming"; incoming.mkdir()
    (incoming / "stg-1.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(ask_claude.os.path, "join",
                        _join_redirecting("/data/attachments/incoming", str(incoming)))
    prof = _vaulted(worker_vault_path=str(work))
    text = ask_claude._sync_vault(prof, str(work), [{
        "staging_filename": "stg-1.pdf", "original_name": "invoice.pdf",
        "content_type": "application/pdf",
    }], "")
    assert (work / "vault" / "attachments" / "unprocessed" / "invoice.pdf").is_file()
    assert not (work / "attachments").exists()      # nothing beside the vault
    assert "attachments/unprocessed/" in text


def _join_redirecting(fake_root, real_root):
    import os as _os
    real_join = _os.path.join

    def join(*parts):
        if parts and parts[0] == fake_root:
            return real_join(real_root, *parts[1:])
        return real_join(*parts)
    return join


def test_content_change_strips_vault_and_flags_strays():
    prof = _vaulted()
    assert ask_claude._content_change(prof, {"action": "create", "path": "vault/journal/x.md"}) == \
        {"action": "create", "path": "journal/x.md"}
    stray = ask_claude._content_change(prof, {"action": "modify", "path": "quartz.config.ts"})
    assert stray["outside_vault"] is True and stray["path"] == "quartz.config.ts"


def test_commit_and_push_delivers_stranded_commits(monkeypatch):
    """No new edits this turn, but an earlier push GitLab never received left a
    commit behind: the job still pushes, and the reply says what landed."""
    monkeypatch.setattr(ask_claude, "has_uncommitted_changes", lambda *a, **k: False)
    monkeypatch.setattr(ask_claude, "has_unpushed_commits", lambda *a, **k: True)
    monkeypatch.setattr(ask_claude, "commit_and_push", lambda *a, **k: types.SimpleNamespace(
        success=True, pushed_pending=1, committed=False,
        message="Pushed to main, including 1 earlier change(s) an unreachable GitLab had left behind",
        changes=[{"action": "create", "path": "vault/test.md"}],
    ))
    reindexed = {}
    api = types.SimpleNamespace(trigger_reindex=lambda **k: reindexed.setdefault("v", k["vault_id"]))
    changes, note = ask_claude._commit_and_push("/w", "hi", None, api, _vaulted())
    assert changes == [{"action": "create", "path": "test.md"}]
    assert "earlier change" in note and reindexed["v"] == "daily"


def test_commit_and_push_reports_unreachable_gitlab(monkeypatch):
    monkeypatch.setattr(ask_claude, "has_uncommitted_changes", lambda *a, **k: True)
    monkeypatch.setattr(ask_claude, "commit_and_push", lambda *a, **k: types.SimpleNamespace(
        success=False, pushed_pending=0, committed=True, conflict_branch=None,
        message="I couldn't reach GitLab to save this (Could not connect to server). "
                "Your changes are committed here and will be pushed with the next request.",
        changes=[{"action": "create", "path": "vault/test.md"}],
    ))
    api = types.SimpleNamespace(trigger_reindex=lambda **k: pytest.fail("no reindex on a failed push"))
    changes, note = ask_claude._commit_and_push("/w", "hi", None, api, _vaulted())
    assert changes == [{"action": "create", "path": "test.md"}]
    assert note.startswith("I couldn't reach GitLab")
