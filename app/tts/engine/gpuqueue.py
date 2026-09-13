"""The card queue: one job on the R9700 at a time, in the order the jobs arrived.

WHY THIS EXISTS. Three consumers do not fit in 31.86 GiB, and until 2026-09-12 the two that
existed each kept their model loaded for thirty minutes past their last job — 4.83 GiB
(whisper) and 9.5 GiB (the speech engine) — so a third, needing more than half the card, could
not load at all. Its only way in was to wait out a timer. [measured 2026-09-12] that timer was
paying 67:1: a 26.9 s render, whose model took 7.5 s to load, held the card for 1811 s
afterwards and no second job came. Daniel's answer was to stop holding anything: the model
unloads when its job ends, and jobs take turns. ADR-0083 §2 and §4 carry the amendment.

TWO PROPERTIES, DELIBERATELY DIFFERENT IN KIND.

  * SEQUENTIAL is kernel-enforced — `flock(LOCK_EX)` on `turn.lock`. A consumer that ignores
    the ticket queue still cannot run beside another one.
  * FIFO is cooperative — the ticket order. A consumer that ignores its ticket becomes
    unfair, never unsafe. Every consumer of this card is written by the estate, which is what
    makes cooperation the right price for needing no daemon in front of the card.

WHY flock AND NOTHING ELSE. No pod on this estate shares a PID namespace, so no consumer can
see another's processes and nothing PID-based works across them. A flock is held by an OPEN
FILE and released by the kernel when the holder dies — so a dead waiter needs no reaper, no
timeout and no sweeper. And it works on an fd opened O_RDONLY [measured 2026-09-12], so
`turn.lock` is mode 0644 root-owned and neither whisper's uid 1500 nor the speech engine's
uid 0 needs write permission on it.

THE TURN COVERS THE WHOLE RESIDENCE, NOT THE COMPUTE. The model loads inside the turn and the
child exits inside it. Releasing when the last chunk is done would let the next job start
loading while this one's model is still on the card — two models resident at once, which is
precisely what this exists to prevent. So: release AFTER the child has been reaped.

A TURN IS FOR CARD WORK ONLY. whisper's CPU fallback needs no card and must not hold one
(Daniel, 2026-09-12: the CPU paths are "meant for when the card is not working at all", never
a way to skip the line — which is also what ADR-0083 §3 says). A caller takes a ticket only
for card work, and drops it the moment it falls back.

WAITING IS UNBOUNDED, BY DECISION. Daniel, 2026-09-12: "even hours long, wait behind another
job is explicitly accepted". There is therefore no timeout branch here, and no third verdict:
a job gets the card or it is still waiting for it.

A WAIT KEEPS SAYING SO ([[gpu-work-on-the-wall]]). A consumer's state file is its liveness
clock: the wall's readers (hoststats, recording-stats) call a job file that has not moved for
600 s a consumer that died mid-job, and drop it. The first version announced a wait ONCE, so
any wait longer than ten minutes — which the paragraph above accepts — read on the wall as a
dead whisper. So `on_wait` fires when the wait begins, whenever the number ahead changes, and
at least every HEARTBEAT_S while it lasts. A reader that wants to know how LONG a job has
waited reads the start the consumer records, never the age of the file — a heartbeat makes
that age meaningless by design (hosts/msa2/tts-lane-check).

THE RIGS' HOLE IS CLOSED. The bake-off rigs (app/*/tools/bakeoff/bench/compose.yaml) held
card grants of their own and took no turns; the teardown of 2026-09-12 commented both grants
out ([[tts-bakeoff-teardown]]). A rig that ever gets one back owes the same turn first.

⚠ COPIED between app/whisper/app/ and app/tts/engine/, deliberately, the way card.py is: the
two engines cannot share a python module — whisper's image is nix-built from nixpkgs and the
speech engine rides a vendor image the estate installs nothing into (ADR-0085 §3) — so a
shared package would need a build mechanism the estate does not have. A fix to one is
knowingly applied to the other.
"""
from __future__ import annotations

import errno
import fcntl
import os
import time
from typing import Callable, Optional

