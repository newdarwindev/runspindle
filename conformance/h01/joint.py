"""Isolated H01 synthetic regression. No runtime or qualification output."""

import hashlib
import html
import json
import os
import sqlite3
import sys
from contextlib import closing
from importlib import import_module
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = b"synthetic exact accepted bytes"
ROUTE = ("Wtest", "Ctest", "1700000000.000000")
OTHER = "1700000000.000009"


def check(ok: bool) -> None:
    if not ok:
        raise ValueError("joint fixture mismatch")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def emit() -> None:
    bridge = (HERE / "joint_bridge.rs").read_bytes()
    check(
        sha(bridge)
        == "80960a1c3f37a9af627d088ce160dd9bf17b34bd719ecb83d9aadf608059db19"
    )
    check(
        sha((HERE / "emit_artifact.py").read_bytes())
        == "298a6923507c7c6046e9945eac02d982aad6c6c6267b628ef8dea1a5a39ef946"
    )
    art = import_module("emit_artifact").generate()
    pin = import_module("emit_test")
    host = pin.TEST.split("    struct FixtureOnly", 1)[1].split("    let second =", 1)[
        0
    ]
    stage = art.split("    let script = ", 1)[1].split("    let read =", 1)[0]
    print("mod bridge {")
    print(bridge.decode(), "}", sep="\n")
    print(
        RUST.replace("@HOST@", host)
        .replace("@STAGE@", stage)
        .replace("@EDIT@", pin.EDIT)
    )


def audit(d: Path, *, phase: str = "audit") -> None:
    abrupt = d.name == "abrupt"
    held = phase != "audit"
    check(not held or abrupt)
    calls = ["send", "read"] + (["read"] if d.name == "restart" else [])
    if abrupt:
        count = {"held": 1, "after_outage": 2, "after_wrong": 3, "audit": 5}[phase]
        calls = ["send", "outage", "wrong_thread", "read", "read"][:count]
    sibling = d.name == "sibling"
    msg = None if sibling or held else "msg-2"
    with closing(sqlite3.connect((d / "peer").as_uri() + "?mode=ro", uri=True)) as db:
        check(
            db.execute("SELECT action FROM calls ORDER BY rowid").fetchall()
            == [(action,) for action in calls]
        )
        rows = db.execute("SELECT * FROM effects").fetchall()
        thread = OTHER if sibling else ROUTE[2]
        check(
            [r[:5] + r[6:] for r in rows]
            == [
                (
                    *ROUTE[:2],
                    thread,
                    "delivery-2",
                    "msg-2",
                    "h01-artifact",
                    "result.txt",
                    DATA,
                )
            ]
        )
        projection = dict(
            version="runspindle.projection.v1", kind="result", message=DATA.decode()
        )
        check(
            rows[0][5]
            == "<pre>" + html.escape(json.dumps(projection, sort_keys=True)) + "</pre>"
        )
    with closing(
        sqlite3.connect((d / "journal").as_uri() + "?mode=ro", uri=True)
    ) as db:
        check(
            db.execute(
                "SELECT operation,acknowledgement,observed,conflict FROM provider_attempts"
            ).fetchall()
            == [("delivery-2", None, msg, 0)]
        )
        if abrupt:
            states = db.execute("SELECT state,retry_at FROM provider_attempts")
            check(states.fetchall() == [("attempted", None)])
            check((d / "artifact.bin").read_bytes() == DATA)
    with closing(sqlite3.connect((d / "app").as_uri() + "?mode=ro", uri=True)) as db:
        task = "tether-task:4b459506fe1957a55986ad8aec8f85415b661060af9d562d70732d55d08cf386"
        check(db.execute("SELECT task,revision FROM heads").fetchall() == [(task, "2")])


def audit_progress(d: Path) -> None:
    task = (
        "tether-task:4b459506fe1957a55986ad8aec8f85415b661060af9d562d70732d55d08cf386"
    )
    body = (
        '{"kind":"public_summary","message":"Synthetic progress [redacted]",'
        '"version":"runspindle.projection.v1"}'
    )
    with closing(sqlite3.connect((d / "app").as_uri() + "?mode=ro", uri=True)) as db:
        heads = db.execute("SELECT task,revision,deleted FROM heads").fetchall()
        check(heads == [(task, "2", 0)])
        rows = db.execute("SELECT task,revision,body FROM sanitized_projections")
        check(rows.fetchall() == [(task, "2", body)])


