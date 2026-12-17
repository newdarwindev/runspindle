# H02 and H07 composition lanes

These are two independently runnable isolated development lanes:

- H02: real core, immutable pinned Rust host library and pinned Temporal; scripted
  native peer. No native app-server wire compatibility is claimed.
- H07: real core SQLite artifact acceptance/outbox and pinned Temporal; scripted
  destination. Tether's real source/transport remains a separate blocker.

Before either lane, inspect the current H01-H12 evidence inventory without
building or starting a runtime:

```sh
python3 tools/runtime_integration_scenario.py --check-matrix
```

Read the JSON before interpreting the exit code. Exit 78 with a `reason`
means matrix validation was blocked. Resolve the input error first. Exit 78
with `phases` and `joint_run_status` means the inventory validated but joint
acceptance is blocked. Exit 1 reports a failed aggregate. Exit 0 requires all
twelve current-revision receipts plus the repeated joint receipt for one task,
session, artifact and trace identity chain. The report from each H02/H07 lane
includes the matrix digest and aggregate. A component pass alone cannot satisfy
the other phases.

Each passing phase receipt also binds a hash-matched run report for the same
phase, with two repeats and the exact composition component pins. Its
independent-observation digest must equal the canonical digest of the report's
independent observations, and its two repeat digests must equal the report's
per-repeat hashes over both component outcomes and independent observations.
Invalid repeat/observation digests, missing reports, stale report bytes or
mismatched pins keep the aggregate blocked.

### H02 receipt handoff

- **Archive.** Keep `docs/composition-h02-phase-receipt-20261207.json` and
  `docs/H02-pinned-integration-run-20261207.json` together. The receipt binds
  driver `9ed2193c`, while this matrix binds `a4bca4df`. The report lacks
  `repeat_outcome_sha256`. Never backfill it or promote the receipt.
- **Component.** The two December 8 H02 reports under `prior_evidence` bind
  earlier matrices. For a newly authorized run, use the H02 command below
  with verified preparations and a fresh, unused report path. The command
  overwrites its output. Retain the exact source revision, matrix digest,
  pins, both repeat digests and independent observations with the report.
  A scripted native peer can demonstrate component behavior only.
- **Joint.** The lane writes a report only. Leave `current_joint_receipt`
  empty until the joint producer supplies a matching phase receipt. H01
  still needs Core/Host and original-thread event readback. Require all
  twelve phase receipts and a separate repeated joint receipt covering the
  same identity chain, restart checkpoints, independent effects, state and
  teardown, and a detected broken case. Never combine separate lane passes
  into a joint result.

The reviewed `runspindle.integration.v1` extension leaves Runtime v1 and the
synthetic fixture format unchanged. Component gitlinks/lock entries and core's
host library Cargo revision must agree. Preparation pins exact dependencies,
bundled SQLite bytes, notices, toolchain, source, executable and image. Missing
or mismatching preparation blocks a lane; no service/runner is substituted.
Use the prepared artifact matching `components/core/docs/runtime-build.json`.
The current record selects `verified-authority,authenticated-artifacts`.
`verified-authority` includes `runtime-envelope` and `delivery-runtime`; the
additional authenticated-artifact feature remains part of the exact runtime
binding. Explicit acquisition/build is
`python3 components/core/tools/prepare_temporal_runtime.py --acquire --features verified-authority,authenticated-artifacts`.
A different feature set or image needs separate qualification and must not
silently replace the committed record.

```sh
python3 tools/check_library_pins.py
python3 tools/runtime_integration_scenario.py --lane H02 \
  --platform-prepared /path/to/verified/platform-prepared \
  --core-prepared /path/to/verified/core-prepared --report local/H02.json
python3 tools/runtime_integration_scenario.py --lane H07 \
  --platform-prepared /path/to/verified/platform-prepared \
  --core-prepared /path/to/verified/core-prepared --report local/H07.json
```

Each command deliberately exits **78** when its isolated lane passes but the
system aggregate remains blocked. Consult `lane_status` separately from
`aggregate`. Unexpected executed-command/assertion failures exit 1. Unavailable
prerequisites never become successful acceptance.

Composition loads exact pinned Python source without bytecode caches, invokes
the pinned component controllers and supplies its own read-only observer before
scratch cleanup. The observer opens independent native/destination SQLite ledgers
and the real coordinator stores directly. It checks exact operation/host/session
bindings, observed sequences/outcomes, call count/order, cancellation/completion
race receipts, actual byte SHA-256, immutable validation/acceptance, stable target,
no resend after reservation, and retained receipt-conflict fences. Component
coordinator status alone cannot pass these oracles. Component tests additionally
cover concurrent owners, stale/future observations, ambiguity, default denial,
capacity and malformed/conflicting revisions.

Both lanes repeat the same seed twice and compare normalized independent outcomes.
Fresh processes cover host dispatch, validation/acceptance commits, delivery
reservation and lost acknowledgement; real Temporal server restarts retain its
actual database. History replay must leave external peer ledgers unchanged.
Core/host behavioral mutations demonstrate duplicate dispatch, session rebinding,
skipped validation, changed bytes and fabricated delivery receipts. Mutation build
targets are separate from qualification output and package-cleaned per mutation;
shared-target results were discarded and original code was rebuilt.

