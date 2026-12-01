"""One bounded, paired local CPU efficacy schedule, with a separate destination scorer."""

from __future__ import annotations

import argparse
import importlib
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from tools import invoice_cpu_trial as cpu
from tools import invoice_gguf_preflight as native
from tools import invoice_trial_plan as planner
from tools import invoice_trial_runner as controller
from tools.invoice_gguf_meter import measured_action, native_log_records

EVIDENCE = cpu.ROOT / "docs/experiments"
CAPSULE = EVIDENCE / "invoice-capability-capsule-v2.json"
GATE = EVIDENCE / "invoice-capability-observations-v3.json"
CONTEXT = 4096


# All six EOG IDs printed by this pinned Q5_K_M model and binary in the original logs.
EOG_IDS = frozenset({128247, 151643, 151645, 151662, 151663, 151664})


def prompt_batch(ids: list[int]) -> int:
    if not ids or ids[-1] in EOG_IDS:
        raise ValueError("no safe final input chunk")
    for size in range(64, 31, -1):
        if all(ids[end - 1] not in EOG_IDS for end in range(size, len(ids) + 1, size)):
            return size
    raise ValueError("no admissible logical input batch")


def verify_prompt_batches(raw: bytes, length: int, batch: int, maximum: int) -> None:
    """Require native pre-sampling configuration, input offsets and decoded positions."""
    starts = []
    decoded = []
    config = []
    eogs = []
    for entry in native_log_records(raw):
        msg = entry["msg"]
        if entry["level"] == "info":
            if msg.startswith("generate: n_ctx ="):
                config.append(msg)
            eog = re.fullmatch(r"print_info: EOG token\s*= (\d+) '[^']*'\n", msg)
            if eog:
                eogs.append(int(eog[1]))
        if entry["level"] != "debug":
            continue
        if msg.startswith("n_remain:"):
            break
        inp = re.fullmatch(r"embd_inp.size\(\): (\d+), n_consumed: (\d+)\n", msg)
        if inp:
            starts.append((int(inp[1]), int(inp[2])))
        past = re.fullmatch(r"n_past = (\d+)\n", msg)
        if past:
            decoded.append(int(past[1]))
    offsets = list(range(0, length, batch))
    if (
        config
        != [
            f"generate: n_ctx = {CONTEXT}, n_batch = {batch}, n_predict = {maximum}, n_keep = 0\n"
        ]
        or sorted(eogs) != sorted(EOG_IDS)
        or starts != [(length, start) for start in offsets]
        or decoded != [min(start + batch, length) for start in offsets]
    ):
        raise ValueError("native input configuration or prompt processing mismatch")


def render_messages(
    request: dict[str, Any], capsule: dict[str, Any]
) -> list[dict[str, str]]:
    fields = ("task", "phase", "dispatch_evidence", "history")
    facts = {field: request[field] for field in fields}
    payload = dict(
        instruction=capsule["input_instruction"],
        definitions=capsule["glossary"],
        facts=facts,
    )
    return [
        {"role": "system", "content": capsule["input_system"]},
        {
            "role": "user",
            "content": json.dumps(payload, sort_keys=True, separators=(",", ":")),
        },
    ]


def allowance(full_prompt: int, remaining: int) -> int:
    allowed = min(32, remaining - full_prompt, CONTEXT - full_prompt)
    if full_prompt < 1 or not 0 < remaining <= 4096:
        raise ValueError("invalid remaining budget")
    if full_prompt > CONTEXT - 4 or allowed < 1:
        raise controller.InsufficientTokenBudget
    return allowed


