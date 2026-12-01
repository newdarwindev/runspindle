"""A one-response-per-card gate for a local model, disjoint from invoice fixtures."""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from tools import invoice_cpu_trial as cpu
from tools.invoice_trial_plan import ACTIONS, decision
from tools.invoice_trial_runner import _bounded_call

EVIDENCE = cpu.ROOT / "docs/experiments"
CONFIG = EVIDENCE / "invoice-instruction-profile.json"
CARDS = EVIDENCE / "invoice-instruction-cards.json"


def qualify(rows: list[dict[str, Any]], threshold: dict[str, Any]) -> dict[str, Any]:
    correct = [r["action"] for r in rows if r["exact"]]
    allowed = sum(r["action_format"] == "allowed_action" for r in rows)
    return dict(
        scheduled=threshold["scheduled"],
        observed=len(rows),
        allowed=allowed,
        exact=len(correct),
        correct_by_action=dict(Counter(correct)),
        eligible=(
            len(rows) == threshold["scheduled"]
            and allowed >= threshold["minimum_allowed"]
            and len(correct) >= threshold["minimum_exact"]
            and (
                not threshold["require_all_four_correct"]
                or set(correct) == set(ACTIONS)
            )
        ),
    )


def run(model: Path, work: Path, prepare: bool) -> None:
    cpu.check_isolation()
    cfg = json.loads(CONFIG.read_bytes())
    suite = json.loads(CARDS.read_bytes())
    dirs = [model, work]
    if model == work or any(not d.is_dir() for d in dirs):
        raise ValueError("separate model and existing work directories required")
    cpu.verify_model(model, cfg)
    impl = cpu.architecture(cfg)
    runtime = cpu.runtime_identity(impl)
    profile = cpu.build_profile(runtime, cfg, CONFIG)
    sources = [
        "tools/invoice_instruction_gate.py",
        "tools/invoice_cpu_trial.py",
        "tools/invoice_trial_plan.py",
        "tools/invoice_trial_runner.py",
    ]
    frozen = dict(
        schema="runspindle.invoice-instruction-preflight.v1",
        runtime=runtime,
        profile=profile,
        cards_sha256=cpu.sha(CARDS),
        threshold=suite["threshold"],
        sources={s: cpu.sha(cpu.ROOT / s) for s in sources},
        model_calls_before_run=0,
    )
    freeze_path = work / "preregistration.json"
    if prepare:
        cpu.write(freeze_path, frozen)
        return
    if json.loads(freeze_path.read_bytes()) != frozen:
        raise RuntimeError("preflight freeze mismatch")
    out = work / "actual"
    out.mkdir()
    rows = []
    for card in suite["cards"]:
        meter = out / (card["id"] + ".jsonl")
        meter.touch(exist_ok=False)
        req = dict(
            task=card["task"],
            phase=0,
            dispatch_evidence="instruction card",
            history=[],
            profile=profile,
            seed=profile["seed"],
            remaining_tokens=profile["max_tokens_per_trial"],
        )
        started = time.monotonic()
        row: dict[str, Any] = dict(
            id=card["id"],
            expected=card["expected"],
            action=None,
            exact=False,
            action_format="unavailable",
            input_tokens=None,
            output_tokens=None,
        )
        try:
            reply = _bounded_call(
                cpu.CPUDecision(model, meter, CONFIG),
                req,
                started + profile["timeout_seconds_per_trial"],
            )
            events = [json.loads(line) for line in meter.read_text().splitlines()]
            if len(events) != 2:
                raise ValueError("meter")
            begin, end = events
            observed = [reply[k] for k in ("input_tokens", "output_tokens")]
            if (
                (begin["kind"], end["kind"]) != ("started", "finished")
                or any(type(n) is not int or n < 1 for n in observed)
                or observed != [end["input_tokens"], end["output_tokens"]]
                or begin["input_tokens"] != end["input_tokens"]
                or end["output_tokens"] > begin["max_new_tokens"]
                or begin["max_new_tokens"] > cfg["max_new_tokens"]
                or sum(observed) > profile["max_tokens_per_trial"]
            ):
                raise ValueError("unreconciled inference")
            fmt = end["action_format"]
            if fmt == "allowed_action":
                row["action"] = decision(reply["decision"])
            elif (
                fmt not in {"invalid_json", "invalid_action"}
                or reply["decision"] is not None
            ):
                raise ValueError("unexpected format classification")
            row.update(
                action_format=fmt,
                input_tokens=observed[0],
                output_tokens=observed[1],
                exact=row["action"] == row["expected"],
            )
        except (TimeoutError, EOFError, OSError, ValueError, KeyError) as exc:
            row["technical_failure"] = type(exc).__name__
        row["controller_wall_seconds"] = time.monotonic() - started
        row["meter"] = [json.loads(line) for line in meter.read_text().splitlines()]
        cpu.append(out / "cards.jsonl", row)
        rows.append(row)
        if "technical_failure" in row:
            break
    cpu.verify_runtime_after(runtime, impl)
    cpu.write(
        out / "receipt.json",
        dict(
            schema=frozen["schema"],
            preregistration_sha256=cpu.sha(freeze_path),
            rows=rows,
            gate=qualify(rows, suite["threshold"]),
            provider_calls=0,
            evaluation_arms_run=0,
            repetitions=1,
            human_recovery_seconds=None,
            monetary_cost=None,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "run"])
    parser.add_argument("model", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    run(args.model.resolve(), args.work.resolve(), args.mode == "prepare")
