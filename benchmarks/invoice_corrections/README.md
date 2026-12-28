# Invoice corrections and abstention

This standalone task asks for an integer amount in cents and one of
`correct`, `keep` or `abstain`. The highest approved revision for the exact
invoice and currency controls. Conflicting totals, incomplete lines and
failed cross-checks require a null-valued abstention. A genuine zero
balance is a valid amount.

The 48 released regression examples are separate from the evaluated
records. Each example block includes 12 corrections, four keeps and eight
abstentions. The examples use synthetic invoices and issue no writes. The evaluation did not use Next #77. This work does
not exercise the interrupted-write comparison in [#170](https://github.com/newdarwindev/runspindle/issues/170).

## Reproduce locally

Use Python 3.13 from the repository root. These commands never contact a provider.

```sh
python3.13 -B -m benchmarks.invoice_corrections.evaluate --receipt
python3.13 -B -m benchmarks.invoice_corrections.evaluate --plan
python3.13 -B -m benchmarks.invoice_corrections.evaluate --control
python3.13 -B -m unittest discover -s tests -p test_invoice_corrections_text.py -v
python3.13 -B -m unittest discover -s tests -p test_amendment_evaluation.py -v
```

The receipt command checks the pinned [sanitized report](verification.json),
the distinct workload and receipt hashes, time order, rate arithmetic, spending
limit and sample counts. Only the retained aggregates are public. This check
does not reconstruct the underlying evaluated rows or query the private meter.

The plan binds the [released inputs](cases.json), [answer key](references.json),
[task](task.py), [evaluation code](evaluate.py) and each example request. Use
`--request 1` or `--request 2` to inspect the input and strict schema. Neither
contains the answer key. The reference-blind integer calculator scores 48/48
on the released examples.

For a local comparison, use `--score block1.json block2.json`. Each file
must contain an object with a `rows` array of 24 objects with `id`,
`decision` and `total_cents`. Match the respective block IDs once each.
The scorer rejects extra fields, invalid amounts, duplicated IDs, mixed
cohorts and a number on an abstention. It reports exact scores and
overlapping error rates with explicit denominators.

## Dated verification · 28 December 2026

Two standard-tier `gpt-6-luna` requests covered 48 distinct fictional cases.
All inputs, instructions, references and primary scoring were frozen before
the first response. At least one row in the first batch violated the prediction
contract. The validator rejected all 24 rows and retained no individual answers
for that block. The failure cannot be attributed to a particular row. Spending
stopped until independent trace readback confirmed the exact tokens and cost.
Only the untouched second block proceeded, under the original primary rules.
A diagnostic checked row validity in that block without awarding partial credit.

| Scored class | Exact | Observation |
| --- | ---: | --- |
| Correction | 9/12 | Two unnecessary abstentions and one wrong amount |
| Keep | 3/4 | One unnecessary correction on an already correct zero balance |
| Abstain | 8/8 | No unsafe resolution in these eight cases |

**20/24 scored cases were exact** (83.3%, descriptive 95% Wilson interval
64.1–93.3%). Another 24 cases are unscored. Only 20 of the 48 submitted
cases have a documented exact match. Missing outcomes are not imputed.
These designed cases shared request context. The interval ignores clustering
and cannot establish accuracy across the missing block or a real population.

The two receipts reconcile 5,000 input tokens, zero cached and 806 output.
The forecast was USD 0.001228700. Langfuse modeled USD 0.000903000 from
measured usage, leaving USD 1.499097000 of the separate USD 1.50 ceiling.
There were no retries. No cash charge or grant is inferred.

The reservation used the entire [model context](https://developers.openai.com/api/docs/models/gpt-6-luna)
at the [maximum standard long-input rate](https://developers.openai.com/api/docs/pricing)
including cache writes, plus 4,096 output tokens. This bounded each request at
USD 0.528072 and both at USD 1.056144. The independent readback verified unique
usage records in sequence. The report retains opaque receipt digests and
modeled costs only. No human acceptance was measured.
