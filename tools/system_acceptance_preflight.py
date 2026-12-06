#!/usr/bin/env python3
"""Report exact prerequisites; never promote bounded evidence into system acceptance."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
MATRIX = "specs/system-acceptance-prerequisites-v1.json"
LOCK = "composition.lock.json"
COMPONENTS = frozenset({"browser", "console", "core", "host", "platform", "refinery", "tether"})
ISSUES = dict(zip(
    (f"H{n:02}" for n in range(1, 13)),
    (158, 155, 161, 153, 160, 152, 159, 154, 151, 156, 157, 162),
    strict=True,
))


def content_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def gitlinks(root: pathlib.Path) -> dict[str, str]:
    paths = [f"components/{name}" for name in sorted(COMPONENTS)]
    output = subprocess.check_output(
        ["git", "ls-files", "--stage", "--", *paths], cwd=root, text=True, timeout=10
    )
    bindings = {}
    for line in output.splitlines():
        mode, commit, stage, path = line.split()
        if mode != "160000" or stage != "0" or path not in paths:
            raise ValueError("unexpected component gitlink")
        name = path.removeprefix("components/")
        if name in bindings:
            raise ValueError("duplicate component gitlink")
        bindings[name] = commit
    return bindings


def preflight(root: pathlib.Path) -> dict:
    lock = (root / LOCK).read_bytes()
    matrix = (root / MATRIX).read_bytes()
    items = json.loads(lock)["components"]
    pins = {item["component"]: item["commit"] for item in items}
    if len(items) != len(pins) or set(pins) != COMPONENTS:
        raise ValueError("composition lock must contain each pinned component once")
    if any(
        not re.fullmatch(r"[0-9a-f]{40}", item["commit"])
        or item["path"] != f"components/{item['component']}"
        for item in items
    ) or pins != gitlinks(root):
        raise ValueError("composition lock differs from selected gitlinks")

    catalog = json.loads(matrix)
    rows = catalog["lanes"]
    if (catalog["schema"] != "runspindle.system-acceptance-prerequisites.v1"
            or catalog["issue"] != 163
            or len(rows) != len(ISSUES)
            or {row["id"]: row["issue"] for row in rows} != ISSUES):
        raise ValueError("unexpected or incomplete system acceptance matrix")

    lanes = []
    for row in rows:
        components = row["components"]
        path = pathlib.PurePosixPath(row["evidence"])
        if (
            not components or len(components) != len(set(components))
            or not set(components) <= COMPONENTS
            or len(path.parts) != 2 or path.parts[0] != "docs"
            or path.suffix not in {".md", ".json"}
        ):
            raise ValueError("invalid system acceptance evidence reference")
        evidence = root / path
        if evidence.is_symlink() or not evidence.resolve().is_relative_to(root.resolve()):
            raise ValueError("system acceptance evidence must remain inside the checkout")
        lanes.append({
            "lane": row["id"],
            "issue": row["issue"],
            "phase": row["phase"],
            "outcome": "not_run",
            "required": row["required"],
            "component_gitlinks": {name: pins[name] for name in components},
            "reference": {"path": str(path), "sha256": content_sha256(evidence.read_bytes()),
                          "classification": "bounded_reference_not_joint_receipt"},
        })
    return {
        "schema": "runspindle.system-acceptance-preflight.v1",
        "status": "blocked",
        "gate": "system-test",
        "reason": "No complete exact-pin joint run with independent effect and teardown receipts.",
        "matrix_sha256": content_sha256(matrix),
        "composition_lock_sha256": content_sha256(lock),
        "lanes": lanes,
        "constraints": [
            "One scoped task/session/artifact/trace identity across the joint run",
            "Independent permitted-effect, forbidden-effect, unknown/completed and teardown observations",
            "No substitution of component, simulated or historical receipts for the joint run",
        ],
    }


H10_ENTRY = "tools/materialized_feedback_hero.py"
H10_SCENARIO = "scenarios/feedback-collection-current-v1.json"


def observe_h10(
    root: pathlib.Path, tether: pathlib.Path, refinery: pathlib.Path, family_case: str = "train"
) -> dict:
    """Run a bounded real-component observation, never the full H10/system gate."""
    if family_case not in {"train", "heldout"}:
        raise ValueError("unknown H10 fixture case")
    report = preflight(root)
    lane = next(row for row in report["lanes"] if row["lane"] == "H10")
    pins = lane["component_gitlinks"]
    source_paths = (H10_ENTRY, H10_SCENARIO, "tools/feedback_hero.py")
    before = {path: content_sha256((root / path).read_bytes()) for path in source_paths}
    scenario = json.loads((root / H10_SCENARIO).read_bytes())
    if {key: value["commit"] for key, value in scenario["sources"].items()} != pins:
        raise ValueError("bounded H10 manifest differs from composition lock")
    result = subprocess.run(
        [
            sys.executable, "-I", "-B", *(["-O"] if sys.flags.optimize else []),
            str(root / H10_ENTRY), "--tether", str(tether.absolute()),
            "--refinery", str(refinery.absolute()), "--family-case", family_case,
        ],
        cwd=root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=300,
        check=True,
    )
    if len(result.stdout) > 8192:
        raise ValueError("unexpected bounded H10 receipt size")
    value = json.loads(result.stdout)
    fixed = {
        "lane": "H10.materialized_feedback_batch",
        "status": "passed",
        "system_acceptance": "blocked",
        "repeat_runs": 2,
        "invalid_signature": "denied",
        "duplicate_callbacks": "unchanged",
        "delayed_add_after_removal": "denied",
        "wrong_purpose": "denied",
        "missing_dataset_consent": "denied",
        "source_revocation": "denied",
        "local_withdrawal": "denied",
        "mutation_detected": True,
        "crash_before_commit": "rolled_back",
        "sources": pins,
    }
    if set(value) != {*fixed, "replay"} or any(value[key] != val for key, val in fixed.items()):
        raise ValueError("unexpected bounded H10 receipt")
    replay = value["replay"]
    digests = {"item_sha256", "manifest_sha256", "receipt_sha256"}
    if (
        set(replay) != {*digests, "split"}
        or replay["split"] != family_case
        or any(not re.fullmatch(r"[0-9a-f]{64}", replay[key]) for key in digests)
    ):
        raise ValueError("invalid bounded H10 replay identity")
    after = {path: content_sha256((root / path).read_bytes()) for path in source_paths}
    if before != after or report != preflight(root):
        raise ValueError("system preflight inputs changed during bounded observation")
    report["bounded_observations"] = [{
        "lane": "H10",
        "fixture_case": family_case,
        "temporary_workspace_teardown": "verified",
        "classification": "actual_pinned_components_with_synthetic_transport_and_grants",
        "source_sha256": before,
        "receipt_sha256": content_sha256(result.stdout),
        "observation": value,
    }]
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tether", type=pathlib.Path, required=True)
    parser.add_argument("--refinery", type=pathlib.Path, required=True)
    parser.add_argument("--family-case", choices=("train", "heldout"), default="train")
    args = parser.parse_args()
    try:
        report = observe_h10(ROOT, args.tether, args.refinery, args.family_case)
    except (AttributeError, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        report = {
            "status": "blocked",
            "gate": "system-test",
            "reason": "Bounded H10 observation could not be verified with exact inputs.",
        }
    print(json.dumps(report, sort_keys=True))
    return 78


if __name__ == "__main__":
    raise SystemExit(main())
