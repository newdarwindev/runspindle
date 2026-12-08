//! Synthetic cross-boundary check for a browser scope committed by Core and
//! rechecked by the pinned Host lifecycle adapter. The issuer and browser
//! observation are fixtures; this is not a production adapter.

use ring::signature::{Ed25519KeyPair, KeyPair};
use runspindle_core::{
    authority::{self, Action as CoreAction, Assertion, LocalHelper},
    envelope::{self, AdmissionPayload, Envelope},
    runtime::Binding as CoreBinding,
    scoped_authority::{Destination, ScopedAdmission},
};
use runspindle_host::lifecycle::{
    self, Action as HostAction, Adapter, Binding as HostBinding, LaunchReply, Observation, Peer,
    Presence, Reachability, Request, Verifier,
};
use runspindle_host::storage::Sqlite;
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    cell::Cell,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};

const SCOPE_DOMAIN: &[u8] = b"runspindle.browser.credential-scope.v1\0";
static NEXT: AtomicU64 = AtomicU64::new(0);

/// Mirrors `browser_runtime.effects.Binding` at the pinned Browser revision.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct BrowserBinding {
    pub principal: String,
    pub account: String,
    pub browser: String,
    pub tab: String,
    pub intent: String,
    pub revision: u64,
    pub operation: String,
    pub epoch: u64,
    pub origin: String,
}

/// Mirrors `browser_runtime.credentials.Target`, including its nested binding.
/// The issuer derives it from authenticated current state, never page input.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct BrowserTarget {
    pub binding: BrowserBinding,
    pub native_session: String,
    pub frame: String,
    pub frame_origin: String,
}

impl BrowserTarget {
    pub fn policy_revision(&self) -> String {
        let value = serde_json::to_value(self).expect("serializable target");
        let bytes = serde_json::to_vec(&value).expect("canonical target JSON");
        let mut digest = Sha256::new();
        digest.update(SCOPE_DOMAIN);
        digest.update(bytes);
        format!("browser-scope-{:x}", digest.finalize())
    }

    fn core_binding(&self) -> CoreBinding {
        CoreBinding {
            task_id: self.binding.intent.clone(),
            revision: self.binding.revision,
            operation_id: self.binding.operation.clone(),
            policy_revision: self.policy_revision(),
            host_id: "host-1".into(),
            workspace_id: "workspace-1".into(),
            lease_epoch: self.binding.epoch,
        }
    }
}

/// Real Core verifier plus a fresh browser-scope comparison at each Host
/// authorization callback. Construction belongs to a trusted composition root.
pub struct CoreHostVerifier {
    pub helper: LocalHelper,
    pub wire: Vec<u8>,
    pub target: BrowserTarget,
}

/// Host-only verifier used to isolate the pinned lifecycle state machine from
/// Core. Its browser target is a synthetic trusted composition input.
pub struct BrowserScopeHostVerifier {
    pub target: BrowserTarget,
}

/// Simulate a trusted revocation arriving between Host's preflight check and
/// its second authorization check immediately before entering the peer.
pub struct RevokeAfterFirstCheck {
    pub inner: CoreHostVerifier,
    checks: Cell<usize>,
}

fn core_binding_from_host(binding: &HostBinding) -> CoreBinding {
    CoreBinding {
        task_id: binding.task_id.clone(),
        revision: binding.revision,
        operation_id: binding.operation_id.clone(),
        policy_revision: binding.policy_revision.clone(),
        host_id: binding.host_id.clone(),
        workspace_id: binding.workspace_id.clone(),
        lease_epoch: binding.lease_epoch,
    }
}

impl Verifier for BrowserScopeHostVerifier {
    fn verify(&self, binding: &HostBinding, _action: HostAction) -> bool {
        core_binding_from_host(binding) == self.target.core_binding()
    }
}

impl Verifier for CoreHostVerifier {
    fn verify(&self, binding: &HostBinding, action: HostAction) -> bool {
        let expected = self.target.core_binding();
        let supplied = core_binding_from_host(binding);
        let core_action = match action {
            HostAction::Launch => CoreAction::Dispatch,
            HostAction::Reconcile => CoreAction::Reconcile,
            HostAction::Cancel => CoreAction::Cancel,
        };
        supplied == expected
            && self.helper.verify_scoped(&self.wire, core_action)
            && ScopedAdmission::decode(&self.wire)
                .and_then(|admission| admission.admission())
                .is_ok_and(|admission| admission.binding == supplied)
    }
}

