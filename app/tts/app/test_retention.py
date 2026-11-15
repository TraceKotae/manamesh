"""The registry keeps each target's retention; the box that holds the target's folder enforces it
(ADR-0043 as amended 2026-11-15, [[audio-ages-out]]): systemd ages the files out by modification
time, on that folder's tmpfiles line. This holds the two together, so a number changed on one side
only, a folder moved, or a new target with a retention and nothing to enforce it reds the gate.

The rules come from the flake: the tts-tests check hands in TTS_RETENTION_RULES — for every target,
the box and host folder flake.nix names for it and the age field of each tmpfiles rule that box
declares on it. Run by hand without them, this skips; the check refuses to run without them."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from app.config import Settings
from app.targets import build_registry

RULES = os.environ.get("TTS_RETENTION_RULES")
COMPOSE = Path(__file__).resolve().parent.parent / "compose.yaml"


@unittest.skipUnless(RULES, "TTS_RETENTION_RULES comes from the tts-tests flake check")
class TestRetentionIsEnforced(unittest.TestCase):
    def test_each_target_ages_out_as_the_registry_says(self):
        folders = json.loads(RULES)
        compose = COMPOSE.read_text()
        # The fields' defaults alone, as the pod runs them: compose.yaml sets none of the dirs, and
        # test_main.py points this process's environment at temp dirs, which Settings() would read.
        registry = build_registry(Settings.model_construct())
        for name, target in registry.items():
            with self.subTest(target=name):
                self.assertIn(name, folders, f"flake.nix's tts-tests names no folder for the "
                              f"{name!r} target: say which box holds it, and where")
                folder = folders[name]
                self.assertIn(f"{folder['path']}:{target.dir}", compose,
                              f"the pod does not bind {folder['path']} at {target.dir}, the "
                              f"{name!r} target's folder: flake.nix and compose.yaml disagree")
                want = [] if target.retention_days is None else [f"m:{target.retention_days}d"]
                self.assertEqual(folder["ages"], want,
                                 f"{folder['host']} ages {folder['path']} by {folder['ages']}; "
                                 f"the registry keeps {name!r} for {target.retention_days} days")


if __name__ == "__main__":
    unittest.main()
