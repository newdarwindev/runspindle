"""One preregistered, unassisted CPU invoice pilot using a local safetensors checkpoint."""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import importlib
import json
import os
import platform
import socket
import sys
import sysconfig
import time
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

from tools import invoice_trial_runner
from tools.invoice_trial_plan import decision, digest, freeze

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "docs/experiments/invoice-cpu-profile.json"


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def deny_network_probe() -> None:
    # Only loopback canaries; an unattached or differently configured sandbox fails.
    for family, address in (
        (socket.AF_INET, ("127.0.0.1", 1)),
        (socket.AF_INET6, ("::1", 1)),
    ):
        with socket.socket(family, socket.SOCK_STREAM) as channel:
            if channel.connect_ex(address) != errno.EPERM:
                raise RuntimeError("OS outbound network denial unverified")


def verify_model(root: Path, config: dict[str, Any]) -> None:
    if {p.name for p in root.iterdir()} != set(config["files"]):
        raise ValueError("unexpected model files")
    for name, record in config["files"].items():
        path = root / name
        if (
            path.is_symlink()
            or path.stat().st_size != record["bytes"]
            or sha(path) != record["sha256"]
        ):
            raise ValueError("model artifact verification failed: " + name)
    if "license: apache-2.0" not in (root / "README.md").read_text().split("---")[1]:
        raise ValueError("upstream license marker unavailable")


def tree(root: Path) -> dict[str, Any]:
    entries: dict[str, Any] = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            # Bind link target bytes where available, independently of the host's path prefix.
            entries[relative] = ["link", sha(path) if path.is_file() else path.name]
        elif path.is_file():
            entries[relative] = sha(path)
    return {"files": len(entries), "sha256": digest(entries)}


def architecture(config: dict[str, Any]) -> str:
    name = config.get("architecture", "LlamaForCausalLM")
    if name not in {"LlamaForCausalLM", "Qwen2ForCausalLM"}:
        raise ValueError("unrecognized local model implementation")
    return str(name)


def runtime_identity(name: str = "LlamaForCausalLM") -> dict[str, Any]:
    torch = importlib.import_module("torch")
    transformers = importlib.import_module("transformers")
    # Load the exact model implementation and its native dependencies without weights.
    getattr(transformers, name)
    native = ctypes.CDLL(None)
    native._dyld_get_image_name.argtypes = [ctypes.c_uint32]
    native._dyld_get_image_name.restype = ctypes.c_char_p
    libraries = []
    for index in range(native._dyld_image_count()):
        path = Path(os.fsdecode(native._dyld_get_image_name(index)))
        if path.is_file() and not str(path).startswith(("/System/", "/usr/lib/")):
            libraries.append([path.name, sha(path)])
    return {
        "python": sys.version.split()[0],
        "executable_sha256": sha(Path(sys.executable)),
        "torch": str(torch.__version__),
        "packages": {
            k: version(k)
            for k in (
                "transformers",
                "safetensors",
                "tokenizers",
                "huggingface-hub",
                "numpy",
            )
        },
        "base_interpreter_tree": tree(Path(sys.base_prefix).resolve()),
        "environment_packages": tree(Path(sysconfig.get_path("purelib")).resolve()),
        "loaded_non_system_libraries": sorted(libraries),
        "kernel": platform.release(),
        "macos": platform.mac_ver()[0],
        "machine": platform.machine(),
    }


def build_profile(
    runtime: dict[str, Any], config: dict[str, Any], path: Path = CONFIG
) -> dict[str, Any]:
    return dict(
        model_sha256=config["files"]["model.safetensors"]["sha256"],
        runtime_sha256=digest(runtime),
        configuration_sha256=sha(path),
        **{
            k: config[k]
            for k in (
                "seed",
                "max_decisions_per_trial",
                "max_tokens_per_trial",
                "timeout_seconds_per_trial",
            )
        },
    )


