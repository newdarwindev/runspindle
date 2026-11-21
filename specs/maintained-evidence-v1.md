# Maintained workflow evidence v1

`runspindle.maintained-evidence.v1` extends the reviewed integration contract with
bounded native library interfaces. Runtime v1, integration v1 and fixture v1
retain their existing meanings. The [descriptor](../contracts/maintained-evidence-v1.json)
lists required bindings and limits. Components reject an unsupported version
before storage or adapter calls. This mapping does not establish JSON wire
interoperability or qualify an unimplemented producer.

Refinery owns immutable lineage snapshots, collection evidence, authenticated
feedback observations, quarantine and deterministic family locks. Collection
verification grants neither provider transmission nor task execution. Locked
experiments bind exact baseline, candidate, dataset, split and effective
configuration bytes. Shared budget reservations and attempt identities commit
before invocation; an interrupted pending attempt remains unknown, retains its
reservation and blocks automatic replay. Completed experiment evidence is
immutable. Scripted and local DSPy lanes report synthetic usage and narrow exact
match scores; neither measures provider quality or monetary cost.

H11 independently reads the retained lineage and requires each serving
experiment to evaluate the same locked heldout cohort once per stage. It
checks exact output revisions, source and split digests, and baseline and
candidate digests against the fixture and loader ledger. Matching counts
across experiments alone cannot establish heldout coverage. The H11 fixture
uses Refinery's explicit standalone synthetic collection marker and evaluation
opt-in for these invented examples.

Approval verification defaults to deny and binds exact candidate/evaluation/
policy bytes and environment. A generation compare-and-swap owns each promotion
or rollback. Activation intent commits before loading. Registry intent is not
proof of serving: independent adapter readback must report both activation ID
and the digest loaded from verified bytes. Missing or conflicting readback stays
unknown and fences later activations. A positively rejected atomic load retains
the prior candidate. Rollback requires available, compatible approved bytes;
absent history fails closed. Outputs carry the digest actually used to serve
them, including while registry acknowledgement is missing.

Platform telemetry must distinguish queued, exported, persisted, rejected, lost
and unknown. Only backend readback of the same correlated envelope establishes
persistence. Whole-envelope privacy includes resource/scope schema URLs, names,
metadata, errors and paths. Unsupported privacy enforcement blocks the path;
synthetic OTLP qualification does not qualify native telemetry or console views.
Use standard Collector components and supported backend APIs, not a replacement
receiver or uploader. Dependency preparation is separate from isolated execution.

Development bundles identify seven component pins, source composition, licenses,
dependencies, toolchains and supported target. Installation and recovery occur
only in disposable targets with independent installed-byte checks. Missing
product adapters are explicit unsupported capabilities. No installed-service or
full-product release claim follows from installing a development bundle.

All stores use bounded inputs, explicit schema versions and retained immutable
identities; no implicit eviction authorizes a duplicate effect. SQLite evidence
qualifies process interruption in a disposable local filesystem, not power loss,
hostile database modification, backup, production retention or schema upgrades.
Components own their stores; composition reads independent ledgers and never
writes another component's state. Unavailable checks remain blocked/not-run.

## H11 on the reviewed composition pin

Run `python3 -B -m tools.serving_hero` with the pinned submodules initialized.
The [scenario manifest](../scenarios/refinery-serving-recovery-v1.json) binds
the Refinery commit, package tree, and its existing durable evaluation and
lineage fixtures. The runner checks all seven gitlinks against the composition
lock, stages the pinned package and fixtures from Git, and uses fresh Python
processes and disposable SQLite files.

The Refinery Store, durable evaluation and budget, Registry, and LocalServing
execute their real component paths. The model responses, approval authority
and explicit pre-effect rejection are scripted. The scenario rejects a forged
approval, interrupts the worker after an actual load, reconciles in a new
process, and verifies the predecessor after one rejected and one successful
rollback. The parent reads SQLite independently for the paired heldout cases,
global budget tickets, exact fired loads, active bytes, and registry settlement.
Two runs must produce identical normalized observations. The controlled
false-acknowledgement mutation must fail at the independent registry readback.
Worker audit hooks deny socket and subprocess effects.

The receipt records this bounded component lane, its source and fixture
digests, and the unresolved full-system gate. DSPy, production serving,
and live acceptance remain outside this run. Historical DSPy evidence
retains its original pins.
