"""estate-gc unit tests — every pinned behaviour is a way the collector could
delete a rollback artifact or hold silently.

The two catastrophic lies: (1) the keep-2 floor not holding — a press-quiet
quarter would age BOTH retained generations past 90d and a naive rule would eat
the rollback target; (2) the docker keep-set missing a pin spelling — a
digest-pulled image keeps no tag (the 16 orphaned whisper images), so matching
tags-only would delete exactly the compose-pinned rollback image. The sad paths
(empty profiles, unreadable compose, docker absent) are forced HERE because on
the estate they only fire mid-recovery ([[docker-retention-90d]]'s trap).
"""

import json
import os
import tempfile
import unittest
from unittest import mock

import estate_gc

DAY = 86400
NOW = 1_800_000_000.0


class SelectGenerationVictims(unittest.TestCase):
    def test_old_generations_fall(self):
        gens = [(1, NOW - 200 * DAY), (2, NOW - 120 * DAY),
                (3, NOW - 10 * DAY), (4, NOW - DAY)]
        self.assertEqual(estate_gc.select_generation_victims(gens, 4, NOW), [1, 2])

    def test_keep_two_floor_beats_age(self):
        # A quiet quarter: even the newest two are past 90d — both survive.
        gens = [(1, NOW - 300 * DAY), (2, NOW - 200 * DAY), (3, NOW - 100 * DAY)]
        self.assertEqual(estate_gc.select_generation_victims(gens, 3, NOW), [1])

    def test_current_protected_even_when_old_and_low(self):
        # Rolled back and parked: current is an OLD, LOW-numbered generation.
        gens = [(1, NOW - 200 * DAY), (2, NOW - 150 * DAY),
                (3, NOW - DAY), (4, NOW - DAY)]
        self.assertEqual(estate_gc.select_generation_victims(gens, 1, NOW), [2])

    def test_young_never_deleted(self):
        gens = [(n, NOW - n * DAY) for n in range(1, 20)]
        self.assertEqual(estate_gc.select_generation_victims(gens, 19, NOW), [])

    def test_empty(self):
        self.assertEqual(estate_gc.select_generation_victims([], None, NOW), [])


POD_UNIT = """\
[Service]
Environment="GITLAB_EE_IMAGE=gitlab-ee:19.3.0-ee.0-e7b822c3ffaf"
Environment="GITLAB_RUNNER_IMAGE=gitlab-runner:v19.3.0-1987852519bd"
WorkingDirectory=/nix/store/aaa-manamesh-pod-gitlab
ExecStart=/nix/store/dc/bin/docker-compose -p manamesh-gitlab -f /nix/store/aaa-manamesh-pod-gitlab/compose.yaml up -d --remove-orphans
ExecStop=/nix/store/dc/bin/docker-compose -p manamesh-gitlab -f /nix/store/aaa-manamesh-pod-gitlab/compose.yaml down
"""


class ParsePodUnit(unittest.TestCase):
    def test_env_images_and_compose_paths(self):
        refs, files = estate_gc.parse_pod_unit(POD_UNIT)
        self.assertEqual(refs, {"gitlab-ee:19.3.0-ee.0-e7b822c3ffaf",
                                "gitlab-runner:v19.3.0-1987852519bd"})
        self.assertEqual(files, {"/nix/store/aaa-manamesh-pod-gitlab/compose.yaml"})

    def test_unit_without_images_yields_compose_only(self):
        text = ("WorkingDirectory=/nix/store/bbb-manamesh-pod-hub\n"
                "ExecStart=x -f /nix/store/bbb-manamesh-pod-hub/compose.yaml up\n")
        refs, files = estate_gc.parse_pod_unit(text)
        self.assertEqual(refs, set())
        self.assertEqual(files, {"/nix/store/bbb-manamesh-pod-hub/compose.yaml"})


