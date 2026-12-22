#!/usr/bin/env python3
"""Pinned H02/H07 with composition-owned direct ledger observations; system stays blocked."""

import argparse
import contextlib
import datetime
import hashlib
import json
import pathlib
import re
import sqlite3
import subprocess
import sys
import types
from collections.abc import Sequence
from typing import Any, cast

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "specs/runtime-integration-scenarios-v1.json"
EVIDENCE_MATRIX = ROOT / "specs/composition-evidence-matrix-v1.json"
PHASE_ISSUES = {
    "H01": 158,
    "H02": 155,
    "H03": 161,
    "H04": 153,
    "H05": 160,
    "H06": 152,
    "H07": 159,
    "H08": 154,
    "H09": 151,
    "H10": 156,
    "H11": 157,
    "H12": 162,
}
PHASE_STATUSES = {"passed", "failed", "blocked", "not_run"}
GATES = {
    "native_wire": "blocked",
    "Tether_source_and_transport": "blocked",
    "browser_fencing": "not_run",
    "provider_live": "not_run",
    "console_projection": "not_run",
    "full_workflow_acceptance": "blocked",
    "live_acceptance": "not_run",
}
LANES = {
    "H02": {"real": ["core", "host_library", "Temporal"], "scripted": ["native_peer"]},
    "H07": {
        "real": ["core_acceptance_store", "core_outbox", "Temporal"],
        "scripted": ["destination_transport"],
    },
}


class Blocked(RuntimeError):
    pass


