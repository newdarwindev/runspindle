# Native Codex credit review

The [API credit FAQ](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions)
describes an organization-specific API benefit. It excludes Codex authenticated
by API key. Signing in to Codex with ChatGPT uses a separate allowance that the
grant cannot increase. Check both terms on the review date. A subscription,
credit offer, API key, rate card, closed issue or local test cannot establish
a spendable balance.

This offline checker implements the [desired intent](../specs/desired-intent.md)
requirement to separate evaluation from authority. It reads a reviewed inventory
on standard input, checks the [native contract](../specs/native-turn-v1.md),
composition lock and status evidence, and prints one JSON record. There is no
provider client, credential input, activation flag or override for this review.
The [synthetic envelope](synthetic-provider-envelope-rehearsal.md) rehearses
request limits separately. Its stub observations never qualify as measurements.

## Run from the repository root

Use Python 3.9 or newer. Only the standard library is needed.

```sh
python3 -I -B tools/native_credit_review.py < tests/fixtures/native-credit-review.json
python3 -B -m unittest discover -s tests -p test_native_credit_review.py -v
python3 -O -B -m unittest discover -s tests -p test_native_credit_review.py -v
```

The first command **returns 78** for a valid deferred review. Invalid evidence
returns 2 with a bounded diagnostic. Neither exit permits spending. The example
uses invented dates, digests and tracker states. Keep the actual inventory,
receipt locks, output and separately verified dated source notes outside Git.

## Scope and evidence

| Reviewed ticket | Work being classified | Offline original |
| --- | --- | --- |
| runspindle#22 | H01 progress from a native turn | runspindle#8 |
| runspindle#23 | H02 recovery of the same native session | runspindle#9 |
| runspindle#24 | H08 telemetry attributable to the native turn | runspindle#15 |
| runspindle#26 | Shared authorization, privacy and aggregate limits | runspindle#2 |
| runspindle#145 | Credential readiness only | None |
| runspindle-core#8 | F03 native orchestration recovery | runspindle-core#3 |
| runspindle-host#4 | F04 native session lifecycle | runspindle-host#2 |

The five native lanes specifically concern API-key Codex. The two administrative
records add no independent workload. Other API applications require their own
review. Keep the state of each original issue distinct from outstanding scope.
A historical scripted peer or an isolated component result cannot qualify
native execution. The checker records the local source digests and rejects
drift in the blocked joint gate, native authority profile or matrix bindings.

The [example](../tests/fixtures/native-credit-review.json) shows the complete
versioned input. Maximum size is 1 MiB of UTF-8. Duplicate JSON keys, extra
input fields, fractional numbers, negatives and boolean counts are invalid.
Limits cover API cost in billionths of a US dollar, calls, retries, tokens and
seconds. All six must be integer zero. Use UTC timestamps with whole seconds
and a final Z. Bind each exact issue URL to its observed state, update time and
SHA-256 of its UTF-8 body. Keep referenced comments with the source inventory.
Both FAQ facts must be checked on the review day. A null observation leaves
eligibility unknown. A contrary observation requires review of the policy.

An authorized reviewer supplies the observations and independently checks
their provenance, dates, grant records and receipt sanitization. The checker
verifies consistency of these records. It cannot authenticate the reviewer,
detect every alias of a receipt, or refresh a source. A synthetic designation
must remain attached through downstream reporting.

## Historical receipts

Use empty arrays when no evaluation occurred. The trace then reads
`no_evaluations`, with null metering and cash. A known evaluation with a
missing receipt is a different case and blocks reconciliation.

For each independently inventoried evaluation, bind a unique `test_id` to
`ticket`, `model` and `workload_sha256` covering the exact locked workload.
Include `estimate_usd_nanos` and the approved `receipt_sha256`, using null
for absent evidence. Each receipt repeats the four binding fields and adds
`authorized` and `sanitized` (both true), `timestamp`, unique `receipt_ref`,
`input_tokens`, `output_tokens`, `metered_usd_nanos` and
`cumulative_usd_nanos`. Omitted or null `cash_charged_usd_nanos` means unknown.
Use ASCII identifiers per the native contract. Hash the reviewed receipt as
sorted, compact, ASCII JSON without a trailing newline. The lock must come
from the independently reviewed inventory. Self-asserted flags supply no
authority.

Use one chronological ledger beginning at zero. Each count is an unsigned
64-bit integer. One nanodollar is USD 0.000000001. Preserve the original
precision and reject values the scale cannot represent. Estimates never fill
missing measurements. A missing, duplicated, unmatched, changed, out-of-order
or cumulatively inconsistent receipt suppresses all measured totals. Account
for one actual test once even when several lanes reference it. There is no
comparison or ranking across evaluations, and a complete historical trace
cannot change this review's zero budget. See the [runtime evaluation
contract](../specs/runtime-v1.md) for separate execution requirements.
