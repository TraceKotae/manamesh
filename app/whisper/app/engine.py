"""The whisper ENGINE: a child process per residence, the card first, the CPU as the
loud fallback, and the parent the one writer of the job file ([[whisper-card-lane]],
ADR-0083, ADR-0084).

Why a child and not the model in the server (ADR-0083 §2): a live HIP context holds
/dev/kfd, and a card whose last handle never closes never goes back to sleep — BACO
silently lost, the fan posture gone, nothing red. Freeing the tensors is not enough; the
process has to exit. So the model lives in a child that the parent spawns on the first
job and tells to quit `hold` minutes after the last one. The child's exit closes every
handle, the card sleeps ~5 s later. A child that loses its parent (the pipe closes) exits
on its own, so a dead server never leaves the card held either.

The protocol over one multiprocessing Pipe, parent -> child: ("transcribe", path, kwargs,
want_words) and ("quit",). Child -> parent: ("ready", facts), ("info", {duration,
language}), ("segment", seg_dict) per decoded segment — the wall's progress rides these,
the same on either device — ("done", {}) and ("error", {"class": "card"|"job", ...}).

Routing (Daniel, 2026-09-09: "GPU>CPU", the richer mechanic a later session): the card
unless the operator's `refuse-card` sentinel sits in the state dir, or the card refused
earlier in this process's life, or WHISPER_DEVICE says cpu. A refusal is any error or
death of a CARD child — at load (the render node missing, HIP init failing) or mid-job
(the page-fault class of 2026-09-07) — and it latches: the pod stays on the CPU until its
next start, so it never retries into a wedged card (dgpu.md rule 3: a failed wake recovers
only by reboot). Never silent: the reason lands in the job file, the receipt and /health.
A JOB error (bad audio) is the caller's 500 and blames nothing.

ONE JOB ON THE CARD AT A TIME, IN ARRIVAL ORDER (since 2026-09-12, [[gpu-job-queue]],
ADR-0083 §2/§4 amended). The card is shared with the speech engine and, later, with image
generation that needs more than half of it — so a card job takes a numbered ticket the moment
it ARRIVES, waits its turn however long that takes, and holds the card until its child has
exited. Nothing stays loaded between jobs: at `GPU_HOLD_MIN=0` the child quits at the end of
its job rather than thirty minutes later, which is what makes the next consumer's turn worth
waiting for. The queue itself is gpuqueue.py; the hold loop survives as the backstop for a
child orphaned by a path that never reaches the end-of-job quit.

A CPU job takes no turn and must not hold one — the CPU path is for a card that is not
working (ADR-0083 §3, Daniel 2026-09-12), never a way to skip the line — so a fallback
mid-job releases the turn before it starts decoding on the processor.

Nothing here imports faster_whisper at module level: the child does, after spawn, so the
tests and the parent never load a model.
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import os
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterator, Optional

from app import gpuqueue

logger = logging.getLogger("whisper-engine")

REQUIRED_ALLOCATOR = "cub_caching"
SENTINEL_NAME = "refuse-card"

# ---------------------------------------------------------------------------
# Configuration — read once by the parent, handed to the child as a plain dict
# ---------------------------------------------------------------------------


@dataclass
class EngineConfig:
    model: str
    mode: str                      # "card" or "cpu" — the pod's configured lane
    cpu_threads: int
    card_compute: str = "float16"
    cpu_compute: str = "float32"
    hold_s: float = 30 * 60
    state_dir: str = ""            # the sentinel lives here
    gpu_bdf: str = ""              # 0000:06:00.0 — rendered by the grant
    root_port: str = ""            # 0000:00:01.1 — the AER counters' home
    sysfs: str = "/sys"
    dev: str = "/dev"
    proc: str = "/proc"
    allocator: Optional[str] = None
    queue_dir: str = ""            # the card queue (gpuqueue.py) — card mode only


class StartupRefused(RuntimeError):
    """A configuration the pod must not run with. Loud on purpose."""


def config_from_env(env: dict) -> EngineConfig:
    """The pod's engine configuration, and the startup assertions Daniel asked for
    (2026-09-07): in card mode the consumer asserts its own known-good allocator and
    refuses rather than transcribe, because the failure it prevents is SILENT — wrong
    text with no error (dgpu.md, "Wrong answers, 2026-09-07")."""
    device = env.get("WHISPER_DEVICE", "auto").strip().lower()
    bdf = env.get("GPU_BDF", "").strip()
    if device == "cpu":
        mode = "cpu"
    elif device in ("cuda", "auto"):
        if device == "cuda" and not bdf:
            raise StartupRefused("WHISPER_DEVICE=cuda but no GPU_BDF — the pod was not handed the "
                                 "card's grant (modules/service-pod.nix `gpu`)")
        mode = "card" if bdf else "cpu"
    else:
        raise StartupRefused(f"WHISPER_DEVICE={device!r} is not cpu, cuda or auto")
    allocator = env.get("CT2_CUDA_ALLOCATOR")
    hold_min = env.get("GPU_HOLD_MIN", "")
    queue_dir = env.get("GPU_QUEUE_DIR", "").strip()
    if mode == "card":
        if allocator != REQUIRED_ALLOCATOR:
            raise StartupRefused(
                f"card mode needs CT2_CUDA_ALLOCATOR={REQUIRED_ALLOCATOR}, got {allocator!r}: "
                "without it the R9700 page-faults or returns DIFFERENT text for the same audio "
                "(hosts/msa2/dgpu.md) — refusing to serve rather than transcribe wrong")
        if not re.fullmatch(r"[0-9]+", hold_min or ""):
            raise StartupRefused(f"card mode needs GPU_HOLD_MIN (minutes, the one declared value), got {hold_min!r}")
        if not env.get("GPU_ROOT_PORT", "").strip():
            raise StartupRefused("card mode needs GPU_ROOT_PORT (the AER counters' home)")
        if not queue_dir:
            raise StartupRefused(
                "card mode needs GPU_QUEUE_DIR — the card queue this consumer takes its turn "
                "through (manamesh.gpu.dgpu.queueDir; the mount is in app/whisper/compose.yaml "
                "and modules/service-pod.nix asserts it). Refusing rather than opening the card "
                "unsequenced: a consumer outside the queue is the second unmanaged model the "
                "queue exists to prevent")
        gpuqueue.check(queue_dir)   # raises QueueUnavailable, by name, at startup
    return EngineConfig(
        model=env.get("WHISPER_MODEL", "large-v3"),
        mode=mode,
        cpu_threads=int(env.get("WHISPER_CPU_THREADS", "0") or 0),
        card_compute=env.get("WHISPER_CARD_COMPUTE_TYPE", "float16"),
        cpu_compute=env.get("WHISPER_CPU_COMPUTE_TYPE", "float32"),
        hold_s=(int(hold_min) if re.fullmatch(r"[0-9]+", hold_min or "") else 30) * 60.0,
        state_dir=os.path.dirname(env.get("WHISPER_STATE_FILE", "")) if env.get("WHISPER_STATE_FILE") else "",
        gpu_bdf=bdf,
        root_port=env.get("GPU_ROOT_PORT", "").strip(),
        allocator=allocator,
        queue_dir=queue_dir,
    )


# ---------------------------------------------------------------------------
# The card, read without touching it: sysfs and /proc only
# ---------------------------------------------------------------------------


def _read(path: str) -> Optional[str]:
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return None


def runtime_status(cfg: EngineConfig) -> Optional[str]:
    """`suspended` / `active` / `error` / None (unread). A power/ file: safe on a
    sleeping card (dgpu.md, "Reading the card without waking it")."""
    if not cfg.gpu_bdf:
        return None
    s = _read(f"{cfg.sysfs}/bus/pci/devices/{cfg.gpu_bdf}/power/runtime_status")
    return s.strip() if s is not None else None


def aer_correctable(cfg: EngineConfig) -> Optional[int]:
    """The root port's correctable AER counters summed, or None (unread). The file is a
    table of `Name count` lines; the TOTAL_ERR_COR line, when present, IS the sum — take
    it, else add the rest."""
    if not cfg.root_port:
        return None
    s = _read(f"{cfg.sysfs}/bus/pci/devices/{cfg.root_port}/aer_dev_correctable")
    if s is None:
        return None
    total = None
    acc = 0
    for line in s.splitlines():
        m = re.match(r"\s*(\S+)\s+(\d+)\s*$", line)
        if not m:
            continue
        if m.group(1) == "TOTAL_ERR_COR":
            total = int(m.group(2))
        else:
            acc += int(m.group(2))
    return total if total is not None else acc


def card_render_node(cfg: EngineConfig) -> tuple[bool, str]:
    """Is the card's render node present INSIDE this container under the name ROCr will
    open? ROCr finds each GPU in /sys/class/kfd/kfd/topology and opens
    /dev/dri/renderD<drm_render_minor> — the HOST's minor. Docker maps the by-path
    source (stable, ADR-0082) to a TARGET name the pod's unit resolves from it before
    each start (GPU_RENDER_NODE, modules/service-pod.nix), because that name is
    boot-dependent while the source is not: a container whose target names another
    minor than the boot gave the R9700 makes ROCr open a node the grant did not create,
    and the card is silently absent. This is the backstop should the two ever disagree:
    find the KFD node at the card's PCI address, read its minor, and refuse the card by
    name when the node is missing — the loud CPU fallback follows."""
    if not cfg.gpu_bdf:
        return False, "no GPU_BDF"
    m = re.fullmatch(r"([0-9a-f]{4}):([0-9a-f]{2}):([0-9a-f]{2})\.([0-7])", cfg.gpu_bdf.lower())
    if not m:
        return False, f"GPU_BDF {cfg.gpu_bdf!r} is not a PCI address"
    domain, bus, dev, fn = (int(x, 16) for x in m.groups())
    location = (bus << 8) | (dev << 3) | fn
    nodes = f"{cfg.sysfs}/class/kfd/kfd/topology/nodes"
    try:
        names = sorted(os.listdir(nodes))
    except OSError:
        return False, f"{nodes} unreadable — no KFD topology in this container"
    for n in names:
        props = _read(f"{nodes}/{n}/properties") or ""
        kv = dict(re.findall(r"^(\S+)\s+(\S+)$", props, re.M))
        if int(kv.get("domain", "0") or 0) != domain or int(kv.get("location_id", "-1") or -1) != location:
            continue
        minor = kv.get("drm_render_minor")
        if minor is None or int(minor) < 0:
            return False, f"KFD node {n} at {cfg.gpu_bdf} has no render minor"
        node = f"{cfg.dev}/dri/renderD{int(minor)}"
        if os.path.exists(node):
            return True, node
        return False, (f"KFD says the card at {cfg.gpu_bdf} is renderD{int(minor)} this boot, and {node} is not in "
                       f"this container — it maps the card under another name; a restart of the pod "
                       f"resolves the name again (ADR-0083 §1; hosts/msa2/dgpu.md)")
    return False, f"no KFD node at {cfg.gpu_bdf} in {nodes} — is /dev/kfd granted?"


def child_vram_kb(cfg: EngineConfig, pid: int) -> Optional[int]:
    """VRAM held by `pid` through its DRM fds, from /proc fdinfo (ADR-0083 §5's mold —
    touches the driver not at all). None = unread; 0 = no DRM fd open."""
    fds = f"{cfg.proc}/{pid}/fd"
    try:
        names = os.listdir(fds)
    except OSError:
        return None
    total = 0
    for fd in names:
        try:
            target = os.readlink(f"{fds}/{fd}")
        except OSError:
            continue
        if not re.search(r"/dri/renderD[0-9]+$", target):
            continue
        info = _read(f"{cfg.proc}/{pid}/fdinfo/{fd}") or ""
        m = re.search(r"^drm-memory-vram:\s*(\d+)\s*(\S*)$", info, re.M)
        if not m:
            continue
        n, unit = int(m.group(1)), m.group(2).lower()
        total += n * {"kib": 1, "mib": 1024, "gib": 1024 * 1024}.get(unit, 1)
    return total


# ---------------------------------------------------------------------------
# Routing — one explicit function, the seam a later session widens
# ---------------------------------------------------------------------------


def sentinel_path(cfg: EngineConfig) -> str:
    return os.path.join(cfg.state_dir, SENTINEL_NAME) if cfg.state_dir else ""


def route(cfg: EngineConfig, card_refused: Optional[dict]) -> tuple[str, str]:
    """Where the next job runs: ("cuda"|"cpu", reason). GPU > CPU, in this order of
    refusals: the pod's lane (cpu mode), the operator's sentinel, a refusal latched
    earlier in this process's life."""
    if cfg.mode != "card":
        return "cpu", "configured"
    sp = sentinel_path(cfg)
    if sp and os.path.exists(sp):
        return "cpu", f"sentinel {sp}"
    if card_refused:
        return "cpu", f"card refused at {card_refused.get('at')}: {card_refused.get('reason')}"
    return "cuda", "card"