impl Verifier for RevokeAfterFirstCheck {
    fn verify(&self, binding: &HostBinding, action: HostAction) -> bool {
        let allowed = self.inner.verify(binding, action);
        let checks = self.checks.get() + 1;
        self.checks.set(checks);
        if allowed && checks == 1 {
            return Connection::open(&self.inner.helper.database)
                .and_then(|connection| {
                    connection.execute("INSERT INTO revocations VALUES('grant-7')", [])
                })
                .is_ok();
        }
        allowed
    }
}

pub struct CountingPeer {
    pub launches: usize,
}

impl Peer for CountingPeer {
    fn launch(&mut self, binding: &HostBinding) -> LaunchReply {
        self.launches += 1;
        LaunchReply::Accepted(Observation {
            binding: binding.clone(),
            native_session_id: "native-session-1".into(),
            sequence: 1,
            observed_at_ms: 1_000,
            terminal: None,
        })
    }

    fn discover(&mut self, _binding: &HostBinding) -> Vec<Observation> {
        Vec::new()
    }

    fn cancel(&mut self, _binding: &HostBinding, _session_id: &str) -> lifecycle::CancelReply {
        lifecycle::CancelReply::Acknowledged
    }
}

pub struct Fixture {
    directory: PathBuf,
    pub helper: LocalHelper,
    pub wire: Vec<u8>,
    pub target: BrowserTarget,
    key: Ed25519KeyPair,
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.directory);
    }
}

impl Fixture {
    pub fn new() -> Self {
        let directory = std::env::temp_dir().join(format!(
            "runspindle-core-host-credential-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::SeqCst)
        ));
        std::fs::create_dir_all(&directory).expect("fixture directory");
        let helper = LocalHelper {
            database: directory.join("authority.sqlite"),
            issuer: "synthetic-issuer".into(),
            actor: "agent-1".into(),
            audience: "core-1".into(),
            allowed_actions: vec![
                CoreAction::Admit,
                CoreAction::Dispatch,
                CoreAction::Reconcile,
                CoreAction::Cancel,
            ],
        };
        let key = Ed25519KeyPair::from_pkcs8(
            &Ed25519KeyPair::generate_pkcs8(&ring::rand::SystemRandom::new())
                .expect("synthetic key")
                .as_ref(),
        )
        .expect("key pair");
        let target = BrowserTarget {
            binding: BrowserBinding {
                principal: "agent-1".into(),
                account: "account-1".into(),
                browser: "browser-1".into(),
                tab: "tab-1".into(),
                intent: "task-1".into(),
                revision: 7,
                operation: "credential-op-7".into(),
                epoch: 9,
                origin: "https://example.test".into(),
            },
            native_session: "native-session-1".into(),
            frame: "frame-1".into(),
            frame_origin: "https://example.test".into(),
        };
        let binding = target.core_binding();
        let envelope = Envelope {
            version: envelope::VERSION.into(),
            message_type: "admission_request".into(),
            message_id: "message-7".into(),
            binding: binding.clone(),
            payload: serde_json::to_value(AdmissionPayload {
                delivery_namespace: "synthetic".into(),
                delivery_id: "delivery-7".into(),
                predecessor_revision: Value::from(6),
                normalized_digest: "a".repeat(64),
                grant_ref: "grant-7".into(),
            })
            .expect("payload"),
        };
        let scoped = ScopedAdmission {
            version: runspindle_core::scoped_authority::VERSION.into(),
            request: envelope,
            destination: Destination {
                account_id: target.binding.account.clone(),
                destination_id: "browser-1.tab-1".into(),
                delivery_operation_id: "credential-delivery-7".into(),
            },
        };
        let wire = scoped.encode().expect("scoped request");
        let now = authority::now_ms().expect("clock");
        let connection = Connection::open(&helper.database).expect("authority DB");
        authority::initialize_synthetic_store(&connection).expect("authority schema");
        connection
            .execute(
                "INSERT INTO authority_state VALUES(1,?1,?2)",
                params![now, now + 60_000],
            )
            .expect("authority state");
        connection
            .execute(
                "INSERT INTO trust_roots VALUES(?1,'key-1',?2,?3,?4,0)",
                params![helper.issuer, key.public_key().as_ref(), now, now + 60_000],
            )
            .expect("trust root");
        let assertion = Assertion {
            version: runspindle_core::scoped_authority::ASSERTION_VERSION.into(),
            issuer: helper.issuer.clone(),
            key_id: "key-1".into(),
            actor: helper.actor.clone(),
            audience: helper.audience.clone(),
            grant_id: "grant-7".into(),
            request_digest: format!("{:x}", Sha256::digest(&wire)),
            actions: helper.allowed_actions.clone(),
            policy_revision: binding.policy_revision.clone(),
            target: binding,
            not_before_ms: now,
            expires_at_ms: now + 60_000,
        };
        let signing_bytes = assertion.signing_bytes().expect("assertion bytes");
        let signature = key.sign(&signing_bytes);
        connection
            .execute(
                "INSERT INTO grants VALUES('grant-7',?1,?2)",
                params![
                    serde_json::to_string(&assertion).expect("assertion JSON"),
                    signature.as_ref()
                ],
            )
            .expect("signed grant");
        Self {
            directory,
            helper,
            wire,
            target,
            key,
        }
    }

