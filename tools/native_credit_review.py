#!/usr/bin/env python3
"""Review a sanitized native Codex credit inventory offline. Never authorize a run."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "runspindle.native-credit-review.v1"
FAQ = (
    "https://help.openai.com/en/articles/"
    "20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions"
)
NATIVE = "api_key_codex"
# The offline issue is a separate record, even if its GitHub state is closed.
SCOPE = {
    "runspindle#22": (NATIVE, "runspindle#8"),
    "runspindle#23": (NATIVE, "runspindle#9"),
    "runspindle#24": (NATIVE, "runspindle#15"),
    "runspindle#26": ("shared_approval_gate", "runspindle#2"),
    "runspindle#145": ("credential_readiness", None),
    "runspindle-core#8": (NATIVE, "runspindle-core#3"),
    "runspindle-host#4": (NATIVE, "runspindle-host#2"),
}
LIMITS = {
    "api_usd_nanos",
    "calls",
    "retries",
    "input_tokens",
    "output_tokens",
    "seconds",
}
MAX_BYTES = 1024 * 1024
MAX_COUNT = 2**64 - 1
Record = dict[str, Any]


class Invalid(ValueError):
    """Only fixed diagnostic codes, never input text, may reach the report."""


def require(ok: bool, code: str) -> None:
    if not ok:
        raise Invalid(code)


def unique(pairs: list[tuple[str, Any]]) -> Record:
    result: Record = {}
    for name, value in pairs:
        require(name not in result, "duplicate_key")
        result[name] = value
    return result


def reject_number(_: str) -> NoReturn:
    raise Invalid("invalid_number")


def unsigned(token: str) -> int:
    require(not token.startswith("-") and len(token) <= 20, "invalid_number")
    value = int(token)
    require(value <= MAX_COUNT, "invalid_number")
    return value


def parse(data: bytes) -> Any:
    require(len(data) <= MAX_BYTES, "size_limit")
    return json.loads(
        data.decode("utf-8"),
        object_pairs_hook=unique,
        parse_int=unsigned,
        parse_constant=reject_number,
        parse_float=reject_number,
    )


def fields(value: Any, expected: set[str], code: str) -> None:
    require(isinstance(value, dict) and set(value) == expected, code)


def digest(value: Any) -> None:
    require(
        isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None,
        "invalid_digest",
    )


def count(value: Any) -> int:
    require(type(value) is int and 0 <= value <= MAX_COUNT, "invalid_count")
    return int(value)


def timestamp(value: Any) -> str:
    require(
        isinstance(value, str)
        and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value
        )
        is not None,
        "invalid_timestamp",
    )
    try:
        datetime.fromisoformat(value[:-1])
    except ValueError:
        raise Invalid("invalid_timestamp") from None
    return str(value)


def issue(item: Record, ticket: str, as_of: str) -> None:
    fields(item, {"url", "state", "updated_at", "body_sha256"}, "issue_fields")
    repo, number = ticket.split("#")
    require(
        item["url"] == f"https://github.com/newdarwindev/{repo}/issues/{number}"
        and item["state"] in ("open", "closed")
        and timestamp(item["updated_at"]) <= as_of,
        "issue_source",
    )
    digest(item["body_sha256"])


def matrix(packet: Record, as_of: str) -> list[Record]:
    faq = packet["faq"]
    terms = ("covers_api_key_codex", "increases_signed_in_codex_allowance")
    fields(faq, {"url", "checked_on", *terms}, "faq_fields")
    require(faq["url"] == FAQ and faq["checked_on"] == as_of[:10], "faq_source")
    # A change to either term requires a new policy review, never a switch to live.
    for term in terms:
        require(faq[term] is False or faq[term] is None, "unreviewed_terms")
    excluded = all(faq[term] is False for term in terms)
    tickets = packet["tickets"]
    fields(tickets, set(SCOPE), "ticket_inventory")
    rows = []
    for ticket, (role, original) in SCOPE.items():
        row = tickets[ticket]
        fields(row, {"issue", "scope", "offline_issue"}, "ticket_fields")
        issue(row["issue"], ticket, as_of)
        require(row["scope"] == role, "ticket_scope")
        if original:
            issue(row["offline_issue"], original, as_of)
        else:
            require(row["offline_issue"] is None, "unexpected_offline_issue")
        eligibility = "no_independent_workload"
        if role == NATIVE:
            eligibility = "excluded" if excluded else "unknown"
        rows.append(
            {
                "ticket": ticket,
                "scope": role,
                "issue": row["issue"],
                "offline_issue": row["offline_issue"],
                "promotional_eligibility": eligibility,
                "live_acceptance": "not_run",
            }
        )
    return rows


def receipt_digest(receipt: Record) -> str:
    raw = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def identifier(value: Any) -> None:
    require(
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value) is not None,
        "invalid_identifier",
    )


def accounting(evaluations: list[Record], receipts: list[Record], as_of: str) -> Record:
    """Reconcile one historical ledger against a separately reviewed inventory."""
    require(isinstance(evaluations, list) and isinstance(receipts, list), "ledger_type")
    binding = {"ticket", "test_id", "model", "workload_sha256"}
    expected: dict[str, Record] = {}
    estimates = []
    for item in evaluations:
        fields(
            item,
            binding | {"receipt_sha256", "estimate_usd_nanos"},
            "evaluation_fields",
        )
        identifier(item["test_id"])
        identifier(item["model"])
        digest(item["workload_sha256"])
        require(
            isinstance(item["ticket"], str)
            and item["ticket"] in SCOPE
            and SCOPE[item["ticket"]][0] == NATIVE,
            "not_an_evaluation_lane",
        )
        if item["receipt_sha256"] is not None:
            digest(item["receipt_sha256"])
        if item["estimate_usd_nanos"] is not None:
            estimates.append(count(item["estimate_usd_nanos"]))
        require(item["test_id"] not in expected, "duplicate_evaluation")
        expected[item["test_id"]] = item

    references: set[str] = set()
    seen: set[str] = set()
    problems: set[str] = set()
    last = ""
    metered = inputs = outputs = 0
    cash: list[int] = []
    required = binding | {
        "authorized",
        "sanitized",
        "timestamp",
        "receipt_ref",
        "input_tokens",
        "output_tokens",
        "metered_usd_nanos",
        "cumulative_usd_nanos",
    }
    for receipt in receipts:
        require(isinstance(receipt, dict), "receipt_fields")
        require(set(receipt) - {"cash_charged_usd_nanos"} == required, "receipt_fields")
        require(
            receipt["authorized"] is True and receipt["sanitized"] is True,
            "unapproved_receipt",
        )
        for key in ("test_id", "model", "receipt_ref"):
            identifier(receipt[key])
        digest(receipt["workload_sha256"])
        when = timestamp(receipt["timestamp"])
        require(when <= as_of, "future_receipt")
        test_id, ref = receipt["test_id"], receipt["receipt_ref"]
        if ref in references or test_id in seen:
            problems.add("duplicate")
        references.add(ref)
        seen.add(test_id)
        target = expected.get(test_id)
        if target is None or any(receipt[k] != target[k] for k in binding):
            problems.add("unmatched")
        elif target["receipt_sha256"] != receipt_digest(receipt):
            problems.add("unverified_receipt")
        if when < last:
            problems.add("out_of_order")
        last = when
        inputs += count(receipt["input_tokens"])
        outputs += count(receipt["output_tokens"])
        metered += count(receipt["metered_usd_nanos"])
        if count(receipt["cumulative_usd_nanos"]) != metered:
            problems.add("cumulative_mismatch")
        if receipt.get("cash_charged_usd_nanos") is not None:
            cash.append(count(receipt["cash_charged_usd_nanos"]))

    missing = len(expected.keys() - seen)
    if missing:
        problems.add("missing")
    # Never expose partial or duplicated totals as measured, or no data as zero.
    complete = bool(receipts) and not problems
    trace = "measured" if complete else "no_evaluations"
    return {
        "evaluations": len(expected),
        "estimates": len(estimates),
        "estimated_usd_nanos": sum(estimates)
        if estimates and len(estimates) == len(expected)
        else None,
        "receipts": len(receipts),
        "missing_receipts": missing,
        "problems": sorted(problems),
        "trace": "blocked" if problems else trace,
        "input_tokens": inputs if complete else None,
        "output_tokens": outputs if complete else None,
        "metered_usd_nanos": metered if complete else None,
        "cash_charged_usd_nanos": sum(cash)
        if complete and len(cash) == len(receipts)
        else None,
        "comparison": "not_performed",
    }


def composition(root: Path) -> Record:
    """Read only the repository's fixed status files, never a packet-supplied path."""
    hashes: dict[str, str] = {}

    def read(name: str) -> Any:
        path = root / name
        require(
            path.resolve().is_relative_to(root.resolve()) and path.is_file(),
            "missing_source",
        )
        data = path.read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        return parse(data)

    status = read("STATUS.json")
    joint = read("docs/system-composition-current-evidence.json")
    contract = read("contracts/native-turn-v1.json")
    lock = read("composition.lock.json")
    matrix_spec = read("docs/system-composition-matrix-v1.json")
    lanes = status["runtime_integration_lanes"]
    require(
        matrix_spec["composition_lock_sha256"] == hashes["composition.lock.json"]
        and joint["matrix_sha256"] == hashes["docs/system-composition-matrix-v1.json"]
        and len(lock["components"]) == 7,
        "stale_composition",
    )
    require(
        status["live_acceptance"]
        == joint["system_gates"]["live_acceptance"]
        == "not_run"
        and joint["system_gates"]["provider_live"] == "not_run"
        and joint["system_gates"]["native_wire"] == "blocked"
        and lanes["native_wire"] == "blocked"
        and all(joint["phases"][lane] == "not_run" for lane in ("H01", "H02", "H08"))
        and status["system_composition_gate"]["aggregate"]
        == joint["aggregate"]
        == "blocked"
        and contract["version"] == "runspindle.native-turn.v1"
        and contract["authority_default"]
        == "deny_exact_request_separate_from_Admission"
        and contract["runtime_activation"] == "not_authorized_or_implemented",
        "composition_changed",
    )
    return {
        "sources_sha256": hashes,
        "H01": lanes["H01"]["tether_lane"],
        "H02": lanes["H02"],
        "H02_current_pin": lanes["current_pin_runs"]["H02"],
        "H08": status["maintained_offline_candidates"]["H08"],
        "native_wire": joint["system_gates"]["native_wire"],
        "aggregate": joint["aggregate"],
        "live_acceptance": status["live_acceptance"],
    }


