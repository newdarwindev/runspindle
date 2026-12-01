"""Read the pinned llama-completion JSONL diagnostics independently of decoded text."""

from __future__ import annotations

import json
import re
from typing import Any

from tools.invoice_cpu_trial import classify_action


def measured_action(
    log: bytes, expected_prompt: int, maximum_new: int
) -> dict[str, Any]:
    """Accept only a single noninteractive run with matching native token counters."""
    if not 1 <= expected_prompt <= 4095 or not 1 <= maximum_new <= min(
        32, 4096 - expected_prompt
    ):
        raise ValueError("invalid prompt/output budget")
    if len(log) > (1 << 20):
        raise ValueError("excessive backend diagnostics")
    prompt_counts = []
    remainders = []
    sampler_counts = []
    pieces = []
    content_pending = False
    for line in log.splitlines():
        entry = json.loads(line)
        if not isinstance(entry, dict) or entry.get("type") != "log":
            raise ValueError("unexpected native log record")
        msg, level = entry.get("msg"), entry.get("level")
        if not isinstance(msg, str) or not isinstance(level, str):
            raise ValueError("invalid native log fields")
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
                sampler_counts.append(int(match[1]))
        elif level == "debug":
            match = re.fullmatch(r"n_remain: (\d+)\n", msg)
            if match:
                remainders.append(int(match[1]))
                content_pending = True
        elif level == "none" and content_pending:
            pieces.append(msg)
            content_pending = False
    count = len(remainders)
    if (
        prompt_counts != [expected_prompt]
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
