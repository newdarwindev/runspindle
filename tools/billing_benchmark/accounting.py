"""Match one independently read Langfuse generation to the local observation."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from .execution import digest, integer, read_time, usage_record
from .protocol import BOUND, CEILING, MODEL, VERSION, Benchmark, encode, sha
from .scoring import Record, require

BINDINGS = {
    "test_id",
    "model",
    "service_tier",
    "benchmark_sha256",
    "request_sha256",
    "trace_project_sha256",
    "started_at",
    "finished_at",
    "retries",
    "provider_request_sha256",
    "provider_response_sha256",
}
TOKENS = {"input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"}
RECEIPT_FIELDS = (
    BINDINGS
    | TOKENS
    | {
        "generation_sha256",
        "trace_sha256",
        "metered_usd_nanos",
    }
)


def nanos(amount: Any) -> int:
    """Convert the exact decimal text of a nonnegative USD value without rounding."""
    require(
        isinstance(amount, str)
        and 0 < len(amount) <= 40
        and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", amount)
        is not None,
        "money_text",
    )
    value = Decimal(amount)
    require(value <= 3, "money_range")
    numerator, denominator = value.as_integer_ratio()
    result, remainder = divmod(numerator * 1_000_000_000, denominator)
    require(remainder == 0 and result <= CEILING, "money_precision")
    return result


def reconcile(bench: Benchmark, local: Record, receipts: list[Record]) -> Record:
    """Validate one generation read back from the authorized project.

    Identical repeated readbacks count once. An unrelated or conflicting row
    cannot be discarded as noise. Any failure leaves the reservation outstanding.
    """
    require(
        local["status"] in ("scored_pending_receipt", "unscorable_pending_receipt")
        and local["model"] == MODEL
        and local["test_id"] == VERSION
        and local["service_tier"] == "default"
        and local["benchmark_sha256"] == bench.identity
        and local["request_sha256"] == sha(bench.body)
        and integer(local["attempts"])
        and local["attempts"] == 1
        and integer(local["retries"], 0)
        and integer(local["reserved_usd_nanos"])
        and local["reserved_usd_nanos"] == BOUND
        and read_time(local["finished_at"]) >= read_time(local["started_at"]),
        "unconfirmed_attempt",
    )
    usage = local["usage"]
    expected = usage_record(
        {
            **{name: usage[name] for name in TOKENS},
            "input_tokens_details": {"cached_tokens": usage["cached_input_tokens"]},
        }
    )
    require(encode(expected) == encode(usage), "usage_difference")
    require(isinstance(receipts, list) and 0 < len(receipts) <= 100, "receipt_count")
    row = receipts[0]
    require(isinstance(row, dict) and set(row) == RECEIPT_FIELDS, "receipt_fields")
    require(all(encode(r) == encode(row) for r in receipts), "conflicting_receipts")
    require(all(digest(row[k]) for k in row if k.endswith("_sha256")), "digest")
    for name in BINDINGS | TOKENS:
        value = local[name] if name in BINDINGS else usage[name]
        require(encode(row[name]) == encode(value), "receipt_binding")
    cost = row["metered_usd_nanos"]
    require(
        integer(cost, BOUND) and cost == expected["calculated_usd_nanos"],
        "cost_difference",
    )
    return {
        "status": "reconciled",
        "accounting_authority": "langfuse",
        "receipt_sha256": sha(encode(row)),
        "unique_generations": 1,
        "duplicate_readbacks": len(receipts) - 1,
        "cumulative_usd_nanos": cost,
        "budget_remaining_usd_nanos": CEILING - cost,
        "cash_charged_usd_nanos": None,
        "determines_account_eligibility": False,
        **row,
    }