Before-send interruption remains Unknown with zero destination receipts; it is
not a successful delivery. A confirmed delivery later encountering a contradictory
receipt retains its earlier receipt and a persistent conflict fence. No automatic
resolution or resend is introduced. There is no provider-backed live test, native
qualification, production identity, credential, paid call, runner installation,
external posting or production activation. Browser/console/refinery/source-rights
work outside this tranche remains queued or blocked. The full-system and live
acceptance aggregate remains non-success.

## H07 Core–Tether delivery candidate

`H07.tether_delivery_and_resolution` exercises the actual Core outbox and
Tether wire and resolution journals with synthetic authority and an independent
SQLite-backed Slack HTTP fixture. It covers exact accepted bytes and destination,
lost completion and bridge acknowledgements, contradictory receipts, wrong
thread, revocation, a stale resolution or changed accepted bytes, and concurrent
resolution. The pinned Core tests reopen durable stores in new processes and
verify the fixture observes one allocation, one upload and one completion.
Six mutations of the independent expected request must fail before any
store or provider effect. The same cases run under normal and optimized Python.

The [lane manifest](../specs/tether-delivery-scenario-v1.json) names the first Core
merge with both wire delivery and explicit resolution. Its Rust source differs
from the source recorded in the existing prepared Temporal image. Keep the
candidate in a separate clean checkout to preserve H02 and H07's prepared runs.
The report binds the candidate, composition commit, all seven gitlinks, fixture
bytes, locked Cargo dependencies, and tool versions. It reports this lane
independently of the prepared Temporal and live Slack gates.

The manifest pins Core `8fd353625fb7724ae0aadd4b6ff16a36b4b3c898`, including
the same-size destination-byte corruption case from Core PR #83. The protected
H07 lane reopens the original share after the lost reply, verifies the exact
accepted bytes and original thread, then changes one destination byte without
changing its length or routing metadata. Two recovery workers must preserve
Unknown without a receipt or another allocation, upload, or share.

With a local clone of `newdarwindev/runspindle-core`, initialize composition's
submodules and create a detached candidate worktree at the manifest commit.
Use Python 3.11 or newer, Rust with the local locked dependency cache populated,
and a local protobuf compiler and matching includes. Run from the clean
composition checkout with a report path outside both checkouts.

```sh
python3 -m tools.tether_delivery_scenario \
  --core-source /path/to/core-candidate \
  --protoc /path/to/protobuf/bin/protoc \
  --protoc-include /path/to/protobuf/include \
  --report /path/to/scratch/h07-tether.json
```

Cargo runs locked and offline. The fixture denies Python socket creation.
The runner uses a disposable build and state directory and bounds subprocesses.
Read `lane_status` for the result. A passing lane produces exit 78 while the
combined system remains blocked. Failed execution produces exit 1.

Cargo storage is a required preflight: use the UUID-mounted `/srv/builds` volume
and its private `/srv/builds/cargo` workspace, with at least 5 GiB free. The
temporary Cargo target is capped at 4 GiB and removed with the scenario's
temporary directory. Invoke Cargo through the PATH launcher and provide the
same mount dependency to automated runners before compilation. The estimated
temporary allocation is at most 4 GiB, owned by the H07 scenario process,
reviewed 2026-12-07, and not retained.

The [H07 delivery record](H07-tether-delivery-evidence.json) binds the
runner and composition lock at `15813eec9dfb1d52ec9ae95417d3a651e1566ad6`.
That checkout selected Core `18b5d653` in its lock and tested the separate
`8fd35362` candidate. The candidate passed all six durable cases and the
expected-authority mutation in normal and optimized Python. The prepared
Temporal and live Slack gates remain unrun. Compare later runs against
their own lock and runner hashes.

## H01 offline regression

This optional test runs the fixture producers and all eight Rust cases in
`conformance/h01`. Use an isolated Linux test account without service
credentials. Start from a clean checkout with all seven locked components.
Prepare Git, Python 3.11 or newer, bubblewrap, user and network namespaces,
Cargo, the locked offline dependency cache and the protobuf compiler and
headers. The runtime sandbox expects a merged `/usr` and system Python 3.
Choose a new absolute directory on the designated build volume. The parent
must exist. Reserve space for a fresh debug target, test logs and SQLite stores.

```sh
unshare --user --map-current-user --net -- \
  python3 -B -m tools.h01_offline /absolute/build-volume/new-test-directory
```

The command checks the composition before and after the run. It compares
the normal and optimized Python outputs byte for byte and builds the tests
against a scratch export of Core with `verified-authority`, offline and locked.
The embedded adapters run with `python3 -ISB`. Each test executable runs inside
bubblewrap with no host network or service sockets. The command retains its
work directory. Use a fresh directory for a repeat.

The signed synthetic batch exercises admission, import, replay and stale-prefix
rejection. The separate Ev2 fixture uses synthetic authentication. It exercises
Host progress, validation, artifact acceptance, destination lookup, wrong-thread
uncertainty and recovery after an abrupt exit. A duplicate-send control checks
the observer. After the workers exit, the test reads the Core outbox, Tether
journal and destination store again.

Exit 0 means the synthetic tests passed. Exit 78 reports a blocked prerequisite.
A failure exits nonzero. No live provider, Slack delivery or joint runtime
receipt is produced. The H01–H12 aggregate remains blocked. Check the
composition matrix separately.
