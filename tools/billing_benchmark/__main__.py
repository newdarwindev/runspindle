"""Offline entry points. Provider submission is unavailable from the CLI."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from .accounting import reconcile
from .execution import preflight
from .protocol import MAX_BYTES, decode, load
from .scoring import Record, baseline, score


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["plan", "baseline", "score", "preflight", "reconcile"]
    )
    action = parser.parse_args().action
    try:
        bench = load()
        output: Record
        code = 0
        if action == "plan":
            output = bench.plan()
        elif action == "preflight":
            evidence = decode(sys.stdin.buffer.read(MAX_BYTES + 1))
            output = preflight(bench, evidence, datetime.now(timezone.utc))
            code = 78 if output["blockers"] else 0
        elif action == "reconcile":
            packet = decode(sys.stdin.buffer.read(MAX_BYTES + 1))
            if not isinstance(packet, dict) or set(packet) != {
                "observation",
                "receipts",
            }:
                raise ValueError("receipt_packet")
            output = {
                "evidence_class": "offline_receipt_check",
                "provider_requests": 0,
                "accounting": reconcile(
                    bench, packet["observation"], packet["receipts"]
                ),
            }
        else:
            predictions = (
                baseline(bench.records)
                if action == "baseline"
                else decode(sys.stdin.buffer.read(MAX_BYTES + 1))
            )
            output = {
                "evidence_class": "offline_keyword_baseline"
                if action == "baseline"
                else "unverified_predictions",
                "benchmark_sha256": bench.identity,
                "provider_requests": 0,
                "determines_account_eligibility": False,
                "metrics": score(bench.gold, predictions),
            }
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        # Input may come from arbitrary model text. Never reflect it into a diagnostic.
        print(json.dumps({"status": "invalid_input_or_freeze", "provider_requests": 0}))
        return 2
    print(json.dumps(output, indent=2, sort_keys=True, allow_nan=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
