import json
import unittest

from tools.invoice_gguf_meter import measured_action


class GGUFAccountingTests(unittest.TestCase):
    def test_matching_sampling_and_prompt_counters_include_terminal_token(self) -> None:
        def log(parts: list[tuple[str, str]]) -> bytes:
            return b"\n".join(
                json.dumps(
                    {"type": "log", "level": level, "time": 0, "msg": msg}
                ).encode()
                for level, msg in parts
            )

        records = [
            ("info", "llama_completion: number of tokens in prompt = 123\n"),
            ("debug", "n_remain: 31\n"),
            ("none", '{"action":"observe"}'),
            ("debug", "n_remain: 30\n"),
            ("none", ""),
            ("debug", "found an EOG token\n"),
            ("none", "\n\n"),
            (
                "info",
                "common_perf_print:    samplers time =       0.58 ms /   125 tokens\n",
            ),
        ]
        self.assertEqual(
            measured_action(log(records), 123, 32),
            dict(
                input_tokens=123,
                output_tokens=2,
                action={"action": "observe"},
                action_format="allowed_action",
            ),
        )
        for changed in (
            records[1:],
            records[:-1],
            records[:3] + records[4:],
            records + [records[-1]],
        ):
            with self.assertRaises(ValueError):
                measured_action(log(changed), 123, 32)
        forged = records.copy()
        forged[2] = ("none", "n_remain: 29\n")
        self.assertEqual(
            measured_action(log(forged), 123, 32)["action_format"], "invalid_json"
        )
        with self.assertRaises(ValueError):
            measured_action(log(records), 124, 32)
        with self.assertRaises(ValueError):
            measured_action(log(records), 4095, 32)

    def test_retained_technical_stop_has_no_semantic_denominator(self) -> None:
        from hashlib import sha256
        from pathlib import Path

        root = Path(__file__).resolve().parents[1] / "docs/experiments"
        raw = (root / "invoice-capability-stop-v2.json").read_bytes()
        self.assertEqual(
            sha256(raw).hexdigest(),
            "64a5ad58d79ec71fa908660404612d7cb386f0b7819b0629f1b2f6770cddde3d",
        )
        stop = json.loads(raw)
        frozen = (root / "invoice-capability-preregistration-v2.json").read_bytes()
        self.assertEqual(sha256(frozen).hexdigest(), stop["preregistration_sha256"])
        self.assertEqual(stop["model_sha256"], json.loads(frozen)["model_sha256"])
        self.assertEqual(
            stop["runtime_snapshot_sha256_before"],
            stop["runtime_snapshot_sha256_after"],
        )
        self.assertEqual(
            [r["card"] for r in stop["rows"]],
            [c["card"] for c in json.loads(frozen)["cards"]],
        )
        self.assertEqual(
            [r["status"] for r in stop["rows"]],
            ["stopped_rss_ceiling"] + ["skipped_after_resource_stop"] * 7,
        )
        self.assertTrue(
            all(
                r["semantic_result"] is None and r["action"] is None
                for r in stop["rows"]
            )
        )
        self.assertIsNone(stop["formal_semantic_result"])
        self.assertEqual(stop["admission"]["sampled_rss_limit_bytes"], 9 * 1024**3 // 4)
        self.assertEqual(stop["first_card"]["observed_sample_decrements"], 0)
        self.assertEqual(stop["evaluation_arms_run"], 0)
