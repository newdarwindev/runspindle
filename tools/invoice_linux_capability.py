"""Frozen, no-egress Linux capability gate for the pinned GGUF model."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import time
from pathlib import Path
from typing import Any

from tools import invoice_cpu_trial as cpu
from tools import invoice_gguf_preflight as native
from tools import invoice_instruction_gate as instruction_gate
from tools import invoice_linux_trial_guard as guard
from tools import invoice_trial_plan as planner
from tools.invoice_gguf_meter import measured_action

CAPSULE = cpu.ROOT / "docs/experiments/invoice-capability-capsule-v2.json"
MODEL_SHA256 = "b46661073c18e5b56a41fa320975f866a00def1ff08feef4718e013258896f8c"
NATIVE_CONTEXT = 256


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _prompts(tokenizer_dir: Path, capsule: dict[str, Any]) -> list[dict[str, Any]]:
    config = json.loads((tokenizer_dir / "tokenizer_config.json").read_bytes())
    env = importlib.import_module("jinja2.sandbox").ImmutableSandboxedEnvironment(
        trim_blocks=True, lstrip_blocks=True
    )
    template = env.from_string(config["chat_template"])
    tokenizer = importlib.import_module("tokenizers").Tokenizer.from_file(
        str(tokenizer_dir / "tokenizer.json")
    )
    prompts = []
    for card in capsule["cards"]:
        payload = json.dumps(
            {
                "instruction": capsule["input_instruction"],
                "definitions": capsule["glossary"],
                "facts": card["facts"],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        messages = [
            {"role": "system", "content": capsule["input_system"]},
            {"role": "user", "content": payload},
        ]
        prompt = template.render(
            messages=messages, tools=None, add_generation_prompt=True
        )
        ids = tokenizer.encode(prompt, add_special_tokens=False).ids
        if not 1 < len(ids) < NATIVE_CONTEXT - 32:
            raise ValueError("capability prompt exceeds the pinned context")
        prompts.append({"card": card, "prompt": prompt, "ids": ids})
    return prompts


def freeze(
    binaries: Path,
    model: Path,
    tokenizer_dir: Path,
    work: Path,
    runtime: dict[str, Any],
) -> dict[str, Any]:
    capsule = json.loads(CAPSULE.read_bytes())
    if cpu.sha(model) != MODEL_SHA256:
        raise ValueError("pinned Q5_K_M model digest mismatch")
    if binaries.name != "llama-b12894" or not (binaries / "llama-completion").is_file():
        raise ValueError("pinned llama.cpp completion binary unavailable")
    prompt_rows = []
    for prompt in _prompts(tokenizer_dir, capsule):
        prompt_rows.append(
            {
                "card": prompt["card"]["id"],
                "prompt_sha256": sha_bytes(prompt["prompt"].encode()),
                "ids_sha256": planner.digest(prompt["ids"]),
                "input_tokens": len(prompt["ids"]),
            }
        )
    total_input = sum(row["input_tokens"] for row in prompt_rows)
    sources = {
        path: cpu.sha(cpu.ROOT / path)
        for path in (
            "tools/invoice_cpu_trial.py",
            "tools/invoice_gguf_meter.py",
            "tools/invoice_gguf_preflight.py",
            "tools/invoice_instruction_gate.py",
            "tools/invoice_linux_trial_guard.py",
            "tools/invoice_linux_capability.py",
            "tools/invoice_trial_plan.py",
        )
    }
    return {
        "schema": "runspindle.invoice-linux-capability.v1",
        "model_sha256": cpu.sha(model),
        "runtime_sha256": planner.digest(runtime),
        "runtime": runtime,
        "native_tree": cpu.tree(binaries),
        "tokenizer_tree": cpu.tree(tokenizer_dir),
        "capsule_sha256": cpu.sha(CAPSULE),
        "source_sha256": sources,
        "context": NATIVE_CONTEXT,
        "maximum_new_tokens": 32,
        "seed": 107,
        "prompts": prompt_rows,
        "eligibility": capsule["eligibility"],
        "resource_budget": {
            "maximum_model_calls": 8,
            "maximum_generated_tokens": 256,
            "maximum_input_tokens": total_input,
            "maximum_total_tokens": total_input + 256,
            "deadline_seconds_per_card": 120,
            "deadline_seconds_total": 960,
            "provider_calls": 0,
            "monetary_spend": 0,
        },
        "model_calls_before_run": 0,
    }


def run(
    mode: str, binaries: Path, model: Path, tokenizer_dir: Path, work: Path
) -> None:
    guard.configure(ASSET_ROOT)
    isolation = guard.require_network_namespace()
    before = guard.runtime_manifest(binaries, model, tokenizer_dir)
    frozen = freeze(binaries, model, tokenizer_dir, work, before)
    prereg = work / "preregistration.json"
    if mode == "prepare":
        guard.require_headroom()
        guard.write(prereg, frozen)
        return
    if json.loads(prereg.read_bytes()) != frozen:
        raise RuntimeError("capability preregistration changed")

    out = work / "actual"
    out.mkdir()
    capsule = json.loads(CAPSULE.read_bytes())
    prompts = _prompts(tokenizer_dir, capsule)
    rows = []
    generation_calls = 0
    tokenizer_processes = 0
    run_started = time.monotonic()
    run_deadline = run_started + frozen["resource_budget"]["deadline_seconds_total"]
    for prompt_row, frozen_row in zip(prompts, frozen["prompts"], strict=True):
        card = prompt_row["card"]
        prompt = prompt_row["prompt"]
        ids = prompt_row["ids"]
        if (
            card["id"] != frozen_row["card"]
            or sha_bytes(prompt.encode()) != frozen_row["prompt_sha256"]
            or planner.digest(ids) != frozen_row["ids_sha256"]
        ):
            raise RuntimeError("capability input changed after freeze")
        path = out / (card["id"] + ".txt")
        path.write_text(prompt)
        row: dict[str, Any] = {
            "id": card["id"],
            "expected": card["expected"],
            "action": None,
            "action_format": "unavailable",
            "exact": False,
            "prompt_sha256": sha_bytes(prompt.encode()),
            "input_tokens": len(ids),
            "tokenizer_process_started": False,
            "generation_process_started": False,
        }
        started = time.monotonic()
        card_deadline = min(
            run_deadline,
            started + frozen["resource_budget"]["deadline_seconds_per_card"],
        )
        try:
            tok_prefix = out / (card["id"] + "-tokenize")
            row["tokenizer_process_started"] = True
            tokenizer_processes += 1
            row["tokenizer_worker"] = {}
            guard.guarded(
                [
                    str(binaries / "llama-tokenize"),
                    "-m",
                    str(model),
                    "--offline",
                    "--stdin",
                    "--ids",
                    "--no-escape",
                ],
                path,
                tok_prefix,
                card_deadline - time.monotonic(),
                row["tokenizer_worker"],
            )
            native_ids = json.loads(tok_prefix.with_suffix(".out").read_bytes())
            if native_ids != ids:
                raise ValueError("upstream and embedded tokenizers disagree")
            prefix = out / card["id"]
            row["generation_process_started"] = True
            generation_calls += 1
            row["generation_worker"] = {}
            guard.guarded(
                native.completion_command(binaries, model, 32, NATIVE_CONTEXT, 107),
                path,
                prefix,
                card_deadline - time.monotonic(),
                row["generation_worker"],
            )
            result = measured_action(
                prefix.with_suffix(".out").read_bytes(), len(ids), 32
            )
            answer = result.pop("action")
            choice = answer["action"] if answer else None
            row.update(
                result,
                action=choice,
                action_format=result["action_format"],
                exact=choice == card["expected"],
            )
        except (OSError, RuntimeError, TimeoutError, ValueError, KeyError) as exc:
            row["technical_failure"] = type(exc).__name__
        row["wall_seconds"] = time.monotonic() - started
        row["network_isolation"] = isolation
        cpu.append(out / "cards.jsonl", row)
        rows.append(row)
        if "technical_failure" in row:
            break
        if time.monotonic() >= run_deadline:
            break
    after = guard.runtime_manifest(binaries, model, tokenizer_dir)
    if after != before:
        raise RuntimeError("runtime drift across capability preflight")
    total_tokens = sum(
        row.get("input_tokens", 0) + row.get("output_tokens", 0) for row in rows
    )
    elapsed_total = time.monotonic() - run_started
    budget_compliant = (
        generation_calls <= frozen["resource_budget"]["maximum_model_calls"]
        and tokenizer_processes <= frozen["resource_budget"]["maximum_model_calls"]
        and total_tokens <= frozen["resource_budget"]["maximum_total_tokens"]
        and elapsed_total <= frozen["resource_budget"]["deadline_seconds_total"]
    )
    scored = instruction_gate.qualify(rows, frozen["eligibility"])
    if not budget_compliant:
        scored["eligible"] = False
    result = {
        "schema": frozen["schema"],
        "preregistration_sha256": cpu.sha(prereg),
        "runtime_sha256": frozen["runtime_sha256"],
        "rows": rows,
        "gate": scored,
        "model_calls": generation_calls,
        "tokenizer_processes": tokenizer_processes,
        "total_tokens": total_tokens,
        "wall_seconds_total": elapsed_total,
        "budget_compliant": budget_compliant,
        "provider_calls": 0,
        "evaluation_arms_run": 0,
        "monetary_cost": None,
        "human_recovery_seconds": None,
        "runtime_stable": True,
    }
    cpu.write(out / "receipt.json", result)
    if not result["gate"]["eligible"]:
        raise RuntimeError("pinned Linux model capability gate failed")


ASSET_ROOT = Path("/srv/builds/cargo/runspindle-invoice-170-20261207")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("prepare", "run"))
    ap.add_argument("binaries", type=Path)
    ap.add_argument("model", type=Path)
    ap.add_argument("tokenizer", type=Path)
    ap.add_argument("work", type=Path)
    args = ap.parse_args()
    run(
        args.mode,
        args.binaries.resolve(),
        args.model.resolve(),
        args.tokenizer.resolve(),
        args.work.resolve(),
    )
