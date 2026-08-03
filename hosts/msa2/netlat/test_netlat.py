"""Unit tests for netlat — no network, no raw sockets.

A latency number is trusted on sight and almost never checked, so the failures worth
pinning are the ones that would produce a PLAUSIBLE wrong answer:

  * jitter computed as a standard deviation instead of RFC 3393 IPDV
  * a lost packet quietly not counted, so loss reads 0% on a broken line
  * jitter computed from SORTED round trips, which makes any link look smooth
  * an unanswered target reported as 0 ms rather than as no data
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import netlat as nl  # noqa: E402


class TestIPDV(unittest.TestCase):
    def test_jitter_is_consecutive_difference_not_stddev(self):
        """The whole reason IPDV exists: 10/60/10/60 is miserable to use, and its
        standard deviation (25) says it is half as bad as it is."""
        self.assertEqual(nl.ipdv([10, 60, 10, 60]), 50.0)

    def test_a_steady_link_has_no_jitter(self):
        self.assertEqual(nl.ipdv([9.0, 9.0, 9.0]), 0.0)

    def test_jitter_needs_two_samples(self):
        self.assertIsNone(nl.ipdv([9.0]))
        self.assertIsNone(nl.ipdv([]))

    def test_jitter_uses_arrival_order_not_sorted_order(self):
        # Sorting first would turn any sawtooth into a smooth ramp — every link would
        # look calm, which is exactly the lie this dial exists to avoid.
        arrival = [10, 60, 10, 60]
        self.assertNotEqual(nl.ipdv(arrival), nl.ipdv(sorted(arrival)))


class TestSummarise(unittest.TestCase):
    def test_loss_is_counted_against_what_was_SENT(self):
        s = nl.summarise([10.0, 12.0], sent=10)
        self.assertEqual(s["received"], 2)
        self.assertEqual(s["loss_pct"], 80)

    def test_a_silent_target_is_no_data_not_zero_milliseconds(self):
        s = nl.summarise([], sent=10)
        self.assertEqual(s["loss_pct"], 100)
        self.assertNotIn("p50_ms", s)      # the dial must go blank, not read 0 ms

    def test_percentiles_and_median(self):
        s = nl.summarise([float(x) for x in range(1, 11)], sent=10)
        self.assertEqual(s["min_ms"], 1.0)
        self.assertEqual(s["max_ms"], 10.0)
        self.assertEqual(s["p50_ms"], 5.0)
        self.assertEqual(s["p95_ms"], 10.0)

    def test_a_single_reply_reports_no_jitter_rather_than_zero(self):
        # Zero would read as "perfectly steady" off one sample.
        self.assertIsNone(nl.summarise([9.0], sent=10)["jitter_ms"])

    def test_nothing_sent_is_total_loss(self):
        self.assertEqual(nl.summarise([], sent=0)["loss_pct"], 100)


class TestPercentile(unittest.TestCase):
    def test_nearest_rank_never_runs_off_the_end(self):
        ordered = [1.0, 2.0, 3.0]
        self.assertEqual(nl.percentile(ordered, 0.95), 3.0)
        self.assertEqual(nl.percentile(ordered, 0.0), 1.0)
        self.assertEqual(nl.percentile([], 0.5), 0.0)


class TestPacing(unittest.TestCase):
    def test_defaults_are_a_couple_of_seconds_apart(self):
        """Daniel, 2026-08-03: "only ping every couple of seconds, not at near
        realtime (500ms)". A wall panel is not a monitoring probe — and `ping` itself
        defaults to one per second, so this must stay gentler than that."""
        self.assertGreaterEqual(nl.DEFAULT_SPACING, 2.0)
        self.assertEqual(nl.DEFAULT_COUNT, 10)

    def test_the_sample_window_fits_inside_a_one_minute_beat(self):
        window = (nl.DEFAULT_COUNT - 1) * nl.DEFAULT_SPACING
        self.assertLess(window + nl.DEFAULT_TIMEOUT, 60)


class TestJitterWindow(unittest.TestCase):
    """The jitter ring shows the WORST of the recent window, so the window itself is
    the thing that can lie: too long and it reports last night as if it were now, too
    short and an intermittent fault vanishes between glances."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "history.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_window_remembers_the_worst_minute(self):
        now = 1_000_000
        for j in (0.4, 18.0, 0.3, 0.5):
            w = nl.update_history(self.path, j, now)
        self.assertEqual(max(e[1] for e in w), 18.0)

    def test_a_night_of_nobody_looking_is_not_reported_as_now(self):
        """⭐ The collector is demand-gated, so "the last ten samples" can otherwise
        reach back across hours of an idle wall and show last evening's worst minute
        as if the line were bad this morning."""
        now = 1_000_000
        nl.update_history(self.path, 63.0, now)
        w = nl.update_history(self.path, 0.2, now + nl.HISTORY_MAX_AGE_S + 1)
        self.assertEqual([round(e[1], 1) for e in w], [0.2])

    def test_the_window_is_capped(self):
        now = 1_000_000
        for i in range(nl.HISTORY_KEEP + 5):
            w = nl.update_history(self.path, float(i), now + i)
        self.assertEqual(len(w), nl.HISTORY_KEEP)
        self.assertEqual(w[-1][1], float(nl.HISTORY_KEEP + 4))

    def test_a_sample_with_no_jitter_does_not_pollute_the_window(self):
        # One reply (or none) yields jitter None — recording it as 0 would read as a
        # perfectly steady minute that was never measured.
        now = 1_000_000
        nl.update_history(self.path, 12.0, now)
        w = nl.update_history(self.path, None, now + 1)
        self.assertEqual([e[1] for e in w], [12.0])

    def test_a_corrupt_history_starts_over_rather_than_crashing(self):
        with open(self.path, "w") as fh:
            fh.write("{ not json")
        w = nl.update_history(self.path, 1.5, 1_000_000)
        self.assertEqual([e[1] for e in w], [1.5])

    def test_no_path_still_returns_this_sample(self):
        w = nl.update_history(None, 2.5, 1_000_000)
        self.assertEqual([e[1] for e in w], [2.5])


class TestChecksum(unittest.TestCase):
    def test_a_known_echo_header_checksums_to_zero_when_verified(self):
        # Summing a packet that already carries its checksum must yield 0 — the
        # standard self-check, and proof we are not shipping malformed echoes.
        pkt = nl.echo_packet(0x1234, 7)
        self.assertEqual(nl.checksum(pkt), 0)

    def test_odd_length_payloads_are_padded(self):
        self.assertIsInstance(nl.checksum(b"abc"), int)


if __name__ == "__main__":
    unittest.main()
