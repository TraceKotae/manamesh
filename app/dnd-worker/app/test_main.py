"""Unit tests for the drop-folder watcher (main.py).

Covers the folder contract: session discovery, quiescence gating, the
transcribe→write→move flow with a stubbed whisper call, crash-resume, and
failure handling. No network, no real whisper — stdlib unittest + tempfile.
"""

import tempfile
import unittest
from pathlib import Path

from app.main import (
    discover_sessions,
    fail_session,
    find_audio_tracks,
    pick_ready_session,
    process_session,
    session_signature,
    unique_destination,
    TRANSCRIPT_NAME,
)
from app.whisperclient import (
    PermanentTranscriptionError,
    Segment,
    TranscriptionResult,
)


def make_session(root: Path, name: str, tracks: dict[str, bytes]) -> Path:
    session = root / name
    session.mkdir(parents=True)
    (session / "info.txt").write_text("Recording test\n")
    for filename, content in tracks.items():
        (session / filename).write_bytes(content)
    return session


def stub_result(speaker: str, text: str, start: float = 0.0) -> TranscriptionResult:
    return TranscriptionResult(
        speaker=speaker,
        text=text,
        segments=[Segment(start=start, end=start + 1.0, text=text, speaker=speaker)],
        language="de",
        duration=1.0,
    )


class WatcherTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.inbox = self.root / "Inbox"
        self.processed = self.root / "Processed"
        self.failed = self.root / "Failed"
        for d in (self.inbox, self.processed, self.failed):
            d.mkdir()

    def tearDown(self):
        self._tmp.cleanup()


class TestDiscovery(WatcherTestCase):
    def test_find_audio_tracks_filters_and_sorts(self):
        session = make_session(self.inbox, "2026-03-27_abc", {
            "2-player2_0.flac": b"x",
            "1-player1_0.flac": b"x",
            "raw.dat": b"x",
        })
        tracks = [p.name for p in find_audio_tracks(session)]
        self.assertEqual(tracks, ["1-player1_0.flac", "2-player2_0.flac"])

    def test_discover_ignores_files_and_audioless_dirs(self):
        make_session(self.inbox, "2026-03-27_real", {"1-player1_0.flac": b"x"})
        (self.inbox / "stray.txt").write_text("not a session")
        midcopy = self.inbox / "2026-03-28_midcopy"
        midcopy.mkdir()
        (midcopy / "info.txt").write_text("no audio yet")

        sessions = [s.name for s in discover_sessions(self.inbox)]
        self.assertEqual(sessions, ["2026-03-27_real"])

    def test_discover_orders_oldest_first(self):
        make_session(self.inbox, "2026-03-28_b", {"1-a_0.flac": b"x"})
        make_session(self.inbox, "2026-03-27_a", {"1-a_0.flac": b"x"})
        sessions = [s.name for s in discover_sessions(self.inbox)]
        self.assertEqual(sessions, ["2026-03-27_a", "2026-03-28_b"])

    def test_missing_inbox_yields_nothing(self):
        self.assertEqual(discover_sessions(self.root / "nope"), [])


class TestQuiescence(WatcherTestCase):
    def test_needs_two_identical_snapshots(self):
        session = make_session(self.inbox, "2026-03-27_abc", {"1-a_0.flac": b"x"})
        signatures = {}
        self.assertIsNone(pick_ready_session([session], signatures))
        self.assertEqual(pick_ready_session([session], signatures), session)

    def test_growing_file_defers_pickup(self):
        session = make_session(self.inbox, "2026-03-27_abc", {"1-a_0.flac": b"x"})
        signatures = {}
        self.assertIsNone(pick_ready_session([session], signatures))
        (session / "1-a_0.flac").write_bytes(b"xxxx")  # still being copied
        self.assertIsNone(pick_ready_session([session], signatures))
        self.assertEqual(pick_ready_session([session], signatures), session)

    def test_prunes_vanished_sessions(self):
        session = make_session(self.inbox, "2026-03-27_abc", {"1-a_0.flac": b"x"})
        signatures = {}
        pick_ready_session([session], signatures)
        self.assertIn(session, signatures)
        pick_ready_session([], signatures)
        self.assertEqual(signatures, {})

    def test_signature_sees_nested_files(self):
        session = make_session(self.inbox, "2026-03-27_abc", {"1-a_0.flac": b"x"})
        before = session_signature(session)
        sub = session / "extra"
        sub.mkdir()
        (sub / "late.bin").write_bytes(b"y")
        self.assertNotEqual(before, session_signature(session))


