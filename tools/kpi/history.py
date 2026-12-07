"""Incrementally compact trusted attempt artifacts by UTC month and comparable cohort."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.kpi.report import REPO, api, artifact, pages


def month_rows(row: dict[str, Any]) -> list[list[Any]]:
    lane_set = sorted((j["job_key"], j["runner_class"]) for j in row["jobs"])
    cohort = json.dumps(
        [
            row["workflow_path"],
            row.get("workflow_blob"),
            row["event"],
            lane_set,
            row["cache"],
        ]
    )
    rows = []
    for metric in (
        "elapsed_seconds",
        "submission_to_terminal_seconds",
        "job_span_seconds",
        "submission_to_last_job_seconds",
        "to_first_visible_job_seconds",
        "visible_active_job_seconds",
        "without_visible_job_seconds",
        "summed_visible_job_seconds",
    ):
        # Old attempt artifacts predate the visible-job fields.
        if metric in row:
            rows.append([metric, cohort, row["status"], row[metric]])
    for job in row["jobs"]:
        lane = json.dumps([cohort, job["job_key"], job["runner_class"]])
        for metric in ("wait_seconds", "runner_seconds"):
            rows.append([metric, lane, job["status"], job[metric]])
        for phase in job["steps"]:
            rows.append(
                [
                    "step_seconds",
                    json.dumps([lane, phase["phase"], phase["number"]]),
                    phase["status"],
                    phase["seconds"],
                ]
            )
    for entry in row.get("pull_requests", []):
        for purpose, values in (entry["totals"] or {}).items():
            for key in ("added", "removed", "net", "files", "unavailable"):
                rows.append(
                    [
                        "pr_" + key,
                        json.dumps([cohort, purpose]),
                        row["status"],
                        values[key],
                    ]
                )
    case_counts: dict[tuple[str, str], int] = defaultdict(int)
    for item in row["observations"]:
        scope = json.dumps([cohort, item["suite"], item["shard"]])
        if "native_ran" in item:
            rows.append(["native_ran", scope, row["status"], item["native_ran"]])
        elif item["outcome"]:
            case_counts[scope, item["outcome"]] += 1
    for (scope, outcome), count in case_counts.items():
        rows.append(["case_outcome", scope, outcome, count])
    coverage = row["coverage"]
    if coverage:
        for key in ("covered", "eligible"):
            value = sum(len(set(f[key])) for f in coverage["files"].values())
            rows.append(
                [
                    f"lines_{key}",
                    json.dumps([cohort, coverage["scope_digest"], coverage["version"]]),
                    row["status"],
                    value,
                ]
            )
    else:
        rows.append(["source_coverage", cohort, row["status"], None])
    rows.append(["product_latency", cohort, row["status"], None])
    return rows


def compact(records: dict[str, list[list[Any]]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str], list[Any]] = defaultdict(list)
    for rows in records.values():
        for metric, cohort, outcome, value in rows:
            groups[metric, cohort, outcome].append(value)
    result = []
    for (metric, cohort, outcome), values in groups.items():
        nums = sorted(v for v in values if v is not None)

        def quantile(p: float) -> float | None:
            return float(nums[math.ceil(len(nums) * p) - 1]) if nums else None

        result.append(
            dict(
                metric=metric,
                cohort=json.loads(cohort),
                outcome=outcome,
                n=len(nums),
                missing=len(values) - len(nums),
                p50=quantile(0.5),
                p90=quantile(0.9),
                p95=quantile(0.95),
            )
        )
    return result


def trusted(row: dict[str, Any], workflow_id: int, branch: str) -> bool:
    run = row.get("workflow_run")
    if not run or run["head_branch"] != branch:
        return False
    meta = api(f"actions/runs/{int(run['id'])}")
    return (
        meta["workflow_id"] == workflow_id
        and meta["event"] in {"workflow_run", "schedule"}
        and meta["head_branch"] == branch
        and meta["head_repository"]["full_name"] == REPO
    )


def main() -> None:
    now = datetime.now(timezone.utc)
    branch = api("")["default_branch"]
    if os.environ["GITHUB_REF"] != "refs/heads/" + branch:
        raise ValueError("default branch required")
    cutoff = (now - timedelta(days=31)).isoformat()
    wf = api("actions/workflows/kpi-report.yml")["id"]
    history = Path("monthly")
    history.mkdir(exist_ok=True)
    all_rows = []
    for row in pages("actions/artifacts", "artifacts"):
        if row["created_at"] < cutoff:
            break
        if not row["expired"] and (
            row["name"].startswith("kpi-attempt-")
            or row["name"].startswith("kpi-month-")
        ):
            if trusted(row, wf, branch):
                all_rows.append(row)
    months = {}
    for row in all_rows:
        if not row["name"].startswith("kpi-attempt-"):
            continue
        rec = artifact(row, "attempt.json")
        month = rec["started_at"][:7]
        if month not in months:
            previous = next(
                (r for r in all_rows if r["name"] == "kpi-month-" + month), None
            )
            months[month] = (
                artifact(previous, month + ".json", limit=128_000_000)["samples"]
                if previous
                else {}
            )
            if not previous and Path("prior", month + ".json").is_file():
                months[month] = json.loads(Path("prior", month + ".json").read_text())[
                    "samples"
                ]
        months[month][f"{int(rec['run_id'])}.{int(rec['attempt'])}"] = month_rows(rec)
    for month, samples in months.items():
        (history / (month + ".json")).write_text(
            json.dumps(
                dict(
                    schema_version=1,
                    repository=REPO,
                    month=month,
                    samples=samples,
                    groups=compact(samples),
                ),
                sort_keys=True,
            )
        )
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        print("months=" + json.dumps(sorted(months)), file=stream)


def retire_superseded(month: str, replacement: int) -> None:
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("invalid month")
    branch = api("")["default_branch"]
    if (
        os.environ["GITHUB_REF"] != "refs/heads/" + branch
        or os.environ["GITHUB_EVENT_NAME"] != "schedule"
    ):
        raise ValueError("scheduled default branch required")
    name = "kpi-month-" + month
    current = api(f"actions/artifacts/{replacement}")
    if current["name"] != name or current["workflow_run"]["id"] != int(
        os.environ["GITHUB_RUN_ID"]
    ):
        raise ValueError("replacement not bound to scheduled run")
    retained = artifact(current, month + ".json", limit=128_000_000)
    subprocess.check_call(
        ["git", "fetch", "--no-tags", "--depth=1", "origin", "refs/heads/kpi-history"]
    )
    history = json.loads(
        subprocess.check_output(["git", "show", f"FETCH_HEAD:{month}.json"])
    )
    if (
        retained != history
        or retained.get("repository") != REPO
        or retained.get("month") != month
    ):
        raise ValueError("replacement differs from retained repository history")
    workflow_id = api("actions/workflows/kpi-report.yml")["id"]
    old = list(pages("actions/artifacts?name=" + name, "artifacts"))
    for row in old:
        if (
            row["name"] == name
            and row["id"] < replacement
            and trusted(row, workflow_id, branch)
        ):
            previous = artifact(row, month + ".json", limit=128_000_000)
            if (
                previous.get("repository") != REPO
                or previous.get("month") != month
                or any(
                    retained["samples"].get(key) != value
                    for key, value in previous["samples"].items()
                )
            ):
                raise ValueError("replacement omits prior monthly samples")
            api(f"actions/artifacts/{int(row['id'])}", method="DELETE")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        retire_superseded(sys.argv[1], int(sys.argv[2]))
    else:
        main()
