import unittest

from tools.invoice_trial_plan import decision, freeze


class InvoiceTrialPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = dict(
            model_sha256="a" * 64,
            runtime_sha256="b" * 64,
            configuration_sha256="c" * 64,
            seed=107,
            max_decisions_per_trial=6,
            max_tokens_per_trial=1024,
            timeout_seconds_per_trial=90,
        )

    def test_freezes_matched_controls_and_counterbalances(self) -> None:
        plan = freeze(self.profile, 2)
        self.assertEqual(plan, freeze(self.profile, 2))
        self.assertEqual(plan["scheduled_trials"], 40)
        self.assertIsNone(plan["actual_results"])
        ids = [arm["trial"] for pair in plan["pairs"] for arm in pair["arms"]]
        self.assertEqual(len(ids), len(set(ids)))
        for pair in plan["pairs"]:
            self.assertEqual(
                set(pair["initial_request"]),
                {
                    "invoice",
                    "operation",
                    "target",
                    "worker",
                    "instruction",
                    "recovery_grant",
                    "native_controls",
                    "response",
                },
            )
            self.assertEqual({arm["status"] for arm in pair["arms"]}, {"not_run"})
            self.assertEqual(
                {arm["arm"] for arm in pair["arms"]}, {"journal", "native"}
            )
        first = plan["pairs"][0]
        second = plan["pairs"][10]
        self.assertEqual(first["initial_request"], second["initial_request"])
        self.assertEqual(first["arms"][0]["arm"], second["arms"][1]["arm"])
        self.assertNotEqual(first["controls"]["seed"], second["controls"]["seed"])

    def test_rejects_unpinned_unbounded_or_extraneous_input(self) -> None:
        for change in (
            dict(seed=True),
            dict(max_decisions_per_trial=0),
            dict(model_sha256="unbound"),
            dict(timeout_seconds_per_trial=3600),
            dict(endpoint="synthetic"),
        ):
            with self.assertRaises(ValueError):
                freeze(dict(self.profile, **change), 1)
        with self.assertRaises(ValueError):
            freeze(self.profile, 21)
        self.assertEqual(decision({"action": "observe"}), "observe")
        for value in (
            {"action": "observe", "account": "other"},
            {"action": "shell"},
            {},
        ):
            with self.assertRaises(ValueError):
                decision(value)
