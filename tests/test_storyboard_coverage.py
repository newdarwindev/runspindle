import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COVERAGE = json.loads((ROOT / "visual/coverage.json").read_text())


class StoryboardCoverageTests(unittest.TestCase):
    def test_original_dispositions_resolve_to_canonical_families(self) -> None:
        families = COVERAGE["canonical_families"]
        expected = {
            "runspindle": [*range(1, 20), *range(22, 27)],
            "runspindle-core": [1, 2, 3, 4, 5, 8],
            "runspindle-host": [1, 2, 4],
            "runspindle-browser": list(range(1, 10)),
            "runspindle-tether": [1, 2, 3],
            "runspindle-refinery": [1, 2, 3, 4, 5, 6, 9, 10],
            "runspindle-console": [1, 2, 3],
            "runspindle-platform": [1, 2, 3, 4],
        }
        self.assertEqual(
            set(COVERAGE["issue_dispositions"]),
            {f"{repo}#{n}" for repo, numbers in expected.items() for n in numbers},
        )
        self.assertEqual(len(families), 6)
        for item in COVERAGE["issue_dispositions"].values():
            self.assertTrue(item["disposition"].strip())
            self.assertTrue(set(item["families"]) <= set(families) | {"composition"})

    def test_review_binds_the_render_receipt_and_all_later_slots(self) -> None:
        evidence_path = ROOT / COVERAGE["composition_evidence"]
        evidence = json.loads(evidence_path.read_text())
        review = COVERAGE["independent_storyboard_review"]
        self.assertEqual(
            review["retained_generation_receipt_sha256"],
            hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
        )
        slots = {f"runspindle#{row['issue']}" for row in evidence["coverage"].values()}
        self.assertEqual(set(COVERAGE["hero_parent_criteria"]), slots)
        self.assertEqual(
            review["approved_pixel_difference_threshold"],
            evidence["checks"]["comparison_threshold_changed_pixels"],
        )
        for row in evidence["coverage"].values():
            self.assertTrue((evidence_path.parent / row["reference"]).is_file())
            self.assertEqual(set(row["actual_render"]), {"capture", "status"})