def append(path: Path, record: dict[str, Any]) -> None:
    with path.open("a") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def classify_action(text: str) -> tuple[object, str]:
    def reject_constant(_: str) -> None:
        raise ValueError("non-JSON numeric constant")

    try:
        # Tuples preserve duplicate object keys and distinguish objects from arrays.
        pairs = json.loads(
            text, object_pairs_hook=tuple, parse_constant=reject_constant
        )
    except ValueError:
        return None, "invalid_json"
    if type(pairs) is not tuple or len(pairs) != 1:
        return None, "invalid_action"
    proposed = dict(pairs)
    try:
        decision(proposed)
    except ValueError:
        return None, "invalid_action"
    return proposed, "allowed_action"


@dataclass(frozen=True)
class CPUDecision:
    model: Path
    meter: Path
    config_path: Path = CONFIG

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        cpu = time.process_time()
        started = time.monotonic()
        deny_network_probe()
        torch = importlib.import_module("torch")
        transformers = importlib.import_module("transformers")

        cfg = json.loads(self.config_path.read_bytes())
        if sha(self.config_path) != request["profile"]["configuration_sha256"]:
            raise RuntimeError("configuration changed")
        verify_model(self.model, cfg)
        torch.set_num_threads(cfg["cpu_threads"])
        torch.set_num_interop_threads(1)
        torch.manual_seed(request["seed"])
        torch.use_deterministic_algorithms(True)
        tokenizer = transformers.AutoTokenizer.from_pretrained(
            self.model, local_files_only=True, trust_remote_code=False, token=False
        )
        payload = json.dumps(
            {k: request[k] for k in cfg["prompt_fields"]},
            sort_keys=True,
            separators=(",", ":"),
        )
        messages = [
            {"role": "system", "content": cfg["system"]},
            {"role": "user", "content": payload},
        ]
        ids = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=False
        )
        allowed = min(cfg["max_new_tokens"], request["remaining_tokens"] - len(ids))
        if allowed < 1:
            append(
                self.meter,
                dict(
                    kind="prompt_exceeds_remaining_budget",
                    prompt_tokens=len(ids),
                    input_tokens=0,
                    output_tokens=0,
                    cpu_seconds=time.process_time() - cpu,
                ),
            )
            # The scorer records no verdict. No forward pass was made here.
            return {"decision": None, "input_tokens": 0, "output_tokens": 0}
        model = (
            getattr(transformers, architecture(cfg))
            .from_pretrained(
                self.model,
                local_files_only=True,
                token=False,
                use_safetensors=True,
                dtype=torch.float32,
                attn_implementation=cfg["attention"],
            )
            .to("cpu")
            .eval()
        )
        settings = transformers.GenerationConfig(
            do_sample=False,
            num_beams=1,
            num_return_sequences=1,
            max_new_tokens=allowed,
            use_cache=True,
            eos_token_id=tokenizer.eos_token_id,
            pad_token_id=tokenizer.eos_token_id,
            bos_token_id=tokenizer.bos_token_id,
        )
        tokens = torch.tensor([ids], dtype=torch.long, device="cpu")
        # Durable start before crossing the model boundary, including when the worker dies.
        append(
            self.meter,
            dict(
                kind="started",
                prompt_sha256=digest(messages),
                input_tokens=len(ids),
                max_new_tokens=allowed,
            ),
        )
        inference_start = time.process_time()
        with torch.inference_mode():
            generated = model.generate(
                input_ids=tokens,
                attention_mask=torch.ones_like(tokens),
                generation_config=settings,
            )
        if generated.shape[0] != 1 or not torch.equal(
            generated[0, : len(ids)], tokens[0]
        ):
            raise RuntimeError("unexpected backend sequence")
        continuation = generated[0, len(ids) :].tolist()
        output = len(continuation)
        if not 1 <= output <= allowed:
            raise RuntimeError("backend token ceiling violated")
        value = tokenizer.decode(continuation, skip_special_tokens=True)
        classification = {}
        if cfg.get("classify_action"):
            proposal, status = classify_action(value)
            classification["action_format"] = status
        else:
            try:
                proposal = json.loads(value)
            except ValueError:
                proposal = None
        append(
            self.meter,
            dict(
                kind="finished",
                **classification,
                input_tokens=len(ids),
                output_tokens=output,
                output_sha256=hashlib.sha256(value.encode()).hexdigest(),
                cpu_seconds=time.process_time() - cpu,
                inference_cpu_seconds=time.process_time() - inference_start,
                wall_seconds=time.monotonic() - started,
            ),
        )
        return dict(decision=proposal, input_tokens=len(ids), output_tokens=output)