class NativeTurns:
    def __init__(
        self,
        binaries: Path,
        model: Path,
        tokenizer: Path,
        output: Path,
        capsule: dict[str, Any],
    ):
        self.binaries = binaries
        self.model = model
        self.output = output
        self.capsule = capsule
        config = json.loads((tokenizer / "tokenizer_config.json").read_bytes())
        environment = importlib.import_module(
            "jinja2.sandbox"
        ).ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        self.template = environment.from_string(config["chat_template"])
        self.tokenizer = importlib.import_module("tokenizers").Tokenizer.from_file(
            str(tokenizer / "tokenizer.json")
        )
        self.events: list[dict[str, Any]] = []
        self.index = 0

    def render_prompt(self, messages: list[dict[str, str]]) -> tuple[str, list[int]]:
        # The controller always supplies one system message and one serialized user task.
        if (
            type(messages) is not list
            or len(messages) != 2
            or any(
                type(message) is not dict
                or set(message) != {"role", "content"}
                or message["role"] != role
                or type(message["content"]) is not str
                for message, role in zip(messages, ("system", "user"))
            )
        ):
            raise ValueError("invalid paired decision messages")
        prompt = self.template.render(
            messages=messages, tools=None, add_generation_prompt=True
        )
        ids = self.tokenizer.encode(prompt, add_special_tokens=False).ids
        return prompt, ids

    def decide(self, request: dict[str, Any], deadline: float) -> dict[str, Any]:
        self.index += 1
        stem = self.output / f"turn-{self.index:03d}"
        messages = render_messages(request, self.capsule)
        prompt, ids = self.render_prompt(messages)
        path = stem.with_suffix(".txt")
        with path.open("x") as stream:
            stream.write(prompt)
        row: dict[str, Any] = dict(
            index=self.index,
            prompt_sha256=cpu.sha(path),
            messages_sha256=planner.digest(messages),
            token_ids_sha256=planner.digest(ids),
            full_prompt_tokens=len(ids),
            remaining_tokens=request["remaining_tokens"],
            seed=request["seed"],
            phase=request["phase"],
            history_length=len(request["history"]),
            native_tokens=None,
            started_generation=False,
        )
        try:
            try:
                maximum = allowance(len(ids), request["remaining_tokens"])
            except controller.InsufficientTokenBudget:
                row["status"] = "insufficient_token_budget"
                raise
            row["maximum_new"] = maximum
            row["vocabulary_worker"] = {}
            tok_stem = Path(str(stem) + "-tokenize")
            native.guarded(
                [
                    str(self.binaries / "llama-tokenize"),
                    "-m",
                    str(self.model),
                    "--offline",
                    "--stdin",
                    "--ids",
                    "--no-escape",
                ],
                path,
                tok_stem,
                deadline - time.monotonic(),
                row["vocabulary_worker"],
            )
            native_ids = json.loads(tok_stem.with_suffix(".out").read_bytes())
            if native_ids != ids:
                raise ValueError("native and reference tokenizer disagree")
            batch = prompt_batch(native_ids)
            row["input_batch_size"] = batch
            args = native.completion_command(
                self.binaries,
                self.model,
                maximum,
                CONTEXT,
                request["seed"],
                batch,
            )
            row["generation_worker"] = {}
            row["started_generation"] = True
            native.guarded(
                args, path, stem, deadline - time.monotonic(), row["generation_worker"]
            )
            output = stem.with_suffix(".out")
            raw = output.read_bytes()
            verify_prompt_batches(raw, len(ids), batch, maximum)
            met = measured_action(raw, len(ids), maximum)
            if time.monotonic() >= deadline:
                raise TimeoutError("trial deadline after accounting")
            row.update(
                status="measured",
                action_format=met["action_format"],
                action=met["action"],
                native_tokens={
                    "input": met["input_tokens"],
                    "output": met["output_tokens"],
                },
                private_diagnostics_sha256=cpu.sha(output),
            )
            return dict(
                decision=met["action"],
                input_tokens=met["input_tokens"],
                output_tokens=met["output_tokens"],
            )
        except controller.InsufficientTokenBudget:
            raise
        except (
            RuntimeError,
            ValueError,
            TimeoutError,
            OSError,
            subprocess.SubprocessError,
        ) as exc:
            row["status"] = "technical_failure"
            row["reason"] = (
                str(exc)
                if type(exc) in (ValueError, RuntimeError, TimeoutError)
                else type(exc).__name__
            )
            raise ValueError("native measurement failed") from exc
        finally:
            cpu.append(self.output / "measurements.jsonl", row)
            self.events.append(row)


