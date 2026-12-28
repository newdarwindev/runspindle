"""Immutable inputs, direct text request, reconciled pricing and local replay."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from .scoring import CATEGORIES, DECISIONS, Record, require, validate_gold

ROOT = Path(__file__).resolve().parents[2]
VERSION = "billing-classification-v1"
FIXTURES = Path("fixtures") / VERSION
SOURCE = Path("tools/billing_benchmark")
MODEL = "gpt-5.4-mini-2026-03-17"
CONTEXT = 400_000
OUTPUT_LIMIT = 4096
MAX_BYTES = 1 << 20
# USD billionths per token. Standard tier, no tools, regional or other add-ons.
INPUT_RATE, CACHED_RATE, OUTPUT_RATE = 750, 75, 4500
BOUND = CONTEXT * INPUT_RATE + OUTPUT_LIMIT * OUTPUT_RATE
CEILING = 3_000_000_000
TIMEOUT = 90
FILES = (
    FIXTURES / "instructions.txt",
    FIXTURES / "records.json",
    FIXTURES / "labels.json",
    SOURCE / "scoring.py",
    SOURCE / "protocol.py",
    SOURCE / "execution.py",
    SOURCE / "accounting.py",
    SOURCE / "__main__.py",
    SOURCE / "__init__.py",
)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode(value: Any) -> bytes:
    return json.dumps(
        value, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode("utf-8")


def unique(pairs: list[tuple[str, Any]]) -> Record:
    result: Record = {}
    for key, value in pairs:
        require(key not in result, "duplicate_json_member")
        result[key] = value
    return result


def nonfinite(_: str) -> NoReturn:
    raise ValueError("nonfinite")


def finite(text: str) -> float:
    value = float(text)
    require(math.isfinite(value), "nonfinite")
    return value


def decode(raw: bytes) -> Any:
    require(len(raw) <= MAX_BYTES, "oversized")
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=nonfinite,
        parse_float=finite,
    )


def closed(properties: Record) -> Record:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def request(instructions: str, records: list[Record]) -> bytes:
    item = closed(
        {
            "id": {"type": "string", "enum": [r["id"] for r in records]},
            "category": {"type": "string", "enum": list(CATEGORIES)},
            "decision": {"type": "string", "enum": list(DECISIONS)},
        }
    )
    schema = closed({"predictions": {"type": "array", "items": item}})
    return encode(
        {
            "model": MODEL,
            "instructions": instructions,
            "input": encode(records).decode("ascii"),
            "max_output_tokens": OUTPUT_LIMIT,
            "service_tier": "default",
            "store": False,
            "stream": False,
            "tools": [],
            "reasoning": {"effort": "none"},
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "billing_decisions",
                    "strict": True,
                    "schema": schema,
                }
            },
        }
    )


@dataclass(frozen=True)
class Benchmark:
    records: list[Record]
    gold: dict[str, Record]
    body: bytes
    manifest: Record

    @property
    def identity(self) -> str:
        return sha(encode(self.manifest))

    def plan(self) -> Record:
        # A budgeting heuristic only. Authorization instead reserves the entire context.
        inputs = math.ceil(len(self.body) / 3) + 256
        outputs = 28 * len(self.records)
        return {
            "benchmark_sha256": self.identity,
            "model": MODEL,
            "samples": len(self.records),
            "estimate_input_tokens": inputs,
            "estimate_output_tokens": outputs,
            "estimated_usd_nanos": inputs * INPUT_RATE + outputs * OUTPUT_RATE,
            "calls": 1,
            "retries": 0,
            "input_context_bound": CONTEXT,
            "max_output_tokens": OUTPUT_LIMIT,
            "worst_case_usd_nanos": BOUND,
            "budget_usd_nanos": CEILING,
            "request_sha256": sha(self.body),
            "determines_account_eligibility": False,
        }


def build(root: Path = ROOT) -> Benchmark:
    """Build the exact candidate without executing a baseline or model."""
    inputs: dict[Path, bytes] = {}
    for name in FILES:
        path = root / name
        require(
            path.resolve().is_relative_to(root.resolve()) and path.is_file(),
            "missing_input",
        )
        inputs[name] = path.read_bytes()
    records = decode(inputs[FIXTURES / "records.json"])
    labels = decode(inputs[FIXTURES / "labels.json"])
    validate_gold(records, labels)
    body = request(inputs[FIXTURES / "instructions.txt"].decode("utf-8"), records)
    require(len(body) <= 32_768 and BOUND <= CEILING, "plan_exceeds_limit")
    manifest = {
        "version": VERSION,
        "sources": {str(k): sha(v) for k, v in inputs.items()},
        "request_sha256": sha(body),
        "model": MODEL,
        "endpoint": "https://api.openai.com/v1/responses",
        "max_calls": 1,
        "retries": 0,
        "max_output_tokens": OUTPUT_LIMIT,
        "context_tokens": CONTEXT,
        "timeout_seconds": TIMEOUT,
        "accounting_authority": "langfuse",
        "budget_usd_nanos": CEILING,
        "reserved_per_attempt_usd_nanos": BOUND,
        "rates_usd_nanos_per_token": {
            "input": INPUT_RATE,
            "cached": CACHED_RATE,
            "output": OUTPUT_RATE,
        },
        "pricing_checked_on": "2026-12-28",
        "sources_checked_on": "2026-12-28",
        "sources_online": [
            "https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions",
            "https://developers.openai.com/api/docs/guides/chatgpt-api-credits",
            "https://developers.openai.com/api/docs/models/gpt-5.4-mini",
            "https://developers.openai.com/api/docs/pricing",
            "https://developers.openai.com/api/docs/guides/structured-outputs",
        ],
    }
    return Benchmark(records, labels, body, manifest)


def load(root: Path = ROOT) -> Benchmark:
    candidate = build(root)
    manifest = root / FIXTURES / "freeze.json"
    require(manifest.resolve().is_relative_to(root.resolve()), "external_freeze")
    require(
        encode(decode(manifest.read_bytes())) == encode(candidate.manifest),
        "freeze_mismatch",
    )
    return candidate
