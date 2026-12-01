"""Read the pinned llama-completion JSONL diagnostics independently of decoded text."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from tools.invoice_cpu_trial import classify_action


def native_log_records(raw: bytes) -> Iterator[dict[str, Any]]:
    """Ignore only the pinned backend's structured CPU memory diagnostic."""
    if len(raw) > (1 << 20):
        raise ValueError("excessive backend diagnostics")
    seen_fit = False
    for line in raw.splitlines():
        entry = json.loads(line)
        if not isinstance(entry, dict):
            raise ValueError("invalid native record")
        if entry.get("type") == "fit_memory_breakdown":
            data = entry.get("data")
            if (
                seen_fit
                or set(entry) != {"type", "data"}
                or type(data) is not dict
                or set(data) != {"unit", "rows"}
                or data["unit"] != "MiB"
                or type(data["rows"]) is not list
                or not 1 <= len(data["rows"]) <= 2
            ):
                raise ValueError("invalid native CPU memory diagnostic")
            names = []
            for row in data["rows"]:
                if type(row) is not dict or set(row) != {
                    "kind",
                    "name",
                    "self",
                    "model",
                    "context",
                    "compute",
                }:
                    raise ValueError("invalid native memory row")
                names.append((row["kind"], row["name"]))
                if any(
                    type(row[k]) is not int or row[k] < 0
                    for k in ("self", "model", "context", "compute")
                ):
                    raise ValueError("invalid native memory quantities")
            if names not in (
                [("host", "Host")],
                [("host", "Host"), ("buffer_type", "CPU_REPACK")],
            ):
                raise ValueError("unrecognized native memory buffer")
            seen_fit = True
            continue
        if (
            set(entry) != {"type", "time", "level", "msg"}
            or entry["type"] != "log"
            or type(entry["time"]) is not int
            or entry["time"] < 0
            or entry["level"] not in ("debug", "info", "warn", "error", "cont", "none")
            or type(entry["msg"]) is not str
        ):
            raise ValueError("unexpected native log record")
        yield entry


def measured_action(
    log: bytes, expected_prompt: int, maximum_new: int
) -> dict[str, Any]:
    """Accept only a single noninteractive run with matching native token counters."""
    if not 1 <= expected_prompt <= 4092 or not 1 <= maximum_new <= min(
        32, 4096 - expected_prompt
    ):
        raise ValueError("invalid prompt/output budget")
    prompt_counts = []
    remainders: list[int] = []
    sampler_counts: list[int] = []
    pieces = []
    content_pending = False
    eog_seen = False
    for entry in native_log_records(log):
        msg, level = entry["msg"], entry["level"]
        if content_pending:
            if level != "none":
                raise ValueError("missing immediate generated token piece")
            pieces.append(msg)
            content_pending = False
            continue
        if level == "info":
            match = re.fullmatch(
                r"llama_completion: number of tokens in prompt = (\d+)\n", msg
            )
            if match:
                prompt_counts.append(int(match[1]))
            match = re.fullmatch(
                r"common_perf_print:\s+samplers time =\s*[\d.]+ ms /\s*(\d+) tokens\n",
                msg,
            )
            if match:
                if not remainders or sampler_counts:
                    raise ValueError("premature or repeated sampling footer")
                sampler_counts.append(int(match[1]))
        elif level == "debug":
            match = re.fullmatch(r"n_remain: (\d+)\n", msg)
            if match:
                if prompt_counts != [expected_prompt] or sampler_counts or eog_seen:
                    raise ValueError("sample outside the active generation")
                remainders.append(int(match[1]))
                content_pending = True
            elif msg == "found an EOG token\n":
                if not remainders or sampler_counts or eog_seen:
                    raise ValueError("unexpected end-of-generation event")
                eog_seen = True
    count = len(remainders)
    if (
        content_pending
        or (not eog_seen and count != maximum_new)
        or prompt_counts != [expected_prompt]
        or not 1 <= count <= maximum_new
        or remainders != list(range(maximum_new - 1, maximum_new - count - 1, -1))
        or sampler_counts != [expected_prompt + count]
    ):
        raise ValueError("inconsistent native token counts")
    text = "".join(pieces)
    action, status = classify_action(text)
    return dict(
        input_tokens=expected_prompt,
        output_tokens=count,
        action=action,
        action_format=status,
    )
