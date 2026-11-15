"""Multi-vault profile abstraction.

A VaultProfile bundles all the per-vault state: which Matrix room belongs
to it, where the vault repo is, where the local clones live, which system
prompt file to load, which Claude Code knobs to apply, and any read-only
mirror mounts (used by the DM creative assistant to read the player-facing
campaign vault).

The list of profiles is loaded from a YAML file (path given by env var
`VAULT_PROFILES_PATH`), which is mandatory on manamesh. Both the backend
process and the worker process load the same YAML file, so they always
agree on the profile set.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VAULT_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
QUARTZ_SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")

# A room alias localpart is the part between the leading '#' and the ':server'
# (e.g. in '#obsidianai-daily:matrix.manamesh.org' the localpart is
# 'obsidianai-daily'). Synapse accepts a fairly broad grammar, but we derive
# ours from VAULT_ID_RE (lowercase ascii + underscore) plus a fixed prefix and
# suffix, so the result is always a conservative, legal localpart. This regex
# is the guard for that derived value.
ALIAS_LOCALPART_RE = re.compile(r"^[a-z0-9._=/+-]+$")

# Prefix for the bot-provisioned orchestrator room / Space aliases. The
# orchestrator room for vault `daily` is `#obsidianai-daily:<server>` and its
# Space is `#obsidianai-daily-space:<server>`.
ALIAS_PREFIX = "obsidianai-"
ALIAS_SPACE_SUFFIX = "-space"


def repository_key(git_url: str) -> str:
    """A repository's URL as one key: GitLab's paths are case-blind, and a trailing slash or
    `.git` names the same repository."""
    key = git_url.strip().lower().rstrip("/")
    return key.removesuffix(".git").rstrip("/")


def _check_sparse_exclude(v: list[str]) -> list[str]:
    """Validate sparse-exclude entries: non-empty, no '..' traversal (the
    worktree must never be escaped). Shared by VaultProfile and ReadOnlyMount."""
    for entry in v:
        if not entry or not entry.strip():
            raise ValueError("sparse_exclude entries must be non-empty")
        if any(part == ".." for part in entry.split("/")):
            raise ValueError(
                f"sparse_exclude entry {entry!r} must not contain '..' "
                f"(no path traversal outside the worktree)"
            )
    return v


class ReadOnlyMount(BaseModel):
    """A read-only mirror of another git repository, mounted into the writable
    vault as a symlink so the agent READS it as part of its cwd without ever
    writing it. Two uses:

    - the DM bot reads the player-facing campaign vault (descent-into-avernus);
    - the daily bot reads the secret-free manamesh config mirror (ADR-0034) to
      proactively cross-reference how the estate is configured.

    The mount clone lives at `local_path` (OUTSIDE the writable vault, so it
    survives the vault's git status/clean), symlinked in at `mount_into`. That
    symlink is added to the writable clone's .git/info/exclude, so it is never
    committed, pushed, or Quartz-published — independent of the upstream repo's
    tracked .gitignore.
    """

    # Forward/backward-compatible (a sibling image must not crash on a mount
    # field it doesn't model yet) — matches VaultProfile.
    model_config = ConfigDict(extra="ignore")

    git_url: str
    local_path: Path
    # Where the symlink lands, relative to the AGENT'S working directory
    # (VaultProfile.agent_cwd — the clone root, or content_subdir under it), so a
    # prompt's `_player/` / `_infra/` resolves from where the agent stands. The
    # worker excludes the link from the clone's git by its clone-relative path
    # (VaultProfile.mount_link), so it is never committed, pushed or published.
    mount_into: Path
    # NAMES the env var holding this mirror's git token (not the value); None ->
    # the default OBSIDIANAI_GITLAB_TOKEN. Lets a mount use a separate,
    # least-privilege read token (e.g. OBSIDIANAI_INFRA_GITLAB_TOKEN).
    git_token_env: str | None = None
    # Non-cone sparse-checkout excludes (+ scrub) — keeps secret files out of a
    # config mirror's worktree (same mechanism as VaultProfile.sparse_exclude).
    sparse_exclude: list[str] = Field(default_factory=list)
    # True: track whichever of main/develop is freshest (the player book is
    # edited on develop). False: single-branch main (the config mirror).
    latest_branch: bool = True

    @field_validator("sparse_exclude")
    @classmethod
    def _validate_sparse_exclude(cls, v: list[str]) -> list[str]:
        return _check_sparse_exclude(v)


class VaultProfile(BaseModel):
    """Per-vault state. The list of profiles is the only multi-vault
    knob the rest of the codebase needs to read.

    Field reference:

    - id: stable slug used as the vault_id column value and as a path
      component. Must match VAULT_ID_RE (lowercase ascii, snake_case,
      starts with a letter, max 32 chars).
    - display_name: human-readable name for log lines and bot replies.
    - matrix_room_id: the Matrix room this profile is bound to. Strict
      1:1 — the bot routes incoming events by room_id to the matching
      profile. Two profiles cannot share a room.
      OPTIONAL: the bot self-provisions its orchestrator room on startup
      (see bot/bootstrap.ensure_orchestrator_rooms) and fills this field
      in-memory from the resolved alias. When it is set (either pinned in
      the YAML or filled at runtime) the room routing works identically;
      the only requirement is that it is populated before the sync loop
      begins, which the bootstrap guarantees.
    - git_url: writable vault repo URL — a CLEAN https URL with NO embedded
      token (e.g. https://gitlab.manamesh.org/campaigns/obsidianbuddy.git).
      The GitLab write token is injected at runtime from OBSIDIANAI_GITLAB_TOKEN
      (see worker/vault/git_ops.py), never stored in the URL or this YAML.
    - worker_vault_path: full clone the worker uses as Claude Code's
      cwd. Per-profile so the daily and DM vaults don't collide.
    - index_path: shallow clone the bee1 backend uses to populate the
      FTS5 vault_index. Per-profile.
    - system_prompt_file: path to the per-profile system prompt
      markdown file. Relative paths are resolved against the worker's
      prompts directory (bee1/worker/claude/prompts/). Absolute paths
      pass through.
    - taxonomy: "freeform" (default) keeps the existing daily-bot
      behavior. "dnd" enables phase 3 features (entity-index injection,
      content/<Category>/ structure awareness).
    - content_subdir: the vault INSIDE the repo — the subdirectory the agent
      works in (its cwd), stages attachments into, indexes and links from.
      "" (default) = the clone root. The chat vaults set "vault": their repos
      keep the publish stub, the Quartz theme and the pipeline queues at the
      root and the notes under vault/, which is what the publish job builds —
      an agent standing at the root wrote a second tree beside it (the
      2026-09-04 double tree). Required whenever quartz_render is true.
    - read_only_mounts: list of read-only mirrors (another repo) symlinked
      into the agent's working directory at mount_into, so the agent reads
      them as part of its cwd without writing them (e.g. the dnd player book
      at _player/, or the manamesh config at _config/ / _infra/). Each
      ReadOnlyMount carries its own git_token_env / sparse_exclude /
      latest_branch.
    - tools: the Claude Code tools this vault's runs are offered, by name
      (the CLI's --tools). Empty, the default, offers none; each shipped
      profile's set is Daniel's, pinned in tests/test_runner_tools.py.
    - max_turns / model / effort: per-profile overrides of the global
      Claude Code defaults. None means "use the global default", which
      keeps the daily profile on opus / max / 500 turns. No shipped profile
      sets max_turns: the default is a loop catcher, not a budget
      ([[obsidianai-long-runs]]).
    - quartz_render: whether this vault publishes to a Quartz site.
    - quartz_slug: URL path component for the Quartz site (e.g. "buddy"
      serves at /buddy/). Also the subdirectory name under the sites
      base path. Must be set when quartz_render is true. Hyphens allowed
      (URL-friendly), distinct from vault ID regex which uses underscores.
    - git_token_env: NAMES the env var holding this vault's git WRITE
      token; None means the default OBSIDIANAI_GITLAB_TOKEN. The agentic
      recording-notes content vaults use OBSIDIANAI_CAMPAIGNS_TOKEN.
    - matrix_presence: False for a headless, job-only vault (no orchestrator
      room/Space, excluded from the room-completeness check). True (default)
      for the chat vaults.
    - scan_recording_jobs: True if the worker's recording scanner polls this
      repo's recording-jobs/pending/ queue (the ADR-0038 git-as-queue trigger).
    - notes_from: campaign -> the id of the scanned profile whose repository holds that
      campaign's notes. The scanner holds an analysis job-file of this profile while its
      session's notes job-file is still in that repository's queue, at most a day, then hands
      the job the title of the session note carrying its recording_id (worker/recording_scan.py;
      ADR-0038's amendment of 2026-11-15, [[dm-analysis-filenames]]). Only dm_analysis sets it.
    - construction_tree: a note, relative to the agent's cwd, that the worker draws
      whole before every run, from the case folders and the forks' and cases' frontmatter
      (worker/vault/tree.py), and never commits: silverbullet-sync commits the page, and
      its list of vaults names the same note (worker/vault/cases.py). None, the default,
      draws nothing; only research_de sets it (Daniel, 2026-09-25).
    - isolate_cases: the agent's clone is a sparse checkout holding every case's main note
      but only the case marked `focus: true` whole; the other cases' files stay in git and
      off the agent's disk, so no search, read or context block reaches them by accident
      (worker/vault/cases.py isolation_patterns). Only research_de sets it.
    - box_paths: a profile that names paths runs its agent in the agent's box (ADR-0095): a small
      VM of its own per run, handed a copy of the vault, whose copy comes back as data — and of it
      only regular files under these paths, relative to the repository's root, are committed
      (worker/claude/handback.py; ADR-0095 §6: the chat rooms' `vault` and the root `CLAUDE.md`, a
      headless lane the roots its handler writes, which its handler holds it inside). Every
      profile the service loads names it — `load_profiles` refuses one that does not, since the
      worker's container runs no agent after the cutover (2026-10-25): research_de first (Daniel,
      2026-10-24: *"research first, sure. Other rooms folow"*), the headless lanes next, then the
      other chat rooms ([[obsidianai-headless-in-boxes]], [[obsidianai-box-cutover]]).
    - todoist: the room's box reaches Todoist through the gateway (ADR-0095 §4): each of its runs gets
      a Todoist stand-in besides its own, which opens the three calls the `todoist` command makes and
      nothing else (app/obsidianai-gateway). Only daily sets it; read by the box's launcher, through
      the profile list the flake renders (hosts/msa2/obsidianai-box/render_profiles.py), never by the
      worker.
    """

    # Forward/backward-compatible: an image must not crash loading a profiles
    # YAML that carries fields it doesn't model yet (and vice versa).
    model_config = ConfigDict(extra="ignore")

    id: str
    display_name: str
    matrix_room_id: str | None = None
    git_url: str
    worker_vault_path: Path
    index_path: Path
    system_prompt_file: Path
    taxonomy: Literal["freeform", "dnd"] = "freeform"
    read_only_mounts: list[ReadOnlyMount] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    max_turns: int | None = None
    model: str | None = None
    effort: str | None = None
    quartz_render: bool = False
    quartz_slug: str | None = None
    matrix_space_id: str | None = None  # Space to add ephemeral rooms to
    # NAMES the env var holding this vault's git WRITE token (not the value);
    # None -> the default OBSIDIANAI_GITLAB_TOKEN. The agentic recording-notes
    # content vaults pass OBSIDIANAI_CAMPAIGNS_TOKEN. Mirrors ReadOnlyMount.
    git_token_env: str | None = None
    # False: a headless, job-only vault — the bot does NOT provision an
    # orchestrator room/Space for it (no Matrix presence), and the
    # "all profiles have a room" completeness check excludes it. The agentic
    # recording-notes content vaults set this; chat vaults (daily/dnd/infra)
    # keep the default True.
    matrix_presence: bool = True
    # True: the worker's recording scanner polls this repo's
    # recording-jobs/pending/ queue (the git-as-queue trigger, ADR-0038) and
    # enqueues recording_notes / recording_analysis jobs.
    scan_recording_jobs: bool = False
    # Where each campaign's notes are queued, so its analysis waits for them (docstring above).
    notes_from: dict[str, str] = Field(default_factory=dict)
    # The vault inside the repo (docstring above): the agent's cwd relative to
    # worker_vault_path. "" = the clone root (the headless recording lanes, whose
    # handlers spell vault/ themselves).
    content_subdir: str = ""
    # A note the worker draws for a run and never commits (docstring above; worker/vault/tree.py).
    construction_tree: str | None = None
    # Only the focused case's files on the agent's disk (docstring above).
    isolate_cases: bool = False
    # The agent's box, and what of its copy is committed (docstring above).
    box_paths: list[str] = Field(default_factory=list)
    # The box's run reaches Todoist through the gateway (docstring above).
    todoist: bool = False

    @model_validator(mode="before")
    @classmethod
    def _refuse_allowed_tools(cls, data):
        # `allowed_tools` fed the CLI's --allowedTools, which restricts nothing under
        # the runner's bypassPermissions; extra="ignore" would drop the key silently
        # and leave the profile with no tools, so a file that still says it is refused.
        if isinstance(data, dict) and "allowed_tools" in data:
            raise ValueError(
                f"profile {data.get('id')!r}: allowed_tools is retired — name the "
                "offered tools under `tools` ([[obsidianai-lane-tools]])"
            )
        return data

    @field_validator("content_subdir")
    @classmethod
    def _validate_content_subdir(cls, v: str) -> str:
        v = (v or "").strip().strip("/")
        if v and (".." in v.split("/") or v.startswith("/")):
            raise ValueError(f"content_subdir {v!r} must be a relative path inside the clone")
        return v

    @field_validator("box_paths")
    @classmethod
    def _validate_box_paths(cls, v: list[str]) -> list[str]:
        out = []
        for raw in v:
            path = (raw or "").strip().strip("/")
            parts = path.split("/")
            if not path or raw.strip().startswith("/") or ".." in parts or any(
                    part in (".git", ".claude", ".obsidian", ".mcp.json") for part in parts):
                raise ValueError(f"box_paths entry {raw!r} must be a plain path relative to the repository")
            out.append(path)
        return out

    @field_validator("construction_tree")
    @classmethod
    def _validate_construction_tree(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v.endswith(".md") or v.startswith("/") or ".." in v.split("/"):
            raise ValueError(
                f"construction_tree {v!r} must be a .md note relative to the agent's cwd"
            )
        return v

    @model_validator(mode="after")
    def _rendered_vault_needs_content_subdir(self):
        # The publish job builds vault/ (ci/recording-pipeline.yml): a rendered
        # profile whose agent stands at the clone root writes beside the published
        # tree, not into it.
        if self.quartz_render and not self.content_subdir:
            raise ValueError(
                f"profile {self.id!r}: quartz_render is true but content_subdir is "
                "unset — the agent would work at the repo root, beside the vault/ "
                "tree the publish job builds"
            )
        return self

    @property
    def agent_cwd(self) -> Path:
        """Where the agent stands: the clone root, or content_subdir under it."""
        if self.content_subdir:
            return self.worker_vault_path / self.content_subdir
        return self.worker_vault_path

    @property
    def repository(self) -> str:
        """The repository this profile writes, one key for every profile that names it: daily and
        the briefing write obsidianbuddy, dnd and the DM analysis avernus-dm-vault. A run holds
        it from start to end (ADR-0095 §7: one run at a time per repository)."""
        return repository_key(self.git_url)

    def content_rel(self, repo_rel: str) -> str | None:
        """A clone-relative path as the agent (and the published site) sees it —
        relative to content_subdir; None when the path lies outside it."""
        if not self.content_subdir:
            return repo_rel
        prefix = self.content_subdir + "/"
        if repo_rel.startswith(prefix):
            return repo_rel[len(prefix):]
        return None

    def site_url(self, base_url: str) -> str:
        """This vault's published site under `base_url` (QUARTZ_BASE_URL), without a
        trailing slash — "" for a vault that publishes none, or with no base set."""
        if base_url and self.quartz_render and self.quartz_slug:
            return f"{base_url.rstrip('/')}/{self.quartz_slug}"
        return ""

    def space_url(self, spaces: dict[str, dict[str, str]]) -> str:
        """The SilverBullet space that shows this vault's notes, without a trailing slash —
        "" for a vault that has none. `spaces` is the SILVERBULLET_SPACES setting: the
        synced spaces by the address of the vault repo each shows, rendered at build time
        from the spaces' own declaration (hosts/msa2/silverbullet-users.nix), so no file
        of this program names a space. A space's root is one folder of that repo; when
        that is not the folder this profile's notes are in, a path here would be another
        page there, and the answer is "" — the gate holds that this never happens
        (tests/test_vault_profiles.py)."""
        space = spaces.get(self.git_url) or {}
        if space.get("url") and space.get("subdir", "") == self.content_subdir:
            return space["url"].rstrip("/")
        return ""

    def mount_link(self, mount: ReadOnlyMount) -> tuple[Path, str | None]:
        """(absolute symlink path, clone-relative exclude pattern) for a mount.
        The link sits in the agent's cwd; the exclude pattern is what keeps it
        out of `git add .` (None for an absolute mount_into, which is nobody's
        clone)."""
        if mount.mount_into.is_absolute():
            return mount.mount_into, None
        link = self.agent_cwd / mount.mount_into
        rel = link.relative_to(self.worker_vault_path)
        return link, str(rel)

    @field_validator("id")
    @classmethod
    def _validate_id(cls, v: str) -> str:
        if not VAULT_ID_RE.match(v):
            raise ValueError(
                f"vault id {v!r} must match {VAULT_ID_RE.pattern} "
                f"(lowercase ascii, starts with letter, snake_case, max 32 chars)"
            )
        return v

    @field_validator("quartz_slug")
    @classmethod
    def _validate_quartz_slug(cls, v: str | None) -> str | None:
        if v is not None and not QUARTZ_SLUG_RE.match(v):
            raise ValueError(
                f"quartz_slug {v!r} must match {QUARTZ_SLUG_RE.pattern} "
                f"(lowercase ascii, starts with letter, hyphens ok, max 32 chars)"
            )
        return v

    # --- Self-provisioned alias derivation ---
    #
    # The bot owns its two orchestrator-side rooms (the orchestrator room and
    # its Space) and addresses them by a *stable* alias derived from the
    # profile id, so a second boot resolves the same alias and reuses the same
    # room (idempotency). Because `id` is already constrained to VAULT_ID_RE
    # (lowercase ascii, snake_case), the derived localpart is always legal; we
    # assert that with ALIAS_LOCALPART_RE so a future loosening of VAULT_ID_RE
    # can't silently produce an illegal alias.

    def room_alias_localpart(self) -> str:
        """Stable alias localpart for this profile's orchestrator room,
        e.g. 'obsidianai-daily'. Does NOT include the leading '#' or the
        ':server' suffix (matrix-nio's room_create `alias` kwarg wants the
        localpart only)."""
        return _validate_alias_localpart(f"{ALIAS_PREFIX}{self.id}")

    def space_alias_localpart(self) -> str:
        """Stable alias localpart for this profile's Space,
        e.g. 'obsidianai-daily-space'."""
        return _validate_alias_localpart(
            f"{ALIAS_PREFIX}{self.id}{ALIAS_SPACE_SUFFIX}"
        )

    def room_alias(self, server_name: str) -> str:
        """Full room alias including '#' and ':server',
        e.g. '#obsidianai-daily:matrix.manamesh.org'."""
        return f"#{self.room_alias_localpart()}:{server_name}"

    def space_alias(self, server_name: str) -> str:
        """Full Space alias, e.g. '#obsidianai-daily-space:matrix.manamesh.org'."""
        return f"#{self.space_alias_localpart()}:{server_name}"


def _validate_alias_localpart(localpart: str) -> str:
    """Assert a derived alias localpart is legal, then return it. Raises
    ValueError otherwise. Pure + cheap so callers (the alias-derivation
    methods) can call it on every access without caching."""
    if not ALIAS_LOCALPART_RE.match(localpart):
        raise ValueError(
            f"derived alias localpart {localpart!r} is not a legal Matrix "
            f"alias localpart (must match {ALIAS_LOCALPART_RE.pattern})"
        )
    return localpart


def load_profiles(yaml_path: Path | str | None) -> list[VaultProfile]:
    """Load vault profiles from the YAML file at `yaml_path` (mandatory).

    `yaml_path` must point to a YAML file that lists all profiles
    explicitly. Raises RuntimeError if it is unset/missing, or ValueError
    if the YAML is malformed or has duplicate IDs / rooms / slugs.
    """
    if yaml_path is None or not Path(yaml_path).exists():
        raise RuntimeError(
            f"vault profiles YAML not found (VAULT_PROFILES_PATH={yaml_path!r}); "
            "set VAULT_PROFILES_PATH to a readable YAML file"
        )
    return _load_from_yaml(Path(yaml_path))


def _load_from_yaml(path: Path) -> list[VaultProfile]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(
            f"vault profiles YAML at {path} must be a list at the top level"
        )
    profiles = [VaultProfile(**entry) for entry in raw]
    seen_ids: set[str] = set()
    seen_rooms: set[str] = set()
    seen_slugs: set[str] = set()
    seen_clones: dict[str, str] = {}
    for p in profiles:
        if p.id in seen_ids:
            raise ValueError(f"duplicate vault profile id: {p.id!r}")
        # A clone is one profile's: a run holds its profile's repository (ADR-0095 §7), and that
        # covers the clone only while no other profile works in it — under another repository's hold.
        clone = str(p.worker_vault_path)
        if clone in seen_clones:
            raise ValueError(
                f"profiles {seen_clones[clone]!r} and {p.id!r} name one clone {clone!r}: "
                "each profile works in a clone of its own"
            )
        seen_clones[clone] = p.id
        # matrix_room_id is optional (the bot self-provisions and fills it at
        # runtime). Only pinned, non-None values are checked for the strict
        # 1:1 binding — two profiles still cannot share an explicit room. The
        # derived aliases are unique by construction (prefix + unique id), so
        # bootstrap-provisioned rooms never collide.
        if p.matrix_room_id is not None:
            if p.matrix_room_id in seen_rooms:
                raise ValueError(
                    f"duplicate matrix_room_id {p.matrix_room_id!r} "
                    f"(profiles must have a strict 1:1 room binding)"
                )
            seen_rooms.add(p.matrix_room_id)
        if p.quartz_slug and p.quartz_slug in seen_slugs:
            raise ValueError(
                f"duplicate quartz_slug {p.quartz_slug!r} "
                f"(each Quartz site needs a unique URL path)"
            )
        seen_ids.add(p.id)
        if p.quartz_slug:
            seen_slugs.add(p.quartz_slug)
    # Every run of the assistant's agent happens in the agent's box (ADR-0095; the cutover of
    # 2026-10-25): a profile that names no box_paths would have no way to run it, since the
    # worker's container runs none — refused here, where every profile the service loads passes.
    unboxed = [p.id for p in profiles if not p.box_paths]
    if unboxed:
        raise ValueError(
            f"profiles {unboxed} name no box_paths: every agent run happens in the agent's box "
            "(ADR-0095), and the worker's container runs none"
        )
    # A held analysis is read against another profile's scan clone (worker/recording_scan.py): the
    # holding profile is one the scanner polls, and each campaign names one it polls too — refused
    # here, where a name that resolves nowhere would otherwise be met as a scan error every cycle.
    scanned = {p.id for p in profiles if p.scan_recording_jobs}
    for p in profiles:
        if p.notes_from and not p.scan_recording_jobs:
            raise ValueError(f"profile {p.id!r} names notes_from but the scanner does not poll it")
        unknown = sorted(f"{c}: {pid}" for c, pid in p.notes_from.items() if pid not in scanned)
        if unknown:
            raise ValueError(
                f"profile {p.id!r}: notes_from names no profile the scanner polls ({', '.join(unknown)})"
            )
    if not profiles:
        raise ValueError(
            f"vault profiles YAML at {path} is empty — at least one profile required"
        )
    return profiles


def get_profile_by_room(
    profiles: list[VaultProfile], room_id: str
) -> VaultProfile | None:
    """Look up a profile by its bound Matrix room ID. Returns None if no
    profile owns that room — the bot uses this to silently drop events
    from rooms it isn't configured for."""
    for p in profiles:
        if p.matrix_room_id == room_id:
            return p
    return None


def get_profile_by_id(
    profiles: list[VaultProfile], vault_id: str
) -> VaultProfile | None:
    """Look up a profile by its id. Returns None if not found — used by
    the worker to resolve a profile from a job's vault_id field, and by
    the API router to resolve a profile when sending bot replies."""
    for p in profiles:
        if p.id == vault_id:
            return p
    return None