# ---------------------------------------------------------------------------
# The child
# ---------------------------------------------------------------------------


def _classify(exc: BaseException, phase: str) -> str:
    """card = the device or its runtime failed (fallback + latch); job = this audio."""
    text = f"{type(exc).__name__}: {exc}".lower()
    if phase == "load":
        return "card"
    if any(k in text for k in ("cuda", "hip", "rocm", "hsa", "device", "out of memory", "illegal")):
        return "card"
    return "job"


def engine_main(conn, spec: dict) -> None:
    """The child's whole life. `spec`: model, device, compute_type, cpu_threads, and the
    sysfs/dev roots + gpu_bdf for the card check. Runs until ("quit",) or the pipe
    closes. Every exit path closes the process, i.e. every handle."""
    import faulthandler
    import sys

    faulthandler.enable()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] whisper-engine(child): %(message)s")
    log = logging.getLogger("whisper-engine.child")
    device = spec["device"]
    try:
        if device == "cuda":
            cfg = EngineConfig(model=spec["model"], mode="card", cpu_threads=0, gpu_bdf=spec.get("gpu_bdf", ""),
                               sysfs=spec.get("sysfs", "/sys"), dev=spec.get("dev", "/dev"))
            ok, detail = card_render_node(cfg)
            if not ok:
                conn.send(("error", {"class": "card", "phase": "load", "message": detail}))
                return
            if os.environ.get("CT2_CUDA_ALLOCATOR") != REQUIRED_ALLOCATOR:
                conn.send(("error", {"class": "card", "phase": "load",
                                     "message": f"child env lost CT2_CUDA_ALLOCATOR={REQUIRED_ALLOCATOR}"}))
                return
        t0 = time.monotonic()
        from faster_whisper import WhisperModel
        model = WhisperModel(spec["model"], device=device, compute_type=spec["compute_type"],
                             cpu_threads=spec.get("cpu_threads", 0))
        load_s = round(time.monotonic() - t0, 1)
        log.info("model %s loaded on %s/%s in %.1fs", spec["model"], device, spec["compute_type"], load_s)
        conn.send(("ready", {"device": device, "compute_type": spec["compute_type"], "load_s": load_s, "pid": os.getpid()}))
    except BaseException as exc:  # noqa: BLE001 — the parent decides, we only report
        try:
            conn.send(("error", {"class": _classify(exc, "load"), "phase": "load", "message": f"{type(exc).__name__}: {exc}"}))
        finally:
            return

    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            log.info("parent gone — exiting, closing the card")
            return
        if msg[0] == "quit":
            log.info("hold expired — exiting, closing the card")
            return
        if msg[0] != "transcribe":
            continue
        _, path, kwargs, want_words = msg[1], msg[1], msg[2], msg[3]
        try:
            segments_gen, info = model.transcribe(path, **kwargs)
            conn.send(("info", {"duration": getattr(info, "duration", None), "language": getattr(info, "language", None)}))
            for seg in segments_gen:
                d = {
                    "id": seg.id, "start": seg.start, "end": seg.end, "text": seg.text,
                    "temperature": seg.temperature, "avg_logprob": seg.avg_logprob,
                    "compression_ratio": seg.compression_ratio, "no_speech_prob": seg.no_speech_prob,
                }
                if want_words and seg.words:
                    d["words"] = [{"start": w.start, "end": w.end, "word": w.word, "probability": w.probability}
                                  for w in seg.words]
                conn.send(("segment", d))
            conn.send(("done", {}))
        except BaseException as exc:  # noqa: BLE001
            conn.send(("error", {"class": _classify(exc, "job"), "phase": "job", "message": f"{type(exc).__name__}: {exc}"}))
            if _classify(exc, "job") == "card":
                return  # a card-class failure ends the residence; the parent falls back


