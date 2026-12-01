"""Perform one frozen no-egress GGUF capability gate on macOS."""

from __future__ import annotations

import argparse
import ctypes
import errno
import importlib
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from tools import invoice_cpu_trial as cpu
from tools.invoice_gguf_meter import measured_action
from tools.invoice_instruction_gate import qualify
from tools.invoice_trial_plan import digest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/experiments"
CAPSULE = EVIDENCE / "invoice-capability-capsule-v2.json"
GUARD = EVIDENCE / "invoice-capability-guard-v2.json"
GIB = 1024**3
RSS_CAP = 9 * GIB // 4
ADMISSION = 7 * GIB // 2
OUTPUT_CAP = 1 << 20
NATIVE_CONTEXT = 256


def headroom() -> dict[str, int]:
    result = subprocess.check_output(["/usr/bin/vm_stat"], text=True, timeout=5)
    match = re.search(r"page size of (\d+)", result)
    if not match:
        raise ValueError("unrecognized VM statistics")
    counts = dict(re.findall(r"^([^:]+):\s+(\d+)", result, re.M))
    available = int(match[1]) * sum(
        int(counts[k]) for k in ("Pages free", "Pages inactive", "Pages speculative")
    )
    pressure = int(
        subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            text=True,
            timeout=5,
        )
    )
    return {"available_bytes": available, "pressure": pressure}


def require_headroom() -> dict[str, int]:
    state = headroom()
    if state["pressure"] != 1 or state["available_bytes"] < ADMISSION:
        raise RuntimeError("host headroom unavailable")
    return state


