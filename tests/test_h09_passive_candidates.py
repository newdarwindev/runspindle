from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import h09_passive_candidates as scenario
from tools.h09_passive_candidates import select_candidates


class CandidateSelectionTests(unittest.TestCase):
    def test_current_pin_mode_uses_locked_core_and_browser(self) -> None:
        manifest = {
            "candidates": {"core": "candidate-core", "browser": "candidate-browser"},
            "composition_pins": {
                "core": "locked-core",
                "browser": "locked-browser",
                "host": "locked-host",
            },
        }

        selected = select_candidates(manifest, current_pins=True)

        self.assertEqual(
            selected["candidates"],
            {"core": "locked-core", "browser": "locked-browser"},
        )
        self.assertEqual(
            manifest["candidates"],
            {"core": "candidate-core", "browser": "candidate-browser"},
        )

    def test_default_mode_keeps_reviewed_candidate_pair(self) -> None:
        manifest = {
            "candidates": {"core": "candidate-core", "browser": "candidate-browser"},
            "composition_pins": {"core": "locked-core", "browser": "locked-browser"},
        }

        self.assertEqual(
            select_candidates(manifest, current_pins=False)["candidates"],
            manifest["candidates"],
        )

    def test_missing_current_sources_block_before_build(self) -> None:
        pair = {"core": Path("core"), "browser": Path("browser")}
        with (
            patch.object(scenario, "sources", return_value={}),
            patch.object(scenario, "build") as build,
            patch("subprocess.check_output", return_value="rustc"),
        ):
            report = scenario.run(pair, current_pins=True)
        build.assert_not_called()
        self.assertEqual(report["source_selection"], "current_composition_pins")
        self.assertEqual(report["candidate_lane"], "blocked")
        self.assertEqual(report["system_aggregate"], "blocked")
        self.assertEqual(report["repeat_runs"], 0)
        self.assertEqual(report["observations"], [])
        self.assertEqual(report["mutation"], "not_run")
        self.assertIn(
            "browser/browser_runtime/passive_peer.py", report["missing_sources"]
        )

    def test_stale_composition_never_falls_back_to_candidate_sources(self) -> None:
        manifest = json.loads(scenario.FIXTURE.read_bytes())
        manifest["composition_pins"]["core"] = "0" * 40
        pair = {"core": Path("core"), "browser": Path("browser")}
        with (
            patch.object(scenario, "stage") as stage,
            self.assertRaisesRegex(ValueError, "fixture and composition lock differ"),
        ):
            scenario.sources(Path("."), pair, select_candidates(manifest, True))
        stage.assert_not_called()

    def test_unexpected_build_failure_is_not_a_missing_prerequisite(self) -> None:
        with (
            patch.object(scenario, "sources", return_value={}),
            patch("subprocess.check_output", return_value="rustc"),
            patch.object(scenario, "build", side_effect=ValueError("broken worker")),
            self.assertRaisesRegex(ValueError, "broken worker"),
        ):
            scenario.run({"core": Path("core"), "browser": Path("browser")})


if __name__ == "__main__":
    unittest.main()