TURN_LOCK = "turn.lock"
SEQ = "seq"
QUEUE = "queue"
POLL_S = 0.25
# How often a waiting job re-announces itself when nothing about its place has changed. A
# tenth of the readers' 600 s "died mid-job" rule, so a waiting consumer is never mistaken for
# a dead one, and slow enough that an hours-long wait writes its state file a few dozen times
# an hour rather than four times a second.
HEARTBEAT_S = 60.0
# Zero-padded to a fixed width so a plain lexicographic sort of the directory IS numeric
# ticket order — no parsing, and `name < self.name` is a valid "arrived before me" test.
WIDTH = 20


class QueueUnavailable(RuntimeError):
    """The queue is absent or unusable. The caller refuses the job rather than running
    unsequenced: a consumer that cannot take its turn IS the unmanaged second model on the
    card that this whole mechanism exists to prevent."""


def _try_lock(fd: int) -> bool:
    """LOCK_EX|LOCK_NB: True = ours now, False = someone alive holds it."""
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as exc:
        if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
            return False
        raise


def check(dir_: str) -> None:
    """The startup assertion. A granted pod that cannot reach its queue must say so at
    startup rather than discover it on the first job, because the failure it prevents —
    two models on the card — is invisible until the card is full."""
    for path, mode, why in (
        (dir_, os.R_OK | os.X_OK, "the queue directory"),
        (os.path.join(dir_, SEQ), os.R_OK | os.W_OK, "the ticket counter"),
        (os.path.join(dir_, TURN_LOCK), os.R_OK, "the turn lock"),
        (os.path.join(dir_, QUEUE), os.R_OK | os.W_OK | os.X_OK, "the ticket directory"),
    ):
        if not os.access(path, mode):
            raise QueueUnavailable(
                f"{why} {path} is not accessible — this pod was not handed the card queue "
                f"(manamesh.gpu.dgpu.queueDir; the mount is named in this pod's compose.yaml "
                f"and modules/service-pod.nix asserts it)")


