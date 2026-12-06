#!/usr/bin/env python3
"""Report exact prerequisites; never promote bounded evidence into system acceptance."""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import subprocess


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
