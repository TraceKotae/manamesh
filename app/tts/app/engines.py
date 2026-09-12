"""The engine registry — maps a job's `model` to which engine renders it, in which voice, and
which formats that engine can emit itself. The targets.py mold, one layer up: `targets` says
where the audio LANDS, `engines` says who MAKES it.

ADR-0043 noted "multi-engine, routed on the job `model` field" as an option on day one;
ADR-0085 §5 spends it. Two engines live on the pod's loopback in one netns — neither is a mesh
surface, and the portal is the only caller either can have.

THE VOICE IS PER ENGINE, AND THAT IS NOT A CONVENIENCE. Higgs clones from a named clip in
/tank/tts/voices (it ships no voice at all); Kokoro selects one of ~60 baked into its image.
Neither recognises the other's names, so ONE deploy-wide default cannot serve both — which is
also what makes the manual lane one field: `model: kokoro` on a resubmit and the voice follows
(ADR-0085 §8).

THERE IS NO AUTOMATIC FALLBACK BETWEEN THEM (ADR-0085 §5 as amended 2026-09-12, back onto
ADR-0083 §3's default). A refusal fails the job with its reason. Kokoro's answer is a different
VOICE, not a slower copy of the same answer — degrading silently means a briefing that arrives
sounding wrong with the reason in a column nobody reads. Daniel: *"Failing jobs are accepted. I
dont think anything but a manual rerun should use the backup/fallback lane."* (Whisper degrades
to its CPU for the opposite reason, in his words: *"whispers output is identical"*.)
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class Engine:
    name: str
    url: str
    default_voice: str
    # What this engine emits itself, so the portal asks for it directly. Anything else is
    # rendered as WAV and transcoded here (transcode.py). Deliberately conservative: a format
    # missing from this set costs one ffmpeg call, while a format wrongly IN it is a 400 from
    # the engine at render time, which is the worse failure.
    native_formats: frozenset[str]


def build_registry(settings: Settings) -> dict[str, Engine]:
    return {
        # Higgs TTS 3 on the R9700 (ADR-0085). WAV only, by decision: the vendor image carries
        # no ffmpeg and the estate installs nothing into it.
        "higgs": Engine("higgs", settings.higgs_url, settings.higgs_voice,
                        frozenset({"wav"})),
        # Kokoro-82M on the CPU (ADR-0043) — the fast path, and the explicit manual lane.
        # `opus`/`mp3` are native here (remsky's server), which is why the briefing needed no
        # transcode before the card engine existed.
        "kokoro": Engine("kokoro", settings.kokoro_url, settings.kokoro_voice,
                         frozenset({"wav", "mp3", "opus"})),
    }


def resolve(registry: dict[str, Engine], model: str | None,
            default_model: str) -> Engine | None:
    """The engine a job's `model` names, or None if it names one that does not exist.

    None is a 400 at SUBMIT (main.py), never a silent redirect to the default: a client asking
    for an engine the estate does not have has a bug, and rendering it in some other engine's
    voice would hide it. Resolved again in the worker because the registry is built per
    process and a job outlives a submit."""
    return registry.get((model or default_model).strip().lower())