def adapter(d: Path, mode: str) -> None:
    sys.path.insert(0, str(ROOT / "components/tether"))
    action_name = mode
    fault = mode in {"outage", "wrong_thread"}
    if fault:
        check(d.name == "abrupt")
        mode = "read"
    if mode not in {"ingress", "progress"}:
        audit_progress(d)
    if mode in {"audit", "held", "after_outage", "after_wrong"}:
        audit(d, phase=mode)
        return
    f = import_module("tests.test_semantic_journal")
    t = import_module("tether.testing")
    j = import_module("tether.journal")
    allowed: dict[str, Any] = {}
    check(
        sha((HERE / "projection.py").read_bytes())
        == "1af11c941eb539894c19b5aeea481fde2b0d4dadb2b557c3f6315a63d3b5229a"
    )
    projection = import_module("projection")
    sanitizer = import_module("tether.sanitization").Sanitizer((projection.CANARY,))
    with closing(
        f.SemanticAdmission(
            str(d / "app"),
            app_id="Atest",
            account_id="acct-test",
            references=f.references,
            authenticate=lambda raw, proof: f.IDENTITY,
            authorize=lambda identity, digest: allowed.get(digest),
            sanitizer=sanitizer,
        )
    ) as app:
        if mode == "ingress":
            check(f.retain_event(app, allowed) == "admitted")
            check(f.retain_event(app, allowed, 2, "edit", "replacement") == "admitted")
        batch = app.snapshot_batch(f.TASK)
        check(sha(batch) == import_module("emit_test").EDIT)
        if mode == "ingress":
            sys.stdout.buffer.write(batch)
            return
        edit = json.loads(batch)["intents"][-1]
        src = edit["event"]["source"]
        check(
            (src["actor_id"], src["workspace_id"], src["channel_id"], src["thread_id"])
            == ("Utest", *ROUTE)
        )
        scope = edit["scoped"]["destination"]
        check(
            import_module("tether.intent").destination_id(src)
            == scope["destination_id"]
        )
        if mode == "progress":
            first, second = json.load(sys.stdin)
            for seq, row in enumerate((first, second), 1):
                check(row["binding"] == edit["scoped"]["request"]["binding"])
                check(
                    row["execution"] == "Acknowledged" and row["last_sequence"] == seq
                )
                check(row["native_session_id"] == "synthetic-h01-Ev2")
                check(row["observed_at_ms"] == 10)
            projection.project(
                app,
                edit,
                second["native_session_id"],
                first["last_sequence"],
                second["last_sequence"],
                second["observed_at_ms"],
            )
            check(app.snapshot_batch(f.TASK) == batch)
            audit_progress(d)
            return
        dest = t.Destination(*ROUTE)
        packet = json.load(sys.stdin)
        abrupt = d.name == "abrupt" and mode == "send"
        if abrupt:
            parent, child, packet = packet
            check((parent, child) == (os.getppid(), os.getpid()))
        raw, data = map(bytes, packet)
        if mode == "send":
            check(data == DATA)
        else:
            check(mode == "read" and not data)
            data = (d / "artifact.bin").read_bytes()
            check(data == DATA)
        # Stable synthetic cover text, independent of the retained progress row.
        text = (
            "<pre>{&quot;kind&quot;: &quot;result&quot;, "
            "&quot;message&quot;: &quot;synthetic exact accepted bytes&quot;, "
            "&quot;version&quot;: &quot;runspindle.projection.v1&quot;}</pre>"
        )
        payload = t.Payload(text, (t.Attachment("h01-artifact", "result.txt", data),))
        expected = f.canonical(
            dict(
                version="runspindle.envelope.v1",
                message_type="delivery_request",
                message_id="synthetic-ev2",
                binding=edit["scoped"]["request"]["binding"],
                payload=dict(
                    **scope,
                    artifact_id="h01-artifact",
                    artifact_revision=1,
                    validator_revision="h01-validator",
                    sha256=sha(DATA),
                ),
            )
        )
        check(raw == expected)
        with (
            closing(
                j.ProviderJournal(
                    str(d / "journal"),
                    app,
                    lambda w, h: (w, h) == (expected, payload.digest()),
                    lambda a, r: dest
                    if (a, r) == (src["account_id"], scope["destination_id"])
                    else None,
                    sanitizer=sanitizer,
                )
            ) as journal,
            closing(sqlite3.connect(d / "peer", isolation_level=None)) as db,
        ):
            if mode == "send":
                db.execute(
                    "CREATE TABLE effects(w,c,t,op,msg,body,artifact,name,content)"
                )
                db.execute("CREATE TABLE calls(action)")

            class Peer:
                def send(self, dst: Any, op: str, item: Any) -> Any:
                    db.execute("INSERT INTO calls VALUES ('send')")
                    check(
                        mode == "send"
                        and dst == dest
                        and op == "delivery-2"
                        and item == payload
                    )
                    (a,) = item.attachments
                    db.execute(
                        "INSERT INTO effects VALUES(?,?,?,?,?,?,?,?,?)",
                        (
                            dst.workspace_id,
                            dst.channel_id,
                            OTHER if d.name == "sibling" else dst.thread_id,
                            op,
                            "msg-2",
                            item.text,
                            a.attachment_id,
                            a.filename,
                            a.content,
                        ),
                    )
                    # isolation_level=None commits the effect before execute returns.
                    if abrupt:
                        os._exit(17)
                    raise TimeoutError("scripted ack loss")

                def readback(self, dst: Any, op: str) -> object:
                    check(mode == "read" and dst == dest and op == "delivery-2")
                    if action_name == "outage":
                        db.execute("INSERT INTO calls VALUES ('outage')")
                        raise TimeoutError("synthetic readback outage")
                    records = tuple(
                        t.Record(
                            t.Destination(w, c, th),
                            o,
                            m,
                            t.Payload(b, (t.Attachment(a, n, x),)),
                            False,
                        )
                        for w, c, th, o, m, b, a, n, x in db.execute(
                            "SELECT * FROM effects"
                        )
                    )

                    if action_name == "wrong_thread":
                        from dataclasses import replace

                        (record,) = records
                        check(record.destination == dest and record.payload == payload)
                        other = replace(dest, thread_id=OTHER)
                        records = (replace(record, destination=other),)
                    db.execute("INSERT INTO calls VALUES (?)", (action_name,))
                    return records

            action = journal.send if mode == "send" else journal.lookup
            result = action(raw, payload, Peer())
            if mode == "send" or fault or d.name == "sibling":
                check((result.state, result.message_id) == ("unknown", None))
            else:
                check(
                    (result.state, result.message_id)
                    == ("destination_confirmed", "msg-2")
                )
            print(json.dumps(result.message_id))


