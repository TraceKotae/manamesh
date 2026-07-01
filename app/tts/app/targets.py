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
    default_voice: str


def build_registry(settings: Settings) -> dict[str, Target]:
    return {
        # Kestra's "read me this text" case: short-lived, fetched back via GET /jobs/{id}/audio.
        "ephemeral": Target("ephemeral", settings.audio_dir, 7, settings.default_voice),
        # One new producer feeding existing consumers: the Jellyfin/Nextcloud tank/media tree.
        "audiobook": Target("audiobook", settings.audiobooks_dir, None, settings.default_voice),
    }
