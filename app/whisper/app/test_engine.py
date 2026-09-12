"""Tests for the engine ([[whisper-card-lane]]): the startup refusals, the route, the
card checks against fake sysfs/proc trees, and the supervisor driving a FAKE child that
speaks the real protocol in a real spawned process — so the fallback, the latch, the hold
and the parent-death exit are exercised across a real pipe, with no model anywhere.
"""

import multiprocessing as mp
import os
import tempfile
import time
import unittest

from app import engine as eng
from app import gpuqueue
from app import test_gpuqueue


# ---------------------------------------------------------------------------
# The fake child. Module-level so the spawn context can import it; the scenario rides
# in spec["model"] (the real child reads a model name there).
# ---------------------------------------------------------------------------

def _seg(i, a, b):
    return {"id": i, "start": a, "end": b, "text": f" seg {i}", "temperature": 0.0,
            "avg_logprob": -0.2, "compression_ratio": 1.1, "no_speech_prob": 0.01}


def fake_child(conn, spec):
    scenario, device = spec["model"], spec["device"]
    if scenario == "load-fail" and device == "cuda":
        conn.send(("error", {"class": "card", "phase": "load", "message": "RuntimeError: hipErrorNoDevice"}))
        return
    conn.send(("ready", {"device": device, "compute_type": spec["compute_type"], "load_s": 0.1, "pid": os.getpid()}))
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            return
        if msg[0] == "quit":
            return
        if scenario == "job-fail":
            conn.send(("error", {"class": "job", "phase": "job", "message": "ValueError: bad audio"}))
            continue
        if scenario == "die-mid" and device == "cuda":
            conn.send(("info", {"duration": 10.0, "language": "de"}))
            conn.send(("segment", _seg(0, 0.0, 2.0)))
            os._exit(134)  # the abort a HIP page fault ends in
        if scenario == "card-error-mid" and device == "cuda":
            conn.send(("error", {"class": "card", "phase": "job", "message": "RuntimeError: HIP page fault"}))
            return
        conn.send(("info", {"duration": 10.0, "language": "de"}))
        conn.send(("segment", _seg(0, 0.0, 3.5)))
        conn.send(("segment", _seg(1, 3.5, 7.2)))
        conn.send(("done", {}))


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _cfg(mode="card", model="ok", tmp=None, hold_s=1800.0):
    d = tmp or tempfile.mkdtemp()
    return eng.EngineConfig(model=model, mode=mode, cpu_threads=2, hold_s=hold_s,
                            state_dir=d, gpu_bdf="0000:06:00.0" if mode == "card" else "",
                            root_port="0000:00:01.1" if mode == "card" else "",
                            sysfs=os.path.join(d, "sys"), dev=os.path.join(d, "dev"),
                            proc=os.path.join(d, "proc"), allocator="cub_caching")


def _engine(cfg, clock=None):
    return eng.Engine(cfg, target=fake_child, ctx=mp.get_context("spawn"), clock=clock or time.monotonic)


def _run(e, path="/nonexistent", **kw):
    return list(e.transcribe(path, {"beam_size": 5}, False, **kw))


