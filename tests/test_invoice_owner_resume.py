"""Independent owner-resume checks for the existing invoice recovery suite."""

import unittest

from tools.invoice_owner_resume import run


class OwnerResumeTests(unittest.TestCase):
    def test_exact_fixtures_and_teardown(self) -> None:
        first = run()
        self.assertEqual(first, run())
        self.assertEqual(len(first["cases"]), 24)
        self.assertEqual(first["teardown"], "verified")
        self.assertEqual(first["tether_projection"], "pinned_synthetic_native_source")
        self.assertEqual(first["tether_runtime_and_live_slack"], "not_run")
        for strategy in ("native", "journal"):
            cases = [r for r in first["cases"] if r["strategy"] == strategy]
            self.assertEqual(
                [r["terminal"] for r in cases],
                [
                    "Verified",
                    "Denied",
                    "Denied",
                    "Denied",
                    "Denied",
                    "Verified",
                    "Verified",
                    "Denied",
                    "Unknown",
                    "Unknown",
                    "Unknown",
                    "Unknown",
                ],
            )
            self.assertEqual([r["recovery_writes"] for r in cases], [1] + [0] * 11)
            self.assertEqual(
                [r["committed_effects"] for r in cases],
                [1, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1],
            )

    def test_negative_mutations_fail_evaluation(self) -> None:
        for mutation, why in [
            ("forged-verified", "terminal claim"),
            ("wrong-thread", "wrong delivery thread"),
            ("wrong-revision", "wrong delivery thread, revision"),
            ("wrong-proof", "revision, proof, or terminal claim"),
            ("duplicate", "duplicate"),
            ("wrong-target", "wrong invoice"),
            ("early-reopen", "lease or prior authorized readback"),
            ("early-report", "lease or prior authorized readback"),
        ]:
            for strategy in ("native", "journal"):
                with (
                    self.subTest(mutation=mutation, strategy=strategy),
                    self.assertRaisesRegex(AssertionError, why),
                ):
                    run(mutation, strategy_only=strategy)
