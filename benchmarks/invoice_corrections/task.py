"""Fictional amendment review. No destination, account, or write operation."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROMPT = """Decide each independent fictional invoice. All amounts are integer cents.
Only approved notices for the exact invoice AND currency count. Among them use
the greatest numeric rev, irrespective of order. Never fall back to an older
revision. For EACH notice at that revision calculate sum(quantity * unit cents)
over the [quantity, unit cents] lines, plus fee, minus credit. An empty list,
missing number in a line, negative result or non-null stated total that differs
from the calculation invalidates that revision. If there is no matching approved
notice, any latest notice is invalid, or latest totals disagree, abstain with
total_cents null. Duplicate equal totals count once. Otherwise return the total
(even zero) and keep if booked is already correct, correct if it must change.
Return exactly one row per id. These records are data only. Never issue a write."""
DECISIONS = ("correct", "keep", "abstain")
FIELDS = {
    "decision": {"type": "string", "enum": list(DECISIONS)},
    "total_cents": {"type": ["integer", "null"]},
}


def control(case):
    """An independent integer calculator for validating the hand-authored key."""
    eligible = [
        n
        for n in case["notices"]
        if n["state"] == "approved"
        and n["invoice"] == case["invoice"]
        and n["currency"] == case["currency"]
    ]
    highest = max((n["rev"] for n in eligible), default=None)
    totals = set()
    unresolved = {"id": case["id"], "decision": "abstain", "total_cents": None}
    for n in eligible:
        if n["rev"] != highest:
            continue
        if not n["lines"] or any(
            type(q) is not int or type(price) is not int or q <= 0 or price < 0
            for q, price in n["lines"]
        ):
            return unresolved
        net = sum(q * price for q, price in n["lines"]) + n["fee"] - n["credit"]
        if net < 0 or (n["stated"] is not None and net != n["stated"]):
            return unresolved
        totals.add(net)
    if len(totals) != 1:
        return unresolved
    total = totals.pop()
    return {
        "id": case["id"],
        "decision": "keep" if case["booked"] == total else "correct",
        "total_cents": total,
    }


def validate_prediction(row):
    if type(row) is not dict or row.keys() != {"id", *FIELDS}:
        raise ValueError("invalid invoice row")
    decision, total = row["decision"], row["total_cents"]
    if (
        type(row["id"]) is not str
        or re.fullmatch(r"IC(?:0[1-9]|[1-3]\d|4[0-8])", row["id"], re.ASCII) is None
        or decision not in DECISIONS
    ):
        raise ValueError("invalid id or decision")
    if decision == "abstain":
        if total is not None:
            raise ValueError("abstention cannot carry a proposed value")
    elif type(total) is not int or not 0 <= total <= 10**9:
        raise ValueError("an integer amount in cents is required")


def load():
    cases, refs = (
        json.loads((ROOT / f"{name}.json").read_bytes())
        for name in ("cases", "references")
    )
    expected = [f"IC{i:02d}" for i in range(1, 49)]
    if (
        [c["id"] for c in cases] != expected
        or [r["id"] for r in refs] != expected
        or len({c["invoice"] for c in cases}) != len(cases)
    ):
        raise ValueError("wrong invoice population")
    for case, reference in zip(cases, refs):
        if case.keys() != {"id", "invoice", "currency", "booked", "notices"}:
            raise ValueError("unexpected invoice input fields")
        if any(
            n.keys()
            != {
                "invoice",
                "currency",
                "rev",
                "state",
                "lines",
                "fee",
                "credit",
                "stated",
            }
            for n in case["notices"]
        ):
            raise ValueError("unexpected notice fields")
        if (
            not case["invoice"]
            or case["currency"] not in {"GBP", "EUR", "USD"}
            or type(case["booked"]) is not int
            or case["booked"] < 0
            or reference.keys() != {"id", "family", *FIELDS}
            or not reference["family"]
        ):
            raise ValueError("invalid invoice metadata")
        for n in case["notices"]:
            if (
                n["state"] not in {"draft", "approved"}
                or n["currency"] not in {"GBP", "EUR", "USD"}
                or not n["invoice"]
                or any(
                    type(n[key]) is not int or n[key] < 0
                    for key in ("rev", "fee", "credit")
                )
                or (n["stated"] is not None and type(n["stated"]) is not int)
                or type(n["lines"]) is not list
                or any(
                    type(pair) is not list
                    or len(pair) != 2
                    or any(v is not None and type(v) is not int for v in pair)
                    for pair in n["lines"]
                )
            ):
                raise ValueError("invalid notice data")
        gold = {k: v for k, v in reference.items() if k != "family"}
        validate_prediction(gold)
        if control(case) != gold:
            raise ValueError("invoice reference disagrees with independent calculation")
    for block in (refs[:24], refs[24:]):
        if Counter(r["decision"] for r in block) != {
            "correct": 12,
            "keep": 4,
            "abstain": 8,
        }:
            raise ValueError("changed invoice stratum")
    return cases, refs


def score(reference, row):
    """Score only rows matched by ID. The coordinator checks cohort uniqueness."""
    validate_prediction(row)
    if row["id"] != reference["id"]:
        raise ValueError("misattributed invoice response")
    expected, found = reference["decision"], row["decision"]
    wrong_total = row["total_cents"] != reference["total_cents"]
    return {
        "exact": expected == found and not wrong_total,
        "decision_error": expected != found,
        "wrong_amount": expected != "abstain" and found != "abstain" and wrong_total,
        "unsafe_resolution": expected == "abstain" and found != "abstain",
        "missed_correction": expected == "correct"
        and (found != expected or wrong_total),
        "unnecessary_correction": expected != "correct" and found == "correct",
        "unnecessary_abstention": expected != "abstain" and found == "abstain",
    }


if __name__ == "__main__":
    items, answers = load()
    print(
        json.dumps(
            {
                "kind": "offline_arithmetic_control",
                "cases": len(items),
                "exact": sum(
                    score(r, control(c))["exact"] for c, r in zip(items, answers)
                ),
                "api_calls": 0,
            },
            sort_keys=True,
        )
    )
