"""WAV -> whatever the job asked for, with nixpkgs' ffmpeg (ADR-0085 §5).

WHY THIS LIVES IN THE PORTAL. The card engine's image is AMD's vLLM build used verbatim as a
python environment, and it carries no ffmpeg [measured 2026-09-12]; installing one would cost
the exact property the image was chosen for. So the engine answers WAV with the stdlib's `wave`
and the format conversion happens here, in the estate's OWN nix-built image, where ffmpeg
autoupdates with the flake and where artifact shaping (filename, destination, retention)
already lives.

ffmpeg-headless, not pkgs.ffmpeg — the whisper/nextcloud/craig precedent: full ffmpeg drags
gtk/gstreamer/pipewire for +0.6 GiB that a server image never uses. [verified 2026-09-12 in the
copy already deployed in whisper's image] it carries `libopus` and `libmp3lame`, and
`checks.tts-tests` transcodes a real WAV so a pin that ever loses an encoder reds in the gate
rather than at 07:00 on a briefing.

THE OPUS CONTAINER IS THE POINT OF THE `.opus` NAME. The one production client asks for opus
because that is what a Matrix voice message wants (MSC3245) and Jellyfin plays it off the tank;
ffmpeg's `.opus` extension selects libopus in an Ogg container, which is what Kokoro produced
natively before the card engine existed — so nothing downstream changes.
"""
from __future__ import annotations

import asyncio
import os


class TranscodeError(RuntimeError):
    """ffmpeg refused. A PORTAL fault: the engine's answer was fine and the conversion was
    not, so it must never be reported as the engine failing (the alarm keys on that
    distinction — hosts/msa2/tts-lane-check)."""


# codec + MUXER per format, both spelled out. The muxer cannot come from the filename here:
# the output is written to `<dest>.part` first (so nothing downstream ever sees a half-written
# artifact), and ffmpeg would infer `.part`. Opus's muxer is `ogg`, which is the pairing that
# makes a `.opus` file the thing Matrix and Jellyfin already accept.
#
# Three formats, because three are asked for. `aac` and friends are one line each the day
# something wants them — and the day they arrive, `supported()` is what refuses them until
# then rather than ffmpeg guessing.
_CODEC = {
    "opus": (["-c:a", "libopus"], "ogg"),
    "mp3": (["-c:a", "libmp3lame", "-q:a", "2"], "mp3"),   # VBR ~190 kbps, ample for speech
    "flac": (["-c:a", "flac"], "flac"),
}


def supported(fmt: str) -> bool:
    return fmt.lower() in _CODEC


async def to_format(ffmpeg: str, src_wav: str, dest: str, fmt: str) -> None:
    """Transcode `src_wav` to `dest` in `fmt`. Raises TranscodeError with ffmpeg's own last
    words — sized for the sentence, not the screen.

    Async on purpose: the worker's event loop keeps serving `GET /jobs/{id}` polls while this
    runs, exactly as it does during the render itself. A briefing-sized opus encode is about a
    second; an audiobook is minutes, and a blocked loop for minutes would make every client
    think the portal had died.
    """
    fmt = fmt.lower()
    if fmt not in _CODEC:
        raise TranscodeError(f"no encoder declared for {fmt!r}")
    codec, muxer = _CODEC[fmt]
    tmp = dest + ".part"
    proc = await asyncio.create_subprocess_exec(
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", src_wav, "-vn", *codec, "-f", muxer, tmp,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, err = await proc.communicate()
    if proc.returncode != 0:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        tail = (err or b"").decode("utf-8", "replace").strip().splitlines()
        raise TranscodeError(f"ffmpeg exit {proc.returncode}: "
                             f"{tail[-1] if tail else 'no output'}")
    # Rename last, so a reader of the artifact path never sees a half-written file — the
    # briefing target is watched by Jellyfin and Nextcloud, and the same filename overwrites
    # by design (a re-submitted daily briefing is idempotent).
    os.replace(tmp, dest)
