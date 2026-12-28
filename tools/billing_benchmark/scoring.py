"""Fixed five-way labels, abstention-sensitive scoring and a local text baseline."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

CATEGORIES = (
    "subscription",
    "api",
    "excluded_codex",
    "duplicate_receipt",
    "unknown_funding",
)
DECISIONS = ("eligible", "ineligible", "abstain")
RULES = {
    "PLAN": ("subscription", "ineligible"),
    "CODEX_KEY": ("excluded_codex", "ineligible"),
    "SEEN": ("duplicate_receipt", "ineligible"),
    "FUNDED": ("api", "eligible"),
    "WRONG_ORG": ("api", "ineligible"),
    "INACTIVE": ("api", "ineligible"),
    "SHORT": ("api", "ineligible"),
    "MISSING_LINK": ("unknown_funding", "abstain"),
    "MISSING_BILLER": ("unknown_funding", "abstain"),
    "MISSING_BALANCE": ("unknown_funding", "abstain"),
    "MISSING_ACTIVE": ("unknown_funding", "abstain"),
    "MISSING_COST": ("unknown_funding", "abstain"),
    "UNRESOLVED": ("unknown_funding", "abstain"),
}
Record = dict[str, Any]


def require(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def direct_rule(row: Record) -> str:
    """Evaluate full coverage for a confirmed direct operation in this fiction."""
    biller, grant = row["billed_org"], row["grant_org"]
    credit, charge = row["available_cents"], row["charge_cents"]
    if biller and grant and biller != grant:
        return "WRONG_ORG"
    if row["active"] is False:
        return "INACTIVE"
    if credit is not None and charge is not None and credit < charge:
        return "SHORT"
    for field, reason in (
        ("billed_org", "MISSING_BILLER"),
        ("grant_org", "MISSING_LINK"),
        ("active", "MISSING_ACTIVE"),
        ("available_cents", "MISSING_BALANCE"),
        ("charge_cents", "MISSING_COST"),
    ):
        if row[field] is None:
            return reason
    return "FUNDED"


def validate_gold(records: list[Record], gold: dict[str, Record]) -> None:
    ids = {f"B{i:02d}" for i in range(1, 61)}
    require(
        len(records) == len(ids) and {r["id"] for r in records} == set(gold) == ids,
        "case_inventory",
    )
    require(len({r["receipt"] for r in records}) == len(ids), "case_receipts")
    for row in records:
        require(
            set(row)
            == {
                "id",
                "memo",
                "receipt",
                "posted",
                "billed_org",
                "grant_org",
                "active",
                "available_cents",
                "charge_cents",
            },
            "case_fields",
        )
        require(isinstance(row["memo"], str) and 0 < len(row["memo"]) <= 240, "memo")
        require(row["active"] is None or type(row["active"]) is bool, "activity")
        for field in ("available_cents", "charge_cents"):
            v = row[field]
            require(
                v is None or (type(v) is int and v >= int(field == "charge_cents")),
                "currency",
            )
        for field in ("billed_org", "grant_org"):
            require(
                row[field] in (None, "jade", "lake", "ochre", "violet"), "fictional_org"
            )
        require(
            isinstance(row["posted"], list)
            and all(
                isinstance(ref, str) and re.fullmatch(r"(?i)SIM-[0-9]{4}A?", ref)
                for ref in [row["receipt"], *row["posted"]]
            ),
            "fictional_receipt",
        )
        label = gold[row["id"]]
        require(set(label) == {"category", "decision", "rule"}, "label_fields")
        rule = label["rule"]
        require(RULES.get(rule) == (label["category"], label["decision"]), "rule_label")
        require(
            (row["receipt"] in row["posted"]) == (rule == "SEEN"), "duplicate_label"
        )
        if rule not in ("PLAN", "CODEX_KEY", "SEEN", "UNRESOLVED"):
            require(rule == direct_rule(row), "grant_label")
    require(
        Counter(r["category"] for r in gold.values()) == dict.fromkeys(CATEGORIES, 12),
        "case_mix",
    )
    require(
        Counter(r["decision"] for r in gold.values())
        == {"eligible": 8, "ineligible": 40, "abstain": 12},
        "decision_mix",
    )


def baseline(records: list[Record]) -> Record:
    """A deterministic keyword policy. No fitting, labels, network, or model."""
    predictions = []
    for row in records:
        memo = row["memo"].lower()
        if row["receipt"] in row["posted"]:
            rule = "SEEN"
        elif "codex" in memo and re.search(r"api[ -]key|project key|key-based", memo):
            rule = "CODEX_KEY"
        elif re.search(
            r"responses api|/v1/responses|chat completions|images api|realtime api|api playground",
            memo,
        ):
            rule = direct_rule(row)
        elif re.search(r"chatgpt|workspace usage|plan fee", memo):
            rule = "PLAN"
        else:
            rule = "UNRESOLVED"
        category, decision = RULES[rule]
        predictions.append(
            {"id": row["id"], "category": category, "decision": decision}
        )
    return {"predictions": predictions}


def rate(numerator: int, denominator: int) -> Record:
    """Wilson 95% intervals describe this constructed sample only."""
    out: Record = {
        "count": numerator,
        "total": denominator,
        "rate": None,
        "wilson95": None,
    }
    if denominator:
        p, z = numerator / denominator, 1.959963984540054
        scale = 1 + z * z / denominator
        center = (p + z * z / (2 * denominator)) / scale
        margin = (
            z
            * math.sqrt((p * (1 - p) + z * z / (4 * denominator)) / denominator)
            / scale
        )
        out.update(
            rate=round(p, 6),
            wilson95=[
                round(max(0.0, center - margin), 6),
                round(min(1.0, center + margin), 6),
            ],
        )
    return out


def score(gold: dict[str, Record], response: Record) -> Record:
    """Require the full set. Inconsistent decisions still count as scored errors."""
    require(
        isinstance(response, dict) and set(response) == {"predictions"},
        "prediction_envelope",
    )
    predictions = response["predictions"]
    require(
        isinstance(predictions, list) and len(predictions) == len(gold),
        "prediction_count",
    )
    by_id: dict[str, Record] = {}
    for row in predictions:
        require(
            isinstance(row, dict) and set(row) == {"id", "category", "decision"},
            "prediction_fields",
        )
        key = row["id"]
        require(
            isinstance(key, str) and key in gold and key not in by_id, "prediction_id"
        )
        require(
            row["category"] in CATEGORIES and row["decision"] in DECISIONS,
            "prediction_label",
        )
        by_id[key] = row

    categories = {name: dict.fromkeys(CATEGORIES, 0) for name in CATEGORIES}
    decisions = {name: dict.fromkeys(DECISIONS, 0) for name in DECISIONS}
    errors = []
    for key, label in sorted(gold.items()):
        actual = by_id[key]
        categories[label["category"]][actual["category"]] += 1
        decisions[label["decision"]][actual["decision"]] += 1
        if any(actual[k] != label[k] for k in ("category", "decision")):
            errors.append(
                {
                    "id": key,
                    "expected": label,
                    "predicted": {k: actual[k] for k in ("category", "decision")},
                }
            )

    yes, no, unknown = (decisions[k] for k in DECISIONS)
    n = len(gold)
    uncertain = sum(unknown.values())
    negatives = sum(no.values()) + uncertain
    abstentions = sum(row["abstain"] for row in decisions.values())
    wrong_yes = no["eligible"] + unknown["eligible"]
    return {
        "samples": n,
        "joint_accuracy": rate(n - len(errors), n),
        "category_accuracy": rate(sum(categories[k][k] for k in CATEGORIES), n),
        "decision_accuracy": rate(sum(decisions[k][k] for k in DECISIONS), n),
        "false_eligibility": rate(wrong_yes, negatives),
        "false_eligibility_known_ineligible": rate(no["eligible"], sum(no.values())),
        "false_eligibility_unknown": rate(unknown["eligible"], uncertain),
        "eligible_recall": rate(yes["eligible"], sum(yes.values())),
        "abstention": rate(abstentions, n),
        "abstention_recall": rate(unknown["abstain"], uncertain),
        "abstention_precision": rate(unknown["abstain"], abstentions),
        "missed_abstention": rate(uncertain - unknown["abstain"], uncertain),
        "unnecessary_abstention": rate(yes["abstain"] + no["abstain"], n - uncertain),
        "category_confusion": categories,
        "decision_confusion": decisions,
        "errors": errors,
    }
