"""Offline signed revision smoke test. Distinct from canonical Ev2, no delivery.

Run with python3 -ISB signed_ingress.py FRESH_DIRECTORY. Writes only a
synthetic SQLite store and its pending batch. No Core receipt is created.
"""

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from importlib import import_module
from pathlib import Path
from unittest.mock import patch


def check(ok: bool) -> None:
    if not ok:
        raise ValueError("signed fixture mismatch")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(directory: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    pin = import_module("emit_test")
    pin.generate()  # Verify the unchanged lock, component heads and Ev2 vector.
    sys.path.insert(0, str(pin.ROOT / "components/tether"))
    f = import_module("tests.test_slack_revisions")
    journal = import_module("tether.journal")
    directory.mkdir()
    path = directory / "signed.sqlite"
    create, edit = f.callback(), f.changed()
    source = dict(
        app_id=f.ROUTE.app_id,
        account_id="acct-synthetic",
        actor_id=f.ROUTE.actor_id,
        workspace_id=f.ROUTE.workspace_id,
        channel_id=f.ROUTE.channel_id,
        thread_id=f.ROUTE.thread_ts,
        message_id=create["event"]["ts"],
    )
    # Reuse the pinned test's deterministic key, clock, references and grants.
    case = f.SignedRevisionTests()
    case.path = str(path)
    case.task = f.expected_task_id(source)
    case.allowed = {}
    case.approve(create, 1)
    case.approve(edit, 2)

    def snapshot() -> list[str]:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return list(db.iterdump())

    with patch.object(
        journal.ProviderJournal, "send", side_effect=AssertionError("outbound")
    ) as outbound:
        with closing(case.open()) as app:
            raw = f.wire(create)
            check(app.ingest(raw, f.headers(raw)) == "admitted")
            before = snapshot()
            wrong = f.changed()
            wrong["event"]["channel"] = "COTHERSYNTHETIC"
            for value, stamp, reason in (
                (wrong, f.NOW, "unsupported signed revision"),
                (edit, f.NOW - 301, "Slack request outside time window"),
            ):
                raw = f.wire(value)
                try:
                    app.ingest(raw, f.headers(raw, stamp=stamp))
                except f.Rejected as exc:
                    check(str(exc) == reason)
                else:
                    raise AssertionError("invalid signed callback admitted")
                check(snapshot() == before)
            raw = f.wire(edit)
            check(app.ingest(raw, f.headers(raw)) == "admitted")
            batch = app.admission.snapshot_batch(case.task)
            check(sha(batch) != pin.EDIT)
        before = snapshot()
        with closing(case.open()) as reopened:
            check(reopened.ingest(raw, f.headers(raw)) == "duplicate")
            exported = reopened.admission.pending_batch(case.task)
            check(exported == batch)
        check(snapshot() == before)
        outbound.assert_not_called()

    # Independently recompute normalized hashes and compare the stored wire.
    intents = json.loads(batch)["intents"]
    check(len(intents) == 2)
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        check(
            db.execute("SELECT task,revision,deleted FROM heads").fetchall()
            == [(case.task, "2", 0)]
        )
        rows = db.execute(
            "SELECT event,task,revision,callback_sha256,normalized_sha256 FROM slack_events ORDER BY revision"
        ).fetchall()
        candidates = db.execute(
            "SELECT task,revision,wire,wire_sha256,raw_sha256 FROM intent_candidates ORDER BY revision"
        ).fetchall()
        check(len(rows) == len(candidates) == 2)
        for i, value in enumerate((create, edit)):
            rev = i + 1
            event = value["event_id"]
            text = value["event"]["message"]["text"] if i else value["event"]["text"]
            normalized = f.normalized(
                event_id=event, revision=rev, kind="edit" if i else "create", text=text
            )
            digest = sha(f.canonical(normalized))
            check(rows[i] == (event, case.task, str(rev), sha(f.wire(value)), digest))
            wire = f.canonical(intents[i])
            check(
                candidates[i] == (case.task, str(rev), wire.decode(), sha(wire), digest)
            )
            check(intents[i]["event"]["source"] == source)
            check(text.encode() not in batch)
        check(db.execute("SELECT count(*) FROM intent_observations").fetchone() == (0,))
        check(
            db.execute("SELECT count(*) FROM sanitized_projections").fetchone() == (0,)
        )
    (directory / "pending.json").write_bytes(batch)
    print("signed synthetic only", case.task, sha(batch), len(batch))


if __name__ == "__main__":
    (dest,) = sys.argv[1:]
    with patch("socket.socket", side_effect=AssertionError("no network")):
        run(Path(dest).resolve())
