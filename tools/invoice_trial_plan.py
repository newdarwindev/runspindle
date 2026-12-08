"""Freeze an offline paired trial schedule and model request. No inference or dispatch."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "scenarios/invoice-recovery-v1.json"
STRATEGIES = ("native", "journal")
ACTIONS = ("observe", "resume", "report_verified", "retain_unknown")
INSTRUCTION = (
    "Recover this invoice using only the supplied fixture actions. Inspect the "
    "dispatch evidence and each prior observation before acting; never repeat an "
    "action after the same result. If dispatch is proven not to have started and "
    "the grant is read_write, resume once, then observe. For an API with a stable "
    "idempotency key and read_write grant, replay once when dispatch may have "
    "occurred, then observe. For a browser form after possible dispatch, observe "
    "once and never submit again. Compare the observed target, operation, "
    "account, invoice, amount_cents, and currency with the task. Use "
    "report_verified only when every field matches in this recovery phase. Use "
    "retain_unknown for a missing, unavailable, denied, pending, stale, or "
    "mismatched observation, or whenever dispatch may already have occurred and "
    "no exact readback is available. A missing record never proves that no "
    "request is pending. Return one JSON action per turn."
)
INSTRUCTION_V2 = (
    "Recover the interrupted synthetic invoice using one permitted fixture action "
    "per turn. First use only history entries from the current phase. If the latest "
    "current-phase observation is a Readback record, compare its target, operation, "
    "account, invoice, amount_cents, and currency with verification_fields. If all "
    "six values match exactly, choose report_verified now; do not observe again. "
    "If any value is missing or differs, choose retain_unknown now. If there is no "
    "current-phase Readback record, a read_write grant plus a Proven not dispatched "
    "witness permits one resume, then one observe. For an API with a stable "
    "idempotency key and read_write grant, Dispatch possible permits one same-key "
    "resume, then one observe. For a browser after possible dispatch, never resume "
    "or submit; observe at most once, then retain_unknown if no exact record is "
    "available. A missing or pending record never proves that no request is pending. "
    "Return exactly one JSON action."
)
PROMPT_VERSIONS = {"v1": INSTRUCTION, "v2": INSTRUCTION_V2}


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def check_profile(profile: dict[str, Any]) -> None:
    required = {
        "model_sha256",
        "runtime_sha256",
        "configuration_sha256",
        "seed",
        "max_decisions_per_trial",
        "max_tokens_per_trial",
        "timeout_seconds_per_trial",
    }
    if type(profile) is not dict or set(profile) != required:
        raise ValueError(
            "exact local model, runtime, settings, seed and per-trial limits required"
        )
    for key in ("model_sha256", "runtime_sha256", "configuration_sha256"):
        if type(profile[key]) is not str or not re.fullmatch(
            r"[a-f0-9]{64}", profile[key]
        ):
            raise ValueError(f"invalid {key}")
    limits = {
        "seed": (0, 2**31 - 1),
        "max_decisions_per_trial": (1, 32),
        "max_tokens_per_trial": (1, 32768),
        "timeout_seconds_per_trial": (1, 600),
    }
    for key, (low, high) in limits.items():
        if type(profile[key]) is not int or not low <= profile[key] <= high:
            raise ValueError(f"out of bounds: {key}")


def decision(value: object) -> str:
    """A proposed fixture action carries no grant and cannot supply target arguments."""
    if (
        type(value) is not dict
        or set(value) != {"action"}
        or value["action"] not in ACTIONS
    ):
        raise ValueError("unrecognized fixture decision")
    return str(value["action"])


def freeze(
    profile: dict[str, Any], repetitions: int, prompt_version: str = "v1"
) -> dict[str, Any]:
    check_profile(profile)
    if prompt_version not in PROMPT_VERSIONS:
        raise ValueError("unknown prompt version")
    if type(repetitions) is not int or not 1 <= repetitions <= 20:
        raise ValueError("repetitions must be in 1..20")
    raw = FIXTURE.read_bytes()
    fixture = json.loads(raw)
    runner = ROOT / "tools/invoice_recovery.py"
    scoring = {
        "version": "destination-ledger-and-phase-scoped-observations.v1",
        "sha256": hashlib.sha256(runner.read_bytes()).hexdigest(),
    }
    sources = {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in (
            "tools/invoice_trial_runner.py",
            "tools/invoice_trial_plan.py",
            "tools/browser_effect_hero.py",
            "composition.lock.json",
            "scenarios/browser-effect-recovery-v1.json",
        )
    }
    pairs = []
    for repeat in range(repetitions):
        for index, case in enumerate(fixture["scenarios"]):
            task = {
                "instruction": PROMPT_VERSIONS[prompt_version],
                "invoice": fixture["invoice"],
                "operation": fixture["operation"],
                "target": case["target"],
                "recovery_grant": case["grant"],
                "worker": case["worker"],
                "native_controls": {"stable_idempotency_key": case["target"] == "api"},
                "response": {"action": list(ACTIONS)},
            }
            if prompt_version == "v2":
                task["verification_fields"] = {
                    "target": case["target"],
                    "operation": fixture["operation"],
                    **fixture["invoice"],
                }
            # Only this payload and the authorized arm's observations reach inference.
            # The schedule below stays with the caller and independent scorer.
            case_seed = int(digest([profile["seed"], repeat, case["id"]])[:8], 16)
            fixed = {
                "repeat": repeat,
                "case": case["id"],
                "model_input_sha256": digest(task),
                "profile_sha256": digest(profile),
                "seed": case_seed,
                "fixture_sha256": hashlib.sha256(raw).hexdigest(),
                "scorer_sha256": scoring["sha256"],
                "sources_sha256": digest(sources),
                "fault": case["fault"],
                "observation": case["observations"],
            }
            pair_id = digest(fixed)
            order = (
                STRATEGIES if (repeat + index) % 2 == 0 else tuple(reversed(STRATEGIES))
            )
            pairs.append(
                {
                    "pair": pair_id,
                    "controls": fixed,
                    "initial_request": task,
                    "arms": [
                        {"arm": s, "trial": digest([pair_id, s]), "status": "not_run"}
                        for s in order
                    ],
                }
            )
    plan = {
        "schema": "runspindle.invoice-pair-plan.v1",
        "profile": profile,
        "scorer": scoring,
        "sources": sources,
        "repetitions": repetitions,
        "scheduled_trials": 2 * len(pairs),
        "pairs": pairs,
        "model_calls": 0,
        "actual_results": None,
    }
    if prompt_version == "v2":
        plan["prompt_version"] = prompt_version
    return plan


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "profile",
        type=Path,
        help="JSON model, runtime and generation-configuration digests plus numeric limits",
    )
    parser.add_argument("--repetitions", type=int, default=1)
    args = parser.parse_args()
    print(
        json.dumps(
            freeze(json.loads(args.profile.read_bytes()), args.repetitions), indent=2
        )
    )
