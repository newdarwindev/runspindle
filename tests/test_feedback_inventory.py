"""The candidate hero is mandatory even when optional local tests lack sources."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tools import feedback_hero, hygiene

ROOT = Path(__file__).resolve().parents[1]


class FeedbackInventoryTests(unittest.TestCase):
    def test_hero_has_one_mandatory_partition_assignment(self) -> None:
        inventory = json.loads((ROOT / "hygiene.json").read_bytes())
        checks = [
            entry for entry in inventory["checks"] if entry["id"] == "feedback-hero"
        ]
        self.assertEqual(len(checks), 1)
        entry = checks[0]
        self.assertNotIn("not_applicable", entry)
        self.assertTrue(
            {
                "tools/materialized_feedback_hero.py",
                "local/feedback-sources/refinery/refinery/dataset_batch.py",
                "local/feedback-sources/refinery/refinery/dataset_materialization.py",
            }.issubset(entry["required_files"])
        )
        self.assertEqual(
            entry["command"],
            [
                "python3",
                "tools/feedback_hero.py",
                "--tether",
                "local/feedback-sources/tether",
                "--refinery",
                "local/feedback-sources/refinery",
            ],
        )
        partitions = json.loads((ROOT / "validation-partitions.json").read_bytes())[
            "partitions"
        ]
        self.assertEqual(
            [
                name
                for name, ids in partitions.items()
                for identity in ids
                if identity == "feedback-hero"
            ],
            ["component"],
        )

    def test_missing_candidate_sources_fail_before_child_execution(self) -> None:
        entry = next(
            entry
            for entry in json.loads((ROOT / "hygiene.json").read_bytes())["checks"]
            if entry["id"] == "feedback-hero"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in entry["required_files"]:
                if name.startswith("local/"):
                    continue
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("synthetic")
            with patch.object(subprocess, "Popen") as child:
                receipt = hygiene.run_entry(root, entry)
            child.assert_not_called()
            self.assertEqual(receipt["status"], "failed")
            self.assertEqual(receipt["reason"], "required_file_missing")

    def test_ci_prepares_exact_sources_for_component_and_quality(self) -> None:
        workflow = (ROOT / ".github/workflows/validation.yml").read_text()
        sources = json.loads(feedback_hero.MANIFEST.read_bytes())["sources"]
        for job, following in (("quality", "component"), ("component", "rust")):
            section = workflow.split("  " + job + ":\n", 1)[1].split(
                "  " + following + ":\n", 1
            )[0]
            self.assertEqual(section.count("fetch-depth: 0"), 3)
            for source in sources.values():
                self.assertIn(f"ref: {source['commit']}", section)
            self.assertIn("RUNSPINDLE_FEEDBACK_HERO_TETHER:", section)
            self.assertIn("RUNSPINDLE_FEEDBACK_HERO_REFINERY:", section)
            self.assertIn("MYPYPATH:", section)
            self.assertNotIn("continue-on-error", section)

    def test_tether_only_and_six_family_materialized_lanes(self) -> None:
        tether = ROOT / "components/tether"
        refinery = ROOT / "components/refinery"

        def run_lane(mode: str) -> dict[str, Any]:
            child = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    *(["-O"] if sys.flags.optimize else []),
                    str(ROOT / "tools/materialized_feedback_hero.py"),
                    "--mode",
                    mode,
                    "--tether",
                    str(tether),
                    *(["--refinery", str(refinery)] if mode == "joint" else []),
                ],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                check=True,
                timeout=180,
            )
            result = json.loads(child.stdout)
            if not isinstance(result, dict):
                self.fail(f"Invalid {mode} output")
            return result

        isolated = run_lane("tether-only")
        self.assertEqual(isolated["status"], "passed")
        self.assertIs(isolated["refinery_imported"], False)
        self.assertEqual(isolated["collection_authority"], "denied")
        self.assertEqual(isolated["training_authority"], "denied")
        self.assertEqual(isolated["replay"]["provider_attempts"], 1)
        self.assertEqual(isolated["replay"]["retained_revisions"], 1)
        self.assertEqual(isolated["repeat_runs"], 2)
        self.assertEqual(isolated["replay"]["duplicate_callback"], "unchanged")
        self.assertEqual(isolated["replay"]["conflict"], "quarantined")
        joint = run_lane("joint")
        split = joint["family_split"]
        self.assertEqual(split["status"], "passed")
        self.assertEqual(split["family_count"], 6)
        self.assertEqual(split["cross_family_leakage"], "none")
        self.assertEqual(split["missing_context"], "quarantined")
        self.assertTrue(split["input_order_stable"])
        self.assertTrue(split["mutation_detected"])
        self.assertEqual(joint["status"], "passed")
        self.assertEqual(joint["repeat_runs"], 2)
        self.assertEqual(joint["materialized_dataset_items"], 6)
        self.assertEqual(joint["materialized_families"], 6)
        self.assertEqual(joint["replay"]["heldout_families"], 1)
        self.assertEqual(joint["replay"]["train_families"], 5)
        self.assertEqual(joint["materialized_cross_family_leakage"], "none")
        self.assertEqual(joint["system_acceptance"], "blocked")
