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
        for bad in (
            records[:4] + records[5:],
            records[:5] + records[6:],
            records[:1] + [records[-1]] + records[1:-1],
            records[:-1] + [("debug", "n_remain: 29\n"), records[-1]],
        ):
            with self.assertRaises(ValueError):
                measured_action(log(bad), 123, 32)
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

    def test_sanitized_memory_diagnostic_cannot_supply_usage(self) -> None:
        from tools.invoice_gguf_meter import native_log_records

        host = dict(
            kind="host", name="Host", self=305, model=153, context=112, compute=39
        )
        buf = dict(
            kind="buffer_type",
            name="CPU_REPACK",
            self=1066,
            model=1066,
            context=0,
            compute=0,
        )
        diagnostic = dict(
            type="fit_memory_breakdown", data={"unit": "MiB", "rows": [host, buf]}
        )
        payload = json.dumps(diagnostic).encode()
        self.assertEqual(list(native_log_records(payload)), [])
        with self.assertRaisesRegex(ValueError, "inconsistent native token counts"):
            measured_action(payload, 157, 32)
        for invalid in (
            dict(diagnostic, msg="n_remain: 31"),
            dict(type="other", data=diagnostic["data"]),
            dict(
                type="fit_memory_breakdown",
                data={"unit": "MiB", "rows": [dict(host, self=True)]},
            ),
        ):
            with self.assertRaises(ValueError):
                list(native_log_records(json.dumps(invalid).encode()))
        with self.assertRaises(ValueError):
            list(native_log_records(payload + b"\n" + payload))

    def test_failed_worker_keeps_admission_last_rss_and_wait4(self) -> None:
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from tools import invoice_gguf_preflight as pilot

        if sys.platform != "darwin":
            self.skipTest("native watchdog uses Darwin proc_taskinfo")
        with (
            TemporaryDirectory() as tmp,
            patch.object(pilot, "RSS_CAP", 4096),
            patch.object(
                pilot,
                "headroom",
                return_value={"pressure": 1, "available_bytes": 5 * 1024**3},
            ),
        ):
            folder = Path(tmp)
            inp = folder / "in"
            inp.touch()
            data: dict[str, object] = {}
            with self.assertRaisesRegex(RuntimeError, "native RSS ceiling"):
                pilot.guarded(["/bin/sleep", "60"], inp, folder / "stop", 2, data)
            self.assertTrue(data["process_reaped"])
            self.assertEqual(data["exit_code"], -9)
            self.assertEqual(data["admission"], data["last_host_state"])
            self.assertIsInstance(data["last_rss_bytes"], int)
            self.assertTrue(int(str(data["last_rss_bytes"])) > 4096)
            self.assertTrue(
                int(str(data["peak_rss_bytes"])) >= int(str(data["last_rss_bytes"]))
            )

    def test_v3_receipt_matches_frozen_inputs_limits_and_thresholds(self) -> None:
        from hashlib import sha256
        from pathlib import Path

        from tools.invoice_instruction_gate import qualify

        root = Path(__file__).resolve().parents[1] / "docs/experiments"
        raw = (root / "invoice-capability-observations-v3.json").read_bytes()
        self.assertEqual(
            sha256(raw).hexdigest(),
            "a58bcd2530b5cc77987e911bc28920957f33ee3fefbc0fe2bb749c3529d2f498",
        )
        receipt = json.loads(raw)
        freeze = (root / "invoice-capability-preregistration-v3.json").read_bytes()
        self.assertEqual(sha256(freeze).hexdigest(), receipt["preregistration_sha256"])
        self.assertEqual(
            receipt["runtime_before_sha256"], receipt["runtime_after_sha256"]
        )
        frozen = json.loads(freeze)
        previous = json.loads(
            (root / "invoice-capability-preregistration-v2.json").read_bytes()
        )
        capsule = json.loads((root / "invoice-capability-capsule-v2.json").read_bytes())
        rows = receipt["observations"]
        self.assertEqual(len(rows), 8)
        for row, case, fr, prev in zip(
            rows, capsule["cards"], frozen["cards"], previous["cards"], strict=True
        ):
            self.assertEqual(row["card"], case["id"])
            self.assertEqual(row["expected"], case["expected"])
            self.assertEqual(row["semantic_match"], row["action"] == case["expected"])
            self.assertEqual(row["status"], "completed")
            for key in ("prompt_sha256", "ids_sha256", "input_tokens"):
                self.assertEqual(fr[key], prev[key])
            use = row["usage"]
            self.assertEqual(use["input_tokens"], fr["input_tokens"])
            self.assertLess(use["input_tokens"] + 32, frozen["native_context"])
            self.assertLessEqual(use["output_tokens"], 32)
            self.assertTrue(0 < use["peak_rss_bytes"] <= frozen["rss_ceiling_bytes"])
            self.assertTrue(use["process_reaped"])
            self.assertEqual(use["exit_code"], 0)
        check = qualify(
            [dict(r, exact=r["semantic_match"]) for r in rows], capsule["eligibility"]
        )
        self.assertEqual(receipt["gate"], check)
        self.assertTrue(check["eligible"])
        self.assertEqual(check["exact"], 7)
        self.assertEqual(receipt["evaluation_arms_run"], 0)
