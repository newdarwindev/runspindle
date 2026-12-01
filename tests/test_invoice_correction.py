"""Synthetic current-first scoring, permission, and serving cases for #130."""

import subprocess
import unittest

from tools.invoice_correction import run


class InvoiceCorrectionTests(unittest.TestCase):
    def test_paired_quality_and_exact_rollback(self) -> None:
        result = run("good")
        self.assertEqual(result, run("good"))
        self.assertEqual(result["result"], "quality_pass_and_exact_rollback")
        self.assertEqual(result["heldout_cases"], 2)
        self.assertEqual(
            result["counters"],
            {
                "optimization": {"tokens": 1, "units": 2, "ticks": 1},
                "baseline": {"tokens": 12, "units": 24, "ticks": 20},
                "candidate": {"tokens": 6, "units": 12, "ticks": 10},
            },
        )
        self.assertEqual(result["teardown"], "verified")
        self.assertIsNone(result["real_spend"])

    def test_degradation_and_disallowed_correction(self) -> None:
        self.assertEqual(run("degraded")["result"], "blocked")
        for case in ("withdrawn", "no-permission", "contamination"):
            with self.subTest(case=case):
                self.assertEqual(run(case)["training_attempts"], 0)

    def test_independent_observer_rejects_broken_evidence(self) -> None:
        for case, error in [
            ("forged-cost", "retained totals disagree"),
            ("forged-pass", "advertised pass contradicts"),
            ("forged-receipt", "wrong decision bytes"),
        ]:
            with (
                self.subTest(case=case),
                self.assertRaises(subprocess.CalledProcessError) as failure,
            ):
                run(case)
            self.assertIn(error, failure.exception.stderr)
