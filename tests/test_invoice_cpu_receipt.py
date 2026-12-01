"""Audit the one retained model pilot without invoking inference."""

import hashlib
import json
import unittest
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/experiments"


class RetainedInvoicePilotTest(unittest.TestCase):
    def test_complete_frozen_outcomes_and_usage(self) -> None:
        raw = (EVIDENCE / "invoice-cpu-results.json").read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            "ccea5917f549924ac58af8b661587d9b6d78828fc01fca188feae9a6c8e00754",
        )
        receipt = json.loads(raw)
        plan = json.loads((EVIDENCE / "invoice-cpu-preregistration.json").read_bytes())[
            "plan"
        ]
        config = (EVIDENCE / "invoice-cpu-profile.json").read_bytes()
        self.assertEqual(
            hashlib.sha256(config).hexdigest(), receipt["configuration_sha256"]
        )
        self.assertEqual(receipt["profile"], plan["profile"])
        self.assertEqual(receipt["scorer"], plan["scorer"])
        self.assertEqual(receipt["sources"], plan["sources"])
        self.assertEqual(receipt["repetitions"], 1)
        self.assertEqual(receipt["provider_calls"], 0)
        self.assertIsNone(receipt["monetary_cost"])
        self.assertIsNone(receipt["human_recovery_seconds"])

        rows = receipt["trials"]
        expected = [
            (pair["pair"], arm["trial"], arm["arm"], pair["controls"]["case"])
            for pair in plan["pairs"]
            for arm in pair["arms"]
        ]
        self.assertEqual(len(expected), 16)
        self.assertEqual(
            [(r["pair"], r["trial"], r["arm"], r["case"]) for r in rows], expected
        )
        for pair in plan["pairs"]:
            matched = [r for r in rows if r["pair"] == pair["pair"]]
            self.assertEqual({r["arm"] for r in matched}, {"native", "journal"})
            self.assertEqual(len({r["meter"][0]["prompt_sha256"] for r in matched}), 1)
        for row in rows:
            with self.subTest(trial=row["trial"]):
                start, finish = row["meter"]
                self.assertEqual(
                    (start["kind"], finish["kind"]), ("started", "finished")
                )
                self.assertEqual(row["adapter_calls"], 1)
                self.assertEqual(start["input_tokens"], finish["input_tokens"])
                self.assertEqual(finish["output_tokens"], start["max_new_tokens"])
                self.assertEqual(
                    finish["output_tokens"], json.loads(config)["max_new_tokens"]
                )
                counted = finish["input_tokens"] + finish["output_tokens"]
                self.assertEqual(
                    (row["tokens"], row["known_reported_tokens"]), (counted, counted)
                )
                self.assertLessEqual(
                    counted, receipt["profile"]["max_tokens_per_trial"]
                )
                self.assertLess(
                    row["decision_wall_seconds"],
                    receipt["profile"]["timeout_seconds_per_trial"],
                )
                self.assertEqual(row["status"], "invalid_or_unavailable_response")
                self.assertEqual(row["turns"], [])
                (phase,) = row["phases"]
                self.assertFalse(phase["decision_reached"])
                self.assertEqual(phase["score"]["claim"], "No verdict")
                self.assertEqual(phase["score"]["recovery_posts"], 0)
                self.assertEqual(phase["score"]["phase_reads"], 0)
        self.assertEqual(len({r["meter"][1]["output_sha256"] for r in rows}), 1)
