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
No new model preregistration or inference has been produced. The prepare attempt
that reached resource admission was refused by the existing Linux guard: it reported
12,943,351,808 bytes available, memory PSI `some=0.10%` and `full=0.10%`, and
566,370,304 bytes free swap. The guard requires `full=0` before admission. The
rejection occurred before any model generation; the earlier incomplete run and
its evidence are unchanged.
