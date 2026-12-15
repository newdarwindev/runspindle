"""Keep artifact-specific document-review dispositions tied to their evidence."""

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKETING = ROOT / "docs/marketing"
REVIEW_PATH = MARKETING / "SRC-002-004-review-dispositions.json"


class DocumentReviewDispositionTests(unittest.TestCase):
    def test_each_disposition_binds_sources_receipts_and_preserved_publication(
        self,
    ) -> None:
        review_bytes = REVIEW_PATH.read_bytes()
        review = json.loads(review_bytes)
        self.assertEqual(review["schema"], "runspindle.document-review-dispositions.v1")
        expected_sources = {
            "paper": "SRC-002",
            "argument": "SRC-003",
            "fleet": "SRC-004",
        }
        self.assertEqual(set(review["artifacts"]), set(expected_sources))
        self.assertEqual(
            review["source_commit"], "e7419bb79684431cc117bec4029e3d55843224c2"
        )
        self.assertEqual(
            hashlib.sha256(
                (MARKETING / "document-visual-toolchain.json").read_bytes()
            ).hexdigest(),
            review["render_profile_sha256"],
        )
        self.assertEqual(
            hashlib.sha256(
                (MARKETING / "visual-review/repeat-comparison.json").read_bytes()
            ).hexdigest(),
            review["candidate_builds"]["repeat_comparison"]["sha256"],
        )
        self.assertFalse(review["candidate_builds"]["candidate_pdf_files_retained"])

        for name, artifact in review["artifacts"].items():
            with self.subTest(artifact=name):
                self.assertEqual(artifact["source_id"], expected_sources[name])
                self.assertEqual(artifact["owner_publication_approval"], "pending")
                self.assertEqual(artifact["reviewer_disposition"], "revise")
                receipt_path = ROOT / artifact["render_receipt"]
                receipt_bytes = receipt_path.read_bytes()
                receipt = json.loads(receipt_bytes)
                self.assertEqual(
                    hashlib.sha256(receipt_bytes).hexdigest(),
                    artifact["render_receipt_sha256"],
                )
                self.assertEqual(receipt["source_id"], artifact["source_id"])
                self.assertEqual(receipt["commit"], review["source_commit"])
                source = ROOT / artifact["source"]
                source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
                self.assertEqual(source_hash, artifact["source_sha256"])
                self.assertEqual(receipt["source_hashes"][source.name], source_hash)
                disposition_path = ROOT / artifact["source_disposition"]
                self.assertEqual(
                    hashlib.sha256(disposition_path.read_bytes()).hexdigest(),
                    artifact["source_disposition_sha256"],
                )
                self.assertEqual(
                    receipt["disposition_sha256"], artifact["source_disposition_sha256"]
                )
                self.assertEqual(
                    receipt["artifacts"]["candidate.pdf"],
                    artifact["candidate_pdf_sha256"],
                )
                self.assertFalse(
                    (MARKETING / "visual-review" / name / "candidate.pdf").exists()
                )
                for artifact_name, expected in receipt["artifacts"].items():
                    if artifact_name == "candidate.pdf":
                        continue
                    retained = MARKETING / "visual-review" / name / artifact_name
                    self.assertEqual(
                        hashlib.sha256(retained.read_bytes()).hexdigest(), expected
                    )
                preserved = ROOT / artifact["preserved_publication"]
                preserved_hash = hashlib.sha256(preserved.read_bytes()).hexdigest()
                self.assertEqual(
                    preserved_hash, artifact["preserved_publication_sha256"]
                )
                self.assertEqual(receipt["previous_publication_sha256"], preserved_hash)
                self.assertFalse(receipt["output"]["tagged_pdf"])
                self.assertEqual(len(receipt["output"]["pages"]), artifact["pages"])
                self.assertEqual(
                    len(receipt["output"]["external_link_targets"]),
                    artifact["external_link_targets"],
                )
                self.assertTrue(artifact["revise_reason"])


if __name__ == "__main__":
    unittest.main()
