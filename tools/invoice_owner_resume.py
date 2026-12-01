"""Root #129: test-only signed-in owner continuation using the pinned H05 journal."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools import browser_effect_hero as hero
from tools.invoice_recovery import LEASE_TICKS, Destination, encode, setup, verify
from tools.tether_slack_hero import MANIFEST as TETHER_MANIFEST

SPEC = Path(__file__).resolve().parents[1] / "scenarios/invoice-owner-resume-v1.json"
OP = "K"
TASK = ("invoice-107", 1)
OWNER = "session-owner-A"
PAYLOAD = {"account": "A", "invoice": 107, "amount_cents": 54000, "currency": "USD"}


class OwnerDestination(Destination):
    """Same destination, with independently scoped synthetic owner grants."""

    def allowed(self, action: str) -> bool:
        if self.session != OWNER:
            return bool(super().allowed(action))
        return bool(
            self.db.execute(
                "SELECT 1 FROM owner_grants, crash_clock "
                "WHERE action=? AND account='A' AND operation=? AND revoked=0 AND tick<expires_at",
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
            "SELECT thread,task,revision,state,proof FROM thread ORDER BY rowid"
        ).fetchall()
        event = db.execute("SELECT event,value FROM observer ORDER BY rowid").fetchall()
        owner_grants = db.execute(
            "SELECT action,account,operation,revoked,expires_at "
            "FROM owner_grants ORDER BY action"
        ).fetchall()
    expected_sentinel = (
        "browser",
        "K-other",
        encode(dict(PAYLOAD, invoice=108)),
        "fixture",
        "seed",
    )
    committed = trial["fault"] == "committed"
    grant = trial["grant"]
    denied = trial["restored_account"] != "A" or not (
        grant == "current" or (committed and grant == "read-only")
    )
    if grant == "read-only":
        verify(
            owner_grants
            == [
                ("get", "A", OP, 0, LEASE_TICKS + 1),
                ("post", "A", OP, 1, LEASE_TICKS + 1),
            ],
            "read-only recovery changed the destination grants",
        )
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
    expected_thread: list[tuple[str, str, int, str, str | None]] = [
        ("T2", "control", 1, "Sentinel", None),
        ("T1", *TASK, "Paused", None),
    ]
    expected_events = [
        ("thread-receipt", encode(expected_thread[1])),
        ("owner-sign-in", trial["restored_account"]),
    ]
    if committed:
        lease_events = [("lease-blocked", "0"), ("lease-expired", str(LEASE_TICKS))]
        verify(
            event[2:4] == lease_events,
            "lease or prior authorized readback ordering changed",
        )
        expected_events.extend(lease_events)
    expected_receipt = {"absent": None, "wrong-row": 1}.get(trial["read"], 2)
    proof = None
    if not denied:
        expected_thread.append(("T1", *TASK, "Running", None))
        expected_events.append(("thread-receipt", encode(expected_thread[-1])))
        expected_payload = dict(PAYLOAD)
        if trial["read"] == "wrong-account":
            expected_payload["account"] = "B"
        if trial["read"] == "wrong-row":
            expected_payload["invoice"] = 108
        expected_tick = LEASE_TICKS if committed else 0
        if trial["read"] == "stale":
            expected_tick -= 1
        witness = (
            None
            if expected_receipt is None
            else [expected_tick, expected_receipt, expected_payload]
        )
        expected_events.append(("readback", encode(witness)))
        if accepted:
            proof = hero.sha(encode(witness).encode())
    expected_thread.append(("T1", *TASK, terminal, proof))
    verify(
        thread == expected_thread,
        "wrong delivery thread, revision, proof, or terminal claim",
    )
    expected_events.append(("thread-receipt", encode(expected_thread[-1])))
    verify(
        event == expected_events, "lease or prior authorized readback ordering changed"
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
        (not denied and reads == [("resume", OWNER, "get", 1, expected_receipt)])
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
    root: Path,
    effects: Any,
    native: Any,
    testing: Any,
    trial: dict[str, Any],
    strategy: str,
    mutation: str = "",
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
          CREATE TABLE thread(thread TEXT,task TEXT,revision INT,state TEXT,proof TEXT);
          CREATE TABLE observer(event TEXT,value TEXT);
          CREATE TABLE owner_grants(action TEXT,account TEXT,operation TEXT,revoked INT,expires_at INT);
          INSERT INTO thread VALUES ('T2','control',1,'Sentinel',NULL);
        """)
        route = testing.Destination("workspace", "channel", "T1")
        source = native.Binding(TASK[0], "fixture-host", "fixture-task-session", route)
        mirror = native.NativeSource(source, native.Mode.EVENTS, lambda: 1900000000)

        sequence = 0

        def emit(status: str, proof: str | None = None) -> None:
            nonlocal sequence
            sequence += 1
            terminal = status in {"Verified", "Unknown", "Denied"}
            revision = TASK[1] + int(mutation == "wrong-revision" and terminal)
            event = native.Event(
                source,
                f"invoice-{sequence}",
                sequence,
                1900000000,
                "lifecycle",
                testing.Payload(encode([revision, status, proof])),
            )
            wrong_route = replace(source, destination=replace(route, thread_id="T2"))

            def record(item: Any) -> None:
                # The synthetic peer records the delivered binding, independently of the worker state.
                received_revision, received_status, received_proof = json.loads(
                    item.payload.text
                )
                receipt = (
                    item.binding.destination.thread_id,
                    item.binding.task_id,
                    received_revision,
                    received_status,
                    received_proof,
                )
                with db:
                    db.execute("INSERT INTO thread VALUES (?,?,?,?,?)", receipt)
                    db.execute(
                        "INSERT INTO observer VALUES ('thread-receipt',?)",
                        (encode(receipt),),
                    )

            if mutation == "wrong-thread" and terminal:
                record(replace(event, binding=wrong_route))
                return
            probe = mirror.emit(replace(event, binding=wrong_route), record)
            verify(
                probe.outcome == "wrong_binding", "Tether accepted the control thread"
            )
            verify(
                mirror.emit(event, record).outcome == "submitted",
                "Tether projection was not submitted",
            )

        dest_trial = {"target": "browser", "fault": "none", "observations": "exact"}
        original = Destination(db, dest_trial, "dispatch", "session-original")
        resumed_trial = dict(
            dest_trial,
            observations="wrong_invoice" if trial["read"] == "wrong-row" else "exact",
        )
        resumed = OwnerDestination(db, resumed_trial, "resume", OWNER)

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
        emit("Paused")
        db.execute("DELETE FROM grants")
        if trial["restored_account"] == "A":
            grant = trial["grant"]
            db.executemany(
                "INSERT INTO owner_grants VALUES (?,?,?,?,?)",
                [
                    (
                        "get",
                        "A",
                        OP,
                        grant == "revoked",
                        0 if grant == "expired" else LEASE_TICKS + 1,
                    ),
                    (
                        "post",
                        "A",
                        OP,
                        grant in {"revoked", "read-only"},
                        0 if grant == "expired" else LEASE_TICKS + 1,
                    ),
                ],
            )
        db.execute(
            "INSERT INTO observer VALUES ('owner-sign-in',?)",
            (trial["restored_account"],),
        )
        db.commit()

        verified_proof: str | None = None

        def observe() -> str | None:
            nonlocal verified_proof
            if trial["read"] == "absent":
                db.execute("UPDATE crash_clock SET visible=0")
            row = resumed.read(OP)
            tick = db.execute("SELECT tick FROM crash_clock").fetchone()[0]
            observed_at = tick - int(trial["read"] == "stale")
            if row and trial["read"] == "wrong-account":
                row = (*row[:3], encode(dict(PAYLOAD, account="B")))
            witness = [observed_at, row[0], json.loads(row[3])] if row else None
            with db:
                db.execute(
                    "INSERT INTO observer VALUES ('readback',?)", (encode(witness),)
                )
            if row and observed_at == tick and row[1:] == ("browser", OP, payload):
                verified_proof = hero.sha(encode(witness).encode())
                return verified_proof
            return None

        def readback(_bound: Any, _digest: str) -> Any:
            proof = observe()
            return (
                effects.Readback(binding, digest, "confirmed", proof) if proof else None
            )

        def submit(_bound: Any, data: bytes) -> int | None:
            submitted = (
                encode(dict(PAYLOAD, invoice=108))
                if mutation == "wrong-target"
                else data.decode()
            )
            result = resumed.post(OP, submitted)
            return None if result is None else int(result)

        def resume() -> str:
            tick = db.execute("SELECT tick FROM crash_clock").fetchone()[0]
            if (
                trial["fault"] == "committed"
                and tick < LEASE_TICKS
                and mutation != "early-reopen"
            ):
                return "Waiting"
            undispatched = resumed.never_started()
            if not resumed.allowed("post" if undispatched else "get"):
                return "Denied"
            if trial["fault"] != "committed" or tick >= LEASE_TICKS:
                emit("Running")
                if mutation == "early-report":
                    emit("Verified", hero.sha(encode([tick, 2, PAYLOAD]).encode()))
            if strategy == "journal":
                journal = effects.Journal(
                    root / "journal.sqlite",
                    lambda bound, value: bound == binding
                    and value == digest
                    and resumed.allowed("get"),
                    submit,
                    readback,
                )
                try:
                    if undispatched:
                        journal.dispatch(binding, payload.encode())
                    return (
                        "Verified"
                        if journal.reconcile(binding, digest) == "confirmed"
                        else "Unknown"
                    )
                finally:
                    journal.close()
            if undispatched:
                submit(binding, payload.encode())
            return "Verified" if observe() else "Unknown"

        if trial["fault"] == "committed":
            if resume() == "Waiting":
                db.execute("INSERT INTO observer VALUES ('lease-blocked','0')")
            db.execute("UPDATE crash_clock SET tick=?", (LEASE_TICKS,))
            db.execute(
                "INSERT INTO observer VALUES ('lease-expired',?)", (str(LEASE_TICKS),)
            )
            db.commit()
        status = resume()
        if mutation == "forged-verified":
            status = "Verified"
        if mutation == "duplicate":
            resumed.post(OP, payload)
        if mutation != "early-report":
            proof = verified_proof if status == "Verified" else None
            if mutation == "wrong-proof":
                proof = hero.sha(b"other receipt")
            emit(status, proof)
    return evaluate(root, trial)


