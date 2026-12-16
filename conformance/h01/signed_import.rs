// Offline, distinct signed synthetic identity. No workflow, Host or provider.
use runspindle_core::{
    intent::{digest, IntentBatch},
    intent_runtime::{workflow_id, IntentState},
};

const NORMAL: &[u8] = include_bytes!("signed_h01/normal.json");
const OPTIMIZED: &[u8] = include_bytes!("signed_h01/optimized.json");
const EXPORT: &str = "8a224487af218b5e54732b5e8dd5c567fa988f4c739684142be75b76e7a23d27";
const TASK: &str = "tether-task:4f63c275f2cf196a18a33f5ece3f7b5ac0ceeda03ccb5195b2d0b66d94af3592";
const WORKFLOW: &str = "intent-a93061ea0f4bd2ab1c3683ac52fa9b54045838dc0342796ddfd3930cb5f76d9e";

#[test]
fn signed_h01_import_and_replay() -> anyhow::Result<()> {
    assert_eq!(NORMAL.len(), 3036);
    assert_eq!(digest(NORMAL), EXPORT);
    assert_eq!(NORMAL, OPTIMIZED);
    let batch = IntentBatch::decode(NORMAL)?;
    assert_eq!(batch.encode()?.as_slice(), NORMAL);
    let mut state = IntentState::default();
    assert_eq!(state.install_batch(batch.clone(), false), "admitted");
    assert_eq!(state.history, batch.intents);
    assert_eq!((state.history.len(), state.deliveries.len()), (2, 2));
    for (i, intent) in state.history.iter().enumerate() {
        let binding = intent.admission()?.binding;
        assert_eq!(intent.event.event_id, ["EvSYNTHETIC1", "EvEDIT2"][i]);
        assert_eq!(intent.event.source.task_id()?, TASK);
        assert_eq!(binding.task_id, TASK);
        assert_eq!(binding.revision, i as u64 + 1);
        assert_eq!(binding.operation_id, ["op-1", "op-2"][i]);
        assert_eq!(
            intent.scoped.destination.delivery_operation_id,
            ["delivery-1", "delivery-2"][i]
        );
        assert_eq!(workflow_id(intent)?, WORKFLOW);
        assert_eq!(
            state.deliveries[&intent.event.event_id],
            digest(&intent.encode()?)
        );
    }
    assert_eq!(
        state.pending.as_deref().map(str::as_bytes),
        Some(state.history[1].encode()?.as_slice())
    );
    assert_eq!(state.superseded_without_execution, vec![1]);
    assert!(!state.tombstone && state.terminal_revision.is_none());

    let before = serde_json::to_vec(&state)?;
    let replay = IntentBatch::decode(OPTIMIZED)?;
    assert_eq!(state.install_batch(replay, false), "duplicate");
    assert_eq!(serde_json::to_vec(&state)?, before);

    let mut prefix = batch;
    prefix.intents.truncate(1);
    let stale = IntentBatch::decode(&prefix.encode()?)?;
    assert_eq!(state.install_batch(stale, false), "stale");
    assert_eq!(serde_json::to_vec(&state)?, before);
    Ok(())
}
