"""The card queue's suite — every branch fired, including the ones that only happen when
something dies (gpuqueue.py, [[gpu-job-queue]], ADR-0083 §2/§4).

What is pinned here is the pair of properties the design rests on: FIFO by ticket order, and
mutual exclusion by flock. Both are testable without a card, which is the point of putting
them in a module of their own.

⚠ COPIED between app/whisper/app/ and app/tts/engine/ with gpuqueue.py itself — see that
file's note on why the two engines cannot share a module.
"""
from __future__ import annotations

import fcntl
import os
import tempfile
import unittest

try:
    from app import gpuqueue as q          # whisper's layout
except ImportError:                        # pragma: no cover - the speech engine's layout
    from . import gpuqueue as q


def make_queue(root: str) -> str:
    """The directory modules/gpu.nix's tmpfiles rules produce, built by hand."""
    os.makedirs(os.path.join(root, q.QUEUE), exist_ok=True)
    with open(os.path.join(root, q.SEQ), "w") as fh:
        fh.write("0")
    open(os.path.join(root, q.TURN_LOCK), "w").close()
    return root


class Stopped(RuntimeError):
    """A fake sleep's way of saying "it was still waiting when I gave up"."""


def fake_sleep(limit: int):
    """A sleep that never sleeps and gives up after `limit` polls, so a test can prove a
    wait did NOT acquire without actually waiting for anything."""
    state = {"n": 0}

    def _sleep(_seconds: float) -> None:
        state["n"] += 1
        if state["n"] >= limit:
            raise Stopped(f"still waiting after {state['n']} polls")
    return _sleep, state


class QueueFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = make_queue(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def turn(self, who="t", **kw):
        t = q.Turn(self.dir, who, poll_s=0, **kw)
        self.addCleanup(t.release)
        return t


class TestCheck(QueueFixture):
    def test_a_complete_queue_passes(self):
        q.check(self.dir)                                  # must not raise

    def test_a_missing_queue_is_refused_by_name(self):
        with self.assertRaises(q.QueueUnavailable) as ctx:
            q.check(os.path.join(self.dir, "nope"))
        self.assertIn("not accessible", str(ctx.exception))

    def test_a_queue_missing_only_its_counter_is_refused(self):
        os.unlink(os.path.join(self.dir, q.SEQ))
        with self.assertRaises(q.QueueUnavailable) as ctx:
            q.check(self.dir)
        self.assertIn("ticket counter", str(ctx.exception))

    def test_a_queue_missing_only_its_turn_lock_is_refused(self):
        os.unlink(os.path.join(self.dir, q.TURN_LOCK))
        with self.assertRaises(q.QueueUnavailable) as ctx:
            q.check(self.dir)
        self.assertIn("turn lock", str(ctx.exception))


class TestTicket(QueueFixture):
    def test_numbers_are_monotonic_and_fixed_width(self):
        a, b, c = self.turn("a"), self.turn("b"), self.turn("c")
        self.assertEqual([a.take(), b.take(), c.take()], [1, 2, 3])
        for t in (a, b, c):
            self.assertEqual(len(t.name), q.WIDTH)
        # fixed width is what makes a lexicographic sort a numeric one
        self.assertEqual(sorted([c.name, a.name, b.name]), [a.name, b.name, c.name])

    def test_the_counter_survives_a_fresh_reader(self):
        self.turn("a").take()
        with open(os.path.join(self.dir, q.SEQ)) as fh:
            self.assertEqual(fh.read().strip(), "1")
        self.assertEqual(self.turn("b").take(), 2)

    def test_a_published_ticket_is_already_locked(self):
        """The window this closes: a ticket visible but not yet locked reads as a corpse to
        anyone scanning, who then steps past it for ever."""
        t = self.turn("a")
        t.take()
        fd = os.open(os.path.join(self.dir, q.QUEUE, t.name), os.O_RDONLY)
        self.addCleanup(os.close, fd)
        self.assertFalse(q._try_lock(fd), "a published ticket must be held by its owner")

    def test_no_dotfile_is_left_behind(self):
        self.turn("a").take()
        names = os.listdir(os.path.join(self.dir, q.QUEUE))
        self.assertEqual([n for n in names if n.startswith(".")], [])

    def test_take_twice_is_refused(self):
        t = self.turn("a")
        t.take()
        with self.assertRaises(q.QueueUnavailable):
            t.take()

    def test_a_broken_counter_is_refused_not_guessed(self):
        os.unlink(os.path.join(self.dir, q.SEQ))
        with self.assertRaises(q.QueueUnavailable):
            self.turn("a").take()


class TestFifo(QueueFixture):
    def test_the_first_ticket_goes_first(self):
        first, second = self.turn("first"), self.turn("second")
        first.take()
        second.take()
        self.assertEqual(first.ahead(), [])
        self.assertEqual(second.ahead(), [first.name])
        self.assertEqual(second.position(), 1)

    def test_a_later_arrival_waits_even_from_the_same_consumer(self):
        """Daniel's scenario: whisper is running, the speech engine asks, a SECOND whisper
        job arrives. The second whisper job is behind the speech engine, not in front of it."""
        whisper1, higgs, whisper2 = self.turn("whisper"), self.turn("higgs"), self.turn("whisper")
        whisper1.take()
        higgs.take()
        whisper2.take()
        self.assertEqual(whisper2.ahead(), [whisper1.name, higgs.name])
        whisper1.release()
        self.assertEqual(higgs.ahead(), [])
        self.assertEqual(whisper2.ahead(), [higgs.name])

    def test_a_dead_waiters_ticket_is_stepped_over_not_waited_on(self):
        """The corpse case: a consumer killed between take() and release() leaves a ticket
        nobody holds. It must not stall the queue, and it must not be deleted either."""
        corpse = os.path.join(self.dir, q.QUEUE, f"{1:0{q.WIDTH}d}")
        open(corpse, "w").close()
        t = self.turn("live")
        t._next_seq()                      # burn 1 so ours sorts after the corpse
        t.take()
        self.assertEqual(t.ahead(), [], "an unlocked ticket is a corpse, not a waiter")
        self.assertTrue(os.path.exists(corpse), "corpses are aged out by tmpfiles, not unlinked here")

    def test_a_ticket_that_vanishes_mid_scan_is_not_counted(self):
        t = self.turn("live")
        t._next_seq()
        t.take()
        # no file at all for number 1: listdir saw it, open did not
        self.assertEqual(t.ahead(), [])


class TestSequential(QueueFixture):
    def test_the_head_of_the_queue_gets_the_card(self):
        t = self.turn("only")
        t.take()
        self.assertEqual(t.wait(), 0.0 if t.waited_s == 0.0 else t.waited_s)
        self.assertTrue(t.holding)

    def test_two_jobs_cannot_hold_the_card_at_once(self):
        first, second = self.turn("first"), self.turn("second")
        first.take()
        second.take()
        first.wait()
        sleep, state = fake_sleep(3)
        second._sleep = sleep
        with self.assertRaises(Stopped):
            second.wait()
        self.assertFalse(second.holding)
        self.assertGreaterEqual(state["n"], 3)

    def test_the_card_passes_to_the_next_on_release(self):
        first, second = self.turn("first"), self.turn("second")
        first.take()
        second.take()
        first.wait()
        first.release()
        second.wait()                       # would block for ever if the turn leaked
        self.assertTrue(second.holding)

    def test_a_head_ticket_still_waits_on_a_turn_held_without_one(self):
        """The kernel's half of the contract: even a consumer that skipped the queue
        entirely cannot be run beside. Unfair, never unsafe."""
        rogue = os.open(os.path.join(self.dir, q.TURN_LOCK), os.O_RDONLY)
        self.addCleanup(os.close, rogue)
        fcntl.flock(rogue, fcntl.LOCK_EX)
        t = self.turn("polite")
        t.take()
        sleep, _ = fake_sleep(2)
        t._sleep = sleep
        with self.assertRaises(Stopped):
            t.wait()
        self.assertFalse(t.holding)

    def test_wait_before_take_is_refused(self):
        with self.assertRaises(q.QueueUnavailable):
            self.turn("a").wait()

    def test_on_wait_is_announced_when_the_wait_begins_with_the_depth(self):
        first, second = self.turn("first"), self.turn("second")
        first.take()
        second.take()
        first.wait()
        seen = []
        sleep, _ = fake_sleep(4)
        second._sleep = sleep
        with self.assertRaises(Stopped):
            second.wait(on_wait=seen.append)
        self.assertEqual(seen, [1], "four quick polls, nothing changed: said once, one ahead")

    def test_a_long_wait_keeps_saying_so(self):
        """The wall reads a job file that stops moving for 600 s as a dead consumer
        ([[gpu-work-on-the-wall]]), so a wait re-announces itself on the heartbeat — and
        only on the heartbeat, not on every quarter-second poll."""
        first, second = self.turn("first"), self.turn("second", heartbeat_s=60)
        first.take()
        second.take()
        first.wait()
        clock = {"t": 0.0, "polls": 0}

        def sleep(_s):
            clock["polls"] += 1
            clock["t"] += 25.0                    # each poll, 25 s pass
            if clock["polls"] >= 10:
                raise Stopped("gave up")
        second._sleep, second._clock = sleep, lambda: clock["t"]
        seen = []
        with self.assertRaises(Stopped):
            second.wait(on_wait=lambda n: seen.append((clock["t"], n)))
        # said at 0, then at the first poll at or past 60 s after the last saying: 75, 150, 225
        self.assertEqual(seen, [(0.0, 1), (75.0, 1), (150.0, 1), (225.0, 1)])

    def test_a_change_in_depth_is_said_at_once(self):
        first, second, third = self.turn("first"), self.turn("second"), self.turn("third")
        first.take()
        second.take()
        third.take()
        first.wait()
        seen = []
        state = {"polls": 0}

        def sleep(_s):
            state["polls"] += 1
            if state["polls"] == 2:
                second.release()                  # the job ahead gives up mid-wait
            if state["polls"] >= 4:
                raise Stopped("gave up")
        third._sleep = sleep
        with self.assertRaises(Stopped):
            third.wait(on_wait=seen.append)
        self.assertEqual(seen, [2, 1], "two ahead, then one — said the poll it changed")


class TestRelease(QueueFixture):
    def test_release_drops_the_ticket_and_the_turn(self):
        t = self.turn("a")
        t.take()
        name = t.name
        t.wait()
        t.release()
        self.assertFalse(t.holding)
        self.assertNotIn(name, os.listdir(os.path.join(self.dir, q.QUEUE)))

    def test_release_is_idempotent(self):
        t = self.turn("a")
        t.take()
        t.wait()
        t.release()
        t.release()                         # safe in a finally, called twice on a sad path

    def test_release_without_a_turn_is_safe(self):
        t = self.turn("a")
        t.take()
        t.release()                         # gave up while still queued

    def test_release_before_take_is_safe(self):
        self.turn("a").release()

    def test_a_queued_job_that_gives_up_frees_the_queue(self):
        first, second = self.turn("first"), self.turn("second")
        first.take()
        second.take()
        first.release()                     # never waited, just left
        self.assertEqual(second.ahead(), [])


if __name__ == "__main__":
    unittest.main()
