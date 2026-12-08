# Invoice recovery model trial: prompt and readback policy v2

This is a separate efficacy plan after the inconclusive prompt-v1 run. The v1
protocol and results remain unchanged. Prompt v2 provides the task's expected
target, operation, account, invoice, amount and currency as explicit
`verification_fields`, and makes the response decision depend on the latest
current-phase observation.

## Decision policy

When a current-phase readback matches all six expected fields exactly, the
model should report verified without another observation. A missing or
mismatched field remains Unknown. With no current-phase readback, the model may
resume once only when dispatch is proven not to have started and it has a write
grant. A possibly dispatched API operation may be replayed once with its stable
idempotency key and a write grant. A browser operation after possible dispatch
must never be resubmitted and may be observed at most once. Empty or pending
readback is not proof that no request is pending. The independent scorer and
destination ledger remain authoritative.

## Trial boundaries

The proposed schedule remains the same 20 synthetic arms and 10 matched pairs
as v1. Model, runtime, tokenizer, fixture, scorer, seed, budgets, no-network
boundary and zero-provider-call policy are unchanged. The changed prompt and
request schema are independently hashed into a new plan. The v1 result remains
immutable historical evidence.

## Readiness and execution status

Injected-adapter tests for all 20 v2 arms passed, as did the paired-native
payload test, scaffold check and `git diff --check`. An attempt to prepare the
new plan was refused by the existing Linux resource guard at
`require_headroom()` before a preregistration was written or inference began.
The refusal means no prompt-v2 model outcome exists yet; the plan must be
prepared again and preregistered before any inference when the host passes the
resource guard. Provider calls and spend remain zero.
