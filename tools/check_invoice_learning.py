#!/usr/bin/env python3
"""Bounded, credential-free offline qualification for Current issue #130."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def checked(*args: str, timeout: int = 120) -> str:
    result = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"{args}: {result.stderr[-3000:]} {result.stdout[-1000:]}")
    return result.stdout.strip()


def main() -> None:
    checks = {}
    for label, flag in (("normal", ()), ("optimized", ("-O",))):
        checked(
            *flag,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_invoice_correction.py",
            "-q",
        )
        checks[label] = "passed"
    checked("tools/check_scaffold.py")
    signed = json.loads(checked("tools/materialized_feedback_hero.py", timeout=180))
    if signed["status"] != "passed":
        raise RuntimeError("signed replay failed")
    print(
        json.dumps(
            {
                "lane": "Current.issue-130.offline",
                "status": "passed",
                "python": checks,
                "scaffold": "passed",
                "signed_replay": signed["status"],
                "signed_replay_sources": signed["sources"],
                "invoice_materialization": "not_signed",
                "live_acceptance": "not_run",
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
