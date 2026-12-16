"""Synthetic Ev2 provider contract only. No Host projection or Core authority."""

import hashlib
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from importlib import import_module
from pathlib import Path
from typing import Any


def check(ok: bool) -> None:
    if not ok:
        raise ValueError("synthetic H01 mismatch")


def run(folder: Path | None) -> None:
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    pin = import_module("emit_test")
    root = here.parents[1]
    check(
        hashlib.sha256((root / "composition.lock.json").read_bytes()).hexdigest()
        == pin.LOCK
    )
    for name, rev in pin.PINS.items():
        path = "components/" + name
        check(pin.git(root, "rev-parse", "HEAD:" + path).strip() == rev.encode())
        check(pin.git(root / path, "rev-parse", "HEAD").strip() == rev.encode())
    tether = root / "components/tether"
    check(not pin.git(tether, "status", "--porcelain", "--untracked-files=all"))
    fixture = (root / "scenarios/tether-slack-v1.json").read_bytes()
    check(
        hashlib.sha256(fixture).hexdigest()
        == "e1c64febc71a973628965b1230fd528e64edfe05097be1a0e84fa530a5ee74d3"
    )
    content = json.loads(fixture)["accepted_bytes"].encode()
    sys.path.insert(0, str(tether))
    f = import_module("tests.test_semantic_journal")
    t = import_module("tether.testing")
    journal = import_module("tether.journal")
    allowed: dict[str, Any] = {}
    with closing(f.make_app(":memory:", allowed)) as app:
        check(f.retain_event(app, allowed) == "admitted")
        check(f.retain_event(app, allowed, 2, "edit", "replacement") == "admitted")
        batch = app.snapshot_batch(f.TASK)
        check(hashlib.sha256(batch).hexdigest() == pin.EDIT)
        edit = json.loads(batch)["intents"][-1]
        src = edit["event"]["source"]
        route = (src["workspace_id"], src["channel_id"], src["thread_id"])
        check(
            (src["actor_id"], *route)
            == ("Utest", "Wtest", "Ctest", "1700000000.000000")
        )
        dest = t.Destination(*route)
        delivery = edit["scoped"]["destination"]
        op = delivery["delivery_operation_id"]
        check(op == "delivery-2" and src["account_id"] == delivery["account_id"])
        text = "Synthetic accepted result"
        projection = dict(
            version="runspindle.projection.v1", kind="result", message=text
        )
        check(app.persist_projection(f.TASK, 2, projection) == "persisted")
        text = app.render_projection(f.TASK, 2)
        check("Synthetic accepted result" in text)
        payload = t.Payload(
            text, (t.Attachment("h01-artifact", "result.txt", content),)
        )
        raw = f.canonical(
            dict(
                version="runspindle.envelope.v1",
                message_type="delivery_request",
                message_id="synthetic-ev2",
                binding=edit["scoped"]["request"]["binding"],
                payload=dict(
                    **delivery,
                    artifact_id="h01-artifact",
                    artifact_revision=1,
                    validator_revision="h01-validator",
                    sha256=hashlib.sha256(content).hexdigest(),
                ),
            )
        )

        def resolve(account: str, target: str) -> Any:
            return (
                dest
                if (account, target)
                == (delivery["account_id"], delivery["destination_id"])
                else None
            )

        for sibling in (False, True):
            path = str(folder / f"{int(sibling)}.db") if folder else ":memory:"
            with (
                closing(sqlite3.connect(path)) as db,
                closing(
                    journal.ProviderJournal(
                        ":memory:",
                        app,
                        lambda w, d: (w, d) == (raw, payload.digest()),
                        resolve,
                    )
                ) as j,
            ):
                db.execute(
                    "CREATE TABLE effects(w,c,t,op,msg,body,artifact,name,content)"
                )
                calls: list[str] = []

                class Peer:
                    def send(self, dst: Any, operation: str, item: Any) -> Any:
                        calls.append("send")
                        check(dst == dest and operation == op and item == payload)
                        (a,) = item.attachments
                        with db:
                            db.execute(
                                "INSERT INTO effects VALUES(?,?,?,?,?,?,?,?,?)",
                                (
                                    dst.workspace_id,
                                    dst.channel_id,
                                    "1700000000.000009" if sibling else dst.thread_id,
                                    operation,
                                    "msg-2",
                                    item.text,
                                    a.attachment_id,
                                    a.filename,
                                    a.content,
                                ),
                            )
                        raise TimeoutError("synthetic lost acknowledgement")

                    def readback(self, dst: Any, operation: str) -> object:
                        check(dst == dest and operation == op)
                        calls.append("read")
                        return tuple(
                            t.Record(
                                t.Destination(w, c, th),
                                o,
                                m,
                                t.Payload(body, (t.Attachment(a, n, b),)),
                                False,
                            )
                            for w, c, th, o, m, body, a, n, b in db.execute(
                                "SELECT * FROM effects"
                            )
                        )

                peer = Peer()
                first = j.send(raw, payload, peer)
                check((first.state, first.message_id) == ("unknown", None))
                expected = (
                    ("unknown", None) if sibling else ("destination_confirmed", "msg-2")
                )
                for action in (j.lookup, j.send):
                    result = action(raw, payload, peer)
                    check((result.state, result.message_id) == expected)
                check(calls == ["send", "read", "read"])
                check(
                    j.db.execute(
                        "SELECT operation,acknowledgement,observed,conflict FROM provider_attempts"
                    ).fetchall()
                    == [(op, None, expected[1], 0)]
                )
                image = None if folder else db.serialize()
            with closing(
                sqlite3.connect(
                    Path(path).as_uri() + "?mode=ro" if folder else ":memory:", uri=True
                )
            ) as observer:
                if image is not None:
                    observer.deserialize(image)
                observer.execute("PRAGMA query_only=ON")
                rows = observer.execute("SELECT * FROM effects").fetchall()
                exact = (
                    *route,
                    op,
                    "msg-2",
                    text,
                    "h01-artifact",
                    "result.txt",
                    content,
                )
                check(
                    rows
                    == [
                        (
                            (*route[:2], "1700000000.000009", *exact[3:])
                            if sibling
                            else exact
                        )
                    ]
                )
                check((rows == [exact]) == (not sibling))
                print(
                    "synthetic",
                    "sibling" if sibling else "original",
                    expected[0],
                    len(rows),
                    calls,
                )


if __name__ == "__main__":
    if sys.argv[1:] == ["--memory"]:
        run(None)
    elif len(sys.argv) == 3 and sys.argv[1] == "--scratch":
        with tempfile.TemporaryDirectory(
            dir=Path(sys.argv[2]).resolve(strict=True)
        ) as tmp:
            run(Path(tmp))
    else:
        raise SystemExit("choose --memory or --scratch DISPOSABLE_DIRECTORY")
