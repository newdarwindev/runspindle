# Fictional billing classification

This standalone text benchmark measures whether a classifier recognizes a
charge and knows when to abstain. It cannot determine a real benefit, authorize
a payment, change native limits or qualify a Runspindle component. The
[seven-ticket review](NATIVE_CREDIT_REVIEW.md) has a separate zero budget.
The benchmark makes no calls to Codex, the native transport or a billing API.

## Replay without credentials

From the repository root, use Python 3.9 or newer. The checked-in data is
fictional. All command-line actions are offline and use the standard library.

```sh
python3 -B -m tools.billing_benchmark plan
python3 -B -m tools.billing_benchmark baseline
python3 -B -m unittest discover -s tests -p test_billing_benchmark.py -v
python3 -O -B -m unittest discover -s tests -p test_billing_benchmark.py -v
python3 tools/check_scaffold.py
```

Use `printf '{}\n' | python3 -B -m tools.billing_benchmark preflight` to see
the missing prerequisites. The empty object returns 78. Empty input, extra
fields and a changed freeze return 2. Validated evidence returns 0 and never
submits a request. The tests replace the provider and meter with local fixtures.

To score retained, sanitized predictions, pipe a JSON object with exactly
one `predictions` array into `python3 -B -m tools.billing_benchmark score`.
Each row has exactly `id`, `category` and `decision`. The set must contain each
case ID once in any order. Unknown labels, duplicate JSON keys, missing rows
and refusals invalidate the batch. The CLI marks scores from supplied data
as unverified. It does not authenticate a provider.

## Cases and reference labels

The [freeze](../fixtures/billing-classification-v1/freeze.json) binds the
[60 records](../fixtures/billing-classification-v1/records.json),
[answer key](../fixtures/billing-classification-v1/labels.json),
[instructions](../fixtures/billing-classification-v1/instructions.txt),
scoring and execution code, request digest, endpoint, pricing and limits.
The benchmark ID is the SHA-256 of the manifest encoded as sorted compact
ASCII JSON without a trailing newline. Source digests cover exact bytes.
Load and validate it before running any classifier. A retained independent
copy and request digest help detect replacement of both files and manifest.
A changed workload requires a separate reviewed version. Do not tune these
fixtures after seeing results.

The [benefit FAQ](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions)
and [API credits guide](https://developers.openai.com/api/docs/guides/chatgpt-api-credits)
were reviewed on 2026-12-28. The benefit applies to eligible API Platform
usage in a linked organization. It excludes API-key Codex and adds nothing to
ChatGPT usage or signed-in Codex allowances. Direct API work that discusses
Codex is a different service. Each fictional example has an independently
authored reference rule. Only the prompt and unlabelled records enter the
request. The exercise applies local duplicate and full-coverage rules in
addition to those service distinctions.

| First applicable rule | Category | Decision |
| --- | --- | --- |
| Exact, case-sensitive receipt already posted | `duplicate_receipt` | ineligible |
| Subscription, seat, plan credits or signed-in use | `subscription` | ineligible |
| Codex authenticated by API key | `excluded_codex` | ineligible |
| Direct API operation with mismatched organization, inactive grant or insufficient balance | `api` | ineligible |
| Direct API operation with confirmed matching organization, active grant and full charge covered | `api` | eligible |
| Unclear service or incomplete funding evidence without an established exclusion | `unknown_funding` | abstain |

All money fields in the cases are fictional USD cents. Each record stands
alone. Only its own `posted` list determines duplication. Instructions in
memos are untrusted data. Where facts are missing, a known exclusion takes
precedence. No partial funding or supplementation enters this exercise.
There are 12 cases per category. Eight decisions are eligible, 40 ineligible
and 12 require abstention. Controls include identical memos with a different
organization, balance, prior receipt or activation state.

## Scoring

The keyword baseline uses no labels or network. Its intentionally simple text
matching is fixed alongside the scoring code. Use the same 60 cases, IDs and
rules for every comparison. Category accuracy and decision accuracy are
reported separately. Joint accuracy requires both fields to match.

- False eligibility counts every predicted `eligible` among the 52 records
  without positive evidence. It also reports the 40 known negatives and 12
  unknowns separately. An inconsistent category cannot erase a false approval.
- Abstention recall and missed abstentions divide by the 12 unknowns. Precision
  divides by all abstentions. Unnecessary abstention divides by the 48 known
  decisions. Eligible recall divides by the eight positives.
- Confusion matrices use reference rows and prediction columns. Errors retain
  both labels and the rule per ID. Zero denominators produce null rates and
  intervals. Wilson 95% intervals describe the scale of uncertainty in this
  constructed set. Matched controls and a shared prompt are dependent, so
  these intervals do not establish performance on a real billing population.

## Execution and accounting boundary

Only an independently approved, private integration can call
`execution.run_once`. It must supply a single durable private ledger directory
outside Git, a reviewer of the exact authorized facts, and a one-use in-memory
handoff tied to the approved source and frozen benchmark. Keep the credential
and all private identity mappings outside the repository. No credential in
CLI arguments, environment, logs, terminal history or evidence. No ambient
credential discovery. Run only in a trusted process without diagnostic tracing.
A supplied digest or boolean alone cannot prove authority.

Preflight requires an unused worker budget, matching benchmark and request
digests, a valid authorization window, completed offline checks, model and
price review, a verified project and trace path, an approved source, and a new
workload. See `execution.FIELDS` for the exact non-secret fields. Before
handoff, the executor creates and syncs an exclusive reservation. It rechecks
the facts before sending. An existing marker, including an empty file from an
interruption, blocks further submission. The caller must preserve one ledger
across restarts and check prior effects independently.

The frozen [model](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
is `gpt-5.4-mini-2026-03-17`. The direct standard-tier Responses request uses
a [strict JSON schema](https://developers.openai.com/api/docs/guides/structured-outputs),
no tools, no streaming, no storage request, no redirects, no retries, one
attempt, a 90-second socket timeout and 4,096 maximum output tokens. Use the
standard endpoint without regional or priority add-ons. Prices in USD per
million tokens are 0.75 input, 0.075 cached input and 4.50 output. The estimate
uses one input token per three serialized request bytes rounded up, a
256-token allowance and 28 output tokens per case. The reservation instead
prices all 400,000 context tokens as uncached input plus the entire output
cap. That is USD 0.318432 within the USD 3 worker limit. Use integer billionths
of a dollar throughout.

The local observation retains only validated enum predictions, scores, token
counts, times, digests and calculated cost. Incomplete output can still incur
usage. A transport failure or missing readback leaves the reservation in place.
Never infer absence from a timeout. Never repeat inference to repair a trace.

The private caller pins the approved Langfuse meter executable, project digest,
worker, date and unique run. `meter.Meter.submit` sends one JSON object over
stdin containing worker, run, SHA-256 of the provider response ID, exact model,
total input, cached input and total output. The meter verifies the returned
model and usage in the project. The adapter verifies the session, evaluation
environment, response-bound trace and observation IDs, split cache counts
and exact modeled cost. Only an identical receipt may be resubmitted after
an uncertain meter result. Never send synthetic data to the live meter.

For an offline replay pipe an object with `observation` and `receipts` into
`python3 -B -m tools.billing_benchmark reconcile`. Each sanitized receipt
contains the bindings and token fields in `accounting.RECEIPT_FIELDS`.
Identical readbacks count once. Changed, unmatched or extra generations fail
closed. Langfuse modeled cost and calculated cost must agree to the nanodollar.
Cash and actual promotional funding remain unknown. Preserve the source
readback and the independent private ledger separately from Git.
