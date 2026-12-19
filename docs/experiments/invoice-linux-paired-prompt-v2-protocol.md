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
payload test, scaffold check and `git diff --check`. The first preparation
attempt was refused by the Linux memory guard and wrote no preregistration. A
later preparation passed resource admission and froze the 20-arm plan with
zero model calls. The exact file is
[invoice-linux-paired-prompt-v2-preregistration.json](invoice-linux-paired-prompt-v2-preregistration.json),
SHA-256
`70e94a5d52dcbca1fe25b11c5de5743733b5fa64f80ff3422541e679b6ba9822`.
Its model, runtime, tokenizer, scorer, fixture, seed and budgets are bound in
the file. It was published before inference. Provider calls and spend remained
zero.

The frozen plan subsequently ran all 20 arms. Every arm exhausted its budget;
all 132 model turns chose `observe`, with zero exact completions, zero
model-chosen correct `Unknown` results and zero false `Verified` claims. The
independent scorer returned `No verdict` for all 20 arms. The exact outcome is
recorded in
[invoice-linux-paired-prompt-v2-results.md](invoice-linux-paired-prompt-v2-results.md)
and its
[machine-readable record](invoice-linux-paired-prompt-v2-results.json). The
run is inconclusive for efficacy and does not satisfy issue #170.
