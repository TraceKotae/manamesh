import asyncio
import logging
import os
import re

from db.database import Database

logger = logging.getLogger(__name__)


class VaultIndexer:
    """Per-vault FTS5 indexer.

    Each VaultIndexer instance owns one vault clone and writes to one
    `vault_id` slice of the shared `vault_index` FTS5 table. The bee1
    lifespan creates one VaultIndexer per profile.
    """

    def __init__(self, vault_id: str, git_url: str, local_path: str) -> None:
        self.vault_id = vault_id
        self.git_url = git_url
        self.local_path = local_path

    async def clone_or_pull(self) -> None:
        if os.path.isdir(os.path.join(self.local_path, ".git")):
            logger.info("Pulling vault %s at %s", self.vault_id, self.local_path)
            await self._run_git("pull", "--ff-only")
        else:
            logger.info("Cloning vault %s to %s", self.vault_id, self.local_path)
            os.makedirs(self.local_path, exist_ok=True)
            proc = await asyncio.create_subprocess_exec(
                "git", "clone", "--depth", "1", self.git_url, self.local_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
            if proc.returncode != 0:
                raise RuntimeError(
                    f"git clone failed: {stderr.decode()}"
                )

    async def reindex(self, db: Database) -> None:
        logger.info(
            "Reindexing vault %s at %s", self.vault_id, self.local_path
        )
        await db.vault_index_clear(vault_id=self.vault_id)

        count = 0
        for root, _dirs, files in os.walk(self.local_path):
            # Skip .git directory
            if ".git" in root.split(os.sep):
                continue
            for filename in files:
                if not filename.endswith(".md"):
                    continue
                filepath = os.path.join(root, filename)
                rel_path = os.path.relpath(filepath, self.local_path)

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
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(
                f"git {' '.join(args)} failed: {stderr.decode()}"
            )
        return stdout.decode()


def extract_tags(content: str) -> list[str]:
    """Extract #tags from note content."""
    return re.findall(r"(?:^|\s)#([a-zA-Z][\w-]*)", content)