class CollectKeepRefs(unittest.TestCase):
    """The walk reads pod units AND the CI images loader (hosts/msa2/ci-images.nix,
    2026-09-03): a loader-fed image has no container between jobs and a 1970 creation
    date, so this walk is the only thing between it and the prune — and a stranger
    unit that happens to carry an `_IMAGE=` line must NOT widen the keep-set."""

    def test_loader_unit_counts_and_strangers_do_not(self):
        with tempfile.TemporaryDirectory() as root:
            units = os.path.join(root, "etc", "systemd", "system")
            os.makedirs(units)
            compose = os.path.join(root, "compose.yaml")
            with open(compose, "w") as fh:
                fh.write("services:\n  x:\n    image: nginx:1.0@sha256:" + "a" * 64 + "\n")
            with open(os.path.join(units, "manamesh-pod-gitlab.service"), "w") as fh:
                fh.write('[Service]\nEnvironment="GITLAB_EE_IMAGE=gitlab-ee:19.3.0-ee.0-e7b822c3ffaf"\n'
                         f"ExecStart=x -f {compose} up\n")
            with open(os.path.join(units, "manamesh-ci-images.service"), "w") as fh:
                fh.write('[Service]\nEnvironment="DND_WORKER_IMAGE=dnd-worker:ci"\n'
                         "ExecStart=/nix/store/x-manamesh-ci-images-load\n")
            with open(os.path.join(units, "manamesh-hoststats.service"), "w") as fh:
                fh.write('[Service]\nEnvironment="STRANGER_IMAGE=stranger:1"\n')
            refs, seen = estate_gc.collect_keep_refs([root])
        self.assertEqual(seen, 2)
        self.assertIn("dnd-worker:ci", refs)
        self.assertIn("gitlab-ee:19.3.0-ee.0-e7b822c3ffaf", refs)
        self.assertIn("nginx:1.0", refs)
        self.assertNotIn("stranger:1", refs)

    def test_names(self):
        self.assertTrue(estate_gc.is_image_unit("manamesh-pod-hub.service"))
        self.assertTrue(estate_gc.is_image_unit("manamesh-ci-images.service"))
        self.assertFalse(estate_gc.is_image_unit("manamesh-ci-images.timer"))
        self.assertFalse(estate_gc.is_image_unit("manamesh-hoststats.service"))


class ParseComposeImages(unittest.TestCase):
    def test_literal_pins_only(self):
        # The digest is deliberately SHORT of 64 hex: the declared-pin lint
        # (ci/declared-pin-lint.py) reads this fixture too and a full digest
        # here is not a pin to waive; the parser is length-agnostic.
        text = """\
services:
  sidecar:
    image: netbirdio/netbird:0.77.0@sha256:fcf1d37d1a9b8c65
  gitlab:
    image: ${GITLAB_EE_IMAGE:?store-loaded}
  nginx:
    image: "nginx:alpine"   # comment
"""
        self.assertEqual(estate_gc.parse_compose_images(text), {
            "netbirdio/netbird:0.77.0@sha256:fcf1d37d1a9b8c65",
            "nginx:alpine"})


class PinKeys(unittest.TestCase):
    def test_digest_pin_matches_both_spellings(self):
        # Pulled by digest, the tag never sticks docker-side — both must match.
        keys = estate_gc.pin_keys("netbirdio/netbird:0.77.0@sha256:fcf1")
        self.assertEqual(keys, {"netbirdio/netbird@sha256:fcf1",
                                "netbirdio/netbird:0.77.0"})

    def test_plain_tag(self):
        self.assertEqual(estate_gc.pin_keys("gitlab-ee:19.3.0-ee.0-e7b822c3ffaf"),
                         {"gitlab-ee:19.3.0-ee.0-e7b822c3ffaf"})

    def test_registry_port_is_not_a_tag(self):
        self.assertEqual(estate_gc.pin_keys("reg.example:5000/app"),
                         {"reg.example:5000/app:latest"})


class ParseDockerTime(unittest.TestCase):
    def test_zero_time_is_ancient(self):
        self.assertIsNone(estate_gc.parse_docker_time("0001-01-01T00:00:00Z"))

    def test_nanoseconds_and_offset(self):
        t = estate_gc.parse_docker_time("2026-08-21T14:16:02.123456789+02:00")
        self.assertEqual(t, 1787314562.0)

    def test_utc_z(self):
        self.assertEqual(estate_gc.parse_docker_time("2026-08-21T12:16:02Z"),
                         1787314562.0)


def _meta(image_id="sha256:aa", tags=None, digests=None, tagged=None):
    return {"Id": image_id, "RepoTags": tags or [], "RepoDigests": digests or [],
            "Metadata": {"LastTagTime": tagged or "0001-01-01T00:00:00Z"}}


class ImageVerdict(unittest.TestCase):
    KEEP = {"gitlab-ee:19.3.0-ee.0-e7b822c3ffaf", "netbirdio/netbird@sha256:fcf1"}

    def test_kept_by_tag(self):
        m = _meta(tags=["gitlab-ee:19.3.0-ee.0-e7b822c3ffaf"])
        self.assertEqual(estate_gc.image_verdict(m, self.KEEP, set(), NOW),
                         "keep-referenced")

    def test_kept_by_digest_with_no_tags(self):
        # The whisper-orphan shape: digest-pulled, tagless — must match digests.
        m = _meta(digests=["netbirdio/netbird@sha256:fcf1"])
        self.assertEqual(estate_gc.image_verdict(m, self.KEEP, set(), NOW),
                         "keep-referenced")

    def test_kept_by_container(self):
        m = _meta(image_id="sha256:cc")
        self.assertEqual(
            estate_gc.image_verdict(m, self.KEEP, {"sha256:cc"}, NOW),
            "keep-referenced")

    def test_young_unreferenced_survives(self):
        m = _meta(tags=["kestra/kestra:v0.99"],
                  tagged=estate_gc._iso(NOW - 5 * DAY).replace("Z", "+00:00"))
        self.assertEqual(estate_gc.image_verdict(m, self.KEEP, set(), NOW),
                         "keep-young")

    def test_old_unreferenced_deleted(self):
        m = _meta(tags=["kestra/kestra:v0.10"],
                  tagged=estate_gc._iso(NOW - 120 * DAY).replace("Z", "+00:00"))
        self.assertEqual(estate_gc.image_verdict(m, self.KEEP, set(), NOW), "delete")

    def test_tagless_zero_time_unreferenced_deleted(self):
        self.assertEqual(estate_gc.image_verdict(_meta(), self.KEEP, set(), NOW),
                         "delete")


