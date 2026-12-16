"""Emit one offline ingress regression from real synthetic Tether observations."""

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from types import FrameType

RUST = r"""use runspindle_core::{intent::{digest, IntentBatch}, intent_runtime::IntentState};

#[test]
fn h01_ingress_replay() -> anyhow::Result<()> {
    let first = @FIRST@.as_bytes();
    let replay = @REPLAY@.as_bytes();
    assert_eq!(digest(first), "@EDIT@");
    assert_eq!(first, replay);
    let mut s = IntentState::default();
    assert_eq!(s.install_batch(IntentBatch::decode(first)?, false), "admitted");
    assert_eq!((s.history.len(), s.deliveries.len()), (2, 2));
    let edit = &s.history[1];
    let b = edit.admission()?.binding;
    assert_eq!(edit.event.event_id, "Ev2");
    assert_eq!((b.task_id.as_str(), b.revision), ("@TASK@", 2));
    assert_eq!(s.pending.as_deref().unwrap().as_bytes(), edit.encode()?.as_slice());
    let before = serde_json::to_vec(&s)?;
    assert_eq!(s.install_batch(IntentBatch::decode(replay)?, false), "duplicate");
    assert_eq!(serde_json::to_vec(&s)?, before);
    Ok(())
}
"""


def emit(path: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    pin = import_module("emit_test")
    pin.generate()  # Existing lock, gitlink, clean component and vector checks.
    check = pin.require
    sys.path.insert(0, str(pin.ROOT / "components/tether"))
    f = import_module("tests.test_semantic_journal")
    send = import_module("tether.journal").ProviderJournal.send.__code__
    raw = f.canonical(f.event(2, "edit", "replacement"))
    allowed: dict[str, object] = {}
    calls: list[str] = []

    def observe(frame: FrameType, event: str, arg: object) -> None:
        if event == "call" and frame.f_code is send:
            calls.append("send")
        if event == "call" and frame.f_code is f.Admission.ingest.__code__:
            calls.append("ingest")

    def audit(full: bool) -> None:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute
            check(
                rows("SELECT task,revision FROM heads").fetchall()
                == ([(f.TASK, "2")] if full else [])
            )
            check(
                rows(
                    "SELECT task,revision FROM intent_candidates ORDER BY revision"
                ).fetchall()
                == ([(f.TASK, "1"), (f.TASK, "2")] if full else [])
            )
            check(
                rows("SELECT event FROM deliveries ORDER BY event").fetchall()
                == ([("Ev1",), ("Ev2",)] if full else [])
            )
            check(rows("SELECT count(*) FROM sanitized_projections").fetchone() == (0,))
            check(rows("SELECT count(*) FROM intent_observations").fetchone() == (0,))

    sys.setprofile(observe)
    try:
        with closing(f.make_app(str(path), allowed)) as app:
            try:
                f.retain_event(app, allowed, 2, "edit", "replacement")
            except f.Rejected as exc:
                check(str(exc) == "missing predecessor")
            else:
                raise AssertionError("orphan edit admitted")
            audit(False)
            check(f.retain_event(app, allowed) == "admitted")
            check(app.ingest(raw, None) == "admitted")
            first = app.snapshot_batch(f.TASK)
            check(hashlib.sha256(first).hexdigest() == pin.EDIT)
            audit(True)
            check(app.ingest(raw, None) == "duplicate")
            replay = app.snapshot_batch(f.TASK)
            check(first == replay)
    finally:
        sys.setprofile(None)
    check(calls == ["ingest"] * 4)
    audit(True)
    print(
        RUST.replace("@FIRST@", json.dumps(first.decode("ascii")))
        .replace("@REPLAY@", json.dumps(replay.decode("ascii")))
        .replace("@TASK@", f.TASK)
        .replace("@EDIT@", pin.EDIT)
    )


if __name__ == "__main__":
    with TemporaryDirectory(dir=Path(sys.argv[1]).resolve(strict=True)) as tmp:
        emit(Path(tmp) / "app")
