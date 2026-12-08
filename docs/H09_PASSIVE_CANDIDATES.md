# H09 passive Core and Browser candidate replay

This scenario runs the actual Core passive readback and Browser passive peer
together at exact candidate revisions. It verifies the app-facing contract
using a synthetic selection coordinator and two separate read grants.
[H09](https://github.com/newdarwindev/runspindle/issues/16),
[real adapter rollout](https://github.com/newdarwindev/runspindle/issues/45),
[Core candidate](https://github.com/newdarwindev/runspindle-core/pull/76),
[Browser candidate](https://github.com/newdarwindev/runspindle-browser/pull/82).

| Boundary | Exercise |
| --- | --- |
| Core | `BrowserRegistry::passive_control_status` over its true SQLite control history, opened in a fresh process each time |
| Browser | `PassivePeer.observe` over explicitly scripted admissions and physical observations, in a fresh isolated Python process |
| Native fence and reconciliation | A scripted peer during setup records exactly one dispatch and one separate readback |
| Selection coordinator | The test harness joins Core and Browser receipts by exact selection and independently computed scope |
| Console, Host, Platform, Refinery, Tether and external providers | Synthetic boundaries with zero runtime calls |

The [fixed schedule](../scenarios/h09-passive-candidates-v1.json) starts with
a reserved Core head and a recent Browser observation. The head has no holder
until the scripted reconciliation confirms it. After a task change, the
coordinator discards a late response for the previous selection. It also
discards a captured older Core generation for the current task and a Browser
response older than the current observation. Duplicate samples leave the
displayed view intact.

A stale Core grant leaves the view unknown. Missing, stale, future and
wrong-account Browser observations and an expired passive grant leave only
retained Core metadata. A later observation in a fresh process restores the
physical timestamp. The harness keeps that timestamp distinct from the
Core state. It does not infer current control from either receipt.

After each passive step, the parent checks SQLite rows, schema, database
bytes, and the separately recorded native calls. The Browser worker audits
unexpected subprocess, socket and SQLite connection attempts. A temporary
Browser source mutation removes its physical scope check. The independent
wrong-account case must reject the mutant.

## Local invocation

Use Python 3.12 or later, Rust, Protobuf `protoc`, and an already prepared
offline Cargo cache for the exact Core lockfile. Check out the Core and
Browser revisions named in the fixture into separate local directories.

```sh
python3 tools/h09_passive_candidates.py --core /path/to/core --browser /path/to/browser
python3 -O tools/h09_passive_candidates.py --core /path/to/core --browser /path/to/browser
```

Add `--current-pins` to select Core and Browser revisions directly from the
composition lockfile instead of the reviewed candidate pair in the fixture.
The report records `source_selection` so these two evidence lanes cannot be
confused. Pass the populated `components/core` and `components/browser`
checkouts to exercise the exact pinned pair.

Use `--target-dir` to reuse a prepared local Cargo build directory. The harness
builds the worker with Cargo's locked offline mode and gives each child a
deadline. It stages source from Git objects, uses temporary stores, and
compares normalized receipts from two independent runs. The JSON report
includes all composition gitlinks and their lock digest, candidate source
archives, the Core dependency lock, harness and fixture hashes, toolchain
versions, and per-case observations. The candidate revisions do not change
the seven composition gitlinks.

The system aggregate remains blocked. The exact candidate pair provides
offline evidence for the passive seam. Actual desktop streaming, a real
Console client, authenticated native adapters, and full integration at the
composition gitlinks still require separate verification.

## Composition pin compatibility

The initial [2026-12-08 current-pin run](h09-current-pins-run-20261208.json)
used the old Core and Browser revisions from the checked-in composition lock.
The Browser source staged, but the Core worker could not compile: Core pin
`18b5d65392b176e1ab6c4b65ac27e941f530956c` lacks the `browser_control`,
`browser_effect_registry`, and `browser_effect_wire` APIs required by the
scenario. The harness emits a machine-readable blocked receipt and exits 78;
it does not report a pass or run Browser observations.

The root lock now selects Core `8fd353625fb7724ae0aadd4b6ff16a36b4b3c898`
and Browser `7434d5a0422bb169ea5be17b45657679a82e4791`, the current merged
component-main revisions. The [current-main pair replay](h09-main-pair-run-20261208.json)
passes the H09 passive Core/Browser seam and detects the wrong-account scope
mutation. It does not qualify the other five components, actual desktop
streaming, or the full H09 system aggregate.

## Executed candidate replay

The [2026-12-07 run report](h09-passive-candidates-run-20261207.json) records
normal and optimized Python invocations on Linux. Each invocation completed
two identical runs and detected the deliberate wrong-account scope mutation.
The Core candidate was `b883d8aa81e173119ab508ced2e95db3eb333a19`; the Browser
candidate was `e898b73d57e0ff09c5cfad3437885f40827028dd`. The seven composition
gitlinks remain at the revisions listed in the run report. This is candidate
evidence for the passive Core/Browser seam; it does not qualify the current
gitlink pair or change the blocked H09 system aggregate.
