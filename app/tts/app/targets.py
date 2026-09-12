"""The target registry — maps a job's `target` to where its audio lands, how long it lives,
and the default voice. With the handler, the only TTS-specific surface in the portal.

Static for v1 (the simplest thing that works): a future client that needs a new destination
adds an entry here. Retention is declared but not yet enforced — an age-prune (the ytqueue
hardcoded-path defensive `find`, ADR-0042) is a later, additive change scoped to a named
transient target."""
from __future__ import annotations

from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class Target:
    name: str
    dir: str
    retention_days: int | None  # None = permanent (an age-prune skips it)
    # None = "whichever engine renders this decides" (engines.py). It was a deploy-wide voice
    # id until 2026-09-12, which cannot work with two engines: `boson_mabel` means nothing to
    # Kokoro and `af_heart` means nothing to Higgs, so a target-level default would silently
    # override the engine's own. The seam stays for a destination that genuinely wants one
    # voice regardless of engine — none does today, and all three are None.
    default_voice: str | None


def build_registry(settings: Settings) -> dict[str, Target]:
    return {
        # Kestra's "read me this text" case: short-lived, fetched back via GET /jobs/{id}/audio.
        "ephemeral": Target("ephemeral", settings.audio_dir, 7, None),
        # One new producer feeding existing consumers: the Jellyfin/Nextcloud tank/media tree.
        "audiobook": Target("audiobook", settings.audiobooks_dir, None, None),
        # The spoken morning report (ADR-0046): obsidianai's briefing_assemble submits the
        # day's report here; Jellyfin/Nextcloud consume the same tank/media tree. Clients pass
        # a date-stamped `filename` so the library shows names, not job UUIDs.
        "briefing": Target("briefing", settings.briefings_dir, 30, None),
    }
