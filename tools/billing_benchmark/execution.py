"""One-shot direct text evaluation. No ambient credentials or live CLI.

A trusted owner-approved integration supplies independently reviewed, nonsecret
facts and an in-memory, account-bound handoff. The offline validation function
does not authenticate these facts or grant any capability.
"""

from __future__ import annotations

import http.client
import os
import re
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .protocol import (
    BOUND,
    CACHED_RATE,
    CEILING,
    CONTEXT,
    INPUT_RATE,
    MAX_BYTES,
    MODEL,
    OUTPUT_LIMIT,
    OUTPUT_RATE,
    ROOT,
    TIMEOUT,
    VERSION,
    Benchmark,
    decode,
    encode,
    load,
    sha,
)
from .scoring import Record, require, score

CHECKS = {
    "offline_checks_passed",
    "new_workload",
    "model_and_rates_verified",
    "approved_drive_handoff",
    "trace_and_cost_readback_verified",
}
REFERENCES = {
    "scope_sha256",
    "drive_source_sha256",
    "trace_project_sha256",
    "trace_probe_sha256",
    "trace_handoff_sha256",
    "offline_checks_sha256",
}
FIELDS = (
    CHECKS
    | REFERENCES
    | {
        "observed_at",
        "authorized_until",
        "worker_prior_usd_nanos",
        "benchmark_sha256",
        "request_sha256",
    }
)


def utc() -> datetime:
    return datetime.now(timezone.utc)


def timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_time(value: Any) -> datetime:
    require(isinstance(value, str), "timestamp")
    result = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    require(timestamp(result) == value, "timestamp")
    return result


def digest(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def integer(value: Any, maximum: int = 2**64 - 1) -> bool:
    return type(value) is int and 0 <= value <= maximum


def preflight(bench: Benchmark, facts: Record, now: datetime) -> Record:
    """Check exact run bindings. The budget is independent of account billing."""
    require(isinstance(facts, dict) and set(facts) <= FIELDS, "evidence_fields")
    require(now.utcoffset() is not None, "clock")
    blockers = {field for field in CHECKS if facts.get(field) is not True}
    blockers.update(field for field in REFERENCES if not digest(facts.get(field)))
    if facts.get("benchmark_sha256") != bench.identity:
        blockers.add("benchmark_sha256")
    if facts.get("request_sha256") != sha(bench.body):
        blockers.add("request_sha256")
    if facts.get("observed_at") is None or read_time(facts["observed_at"]) > now:
        blockers.add("observed_at")
    if facts.get("authorized_until") is None or read_time(
        facts["authorized_until"]
    ) <= now + timedelta(seconds=TIMEOUT):
        blockers.add("authorized_until")
    # Only one new workload is authorized. No prior or unresolved debit.
    prior = facts.get("worker_prior_usd_nanos")
    if not integer(prior) or prior != 0 or BOUND > CEILING:
        blockers.add("worker_prior_usd_nanos")
    return {
        "status": "blocked" if blockers else "evidence_consistent_only",
        "blockers": sorted(blockers),
        "plan": bench.plan(),
        "evidence_sha256": sha(encode(facts)),
        "provider_requests": 0,
    }


def usage_record(usage: Record) -> Record:
    inputs, outputs, total = (
        usage[k] for k in ("input_tokens", "output_tokens", "total_tokens")
    )
    cached = usage["input_tokens_details"]["cached_tokens"]
    require(
        integer(inputs, CONTEXT)
        and inputs > 0
        and integer(outputs, OUTPUT_LIMIT)
        and integer(cached, inputs)
        and integer(total, CONTEXT)
        and total == inputs + outputs,
        "usage",
    )
    calculated = (
        (inputs - cached) * INPUT_RATE + cached * CACHED_RATE + outputs * OUTPUT_RATE
    )
    return {
        "input_tokens": inputs,
        "cached_input_tokens": cached,
        "output_tokens": outputs,
        "total_tokens": total,
        "calculated_usd_nanos": calculated,
        "metered_usd_nanos": None,
        "cash_charged_usd_nanos": None,
    }


def observe(bench: Benchmark, raw: bytes, request_id: str) -> Record:
    """Preserve known usage even if classification failed or was incomplete."""
    result = decode(raw)
    response_id = result["id"]
    require(
        isinstance(request_id, str)
        and bool(request_id)
        and isinstance(response_id, str)
        and response_id.startswith("resp_")
        and result["model"] == MODEL
        and result["service_tier"] == "default",
        "response_binding",
    )
    record: Record = {
        "provider_request_sha256": sha(request_id.encode()),
        "provider_response_sha256": sha(response_id.encode()),
        "usage": usage_record(result["usage"]),
        "status": "unscorable_pending_receipt",
        "metrics": None,
        "predictions": None,
    }
    try:
        require(
            result["status"] == "completed" and result.get("error") is None,
            "incomplete",
        )
        messages = []
        require(isinstance(result["output"], list), "output")
        for item in result["output"]:
            if item["type"] != "reasoning":
                require(
                    item["type"] == "message"
                    and item["role"] == "assistant"
                    and item["status"] == "completed",
                    "unexpected_output",
                )
                messages.append(item)
        require(len(messages) == 1, "message_count")
        parts = messages[0]["content"]
        require(
            isinstance(parts, list)
            and len(parts) == 1
            and parts[0]["type"] == "output_text",
            "refusal",
        )
        value = parts[0]["text"]
        require(isinstance(value, str) and record["usage"]["output_tokens"] > 0, "text")
        predictions = decode(value.encode())
        record["metrics"] = score(bench.gold, predictions)
        # Score validates an exact allowlist of IDs and enum values before retention.
        record["predictions"] = predictions["predictions"]
        record["status"] = "scored_pending_receipt"
    except (ValueError, KeyError, TypeError, RecursionError):
        pass  # Never emit untrusted text or count partial results as scores.
    return record


@dataclass(repr=False, frozen=True)
class Handoff:
    """From the authorized, non-logging Drive integration only, never a file."""

    drive_source_sha256: str
    benchmark_sha256: str
    key: bytearray


def _send(bench: Benchmark, handoff: Handoff) -> tuple[bytes, str]:
    # Deliberately no SDK retries, redirects, environment proxy or TLS key log.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    client = http.client.HTTPSConnection(
        "api.openai.com", timeout=TIMEOUT, context=context
    )
    client.set_debuglevel(0)
    try:
        client.request(
            "POST",
            "/v1/responses",
            body=bench.body,
            headers={
                "Content-Type": "application/json",
                "X-Client-Request-Id": bench.identity,
                "Authorization": "Bearer " + handoff.key.decode("ascii"),
            },
        )
        response = client.getresponse()
        require(response.status == 200, "http_status")
        return response.read(MAX_BYTES + 1), response.getheader("x-request-id", "")
    finally:
        client.close()


