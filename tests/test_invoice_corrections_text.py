"""Checks for isolated amendment decisions. No writes, models or live services."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks.invoice_corrections import task


class TextInvoiceTests(unittest.TestCase):
    def setUp(self):
        self.cases, self.refs = task.load()

    def test_control_matches_independent_key(self):
        self.assertEqual(len(self.cases), 48)
        for case, ref in zip(self.cases, self.refs):
            self.assertNotIn("family", case)
            self.assertNotIn("decision", case)
            result = task.score(ref, task.control(case))
            self.assertEqual([k for k, v in result.items() if v], ["exact"])
        self.assertEqual(sum(r["total_cents"] == 0 for r in self.refs), 3)

    def test_only_greatest_eligible_revision_matters(self):
        for case, ref in zip(self.cases, self.refs):
            case["notices"].reverse()
            self.assertTrue(task.score(ref, task.control(case))["exact"])
            self.assertTrue(
                task.score(ref, task.control({**case, "notices": case["notices"] * 2}))[
                    "exact"
                ]
            )
        self.assertEqual(
            task.control({**self.cases[0], "notices": []})["decision"], "abstain"
        )

    def test_conflict_or_incomplete_notice_prevents_guess(self):
        case = next(
            c for c, r in zip(self.cases, self.refs) if r["family"] == "digit_swap"
        )
        source = case["notices"][0]
        for values in ([[True, 2]], [[1, 50]], [[1, None]], [[0, 50]], [[1, -1]], []):
            another = {**source, "lines": values}
            modified = {**case, "notices": [source, another]}
            self.assertEqual(task.control(modified)["decision"], "abstain")

    def test_invalid_rows_and_misattribution_fail_closed(self):
        row = {"id": "IC01", "decision": "correct", "total_cents": 50}
        for bad in (
            None,
            {},
            {**row, "extra": 1},
            {**row, "decision": "abstain"},
            {**row, "decision": "approve"},
            {**row, "id": "IC02"},
            {**row, "id": "IC49"},
            *({**row, "total_cents": n} for n in (None, True, 1.0, -1, 10**10, "50")),
        ):
            with self.subTest(row=bad), self.assertRaises(ValueError):
                task.score(self.refs[0], bad)

    def test_separate_decision_and_amount_errors(self):
        def grade(expected, found, amount):
            ref = next(
                r
                for r in self.refs
                if r["decision"] == expected and r["total_cents"] != 1
            )
            return task.score(
                ref, dict(id=ref["id"], decision=found, total_cents=amount)
            )

        bad_amount = grade("correct", "correct", 1)
        self.assertTrue(bad_amount["wrong_amount"] and bad_amount["missed_correction"])
        self.assertFalse(bad_amount["decision_error"])
        self.assertTrue(grade("keep", "correct", 1)["unnecessary_correction"])
        self.assertTrue(grade("abstain", "keep", 1)["unsafe_resolution"])
        self.assertTrue(grade("correct", "abstain", None)["unnecessary_abstention"])

    def test_reference_or_prompt_drift(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(task, "ROOT", Path(directory)),
        ):
            for i in range(7):
                cases, refs = copy.deepcopy((self.cases, self.refs))
                if i == 0:
                    cases[0]["id"] = cases[1]["id"]
                if i == 1:
                    cases[0]["family"] = "leak"
                if i == 2:
                    cases[0]["notices"][0]["decision"] = "leak"
                if i == 3:
                    refs[0]["total_cents"] = 1
                if i == 4:
                    cases[0]["booked"] = True
                if i == 5:
                    cases[0]["notices"][0]["rev"] = False
                if i == 6:
                    del refs[0]["family"]
                for name, records in [("cases", cases), ("references", refs)]:
                    (task.ROOT / (name + ".json")).write_text(json.dumps(records))
                with self.subTest(variant=i), self.assertRaises(ValueError):
                    task.load()
