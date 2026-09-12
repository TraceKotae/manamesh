"""The supervisor: the door's side of the residence — config, the child's life, the receipt.

ROUTING IS SHORTER THAN WHISPER'S, and deliberately (ADR-0085 §5): there is no CPU lane
here. [measured 2026-09-12] Higgs on msa2's CPU runs at 0.024x realtime — not a degraded
service, an absent one — so the declared fallback (ADR-0083 §3) is KOKORO, at the portal,
and this engine's job is to refuse loudly and early rather than to limp. A card refusal
LATCHES for the life of the process (hosts/msa2/dgpu.md rule 3: a failed wake recovers
only by reboot, so retrying into a wedged card buys nothing), and every request after it
is a 503 naming the reason — which is the signal the portal turns into a Kokoro render
and a line in the job row.

ONE JOB ON THE CARD AT A TIME, IN ARRIVAL ORDER (since 2026-09-12, [[gpu-job-queue]],
ADR-0083 §2/§4 amended). The card is shared with whisper and, later, with image generation
that needs more than half of it, so a render takes a numbered ticket the moment the request
ARRIVES, waits its turn however long that takes — hours behind a transcribe is accepted
(Daniel) and is NOT what the Kokoro fallback is for — and holds the card until its child has
exited. At `GPU_HOLD_MIN=0` that child quits at the end of the render rather than thirty
minutes later: nothing stays loaded between jobs, which is what makes the next consumer's
turn worth waiting for. The queue is gpuqueue.py; the hold loop stays as the backstop for a
child orphaned by a path that never reaches the end-of-job quit.
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import os
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterator, Optional

from . import card
from . import gpuqueue
from .child import CPS, MIN_RATIO, RETRIES, child_main, snapshot

logger = logging.getLogger("tts-engine")

VOICE_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass
class EngineConfig:
    model_repo: str
    tokenizer_repo: str
    hf_home: str
    voices_dir: str
    out_dir: str = "/tmp"
    state_file: str = ""
    hold_s: float = 30 * 60
    queue_dir: str = ""            # the card queue (gpuqueue.py)
    gpu_bdf: str = ""
    root_port: str = ""
    sysfs: str = "/sys"
    dev: str = "/dev"
    proc: str = "/proc"
    max_chars: int = 300
    gap_s: float = 0.35
    retries: int = RETRIES
    cps: float = CPS
    min_ratio: float = MIN_RATIO
    seed: int = 1


class StartupRefused(RuntimeError):
    """A configuration the pod must not serve with. Loud on purpose — the container
    exits, the healthcheck reds, and the portal's Kokoro fallback carries the work."""


class CardRefused(RuntimeError):
    """The card or its runtime failed: the portal falls back to Kokoro."""


class JobFailed(RuntimeError):
    """This request failed for its own reasons (bad text, missing voice): the caller's error."""


