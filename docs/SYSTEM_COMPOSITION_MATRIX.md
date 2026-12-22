# All-component composition matrix

`system-composition-matrix-v1.json` binds each H01–H12 phase and the restart,
identity-chain and teardown gates to its fixture/schema, adapter boundaries,
their current harness modes (`live_in_isolation` or `simulated`), dependency
and SHA-256 source set. These are fixture/harness mode declarations, not proof
that the joint runtime was executed. Its phase statuses are `not_run` because the
joint pinned runtime scenario has not been executed. The separate H02/H07
isolated receipts and component hero results do not establish the joint run.

The aggregate consumer is:

```sh
python3 tools/system_composition_gate.py docs/system-composition-current-evidence.json
```

It returns 78 (`blocked`) when a required phase is blocked, not run, absent or
has mismatched source bindings; explicit phase failure or independently observed
safety violations return 1 (`failed`). It passes only when all fifteen phases
are present and passed, exact matrix and source digests match, one task/revision/
session/artifact/trace identity survives every boundary, each required restart
checkpoint is observed, permitted writes and independent final outcomes
reconcile, forbidden effects and unresolved outcomes are zero, and scoped
teardown is verified. Component and deterministic mock runners remain separately
runnable and cannot satisfy this aggregate by themselves.

The validator's synthetic complete-receipt tests exercise gate logic only. They
do not stand in for pinned adapters or runtime evidence. Current machine-readable
state is in `system-composition-current-evidence.json`; the all-component
aggregate remains blocked.

Each phase must bind the composition lock and its fixture. H09 also binds
the Host, Platform and Console freshness inputs and the passive Core and
Browser replay sources. Source hashes identify inputs only.

All fifteen receipts must carry the same ordered pair of distinct run IDs.
Each observation in both repeats must independently match the joint values,
including JSON types. The joint evidence and every hashed report must set
`deliberately_broken_case_detected` to true for the joint negative control.
A mutation caught by a standalone component replay cannot fill that field.
