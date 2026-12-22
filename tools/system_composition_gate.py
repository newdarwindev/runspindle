"""Fail closed unless every pinned H01-H12 phase has exact joint-run evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, TypedDict

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs/system-composition-matrix-v1.json"
REQUIRED_PHASES = tuple(f"H{i:02}" for i in range(1, 13)) + (
    "cross_boundary_restart",
    "identity_chain",
    "teardown",
)
H09_SOURCES = {
    "scenarios/host-session-freshness-v1.json",
    "scenarios/platform-fleet-freshness-v1.json",
    "scenarios/console-freshness-v1.json",
    "scenarios/h09-passive-candidates-v1.json",
    "tools/console_freshness_hero.py",
    "tools/platform_fleet_freshness.py",
    "tools/host_session_freshness.py",
    "tools/host_session_freshness.rs",
    "tools/h09_passive_candidates.py",
    "tools/h09_passive_browser_worker.py",
    "tools/h09_passive_core_worker.rs",
}
RESTART_CHECKPOINTS = (
    "after_admission",
    "after_effect",
    "after_lost_ack",
    "after_reconciliation",
)


class PhaseReceiptContract(TypedDict):
    schema: str
    digest: str
    repeat_count: int
    run_identity_field: str
    repeated_fields: list[str]
    observation_independence_field: str
    outcome_success_field: str
    normalized_observation_fields: list[str]
    required_observations: list[str]
    component_outcome_binding_field: str
    joint_run_fields: list[str]


PHASE_RECEIPT_CONTRACT: PhaseReceiptContract = {
    "schema": "runspindle.phase-receipt.v1",
    "digest": "sha256 of canonical JSON report (sorted keys, compact UTF-8)",
    "repeat_count": 2,
    "run_identity_field": "run_id",
    "repeated_fields": ["normalized_observations", "component_outcomes"],
    "observation_independence_field": "independent=true",
    "outcome_success_field": "status=passed",
    "normalized_observation_fields": ["name", "value", "independent"],
    "required_observations": [
        "permitted_writes",
        "forbidden_effects",
        "unknown_count",
        "completed_count",
        "restart_checkpoints",
        "identity_chain",
        "teardown",
    ],
    "component_outcome_binding_field": "adapter boundary matches matrix",
    "joint_run_fields": [
        "joint_run_id",
        "identity_chain",
        "restart_checkpoints",
        "effects",
        "deliberately_broken_case_detected",
        "teardown",
    ],
}


class Blocked(RuntimeError):
    pass


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest_json(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def read_matrix(path: Path = MATRIX) -> dict[str, Any]:
    matrix: dict[str, Any] = json.loads(path.read_bytes())
    if matrix.get("schema") != "runspindle.system-composition-matrix.v1":
        raise Blocked("unsupported matrix schema")
    if matrix.get("phase_receipt_contract") != PHASE_RECEIPT_CONTRACT:
        raise Blocked("unsupported phase receipt contract")
    phases = matrix.get("phases")
    if (
        type(phases) is not list
        or any(type(row) is not dict for row in phases)
        or tuple(row.get("id") for row in phases) != REQUIRED_PHASES
    ):
        raise Blocked(
            "matrix phase set or order differs from required H01-H12 lifecycle"
        )
    if matrix.get("composition_lock_sha256") != sha(ROOT / "composition.lock.json"):
        raise Blocked("composition lock digest mismatch")
    seen: dict[str, str] = {}
    for row in phases:
        if type(row.get("source_digests")) is not dict:
            raise Blocked("phase source manifest missing")
        if (
            not row.get("adapter")
            or type(row.get("fixture_schema")) is not str
            or not row["fixture_schema"]
            or not row.get("dependency")
            or type(row.get("adapters")) is not list
            or not row["adapters"]
            or any(
                type(adapter) is not dict
                or not adapter.get("boundary")
                or adapter.get("mode") not in {"live_in_isolation", "simulated"}
                for adapter in row["adapters"]
            )
        ):
            raise Blocked("phase adapter, fixture or dependency mapping missing")
        required = {"composition.lock.json", row["fixture_schema"]}
        if row["id"] == "H09":
            required.update(H09_SOURCES)
        missing = required.difference(row["source_digests"])
        if missing:
            raise Blocked(f"{row['id']} missing source bindings: {sorted(missing)}")
        for relative, expected in row["source_digests"].items():
            if (
                type(relative) is not str
                or not relative
                or type(expected) is not str
                or len(expected) != 64
                or any(char not in "0123456789abcdef" for char in expected)
            ):
                raise Blocked("phase source digest entry is malformed")
            previous = seen.get(relative)
            if previous is not None:
                if previous != expected:
                    raise Blocked("phase source digest conflicts: " + relative)
                continue
            seen[relative] = expected
            source = ROOT / relative
            if (
                not source.resolve().is_relative_to(ROOT.resolve())
                or not source.is_file()
                or sha(source) != expected
            ):
                raise Blocked("phase source digest mismatch: " + relative)
    return matrix


def evaluate(matrix: dict[str, Any], evidence: dict[str, Any]) -> dict[str, Any]:
    """Return passed only for exact phase, restart, effect and teardown evidence."""
    phases = evidence.get("phases")
    if type(phases) is not dict or set(phases) != set(REQUIRED_PHASES):
        return {"aggregate": "blocked", "reason": "phase evidence missing or extra"}
    if any(value != "passed" for value in phases.values()):
        if any(value == "failed" for value in phases.values()):
            return {"aggregate": "failed", "reason": "required phase failed"}
        return {"aggregate": "blocked", "reason": "required phase blocked or not run"}
    if evidence.get("matrix_sha256") != sha(MATRIX):
        return {"aggregate": "blocked", "reason": "matrix digest mismatch"}
    expected_sources = {
        path: digest
        for row in matrix["phases"]
        for path, digest in row["source_digests"].items()
    }
    if evidence.get("source_digests") != expected_sources:
        return {"aggregate": "blocked", "reason": "source digest set mismatch"}
    receipts = evidence.get("phase_receipts")
    if type(receipts) is not dict or set(receipts) != set(REQUIRED_PHASES):
        return {
            "aggregate": "blocked",
            "reason": "exact phase receipts missing or extra",
        }
    phase_sources = {row["id"]: row["source_digests"] for row in matrix["phases"]}
    phase_adapters = {
        row["id"]: [adapter["boundary"] for adapter in row["adapters"]]
        for row in matrix["phases"]
    }
    matrix_digest = sha(MATRIX)
    if type(evidence.get("joint_run_id")) is not str or not evidence["joint_run_id"]:
        return {"aggregate": "blocked", "reason": "joint run id missing"}
    if evidence.get("deliberately_broken_case_detected") is not True:
        return {"aggregate": "blocked", "reason": "joint negative control unverified"}
    effects = evidence.get("effects")
    if type(effects) is not dict or any(
        type(effects.get(key)) is not int
        for key in (
            "permitted_writes",
            "forbidden_effects",
            "unknown_count",
            "completed_count",
        )
    ):
        return {"aggregate": "failed", "reason": "invalid effect counters"}
    joint_run_ids: list[str] | None = None
    for phase in REQUIRED_PHASES:
        envelope = receipts[phase]
        if (
            type(envelope) is not dict
            or set(envelope) != {"report", "report_sha256"}
            or type(envelope.get("report")) is not dict
        ):
            return {
                "aggregate": "blocked",
                "reason": "phase receipt envelope malformed: " + phase,
            }
        report = envelope["report"]
        if (
            report.get("schema") != PHASE_RECEIPT_CONTRACT["schema"]
            or report.get("phase_id") != phase
            or report.get("status") != "passed"
            or report.get("matrix_sha256") != matrix_digest
            or report.get("source_digests") != phase_sources[phase]
            or phases[phase] != report.get("status")
        ):
            return {
                "aggregate": "blocked",
                "reason": "phase receipt pin or outcome mismatch: " + phase,
            }
        if any(
            field not in evidence
            or digest_json(report.get(field)) != digest_json(evidence[field])
            for field in PHASE_RECEIPT_CONTRACT["joint_run_fields"]
        ):
            return {
                "aggregate": "blocked",
                "reason": "phase receipt joint-run binding mismatch: " + phase,
            }
        repeated = (
            report.get("normalized_observations"),
            report.get("component_outcomes"),
        )
        run_ids = report.get("run_ids")
        if (
            type(run_ids) is not list
            or len(run_ids) != PHASE_RECEIPT_CONTRACT["repeat_count"]
            or any(type(run_id) is not str or not run_id for run_id in run_ids)
            or len(set(run_ids)) != len(run_ids)
        ):
            return {
                "aggregate": "failed",
                "reason": "phase receipt run identities invalid: " + phase,
            }
        if joint_run_ids is None:
            joint_run_ids = run_ids
        elif run_ids != joint_run_ids:
            return {
                "aggregate": "blocked",
                "reason": "joint repeat IDs differ: " + phase,
            }
        if any(
            type(rows) is not list
            or len(rows) != PHASE_RECEIPT_CONTRACT["repeat_count"]
            or any(type(item) is not dict for item in rows)
            or [item.get(PHASE_RECEIPT_CONTRACT["run_identity_field"]) for item in rows]
            != run_ids
            or {
                key: value
                for key, value in rows[0].items()
                if key != PHASE_RECEIPT_CONTRACT["run_identity_field"]
            }
            != {
                key: value
                for key, value in rows[1].items()
                if key != PHASE_RECEIPT_CONTRACT["run_identity_field"]
            }
            or not rows[0]
            for rows in repeated
        ):
            return {
                "aggregate": "failed",
                "reason": "phase receipt repeat evidence invalid: " + phase,
            }
        if any(
            item.get("independent") is not True
            for item in report["normalized_observations"]
        ) or any(
            item.get("status") != "passed" for item in report["component_outcomes"]
        ):
            return {
                "aggregate": "failed",
                "reason": "phase receipt observation or outcome failed: " + phase,
            }
        observation_runs = report["normalized_observations"]
        component_runs = report["component_outcomes"]
        if any(
            set(item) != {"run_id", "independent", "observations"}
            or item.get("independent") is not True
            or type(item.get("observations")) is not list
            for item in observation_runs
        ) or any(
            set(item) != {"run_id", "status", "adapters"}
            or item.get("status") != "passed"
            or type(item.get("adapters")) is not list
            for item in component_runs
        ):
            return {
                "aggregate": "failed",
                "reason": "phase receipt run record invalid: " + phase,
            }
        observations = observation_runs[0]["observations"]
        if (
            any(
                type(item) is not dict
                or item.get("independent") is not True
                or set(item)
                != set(PHASE_RECEIPT_CONTRACT["normalized_observation_fields"])
                for run in observation_runs
                for item in run["observations"]
            )
            or [item.get("name") for item in observations]
            != PHASE_RECEIPT_CONTRACT["required_observations"]
        ):
            return {
                "aggregate": "failed",
                "reason": "phase receipt observation set invalid: " + phase,
            }
        expected_values = {
            "permitted_writes": evidence["effects"]["permitted_writes"],
            "forbidden_effects": evidence["effects"]["forbidden_effects"],
            "unknown_count": evidence["effects"]["unknown_count"],
            "completed_count": evidence["effects"]["completed_count"],
            "restart_checkpoints": evidence["restart_checkpoints"],
            "identity_chain": evidence["identity_chain"],
            "teardown": evidence["teardown"],
        }
        if any(
            digest_json(item["value"]) != digest_json(expected_values[item["name"]])
            for run in observation_runs
            for item in run["observations"]
        ):
            return {
                "aggregate": "failed",
                "reason": "phase receipt observation value mismatch: " + phase,
            }
        if (
            any(
                any(
                    type(adapter) is not dict or set(adapter) != {"boundary", "status"}
                    for adapter in item["adapters"]
                )
                for item in component_runs
            )
            or [adapter["boundary"] for adapter in component_runs[0]["adapters"]]
            != phase_adapters[phase]
            or any(
                adapter.get("status") != "passed"
                for item in component_runs
                for adapter in item["adapters"]
            )
        ):
            return {
                "aggregate": "failed",
                "reason": "phase receipt component boundary set invalid: " + phase,
            }
        if envelope["report_sha256"] != digest_json(report):
            return {
                "aggregate": "failed",
                "reason": "phase receipt digest mismatch: " + phase,
            }
    chain = evidence.get("identity_chain")
    identity_fields = {
        "task_id",
        "revision",
        "session_id",
        "artifact_sha256",
        "trace_id",
    }
    if (
        type(chain) is not list
        or len(chain) < 2
        or any(type(item) is not dict for item in chain)
        or any(item != chain[0] for item in chain[1:])
        or not identity_fields <= set(chain[0])
        or any(
            type(chain[0].get(field)) is not str or not chain[0][field]
            for field in identity_fields
        )
        or len(chain[0]["artifact_sha256"]) != 64
        or any(char not in "0123456789abcdef" for char in chain[0]["artifact_sha256"])
    ):
        return {
            "aggregate": "failed",
            "reason": "cross-boundary identity chain changed or incomplete",
        }
    checkpoints = evidence.get("restart_checkpoints")
    if type(checkpoints) is not list or tuple(checkpoints) != RESTART_CHECKPOINTS:
        return {
            "aggregate": "blocked",
            "reason": "restart checkpoint evidence incomplete",
        }
    if (
        effects["permitted_writes"] < 1
        or effects["forbidden_effects"] != 0
        or effects["unknown_count"] != 0
        or effects["completed_count"] < 1
        or effects.get("independent_observation") is not True
    ):
        return {
            "aggregate": "failed",
            "reason": "independent effect or outcome evidence invalid",
        }
    if evidence.get("teardown") is not True:
        return {"aggregate": "blocked", "reason": "scoped teardown not verified"}
    if evidence.get("evidence_class") != "isolated_integration":
        return {
            "aggregate": "blocked",
            "reason": "evidence is not isolated integration",
        }
    return {
        "aggregate": "passed",
        "reason": "all required phases independently verified",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    try:
        matrix = read_matrix()
        result = evaluate(matrix, json.loads(args.evidence.read_bytes()))
    except (Blocked, OSError, ValueError, json.JSONDecodeError) as error:
        result = {"aggregate": "blocked", "reason": str(error)}
    print(json.dumps(result, sort_keys=True))
    return {"passed": 0, "blocked": 78, "failed": 1}[result["aggregate"]]


if __name__ == "__main__":
    raise SystemExit(main())