RUST = r"""use anyhow::{ensure, Result};
use runspindle_core::{
    delivery_runtime::{artifact_command, ArtifactScript},
    durable::{digest, Accepted, Store, Validation, VERSION},
    intent::IntentBatch, intent_runtime::IntentState,
    outbox::{DeliveryAuthority, DeliveryRequest, DeliveryState, Outbox},
};
use runspindle_host::lifecycle as h;
use std::{env, fs, io::Write, path::Path, process::{Command, Stdio}};

fn pipe(dir: &Path, mode: &str, raw: &[u8], data: &[u8]) -> Result<Vec<u8>> {
    let abrupt = mode=="send" && dir.ends_with("abrupt");
    let mut child = Command::new("python3").arg("-ISB").arg(env::var("H01_DRIVER")?)
        .arg(mode).arg(dir).env_clear().env("PATH", "/usr/bin:/bin")
        .stderr(if abrupt { Stdio::piped() } else { Stdio::inherit() })
        .stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
    if abrupt {
        ensure!(env::var("H01_CHILD")?=="send");
        let (worker,peer) = (std::process::id(),child.id());
        ensure!(worker!=peer);
        let packet = serde_json::to_vec(&(worker,peer,(raw,data)))?;
        child.stdin.take().unwrap().write_all(&packet)?;
        let out = child.wait_with_output()?;
        ensure!(out.status.code()==Some(17) && out.stdout.is_empty() && out.stderr.is_empty());
        eprintln!("abrupt worker={worker} peer={peer} exit=17");
        std::process::exit(18);
    }
    if mode=="progress" {
        child.stdin.take().unwrap().write_all(raw)?;
    } else if matches!(mode,"send"|"read"|"outage"|"wrong_thread") {
        child.stdin.take().unwrap().write_all(&serde_json::to_vec(&(raw,data))?)?;
    }
    let out = child.wait_with_output()?;
    ensure!(out.status.success(), "adapter {mode} failed");
    Ok(out.stdout)
}

struct SyntheticScope(runspindle_core::runtime::Binding);
impl DeliveryAuthority for SyntheticScope {
    fn verify(&self, r: &DeliveryRequest) -> bool {
        let a = r.accepted.artifact();
        r.valid() && a.binding == self.0 && a.artifact_id=="h01-artifact"
            && a.artifact_revision==1 && a.sha256==digest(b"synthetic exact accepted bytes")
            && r.accepted.validation.validator_revision=="h01-validator"
            && r.account_id=="acct-test" && r.delivery_operation_id=="delivery-2"
            && r.destination_id=="tether:46986c1c9d9aabcf071fe55d06d038d93b5c2562c5ce3f24dd5c9e1e80f34c84"
    }
}

fn fake_result(mut e: h::Event) -> (h::Event, &'static [u8]) {
    e.kind = h::EventKind::Terminal(h::Terminal::Completed);
    e.observation.terminal = Some(h::Terminal::Completed);
    e.observation.observed_at_ms = 13;
    e.encoded_size = serde_json::to_vec(&e.observation).unwrap().len();
    (e, b"synthetic exact accepted bytes")
}

fn case(dir: &Path, name: &str) -> Result<()> {
    fs::create_dir(dir)?;
    let wire = pipe(dir,"ingress",&[],&[])?;
    ensure!(digest(&wire)=="@EDIT@");
    let mut state = IntentState::default();
    ensure!(state.install_batch(IntentBatch::decode(&wire)?,false)=="admitted");
    let edit = state.history.last().unwrap();
    ensure!(edit.event.event_id=="Ev2" && state.pending.as_ref().unwrap().as_bytes()==edit.encode()?.as_slice());
    let core = edit.admission()?.binding;
    ensure!(core.revision==2 && core.operation_id=="operation-2" && core.policy_revision=="policy-1");
    let binding = runspindle_core::integration::host_binding(&core);
    ensure!(serde_json::to_value(&binding)?==serde_json::to_value(&core)?);
    struct FixtureOnly@HOST@
    let first = host.snapshot(&binding).unwrap();
    let second = host.event(&binding,progress(2,session),11).unwrap();
    ensure!(pipe(dir,"progress",&serde_json::to_vec(&[first,second])?,&[])?.is_empty());
    for p in ["core.sqlite","artifact.bin","journal","peer"] { ensure!(!dir.join(p).exists()); }
    let before = host.event(&binding,progress(3,session),12).unwrap();
    ensure!(peer.1==1);
    let frame = fake_result(progress(4,if name=="wrong" {"other"} else {session}));
    let observed = bridge::observe_result(&mut host,&binding,frame,
        "a2b2b635ab9d740188982b15775a65cecab23c7713689dea8d9da02a3081402b",13);
    let db = dir.join("core.sqlite");
    if name=="wrong" {
        ensure!(observed.unwrap_err().to_string()=="WrongBinding");
        ensure!(host.snapshot(&binding).unwrap()==before);
        for p in ["core.sqlite","artifact.bin","journal","peer"] { ensure!(!dir.join(p).exists()); }
        return Ok(());
    }
    let bytes = observed?;
    let binding = core;
    let script = @STAGE@
    fs::write(dir.join("validation.json"),serde_json::to_vec(&v)?)?;
    let accepted: Accepted = serde_json::from_value(artifact_command(dir,"accept")?)?;
    ensure!(accepted.validation==v && Store::open(&db)?.accepted(&accepted)?.as_slice()==bytes);
    let target = &edit.scoped.destination;
    let request = DeliveryRequest {
        version: VERSION.into(), accepted, account_id: target.account_id.clone(),
        destination_id: target.destination_id.clone(),
        delivery_operation_id: target.delivery_operation_id.clone(),
    };
    let scope = SyntheticScope(binding);
    let abrupt = name=="abrupt";
    if !abrupt && name != "restart" {
        return delivery(dir, name, request, scope);
    }
    let test = if abrupt { "synthetic_ev2_abrupt" } else { "synthetic_ev2_restart" };
    let phases: &[&str] = if abrupt {
        &["send","outage","wrong_thread","recover"]
    } else { &["send","recover"] };
    let mut workers = std::collections::BTreeSet::new();
    for &phase in phases {
        let mut child = Command::new(env::current_exe()?)
            .args(["--exact",test,"--test-threads=1","--nocapture"])
            .env("H01_CHILD",phase).stdin(Stdio::piped()).spawn()?;
        let pid = child.id();
        ensure!(pid!=std::process::id() && workers.insert(pid));
        let input = serde_json::to_vec(&(pid,&request,&scope.0))?;
        child.stdin.take().unwrap().write_all(&input)?;
        let status = child.wait()?;
        let interrupted = abrupt && phase=="send";
        ensure!(status.code()==Some(if interrupted {18} else {0}));
        eprintln!("Core {phase} pid={pid} {status}");
        let conn = rusqlite::Connection::open_with_flags(
            &db, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let mut stmt = conn.prepare(
            "SELECT operation,request,state,receipt,generation,acknowledgement,conflict FROM outbox")?;
        let mut rows = stmt.query([])?;
        let row = rows.next()?.expect("worker did not persist outbox");
        ensure!(row.get::<_,String>(0)? == request.delivery_operation_id);
        ensure!(row.get::<_,String>(1)? == serde_json::to_string(&request)?);
        let state: String = row.get(2)?;
        let receipt: Option<String> = row.get(3)?;
        let generation: i64 = row.get(4)?;
        ensure!(row.get::<_,Option<String>>(5)?.is_none() && row.get::<_,i64>(6)? == 0);
        if interrupted {
            ensure!(state=="reserved" && generation==0 && receipt.is_none());
            ensure!(pipe(dir,"held",&[],&[])?.is_empty());
        } else if matches!(phase,"outage"|"wrong_thread") {
            let (g,mode) = if phase=="outage" {(1,"after_outage")} else {(2,"after_wrong")};
            ensure!(state=="unknown" && generation==g && receipt.is_none());
            ensure!(pipe(dir,mode,&[],&[])?.is_empty());
        } else if phase=="send" {
            ensure!(state=="unknown" && generation==1 && receipt.is_none());
        } else {
            let r: runspindle_core::outbox::DeliveryReceipt =
                serde_json::from_str(&receipt.expect("missing persisted receipt"))?;
            ensure!(state=="delivered" && generation==(if abrupt {3} else {2}));
            ensure!(r.request==request && r.receipt_id=="msg-2");
        }
        ensure!(rows.next()?.is_none());
    }
    pipe(dir,"audit",&[],&[])?;
    Ok(())
}

#[test]
fn synthetic_ev2_restart() -> Result<()> { restart_case("restart") }

#[test]
fn synthetic_ev2_abrupt() -> Result<()> { restart_case("abrupt") }

fn restart_case(name: &str) -> Result<()> {
    let base = env::var("H01_SCRATCH")?;
    let dir = Path::new(&base).join(name);
    ensure!(dir.is_absolute());
    if env::var_os("H01_CHILD").is_none() {
        return case(&dir,name);
    }
    let phase = env::var("H01_CHILD")?;
    ensure!(phase=="send" || phase=="recover" ||
        (name=="abrupt" && matches!(phase.as_str(),"outage"|"wrong_thread")));
    let (pid,request,binding): (u32, DeliveryRequest, runspindle_core::runtime::Binding) =
        serde_json::from_reader(std::io::stdin().lock())?;
    ensure!(pid==std::process::id());
    delivery(&dir,&phase,request,SyntheticScope(binding))
}

fn delivery(dir: &Path, name: &str, request: DeliveryRequest, scope: SyntheticScope) -> Result<()> {
    let db = dir.join("core.sqlite");
    let fault = matches!(name,"outage"|"wrong_thread");
    let mut transport = bridge::JournalBridge {
        send_once: |raw: &[u8], data: &[u8]| -> Result<()> {
            assert!(!fault && name!="recover", "recovery must never enter transport.send");
            let reply = pipe(dir,"send",raw,data).expect("send process");
            assert_eq!(reply.as_slice(),b"null\n");
            Ok(())
        },
        lookup_confirmed: |raw: &[u8]| -> Result<Option<String>> {
            let reply = pipe(dir,if fault {name} else {"read"},raw,&[]).expect("read process");
            Ok(serde_json::from_slice(&reply).expect("read result"))
        },
    };
    if fault || name=="recover" {
        let mut reopened = Outbox::open(&db)?;
        let prior = reopened.snapshot(&request)?.expect("missing prior request");
        let generation = match name {
            "outage" => 0,
            "wrong_thread" => 1,
            _ if dir.ends_with("abrupt") => 2,
            _ => 1,
        };
        let expected = if generation==0 {DeliveryState::Reserved} else {DeliveryState::Unknown};
        ensure!(prior.state==expected && prior.generation==generation);
        ensure!(prior.receipt.is_none() && prior.acknowledgement.is_none() && !prior.conflict);
        let outcome = reopened.reconcile(&request,&scope,&mut transport);
        if fault {
            ensure!(outcome.unwrap_err().to_string()=="delivery readback unknown or conflicting");
            return Ok(());
        }
        let confirmed = outcome?;
        ensure!(confirmed.state==DeliveryState::Delivered && confirmed.generation==prior.generation+1);
        let replay = reopened.deliver(&request,&scope,&mut transport)?;
        ensure!(replay==confirmed && reopened.snapshot(&request)?==Some(confirmed));
        return Ok(());
    }
    let first = Outbox::open(&db)?.deliver(&request,&scope,&mut transport)?;
    ensure!(first.state==DeliveryState::Unknown && first.receipt.is_none());
    if name=="send" { return Ok(()); }
    let outcome = Outbox::open(&db)?.reconcile(&request,&scope,&mut transport);
    let saved = Outbox::open(&db)?.snapshot(&request)?.unwrap();
    if name=="sibling" {
        ensure!(outcome.unwrap_err().to_string()=="delivery readback unknown or conflicting");
        ensure!(saved.state==DeliveryState::Unknown && saved.receipt.is_none());
    } else {
        ensure!(outcome?==saved && saved.state==DeliveryState::Delivered);
        let receipt = saved.receipt.unwrap();
        ensure!(receipt.request==request && receipt.receipt_id=="msg-2");
    }
    pipe(dir,"audit",&[],&[])?;
    Ok(())
}

#[test]
fn synthetic_ev2_joint_original_thread() -> Result<()> {
    let base = env::var("H01_SCRATCH")?;
    ensure!(Path::new(&base).is_absolute());
    for name in ["wrong","sibling","original"] {
        case(&Path::new(&base).join(name),name)?;
    }
    Ok(())
}
"""


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    if sys.argv[1:] == ["emit"]:
        emit()
    else:
        _, mode, path = sys.argv
        directory = Path(path)
        check(
            directory.is_absolute()
            and directory.name in {"wrong", "sibling", "original", "restart", "abrupt"}
        )
        check(
            mode in {"ingress", "progress", "send", "read", "audit", "held"}
            or mode in {"outage", "wrong_thread", "after_outage", "after_wrong"}
        )
        adapter(directory, mode)
