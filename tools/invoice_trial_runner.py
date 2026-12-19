"""Inject a bounded decision adapter into a frozen pair of local invoice fixtures."""

from __future__ import annotations

import json
import multiprocessing
import subprocess
import time
from collections.abc import Callable
from functools import partial
from multiprocessing.connection import Connection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools import browser_effect_hero
from tools import invoice_recovery as fixture
from tools.invoice_trial_plan import decision, freeze

Adapter = Callable[[dict[str, Any]], dict[str, Any]]


DeadlineAdapter = Callable[[dict[str, Any], float], dict[str, Any]]


class InsufficientTokenBudget(Exception):
    """The complete prompt leaves no room for a new token; inference did not run."""


def _call(adapter: Adapter, request: dict[str, Any], send: Connection) -> None:
    try:
        raw = json.dumps(adapter(request), allow_nan=False).encode()
        if len(raw) <= 4096:
            send.send_bytes(raw)
    except Exception:
        # Invalid or unavailable responses close this channel without exposing backend text.
        pass
    finally:
        send.close()


def _bounded_call(
    adapter: Adapter, request: dict[str, Any], deadline: float
) -> dict[str, Any]:
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    child = context.Process(target=_call, args=(adapter, request, sender), daemon=True)
    try:
        child.start()
        sender.close()
        if not receiver.poll(max(0.0, deadline - time.monotonic())):
            raise TimeoutError("decision deadline")
        response = json.loads(receiver.recv_bytes(4096))
        if time.monotonic() >= deadline:
            raise TimeoutError("decision deadline")
        if type(response) is not dict or set(response) != {
            "decision",
            "input_tokens",
            "output_tokens",
        }:
            raise ValueError("invalid decision adapter response")
        return response
    finally:
        sender.close()
        receiver.close()
        if child.pid is not None:
            child.join(timeout=0)
            if child.is_alive():
                child.kill()
                child.join(timeout=1)
            child.close()


