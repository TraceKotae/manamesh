"""Hermetic tests for the multi-vault profile loader.

NO network, NO git: only schema validation (the id / quartz-slug regexes),
the YAML loader's duplicate-id / duplicate-room / duplicate-slug rejection,
the mandatory-YAML contract (manamesh dropped the legacy env shim), and
the room/id lookups the bot routes on.
"""
import textwrap

import pytest

from vault_profiles import (
    QUARTZ_SLUG_RE,
    VAULT_ID_RE,
    ReadOnlyMount,
    VaultProfile,
    get_profile_by_id,
    get_profile_by_room,
    load_profiles,
)


def _profile(**overrides):
    base = dict(
        id="daily",
        display_name="Daily",
        matrix_room_id="!room0:matrix.manamesh.org",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/data/vaults/daily/work",
        index_path="/data/vaults/daily/index",
        system_prompt_file="daily.md",
    )
    base.update(overrides)
    return VaultProfile(**base)


class TestRegexes:
    def test_vault_id_re(self):
        for good in ("daily", "dm_avernus", "a", "x9_y"):
            assert VAULT_ID_RE.match(good), good
        for bad in ("Daily", "9start", "has-hyphen", "_lead", "has space", ""):
            assert not VAULT_ID_RE.match(bad), bad

    def test_quartz_slug_re(self):
        # Hyphens OK (URL-friendly); underscores NOT.
        for good in ("buddy", "avernus-dm", "a", "x-9"):
            assert QUARTZ_SLUG_RE.match(good), good
        for bad in ("Buddy", "has_underscore", "-lead", "9start", ""):
            assert not QUARTZ_SLUG_RE.match(bad), bad


class TestVaultProfileValidation:
    def test_rejects_bad_id(self):
        with pytest.raises(ValueError):
            _profile(id="Bad-ID")

    def test_rejects_bad_quartz_slug(self):
        with pytest.raises(ValueError):
            _profile(quartz_render=True, quartz_slug="bad_slug")

    def test_accepts_good_slug(self):
        p = _profile(quartz_render=True, quartz_slug="buddy")
        assert p.quartz_slug == "buddy"

    def test_read_only_mount_round_trips(self):
        p = _profile(read_only_mounts=[
            {
                "git_url": "https://gitlab.manamesh.org/campaigns/descent-into-avernus.git",
                "local_path": "/data/vaults/dm/ro/descent",
                "mount_into": "_player",
            }
        ])
        assert len(p.read_only_mounts) == 1
        assert isinstance(p.read_only_mounts[0], ReadOnlyMount)