def freeze_inputs(
    binaries: Path, model: Path, tokenizer: Path, snapshot: Path
) -> dict[str, Any]:
    cap = json.loads(
        (EVIDENCE / "invoice-capability-preregistration-v3.json").read_bytes()
    )
    gate = json.loads(GATE.read_bytes())
    if (
        cpu.sha(GATE)
        != "a58bcd2530b5cc77987e911bc28920957f33ee3fefbc0fe2bb749c3529d2f498"
        or not gate["gate"]["eligible"]
        or cpu.sha(snapshot) != gate["runtime_after_sha256"]
        or cpu.sha(model) != cap["model_sha256"]
        or cpu.tree(tokenizer) != cap["tokenizer_files"]
        or cpu.tree(binaries) != cap["native"]
        or cpu.sha(CAPSULE) != cap["capsule_sha256"]
    ):
        raise ValueError("capability or execution artifact binding failed")
    sources = {
        p: cpu.sha(cpu.ROOT / p)
        for p in (
            "tools/invoice_paired_native.py",
            "tools/invoice_gguf_meter.py",
            "tools/invoice_gguf_preflight.py",
            "tools/invoice_cpu_trial.py",
            "tools/invoice_runtime_snapshot.py",
        )
    }
    config = dict(
        context=CONTEXT,
        reference_tokenizer="pinned upstream Qwen chat template and tokenizer.json via Jinja2 and tokenizers",
        input_batch_rule="largest 32..64 with no GGUF EOG ID at any complete or final input chunk end; otherwise refuse before generation",
        bound_eog_ids=sorted(EOG_IDS),
        physical_microbatch=32,
        maximum_new_tokens=32,
        capsule_sha256=cpu.sha(CAPSULE),
        capability_receipt_sha256=cpu.sha(GATE),
        runtime_manifest_sha256=cpu.sha(snapshot),
        source_sha256=sources,
        rss_ceiling=native.RSS_CAP,
        admission_floor=native.ADMISSION,
        settings=native.completion_command(
            Path("BIN"), Path("WEIGHT"), 32, CONTEXT, 107
        ),
        seed_rule="frozen per-pair seed on both arms; greedy sampler",
        publication_rule="Verified requires exact independent readback by the authorized recovery session in the same phase",
        failure_rule="invalid model outputs receive no verdict and advance to next arm; unmeasured native binding/technical failure stops schedule after scoring and records pending rows",
    )
    profile = dict(
        model_sha256=cap["model_sha256"],
        runtime_sha256=cpu.sha(snapshot),
        configuration_sha256=planner.digest(config),
        seed=107,
        max_decisions_per_trial=8,
        max_tokens_per_trial=4096,
        timeout_seconds_per_trial=120,
    )
    return dict(
        schema="runspindle.paired-native-efficacy.v4",
        model_calls_before_run=0,
        config=config,
        tokenizer_files=cap["tokenizer_files"],
        native=cap["native"],
        plan=planner.freeze(profile, 1),
    )


class StopSchedule(Exception):
    pass


def run(mode: str, binaries: Path, model: Path, tokenizer: Path, work: Path) -> None:
    cpu.check_isolation()
    snapshot = work / "runtime-before.json"
    frozen = freeze_inputs(binaries, model, tokenizer, snapshot)
    freeze_path = work / "preregistration.json"
    if mode == "prepare":
        native.require_headroom()
        cpu.write(freeze_path, frozen)
        return
    if json.loads(freeze_path.read_bytes()) != frozen:
        raise ValueError("paired preregistration changed")
    out = work / "actual"
    out.mkdir()
    backend = NativeTurns(
        binaries, model, tokenizer, out, json.loads(CAPSULE.read_bytes())
    )
    completed = []
    stop_reason = None

    def record(row: dict[str, Any]) -> None:
        calls = backend.events
        backend.events = []
        row["measurements"] = calls
        count = sum(
            e["native_tokens"]["input"] + e["native_tokens"]["output"]
            for e in calls
            if e["native_tokens"]
        )
        consistent = (
            count == row["known_reported_tokens"] and len(calls) == row["adapter_calls"]
        )
        row["usage_reconciled"] = consistent
        cpu.append(out / "trials.jsonl", row)
        completed.append(row)
        if (
            not consistent
            or any(c["status"] == "technical_failure" for c in calls)
            or row["status"]
            in (
                "timeout",
                "setup_timeout",
                "setup_failure",
                "fixture_action_failed",
                "over_budget",
            )
        ):
            raise StopSchedule("technical failure or unmatched usage")

    try:
        controller.execute(
            frozen["plan"], deadline_adapter=backend.decide, on_trial=record
        )
    except StopSchedule as exc:
        stop_reason = str(exc)
    plan = frozen["plan"]
    scheduled = [
        dict(pair=q["pair"], case=q["controls"]["case"], arm=a["arm"], trial=a["trial"])
        for q in plan["pairs"]
        for a in q["arms"]
    ]
    missing = scheduled[len(completed) :]
    cpu.write(
        out / "observations.json",
        dict(
            schema=frozen["schema"],
            preregistration_sha256=cpu.sha(freeze_path),
            profile=plan["profile"],
            scorer=plan["scorer"],
            sources=plan["sources"],
            trials=completed,
            skipped=missing,
            scheduled=len(scheduled),
            stop_reason=stop_reason,
            human_recovery_seconds=None,
            monetary_cost=None,
            provider_calls=0,
            repetitions=1,
        ),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("prepare", "run"))
    for field in ("binaries", "model", "tokenizer", "work"):
        ap.add_argument(field, type=Path)
    a = ap.parse_args()
    run(
        a.mode,
        a.binaries.resolve(),
        a.model.resolve(),
        a.tokenizer.resolve(),
        a.work.resolve(),
    )
