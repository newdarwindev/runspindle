from __future__ import annotations

import unittest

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


if __name__ == "__main__":
    unittest.main()