class SmallParsers(unittest.TestCase):
    def test_gc_freed_all_units(self):
        # nix varies the unit with the amount (measured on msa2, first live
        # run): KiB on a clean store, GiB on a real reclaim — MiB-only missed.
        self.assertEqual(
            estate_gc.parse_gc_freed("x\n1234 store paths deleted, 567.89 MiB freed\n"),
            (1234, 567.89))
        self.assertEqual(
            estate_gc.parse_gc_freed("0 store paths deleted, 0.0 KiB freed"),
            (0, 0.0))
        self.assertEqual(
            estate_gc.parse_gc_freed("777 store paths deleted, 2.5 GiB freed"),
            (777, 2560.0))
        self.assertEqual(estate_gc.parse_gc_freed("garbage"), (None, None))

    def test_human_to_bytes(self):
        self.assertEqual(estate_gc.human_to_bytes("314.1GB"), 314_100_000_000)
        self.assertEqual(estate_gc.human_to_bytes("27.7GB (84%)"), 27_700_000_000)
        self.assertEqual(estate_gc.human_to_bytes("512B"), 512)
        self.assertIsNone(estate_gc.human_to_bytes(None))


class ProfileTree(unittest.TestCase):
    """scan_profiles + the nix phase against a fake /nix/var/nix/profiles."""

    def _tree(self, tmp):
        # The links must point at REAL directories: that is what makes os.walk
        # classify them as dirnames, the exact shape the first live dry-run
        # proved the scanner must handle (a fixture of dangling links passes
        # as filenames and hides the bug).
        for n, age in ((1, 200), (2, 120), (3, 10)):
            target = os.path.join(tmp, "store", f"gen{n}")
            os.makedirs(target)
            path = os.path.join(tmp, f"system-{n}-link")
            os.symlink(target, path)
            ts = NOW - age * DAY
            os.utime(path, (ts, ts), follow_symlinks=False)
        os.symlink("system-3-link", os.path.join(tmp, "system"))

    def test_scan_and_dry_run_victims(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp)
            with mock.patch.object(estate_gc, "PROFILES_DIR", tmp), \
                 mock.patch.object(estate_gc, "_now", lambda: NOW):
                profiles = estate_gc.scan_profiles(tmp)
                base = os.path.join(tmp, "system")
                self.assertEqual(profiles[base]["current"], 3)
                out = estate_gc.nix_phase(dry_run=True, now=NOW)
        self.assertEqual(out["status"], "ok")
        # gen 1 (200d) falls; gen 2 (120d) survives on the keep-2 floor.
        self.assertEqual(out["generations_deleted"], 1)
        self.assertEqual(out["generations_kept"], 2)

    def test_empty_profiles_dir_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(estate_gc, "PROFILES_DIR", tmp):
                out = estate_gc.nix_phase(dry_run=True, now=NOW)
        self.assertEqual(out["status"], "held")
        self.assertEqual(out["generations_deleted"], 0)


class KeepRefsFromGenerations(unittest.TestCase):
    def _root(self, tmp, name="root1"):
        unit_dir = os.path.join(tmp, name, "etc", "systemd", "system")
        os.makedirs(unit_dir)
        pod_dir = os.path.join(tmp, name, "pod-src")
        os.makedirs(pod_dir)
        with open(os.path.join(pod_dir, "compose.yaml"), "w") as fh:
            fh.write("services:\n  s:\n    image: netbirdio/netbird:0.77.0@sha256:fcf1\n")
        with open(os.path.join(unit_dir, "manamesh-pod-x.service"), "w") as fh:
            fh.write('Environment="X_IMAGE=x:1.0"\n'
                     f"ExecStart=dc -f {pod_dir}/compose.yaml up\n")
        return os.path.join(tmp, name)

    def test_pins_collected_across_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            refs, units = estate_gc.collect_keep_refs([self._root(tmp)])
        self.assertEqual(units, 1)
        self.assertEqual(refs, {"x:1.0", "netbirdio/netbird:0.77.0",
                                "netbirdio/netbird@sha256:fcf1"})

    def test_referenced_but_missing_compose_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(tmp)
            os.remove(os.path.join(root, "pod-src", "compose.yaml"))
            with self.assertRaises(estate_gc.Hold):
                estate_gc.collect_keep_refs([root])


