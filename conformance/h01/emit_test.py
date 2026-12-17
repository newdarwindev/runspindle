"""Emit one synthetic Core integration test on stdout. No runtime or receipt."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PINS = {
    "core": "d2755b2c8c24a75bc7b2830526e63b7081c0b3e3",
    "host": "a56e5d7c18611b07c1c28da425db7c14227b3e76",
    "tether": "1e8d2091c55dfad47fdc64ec2e73fcd946da9921",
}
LOCK = "255f13641b4cf193a096474f5de3fa0d863a9e62142b910129d70feeaa90e582"
VECTORS = "43ad0c2957a82d2b794a71b93226eb4f16cd968bada4aa99195b6d0d16a1eb7a"
EDIT = "76880da25c11f4b7b74f7a16a3b4794bdcc46bc00e621defa46b28421ca55509"


def git(root: Path, *args: str) -> bytes:
    env = dict(
        PATH=os.defpath,
        GIT_NO_LAZY_FETCH="1",
        GIT_ALLOW_PROTOCOL="none",
        GIT_OPTIONAL_LOCKS="0",
    )
    return subprocess.check_output(
        ["git", "-c", "core.fsmonitor=false", *args], cwd=root, env=env
    )


def require(ok: bool) -> None:
    if not ok:
        raise ValueError("H01 synthetic input binding mismatch")


def generate() -> str:
    lock = git(ROOT, "show", "HEAD:composition.lock.json")
    require(hashlib.sha256(lock).hexdigest() == LOCK)
    require((ROOT / "composition.lock.json").read_bytes() == lock)
    rows = {r["component"]: r for r in json.loads(lock)["components"]}
    for name, pin in PINS.items():
        path = "components/" + name
        require(rows[name]["commit"] == pin and rows[name]["path"] == path)
        link = git(ROOT, "ls-tree", "HEAD", "--", path)
        require(link == f"160000 commit {pin}\t{path}\n".encode())
        root = ROOT / path
        require(
            root.resolve() == root
            and git(root, "rev-parse", "HEAD").strip() == pin.encode()
        )
        require(not git(root, "status", "--porcelain", "--untracked-files=all"))
    raw = git(
        ROOT / "components/tether",
        "show",
        "HEAD:conformance/intent-batch-v1/vectors.json",
    )
    require(hashlib.sha256(raw).hexdigest() == VECTORS)
    (case,) = [v for v in json.loads(raw)["vectors"] if v["name"] == "edit"]
    wire = json.dumps(case["batch"], sort_keys=True, separators=(",", ":"))
    require(
        wire.isascii()
        and hashlib.sha256(wire.encode()).hexdigest() == case["batch_sha256"] == EDIT
    )
    return TEST.replace("WIRE_LITERAL", json.dumps(wire)).replace("EDIT_DIGEST", EDIT)


TEST = r"""use runspindle_core::intent::{digest, IntentBatch};
use runspindle_core::intent_runtime::{workflow_id, IntentState};

#[test]
fn synthetic_h01_edit_retention_only() {
    let wire = WIRE_LITERAL.as_bytes();
    assert_eq!(digest(wire), "EDIT_DIGEST");
    let decode = || IntentBatch::decode(wire).unwrap();
    let batch = decode();
    let mut state = IntentState::default();
    assert_eq!(state.install_batch(batch, false), "admitted");
    let retained = IntentBatch { version: decode().version, intents: state.history.clone() };
    assert_eq!(retained.encode().unwrap().as_slice(), wire);
    assert_eq!(state.deliveries.len(), 2);
    for item in &state.history {
        assert_eq!(state.deliveries[&item.event.event_id], digest(&item.encode().unwrap()));
    }
    let last = state.history.last().unwrap();
    assert_eq!(last.event.revision, 2);
    assert_eq!(last.event.event_id, "Ev2");
    assert_eq!(workflow_id(last).unwrap(), "intent-1a88f02d04207682afdb30faf9f86c113f842205a0a4fa08de95b5fb011ebc0f");
    assert_eq!(state.pending.as_ref().unwrap().as_bytes(), last.encode().unwrap().as_slice());
    assert_eq!(state.superseded_without_execution, vec![1]);
    synthetic_host_progress(last);
    let before = serde_json::to_vec(&state).unwrap();
    assert_eq!(state.install_batch(decode(), false), "duplicate");
    assert_eq!(serde_json::to_vec(&state).unwrap(), before);
}

fn synthetic_host_progress(last: &runspindle_core::intent::IntentAdmission) {
    use runspindle_host::lifecycle as h;

    let admitted = last.admission().unwrap();
    assert!(admitted.valid());
    let binding = runspindle_core::integration::host_binding(&admitted.binding);
    assert_eq!(serde_json::to_value(&binding).unwrap(),
               serde_json::to_value(&admitted.binding).unwrap());

    struct FixtureOnly(h::Binding);
    impl h::Verifier for FixtureOnly {
        fn verify(&self, b: &h::Binding, action: h::Action) -> bool {
            b == &self.0 && action == h::Action::Launch
        }
    }
    struct FakePeer(h::Observation, usize);
    impl h::Peer for FakePeer {
        fn launch(&mut self, b: &h::Binding) -> h::LaunchReply {
            assert_eq!(b, &self.0.binding);
            self.1 += 1;
            h::LaunchReply::Accepted(self.0.clone())
        }
        fn discover(&mut self, _: &h::Binding) -> Vec<h::Observation> { panic!() }
        fn cancel(&mut self, _: &h::Binding, _: &str) -> h::CancelReply { panic!() }
    }

    let mut peer = FakePeer(h::Observation {
        binding: binding.clone(), native_session_id: "synthetic-h01-Ev2".into(),
        sequence: 1, observed_at_ms: 10, terminal: None,
    }, 0);
    let presence = h::Presence {
        host_id: binding.host_id.clone(), workspace_id: binding.workspace_id.clone(),
        reachability: h::Reachability::Online, observed_at_ms: 10, valid_until_ms: 20,
    };
    let mut host = h::Adapter::new(FixtureOnly(binding.clone()), 1, 8, 10).unwrap();
    let request = h::Request { version: h::VERSION.into(), binding: binding.clone() };
    host.submit(request, &presence, 10, &mut peer).unwrap();
    let progress = |seq, session: &str| {
        let observation = h::Observation {
            sequence: seq, native_session_id: session.into(), ..peer.0.clone()
        };
        h::Event {
            version: h::VERSION.into(), kind: h::EventKind::Progress,
            encoded_size: serde_json::to_vec(&observation).unwrap().len(), observation,
        }
    };
    let session = peer.0.native_session_id.as_str();
    let second = host.event(&binding, progress(2, session), 11).unwrap();
    assert_eq!(host.event(&binding, progress(1, session), 11), Err(h::Error::Stale));
    assert_eq!(host.event(&binding, progress(3, "other"), 11), Err(h::Error::WrongBinding));
    assert_eq!(host.snapshot(&binding).unwrap(), second);
    host.event(&binding, progress(3, session), 12).unwrap();
    let rows = host.try_drain().unwrap();
    assert_eq!((peer.1, rows.len()), (1, 3));
    for (seq, row) in (1_u64..).zip(rows) {
        let s = row.snapshot;
        assert_eq!(s.binding, binding);
        assert_eq!(s.execution, h::Execution::Acknowledged);
        assert_eq!(s.native_session_id.as_deref(), Some(session));
        assert_eq!(s.last_sequence, seq);
    }
}
"""


if __name__ == "__main__":
    sys.stdout.write(generate())
