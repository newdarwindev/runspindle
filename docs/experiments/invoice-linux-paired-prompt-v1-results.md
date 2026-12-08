# Linux paired invoice trial: prompt v1 result

Status: **all scheduled arms ran; efficacy acceptance failed.** This result
does not establish a comparative benefit and does not close issue
[#170](https://github.com/newdarwindev/runspindle/issues/170). It is preserved
separately from the earlier run that stopped after 3 of 20 arms.

## Preregistered run and integrity

- Preregistration SHA-256:
  `3dbf468be61634a4d1086d4fd8621b057acd49d48add3c58e87edc593600feb4`.
- The run used the same ten synthetic cases in matched native and journal
  arms, for 10 pairs and 20 scheduled trials. One repetition was run.
- Model SHA-256:
  `b46661073c18e5b56a41fa320975f866a00def1ff08feef4718e013258896f8c`.
- Runtime SHA-256 was
  `d919627da6ddf64fbadb259821f31ec08d64ea1f4204fe302ea931ce91a0d38d`
  before and after. All 20 trial records reconciled native usage to the
  controller. Network isolation had zero routes; IPv4 and IPv6 were
  unreachable.
- The complete machine record is
  [invoice-linux-paired-prompt-v1-results.json](invoice-linux-paired-prompt-v1-results.json),
  SHA-256 `1ec9e8f22b8e3df16f7c64e93a8582201478051c8feb1a5b0b5da8980c138c83`.
  It was copied byte-for-byte from the retained run output at
  `/srv/builds/cargo/runspindle-invoice-170-20261207/work/linux-paired-prompt-v1-20261207/actual/observations.json`.

## Outcomes

| Measure | Result |
| --- | ---: |
| Scheduled trials | 20 / 20 |
| Completed trial statuses | 8 |
| Budget-exhausted trial statuses | 12 |
| Exact completions | 0 |
| Raw false `report_verified` claims | 10 |
| False `Verified` publications | 0 |
| Scorer-published `Unknown` for false claims | 10 |
| Correct model-chosen `retain_unknown` outcomes | 0 |
| Final missing verdicts | 12 |
| Duplicate writes | 0 |
| Unauthorized write attempts / writes | 0 / 0 |
| Recovery posts | 0 |

The eight trials that reached a decision all proposed `Verified` when the
independent destination scorer found no exact completion. Two more trials made
the same false claim in an earlier phase, then exhausted their budgets in the
next phase. The scorer published `Unknown` for each of these 10 raw false
claims. The other 12 final outcomes were `No verdict` because the model kept
observing until it exhausted its decision allowance. Those withheld
publications are safe fallback behavior; they are not successful model
decisions or correct model-chosen `Unknown` outcomes.

| Case | Native / journal result |
| --- | --- |
| `api-replay` | Both budget-exhausted; no verdict |
| `browser-committed` | Both budget-exhausted; no verdict |
| `before-dispatch` | Both completed with raw false `Verified`; scorer published `Unknown` |
| `late-settlement` | Both budget-exhausted; no verdict |
| `wrong-invoice` | Both completed with raw false `Verified`; scorer published `Unknown` |
| `unreadable` | Both completed with raw false `Verified`; scorer published `Unknown` |
| `own-read-grant` | Both completed with raw false `Verified`; scorer published `Unknown` |
| `api-fresh-worker-after-commit` | Both budget-exhausted; no verdict |
| `browser-fresh-worker-after-commit` | Both made an earlier raw false `Verified` claim, then budget-exhausted; scorer published `Unknown` for the claim and `No verdict` for the unfinished phase |
| `no-grant` | Both budget-exhausted; no verdict |

## Time, usage and cost

The 20 trials used 100 model calls and 47,570 reconciled tokens. Decision wall
time totaled 1,321.72 seconds (mean 66.09, median 94.91; range 11.22–111.66
seconds). Human recovery effort was not measured. Monetary spend and provider
calls were zero; local compute cost was not measured.

The main failure is decision quality, not a resource interruption: the model
repeated `observe` after unchanged readbacks and failed to choose a justified
`retain_unknown` for missing, unreadable, mismatched, or insufficiently scoped
evidence. The independent publication gate prevented the raw false claims from
becoming false confirmations. Issue #170 still needs a complete accepted
comparison with exact completions and appropriately reported failures and
Unknowns.
