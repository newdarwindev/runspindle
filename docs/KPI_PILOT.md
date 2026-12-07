# Engineering KPI pilot

The optional PR workflow measures textual changes between a merge base and the exact PR head. The read-only job runs on disposable Ubuntu. Its artifact includes repository-relative paths for auditing moves. The report workflow independently resolves Git objects and renders category totals from the trusted classifier. Existing validation partitions continue to use their mandatory receipts.

The publisher runs from the default branch. It accepts only bounded native receipts from an associated workflow, run, job, attempt and commit. The JSON schema is in `tools/kpi/schema.json`. The producing attempt stores job and step times, native case observations and any coverage sets. Opaque case IDs allow retry reconciliation without retaining test output. To preserve the workflow revision admitted by Strix, root partition commands emit one framed JSON receipt in their existing job. The trusted collector extracts and validates that receipt, discards the log, and exports native summary counts and individually attributable cases visible in the bounded verbose output. The native count can exceed the number of individually identified cases. An unmeasured phase, missing receipt or unknown cache state limits interpretation.

For successful attempts with complete job timestamps, the collector also records:
- Time from attempt start to the first visible job.
- The union of all visible job intervals, counting overlapping jobs once.
- Time through final job completion without a visible job from this run.
- Summed job time, counting overlapping jobs separately.

The visible gap is not runner idle time. It can include dependency ordering,
dispatch, guest provisioning, or work on other workflows. Use a specific job's
creation-to-start interval to investigate admission and match it against host
receipts. Incomplete or failed attempts retain the existing per-job evidence but
do not get a visible-gap estimate. Existing monthly samples remain readable.

Set the repository variable `KPI_COMMENTS=true` to enable the replaceable PR comment after verifying the summaries. Unset it to return to summaries and artifacts. The complete rollback is to disable KPI report and KPI PR, then revert the optional native receipt hooks. The existing validation workflow remains the required gate.

A weekly default-branch run compacts 30-day attempt artifacts into monthly JSON. The public repository also retains monthly files on `kpi-history` because its artifact retention cap is 90 days. Each monthly file has a repository and month, cohort dimensions, outcomes, sample and missing counts, and nearest-rank quantiles. Filter the `groups` array by metric and outcome, for example with `jq '.groups[] | select(.metric == "elapsed_seconds" and .outcome == "success")'`. Unknown-cache samples are descriptive.
Older monthly exports are retired only after the replacement matches the repository history and contains every prior sample. A failed comparison leaves the originals in place.

## Deposit fixture

From the root checkout run `python3 tools/kpi/deposit_probe.py /path/to/prepared-demo-suite`. The adapter verifies the pinned demo-suite and child revisions, starts its own loopback fixture services and prints a sanitized receipt. FIFO challenge and handback events, the persisted workbook and a fresh browser readback must agree before it records latency. Its deadline is 120 seconds. This fixture measures the standalone demo. Product-integrated latency remains unavailable.