def review(raw: bytes, root: Path = ROOT) -> Record:
    packet = parse(raw)
    fields(
        packet,
        {
            "schema",
            "evidence_class",
            "as_of",
            "limits",
            "faq",
            "tickets",
            "evaluations",
            "receipts",
        },
        "packet_fields",
    )
    require(packet["schema"] == SCHEMA, "unsupported_schema")
    require(packet["evidence_class"] in ("documentary", "synthetic"), "evidence_class")
    as_of = timestamp(packet["as_of"])
    fields(packet["limits"], LIMITS, "limit_fields")
    require(all(count(v) == 0 for v in packet["limits"].values()), "nonzero_limit")
    rows = matrix(packet, as_of)
    ledger = accounting(packet["evaluations"], packet["receipts"], as_of)
    unknown = any(row["promotional_eligibility"] == "unknown" for row in rows)
    return {
        "schema": SCHEMA,
        "evidence_class": packet["evidence_class"],
        "as_of": as_of,
        "packet_sha256": hashlib.sha256(raw).hexdigest(),
        "faq": packet["faq"],
        "tickets": rows,
        "composition": composition(root),
        "review_limits": packet["limits"],
        "historical_accounting": ledger,
        "funding": "unverified",
        "eligibility": "unknown" if unknown else "no_eligible_workload",
        "live_authorized": False,
        "disposition": "deferred_no_api_spend",
    }


def main() -> int:
    try:
        require(len(sys.argv) == 1, "expected_packet_on_stdin")
        result = review(sys.stdin.buffer.read(MAX_BYTES + 1))
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        print(
            json.dumps(
                {
                    "disposition": "blocked_invalid_evidence",
                    "reason": str(exc)
                    if isinstance(exc, Invalid)
                    else "invalid_or_missing_input",
                    "live_authorized": False,
                },
                sort_keys=True,
            )
        )
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 78


if __name__ == "__main__":
    sys.exit(main())
