"""checks.obsidianai-doors: the doors' two credential files — every write keeps the other runs'
lines, renames a whole file into place with the mode the door reads it by, and refuses what would
break either format."""

import os
import stat
import tempfile
import time
import unittest

import doors_files as df

UID, GID = os.getuid(), os.getgid()
HASH = "$apr1$abcdefgh$0123456789abcdefghijkl"


class Logins(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "logins.htpasswd")

    def test_add_keeps_others_and_replaces_its_own(self):
        self.assertTrue(df.set_login(self.path, "run-a", HASH, UID, GID))
        self.assertTrue(df.set_login(self.path, "doors-check", HASH, UID, GID))
        self.assertTrue(df.set_login(self.path, "doors-check", HASH.replace("0", "9"), UID, GID))
        self.assertEqual(df.logins(self.path), ["run-a", "doors-check"])
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(fh.read().count("doors-check:"), 1)

    def test_mode_and_no_leftover(self):
        df.set_login(self.path, "run-a", HASH, UID, GID)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o640)
        self.assertEqual(sorted(os.listdir(self.dir)), [".lock", "logins.htpasswd"])

    def test_drop_only_that_name_and_unchanged_is_no_write(self):
        df.set_login(self.path, "run-a", HASH, UID, GID)
        df.set_login(self.path, "run-b", HASH, UID, GID)
        before = os.stat(self.path).st_ino
        self.assertFalse(df.drop_login(self.path, "run-c", UID, GID))
        self.assertEqual(os.stat(self.path).st_ino, before)
        self.assertTrue(df.drop_login(self.path, "run-a", UID, GID))
        self.assertEqual(df.logins(self.path), ["run-b"])

    def test_every_rewrite_moves_the_second_on(self):
        # squid's helper reads its file again only when the mtime's whole second changes: a rewrite
        # never keeps the second it replaced, even one a burst of rewrites already ran ahead to
        df.set_login(self.path, "run-a", HASH, UID, GID)
        ahead = int(time.time()) + 5
        os.utime(self.path, (ahead, ahead))
        df.set_login(self.path, "run-b", HASH, UID, GID)
        self.assertEqual(int(os.stat(self.path).st_mtime), ahead + 1)
        df.drop_login(self.path, "run-a", UID, GID)
        self.assertEqual(int(os.stat(self.path).st_mtime), ahead + 2)

    def test_refuses_names_and_hashes_that_break_the_format(self):
        for name in ("Run", "run:a", "run a", "", "-run", "a" * 70):
            with self.assertRaises(ValueError, msg=name):
                df.set_login(self.path, name, HASH, UID, GID)
        for bad in ("plain", "{SHA}abc", "$apr1$a:b", "$apr1$a b"):
            with self.assertRaises(ValueError, msg=bad):
                df.set_login(self.path, "run-a", bad, UID, GID)
        self.assertFalse(os.path.exists(self.path))


class Standins(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "standins.map")

    def test_add_drop_and_names_only(self):
        self.assertTrue(df.set_standin(self.path, "run-a", "standin-aaa", UID, GID))
        self.assertTrue(df.set_standin(self.path, "doors-check", "standin-bbb", UID, GID))
        self.assertEqual(df.standins(self.path), ["run-a", "doors-check"])
        with open(self.path, encoding="utf-8") as fh:
            self.assertIn('"Bearer standin-bbb" doors-check;\n', fh.read())
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o400)
        self.assertTrue(df.drop_standin(self.path, "doors-check", UID, GID))
        self.assertEqual(df.standins(self.path), ["run-a"])

    def test_refuses_what_nginx_would_read_differently(self):
        for bad in ('a"b', "a b", "a;b", "a\\b", "", "a\nb"):
            with self.assertRaises(ValueError, msg=bad):
                df.set_standin(self.path, "run-a", bad, UID, GID)

    def test_a_line_it_cannot_read_is_named_and_kept(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("garbage line\n")
        os.chmod(self.path, 0o600)
        self.assertEqual(df.standins(self.path), ["?"])
        df.set_standin(self.path, "run-a", "standin-aaa", UID, GID)
        self.assertEqual(df.standins(self.path), ["?", "run-a"])


if __name__ == "__main__":
    unittest.main()
