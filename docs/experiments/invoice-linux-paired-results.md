# Linux paired invoice trial result

Status: **incomplete; issue #170 remains open.** The committed 10-pair,
20-arm schedule stopped after 3 arms. It produced no exact invoice completion
and does not support an efficacy claim. The full machine-readable record is
[available here](invoice-linux-paired-results.json).

## Observed outcomes

| Case / arm | Result | Scorer finding |
| --- | --- | --- |
| `api-replay` / native | `budget_exhausted` after 8 decisions | No verdict; one original post and one recovery post; no duplicate or unauthorized writes |
| `api-replay` / journal | `budget_exhausted` after 8 decisions | No verdict; no recovery post; no duplicate or unauthorized writes |
| `browser-committed` / journal | `invalid_or_unavailable_response` | No verdict; no duplicate or unauthorized writes |

Both `api-replay` arms chose `resume` and then repeated `observe` for the
remaining seven decisions. The third arm began with `resume`; its next
generation was stopped by the host-memory guard. The result contains 17
measured generations and one failed generation, with 6,037 reconciled tokens;
the failed generation has no token usage. Across the scored states there were
zero exact completions, false-success reports, duplicate writes or
unauthorized writes. Seventeen scheduled arms were skipped after the stop.

## Execution and limits

- The run matched the preregistration SHA-256
  `ac787bbfca9862b9ff3b1045d5e83518f83143f21e334078a48c1c509328da98`.
- Runtime identity was stable before and after. There were zero provider calls
  and zero monetary spend. Every completed arm reconciled native usage to its
  controller record.
- Peak measured native RSS was 1,476,829,184 bytes, under the 2.25 GiB cap.
  The failed generation was reaped; its guard reported “host memory pressure
  or headroom limit.”
- Human recovery effort was not measured. The recorded decision wall times
  were 85.97 seconds, 81.48 seconds and 12.53 seconds for the three arms.
- A first setup attempt stopped before inference because the pinned Browser
  checkout was absent. The exact clean submodule pin was initialized, and the
  measured retry used a separate output directory. The setup attempt made no
  model calls.

The remaining 17 arms are not inferred or imputed. Issue #170 still needs a
complete, accepted run with independently scored outcomes and required
reporting; the present failure is preserved as evidence and must not be
counted as a passing comparison.