def check(value: Any, message: str) -> None:
    if not value:
        raise AssertionError(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_manifest(value):
    expected = {
        "version": "runspindle.integration-scenarios.v1",
        "contract": "runspindle.integration.v1",
        "seed": 17,
        "repeat_runs": 2,
        "lanes": LANES,
        "required_system_gates": GATES,
    }
    if (
        value != expected
        or type(value.get("seed")) is not int
        or type(value.get("repeat_runs")) is not int
    ):
        raise Blocked("unsupported or changed scenario contract/boundaries")
    return value


def matrix_status(matrix: dict[str, Any]) -> str:
    rows = matrix.get("phases", [])
    joint_status = matrix.get("joint_run_status")
    joint_receipt = matrix.get("joint_run_receipt")
    statuses = {row.get("phase"): row.get("status") for row in rows}
    if joint_status == "failed" or any(
        status == "failed" for status in statuses.values()
    ):
        return "failed"
    if set(statuses) != set(PHASE_ISSUES) or any(
        statuses.get(phase) != "passed" for phase in PHASE_ISSUES
    ):
        return "blocked"
    return (
        "passed"
        if joint_status == "passed" and joint_receipt is not None
        else "blocked"
    )


def aggregate(lane: str | None, inventory_status: str = "blocked") -> str:
    # An isolated lane cannot establish system acceptance.
    if lane == "failed" or inventory_status == "failed":
        return "failed"
    return "blocked"


def validate_evidence_matrix(
    value: object, root: pathlib.Path = ROOT
) -> dict[str, Any]:
    lock_path = root / "composition.lock.json"
    lock_bytes = lock_path.read_bytes()
    lock = json.loads(lock_bytes)
    expected_components = {
        row["component"]: {
            "repository": row["repository"],
            "path": row["path"],
            "commit": row["commit"],
        }
        for row in lock["components"]
    }
    if (
        type(value) is not dict
        or value.get("schema") != "runspindle.composition-evidence-matrix.v1"
        or value.get("contract") != "runspindle.integration.v1"
        or value.get("composition_lock_sha256") != sha(lock_bytes)
        or value.get("components") != expected_components
        or value.get("phase_order") != list(PHASE_ISSUES)
        or type(value.get("phases")) is not list
        or len(value["phases"]) != len(PHASE_ISSUES)
        or value.get("joint_identity_fields")
        != [
            "task_id",
            "task_revision",
            "session_id",
            "attempt_id",
            "artifact_id",
            "artifact_revision",
            "artifact_sha256",
            "trace_id",
        ]
        or value.get("restart_checkpoints")
        != [
            "after_ingress_before_ack",
            "after_native_start_ack_loss",
            "after_uncertain_external_effect",
            "after_artifact_acceptance_before_delivery",
            "after_feedback_materialization",
            "after_candidate_load_before_registry_ack",
            "after_upgrade_before_readiness",
            "before_teardown",
        ]
        or value.get("independent_observation_dimensions")
        != [
            "permitted_writes",
            "forbidden_effects",
            "unknown_vs_completed",
            "identity_continuity",
            "teardown",
        ]
    ):
        raise Blocked("composition evidence matrix identity or phase inventory changed")

    def bound_files(files: object, label: str) -> dict[str, dict[str, str | bytes]]:
        if type(files) is not list:
            raise Blocked("invalid " + label + " inventory")
        bound = {}
        for entry in files:
            if type(entry) is not dict or set(entry) - {"path", "schema", "sha256"}:
                raise Blocked("invalid " + label + " entry")
            relative = entry.get("path")
            if (
                type(relative) is not str
                or pathlib.PurePosixPath(relative).is_absolute()
                or ".." in pathlib.PurePosixPath(relative).parts
            ):
                raise Blocked("unsafe " + label + " path")
            path = root / relative
            try:
                resolved = path.resolve(strict=True)
            except OSError as error:
                raise Blocked(label + " is unavailable") from error
            if (
                path.is_symlink()
                or root.resolve() not in resolved.parents
                or not resolved.is_file()
            ):
                raise Blocked(label + " digest mismatch")
            if relative in bound:
                raise Blocked("duplicate " + label + " binding")
            data = resolved.read_bytes()
            if entry.get("sha256") != sha(data):
                raise Blocked(label + " digest mismatch")
            bound[relative] = dict(entry, verified_bytes=data)
        return bound

    lock_pins = {name: item["commit"] for name, item in expected_components.items()}
    seen = set()
    phase_identity_digests = {}
    for row in value["phases"]:
        if type(row) is not dict:
            raise Blocked("invalid composition phase row")
        phase = row.get("phase")
        if (
            phase not in PHASE_ISSUES
            or phase in seen
            or row.get("issue") != PHASE_ISSUES[phase]
            or row.get("status") not in PHASE_STATUSES
        ):
            raise Blocked("invalid or duplicate composition phase")
        seen.add(phase)
        dependencies = row.get("required_real_pinned_components")
        pins = row.get("dependency_component_pins")
        if (
            type(dependencies) is not list
            or not dependencies
            or any(name not in expected_components for name in dependencies)
            or pins
            != {name: expected_components[name]["commit"] for name in dependencies}
        ):
            raise Blocked("phase dependency pins do not match composition lock")
        if (
            type(row.get("required_scripted_or_simulated_adapters")) is not list
            or not row["required_scripted_or_simulated_adapters"]
        ):
            raise Blocked("phase adapter boundary is missing")
        fixtures = bound_files(row.get("fixtures"), "fixture")
        sources = bound_files(row.get("source_files"), "source")
        if not fixtures or not sources:
            raise Blocked("phase fixture or source binding is empty")
        for fixture_path, entry in fixtures.items():
            manifest = json.loads(entry["verified_bytes"])
            if (
                fixture_path
                in {
                    "scenarios/host-session-freshness-v1.json",
                    "scenarios/platform-fleet-freshness-v1.json",
                }
                and manifest.get("components") != lock_pins
            ):
                raise Blocked("freshness fixture pins differ from composition lock")
            if fixture_path == "scenarios/h09-passive-candidates-v1.json" and (
                manifest.get("composition_pins") != lock_pins
            ):
                raise Blocked("passive fixture pins differ from composition lock")
            if fixture_path == "scenarios/console-freshness-v1.json" and (
                manifest.get("console_commit") != lock_pins["console"]
            ):
                raise Blocked("Console fixture pin differs from composition lock")
            if fixture_path.startswith("scenarios/browser-") and (
                manifest.get("browser_commit") != lock_pins["browser"]
            ):
                raise Blocked("Browser fixture pin differs from composition lock")
            schema = (
                manifest.get("version")
                or manifest.get("schema_version")
                or manifest.get("contract")
                or "schema-bound-by-sha256"
            )
            if entry.get("schema") != schema:
                raise Blocked("fixture schema does not match its bytes")
        for entry in row.get("prior_evidence", []):
            prior_path = entry.get("path") if type(entry) is dict else None
            if type(prior_path) is str:
                prior = pathlib.PurePosixPath(prior_path)
                prior_file = root / prior_path
            else:
                prior = pathlib.PurePosixPath("/")
                prior_file = root
            if (
                type(entry) is not dict
                or entry.get("evidence_role") != "historical_or_component_only"
                or prior.is_absolute()
                or ".." in prior.parts
                or prior_file.is_symlink()
                or root.resolve() not in prior_file.resolve().parents
                or not prior_file.is_file()
                or entry.get("sha256") != sha(prior_file.read_bytes())
            ):
                raise Blocked("invalid prior-evidence reference")
        receipt = row.get("current_joint_receipt")
        if row["status"] == "passed":
            if type(receipt) is not dict or set(receipt) != {"path", "sha256"}:
                raise Blocked("passed phase lacks a current joint receipt")
            relative = receipt.get("path")
            receipt_files = bound_files(
                [{"path": relative, "sha256": receipt.get("sha256")}],
                "joint receipt",
            )
            evidence = json.loads(receipt_files[cast(str, relative)]["verified_bytes"])
            if type(evidence) is not dict:
                raise Blocked("joint receipt is not an object")
            expected_source = {name: entry["sha256"] for name, entry in sources.items()}
            expected_fixture = {
                name: entry["sha256"] for name, entry in fixtures.items()
            }
            repeat_hashes = evidence.get("repeat_outcome_sha256")
            identity_digest = evidence.get("identity_chain_sha256")
            observation_digest = evidence.get("independent_observations_sha256")
            report_path = evidence.get("evidence_report")
            report_digest = evidence.get("evidence_report_sha256")
            report_files = bound_files(
                [{"path": report_path, "sha256": report_digest}],
                "phase evidence report",
            )
            report = json.loads(report_files[cast(str, report_path)]["verified_bytes"])
            if type(report) is not dict:
                raise Blocked("phase evidence report is not an object")
            report_sources = report.get("sources")
            report_components = (
                report_sources.get("components")
                if type(report_sources) is dict
                else None
            )
            report_observations = report.get("independent_observations")
            report_component_outcomes = report.get("component_outcomes")
            report_repeat_hashes = report.get("repeat_outcome_sha256")
            report_observation_digest = (
                sha(
                    json.dumps(
                        report_observations,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                )
                if type(report_observations) in (list, dict)
                else None
            )
            report_outcome_digest = (
                sha(
                    json.dumps(
                        {
                            "independent_observations": report_observations,
                            "component_outcomes": report_component_outcomes,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                )
                if type(report_observations) in (list, dict)
                and report_observations
                and type(report_component_outcomes) in (list, dict)
                and report_component_outcomes
                else None
            )
            if (
                evidence.get("schema") != "runspindle.composition-phase-receipt.v1"
                or evidence.get("phase") != phase
                or evidence.get("composition_lock_sha256")
                != value["composition_lock_sha256"]
                or evidence.get("dependency_component_pins") != pins
                or evidence.get("source_sha256") != expected_source
                or evidence.get("fixture_sha256") != expected_fixture
                or evidence.get("repeat_runs") != 2
                or type(repeat_hashes) is not list
                or len(repeat_hashes) != 2
                or repeat_hashes[0] != repeat_hashes[1]
                or any(
                    type(digest) is not str
                    or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                    for digest in repeat_hashes
                )
                or type(identity_digest) is not str
                or re.fullmatch(r"[0-9a-f]{64}", identity_digest) is None
                or type(observation_digest) is not str
                or re.fullmatch(r"[0-9a-f]{64}", observation_digest) is None
                or observation_digest != report_observation_digest
                or report.get("schema_version")
                != "runspindle.integration-scenario-report.v1"
                or report.get("lane") != phase
                or report.get("lane_status") != "passed"
                or report.get("evidence_class") != "isolated_integration"
                or report.get("repeat_runs") != 2
                or report_repeat_hashes != repeat_hashes
                or report_outcome_digest is None
                or repeat_hashes[0] != report_outcome_digest
                or report.get("aggregate") not in {"blocked", "passed"}
                or report_components
                != {
                    name: {"commit": item["commit"], "path": item["path"]}
                    for name, item in expected_components.items()
                }
            ):
                raise Blocked("joint receipt does not bind the exact phase evidence")
            phase_identity_digests[phase] = identity_digest
        elif receipt is not None:
            raise Blocked("non-passing phase cannot carry a passing joint receipt")

    if seen != set(PHASE_ISSUES):
        raise Blocked("composition matrix phase set is inconsistent")
    joint_status = value.get("joint_run_status")
    joint_receipt = value.get("joint_run_receipt")
    if joint_status not in {"not_run", "blocked", "failed", "passed"}:
        raise Blocked("invalid joint composition run status")
    if joint_status == "passed":
        if any(row["status"] != "passed" for row in value["phases"]):
            raise Blocked("joint run cannot pass while an H01-H12 phase is incomplete")
        if type(joint_receipt) is not dict or set(joint_receipt) != {"path", "sha256"}:
            raise Blocked("passing joint run lacks an exact receipt")
        joint_path = joint_receipt["path"]
        joint_files = bound_files(
            [{"path": joint_path, "sha256": joint_receipt["sha256"]}], "joint receipt"
        )
        evidence = json.loads(joint_files[joint_path]["verified_bytes"])
        if type(evidence) is not dict:
            raise Blocked("joint composition receipt is not an object")
        phase_receipt_hashes = {
            row["phase"]: row["current_joint_receipt"]["sha256"]
            for row in value["phases"]
            if row["status"] == "passed"
        }
        identity_chain = evidence.get("identity_chain")
        if (
            type(identity_chain) is not dict
            or set(identity_chain) != set(value["joint_identity_fields"])
            or any(
                type(item) is not str or not item for item in identity_chain.values()
            )
        ):
            raise Blocked("joint receipt lacks one complete identity chain")
        checkpoints = evidence.get("restart_checkpoints")
        observation_digests = evidence.get("independent_observation_sha256")
        if (
            type(checkpoints) is not list
            or len(checkpoints) != len(value["restart_checkpoints"])
            or set(checkpoints) != set(value["restart_checkpoints"])
            or type(observation_digests) is not dict
            or set(observation_digests)
            != set(value["independent_observation_dimensions"])
            or any(
                type(digest) is not str or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                for digest in observation_digests.values()
            )
        ):
            raise Blocked(
                "joint receipt lacks complete restart or observation evidence"
            )
        if (
            evidence.get("schema") != "runspindle.composition-joint-receipt.v1"
            or evidence.get("composition_lock_sha256")
            != value["composition_lock_sha256"]
            or evidence.get("phase_receipt_sha256") != phase_receipt_hashes
            or evidence.get("repeat_runs") != 2
            or type(evidence.get("repeat_outcome_sha256")) is not list
            or len(evidence["repeat_outcome_sha256"]) != 2
            or evidence["repeat_outcome_sha256"][0]
            != evidence["repeat_outcome_sha256"][1]
            or any(
                type(digest) is not str or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                for digest in evidence["repeat_outcome_sha256"]
            )
            or evidence.get("identity_chain_sha256")
            != sha(
                json.dumps(
                    identity_chain, sort_keys=True, separators=(",", ":")
                ).encode()
            )
            or any(
                phase_identity_digests[row["phase"]]
                != evidence["identity_chain_sha256"]
                for row in value["phases"]
            )
            or evidence.get("deliberately_broken_case_detected") is not True
            or evidence.get("teardown") != "passed"
        ):
            raise Blocked("joint receipt does not bind the complete composition matrix")
    elif joint_receipt is not None:
        raise Blocked("non-passing joint run cannot carry a passing receipt")
    if value.get("aggregate") != matrix_status(value):
        raise Blocked("joint status contradicts the composition aggregate")
    return value


def load_evidence_matrix(root: pathlib.Path = ROOT) -> dict[str, Any]:
    return validate_evidence_matrix(
        json.loads((root / EVIDENCE_MATRIX.relative_to(ROOT)).read_bytes()),
        root,
    )


def evidence_matrix_summary(root: pathlib.Path = ROOT) -> dict[str, Any]:
    data = (root / EVIDENCE_MATRIX.relative_to(ROOT)).read_bytes()
    matrix = validate_evidence_matrix(json.loads(data), root)
    return {
        "path": "specs/composition-evidence-matrix-v1.json",
        "sha256": sha(data),
        "aggregate": matrix_status(matrix),
        "phases": {row["phase"]: row["status"] for row in matrix["phases"]},
        "joint_run_status": matrix["joint_run_status"],
    }


def git(directory: pathlib.Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=directory, text=True, timeout=30
    ).strip()


def inventory(root: pathlib.Path = ROOT) -> dict[str, Any]:
    lock = json.loads((root / "composition.lock.json").read_text())
    components = {}
    for item in lock["components"]:
        path = root / item["path"]
        name = item["component"]
        if not (path / "component.json").is_file():
            raise Blocked("missing component: " + name)
        head = git(path, "rev-parse", "HEAD")
        if head != item["commit"] or git(
            path, "status", "--porcelain", "--untracked-files=normal"
        ):
            raise Blocked("component source differs from composition pin: " + name)
        if not git(root, "ls-files", "--stage", "--", item["path"]).startswith(
            "160000 " + head + " 0\t"
        ):
            raise Blocked("gitlink/lock mismatch: " + name)
        extras = git(
            path, "ls-files", "--others", "--", "src", "tools", "build.rs", ".cargo"
        ).splitlines()
        if any(p.endswith((".rs", ".py")) or p.startswith(".cargo/") for p in extras):
            raise Blocked("untracked executable source in component: " + name)
        components[name] = {"commit": head, "path": item["path"]}
    core = root / components["core"]["path"]
    host = components["host"]["commit"]
    cargo = (core / "Cargo.toml").read_text()
    lock_bytes = (core / "Cargo.lock").read_text()
    if not re.search(r'runspindle-host\s*=\s*\{[^\n]*rev\s*=\s*"' + host + '"', cargo):
        raise Blocked("core host dependency does not match composition host pin")
    if "?rev=" + host + "#" + host not in lock_bytes:
        raise Blocked("Cargo.lock host dependency differs from composition pin")
    return {
        "components": components,
        "composition_head": git(root, "rev-parse", "HEAD"),
        "contract": "runspindle.integration.v1",
    }


def load_exact(path, name):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def load_component(core, relative, name):
    expected = subprocess.check_output(
        ["git", "show", "HEAD:" + relative], cwd=core, timeout=30
    )
    if (core / relative).read_bytes() != expected:
        raise Blocked("component helper source changed: " + relative)
    return load_exact(core / relative, name)


def records(directory: pathlib.Path, database: str, sql: str) -> list[tuple[Any, ...]]:
    path = directory / database
    check(
        path.is_file(),
        "missing independent ledger: "
        + database
        + "; available="
        + ",".join(p.name for p in directory.iterdir()),
    )
    try:
        # WAL readers need writable coordination files across the Docker bind
        # mount. mode=rw forbids creating a missing DB; query_only forbids data writes.
        with contextlib.closing(
            sqlite3.connect("file:" + str(path) + "?mode=rw", uri=True)
        ) as db:
            db.execute("PRAGMA query_only=ON")
            return db.execute(sql).fetchall()
    except sqlite3.Error as error:
        raise AssertionError(
            database + " independent readback failed: " + str(error)
        ) from error


def observe_host(directory, context):
    request = context["request"]
    binding = request["admission"]
    keys = (
        "task_id",
        "revision",
        "operation_id",
        "policy_revision",
        "host_id",
        "workspace_id",
        "lease_epoch",
    )
    binding = {k: binding[k] for k in keys}
    state = json.loads(
        records(directory, "host.sqlite", "SELECT state FROM host_state WHERE id=1")[0][
            0
        ]
    )
    snapshot = state["entries"][binding["operation_id"]]
    check(snapshot["binding"] == binding, "host operation rebound")
    calls = [
        (action, json.loads(b))
        for action, b in records(
            directory,
            "native-peer.sqlite",
            "SELECT action,binding FROM calls ORDER BY id",
        )
    ]
    selected = [action for action, b in calls if b == binding]
    check(selected.count("launch") == 1, "duplicate/missing host dispatch")
    check(
        all(action in {"launch", "discover", "cancel"} for action, _ in calls),
        "unexpected native peer action",
    )
    sessions = {
        operation: json.loads(observation)
        for operation, observation in records(
            directory,
            "native-peer.sqlite",
            "SELECT operation,observation FROM sessions",
        )
    }
    if context["before"]:
        check(
            all(b == binding for _, b in calls) and not sessions,
            "unexpected effect at before-dispatch boundary",
        )
        check(
            snapshot["execution"] == "Unknown"
            and snapshot["native_session_id"] is None
            and snapshot["last_sequence"] == 0
            and snapshot["observed_at_ms"] is None,
            "before-effect uncertainty fabricated native success",
        )
        check(
            selected[0] == "launch"
            and "discover" in selected
            and "cancel" not in selected,
            "before-effect intent retried or not reconciled",
        )
        return {
            "boundary": "before_peer_effect",
            "launch_calls": 1,
            "native_receipts": 0,
            "state": "unknown",
        }
    receipt = sessions.get(binding["operation_id"], {})
    check(
        receipt.get("binding") == binding
        and receipt.get("terminal") == "Completed"
        and receipt.get("observed_at_ms") == snapshot.get("observed_at_ms"),
        "native outcome/time not observed from peer",
    )
    check(
        snapshot["native_session_id"] == receipt["native_session_id"]
        and snapshot["last_sequence"] == receipt["sequence"]
        and snapshot["last_sequence"] >= 2,
        "native identity/sequence mismatch",
    )
    check(
        snapshot["execution"] == {"Terminal": "Completed"}
        and snapshot["cancellation"] == "ObservedTerminal",
        "native completion/cancel state mismatch",
    )
    check(
        selected.count("cancel") == 1
        and "discover" in selected
        and selected.index("launch")
        < selected.index("discover")
        < selected.index("cancel"),
        "host effect count/order mismatch",
    )
    race = context["terminal_race"]
    race_binding = {k: race["request"]["admission"][k] for k in keys}
    native = state["entries"][race_binding["operation_id"]]
    check(
        all(b in (binding, race_binding) for _, b in calls),
        "unexpected host target/effect",
    )
    race_receipt = sessions.get(race_binding["operation_id"], {})
    check(
        len(sessions) == 2
        and race_receipt.get("binding") == race_binding
        and race_receipt.get("terminal") == "Completed"
        and race_receipt["native_session_id"] == native["native_session_id"]
        and race_receipt["sequence"] == native["last_sequence"]
        and race_receipt["sequence"] >= 2
        and race_receipt["observed_at_ms"] == native["observed_at_ms"],
        "race outcome/session lacks matching independent receipt",
    )
    race_calls = [action for action, b in calls if b == race_binding]
    check(
        race_calls.count("launch") == 1
        and race_calls[0] == "launch"
        and "discover" in race_calls,
        "race operation did not reconcile exactly one dispatch",
    )
    held = json.loads(
        (
            directory / ("reconcile-ready-" + race_binding["operation_id"] + ".json")
        ).read_text()
    )
    returned = json.loads(
        (
            directory / ("reconcile-returned-" + race_binding["operation_id"] + ".json")
        ).read_text()
    )
    released = json.loads(
        (
            directory / ("reconcile-release-" + race_binding["operation_id"] + ".json")
        ).read_text()
    )
    check(
        held == returned == native
        and released == race_binding
        and native["binding"] == race_binding
        and native["execution"] == {"Terminal": "Completed"}
        and native["cancellation"] == "None"
        and native["cancel_dispatched"] is False,
        "terminal barrier fabricated host observation",
    )
    check(
        race["core"] == dict(native, cancellation="ObservedTerminal"),
        "core lost accepted cancellation or changed native outcome",
    )
    check(
        race["accepted_events"]
        and race["completed_events"]
        and max(race["completed_events"]) > max(race["accepted_events"]),
        "terminal reply was not after cancel acceptance",
    )
    check(
        "cancel" not in race_calls,
        "late cancellation effect after observed completion",
    )
    return {
        "boundary": "after_peer_effect",
        "launch_calls": 1,
        "cancel_calls": 1,
        "native_receipts": 1,
        "identity_preserved": True,
        "cancel_completion_race": "preserved",
        "race_peer_receipt_and_host_barrier_match": True,
    }


def _compact_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def observe_delivery(directory, context):
    request = context["request"]
    accepted = request["accepted"]
    validation = accepted["validation"]
    reference = validation["artifact"]
    operation = request["delivery_operation_id"]
    # Match the pinned Core SQLite key layouts independently of the stored JSON.
    binding = {
        field: reference["binding"][field]
        for field in (
            "task_id",
            "revision",
            "operation_id",
            "policy_revision",
            "host_id",
            "workspace_id",
            "lease_epoch",
        )
    }
    exact_ref = dict(
        binding=binding,
        artifact_id=reference["artifact_id"],
        artifact_revision=reference["artifact_revision"],
        sha256=reference["sha256"],
    )
    artifact_key = _compact_json(
        [binding, exact_ref["artifact_id"], exact_ref["artifact_revision"]]
    )
    validation_key = _compact_json(
        [exact_ref, validation["validator_revision"], validation["policy_revision"]]
    )
    acceptance_key = _compact_json([binding["task_id"], binding["revision"]])
    artifacts = records(
        directory, "core.sqlite", "SELECT identity,reference,bytes FROM artifacts"
    )
    validations = records(
        directory,
        "core.sqlite",
        "SELECT identity,artifact_identity,record FROM validations",
    )
    acceptances = records(
        directory,
        "core.sqlite",
        "SELECT identity,artifact_identity,record FROM acceptances",
    )
    check(
        len(artifacts) == len(validations) == len(acceptances) == 1,
        "missing/extra durable artifact evidence",
    )
    retained_key, stored_ref, data = artifacts[0]
    check(
        retained_key == artifact_key
        and json.loads(stored_ref) == reference
        and len(data) <= 1048576
        and sha(data) == reference["sha256"],
        "changed accepted bytes",
    )
    check(
        validations[0][:2] == (validation_key, artifact_key)
        and json.loads(validations[0][2]) == validation
        and validation["passed"] is True
        and validation["policy_revision"] == reference["binding"]["policy_revision"],
        "validation skipped or rebound",
    )
    check(
        acceptances[0][:2] == (acceptance_key, artifact_key)
        and json.loads(acceptances[0][2]) == accepted
        and not (directory / "artifact.bin").exists(),
        "acceptance changed or generation input retained",
    )
    rows = records(
        directory,
        "core.sqlite",
        "SELECT operation,request,state,receipt,conflict FROM outbox",
    )
    check(
        len(rows) == 1
        and rows[0][0] == operation
        and json.loads(rows[0][1]) == request,
        "delivery reservation rebound",
    )
    calls = [
        (action, json.loads(r))
        for action, r in records(
            directory,
            "destination.sqlite",
            "SELECT action,request FROM calls ORDER BY id",
        )
    ]
    check(
        all(r == request for _, r in calls), "destination transport authority changed"
    )
    receipts = records(
        directory, "destination.sqlite", "SELECT operation,receipt,bytes FROM receipts"
    )
    actions = [action for action, _ in calls]
    _, _, state, stored_receipt, conflict = rows[0]
    if context["before"]:
        check(
            actions
            and all(action == "lookup" for action in actions)
            and not receipts
            and state == "unknown"
            and stored_receipt is None
            and conflict == 0,
            "uncertain reservation resent or receipt fabricated",
        )
        return {
            "boundary": "reservation_before_send",
            "send_calls": 0,
            "receipt_count": 0,
            "state": "unknown",
            "accepted_sha256": sha(data),
        }
    check(
        len(receipts) == 1
        and len(actions) > 1
        and actions[0] == "send"
        and all(action == "lookup" for action in actions[1:]),
        "delivery count/order mismatch",
    )
    receipt_operation, receipt, delivered = receipts[0]
    receipt = json.loads(receipt)
    check(
        receipt_operation == operation
        and receipt
        == {"request": request, "receipt_id": "receipt-" + sha(operation.encode())}
        and delivered == data
        and sha(delivered) == reference["sha256"],
        "destination bytes/receipt differ from acceptance",
    )
    check(
        state == "delivered"
        and stored_receipt is not None
        and json.loads(stored_receipt) == receipt
        and conflict == 1,
        "confirmed receipt changed or later contradiction was forgotten",
    )
    return {
        "boundary": "lost_ack_after_send",
        "send_calls": 1,
        "receipt_count": 1,
        "accepted_sha256": sha(data),
        "conflicting_receipt": "durably_fenced",
    }


def repeated_outcome_digests(
    independent: Sequence[object], component: Sequence[object]
) -> list[str]:
    if not independent or len(independent) != len(component):
        raise Blocked("missing repeated integration outcome")
    return [
        sha(
            json.dumps(
                {
                    "independent_observations": observed,
                    "component_outcomes": outcomes,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        )
        for observed, outcomes in zip(independent, component)
    ]


def run(lane, platform_prepared, core_prepared, root=ROOT):
    config = validate_manifest(
        json.loads((root / "specs/runtime-integration-scenarios-v1.json").read_text())
    )
    sources = inventory(root)
    summary = evidence_matrix_summary(root)
    if lane not in LANES:
        raise Blocked("unsupported lane")
    core = root / "components/core"
    platform = root / "components/platform"
    artifact = load_component(core, "tools/runtime_artifact.py", "runtime_artifact")
    try:
        prepared = artifact.validate(core, core_prepared)
        declared = json.loads((core / "docs/runtime-build.json").read_text())
        if prepared.get("features") != declared.get("features"):
            raise ValueError("prepared feature binding mismatch")
        allowed = (
            ("delivery-runtime",)
            if lane == "H07"
            else ("host-runtime", "host-runtime,artifact-store", "delivery-runtime")
        )
        if prepared.get("features") not in allowed:
            raise ValueError("required runtime feature absent")
        platform_module = load_component(
            platform, "tools/temporal_lane.py", "integration_platform_preflight"
        )
        platform_module.Lane(platform_prepared)
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        raise Blocked(
            "prepared integration prerequisites unavailable: " + type(error).__name__
        ) from error
    host = load_component(core, "tools/test_host_runtime.py", "test_host_runtime")
    controller = (
        host
        if lane == "H02"
        else load_component(
            core, "tools/test_delivery_runtime.py", "test_delivery_runtime"
        )
    )
    import inspect

    if "observer" not in inspect.signature(controller.run).parameters:
        raise Blocked("pinned component lacks integration observer interface")
    independent = []
    component = []
    for repeat in range(config["repeat_runs"]):
        observed = []
        outcomes = []
        for before in (False, True):
            observer = observe_host if lane == "H02" else observe_delivery

            def capture(directory, context):
                observed.append(observer(directory, context))

            if lane == "H02":
                outcome = controller.run(
                    platform,
                    platform_prepared,
                    core_prepared,
                    config["seed"],
                    before,
                    observer=capture,
                )
            else:
                outcome = controller.run(
                    platform,
                    platform_prepared,
                    core_prepared,
                    config["seed"],
                    before,
                    observer=capture,
                )
            outcomes.append(outcome)
        check(len(observed) == 2, "missing independent seam observations")
        independent.append(observed)
        component.append(outcomes)
    check(
        all(o == independent[0] for o in independent),
        "independent seeded outcomes differ",
    )
    check(all(o == component[0] for o in component), "component seeded outcomes differ")
    check(len(independent) == config["repeat_runs"], "wrong integration repeat count")
    check(summary == evidence_matrix_summary(root), "matrix changed during run")
    repeat_hashes = repeated_outcome_digests(independent, component)
    return {
        "schema_version": "runspindle.integration-scenario-report.v1",
        "lane": lane,
        "lane_status": "passed",
        "aggregate": aggregate("passed", summary["aggregate"]),
        "evidence_matrix": summary,
        "evidence_class": "isolated_integration",
        "sources": sources,
        "repeat_runs": config["repeat_runs"],
        "seed": config["seed"],
        "boundary_matrix": LANES[lane],
        "independent_observations": independent[0],
        "component_outcomes": component[0],
        "repeat_outcome_sha256": repeat_hashes,
        "normalized_outcome_sha256": sha(
            json.dumps(independent[0], sort_keys=True).encode()
        ),
        "system_gates": GATES,
        "live_acceptance": "not_run",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check-matrix", action="store_true")
    p.add_argument("--lane", choices=list(LANES))
    p.add_argument("--platform-prepared")
    p.add_argument("--core-prepared")
    p.add_argument("--report")
    a = p.parse_args()
    if a.check_matrix:
        try:
            matrix = load_evidence_matrix()
            status = matrix_status(matrix)
        except (Blocked, OSError, ValueError, KeyError, TypeError) as error:
            print(
                json.dumps(
                    {"evidence_matrix": "blocked", "reason": type(error).__name__}
                )
            )
            raise SystemExit(78)
        print(
            json.dumps(
                {
                    "evidence_matrix": status,
                    "aggregate": status,
                    "phases": {row["phase"]: row["status"] for row in matrix["phases"]},
                    "joint_run_status": matrix["joint_run_status"],
                }
            )
        )
        raise SystemExit(0 if status == "passed" else 1 if status == "failed" else 78)
    if not all((a.lane, a.platform_prepared, a.core_prepared, a.report)):
        p.error(
            "--lane, --platform-prepared, --core-prepared, and --report are required"
        )
    try:
        report = run(a.lane, a.platform_prepared, a.core_prepared)
    except (
        Blocked,
        OSError,
        RuntimeError,
        AssertionError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
        sqlite3.Error,
    ) as error:
        status = (
            "blocked"
            if isinstance(error, (Blocked, OSError))
            or type(error).__name__ == "Blocked"
            else "failed"
        )
        report = {
            "lane": a.lane,
            "lane_status": status,
            "aggregate": aggregate(status),
            "reason": str(error),
            "live_acceptance": "not_run",
        }
    report["observed_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if "evidence_matrix" not in report:
        try:
            report["evidence_matrix"] = evidence_matrix_summary()
        except (Blocked, OSError, ValueError, KeyError, TypeError):
            report["evidence_matrix"] = {
                "path": "specs/composition-evidence-matrix-v1.json",
                "aggregate": "blocked",
                "phases": {},
            }
        report["aggregate"] = aggregate(
            report["lane_status"], report["evidence_matrix"]["aggregate"]
        )
    pathlib.Path(a.report).write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps({k: report[k] for k in ("lane", "lane_status", "aggregate")}))
    raise SystemExit(1 if report["aggregate"] == "failed" else 78)


if __name__ == "__main__":
    main()
