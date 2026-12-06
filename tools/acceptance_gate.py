#!/usr/bin/env python3
"""Fail closed instead of returning a false green product check."""

import json
import subprocess
import sys

from system_acceptance_preflight import ROOT, preflight


def main() -> int:
    gate = sys.argv[1] if len(sys.argv) == 2 else "unknown"
    if gate != "system-test":
        report = {"status": "blocked", "gate": gate, "reason": "No qualified acceptance evidence."}
    else:
        try:
            report = preflight(ROOT)
        except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
            report = {
                "status": "blocked",
                "gate": gate,
                "reason": "System acceptance preflight input missing, invalid or not bound to the gitlinks.",
            }
    print(json.dumps(report, sort_keys=True))
    return 78


if __name__ == "__main__":
    raise SystemExit(main())
