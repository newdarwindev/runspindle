"""Root #129: test-only signed-in owner continuation using the pinned H05 journal."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools import browser_effect_hero as hero
from tools.invoice_recovery import Destination, encode, setup, verify

SPEC = Path(__file__).resolve().parents[1] / "scenarios/invoice-owner-resume-v1.json"
OP = "K"
TASK = ("invoice-107", 1)
OWNER = "session-owner-A"
PAYLOAD = {"account": "A", "invoice": 107, "amount_cents": 54000, "currency": "USD"}


class OwnerDestination(Destination):  # type: ignore[misc]
    """Same destination, with independently scoped synthetic owner grants."""

    def allowed(self, action: str) -> bool:
        if self.session != OWNER:
            return bool(super().allowed(action))
        return bool(
            self.db.execute(
                "SELECT 1 FROM owner_grants WHERE action=? AND account='A' AND operation=? AND active=1",
                (action, OP),
            ).fetchone()
        )


def evaluate(root: Path, trial: dict[str, Any]) -> dict[str, Any]:
    """Read the destination and original-thread recorder independently of the worker."""
    with closing(
        sqlite3.connect((root / "destination.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        ledger = db.execute(
            "SELECT target,op,payload,phase,session FROM ledger ORDER BY id"
        ).fetchall()
        calls = db.execute(
            "SELECT phase,session,method,allowed,receipt FROM calls ORDER BY rowid"
        ).fetchall()
        thread = db.execute(
            "SELECT thread,task,revision,state FROM thread ORDER BY rowid"
        ).fetchall()
        event = db.execute("SELECT event,value FROM observer ORDER BY rowid").fetchall()
    expected_sentinel = (
        "browser",
        "K-other",
        encode(dict(PAYLOAD, invoice=108)),
        "fixture",
        "seed",
    )
    committed = trial["fault"] == "committed"
    denied = trial["grant"] != "current" or trial["restored_account"] != "A"
    accepted = not denied and trial["read"] == "exact"
    terminal = "Denied" if denied else "Verified" if accepted else "Unknown"
    expected_rows = [expected_sentinel]
    if accepted or committed:
        expected_rows.append(
            (
                "browser",
                OP,
                encode(PAYLOAD),
                "dispatch" if committed else "resume",
                "session-original" if committed else OWNER,
            )
        )
    verify(ledger == expected_rows, "wrong invoice, duplicate, or unauthorized effect")
    expected_thread = [
        ("T2", "control", 1, "Sentinel"),
        ("T1", *TASK, "Paused"),
        ("T1", *TASK, terminal),
    ]
    verify(
        thread == expected_thread, "wrong delivery thread, revision, or terminal claim"
    )
    expected_events = [("owner-sign-in", trial["restored_account"])]
    if not denied:
        expected_events.append(("readback", trial["read"]))
    expected_events.append(("status", terminal))
    verify(
        event == expected_events,
        "terminal claim lacks a prior exact authorized readback",
    )
    attempted = [r for r in calls if r[2] == "post"]
    expected_posts = ["dispatch"] if committed else ["resume"] if accepted else []
    verify(
        [r[0] for r in attempted] == expected_posts
        and all(r[3] == 1 for r in attempted),
        "unexpected destination submit attempt",
    )
    reads = [r for r in calls if r[2] == "get"]
    verify(
        (
            not denied
            and reads
            == [("resume", OWNER, "get", 1, 2 if trial["read"] != "absent" else None)]
        )
        or (denied and reads == []),
        "unexpected read attempt or row",
    )
    return dict(
        terminal=terminal,
        attempted_writes=len(attempted),
        committed_effects=len(ledger) - 1,
        simulated_operator_steps=1,
        false_confirmations=0,
        recovery_writes=sum(r[0] == "resume" for r in attempted),
    )


def scenario(
    root: Path, effects: Any, trial: dict[str, Any], strategy: str, mutation: str = ""
) -> dict[str, Any]:
    root.mkdir()
    setup(root, "browser", PAYLOAD)
    payload = encode(PAYLOAD)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    h05 = json.loads(hero.MANIFEST.read_bytes())
    binding = effects.Binding(
        **dict(
            h05["binding"], operation=OP, revision=TASK[1], account="A", intent=TASK[0]
        )
    )
    with closing(sqlite3.connect(root / "destination.sqlite")) as db:
        db.executescript("""
          CREATE TABLE thread(thread TEXT,task TEXT,revision INT,state TEXT);
          CREATE TABLE observer(event TEXT,value TEXT);
          CREATE TABLE owner_grants(action TEXT,account TEXT,operation TEXT,active INT);
          INSERT INTO thread VALUES ('T2','control',1,'Sentinel'),('T1','invoice-107',1,'Paused');
        """)
        dest_trial = {"target": "browser", "fault": "none", "observations": "exact"}
        original = Destination(db, dest_trial, "dispatch", "session-original")
        resumed = OwnerDestination(db, dest_trial, "resume", OWNER)
        write_scope = trial["grant"] == "current" and trial["restored_account"] == "A"

        def original_submit(_bound: Any, data: bytes) -> None:
            original.post(OP, data.decode())
            raise TimeoutError("fictional lost acknowledgement")

        if trial["fault"] == "committed":
            if strategy == "journal":
                journal = effects.Journal(
                    root / "journal.sqlite",
                    lambda *args: True,
                    original_submit,
                    lambda *args: None,
                )
                try:
                    journal.dispatch(binding, payload.encode())
                finally:
                    journal.close()
            else:
                original.post(OP, payload)
            # Reopening the journal below occurs only after the fixture lease expires.
            db.execute("UPDATE crash_clock SET tick=2")
        elif mutation == "wrong-target":
            original.post(OP, encode(dict(PAYLOAD, invoice=108)))
        db.execute("DELETE FROM grants")
        if trial["restored_account"] == "A":
            db.executemany(
                "INSERT INTO owner_grants VALUES (?,?,?,?)",
                [("get", "A", OP, True), ("post", "A", OP, write_scope)],
            )
        db.execute(
            "INSERT INTO observer VALUES ('owner-sign-in',?)",
            (trial["restored_account"],),
        )
        db.commit()

        def observe() -> tuple[Any, ...] | None:
            if trial["read"] == "absent":
                db.execute("UPDATE crash_clock SET visible=0")
            row = resumed.read(OP)
            seen = trial["read"]
            if row and seen == "wrong-account":
                row = (*row[:3], encode(dict(PAYLOAD, account="B")))
            elif row and seen == "wrong-row":
                row = (*row[:3], encode(dict(PAYLOAD, invoice=108)))
            with db:
                db.execute("INSERT INTO observer VALUES ('readback',?)", (seen,))
            if seen == "stale":
                return None
            return row if row and row[1:] == ("browser", OP, payload) else None

        def readback(_bound: Any, _digest: str) -> Any:
            row = observe()
            return (
                effects.Readback(
                    binding, digest, "confirmed", hero.sha(encode(row).encode())
                )
                if row
                else None
            )

        status = "Denied"
        if write_scope:
            if strategy == "journal":
                journal = effects.Journal(
                    root / "journal.sqlite",
                    lambda bound, value: bound == binding
                    and value == digest
                    and resumed.allowed("get"),
                    lambda _bound, data: resumed.post(OP, data.decode()),
                    readback,
                )
                try:
                    if resumed.never_started():
                        journal.dispatch(binding, payload.encode())
                    status = (
                        "Verified"
                        if journal.reconcile(binding, digest) == "confirmed"
                        else "Unknown"
                    )
                finally:
                    journal.close()
            else:
                if resumed.never_started():
                    resumed.post(OP, payload)
                status = "Verified" if observe() else "Unknown"
        if mutation == "forged-verified":
            status = "Verified"
        if mutation == "duplicate":
            resumed.post(OP, payload)
        with db:
            db.execute("INSERT INTO observer VALUES ('status',?)", (status,))
            db.execute(
                "INSERT INTO thread VALUES (?,?,?,?)",
                ("T2" if mutation == "wrong-thread" else "T1", *TASK, status),
            )
    return evaluate(root, trial)


def run(mutation: str = "") -> dict[str, Any]:
    spec = json.loads(SPEC.read_bytes())
    with TemporaryDirectory(prefix="invoice-owner-resume-") as temporary:
        root = Path(temporary).resolve()
        stage = root / "source"
        pins = hero.stage_source(stage, json.loads(hero.MANIFEST.read_bytes()))
        sys.path.insert(0, str(stage))
        try:
            effects = import_module("browser_runtime.effects")
            verify(
                isinstance(effects.__file__, str)
                and Path(effects.__file__).is_relative_to(stage),
                "pinned Browser isolation",
            )
            results = []
            for case in spec["cases"]:
                if mutation == "forged-verified" and case["read"] != "stale":
                    continue
                if (
                    mutation
                    and mutation != "forged-verified"
                    and case["id"] != "INV-RESUME-01"
                ):
                    continue
                for strategy in ("native", "journal"):
                    results.append(
                        dict(
                            case=case["id"],
                            variant=case["variant"],
                            strategy=strategy,
                            fault=case["fault"],
                            **scenario(
                                root / (case["variant"] + strategy),
                                effects,
                                case,
                                strategy,
                                mutation,
                            ),
                        )
                    )
        finally:
            sys.path.remove(str(stage))
            for name in tuple(sys.modules):
                if name == "browser_runtime" or name.startswith("browser_runtime."):
                    del sys.modules[name]
    verify(not root.exists(), "fixture teardown incomplete")
    return {
        "fixture_sha256": hero.sha(SPEC.read_bytes()),
        "fixture_version": spec["version"],
        "browser_pin": pins["browser"],
        "tether_pin": pins["tether"],
        "teardown": "verified",
        "browser_journal": "actual_pinned_component",
        "sign_in_and_grants": "scripted",
        "slack_thread": "scripted",
        "tether_runtime_and_live_slack": "not_run",
        "real_login_time": None,
        "real_spend": None,
        "cases": results,
    }
