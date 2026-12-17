"""Offline Ev2 progress only. No delivery or qualification output."""

import hashlib
import html
import json
import sys
from contextlib import closing
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from types import FrameType
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
pin = import_module("emit_test")
check = pin.require
CANARY = "SYNTHETIC_H01_REDACTION_CANARY"


def emit() -> None:
    src = pin.generate()
    wire = src.split("    let wire = ", 1)[1].split("\n", 1)[0]
    host = src.split("    struct FixtureOnly", 1)[1].split("    let second =", 1)[0]
    print(RUST.replace("@WIRE@", wire).replace("@HOST@", host))


RUST = r"""#[test]
fn h01_projection() -> anyhow::Result<()> {
    use runspindle_host::lifecycle as h;
    let wire = @WIRE@
    let batch = runspindle_core::intent::IntentBatch::decode(wire)?;
    let edit = batch.intents.last().unwrap();
    assert_eq!(edit.event.event_id, "Ev2");
    let binding = runspindle_core::integration::host_binding(&edit.admission()?.binding);
    struct FixtureOnly@HOST@
    let first = host.snapshot(&binding).unwrap();
    let event = progress(2, session);
    assert_eq!(event.kind, h::EventKind::Progress);
    let second = host.event(&binding, event.clone(), 11).unwrap();
    assert_eq!(host.event(&binding, event, 11), Err(h::Error::Stale));
    assert_eq!(host.snapshot(&binding).unwrap(), second);
    assert_eq!((peer.1, host.try_drain().unwrap().len()), (1, 2));
    let status = std::process::Command::new("python3")
        .arg("-ISB").arg(std::env::var("H01_PROJECTION")?)
        .arg("observe").arg(serde_json::to_string(&[first, second])?)
        .env_clear().env("PATH", "/usr/bin:/bin").status()?;
    assert!(status.success());
    Ok(())
}
"""


def project(app: Any, edit: Any, session: str, start: int, seq: int, tick: int) -> None:
    n = import_module("tether.native_testing")
    t = import_module("tether.testing")
    b = edit["scoped"]["request"]["binding"]
    src = edit["event"]["source"]
    dst = t.Destination(src["workspace_id"], src["channel_id"], src["thread_id"])
    key, rev = b["task_id"], b["revision"]
    binding = n.Binding(key, b["host_id"], session, dst)
    reader = n.NativeSource(binding, n.Mode.EVENTS, lambda: tick)
    begin = n.Event(binding, "Ev2-start", start, tick, "lifecycle", t.Payload("start"))
    public = n.Event(
        binding,
        "Ev2-progress",
        seq,
        tick,
        "public_summary",
        t.Payload("Synthetic progress " + CANARY),
    )
    hidden = replace(public, kind="hidden_reasoning", payload=t.Payload("internal"))
    frames = []

    def sink(item: Any) -> None:
        frames.append(item)
        value = dict(
            version="runspindle.projection.v1",
            kind=item.kind,
            message=item.payload.text,
        )
        check(app.persist_projection(key, rev, value) == "persisted")

    starts: list[Any] = []
    check(
        reader.emit(begin, starts.append).outcome == "submitted" and starts == [begin]
    )
    check(reader.emit(hidden, sink).outcome == "unsupported" and not frames)
    check(reader.emit(public, sink).outcome == "submitted")
    check(reader.emit(public, sink).outcome == "duplicate" and frames == [public])
    expected = dict(
        version="runspindle.projection.v1",
        kind="public_summary",
        message="Synthetic progress [redacted]",
    )
    rows = app.db.execute(
        "SELECT task,revision,body FROM sanitized_projections"
    ).fetchall()
    check(
        len(rows) == 1
        and rows[0][:2] == (key, "2")
        and json.loads(rows[0][2]) == expected
    )
    check(
        app.render_projection(key, rev)
        == "<pre>" + html.escape(json.dumps(expected, sort_keys=True)) + "</pre>"
    )


def observe(rows: list[Any]) -> None:
    sys.path.insert(0, str(pin.ROOT / "components/tether"))
    f = import_module("tests.test_semantic_journal")
    sanitize = import_module("tether.sanitization").Sanitizer
    send = import_module("tether.journal").ProviderJournal.send.__code__
    calls: list[str] = []

    def trace(frame: FrameType, event: str, arg: object) -> None:
        if event == "call" and frame.f_code is send:
            calls.append("send")
        if event == "call" and frame.f_code is f.Admission.persist_projection.__code__:
            calls.append("projection")

    allowed: dict[str, object] = {}
    sys.setprofile(trace)
    try:
        with closing(
            f.SemanticAdmission(
                ":memory:",
                app_id="Atest",
                account_id="acct-test",
                references=f.references,
                authenticate=lambda raw, proof: f.IDENTITY,
                authorize=lambda identity, digest: allowed.get(digest),
                sanitizer=sanitize((CANARY,)),
            )
        ) as app:
            check(f.retain_event(app, allowed) == "admitted")
            check(f.retain_event(app, allowed, 2, "edit", "replacement") == "admitted")
            batch = app.snapshot_batch(f.TASK)
            check(hashlib.sha256(batch).hexdigest() == pin.EDIT)
            edit = json.loads(batch)["intents"][-1]
            first, second = rows
            for seq, row in enumerate(rows, 1):
                check(row["binding"] == edit["scoped"]["request"]["binding"])
                check(
                    row["execution"] == "Acknowledged" and row["last_sequence"] == seq
                )
                check(row["native_session_id"] == "synthetic-h01-Ev2")
                check(row["observed_at_ms"] == 10)
            project(
                app,
                edit,
                second["native_session_id"],
                first["last_sequence"],
                second["last_sequence"],
                second["observed_at_ms"],
            )
            check(app.snapshot_batch(f.TASK) == batch)
    finally:
        sys.setprofile(None)
    check(calls == ["projection"])


if __name__ == "__main__":
    if sys.argv[1:] == ["emit"]:
        emit()
    else:
        check(len(sys.argv) == 3 and sys.argv[1] == "observe")
        observe(json.loads(sys.argv[2]))