class TestLoadFromYaml:
    def _write(self, tmp_path, body):
        f = tmp_path / "profiles.yaml"
        f.write_text(textwrap.dedent(body), encoding="utf-8")
        return f

    def test_loads_two_profiles(self, tmp_path):
        f = self._write(tmp_path, """
            - id: daily
              display_name: Daily
              matrix_room_id: "!a:matrix.manamesh.org"
              git_url: "https://gitlab.manamesh.org/campaigns/obsidianbuddy.git"
              worker_vault_path: /data/vaults/daily/work
              index_path: /data/vaults/daily/index
              system_prompt_file: daily.md
              quartz_render: true
              quartz_slug: buddy
            - id: dm_avernus
              display_name: DM Avernus
              matrix_room_id: "!b:matrix.manamesh.org"
              git_url: "https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git"
              worker_vault_path: /data/vaults/dm/work
              index_path: /data/vaults/dm/index
              system_prompt_file: dm_avernus.md
              taxonomy: dnd
              quartz_render: true
              quartz_slug: avernus-dm
        """)
        profiles = load_profiles(f)
        assert [p.id for p in profiles] == ["daily", "dm_avernus"]
        assert profiles[1].taxonomy == "dnd"

    def test_rejects_duplicate_id(self, tmp_path):
        f = self._write(tmp_path, """
            - id: daily
              display_name: A
              matrix_room_id: "!a:m"
              git_url: "https://gitlab.manamesh.org/campaigns/x.git"
              worker_vault_path: /w/a
              index_path: /i/a
              system_prompt_file: daily.md
            - id: daily
              display_name: B
              matrix_room_id: "!b:m"
              git_url: "https://gitlab.manamesh.org/campaigns/y.git"
              worker_vault_path: /w/b
              index_path: /i/b
              system_prompt_file: daily.md
        """)
        with pytest.raises(ValueError, match="duplicate vault profile id"):
            load_profiles(f)

    def test_rejects_duplicate_room(self, tmp_path):
        f = self._write(tmp_path, """
            - id: one
              display_name: A
              matrix_room_id: "!same:m"
              git_url: "https://gitlab.manamesh.org/campaigns/x.git"
              worker_vault_path: /w/a
              index_path: /i/a
              system_prompt_file: daily.md
            - id: two
              display_name: B
              matrix_room_id: "!same:m"
              git_url: "https://gitlab.manamesh.org/campaigns/y.git"
              worker_vault_path: /w/b
              index_path: /i/b
              system_prompt_file: daily.md
        """)
        with pytest.raises(ValueError, match="duplicate matrix_room_id"):
            load_profiles(f)

    def test_rejects_duplicate_slug(self, tmp_path):
        f = self._write(tmp_path, """
            - id: one
              display_name: A
              matrix_room_id: "!a:m"
              git_url: "https://gitlab.manamesh.org/campaigns/x.git"
              worker_vault_path: /w/a
              index_path: /i/a
              system_prompt_file: daily.md
              quartz_render: true
              quartz_slug: buddy
            - id: two
              display_name: B
              matrix_room_id: "!b:m"
              git_url: "https://gitlab.manamesh.org/campaigns/y.git"
              worker_vault_path: /w/b
              index_path: /i/b
              system_prompt_file: daily.md
              quartz_render: true
              quartz_slug: buddy
        """)
        with pytest.raises(ValueError, match="duplicate quartz_slug"):
            load_profiles(f)

    def test_rejects_non_list_top_level(self, tmp_path):
        f = self._write(tmp_path, "id: daily\n")
        with pytest.raises(ValueError, match="must be a list"):
            load_profiles(f)


class TestMandatoryYaml:
    def test_missing_path_raises(self):
        # manamesh dropped the legacy env shim — None must error, not synthesize.
        with pytest.raises(RuntimeError, match="VAULT_PROFILES_PATH"):
            load_profiles(None)

    def test_nonexistent_path_raises(self, tmp_path):
        with pytest.raises(RuntimeError, match="VAULT_PROFILES_PATH"):
            load_profiles(tmp_path / "does-not-exist.yaml")


class TestLookups:
    def test_get_profile_by_room(self):
        a = _profile(id="a", matrix_room_id="!a:m")
        b = _profile(id="b", matrix_room_id="!b:m")
        assert get_profile_by_room([a, b], "!b:m") is b
        assert get_profile_by_room([a, b], "!nope:m") is None

    def test_get_profile_by_id(self):
        a = _profile(id="a", matrix_room_id="!a:m")
        b = _profile(id="b", matrix_room_id="!b:m")
        assert get_profile_by_id([a, b], "a") is a
        assert get_profile_by_id([a, b], "zzz") is None


class TestReadOnlyProfile:
    def test_fields_default(self):
        p = _profile()
        assert p.read_only is False
        assert p.git_token_env is None
        assert p.sparse_exclude == []

    def test_fields_round_trip(self):
        p = _profile(
            read_only=True,
            git_token_env="OBSIDIANAI_INFRA_GITLAB_TOKEN",
            sparse_exclude=["secrets/", ".sops.yaml", "secrets.yaml"],
        )
        assert p.read_only is True
        assert p.git_token_env == "OBSIDIANAI_INFRA_GITLAB_TOKEN"
        assert p.sparse_exclude == ["secrets/", ".sops.yaml", "secrets.yaml"]

    def test_infra_id_aliases(self):
        p = _profile(id="infra")
        assert p.room_alias_localpart() == "obsidianai-infra"
        assert p.space_alias_localpart() == "obsidianai-infra-space"

    def test_rejects_read_only_with_quartz_render(self):
        with pytest.raises(ValueError, match="read_only"):
            _profile(read_only=True, quartz_render=True, quartz_slug="infra")

    def test_rejects_sparse_exclude_dotdot(self):
        with pytest.raises(ValueError, match=r"\.\."):
            _profile(sparse_exclude=["../../etc"])

    def test_rejects_sparse_exclude_empty(self):
        with pytest.raises(ValueError, match="non-empty"):
            _profile(sparse_exclude=[""])

    def test_extra_fields_ignored(self):
        # extra='ignore' lets an image load a profiles YAML carrying fields it
        # doesn't model yet (and vice versa) instead of crashing the whole load.
        p = VaultProfile(
            id="daily", display_name="Daily",
            git_url="https://gitlab.manamesh.org/campaigns/x.git",
            worker_vault_path="/w", index_path="/i", system_prompt_file="daily.md",
            some_future_field="whatever",
        )
        assert not hasattr(p, "some_future_field")