class TestCardQueue(unittest.TestCase):
    """The engine's USE of the card queue ([[gpu-job-queue]], ADR-0083 §2/§4 amended). The
    queue's own mechanics are test_gpuqueue.py; what is pinned here is that this engine waits
    before it opens the card, gives the card back when it stops needing it, and leaves nothing
    loaded when its job ends."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.queue = test_gpuqueue.make_queue(os.path.join(self.tmp.name, "q"))
        self.state = os.path.join(self.tmp.name, "state")
        os.makedirs(self.state, exist_ok=True)

    def _cfg(self, mode="card", model="ok", hold_s=0.0):
        cfg = _cfg(mode=mode, model=model, tmp=self.state, hold_s=hold_s)
        cfg.queue_dir = self.queue
        return cfg

    def turn(self, who="other"):
        t = gpuqueue.Turn(self.queue, who, poll_s=0)
        self.addCleanup(t.release)
        return t

    def test_wants_card_is_what_the_door_asks(self):
        self.assertTrue(_engine(self._cfg("card")).wants_card())
        self.assertFalse(_engine(self._cfg("cpu")).wants_card())
        e = _engine(self._cfg("card"))
        e.card_refused = {"reason": "latched", "at": 0}
        self.assertFalse(e.wants_card(), "a latched engine is on the CPU and takes no turn")

    def test_the_card_is_not_opened_before_the_turn_arrives(self):
        """The whole point, and the one that would be invisible if it broke: no child is
        spawned — no model loaded, no VRAM taken — while another consumer holds the card."""
        other = self.turn("neighbour")
        other.take()
        other.wait()

        e = _engine(self._cfg("card"))
        self.addCleanup(e.quit)
        mine = self.turn("whisper")
        mine.take()
        polls = []
        mine._sleep = lambda _s: (polls.append(1), None) if len(polls) < 3 else (_ for _ in ()).throw(
            TimeoutError("still waiting"))
        with self.assertRaises(TimeoutError):
            _run(e, turn=mine)
        self.assertIsNone(e.residence, "nothing was spawned while the neighbour held the card")

    def test_the_job_runs_once_the_neighbour_leaves(self):
        other = self.turn("neighbour")
        other.take()
        other.wait()
        other.release()

        e = _engine(self._cfg("card"))
        self.addCleanup(e.quit)
        mine = self.turn("whisper")
        mine.take()
        kinds = [k for k, _ in _run(e, turn=mine)]
        self.assertEqual(kinds, ["start", "info", "segment", "segment", "done"])
        self.assertTrue(mine.holding, "the turn is still held when the generator returns")

    def test_a_zero_hold_unloads_at_the_end_of_the_job(self):
        """ADR-0083 §2 amended: nothing stays on the card between jobs, and the child is gone
        BEFORE the door releases the turn — otherwise the next consumer loads its model beside
        ours."""
        e = _engine(self._cfg("card", hold_s=0.0))
        mine = self.turn("whisper")
        mine.take()
        events = _run(e, turn=mine)
        self.assertEqual(events[-1][0], "done")
        self.assertIsNone(e.residence, "the child quit at the end of its own job")

    def test_a_nonzero_hold_keeps_the_child(self):
        """The old behaviour still works, because the 28 GB consumer may want it back."""
        e = _engine(self._cfg("card", hold_s=1800.0))
        self.addCleanup(e.quit)
        mine = self.turn("whisper")
        mine.take()
        _run(e, turn=mine)
        self.assertIsNotNone(e.residence)

    def test_the_receipt_carries_the_wait(self):
        e = _engine(self._cfg("card"))
        self.addCleanup(e.quit)
        mine = self.turn("whisper")
        mine.take()
        receipt = dict(_run(e, turn=mine)[-1][1])
        self.assertEqual(receipt["queue_ticket"], mine.n)
        self.assertIsNotNone(receipt["queue_waited_s"])

    def test_a_fallback_to_the_cpu_gives_the_card_back(self):
        """A CPU decode can run for hours. Holding a card it never touches would block every
        other consumer for all of them — and the CPU path is for a card that is not working,
        never a way to skip the line (Daniel, 2026-09-12)."""
        e = _engine(self._cfg("card", model="load-fail"))
        self.addCleanup(e.quit)
        mine = self.turn("whisper")
        mine.take()
        events = _run(e, turn=mine)
        self.assertEqual(events[0][1]["device"], "cpu")
        self.assertIsNotNone(e.card_refused)
        self.assertFalse(mine.holding, "the turn was given back before the CPU decode")

    def test_a_card_failure_mid_job_gives_the_card_back_before_the_retry(self):
        e = _engine(self._cfg("card", model="card-error-mid"))
        self.addCleanup(e.quit)
        mine = self.turn("whisper")
        mine.take()
        devices = [p["device"] for k, p in _run(e, turn=mine) if k == "start"]
        self.assertEqual(devices, ["cuda", "cpu"])
        self.assertFalse(mine.holding)

    def test_no_turn_at_all_still_works(self):
        """A cpu-mode pod is handed no queue and must not need one."""
        e = _engine(_cfg("cpu", tmp=self.state))
        self.addCleanup(e.quit)
        self.assertEqual([k for k, _ in _run(e)][-1], "done")


# ---------------------------------------------------------------------------


class TestConfig(unittest.TestCase):
    base = {"WHISPER_MODEL": "large-v3", "WHISPER_STATE_FILE": "/var/lib/whisper-state/job.json",
            "GPU_BDF": "0000:06:00.0", "GPU_ROOT_PORT": "0000:00:01.1", "GPU_HOLD_MIN": "30",
            "CT2_CUDA_ALLOCATOR": "cub_caching", "WHISPER_CPU_THREADS": "8"}

    def setUp(self):
        # A REAL card queue ([[gpu-job-queue]]): config_from_env does not take the path on
        # trust — it checks at startup that the queue's files are reachable, because a
        # consumer that cannot take its turn must refuse rather than open the card
        # unsequenced. Every card-mode env below therefore carries one.
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.queue = test_gpuqueue.make_queue(self._tmp.name)
        self.base = dict(self.base, GPU_QUEUE_DIR=self.queue)

    def test_card_mode_needs_the_allocator(self):
        env = {**self.base, "WHISPER_DEVICE": "cuda"}
        del env["CT2_CUDA_ALLOCATOR"]
        with self.assertRaises(eng.StartupRefused) as cm:
            eng.config_from_env(env)
        self.assertIn("cub_caching", str(cm.exception))
        with self.assertRaises(eng.StartupRefused):
            eng.config_from_env({**self.base, "WHISPER_DEVICE": "cuda", "CT2_CUDA_ALLOCATOR": "cuda_malloc_async"})

    def test_card_mode_needs_the_queue_and_checks_it(self):
        """One job runs on this card at a time ([[gpu-job-queue]]): a consumer that cannot take
        its turn refuses to start rather than opening the card unsequenced."""
        env = {**self.base, "WHISPER_DEVICE": "cuda"}
        del env["GPU_QUEUE_DIR"]
        with self.assertRaises(eng.StartupRefused) as cm:
            eng.config_from_env(env)
        self.assertIn("GPU_QUEUE_DIR", str(cm.exception))
        # A path that is merely NAMED is not a queue: the files have to be there.
        with self.assertRaises(gpuqueue.QueueUnavailable):
            eng.config_from_env({**self.base, "WHISPER_DEVICE": "cuda",
                                 "GPU_QUEUE_DIR": os.path.join(self.queue, "nope")})

    def test_a_zero_hold_is_the_estates_posture_not_a_refusal(self):
        """ADR-0083 §2 amended: the model unloads when its job ends, so 0 is legal and means
        exactly that. The old `ints.positive` would have refused it."""
        cfg = eng.config_from_env({**self.base, "WHISPER_DEVICE": "cuda", "GPU_HOLD_MIN": "0"})
        self.assertEqual(cfg.hold_s, 0.0)

    def test_card_mode_needs_the_grant_and_the_hold(self):
        env = {**self.base, "WHISPER_DEVICE": "cuda"}
        del env["GPU_BDF"]
        with self.assertRaises(eng.StartupRefused):
            eng.config_from_env(env)
        env = {**self.base, "WHISPER_DEVICE": "cuda"}
        del env["GPU_HOLD_MIN"]
        with self.assertRaises(eng.StartupRefused):
            eng.config_from_env(env)

    def test_cpu_mode_needs_none_of_it(self):
        cfg = eng.config_from_env({"WHISPER_DEVICE": "cpu", "WHISPER_MODEL": "large-v3"})
        self.assertEqual(cfg.mode, "cpu")
        self.assertEqual(cfg.hold_s, 1800.0)

    def test_auto_is_card_iff_granted(self):
        self.assertEqual(eng.config_from_env({**self.base, "WHISPER_DEVICE": "auto"}).mode, "card")
        env = {**self.base, "WHISPER_DEVICE": "auto"}
        del env["GPU_BDF"]
        self.assertEqual(eng.config_from_env(env).mode, "cpu")

    def test_card_config_facts(self):
        cfg = eng.config_from_env({**self.base, "WHISPER_DEVICE": "cuda", "GPU_HOLD_MIN": "45"})
        self.assertEqual((cfg.mode, cfg.hold_s, cfg.state_dir), ("card", 2700.0, "/var/lib/whisper-state"))
        self.assertEqual((cfg.card_compute, cfg.cpu_compute, cfg.cpu_threads), ("float16", "float32", 8))
        self.assertEqual(cfg.queue_dir, self.queue)


class TestRoute(unittest.TestCase):
    def test_cpu_mode_is_configured(self):
        self.assertEqual(eng.route(_cfg("cpu"), None), ("cpu", "configured"))

    def test_card_then_sentinel_then_latch(self):
        cfg = _cfg("card")
        self.assertEqual(eng.route(cfg, None), ("cuda", "card"))
        open(eng.sentinel_path(cfg), "w").close()
        dev, why = eng.route(cfg, None)
        self.assertEqual(dev, "cpu")
        self.assertIn("sentinel", why)
        os.unlink(eng.sentinel_path(cfg))
        dev, why = eng.route(cfg, {"reason": "load: hipErrorNoDevice", "at": 1})
        self.assertEqual(dev, "cpu")
        self.assertIn("hipErrorNoDevice", why)


class TestRefuseCardFromTheDoor(unittest.TestCase):
    """`refuse_card` — the door's one way to latch a refusal the engine cannot see itself.

    The door takes the card ticket before the engine is asked for anything
    ([[gpu-job-queue]]), so an unreachable queue is a card this engine must stop routing
    to. What is asserted is the CONSEQUENCE, read from the consumer: route() names the
    CPU, `wants_card()` is false so no later job takes a ticket either, and the reason
    travels — because that string is what lands in the job's `fallback` field and is the
    whole of "loud" (ADR-0083 §3).
    """

    def test_latches_the_cpu_for_every_later_job_with_the_reason(self):
        e = _engine(_cfg("card"))
        self.assertTrue(e.wants_card())            # the precondition: it wanted the card
        e.refuse_card("card queue unavailable: /var/lib/gpu-queue/seq: [Errno 2] ENOENT")
        self.assertFalse(e.wants_card())           # so the next job takes no ticket
        device, why = eng.route(e.cfg, e.card_refused)
        self.assertEqual(device, "cpu")
        self.assertIn("card queue unavailable", why)


class TestCardReads(unittest.TestCase):
    def _sysfs(self, minor="128", location="1536"):
        d = tempfile.mkdtemp()
        n = os.path.join(d, "sys", "class", "kfd", "kfd", "topology", "nodes", "1")
        os.makedirs(n)
        with open(os.path.join(n, "properties"), "w") as fh:
            fh.write(f"cpu_cores_count 0\nsimd_count 256\ndomain 0\nlocation_id {location}\ndrm_render_minor {minor}\n")
        os.makedirs(os.path.join(d, "dev", "dri"))
        return d

    def test_render_node_present(self):
        d = self._sysfs()
        open(os.path.join(d, "dev", "dri", "renderD128"), "w").close()
        cfg = _cfg("card", tmp=d)
        ok, detail = eng.card_render_node(cfg)
        self.assertTrue(ok, detail)
        self.assertTrue(detail.endswith("/dev/dri/renderD128"))

    def test_render_minor_drift_is_refused_by_name(self):
        d = self._sysfs(minor="129")
        open(os.path.join(d, "dev", "dri", "renderD128"), "w").close()   # the grant's target
        ok, detail = eng.card_render_node(_cfg("card", tmp=d))
        self.assertFalse(ok)
        self.assertIn("renderD129", detail)
        self.assertIn("not in this container", detail)

    def test_no_kfd_node_at_the_address(self):
        d = self._sysfs(location="256")
        ok, detail = eng.card_render_node(_cfg("card", tmp=d))
        self.assertFalse(ok)
        self.assertIn("no KFD node", detail)

    def test_aer_counters(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "sys", "bus", "pci", "devices", "0000:00:01.1")
        os.makedirs(p)
        with open(os.path.join(p, "aer_dev_correctable"), "w") as fh:
            fh.write("RxErr 0\nBadTLP 80\nBadDLLP 10\nRollover 0\nTimeout 14\nAdvNonFatalErr 0\nCorrIntErr 0\nHeaderOF 0\nTOTAL_ERR_COR 104\n")
        self.assertEqual(eng.aer_correctable(_cfg("card", tmp=d)), 104)
        with open(os.path.join(p, "aer_dev_correctable"), "w") as fh:
            fh.write("BadTLP 3\nTimeout 2\n")
        self.assertEqual(eng.aer_correctable(_cfg("card", tmp=d)), 5)
        self.assertIsNone(eng.aer_correctable(_cfg("card")))   # unread, never zero

    def test_vram_from_fdinfo(self):
        d = tempfile.mkdtemp()
        pid = 4242
        fd = os.path.join(d, "proc", str(pid), "fd")
        os.makedirs(fd)
        os.makedirs(os.path.join(d, "proc", str(pid), "fdinfo"))
        os.symlink("/dev/dri/renderD128", os.path.join(fd, "7"))
        os.symlink("/dev/null", os.path.join(fd, "3"))
        with open(os.path.join(d, "proc", str(pid), "fdinfo", "7"), "w") as fh:
            fh.write("pos: 0\ndrm-driver: amdgpu\ndrm-memory-vram: 5056460 KiB\ndrm-memory-gtt: 12 KiB\n")
        self.assertEqual(eng.child_vram_kb(_cfg("card", tmp=d), pid), 5056460)
        self.assertIsNone(eng.child_vram_kb(_cfg("card", tmp=d), 1))   # no such pid: unread


class TestSupervisor(unittest.TestCase):
    def tearDown(self):
        e = getattr(self, "e", None)
        if e is not None:
            e.quit("test end")

    def test_card_job_streams_events_and_a_receipt(self):
        self.e = e = _engine(_cfg("card"))
        ev = _run(e)
        self.assertEqual([k for k, _ in ev], ["start", "info", "segment", "segment", "done"])
        self.assertEqual(ev[0][1]["device"], "cuda")
        self.assertIsNone(ev[0][1]["fallback"])
        self.assertEqual(ev[1][1]["duration"], 10.0)
        receipt = ev[-1][1]
        self.assertEqual((receipt["device"], receipt["compute_type"], receipt["allocator"]), ("cuda", "float16", "cub_caching"))
        # nothing readable in the fake sysfs/proc: unread, never zero
        self.assertEqual((receipt["vram_kb"], receipt["aer_delta"], receipt["woke_card"]), ("unread", "unread", "unread"))
        self.assertEqual(receipt["residence_jobs"], 1)
        st = e.state()
        self.assertEqual((st["mode"], st["child"]["device"], st["child"]["alive"]), ("card", "cuda", True))

    def test_card_load_failure_falls_back_loudly_and_latches(self):
        self.e = e = _engine(_cfg("card", model="load-fail"))
        ev = _run(e)
        self.assertEqual(ev[0][1]["device"], "cpu")
        self.assertIn("hipErrorNoDevice", ev[0][1]["fallback"])
        self.assertEqual(ev[-1][1]["device"], "cpu")
        self.assertIn("hipErrorNoDevice", e.card_refused["reason"])
        # the latch holds: the next job goes to the CPU child that is already there
        pid = e.residence.pid
        ev2 = _run(e)
        self.assertEqual(ev2[0][1]["device"], "cpu")
        self.assertEqual(e.residence.pid, pid)
        self.assertEqual(e.residence.jobs, 2)

    def test_card_death_mid_job_reruns_once_on_the_cpu(self):
        self.e = e = _engine(_cfg("card", model="die-mid"))
        ev = _run(e)
        kinds = [k for k, _ in ev]
        self.assertEqual(kinds, ["start", "info", "segment", "start", "info", "segment", "segment", "done"])
        self.assertEqual(ev[0][1]["device"], "cuda")
        self.assertEqual(ev[3][1]["device"], "cpu")
        self.assertIn("died", ev[3][1]["fallback"])
        self.assertIn("134", e.card_refused["reason"])

    def test_card_error_mid_job_is_a_refusal_too(self):
        self.e = e = _engine(_cfg("card", model="card-error-mid"))
        ev = _run(e)
        self.assertEqual([k for k, _ in ev][-1], "done")
        self.assertEqual(ev[-1][1]["device"], "cpu")
        self.assertIn("HIP page fault", e.card_refused["reason"])

    def test_job_error_blames_nothing(self):
        self.e = e = _engine(_cfg("cpu", model="job-fail"))
        with self.assertRaises(eng.JobFailed) as cm:
            _run(e)
        self.assertIn("bad audio", str(cm.exception))
        self.assertIsNone(e.card_refused)
        self.assertTrue(e.residence.proc.is_alive())

    def test_sentinel_replaces_the_card_child(self):
        cfg = _cfg("card")
        self.e = e = _engine(cfg)
        _run(e)
        card_proc = e.residence.proc
        open(eng.sentinel_path(cfg), "w").close()
        ev = _run(e)
        self.assertEqual(ev[0][1]["device"], "cpu")
        self.assertIn("sentinel", ev[0][1]["fallback"])
        self.assertFalse(card_proc.is_alive())
        self.assertIsNone(e.card_refused)          # an operator's choice is not a refusal
        os.unlink(eng.sentinel_path(cfg))
        ev = _run(e)
        self.assertEqual(ev[0][1]["device"], "cuda")  # and it comes back

    def test_hold_expires_the_child(self):
        clock = _Clock()
        self.e = e = _engine(_cfg("card", hold_s=1800.0), clock=clock)
        _run(e)
        proc = e.residence.proc
        clock.t += 1799
        self.assertFalse(e.expire_if_idle())
        self.assertTrue(proc.is_alive())
        clock.t += 2
        self.assertTrue(e.expire_if_idle())
        self.assertIsNone(e.residence)
        self.assertFalse(proc.is_alive())
        self.assertIsNone(e.state()["child"])

    def test_child_exits_when_the_parent_pipe_closes(self):
        self.e = e = _engine(_cfg("cpu"))
        r, _ = e.ensure()
        proc = r.proc
        r.conn.close()
        proc.join(10)
        self.assertFalse(proc.is_alive())
        e.residence = None


if __name__ == "__main__":
    unittest.main()
