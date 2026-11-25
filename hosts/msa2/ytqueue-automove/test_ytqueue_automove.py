"""ytqueue-automove, run as its unit runs it, against a media tree and a YTPTube history of its own.

Every exit the script's docstring names is fired here, and the two properties a root job over the
media tree must never lose: it moves nothing YTPTube did not write to the root, and it overwrites
nothing.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ytqueue_automove.py")


class Tree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "media")
        self.dest = os.path.join(self.root, "Youtube")
        os.makedirs(self.dest)
        self.db = os.path.join(self.tmp.name, "ytptube.db")
        con = sqlite3.connect(self.db)
        # The table as YTPTube 2.7.7 has it (read on msa2, 2026-11-25).
        con.execute('CREATE TABLE "history" ("id" TEXT PRIMARY KEY UNIQUE NOT NULL, "type" TEXT NOT NULL, '
                    '"url" TEXT NOT NULL, "data" JSON NOT NULL, "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        con.commit()
        con.close()
        self.rows = 0

    def tearDown(self):
        self.tmp.cleanup()

    def row(self, filename, download_dir="/media", status="finished", kind="done", **extra):
        self.rows += 1
        data = {"status": status, "download_dir": download_dir, "filename": filename, "folder": ""}
        data.update(extra)
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO history (id, type, url, data) VALUES (?, ?, ?, ?)",
                    (str(self.rows), kind, f"https://example.invalid/{self.rows}", json.dumps(data)))
        con.commit()
        con.close()

    def raw_row(self, kind, data):
        self.rows += 1
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO history (id, type, url, data) VALUES (?, ?, ?, ?)",
                    (str(self.rows), kind, "https://example.invalid/raw", json.dumps(data)))
        con.commit()
        con.close()

    def file(self, *parts, content="x"):
        path = os.path.join(self.root, *parts)
        with open(path, "w") as f:
            f.write(content)
        os.chmod(path, 0o664)
        return path

    def run_mover(self, **env_over):
        env = {"PATH": os.environ.get("PATH", ""), "YTQ_DB": self.db, "YTQ_CONTAINER_ROOT": "/media",
               "YTQ_HOST_ROOT": self.root, "YTQ_DEST": "Youtube"}
        env.update(env_over)
        env = {k: v for k, v in env.items() if v is not None}
        return subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True, timeout=60)

    def at_root(self, name):
        return os.path.lexists(os.path.join(self.root, name))

    def in_dest(self, name):
        return os.path.lexists(os.path.join(self.dest, name))


class Moves(Tree):
    def test_a_root_download_moves_with_its_sidecars_and_a_fresh_ctime(self):
        name = "America’s CEOs [Part 1].mp4"
        self.row(name)
        stem = name[:-4]
        sidecars = [stem + ".jpg", stem + ".info.json", stem + ".nfo", stem + ".en.vtt", stem + ".en-US.srt"]
        for f in [name] + sidecars:
            self.file(f)
        before = time.time()
        r = self.run_mover()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        for f in [name] + sidecars:
            self.assertFalse(self.at_root(f), f)
            self.assertTrue(self.in_dest(f), f)
            st = os.lstat(os.path.join(self.dest, f))
            self.assertEqual(st.st_mode & 0o7777, 0o664, f)
            self.assertGreaterEqual(st.st_ctime, before - 1, f)
        self.assertEqual(sorted(r.stdout.splitlines()), sorted(f"moved {f} -> Youtube/" for f in [name] + sidecars))

    def test_files_that_only_share_the_name_stay(self):
        self.row("Talk.mp4")
        for f in ("Talk.mp4", "Talk.jpg", "Talk.part2.mp4", "Talk.notes.txt", "Talk.bak.jpg"):
            self.file(f)
        r = self.run_mover()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.in_dest("Talk.mp4"))
        self.assertTrue(self.in_dest("Talk.jpg"))
        for f in ("Talk.part2.mp4", "Talk.notes.txt", "Talk.bak.jpg"):
            self.assertTrue(self.at_root(f), f)

    def test_a_second_run_is_silent(self):
        self.row("Once.webm")
        self.file("Once.webm")
        self.assertEqual(self.run_mover().returncode, 0)
        r = self.run_mover()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertTrue(self.in_dest("Once.webm"))


class LeavesAlone(Tree):
    def test_a_root_file_ytptube_never_wrote(self):
        self.file("home-video.mp4")  # a Nextcloud upload, a hand drop
        r = self.run_mover()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertTrue(self.at_root("home-video.mp4"))

    def test_a_download_its_history_puts_elsewhere(self):
        self.row("Placed.mp4", download_dir="/media/Youtube")
        self.row("Elsewhere.mp4", download_dir="/media/Music")
        self.file("Placed.mp4")  # same name at the root, but YTPTube wrote its own to Youtube/
        self.file("Elsewhere.mp4")
        r = self.run_mover()
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertTrue(self.at_root("Placed.mp4"))
        self.assertTrue(self.at_root("Elsewhere.mp4"))

    def test_a_root_download_that_is_not_a_video(self):
        self.row("Podcast.m4a")
        self.file("Podcast.m4a")
        r = self.run_mover()
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertTrue(self.at_root("Podcast.m4a"))

    def test_rows_that_did_not_finish(self):
        for status in ("error", "cancelled", "skip"):
            self.row(f"{status}.mp4", status=status)
            self.file(f"{status}.mp4")
        self.row("Queued.mp4", kind="queue", status="downloading")
        self.file("Queued.mp4")
        r = self.run_mover()
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        for f in ("error.mp4", "cancelled.mp4", "skip.mp4", "Queued.mp4"):
            self.assertTrue(self.at_root(f), f)

    def test_a_link_at_the_root(self):
        self.row("Linked.mp4")
        os.symlink("/etc/hostname", os.path.join(self.root, "Linked.mp4"))
        r = self.run_mover()
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertTrue(os.path.islink(os.path.join(self.root, "Linked.mp4")))


class Refuses(Tree):
    def test_a_name_the_target_holds_is_never_overwritten(self):
        self.row("Same.mp4")
        self.row("Other.mp4")
        self.file("Same.mp4", content="new")
        self.file("Youtube", "Same.mp4", content="old")
        self.file("Other.mp4")
        r = self.run_mover()
        self.assertEqual(r.returncode, 1)
        self.assertIn("exists already", r.stderr)
        with open(os.path.join(self.dest, "Same.mp4")) as f:
            self.assertEqual(f.read(), "old")
        with open(os.path.join(self.root, "Same.mp4")) as f:
            self.assertEqual(f.read(), "new")
        self.assertTrue(self.in_dest("Other.mp4"))  # the rest still moved
        self.assertEqual(r.stdout, "moved Other.mp4 -> Youtube/\n")

    def test_a_ctime_that_stays_behind(self):
        self.row("Late.mp4")
        self.file("Late.mp4")
        r = self.run_mover(YTQ_NOW=str(time.time() + 3600))
        self.assertEqual(r.returncode, 1)
        self.assertIn("ctime stayed behind", r.stderr)
        self.assertTrue(self.in_dest("Late.mp4"))
        self.assertEqual(r.stdout, "moved Late.mp4 -> Youtube/\n")

    def test_a_missing_target_moves_nothing(self):
        self.row("Waiting.mp4")
        self.file("Waiting.mp4")
        os.rmdir(self.dest)
        r = self.run_mover()
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("is not a folder", r.stderr)
        self.assertTrue(self.at_root("Waiting.mp4"))

    def test_a_missing_setting(self):
        r = self.run_mover(YTQ_DEST=None)
        self.assertEqual(r.returncode, 2)
        self.assertIn("YTQ_DEST is not set", r.stderr)


class Unread(Tree):
    """A history the script cannot read as YTPTube's moves nothing, even a file it would move."""

    def assert_unread(self, r):
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("history unread", r.stderr)
        self.assertTrue(self.at_root("Good.mp4"))

    def setUp(self):
        super().setUp()
        self.row("Good.mp4")
        self.file("Good.mp4")

    def test_a_row_of_a_type_it_does_not_know(self):
        self.raw_row("finished", {"status": "finished", "download_dir": "/media", "filename": "x.mp4"})
        self.assert_unread(self.run_mover())

    def test_a_done_row_without_a_status(self):
        self.raw_row("done", {"state": "finished", "download_dir": "/media", "filename": "x.mp4"})
        self.assert_unread(self.run_mover())

    def test_a_finished_row_without_its_filename(self):
        self.raw_row("done", {"status": "finished", "download_dir": "/media", "file": "x.mp4"})
        self.assert_unread(self.run_mover())

    def test_a_row_that_is_not_json(self):
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO history (id, type, url, data) VALUES ('bad', 'done', 'u', '{not json')")
        con.commit()
        con.close()
        self.assert_unread(self.run_mover())

    def test_no_database(self):
        r = self.run_mover(YTQ_DB=os.path.join(self.tmp.name, "absent.db"))
        self.assert_unread(r)


if __name__ == "__main__":
    unittest.main()
