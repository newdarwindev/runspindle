"""Emit one synthetic Core Store test. No Host result or delivery."""

import hashlib
import json
import sys
from importlib import import_module
from pathlib import Path


def generate() -> str:
    here = Path(__file__).resolve().parent
    expected = {
        "emit_test.py": "5c07d482163b6da48f7602a676a6daea261565119bdb559934c094febea64a22",
        "thread_case.py": "d0e9837a23ec83bb4a3de6575d539289347d6ff86c1b71e0a5d2ed56d19e6af6",
        "../../scenarios/tether-slack-v1.json": "e1c64febc71a973628965b1230fd528e64edfe05097be1a0e84fa530a5ee74d3",
    }
    for path, digest in expected.items():
        if hashlib.sha256((here / path).read_bytes()).hexdigest() != digest:
            raise ValueError("H01 source drift")
    fixture = json.loads((here / "../../scenarios/tether-slack-v1.json").read_bytes())
    if fixture["accepted_bytes"] != "synthetic exact accepted bytes":
        raise ValueError("H01 artifact drift")
    sys.path.insert(0, str(here))
    pin = import_module("emit_test")
    # Reuse the exact lock, gitlink, clean tree and canonical edit checks.
    (line,) = [
        s for s in pin.generate().splitlines() if s.startswith("    let wire = ")
    ]
    literal = line.removeprefix("    let wire = ").removesuffix(".as_bytes();")
    wire = json.loads(literal)
    pin.require(hashlib.sha256(wire.encode()).hexdigest() == pin.EDIT)
    return TEST.replace("EDIT_LITERAL", literal).replace("EDIT_HASH", pin.EDIT)


TEST = r"""use runspindle_core::{
    delivery_runtime::{artifact_command, ArtifactScript},
    durable::{digest, Accepted, Store, Validation, VERSION},
    intent::IntentBatch,
    intent_runtime::IntentState,
};
use rusqlite::{Connection, OpenFlags};
use std::{env, fs, path::PathBuf};

#[test]
fn synthetic_ev2_core_artifact_only() -> anyhow::Result<()> {
    let wire = EDIT_LITERAL.as_bytes();
    assert_eq!(digest(wire), "EDIT_HASH");
    let mut state = IntentState::default();
    assert_eq!(state.install_batch(IntentBatch::decode(wire)?, false), "admitted");
    let edit = state.history.last().unwrap();
    assert_eq!(edit.event.event_id, "Ev2");
    assert_eq!(state.pending.as_ref().unwrap().as_bytes(), edit.encode()?.as_slice());
    let binding = edit.admission()?.binding;
    assert_eq!(binding.task_id, edit.event.source.task_id()?);
    assert_eq!(binding.revision, 2);
    assert_eq!(binding.operation_id, "operation-2");
    assert_eq!(binding.policy_revision, "policy-1");
    assert_eq!(edit.scoped.destination.delivery_operation_id, "delivery-2");

    let parent = PathBuf::from(env::var_os("H01_SCRATCH").expect("scratch required"));
    assert!(parent.is_absolute());
    let dir = parent.join("synthetic-ev2-store");
    fs::create_dir(&dir)?;
    let db = dir.join("core.sqlite");
    let bytes = b"synthetic exact accepted bytes";
    // Existing Core synthetic script only. No grant, signer or transport.
    let script = ArtifactScript {
        version: VERSION.into(), binding: binding.clone(),
        artifact_id: "h01-artifact".into(), artifact_revision: 1,
        expected_sha256: digest(bytes), validator_revision: "h01-validator".into(),
        authorized: true, crash_after_stage: false, crash_after_accept: false,
    };
    fs::write(dir.join("artifact-script.json"), serde_json::to_vec(&script)?)?;
    fs::write(dir.join("artifact.bin"), bytes)?;
    let v: Validation = serde_json::from_value(artifact_command(&dir, "stage")?)?;
    assert!(v.passed);
    assert_eq!(v.artifact.binding, binding);
    assert_eq!(v.artifact.artifact_id, script.artifact_id);
    assert_eq!(v.artifact.artifact_revision, 1);
    assert_eq!(v.artifact.sha256, digest(bytes));
    assert_eq!(v.validator_revision, script.validator_revision);
    assert_eq!(v.policy_revision, binding.policy_revision);

    let read = || Connection::open_with_flags(&db, OpenFlags::SQLITE_OPEN_READ_ONLY);
    let file = dir.join("validation.json");
    let mut wrong = v.clone();
    wrong.policy_revision = "mismatched-policy".into();
    fs::write(&file, serde_json::to_vec(&wrong)?)?;
    let err = artifact_command(&dir, "accept").unwrap_err();
    assert_eq!(err.to_string(), "validation must pass");
    assert_eq!(read()?.query_row("SELECT count(*) FROM acceptances", [], |r| r.get::<_, i64>(0))?, 0);

    fs::write(&file, serde_json::to_vec(&v)?)?;
    let accepted: Accepted = serde_json::from_value(artifact_command(&dir, "accept")?)?;
    assert_eq!(accepted.validation, v);
    assert_eq!(Store::open(&db)?.accepted(&accepted)?.as_slice(), bytes);
    let observer = read()?;
    let mut stmt = observer.prepare(
        "SELECT a.record,v.record,x.bytes FROM acceptances a
         JOIN artifacts x ON x.identity=a.artifact_identity
         JOIN validations v ON v.artifact_identity=x.identity")?;
    let mut rows = stmt.query([])?;
    let row = rows.next()?.expect("missing acceptance");
    assert_eq!(serde_json::from_str::<Accepted>(&row.get::<_, String>(0)?)?, accepted);
    assert_eq!(serde_json::from_str::<Validation>(&row.get::<_, String>(1)?)?, v);
    assert_eq!(row.get::<_, Vec<u8>>(2)?.as_slice(), bytes);
    assert!(rows.next()?.is_none());
    Ok(())
}
"""


if __name__ == "__main__":
    sys.stdout.write(generate())
