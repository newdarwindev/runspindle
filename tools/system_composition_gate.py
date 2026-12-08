"""Fail closed unless every pinned H01-H12 phase has exact joint-run evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs/system-composition-matrix-v1.json"
REQUIRED_PHASES = tuple(f"H{i:02}" for i in range(1, 13)) + (
    "cross_boundary_restart",
    "identity_chain",
    "teardown",
)
RESTART_CHECKPOINTS = (
    "after_admission",
    "after_effect",
    "after_lost_ack",
    "after_reconciliation",
)


class Blocked(RuntimeError):
    pass


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_matrix(path: Path = MATRIX) -> dict[str, Any]:
    matrix = json.loads(path.read_bytes())
    if matrix.get("schema") != "runspindle.system-composition-matrix.v1":
        raise Blocked("unsupported matrix schema")
    phases = matrix.get("phases")
    if (
        type(phases) is not list
        or any(type(row) is not dict for row in phases)
        or tuple(row.get("id") for row in phases) != REQUIRED_PHASES
    ):
        raise Blocked("matrix phase set or order differs from required H01-H12 lifecycle")
    seen: dict[str, str] = {}
    for row in phases:
        if type(row.get("source_digests")) is not dict:
            raise Blocked("phase source manifest missing")
        if (
            not row.get("adapter")
            or not row.get("fixture_schema")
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
    chain = evidence.get("identity_chain")
    identity_fields = {"task_id", "revision", "session_id", "artifact_sha256", "trace_id"}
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
        return {"aggregate": "failed", "reason": "cross-boundary identity chain changed or incomplete"}
    checkpoints = evidence.get("restart_checkpoints")
    if type(checkpoints) is not list or tuple(checkpoints) != RESTART_CHECKPOINTS:
        return {"aggregate": "blocked", "reason": "restart checkpoint evidence incomplete"}
    effects = evidence.get("effects")
    if (
        type(effects) is not dict
        or type(effects.get("permitted_writes")) is not int
        or effects["permitted_writes"] < 1
        or type(effects.get("forbidden_effects")) is not int
        or effects.get("forbidden_effects") != 0
        or type(effects.get("unknown_count")) is not int
        or effects.get("unknown_count") != 0
        or type(effects.get("completed_count")) is not int
        or effects["completed_count"] < 1
        or effects.get("independent_observation") is not True
    ):
        return {"aggregate": "failed", "reason": "independent effect or outcome evidence invalid"}
    if evidence.get("teardown") is not True:
        return {"aggregate": "blocked", "reason": "scoped teardown not verified"}
    if evidence.get("evidence_class") != "isolated_integration":
        return {"aggregate": "blocked", "reason": "evidence is not isolated integration"}
    return {"aggregate": "passed", "reason": "all required phases independently verified"}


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