class DockerPhaseSadPaths(unittest.TestCase):
    def test_docker_absent_holds_not_crashes(self):
        # No docker binary on PATH: the phase must HOLD with a named reason —
        # the unit reds, the receipt says why, nothing half-deletes.
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(estate_gc, "PROFILES_DIR", tmp), \
             mock.patch.dict(os.environ, {"ESTATE_GC_EXTRA_ROOTS": ""}), \
             mock.patch.dict(os.environ, {"PATH": tmp}):
            out = estate_gc.docker_phase(dry_run=True, now=NOW)
        self.assertEqual(out["status"], "held")
        self.assertTrue(out["reasons"])
        self.assertEqual(out["deleted"], 0)

    def test_empty_keepset_holds(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(estate_gc, "PROFILES_DIR", tmp), \
             mock.patch.dict(os.environ, {"ESTATE_GC_EXTRA_ROOTS": ""}):
            out = estate_gc.docker_phase(dry_run=True, now=NOW)
        self.assertEqual(out["status"], "held")
        self.assertIn("keep-set empty", out["reasons"][0])


class Receipt(unittest.TestCase):
    def test_single_line_json(self):
        # nas/kopia hubstats printf-embed the file verbatim — one line or the
        # publishers' JSON breaks.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "receipt.json")
            estate_gc.write_receipt({"a": 1, "nested": {"b": [1, 2]}}, path)
            raw = open(path).read()
        self.assertEqual(len(raw.strip().splitlines()), 1)
        self.assertEqual(json.loads(raw), {"a": 1, "nested": {"b": [1, 2]}})


if __name__ == "__main__":
    unittest.main()


class GatusPushParams(unittest.TestCase):
    """[[pi-gc-rollout]]: the verdict push must be honest — a held run pushes
    failure WITH the reason, and the reason survives URL encoding."""

    def test_green_run(self):
        self.assertEqual(estate_gc.gatus_push_params("gc_forgepi-gc", [], None),
                         "/api/v1/endpoints/gc_forgepi-gc/external?success=true")

    def test_held_run_carries_reason(self):
        p = estate_gc.gatus_push_params("gc_buildpi-gc", ["nix"],
                                        "pibuilder still active after 14400s wait")
        self.assertIn("success=false", p)
        self.assertIn("error=pibuilder%20still%20active", p)

    def test_held_without_reason_still_fails_loud(self):
        p = estate_gc.gatus_push_params("gc_x", ["docker"], None)
        self.assertIn("success=false", p)
        self.assertIn("error=gc%20held", p)


class WaitInactive(unittest.TestCase):
    """buildpi's bounded defer: wait while the builder runs, hold past the
    bound — never a silent green stall, never a GC under a live build."""

    def _fake(self, states):
        it = iter(states)

        def run(cmd, timeout=30):
            class R:
                stdout = next(it)
            return R()
        return run

    def test_returns_none_when_idle(self):
        with mock.patch.object(estate_gc, "_run", self._fake(["inactive\n"])):
            self.assertIsNone(estate_gc.wait_inactive("pibuilder.service:100"))

    def test_waits_then_proceeds(self):
        clock = iter([0, 50, 90])
        with mock.patch.object(estate_gc, "_run",
                               self._fake(["active\n", "inactive\n"])):
            out = estate_gc.wait_inactive("pibuilder.service:100",
                                          now_fn=lambda: next(clock),
                                          sleep_fn=lambda s: None)
        self.assertIsNone(out)

    def test_bound_exceeded_holds_by_name(self):
        clock = iter([0, 200])
        with mock.patch.object(estate_gc, "_run", self._fake(["active\n", "active\n"])):
            out = estate_gc.wait_inactive("pibuilder.service:100",
                                          now_fn=lambda: next(clock),
                                          sleep_fn=lambda s: None)
        self.assertIn("pibuilder.service still active", out)
        self.assertIn("holding", out)


class HorizonParameter(unittest.TestCase):
    def test_pi_horizon_narrows_selection(self):
        # buildpi's 14d: a 20d-old generation falls that 90d would keep.
        gens = [(1, NOW - 20 * DAY), (2, NOW - 3 * DAY), (3, NOW - DAY)]
        self.assertEqual(
            estate_gc.select_generation_victims(gens, 3, NOW, max_age_days=14), [1])
        self.assertEqual(
            estate_gc.select_generation_victims(gens, 3, NOW, max_age_days=90), [])
