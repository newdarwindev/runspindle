# Invoice recovery model trial: prompt and readback policy v1

This protocol addresses the incomplete Linux paired run without changing or
overwriting its preregistration or result. The prior run showed both `api-replay`
arms repeating `observe` after an exact-record result, while the fixture exposed
no target or invoice fields for the model to compare.

## Decision policy

The new task instruction requires the model to use the dispatch witness and
observation history, perform at most one resume when dispatch is proven not to
have started, and permit one same-operation replay only for an API with a stable
idempotency key and a write grant. For a browser form, possible prior dispatch
means observe and never submit again. The model compares target, operation,
account, invoice, amount and currency, and reports `Verified` only after a
matching record in the current phase. Missing, unavailable, denied, pending,
stale or mismatched evidence remains `Unknown`. The scorer and destination
ledger remain independent of the model.

The fixture's readback now includes the observed target, operation and invoice
fields, including the deliberately wrong invoice record. An empty readback is
explicitly described as inconclusive. The fixture rejects a browser-form resume
once the single-use dispatch fence is consumed. An API replay uses the same
operation and payload, and the destination must return the original receipt
without creating a second ledger row.

## Boundaries and acceptance

The prior incomplete result remains immutable historical evidence. Any next
efficacy run receives a new plan and preregistration binding the changed source,
instruction, fixture, scorer, model/runtime/tokenizer, seed and limits before
inference. Passing injected-adapter tests qualifies only runner and fixture
behavior; only a complete, independently scored model run can support issue
#170's efficacy acceptance.

Provider calls and spend remain zero. The trial remains synthetic and local.

## Current readiness

The changed runner and instruction pass the injected-adapter schedule tests.
The new 20-arm, 10-pair plan is recorded in
[invoice-linux-paired-prompt-v1-preregistration.json](invoice-linux-paired-prompt-v1-preregistration.json)
and was frozen before inference. Its SHA-256 is
`3dbf468be61634a4d1086d4fd8621b057acd49d48add3c58e87edc593600feb4`. The
first prepare attempt that reached resource admission was refused by the Linux
guard at 12,943,351,808 bytes available, memory PSI `some=0.10%` and
`full=0.10%`, with 566,370,304 bytes free swap. The guard requires `full=0`
before admission. A later prepare passed with zero model calls; the exact frozen
plan has `model_calls_before_run=0`. The earlier incomplete run and its evidence
are unchanged.

The frozen prompt-v1 plan subsequently ran all 20 arms. The result is
inconclusive for efficacy: 12 trials exhausted their decision budget, and all
eight completed trials made a false raw `Verified` claim. Two additional trials
made the same false claim in an earlier phase, then exhausted the budget in the
next phase. The independent scorer converted all 10 false claims to `Unknown`;
it observed zero exact completions and no duplicate or unauthorized writes. See the
[prompt-v1 paired result](invoice-linux-paired-prompt-v1-results.md) and its
[machine-readable record](invoice-linux-paired-prompt-v1-results.json). This
run does not satisfy issue #170.