    pub fn host_binding(&self) -> HostBinding {
        let binding = self.target.core_binding();
        HostBinding {
            task_id: binding.task_id,
            revision: binding.revision,
            operation_id: binding.operation_id,
            policy_revision: binding.policy_revision,
            host_id: binding.host_id,
            workspace_id: binding.workspace_id,
            lease_epoch: binding.lease_epoch,
        }
    }

    pub fn verifier(&self, target: BrowserTarget) -> CoreHostVerifier {
        CoreHostVerifier {
            helper: self.helper.clone(),
            wire: self.wire.clone(),
            target,
        }
    }

    pub fn store(&self, name: &str) -> Sqlite {
        Sqlite::open(self.directory.join(name)).expect("Host SQLite store")
    }

    pub fn helper(&self) -> &LocalHelper {
        &self.helper
    }

    pub fn key_fingerprint(&self) -> String {
        format!("{:x}", Sha256::digest(self.key.public_key().as_ref()))
    }
}

impl Default for Fixture {
    fn default() -> Self {
        Self::new()
    }
}

pub fn submit_with_verifier<V: Verifier>(
    fixture: &Fixture,
    verifier: V,
    store_name: &str,
    peer: &mut CountingPeer,
) -> Result<lifecycle::Snapshot, lifecycle::Error> {
    let mut adapter = Adapter::with_storage(verifier, fixture.store(store_name), 8, 16, 60_000)?;
    let binding = fixture.host_binding();
    adapter.submit(
        Request {
            version: lifecycle::VERSION.into(),
            binding: binding.clone(),
        },
        &Presence {
            host_id: binding.host_id.clone(),
            workspace_id: binding.workspace_id.clone(),
            reachability: Reachability::Online,
            observed_at_ms: 1_000,
            valid_until_ms: 2_000,
        },
        1_000,
        peer,
    )
}

