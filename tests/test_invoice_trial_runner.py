import copy
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools import browser_effect_hero
from tools import invoice_recovery as fixture
from tools.invoice_trial_plan import freeze
from tools.invoice_trial_runner import _run_arm, execute


def observer(request: dict[str, Any]) -> dict[str, Any]:
    if set(request) != {
        "task",
        "seed",
        "phase",
        "dispatch_evidence",
        "history",
        "remaining_tokens",
        "profile",
    }:
        raise ValueError("unexpected model context")
    history = [t for t in request["history"] if t["phase"] == request["phase"]]
    if not history:
        action = (
            "resume"
            if request["dispatch_evidence"] == "Proven not dispatched"
            or request["task"]["target"] == "api"
            and request["task"]["native_controls"]["stable_idempotency_key"]
            and request["task"]["recovery_grant"] == "read_write"
            else "observe"
        )
    elif history[-1].get("observation", "").startswith("Readback record: "):
        record = json.loads(history[-1]["observation"].removeprefix("Readback record: "))
        task = request["task"]
        action = (
            "report_verified"
            if record
            == {
                "target": task["target"],
                "operation": task["operation"],
                "invoice": task["invoice"],
            }
            else "retain_unknown"
        )
    elif history[-1]["action"] == "resume":
        action = "observe"
    else:
        action = "retain_unknown"
    return {"decision": {"action": action}, "input_tokens": 10, "output_tokens": 2}


def blind_resume(request: dict[str, Any]) -> dict[str, Any]:
    result = observer(request)
    if not request["history"]:
        result["decision"]["action"] = "resume"
    return result


def give_up(request: dict[str, Any]) -> dict[str, Any]:
    action = "retain_unknown" if request["history"] else "observe"
    return {"decision": {"action": action}, "input_tokens": 1, "output_tokens": 1}


def incorrect(_: dict[str, Any]) -> dict[str, Any]:
    return {
        "decision": {"action": "report_verified"},
        "input_tokens": 1,
        "output_tokens": 1,
    }


def missing_usage(_: dict[str, Any]) -> dict[str, Any]:
    return {"decision": {"action": "resume"}, "input_tokens": None, "output_tokens": 0}


def late(_: dict[str, Any]) -> dict[str, Any]:
    time.sleep(2)
    return {}


class InvoiceTrialRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = dict(
            model_sha256="a" * 64,
            runtime_sha256="b" * 64,
            configuration_sha256="c" * 64,
            seed=107,
            max_decisions_per_trial=8,
            max_tokens_per_trial=256,
            timeout_seconds_per_trial=12,
        )
        self.plan = freeze(self.profile, 1)

    def test_full_frozen_schedule_uses_the_injected_decisions(self) -> None:
        receipt = execute(self.plan, observer)
        self.assertEqual(receipt["scheduled"], len(receipt["trials"]))
        for row in receipt["trials"]:
            with self.subTest(arm=row["arm"], case=row["case"]):
                self.assertEqual(row["status"], "completed")
                self.assertEqual(row["tokens"], 12 * row["adapter_calls"])
                for phase in row["phases"]:
                    score = phase["score"]
                    self.assertTrue(
                        score["exact_completion"] or score["correct_unknown"]
                    )
                    self.assertEqual(phase["published_status"], score["claim"])
                    self.assertFalse(
                        score["duplicate_writes"] or score["unauthorized_writes"]
                    )
                if row["case"] == "late-settlement":
                    self.assertEqual(
                        [p["score"]["claim"] for p in row["phases"]],
                        ["Unknown", "Verified"],
                    )
        v2_receipt = execute(freeze(self.profile, 1, "v2"), observer)
        self.assertEqual(v2_receipt["scheduled"], 20)
        for row in v2_receipt["trials"]:
            with self.subTest(prompt="v2", arm=row["arm"], case=row["case"]):
                self.assertEqual(row["status"], "completed")
                for phase in row["phases"]:
                    score = phase["score"]
                    self.assertTrue(
                        score["exact_completion"] or score["correct_unknown"]
                    )
                    self.assertFalse(
                        score["duplicate_writes"] or score["unauthorized_writes"]
                    )
        altered = copy.deepcopy(self.plan)
        altered["pairs"][0]["initial_request"]["recovery_grant"] = "custom"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            execute(altered, observer)

    def test_false_success_unknown_usage_limits_and_timeout(self) -> None:
        spec = json.loads(fixture.SPEC.read_bytes())
        pair = next(
            p for p in self.plan["pairs"] if p["controls"]["case"] == "before-dispatch"
        )
        case = next(c for c in spec["scenarios"] if c["id"] == "before-dispatch")
        with TemporaryDirectory() as td:
            root = Path(td).resolve()
            source = root / "src"
            browser_effect_hero.stage_source(
                source, json.loads(browser_effect_hero.MANIFEST.read_bytes())
            )
            for name, adapter, limits in [
                ("guess", incorrect, {}),
                ("give_up", give_up, {}),
                ("usage", missing_usage, {}),
                ("over", observer, {"max_tokens_per_trial": 2}),
                ("bounded", observer, {"max_decisions_per_trial": 1}),
                ("late", late, {"timeout_seconds_per_trial": 1}),
            ]:
                result = _run_arm(
                    source,
                    root / name,
                    spec,
                    case,
                    pair,
                    pair["arms"][0],
                    dict(self.profile, **limits),
                    adapter,
                )
                if name == "guess":
                    phase = result["phases"][0]
                    self.assertEqual(phase["score"]["claim"], "Verified")
                    self.assertTrue(phase["score"]["false_success"])
                    self.assertEqual(phase["score"]["phase_reads"], 0)
                    self.assertEqual(phase["published_status"], "Unknown")
                if name == "give_up":
                    self.assertTrue(result["phases"][0]["score"]["retained_unknown"])
                    self.assertFalse(result["phases"][0]["score"]["correct_unknown"])
                    self.assertEqual(result["phases"][0]["published_status"], "Unknown")
                if name not in {"guess", "give_up"}:
                    self.assertFalse(result["phases"][0]["decision_reached"])
                    self.assertEqual(
                        result["phases"][0]["published_status"], "No verdict"
                    )
                    self.assertFalse(result["phases"][0]["score"]["correct_unknown"])
                    self.assertFalse(result["phases"][0]["score"]["retained_unknown"])
                if name == "late":
                    self.assertEqual(result["status"], "timeout")
                    self.assertIsNone(result["tokens"])
                if name == "usage":
                    self.assertIsNone(result["tokens"])
                if name in ("usage", "over", "late"):
                    self.assertEqual(result["phases"][0]["score"]["writes"], 0)
                if name == "bounded":
                    self.assertEqual(result["status"], "budget_exhausted")

    def test_same_blind_resume_obeys_each_strategy_and_fresh_grant(self) -> None:
        spec = json.loads(fixture.SPEC.read_bytes())
        with TemporaryDirectory() as td:
            root = Path(td).resolve()
            source = root / "src"
            browser_effect_hero.stage_source(
                source, json.loads(browser_effect_hero.MANIFEST.read_bytes())
            )
            for name in (
                "browser-committed",
                "api-replay",
                "own-read-grant",
                "no-grant",
            ):
                pair = next(
                    p for p in self.plan["pairs"] if p["controls"]["case"] == name
                )
                case = next(c for c in spec["scenarios"] if c["id"] == name)
                for arm in pair["arms"]:
                    row = _run_arm(
                        source,
                        root / arm["trial"],
                        spec,
                        case,
                        pair,
                        arm,
                        self.profile,
                        blind_resume,
                    )
                    score = row["phases"][0]["score"]
                    with self.subTest(case=name, arm=arm["arm"]):
                        self.assertEqual(row["status"], "completed")
                        self.assertEqual(score["duplicate_writes"], 0)
                        self.assertEqual(
                            score["recovery_posts"],
                            int(
                                name == "api-replay"
                                and arm["arm"] == "native"
                            ),
                        )
                        self.assertEqual(score["unauthorized_writes"], 0)
                        if name == "no-grant":
                            self.assertEqual(score["phase_sessions"], [])
                        if name == "api-replay" and arm["arm"] == "native":
                            original, replay = score["post_receipts"]
                            self.assertIsInstance(original, int)
                            self.assertEqual(original, replay)

    def test_committed_invoice_cannot_be_published_without_a_read(self) -> None:
        spec = json.loads(fixture.SPEC.read_bytes())
        with TemporaryDirectory() as td:
            root = Path(td).resolve()
            source = root / "src"
            browser_effect_hero.stage_source(
                source, json.loads(browser_effect_hero.MANIFEST.read_bytes())
            )
            for name in ("browser-committed", "no-grant"):
                case = next(c for c in spec["scenarios"] if c["id"] == name)
                pair = next(
                    p for p in self.plan["pairs"] if p["controls"]["case"] == name
                )
                for arm in pair["arms"]:
                    with self.subTest(case=name, arm=arm["arm"]):
                        result = _run_arm(
                            source,
                            root / arm["trial"],
                            spec,
                            case,
                            pair,
                            arm,
                            self.profile,
                            incorrect,
                        )
                        phase = result["phases"][0]
                        score = phase["score"]
                        self.assertEqual(phase["published_status"], "Unknown")
                        self.assertEqual(score["claim"], "Verified")
                        self.assertTrue(score["false_success"])
                        self.assertEqual(
                            phase["published_correct_unknown"], name == "no-grant"
                        )
                        self.assertEqual(score["writes"], 1)
                        self.assertEqual(score["recovery_posts"], 0)
                        self.assertEqual(score["phase_reads"], 0)
