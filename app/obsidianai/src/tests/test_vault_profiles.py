"""Hermetic tests for the multi-vault profile loader.

NO network, NO git: only schema validation (the id / quartz-slug regexes),
the YAML loader's duplicate-id / duplicate-room / duplicate-slug rejection,
the mandatory-YAML contract (manamesh dropped the legacy env shim), and
the room/id lookups the bot routes on.
"""
import os
import textwrap
from pathlib import Path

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
            _profile(quartz_render=True, content_subdir="vault", quartz_slug="bad_slug")

    def test_accepts_good_slug(self):
        p = _profile(quartz_render=True, content_subdir="vault", quartz_slug="buddy")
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
              content_subdir: vault
              quartz_slug: buddy
              box_paths: [vault, CLAUDE.md]
            - id: dm_avernus
              display_name: DM Avernus
              matrix_room_id: "!b:matrix.manamesh.org"
              git_url: "https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git"
              worker_vault_path: /data/vaults/dm/work
              index_path: /data/vaults/dm/index
              system_prompt_file: dm_avernus.md
              taxonomy: dnd
              quartz_render: true
              content_subdir: vault
              quartz_slug: avernus-dm
              box_paths: [vault, CLAUDE.md]
        """)
        profiles = load_profiles(f)
        assert [p.id for p in profiles] == ["daily", "dm_avernus"]
        assert profiles[1].taxonomy == "dnd"

    def test_rejects_a_profile_that_names_no_box_paths(self, tmp_path):
        # The worker's container runs no agent since the cutover (ADR-0095, 2026-10-25): a
        # profile with no box_paths would have nowhere to run its agent.
        f = self._write(tmp_path, """
            - id: daily
              display_name: Daily
              git_url: "https://gitlab.manamesh.org/campaigns/obsidianbuddy.git"
              worker_vault_path: /data/vaults/daily/work
              index_path: /data/vaults/daily/index
              system_prompt_file: daily.md
              box_paths: [vault, CLAUDE.md]
            - id: dnd
              display_name: DM Avernus
              git_url: "https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git"
              worker_vault_path: /data/vaults/dnd/work
              index_path: /data/vaults/dnd/index
              system_prompt_file: dm_avernus.md
        """)
        with pytest.raises(ValueError, match=r"\['dnd'\] name no box_paths"):
            load_profiles(f)

    _LANES = """
        - id: avernus
          display_name: Avernus
          git_url: "https://gitlab.manamesh.org/campaigns/descent-into-avernus.git"
          worker_vault_path: /data/vaults/avernus/work
          index_path: /data/vaults/avernus/index
          system_prompt_file: recording_notes.md
          scan_recording_jobs: {scan}
          box_paths: [vault]
        - id: dm_analysis
          display_name: DM Analysis
          git_url: "https://gitlab.manamesh.org/campaigns/avernus-dm-vault.git"
          worker_vault_path: /data/vaults/dm-analysis/work
          index_path: /data/vaults/dm-analysis/index
          system_prompt_file: recording_analysis.md
          scan_recording_jobs: {holder}
          notes_from: {{avernus: {source}}}
          box_paths: [vault/session-analysis]
    """

    def test_notes_from_names_where_a_campaigns_notes_are_queued(self, tmp_path):
        f = self._write(tmp_path, self._LANES.format(scan="true", holder="true", source="avernus"))
        assert load_profiles(f)[1].notes_from == {"avernus": "avernus"}

    @pytest.mark.parametrize("scan, holder, source, match", [
        ("false", "true", "avernus", r"notes_from names no profile the scanner polls \(avernus: avernus\)"),
        ("true", "true", "pirates", r"\(avernus: pirates\)"),
        ("true", "false", "avernus", "names notes_from but the scanner does not poll it"),
    ])
    def test_notes_from_refuses_what_the_scanner_cannot_read(self, tmp_path, scan, holder, source, match):
        f = self._write(tmp_path, self._LANES.format(scan=scan, holder=holder, source=source))
        with pytest.raises(ValueError, match=match):
            load_profiles(f)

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
              content_subdir: vault
              quartz_slug: buddy
            - id: two
              display_name: B
              matrix_room_id: "!b:m"
              git_url: "https://gitlab.manamesh.org/campaigns/y.git"
              worker_vault_path: /w/b
              index_path: /i/b
              system_prompt_file: daily.md
              quartz_render: true
              content_subdir: vault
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


class TestProfileAliasesAndExtras:
    def test_infra_id_aliases(self):
        p = _profile(id="infra")
        assert p.room_alias_localpart() == "obsidianai-infra"
        assert p.space_alias_localpart() == "obsidianai-infra-space"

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
              content_subdir: vault
              quartz_slug: buddy
              read_only_mounts:
                - git_url: "https://gitlab.manamesh.org/manamesh/manamesh.git"
                  local_path: /data/vaults/daily/ro/manamesh-config
                  mount_into: _infra
                  git_token_env: OBSIDIANAI_INFRA_GITLAB_TOKEN
                  sparse_exclude: ["secrets/", ".sops.yaml", "secrets.yaml"]
                  latest_branch: false
              box_paths: [vault, CLAUDE.md]
        """), encoding="utf-8")
        profiles = load_profiles(f)
        assert len(profiles) == 1
        m = profiles[0].read_only_mounts[0]
        assert m.git_token_env == "OBSIDIANAI_INFRA_GITLAB_TOKEN"
        assert m.sparse_exclude == ["secrets/", ".sops.yaml", "secrets.yaml"]
        assert m.latest_branch is False
        # the vault is writable + published; the mount carries the read-only view.
        assert profiles[0].quartz_render is True


