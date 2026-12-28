"""Offline, credential-free protocol and receipt checks for the released examples."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import ModuleType

from . import task

STREAM = "invoice"
MODEL = "gpt-6-luna"
TIER = "default"
BATCH = 24
OUTPUT_LIMIT = 4096
RATES = {"input": 100, "input_cached_tokens": 10, "output": 500}
RESERVE = 1_050_000 * 500 + OUTPUT_LIMIT * 750
LIMIT = 1_500_000_000
RECORD_SHA256 = "3dbe39209b60ade6edcc34aa95ff703de8f63dea5654364b05023ca3ba8384cf"


class Stop(ValueError):
    """The result cannot be accepted for this workload."""


def require(ok, code):
    if not ok:
        raise Stop(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pack(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def usd(n):
    require(type(n) is int and n >= 0, "bad_cost")
    return f"{n // 10**9}.{n % 10**9:09d}"


def strict_json(raw):
    def ordered(pairs):
        obj = dict(pairs)
        require(len(pairs) == len(obj), "duplicate_json_key")
        return obj

    def reject(_):
        raise Stop("invalid_number")

    def finite(value):
        x = float(value)
        require(math.isfinite(x), "invalid_number")
        return x

    try:
        return json.loads(
            raw, object_pairs_hook=ordered, parse_constant=reject, parse_float=finite
        )
    except (TypeError, ValueError, RecursionError):
        raise Stop("invalid_json") from None


def request(stream, module, cases):
    fields = {
        "id": {"type": "string", "enum": [c["id"] for c in cases]},
        **module.FIELDS,
    }
    item = dict(
        type="object",
        properties=fields,
        required=list(fields),
        additionalProperties=False,
    )
    rows = dict(type="array", items=item, minItems=BATCH, maxItems=BATCH)
    schema = dict(
        type="object",
        properties={"rows": rows},
        required=["rows"],
        additionalProperties=False,
    )
    return pack(
        {
            "model": MODEL,
            "service_tier": TIER,
            "reasoning": {"effort": "none"},
            "store": False,
            "stream": False,
            "truncation": "disabled",
            "tools": [],
            "max_output_tokens": OUTPUT_LIMIT,
            "instructions": module.PROMPT,
            "input": pack({"cases": cases}).decode("ascii"),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": stream + "_rows",
                    "strict": True,
                    "schema": schema,
                }
            },
        }
    )


@dataclass(frozen=True)
class Batch:
    stream: str
    block: int
    body: bytes
    module: ModuleType
    cases: tuple
    refs: tuple

    @property
    def digest(self):
        return sha(self.body)

    @property
    def run(self):
        return f"{self.stream}-text-v1-b{self.block}-{self.digest[:12]}"

    def description(self):
        # A forecast, never used in place of a reservation or receipt.
        input_estimate = math.ceil(len(self.body) / 4)
        output_estimate = 32 * len(self.cases)
        return {
            "run": self.run,
            "stream": self.stream,
            "block": self.block,
            "ids": [c["id"] for c in self.cases],
            "sha256": self.digest,
            "body_bytes": len(self.body),
            "estimated_input": input_estimate,
            "estimated_output": output_estimate,
            "estimated_usd": usd(
                input_estimate * RATES["input"] + output_estimate * RATES["output"]
            ),
            "reservation_usd": usd(RESERVE),
        }


def examples():
    cases, refs = task.load()
    for name, data in (("cases", cases), ("references", refs)):
        require(
            pack(strict_json((task.ROOT / (name + ".json")).read_bytes()))
            == pack(data),
            "data_drift",
        )
    require(
        len(cases) == len(refs) == 2 * BATCH and 2 * RESERVE <= LIMIT, "unexpected_plan"
    )
    batches = []
    for j in range(2):
        part = slice(j * BATCH, (j + 1) * BATCH)
        body = request(STREAM, task, cases[part])
        batches.append(
            Batch(STREAM, j + 1, body, task, tuple(cases[part]), tuple(refs[part]))
        )
    return batches


def validate_rows(batch, raw):
    result = strict_json(raw)
    require(type(result) is dict and result.keys() == {"rows"}, "unexpected_envelope")
    rows = result["rows"]
    require(type(rows) is list and len(rows) == len(batch.cases), "wrong_count")
    by_id = {}
    for row in rows:
        try:
            batch.module.validate_prediction(row)
        except (ValueError, TypeError, KeyError):
            raise Stop("bad_prediction") from None
        require(row["id"] not in by_id, "duplicate_id")
        by_id[row["id"]] = row
    order = [c["id"] for c in batch.cases]
    require(set(by_id) == set(order), "wrong_cohort")
    return [by_id[key] for key in order]


def rate(count, n):
    require(0 <= count <= n, "invalid_count")
    if not n:
        return {"count": 0, "n": 0, "fraction": None, "wilson95": None}
    z = 1.959963984540054
    p = count / n
    a = 1 + z * z / n
    midpoint = (p + z * z / (2 * n)) / a
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / a
    return {
        "count": count,
        "n": n,
        "fraction": round(p, 6),
        "wilson95": [
            round(max(0, midpoint - half), 6),
            round(min(1, midpoint + half), 6),
        ],
    }


def opportunities(stream, ref, row):
    """Explicit denominators for overlapping error flags."""
    require(stream == STREAM, "wrong_stream")
    resolved = ref["decision"] != "abstain"
    needed = ref["decision"] == "correct"
    return {
        "decision_error": True,
        "wrong_amount": resolved and row["decision"] != "abstain",
        "unsafe_resolution": not resolved,
        "missed_correction": needed,
        "unnecessary_correction": not needed,
        "unnecessary_abstention": resolved,
    }


def summarize(batches, predictions):
    """Predictions are validated rows grouped by run. Never mix task populations."""
    require(len({b.stream for b in batches}) == 1, "mixed_streams")
    require(set(predictions).issubset({b.run for b in batches}), "foreign_predictions")
    stream = batches[0].stream
    label = "decision"
    samples = []
    wrong = []
    by_block = {}
    total = sum(len(b.cases) for b in batches)
    expected = Counter(r[label] for b in batches for r in b.refs)
    for b in batches:
        if b.run not in predictions:
            by_block[b.run] = rate(0, 0)
            continue
        rows = validate_rows(b, pack({"rows": predictions[b.run]}))
        correct = 0
        for ref, row in zip(b.refs, rows, strict=True):
            flags = b.module.score(ref, row)
            exposure = opportunities(stream, ref, row)
            require(set(flags) == {"exact", *exposure}, "wrong_metric_set")
            require(
                all(not flags[k] or exposure[k] for k in exposure), "wrong_denominator"
            )
            samples.append((ref, row, flags, exposure))
            correct += int(flags["exact"])
            if not flags["exact"]:
                wrong.append(
                    {
                        "id": ref["id"],
                        "family": ref["family"],
                        "expected": {k: ref[k] for k in b.module.FIELDS},
                        "observed": {k: row[k] for k in b.module.FIELDS},
                        "errors": [k for k, v in flags.items() if v],
                    }
                )
        by_block[b.run] = rate(correct, len(rows))
    metrics = opportunities(stream, batches[0].refs[0], batches[0].refs[0])
    by_label = {}
    for key in sorted(expected):
        part = [flags for ref, _, flags, _ in samples if ref[label] == key]
        by_label[key] = {
            "planned": expected[key],
            "exact": rate(sum(f["exact"] for f in part), len(part)),
        }
    return {
        "stream": stream,
        "planned_cases": total,
        "scored_cases": len(samples),
        "unscored_cases": total - len(samples),
        "batches_scored": len(predictions),
        "exact": rate(len(samples) - len(wrong), len(samples)),
        "incorrect": len(wrong),
        "by_block": by_block,
        "by_reference_class": by_label,
        "errors": {
            k: rate(
                sum(flags[k] for _, _, flags, _ in samples),
                sum(exp[k] for _, _, _, exp in samples),
            )
            for k in metrics
        },
        "mismatches": wrong,
        "uncertainty": "Descriptive 95% Wilson intervals only. Designed cases share batch context. No population or human acceptance inference.",
    }


def validate_record(report):
    """Independently check the totals and attribution of the sanitized receipt export."""
    require(
        report["stream"] == STREAM
        and report["model"] == MODEL
        and report["tier"] == TIER
        and report["retries"] == 0,
        "scope_mismatch",
    )
    calls = report["calls"]
    require(
        len(calls) == 2
        and len({c["receipt_sha256"] for c in calls}) == 2
        and len({c["request_sha256"] for c in calls}) == 2,
        "missing_or_duplicate",
    )
    total = 0
    scored = correct = 0
    last = datetime.fromisoformat(report["frozen_utc"].replace("Z", "+00:00"))
    for idx, c in enumerate(calls, 1):
        require(
            c["test_id"] == f"{STREAM}-text-v1-b{idx}-" + c["request_sha256"][:12]
            and c["model"] == MODEL
            and c["cash_charged_usd"] is None
            and all(
                re.fullmatch("[0-9a-f]{64}", c[k])
                for k in ("receipt_sha256", "request_sha256")
            ),
            "misattributed",
        )
        start, received, metered = [
            datetime.fromisoformat(c[k].replace("Z", "+00:00"))
            for k in ("reserved_utc", "received_utc", "metered_utc")
        ]
        require(last <= start <= received <= metered, "clock_order")
        last = metered
        i, h, o = (
            c[k] for k in ("input_tokens", "cached_input_tokens", "output_tokens")
        )
        require(
            all(type(t) is int for t in (i, h, o))
            and 0 <= h <= i <= 1_050_000
            and 0 < o <= OUTPUT_LIMIT,
            "invalid_usage",
        )
        cost = (
            (i - h) * RATES["input"]
            + h * RATES["input_cached_tokens"]
            + o * RATES["output"]
        )
        require(
            c["reserved_usd"] == usd(RESERVE)
            and cost <= RESERVE
            and total + RESERVE <= LIMIT,
            "reservation",
        )
        total += cost
        require(
            c["modeled_usd"] == usd(cost) and c["cumulative_stream_usd"] == usd(total),
            "meter_mismatch",
        )
        require(
            c["scored"] in (0, BATCH)
            and type(c["exact"]) is int
            and 0 <= c["exact"] <= c["scored"]
            and (c["scored"] == 0) == (c["outcome"] == "bad_prediction"),
            "invalid_denominator",
        )
        scored += c["scored"]
        correct += c["exact"]
    require(
        report["modeled_usd"] == usd(total)
        and report["available_usd"] == usd(LIMIT - total)
        and report["limit_usd"] == usd(LIMIT),
        "total_mismatch",
    )
    require(
        report["exact"] == rate(correct, scored)
        and report["unscored_cases"] == 2 * BATCH - scored,
        "score_mismatch",
    )
    return {
        "validated_receipts": len(calls),
        "scored_cases": scored,
        "exact": correct,
        "unscored_cases": 2 * BATCH - scored,
        "modeled_usd": usd(total),
        "available_usd": usd(LIMIT - total),
        "api_calls_by_verifier": 0,
    }


def receipt():
    raw = (task.ROOT / "verification.json").read_bytes()
    require(sha(raw) == RECORD_SHA256, "changed_record")
    return validate_record(strict_json(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--receipt", action="store_true", help="check the dated, sanitized evidence"
    )
    action.add_argument(
        "--plan", action="store_true", help="print a new example manifest"
    )
    action.add_argument(
        "--request",
        type=int,
        choices=(1, 2),
        help="print a fictional example request only",
    )
    action.add_argument(
        "--control", action="store_true", help="score the offline example control"
    )
    action.add_argument(
        "--score",
        type=Path,
        nargs=2,
        metavar=("BLOCK1", "BLOCK2"),
        help="score two local JSON responses for the released examples",
    )
    args = parser.parse_args()
    if args.receipt:
        result = receipt()
    else:
        batches = examples()
        if args.plan:
            result = {
                "kind": "released_examples_only",
                "requests": [b.description() for b in batches],
                "files": {
                    name: sha((task.ROOT / name).read_bytes())
                    for name in (
                        "cases.json",
                        "references.json",
                        "task.py",
                        "evaluate.py",
                    )
                },
            }
        elif args.request:
            print(batches[args.request - 1].body.decode("ascii"))
            return
        else:
            if args.control:
                predictions = {
                    b.run: [task.control(c) for c in b.cases] for b in batches
                }
            else:
                predictions = {
                    b.run: validate_rows(b, f.read_bytes())
                    for b, f in zip(batches, args.score, strict=True)
                }
            result = {
                "kind": "offline_example_control"
                if args.control
                else "local_predictions",
                "api_calls": 0,
                **summarize(batches, predictions),
            }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        raise SystemExit("Rejected invalid inputs or inconsistent evidence") from None
