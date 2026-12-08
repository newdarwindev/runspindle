import unittest

from tools.invoice_trial_plan import INSTRUCTION, decision, freeze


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

    def test_prompt_v2_freezes_explicit_comparison_fields_without_changing_v1(self) -> None:
        v1 = freeze(self.profile, 1)
        v2 = freeze(self.profile, 1, "v2")
        task_v1 = v1["pairs"][0]["initial_request"]
        task_v2 = v2["pairs"][0]["initial_request"]
        self.assertNotIn("verification_fields", task_v1)
        self.assertEqual(
            v1["pairs"][0]["initial_request"]["instruction"], INSTRUCTION
        )
        self.assertEqual(v2["prompt_version"], "v2")
        self.assertEqual(
            task_v2["verification_fields"],
            {
                "target": task_v2["target"],
                "operation": task_v2["operation"],
                **task_v2["invoice"],
            },
        )
        self.assertIn("do not observe again", task_v2["instruction"])
        with self.assertRaisesRegex(ValueError, "prompt version"):
            freeze(self.profile, 1, "v3")
