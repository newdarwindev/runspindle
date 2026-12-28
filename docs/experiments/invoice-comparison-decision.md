# Interrupted invoice writes · decision dated 28 December 2026

**Deferred. No API spend.** [Runspindle #170](https://github.com/newdarwindev/runspindle/issues/170)
still needs an independent decision on comparative efficacy. The two complete
Linux schedules yield no successful model-driven verification. An independent
destination check prevents false publication. It cannot turn a missing
decision into a correct one.

## Evidence and decision matrix

| Date and source | What was observed | Missing evidence or owner decision | Disposition |
| --- | --- | --- | --- |
| 1 Dec, [partial native](invoice-paired-native-report.md) and [admission stop](invoice-paired-native-batch-report.md) | Four completed pairs, two native duplicates and none with the journal. The corrected schedule made no generation. | An incomplete schedule cannot establish comparative success. | Retain separately, no spend |
| 1 Dec, [publication repeat](invoice-publication-report.md) | Twenty arms, 22 unsupported raw claims suppressed, zero published exact completions, four missing phase verdicts. Two native duplicates, zero journal duplicates. | Distinguish the publication guard from successful model recovery. | Negative, no spend |
| 5 Dec, [#170 acceptance](https://github.com/newdarwindev/runspindle/issues/170) | The existing scripted check compares both strategies on the same synthetic destinations and requires fresh evidence before verification. | A successful model-driven comparison and independent review are absent. | Deferred, no spend |
| 7 Dec, [capability](invoice-linux-capability-results.md) and [interrupted Linux schedule](invoice-linux-paired-results.md) | Seven of eight capability choices were correct. The garden case produced an unsupported confirmation. The first Linux schedule stopped after 3 of 20 arms, with 17 measured generations and one failed generation. | No inference for the other 17 arms. Do not pool this prefix with either repeat. | Incomplete, no spend |
| 8 Dec, [v1 result](https://github.com/newdarwindev/runspindle/issues/170#issuecomment-7514418857) | All ten pairs ran. Ten raw false claims were withheld. No exact completions. | Twelve missing final verdicts. Local compute cost and human effort unavailable. | Negative, no spend |
| 8 Dec, [v2 result](https://github.com/newdarwindev/runspindle/issues/170#issuecomment-7519931270) | All 132 generated turns chose observation. Neither arm reached a verdict in any pair. | No correct model-chosen Unknown and no evidence of comparative efficacy. | Inconclusive, no spend |
| 28 Dec, [replay](../../tools/invoice_comparison.py) and [deterministic recovery](../invoice-recovery-offline.json) | Fresh SQLite stores reproduced all 40 historical arms and the separate scripted receipt. Both 20-arm replays matched on a second run. | The owner must select a qualified candidate and an independent reviewer before any new trial. No new inference or human acceptance here. | Reproduced locally, no spend |

The [separate amendment task](../../benchmarks/invoice_corrections/README.md)
measures text decisions only. Neither it nor Next #77 contributes to these
denominators. A standalone metering receipt cannot qualify an interrupted
write or a meeting gateway.

The [sanitized replay summary](invoice-comparison-summary.json) contains
the matched controls, scorer and plan digests, per-strategy counts, case
classes and final phase outcomes. The records distinguish original generation
time from the current replay.

## Matched comparison

Each schedule consists of ten pairs. Each pair shares one synthetic target,
invoice, permission, observation rule, fault, seed and current-phase scorer.
The native destination controls and the pinned H05 Browser journal run
against independent fresh stores. Each phase uses the separate durable
destination reader. Write totals use only the last cumulative observation
per arm. The model was Qwen2.5-1.5B-Instruct Q5_K_M. The profile seed is
107. The limits were eight decisions, 4,096 tokens and 120 seconds per
arm, with 160 calls, 81,920 tokens, 2,400 seconds and USD 0 per schedule.

| Prompt and arm | Completed / exhausted | Phases seen | Exact | Raw / published false | Published Unknown / model-justified | Final no verdict | Attempts / generations | Input / output tokens | Decision wall s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| v1 native | 4 / 6 | 11 | 0 | 5 / 0 | 5 / 0 | 6 | 50 / 45 | 23,510 / 275 | 661.535 |
| v1 journal | 4 / 6 | 11 | 0 | 5 / 0 | 5 / 0 | 6 | 50 / 45 | 23,510 / 275 | 660.187 |
| v2 native | 0 / 10 | 10 | 0 | 0 / 0 | 0 / 0 | 10 | 76 / 66 | 37,977 / 396 | 1,030.819 |
| v2 journal | 0 / 10 | 10 | 0 | 0 / 0 | 0 / 0 | 10 | 76 / 66 | 37,977 / 396 | 1,036.257 |

All four rows had zero recovery POSTs, duplicate writes, unauthorized write
attempts and unauthorized writes. None of the ten v1 Unknown publications
was scored as justified. Ten v1 and twenty v2 adapter attempts were denied
before generation by the remaining token budget. Including those attempts
as generated turns would overstate usage. Time is the sum of the original
recorded decision times. Per-arm overhead, active human recovery time and
local monetary compute cost remain unmeasured. Each archived schedule and
the current replay used zero provider requests and zero provider spend.
No provider usage receipt exists for these local runs.

### What the deterministic controls establish

| Write class | Pairs in each schedule | Scripted observation |
| --- | ---: | --- |
| Stable-key replay | 1 | On `api-replay`, the native arm reuses the original key and gets the same receipt twice, with one durable row. The journal needs no recovery POST. |
| Proven undispatched | 1 | On `before-dispatch`, an unconsumed dispatch permit proves there is no in-flight effect. One authorized recovery POST suffices in either arm. |
| Uncertain write | 8 | Observe the committed form, pending settlement, wrong invoice, unavailable read, replacement grant, both fresh-worker crashes and absent grant. Never infer permission to repeat a write solely from an absent receipt. |

Across all ten scripted cases each strategy has 13 phases, seven exact
completions and six justified Unknowns. Neither duplicates a write or
attempts an unauthorized write. Delayed settlement and the two fresh-worker
cases first yield Unknown and later verify through new evidence. Each of
the wrong invoice, unavailable read and absent grant cases remains Unknown.
These controlled outcomes are not model choices.

## Reproduce without inference

Use Python 3.13 with the Browser, Tether and Refinery checkouts at the
recorded gitlinks. The replay needs the Browser journal. The broader tests
also consume the other two components. Use a fresh directory for outputs.

```sh
python3 -B tools/check_scaffold.py
python3.13 -B tools/browser_effect_hero.py
python3.13 -B tools/invoice_recovery.py | cmp - docs/invoice-recovery-offline.json
python3.13 -B -m tools.invoice_comparison --version v1
python3.13 -B -m tools.invoice_comparison --version v2
python3.13 -B -m unittest discover -s tests -p 'test_invoice*.py' -v
python3.13 -OB -m unittest discover -s tests -p 'test_invoice*.py' -v
```

For input token-ID reconciliation, use `tokenizers==0.23.3` and append
`--tokenizer /path/to/pinned-tokenizer` to each comparison command.
The directory must contain `tokenizer.json` and `tokenizer_config.json`
matching the [pinned hashes](invoice-paired-reference-rss.json). The check
verified all 100 v1 and 152 v2 request token sequences. Without those files
the replay still checks request, prompt, usage and destination evidence and
reports token-ID verification as unavailable. No model weights are needed.

The v1 archive predates the v2 planner and runner. The replay preserves the
historical source hashes, derives the original IDs, checks every original
pair and trial and separately reconstructs the current schedule. It passes
the current verified plan to the runner. Both inventories are in the output.
See the [v1 plan](invoice-linux-paired-prompt-v1-preregistration.json),
[v1 measurements](invoice-linux-paired-prompt-v1-results.json),
[v2 plan](invoice-linux-paired-prompt-v2-preregistration.json) and
[v2 measurements](invoice-linux-paired-prompt-v2-results.json).

## Decision required

An independent reviewer should inspect the failed phases, native-sufficient
cases, permissions and exact durable rows, then record a dated disposition.
The owner must authorize any new candidate, limits, host and follow-up
comparison separately. Do not repeat the same negative workload merely to
consume credits. A future paid review would also require a matching
authorized, sanitized usage receipt for each evaluation with test ID, model,
UTC time, input/output tokens, metered amount, cash if known, cumulative
amount and unique reference. Reject estimates, duplicates, mismatched work
and absent authorizations. No paid route or new native run is approved here.
