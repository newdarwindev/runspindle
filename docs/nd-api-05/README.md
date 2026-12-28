# ND-API-05 verification · 28 December 2026

**Native Codex stays deferred.** Five of the seven records explicitly require
API-key Codex. The other two govern approval and readiness. The native review
made zero provider calls, spent USD 0 and changed no component pin or acceptance
gate. A separate text classification experiment produced **five false approvals
in 52 cases without a positive reference label**. Its receipt applies only to
the fictional classification task.

The [review implementation](../NATIVE_CREDIT_REVIEW.md) and
[benchmark protocol](../BILLING_CLASSIFICATION.md) describe the boundaries.
[Results](results.json) contain the sanitized usage record, test totals, all
errors, confusion matrices, Wilson intervals and replay digests. Only the
evaluated fictional set and enum predictions are included. The public replay
does not require provider or telemetry access.

## Native evidence

The [official benefit FAQ](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions)
and [API credits guide](https://developers.openai.com/api/docs/guides/chatgpt-api-credits)
were checked on 28 December. The grant excludes API-key Codex and does not
extend ChatGPT or signed-in Codex allowances. API billing alone cannot show
promotional coverage. The [inventory](inventory.json) records public issue
URLs, update times, body digests and the six corresponding offline closures.
All seven live or administrative issues were open at review.

| Target | Bounded evidence | Remaining work |
| --- | --- | --- |
| [H01 #22](https://github.com/newdarwindev/runspindle/issues/22) · excluded | [#8](https://github.com/newdarwindev/runspindle/issues/8) closed. Pinned Tether, synthetic Core, native and Slack peers. | Actual native progress across duplicate and edited revisions, independent call counts and original-thread readback after a lost outbound acknowledgement. [#158](https://github.com/newdarwindev/runspindle/issues/158) remains open. |
| [H02 #23](https://github.com/newdarwindev/runspindle/issues/23) · excluded | [#9](https://github.com/newdarwindev/runspindle/issues/9) closed. Historical Core, Host library and Temporal run used a scripted native peer. | No current pin proof of zero launches during unavailability, recovery of the exact same native session after a lost reply, or observed terminal cancellation. [#155](https://github.com/newdarwindev/runspindle/issues/155) remains open. |
| [H08 #24](https://github.com/newdarwindev/runspindle/issues/24) · excluded | [#15](https://github.com/newdarwindev/runspindle/issues/15) closed. Platform spool with synthetic receiver. | Native task/session/event/trace correlation through export and persisted readback under outages, restarts and duplication. Masking, dependency and native emission checks remain open under [#154](https://github.com/newdarwindev/runspindle/issues/154). |
| [#26](https://github.com/newdarwindev/runspindle/issues/26) · shared gate | [#2](https://github.com/newdarwindev/runspindle/issues/2) closed for bounded composition scenarios. | Qualified pins, scoped live approval, aggregate limits, independent counts, privacy and cleanup checks. No independent paid workload. [#163](https://github.com/newdarwindev/runspindle/issues/163) owns joint conformance. |
| [#145](https://github.com/newdarwindev/runspindle/issues/145) · readiness | No separate offline sibling. The funding notice and readiness review did not establish an executed turn. | Dedicated runtime authorization, installed-client correspondence, binding, enforceable limits and a reviewed native receipt. No independent paid workload. |
| [Core F03 #8](https://github.com/newdarwindev/runspindle-core/issues/8) · excluded | [Core #3](https://github.com/newdarwindev/runspindle-core/issues/3) closed for bounded orchestration. | Actual operation, attempt and native identity through restart, no silent failover or duplicate turn, continued lease enforcement and cancellation evidence. [Core #87](https://github.com/newdarwindev/runspindle-core/issues/87) remains open. |
| [Host F04 #4](https://github.com/newdarwindev/runspindle-host/issues/4) · excluded | [Host #2](https://github.com/newdarwindev/runspindle-host/issues/2) closed for bounded adapter and persistence work. | Installed client and supported OS capability proof, real session/turn/item IDs and authoritative reconnect after a lost start response. [Host #48](https://github.com/newdarwindev/runspindle-host/issues/48) and [#49](https://github.com/newdarwindev/runspindle-host/issues/49) remain open. |

The [2 December pilot](https://github.com/newdarwindev/runspindle/issues/26#issuecomment-7350937658)
had a USD 0.05 ceiling, one call, no retry, 16,384 input tokens, 128 output
tokens and 90 seconds. Preflight stopped before transmission. The
[8 December candidate](https://github.com/newdarwindev/runspindle/issues/145#issuecomment-7511027619)
proposed USD 0.01, 4,096 input, 128 output, 120 seconds and no retry. Neither
is a measured receipt or an allocation for this experiment. There were zero
identified native evaluations and no sanitized historical receipts to compare.
Historical metering and cash remain unknown.

The [H01](../h01-tether-slack-run-20261208.json),
[H02](../H02-pinned-integration-run-20261207.json) and
[H08](../h08-platform-telemetry-run-20261208.json) records retain their
original scopes. The [joint gate](../system-composition-current-evidence.json)
remains blocked. A standalone generation in Langfuse cannot qualify the
native producer, its telemetry path, recovery, Slack delivery or any live lane.

## Standalone experiment

The [freeze](../../fixtures/billing-classification-v1/freeze.json) preceded
inference at 14:39:38 UTC. The reference labels apply the official service
distinctions plus local rules for duplicate precedence, full coverage and
abstaining on insufficient information. There were 12 cases per category,
eight eligible decisions, 40 ineligible and 12 unknown. The keyword baseline
and one direct standard text request used the same fictional cases, IDs and
scoring rules. The model saw no answer key. The
[60 predictions](predictions.json) are the validated enum values ordered by ID.
All 60 were scorable, with zero missing, duplicate or discarded records.

| Measure | API result | Wilson 95% interval | Offline baseline |
| --- | ---: | ---: | ---: |
| Both fields correct | 42/60 | 57.5–80.1% | 58/60 |
| Correct category | 45/60 | 62.8–84.2% | 58/60 |
| Correct decision | 51/60 | 73.9–91.9% | 59/60 |
| False eligibility | 5/52 | 4.2–20.6% | 1/52 |
| False eligibility among known negatives | 3/40 | 2.6–19.9% | 1/40 |
| False eligibility among unknowns | 2/12 | 4.7–44.8% | 0/12 |
| Eligible recall | 5/8 | 30.6–86.3% | 8/8 |
| Required abstentions | 9/12 | 46.8–91.1% | 12/12 |
| Abstention precision | 9/9 | 70.1–100% | 12/12 |
| Unnecessary abstentions | 0/48 | 0–7.4% | 0/48 |

B26 and B42 were correctly classified as excluded Codex, yet both were
approved. B36 was a duplicate. B06 and B57 lacked funding facts. Those
five errors were half of all ten approvals. The missed abstentions were
B06, B29 and B57. B08, B23 and B24 were false denials. Nine additional
cases had a correct decision but a wrong category. The baseline made two
joint errors, B05 and B10, of which only B10 was falsely approved.

These are descriptive intervals for a small constructed set with matched
controls and one shared model request. The records are not independent
samples from a billing population. No production accuracy or funding
authority follows from these results.

### Metering

The request used [gpt-5.4-mini-2026-03-17](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
on the standard tier, no tools, a 4,096-output-token cap and no retries.
Estimated cost was USD 0.0123465. The reservation at 14:49:10 UTC priced
all 400,000 context tokens as uncached input plus the output cap, USD 0.318432.
The response at 14:49:18 UTC contained 4,655 input tokens, zero cached and
904 output. One independent Langfuse generation was reconciled at 14:49:20 UTC,
with zero duplicates. The synthetic meter check was excluded.

The modeled cost was **USD 0.00755925** for the one call and cumulatively.
At USD 0.75 input and USD 4.50 output per million, the token calculation gives
USD 0.00349125 plus USD 0.004068, matching readback. This leaves
**USD 2.99244075 of USD 3**. The unused reservation was released. The receipt
digest in the results identifies the reviewed measurement. Raw identities and
transport logs are omitted. The replay reproduces arithmetic and classifications.
It cannot independently reauthenticate a private service, establish cash charges
or determine actual grant use.

## Verification and reproduction

The baseline at `f0a16b9c2159766153fedbb7305d6279bdee6e99` passed 549 tests.
The implementation tree at [257a4dd](https://github.com/newdarwindev/runspindle/commit/257a4dd28cca67329012dd41dba1cb9ac4d1900e)
passed 596, zero failures and zero skips, including 18 native review tests and
29 benchmark tests. Those 47 passed under both normal and optimized CPython
3.9.6, 3.13.18 and 3.14.10. The full suite used 3.13.18 with all seven pinned
components. The prior Python 3.9 audit and TLS feature assumptions, test
import shadowing and type diagnostics were corrected before final validation.

Scaffold, repository hygiene, library alignment, evidence mutation checks,
scoped formatting, lint and strict typing passed. Repository static quality
reported zero new diagnostics and 230 existing ones. Focused tests and CLI
replays covered 617/618 statements and 110/112 branches of the new Python
implementation. A separate 31-case offline check included one-nanodollar
cost drift, cross-ledger rejection, duplicate readback, unknown policy,
nonzero native limits, missing rows and order invariance. All controls passed.

### Replay the published evidence

Run from the repository root with Python 3.9 or later. These entry points
are offline. The native review intentionally returns 78 for the deferred
record. The score command treats externally supplied predictions as unverified.

```sh
python3 -I -B tools/native_credit_review.py < docs/nd-api-05/inventory.json
python3 -B -m tools.billing_benchmark plan
python3 -B -m tools.billing_benchmark baseline
python3 -B -m tools.billing_benchmark score < docs/nd-api-05/predictions.json
python3 -B -m unittest discover -s tests -p test_native_credit_review.py -v
python3 -B -m unittest discover -s tests -p test_billing_benchmark.py -v
```

The following independent check compares exact output bytes and recomputes
the cost from public counts. It never submits an inference or a receipt.

```sh
python3 -I -B - <<'PY'
import hashlib, json, subprocess, sys
from decimal import Decimal
from pathlib import Path

folder = Path("docs/nd-api-05")
report = json.loads((folder / "results.json").read_bytes())
locks = report["offline_replay_sha256"]
def check(condition):
    if not condition:
        raise SystemExit("Unexpected evidence")
def verify(key, raw):
    check(hashlib.sha256(raw).hexdigest() == locks[key])
def replay(key, args, data=b"", code=0):
    run = subprocess.run([sys.executable, "-B", *args], input=data, capture_output=True)
    check(run.returncode == code and not run.stderr)
    verify(key + "_stdout", run.stdout)
    return json.loads(run.stdout)
inventory = (folder / "inventory.json").read_bytes()
predictions = (folder / "predictions.json").read_bytes()
verify("inventory.json", inventory)
verify("predictions.json", predictions)
review = replay("review", ["-I", "tools/native_credit_review.py"], inventory, 78)
check(review["disposition"] == "deferred_no_api_spend")
cli = ["-m", "tools.billing_benchmark"]
plan = replay("plan", cli + ["plan"])
check(replay("score", cli + ["score"], predictions)["metrics"] == report["model_metrics"])
check(replay("baseline", cli + ["baseline"])["metrics"] == report["keyword_metrics"])
usage = report["standalone"]
check(usage["benchmark_sha256"] == plan["benchmark_sha256"])
check(usage["request_sha256"] == plan["request_sha256"])
cached = usage["cached_input_tokens"]
amount = ((usage["input_tokens"] - cached) * Decimal("0.75") + cached * Decimal("0.075")
          + usage["output_tokens"] * Decimal("4.50")) / 1000000
check(amount == Decimal(usage["actual_modeled_usage_usd"]))
check(amount + Decimal(usage["remaining_worker_budget_usd"]) == Decimal("3"))
print("Verified the deferred review, classifications and modeled cost")
PY
```

### Full local suite

In a fresh checkout with Git and CPython 3.13, prepare the seven pinned
submodules and two isolated feedback copies. Install the quality dependencies
in a disposable virtual environment. No live service is required. Fetching the
public sources and packages requires network access during preparation.

```sh
git submodule update --init -- components/
for component in tether refinery
do
  git clone --no-hardlinks "components/$component" "local/feedback-sources/$component"
  git -C "local/feedback-sources/$component" checkout --detach "$(git rev-parse HEAD:components/$component)"
done
export RUNSPINDLE_FEEDBACK_HERO_TETHER="$PWD/local/feedback-sources/tether"
export RUNSPINDLE_FEEDBACK_HERO_REFINERY="$PWD/local/feedback-sources/refinery"
export MYPYPATH="$RUNSPINDLE_FEEDBACK_HERO_REFINERY"
python3 -m pip install -r requirements-quality.txt
python3 -m unittest discover -s tests -v
python3 tools/check_scaffold.py
python3 tools/check_repo_hygiene.py
python3 tools/check_library_pins.py
python3 tools/check_evidence_mutations.py
python3 tools/static_quality.py
python3 tools/system_composition_gate.py docs/system-composition-current-evidence.json
```

The final composition check returns 78 because required phases remain
blocked or unrun. None of these commands authorizes a live workflow.
