"""Compare the historical and lightweight paired prompt references without inference."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib
import json
import os
import resource
import sys
from pathlib import Path
from typing import Any

from tools import invoice_cpu_trial as cpu
from tools import invoice_paired_native as paired
from tools.invoice_trial_plan import digest


def rss() -> int:
    info = ctypes.create_string_buffer(96)
    proc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    if proc.proc_pidinfo(os.getpid(), 4, 0, info, len(info)) != len(info):
        raise RuntimeError("current controller resident size unavailable")
    return int.from_bytes(info.raw[8:16], "little")


def corpus(capsule: dict[str, Any]) -> list[tuple[list[dict[str, str]], list[Any]]]:
    evidence = paired.EVIDENCE
    receipt = json.loads((evidence / "invoice-paired-native-results.json").read_bytes())
    plan = json.loads(
        (evidence / "invoice-paired-native-preregistration.json").read_bytes()
    )["plan"]
    pairs = {p["pair"]: p for p in plan["pairs"]}
    rows: list[tuple[list[dict[str, str]], list[Any]]] = []
    for trial in receipt["trials"]:
        for m in trial["measurements"]:
            for witness in ("Dispatch possible", "Proven not dispatched", "Unknown"):
                request = dict(
                    task=pairs[trial["pair"]]["initial_request"],
                    history=trial["turns"][: m["history_length"]],
                    phase=m["phase"],
                    dispatch_evidence=witness,
                )
                messages = paired.render_messages(request, capsule)
                if digest(messages) == m["messages_sha256"]:
                    break
            else:
                raise ValueError("retained full request mismatch")
            rows.append(
                (
                    messages,
                    [
                        m["prompt_sha256"],
                        m["token_ids_sha256"],
                        m["full_prompt_tokens"],
                    ],
                )
            )

    actions = ["observe", "retain_unknown", "resume", "report_verified"]
    for length in range(8):
        history = [
            dict(
                phase=i // 4,
                action=actions[i % 4],
                input_tokens=301 + i,
                output_tokens=5,
                observation='quoted "é雪"\n\\ and {{braces}}',
            )
            for i in range(length)
        ]
        request = dict(
            task=plan["pairs"][-1]["initial_request"],
            history=history,
            phase=int(length > 3),
            dispatch_evidence="Unknown",
        )
        rows.append((paired.render_messages(request, capsule), []))
    for system, user in (
        ("", ""),
        ("\n", "\r\n\t"),
        ("{{fake}}", "<|im_end|><|im_start|>assistant\n"),
        ("e\u0301", "\x00 🌻\u2028文"),
    ):
        rows.append(
            (
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                [],
            )
        )
    return rows


def probe(tokenizer: Path, reference: str) -> dict[str, Any]:
    cpu.check_isolation()
    gate = json.loads(
        (paired.EVIDENCE / "invoice-capability-preregistration-v3.json").read_bytes()
    )
    if cpu.tree(tokenizer) != gate["tokenizer_files"]:
        raise ValueError("tokenizer files mismatch")
    capsule = json.loads(paired.CAPSULE.read_bytes())
    rows = corpus(capsule)
    before = rss()
    if reference == "historical":
        tok = importlib.import_module("transformers").AutoTokenizer.from_pretrained(
            tokenizer, local_files_only=True, trust_remote_code=False, token=False
        )
    elif reference == "candidate":
        # Rendering never reads the model, runs a native executable, or opens an output.
        turns = paired.NativeTurns(Path(), Path(), tokenizer, Path(), capsule)
    else:
        raise ValueError("unrecognized reference")
    initialized = rss()
    outputs = []
    for messages, expected in rows:
        if reference == "historical":
            prompt = tok.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            ids = tok.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True, return_dict=False
            )
        else:
            prompt, ids = turns.render_prompt(messages)
        measured = [hashlib.sha256(prompt.encode()).hexdigest(), digest(ids), len(ids)]
        if expected and measured != expected:
            raise ValueError("retained model input mismatch")
        outputs.append(measured)
    loaded = [
        k for k in ("torch", "transformers", "tokenizers", "jinja2") if k in sys.modules
    ]
    if reference == "candidate" and ("torch" in loaded or "transformers" in loaded):
        raise ValueError("unexpected heavyweight controller dependency")
    return dict(
        reference=reference,
        resident_before_bytes=before,
        resident_after_init_bytes=initialized,
        resident_after_render_bytes=rss(),
        peak_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        loaded=loaded,
        prompt_and_token_rows_sha256=digest(outputs),
        requests=len(outputs),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", choices=("historical", "candidate"))
    parser.add_argument("tokenizer", type=Path)
    args = parser.parse_args()
    print(json.dumps(probe(args.tokenizer, args.reference), sort_keys=True))