# ---------------------------------------------------------------------------
# The supervisor (parent side) — every method runs on the ONE executor thread
# ---------------------------------------------------------------------------


class CardRefused(RuntimeError):
    """The card child failed at load or mid-job: the parent latches and falls back."""


class JobFailed(RuntimeError):
    """This job failed on the engine for its own reasons (bad audio): the caller's 500."""


class ChildDied(CardRefused):
    pass


@dataclass
class Residence:
    proc: object
    conn: object
    device: str
    compute_type: str
    started: float
    last_job_end: float
    pid: Optional[int] = None
    load_s: Optional[float] = None
    aer_at_spawn: Optional[int] = None
    woke_card: Optional[bool] = None
    jobs: int = 0


@dataclass
class Engine:
    cfg: EngineConfig
    target: Callable = engine_main            # swapped by tests for a fake child
    ctx: object = field(default_factory=lambda: mp.get_context("spawn"))
    clock: Callable[[], float] = time.monotonic
    residence: Optional[Residence] = None
    card_refused: Optional[dict] = None

    # ---- facts for /health and the job file ----
    def state(self) -> dict:
        r = self.residence
        return {
            "mode": self.cfg.mode,
            "hold_min": int(self.cfg.hold_s // 60),
            "card_refused": dict(self.card_refused) if self.card_refused else None,
            "child": None if r is None else {
                "device": r.device, "compute_type": r.compute_type, "pid": r.pid,
                "since": int(time.time() - (self.clock() - r.started)),
                "idle_s": int(self.clock() - r.last_job_end), "jobs": r.jobs,
                "alive": bool(r.proc.is_alive()),
            },
        }

    # ---- residence lifecycle ----
    def _spawn(self, device: str) -> Residence:
        compute = self.cfg.card_compute if device == "cuda" else self.cfg.cpu_compute
        spec = {"model": self.cfg.model, "device": device, "compute_type": compute,
                "cpu_threads": self.cfg.cpu_threads, "gpu_bdf": self.cfg.gpu_bdf,
                "sysfs": self.cfg.sysfs, "dev": self.cfg.dev}
        woke = None
        aer0 = None
        if device == "cuda":
            st = runtime_status(self.cfg)
            woke = (st == "suspended") if st is not None else None
            aer0 = aer_correctable(self.cfg)
        parent_conn, child_conn = self.ctx.Pipe()
        proc = self.ctx.Process(target=self.target, args=(child_conn, spec), name=f"whisper-engine-{device}", daemon=True)
        proc.start()
        child_conn.close()
        now = self.clock()
        r = Residence(proc=proc, conn=parent_conn, device=device, compute_type=compute,
                      started=now, last_job_end=now, aer_at_spawn=aer0, woke_card=woke)
        kind, payload = self._recv(r, timeout=900.0)
        if kind == "ready":
            r.pid = payload.get("pid") or proc.pid
            r.load_s = payload.get("load_s")
            logger.info("engine child %s on %s/%s ready in %ss (pid %s)", proc.name, device, compute, r.load_s, r.pid)
            return r
        self._reap(r)
        msg = payload.get("message", "no ready") if isinstance(payload, dict) else str(payload)
        if device == "cuda":
            raise CardRefused(f"load: {msg}")
        raise JobFailed(f"cpu engine failed to load: {msg}")

    def _recv(self, r: Residence, timeout: float) -> tuple:
        """One message, or a verdict on a dead child — a pipe that never speaks again is
        a dead child, never a hang (the timeout is the backstop)."""
        deadline = self.clock() + timeout
        while True:
            if r.conn.poll(1.0):
                try:
                    return r.conn.recv()
                except (EOFError, OSError):
                    r.proc.join(5)   # the exit code is only known once it is reaped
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
        logger.info("engine child on %s: %s (idle %.0fs, %d jobs)", r.device, why, self.clock() - r.last_job_end, r.jobs)
        try:
            if r.proc.is_alive():
                r.conn.send(("quit",))
        except (OSError, ValueError):
            pass
        self._reap(r)

    def expire_if_idle(self) -> bool:
        """The hold (ADR-0083 §2): quit the child `hold` after its last job. True when it did."""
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
        logger.error("CARD REFUSED — falling back to the CPU for the rest of this process's life: %s", reason)

    def refuse_card(self, reason: str) -> None:
        """Latch a refusal the engine could not have seen itself. The door is the one caller.

        The door takes this job's card ticket before the engine is asked for anything
        ([[gpu-job-queue]]), so a queue it cannot reach is a card it cannot have — and the
        engine would otherwise route the job straight onto the card with no turn, which is
        the single thing the queue exists to prevent.

        The latch's lifetime matches the fault rather than exceeding it: the queue directory
        is a bind mount, and a bind resolves its source once, so a queue that has gone
        cannot come back without this container restarting. route() then names the CPU for
        every job — whisper's declared fallback (ADR-0083 §3), and the reason it degrades
        here where the speech engine refuses is Daniel's, 2026-09-12: *"whisper's output is
        identical"*. The CPU gives back the same transcript; Kokoro gives back a different
        voice.
        """
        self._latch(reason)

    def wants_card(self) -> bool:
        """Would the next job open the card? The DOOR asks this before taking a ticket: a CPU
        job needs no turn and must not take one, or it would hold a place in a queue for a
        resource it never touches."""
        return route(self.cfg, self.card_refused)[0] == "cuda"

    def ensure(self) -> tuple[Residence, str]:
        """The residence for the next job, routed now — spawning, or replacing a child
        whose device the route no longer names (the sentinel appeared)."""
        device, why = route(self.cfg, self.card_refused)
        r = self.residence
        if r is not None and (r.device != device or not r.proc.is_alive()):
            self.quit(f"route says {device} ({why})")
            r = None
        if r is None:
            try:
                r = self._spawn(device)
            except CardRefused as exc:
                self._latch(str(exc))
                device, why = route(self.cfg, self.card_refused)
                r = self._spawn(device)
            self.residence = r
        return r, why

    # ---- the job ----
    def transcribe(self, path: str, kwargs: dict, want_words: bool,
                   turn: Optional[gpuqueue.Turn] = None,
                   on_queue_wait: Optional[Callable[[int], None]] = None) -> Iterator[tuple]:
        """Events for one job: ("start", {device, compute_type, fallback}), ("info", …),
        ("segment", …) …, ("done", receipt). A card-class failure yields ("start", …) again
        on the CPU child and re-runs the job ONCE — the progress the wall reads restarts
        from zero, honestly. A job-class failure raises JobFailed.

        `turn` is this job's place in the card queue, already TAKEN by the door at arrival
        ([[gpu-job-queue]]). This method waits on it before opening the card and gives it up
        the moment the job stops needing the card — never the other way round. The caller
        releases it again in a finally; release is idempotent.
        """
        attempt = 0
        while True:
            attempt += 1
            # Wait for the card BEFORE spawning: loading the model is card work, so the turn
            # has to cover it (gpuqueue.py, "the turn covers the whole residence").
            if turn is not None and self.wants_card() and not turn.holding:
                waited = turn.wait(on_wait=on_queue_wait)
                logger.info("card queue: our turn after %.1fs (ticket %s)", waited, turn.name)
            r, why = self.ensure()
            # ensure() may have fallen back to the CPU inside itself (a refusal at load). A CPU
            # job holds no turn: keeping one would block every other consumer for the whole of
            # a decode that never touches the card.
            if turn is not None and turn.holding and r.device != "cuda":
                logger.warning("on the CPU (%s) — giving the card back to the queue", why)
                turn.release()
            fallback = None if r.device == "cuda" else (why if self.cfg.mode == "card" else None)
            yield ("start", {"device": r.device, "compute_type": r.compute_type, "fallback": fallback})
            aer_before = aer_correctable(self.cfg) if r.device == "cuda" else None
            t0 = self.clock()
            try:
                r.conn.send(("transcribe", path, kwargs, want_words))
            except (OSError, ValueError) as exc:
                self._reap(r)
                raise ChildDied(f"send failed: {exc}")
            while True:
                kind, payload = self._recv(r, timeout=4 * 3600.0)
                if kind in ("info", "segment"):
                    yield (kind, payload)
                    continue
                if kind == "done":
                    r.jobs += 1
                    r.last_job_end = self.clock()
                    receipt = {
                        "device": r.device, "compute_type": r.compute_type,
                        "allocator": self.cfg.allocator if r.device == "cuda" else None,
                        "engine_s": round(self.clock() - t0, 1),
                        "load_s": r.load_s, "residence_jobs": r.jobs,
                        "woke_card": r.woke_card if r.device == "cuda" else None,
                        "vram_kb": child_vram_kb(self.cfg, r.pid) if (r.device == "cuda" and r.pid) else None,
                        "aer_delta": None,
                        "fallback": fallback,
                    }
                    if r.device == "cuda":
                        after = aer_correctable(self.cfg)
                        receipt["aer_delta"] = (after - aer_before) if (after is not None and aer_before is not None) else None
                    for k in ("vram_kb", "aer_delta", "woke_card"):
                        if r.device == "cuda" and receipt[k] is None:
                            receipt[k] = "unread"
                    if turn is not None:
                        receipt["queue_waited_s"] = turn.waited_s
                        receipt["queue_ticket"] = turn.n
                    # THE CARD HOLDS NOTHING BETWEEN JOBS (ADR-0083 §2 amended): at hold 0 the
                    # child exits here, inside the turn, so the next consumer's first act is not
                    # to find our model still resident. quit() reaps, which is why the caller's
                    # release() — after this generator finishes — lands after the child is gone.
                    if self.cfg.hold_s <= 0:
                        self.quit("job done — the card holds nothing between jobs")
                    yield ("done", receipt)
                    return
                # error / died / timeout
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
                # a card-class error, a death or a silence: the residence is over
                self._reap(r)
                if r.device == "cuda" and attempt == 1:
                    self._latch(reason)
                    if turn is not None and turn.holding:
                        turn.release()   # the re-run is on the CPU and needs no card
                    break  # re-run once on the CPU
                raise ChildDied(f"{r.device} engine: {reason}")