def guarded(
    command: list[str],
    stdin: Path,
    prefix: Path,
    timeout: float,
    measurements: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record = measurements if measurements is not None else {}
    start = time.monotonic()
    if timeout <= 0:
        raise TimeoutError("native deadline")
    admission = headroom()
    record.update(
        admission=admission,
        last_host_state=admission,
        last_rss_bytes=None,
        observed_rss_bytes=0,
        peak_rss_bytes=None,
        process_reaped=False,
    )
    if admission["pressure"] != 1 or admission["available_bytes"] < ADMISSION:
        raise RuntimeError("host headroom unavailable")
    stdout, stderr = prefix.with_suffix(".out"), prefix.with_suffix(".err")
    with stdin.open("rb") as inp, stdout.open("xb") as out, stderr.open("xb") as err:
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        p = subprocess.Popen(
            command, stdin=inp, stdout=out, stderr=err, start_new_session=True
        )
        reaped = False
        try:
            while True:
                pid, status, usage = os.wait4(p.pid, os.WNOHANG)
                if pid:
                    reaped = True
                    break
                if time.monotonic() - start >= timeout:
                    raise TimeoutError("native deadline")
                if stdout.stat().st_size + stderr.stat().st_size > OUTPUT_CAP:
                    raise RuntimeError("native output ceiling")
                state = headroom()
                record["last_host_state"] = state
                if state["pressure"] != 1 or state["available_bytes"] < GIB:
                    raise RuntimeError("native host pressure")
                info = ctypes.create_string_buffer(96)
                size = libproc.proc_pidinfo(p.pid, 4, 0, info, len(info))
                if size == len(info):
                    rss = int.from_bytes(info.raw[8:16], "little")
                    record["last_rss_bytes"] = rss
                    record["observed_rss_bytes"] = max(
                        record["observed_rss_bytes"], rss
                    )
                    if rss > RSS_CAP:
                        raise RuntimeError("native RSS ceiling")
                elif ctypes.get_errno() != errno.ESRCH:
                    raise RuntimeError("native RSS observation unavailable")
                time.sleep(0.04)
        finally:
            if not reaped:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _, status, usage = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
            record.update(
                process_reaped=True,
                exit_code=p.returncode,
                wall_seconds=time.monotonic() - start,
                peak_rss_bytes=usage.ru_maxrss,
                cpu_seconds=usage.ru_utime + usage.ru_stime,
            )
    if record["wall_seconds"] > timeout:
        raise TimeoutError("native deadline")
    if (
        p.returncode != 0
        or usage.ru_maxrss > RSS_CAP
        or stdout.stat().st_size + stderr.stat().st_size > OUTPUT_CAP
    ):
        raise RuntimeError("native exit or resource bound failed")
    return record


def completion_command(
    native: Path, model: Path, maximum: int, context: int, seed: int, batch: int = 64
) -> list[str]:
    return [
        str(native / "llama-completion"),
        "-m",
        str(model),
        "--offline",
        "--device",
        "none",
        "-ngl",
        "0",
        "--no-op-offload",
        "--no-kv-offload",
        "--no-warmup",
        "--no-repack",
        "--fit",
        "off",
        "--no-conversation",
        "--no-display-prompt",
        "--no-context-shift",
        "--no-escape",
        "--simple-io",
        "--threads",
        "1",
        "--threads-batch",
        "1",
        "--ctx-size",
        str(context),
        "--batch-size",
        str(batch),
        "--ubatch-size",
        "32",
        "--seed",
        str(seed),
        "--temp",
        "0",
        "--samplers",
        "temperature",
        "--perf",
        "--verbose-prompt",
        "--log-jsonl",
        "--verbosity",
        "5",
        "--predict",
        str(maximum),
        "--binary-file",
        "/dev/stdin",
    ]


def main(mode: str, native: Path, model: Path, tokenizer: Path, work: Path) -> None:
    cpu.check_isolation()
    capsule = json.loads(CAPSULE.read_bytes())
    guard = json.loads(GUARD.read_bytes())
    if (
        cpu.sha(CAPSULE) != guard["capsule_sha256"]
        or cpu.sha(model) != guard["official_model"]["weight_sha256"]
    ):
        raise ValueError("artifact binding failed")
    if cpu.tree(native) != guard["native_runtime"]:
        raise ValueError("native runtime changed")
    # Never supply the card ID or expected action to the tokenizer or native model.
    tasks = []
    tok = importlib.import_module("transformers").AutoTokenizer.from_pretrained(
        tokenizer, token=False, local_files_only=True, trust_remote_code=False
    )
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
        prompt = tok.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        ids = tok.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_dict=False
        )
        tasks.append((card, prompt, ids))
    cpu_path = work / "frozen.json"
    if mode == "prepare":
        admissions = []
        for card, prompt, want in tasks:
            p = work / (card["id"] + ".txt")
            with p.open("x") as out:
                out.write(prompt)
            stem = work / ("vocab-" + card["id"])
            met = guarded(
                [
                    str(native / "llama-tokenize"),
                    "-m",
                    str(model),
                    "--offline",
                    "--no-escape",
                    "--stdin",
                    "--ids",
                ],
                p,
                stem,
                120,
            )
            ids = json.loads(stem.with_suffix(".out").read_bytes())
            if ids != want or not 1 < len(ids) < NATIVE_CONTEXT - 32:
                raise RuntimeError("embedded tokenizer or budget mismatch")
            admissions.append(
                dict(
                    card=card["id"],
                    prompt_sha256=cpu.sha(p),
                    ids_sha256=digest(ids),
                    input_tokens=len(ids),
                    tokenizer_peak_rss_bytes=met["peak_rss_bytes"],
                )
            )
        cpu.write(
            cpu_path,
            dict(
                cards=admissions,
                capsule_sha256=cpu.sha(CAPSULE),
                native=guard["native_runtime"],
                model_sha256=cpu.sha(model),
                driver_sha256=cpu.sha(Path(__file__)),
                meter_sha256=cpu.sha(ROOT / "tools/invoice_gguf_meter.py"),
                tokenizer_files=cpu.tree(tokenizer),
                inference_calls_before_run=0,
                native_context=NATIVE_CONTEXT,
                repack=False,
                fit=False,
                rss_ceiling_bytes=RSS_CAP,
                minimum_host_available_bytes=ADMISSION,
            ),
        )
        return
    frozen = json.loads(cpu_path.read_bytes())
    if any(
        [
            frozen["capsule_sha256"] != cpu.sha(CAPSULE),
            frozen["native"] != guard["native_runtime"],
            frozen["tokenizer_files"] != cpu.tree(tokenizer),
            frozen["model_sha256"] != cpu.sha(model),
            frozen["driver_sha256"] != cpu.sha(Path(__file__)),
            frozen["meter_sha256"] != cpu.sha(ROOT / "tools/invoice_gguf_meter.py"),
        ]
    ):
        raise ValueError("frozen identity mismatch")
    output = work / "actual"
    output.mkdir()
    rows = []
    for (card, prompt, ids), entry in zip(tasks, frozen["cards"], strict=True):
        p = work / (card["id"] + ".txt")
        if (
            p.read_text() != prompt
            or cpu.sha(p) != entry["prompt_sha256"]
            or digest(ids) != entry["ids_sha256"]
            or card["id"] != entry["card"]
        ):
            raise ValueError("frozen prompt mismatch")
        maximum = min(32, 4096 - len(ids))
        stem = output / card["id"]
        row: dict[str, Any] = dict(
            id=card["id"],
            expected=card["expected"],
            action=None,
            exact=False,
            action_format="unavailable",
        )
        args = completion_command(native, model, maximum, NATIVE_CONTEXT, 107)
        try:
            guarded(args, p, stem, 120, row)
            measured = measured_action(
                stem.with_suffix(".out").read_bytes(), len(ids), maximum
            )
            answer = measured.pop("action")
            choice = answer["action"] if answer else None
            row.update(
                measured,
                action=choice,
                exact=choice == card["expected"],
            )
        except (
            OSError,
            ValueError,
            RuntimeError,
            TimeoutError,
            subprocess.SubprocessError,
        ) as exc:
            row["technical_failure"] = (
                str(exc)
                if isinstance(exc, (RuntimeError, TimeoutError, ValueError))
                else type(exc).__name__
            )
        cpu.append(output / "cards.jsonl", row)
        rows.append(row)
        if "technical_failure" in row:
            break
    cpu.write(
        output / "observations.json",
        dict(
            rows=rows,
            gate=qualify(rows, capsule["eligibility"]),
            frozen_sha256=cpu.sha(cpu_path),
            model_sha256=cpu.sha(model),
            provider_calls=0,
            evaluation_arms_run=0,
            monetary_cost=None,
            human_recovery_seconds=None,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "run"])
    for k in ("native", "model", "tokenizer", "work"):
        parser.add_argument(k, type=Path)
    a = parser.parse_args()
    main(
        a.mode,
        a.native.resolve(),
        a.model.resolve(),
        a.tokenizer.resolve(),
        a.work.resolve(),
    )
