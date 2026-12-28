"""Recheck sanitized evidence and disjoint example inputs with no network."""

import copy
import json
import unittest
from unittest.mock import patch

from benchmarks.invoice_corrections import evaluate as ev


class PublicEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batches = ev.examples()

    def test_published_evidence_is_offline_and_distinct(self):
        with patch("socket.socket", side_effect=AssertionError):
            checked = ev.receipt()
        self.assertEqual(checked["validated_receipts"], 2)
        self.assertEqual(checked["api_calls_by_verifier"], 0)
        self.assertEqual(
            (checked["exact"], checked["scored_cases"], checked["unscored_cases"]),
            (20, 24, 24),
        )
        record = json.loads((ev.task.ROOT / "verification.json").read_bytes())
        self.assertTrue(
            {c["request_sha256"] for c in record["calls"]}.isdisjoint(
                {b.digest for b in self.batches}
            )
        )
        self.assertEqual(checked["modeled_usd"], "0.000903000")
        self.assertEqual(checked["available_usd"], "1.499097000")

    def test_reject_duplicate_receipts_wrong_usage_and_wrong_order(self):
        record = ev.strict_json((ev.task.ROOT / "verification.json").read_bytes())
        for k, v in (
            ("input_tokens", True),
            ("cached_input_tokens", 99_999),
            ("output_tokens", 4_097),
            ("model", "unexpected"),
            ("reserved_usd", "0"),
            ("modeled_usd", "0"),
            ("cumulative_stream_usd", "0"),
            ("receipt_sha256", record["calls"][0]["receipt_sha256"]),
            ("request_sha256", record["calls"][0]["request_sha256"]),
            ("reserved_utc", "2000-01-01T00:00:00Z"),
            ("cash_charged_usd", 0),
        ):
            altered = copy.deepcopy(record)
            altered["calls"][1][k] = v
            with self.subTest(k=k), self.assertRaises(ev.Stop):
                ev.validate_record(altered)
        with self.assertRaises(ev.Stop):
            ev.validate_record({**record, "calls": record["calls"][:1]})

    def test_plan_excludes_labels_and_is_deterministic(self):
        other = ev.examples()
        self.assertEqual([b.digest for b in other], [b.digest for b in self.batches])
        self.assertEqual(len({b.run for b in other}), 2)
        for b in other:
            q = ev.strict_json(b.body)
            self.assertNotIn("family", q["input"])
            self.assertEqual(ev.strict_json(q["input"]), {"cases": list(b.cases)})
            self.assertEqual(q["service_tier"], "default")
            self.assertFalse(q["store"] or q["tools"] or q["stream"])
            self.assertTrue(q["text"]["format"]["strict"])
            self.assertEqual(b.description()["reservation_usd"], "0.528072000")
        self.assertLessEqual(2 * ev.RESERVE, ev.LIMIT)

    def test_exact_results_and_unscored_cases_are_distinct(self):
        rows = {
            b.run: [{k: r[k] for k in ("id", *ev.task.FIELDS)} for r in b.refs]
            for b in self.batches
        }
        full = ev.summarize(self.batches, rows)
        self.assertEqual(full["exact"]["count"], 48)
        self.assertFalse(full["mismatches"])
        self.assertTrue(all(m["count"] == 0 for m in full["errors"].values()))
        rows.pop(self.batches[0].run)
        self.assertEqual(ev.summarize(self.batches, rows)["unscored_cases"], 24)
        missing = ev.summarize(self.batches, {})
        self.assertIsNone(missing["exact"]["fraction"])
        self.assertIsNone(missing["exact"]["wilson95"])
        self.assertEqual(ev.rate(1, 1)["wilson95"], [0.206549, 1])

    def test_schema_rejects_bad_cohorts_and_malformed_json(self):
        a, b = self.batches
        rows = [ev.task.control(c) for c in a.cases]
        self.assertEqual(ev.validate_rows(a, ev.pack({"rows": rows[::-1]})), rows)
        for invalid in (
            rows[:-1],
            rows + rows[:1],
            rows[1:] + [rows[1]],
            [{}] + rows[1:],
            [{**rows[0], "extra": 0}] + rows[1:],
        ):
            with self.assertRaises(ev.Stop):
                ev.validate_rows(a, ev.pack({"rows": invalid}))
        with self.assertRaises(ev.Stop):
            ev.validate_rows(b, ev.pack({"rows": rows}))
        for raw in (b'{"rows":[],"rows":[]}', b"Infinity", b"1e9000", b"NaN", b"{}{}"):
            with self.assertRaises(ev.Stop):
                ev.validate_rows(a, raw)
