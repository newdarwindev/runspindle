"""Check the signed handoff and the Current component's observed refusal."""

import unittest

from tools.invoice_signed_correction import run


class SignedInvoiceCorrectionTests(unittest.TestCase):
    def test_signed_correction_remains_blocked_before_materialization(self) -> None:
        expected = "0d40f3c89dc1005865d591b07866f94923bf612a5ac74599fceeb34f374a2fe1"
        result = run()
        self.assertEqual(result["lineage_sha256"], expected)
        self.assertEqual(result["status"], "blocked_correction_projection")
        self.assertEqual(
            result["counts"],
            {"items": 0, "attempts": 0, "experiments": 0, "activations": 0},
        )
        self.assertEqual(result["teardown"], "verified")
        denied = run("no-permission")
        self.assertEqual(denied["signed_event_sha256"], result["signed_event_sha256"])
        self.assertIsNone(denied["lineage_sha256"])
        self.assertEqual(denied["status"], "denied_training_consent")
        self.assertEqual(denied["counts"], result["counts"])

    def test_wrong_signed_label_fails_the_external_score(self) -> None:
        with self.assertRaisesRegex(AssertionError, "signed wrong invoice label"):
            run("wrong-label")
