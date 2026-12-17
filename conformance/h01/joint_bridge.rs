//! Test-only Ev2 lost-ack bridge. Include from the disposable Core integration test.
use anyhow::{ensure, Result};
use runspindle_core::{
    durable::digest,
    envelope::Envelope,
    outbox::{DeliveryReceipt, DeliveryRequest, Transport},
};
use runspindle_host::lifecycle as h;

pub fn observe_result<'a>(
    host: &mut h::Adapter<impl h::Verifier>,
    binding: &h::Binding,
    frame: (h::Event, &'a [u8]),
    expected_digest: &str,
    now: u64,
) -> Result<&'a [u8]> {
    let (event, result) = frame;
    ensure!(digest(result) == expected_digest);
    let old = host.snapshot(binding).map_err(|e| anyhow::anyhow!("{e:?}"))?;
    ensure!(old.binding == *binding);
    ensure!(old.execution == h::Execution::Acknowledged && old.last_sequence == 3);
    ensure!(old.native_session_id.is_some() && !result.is_empty());
    ensure!(event.kind == h::EventKind::Terminal(h::Terminal::Completed));
    ensure!(event.observation.sequence == 4);
    let seen = host.event(binding, event, now).map_err(|e| anyhow::anyhow!("{e:?}"))?;
    ensure!(seen.binding == *binding && seen.native_session_id == old.native_session_id);
    ensure!(seen.last_sequence == 4 && seen.execution == h::Execution::Terminal(h::Terminal::Completed));
    ensure!(host.snapshot(binding).ok().as_ref() == Some(&seen));
    Ok(result)
}

pub struct JournalBridge<S, L> {
    pub send_once: S,
    pub lookup_confirmed: L,
}

impl<S, L> Transport for JournalBridge<S, L>
where
    S: FnMut(&[u8], &[u8]) -> Result<()>,
    L: FnMut(&[u8]) -> Result<Option<String>>,
{
    fn send(&mut self, r: &DeliveryRequest, bytes: &[u8]) -> Result<Option<DeliveryReceipt>> {
        ensure!(digest(bytes) == r.accepted.artifact().sha256);
        let raw = Envelope::delivery("synthetic-ev2".into(), r)?.encode()?;
        (self.send_once)(&raw, bytes)?;
        Ok(None)
    }

    fn lookup(&mut self, r: &DeliveryRequest) -> Result<Vec<DeliveryReceipt>> {
        let raw = Envelope::delivery("synthetic-ev2".into(), r)?.encode()?;
        let id = (self.lookup_confirmed)(&raw)?;
        Ok(id.into_iter().map(|receipt_id| DeliveryReceipt {
            request: r.clone(),
            receipt_id,
        }).collect())
    }
}
