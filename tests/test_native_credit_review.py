"""Synthetic JSON and independent offline checks for the native credit review."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tools import native_credit_review as review

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/native_credit_review.py"
FIXTURE = ROOT / "tests/fixtures/native-credit-review.json"
LANES = {
    "runspindle#22",
    "runspindle#23",
    "runspindle#24",
    "runspindle-core#8",
    "runspindle-host#4",
}
GATES = {"runspindle#26", "runspindle#145"}


def encode(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")


def approved(receipt: dict[str, Any]) -> dict[str, Any]:
    return {
        **{k: receipt[k] for k in ("ticket", "test_id", "workload_sha256", "model")},
        "receipt_sha256": hashlib.sha256(encode(receipt)).hexdigest(),
        "estimate_usd_nanos": 99,
    }


def synthetic(index: int) -> dict[str, Any]:
    return {
        "authorized": True,
        "sanitized": True,
        "ticket": "runspindle-host#4",
        "test_id": f"fixture-{index}",
        "workload_sha256": "b" * 64,
        "model": "fixture-model",
        "timestamp": f"2000-01-01T00:01:0{index}Z",
        "receipt_ref": f"fixture-receipt-{index}",
        "input_tokens": 12,
        "output_tokens": 5,
        "metered_usd_nanos": 11,
        "cash_charged_usd_nanos": 0,
        "cumulative_usd_nanos": 11 * index,
    }


class CreditReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.packet = json.loads(FIXTURE.read_bytes())

    def result(self) -> dict[str, Any]:
        result = review.review(encode(self.packet))
        self.assertIs(result["live_authorized"], False)
        self.assertEqual(result["disposition"], "deferred_no_api_spend")
        self.assertEqual(result["funding"], "unverified")
        self.assertEqual(result["historical_accounting"]["comparison"], "not_performed")
        return result

    def ledger(self) -> dict[str, Any]:
        result: dict[str, Any] = self.result()["historical_accounting"]
        return result

    def blocked(self, problem: str) -> None:
        ledger = self.ledger()
        self.assertEqual(ledger["trace"], "blocked")
        self.assertIn(problem, ledger["problems"])
        for key in (
            "input_tokens",
            "output_tokens",
            "metered_usd_nanos",
            "cash_charged_usd_nanos",
        ):
            self.assertIsNone(ledger[key])

    def load_receipts(self, *receipts: dict[str, Any]) -> None:
        self.packet["evaluations"] = [approved(row) for row in receipts]
        self.packet["receipts"] = list(receipts)

    def test_exact_ticket_matrix_no_evaluations_no_charge_claim(self) -> None:
        result = self.result()
        self.assertEqual(result["evidence_class"], "synthetic")
        self.assertEqual(result["eligibility"], "no_eligible_workload")
        rows = {r["ticket"]: r for r in result["tickets"]}
        self.assertEqual(set(rows), LANES | GATES)
        for ticket, row in rows.items():
            self.assertEqual(row["live_acceptance"], "not_run")
            self.assertEqual(
                row["promotional_eligibility"],
                "excluded" if ticket in LANES else "no_independent_workload",
            )
            self.assertEqual(
                row["offline_issue"], self.packet["tickets"][ticket]["offline_issue"]
            )
        self.assertEqual(rows["runspindle#26"]["scope"], "shared_approval_gate")
        self.assertEqual(rows["runspindle#145"]["scope"], "credential_readiness")
        ledger = self.ledger()
        self.assertEqual(ledger["trace"], "no_evaluations")
        self.assertEqual(ledger["receipts"], 0)
        for key in (
            "estimated_usd_nanos",
            "metered_usd_nanos",
            "cash_charged_usd_nanos",
        ):
            self.assertIsNone(ledger[key])

    def test_closing_an_offline_issue_cannot_qualify_a_live_lane(self) -> None:
        self.packet["tickets"]["runspindle#22"]["offline_issue"]["state"] = "closed"
        result = self.result()
        self.assertEqual(result["tickets"][0]["offline_issue"]["state"], "closed")
        self.assertEqual(result["tickets"][0]["live_acceptance"], "not_run")
        self.assertEqual(result["composition"]["aggregate"], "blocked")
        self.assertEqual(result["composition"]["H02_current_pin"], "not_run")
        self.assertIn("historical", result["composition"]["H02"])

    def test_missing_extra_or_misclassified_ticket_fails_closed(self) -> None:
        tickets = self.packet["tickets"]
        for key in tickets:
            packet = copy.deepcopy(self.packet)
            del packet["tickets"][key]
            with self.assertRaisesRegex(review.Invalid, "ticket_inventory"):
                review.review(encode(packet))
        for field, value in (
            ("scope", "direct_api"),
            ("offline_issue", tickets["runspindle#23"]["offline_issue"]),
        ):
            packet = copy.deepcopy(self.packet)
            packet["tickets"]["runspindle#22"][field] = value
            with self.assertRaises(review.Invalid):
                review.review(encode(packet))
        tickets["runspindle#25"] = tickets["runspindle#22"]
        with self.assertRaisesRegex(review.Invalid, "ticket_inventory"):
            self.result()

    def test_dated_faq_and_exact_sources(self) -> None:
        for key, value in (
            ("url", "https://example.invalid"),
            ("checked_on", "1999-12-26"),
            ("increases_signed_in_codex_allowance", True),
            ("covers_api_key_codex", 0),
        ):
            packet = copy.deepcopy(self.packet)
            packet["faq"][key] = value
            with self.assertRaises(review.Invalid):
                review.review(encode(packet))
        for key, value in (
            ("body_sha256", "a" * 63),
            ("state", "passed"),
            ("url", "https://example.invalid"),
            ("updated_at", "2000-01-03T00:00:00Z"),
        ):
            packet = copy.deepcopy(self.packet)
            packet["tickets"]["runspindle-host#4"]["issue"][key] = value
            with self.assertRaises(review.Invalid):
                review.review(encode(packet))

    def test_unverified_faq_is_unknown_even_with_receipts(self) -> None:
        self.load_receipts(synthetic(1))
        self.packet["faq"]["covers_api_key_codex"] = None
        result = self.result()
        self.assertEqual(result["eligibility"], "unknown")
        for row in result["tickets"]:
            if row["ticket"] in LANES:
                self.assertEqual(row["promotional_eligibility"], "unknown")

    def test_all_limits_are_required_independent_integer_zeroes(self) -> None:
        for limit in (
            "api_usd_nanos",
            "calls",
            "retries",
            "input_tokens",
            "output_tokens",
            "seconds",
        ):
            for value in (1, True, False, 0.0, -1, "0", None):
                packet = copy.deepcopy(self.packet)
                packet["limits"][limit] = value
                with self.assertRaises(review.Invalid):
                    review.review(encode(packet))
            del packet["limits"][limit]
            with self.assertRaisesRegex(review.Invalid, "limit_fields"):
                review.review(encode(packet))

    def test_closed_profile_and_strict_json(self) -> None:
        raw = encode(self.packet)
        for token in (
            b"-0",
            b"0e10",
            b"NaN",
            b"Infinity",
            b"18446744073709551616",
            b"0," + b'"calls":0',
        ):
            with self.assertRaises(review.Invalid):
                review.review(raw.replace(b'"calls":0', b'"calls":' + token))
        for key, value in (
            ("grant", True),
            ("schema", "v2"),
            ("evidence_class", "live"),
            ("receipts", {}),
        ):
            with self.assertRaises(review.Invalid):
                review.review(encode({**self.packet, key: value}))

    def test_each_historical_evaluation_needs_a_complete_receipt(self) -> None:
        receipt = synthetic(1)
        self.load_receipts(receipt)
        for field in receipt.keys() - {"cash_charged_usd_nanos"}:
            packet = copy.deepcopy(self.packet)
            del packet["receipts"][0][field]
            with self.assertRaisesRegex(review.Invalid, "receipt_fields"):
                review.review(encode(packet))

    def test_withheld_receipt_and_estimate_are_not_measured(self) -> None:
        self.load_receipts(synthetic(1))
        self.packet["receipts"] = []
        self.packet["evaluations"][0]["receipt_sha256"] = None
        self.blocked("missing")
        self.assertEqual(self.ledger()["estimated_usd_nanos"], 99)
        self.assertEqual(self.ledger()["missing_receipts"], 1)

    def test_receipt_flags_and_numeric_aliases(self) -> None:
        for field, value in (
            ("sanitized", 1),
            ("authorized", False),
            ("test_id", ""),
            ("receipt_ref", "a/b"),
            ("timestamp", "2000-02-31T00:00:00Z"),
            ("timestamp", "2000-01-01"),
            ("timestamp", "2000-01-03T00:00:00Z"),
            ("model", "two words"),
            ("input_tokens", True),
            ("output_tokens", 1.5),
            ("cash_charged_usd_nanos", -1),
            ("metered_usd_nanos", None),
            ("cumulative_usd_nanos", "11"),
            ("raw_prompt", "forbidden"),
        ):
            with self.subTest(field=field, value=value):
                self.load_receipts({**synthetic(1), field: value})
                with self.assertRaises(review.Invalid):
                    self.result()

    def test_cumulative_exact_cost_and_cash_are_independent(self) -> None:
        first, second = synthetic(1), synthetic(2)
        first["metered_usd_nanos"] = first["cumulative_usd_nanos"] = 2**53 + 1
        second["cumulative_usd_nanos"] = 2**53 + 12
        second["cash_charged_usd_nanos"] = 3
        self.load_receipts(first, second)
        ledger = self.ledger()
        self.assertEqual(ledger["trace"], "measured")
        self.assertEqual(ledger["metered_usd_nanos"], 2**53 + 12)
        self.assertEqual(ledger["cash_charged_usd_nanos"], 3)
        self.assertEqual(ledger["estimated_usd_nanos"], 198)
        self.assertEqual((ledger["input_tokens"], ledger["output_tokens"]), (24, 10))
        second["cumulative_usd_nanos"] -= 1
        self.load_receipts(first, second)
        self.blocked("cumulative_mismatch")

    def test_missing_cash_preserves_unknown_and_real_zeroes(self) -> None:
        first, second = synthetic(1), synthetic(2)
        self.load_receipts(first)
        self.assertEqual(self.ledger()["cash_charged_usd_nanos"], 0)
        for present in (False, True):
            if present:
                second["cash_charged_usd_nanos"] = None
            else:
                del second["cash_charged_usd_nanos"]
            self.load_receipts(first, second)
            self.packet["evaluations"][1]["estimate_usd_nanos"] = None
            ledger = self.ledger()
            self.assertEqual(ledger["metered_usd_nanos"], 22)
            self.assertIsNone(ledger["cash_charged_usd_nanos"])
            self.assertIsNone(ledger["estimated_usd_nanos"])

    def test_duplicate_id_or_reference_cannot_be_counted_twice(self) -> None:
        first, second = synthetic(1), synthetic(2)
        second["receipt_ref"] = first["receipt_ref"]
        self.load_receipts(first, second)
        self.blocked("duplicate")
        self.load_receipts(first)
        self.packet["receipts"].append({**first, "receipt_ref": "another"})
        self.blocked("duplicate")
        self.load_receipts(first, first)
        with self.assertRaisesRegex(review.Invalid, "duplicate_evaluation"):
            self.result()

    def test_wrong_binding_or_unlisted_receipt_blocks_comparison(self) -> None:
        for key, value in (
            ("test_id", "other"),
            ("model", "other"),
            ("workload_sha256", "c" * 64),
            ("ticket", "runspindle#22"),
        ):
            self.load_receipts(synthetic(1))
            self.packet["receipts"][0][key] = value
            self.blocked("unmatched")
        self.packet["evaluations"] = []
        self.blocked("unmatched")
        for ticket in GATES:
            self.load_receipts({**synthetic(1), "ticket": ticket})
            with self.assertRaisesRegex(review.Invalid, "not_an_evaluation_lane"):
                self.result()

    def test_mutated_or_unpinned_receipt_and_time_reversal(self) -> None:
        self.load_receipts(synthetic(1))
        self.packet["receipts"][0]["output_tokens"] += 1
        self.blocked("unverified_receipt")
        self.packet["evaluations"][0]["receipt_sha256"] = None
        self.blocked("unverified_receipt")
        self.load_receipts(
            synthetic(1), {**synthetic(2), "timestamp": "2000-01-01T00:00:00Z"}
        )
        self.blocked("out_of_order")

    def test_repository_status_and_source_digests_cannot_be_promoted(self) -> None:
        hashes = self.result()["composition"]["sources_sha256"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, digest in hashes.items():
                self.assertEqual(
                    digest, hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                )
                (root / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            for name, key, value in (
                ("STATUS.json", "live_acceptance", "passed"),
                ("composition.lock.json", "schema_version", 2),
                ("contracts/native-turn-v1.json", "authority_default", "allow"),
                (
                    "docs/system-composition-current-evidence.json",
                    "aggregate",
                    "passed",
                ),
                (
                    "docs/system-composition-matrix-v1.json",
                    "joint_run_status",
                    "passed",
                ),
            ):
                data = json.loads((ROOT / name).read_bytes())
                (root / name).write_bytes(encode({**data, key: value}))
                with self.assertRaises(review.Invalid):
                    review.review(encode(self.packet), root)
                shutil.copyfile(ROOT / name, root / name)
            (root / "STATUS.json").unlink()
            (root / "STATUS.json").symlink_to(ROOT / "STATUS.json")
            with self.assertRaisesRegex(review.Invalid, "missing_source"):
                review.review(encode(self.packet), root)

    def test_real_cli_is_reproducible_without_network_processes_or_writes(self) -> None:
        monitor = """
