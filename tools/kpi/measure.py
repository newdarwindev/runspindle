"""Build sanitized attempt observations from Actions API metadata and native receipts."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from tools.kpi.validate import SCHEMAS, validate

HEX = re.compile(r"[0-9a-f]{64}")
OUTCOMES = {
    "passed",
    "failed",
    "errored",
    "skipped",
    "unexpected_success",
    "expected_failure",
}
CONCLUSIONS = {
    "success",
    "failure",
    "cancelled",
    "timed_out",
    "skipped",
    "neutral",
    "action_required",
    "stale",
    "startup_failure",
}
PHASES = {
    "Set up job": "hosted_setup",
    "Install speech test dependencies": "dependency_setup",
    "Test the operator and speech services": "tests",
}


def seconds(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    delta = (
        datetime.fromisoformat(end.replace("Z", "+00:00"))
        - datetime.fromisoformat(start.replace("Z", "+00:00"))
    ).total_seconds()
    return delta if delta >= 0 else None


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def visible_job_timing(
    start: str | None, jobs: list[dict[str, Any]]
) -> dict[str, float | None]:
    """Measure a successful attempt, not host utilisation or queue attribution."""
    fields = (
        "to_first_visible_job_seconds",
        "visible_active_job_seconds",
        "without_visible_job_seconds",
        "summed_visible_job_seconds",
    )
    missing: dict[str, float | None] = dict.fromkeys(fields)
    if not isinstance(start, str) or not start or not jobs:
        return missing
    intervals: list[tuple[float, float]] = []
    for job in jobs:
        if job.get("conclusion") != "success":
            return missing
        started_at = job.get("started_at")
        completed_at = job.get("completed_at")
        if not isinstance(started_at, str) or not isinstance(completed_at, str):
            return missing
        try:
            left = seconds(start, started_at)
            right = seconds(start, completed_at)
        except (TypeError, ValueError):
            return missing
        if left is None or right is None or right < left:
            return missing
        intervals.append((left, right))
    intervals.sort()
    active = 0.0
    previous_end = 0.0
    for left, right in intervals:
        active += max(0.0, right - max(previous_end, left))
        previous_end = max(previous_end, right)
    return dict(
        zip(
            fields,
            (
                intervals[0][0],
                active,
                max(0.0, previous_end - active),
                sum(right - left for left, right in intervals),
            ),
            strict=True,
        )
    )


def attempt(
    repo: dict[str, Any], run: dict[str, Any], jobs: list[dict[str, Any]]
) -> dict[str, Any]:
    starts = run["created_at"] if run["run_attempt"] == 1 else run["run_started_at"]
    terminal = max(
        (j["completed_at"] for j in jobs if j.get("completed_at")), default=None
    )
    status = run["conclusion"] if run["conclusion"] in CONCLUSIONS else "unknown"
    result: dict[str, Any] = dict(
        schema_version=1,
        repository=repo["full_name"],
        repository_id=repo["id"],
        visibility=repo["visibility"],
        workflow_path=run["path"],
        workflow_revision=run["head_sha"] if run["event"] == "push" else None,
        event=run["event"],
        run_id=run["id"],
        attempt=run["run_attempt"],
        checked_out_sha=run["head_sha"] if run["event"] == "push" else None,
        pr_head=run["head_sha"],
        status=status,
        clock="github_utc",
        unit="s",
        started_at=starts,
        completed_at=terminal,
        cache="unknown",
        evidence_url=f"https://github.com/{repo['full_name']}/actions/runs/{run['id']}/attempts/{run['run_attempt']}",
        jobs=[],
        observations=[],
        coverage=None,
        product_latency=None,
        missing={
            "coverage": "no compatible native receipt",
            "product_latency": "no product oracle",
            "cache": "no cache evidence",
            "runner_image": "no image evidence",
            "dependency_wait": "dependency readiness unavailable",
        },
    )
    result["completed_at"] = run["updated_at"]
    result["terminal_time_source"] = "completed run updated_at"
    result["elapsed_seconds"] = seconds(starts, run["updated_at"])
    result["submission_to_terminal_seconds"] = seconds(
        run["created_at"], run["updated_at"]
    )
    result["job_span_seconds"] = seconds(starts, terminal)
    result["submission_to_last_job_seconds"] = seconds(run["created_at"], terminal)
    result.update(visible_job_timing(starts, jobs if status == "success" else []))
    if result["visible_active_job_seconds"] is None:
        result["missing"]["visible_job_timing"] = (
            "needs a successful attempt with complete job timestamps"
        )
    # GitHub supplies job completion timestamps. updated_at can also change after completion.
    for job in jobs:
        labels = job.get("labels", [])
        runner = next(
            (x for x in ("ubuntu-24.04", "windows-2025") if x in labels), None
        )
        if any(x.startswith("runspindle-strix-direct-") for x in labels):
            runner = "runspindle-strix-direct"
        phases = []
        for step in job.get("steps", []):
            name = step["name"]
            phase = PHASES.get(name)
            if name.startswith("Run actions/checkout@"):
                phase = "checkout"
            if re.fullmatch(
                r"Run (quality|component|rust|mutation_[1-4]) partition", name
            ):
                phase = name
            phases.append(
                dict(
                    number=step["number"],
                    phase=phase or "unmapped",
                    started_at=step.get("started_at"),
                    completed_at=step.get("completed_at"),
                    seconds=seconds(step.get("started_at"), step.get("completed_at")),
                    status=step.get("conclusion"),
                )
            )
        result["jobs"].append(
            dict(
                job_id=job["id"],
                job_key=digest(job["name"]),
                runner_class=runner,
                runner_image=None,
                status=job["conclusion"],
                created_at=job.get("created_at"),
                started_at=job.get("started_at"),
                completed_at=job.get("completed_at"),
                wait_seconds=seconds(job.get("created_at"), job.get("started_at")),
                runner_seconds=seconds(job.get("started_at"), job.get("completed_at")),
                steps=phases,
            )
        )
    return result


def native(
    data: dict[str, Any], report: dict[str, Any], artifact_id: int | None, shard: str
) -> list[dict[str, Any]]:
    validate(data, SCHEMAS["cases" if shard == "validate" else "partition"])
    if (
        data["schema_version"] != 1
        or data["checked_out_sha"] != report["checked_out_sha"]
        or data["run_id"] != str(report["run_id"])
        or data["attempt"] != str(report["attempt"])
    ):
        raise ValueError("unmatched receipt")
    source = dict(
        artifact_id=artifact_id, attempt=report["attempt"], shard=shard, retry=0
    )
    if shard == "validate":
        if (data["framework"], data["target"], data["suite"]) != (
            "unittest",
            "tests",
            "operator-and-speech",
        ):
            raise ValueError("wrong suite")
        result = []
        for key, case in data["cases"].items():
            if (
                not HEX.fullmatch(key)
                or type(case["discovered"]) is not bool
                or type(case["started"]) is not bool
                or case["outcome"] not in OUTCOMES | {None}
            ):
                raise ValueError("invalid case")
            result.append(
                dict(
                    **source,
                    suite=data["suite"],
                    target="tests",
                    framework="unittest",
                    case_id=key,
                    started=case["started"],
                    discovered=case["discovered"],
                    outcome=case["outcome"],
                )
            )
        return result
    result = [
        dict(
            **source,
            suite="python-tests",
            target="tests",
            framework="unittest",
            case_id=key,
            discovered=None,
            started=True,
            outcome=outcome,
        )
        for key, outcome in data.get("cases", {}).items()
    ]
    for item in data["summaries"]:
        if not re.fullmatch("[a-z0-9-]{1,64}", item["suite"]):
            raise ValueError("invalid suite")
        for key in ("tests_run", "tests_skipped"):
            if type(item[key]) is not int or not 0 <= item[key] <= 10_000_000:
                raise ValueError("invalid summary")
        if item["tests_skipped"] > item["tests_run"]:
            raise ValueError("invalid skip count")
        result.append(
            dict(
                **source,
                suite=item["suite"],
                native_ran=item["tests_run"],
                skipped=item["tests_skipped"],
            )
        )
    return result


def effective(
    attempts: list[dict[str, Any]],
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    history: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    summaries = {}
    for report in sorted(attempts, key=lambda r: r["attempt"]):
        for item in report["observations"]:
            if "case_id" in item:
                key = (
                    report["repository_id"],
                    item["framework"],
                    item["suite"],
                    item["target"],
                    item["case_id"],
                )
                history[key].append(item)
            else:
                summaries[item["shard"], item["suite"]] = item
    counts: Counter[str] = Counter()
    for seq in history.values():
        runs = [x for x in seq if x["started"] or x["outcome"] is not None]
        if any(x["discovered"] is not None for x in seq):
            counts["discovered"] += any(x["discovered"] for x in seq)
        counts["started"] += any(x["started"] for x in seq)
        if runs:
            counts[runs[-1]["outcome"] or "unfinished"] += 1
            counts["changed_outcome"] += runs[0]["outcome"] != runs[-1]["outcome"]
    return dict(counts), list(summaries.values())