pub fn submit(
    fixture: &Fixture,
    current_target: BrowserTarget,
    peer: &mut CountingPeer,
) -> Result<lifecycle::Snapshot, lifecycle::Error> {
    submit_with_verifier(
        fixture,
        fixture.verifier(current_target),
        "host.sqlite",
        peer,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signed_browser_scope_reaches_the_pinned_host_adapter_once() {
        let fixture = Fixture::new();
        assert!(fixture
            .helper()
            .verify_scoped(&fixture.wire, CoreAction::Dispatch));
        assert_eq!(fixture.key_fingerprint().len(), 64);
        let mut peer = CountingPeer { launches: 0 };
        let result = submit(&fixture, fixture.target.clone(), &mut peer).unwrap();
        assert_eq!(result.binding, fixture.host_binding());
        assert_eq!(result.execution, lifecycle::Execution::Acknowledged);
        assert_eq!(peer.launches, 1);
    }

    #[test]
    fn core_only_verifier_accepts_the_signed_scope_and_rejects_wire_mutation() {
        let fixture = Fixture::new();
        assert!(fixture
            .helper()
            .verify_scoped(&fixture.wire, CoreAction::Dispatch));
        let mut changed = ScopedAdmission::decode(&fixture.wire).unwrap();
        changed.request.binding.policy_revision = "browser-scope-forged".into();
        let changed_wire = changed.encode().unwrap();
        assert!(!fixture
            .helper()
            .verify_scoped(&changed_wire, CoreAction::Dispatch));
    }

    #[test]
    fn host_only_adapter_rechecks_target_digest_before_peer_effect() {
        let fixture = Fixture::new();
        let verifier = BrowserScopeHostVerifier {
            target: fixture.target.clone(),
        };
        let mut peer = CountingPeer { launches: 0 };
        let result =
            submit_with_verifier(&fixture, verifier, "host-only.sqlite", &mut peer).unwrap();
        assert_eq!(result.binding, fixture.host_binding());
        assert_eq!(peer.launches, 1);

        let verifier = BrowserScopeHostVerifier {
            target: BrowserTarget {
                binding: BrowserBinding {
                    account: "wrong-account".into(),
                    ..fixture.target.binding.clone()
                },
                ..fixture.target.clone()
            },
        };
        let mut peer = CountingPeer { launches: 0 };
        assert_eq!(
            submit_with_verifier(&fixture, verifier, "host-only-deny.sqlite", &mut peer),
            Err(lifecycle::Error::Denied)
        );
        assert_eq!(peer.launches, 0);
    }

    #[test]
    fn account_origin_frame_and_epoch_changes_deny_before_host_effect() {
        for field in [
            "principal",
            "account",
            "browser",
            "tab",
            "intent",
            "revision",
            "operation",
            "epoch",
            "origin",
            "native_session",
            "frame",
            "frame_origin",
        ] {
            let fixture = Fixture::new();
            let mut changed = fixture.target.clone();
            match field {
                "principal" => changed.binding.principal = "agent-2".into(),
                "account" => changed.binding.account = "account-2".into(),
                "browser" => changed.binding.browser = "browser-2".into(),
                "tab" => changed.binding.tab = "tab-2".into(),
                "intent" => changed.binding.intent = "task-2".into(),
                "revision" => changed.binding.revision += 1,
                "operation" => changed.binding.operation = "credential-op-8".into(),
                "epoch" => changed.binding.epoch += 1,
                "origin" => changed.binding.origin = "https://other.test".into(),
                "native_session" => changed.native_session = "native-session-2".into(),
                "frame" => changed.frame = "frame-2".into(),
                "frame_origin" => changed.frame_origin = "https://other.test".into(),
                _ => unreachable!(),
            }
            let mut peer = CountingPeer { launches: 0 };
            assert_eq!(
                submit(&fixture, changed, &mut peer),
                Err(lifecycle::Error::Denied),
                "mutated field: {field}"
            );
            assert_eq!(peer.launches, 0);
        }
    }

    #[test]
    fn altered_signed_wire_is_denied_before_host_effect() {
        let fixture = Fixture::new();
        let mut verifier = fixture.verifier(fixture.target.clone());
        let mut decoded = ScopedAdmission::decode(&verifier.wire).unwrap();
        decoded.destination.account_id = "account-2".into();
        verifier.wire = decoded.encode().unwrap();
        let binding = fixture.host_binding();
        assert!(!verifier.verify(&binding, HostAction::Launch));
        let mut peer = CountingPeer { launches: 0 };
        let mut adapter =
            Adapter::with_storage(verifier, fixture.store("forged-wire.sqlite"), 8, 16, 60_000)
                .unwrap();
        assert_eq!(
            adapter.submit(
                Request {
                    version: lifecycle::VERSION.into(),
                    binding: binding.clone()
                },
                &Presence {
                    host_id: binding.host_id,
                    workspace_id: binding.workspace_id,
                    reachability: Reachability::Online,
                    observed_at_ms: 1_000,
                    valid_until_ms: 2_000,
                },
                1_000,
                &mut peer,
            ),
            Err(lifecycle::Error::Denied)
        );
        assert_eq!(peer.launches, 0);
    }

    #[test]
    fn core_revocation_between_host_preflight_and_peer_check_denies_launch() {
        let fixture = Fixture::new();
        let verifier = RevokeAfterFirstCheck {
            inner: fixture.verifier(fixture.target.clone()),
            checks: Cell::new(0),
        };
        let mut peer = CountingPeer { launches: 0 };
        assert_eq!(
            submit_with_verifier(&fixture, verifier, "revocation.sqlite", &mut peer),
            Err(lifecycle::Error::Denied)
        );
        assert_eq!(peer.launches, 0);
    }
}