def run(mutation: str = "", *, strategy_only: str | None = None) -> dict[str, Any]:
    spec = json.loads(SPEC.read_bytes())
    strategies: tuple[str, ...] = ("native", "journal")
    if strategy_only is not None:
        verify(strategy_only in strategies, "unknown invoice strategy")
        strategies = (strategy_only,)
    with TemporaryDirectory(prefix="invoice-owner-resume-") as temporary:
        root = Path(temporary).resolve()
        stage = root / "source"
        pins = hero.stage_source(stage, json.loads(hero.MANIFEST.read_bytes()))
        hero.stage_source(
            stage, json.loads(TETHER_MANIFEST.read_bytes()), component="tether"
        )
        sys.path.insert(0, str(stage))
        try:
            effects = import_module("browser_runtime.effects")
            native = import_module("tether.native_testing")
            testing = import_module("tether.testing")
            verify(
                isinstance(effects.__file__, str)
                and Path(effects.__file__).is_relative_to(stage),
                "pinned Browser isolation",
            )
            verify(
                all(
                    isinstance(module.__file__, str)
                    and Path(module.__file__).is_relative_to(stage)
                    for module in (native, testing)
                ),
                "pinned Tether isolation",
            )
            results = []
            variants = {"forged-verified": "stale", "early-reopen": "lost-reply"}
            for case in spec["cases"]:
                if mutation and case["variant"] != variants.get(mutation, "owner-A"):
                    continue
                for strategy in strategies:
                    results.append(
                        dict(
                            case=case["id"],
                            variant=case["variant"],
                            strategy=strategy,
                            fault=case["fault"],
                            **scenario(
                                root / (case["variant"] + strategy),
                                effects,
                                native,
                                testing,
                                case,
                                strategy,
                                mutation,
                            ),
                        )
                    )
        finally:
            sys.path.remove(str(stage))
            for name in tuple(sys.modules):
                if name.split(".")[0] in {"browser_runtime", "tether"}:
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
        "tether_projection": "pinned_synthetic_native_source",
        "slack_thread": "scripted",
        "tether_runtime_and_live_slack": "not_run",
        "real_login_time": None,
        "real_spend": None,
        "cases": results,
    }