def config_from_env(env: dict) -> EngineConfig:
    """The pod's engine configuration, and the refusals that are better made at startup
    than discovered by the first morning briefing."""
    bdf = env.get("GPU_BDF", "").strip()
    hold_min = env.get("GPU_HOLD_MIN", "")
    if not bdf:
        raise StartupRefused(
            "no GPU_BDF — this pod was not handed the card's grant (modules/service-pod.nix "
            "`gpu`, manamesh.pods.tts.gpu = true). There is no CPU lane for this engine: "
            "Higgs on the CPU is 0.024x realtime (ADR-0085 §5), so the fallback is Kokoro "
            "at the portal, not a slower render here")
    if not re.fullmatch(r"[0-9]+", hold_min or ""):
        raise StartupRefused(f"GPU_HOLD_MIN must be minutes — the one declared value "
                             f"(manamesh.gpu.dgpu.holdMinutes), got {hold_min!r}")
    if not env.get("GPU_ROOT_PORT", "").strip():
        raise StartupRefused("no GPU_ROOT_PORT — the AER counters' home, which the receipt reads")
    queue_dir = env.get("GPU_QUEUE_DIR", "").strip()
    if not queue_dir:
        raise StartupRefused(
            "no GPU_QUEUE_DIR — the card queue this engine takes its turn through "
            "(manamesh.gpu.dgpu.queueDir; the mount is in app/tts/compose.yaml and "
            "modules/service-pod.nix asserts it). Refusing rather than opening the card "
            "unsequenced: one job runs on this card at a time, and a consumer outside the "
            "queue is the second unmanaged model that rule exists to prevent")
    gpuqueue.check(queue_dir)       # raises QueueUnavailable, by name, at startup

    voices = env.get("TTS_ENGINE_VOICES", "/voices")
    if not os.path.isdir(voices):
        raise StartupRefused(
            f"the voice registry {voices} is not a directory. Higgs ships NO voice of its own "
            "(ADR-0085 §2) — a voice is a clip plus its exact transcript, and without the "
            "registry this engine can say nothing at all")
    hf_home = env.get("HF_HOME", "/models")
    model_repo = env.get("TTS_ENGINE_MODEL", "multimodalart/higgs-audio-v3-tts-4b-transformers")
    tokenizer_repo = env.get("TTS_ENGINE_TOKENIZER", "bosonai/higgs-audio-v2-tokenizer")
    for repo in (model_repo, tokenizer_repo):
        try:
            snapshot(repo, hf_home)
        except FileNotFoundError as exc:
            raise StartupRefused(f"{exc} — the pod's model cache is seeded at build, never "
                                 "downloaded on the first job (ADR-0083 §6)") from exc

    state_file = env.get("TTS_ENGINE_STATE_FILE", "")
    return EngineConfig(
        model_repo=model_repo,
        tokenizer_repo=tokenizer_repo,
        hf_home=hf_home,
        voices_dir=voices,
        out_dir=env.get("TTS_ENGINE_OUT_DIR", "/tmp"),
        state_file=state_file,
        hold_s=int(hold_min) * 60.0,
        queue_dir=queue_dir,
        gpu_bdf=bdf,
        root_port=env.get("GPU_ROOT_PORT", "").strip(),
        max_chars=int(env.get("TTS_ENGINE_MAX_CHARS", "300")),
        gap_s=float(env.get("TTS_ENGINE_GAP_S", "0.35")),
        retries=int(env.get("TTS_ENGINE_RETRIES", str(RETRIES))),
        cps=float(env.get("TTS_ENGINE_CPS", str(CPS))),
        min_ratio=float(env.get("TTS_ENGINE_MIN_RATIO", str(MIN_RATIO))),
        seed=int(env.get("TTS_ENGINE_SEED", "1")),
    )


# ---------------------------------------------------------------------------
# The registry (ADR-0085 §2) — read-only, one read per request
# ---------------------------------------------------------------------------


def voice_names(cfg: EngineConfig) -> list[str]:
    """Every voice with BOTH halves present. A clip without its transcript is not a
    voice: the port clones from (audio, exact text), and a wrong transcript is a wrong
    voice — so a half-present name is left out here and named by resolve()."""
    try:
        names = os.listdir(cfg.voices_dir)
    except OSError:
        return []
    wavs = {n[:-4] for n in names if n.endswith(".wav")}
    txts = {n[:-4] for n in names if n.endswith(".txt")}
    return sorted(wavs & txts)


def resolve_voice(cfg: EngineConfig, name: str) -> tuple[str, str]:
    """(clip path, its exact transcript) — or JobFailed naming what is on offer."""
    if not name or not VOICE_NAME.fullmatch(name):
        raise JobFailed(f"voice {name!r} is not a registry name ([A-Za-z0-9_-]); "
                        f"have: {', '.join(voice_names(cfg)) or 'none'}")
    wav = os.path.join(cfg.voices_dir, f"{name}.wav")
    txt = os.path.join(cfg.voices_dir, f"{name}.txt")
    if not os.path.exists(wav):
        raise JobFailed(f"no voice {name!r} in the registry; have: {', '.join(voice_names(cfg)) or 'none'}")
    if not os.path.exists(txt):
        raise JobFailed(f"voice {name!r} has a clip but no transcript ({txt}) — a voice is both "
                        "(ADR-0085 §2), and cloning from the wrong text gives the wrong voice")
    with open(txt, encoding="utf-8") as fh:
        return wav, fh.read().strip()


# ---------------------------------------------------------------------------
# The residence
# ---------------------------------------------------------------------------


@dataclass
class Residence:
    proc: object
    conn: object
    started: float
    last_job_end: float
    pid: Optional[int] = None
    load_s: Optional[float] = None
    sample_rate: Optional[int] = None
    aer_at_spawn: Optional[int] = None
    woke_card: Optional[bool] = None
    jobs: int = 0


