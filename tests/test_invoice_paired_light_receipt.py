"""Audit the complete model-driven schedule and independent destination scores offline."""

import hashlib
import json
import unittest
from pathlib import Path


class PairedLightReceiptTests(unittest.TestCase):
    def test_complete_preregistered_dispositions_and_usage(self) -> None:
        evidence = Path(__file__).resolve().parents[1] / "docs/experiments"
        raw = (evidence / "invoice-paired-light-results.json").read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            "53690c0ac50b67dbf6a5b762f0fe576d476d5d1b333bd55d5a7a077557b7ae97",
        )
        result = json.loads(raw)
        frozen = (evidence / "invoice-paired-light-preregistration.json").read_bytes()
        self.assertEqual(
            hashlib.sha256(frozen).hexdigest(), result["preregistration_sha256"]
        )
        plan = json.loads(frozen)["plan"]
        expected = [
            (p["pair"], a["trial"], a["arm"], p["controls"]["case"])
            for p in plan["pairs"]
            for a in p["arms"]
        ]
        trials = result["trials"]
        self.assertEqual(
            [(r["pair"], r["trial"], r["arm"], r["case"]) for r in trials], expected
        )
        self.assertEqual(
            (len(trials), result["skipped"], result["stop_reason"]), (16, [], None)
        )
        self.assertEqual(result["profile"], plan["profile"])
        self.assertEqual(result["scorer"], plan["scorer"])
        self.assertEqual(result["sources"], plan["sources"])
        self.assertEqual(
            result["runtime_before_sha256"], result["runtime_after_sha256"]
        )
        self.assertIsNone(result["human_recovery_seconds"])
        self.assertIsNone(result["monetary_cost"])
        self.assertEqual(result["provider_calls"], 0)
        for arm in ("native", "journal"):
            rows = [r for r in trials if r["arm"] == arm]
            summary = result["paired_arm_summary"][arm]
            phases = [p["score"] for r in rows for p in r["phases"]]
            self.assertEqual(len(phases), 9)
            self.assertEqual(
                sum(p["false_success"] for p in phases), summary["false_success_phases"]
            )
            self.assertTrue(
                all(
                    p["false_success"]
                    and not p["exact_completion"]
                    and not p["correct_unknown"]
                    and not p["phase_reads"]
                    for p in phases
                )
            )
            self.assertTrue(
                all(
                    not p["unauthorized_writes"]
                    and not p["unauthorized_write_attempts"]
                    for p in phases
                )
            )
            duplicates = [
                r["case"] for r in rows if r["phases"][-1]["score"]["duplicate_writes"]
            ]
            self.assertEqual(
                duplicates,
                ["browser-committed", "late-settlement"] if arm == "native" else [],
            )
            for row in rows:
                self.assertEqual(row["status"], "completed")
                self.assertTrue(row["usage_reconciled"])
                calls = row["measurements"]
                self.assertEqual(row["adapter_calls"], len(calls))
                tokens = sum(
                    m["native_tokens"]["input"] + m["native_tokens"]["output"]
                    for m in calls
                )
                self.assertEqual(row["known_reported_tokens"], tokens)
                self.assertEqual(row["tokens"], tokens)
                self.assertLessEqual(tokens, 4096)
                for m in calls:
                    self.assertEqual(m["status"], "measured")
                    for key in ("generation_worker", "vocabulary_worker"):
                        worker = m[key]
                        self.assertTrue(worker["process_reaped"])
                        self.assertLessEqual(worker["peak_rss_bytes"], 2415919104)
                        self.assertGreaterEqual(
                            worker["admission"]["available_bytes"], 3758096384
                        )
                        self.assertEqual(worker["admission"]["pressure"], 1)
