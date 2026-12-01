import json
import unittest
from collections import Counter
from typing import Any

from tools.invoice_cpu_trial import classify_action
from tools.invoice_instruction_gate import CARDS, qualify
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