class Turn:
    """One job's place in the card queue, and then its exclusive hold on the card.

    take() at arrival -> wait() on the worker thread -> release() after the child is reaped.
    """

    def __init__(self, dir_: str, who: str, poll_s: float = POLL_S,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 heartbeat_s: float = HEARTBEAT_S):
        self.dir = dir_
        self.who = who
        self.poll_s = poll_s
        self.heartbeat_s = heartbeat_s
        self._sleep = sleep
        self._clock = clock
        self.n: Optional[int] = None
        self.name = ""
        self.waited_s: Optional[float] = None
        self._path = ""
        self._ticket_fd: Optional[int] = None
        self._turn_fd: Optional[int] = None

    # ---- the ticket ----

    def _next_seq(self) -> int:
        """A strictly monotonic ticket number, taken under the counter's own small lock.

        NOT the clock: `time.time_ns()` would reorder tickets across an NTP step, and this
        costs eight lines. A consumer that dies mid-increment simply fails to advance it.
        """
        path = os.path.join(self.dir, SEQ)
        try:
            fd = os.open(path, os.O_RDWR)
        except OSError as exc:
            raise QueueUnavailable(f"{path}: {exc}") from exc
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)          # blocking: held for microseconds
            raw = os.read(fd, 64).strip() or b"0"
            n = int(raw) + 1
            os.lseek(fd, 0, os.SEEK_SET)
            os.truncate(fd, 0)
            os.write(fd, str(n).encode())
            return n
        finally:
            os.close(fd)                            # closing releases the lock

    def take(self) -> int:
        """Take a ticket. Call this the moment a job ARRIVES — before it queues in-process.

        That is what makes the order wall-clock rather than per-consumer: a second whisper
        job arriving while the speech engine is already waiting gets a LATER number and goes
        second, which is the behaviour Daniel asked for (2026-09-12).
        """
        if self._ticket_fd is not None:
            raise QueueUnavailable("take() twice on one Turn")
        qdir = os.path.join(self.dir, QUEUE)
        n = self._next_seq()
        name = f"{n:0{WIDTH}d}"
        # ⚠ LOCK IT WHILE IT IS STILL INVISIBLE, then rename it into place. A ticket created
        # in the queue directory and locked a moment later is visible-but-unlocked in that
        # window — another consumer reads it as stale (lockable => its owner died) and moves
        # past it, and this job then waits for ever behind a queue that has forgotten it.
        tmp = os.path.join(qdir, f".{self.who}-{os.getpid()}-{name}")
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o644)
        try:
            os.write(fd, f"{self.who} pid={os.getpid()} at={int(time.time())}\n".encode())
            if not _try_lock(fd):
                raise QueueUnavailable(f"a freshly created ticket {tmp} was already locked")
            os.rename(tmp, os.path.join(qdir, name))
        except BaseException:
            os.close(fd)
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        self.n, self.name = n, name
        self._path = os.path.join(qdir, name)
        self._ticket_fd = fd
        return n

    # ---- the queue ----

    def ahead(self) -> list[str]:
        """Live ticket names that arrived before ours.

        A ticket whose owner died is LOCKABLE, and is ignored rather than deleted: unlinking
        another consumer's file would need write access across uid 1500 and uid 0 that
        nothing here should have. A corpse is inert — it sorts where it sorts and everyone
        steps past it — and systemd-tmpfiles ages it out (modules/gpu.nix).
        """
        qdir = os.path.join(self.dir, QUEUE)
        out = []
        for name in sorted(os.listdir(qdir)):
            if name.startswith(".") or name >= self.name:
                continue                      # fixed width => a name sort is a number sort
            path = os.path.join(qdir, name)
            try:
                fd = os.open(path, os.O_RDONLY)
            except OSError:
                continue                      # vanished between listdir and open
            try:
                if not _try_lock(fd):
                    out.append(name)          # refused => its owner is alive and waiting
            finally:
                os.close(fd)                  # releases anything we took probing
        return out

    def position(self) -> int:
        """How many live jobs are ahead of this one. 0 = next (or running)."""
        return len(self.ahead()) if self._ticket_fd is not None else 0

    def wait(self, on_wait: Optional[Callable[[int], None]] = None) -> float:
        """Block until this ticket is at the head AND the card is free, then hold the card.

        Unbounded, by decision (Daniel, 2026-09-12) — the CPU fallbacks are for a card that
        is not working, never for a card that is busy. `on_wait` is called with the number
        of jobs ahead when the wait begins, again whenever that number changes, and at least
        every `heartbeat_s` while the wait lasts, so the caller's log and state file keep
        saying WAITING rather than going quiet (module docstring, "a wait keeps saying so").
        """
        if self._ticket_fd is None:
            raise QueueUnavailable("wait() before take()")
        t0 = self._clock()
        said_at: Optional[float] = None
        said_n: Optional[int] = None
        while True:
            ahead = self.ahead()
            if not ahead:
                fd = os.open(os.path.join(self.dir, TURN_LOCK), os.O_RDONLY)
                if _try_lock(fd):
                    self._turn_fd = fd
                    self.waited_s = round(self._clock() - t0, 1)
                    return self.waited_s
                os.close(fd)
            if on_wait is not None:
                n, now = len(ahead), self._clock()
                if said_at is None or n != said_n or now - said_at >= self.heartbeat_s:
                    on_wait(n)
                    said_at, said_n = now, n
            self._sleep(self.poll_s)

    @property
    def holding(self) -> bool:
        return self._turn_fd is not None

    def release(self) -> None:
        """Give the card back, and leave the queue.

        ⚠ Call this AFTER the child has been reaped, not after the last chunk — otherwise the
        next job loads its model while this one is still resident, which is the one thing the
        turn exists to prevent. Idempotent, so it is safe in a `finally`.
        """
        if self._turn_fd is not None:
            os.close(self._turn_fd)           # the kernel releases the turn
            self._turn_fd = None
        if self._ticket_fd is not None:
            try:
                os.unlink(self._path)         # our own ticket: always permitted
            except OSError:
                pass
            os.close(self._ticket_fd)
            self._ticket_fd = None