class TestProcessSession(WatcherTestCase):
    def test_writes_transcript_and_moves(self):
        session = make_session(self.inbox, "2026-03-27_abc", {
            "1-player1_0.flac": b"x",
            "2-player2_0.flac": b"x",
        })
        calls = []

        def fake_transcribe(path, speaker):
            calls.append((path.name, speaker))
            # player2 first chronologically to prove merge sorts by time
            start = 0.0 if speaker == "player2" else 5.0
            return stub_result(speaker, f"Hallo von {speaker}.", start)

        dest = process_session(session, self.processed, transcribe_fn=fake_transcribe)

        self.assertEqual(calls, [
            ("1-player1_0.flac", "player1"),
            ("2-player2_0.flac", "player2"),
        ])
        self.assertFalse(session.exists())
        self.assertEqual(dest, self.processed / "2026-03-27_abc")
        transcript = (dest / TRANSCRIPT_NAME).read_text()
        self.assertIn("**player2:** Hallo von player2.", transcript)
        self.assertIn("**player1:** Hallo von player1.", transcript)
        self.assertLess(
            transcript.index("player2"), transcript.index("player1"),
            "segments must merge chronologically, not in track order",
        )
        # recordings stay with the transcript — the artifact contract
        self.assertTrue((dest / "1-player1_0.flac").exists())
        self.assertTrue((dest / "info.txt").exists())

    def test_resumes_when_transcript_exists(self):
        session = make_session(self.inbox, "2026-03-27_abc", {"1-player1_0.flac": b"x"})
        (session / TRANSCRIPT_NAME).write_text("**player1:** Schon fertig.\n")

        def must_not_transcribe(path, speaker):
            raise AssertionError("transcription must be skipped on resume")

        dest = process_session(session, self.processed, transcribe_fn=must_not_transcribe)
        self.assertEqual((dest / TRANSCRIPT_NAME).read_text(), "**player1:** Schon fertig.\n")

    def test_no_leftover_tmp_file(self):
        session = make_session(self.inbox, "2026-03-27_abc", {"1-player1_0.flac": b"x"})
        dest = process_session(
            session, self.processed,
            transcribe_fn=lambda p, s: stub_result(s, "Hallo."),
        )
        self.assertEqual(
            [p.name for p in dest.iterdir() if p.name.endswith(".tmp")], [],
        )

    def test_unique_destination_suffixes_on_redrop(self):
        (self.processed / "2026-03-27_abc").mkdir()
        (self.processed / "2026-03-27_abc-2").mkdir()
        dest = unique_destination(self.processed, "2026-03-27_abc")
        self.assertEqual(dest.name, "2026-03-27_abc-3")


class TestFailSession(WatcherTestCase):
    def test_writes_error_log_and_moves(self):
        session = make_session(self.inbox, "2026-03-27_abc", {"1-player1_0.flac": b"x"})
        try:
            raise PermanentTranscriptionError("HTTP 422: bad audio")
        except PermanentTranscriptionError as e:
            fail_session(session, self.failed, e)

        self.assertFalse(session.exists())
        moved = self.failed / "2026-03-27_abc"
        self.assertTrue(moved.is_dir())
        log = (moved / "error.log").read_text()
        self.assertIn("PermanentTranscriptionError", log)
        self.assertIn("HTTP 422", log)
        # the recordings survive the failure — nothing is consumed
        self.assertTrue((moved / "1-player1_0.flac").exists())


if __name__ == "__main__":
    unittest.main()