class TestReadOnlyMountConfigFields:
    """The config-mirror fields on ReadOnlyMount (ADR-0034) that let the daily
    vault mount the secret-free manamesh config read-only at _infra/."""

    def _mount(self, **overrides):
        base = dict(
            git_url="https://gitlab.manamesh.org/manamesh/manamesh.git",
            local_path="/data/vaults/daily/ro/manamesh-config",
            mount_into="_infra",
        )
        base.update(overrides)
        return ReadOnlyMount(**base)

    def test_defaults_preserve_book_mount_behavior(self):
        m = self._mount()
        assert m.git_token_env is None          # -> default write token
        assert m.sparse_exclude == []
        assert m.latest_branch is True          # the player book tracks main/develop

    def test_config_mount_round_trips(self):
        m = self._mount(
            git_token_env="OBSIDIANAI_INFRA_GITLAB_TOKEN",
            sparse_exclude=["secrets/", ".sops.yaml", "secrets.yaml"],
            latest_branch=False,
        )
        assert m.git_token_env == "OBSIDIANAI_INFRA_GITLAB_TOKEN"
        assert m.sparse_exclude == ["secrets/", ".sops.yaml", "secrets.yaml"]
        assert m.latest_branch is False

    def test_rejects_sparse_exclude_dotdot(self):
        with pytest.raises(ValueError, match=r"\.\."):
            self._mount(sparse_exclude=["../secrets"])

    def test_rejects_sparse_exclude_empty(self):
        with pytest.raises(ValueError, match="non-empty"):
            self._mount(sparse_exclude=[" "])

    def test_extra_fields_ignored(self):
        m = ReadOnlyMount(
            git_url="https://gitlab.manamesh.org/manamesh/manamesh.git",
            local_path="/x", mount_into="_infra", future_knob="whatever",
        )
        assert not hasattr(m, "future_knob")

    def test_daily_with_config_mount_loads_from_yaml(self, tmp_path):
        f = tmp_path / "profiles.yaml"
        f.write_text(textwrap.dedent("""
            - id: daily
              display_name: Daily
              git_url: "https://gitlab.manamesh.org/campaigns/obsidianbuddy.git"
              worker_vault_path: /data/vaults/daily/work
              index_path: /data/vaults/daily/index
              system_prompt_file: daily.md
              quartz_render: true
              quartz_slug: buddy
              read_only_mounts:
                - git_url: "https://gitlab.manamesh.org/manamesh/manamesh.git"
                  local_path: /data/vaults/daily/ro/manamesh-config
                  mount_into: _infra
                  git_token_env: OBSIDIANAI_INFRA_GITLAB_TOKEN
                  sparse_exclude: ["secrets/", ".sops.yaml", "secrets.yaml"]
                  latest_branch: false
        """), encoding="utf-8")
        profiles = load_profiles(f)
        assert len(profiles) == 1
        m = profiles[0].read_only_mounts[0]
        assert m.git_token_env == "OBSIDIANAI_INFRA_GITLAB_TOKEN"
        assert m.sparse_exclude == ["secrets/", ".sops.yaml", "secrets.yaml"]
        assert m.latest_branch is False
        # daily stays writable + published; the mount carries the read-only view.
        assert profiles[0].read_only is False
        assert profiles[0].quartz_render is True
