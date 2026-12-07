"""Trusted default-branch publisher. No PR files are checked out or executed."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, cast

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.kpi.collect import SHA, collect, render_lines
from tools.kpi.measure import attempt, effective, native

REPO = os.environ.get("GITHUB_REPOSITORY", "")
MARKER = "<!-- engineering-kpi-pilot-v1 -->"
LIMIT = 4_000_000
SOURCE = {REPO: json.loads(Path("tools/kpi/paths.json").read_text())["ci_workflow"]}


def api(
    path: str, body: dict[str, Any] | None = None, method: str | None = None
) -> Any:
    cmd = ["gh", "api", f"repos/{REPO}/{path}".rstrip("/")]
    if method:
        cmd += ["-X", method]
    if body is not None:
        cmd += ["--input", "-"]
    raw = subprocess.check_output(
        cmd, input=json.dumps(body).encode() if body is not None else None
    )
    return json.loads(raw) if raw else None


def pages(path: str, field: str | None = None) -> Iterator[dict[str, Any]]:
    for page in range(1, 1001):
        data = api(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        rows = data[field] if field else data
        yield from rows
        if len(rows) < 100:
            return
    raise ValueError("pagination limit")


@lru_cache(maxsize=1)
def byte_stream_flags() -> list[str]:
    # Newer gh versions guard terminal output even when stdout is a private pipe.
    help_text = subprocess.check_output(["gh", "api", "--help"])
    return (
        ["--allow-escape-sequences"] if b"--allow-escape-sequences" in help_text else []
    )


def read_bytes(path: str, limit: int) -> bytes:
    with subprocess.Popen(
        ["gh", "api", *byte_stream_flags(), f"repos/{REPO}/{path}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        assert proc.stdout is not None
        raw = proc.stdout.read(limit + 1)
        if len(raw) > limit:
            proc.kill()
            raise ValueError("measurement exceeds read limit")
        if proc.wait():
            raise ValueError("measurement download failed")
    return raw


def artifact(row: dict[str, Any], filename: str, limit: int = LIMIT) -> Any:
    if row["expired"] or not 0 < row["size_in_bytes"] <= limit:
        raise ValueError("artifact unavailable")
    raw = read_bytes(f"actions/artifacts/{int(row['id'])}/zip", limit)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if (
            archive.namelist() != [filename]
            or archive.getinfo(filename).file_size > limit
        ):
            raise ValueError("invalid archive")
        return json.loads(archive.read(filename))


def source(run_id: int, number: int) -> dict[str, Any]:
    run = api(f"actions/runs/{run_id}/attempts/{number}")
    workflow = run["path"].split("/")[-1]
    if (
        run["repository"]["full_name"] != REPO
        or run["id"] != run_id
        or run["run_attempt"] != number
        or (workflow, run["event"])
        not in {("kpi-pr.yml", "pull_request"), (SOURCE[REPO], "push")}
        or run["path"] != ".github/workflows/" + workflow
        or run["workflow_id"] != api("actions/workflows/" + workflow)["id"]
        or run["status"] != "completed"
        or not SHA.fullmatch(run["head_sha"])
    ):
        raise ValueError("unexpected source")
    return cast(dict[str, Any], run)


def partition_line(raw: bytes) -> dict[str, Any]:
    entries = re.findall(
        rb"(?m)^\d{4}-[0-9T:.-]+Z KPI_NATIVE_V1 (\{[^\r\n]*\})\r?$", raw
    )
    if len(entries) != 1 or len(entries[0]) > LIMIT:
        raise ValueError("missing or ambiguous partition measurement")
    data = json.loads(entries[0])
    if not isinstance(data, dict):
        raise ValueError("invalid partition measurement")
    return data


def read_partitions(report: dict[str, Any], jobs: list[dict[str, Any]]) -> None:
    for job in jobs:
        match = re.fullmatch(
            r"validation / (quality|component|rust|mutation_[1-4])", job["name"]
        )
        if not match or job.get("run_attempt", report["attempt"]) != report["attempt"]:
            continue
        try:
            raw = read_bytes(f"actions/jobs/{int(job['id'])}/logs", 8_000_000)
            items = native(partition_line(raw), report, None, match[1])
            for item in items:
                item["job_id"] = job["id"]
            report["observations"].extend(items)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            report["missing"][match[1]] = "no valid native receipt in this job"


def read_attempt(repo: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    prefix = f"actions/runs/{run['id']}"
    jobs = list(pages(f"{prefix}/attempts/{run['run_attempt']}/jobs", "jobs"))
    report = attempt(repo, run, jobs)
    if run["event"] == "push":
        report["workflow_blob"] = api(f"contents/{run['path']}?ref={run['head_sha']}")[
            "sha"
        ]
        if run["path"] == ".github/workflows/validation.yml":
            read_partitions(report, jobs)
        for row in pages(prefix + "/artifacts", "artifacts"):
            match = re.fullmatch(
                r"kpi-native-(validate|quality|component|rust|mutation_[1-4])-"
                + str(run["run_attempt"]),
                row["name"],
            )
            if not match:
                continue
            try:
                expected_job = (
                    "Validate pushed commit"
                    if match[1] == "validate"
                    else "validation / " + match[1]
                )
                producers = [
                    j
                    for j in jobs
                    if j["name"] == expected_job
                    and j.get("run_attempt", run["run_attempt"]) == run["run_attempt"]
                ]
                if len(producers) != 1:
                    raise ValueError("unmatched producing job")
                data = artifact(row, "native.json")
                items = native(data, report, row["id"], match[1])
                for item in items:
                    item["job_id"] = producers[0]["id"]
                report["observations"].extend(items)
                if data.get("coverage"):
                    cov = data["coverage"]
                    if any(
                        not set(f["covered"]) <= set(f["eligible"])
                        for f in cov["files"].values()
                    ):
                        raise ValueError("coverage outside denominator")
                    report["coverage"] = cov
                    del report["missing"]["coverage"]
            except (
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                zipfile.BadZipFile,
                RecursionError,
            ):
                report["missing"]["native"] = "invalid measurement"
    if not report["observations"]:
        report["missing"].setdefault("native", "no matching test observations")
    return report


def pr_numbers(run: dict[str, Any]) -> list[int]:
    if run["event"] == "pull_request":
        # Fork runs can lack a pull_requests entry. Resolve by API head repo, branch and commit.
        head_repo = run.get("head_repository")
        if not head_repo:
            return []
        return [
            p["number"]
            for p in pages("pulls?state=open")
            if p["head"]["repo"]
            and p["head"]["repo"]["id"] == head_repo["id"]
            and p["head"]["ref"] == run["head_branch"]
            and p["head"]["sha"] == run["head_sha"]
        ]
    return [
        p["number"]
        for p in pages("commits/" + run["head_sha"] + "/pulls")
        if p["state"] == "open"
        and p["base"]["repo"]["full_name"] == REPO
        and p["head"]["sha"] == run["head_sha"]
    ]


def current(pr: dict[str, Any]) -> tuple[str, str]:
    return pr["head"]["sha"], pr["base"]["sha"]


def publish(number: int, run: dict[str, Any], paths: str, comments: bool) -> None:
    pr = api(f"pulls/{number}")
    head, base = current(pr)
    if (
        number not in pr_numbers(run)
        or head != run["head_sha"]
        or not SHA.fullmatch(base)
        or pr["state"] != "open"
    ):
        return
    lines = "Unavailable (incomplete diff)"
    ancestor = "unavailable"
    try:
        subprocess.run(
            ["git", "fetch", "--no-tags", "origin", base, f"refs/pull/{number}/head"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        report = collect(".", base, head, json.loads(Path(paths).read_text()))
        ancestor = report["merge_base"]
        lines = render_lines(report)
    except (OSError, subprocess.CalledProcessError):
        pass
    text = [
        MARKER,
        "## Engineering KPIs",
        f"Head \U00000060{head}\U00000060 · merge base \U00000060{ancestor}\U00000060",
        lines,
        "### CI and tests",
    ]
    matching = [
        r
        for r in pages(
            "actions/workflows/" + SOURCE[REPO] + "/runs?event=push&head_sha=" + head,
            "workflow_runs",
        )
        if r["head_sha"] == head and r["status"] == "completed"
    ]
    if not matching:
        text.append("Unavailable (no completed push CI for this head).")
    repo = api("")
    coverage_seen = False
    for candidate in matching[:5]:
        reports = []
        for n in range(1, candidate["run_attempt"] + 1):
            obs = read_attempt(repo, source(candidate["id"], n))
            reports.append(obs)
            gap = obs.get("without_visible_job_seconds")
            visible = f", no visible job running {gap:g} s" if gap is not None else ""
            text.append(
                f"- [Run {obs['run_id']}, attempt {n}]({obs['evidence_url']}) · {obs['status']} · "
                f"attempt elapsed {obs['elapsed_seconds']} s, through last job {obs['job_span_seconds']} s{visible}"
            )
        scopes: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for obs in reports:
            cov = obs["coverage"]
            if cov:
                scope = (cov["tool"], cov["version"], cov["kind"], cov["scope_digest"])
                files = scopes.setdefault(scope, {})
                for name, data in cov["files"].items():
                    eligible, covered = files.setdefault(name, (set(), set()))
                    eligible.update(data["eligible"])
                    covered.update(data["covered"])
        for scope, files in scopes.items():
            denominator = sum(len(v[0]) for v in files.values())
            numerator = sum(len(v[1]) for v in files.values())
            text.append(
                f"Python source lines covered: {numerator} / {denominator} ({scope[0]} {scope[1]})."
            )
            coverage_seen = True
        counts, summaries = effective(reports)
        histories: dict[str, list[dict[str, Any]]] = {}
        for obs in reports:
            for item in obs["observations"]:
                if "case_id" in item and (item["started"] or item["outcome"]):
                    histories.setdefault(item["case_id"], []).append(item)
        reused: dict[int, int] = {}
        flakes = []
        for case, seq in histories.items():
            first, last = seq[0], seq[-1]
            if last["attempt"] != reports[-1]["attempt"]:
                reused[last["attempt"]] = reused.get(last["attempt"], 0) + 1
            if first["outcome"] != last["outcome"]:
                flakes.append(
                    f"{case[:12]}: {first['outcome']} (attempt {first['attempt']}) → {last['outcome']} (attempt {last['attempt']})"
                )
        for original, count in sorted(reused.items()):
            text.append(f"{count} case results retained from attempt {original}.")
        if flakes:
            text.append("Changed outcomes: " + ", ".join(flakes[:20]))
        if counts:
            text.append(
                "Cases: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
            )
        for item in summaries:
            text.append(
                f"- {item['suite']} (attempt {item['attempt']}): native ran {item['native_ran']}, skipped {item['skipped']}"
            )
        if not counts and not summaries:
            text.append("Test counts unavailable (no matching native receipt).")
    text += [
        *(
            []
            if coverage_seen
            else ["Coverage unavailable (no native coverage receipt)."]
        ),
        "Product latency unavailable (no candidate-bound oracle).",
        f"[Producing run {run['id']}, attempt {run['run_attempt']}](https://github.com/{REPO}/actions/runs/{run['id']}/attempts/{run['run_attempt']})",
    ]
    body = "\n\n".join(text)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as stream:
        print(body, file=stream)
    if not comments:
        return
    existing = next(
        (
            c
            for c in pages(f"issues/{number}/comments")
            if c["user"]["id"] == 41898282 and c["body"].startswith(MARKER + "\n")
        ),
        None,
    )
    latest = api(f"pulls/{number}")
    if current(latest) == (head, base) and latest["state"] == "open":
        api(
            f"issues/comments/{existing['id']}"
            if existing
            else f"issues/{number}/comments",
            {"body": body},
            "PATCH" if existing else "POST",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["resolve", "publish"])
    parser.add_argument("run_id", type=int)
    parser.add_argument("attempt", type=int)
    parser.add_argument("--pr", type=int)
    parser.add_argument("--paths", default="tools/kpi/paths.json")
    args = parser.parse_args()
    run = source(args.run_id, args.attempt)
    if args.mode == "resolve":
        record = read_attempt(api(""), run)
        prs = pr_numbers(run)
        record["pull_requests"] = []
        for number in prs:
            pr = api(f"pulls/{number}")
            head, base = current(pr)
            if head != run["head_sha"]:
                continue
            entry = dict(
                pr=number, base_tip=base, pr_head=head, merge_base=None, totals=None
            )
            try:
                subprocess.run(
                    [
                        "git",
                        "fetch",
                        "--no-tags",
                        "origin",
                        base,
                        f"refs/pull/{number}/head",
                    ],
                    check=True,
                )
                change = collect(
                    ".", base, head, json.loads(Path(args.paths).read_text())
                )
                entry.update(merge_base=change["merge_base"], totals=change["totals"])
            except (OSError, subprocess.CalledProcessError):
                record["missing"]["lines"] = "incomplete diff"
            record["pull_requests"].append(entry)
        Path("attempt.json").write_text(json.dumps(record))
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("prs=" + json.dumps(prs), file=out)
    else:
        publish(args.pr, run, args.paths, os.environ.get("KPI_COMMENTS") == "true")
