"""Backend skips FTS indexing for read_only profiles (main.build_indexers).

The backend module pulls in fastapi/uvicorn/nio; importorskip keeps this test
from erroring in a venv without the full backend deps (the CI gate has them).
"""
import pytest

from vault_profiles import VaultProfile

main = pytest.importorskip("main")  # backend entrypoint; needs fastapi/uvicorn/nio


def _profile(**overrides):
    base = dict(
        id="daily", display_name="D",
        git_url="https://gitlab.manamesh.org/campaigns/x.git",
        worker_vault_path="/w", index_path="/i", system_prompt_file="daily.md",
    )
    base.update(overrides)
    return VaultProfile(**base)


def test_build_indexers_skips_read_only():
    profiles = [
        _profile(id="daily"),
        _profile(
            id="infra", read_only=True,
            git_token_env="OBSIDIANAI_INFRA_GITLAB_TOKEN",
            sparse_exclude=["secrets/"],
        ),
    ]
    indexers = main.build_indexers(profiles)
    assert "daily" in indexers          # writable profile is indexed
    assert "infra" not in indexers      # read_only profile is skipped
