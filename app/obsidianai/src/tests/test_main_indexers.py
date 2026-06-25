"""build_indexers makes one FTS indexer per profile (main.build_indexers).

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


def test_build_indexers_one_per_profile():
    profiles = [_profile(id="daily"), _profile(id="dnd"), _profile(id="infra")]
    indexers = main.build_indexers(profiles)
    assert set(indexers) == {"daily", "dnd", "infra"}   # every chat profile gets an indexer
    assert indexers["infra"].vault_id == "infra"


def test_build_indexers_skips_headless_recording_profiles():
    # headless recording vaults (matrix_presence=False) need no FTS index
    profiles = [
        _profile(id="daily"),
        _profile(id="avernus", matrix_presence=False, scan_recording_jobs=True),
    ]
    indexers = main.build_indexers(profiles)
    assert set(indexers) == {"daily"}                   # avernus skipped
