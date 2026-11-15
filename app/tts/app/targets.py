"""The target registry — maps a job's `target` to where its audio lands, how long it lives,
and the default voice. With the handler, the only TTS-specific surface in the portal.

Static for v1 (the simplest thing that works): a future client that needs a new destination
adds an entry here. Retention lives here and is enforced outside the portal (ADR-0043 as
amended 2026-11-15): the box that holds a target's folder ages its files out by modification
time on that folder's tmpfiles line — msa2 for `ephemeral`, nas for `briefing` — and
test_retention.py refuses a target whose rule disagrees with this registry, or that has none."""
from __future__ import annotations

from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class Target:
    name: str
    dir: str
    retention_days: int | None  # None = permanent: its folder carries no age (test_retention.py)
    # None = "whichever engine renders this decides" (engines.py). It was a deploy-wide voice
    # id until 2026-09-12, which cannot work with two engines: `boson_mabel` means nothing to
    # Kokoro and `af_heart` means nothing to Higgs, so a target-level default would silently
    # override the engine's own. The seam stays for a destination that genuinely wants one
    # voice regardless of engine — none does today, and all three are None.
    default_voice: str | None


def build_registry(settings: Settings) -> dict[str, Target]:
    return {
        # Kestra's "read me this text" case: short-lived, fetched back via GET /jobs/{id}/audio.
        # 30 days, not the first 7 — Daniel, 2026-11-15: "30d can be the default for gc. Dont
        # see many benefits of going shorter."
        "ephemeral": Target("ephemeral", settings.audio_dir, 30, None),
        # One new producer feeding existing consumers: the Jellyfin/Nextcloud tank/media tree.
        "audiobook": Target("audiobook", settings.audiobooks_dir, None, None),
        # The spoken morning report (ADR-0046): obsidianai's briefing_assemble submits the
        # day's report here; Jellyfin/Nextcloud consume the same tank/media tree. Clients pass
        # a date-stamped `filename` so the library shows names, not job UUIDs.
        "briefing": Target("briefing", settings.briefings_dir, 30, None),
    }
