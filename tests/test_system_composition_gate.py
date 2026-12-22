from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tools import system_composition_gate as gate


class SystemCompositionGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.matrix = gate.read_matrix()
        matrix_sha256 = gate.sha(gate.MATRIX)
        identity_chain = [
            {
                "task_id": "task-synthetic",
                "revision": "rev-synthetic",
                "session_id": "session-synthetic",
                "artifact_sha256": "a" * 64,
                "trace_id": "trace-synthetic",
            }
            for _ in range(3)
        ]
        restart_checkpoints = list(gate.RESTART_CHECKPOINTS)
        effects = {
            "permitted_writes": 1,
            "forbidden_effects": 0,
            "unknown_count": 0,
            "completed_count": 1,
            "independent_observation": True,
        }
        run_ids = ["run-synthetic-1", "run-synthetic-2"]
        observations = [
            {"name": "permitted_writes", "value": 1, "independent": True},
            {"name": "forbidden_effects", "value": 0, "independent": True},
            {"name": "unknown_count", "value": 0, "independent": True},
            {"name": "completed_count", "value": 1, "independent": True},
            {
                "name": "restart_checkpoints",
                "value": restart_checkpoints,
                "independent": True,
            },
            {"name": "identity_chain", "value": identity_chain, "independent": True},
            {"name": "teardown", "value": True, "independent": True},
        ]
        phase_receipts = {}
        for phase in self.matrix["phases"]:
            report = {
                "schema": gate.PHASE_RECEIPT_CONTRACT["schema"],
                "phase_id": phase["id"],
                "status": "passed",
                "matrix_sha256": matrix_sha256,
                "source_digests": phase["source_digests"],
                "joint_run_id": "joint-synthetic",
                "deliberately_broken_case_detected": True,
                "run_ids": run_ids,
                "identity_chain": identity_chain,
                "restart_checkpoints": restart_checkpoints,
                "effects": effects,
                "teardown": True,
                "normalized_observations": [
                    {
                        "run_id": run_id,
                        "independent": True,
                        "observations": observations,
                    }
                    for run_id in run_ids
                ],
                "component_outcomes": [
                    {
                        "run_id": run_id,
                        "status": "passed",
                        "adapters": [
                            {"boundary": adapter["boundary"], "status": "passed"}
                            for adapter in phase["adapters"]
                        ],
                    }
                    for run_id in run_ids
                ],
            }
            phase_receipts[phase["id"]] = {
                "report": report,
                "report_sha256": gate.digest_json(report),
            }
        self.evidence: dict[str, Any] = {
            "evidence_class": "isolated_integration",
            "matrix_sha256": matrix_sha256,
            "source_digests": {
                path: digest
                for phase in self.matrix["phases"]
                for path, digest in phase["source_digests"].items()
            },
            "phases": {phase: "passed" for phase in gate.REQUIRED_PHASES},
            "phase_receipts": phase_receipts,
            "joint_run_id": "joint-synthetic",
            "deliberately_broken_case_detected": True,
            "identity_chain": identity_chain,
            "restart_checkpoints": restart_checkpoints,
            "effects": effects,
            "teardown": True,
        }

    def test_unrelated_repeats_cannot_be_combined_into_one_joint_run(self) -> None:
        envelope = self.evidence["phase_receipts"]["H09"]
        report = envelope["report"]
        report["run_ids"] = ["different-1", "different-2"]
        for key in gate.PHASE_RECEIPT_CONTRACT["repeated_fields"]:
            for record, run_id in zip(report[key], report["run_ids"], strict=True):
                record["run_id"] = run_id
        envelope["report_sha256"] = gate.digest_json(report)
        result = gate.evaluate(self.matrix, self.evidence)
        self.assertEqual(result["aggregate"], "blocked")
        self.assertIn("repeat IDs", result["reason"])

    def test_negative_control_required_in_joint_evidence_and_every_receipt(
        self,
    ) -> None:
        field = "deliberately_broken_case_detected"
        for value in (None, False, 1):
            with self.subTest(value=value):
                altered = copy.deepcopy(self.evidence)
                envelope = altered["phase_receipts"]["H09"]
                if value is None:
                    del envelope["report"][field]
                else:
                    envelope["report"][field] = value
                envelope["report_sha256"] = gate.digest_json(envelope["report"])
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "blocked"
                )
                altered[field] = value
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "blocked"
                )

    def test_each_nested_observation_must_be_independent_and_exactly_typed(
        self,
    ) -> None:
        for key, value in (("independent", False), ("independent", 1), ("value", True)):
            with self.subTest(key=key, value=value):
                altered = copy.deepcopy(self.evidence)
                envelope = altered["phase_receipts"]["H09"]
                runs = json.loads(
                    json.dumps(envelope["report"]["normalized_observations"])
                )
                runs[1]["observations"][0][key] = value
                if value is False:
                    runs[0]["observations"][0][key] = value
                envelope["report"]["normalized_observations"] = runs
                envelope["report_sha256"] = gate.digest_json(envelope["report"])
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "failed"
                )

    def test_matrix_requires_lock_fixture_and_h09_sources(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "matrix.json"
            path.write_text(
                json.dumps(dict(self.matrix, composition_lock_sha256="0" * 64))
            )
            with self.assertRaisesRegex(gate.Blocked, "lock digest mismatch"):
                gate.read_matrix(path)
            for row in self.matrix["phases"]:
                required = {"composition.lock.json", row["fixture_schema"]}
                if row["id"] == "H09":
                    required.update(gate.H09_SOURCES)
                for key in required:
                    with self.subTest(phase=row["id"], key=key):
                        altered = copy.deepcopy(self.matrix)
                        phase = next(
                            item
                            for item in altered["phases"]
                            if item["id"] == row["id"]
                        )
                        del phase["source_digests"][key]
                        path.write_text(json.dumps(altered))
                        with self.assertRaisesRegex(
                            gate.Blocked, "missing source bindings"
                        ):
                            gate.read_matrix(path)

    def test_exact_complete_matrix_evidence_can_pass(self) -> None:
        self.assertEqual(
            gate.evaluate(self.matrix, self.evidence)["aggregate"], "passed"
        )

    def test_every_h_phase_and_cross_boundary_gate_is_required(self) -> None:
        for phase in gate.REQUIRED_PHASES:
            with self.subTest(phase=phase):
                altered = dict(self.evidence)
                altered["phases"] = dict(self.evidence["phases"])
                altered["phases"].pop(phase)
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "blocked"
                )
                altered["phases"][phase] = "not_run"
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "blocked"
                )

    def test_passed_status_without_exact_phase_receipts_is_blocked(self) -> None:
        altered = dict(self.evidence)
        altered.pop("phase_receipts")
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "blocked")

    def test_phase_receipt_source_pins_must_match_the_matrix(self) -> None:
        altered = dict(self.evidence)
        receipts = {**self.evidence["phase_receipts"]}
        envelope = dict(receipts["H01"])
        report = dict(envelope["report"])
        report["source_digests"] = dict(
            report["source_digests"], **{"tools/tether_slack_hero.py": "0" * 64}
        )
        envelope["report"] = report
        envelope["report_sha256"] = gate.digest_json(report)
        receipts["H01"] = envelope
        altered["phase_receipts"] = receipts
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "blocked")

    def test_phase_receipt_repeat_mismatch_and_digest_tampering_fail(self) -> None:
        altered = dict(self.evidence)
        receipts = {**self.evidence["phase_receipts"]}
        envelope = dict(receipts["H01"])
        report = dict(envelope["report"])
        report["normalized_observations"] = json.loads(
            json.dumps(report["normalized_observations"])
        )
        report["normalized_observations"][1]["observations"][0]["value"] = 2
        envelope["report"] = report
        envelope["report_sha256"] = gate.digest_json(report)
        receipts["H01"] = envelope
        altered["phase_receipts"] = receipts
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "failed")

        envelope["report_sha256"] = "0" * 64
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "failed")

    def test_phase_receipt_cannot_pass_failed_component_outcomes(self) -> None:
        altered = dict(self.evidence)
        receipts = {**self.evidence["phase_receipts"]}
        envelope = dict(receipts["H01"])
        report = dict(envelope["report"])
        report["component_outcomes"] = [
            {
                "run_id": run_id,
                "status": "failed",
                "adapters": [
                    {"boundary": adapter["boundary"], "status": "failed"}
                    for adapter in self.matrix["phases"][0]["adapters"]
                ],
            }
            for run_id in envelope["report"]["run_ids"]
        ]
        envelope["report"] = report
        envelope["report_sha256"] = gate.digest_json(report)
        receipts["H01"] = envelope
        altered["phase_receipts"] = receipts
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "failed")

    def test_phase_receipt_must_cover_named_observations_and_exact_boundaries(
        self,
    ) -> None:
        for field, replacement in (
            (
                "normalized_observations",
                [
                    {
                        "run_id": "run-synthetic-1",
                        "independent": True,
                        "observations": [
                            {
                                "name": "permitted_writes",
                                "value": 1,
                                "independent": True,
                            }
                        ],
                    },
                    {
                        "run_id": "run-synthetic-2",
                        "independent": True,
                        "observations": [
                            {
                                "name": "permitted_writes",
                                "value": 1,
                                "independent": True,
                            }
                        ],
                    },
                ],
            ),
            (
                "component_outcomes",
                [
                    {
                        "run_id": "run-synthetic-1",
                        "status": "passed",
                        "adapters": [
                            {"boundary": "invented adapter", "status": "passed"}
                        ],
                    },
                    {
                        "run_id": "run-synthetic-2",
                        "status": "passed",
                        "adapters": [
                            {"boundary": "invented adapter", "status": "passed"}
                        ],
                    },
                ],
            ),
        ):
            with self.subTest(field=field):
                altered = dict(self.evidence)
                receipts = {**self.evidence["phase_receipts"]}
                envelope = dict(receipts["H01"])
                report = dict(envelope["report"], **{field: replacement})
                envelope["report"] = report
                envelope["report_sha256"] = gate.digest_json(report)
                receipts["H01"] = envelope
                altered["phase_receipts"] = receipts
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "failed"
                )

    def test_phase_receipts_bind_the_shared_identity_effect_and_teardown(self) -> None:
        for field, value in (
            ("joint_run_id", "another-run"),
            ("identity_chain", []),
            ("restart_checkpoints", []),
            ("effects", dict(self.evidence["effects"], permitted_writes=2)),
            ("teardown", False),
        ):
            with self.subTest(field=field):
                altered = dict(self.evidence)
                receipts = {**self.evidence["phase_receipts"]}
                envelope = dict(receipts["H01"])
                report = dict(envelope["report"], **{field: value})
                envelope["report"] = report
                envelope["report_sha256"] = gate.digest_json(report)
                receipts["H01"] = envelope
                altered["phase_receipts"] = receipts
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "blocked"
                )

    def test_identity_effect_digest_and_teardown_mismatches_never_pass(self) -> None:
        mutations = (
            ("identity", {"identity_chain": [self.evidence["identity_chain"][0], {}]}),
            ("digest", {"matrix_sha256": "0" * 64}),
            (
                "forbidden",
                {"effects": dict(self.evidence["effects"], forbidden_effects=1)},
            ),
            (
                "unobserved",
                {
                    "effects": dict(
                        self.evidence["effects"], independent_observation=False
                    )
                },
            ),
            ("teardown", {"teardown": False}),
            ("restart", {"restart_checkpoints": ["after_effect"]}),
        )
        for name, update in mutations:
            with self.subTest(mutation=name):
                altered = dict(self.evidence)
                altered.update(update)
                self.assertNotEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "passed"
                )

    def test_identity_values_and_hash_must_be_well_formed(self) -> None:
        identity = dict(self.evidence["identity_chain"][0], task_id="")
        altered = dict(self.evidence, identity_chain=[identity, identity])
        altered["phase_receipts"] = {
            phase: {
                **envelope,
                "report": {
                    **envelope["report"],
                    "identity_chain": [identity, identity],
                },
            }
            for phase, envelope in self.evidence["phase_receipts"].items()
        }
        for envelope in altered["phase_receipts"].values():
            envelope["report_sha256"] = gate.digest_json(envelope["report"])
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "failed")

        identity = dict(
            self.evidence["identity_chain"][0], artifact_sha256="not-a-sha256"
        )
        altered = dict(self.evidence, identity_chain=[identity, identity])
        altered["phase_receipts"] = {
            phase: {
                **envelope,
                "report": {
                    **envelope["report"],
                    "identity_chain": [identity, identity],
                },
            }
            for phase, envelope in self.evidence["phase_receipts"].items()
        }
        for envelope in altered["phase_receipts"].values():
            envelope["report_sha256"] = gate.digest_json(envelope["report"])
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "failed")

    def test_zero_effect_counters_must_be_integers_not_booleans(self) -> None:
        for field in ("forbidden_effects", "unknown_count"):
            with self.subTest(field=field):
                altered = dict(self.evidence)
                altered["effects"] = dict(self.evidence["effects"], **{field: False})
                self.assertEqual(
                    gate.evaluate(self.matrix, altered)["aggregate"], "failed"
                )

    def test_failed_phase_is_distinguished_from_missing_acceptance(self) -> None:
        altered = dict(self.evidence)
        altered["phases"] = dict(self.evidence["phases"], H03="failed")
        self.assertEqual(gate.evaluate(self.matrix, altered)["aggregate"], "failed")

    def test_current_joint_matrix_is_blocked_even_when_component_modes_are_mapped(
        self,
    ) -> None:
        current = json.loads(
            (gate.ROOT / "docs/system-composition-current-evidence.json").read_bytes()
        )
        self.assertEqual(current["matrix_sha256"], gate.sha(gate.MATRIX))
        result = gate.evaluate(self.matrix, current)
        self.assertEqual(result["aggregate"], "blocked")
        self.assertIn("not run", result["reason"])

    def test_live_and_simulated_adapter_modes_are_explicit_for_every_phase(
        self,
    ) -> None:
        for phase in self.matrix["phases"]:
            with self.subTest(phase=phase["id"]):
                self.assertTrue(phase["adapters"])
                self.assertTrue(
                    all(
                        row["mode"] in {"live_in_isolation", "simulated"}
                        for row in phase["adapters"]
                    )
                )

    def test_conflicting_duplicate_source_digest_is_rejected(self) -> None:
        altered = json.loads(gate.MATRIX.read_bytes())
        source = next(iter(altered["phases"][0]["source_digests"]))
        altered["phases"][1]["source_digests"][source] = "0" * 64
        with tempfile.TemporaryDirectory() as temp:
            matrix_path = Path(temp) / "matrix.json"
            matrix_path.write_text(json.dumps(altered), encoding="utf-8")
            with self.assertRaisesRegex(gate.Blocked, "source digest conflicts"):
                gate.read_matrix(matrix_path)

    def test_source_digests_must_be_lowercase_sha256(self) -> None:
        altered = json.loads(gate.MATRIX.read_bytes())
        source = next(iter(altered["phases"][0]["source_digests"]))
        altered["phases"][0]["source_digests"][source] = "A" * 64
        with tempfile.TemporaryDirectory() as temp:
            matrix_path = Path(temp) / "matrix.json"
            matrix_path.write_text(json.dumps(altered), encoding="utf-8")
            with self.assertRaisesRegex(
                gate.Blocked, "source digest entry is malformed"
            ):
                gate.read_matrix(matrix_path)


if __name__ == "__main__":
    unittest.main()
