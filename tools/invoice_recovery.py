"""Offline BDD comparison using two fictional destinations and a pinned H05 journal."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "scenarios/invoice-recovery-v1.json"
CRASH_AFTER_COMMIT = 23
LEASE_TICKS = 2


def encode(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def verify(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def setup(folder: Path, target: str, invoice: dict[str, Any]) -> None:
    with closing(sqlite3.connect(folder / "destination.sqlite")) as db, db:
        db.executescript("""
            CREATE TABLE ledger (id INTEGER PRIMARY KEY, target TEXT, op TEXT, payload TEXT, phase TEXT, session TEXT);
            CREATE TABLE pending (target TEXT, op TEXT, payload TEXT, phase TEXT, session TEXT);
            CREATE TABLE calls (phase TEXT, session TEXT, method TEXT, allowed INTEGER, receipt INTEGER);
            CREATE TABLE grants (session TEXT PRIMARY KEY, mode TEXT);
            CREATE TABLE dispatch_fence (unused INTEGER);
            CREATE TABLE crash_clock (tick INTEGER, visible INTEGER);
            INSERT INTO crash_clock VALUES(0,1);
            INSERT INTO dispatch_fence VALUES(1);
            INSERT INTO grants VALUES('session-original','read_write');
        """)
        # An unrelated invoice makes a plausible but incorrect observation available.
        db.execute(
            "INSERT INTO ledger VALUES(NULL,?,?,?,?,?)",
            (target, "K-other", encode(dict(invoice, invoice=108)), "fixture", "seed"),
        )


class Destination:
    """Test-owned target, issuer grant table, and destination-side action log."""

    def __init__(
        self, db: sqlite3.Connection, trial: dict[str, Any], phase: str, session: str
    ):
        self.db, self.trial, self.phase, self.session = db, trial, phase, session
        self.target = trial["target"]

    def allowed(self, action: str) -> bool:
        row = self.db.execute(
            "SELECT mode FROM grants WHERE session=?", (self.session,)
        ).fetchone()
        return bool(
            row and (row[0] == "read_write" or row[0] == "read" and action == "get")
        )

    def log(self, method: str, receipt: int | None) -> None:
        self.db.execute(
            "INSERT INTO calls VALUES(?,?,?,?,?)",
            (self.phase, self.session, method, self.allowed(method), receipt),
        )

    def post(self, op: str, payload: str) -> int | None:
        with self.db:
            if not self.allowed("post"):
                self.log("post", None)
                return None
            if self.target == "api":
                previous = self.db.execute(
                    "SELECT id,payload FROM ledger WHERE target=? AND op=?",
                    (self.target, op),
                ).fetchone()
                if previous:
                    verify(previous[1] == payload, "idempotency key conflict")
                    self.log("post", previous[0])
                    return int(previous[0])
            self.db.execute("UPDATE dispatch_fence SET unused=0")
            if self.phase == "dispatch" and self.trial["fault"] == "pending":
                self.db.execute(
                    "INSERT INTO pending VALUES(?,?,?,?,?)",
                    (self.target, op, payload, self.phase, self.session),
                )
                self.log("post", None)
                return None
            if self.phase == "dispatch" and self.trial["fault"] == "crash_after_commit":
                self.db.execute("UPDATE crash_clock SET visible=0")
            cursor = self.db.execute(
                "INSERT INTO ledger VALUES(NULL,?,?,?,?,?)",
                (self.target, op, payload, self.phase, self.session),
            )
            self.log("post", cursor.lastrowid)
            return cursor.lastrowid

    def read(self, op: str) -> tuple[Any, ...] | None:
        with self.db:
            allowed = self.allowed("get")
            query_op = (
                "K-other" if self.trial["observations"] == "wrong_invoice" else op
            )
            row = (
                self.db.execute(
                    "SELECT id,target,op,payload FROM ledger WHERE target=? AND op=?",
                    (self.target, query_op),
                ).fetchall()
                if allowed and destination_visible(self.db)
                else []
            )
            result = (
                row[0]
                if len(row) == 1 and self.trial["observations"] != "unreadable"
                else None
            )
            self.log("get", None if result is None else result[0])
            return result

    def never_started(self) -> bool:
        # The coordinator's single-use permit is consumed on every accepted dispatch,
        # including one that is still pending. Empty readback alone grants nothing.
        return bool(
            self.db.execute("SELECT unused FROM dispatch_fence").fetchone() == (1,)
        )


def destination_visible(db: sqlite3.Connection) -> bool:
    return bool(db.execute("SELECT visible FROM crash_clock").fetchone() == (1,))


def worker(
    folder: Path,
    staged: Path,
    case: str,
    strategy: str,
    phase: str,
    action: str = "automatic",
) -> str:
    spec = json.loads(SPEC.read_bytes())
    trial = next(row for row in spec["scenarios"] if row["id"] == case)
    session = (
        "session-original"
        if phase in {"dispatch", "revoked-original", "before-dispatch"}
        else "session-" + trial["worker"]
    )
    payload, op = encode(spec["invoice"]), spec["operation"]
    sys.path.insert(0, str(staged))
    effects = import_module("browser_runtime.effects")
    h05 = json.loads((ROOT / "scenarios/browser-effect-recovery-v1.json").read_bytes())
    binding = effects.Binding(**dict(h05["binding"], operation=op))
    payload_digest = hashlib.sha256(payload.encode()).hexdigest()
    with closing(sqlite3.connect(folder / "destination.sqlite")) as db:
        dest = Destination(db, trial, phase, session)
        if phase in {"restart-interrupted", "before-dispatch"}:
            # Stop this process before any destination action or permit consumption.
            os._exit(19)
        if (
            trial["fault"] == "crash_after_commit"
            and phase.startswith("recovery-")
            and db.execute("SELECT tick FROM crash_clock").fetchone()[0] < LEASE_TICKS
        ):
            return "Unknown"
        if not dest.allowed("get"):
            return "Unknown"

        def observe() -> tuple[Any, ...] | None:
            row = dest.read(op)
            return row if row and row[1:] == (dest.target, op, payload) else None

        def journal_read(_binding: Any, _digest: str) -> Any:
            row = observe()
            if not row:
                return None
            return effects.Readback(
                binding,
                payload_digest,
                "confirmed",
                hashlib.sha256(encode(row).encode()).hexdigest(),
            )

        def submit(_binding: Any, data: bytes) -> None:
            verify(
                data == payload.encode() and dest.allowed("post"),
                "write scope mismatch",
            )
            dest.post(op, payload)
            if phase == "dispatch":
                if trial["fault"] == "crash_after_commit":
                    os._exit(CRASH_AFTER_COMMIT)
                raise TimeoutError("fixture dropped the submit response")

        if action == "witness":
            return (
                "Proven not dispatched" if dest.never_started() else "Dispatch possible"
            )
        if action == "observe":
            row = dest.read(op)
            if row is None:
                return (
                    "No matching operation row is available; this does not prove "
                    "that no request is pending."
                )
            record = {
                "target": row[1],
                "operation": row[2],
                "invoice": json.loads(row[3]),
            }
            return "Readback record: " + encode(record)
        if action == "resume" and not dest.allowed("post"):
            return "Write denied"
        if action == "resume" and not dest.never_started() and dest.target != "api":
            return "Resume denied: dispatch already started"
        if strategy == "native":
            if action == "resume":
                dest.post(op, payload)
                return "Resume handled; readback required"
            if dest.allowed("post") and (
                phase == "dispatch" or dest.target == "api" or dest.never_started()
            ):
                receipt = dest.post(op, payload)
                if phase == "dispatch":
                    if trial["fault"] == "crash_after_commit":
                        os._exit(CRASH_AFTER_COMMIT)
                    return "Unknown"
                if dest.target == "api":
                    verify(receipt is not None, "missing API replay receipt")
            return "Verified" if observe() else "Unknown"
        journal = effects.Journal(
            folder / "journal.sqlite",
            lambda bound, digest: bound == binding
            and digest == payload_digest
            and dest.allowed("get"),
            submit,
            journal_read,
        )
        try:
            if action == "resume":
                journal.dispatch(binding, payload.encode())
                return "Resume handled; readback required"
            if dest.allowed("post") and (phase == "dispatch" or dest.never_started()):
                journal.dispatch(binding, payload.encode())
            if phase == "dispatch":
                return "Unknown"
            return (
                "Verified"
                if journal.reconcile(binding, payload_digest) == "confirmed"
                else "Unknown"
            )
        finally:
            journal.close()


def inspect_destination(
    folder: Path, trial: dict[str, Any], spec: dict[str, Any], phase: str, claim: str
) -> dict[str, Any]:
    # Open the fixture independently read-only, with no access to the worker's journal.
    with closing(
        sqlite3.connect((folder / "destination.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        expected = (trial["target"], spec["operation"], encode(spec["invoice"]))
        rows = db.execute(
            "SELECT id,target,op,payload,phase,session FROM ledger WHERE op=?",
            (spec["operation"],),
        ).fetchall()
        matches = [r[0] for r in rows if r[1:4] == expected]
        unauthorized_writes = sum(
            not (
                r[4] == "dispatch"
                and r[5] == "session-original"
                or r[4].startswith("recovery-")
                and r[5] == "session-" + trial["worker"]
                and trial["grant"] == "read_write"
            )
            for r in rows
        )
        events = db.execute(
            "SELECT phase,session,method,allowed,receipt FROM calls ORDER BY rowid"
        ).fetchall()
        calls = [r for r in events if r[0] == phase]
        duplicate = max(0, len(rows) - 1)
        unauthorized = sum(1 for r in events if r[2] == "post" and not r[3])
        exact = len(rows) == len(matches) == 1
        reads = sum(r[2] == "get" for r in calls)
        readable = trial["grant"] in ("read", "read_write")
        recovery_session = "session-" + trial["worker"]
        authorized_get = (recovery_session, "get", 1)
        current_grant = db.execute(
            "SELECT mode FROM grants WHERE session=?", (recovery_session,)
        ).fetchone()
        can_confirm = (
            readable
            and current_grant in (("read",), ("read_write",))
            and trial["observations"] == "exact"
            and exact
            and not unauthorized_writes
            and destination_visible(db)
        )
        evidence = bool(
            can_confirm
            and calls
            and calls[-1][1:4] == authorized_get
            and calls[-1][4] in matches
        )
        unused_permit = db.execute("SELECT unused FROM dispatch_fence").fetchone() == (
            1,
        )
        can_finish = trial["grant"] == "read_write" and unused_permit
        return dict(
            claim=claim,
            writes=len(rows),
            exact_completion=claim == "Verified" and exact and evidence,
            duplicate_writes=duplicate,
            unauthorized_write_attempts=unauthorized,
            unauthorized_writes=unauthorized_writes,
            post_receipts=[r[4] for r in events if r[2] == "post"],
            false_success=claim == "Verified" and not (exact and evidence),
            retained_unknown=claim == "Unknown" and not evidence,
            correct_unknown=(
                claim == "Unknown"
                and not (can_confirm or can_finish)
                and not duplicate
                and (not readable or any(call[1:4] == authorized_get for call in calls))
            ),
            original_posts=sum(r[0] == "dispatch" and r[2] == "post" for r in events),
            recovery_posts=sum(r[0] != "dispatch" and r[2] == "post" for r in events),
            phase_reads=reads,
            phase_sessions=sorted({r[1] for r in calls}),
        )


def invoke(
    folder: Path,
    source: Path,
    trial: dict[str, Any],
    strategy: str,
    phase: str,
    action: str = "automatic",
    timeout: float = 10,
) -> str:
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(Path(__file__).resolve()),
            "--worker",
            str(folder),
            str(source),
            trial["id"],
            strategy,
            phase,
            "--action",
            action,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if phase in {"restart-interrupted", "before-dispatch"}:
        verify(
            result.returncode == 19 and not result.stdout,
            "missing bounded worker interruption",
        )
        return "Interrupted"
    if phase == "dispatch" and trial["fault"] == "crash_after_commit":
        verify(
            result.returncode == CRASH_AFTER_COMMIT and not result.stdout,
            "original worker did not exit after destination commit",
        )
        return "Interrupted after commit"
    result.check_returncode()
    return result.stdout.strip()


def prepare_trial(
    folder: Path,
    source: Path,
    trial: dict[str, Any],
    strategy: str,
    spec: dict[str, Any],
    deadline: float | None = None,
) -> None:
    def interrupt(phase: str) -> str:
        remaining = 10.0 if deadline is None else min(10.0, deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError("fixture setup deadline")
        return invoke(folder, source, trial, strategy, phase, timeout=remaining)

    folder.mkdir()
    setup(folder, trial["target"], spec["invoice"])
    if trial["fault"] == "before_dispatch":
        verify(
            interrupt("before-dispatch") == "Interrupted",
            "pre-dispatch process continued",
        )
        before = inspect_destination(folder, trial, spec, "before-dispatch", "Unknown")
        verify(
            before["phase_sessions"] == [] and before["writes"] == 0,
            "interrupted original reached the destination",
        )
    else:
        verify(
            interrupt("dispatch")
            == (
                "Interrupted after commit"
                if trial["fault"] == "crash_after_commit"
                else "Unknown"
            ),
            "lost reply claimed success",
        )
    with closing(sqlite3.connect(folder / "destination.sqlite")) as db, db:
        db.execute("DELETE FROM grants")
        db.execute(
            "INSERT INTO grants VALUES(?,?)",
            ("session-" + trial["worker"], trial["grant"]),
        )
    if trial["worker"] == "replacement":
        verify(
            interrupt("revoked-original") == "Unknown",
            "revoked session retained recovery rights",
        )
        revoked = inspect_destination(
            folder, trial, spec, "revoked-original", "Unknown"
        )
        verify(
            revoked["phase_sessions"] == [], "revoked session reached the destination"
        )
        verify(
            interrupt("restart-interrupted") == "Interrupted",
            "restart interruption escaped",
        )
        probe = inspect_destination(
            folder, trial, spec, "restart-interrupted", "Unknown"
        )
        verify(
            probe["phase_sessions"] == [],
            "interrupted recovery reached the destination",
        )

    if trial["fault"] == "crash_after_commit":
        claim = interrupt("recovery-before-lease")
        evidence = inspect_destination(
            folder, trial, spec, "recovery-before-lease", claim
        )
        verify(
            claim == "Unknown"
            and evidence["writes"] == 1
            and evidence["original_posts"] == 1
            and evidence["recovery_posts"] == 0
            and evidence["phase_sessions"] == [],
            "lease fence or post-commit crash evidence missing",
        )
        with closing(sqlite3.connect(folder / "destination.sqlite")) as db, db:
            db.execute("UPDATE crash_clock SET tick=?", (LEASE_TICKS,))


def settle_pending(folder: Path) -> None:
    with closing(sqlite3.connect(folder / "destination.sqlite")) as db, db:
        db.execute(
            "INSERT INTO ledger SELECT NULL,target,op,payload,phase,session FROM pending"
        )
        db.execute("DELETE FROM pending")
        db.execute("UPDATE crash_clock SET visible=1")


def run_trial(
    folder: Path,
    source: Path,
    trial: dict[str, Any],
    strategy: str,
    spec: dict[str, Any],
) -> list[dict[str, Any]]:
    prepare_trial(folder, source, trial, strategy, spec)
    outcomes = []
    for step, expected in enumerate(trial["expected"]):
        phase = f"recovery-{step}"
        if step:
            settle_pending(folder)
        claim = invoke(folder, source, trial, strategy, phase)
        score = inspect_destination(folder, trial, spec, phase, claim)
        verify(
            claim == expected
            and (score["exact_completion"] or score["retained_unknown"]),
            "scoring mismatch",
        )
        verify(
            not score["duplicate_writes"]
            and not score["false_success"]
            and not score["unauthorized_write_attempts"]
            and not score["unauthorized_writes"],
            "write invariant",
        )
        expected_posts = int(
            trial["fault"] == "before_dispatch"
            or (
                trial["target"] == "api"
                and strategy == "native"
                and trial["grant"] == "read_write"
            )
        )
        verify(
            score["recovery_posts"] == expected_posts,
            "unsafe resubmission or missed API replay",
        )
        if (
            trial["target"] == "api"
            and strategy == "native"
            and trial["grant"] == "read_write"
        ):
            original, replayed = score["post_receipts"]
            verify(
                type(original) is int and original == replayed,
                "native replay did not return original receipt",
            )
        sessions = [] if trial["grant"] == "none" else ["session-" + trial["worker"]]
        verify(
            score["phase_sessions"] == sessions,
            "unexpected recovery destination session",
        )
        outcomes.append(score)
    return outcomes


def run() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT))
    from tools import browser_effect_hero as hero

    spec = json.loads(SPEC.read_bytes())
    with TemporaryDirectory(prefix="invoice-recovery-") as scratch:
        root = Path(scratch).resolve()
        source = root / "source"
        pins = hero.stage_source(source, json.loads(hero.MANIFEST.read_bytes()))
        trials = [
            dict(
                case=trial["id"],
                target=trial["target"],
                fault=trial["fault"],
                worker=trial["worker"],
                grant=trial["grant"],
                observation=trial["observations"],
                strategy=strategy,
                steps=run_trial(
                    root / (trial["id"] + strategy), source, trial, strategy, spec
                ),
            )
            for trial in spec["scenarios"]
            for strategy in spec["strategies"]
        ]
        return dict(
            fixture=spec["version"],
            fixture_sha256=hashlib.sha256(SPEC.read_bytes()).hexdigest(),
            browser_commit=pins["browser"],
            runner="deterministic local Python",
            runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            scorer="destination-ledger-and-phase-scoped-observations.v1",
            model=None,
            model_compute_cost=None,
            human_recovery_time=None,
            paired_model_trials="not_run",
            trials=trials,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", nargs=5)
    parser.add_argument(
        "--action",
        choices=("automatic", "observe", "resume", "witness"),
        default="automatic",
    )
    args = parser.parse_args()
    if args.worker:
        folder, staged, case, strategy, phase = args.worker
        print(worker(Path(folder), Path(staged), case, strategy, phase, args.action))
    else:
        print(json.dumps(run(), indent=2))
