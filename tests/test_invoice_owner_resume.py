"""Independent owner-resume checks for the existing invoice recovery suite."""

import unittest

from tools.invoice_owner_resume import run


class OwnerResumeTests(unittest.TestCase):
    def test_exact_fixtures_and_teardown(self) -> None:
        first = run()
        self.assertEqual(first, run())
        self.assertEqual(len(first["cases"]), 28)
        self.assertEqual(first["teardown"], "verified")
        self.assertEqual(first["tether_projection"], "pinned_synthetic_native_source")
        self.assertEqual(first["tether_runtime_and_live_slack"], "not_run")
        self.assertEqual(first["thread_campaign"], "pinned_offline_campaign_sqlite")
        self.assertEqual(first["slack_thread"], "pinned_stored_fake_slack_sqlite")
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
                    "Unknown",
                    "Unknown",
                ],
            )
            for case in cases:
                self.assertEqual(case["simulated_human_active_ticks"], 4)
                phases = 2 if case["terminal"] == "Denied" else 3
                self.assertEqual(
                    (case["thread_sends"], case["thread_readbacks"]), (phases, phases)
                )
                self.assertEqual(
                    case["terminal_ack_lost_and_reconciled"],
                    case["variant"] == "read-only",
                )
            self.assertEqual([r["recovery_writes"] for r in cases], [1] + [0] * 13)
            self.assertEqual(
                [r["committed_effects"] for r in cases],
                [1, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1],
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
            ("wrong-active-time", "synthetic operator active interval"),
        ]:
            for strategy in ("native", "journal"):
                with (
                    self.subTest(mutation=mutation, strategy=strategy),
                    self.assertRaisesRegex(AssertionError, why),
                ):
                    run(mutation, strategy_only=strategy)
