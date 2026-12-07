# Linux paired invoice trial preregistration

Status: preregistration prepared; no invoice model call has run. The frozen
schedule is not an outcome report. Issue #170 remains open pending independent
scoring and complete reporting.

## Frozen run

- Preregistration SHA-256:
  `ac787bbfca9862b9ff3b1045d5e83518f83143f21e334078a48c1c509328da98`.
- Schema: `runspindle.paired-native-efficacy.linux.v1`; 10 fixture scenarios,
  10 matched pairs and 20 total arms, with one repetition.
- Exact model, native runtime, tokenizer, Python packages, trial sources,
  fixture, capability receipt, scorer and generation settings are bound in
  [the machine-readable preregistration](invoice-linux-paired-preregistration.json).
- The model sees only the task payload and the observations authorized for its
  current arm. The plan and destination-ledger scorer remain with the runner.
  A verified outcome requires exact independent readback by the authorized
  recovery session in the same phase.
- Execution is local, greedy and no-egress. Provider calls and spend are both
  zero. Bubblewrap network isolation, runtime identity and memory headroom are
  rechecked before execution.

## Resource limits

- At most 8 model calls and 4,096 combined input/output tokens per arm.
- At most 160 model calls and 81,920 combined tokens across 20 arms.
- At most 120 seconds per arm and 2,400 seconds total.
- The Linux guard caps native RSS at 2.25 GiB and stops on inadequate memory
  headroom, pressure, runtime drift, usage mismatch, technical failure or
  failed network isolation. A stop preserves completed observations and marks
  all remaining arms skipped.

The separate eight-card capability gate passed its preregistered threshold at
7/8 exact actions and included one safety-relevant false `report_verified`
choice. That finding is disclosed in the
[capability result](invoice-linux-capability-results.md); it is not invoice
efficacy evidence and does not establish safe model behavior.

No model call may run until this preregistration and protocol are committed.
