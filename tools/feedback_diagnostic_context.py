"""Share H10 diagnostic state across script and package entry points."""

from contextvars import ContextVar

FEEDBACK_FAILURE: ContextVar[tuple[str, str] | None] = ContextVar(
    "h10_failure", default=None
)
