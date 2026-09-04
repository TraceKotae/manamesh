import asyncio
import logging
import os
import re

from db.database import Database

logger = logging.getLogger(__name__)

_TOKEN_ENV = "OBSIDIANAI_GITLAB_TOKEN"
_CRED_RE = re.compile(r"(https?://)[^@/]+:[^@/]+@")


def _authed(url: str) -> str:
    """Embed the GitLab token as oauth2 userinfo so the FTS5 index clone/pull can
    read the PRIVATE campaign repos. Without the token the clean URL passes
    through. Mirrors worker/vault/git_ops._authed; origin is reset to the clean
    URL after clone so the token never persists in .git/config."""
    token = os.environ.get(_TOKEN_ENV, "")
    if token and url.startswith("https://"):
        return url.replace("https://", f"https://oauth2:{token}@", 1)
    return url


def _scrub(message: str) -> str:
    """Strip embedded oauth2 credentials from git output (the git_ops pattern)."""
    return _CRED_RE.sub(r"\1***@", message)


def _git_env() -> dict:
    """Subprocess env for every index-clone git call: LFS smudge OFF.

    The FTS indexer reads only *.md, never LFS blobs — and LFS's SEPARATE
    credential request has no token anyway (the call-time URL injection covers
    only the git command itself), so a smudge ABORTS the whole pull/clone (the
    worker's #327 trap; hit live 2026-07-21 when obsidianbuddy gained
    attachments/*.pdf and the daily index clone could no longer pull)."""
    return {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}


# Pull failures a hard reset to fresh origin recovers (worker git_ops.pull's
# proven list): the index clone is a DISPOSABLE read mirror holding no local
# commits, so a divergent history or a clobbered worktree (untracked files a
# checkout would overwrite — the 2026-07-21 daily wedge) never has anything
# worth preserving.
_RECOVERABLE = (
    "not something we can merge",
    "divergent",
    "would be overwritten",
    "Your local changes",
)


class VaultIndexer:
    """Per-vault FTS5 indexer.

    Each VaultIndexer instance owns one vault clone and writes to one
    `vault_id` slice of the shared `vault_index` FTS5 table. The bee1
    lifespan creates one VaultIndexer per profile.
    """

    def __init__(
        self, vault_id: str, git_url: str, local_path: str, content_subdir: str = "",
    ) -> None:
        self.vault_id = vault_id
        self.git_url = git_url
        self.local_path = local_path
        # The vault inside the clone (VaultProfile.content_subdir): only it is
        # indexed, and paths are stored relative to it — the same root the agent
        # stands in, so a search hit reads straight off the worker's cwd.
        self.content_subdir = content_subdir.strip("/")

    @property
    def notes_root(self) -> str:
        if self.content_subdir:
            return os.path.join(self.local_path, self.content_subdir)
        return self.local_path

    async def clone_or_pull(self) -> None:
        if os.path.isdir(os.path.join(self.local_path, ".git")):
            logger.info("Pulling vault %s at %s", self.vault_id, self.local_path)
            # Pull from the authed URL explicitly — origin is kept clean.
            try:
                await self._run_git("pull", "--ff-only", _authed(self.git_url))
            except RuntimeError as e:
                if not any(t in str(e) for t in _RECOVERABLE):
                    raise
                logger.warning(
                    "Index pull --ff-only failed; resetting %s to fresh origin",
                    self.local_path,
                )
                await self._run_git("fetch", _authed(self.git_url))
                await self._run_git("reset", "--hard", "FETCH_HEAD")
        else:
            logger.info("Cloning vault %s to %s", self.vault_id, self.local_path)
            os.makedirs(self.local_path, exist_ok=True)
            proc = await asyncio.create_subprocess_exec(
                "git", "clone", "--depth", "1", _authed(self.git_url), self.local_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=_git_env(),
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
            if proc.returncode != 0:
                raise RuntimeError(
                    f"git clone failed: {_scrub(stderr.decode())}"
                )
            # Reset origin to the clean URL so the token never lands in .git/config.
            await self._run_git("remote", "set-url", "origin", self.git_url)

    async def reindex(self, db: Database) -> None:
        logger.info(
            "Reindexing vault %s at %s", self.vault_id, self.local_path
        )
        await db.vault_index_clear(vault_id=self.vault_id)

        count = 0
        notes_root = self.notes_root
        if not os.path.isdir(notes_root):
            logger.warning(
                "Vault %s: notes root %s does not exist — nothing indexed",
                self.vault_id, notes_root,
            )
        for root, _dirs, files in os.walk(notes_root):
            # Skip .git directory
            if ".git" in root.split(os.sep):
                continue
            for filename in files:
                if not filename.endswith(".md"):
                    continue
                filepath = os.path.join(root, filename)
                rel_path = os.path.relpath(filepath, notes_root)

                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        content = f.read()
                except (OSError, UnicodeDecodeError) as e:
                    logger.warning("Skipping %s: %s", rel_path, e)
                    continue

                title = filename.replace(".md", "")
                tags = " ".join(extract_tags(content))

                await db.vault_index_add(
                    rel_path, title, content, tags, vault_id=self.vault_id,
                )
                count += 1

        await db.vault_index_commit()
        logger.info("Indexed %d notes for vault %s", count, self.vault_id)

    async def search(self, db: Database, query: str, limit: int = 10) -> list[dict]:
        return await db.vault_search(query, limit, vault_id=self.vault_id)

    async def _run_git(self, *args: str) -> str:
        proc = await asyncio.create_subprocess_exec(
            "git", "-C", self.local_path, *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_git_env(),
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(_scrub(
                f"git {' '.join(args)} failed: {stderr.decode()}"
            ))
        return stdout.decode()


def extract_tags(content: str) -> list[str]:
    """Extract #tags from note content."""
    return re.findall(r"(?:^|\s)#([a-zA-Z][\w-]*)", content)
