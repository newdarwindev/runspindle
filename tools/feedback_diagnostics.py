"""Closed-vocabulary failure markers for the Root feedback fixture harness."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager

from tools import hygiene


class FeedbackDiagnostic(ValueError):
    """A fixed boundary marker; never retain a worker command or its output."""

    def __init__(self, stage: str, code: str) -> None:
        super().__init__("bounded feedback validation failure")
        self.stage = stage
        self.code = code

    def envelope(self) -> dict[str, str | int]:
        if not hygiene.diagnostic_allowed(self.stage, self.code, "feedback-hero"):
            return {}
        return {
            "type": "verification_diagnostic",
            "version": 1,
            "stage": self.stage,
            "code": self.code,
        }


@contextmanager
def feedback_boundary(stage: str) -> Iterator[None]:
    try:
        yield
    except FeedbackDiagnostic:
        raise
    except Exception:
        raise FeedbackDiagnostic(stage, "boundary_failed") from None


def run_feedback_worker(
    command: list[str],
    *,
    stage: str,
    expected: int,
    timeout: int,
    environment: dict[str, str] | None = None,
) -> None:
    try:
        completed = subprocess.run(
            command, env=environment, capture_output=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        raise FeedbackDiagnostic(stage, "worker_timeout") from None
    except OSError:
        raise FeedbackDiagnostic(stage, "worker_start_failed") from None
    code = completed.returncode
    if code != expected:
        reason = {
            0: "worker_unexpected_success",
            1: "worker_exit_1",
            2: "worker_exit_2",
        }.get(code, "worker_signalled" if code < 0 else "worker_exit_other")
        raise FeedbackDiagnostic(stage, reason)


def emit_feedback_failure(error: FeedbackDiagnostic, lane: str) -> None:
    record = error.envelope()
    if record:
        print(json.dumps(record, sort_keys=True))
    else:
        print(
            json.dumps(
                {"lane": lane, "status": "failed", "reason": "bounded_validation_error"}
            )
        )
