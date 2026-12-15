import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COVERAGE = json.loads((ROOT / "visual/coverage.json").read_text())


class StoryboardCoverageTests(unittest.TestCase):
    def test_component_review_scope_is_explicit(self) -> None:
        review = json.loads((ROOT / "visual/product-capture-review.json").read_text())
        guide = (ROOT / "docs/WORKFLOW_STORYBOARDS.md").read_text()
        self.assertIn(review["manual_screen_reader_review"]["receipt"], guide)
        self.assertNotIn("Screen-reader review was not run", guide)
        for name in ("h01", "h07"):
            story = review["stories"][name]
            self.assertEqual(
                story["component_evidence"]["baseline_approval"],
                "approved_synthetic_reference",
            )
            self.assertEqual(story["candidate_disposition"], "revise")
            self.assertEqual(story["actual_slack"], "not_run")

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

    def test_product_capture_review_keeps_reference_and_product_evidence_separate(
        self,
    ) -> None:
        review = json.loads((ROOT / "visual/product-capture-review.json").read_text())
        lock = json.loads((ROOT / "composition.lock.json").read_text())
        pins = {row["component"]: row["commit"] for row in lock["components"]}
        self.assertEqual(review["composition_pins"]["tether"], pins["tether"])
        self.assertEqual(review["composition_pins"]["console"], pins["console"])
        self.assertEqual(
            review["component_capture_pins"]["console"],
            "e4479e9d6403ad30326987db2ceaf61c5550500d",
        )
        ax_review = review["computed_accessibility_tree_review"]
        ax_receipt = ROOT / ax_review["receipt"]
        self.assertEqual(ax_review["status"], "passed_spot_check")
        self.assertEqual(
            ax_review["screen_reader"], "covered_by_separate_scoped_manual_review"
        )
        self.assertEqual(
            hashlib.sha256(ax_receipt.read_bytes()).hexdigest(),
            ax_review["sha256"],
        )
        ax_evidence = json.loads(ax_receipt.read_text())
        self.assertEqual(
            ax_evidence["source_revision"],
            review["component_capture_pins"]["console"],
        )
        self.assertEqual(ax_evidence["environment"]["external_requests"], 0)
        self.assertEqual(ax_evidence["result"]["unlabeled_interactive_count"], 0)
        sr_review = review["manual_screen_reader_review"]
        sr_receipt = ROOT / sr_review["receipt"]
        self.assertEqual(sr_review["status"], "passed_scoped_initial_and_dialog_flow")
        self.assertEqual(
            sr_review["component_revision"],
            review["component_capture_pins"]["console"],
        )
        self.assertEqual(
            hashlib.sha256(sr_receipt.read_bytes()).hexdigest(), sr_review["sha256"]
        )
        sr_evidence = json.loads(sr_receipt.read_text())
        self.assertIn("only", sr_review["scope"])
        self.assertTrue(sr_evidence["limitations"])
        self.assertEqual(
            sr_evidence["result"],
            "Pass for the sampled initial and dialog screen-reader flow. The dialog labels, description, controls, tab loop, Escape close and focus return were announced or observed through Orca.",
        )
        self.assertEqual(
            review["generated_reference_review"]["status"],
            "approved_synthetic_reference",
        )
        self.assertEqual(set(review["stories"]), {"h01", "h06", "h07", "h08", "h09"})
        capture_root = ROOT / "visual/product-captures/console-e4479e9"
        capture_receipt = capture_root / "evidence.json"
        capture_evidence = json.loads(capture_receipt.read_text())
        self.assertEqual(
            hashlib.sha256(capture_receipt.read_bytes()).hexdigest(),
            "ab88cf634d0f9af1e49ef31b2df109bc698b6c3e83fae44a70b194ea02fc034f",
        )
        self.assertEqual(
            capture_evidence["source_revision"],
            review["component_capture_pins"]["console"],
        )
        for story in review["stories"].values():
            with self.subTest(issue=story["issue"]):
                self.assertEqual(story["candidate_disposition"], "revise")
                self.assertIn(
                    story["component_capture_status"],
                    {
                        "partial_component_capture",
                        "partial_synthetic_component_capture",
                        "unavailable",
                    },
                )
                if story["component_capture_status"] == "partial_component_capture":
                    self.assertEqual(
                        story["component_revision"], pins[story["component"]]
                    )
                    self.assertEqual(
                        story["component_capture_review"],
                        "unapproved_local_render_approximation",
                    )
                    self.assertEqual(len(story["component_evidence"]["sha256"]), 64)
                    self.assertTrue(story["captures"])
                    for capture in story["captures"].values():
                        self.assertEqual(len(capture["sha256"]), 64)
                        self.assertIn(story["component_revision"], capture["url"])
                elif (
                    story["component_capture_status"]
                    == "partial_synthetic_component_capture"
                ):
                    self.assertEqual(
                        story["component_revision"], pins[story["component"]]
                    )
                    self.assertEqual(
                        story["component_capture_revision"],
                        review["component_capture_pins"][story["component"]],
                    )
                    self.assertEqual(
                        story["component_evidence"]["sha256"],
                        hashlib.sha256(capture_receipt.read_bytes()).hexdigest(),
                    )
                    self.assertIn(
                        "synthetic_read_only", story["component_capture_review"]
                    )
                    self.assertIn("screen_reader", story["responsive_accessibility"])
                    self.assertEqual(
                        story["responsive_accessibility"]["screen_reader"], "not_run"
                    )
                    for image in story["captures"].values():
                        path = ROOT / image["file"]
                        self.assertTrue(path.is_file())
                        self.assertEqual(
                            hashlib.sha256(path.read_bytes()).hexdigest(),
                            image["sha256"],
                        )
                else:
                    self.assertIsNone(story["capture_evidence"])
                    self.assertEqual(len(story["component_status_sha256"]), 64)
                    self.assertEqual(len(story["component_manifest_sha256"]), 64)
                    self.assertEqual(
                        story["responsive_accessibility"],
                        "not_assessed_on_implemented_surface",
                    )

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