@dataclass
class Engine:
    cfg: EngineConfig
    target: Callable = child_main             # swapped by tests for a fake child
    ctx: object = field(default_factory=lambda: mp.get_context("spawn"))
    clock: Callable[[], float] = time.monotonic
    residence: Optional[Residence] = None
    card_refused: Optional[dict] = None

    # ---- facts for /health and the state file ----
    def state(self) -> dict:
        r = self.residence
        return {
            "hold_min": int(self.cfg.hold_s // 60),
            "card_refused": dict(self.card_refused) if self.card_refused else None,
            "card_status": card.runtime_status(self.cfg.gpu_bdf, self.cfg.sysfs) or "unread",
            "voices": voice_names(self.cfg),
            "child": None if r is None else {
                "pid": r.pid, "load_s": r.load_s, "sample_rate": r.sample_rate,
                "since": int(time.time() - (self.clock() - r.started)),
                "idle_s": int(self.clock() - r.last_job_end), "jobs": r.jobs,
                "alive": bool(r.proc.is_alive()),
            },
        }

    # ---- residence lifecycle ----
    def _spawn(self) -> Residence:
        spec = {"model_repo": self.cfg.model_repo, "tokenizer_repo": self.cfg.tokenizer_repo,
                "hf_home": self.cfg.hf_home, "gpu_bdf": self.cfg.gpu_bdf,
                "sysfs": self.cfg.sysfs, "dev": self.cfg.dev}
        st = card.runtime_status(self.cfg.gpu_bdf, self.cfg.sysfs)
        woke = (st == "suspended") if st is not None else None
        aer0 = card.aer_correctable(self.cfg.root_port, self.cfg.sysfs)
        parent_conn, child_conn = self.ctx.Pipe()
        proc = self.ctx.Process(target=self.target, args=(child_conn, spec),
                                name="tts-engine-child", daemon=True)
        proc.start()
        child_conn.close()
        now = self.clock()
        r = Residence(proc=proc, conn=parent_conn, started=now, last_job_end=now,
                      aer_at_spawn=aer0, woke_card=woke)
        kind, payload = self._recv(r, timeout=900.0)
        if kind == "ready":
            r.pid = payload.get("pid") or proc.pid
            r.load_s = payload.get("load_s")
            r.sample_rate = payload.get("sample_rate")
            logger.info("engine child ready in %ss on the card (pid %s, sr %s, torch %s)",
                        r.load_s, r.pid, r.sample_rate, payload.get("torch"))
            return r
        self._reap(r)
        msg = payload.get("message", "no ready") if isinstance(payload, dict) else str(payload)
        raise CardRefused(f"load: {msg}")

    def _recv(self, r: Residence, timeout: float) -> tuple:
        """One message, or a verdict on a dead child — a pipe that never speaks again is
        a dead child, never a hang (the timeout is the backstop, not the detector)."""
        deadline = self.clock() + timeout
        while True:
            if r.conn.poll(1.0):
                try:
                    return r.conn.recv()
                except (EOFError, OSError):
                    r.proc.join(5)
                    return ("died", {"exitcode": r.proc.exitcode})
            if not r.proc.is_alive():
                if r.conn.poll(0):
                    try:
                        return r.conn.recv()
                    except (EOFError, OSError):
                        pass
                r.proc.join(5)
                return ("died", {"exitcode": r.proc.exitcode})
            if self.clock() >= deadline:
                return ("timeout", {"after_s": timeout})

    def _reap(self, r: Residence) -> None:
        try:
            r.conn.close()
        except OSError:
            pass
        r.proc.join(30)
        if r.proc.is_alive():
            r.proc.terminate()
            r.proc.join(10)
        if r.proc.is_alive():
            r.proc.kill()
            r.proc.join(5)
        if self.residence is r:
            self.residence = None

    def quit(self, why: str = "quit") -> None:
        r = self.residence
        if r is None:
            return
        logger.info("engine child: %s (idle %.0fs, %d jobs) — the card can sleep",
                    why, self.clock() - r.last_job_end, r.jobs)
        try:
            if r.proc.is_alive():
                r.conn.send(("quit",))
        except (OSError, ValueError):
            pass
        self._reap(r)

    def expire_if_idle(self) -> bool:
        """The hold (ADR-0083 §2): quit the child `hold` after its last job."""
        r = self.residence
        if r is None:
            return False
        if not r.proc.is_alive():
            self._reap(r)
            return True
        if self.clock() - r.last_job_end >= self.cfg.hold_s:
            self.quit("hold expired")
            return True
        return False

    def _latch(self, reason: str) -> None:
        self.card_refused = {"reason": reason[:300], "at": int(time.time())}
        logger.error("CARD REFUSED — this engine serves nothing until its next start; the "
                     "portal falls back to Kokoro (ADR-0085 §5): %s", reason)

    def ensure(self) -> Residence:
        if self.card_refused:
            raise CardRefused(f"card refused at {self.card_refused['at']}: {self.card_refused['reason']}")
        r = self.residence
        if r is not None and not r.proc.is_alive():
            self._reap(r)
            r = None
        if r is None:
            try:
                r = self._spawn()
            except CardRefused as exc:
                self._latch(str(exc))
                raise
            self.residence = r
        return r

    # ---- the request ----
    def speak(self, req_text: str, voice: str, out_path: str,
              turn: Optional[gpuqueue.Turn] = None,
              on_queue_wait: Optional[Callable[[int], None]] = None) -> Iterator[tuple]:
        """Events for one request: ("start", {...}), ("chunks", {...}), ("chunk", {...}) …,
        ("done", receipt). A card-class failure raises CardRefused and latches — there is
        no second attempt here, because the only other device is 40x too slow to be one.

        `turn` is this render's place in the card queue, already TAKEN by the door at arrival
        ([[gpu-job-queue]]). The voice is resolved BEFORE the wait: a request naming a voice
        that does not exist should fail in milliseconds, not after an hour in a queue.
        """
        wav_path, ref_text = resolve_voice(self.cfg, voice)
        # Wait for the card BEFORE spawning: the model load is card work, so the turn covers it.
        if turn is not None and not turn.holding:
            waited = turn.wait(on_wait=on_queue_wait)
            logger.info("card queue: our turn after %.1fs (ticket %s)", waited, turn.name)
        r = self.ensure()
        yield ("start", {"voice": voice, "pid": r.pid, "residence_jobs": r.jobs})
        # The clip's own rate is read by the CHILD, which is the process that hands it to the
        # model — one reader, so the two can never disagree about a reference voice.
        req = {"text": req_text, "out_path": out_path, "max_chars": self.cfg.max_chars,
               "gap_s": self.cfg.gap_s, "retries": self.cfg.retries, "cps": self.cfg.cps,
               "min_ratio": self.cfg.min_ratio, "seed": self.cfg.seed,
               "ref_path": wav_path, "ref_text": ref_text}
        aer_before = card.aer_correctable(self.cfg.root_port, self.cfg.sysfs)
        t0 = self.clock()
        try:
            r.conn.send(("speak", req))
        except (OSError, ValueError) as exc:
            self._reap(r)
            self._latch(f"send failed: {exc}")
            raise CardRefused(f"send failed: {exc}")
        while True:
            kind, payload = self._recv(r, timeout=6 * 3600.0)
            if kind in ("chunks", "chunk"):
                yield (kind, payload)
                continue
            if kind == "done":
                r.jobs += 1
                r.last_job_end = self.clock()
                engine_s = round(self.clock() - t0, 1)
                after = card.aer_correctable(self.cfg.root_port, self.cfg.sysfs)
                receipt = {
                    "device": "card", "engine_s": engine_s, "load_s": r.load_s,
                    "audio_s": payload.get("audio_s"), "chunks": payload.get("chunks"),
                    "sample_rate": payload.get("sample_rate"),
                    "rtf": (round(payload["audio_s"] / engine_s, 3)
                            if payload.get("audio_s") and engine_s > 0 else None),
                    "residence_jobs": r.jobs, "woke_card": r.woke_card,
                    "vram_kb": card.vram_kb(r.pid, self.cfg.proc) if r.pid else None,
                    "aer_delta": (after - aer_before) if (after is not None and aer_before is not None) else None,
                    "attempts": payload.get("attempts"),
                }
                for k in ("vram_kb", "aer_delta", "woke_card"):
                    if receipt[k] is None:
                        receipt[k] = "unread"
                if turn is not None:
                    receipt["queue_waited_s"] = turn.waited_s
                    receipt["queue_ticket"] = turn.n
                # THE CARD HOLDS NOTHING BETWEEN JOBS (ADR-0083 §2 amended): at hold 0 the child
                # exits here, inside the turn, so the next consumer does not find our 9.5 GiB
                # still resident. quit() reaps, which is why the door's release() — after this
                # generator finishes — lands after the child is gone.
                if self.cfg.hold_s <= 0:
                    self.quit("render done — the card holds nothing between jobs")
                yield ("done", {**receipt, "path": payload.get("path")})
                return
            if kind == "error":
                detail = payload.get("message", "")
                if payload.get("class") == "job":
                    r.last_job_end = self.clock()
                    raise JobFailed(detail)
                reason = f"{payload.get('phase', 'job')}: {detail}"
            elif kind == "died":
                reason = f"child died (exit {payload.get('exitcode')})"
            else:
                reason = f"child silent for {payload.get('after_s')}s"
            self._reap(r)
            self._latch(reason)
            raise CardRefused(reason)