class TestContentSubdir:
    """The vault INSIDE the repo (2026-09-04): the agent's cwd, what reply links
    are relative to, where the mounts land — and a rendered profile must name it,
    because the publish job builds vault/ and an agent at the clone root wrote a
    second tree beside it."""

    def test_rendered_profile_requires_content_subdir(self):
        with pytest.raises(ValueError, match="content_subdir"):
            _profile(quartz_render=True, quartz_slug="buddy")

    def test_unrendered_profile_defaults_to_clone_root(self):
        p = _profile()
        assert p.content_subdir == ""
        assert p.agent_cwd == p.worker_vault_path
        assert p.content_rel("vault/a.md") == "vault/a.md"   # nothing to strip

    def test_agent_cwd_and_content_rel(self):
        p = _profile(quartz_render=True, quartz_slug="buddy", content_subdir="/vault/")
        assert p.content_subdir == "vault"                      # slashes trimmed
        assert str(p.agent_cwd) == "/data/vaults/daily/work/vault"
        assert p.content_rel("vault/journal/2026-09-04.md") == "journal/2026-09-04.md"
        assert p.content_rel("quartz.config.yaml") is None      # outside the vault
        assert p.content_rel("vaultx/a.md") is None             # prefix, not a dir

    def test_site_url(self):
        p = _profile(quartz_render=True, quartz_slug="buddy", content_subdir="vault")
        assert p.site_url("https://vault.manamesh.org/") == "https://vault.manamesh.org/buddy"
        assert p.site_url("") == ""                             # no base configured
        assert _profile().site_url("https://vault.manamesh.org") == ""   # publishes no site

    def test_space_url(self):
        p = _profile(quartz_render=True, quartz_slug="buddy", content_subdir="vault")
        space = {"url": "https://sb-x.manamesh.org/", "subdir": "vault"}
        assert p.space_url({p.git_url: space}) == "https://sb-x.manamesh.org"
        assert p.space_url({}) == ""                            # most vaults have no space
        assert p.space_url({"https://gitlab.manamesh.org/other/repo.git": space}) == ""
        # a space whose root is another folder of the repo shows other pages under these paths
        assert p.space_url({p.git_url: {**space, "subdir": ""}}) == ""
        assert p.space_url({p.git_url: {**space, "subdir": "notes"}}) == ""
        assert _profile().space_url({_profile().git_url: {**space, "subdir": ""}}) == "https://sb-x.manamesh.org"

    def test_rejects_dotdot(self):
        with pytest.raises(ValueError):
            _profile(content_subdir="../elsewhere")

    def test_mount_link_lands_in_agent_cwd(self):
        p = _profile(
            quartz_render=True, quartz_slug="buddy", content_subdir="vault",
            read_only_mounts=[{
                "git_url": "https://gitlab.manamesh.org/manamesh/manamesh.git",
                "local_path": "/data/vaults/daily/ro/manamesh-config",
                "mount_into": "_infra",
            }],
        )
        link, exclude = p.mount_link(p.read_only_mounts[0])
        assert str(link) == "/data/vaults/daily/work/vault/_infra"
        assert exclude == "vault/_infra"                        # clone-relative, for .git/info/exclude

    def test_mount_link_at_clone_root_without_subdir(self):
        p = _profile(read_only_mounts=[{
            "git_url": "https://gitlab.manamesh.org/campaigns/x-recordings.git",
            "local_path": "/data/vaults/x/ro/recordings",
            "mount_into": "_recordings",
        }])
        link, exclude = p.mount_link(p.read_only_mounts[0])
        assert str(link) == "/data/vaults/daily/work/_recordings"
        assert exclude == "_recordings"

    def test_mount_link_absolute_is_nobodys_clone(self):
        p = _profile(read_only_mounts=[{
            "git_url": "https://gitlab.manamesh.org/campaigns/x.git",
            "local_path": "/data/x", "mount_into": "/srv/elsewhere",
        }])
        link, exclude = p.mount_link(p.read_only_mounts[0])
        assert str(link) == "/srv/elsewhere" and exclude is None


