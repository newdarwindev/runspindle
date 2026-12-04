"""Classify a complete Git diff. Paths remain bytes until JSON serialization."""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
from pathlib import Path
from typing import Any

SHA = re.compile(r"[0-9a-f]{40}")
CATEGORIES = ("excluded", "tests", "docs", "tooling", "product", "review")


def git(repo: str | Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def category(path: str, rules: dict[str, list[str]]) -> str:
    for key in CATEGORIES[:-1]:
        if any(fnmatch.fnmatchcase(path, pattern) for pattern in rules[key]):
            return key
    return "review"


def gitlinks(repo: str | Path, revision: str) -> set[bytes]:
    entries = git(repo, "ls-tree", "-rz", revision).split(b"\0")
    return {e.split(b"\t", 1)[1] for e in entries if e.startswith(b"160000 ")}


def collect(
    repo: str | Path, base: str, head: str, manifest: dict[str, Any]
) -> dict[str, Any]:
    if not all(SHA.fullmatch(v) for v in (base, head)):
        raise ValueError("expected full commits")
    ancestor = git(repo, "merge-base", base, head).decode().strip()
    data = git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--numstat",
        "-z",
        "--find-renames=50%",
        ancestor,
        head,
        "--",
    )
    parts = iter(data.split(b"\0")[:-1])
    old_links, new_links = gitlinks(repo, ancestor), gitlinks(repo, head)
    totals = {
        k: dict(added=0, removed=0, net=0, files=0, unavailable=0) for k in CATEGORIES
    }
    audit = []
    for entry in parts:
        plus, minus, path = entry.split(b"\t", 2)
        old, new = (path, path) if path else (next(parts), next(parts))
        src, dst = [p.decode("utf8", "surrogateescape") for p in (old, new)]
        left, right = [category(p, manifest["rules"]) for p in (src, dst)]
        unavailable = plus == b"-" or old in old_links or new in new_links
        for k in {left, right}:
            totals[k]["files"] += 1
            totals[k]["unavailable"] += int(unavailable)
        a, d = (None, None) if unavailable else (int(plus), int(minus))
        if a is not None and d is not None:
            totals[right]["added"] += a
            totals[left]["removed"] += d
        audit.append(dict(old=src, new=dst, added=a, removed=d, move=old != new))
    for t in totals.values():
        t["net"] = t["added"] - t["removed"]
    return dict(
        schema_version=1,
        classifier_version=manifest["version"],
        base_tip=base,
        merge_base=ancestor,
        pr_head=head,
        totals=totals,
        changes=audit,
    )


def render_lines(report: dict[str, Any]) -> str:
    rows = [
        "| Purpose | Added | Removed | Net | Files | Uncountable |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, item in report["totals"].items():
        rows.append(
            f"| {key} | {item['added']} | {item['removed']} | {item['net']:+d} | "
            f"{item['files']} | {item['unavailable']} |"
        )
    return "\n".join(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("repo", "base", "head", "paths", "output"):
        p.add_argument(arg)
    args = p.parse_args()
    result = collect(
        args.repo, args.base, args.head, json.loads(Path(args.paths).read_text())
    )
    Path(args.output).write_text(json.dumps(result, ensure_ascii=True))
    print(render_lines(result))
