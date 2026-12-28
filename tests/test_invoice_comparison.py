"""Regression and defect tests for the two immutable model schedules."""

import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import invoice_comparison as review


class ComparisonTests(unittest.TestCase):
    def test_real_journal_replays_keep_all_negative_results_and_denominators(self):
        for version, counts in (
            ("v1", (100, 90, 47020, 550, 10, 12, 22)),
            ("v2", (152, 132, 75954, 792, 0, 20, 20)),
        ):
            with self.subTest(version=version):
                report = review.compare(version)
                replay = report["replay"]
                self.assertEqual(replay["arms_rescored"], 20)
                self.assertEqual(replay["new_inference_calls"], 0)
                self.assertIsNone(replay["token_id_sequences_verified"])
                self.assertIsNone(report["provider_receipt"])
                self.assertEqual(report["disposition"], "deferred_no_api_spend")
                measured = report["historical"]
                keys = (
                    "adapter_calls",
                    "measured_generations",
                    "input_tokens",
                    "output_tokens",
                    "raw_false_confirmations",
                    "final_no_verdict",
                    "observed_phases",
                )
                self.assertEqual(tuple(measured["totals"][k] for k in keys), counts)
                for row in measured["by_strategy"].values():
                    self.assertEqual(row["arms"], 10)
                    self.assertEqual(row["exact_completions"], 0)
                    self.assertEqual(row["published_false_confirmations"], 0)
                    self.assertEqual(row["model_justified_unknowns"], 0)
                    self.assertEqual(row["raw_false_confirmations"], counts[4] // 2)
                    self.assertIsNone(row["local_compute_cost_usd"])
                    self.assertIsNone(row["active_human_recovery_seconds"])
                cases = {c["case"]: c for c in measured["cases"]}
                self.assertEqual(
                    cases["api-replay"]["classification"], "stable_key_replay"
                )
                self.assertEqual(
                    cases["before-dispatch"]["classification"], "proven_undispatched"
                )
                self.assertEqual(
                    cases["api-fresh-worker-after-commit"]["classification"],
                    "uncertain_write",
                )
                self.assertEqual(
                    cases["late-settlement"]["arms"]["journal"]["unreached_phases"], 1
                )

    def test_stop_on_mismatch_before_dispatch(self):
        original, recorded = review.archive("v1")
        for field in (
            "grant",
            "fault",
            "runtime",
            "source",
            "arm",
            "trial",
            "duplicate",
            "partial",
            "spend",
            "model",
            "isolation",
            "plan",
            "profile",
            "limit",
        ):
            frozen, result = copy.deepcopy((original, recorded))
            pair = frozen["plan"]["pairs"][0]
            with self.subTest(field=field), self.assertRaises(review.Mismatch):
                if field == "grant":
                    pair["initial_request"]["recovery_grant"] = "read"
                elif field == "fault":
                    pair["controls"]["fault"] = "pending"
                elif field == "runtime":
                    result["runtime_stable"] = False
                elif field == "source":
                    result["sources"]["tools/browser_effect_hero.py"] = "wrong"
                elif field in ("arm", "trial"):
                    result["trials"][0][field] = "unknown"
                elif field == "duplicate":
                    result["trials"][0] = result["trials"][1]
                elif field == "partial":
                    result["trials"].pop()
                elif field == "spend":
                    result["monetary_cost"] = False
                elif field == "model":
                    result["profile"]["model_sha256"] = "0" * 64
                elif field == "isolation":
                    result["network_isolation"]["route_count"] = 1
                elif field == "plan":
                    result["preregistration_sha256"] = review.ARCHIVES["v2"][0]
                elif field == "profile":
                    result["profile"]["max_tokens_per_trial"] = 1
                else:
                    frozen["config"]["resource_budget"]["arms"] = 1
                review.matched_schedule("v1", frozen, result)

    def test_archives_are_content_bound(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "changed.json"
            path.write_text("{}")
            with self.assertRaises(review.Mismatch):
                review.pinned_json(path, review.ARCHIVES["v1"][1])

    def test_reject_changed_observations_usage_and_duplicate_measurements(self):
        frozen, result = review.archive("v2")
        capsule = json.loads(review.native.CAPSULE.read_bytes())
        first = frozen["plan"]["pairs"][0]
        request = {
            "task": first["initial_request"],
            "phase": 0,
            "history": [],
            "dispatch_evidence": "Dispatch possible",
            "remaining_tokens": 4096,
            "seed": first["controls"]["seed"],
        }
        for defect in (
            "usage",
            "prompt",
            "duplicate",
            "state",
            "phase",
            "missing",
            "score",
        ):
            rows = copy.deepcopy(result["trials"][:1])
            replay = review.Replay(rows, capsule, None)
            event = rows[0]["measurements"][0]
            with self.subTest(defect=defect), self.assertRaises(review.Mismatch):
                if defect == "usage":
                    event["native_tokens"]["output"] = True
                elif defect == "prompt":
                    event["prompt_sha256"] = "changed"
                elif defect == "duplicate":
                    replay.diagnostics.add(event["private_diagnostics_sha256"])
                elif defect == "state":
                    event["started_generation"] = False
                elif defect == "phase":
                    event["phase"] = 1
                elif defect == "missing":
                    rows[0]["measurements"].clear()
                else:
                    actual = copy.deepcopy(rows[0])
                    actual["phases"][0]["published_status"] = "Verified"
                    replay.turn = actual["adapter_calls"]
                    replay.reconcile(actual)
                replay.decide(request, 0.0)

    def test_cumulative_writes_are_counted_once_and_raw_claims_are_distinct(self):
        _, recorded = review.archive("v1")
        row = next(t for t in recorded["trials"] if len(t["phases"]) == 2)
        for p in row["phases"]:
            p["score"]["duplicate_writes"] = 1
        self.assertEqual(review.aggregate([row])["duplicate_writes"], 1)
        self.assertEqual(review.aggregate([row])["published_false_confirmations"], 0)
        row["phases"][0]["published_status"] = "Verified"
        self.assertEqual(review.aggregate([row])["published_false_confirmations"], 1)
        with self.assertRaisesRegex(review.Mismatch, "incomplete"):
            review.by_case([row])