import os, runpy, sys
write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
def deny(event, args):
    if event.startswith(('socket.', 'subprocess.', 'os.exec', 'os.spawn', 'os.fork', 'os.system')):
        raise RuntimeError('unexpected external operation')
    if event == 'open' and args[2] & write_flags:
        raise RuntimeError('unexpected write')
sys.addaudithook(deny)
try:
    open('write-probe', 'xb')
except RuntimeError:
    pass
else:
    raise RuntimeError('write guard failed')
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        raw = FIXTURE.read_bytes()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        for mode in ([], ["-O"]):
            proc = subprocess.run(
                [sys.executable, "-I", "-B", "-S", *mode, "-c", monitor, str(CLI)],
                input=raw,
                capture_output=True,
                timeout=10,
                env={},
                cwd=temporary.name,
            )
            self.assertFalse((Path(temporary.name) / "write-probe").exists())
            self.assertEqual(proc.stderr, b"")
            self.assertEqual(proc.returncode, 78)
            self.assertEqual(json.loads(proc.stdout), review.review(raw))
            self.assertEqual(
                json.loads(proc.stdout)["packet_sha256"],
                hashlib.sha256(raw).hexdigest(),
            )

    def test_invalid_cli_inputs_do_not_echo_private_fields(self) -> None:
        bad = {**self.packet, "private": "synthetic-secret-canary"}
        for raw in (
            b"",
            b"{",
            b"\xff",
            encode(bad),
            b"[" * 3000,
            b" " * (1024 * 1024 + 1),
        ):
            proc = subprocess.run(
                [sys.executable, "-I", "-B", "-S", str(CLI)],
                input=raw,
                capture_output=True,
                timeout=10,
                env={},
            )
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stderr, b"")
            self.assertNotIn(b"canary", proc.stdout)
            self.assertIs(json.loads(proc.stdout)["live_authorized"], False)
            self.assertEqual(
                json.loads(proc.stdout)["disposition"], "blocked_invalid_evidence"
            )


if __name__ == "__main__":
    unittest.main()
