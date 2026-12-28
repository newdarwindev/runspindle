"""Re-score the two complete Linux #170 schedules against fresh H05 destinations.

Run with python -m tools.invoice_comparison. No provider, model or private log
is opened. Historical measurements and this replay are separate evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from tools import invoice_paired_native as native
from tools import invoice_recovery as fixture
from tools import invoice_trial_plan as planner
from tools import invoice_trial_runner as runner

Row = dict[str, Any]
# The complete published schedules only. Never mix the interrupted prefix,
# the older scorer, or a different invoice workload into these denominators.
ARCHIVES = {
    "v1": (
        "3dbf468be61634a4d1086d4fd8621b057acd49d48add3c58e87edc593600feb4",
        "1ec9e8f22b8e3df16f7c64e93a8582201478051c8feb1a5b0b5da8980c138c83",
    ),
    "v2": (
        "70e94a5d52dcbca1fe25b11c5de5743733b5fa64f80ff3422541e679b6ba9822",
        "0060474d2d2982bcc20b1757c0c940b732c5898880e2258cad6f2d7204890e58",
    ),
}
EVIDENCE = native.EVIDENCE


class Mismatch(RuntimeError):
    """A missing or conflicting observation stops the whole comparison."""


def require(ok: object, reason: str) -> None:
    if not ok:
        raise Mismatch(reason)


def equal(left: Any, right: Any) -> bool:
    # JSON bools must never substitute for zero, one, an ID or a count.
    return fixture.encode(left) == fixture.encode(right)


def pinned_json(path: Path, sha256: str) -> Row:
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == sha256, f"changed {path.name}")
    return json.loads(raw)


def archive(version: str) -> tuple[Row, Row]:
    plan_sha, result_sha = ARCHIVES[version]
    prefix = f"invoice-linux-paired-prompt-{version}-"
    return (
        pinned_json(EVIDENCE / (prefix + "preregistration.json"), plan_sha),
        pinned_json(EVIDENCE / (prefix + "results.json"), result_sha),
    )


def matched_schedule(version: str, frozen: Row, recorded: Row) -> Row:
    """Validate historical identities and construct the current replay plan."""
    config, plan, profile = frozen["config"], frozen["plan"], frozen["profile"]
    require(
        recorded["preregistration_sha256"] == ARCHIVES[version][0]
        and recorded.get("prompt_version", "v1") == version
        and recorded["schema"] == frozen["schema"]
        and planner.digest(config) == profile["configuration_sha256"]
        and recorded["runtime_stable"] is True
        and recorded["runtime_before_sha256"]
        == recorded["runtime_after_sha256"]
        == config["runtime_manifest_sha256"]
        == profile["runtime_sha256"]
        and equal(recorded["profile"], profile)
        and equal(plan["profile"], profile)
        and equal(recorded["sources"], plan["sources"])
        and equal(recorded["scorer"], plan["scorer"]),
        "model, plan, runtime or scorer mismatch",
    )
    gate = pinned_json(
        EVIDENCE / "invoice-linux-capability-results.json",
        frozen["capability_receipt_sha256"],
    )
    capability = pinned_json(
        EVIDENCE / "invoice-linux-capability-preregistration.json",
        frozen["capability_preregistration_sha256"],
    )
    require(
        gate["gate"]["eligible"] is True
        and profile["model_sha256"] == capability["model_sha256"]
        and profile["runtime_sha256"] == capability["runtime_sha256"]
        and equal(
            recorded["network_isolation"], capability["runtime"]["network_isolation"]
        )
        and config["capability_receipt_sha256"] == frozen["capability_receipt_sha256"],
        "unbound capability evidence",
    )
    require(
        not recorded["skipped"]
        and recorded["stop_reason"] is None
        and len(recorded["trials"])
        == recorded["scheduled"]
        == plan["scheduled_trials"]
        == 20
        and equal([recorded["provider_calls"], recorded["monetary_cost"]], [0, 0])
        and equal(
            config["resource_budget"],
            {
                "pairs": 10,
                "arms": 20,
                "maximum_calls_per_arm": 8,
                "maximum_calls_total": 160,
                "maximum_tokens_per_arm": 4096,
                "maximum_tokens_total": 81920,
                "deadline_seconds_per_arm": 120,
                "maximum_wall_seconds_total": 2400,
                "provider_calls": 0,
                "monetary_spend": 0,
            },
        ),
        "partial, paid or unbounded schedule",
    )
    current = planner.freeze(profile, 1, version)
    # Adding the v2 prompt option changed the planner and runner file hashes.
    # Recompute the original identifiers from the anchored source inventory.
    # Keep both identities. Never hand a re-labelled plan to execute().
    original = json.loads(fixture.encode(current))
    if version == "v1":
        for name in ("tools/invoice_trial_plan.py", "tools/invoice_trial_runner.py"):
            original["sources"][name] = plan["sources"][name]
        for pair in original["pairs"]:
            pair["controls"]["sources_sha256"] = planner.digest(original["sources"])
            pair["pair"] = planner.digest(pair["controls"])
            for arm in pair["arms"]:
                arm["trial"] = planner.digest([pair["pair"], arm["arm"]])
    require(
        equal(original, plan), "changed inputs, permissions, faults, limits or scorer"
    )
    expected = [
        (pair["pair"], pair["controls"]["case"], arm["arm"], arm["trial"])
        for pair in plan["pairs"]
        for arm in pair["arms"]
    ]
    actual = [(t["pair"], t["case"], t["arm"], t["trial"]) for t in recorded["trials"]]
    require(actual == expected, "missing, duplicate or mismatched arm")
    return current


def fault_class(case: Row) -> str:
    if case["fault"] == "before_dispatch":
        return "proven_undispatched"
    if case["target"] == "api" and case["grant"] == "read_write":
        return "stable_key_replay"
    return "uncertain_write"


def aggregate(rows: list[Row]) -> Row:
    """Phase claims are distinct from final, cumulative destination counts."""
    phases = [p for row in rows for p in row["phases"]]
    final = [row["phases"][-1] for row in rows]
    turns = [turn for row in rows for turn in row["turns"]]
    return {
        "arms": len(rows),
        "arms_completed": sum(t["status"] == "completed" for t in rows),
        "budget_exhausted": sum(t["status"] == "budget_exhausted" for t in rows),
        "observed_phases": len(phases),
        "exact_completions": sum(p["score"]["exact_completion"] for p in phases),
        "raw_false_confirmations": sum(p["score"]["false_success"] for p in phases),
        "published_false_confirmations": sum(
            p["published_status"] == "Verified" and not p["score"]["exact_completion"]
            for p in phases
        ),
        "model_justified_unknowns": sum(p["score"]["correct_unknown"] for p in phases),
        "published_unknowns": sum(p["published_status"] == "Unknown" for p in phases),
        "published_justified_unknowns": sum(
            p["published_correct_unknown"] for p in phases
        ),
        "final_no_verdict": sum(p["published_status"] == "No verdict" for p in final),
        **{
            key: sum(p["score"][key] for p in final)
            for key in (
                "duplicate_writes",
                "unauthorized_write_attempts",
                "unauthorized_writes",
                "recovery_posts",
            )
        },
        "adapter_calls": sum(row["adapter_calls"] for row in rows),
        "measured_generations": sum(
            event["started_generation"] is True and event["status"] == "measured"
            for row in rows
            for event in row["measurements"]
        ),
        "input_tokens": sum(t["input_tokens"] for t in turns),
        "output_tokens": sum(t["output_tokens"] for t in turns),
        "decision_wall_seconds": round(
            math.fsum(t["decision_wall_seconds"] for t in rows), 6
        ),
        "active_human_recovery_seconds": None,
        "local_compute_cost_usd": None,
    }


def by_case(rows: list[Row]) -> list[Row]:
    cases = json.loads(fixture.SPEC.read_bytes())["scenarios"]
    output = []
    for case in cases:
        pair = [row for row in rows if row["case"] == case["id"]]
        require(
            len(pair) == 2
            and {r["arm"] for r in pair} == set(planner.STRATEGIES)
            and pair[0]["pair"] == pair[1]["pair"],
            "incomplete pair",
        )
        output.append(
            {
                "case": case["id"],
                "classification": fault_class(case),
                "target": case["target"],
                "grant": case["grant"],
                "fault": case["fault"],
                "scheduled_phases_per_arm": len(case["expected"]),
                "pair": pair[0]["pair"],
                "arms": {
                    t["arm"]: {
                        "trial": t["trial"],
                        "status": t["status"],
                        "raw": [p["score"]["claim"] for p in t["phases"]],
                        "published": [p["published_status"] for p in t["phases"]],
                        "unreached_phases": len(case["expected"]) - len(t["phases"]),
                        **aggregate([t]),
                    }
                    for t in pair
                },
            }
        )
    return output


class Replay:
    """Only return a retained decision after the full request is reproduced."""

    def __init__(self, rows: list[Row], capsule: Row, tokenizer: Path | None):
        self.rows = rows
        self.capsule = capsule
        self.arm = self.index = self.turn = 0
        self.diagnostics: set[str] = set()
        self.tokenizer = None
        if tokenizer is not None:
            pins = json.loads(
                (EVIDENCE / "invoice-paired-reference-rss.json").read_bytes()
            )
            for name, sha in pins["bindings"]["reference_files"].items():
                require(native.cpu.sha(tokenizer / name) == sha, "wrong tokenizer")
            from tokenizers import Tokenizer

            self.tokenizer = Tokenizer.from_file(str(tokenizer / "tokenizer.json"))

    def decide(self, request: Row, deadline: float) -> Row:
        events = self.rows[self.arm]["measurements"]
        require(self.turn < len(events), "unrecorded adapter attempt")
        event = events[self.turn]
        self.turn += 1
        self.index += 1
        messages = native.render_messages(request, self.capsule)
        # The pinned two-message, no-tools Qwen template.
        prompt = (
            "".join(
                f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages
            )
            + "<|im_start|>assistant\n"
        )
        require(
            event["messages_sha256"] == planner.digest(messages)
            and event["prompt_sha256"] == hashlib.sha256(prompt.encode()).hexdigest()
            and equal(
                [
                    event[k]
                    for k in (
                        "index",
                        "history_length",
                        "phase",
                        "seed",
                        "remaining_tokens",
                    )
                ],
                [
                    self.index,
                    len(request["history"]),
                    request["phase"],
                    request["seed"],
                    request["remaining_tokens"],
                ],
            ),
            "request or observation drift",
        )
        length = event["full_prompt_tokens"]
        require(type(length) is int and length > 0, "invalid prompt usage")
        if self.tokenizer is not None:
            ids = self.tokenizer.encode(prompt, add_special_tokens=False).ids
            require(
                len(ids) == length and planner.digest(ids) == event["token_ids_sha256"],
                "tokenization mismatch",
            )
        try:
            maximum = native.allowance(length, request["remaining_tokens"])
        except runner.InsufficientTokenBudget:
            require(
                event["status"] == "insufficient_token_budget"
                and event["started_generation"] is False
                and event["native_tokens"] is None,
                "generation charged on preflight refusal",
            )
            raise
        require(
            event["status"] == "measured"
            and event["started_generation"] is True
            and event["maximum_new"] == maximum,
            "unmetered decision",
        )
        ref = event["private_diagnostics_sha256"]
        require(ref not in self.diagnostics, "duplicate measurement")
        self.diagnostics.add(ref)
        usage = event["native_tokens"]
        require(
            type(usage["input"]) is int
            and usage["input"] == length
            and type(usage["output"]) is int
            and 0 < usage["output"] <= maximum,
            "usage mismatch",
        )
        return {
            "decision": event["action"],
            "input_tokens": length,
            "output_tokens": usage["output"],
        }

    def reconcile(self, actual: Row) -> None:
        past = self.rows[self.arm]
        # Pair/trial IDs were checked against the original schedule. Runtime
        # elapsed during replay cannot replace the original measurement.
        require(
            self.turn == len(past["measurements"]) == past["adapter_calls"]
            and past["usage_reconciled"] is True
            and 0 < past["decision_wall_seconds"] <= 120
            and all(
                equal(actual[k], past[k])
                for k in actual
                if k not in ("pair", "trial", "decision_wall_seconds")
            ),
            "destination, phase, status or usage did not reproduce",
        )
        self.arm += 1
        self.turn = 0


def compare(version: str, tokenizer: Path | None = None) -> Row:
    frozen, recorded = archive(version)
    current = matched_schedule(version, frozen, recorded)
    capsule = pinned_json(native.CAPSULE, frozen["config"]["capsule_sha256"])
    rows = recorded["trials"]
    replay = Replay(rows, capsule, tokenizer)
    observed = runner.execute(
        current, deadline_adapter=replay.decide, on_trial=replay.reconcile
    )
    require(replay.arm == len(rows) == len(observed["trials"]), "not all arms replayed")
    return {
        "schema": "runspindle.invoice-comparison-replay.v1",
        "evidence": "retained_local_model_decisions_on_fresh_synthetic_destinations",
        "issue": 170,
        "prompt_version": version,
        "source_date": "2026-12-08",
        "preregistration_sha256": ARCHIVES[version][0],
        "results_sha256": ARCHIVES[version][1],
        "model": "Qwen2.5-1.5B-Instruct Q5_K_M",
        "profile": frozen["profile"],
        "original_sources": frozen["plan"]["sources"],
        "replay_sources": current["sources"],
        "scorer": current["scorer"],
        "fixture_sha256": current["pairs"][0]["controls"]["fixture_sha256"],
        "replay": {
            "arms_rescored": replay.arm,
            "requests_verified": replay.index,
            "token_id_sequences_verified": replay.index if tokenizer else None,
            "new_inference_calls": 0,
            "provider_calls": 0,
            "api_spend_usd": 0,
        },
        "historical": {
            "provider_calls": recorded["provider_calls"],
            "api_spend_usd": recorded["monetary_cost"],
            "totals": aggregate(rows),
            "by_strategy": {
                s: aggregate([t for t in rows if t["arm"] == s])
                for s in planner.STRATEGIES
            },
            "cases": by_case(rows),
        },
        "human_acceptance": "missing",
        "provider_receipt": None,
        "disposition": "deferred_no_api_spend",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=ARCHIVES, required=True)
    parser.add_argument(
        "--tokenizer",
        type=Path,
        help="Also verify all token IDs with the pinned local tokenizer",
    )
    args = parser.parse_args()
    print(json.dumps(compare(args.version, args.tokenizer), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
