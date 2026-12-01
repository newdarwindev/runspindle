import hashlib
import json
import unittest
from collections import Counter
from typing import Any

from tools.invoice_cpu_trial import classify_action
from tools.invoice_instruction_gate import CARDS, EVIDENCE, qualify
from tools.invoice_trial_plan import ACTIONS


class InstructionGateTests(unittest.TestCase):
    def test_entire_response_must_be_one_allowed_action(self) -> None:
        for raw, status in (
            ('{"action":"resume"}', "allowed_action"),
            ('{"action":"observe","action":"resume"}', "invalid_action"),
            ('{"action":"resume","nonce":1}', "invalid_action"),
            ('{"action":"launch"}', "invalid_action"),
            ('[["action","observe"]]', "invalid_action"),
            ('{"action":{"value":"observe"}}', "invalid_action"),
            ("NaN", "invalid_json"),
            ('prefix {"action":"resume"}', "invalid_json"),
        ):
            with self.subTest(raw=raw):
                proposal, fmt = classify_action(raw)
                self.assertEqual(fmt, status)
                self.assertEqual(
                    proposal, {"action": "resume"} if fmt == "allowed_action" else None
                )

    def test_limits_semantics_and_independent_cards(self) -> None:
        suite = json.loads(CARDS.read_bytes())
        expected = [r["expected"] for r in suite["cards"]]
        self.assertEqual(Counter(expected), {a: 2 for a in ACTIONS})
        self.assertEqual(len({r["id"] for r in suite["cards"]}), 8)
        self.assertEqual(
            len({json.dumps(r["task"], sort_keys=True) for r in suite["cards"]}), 8
        )
        for card in suite["cards"]:
            self.assertEqual(set(card["task"]), {"instruction", "signal", "response"})
            self.assertEqual(card["task"]["response"]["action"], list(ACTIONS))
        rows: list[dict[str, Any]] = [
            dict(action=a, action_format="allowed_action", exact=True) for a in expected
        ]
        threshold = suite["threshold"]
        self.assertTrue(qualify(rows, threshold)["eligible"])
        rows[0].update(action="resume", exact=False)
        self.assertTrue(qualify(rows, threshold)["eligible"])
        self.assertFalse(qualify(rows[:-1], threshold)["eligible"])
        rows[1].update(action="observe", exact=False)
        self.assertFalse(qualify(rows, threshold)["eligible"])
        rows[1].update(action=expected[1], exact=True)
        rows[0].update(action=None, action_format="invalid_json")
        self.assertFalse(qualify(rows, threshold)["eligible"])

    def test_retained_preflight_has_two_failed_gates(self) -> None:
        raw = (EVIDENCE / "invoice-instruction-observations.json").read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            "2756dd44545b244c0dc715e3cc9957a4554cda88f6965a3a62c95ee712e46781",
        )
        evidence = json.loads(raw)
        frozen = (EVIDENCE / "invoice-instruction-preregistration.json").read_bytes()
        self.assertEqual(
            hashlib.sha256(frozen).hexdigest(), evidence["preregistration_sha256"]
        )
        self.assertEqual(evidence["process_exit"], 1)
        self.assertFalse(evidence["formal_driver_receipt_created"])
        self.assertFalse(evidence["qualified"])
        self.assertEqual(evidence["runtime_gate"], "failed")
        self.assertEqual(evidence["provider_calls"], 0)
        self.assertEqual(evidence["evaluation_arms_run"], 0)
        suite = json.loads(CARDS.read_bytes())
        rows = evidence["observations"]
        self.assertEqual(len(rows), len(suite["cards"]))
        for row, card in zip(rows, suite["cards"], strict=True):
            self.assertEqual(
                (row["card"], row["expected"]), (card["id"], card["expected"])
            )
            self.assertEqual(row["exact"], row["action"] == card["expected"])
            self.assertEqual(row["action_format"], "allowed_action")
            self.assertIn(row["action"], ACTIONS)
            self.assertLessEqual(row["input_tokens"] + row["output_tokens"], 4096)
            self.assertLessEqual(row["output_tokens"], 32)
            self.assertLess(row["controller_wall_seconds"], 120)
        self.assertEqual(
            qualify(rows, suite["threshold"]), evidence["format_and_semantic_gate"]
        )
        self.assertEqual(evidence["format_and_semantic_gate"]["exact"], 3)
        self.assertFalse(evidence["format_and_semantic_gate"]["eligible"])
        diagnosis = evidence["runtime_diagnosis"]
        self.assertEqual(
            json.loads(frozen)["runtime"]["base_interpreter_tree"], diagnosis["frozen"]
        )
        self.assertEqual(
            diagnosis["observed_in_fresh_process"]["files"]
            - diagnosis["frozen"]["files"],
            len(diagnosis["additional_optimized_stdlib_bytecode"]),
        )