def _save_once(directory: Path, name: str, record: Record) -> None:
    """Fail closed on any existing marker, even if a crash left it empty."""
    require(
        directory.is_absolute()
        and directory.resolve() == directory
        and directory.is_dir()
        and not directory.is_relative_to(ROOT)
        and directory.stat().st_uid == os.getuid()
        and not directory.stat().st_mode & 0o077,
        "private_ledger",
    )
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        handle = os.open(VERSION + "." + name + ".json", flags, 0o600, dir_fd=fd)
        with os.fdopen(handle, "wb") as out:
            out.write(encode(record) + b"\n")
            out.flush()
            os.fsync(out.fileno())
        os.fsync(fd)
    finally:
        os.close(fd)


def run_once(
    directory: Path,
    reviewed_facts: Callable[[], Record],
    resolve_drive: Callable[[], Handoff],
) -> Record:
    """Use the single trusted ledger and exact workload. Never retry, even on timeout."""
    bench = load()
    facts = reviewed_facts().copy()
    check = preflight(bench, facts, utc())
    if check["blockers"]:
        return check
    reservation = {
        "test_id": VERSION,
        "model": MODEL,
        "service_tier": "default",
        "benchmark_sha256": bench.identity,
        "request_sha256": sha(bench.body),
        "evidence_sha256": check["evidence_sha256"],
        "started_at": timestamp(utc()),
        "trace_project_sha256": facts["trace_project_sha256"],
        "reserved_usd_nanos": BOUND,
        "samples_planned": len(bench.records),
        "retries": 0,
    }
    _save_once(directory, "reservation", reservation)
    result: Record = {
        **reservation,
        "status": "stopped_before_send",
        "attempts": 0,
        "metrics": None,
        "predictions": None,
        "usage": None,
        "determines_account_eligibility": False,
    }
    key = bytearray()
    try:
        handoff = resolve_drive()
        key = handoff.key
        require(
            type(key) is bytearray and re.fullmatch(rb"[!-~]+", key) is not None,
            "invalid_handoff",
        )
        require(
            handoff.drive_source_sha256 == facts["drive_source_sha256"]
            and handoff.benchmark_sha256 == bench.identity,
            "handoff_binding",
        )
        # Check again after key resolution. A stale or changed proof stops dispatch.
        require(preflight(bench, reviewed_facts(), utc()) == check, "changed_evidence")
        result.update(
            attempts=1, status="uncertain_reconcile_before_any_further_action"
        )
        raw, request_id = _send(bench, handoff)
        result.update(observe(bench, raw, request_id))
    except Exception:
        # Neither transport exceptions nor helper diagnostics may cross this boundary.
        pass
    finally:
        if type(key) is bytearray:
            key[:] = bytes(len(key))
    result["finished_at"] = timestamp(utc())
    _save_once(directory, "observation", result)
    return result