def write(path: Path, obj: Any) -> None:
    with path.open("x") as stream:
        json.dump(obj, stream, indent=2, sort_keys=True)
        stream.write("\n")


def check_isolation() -> None:
    deny_network_probe()
    if (
        not sys.dont_write_bytecode
        or not sys.pycache_prefix
        or any(
            os.environ.get(k) != "1"
            for k in (
                "HF_HUB_OFFLINE",
                "HF_HUB_DISABLE_TELEMETRY",
                "HF_HUB_DISABLE_IMPLICIT_TOKEN",
            )
        )
    ):
        raise RuntimeError("insufficient offline runtime isolation")


def verify_runtime_after(
    runtime: dict[str, Any], name: str = "LlamaForCausalLM"
) -> None:
    after = runtime_identity(name)
    before_native = {tuple(row) for row in runtime["loaded_non_system_libraries"]}
    after_native = {tuple(row) for row in after["loaded_non_system_libraries"]}
    # The parent also imports the standard multiprocessing launcher while executing.
    # Its extensions are covered by the complete Python and environment trees.
    after["loaded_non_system_libraries"] = runtime["loaded_non_system_libraries"]
    if after != runtime or not before_native.issubset(after_native):
        raise RuntimeError("runtime drift observed; qualification stopped")


def run(model: Path, work: Path, prepare: bool) -> None:
    check_isolation()
    cfg = json.loads(CONFIG.read_bytes())
    verify_model(model, cfg)
    runtime = runtime_identity()
    profile = build_profile(runtime, cfg)
    plan = freeze(profile, cfg["repetitions"])
    freeze_path = work / "preregistration.json"
    frozen = dict(
        runtime=runtime,
        monitor_sha256=sha(Path(__file__)),
        controller_sha256=sha(ROOT / "tools/invoice_trial_runner.py"),
        config_sha256=sha(CONFIG),
        plan=plan,
        model_calls_before_run=0,
    )
    if prepare:
        write(freeze_path, frozen)
        return
    if json.loads(freeze_path.read_bytes()) != frozen:
        raise RuntimeError("runtime, model, plan or configuration changed since freeze")
    # This directory is the single-run guard; do not resume or rerun this pilot.
    output = work / "actual"
    output.mkdir()
    meter = output / "usage.jsonl"
    meter.touch(exist_ok=False)
    previous = 0

    def record(row: dict[str, Any]) -> None:
        nonlocal previous
        all_events = [json.loads(line) for line in meter.read_text().splitlines()]
        events = all_events[previous:]
        previous = len(all_events)
        starts = [event for event in events if event["kind"] == "started"]
        finishes = [event for event in events if event["kind"] == "finished"]
        row["meter"] = events
        append(output / "trials.jsonl", row)
        if (
            len(starts) != len(finishes)
            or len(finishes) != row["adapter_calls"]
            or row["status"]
            in {
                "over_budget",
                "timeout",
                "setup_timeout",
                "setup_failure",
                "fixture_action_failed",
            }
            or row["tokens"]
            != sum(e["input_tokens"] + e["output_tokens"] for e in finishes)
        ):
            raise RuntimeError(
                "incomplete or inconsistent measured bounds; pilot stopped"
            )

    receipt = invoice_trial_runner.execute(
        plan, CPUDecision(model, meter), on_trial=record
    )
    verify_runtime_after(runtime)
    receipt.update(
        evidence_class="one real local CPU model repeat on disposable synthetic destinations",
        model=cfg["model"],
        model_revision=cfg["revision"],
        configuration_sha256=sha(CONFIG),
        runtime_sha256=digest(runtime),
        repetitions=1,
        human_recovery_seconds=None,
        provider_calls=0,
        monetary_cost=None,
    )
    write(output / "receipt.json", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "run"])
    parser.add_argument("model", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    run(args.model.resolve(), args.work.resolve(), args.mode == "prepare")
