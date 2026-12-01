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
    command: list[str], stdin: Path, prefix: Path, timeout: float
) -> dict[str, Any]:
    admission = require_headroom()
    start = time.monotonic()
    peak_sample = 0
    stdout = prefix.with_suffix(".out")
    stderr = prefix.with_suffix(".err")
    with stdin.open("rb") as inp, stdout.open("xb") as out, stderr.open("xb") as err:
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        p = subprocess.Popen(
            command, stdin=inp, stdout=out, stderr=err, start_new_session=True
        )
        status = None
        try:
            while True:
                pid, status, usage = os.wait4(p.pid, os.WNOHANG)
                if pid:
                    p.returncode = os.waitstatus_to_exitcode(status)
                    break
                elapsed = time.monotonic() - start
                if elapsed >= timeout:
                    raise TimeoutError("native deadline")
                if stdout.stat().st_size + stderr.stat().st_size > OUTPUT_CAP:
                    raise RuntimeError("native output ceiling")
                state = headroom()
                if state["pressure"] != 1 or state["available_bytes"] < GIB:
                    raise RuntimeError("native host pressure")
                # Darwin proc_taskinfo begins with the virtual and resident byte counts.
                info = ctypes.create_string_buffer(96)
                size = libproc.proc_pidinfo(p.pid, 4, 0, info, len(info))
                if size == len(info):
                    peak_sample = max(
                        peak_sample, int.from_bytes(info.raw[8:16], "little")
                    )
                elif ctypes.get_errno() != errno.ESRCH:
                    raise RuntimeError("native RSS observation unavailable")
                if peak_sample > RSS_CAP:
                    raise RuntimeError("native RSS ceiling")
                time.sleep(0.04)
        finally:
            if p.returncode is None and p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait(timeout=2)
        if (
            p.returncode != 0
            or usage.ru_maxrss > RSS_CAP
            or stdout.stat().st_size + stderr.stat().st_size > OUTPUT_CAP
        ):
            raise RuntimeError("native exit or resource bound failed")
    elapsed = time.monotonic() - start
    if elapsed > timeout:
        raise TimeoutError("native deadline")
    return dict(
        cpu_seconds=usage.ru_utime + usage.ru_stime,
        wall_seconds=elapsed,
        peak_rss_bytes=usage.ru_maxrss,
        observed_rss_bytes=peak_sample,
        admission=admission,
    )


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
            if ids != want or not 1 < len(ids) <= 4064:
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
        args = [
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
            "4096",
            "--batch-size",
            "64",
            "--ubatch-size",
            "32",
            "--seed",
            "107",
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
        try:
            native_usage = guarded(args, p, stem, 120)
            measured = measured_action(
                stem.with_suffix(".out").read_bytes(), len(ids), maximum
            )
            answer = measured.pop("action")
            choice = answer["action"] if answer else None
            row.update(
                measured,
                **native_usage,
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
