"""Root #129: test-only signed-in owner continuation using the pinned H05 journal."""

from __future__ import annotations

import hashlib
import html
import json
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace
from importlib import import_module, util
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

# Additional, immutable source files for this invoice fixture only.
CAMPAIGN_FILES = {
    "tether/campaign_testing.py": "f539475f6a334db1dfc637b6a5a0336e42114d0a42f41092afe2814696b4ec5f",
    "tests/offline_destination_peer.py": "9ed0a6c7293396b3e4708078f620044f1e8bd77f90f83f299771f5dd60ef5caa",
}


def peer_snapshot(root: Path, thread: str) -> dict[str, Any]:
    uri = (root / f"peer-{thread}.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        rows = db.execute("SELECT snapshot FROM peer").fetchall()
    verify(len(rows) == 1, "missing independent peer snapshot")
    result: dict[str, Any] = json.loads(rows[0][0])
    return result


def check_thread(
    root: Path, phases: list[tuple[str, str, int, str, str | None]], lost: bool
) -> tuple[int, int]:
    """Compare committed peer output to the independently expected invoice phases."""
    route = {"workspace_id": "workspace", "channel_id": "channel", "thread_id": "T1"}
    control = peer_snapshot(root, "T2")
    control_route = dict(route, thread_id="T2")
    sentinel = {"text": encode(["control", 1, "Sentinel", None]), "attachments": []}
    verify(
        control["destination"] == control_route
        and len(control["records"]) == 1
        and control["records"][0]
        == {
            "destination": control_route,
            "operation_id": "control",
            "message_id": "message-1",
            "payload": sentinel,
            "deleted": False,
            "evidence_class": "synthetic",
        }
        and control["requests"]
        == [
            {
                "action": "send",
                "destination": control_route,
                "operation_id": "control",
                "message_id": None,
                "payload_digest": hero.sha(encode(sentinel).encode()),
                "at": 1900000000,
            }
        ],
        "wrong delivery thread or changed control sentinel",
    )
    peer = peer_snapshot(root, "T1")
    records, calls = peer["records"], peer["requests"]
    verify(
        peer["destination"] == route and len(records) == len(phases),
        "wrong delivery thread or phase count",
    )
    with closing(
        sqlite3.connect((root / "campaign.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        ops = db.execute(
            "SELECT event_id,sequence,action,state,attempts,acknowledgement,receipt,payload,target FROM campaign_operations ORDER BY sequence"
        ).fetchall()
        config = json.loads(
            db.execute("SELECT value FROM campaign_meta WHERE key='config'").fetchone()[
                0
            ]
        )
    verify(
        config["binding"]
        == {
            "destination": route,
            "task_id": TASK[0],
            "host_id": "fixture-host",
            "session_id": "fixture-task-session",
        }
        and config["retries"] == 0,
        "wrong campaign binding",
    )
    verify(
        len(ops) == len(phases) and len(calls) == 2 * len(phases),
        "wrong independent delivery call count",
    )
    for sequence, (phase, actual, operation) in enumerate(
        zip(phases, records, ops, strict=True), 1
    ):
        thread, task, revision, status, proof = phase
        verify(thread == "T1", "unexpected expected thread")
        event_id, message = f"invoice-{sequence}", f"message-{sequence}"
        expected = {
            "version": "runspindle.projection.v1",
            "kind": "lifecycle",
            "result": {
                "task": task,
                "revision": revision,
                "status": status,
                "proof": proof,
            },
        }
        # Compare the entire inert HTML fragment as bytes. Never interpret it as markup.
        text = (
            "<pre>"
            + html.escape(
                json.dumps(expected, sort_keys=True, ensure_ascii=False), quote=True
            )
            + "</pre>"
        )
        payload = {"text": text, "attachments": []}
        verify(
            actual
            == {
                "destination": route,
                "operation_id": event_id,
                "message_id": message,
                "payload": payload,
                "deleted": False,
                "evidence_class": "synthetic",
            },
            "wrong delivery thread, revision, proof, or terminal claim",
        )
        ack = None if lost and sequence == len(phases) else message
        verify(
            operation[:7] == (event_id, sequence, "send", "confirmed", 1, ack, message)
            and json.loads(operation[7]) == payload
            and operation[8] is None,
            "campaign and peer receipts disagree",
        )
        for call, action in zip(
            calls[2 * sequence - 2 : 2 * sequence], ("send", "readback"), strict=True
        ):
            verify(
                call
                == {
                    "action": action,
                    "destination": route,
                    "operation_id": event_id,
                    "message_id": None,
                    "payload_digest": hero.sha(encode(payload).encode())
                    if action == "send"
                    else None,
                    "at": 1900000000,
                },
                "unexpected delivery attempt, readback, audience or digest",
            )
    return sum(c["action"] == "send" for c in calls), sum(
        c["action"] == "readback" for c in calls
    )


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
        event = db.execute("SELECT event,value FROM observer ORDER BY rowid").fetchall()
        owner_grants = db.execute(
            "SELECT action,account,operation,revoked,expires_at "
            "FROM owner_grants ORDER BY action"
        ).fetchall()
        activity = db.execute(
            "SELECT event,account,tick FROM operator_activity ORDER BY rowid"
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
    verify(
        activity
        == [
            ("sign_in_start", trial["restored_account"], 0),
            (
                "sign_in_complete",
                trial["restored_account"],
                trial["synthetic_owner_active_ticks"],
            ),
        ],
        "synthetic operator active interval changed",
    )
    expected_thread: list[tuple[str, str, int, str, str | None]] = [
        ("T1", *TASK, "Paused", None),
    ]
    expected_events = [
        ("thread-receipt", encode(["invoice-1", "message-1"])),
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
        expected_events.append(("thread-receipt", encode(["invoice-2", "message-2"])))
        expected_payload = dict(PAYLOAD)
        if trial["read"] == "wrong-account":
            expected_payload["account"] = "B"
        if trial["read"] == "wrong-amount":
            expected_payload["amount_cents"] = 54001
        if trial["read"] == "wrong-currency":
            expected_payload["currency"] = "CAD"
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
    lost_ack = trial["variant"] == "read-only"
    sends, readbacks = check_thread(root, expected_thread, lost_ack)
    final = len(expected_thread)
    if lost_ack:
        expected_events.append(
            (
                "thread-ack-lost",
                encode(
                    [
                        f"invoice-{final}",
                        f"message-{final}",
                        hero.sha(
                            encode(peer_snapshot(root, "T1")["records"][-1]).encode()
                        ),
                        "unknown",
                        1,
                        None,
                        None,
                        "send",
                    ]
                ),
            )
        )
    expected_events.append(
        ("thread-receipt", encode([f"invoice-{final}", f"message-{final}"]))
    )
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
        thread_sends=sends,
        thread_readbacks=readbacks,
        terminal_ack_lost_and_reconciled=lost_ack,
        simulated_operator_steps=1,
        simulated_human_active_ticks=activity[1][2] - activity[0][2],
        false_confirmations=0,
        recovery_writes=sum(r[0] == "resume" for r in attempted),
    )


def scenario(
    root: Path,
    effects: Any,
    native: Any,
    testing: Any,
    campaign_module: Any,
    peer_type: Any,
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
          CREATE TABLE observer(event TEXT,value TEXT);
          CREATE TABLE owner_grants(action TEXT,account TEXT,operation TEXT,revoked INT,expires_at INT);
          CREATE TABLE operator_activity(event TEXT,account TEXT,tick INT);
        """)
        route = testing.Destination("workspace", "channel", "T1")
        control_route = replace(route, thread_id="T2")
        source = native.Binding(TASK[0], "fixture-host", "fixture-task-session", route)

        def now() -> int:
            return 1900000000

        mirror = native.NativeSource(source, native.Mode.EVENTS, now)
        sanitizer = campaign_module.Sanitizer()

        def campaign() -> Any:
            return campaign_module.OfflineCampaign(
                root / "campaign.sqlite", source, sanitizer, now, retries=0
            )

        def peer(destination: Any) -> Any:
            return peer_type(
                root / f"peer-{destination.thread_id}.sqlite", destination, now
            )

        with closing(peer(control_route)) as control:
            control.send(
                control_route,
                "control",
                testing.Payload(encode(["control", 1, "Sentinel", None])),
            )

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
                now(),
                "lifecycle",
                testing.Payload(
                    encode(
                        {
                            "task": source.task_id,
                            "revision": revision,
                            "status": status,
                            "proof": proof,
                        }
                    )
                ),
            )

            def projection(item: Any) -> dict[str, Any]:
                return {
                    "version": "runspindle.projection.v1",
                    "kind": item.kind,
                    "result": json.loads(item.payload.text),
                }

            wrong_route = replace(source, destination=control_route)
            if mutation == "wrong-thread" and terminal:
                with closing(peer(control_route)) as control:
                    control.send(
                        control_route,
                        event.event_id,
                        testing.Payload(sanitizer.render(projection(event))),
                    )
                return
            lost = terminal and trial["variant"] == "read-only"
            with closing(campaign()) as queue, closing(peer(route)) as slack:

                def enqueue(item: Any) -> None:
                    verify(
                        queue.enqueue(item, projection(item)) == "queued",
                        "Tether campaign refused phase",
                    )

                verify(
                    mirror.emit(replace(event, binding=wrong_route), enqueue).outcome
                    == "wrong_binding",
                    "Tether accepted the control thread",
                )
                verify(
                    mirror.emit(event, enqueue).outcome == "submitted",
                    "Tether projection was not submitted",
                )
                if lost:
                    slack.inject("send", testing.Fault.LOST_ACK)
                verify(
                    queue.tick(slack) == "unknown",
                    "dispatch improperly confirmed delivery",
                )

            # Reopen both stores after dispatch. Observe a lost reply before any lookup.
            if lost:
                with closing(
                    sqlite3.connect(
                        (root / "campaign.sqlite").as_uri() + "?mode=ro", uri=True
                    )
                ) as observed:
                    row = observed.execute(
                        "SELECT state,attempts,acknowledgement,receipt FROM campaign_operations WHERE event_id=?",
                        (event.event_id,),
                    ).fetchone()
                before = peer_snapshot(root, "T1")
                matches = [
                    r for r in before["records"] if r["operation_id"] == event.event_id
                ]
                trace = [
                    r["action"]
                    for r in before["requests"]
                    if r["operation_id"] == event.event_id
                ]
                verify(
                    row is not None and len(matches) == 1 and trace == ["send"],
                    "lost acknowledgement has no unique pre-reopen effect",
                )
                with db:
                    db.execute(
                        "INSERT INTO observer VALUES ('thread-ack-lost',?)",
                        (
                            encode(
                                [
                                    event.event_id,
                                    matches[0]["message_id"],
                                    hero.sha(encode(matches[0]).encode()),
                                    *row,
                                    *trace,
                                ]
                            ),
                        ),
                    )
            with closing(campaign()) as queue, closing(peer(route)) as slack:
                verify(
                    queue.tick(slack) == "confirmed", "exact Tether readback missing"
                )
                receipt = queue.receipt(event.event_id)
                observed_peer = peer_snapshot(root, "T1")
                received = observed_peer["records"][-1]
                lookup = observed_peer["requests"][-1]
                verify(
                    received["operation_id"] == lookup["operation_id"] == event.event_id
                    and received["message_id"] == receipt
                    and lookup["action"] == "readback",
                    "phase receipt did not reach independent peer",
                )
                with db:
                    db.execute(
                        "INSERT INTO observer VALUES ('thread-receipt',?)",
                        (encode([event.event_id, receipt]),),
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
        db.execute(
            "INSERT INTO operator_activity VALUES ('sign_in_start',?,0)",
            (trial["restored_account"],),
        )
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
        db.execute(
            "INSERT INTO operator_activity VALUES ('sign_in_complete',?,?)",
            (
                trial["restored_account"],
                0
                if mutation == "wrong-active-time"
                else trial["synthetic_owner_active_ticks"],
            ),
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
            if row and trial["read"] in {"wrong-amount", "wrong-currency"}:
                observed_payload = json.loads(row[3])
                if trial["read"] == "wrong-amount":
                    observed_payload["amount_cents"] += 1
                else:
                    observed_payload["currency"] = "CAD"
                row = (*row[:3], encode(observed_payload))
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
    verify(
        type(spec["synthetic_owner_active_ticks"]) is int
        and 0 < spec["synthetic_owner_active_ticks"] <= 100,
        "invalid synthetic owner timing fixture",
    )
    strategies: tuple[str, ...] = ("native", "journal")
    if strategy_only is not None:
        verify(strategy_only in strategies, "unknown invoice strategy")
        strategies = (strategy_only,)
    with TemporaryDirectory(prefix="invoice-owner-resume-") as temporary:
        root = Path(temporary).resolve()
        stage = root / "source"
        pins = hero.stage_source(stage, json.loads(hero.MANIFEST.read_bytes()))
        manifest = json.loads(TETHER_MANIFEST.read_bytes())
        manifest["source_sha256"].update(CAMPAIGN_FILES)
        hero.stage_source(stage, manifest, component="tether")
        sys.path.insert(0, str(stage))
        try:
            effects = import_module("browser_runtime.effects")
            native = import_module("tether.native_testing")
            testing = import_module("tether.testing")
            campaign_module = import_module("tether.campaign_testing")
            peer_spec = util.spec_from_file_location(
                "invoice_stored_peer", stage / "tests/offline_destination_peer.py"
            )
            if peer_spec is None or peer_spec.loader is None:
                raise RuntimeError("staged Tether peer unavailable")
            peer_module = util.module_from_spec(peer_spec)
            peer_spec.loader.exec_module(peer_module)
            verify(
                isinstance(effects.__file__, str)
                and Path(effects.__file__).is_relative_to(stage),
                "pinned Browser isolation",
            )
            verify(
                all(
                    isinstance(module.__file__, str)
                    and Path(module.__file__).is_relative_to(stage)
                    for module in (native, testing, campaign_module, peer_module)
                ),
                "pinned Tether isolation",
            )
            results = []
            variants = {"forged-verified": "stale", "early-reopen": "lost-reply"}
            for case in spec["cases"]:
                if mutation and case["variant"] != variants.get(mutation, "owner-A"):
                    continue
                for strategy in strategies:
                    trial = dict(
                        case,
                        synthetic_owner_active_ticks=spec[
                            "synthetic_owner_active_ticks"
                        ],
                    )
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
                                campaign_module,
                                peer_module.StoredFakeSlack,
                                trial,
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
        "thread_campaign": "pinned_offline_campaign_sqlite",
        "slack_thread": "pinned_stored_fake_slack_sqlite",
        "tether_runtime_and_live_slack": "not_run",
        "real_login_time": None,
        "real_spend": None,
        "cases": results,
    }
