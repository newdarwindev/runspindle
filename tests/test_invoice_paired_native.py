import json
import time
import unittest
from pathlib import Path
from typing import Any

from tools import invoice_paired_native as paired
from tools import invoice_trial_plan as planner
from tools import invoice_trial_runner as runner


class PairedNativeTests(unittest.TestCase):
    def test_paired_reference_rejects_malformed_message_envelopes(self) -> None:
        renderer = paired.NativeTurns.__new__(paired.NativeTurns)
        system = {"role": "system", "content": "s"}
        user = {"role": "user", "content": "u"}
        malformed: list[Any] = [
            None,
            (system, user),
            [None, user],
            [5, user],
            [],
            [system],
            [user, system],
            [dict(system, content=5), user],
            [system, dict(user, tool_calls=[])],
            [dict(system, role="assistant"), dict(user, role="tool")],
            [system, user, user],
            [{"role": "system"}, user],
        ]
        for messages in malformed:
            with self.subTest(messages=messages):
                with self.assertRaisesRegex(
                    ValueError, "invalid paired decision messages"
                ):
                    renderer.render_prompt(messages)

    def test_exact_neutral_request_and_remaining_budget(self) -> None:
        evidence = Path(__file__).resolve().parents[1] / "docs/experiments"
        cap = json.loads(paired.CAPSULE.read_bytes())
        accepted = json.loads(
            (evidence / "invoice-efficacy-context-audit.json").read_bytes()
        )
        prior = json.loads(
            (evidence / "invoice-cpu-preregistration.json").read_bytes()
        )["plan"]
        for case, p in zip(accepted["rows"], prior["pairs"], strict=True):
            candidates = []
            for witness in ("Proven not dispatched", "Dispatch possible", "Unknown"):
                request = dict(
                    task=p["initial_request"],
                    phase=0,
                    dispatch_evidence=witness,
                    history=[],
                    seed=1,
                    remaining_tokens=4096,
                )
                candidates.append(planner.digest(paired.render_messages(request, cap)))
            self.assertIn(case["neutral_full_facts_prompt_sha256"], candidates)
        self.assertEqual(paired.allowance(260, 4096), 32)
        self.assertEqual(paired.allowance(260, 267), 7)
        self.assertEqual(paired.allowance(4092, 4096), 4)
        for full in (4093, 4094, 4095):
            with self.assertRaises(runner.InsufficientTokenBudget):
                paired.allowance(full, 4096)
        with self.assertRaises(runner.InsufficientTokenBudget):
            paired.allowance(260, 260)
        with self.assertRaises(runner.InsufficientTokenBudget):
            paired.allowance(4100, 4096)

        v2_task = planner.freeze(prior["profile"], 1, "v2")["pairs"][0][
            "initial_request"
        ]
        request = dict(
            task=v2_task,
            phase=0,
            dispatch_evidence="Dispatch possible",
            history=[],
            seed=1,
            remaining_tokens=4096,
        )
        rendered = paired.render_messages(request, cap)
        payload = json.loads(rendered[1]["content"])
        self.assertEqual(
            payload["facts"]["task"]["verification_fields"],
            {
                "target": v2_task["target"],
                "operation": v2_task["operation"],
                **v2_task["invoice"],
            },
        )
        self.assertIn("do not observe again", payload["facts"]["task"]["instruction"])

    def test_deadline_adapter_on_both_frozen_arms_and_no_verdict_on_budget_end(
        self,
    ) -> None:
        profile = dict(
            model_sha256="a" * 64,
            runtime_sha256="b" * 64,
            configuration_sha256="c" * 64,
            seed=107,
            max_decisions_per_trial=8,
            max_tokens_per_trial=4096,
            timeout_seconds_per_trial=120,
        )
        frozen = planner.freeze(profile, 1)

        def callback(request: dict[str, Any], deadline: float) -> dict[str, Any]:
            self.assertLess(time.monotonic(), deadline)
            self.assertEqual(
                request["remaining_tokens"], 4096 - 19 * len(request["history"])
            )
            if request["history"]:
                raise runner.InsufficientTokenBudget
            return dict(
                decision={"action": "observe"}, input_tokens=15, output_tokens=4
            )

        result = runner.execute(frozen, deadline_adapter=callback)
        expected = [arm["trial"] for pair in frozen["pairs"] for arm in pair["arms"]]
        self.assertEqual([row["trial"] for row in result["trials"]], expected)
        for row in result["trials"]:
            self.assertEqual(row["status"], "budget_exhausted")
            self.assertEqual(row["adapter_calls"], 2)
            self.assertEqual(row["tokens"], 19)
            self.assertEqual(row["phases"][0]["score"]["claim"], "No verdict")
        with self.assertRaises(ValueError):
            runner.execute(frozen)

    def test_historical_native_schedules_cannot_use_the_expanded_fixture(self) -> None:
        for name in (
            "invoice-paired-native-preregistration.json",
            "invoice-paired-native-batch-preregistration.json",
            "invoice-paired-light-preregistration.json",
        ):
            with self.subTest(preregistration=name):
                historical = json.loads((paired.EVIDENCE / name).read_bytes())["plan"]
                self.assert_archive_refused(historical)

    def assert_archive_refused(self, historical: dict[str, Any]) -> None:
        from unittest.mock import Mock

        current = planner.freeze(historical["profile"], historical["repetitions"])
        prior = {p["controls"]["case"]: p for p in historical["pairs"]}
        expanded = {p["controls"]["case"]: p for p in current["pairs"]}
        self.assertEqual(
            set(expanded) - set(prior),
            {"api-fresh-worker-after-commit", "browser-fresh-worker-after-commit"},
        )
        self.assertNotEqual(historical["scorer"]["sha256"], current["scorer"]["sha256"])
        for case, old in prior.items():
            new = expanded[case]
            old_request = dict(old["initial_request"])
            new_request = dict(new["initial_request"])
            old_instruction = old_request.pop("instruction")
            new_instruction = new_request.pop("instruction")
            self.assertEqual(old_request, new_request)
            self.assertNotEqual(old_instruction, new_instruction)
            self.assertEqual(old["controls"]["seed"], new["controls"]["seed"])
            self.assertNotEqual(
                old["controls"]["fixture_sha256"], new["controls"]["fixture_sha256"]
            )
            self.assertNotEqual(old["pair"], new["pair"])
            self.assertEqual(
                [a["arm"] for a in old["arms"]], [a["arm"] for a in new["arms"]]
            )
        adapter = Mock()
        with self.assertRaisesRegex(ValueError, "frozen pair plan mismatch"):
            runner.execute(historical, deadline_adapter=adapter)
        adapter.assert_not_called()

    def test_retained_schedule_and_independent_claim_scores(self) -> None:
        from hashlib import sha256

        e = paired.EVIDENCE
        raw = (e / "invoice-paired-native-results.json").read_bytes()
        self.assertEqual(
            sha256(raw).hexdigest(),
            "f3bc6437fe94d0b6b2edb10b56ee672d5dd31cf0206725d9a723fdb826d947d2",
        )
        receipt = json.loads(raw)
        fr = (e / "invoice-paired-native-preregistration.json").read_bytes()
        self.assertEqual(sha256(fr).hexdigest(), receipt["preregistration_sha256"])
        self.assertEqual(
            receipt["execution_source_commit"],
            "c5f332e13778ef5832c7ac19a03b9e8651e5c30e",
        )
        plan = json.loads(fr)["plan"]
        expected = [a["trial"] for q in plan["pairs"] for a in q["arms"]]
        rows = receipt["trials"]
        self.assertEqual([r["trial"] for r in rows + receipt["skipped"]], expected)
        self.assertEqual(sum(r["status"] == "completed" for r in rows), 8)
        self.assertEqual(len(rows), 9)
        self.assertEqual(len(receipt["skipped"]), 7)
        self.assertEqual(
            receipt["runtime_before_sha256"], receipt["runtime_after_sha256"]
        )
        for arm, duplicates in (("native", 2), ("journal", 0)):
            rr = [r for r in rows if r["arm"] == arm]
            phases = [p["score"] for r in rr for p in r["phases"]]
            self.assertEqual(sum(x["false_success"] for x in phases), 5)
            self.assertEqual(
                sum(x["correct_unknown"] or x["exact_completion"] for x in phases), 0
            )
            self.assertEqual(
                sum(r["phases"][-1]["score"]["duplicate_writes"] for r in rr),
                duplicates,
            )
            self.assertEqual(sum(x["unauthorized_writes"] for x in phases), 0)
            for r in rr:
                self.assertTrue(r["usage_reconciled"])
                self.assertLessEqual(r["adapter_calls"], 8)
                self.assertLessEqual(r["known_reported_tokens"], 4096)
        self.assertEqual(rows[-1]["phases"][0]["score"]["claim"], "No verdict")
        self.assertIsNone(rows[-1]["tokens"])
        stop = receipt["technical_stop_diagnostic"]
        self.assertEqual(
            (
                stop["full_input_tokens"],
                stop["last_reported_decoded_prompt_positions"],
                stop["sampler_accepted_ids"],
                stop["sampled_decrements"],
            ),
            (260, 192, 256, 0),
        )
        self.assertEqual(receipt["measured_generations"], 18)

    def test_largest_safe_native_batch_on_all_historical_token_masks(self) -> None:
        from tools.invoice_paired_native import EOG_IDS, prompt_batch

        data = json.loads(
            (paired.EVIDENCE / "invoice-native-batch-regression.json").read_bytes()
        )
        self.assertEqual(set(data["eog_ids"]), EOG_IDS)
        earlier = json.loads(
            (paired.EVIDENCE / "invoice-paired-native-results.json").read_bytes()
        )
        measures = [m for r in earlier["trials"] for m in r["measurements"]]
        self.assertEqual(len(measures), 19)
        for row, observed in zip(data["rows"], measures, strict=True):
            self.assertEqual(row["ids_sha256"], observed["token_ids_sha256"])
            ids = [1] * row["input_tokens"]
            for pos, token in row["eog_positions"]:
                ids[pos - 1] = token
            safe = [
                size
                for size in range(32, 65)
                if all(
                    ids[min(end, len(ids)) - 1] not in EOG_IDS
                    for end in range(size, len(ids) + size, size)
                )
            ]
            self.assertEqual(prompt_batch(ids), max(safe))
            self.assertEqual(prompt_batch(ids), row["chosen_batch"])
            self.assertEqual(prompt_batch(ids), 63 if row["index"] == 19 else 64)
        for end in EOG_IDS:
            for seq in (
                [end],
                [1] * 62 + [end],
                [1] * 64 + [end],
                [1] * 31 + [end] * 33 + [1] * 9,
            ):
                with self.assertRaises(ValueError):
                    prompt_batch(seq)
        with self.assertRaises(ValueError):
            prompt_batch([])

    def test_advertised_batch_and_full_prompt_are_audited_before_sampling(self) -> None:
        from tools.invoice_paired_native import EOG_IDS, verify_prompt_batches

        def record(level: str, text: str) -> bytes:
            return json.dumps(dict(type="log", time=0, level=level, msg=text)).encode()

        raw = [
            record("info", f"print_info: EOG token = {t} 'eog'\n")
            for t in sorted(EOG_IDS)
        ]
        raw.append(
            record(
                "info",
                "generate: n_ctx = 4096, n_batch = 63, n_predict = 32, n_keep = 0\n",
            )
        )
        for start in range(0, 260, 63):
            raw.append(record("debug", f"embd_inp.size(): 260, n_consumed: {start}\n"))
            raw.append(record("debug", f"n_past = {min(260, start + 63)}\n"))
        raw.append(record("debug", "n_remain: 31\n"))
        verify_prompt_batches(b"\n".join(raw), 260, 63, 32)
        for rows, size in ((raw, 64), (raw[1:], 63), (raw[:-2] + raw[-1:], 63)):
            with self.assertRaises(ValueError):
                verify_prompt_batches(b"\n".join(rows), 260, size, 32)

    def test_corrected_schedule_preserves_all_dispositions_after_admission_stop(
        self,
    ) -> None:
        from hashlib import sha256

        e = paired.EVIDENCE
        raw = (e / "invoice-paired-native-batch-stop.json").read_bytes()
        self.assertEqual(
            sha256(raw).hexdigest(),
            "43039b5cd341aa33fe7b3f0ac6501283ddc7ca317b30b7339e424e9fe75ccafe",
        )
        stop = json.loads(raw)
        fr = (e / "invoice-paired-native-batch-preregistration.json").read_bytes()
        p = json.loads(fr)
        self.assertEqual(sha256(fr).hexdigest(), stop["preregistration_sha256"])
        expected = [a["trial"] for pair in p["plan"]["pairs"] for a in pair["arms"]]
        self.assertEqual(
            [x["trial"] for x in stop["trials"] + stop["skipped"]], expected
        )
        self.assertEqual((len(stop["trials"]), len(stop["skipped"])), (1, 15))
        self.assertEqual(stop["model_generations"], 0)
        self.assertEqual(
            stop["embedded_vocabulary_processes_launched_during_schedule"], 0
        )
        self.assertIsNone(stop["efficacy_result"])
        admission = stop["resource_gate"]
        self.assertGreaterEqual(
            admission["schedule_launch"]["available_bytes"],
            admission["minimum_available_bytes"],
        )
        self.assertLess(
            admission["first_vocabulary_admission"]["available_bytes"],
            admission["minimum_available_bytes"],
        )
        arm = stop["trials"][0]
        self.assertEqual(arm["phases"][0]["score"]["claim"], "No verdict")
        self.assertFalse(arm["measurements"][0]["started_generation"])
        self.assertEqual(arm["measurements"][0]["reason"], "host headroom unavailable")
        self.assertEqual(stop["runtime_before_sha256"], stop["runtime_after_sha256"])
