"""Root feedback boundary diagnostics preserve failures and redact child data."""

from __future__ import annotations

import io
import json
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import (
    feedback_diagnostics,
    feedback_hero,
    hygiene,
    materialized_feedback_hero,
)

CANARY = "PRIVATE_SETUP_OR_WORKER_CANARY"


class FeedbackDiagnosticsTest(unittest.TestCase):
    def test_worker_failure_is_a_bounded_observed_return_class(self) -> None:
        for code, expected_code in (
            (0, "worker_unexpected_success"),
            (1, "worker_exit_1"),
            (2, "worker_exit_2"),
            (99, "worker_exit_other"),
            (-9, "worker_signalled"),
        ):
            with (
                self.subTest(code=code),
                patch.object(
                    subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess(
                        [CANARY], code, CANARY, CANARY
                    ),
                ),
                self.assertRaises(feedback_diagnostics.FeedbackDiagnostic) as error,
            ):
                feedback_diagnostics.run_feedback_worker(
                    [CANARY], stage="h10_followup_replay", expected=70, timeout=20
                )
            self.assertEqual(error.exception.envelope()["code"], expected_code)
            self.assertNotIn(CANARY, repr(error.exception.__dict__))

    def test_timeout_and_start_failure_never_print_os_or_child_detail(self) -> None:
        for reason, code in (
            (subprocess.TimeoutExpired([CANARY], 20, output=CANARY), "worker_timeout"),
            (OSError(CANARY), "worker_start_failed"),
        ):
            with (
                self.subTest(code=code),
                patch.object(subprocess, "run", side_effect=reason),
                self.assertRaises(feedback_diagnostics.FeedbackDiagnostic) as error,
            ):
                feedback_diagnostics.run_feedback_worker(
                    [CANARY], stage="h10_followup_prepare", expected=0, timeout=20
                )
            self.assertEqual(error.exception.envelope()["code"], code)
            self.assertNotIn(CANARY, repr(error.exception.__dict__))

    def test_expected_nonzero_fixture_exit_remains_accepted(self) -> None:
        with patch.object(
            subprocess, "run", return_value=subprocess.CompletedProcess([CANARY], 70)
        ):
            feedback_diagnostics.run_feedback_worker(
                [CANARY], stage="h10_followup_other_worker", expected=70, timeout=20
            )

    def test_root_entrypoint_propagates_setup_and_followup_failures(self) -> None:
        Stage = feedback_hero.FeedbackStage

        def fail_source() -> None:
            with feedback_hero.feedback_stage(Stage.SOURCE):
                raise ValueError(CANARY)

        def fail_replay() -> None:
            with patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    [CANARY], 2, CANARY.encode(), CANARY.encode()
                ),
            ):
                feedback_hero.run_feedback_worker(
                    [CANARY], stage=Stage.BATCH_REPLAY, expected=0, timeout=20
                )

        def fail_observation() -> None:
            with feedback_hero.feedback_stage(Stage.BATCH_READBACK):
                raise ValueError(CANARY)

        for failure, stage, code in (
            (fail_source, Stage.SOURCE, "validation"),
            (fail_replay, Stage.BATCH_REPLAY, "worker_exit_2"),
            (fail_observation, Stage.BATCH_READBACK, "validation"),
        ):
            with (
                self.subTest(stage=stage),
                patch("sys.argv", ["feedback_hero"]),
                patch.object(feedback_hero, "run", side_effect=lambda *_: failure()),
                redirect_stdout(io.StringIO()) as output,
                redirect_stderr(io.StringIO()) as diagnostic,
            ):
                self.assertEqual(feedback_hero.main(), 2)
            self.assertEqual(json.loads(output.getvalue())["status"], "failed")
            raw = diagnostic.getvalue()
            self.assertNotIn(CANARY, output.getvalue() + raw)
            self.assertEqual(len(raw.splitlines()), 1)
            self.assertLess(len(raw), 256)
            self.assertEqual(
                hygiene.reported_failure(raw, check_id="feedback-hero"),
                {
                    "category": "checker_report",
                    "provenance": "child_output_unverified",
                    "stage": stage,
                    "code": code,
                },
            )

    def test_materialized_setup_stops_before_work(self) -> None:
        with (
            feedback_hero.feedback_diagnostic_scope(),
            patch.object(
                materialized_feedback_hero,
                "verify_sources",
                side_effect=ValueError(CANARY),
            ),
            patch.object(materialized_feedback_hero, "run_feedback_worker") as worker,
            redirect_stderr(io.StringIO()) as diagnostic,
        ):
            try:
                materialized_feedback_hero.run_joint(Path("not-used"), Path("not-used"))
            except ValueError as error:
                feedback_hero.report_feedback_failure(error)
            else:
                self.fail("setup failure was not reported")
        worker.assert_not_called()
        raw = diagnostic.getvalue()
        self.assertEqual(json.loads(raw)["stage"], "h10_batch_followup")
        self.assertNotIn(CANARY, raw)


if __name__ == "__main__":
    unittest.main()