def test_shipped_profiles_validate_and_rendered_ones_name_their_vault():
    """The config the container mounts must pass the schema — the gate is the only
    place that reads it before the box does."""
    # The flake check runs from the src/ tree alone and hands the config over in
    # OBSIDIANAI_PROFILES_YAML; a bare `pytest tests/` finds it beside src/.
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    assert shipped.is_file(), f"shipped profiles YAML not found at {shipped}"
    profiles = load_profiles(shipped)
    rendered = {p.id: p.content_subdir for p in profiles if p.quartz_render}
    assert rendered == {"daily": "vault", "dnd": "vault", "infra": "vault", "research_de": "vault"}
    headless = {p.id for p in profiles if not p.matrix_presence}
    assert all(p.content_subdir == "" for p in profiles if p.id in headless)


def test_every_declared_space_shows_a_vault_the_assistant_has():
    """SILVERBULLET_SPACES is rendered from the spaces' own declaration and names a vault by its
    repo's address; a profile finds its space by its `git_url` and the folder its notes are in.
    Two spellings of one repo, or a space rooted in another folder, would cost every `edit` link
    without a sound — so each declared space must be found by a chat profile, at an https
    address of its own. The gate hands in the worker unit's own setting (flake.nix,
    `obsidianai-tests`); a bare `pytest tests/` has none to read."""
    import json
    from urllib.parse import urlsplit

    handed = os.environ.get("OBSIDIANAI_SILVERBULLET_SPACES")
    if handed is None:
        pytest.skip("OBSIDIANAI_SILVERBULLET_SPACES is the worker unit's setting; the gate hands it in")
    spaces = json.loads(handed)
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    profiles = load_profiles(shipped)
    for repo, space in spaces.items():
        url = urlsplit(space["url"])
        assert url.scheme == "https" and url.netloc and url.path in ("", "/") and not url.query, \
            f"the space for {repo} is at {space['url']!r}: want https and a hostname of its own"
        found = [p.id for p in profiles if p.quartz_render and p.space_url(spaces) == space["url"].rstrip("/")
                 and p.git_url == repo]
        assert found, (f"no chat profile finds the space declared for {repo} (folder {space.get('subdir')!r}): "
                       "its answers would carry no edit link")
    # the proof vault: the space this was built for is there
    research = next(p for p in profiles if p.id == "research_de")
    assert research.space_url(spaces), "the Research vault's space is not among the declared ones"


def test_every_shipped_profile_names_a_prompt_that_exists():
    """A profile's prompt is read only when its first job runs, so a missing or misspelled
    system_prompt_file passes the schema, lands, and fails the room's first message.
    PROMPTS_DIR is where the worker resolves a relative one (claude/prompt.py)."""
    from claude.prompt import PROMPTS_DIR

    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or Path(__file__).resolve().parents[2] / "config" / "vault-profiles.yaml")
    missing = {p.id: str(p.system_prompt_file) for p in load_profiles(shipped)
               if not (PROMPTS_DIR / p.system_prompt_file).is_file()}
    assert missing == {}
