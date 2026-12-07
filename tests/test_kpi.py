from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from tools.kpi.collect import collect
from tools.kpi.measure import effective, native, seconds
from tools.kpi.validate import SCHEMAS, validate


class KpiTests(unittest.TestCase):
    def test_diff_moves_old_and_new_categories(self) -> None:
        rules = json.loads(Path("tools/kpi/paths.json").read_text())
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args: str) -> str:
                return subprocess.check_output(
                    ["git", "-C", directory, *args], text=True
                ).strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            (root / "docs").mkdir()
            old = root / "docs/a.txt"
            old.write_text("one\ntwo\nthree\nfour\nfive\n")
            git("add", ".")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            (root / "tests").mkdir()
            new = root / "tests/a.txt"
            old.rename(new)
            new.write_text(new.read_text().replace("one", "six"))
            (root / "unmatched").write_bytes(b"\0binary")
            git("add", ".")
            git("commit", "-qm", "change")
            rows = collect(root, base, git("rev-parse", "HEAD"), rules)
            validate(rows, SCHEMAS["lines"])
            self.assertEqual(rows["totals"]["docs"]["removed"], 1)
            self.assertEqual(rows["totals"]["tests"]["added"], 1)
            self.assertEqual(rows["totals"]["review"]["unavailable"], 1)

    def test_partial_rerun_and_missing_receipt(self) -> None:
        sample: dict[str, Any] = {
            "schema_version": 1,
            "checked_out_sha": "a" * 40,
            "attempt": "1",
            "run_id": "123",
            "suite": "operator-and-speech",
            "framework": "unittest",
            "target": "tests",
            "cases": {
                k * 64: dict(started=True, discovered=True, outcome=v)
                for k, v in [("a", "failed"), ("b", "passed")]
            },
        }
        report: dict[str, Any] = dict(
            checked_out_sha="a" * 40, run_id=123, attempt=1, repository_id=12
        )
        report["observations"] = native(sample, report, 2, "validate")
        newer = dict(report, attempt=2)
        sample["attempt"] = "2"
        del sample["cases"]["b" * 64]
        sample["cases"]["a" * 64]["outcome"] = "passed"
        newer["observations"] = native(sample, newer, 3, "validate")
        counts, _ = effective([newer, report])
        self.assertEqual((counts["passed"], counts["changed_outcome"]), (2, 1))
        self.assertEqual(effective([dict(report, observations=[])]), ({}, []))
        with self.assertRaises(ValueError):
            native(sample, dict(newer, checked_out_sha="b" * 40), 3, "validate")
        sample["cases"]["a" * 64]["outcome"] = "undocumented"
        with self.assertRaises(ValueError):
            native(sample, newer, 3, "validate")

    def test_rebase_while_rendering_discards_write(self) -> None:
        from tools.kpi import report

        run = dict(head_sha="a" * 40, id=42, run_attempt=1)

        def pr(head: str) -> dict[str, Any]:
            return dict(
                number=1, state="open", head={"sha": head}, base={"sha": "c" * 40}
            )

        with (
            TemporaryDirectory() as temp,
            patch.dict("os.environ", GITHUB_STEP_SUMMARY=temp + "/summary"),
            patch.object(
                report, "api", side_effect=[pr("a" * 40), {}, pr("b" * 40)]
            ) as api,
            patch.object(report, "pages", return_value=[]),
            patch.object(report, "pr_numbers", return_value=[1]),
            patch.object(subprocess, "run", side_effect=OSError),
        ):
            with patch.dict(report.SOURCE, {report.REPO: "ci.yml"}):
                report.publish(1, run, "paths.json", True)
            self.assertEqual(api.call_count, 3)

    def test_missing_timestamp(self) -> None:
        self.assertIsNone(seconds(None, "2026-12-01T00:00:01Z"))

    def test_visible_timing_separates_overlap_from_pre_start_and_gaps(self) -> None:
        from tools.kpi.measure import visible_job_timing

        def at(second: int) -> str:
            return f"2026-12-01T04:00:{second:02d}Z"

        def job(start: int, end: int) -> dict[str, str]:
            return dict(
                started_at=at(start), completed_at=at(end), conclusion="success"
            )

        self.assertEqual(
            visible_job_timing(at(0), [job(12, 14), job(4, 8), job(2, 6)]),
            dict(
                to_first_visible_job_seconds=2,
                visible_active_job_seconds=8,
                without_visible_job_seconds=6,
                summed_visible_job_seconds=10,
            ),
        )

    def test_visible_timing_marks_partial_or_inconsistent_evidence_unknown(
        self,
    ) -> None:
        from tools.kpi.measure import visible_job_timing

        stamp = "2026-12-01T04:00:00Z"
        job = dict(started_at=stamp, completed_at=stamp, conclusion="success")
        for jobs in (
            [],
            [job, job | {"completed_at": None}],
            [job | {"started_at": "not a timestamp"}],
            [job | {"started_at": "2026-12-01T04:00:01Z"}],
            [job | {"conclusion": "skipped"}],
        ):
            with self.subTest(jobs=jobs):
                self.assertEqual(set(visible_job_timing(stamp, jobs).values()), {None})

    def test_cancelled_job_before_discovery(self) -> None:
        from tools.kpi.measure import attempt

        stamp = "2026-12-01T04:00:00Z"
        run = dict(
            id=9,
            run_attempt=2,
            created_at="2026-12-01T01:00:00Z",
            run_started_at=stamp,
            updated_at="2026-12-01T04:00:06Z",
            head_sha="a" * 40,
            path=".github/workflows/ci.yml",
            conclusion="cancelled",
            event="push",
        )
        job = dict(
            id=7,
            name="validate",
            created_at=stamp,
            started_at=stamp,
            completed_at=run["updated_at"],
            conclusion="cancelled",
            steps=[],
        )
        rec = attempt(
            dict(full_name="example/test", id=1, visibility="private"), run, [job]
        )
        self.assertEqual(rec["elapsed_seconds"], 6)
        self.assertEqual(rec["submission_to_terminal_seconds"], 10806)
        self.assertEqual(rec["status"], "cancelled")
        self.assertEqual(rec["observations"], [])
        self.assertIsNone(rec["without_visible_job_seconds"])

    def test_new_head_replaces_bot_comment(self) -> None:
        from tools.kpi import report

        head = "b" * 40
        run = dict(head_sha=head, id=42, run_attempt=2)
        pr = dict(number=1, state="open", head={"sha": head}, base={"sha": "c" * 40})
        comment = dict(id=10, user={"id": 41898282}, body=report.MARKER + "\nold")
        with (
            TemporaryDirectory() as temp,
            patch.dict("os.environ", GITHUB_STEP_SUMMARY=temp + "/summary"),
            patch.object(report, "api", side_effect=[pr, {}, pr, {}]) as api,
            patch.object(report, "pages", side_effect=[[], [comment]]),
            patch.object(report, "pr_numbers", return_value=[1]),
            patch.object(subprocess, "run", side_effect=OSError),
            patch.dict(report.SOURCE, {report.REPO: "ci.yml"}),
        ):
            report.publish(1, run, "paths.json", True)
            path, payload, method = api.call_args.args
            self.assertEqual((path, method), ("issues/comments/10", "PATCH"))
            self.assertIn(head, payload["body"])
            self.assertIn("Unavailable", payload["body"])

    def test_log_reader_only_accepts_one_framed_receipt(self) -> None:
        from tools.kpi.report import partition_line

        line = b'2026-12-04T12:00:03.123Z KPI_NATIVE_V1 {"schema_version":1}\r\n'
        self.assertEqual(
            partition_line(b"unrelated log text\n" + line), {"schema_version": 1}
        )
        for bad in (
            line + line,
            b"command echo KPI_NATIVE_V1 {}",
            b"no native receipt",
        ):
            with self.assertRaises(ValueError):
                partition_line(bad)

    def test_monthly_cleanup_requires_complete_retained_history(self) -> None:
        from tools.kpi import history

        month = "2026-11"
        name = "kpi-month-" + month
        replacement = {"id": 8, "name": name, "workflow_run": {"id": 70}}
        old = {"id": 7, "name": name}
        prior = {
            "repository": "example/repo",
            "month": month,
            "samples": {"11.1": [["elapsed_seconds", "cohort", "success", 3]]},
        }

        for samples, should_delete in (({}, False), (prior["samples"], True)):
            retained = dict(prior, samples=samples)
            deleted: list[str] = []

            def api(path: str, body: Any = None, method: str | None = None) -> Any:
                if method == "DELETE":
                    deleted.append(path)
                    return None
                return {
                    "": {"default_branch": "main"},
                    "actions/artifacts/8": replacement,
                    "actions/workflows/kpi-report.yml": {"id": 2},
                }[path]

            with (
                self.subTest(should_delete=should_delete),
                patch.dict(
                    "os.environ",
                    GITHUB_REF="refs/heads/main",
                    GITHUB_EVENT_NAME="schedule",
                    GITHUB_RUN_ID="70",
                ),
                patch.object(history, "REPO", "example/repo"),
                patch.object(history, "api", side_effect=api),
                patch.object(history, "pages", return_value=[old]),
                patch.object(history, "trusted", return_value=True),
                patch.object(
                    history,
                    "artifact",
                    side_effect=lambda row, *_args, **_kwargs: (
                        retained if row["id"] == 8 else prior
                    ),
                ),
                patch.object(subprocess, "check_call"),
                patch.object(
                    subprocess,
                    "check_output",
                    return_value=json.dumps(retained).encode(),
                ),
            ):
                if should_delete:
                    history.retire_superseded(month, 8)
                else:
                    with self.assertRaisesRegex(ValueError, "omits prior"):
                        history.retire_superseded(month, 8)
                self.assertEqual(
                    deleted, ["actions/artifacts/7"] if should_delete else []
                )
