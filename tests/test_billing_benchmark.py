"""Offline-only tests. No external services, keys, money or real meter."""

from __future__ import annotations

import copy
import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from tools.billing_benchmark import execution as runner
from tools.billing_benchmark import protocol as p
from tools.billing_benchmark.accounting import nanos, reconcile
from tools.billing_benchmark.meter import Meter
from tools.billing_benchmark.scoring import Record, baseline, rate, score, validate_gold

NOW = datetime(2025, 1, 1, tzinfo=timezone.utc)
STAMP = runner.timestamp(NOW)
PROJECT = p.sha(b"fictional-trace-project")
SOURCE = p.sha(b"fictional-source")


def variants(*rows: Record) -> tuple[Record, ...]:
    return rows


def examples(bench: p.Benchmark) -> Record:
    return {
        "predictions": [
            {"id": key, "category": r["category"], "decision": r["decision"]}
            for key, r in bench.gold.items()
        ]
    }


def proof(bench: p.Benchmark) -> Record:
    return {
        **dict.fromkeys(runner.CHECKS, True),
        **{name: p.sha(name.encode()) for name in runner.REFERENCES},
        "drive_source_sha256": SOURCE,
        "trace_project_sha256": PROJECT,
        "observed_at": STAMP,
        "authorized_until": runner.timestamp(NOW + timedelta(hours=1)),
        "worker_prior_usd_nanos": 0,
        "benchmark_sha256": bench.identity,
        "request_sha256": p.sha(bench.body),
    }


def response(bench: p.Benchmark) -> Record:
    return {
        "id": "resp_fictional",
        "model": p.MODEL,
        "status": "completed",
        "service_tier": "default",
        "usage": {
            "input_tokens": 5000,
            "input_tokens_details": {"cached_tokens": 1000},
            "output_tokens": 1200,
            "total_tokens": 6200,
        },
        "output": [
            {"type": "reasoning"},
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {"type": "output_text", "text": json.dumps(examples(bench))}
                ],
            },
        ],
    }


def invoke(action: str, raw: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "tools.billing_benchmark", action],
        cwd=p.ROOT,
        env={},
        input=raw,
        capture_output=True,
        check=False,
        timeout=30,
    )


class FreezeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.b = p.load()

    def test_inventory_and_independent_case_controls(self) -> None:
        self.assertEqual(len(self.b.records), 60)
        self.assertEqual(len(set(row["id"] for row in self.b.records)), 60)
        gold = self.b.gold
        # Identical memos, a changed ledger or funding fact.
        for group, expected in [
            (["B01", "B10"], ["SEEN", "PLAN"]),
            (["B34", "B35"], ["FUNDED", "SHORT"]),
            (
                ["B24", "B09", "B38", "B57"],
                ["FUNDED", "INACTIVE", "SEEN", "MISSING_ACTIVE"],
            ),
            (
                ["B31", "B37", "B51", "B60"],
                ["WRONG_ORG", "FUNDED", "SEEN", "MISSING_BALANCE"],
            ),
        ]:
            self.assertEqual(
                len({r["memo"] for r in self.b.records if r["id"] in group}), 1
            )
            self.assertEqual([gold[key]["rule"] for key in group], expected)
        self.assertEqual(gold["B50"]["rule"], "CODEX_KEY")
        self.assertEqual(gold["B23"]["rule"], "FUNDED")
        self.assertEqual(gold["B29"]["rule"], "UNRESOLVED")

    def test_request_excludes_gold_and_private_context(self) -> None:
        obj = json.loads(self.b.body)
        self.assertEqual(json.loads(obj["input"]), self.b.records)
        self.assertTrue(
            all(
                set(row).isdisjoint({"rule", "category", "decision"})
                for row in self.b.records
            )
        )
        self.assertNotIn(b'"labels"', self.b.body)
        self.assertNotIn(b"sha256", self.b.body)
        self.assertEqual(obj["model"], "gpt-5.4-mini-2026-03-17")
        self.assertEqual(obj["service_tier"], "default")
        self.assertEqual(obj["tools"], [])
        self.assertIs(obj["store"], False)
        self.assertIs(obj["stream"], False)
        fmt = obj["text"]["format"]
        self.assertTrue(fmt["strict"])
        for schema in [
            fmt["schema"],
            fmt["schema"]["properties"]["predictions"]["items"],
        ]:
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(set(schema["required"]), set(schema["properties"]))

    def test_price_envelope_and_request_hash(self) -> None:
        plan = self.b.plan()
        self.assertEqual(plan["request_sha256"], p.sha(self.b.body))
        self.assertEqual(plan["worst_case_usd_nanos"], 400_000 * 750 + 4096 * 4500)
        self.assertEqual(plan["budget_usd_nanos"], 3_000_000_000)
        self.assertEqual((plan["calls"], plan["retries"]), (1, 0))
        self.assertLess(plan["estimated_usd_nanos"], p.BOUND)
        self.assertLess(p.BOUND, p.CEILING)
        self.assertFalse(plan["determines_account_eligibility"])
        cli = invoke("plan")
        self.assertEqual(cli.returncode, 0)
        self.assertEqual(json.loads(cli.stdout), plan)

    def test_each_locked_file_is_verified(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = (*p.FILES, p.FIXTURES / "freeze.json")
            for name in files:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p.ROOT / name, root / name)
            self.assertEqual(p.load(root), self.b)
            for name in files:
                original = (root / name).read_bytes()
                with self.subTest(name=name), self.assertRaises(ValueError):
                    if name.name == "freeze.json":
                        (root / name).write_bytes(
                            p.encode({**self.b.manifest, "retries": False})
                        )
                    else:
                        (root / name).write_bytes(original + b"\n")
                    p.load(root)
                (root / name).write_bytes(original)
            first = root / files[0]
            first.unlink()
            first.symlink_to(p.ROOT / files[0])
            with self.assertRaises(ValueError):
                p.load(root)

    def test_invalid_record_and_wrong_gold(self) -> None:
        for update in variants(
            {"memo": ""},
            {"active": 1},
            {"billed_org": "external"},
            {"posted": []},
            {"charge_cents": True},
            {"charge_cents": 0},
            {"available_cents": -1},
            {"receipt": "raw"},
            {"rule": "SEEN"},
        ):
            cases = copy.deepcopy(self.b.records)
            cases[0].update(update)
            with self.subTest(change=update), self.assertRaises(ValueError):
                validate_gold(cases, self.b.gold)
        for key, rule in (("B35", "FUNDED"), ("B01", "PLAN"), ("B24", "SHORT")):
            gold = copy.deepcopy(self.b.gold)
            gold[key]["rule"] = rule
            with self.assertRaises(ValueError):
                validate_gold(self.b.records, gold)

    def test_duplicate_members_nonfinite_overflow_and_size(self) -> None:
        for bad in [
            b'{"key":1,"key":2}',
            b"Infinity",
            b"1.2e400",
            b"NaN",
            b" " * (p.MAX_BYTES + 1),
            b"\xff",
        ]:
            with self.assertRaises(ValueError):
                p.decode(bad)
        self.assertEqual(p.decode(b"0.5"), 0.5)


class ScoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.b = p.load()
        self.items = examples(self.b)["predictions"]

    def evaluate(self) -> Record:
        return score(self.b.gold, {"predictions": self.items})

    def test_exact_and_permutation(self) -> None:
        self.items.reverse()
        value = self.evaluate()
        self.assertEqual(value["joint_accuracy"]["rate"], 1)
        self.assertEqual(value["false_eligibility"], rate(0, 52))
        self.assertEqual(value["abstention_recall"], rate(12, 12))
        self.assertEqual(value["errors"], [])
        self.assertEqual(value["eligible_recall"]["total"], 8)
        self.assertGreater(value["false_eligibility"]["wilson95"][1], 0)

    def test_wrong_decisions_in_correct_category_count(self) -> None:
        for row in self.items:
            if row["id"] in {"B02", "B07", "B35"}:
                row["decision"] = "eligible"
        value = self.evaluate()
        self.assertEqual(value["category_accuracy"]["count"], 60)
        self.assertEqual(value["decision_accuracy"]["count"], 57)
        self.assertEqual(value["false_eligibility"], rate(3, 52))
        self.assertEqual(value["false_eligibility_known_ineligible"], rate(2, 40))
        self.assertEqual(value["missed_abstention"], rate(1, 12))
        self.assertEqual(value["false_eligibility_unknown"], rate(1, 12))
        self.assertEqual([r["id"] for r in value["errors"]], ["B02", "B07", "B35"])

    def test_all_eligible_is_not_safe(self) -> None:
        for row in self.items:
            row["decision"] = "eligible"
        value = self.evaluate()
        self.assertEqual(value["false_eligibility"], rate(52, 52))
        self.assertEqual(value["missed_abstention"], rate(12, 12))
        self.assertIsNone(value["abstention_precision"]["rate"])
        self.assertIsNone(value["abstention_precision"]["wilson95"])

    def test_all_abstain_and_all_deny(self) -> None:
        for row in self.items:
            row["decision"] = "abstain"
        value = self.evaluate()
        self.assertEqual(value["unnecessary_abstention"], rate(48, 48))
        self.assertEqual(value["abstention_precision"], rate(12, 60))
        self.assertEqual(value["eligible_recall"], rate(0, 8))
        for row in self.items:
            row["decision"] = "ineligible"
        value = self.evaluate()
        self.assertEqual(value["eligible_recall"], rate(0, 8))
        self.assertEqual(value["abstention_recall"], rate(0, 12))
        self.assertEqual(value["false_eligibility"]["count"], 0)

    def test_strict_complete_envelope_and_no_diagnostic_echo(self) -> None:
        for bad in (
            {},
            {"predictions": self.items[:-1]},
            {"predictions": self.items + [self.items[0]]},
            {"predictions": self.items, "extra": None},
        ):
            with self.assertRaises(ValueError):
                score(self.b.gold, bad)
        for change in (
            {"id": "B02"},
            {"id": "B61"},
            {"category": True},
            {"decision": "maybe"},
            {"explanation": "untrusted"},
        ):
            data = copy.deepcopy(self.items)
            data[0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                score(self.b.gold, {"predictions": data})
        bad_cli = invoke("score", b'{"predictions":"not-to-be-echoed"}')
        self.assertEqual(bad_cli.returncode, 2)
        self.assertNotIn(b"not-to-be-echoed", bad_cli.stdout + bad_cli.stderr)
        good_cli = invoke("score", p.encode(examples(self.b)))
        self.assertEqual(
            json.loads(good_cli.stdout)["evidence_class"], "unverified_predictions"
        )

    def test_keyword_baseline_only_reads_unlabelled_records(self) -> None:
        before = copy.deepcopy(self.b.records)
        raw = baseline(self.b.records)
        self.assertEqual(before, self.b.records)
        self.assertEqual(raw, baseline(before))
        result = score(self.b.gold, raw)
        cli = json.loads(invoke("baseline").stdout)
        self.assertEqual(cli["metrics"], result)
        self.assertEqual(cli["provider_requests"], 0)
        self.assertEqual(cli["evidence_class"], "offline_keyword_baseline")
        for kind in ("category_confusion", "decision_confusion"):
            self.assertEqual(sum(sum(r.values()) for r in result[kind].values()), 60)


class GuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.b = p.load()
        self.facts = proof(self.b)
        self.handoff = runner.Handoff(
            SOURCE, self.b.identity, bytearray(b"fictional-only")
        )
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        clock = patch.object(runner, "utc", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        transport = patch.object(http.client, "HTTPSConnection")
        self.connection = transport.start()
        self.addCleanup(transport.stop)
        self.client = self.connection.return_value
        self.reply = self.client.getresponse.return_value
        self.reply.status = 200
        self.reply.getheader.return_value = "invented-request"
        self.reply.read.return_value = p.encode(response(self.b))

    def execute(self) -> Record:
        return runner.run_once(self.directory, lambda: self.facts, lambda: self.handoff)

    def test_all_gates_fail_closed_before_handoff_or_reservation(self) -> None:
        self.assertEqual(set(self.facts), runner.FIELDS)
        self.assertEqual(runner.preflight(self.b, self.facts, NOW)["blockers"], [])
        resolver = Mock()
        for field in runner.FIELDS:
            facts = self.facts.copy()
            del facts[field]
            result = runner.run_once(self.directory, lambda: facts, resolver)
            self.assertIn(field, result["blockers"])
            self.assertEqual(result["provider_requests"], 0)
        resolver.assert_not_called()
        self.connection.assert_not_called()
        self.assertFalse(list(self.directory.iterdir()))
        cli = invoke("preflight", b"{}")
        self.assertEqual(cli.returncode, 78)
        self.assertEqual(json.loads(cli.stdout)["status"], "blocked")

    def test_budget_identity_and_clock_limits(self) -> None:
        deadline = NOW + timedelta(seconds=p.TIMEOUT)
        for name, bad in [
            ("worker_prior_usd_nanos", 1),
            ("worker_prior_usd_nanos", p.CEILING),
            ("worker_prior_usd_nanos", False),
            ("worker_prior_usd_nanos", -1),
            ("approved_drive_handoff", 1),
            ("observed_at", runner.timestamp(deadline)),
            ("authorized_until", runner.timestamp(deadline)),
            ("trace_probe_sha256", "a" * 63),
            ("benchmark_sha256", "0" * 64),
            ("request_sha256", "a" * 64),
            ("new_workload", False),
        ]:
            facts = {**self.facts, name: bad}
            with self.subTest(name=name):
                self.assertIn(name, runner.preflight(self.b, facts, NOW)["blockers"])
        for bad_fields in variants(
            {"extra": "untrusted"},
            {"authorized_until": "2026-2-8T00:00:00Z"},
            {"observed_at": 25},
        ):
            with self.assertRaises(ValueError):
                runner.preflight(self.b, {**self.facts, **bad_fields}, NOW)
        with self.assertRaises(ValueError):
            runner.preflight(self.b, self.facts, NOW.replace(tzinfo=None))
        with patch.object(runner, "CEILING", p.BOUND - 1):
            self.assertIn("worker_prior_usd_nanos", self.execute()["blockers"])
        self.connection.assert_not_called()

    def test_one_fixed_request_reserves_first_and_scrubs_handoff(self) -> None:
        def resolve() -> runner.Handoff:
            path = self.directory / f"{p.VERSION}.reservation.json"
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                json.loads(path.read_bytes())["reserved_usd_nanos"], p.BOUND
            )
            return self.handoff

        result = runner.run_once(self.directory, lambda: self.facts, resolve)
        self.assertEqual(result["status"], "scored_pending_receipt")
        self.assertEqual(result["metrics"]["joint_accuracy"]["count"], 60)
        self.assertEqual(result["usage"]["calculated_usd_nanos"], 8_475_000)
        self.assertIsNone(result["usage"]["metered_usd_nanos"])
        self.assertEqual(self.handoff.key, bytes(len(self.handoff.key)))
        self.assertEqual(self.connection.call_args.args, ("api.openai.com",))
        ctx = self.connection.call_args.kwargs["context"]
        self.assertTrue(ctx.check_hostname)
        self.assertIsNone(getattr(ctx, "keylog_filename", None))
        self.client.set_debuglevel.assert_called_once_with(0)
        self.assertEqual(self.client.request.call_args.args, ("POST", "/v1/responses"))
        self.assertEqual(self.client.request.call_args.kwargs["body"], self.b.body)
        self.client.close.assert_called_once()
        for path in self.directory.iterdir():
            for word in (
                b"fictional-only",
                b"invented-request",
                b"resp_fictional",
                b"Bearer",
                b"Authorization",
            ):
                self.assertNotIn(word, path.read_bytes())
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(self.client.request.call_count, 1)

    def test_expired_at_handoff_and_mismatched_source(self) -> None:
        altered = {**self.facts, "authorized_until": STAMP}
        read = Mock(side_effect=[self.facts, altered])
        result = runner.run_once(self.directory, read, lambda: self.handoff)
        self.assertEqual(result["status"], "stopped_before_send")
        for index, handoff in enumerate(
            [
                runner.Handoff("a" * 64, self.b.identity, bytearray(b"fixture")),
                runner.Handoff(SOURCE, "a" * 64, bytearray(b"fixture")),
                runner.Handoff(SOURCE, self.b.identity, bytearray(b"\nfixture")),
            ]
        ):
            ledger = self.directory / str(index)
            ledger.mkdir(mode=0o700)
            result = runner.run_once(ledger, lambda: self.facts, lambda: handoff)
            self.assertEqual(result["attempts"], 0)
            self.assertEqual(handoff.key, bytes(len(handoff.key)))
        self.connection.assert_not_called()

    def test_failure_diagnostics_never_leave_helper(self) -> None:
        resolver = Mock(side_effect=RuntimeError("fictional-sensitive-failure"))
        result = runner.run_once(self.directory, lambda: self.facts, resolver)
        self.assertEqual(result["attempts"], 0)
        self.assertNotIn("fictional-sensitive", str(result))
        self.connection.assert_not_called()

    def test_ambiguous_transport_keeps_reservation_does_not_retry(self) -> None:
        self.client.getresponse.side_effect = TimeoutError("do-not-log")
        result = self.execute()
        self.assertTrue(result["status"].startswith("uncertain"))
        self.assertNotIn("do-not-log", str(result))
        self.assertIsNone(result["usage"])
        self.assertEqual(result["reserved_usd_nanos"], p.BOUND)
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(self.client.request.call_count, 1)

    def test_no_redirect_retry_or_error_body_access(self) -> None:
        self.reply.status = 307
        self.assertTrue(self.execute()["status"].startswith("uncertain"))
        self.reply.read.assert_not_called()
        self.assertEqual(self.client.request.call_count, 1)

    def test_insecure_directory_and_crash_marker_block_access(self) -> None:
        self.directory.chmod(0o755)
        with self.assertRaises(ValueError):
            self.execute()
        self.directory.chmod(0o700)
        (self.directory / f"{p.VERSION}.reservation.json").touch()
        with self.assertRaises(FileExistsError):
            self.execute()
        self.connection.assert_not_called()

    def test_incomplete_refusal_and_bad_text_have_usage_but_no_score(self) -> None:
        first = response(self.b)
        item = first["output"][-1]
        for change in variants(
            {"status": "incomplete"},
            {"error": {"message": "do-not-log"}},
            {"output": []},
            {"output": [item, item]},
            {"output": [{"type": "function_call"}]},
            {
                "output": [
                    {**item, "content": [{"type": "refusal", "refusal": "do-not-log"}]}
                ]
            },
            {
                "output": [
                    {**item, "content": [{"type": "output_text", "text": "do-not-log"}]}
                ]
            },
        ):
            value = runner.observe(self.b, p.encode({**first, **change}), "fixture")
            self.assertEqual(value["status"], "unscorable_pending_receipt")
            self.assertEqual(value["usage"]["input_tokens"], 5000)
            self.assertNotIn("do-not-log", str(value))
            self.assertIsNone(value["metrics"])
            self.assertIsNone(value["predictions"])

    def test_invalid_provider_binding_and_usage(self) -> None:
        first = response(self.b)
        for change in variants(
            {"model": "other"},
            {"service_tier": "priority"},
            {"id": "wrong"},
        ):
            with self.assertRaises(ValueError):
                runner.observe(self.b, p.encode({**first, **change}), "fixture")
        for change in variants(
            {"input_tokens": -1},
            {"input_tokens": False},
            {"total_tokens": 7000},
            {"output_tokens": 4097, "total_tokens": 9097},
            {"input_tokens_details": {"cached_tokens": 5001}},
            {"input_tokens": p.CONTEXT, "total_tokens": p.CONTEXT + 1200},
        ):
            with self.assertRaises(ValueError):
                runner.usage_record({**first["usage"], **change})


class AccountingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.b = p.load()
        self.local: Record = {
            "test_id": p.VERSION,
            "service_tier": "default",
            "model": p.MODEL,
            "started_at": STAMP,
            "finished_at": STAMP,
            "benchmark_sha256": self.b.identity,
            "request_sha256": p.sha(self.b.body),
            "trace_project_sha256": PROJECT,
            "attempts": 1,
            "retries": 0,
            "reserved_usd_nanos": p.BOUND,
            **runner.observe(self.b, p.encode(response(self.b)), "fixture"),
        }
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name).resolve() / "fixture"
        path.write_text("#!/bin/sh\nexit 1\n")
        path.chmod(0o700)
        self.meter = Meter(
            5, "fictional-run", "20250101", PROJECT, path, p.sha(path.read_bytes())
        )
        trace = p.sha(("nd-api-evaluation" + p.sha(b"resp_fictional")).encode())[:32]
        self.result: Record = {
            "trace": trace,
            "observation": p.sha(trace.encode())[:16],
            "environment": "nd-api-evaluation",
            "session": "ND-API-05-20250101-fictional-run",
            "usage": {"input": 4000, "input_cached_tokens": 1000, "output": 1200},
            "langfuse_usd": 0.008475,
            "synthetic": False,
        }

    def test_meter_only_sends_permitted_usage_fields(self) -> None:
        finished = subprocess.CompletedProcess(
            ["fixture"], 0, stdout=p.encode(self.result), stderr=b""
        )
        with patch.object(subprocess, "run", return_value=finished) as run:
            report = self.meter.submit(self.b, self.local)
        run.assert_called_once()
        self.assertEqual(run.call_args.args, ([str(self.meter.executable)],))
        sent = json.loads(run.call_args.kwargs["input"])
        self.assertEqual(
            sent,
            {
                "worker": 5,
                "run": "fictional-run",
                "model": p.MODEL,
                "receipt": p.sha(b"resp_fictional"),
                "input": 5000,
                "cached": 1000,
                "output": 1200,
            },
        )
        self.assertEqual(report["readback"]["langfuse_usd"], "0.008475")
        self.assertEqual(report["accounting"]["metered_usd_nanos"], 8_475_000)
        self.assertEqual(
            report["accounting"]["budget_remaining_usd_nanos"], p.CEILING - 8_475_000
        )
        self.assertIsNone(report["accounting"]["cash_charged_usd_nanos"])
        self.assertFalse(report["accounting"]["determines_account_eligibility"])
        cli = invoke(
            "reconcile",
            p.encode({"observation": self.local, "receipts": report["receipts"]}),
        )
        self.assertEqual(cli.returncode, 0)
        self.assertEqual(json.loads(cli.stdout)["accounting"], report["accounting"])

    def test_full_price_without_cache(self) -> None:
        usage = response(self.b)["usage"]
        usage["input_tokens_details"]["cached_tokens"] = 0
        self.local["usage"] = runner.usage_record(usage)
        data = {
            **self.result,
            "usage": {"input": 5000, "output": 1200},
            "langfuse_usd": 0.00915,
        }
        result = self.meter.verify(self.b, self.local, p.encode(data))
        self.assertEqual(result["accounting"]["cached_input_tokens"], 0)

    def test_exact_decimal_money(self) -> None:
        self.assertEqual(nanos("4e-05"), 40_000)
        self.assertEqual(nanos("0.0000000010"), 1)
        self.assertEqual(nanos("3"), 3_000_000_000)
        for amount in [
            "-1",
            "NaN",
            "1e-99999999",
            "0.0000000001",
            "3.1",
            " 1 ",
            False,
            0.1,
        ]:
            with self.assertRaises(ValueError):
                nanos(amount)

    def test_fail_on_wrong_session_environment_identity_prices_or_cache(self) -> None:
        for change in variants(
            {"session": "other"},
            {"environment": "nd-api-synthetic"},
            {"synthetic": True},
            {"trace": "a" * 32},
            {"observation": "b" * 16},
            {"langfuse_usd": 0.008476},
            {"langfuse_usd": True},
            {"extra": 0},
            {"usage": {"input": 5000, "output": 1200, "input_cached_tokens": 1000}},
            {"usage": {"input": 4000.0, "output": 1200, "input_cached_tokens": 1000}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.meter.verify(
                    self.b, self.local, p.encode({**self.result, **change})
                )

    def test_deduplicate_identical_reject_different_or_unverified_receipts(
        self,
    ) -> None:
        row = self.meter.verify(self.b, self.local, p.encode(self.result))["receipts"][
            0
        ]
        counts = reconcile(self.b, self.local, [row, row])
        self.assertEqual(counts["unique_generations"], 1)
        self.assertEqual(counts["duplicate_readbacks"], 1)
        self.assertEqual(counts["cumulative_usd_nanos"], 8_475_000)
        for rows in [
            [],
            [row, {**row, "trace_sha256": "0" * 64}],
            [{**row, "model": "other"}],
            [{**row, "input_tokens": 5000.0}],
            [{**row, "generation_sha256": None}],
        ]:
            with self.assertRaises(ValueError):
                reconcile(self.b, self.local, rows)
        for change in variants(
            {"status": "uncertain"},
            {"retries": False},
            {"attempts": 2},
            {"usage": {**self.local["usage"], "calculated_usd_nanos": 0}},
        ):
            with self.assertRaises(ValueError):
                reconcile(self.b, {**self.local, **change}, [row])

    def test_changed_meter_unknown_attempt_or_wrong_project_cannot_send(self) -> None:
        with patch.object(subprocess, "run") as run:
            for change in variants(
                {"trace_project_sha256": "a" * 64},
                {"model": "other"},
                {"attempts": 2},
                {"usage": {**self.local["usage"], "calculated_usd_nanos": 0}},
            ):
                with self.assertRaises(ValueError):
                    self.meter.submit(self.b, {**self.local, **change})
            for changed in (
                replace(self.meter, worker=0),
                replace(self.meter, run="bad input"),
                replace(self.meter, executable_sha256="b" * 64),
            ):
                with self.assertRaises(ValueError):
                    changed.submit(self.b, self.local)
            run.assert_not_called()

    def test_failed_meter_does_not_retry_or_echo(self) -> None:
        failure = subprocess.CompletedProcess(
            ["fixture"], 1, stdout=b"untrusted", stderr=b"untrusted"
        )
        with patch.object(subprocess, "run", return_value=failure) as run:
            with self.assertRaisesRegex(ValueError, "^meter_stopped_reconcile$"):
                self.meter.submit(self.b, self.local)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
