"""Synthetic mutations of independent ledger oracles; not runtime acceptance."""

import contextlib
import copy
import hashlib
import json
import os
import pathlib
import py_compile
import sqlite3
import tempfile
import types
import unittest
from collections.abc import Iterator, Sequence
from contextlib import closing
from typing import Any
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
source = ROOT / "tools/runtime_integration_scenario.py"
scenario = types.ModuleType("integration_scenario")
scenario.__file__ = str(source)
exec(compile(source.read_bytes(), str(source), "exec"), scenario.__dict__)
B = {
    "task_id": "task",
    "revision": 1,
    "operation_id": "operation",
    "policy_revision": "policy",
    "host_id": "host",
    "workspace_id": "workspace",
    "lease_epoch": 1,
}


@contextlib.contextmanager
def database(root: pathlib.Path, name: str) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(root / name)) as db, db:
        yield db


def execute(
    root: pathlib.Path,
    name: str,
    sql: str,
    rows: Sequence[tuple[str, tuple[Any, ...]]] = (),
) -> None:
    with closing(sqlite3.connect(root / name)) as db, db:
        db.executescript(sql)
        for statement, values in rows:
            db.execute(statement, values)


def delivery_fixture(root: pathlib.Path, before: bool = False) -> dict[str, Any]:
    data = b"original synthetic bytes\x00\xff"
    ref = {
        "binding": B,
        "artifact_id": "artifact",
        "artifact_revision": 1,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    validation = {
        "artifact": ref,
        "validator_revision": "validator",
        "policy_revision": "policy",
        "passed": True,
    }
    accepted = {"validation": validation}
    operation = "delivery-operation"
    request = {
        "version": "runspindle.integration.v1",
        "accepted": accepted,
        "account_id": "account",
        "destination_id": "destination",
        "delivery_operation_id": operation,
    }
    receipt = {
        "request": request,
        "receipt_id": "receipt-" + hashlib.sha256(operation.encode()).hexdigest(),
    }
    identity = json.dumps(
        [B, ref["artifact_id"], ref["artifact_revision"]], separators=(",", ":")
    )
    validation_key = json.dumps([ref, "validator", "policy"], separators=(",", ":"))
    acceptance_key = json.dumps([B["task_id"], B["revision"]], separators=(",", ":"))
    rows = [
        ("INSERT INTO artifacts VALUES(?,?,?)", (identity, json.dumps(ref), data)),
        (
            "INSERT INTO validations VALUES(?,?,?)",
            (validation_key, identity, json.dumps(validation)),
        ),
        (
            "INSERT INTO acceptances VALUES(?,?,?)",
            (acceptance_key, identity, json.dumps(accepted)),
        ),
        (
            "INSERT INTO outbox VALUES(?,?,?,?,?)",
            (
                operation,
                json.dumps(request),
                "unknown" if before else "delivered",
                None if before else json.dumps(receipt),
                0 if before else 1,
            ),
        ),
    ]
    execute(
        root,
        "core.sqlite",
        "CREATE TABLE artifacts(identity TEXT PRIMARY KEY,reference TEXT,bytes BLOB);"
        "CREATE TABLE validations(identity TEXT PRIMARY KEY,artifact_identity TEXT,record TEXT);"
        "CREATE TABLE acceptances(identity TEXT PRIMARY KEY,artifact_identity TEXT,record TEXT);"
        "CREATE TABLE outbox(operation TEXT PRIMARY KEY,request TEXT,state TEXT,receipt TEXT,conflict INTEGER);",
        rows,
    )
    rows = (
        [("INSERT INTO calls VALUES(?,?)", ("lookup", json.dumps(request)))]
        if before
        else [
            ("INSERT INTO calls VALUES(?,?)", (a, json.dumps(request)))
            for a in ("send", "lookup")
        ]
        + [
            (
                "INSERT INTO receipts VALUES(?,?,?)",
                (operation, json.dumps(receipt), data),
            )
        ]
    )
    execute(
        root,
        "destination.sqlite",
        "CREATE TABLE calls(id INTEGER PRIMARY KEY,action TEXT,request TEXT);"
        "CREATE TABLE receipts(operation TEXT PRIMARY KEY,receipt TEXT,bytes BLOB);",
        [
            (
                statement.replace(
                    "INSERT INTO calls VALUES(?,?)",
                    "INSERT INTO calls(action,request) VALUES(?,?)",
                ),
                values,
            )
            for statement, values in rows
        ],
    )
    return {"request": request, "before": before}


def host_fixture(root: pathlib.Path, before: bool = False) -> dict[str, Any]:
    race_binding = dict(B, operation_id="race-operation")
    snap = {
        "binding": B,
        "execution": "Unknown" if before else {"Terminal": "Completed"},
        "cancellation": "None" if before else "ObservedTerminal",
        "native_session_id": None if before else "native",
        "last_sequence": 0 if before else 2,
        "observed_at_ms": None if before else 101,
    }
    held = {
        "binding": race_binding,
        "execution": {"Terminal": "Completed"},
        "cancellation": "None",
        "native_session_id": "race-native",
        "last_sequence": 2,
        "observed_at_ms": 101,
        "cancel_dispatched": False,
    }
    core = dict(held, cancellation="ObservedTerminal")
    state = {"entries": {"operation": snap, "race-operation": held}}
    execute(
        root,
        "host.sqlite",
        "CREATE TABLE host_state(id INTEGER PRIMARY KEY,state BLOB);",
        [("INSERT INTO host_state VALUES(1,?)", (json.dumps(state),))],
    )
    calls = [(a, B) for a in ("launch", "discover") if before] + (
        []
        if before
        else [(a, B) for a in ("launch", "discover", "cancel")]
        + [(a, race_binding) for a in ("launch", "discover")]
    )
    rows: list[tuple[str, tuple[Any, ...]]] = [
        ("INSERT INTO calls(action,binding) VALUES(?,?)", (a, json.dumps(b)))
        for a, b in calls
    ]
    if not before:
        rows.append(
            (
                "INSERT INTO sessions VALUES(?,?)",
                (
                    B["operation_id"],
                    json.dumps(
                        {
                            "binding": B,
                            "native_session_id": "native",
                            "sequence": 2,
                            "terminal": "Completed",
                            "observed_at_ms": 101,
                        }
                    ),
                ),
            )
        )
    if not before:
        rows.append(
            (
                "INSERT INTO sessions VALUES(?,?)",
                (
                    race_binding["operation_id"],
                    json.dumps(
                        {
                            "binding": race_binding,
                            "native_session_id": "race-native",
                            "sequence": 2,
                            "terminal": "Completed",
                            "observed_at_ms": 101,
                        }
                    ),
                ),
            )
        )
    execute(
        root,
        "native-peer.sqlite",
        "CREATE TABLE calls(id INTEGER PRIMARY KEY,action TEXT,binding TEXT);CREATE TABLE sessions(operation TEXT PRIMARY KEY,observation TEXT);",
        rows,
    )
    for prefix in ("reconcile-ready", "reconcile-returned"):
        (root / (prefix + "-race-operation.json")).write_text(json.dumps(held))
    (root / "reconcile-release-race-operation.json").write_text(
        json.dumps(race_binding)
    )
    return {
        "request": {"admission": B},
        "before": before,
        "terminal_race": {
            "request": {"admission": race_binding},
            "held": held,
            "core": core,
            "accepted_events": [10],
            "completed_events": [12],
        },
    }


class Oracles(unittest.TestCase):
    def test_repeat_hashes_bind_component_and_independent_observations(self) -> None:
        independent = [[{"effect_count": 1}], [{"effect_count": 1}]]
        component = [[{"outcome": "ok"}], [{"outcome": "ok"}]]
        digests = scenario.repeated_outcome_digests(independent, component)
        self.assertEqual(len(digests), 2)
        self.assertEqual(digests[0], digests[1])
        expected = hashlib.sha256(
            json.dumps(
                {
                    "independent_observations": independent[0],
                    "component_outcomes": component[0],
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        self.assertEqual(digests[0], expected)
        self.assertNotEqual(
            digests,
            scenario.repeated_outcome_digests(
                independent, [[{"outcome": "changed"}], [{"outcome": "changed"}]]
            ),
        )

    def test_required_unexercised_gates_and_unknown_versions_never_pass(self):
        value = json.loads(scenario.MANIFEST.read_text())
        self.assertEqual(scenario.validate_manifest(value), value)
        for mutate in (
            lambda x: x["required_system_gates"].update(native_wire="passed"),
            lambda x: x.update(version="future"),
            lambda x: x["lanes"]["H02"].update(scripted=[]),
            lambda x: x.update(seed=True),
        ):
            changed = copy.deepcopy(value)
            mutate(changed)
            with self.assertRaises(scenario.Blocked):
                scenario.validate_manifest(changed)
        self.assertEqual(scenario.aggregate("passed"), "blocked")
        self.assertEqual(scenario.aggregate("failed"), "failed")

    def test_issue_matrix_blocks_stale_and_missing_joint_receipts(self) -> None:
        matrix = scenario.load_evidence_matrix(ROOT)
        self.assertEqual(len(matrix["phases"]), 12)
        self.assertEqual(matrix["aggregate"], "blocked")
        self.assertTrue(all(row["status"] == "blocked" for row in matrix["phases"]))
        self.assertTrue(
            all(row["current_joint_receipt"] is None for row in matrix["phases"])
        )
        self.assertEqual(scenario.aggregate("passed", matrix["aggregate"]), "blocked")
        self.assertEqual(scenario.aggregate("passed", "failed"), "failed")
        self.assertEqual(scenario.aggregate("passed", "passed"), "blocked")

        complete_phases = copy.deepcopy(matrix)
        for row in complete_phases["phases"]:
            row["status"] = "passed"
        self.assertEqual(scenario.matrix_status(complete_phases), "blocked")
        complete_phases["joint_run_status"] = "failed"
        self.assertEqual(scenario.matrix_status(complete_phases), "failed")

    def test_issue_matrix_rejects_missing_phase_and_changed_source(self) -> None:
        matrix = scenario.load_evidence_matrix(ROOT)
        missing = copy.deepcopy(matrix)
        missing["phases"].pop()
        with self.assertRaises(scenario.Blocked):
            scenario.validate_evidence_matrix(missing, ROOT)

        changed = copy.deepcopy(matrix)
        changed["phases"][0]["source_files"][0]["sha256"] = "0" * 64
        with self.assertRaises(scenario.Blocked):
            scenario.validate_evidence_matrix(changed, ROOT)

    def test_rehashed_stale_fixture_pin_cannot_pass(self) -> None:
        cases = (
            ("scenarios/browser-handback-v1.json", "browser_commit"),
            ("scenarios/console-freshness-v1.json", "console_commit"),
            ("scenarios/host-session-freshness-v1.json", "components"),
            ("scenarios/platform-fleet-freshness-v1.json", "components"),
            ("scenarios/h09-passive-candidates-v1.json", "composition_pins"),
        )
        read = pathlib.Path.read_bytes
        for name, field in cases:
            with self.subTest(fixture=name):
                matrix = scenario.load_evidence_matrix(ROOT)
                entry = next(
                    item
                    for row in matrix["phases"]
                    for item in row["fixtures"]
                    if item["path"] == name
                )
                path = ROOT / name
                fixture = json.loads(read(path))
                if field.endswith("_commit"):
                    fixture[field] = "0" * 40
                else:
                    fixture[field]["core"] = "0" * 40
                data = json.dumps(fixture).encode()
                entry["sha256"] = hashlib.sha256(data).hexdigest()

                def stale(file: pathlib.Path) -> bytes:
                    return data if file == path else read(file)

                with (
                    patch.object(pathlib.Path, "read_bytes", stale),
                    self.assertRaisesRegex(
                        scenario.Blocked, "differ.*composition lock"
                    ),
                ):
                    scenario.validate_evidence_matrix(matrix, ROOT)

    def test_archived_h02_receipt_cannot_qualify_current_pins(self) -> None:
        matrix = scenario.load_evidence_matrix(ROOT)
        row = next(r for r in matrix["phases"] if r["phase"] == "H02")
        path = "docs/composition-h02-phase-receipt-20261207.json"
        row["status"] = "passed"
        row["current_joint_receipt"] = {
            "path": path,
            "sha256": hashlib.sha256((ROOT / path).read_bytes()).hexdigest(),
        }
        with self.assertRaisesRegex(scenario.Blocked, "exact phase evidence"):
            scenario.validate_evidence_matrix(matrix, ROOT)

    def test_issue_matrix_rejects_pass_without_exact_receipt(self) -> None:
        matrix = scenario.load_evidence_matrix(ROOT)
        changed = copy.deepcopy(matrix)
        changed["phases"][0]["status"] = "passed"
        with self.assertRaises(scenario.Blocked):
            scenario.validate_evidence_matrix(changed, ROOT)

    def test_phase_receipt_requires_a_hash_matched_repeated_lane_report(self) -> None:
        matrix = scenario.load_evidence_matrix(ROOT)
        phase = matrix["phases"][0]
        phase_name = phase["phase"]

        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "composition.lock.json").write_bytes(
                (ROOT / "composition.lock.json").read_bytes()
            )
            paths: set[str] = set()
            for row in matrix["phases"]:
                for field in ("fixtures", "source_files", "prior_evidence"):
                    paths.update(entry["path"] for entry in row[field])
            for relative in paths:
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes((ROOT / relative).read_bytes())

            independent_observations = [{"effect_count": 1}]
            component_outcomes = [{"outcome": "ok"}]
            repeat_hashes = scenario.repeated_outcome_digests(
                [independent_observations, independent_observations],
                [component_outcomes, component_outcomes],
            )
            report = {
                "schema_version": "runspindle.integration-scenario-report.v1",
                "lane": phase_name,
                "lane_status": "passed",
                "evidence_class": "isolated_integration",
                "repeat_runs": 2,
                "repeat_outcome_sha256": repeat_hashes,
                "aggregate": "blocked",
                "independent_observations": independent_observations,
                "component_outcomes": component_outcomes,
                "sources": {
                    "components": {
                        name: {"commit": item["commit"], "path": item["path"]}
                        for name, item in matrix["components"].items()
                    }
                },
            }
            report_path = "docs/synthetic-phase-run.json"
            report_file = root / report_path
            report_file.parent.mkdir(parents=True, exist_ok=True)
            report_bytes = json.dumps(report, sort_keys=True).encode()
            report_file.write_bytes(report_bytes)

            def digest(value: bytes) -> str:
                return hashlib.sha256(value).hexdigest()

            phase_receipt = {
                "schema": "runspindle.composition-phase-receipt.v1",
                "phase": phase_name,
                "composition_lock_sha256": matrix["composition_lock_sha256"],
                "dependency_component_pins": phase["dependency_component_pins"],
                "source_sha256": {
                    entry["path"]: entry["sha256"] for entry in phase["source_files"]
                },
                "fixture_sha256": {
                    entry["path"]: entry["sha256"] for entry in phase["fixtures"]
                },
                "repeat_runs": 2,
                "repeat_outcome_sha256": repeat_hashes,
                "identity_chain_sha256": "b" * 64,
                "independent_observations_sha256": hashlib.sha256(
                    json.dumps(
                        report["independent_observations"],
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                ).hexdigest(),
                "evidence_report": report_path,
                "evidence_report_sha256": digest(report_bytes),
            }
            receipt_path = "docs/synthetic-phase-receipt.json"
            receipt_file = root / receipt_path
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["status"] = "passed"
            phase["current_joint_receipt"] = {
                "path": receipt_path,
                "sha256": digest(receipt_bytes),
            }
            self.assertEqual(
                scenario.validate_evidence_matrix(matrix, root)["phases"][0]["status"],
                "passed",
            )

            failed_bytes = json.dumps(dict(report, aggregate="failed")).encode()
            report_file.write_bytes(failed_bytes)
            phase_receipt["evidence_report_sha256"] = digest(failed_bytes)
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["current_joint_receipt"]["sha256"] = digest(receipt_bytes)
            with self.assertRaisesRegex(
                scenario.Blocked, "joint receipt does not bind"
            ):
                scenario.validate_evidence_matrix(matrix, root)

            report["component_outcomes"][0]["outcome"] = "changed"
            changed_report_bytes = json.dumps(report, sort_keys=True).encode()
            report_file.write_bytes(changed_report_bytes)
            phase_receipt["evidence_report_sha256"] = digest(changed_report_bytes)
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["current_joint_receipt"]["sha256"] = digest(receipt_bytes)
            with self.assertRaisesRegex(
                scenario.Blocked, "joint receipt does not bind"
            ):
                scenario.validate_evidence_matrix(matrix, root)

            report["component_outcomes"][0]["outcome"] = "ok"
            report_bytes = json.dumps(report, sort_keys=True).encode()
            report_file.write_bytes(report_bytes)
            phase_receipt["evidence_report_sha256"] = digest(report_bytes)
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["current_joint_receipt"]["sha256"] = digest(receipt_bytes)

            report_file.write_bytes(report_bytes + b" ")
            with self.assertRaisesRegex(scenario.Blocked, "digest mismatch"):
                scenario.validate_evidence_matrix(matrix, root)

            report_file.write_bytes(report_bytes)
            phase_receipt["independent_observations_sha256"] = "not-a-digest"
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["current_joint_receipt"]["sha256"] = digest(receipt_bytes)
            with self.assertRaisesRegex(
                scenario.Blocked, "joint receipt does not bind"
            ):
                scenario.validate_evidence_matrix(matrix, root)

            phase_receipt["independent_observations_sha256"] = "d" * 64
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["current_joint_receipt"]["sha256"] = digest(receipt_bytes)
            with self.assertRaisesRegex(
                scenario.Blocked, "joint receipt does not bind"
            ):
                scenario.validate_evidence_matrix(matrix, root)

            phase_receipt["independent_observations_sha256"] = hashlib.sha256(
                json.dumps(
                    report["independent_observations"],
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            ).hexdigest()
            report["repeat_outcome_sha256"] = ["e" * 64, "e" * 64]
            report_bytes = json.dumps(report, sort_keys=True).encode()
            report_file.write_bytes(report_bytes)
            phase_receipt["evidence_report_sha256"] = digest(report_bytes)
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["current_joint_receipt"]["sha256"] = digest(receipt_bytes)
            with self.assertRaisesRegex(
                scenario.Blocked, "joint receipt does not bind"
            ):
                scenario.validate_evidence_matrix(matrix, root)

            phase_receipt["repeat_outcome_sha256"] = ["bad", "bad"]
            receipt_bytes = json.dumps(phase_receipt, sort_keys=True).encode()
            receipt_file.write_bytes(receipt_bytes)
            phase["current_joint_receipt"]["sha256"] = digest(receipt_bytes)
            with self.assertRaisesRegex(
                scenario.Blocked, "joint receipt does not bind"
            ):
                scenario.validate_evidence_matrix(matrix, root)

    def test_joint_identity_is_bound_by_each_decoded_phase_receipt(self) -> None:
        matrix = json.loads(scenario.EVIDENCE_MATRIX.read_bytes())
        chain = {key: "synthetic-" + key for key in matrix["joint_identity_fields"]}

        def encode(value: object) -> bytes:
            return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()

        def digest(value: object) -> str:
            return hashlib.sha256(encode(value)).hexdigest()

        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)

            def store(name: str, data: object) -> dict[str, str]:
                (root / name).write_bytes(encode(data))
                return {"path": name, "sha256": digest(data)}

            (root / "composition.lock.json").write_bytes(
                (ROOT / "composition.lock.json").read_bytes()
            )
            fixture = store("fixture.json", {"version": "synthetic.v1"})
            source_ref = store("source.json", {"synthetic": True})
            components = {
                name: {"commit": item["commit"], "path": item["path"]}
                for name, item in matrix["components"].items()
            }
            hashes: dict[str, str] = {}
            for row in matrix["phases"]:
                phase = row["phase"]
                row.update(
                    fixtures=[dict(fixture, schema="synthetic.v1")],
                    source_files=[source_ref],
                    prior_evidence=[],
                    status="passed",
                )
                outcomes = {
                    "independent_observations": [{"synthetic": phase}],
                    "component_outcomes": [{"outcome": phase}],
                }
                common = {
                    "repeat_runs": 2,
                    "repeat_outcome_sha256": [digest(outcomes)] * 2,
                }
                report = store(
                    phase + "-report.json",
                    {
                        **common,
                        **outcomes,
                        "schema_version": "runspindle.integration-scenario-report.v1",
                        "lane": phase,
                        "lane_status": "passed",
                        "aggregate": "blocked",
                        "evidence_class": "isolated_integration",
                        "sources": {"components": components},
                    },
                )
                ref = store(
                    phase + ".json",
                    {
                        **common,
                        "schema": "runspindle.composition-phase-receipt.v1",
                        "phase": phase,
                        "composition_lock_sha256": matrix["composition_lock_sha256"],
                        "dependency_component_pins": row["dependency_component_pins"],
                        "fixture_sha256": {fixture["path"]: fixture["sha256"]},
                        "source_sha256": {source_ref["path"]: source_ref["sha256"]},
                        "identity_chain_sha256": digest(chain),
                        "independent_observations_sha256": digest(
                            outcomes["independent_observations"]
                        ),
                        "evidence_report": report["path"],
                        "evidence_report_sha256": report["sha256"],
                    },
                )
                row["current_joint_receipt"] = ref
                hashes[phase] = ref["sha256"]

            joint = {
                "schema": "runspindle.composition-joint-receipt.v1",
                "composition_lock_sha256": matrix["composition_lock_sha256"],
                "phase_receipt_sha256": hashes,
                "identity_chain": chain,
                "identity_chain_sha256": digest(chain),
                "restart_checkpoints": matrix["restart_checkpoints"],
                "independent_observation_sha256": {
                    key: digest(key)
                    for key in matrix["independent_observation_dimensions"]
                },
                "repeat_runs": 2,
                "repeat_outcome_sha256": [digest(hashes)] * 2,
                "deliberately_broken_case_detected": True,
                "teardown": "passed",
            }
            matrix.update(
                joint_run_status="passed", joint_run_receipt=store("joint.json", joint)
            )
            matrix["aggregate"] = scenario.matrix_status(matrix)
            documents = {root / "joint.json"}
            for phase in hashes:
                documents.update(
                    {root / f"{phase}.json", root / f"{phase}-report.json"}
                )
            reads: list[pathlib.Path] = []
            read = pathlib.Path.read_bytes

            def counted(path: pathlib.Path) -> bytes:
                if path in documents or path == ROOT / "composition.lock.json":
                    reads.append(path)
                return read(path)

            with patch.object(pathlib.Path, "read_bytes", counted):
                result = scenario.validate_evidence_matrix(matrix, root)
            self.assertEqual(result["aggregate"], "passed")
            self.assertCountEqual(reads, documents)

            for name, label in (
                ("H01.json", "joint receipt"),
                ("H01-report.json", "phase evidence report"),
                ("joint.json", "joint receipt"),
            ):
                with self.subTest(document=name):
                    path = root / name
                    original = path.read_bytes()
                    path.write_bytes(original + b" ")
                    try:
                        with self.assertRaisesRegex(
                            scenario.Blocked, label + " digest mismatch"
                        ):
                            scenario.validate_evidence_matrix(matrix, root)
                    finally:
                        path.write_bytes(original)

            with self.assertRaisesRegex(
                scenario.Blocked, "contradicts the composition aggregate"
            ):
                scenario.validate_evidence_matrix(
                    dict(matrix, aggregate="blocked"), root
                )
            row = matrix["phases"][0]
            ref = row["current_joint_receipt"]
            ref["identity_chain_sha256"] = digest(chain)
            with self.assertRaisesRegex(
                scenario.Blocked, "lacks a current joint receipt"
            ):
                scenario.validate_evidence_matrix(matrix, root)
            del ref["identity_chain_sha256"]

            # Rebind both files so only the first phase identity disagrees.
            receipt = json.loads((root / ref["path"]).read_bytes())
            for bad in (digest("different chain"), "malformed", None):
                with self.subTest(identity=bad):
                    receipt["identity_chain_sha256"] = bad
                    ref.update(store(ref["path"], receipt))
                    hashes[row["phase"]] = ref["sha256"]
                    joint["repeat_outcome_sha256"] = [digest(hashes)] * 2
                    matrix["joint_run_receipt"] = store("joint.json", joint)
                    reason = (
                        "complete composition matrix"
                        if bad == digest("different chain")
                        else "exact phase evidence"
                    )
                    with self.assertRaisesRegex(scenario.Blocked, reason):
                        scenario.validate_evidence_matrix(matrix, root)

    def test_independent_host_ledger_accepts_exact_identity_and_detects_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            context = host_fixture(root)
            self.assertEqual(scenario.observe_host(root, context)["launch_calls"], 1)
            with database(root, "native-peer.sqlite") as db:
                db.execute(
                    "INSERT INTO calls(action,binding) VALUES(?,?)",
                    ("launch", json.dumps(B)),
                )
            with self.assertRaisesRegex(AssertionError, "dispatch"):
                scenario.observe_host(root, context)

    def test_before_effect_uncertainty_never_becomes_terminal_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            context = host_fixture(root, True)
            self.assertEqual(scenario.observe_host(root, context)["state"], "unknown")
            with database(root, "native-peer.sqlite") as db:
                db.execute(
                    "INSERT INTO sessions VALUES(?,?)",
                    (
                        B["operation_id"],
                        json.dumps(
                            {
                                "binding": B,
                                "native_session_id": "fabricated",
                                "sequence": 1,
                            }
                        ),
                    ),
                )
            with self.assertRaises(AssertionError):
                scenario.observe_host(root, context)

    def test_session_rebinding_and_dropped_cancellation_are_detected(self):
        for field in ("native_session_id", "cancellation"):
            with tempfile.TemporaryDirectory() as directory:
                root = pathlib.Path(directory)
                context = host_fixture(root)
                if field == "cancellation":
                    context["terminal_race"]["core"][field] = "None"
                else:
                    with database(root, "native-peer.sqlite") as db:
                        db.execute(
                            "UPDATE sessions SET observation=?",
                            (
                                json.dumps(
                                    {
                                        "binding": B,
                                        "native_session_id": "rebound",
                                        "sequence": 2,
                                        "terminal": "Completed",
                                        "observed_at_ms": 101,
                                    }
                                ),
                            ),
                        )
                with self.assertRaises(AssertionError):
                    scenario.observe_host(root, context)

    def test_race_receipt_must_keep_its_durable_key_and_observation(self) -> None:
        for column, value in (
            ("operation", "other-operation"),
            ("sequence", 3),
            ("observed_at_ms", 102),
        ):
            with (
                self.subTest(column=column),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = pathlib.Path(directory)
                context = host_fixture(root)
                with database(root, "native-peer.sqlite") as db:
                    if column == "operation":
                        db.execute(
                            "UPDATE sessions SET operation=? WHERE operation='race-operation'",
                            (value,),
                        )
                    else:
                        db.execute(
                            "UPDATE sessions SET observation=json_set(observation, ?, ?) WHERE operation='race-operation'",
                            ("$." + column, value),
                        )
                with self.assertRaisesRegex(AssertionError, "independent receipt"):
                    scenario.observe_host(root, context)

    def test_race_barrier_must_return_durable_host_snapshot_and_use_exact_pin(
        self,
    ) -> None:
        for mutation in ("held_and_returned", "release"):
            with (
                self.subTest(mutation=mutation),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = pathlib.Path(directory)
                context = host_fixture(root)
                baseline = scenario.observe_host(root, context)
                self.assertTrue(baseline["race_peer_receipt_and_host_barrier_match"])
                if mutation == "held_and_returned":
                    for prefix in ("reconcile-ready", "reconcile-returned"):
                        path = root / (prefix + "-race-operation.json")
                        data = json.loads(path.read_text())
                        data["binding"]["host_id"] = "alternate-host"
                        path.write_text(json.dumps(data))
                else:
                    path = root / "reconcile-release-race-operation.json"
                    data = json.loads(path.read_text())
                    data["lease_epoch"] += 1
                    path.write_text(json.dumps(data))
                with self.assertRaisesRegex(AssertionError, "terminal barrier"):
                    scenario.observe_host(root, context)

    def test_race_core_cannot_change_terminal_observation_or_reorder_history(
        self,
    ) -> None:
        for mutation in ("core_binding", "core_sequence", "empty_history", "reorder"):
            with (
                self.subTest(mutation=mutation),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = pathlib.Path(directory)
                context = host_fixture(root)
                race = context["terminal_race"]
                if mutation == "core_binding":
                    race["core"]["binding"] = dict(
                        race["core"]["binding"], lease_epoch=2
                    )
                elif mutation == "core_sequence":
                    race["core"]["last_sequence"] += 1
                elif mutation == "empty_history":
                    race["completed_events"] = []
                else:
                    race["completed_events"] = [9]
                with self.assertRaisesRegex(AssertionError, "core lost|terminal reply"):
                    scenario.observe_host(root, context)

    def test_race_rejects_reordered_discovery_and_unknown_peer_actions(self) -> None:
        for mutation in ("reorder", "unknown_action"):
            with (
                self.subTest(mutation=mutation),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = pathlib.Path(directory)
                context = host_fixture(root)
                with database(root, "native-peer.sqlite") as db:
                    if mutation == "reorder":
                        db.execute(
                            "UPDATE calls SET action=CASE action WHEN 'launch' THEN 'discover' ELSE 'launch' END WHERE id IN (4,5)"
                        )
                    else:
                        db.execute(
                            "INSERT INTO calls(action,binding) VALUES(?,?)",
                            ("unrecognized", json.dumps(B)),
                        )
                with self.assertRaisesRegex(
                    AssertionError, "dispatch|unexpected native peer action"
                ):
                    scenario.observe_host(root, context)

    def test_delivery_ledger_rejects_skipped_validation_changed_bytes_and_fabricated_receipts(
        self,
    ):
        mutations = [
            "DELETE FROM validations",
            "UPDATE artifacts SET bytes=x'00'",
            "DELETE FROM receipts",
            "UPDATE outbox SET conflict=0",
        ]
        for sql in mutations:
            with tempfile.TemporaryDirectory() as directory:
                root = pathlib.Path(directory)
                context = delivery_fixture(root)
                self.assertEqual(
                    scenario.observe_delivery(root, context)["send_calls"], 1
                )
                target = (
                    "destination.sqlite"
                    if sql == "DELETE FROM receipts"
                    else "core.sqlite"
                )
                with database(root, target) as db:
                    db.execute(sql)
                with self.assertRaises(AssertionError):
                    scenario.observe_delivery(root, context)

    def test_delivery_observer_rejects_same_size_byte_substitution(self) -> None:
        cases = (
            (
                "accepted artifact",
                True,
                "core.sqlite",
                "UPDATE artifacts SET bytes=?",
                "changed accepted bytes",
            ),
            (
                "destination readback",
                False,
                "destination.sqlite",
                "UPDATE receipts SET bytes=?",
                "destination bytes/receipt differ from acceptance",
            ),
        )
        for label, before, ledger, sql, message in cases:
            with (
                self.subTest(boundary=label),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = pathlib.Path(directory)
                context = delivery_fixture(root, before)
                baseline = scenario.observe_delivery(root, context)
                self.assertEqual(baseline["send_calls"], 0 if before else 1)
                with database(root, ledger) as db:
                    table = "artifacts" if ledger == "core.sqlite" else "receipts"
                    column = "bytes"
                    original = db.execute(f"SELECT {column} FROM {table}").fetchone()[0]
                    altered = bytes([original[0] ^ 1]) + original[1:]
                    self.assertEqual(len(altered), len(original))
                    self.assertNotEqual(
                        hashlib.sha256(altered).digest(),
                        hashlib.sha256(original).digest(),
                    )
                    db.execute(sql, (altered,))

                with self.assertRaisesRegex(AssertionError, message):
                    scenario.observe_delivery(root, context)

                with database(root, "destination.sqlite") as db:
                    actions = [r[0] for r in db.execute("SELECT action FROM calls")]
                    receipt_count = db.execute(
                        "SELECT count(*) FROM receipts"
                    ).fetchone()[0]
                self.assertEqual(actions.count("send"), 0 if before else 1)
                self.assertEqual(receipt_count, 0 if before else 1)

    def test_reserved_before_send_is_unknown_without_delivery_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            context = delivery_fixture(root, True)
            self.assertEqual(scenario.observe_delivery(root, context)["send_calls"], 0)

    def test_delivery_requires_retained_links_and_exact_operation_keys(self) -> None:
        for ledger, sql in (
            ("core.sqlite", "UPDATE artifacts SET identity='unbound'"),
            ("core.sqlite", "UPDATE validations SET identity='unbound'"),
            ("core.sqlite", "UPDATE validations SET artifact_identity='other'"),
            ("core.sqlite", "UPDATE acceptances SET identity='unbound'"),
            ("core.sqlite", "UPDATE acceptances SET artifact_identity='other'"),
            ("core.sqlite", "UPDATE outbox SET operation='other'"),
            ("destination.sqlite", "UPDATE receipts SET operation='other'"),
        ):
            with self.subTest(sql=sql), tempfile.TemporaryDirectory() as directory:
                root = pathlib.Path(directory)
                context = delivery_fixture(root)
                with closing(sqlite3.connect(root / ledger)) as db, db:
                    db.execute(sql)
                with self.assertRaises(AssertionError):
                    scenario.observe_delivery(root, context)

    def test_delivery_requires_readback_without_unexpected_peer_calls(self) -> None:
        for before, sql in (
            (True, "DELETE FROM calls"),
            (True, "UPDATE calls SET action='other'"),
            (
                False,
                "INSERT INTO calls(action,request) SELECT 'other',request FROM calls LIMIT 1",
            ),
        ):
            with self.subTest(sql=sql), tempfile.TemporaryDirectory() as directory:
                root = pathlib.Path(directory)
                context = delivery_fixture(root, before)
                with closing(sqlite3.connect(root / "destination.sqlite")) as db, db:
                    db.execute(sql)
                with self.assertRaises(AssertionError):
                    scenario.observe_delivery(root, context)

    def test_observer_cannot_mutate_existing_ledger_or_create_missing_database(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            delivery_fixture(root)
            with self.assertRaisesRegex(AssertionError, "readback failed"):
                scenario.records(root, "core.sqlite", "DELETE FROM acceptances")
            self.assertEqual(
                len(
                    scenario.records(
                        root, "core.sqlite", "SELECT record FROM acceptances"
                    )
                ),
                1,
            )
            with self.assertRaisesRegex(AssertionError, "missing independent ledger"):
                scenario.records(root, "missing.sqlite", "SELECT 1")
            self.assertFalse((root / "missing.sqlite").exists())

    def test_source_loading_ignores_untracked_bytecode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "module.py"
            path.write_text("VALUE='evil'\n")
            metadata = path.stat()
            py_compile.compile(str(path), doraise=True)
            path.write_text("VALUE='safe'\n")
            os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
            self.assertEqual(
                scenario.load_exact(path, "verified_integration_fixture").VALUE, "safe"
            )


if __name__ == "__main__":
    unittest.main()
