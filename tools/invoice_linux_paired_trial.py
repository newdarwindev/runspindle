"""Run the frozen native-vs-journal invoice schedule in a Linux no-egress sandbox."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from tools import invoice_cpu_trial as cpu
from tools import invoice_gguf_preflight as native
from tools import invoice_linux_capability as capability
from tools import invoice_linux_trial_guard as guard
from tools import invoice_paired_native as paired
from tools import invoice_trial_plan as planner
from tools import invoice_trial_runner as controller

CAPSULE = cpu.ROOT / "docs/experiments/invoice-capability-capsule-v2.json"
CAPABILITY_WORK = Path(
    "/srv/builds/cargo/runspindle-invoice-170-20261207/work/linux-capability-20261207-final3"
)
CONTEXT = paired.CONTEXT


def freeze_inputs(
    binaries: Path,
    model: Path,
    tokenizer: Path,
    snapshot: dict[str, Any],
    capability_receipt: Path,
    prompt_version: str = "v1",
) -> dict[str, Any]:
    cap = json.loads((CAPABILITY_WORK / "preregistration.json").read_bytes())
    gate = json.loads(capability_receipt.read_bytes())
    if (
        cap["schema"] != "runspindle.invoice-linux-capability.v1"
        or not gate["gate"]["eligible"]
        or gate["provider_calls"] != 0
        or not gate["runtime_stable"]
        or gate["runtime_sha256"] != planner.digest(snapshot)
        or cap["runtime_sha256"] != planner.digest(snapshot)
        or cpu.sha(model) != cap["model_sha256"]
        or cpu.tree(tokenizer) != cap["tokenizer_tree"]
        or cpu.tree(binaries) != cap["native_tree"]
        or cpu.sha(CAPSULE) != cap["capsule_sha256"]
    ):
        raise ValueError("Linux capability or execution artifact binding failed")
    source_paths = (
        "tools/invoice_cpu_trial.py",
        "tools/invoice_gguf_meter.py",
        "tools/invoice_gguf_preflight.py",
        "tools/invoice_paired_native.py",
        "tools/invoice_trial_plan.py",
        "tools/invoice_trial_runner.py",
        "tools/invoice_linux_trial_guard.py",
        "tools/invoice_linux_capability.py",
        "tools/invoice_linux_paired_trial.py",
    )
    sources = {path: cpu.sha(cpu.ROOT / path) for path in source_paths}
    config = {
        "context": CONTEXT,
        "reference_tokenizer": "Qwen/Qwen2.5-1.5B-Instruct tokenizer.json and chat_template, exact revision bound in capability preregistration",
        "input_batch_rule": "largest 32..64 with no GGUF EOG ID at any complete or final input chunk end; otherwise refuse before generation",
        "bound_eog_ids": sorted(paired.EOG_IDS),
        "physical_microbatch": 32,
        "maximum_new_tokens": 32,
        "capsule_sha256": cpu.sha(CAPSULE),
        "capability_receipt_sha256": cpu.sha(capability_receipt),
        "runtime_manifest_sha256": planner.digest(snapshot),
        "source_sha256": sources,
        "rss_ceiling": guard.RSS_CAP,
        "admission_floor": guard.ADMISSION,
        "network_isolation": "bubblewrap unshared network namespace; zero routes and IPv4/IPv6 ENETUNREACH canaries",
        "settings": native.completion_command(
            Path("BIN"), Path("WEIGHT"), 32, CONTEXT, 107
        ),
        "seed_rule": "frozen per-pair seed on both arms; greedy sampler",
        "publication_rule": "Verified requires exact independent readback by the authorized recovery session in the same phase",
        "failure_rule": "invalid model outputs receive no verdict and advance to next arm; unmeasured native binding/technical failure stops schedule after scoring and records pending rows",
        "resource_budget": {
            "pairs": 10,
            "arms": 20,
            "maximum_calls_per_arm": 8,
            "maximum_calls_total": 160,
            "maximum_tokens_per_arm": 4096,
            "maximum_tokens_total": 81920,
            "deadline_seconds_per_arm": 120,
            "maximum_wall_seconds_total": 2400,
            "provider_calls": 0,
            "monetary_spend": 0,
        },
    }
    if prompt_version == "v2":
        config["prompt_version"] = prompt_version
    profile = {
        "model_sha256": cap["model_sha256"],
        "runtime_sha256": planner.digest(snapshot),
        "configuration_sha256": planner.digest(config),
        "seed": 107,
        "max_decisions_per_trial": 8,
        "max_tokens_per_trial": 4096,
        "timeout_seconds_per_trial": 120,
    }
    plan = planner.freeze(profile, 1, prompt_version)
    if len(plan["pairs"]) != 10 or plan["scheduled_trials"] != 20:
        raise ValueError("unexpected paired schedule size")
    return {
        "schema": "runspindle.paired-native-efficacy.linux.v1",
        "model_calls_before_run": 0,
        "config": config,
        "profile": profile,
        "tokenizer_files": cap["tokenizer_tree"],
        "native": cap["native_tree"],
        "capability_preregistration_sha256": cpu.sha(CAPABILITY_WORK / "preregistration.json"),
        "capability_receipt_sha256": cpu.sha(capability_receipt),
        "plan": plan,
    }


def run(
    mode: str,
    binaries: Path,
    model: Path,
    tokenizer: Path,
    work: Path,
    prompt_version: str = "v1",
) -> None:
    guard.configure(Path("/srv/builds/cargo/runspindle-invoice-170-20261207"))
    isolation = guard.require_network_namespace()
    runtime_before = guard.runtime_manifest(binaries, model, tokenizer)
    capability_receipt = CAPABILITY_WORK / "actual/receipt.json"
    frozen = freeze_inputs(
        binaries, model, tokenizer, runtime_before, capability_receipt, prompt_version
    )
    preregistration = work / "preregistration.json"
    if mode == "prepare":
        guard.require_headroom()
        guard.write(preregistration, frozen)
        return
    if json.loads(preregistration.read_bytes()) != frozen:
        raise ValueError("paired Linux preregistration changed")

    paired.native.guarded = guard.guarded
    paired.native.require_headroom = guard.require_headroom
    out = work / "actual"
    out.mkdir()
    backend = paired.NativeTurns(
        binaries, model, tokenizer, out, json.loads(CAPSULE.read_bytes())
    )
    completed: list[dict[str, Any]] = []
    stop_reason: str | None = None

    def record(row: dict[str, Any]) -> None:
        calls = backend.events
        backend.events = []
        row["measurements"] = calls
        count = sum(
            event["native_tokens"]["input"] + event["native_tokens"]["output"]
            for event in calls
            if event["native_tokens"]
        )
        row["usage_reconciled"] = (
            count == row["known_reported_tokens"]
            and len(calls) == row["adapter_calls"]
        )
        cpu.append(out / "trials.jsonl", row)
        completed.append(row)
        if (
            not row["usage_reconciled"]
            or any(event["status"] == "technical_failure" for event in calls)
            or row["status"]
            in (
                "timeout",
                "setup_timeout",
                "setup_failure",
                "fixture_action_failed",
                "over_budget",
            )
        ):
            raise paired.StopSchedule("technical failure or unmatched usage")

    try:
        controller.execute(
            frozen["plan"], deadline_adapter=backend.decide, on_trial=record
        )
    except paired.StopSchedule as exc:
        stop_reason = str(exc)
    runtime_after = guard.runtime_manifest(binaries, model, tokenizer)
    runtime_stable = runtime_before == runtime_after
    if not runtime_stable:
        stop_reason = "runtime drift observed after schedule"
    scheduled = [
        {
            "pair": pair["pair"],
            "case": pair["controls"]["case"],
            "arm": arm["arm"],
            "trial": arm["trial"],
        }
        for pair in frozen["plan"]["pairs"]
        for arm in pair["arms"]
    ]
    cpu.write(
        out / "observations.json",
        {
            "schema": frozen["schema"],
            "prompt_version": prompt_version,
            "preregistration_sha256": cpu.sha(preregistration),
            "profile": frozen["plan"]["profile"],
            "scorer": frozen["plan"]["scorer"],
            "sources": frozen["plan"]["sources"],
            "trials": completed,
            "skipped": scheduled[len(completed) :],
            "scheduled": len(scheduled),
            "stop_reason": stop_reason,
            "runtime_stable": runtime_stable,
            "runtime_before_sha256": planner.digest(runtime_before),
            "runtime_after_sha256": planner.digest(runtime_after),
            "network_isolation": isolation,
            "human_recovery_seconds": None,
            "monetary_cost": 0,
            "provider_calls": 0,
            "repetitions": 1,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "run"))
    parser.add_argument("--prompt-version", choices=("v1", "v2"), default="v1")
    for key in ("binaries", "model", "tokenizer", "work"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    run(
        args.mode,
        args.binaries.resolve(),
        args.model.resolve(),
        args.tokenizer.resolve(),
        args.work.resolve(),
        args.prompt_version,
    )