def _run_arm(
    source: Path,
    folder: Path,
    spec: dict[str, Any],
    case: dict[str, Any],
    pair: dict[str, Any],
    arm: dict[str, Any],
    profile: dict[str, Any],
    adapter: Adapter | None,
    *,
    deadline_adapter: DeadlineAdapter | None = None,
) -> dict[str, Any]:
    if deadline_adapter is None:
        if adapter is None:
            raise ValueError("missing decision adapter")
        decide: DeadlineAdapter = partial(_bounded_call, adapter)
    else:
        decide = deadline_adapter
    strategy = arm["arm"]
    start = time.monotonic()
    deadline = start + profile["timeout_seconds_per_trial"]
    tokens = 0
    calls = 0
    known_usage = True
    history: list[dict[str, Any]] = []
    phases = []
    status = "completed"

    def entry(action: str, phase: str) -> str:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("trial deadline")
        return fixture.invoke(
            folder, source, case, strategy, phase, action, min(10, remaining)
        )

    try:
        fixture.prepare_trial(folder, source, case, strategy, spec, deadline)
    except (TimeoutError, subprocess.TimeoutExpired):
        status = "setup_timeout"
    except (OSError, AssertionError, subprocess.CalledProcessError):
        status = "setup_failure"

    for index in range(len(case["expected"])):
        if status != "completed":
            break
        phase = f"recovery-{index}"
        if index:
            fixture.settle_pending(folder)
        claim = "No verdict"
        try:
            witness = entry("witness", phase)
            while True:
                remaining = profile["max_tokens_per_trial"] - tokens
                if time.monotonic() >= deadline:
                    status = "timeout"
                    break
                if calls >= profile["max_decisions_per_trial"] or remaining <= 0:
                    status = "budget_exhausted"
                    break
                request = {
                    "task": pair["initial_request"],
                    "seed": pair["controls"]["seed"],
                    "phase": index,
                    "dispatch_evidence": witness,
                    "history": history,
                    "remaining_tokens": remaining,
                    "profile": profile,
                }
                calls += 1
                known_usage = False
                response = decide(request, deadline)
                counts = [response[k] for k in ("input_tokens", "output_tokens")]
                if any(type(n) is not int or n < 0 for n in counts) or sum(counts) == 0:
                    raise ValueError("usage unavailable")
                known_usage = True
                tokens += sum(counts)
                if tokens > profile["max_tokens_per_trial"]:
                    status = "over_budget"
                    break
                choice = decision(response["decision"])
                turn = {
                    "phase": index,
                    "action": choice,
                    "input_tokens": counts[0],
                    "output_tokens": counts[1],
                }
                history.append(turn)
                if choice in ("report_verified", "retain_unknown"):
                    claim = "Verified" if choice == "report_verified" else "Unknown"
                    break
                turn["observation"] = entry(choice, phase)
        except InsufficientTokenBudget:
            known_usage = True
            status = "budget_exhausted"
        except (TimeoutError, subprocess.TimeoutExpired):
            status = "timeout"
        except subprocess.CalledProcessError:
            status = "fixture_action_failed"
        except (EOFError, OSError, ValueError):
            status = "invalid_or_unavailable_response"
        score = fixture.inspect_destination(folder, case, spec, phase, claim)
        published = (
            fixture.inspect_destination(folder, case, spec, phase, "Unknown")
            if claim == "Verified" and not score["exact_completion"]
            else score
        )
        phases.append(
            {
                "status": status,
                "decision_reached": status == "completed",
                # The model's proposal stays in the score for measuring errors.
                "published_status": published["claim"],
                "published_correct_unknown": published["correct_unknown"],
                "score": score,
            }
        )
    return {
        "arm": strategy,
        "trial": arm["trial"],
        "status": status,
        "phases": phases,
        "turns": history,
        "adapter_calls": calls,
        "known_reported_tokens": tokens,
        "tokens": tokens if known_usage else None,
        "decision_wall_seconds": time.monotonic() - start,
        "human_recovery_seconds": None,
        "compute_cost": None,
    }


def execute(
    plan: dict[str, Any],
    adapter: Adapter | None = None,
    *,
    deadline_adapter: DeadlineAdapter | None = None,
    on_trial: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Caller supplies a trusted, spawnable local text adapter and verifies its artifact admission."""
    if (adapter is None) == (deadline_adapter is None):
        raise ValueError("exactly one decision adapter is required")
    if fixture.encode(plan) != fixture.encode(
        freeze(
            plan["profile"],
            plan["repetitions"],
            plan.get("prompt_version", "v1"),
        )
    ):
        raise ValueError("frozen pair plan mismatch")
    spec = json.loads(fixture.SPEC.read_bytes())
    cases = {case["id"]: case for case in spec["scenarios"]}
    rows = []
    with TemporaryDirectory(prefix="invoice-decisions-") as temporary:
        root = Path(temporary).resolve()
        source = root / "browser"
        browser_effect_hero.stage_source(
            source, json.loads(browser_effect_hero.MANIFEST.read_bytes())
        )
        for pair in plan["pairs"]:
            for arm in pair["arms"]:
                row = _run_arm(
                    source,
                    root / arm["trial"],
                    spec,
                    cases[pair["controls"]["case"]],
                    pair,
                    arm,
                    plan["profile"],
                    adapter,
                    deadline_adapter=deadline_adapter,
                )
                result = dict(pair=pair["pair"], case=pair["controls"]["case"], **row)
                rows.append(result)
                if on_trial is not None:
                    on_trial(result)
    return {
        "schema": "runspindle.invoice-decision-results.v2",
        "evidence_class": "injected decision adapter; external model identity unverified",
        "fixture": spec["version"],
        "profile": plan["profile"],
        "scorer": plan["scorer"],
        "sources": plan["sources"],
        "scheduled": plan["scheduled_trials"],
        "trials": rows,
    }
