#!/usr/bin/env python3
"""H10 signed reaction through pinned Tether and Refinery to a replayable batch."""

from __future__ import annotations

import argparse
import hmac
import importlib
import json
import os
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TypedDict
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.feedback_hero import (
    ROOT,
    FeedbackCode,
    FeedbackStage,
    feedback_diagnostic_scope,
    feedback_stage,
    git,
    note_feedback_failure,
    report_feedback_failure,
    require,
    rows,
    sha,
    verify_sources,
)

SECRET = b"synthetic-composition-reactor-not-a-credential"
NOW = 1900000000
ACTOR = "UCOMPOSITION"
WORKSPACE = "TCOMPOSITION"
CHANNEL = "CCOMPOSITION"
APP = "ACOMPOSITION"
THREAD = "1900000000.000001"
MESSAGE = "1900000000.000003"
TASK = "Synthetic case: preserve the exact answer."
ANSWER = b"Synthetic answer: caf\xc3\xa9."
DATASET = "composition-h10"
FAMILY = "composition-h10-family"
FAMILIES = (
    "family-0",
    "family-1",
    "family-7",
    "family-2",
    "family-3",
    "family-4",
)


class _Sample(TypedDict):
    index: int
    family: str
    source_id: str
    output_id: str
    message_ts: str
    task: str
    answer: bytes


SAMPLES: tuple[_Sample, ...] = tuple(
    {
        "index": index,
        "family": family,
        "source_id": f"source-{index}",
        "output_id": f"artifact-{index}",
        "message_ts": f"1900000000.{index + 3:06d}",
        "task": f"Synthetic family {index}: preserve the exact answer.",
        "answer": f"Synthetic answer for family {index}: caf\u00e9.".encode(),
    }
    for index, family in enumerate(FAMILIES)
)
SEED = "hero-dataset"
REF = "synthetic-dataset-grant"
PHASES = (
    "prepare",
    "crash",
    "materialize",
    "duplicate_add",
    "replay",
    "wrong_purpose",
    "denied_consent",
    "remove",
    "duplicate_remove",
    "delayed_add",
    "source_revoked",
    "withdraw",
    "withdrawn",
    "mutant",
)


def wire(event_id: str, event: dict[str, Any]) -> bytes:
    return json.dumps(
        dict(
            type="event_callback",
            api_app_id=APP,
            team_id=WORKSPACE,
            event_id=event_id,
            event=event,
            event_time=NOW,
            is_ext_shared_channel=False,
            authorizations=[
                dict(
                    team_id=WORKSPACE,
                    user_id="UBOT",
                    enterprise_id=None,
                    is_bot=True,
                    is_enterprise_install=False,
                )
            ],
        )
    ).encode()


def signature(raw: bytes) -> tuple[tuple[str, str], ...]:
    proof = hmac.digest(SECRET, f"v0:{NOW}:".encode() + raw, "sha256").hex()
    return (
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(raw))),
        ("X-Slack-Request-Timestamp", str(NOW)),
        ("X-Slack-Signature", "v0=" + proof),
    )


def reaction(
    removed: bool,
    event_id: str | None = None,
    *,
    message_ts: str = MESSAGE,
) -> bytes:
    return wire(
        event_id if event_id is not None else ("EvRemove" if removed else "EvAdd"),
        dict(
            type="reaction_removed" if removed else "reaction_added",
            user=ACTOR,
            reaction="thumbsup",
            event_ts="1900000000.000005" if removed else "1900000000.000004",
            item=dict(type="message", channel=CHANNEL, ts=message_ts),
        ),
    )


def open_tether(
    root: Path,
    dep: Any,
    stack: ExitStack,
    payload: Any,
    output_sha: str,
    prepare: bool,
    *,
    task: str = TASK,
    task_id: str = "task",
    retain_reaction: bool = True,
    artifact_id: str = "artifact",
    message_ts: str = MESSAGE,
    feedback_path: Path | None = None,
    actor_id: str = ACTOR,
    event_prefix: str = "Ev",
) -> tuple[Any, dict[str, Any], Any]:
    a, j, f, t, ingress, slack = (
        dep.modules["tether." + name]
        for name in (
            "admission",
            "journal",
            "feedback",
            "testing",
            "slack_ingress",
            "slack_feedback",
        )
    )
    route = ingress.Route(APP, WORKSPACE, actor_id, CHANNEL, THREAD)
    signed = ingress.SignedSlackIngress(
        str(root / "admission.sqlite"),
        SECRET,
        route,
        lambda: NOW,
        lambda identity, digest: a.Grant(
            identity,
            digest,
            task_id,
            1,
            "operation",
            "policy",
            "host",
            1,
            "grant",
            "synthetic",
        ),
    )
    stack.callback(signed.close)
    if prepare:
        raw = wire(
            "EvTask",
            dict(
                type="message",
                channel=CHANNEL,
                user=actor_id,
                text=task,
                ts="1900000000.000002",
                thread_ts=THREAD,
            ),
        )
        signed.ingest(raw, signature(raw))
    delivery = a.canonical(
        dict(
            version="runspindle.envelope.v1",
            message_type="delivery_request",
            message_id="delivery-event",
            binding=dict(
                task_id=task_id,
                revision=1,
                operation_id="operation",
                policy_revision="policy",
                host_id="host",
                workspace_id=WORKSPACE,
                lease_epoch=1,
            ),
            payload=dict(
                artifact_id=artifact_id,
                artifact_revision=1,
                sha256=output_sha,
                validator_revision="validator",
                account_id="account",
                destination_id="destination",
                delivery_operation_id="delivery",
            ),
        )
    )
    destination = t.Destination(WORKSPACE, CHANNEL, THREAD)
    journal = j.ProviderJournal(
        str(root / "journal.sqlite"),
        signed.admission,
        lambda raw, digest: raw == delivery and digest == payload.digest(),
        lambda *_: destination,
    )
    stack.callback(journal.close)
    provider = t.FakeSlack(destination, lambda: NOW, lambda: message_ts)
    if prepare:
        journal.send(delivery, payload, provider)
        journal.lookup(delivery, payload, provider)
    app = slack.SignedSlackFeedback(
        str(feedback_path or root / "feedback.sqlite"),
        SECRET,
        route,
        lambda: NOW,
        journal,
        slack.FeedbackTarget(delivery, payload, message_ts),
        authorize_retention=lambda i, e, x: f.FeedbackGrant(
            i, e, x, "retention", "grant"
        ),
        verify_target=lambda received, body, target: received == delivery
        and body == payload
        and target == journal.retained_target(delivery, payload, message_ts),
        authorize_invalidation=lambda _: True,
    )
    stack.callback(app.close)
    if prepare and retain_reaction:
        raw = reaction(False, f"{event_prefix}Add", message_ts=message_ts)
        try:
            app.react(
                raw, (*signature(raw)[:-1], ("X-Slack-Signature", "v0=" + "0" * 64))
            )
        except a.Rejected:
            pass
        else:
            raise ValueError("mismatched signature accepted")
        app.react(raw, signature(raw))
    require(len(provider.requests) == (2 if prepare else 0))
    return app, journal.retained_target(delivery, payload, message_ts), a


def selection(
    app: Any, a: Any, *, actor_id: str = ACTOR, message_ts: str = MESSAGE
) -> Any:
    from refinery.feedback_collection import SelectedFeedback

    key = "reaction:" + sha(
        a.canonical([app.namespace, actor_id, message_ts, "thumbs_up"])
    )
    event = app.store.evidence(app.namespace, key)["revisions"][0]
    return SelectedFeedback(app.namespace, key, 1, event["event_sha256"], "automatic")


def material_for(sample: _Sample, lineage: Any, material_type: Any) -> Any:
    source_bytes = sample["task"].encode()
    answer = sample["answer"]
    source = lineage.SourceRevision(
        sample["source_id"], "1", sample["family"], source_bytes, sha(source_bytes)
    )
    output = lineage.OutputRevision(
        sample["output_id"],
        "1",
        "summary",
        sample["source_id"],
        "1",
        source.sha256,
        answer,
        sha(answer),
    )
    return material_type(source, output, "synthetic-exact-material")


def open_refinery(
    root: Path,
    tether: Path,
    refinery: Path,
    prepare: bool,
    stack: ExitStack,
) -> tuple[list[Any], list[Any], Any, Any]:
    """Open six independent signed feedback sources into one exact lineage batch."""
    sys.path.insert(0, str(refinery))
    from refinery import storage
    from refinery.dataset_materialization import DatasetRegistry
    from refinery.feedback_collection import Material, collect
    from refinery.feedback_projection import RetainedSource
    from refinery.feedback_use import RetainedFeedbackUse
    from refinery.lineage import THUMBS_UP_GOLD_RULE, Feedback
    from refinery.tether_dependency import TetherDependency

    dep = TetherDependency(tether)
    tether_modules = dep.modules["tether.testing"]
    feedback_path = root / "feedback.sqlite"
    apps: list[Any] = []
    selections: list[Any] = []
    materials: dict[str | None, tuple[dict[str, Any], Material]] = {}
    sources = []
    outputs = []
    feedback = []
    for sample in SAMPLES:
        item_root = root / f"tether-{sample['index']}"
        item_root.mkdir(mode=0o700, exist_ok=True)
        answer = sample["answer"]
        payload = tether_modules.Payload(
            answer.decode(),
            (
                tether_modules.Attachment(
                    sample["output_id"], f"answer-{sample['index']}.txt", answer
                ),
            ),
        )
        app, target, admission = open_tether(
            item_root,
            dep,
            stack,
            payload,
            sha(answer),
            prepare,
            task=sample["task"],
            task_id=f"task-{sample['output_id']}",
            artifact_id=sample["output_id"],
            message_ts=sample["message_ts"],
            feedback_path=feedback_path,
            event_prefix=f"Ev{sample['index']}",
        )
        pick = selection(app, admission, message_ts=sample["message_ts"])
        material = material_for(
            sample,
            importlib.import_module("refinery.lineage"),
            Material,
        )
        materials[sample["output_id"]] = (target, material)
        apps.append(app)
        selections.append(pick)
        sources.append(material.source)
        outputs.append(material.output)
        evidence = app.store.evidence(pick.namespace, pick.feedback_id)
        selected = next(
            row
            for row in evidence["revisions"]
            if row["event"]["revision"] == pick.revision
            and row["event_sha256"] == pick.event_sha256
        )
        event = selected["event"]
        feedback.append(
            Feedback(
                sha(
                    storage.pack(
                        (
                            pick.namespace,
                            pick.feedback_id,
                            pick.revision,
                            pick.event_sha256,
                        )
                    )
                ),
                event["actor_id"],
                material.output.output_id,
                material.output.revision,
                material.output.sha256,
                THUMBS_UP_GOLD_RULE,
                "thumbs_up",
            )
        )

    tether_store = apps[0].store
    store = storage.Store(root / "refinery.sqlite")
    stack.callback(store.close)
    if prepare:
        permitted_batch = sha(
            storage.pack((tuple(sources), tuple(outputs), tuple(feedback), (), SEED))
        )

        def resolve_material(received: dict[str, Any]) -> Material | None:
            found = materials.get(received.get("artifact_id"))
            return found[1] if found is not None and received == found[0] else None

        def verify_material(received: dict[str, Any], material: Material) -> bool:
            found = materials.get(received.get("artifact_id"))
            return found is not None and received == found[0] and material == found[1]

        snapshot = collect(
            store,
            dep,
            tether_store,
            tuple(selections),
            (),
            seed=SEED,
            collection_ref="collection",
            training_ref="training",
            resolve_material=resolve_material,
            verify_material=verify_material,
            approve_collection=lambda digest, ref: digest == permitted_batch
            and ref == "collection",
            approve_training=lambda digest, ref: digest == permitted_batch
            and ref == "training",
        )
        (root / "snapshot").write_text(snapshot, encoding="ascii")
    snapshot = (root / "snapshot").read_text(encoding="ascii")
    lineage = store.get("lineage", snapshot)
    require(len(lineage["batch"][0]) == len(SAMPLES))
    require(len(dict(lineage["split"].assignments)) == len(FAMILIES))
    collection_sha = lineage["collection_evidence"]
    batch_sha = lineage["batch_sha256"]

    def verify_all_materials(received: dict[str, Any], verified: Material) -> bool:
        found = materials.get(received.get("artifact_id"))
        return found is not None and received == found[0] and verified == found[1]

    registry = DatasetRegistry(root / "datasets.sqlite")
    stack.callback(registry.close)
    source_refs = []
    for pick, material in zip(
        selections, [materials[x["output_id"]][1] for x in SAMPLES]
    ):
        use = RetainedFeedbackUse(
            dep,
            tether_store,
            verify_material=verify_all_materials,
            approve_use=lambda request: request.snapshot_sha256 == snapshot
            and request.batch_sha256 == batch_sha
            and request.collection_receipt_sha256 == collection_sha
            and request.purpose
            in {
                "feedback_projection",
                "dataset_materialization",
                "optimization",
                "evaluation",
            },
        )
        source_refs.append(
            RetainedSource(
                store,
                snapshot,
                pick,
                use,
                lambda key, destination: dict(
                    revision="local-only",
                    collection_allowed=True,
                    use_allowed=True,
                    export_allowed=False,
                    current_target=True,
                )
                if len(key) == 64 and destination == f"local-dataset:{DATASET}"
                else {},
            )
        )
    return apps, source_refs, registry, dep.modules["tether.admission"].Rejected


def batch_state(root: Path) -> dict[str, bytes]:
    value = json.loads((root / "batches.json").read_bytes())
    require(set(value) == {"optimization", "evaluation"})
    return {purpose: manifest.encode() for purpose, manifest in value.items()}


def source_items(registry: Any, source_refs: list[Any]) -> dict[str, Any]:
    by_identity = {}
    for source in source_refs:
        selection = source.selection
        evidence = source.use.tether_store.evidence(
            selection.namespace, selection.feedback_id
        )
        event = next(
            row["event"]
            for row in evidence["revisions"]
            if row["event"]["revision"] == selection.revision
            and row["event_sha256"] == selection.event_sha256
        )
        identity = sha(
            canonical(
                dict(
                    namespace=event["namespace"],
                    feedback_id=event["feedback_id"],
                    actor_id=event["actor_id"],
                    target=event["target"],
                )
            )
        )
        by_identity[identity] = source
    return {
        item_id: by_identity[identity]
        for item_id, identity in registry.db.execute(
            "SELECT item_id,source FROM items ORDER BY item_id"
        )
    }


def make_batches(
    root: Path,
    registry: Any,
    source_refs: list[Any],
    dataset_batch: Any,
    approve: Any,
) -> tuple[dict[str, bytes], tuple[tuple[Any, bytes], ...]]:
    source_by_item = source_items(registry, source_refs)
    descriptors = {
        item_id: json.loads(descriptor)
        for item_id, descriptor in registry.db.execute(
            "SELECT item_id,descriptor FROM items ORDER BY item_id"
        )
    }
    manifests: dict[str, bytes] = {}
    contents: list[tuple[Any, bytes]] = []
    for split, purpose in (("train", "optimization"), ("heldout", "evaluation")):
        selected = tuple(
            dataset_batch.Selection(item_id, source_by_item[item_id])
            for item_id, descriptor in descriptors.items()
            if descriptor["split"] == split
        )
        require(bool(selected))
        manifest, batch_contents = dataset_batch.capture(
            registry,
            selected,
            purpose=purpose,
            approve=approve,
            permission_ref=REF,
        )
        manifests[purpose] = manifest
        contents.extend(batch_contents)
    (root / "batches.json").write_bytes(
        canonical(
            {purpose: manifest.decode() for purpose, manifest in manifests.items()}
        )
    )
    return manifests, tuple(contents)


def read_batches(
    root: Path,
    registry: Any,
    source_refs: list[Any],
    dataset_batch: Any,
    approve: Any,
    *,
    wrong_purpose: bool = False,
) -> tuple[tuple[Any, bytes], ...]:
    manifests = batch_state(root)
    source_by_item = source_items(registry, source_refs)
    contents: list[tuple[Any, bytes]] = []
    for purpose in ("optimization", "evaluation"):
        manifest = manifests[purpose]
        body = json.loads(manifest)
        selected = tuple(
            dataset_batch.Selection(
                row["item"]["item_id"], source_by_item[row["item"]["item_id"]]
            )
            for row in body["items"]
        )
        selected_purpose = (
            ("evaluation" if purpose == "optimization" else "optimization")
            if wrong_purpose
            else purpose
        )
        try:
            contents.extend(
                dataset_batch.read(
                    manifest,
                    registry,
                    selected,
                    purpose=selected_purpose,
                    approve=approve,
                    permission_ref=REF,
                )
            )
        except ValueError:
            continue
    return tuple(contents)


@feedback_stage(FeedbackStage.WORKER)
def worker(root: Path, tether: Path, refinery: Path, phase: str) -> None:
    verify_sources(tether, refinery)
    root = root.resolve()
    with ExitStack() as stack:
        network = stack.enter_context(
            patch("socket.socket", side_effect=AssertionError("network forbidden"))
        )
        apps, sources, registry, rejected = open_refinery(
            root, tether, refinery, phase == "prepare", stack
        )

        from refinery import dataset_batch as batch
        from refinery import dataset_materialization as dataset_materialization

        permission_checks = 0
        input_hashes = {sha(canonical(sample["task"])) for sample in SAMPLES}
        output_hashes = {sha(sample["answer"]) for sample in SAMPLES}

        def approve(descriptor: dict[str, Any], purpose: str, reference: str) -> bool:
            nonlocal permission_checks
            permission_checks += 1
            if phase == "crash" and purpose == "materialize" and permission_checks == 2:
                require(registry.db.in_transaction)
                require(
                    registry.db.execute("SELECT count(*) FROM items").fetchone() == (1,)
                )
                os._exit(70)
            return (
                phase != "denied_consent"
                and reference == REF
                and descriptor["output_sha256"] in output_hashes
                and descriptor["input_sha256"] in input_hashes
                and purpose in {"materialize", "evaluation", "optimization", "withdraw"}
            )

        if phase in {"materialize", "crash"}:
            if phase == "crash":
                registry.materialize(
                    sources[0], DATASET, approve=approve, permission_ref=REF
                )
                raise ValueError("materialization crash point escaped")
            for source in sources:
                registry.materialize(
                    source, DATASET, approve=approve, permission_ref=REF
                )
            _, contents = make_batches(root, registry, sources, batch, approve)
            write_read_receipt(root, phase, contents)
        elif phase == "duplicate_add":
            for index, (app, sample) in enumerate(zip(apps, SAMPLES)):
                raw = reaction(False, f"Ev{index}Add", message_ts=sample["message_ts"])
                require(app.react(raw, signature(raw)) == "duplicate")
        elif phase in {"remove", "duplicate_remove"}:
            expected = "invalidated" if phase == "remove" else "duplicate"
            for index, (app, sample) in enumerate(zip(apps, SAMPLES)):
                raw = reaction(
                    True, f"Ev{index}Remove", message_ts=sample["message_ts"]
                )
                require(app.react(raw, signature(raw)) == expected)
        elif phase == "delayed_add":
            for index, (app, sample) in enumerate(zip(apps, SAMPLES)):
                for event_id in (f"Ev{index}Add", f"Ev{index}LateAdd"):
                    raw = reaction(False, event_id, message_ts=sample["message_ts"])
                    try:
                        app.react(raw, signature(raw))
                    except rejected:
                        continue
                    raise ValueError("Removed reaction became eligible again")
        elif phase == "withdraw":
            for manifest in batch_state(root).values():
                body = json.loads(manifest)
                for row in body["items"]:
                    registry.withdraw(
                        row["item"]["item_id"], approve=approve, permission_ref=REF
                    )
        elif phase != "prepare":
            _manifests = batch_state(root)
            if phase == "mutant":
                stack.enter_context(
                    patch.object(registry, "available", return_value=None)
                )
            contents = read_batches(
                root,
                registry,
                sources,
                batch,
                approve,
                wrong_purpose=phase == "wrong_purpose",
            )
            write_read_receipt(root, phase, contents)
        for _app in apps:
            network.assert_not_called()


def canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()


def write_read_receipt(
    root: Path, phase: str, contents: tuple[tuple[Any, bytes], ...]
) -> None:
    # Observe the bytes crossing the Registry read boundary, not its explanation.
    receipt = [[sha(canonical(text)), sha(answer)] for text, answer in contents]
    (root / (phase + ".json")).write_bytes(canonical(receipt))


@feedback_stage(FeedbackStage.BATCH_READBACK)
def observe(root: Path, refinery: Path) -> dict[str, Any]:
    """Recompute the six-family materialized cohort from independent SQLite rows."""
    dataset_rows = rows(
        root / "datasets.sqlite",
        "SELECT item_id,descriptor,input,output,receipt FROM items ORDER BY item_id",
    )
    require(len(dataset_rows) == len(SAMPLES))
    event_rows = rows(
        root / "feedback.sqlite",
        "SELECT identity,revision,digest,body FROM feedback_revisions ORDER BY identity",
    )
    require(len(event_rows) == len(SAMPLES))
    events: dict[str, tuple[str, str, dict[str, Any]]] = {}
    for identity, revision, event_sha, event_body in event_rows:
        require(revision == "1" and sha(event_body) == event_sha)
        event = json.loads(event_body)
        require(event["actor_id"] == ACTOR and event["judgment"] == "thumbs_up")
        artifact_id = event["target"]["artifact_id"]
        require(artifact_id not in events)
        expected_identity = sha(
            canonical(
                dict(
                    namespace=event["namespace"],
                    feedback_id=event["feedback_id"],
                    actor_id=ACTOR,
                    target=event["target"],
                )
            )
        )
        require(bool(identity))
        events[artifact_id] = (expected_identity, event_sha, event)
    require(set(events) == {sample["output_id"] for sample in SAMPLES})

    snapshot = (root / "snapshot").read_text(encoding="ascii")
    old_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(refinery))
    try:
        from refinery import storage

        store = storage.Store(root / "refinery.sqlite")
        try:
            _, split = store.lineage(snapshot)
            lineage = store.get("lineage", snapshot)
            require(lineage["batch_sha256"] == sha(storage.pack(lineage["batch"])))
            require(len(lineage["batch"][0]) == len(SAMPLES))
            assignments = dict(split.assignments)
            require(set(assignments) == set(FAMILIES))
            require(set(assignments.values()) == {"train", "heldout"})
        finally:
            store.close()
    finally:
        sys.path.remove(str(refinery))
        sys.dont_write_bytecode = old_dont_write

    materialized: dict[str, tuple[dict[str, Any], bytes, bytes, bytes]] = {}
    for (
        item_id,
        descriptor_bytes,
        input_bytes,
        output_bytes,
        receipt_bytes,
    ) in dataset_rows:
        descriptor = json.loads(descriptor_bytes)
        require(canonical(descriptor) == descriptor_bytes)
        require(
            item_id
            == descriptor["item_id"]
            == sha(
                canonical(
                    {key: val for key, val in descriptor.items() if key != "item_id"}
                )
            )
        )
        materialized[item_id] = (
            descriptor,
            input_bytes,
            output_bytes,
            receipt_bytes,
        )

    family_splits: dict[str, str] = {}
    for sample in SAMPLES:
        identity, event_sha, event = events[sample["output_id"]]
        target = event["target"]
        require(
            all(
                target[key] == expected
                for key, expected in {
                    "artifact_id": sample["output_id"],
                    "artifact_revision": 1,
                    "artifact_sha256": sha(sample["answer"]),
                    "task_id": f"task-{sample['output_id']}",
                    "task_revision": 1,
                    "message_id": sample["message_ts"],
                    "delivery_operation_id": "delivery",
                    "workspace_id": WORKSPACE,
                    "channel_id": CHANNEL,
                    "thread_id": THREAD,
                }.items()
            )
        )
        matches = [
            row
            for row in materialized.values()
            if row[0]["source_identity_sha256"] == identity
        ]
        require(len(matches) == 1)
        item, input_bytes, output_bytes, _ = matches[0]
        expected_family = sha(canonical({"refinery_source_family": sample["family"]}))
        expected_split = (
            "heldout"
            if int(sha(canonical([SEED, sample["family"]])), 16) % 10 < 2
            else "train"
        )
        require(assignments[sample["family"]] == expected_split)
        require(
            item["family_sha256"] == expected_family and item["split"] == expected_split
        )
        require(item["dataset"] == DATASET)
        require(input_bytes == canonical(sample["task"]))
        require(output_bytes == sample["answer"])
        require(item["input_sha256"] == sha(input_bytes))
        require(item["output_sha256"] == sha(output_bytes))
        family_splits[expected_family] = item["split"]

    require(len(family_splits) == len(FAMILIES))
    require(set(family_splits.values()) == {"train", "heldout"})
    require(
        len({row[0]["input_sha256"] for row in materialized.values()}) == len(SAMPLES)
    )

    manifests = batch_state(root)
    union: set[str] = set()
    read_rows: list[list[str]] = []
    manifest_hashes = {}
    for purpose in ("optimization", "evaluation"):
        manifest = manifests[purpose]
        body = json.loads(manifest)
        require(body["purpose"] == purpose)
        expected_split = {"optimization": "train", "evaluation": "heldout"}[purpose]
        for row in body["items"]:
            descriptor = row["item"]
            item_id = descriptor["item_id"]
            require(item_id in materialized and item_id not in union)
            union.add(item_id)
            require(descriptor["split"] == expected_split)
            stored = materialized[item_id]
            require(row["snapshot_sha256"] == snapshot)
            require(row["receipt_sha256"] == sha(stored[3]))
            read_rows.append([descriptor["input_sha256"], descriptor["output_sha256"]])
        manifest_hashes[purpose] = sha(manifest)
    require(union == set(materialized))
    expected_receipt = canonical(read_rows)
    require((root / "materialize.json").read_bytes() == expected_receipt)
    replay_path = root / "replay.json"
    if replay_path.exists():
        require(replay_path.read_bytes() == expected_receipt)
    for table in ("budgets", "experiments", "attempts", "activations"):
        require(
            rows(root / "refinery.sqlite", "SELECT count(*) FROM " + table) == [(0,)]
        )
    return {
        "materialized_items": len(materialized),
        "family_count": len(family_splits),
        "train_families": sum(value == "train" for value in family_splits.values()),
        "heldout_families": sum(value == "heldout" for value in family_splits.values()),
        "cross_family_leakage": "none",
        "manifest_sha256": manifest_hashes,
        "materialized_readback_sha256": sha(expected_receipt),
        "snapshot_sha256": snapshot,
    }


def reaction_rows(root: Path) -> dict[str, list[Any]]:
    return {
        table: rows(root / "feedback.sqlite", "SELECT * FROM " + table)
        for table in (
            "feedback_revisions",
            "feedback_heads_v2",
            "feedback_deliveries",
            "feedback_invalidations",
            "feedback_invalidation_events",
            "feedback_invalidation_state",
        )
    }


@feedback_stage(FeedbackStage.SOURCE)
def verify_tether_source(tether: Path) -> dict[str, Any]:
    manifest = json.loads(
        (ROOT / "scenarios/feedback-collection-current-v1.json").read_bytes()
    )
    require(manifest["version"] == "runspindle.feedback-hero.v1")
    item: dict[str, Any] = manifest["sources"]["tether"]
    require(
        subprocess.run(
            [
                "git",
                "-C",
                str(ROOT),
                "merge-base",
                "--is-ancestor",
                manifest["composition_base"],
                "HEAD",
            ],
            check=False,
            timeout=30,
        ).returncode
        == 0
    )
    lock = {
        component["component"]: component
        for component in json.loads((ROOT / "composition.lock.json").read_bytes())[
            "components"
        ]
    }
    source = tether.absolute()
    require(source.is_dir() and not source.is_symlink())
    require(item["base"] == lock["tether"]["commit"])
    require(
        git(ROOT, "ls-files", "--stage", "--", "components/tether").startswith(
            "160000 " + item["base"] + " 0\t"
        )
    )
    require(git(source, "rev-parse", "HEAD") == item["commit"])
    require(not git(source, "status", "--porcelain"))
    require(not git(source, "ls-files", "--others"))
    for base, head in (
        (item["base"], item["commit"]),
        (item["commit"], item["merged_ancestry"]),
    ):
        require(
            subprocess.run(
                ["git", "-C", str(source), "merge-base", "--is-ancestor", base, head],
                check=False,
                timeout=30,
            ).returncode
            == 0
        )
    for path, digest in item["files"].items():
        file = source / path
        require(
            file.is_file()
            and not file.is_symlink()
            and sha(file.read_bytes()) == digest
        )
    return item


@feedback_stage(FeedbackStage.TETHER_ONLY)
def run_tether_only(tether: Path) -> dict[str, Any]:
    """Exercise signed Tether collection without importing Refinery modules."""
    tether = tether.absolute()
    source = verify_tether_source(tether)
    require("refinery" not in sys.modules)
    results = []
    with tempfile.TemporaryDirectory(prefix="tether-feedback-hero-") as directory:
        root = Path(directory).resolve()
        old_dont_write = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(tether))
        try:
            modules = {
                "tether." + name: importlib.import_module("tether." + name)
                for name in (
                    "admission",
                    "journal",
                    "feedback",
                    "testing",
                    "slack_ingress",
                    "slack_feedback",
                )
            }
            require("refinery" not in sys.modules)
            payload = modules["tether.testing"].Payload(
                ANSWER.decode(),
                (
                    modules["tether.testing"].Attachment(
                        "artifact", "answer.txt", ANSWER
                    ),
                ),
            )
            for repeat in range(2):
                case = root / str(repeat)
                case.mkdir()
                with ExitStack() as stack:
                    app, target, _ = open_tether(
                        case,
                        SimpleNamespace(modules=modules),
                        stack,
                        payload,
                        sha(ANSWER),
                        True,
                        task_id="task-artifact",
                    )
                    observed = rows(
                        case / "feedback.sqlite",
                        "SELECT identity,revision,digest,body FROM feedback_revisions",
                    )
                    require(len(observed) == 1)
                    identity, revision, digest, body = observed[0]
                    event = json.loads(body)
                    feedback_id = "reaction:" + sha(
                        modules["tether.admission"].canonical(
                            [app.namespace, ACTOR, MESSAGE, "thumbs_up"]
                        )
                    )
                    require(revision == "1" and sha(body) == digest)
                    require(event["actor_id"] == ACTOR)
                    require(event["judgment"] == "thumbs_up")
                    require(event["target"]["artifact_id"] == "artifact")
                    require(event["target"]["artifact_revision"] == 1)
                    require(event["target"]["artifact_sha256"] == sha(ANSWER))
                    require(bool(identity))
                    require(target["artifact_sha256"] == sha(ANSWER))
                    head_query = (
                        "SELECT revision,deleted,conflict FROM feedback_heads_v2 "
                        "WHERE identity='" + identity + "'"
                    )
                    require(rows(case / "feedback.sqlite", head_query) == [("1", 0, 0)])
                    evidence = app.store.evidence(app.namespace, feedback_id)
                    require(
                        not evidence["collection_allowed"]
                        and not evidence["training_allowed"]
                    )
                    raw = reaction(False)
                    require(app.react(raw, signature(raw)) == "duplicate")
                    conflicting = reaction(False, "EvConflict")
                    require(
                        app.react(conflicting, signature(conflicting)) == "conflict"
                    )
                    require(
                        rows(
                            case / "feedback.sqlite",
                            "SELECT identity,revision,digest,body FROM feedback_revisions",
                        )
                        == observed
                    )
                    require(rows(case / "feedback.sqlite", head_query) == [("1", 0, 1)])
                    evidence = app.store.evidence(app.namespace, feedback_id)
                    require(evidence["state"] == "conflicted")
                    require(
                        not evidence["collection_allowed"]
                        and not evidence["training_allowed"]
                    )
                    attempts = rows(
                        case / "journal.sqlite",
                        "SELECT count(*) FROM provider_attempts",
                    )[0][0]
                    require(attempts == 1)
                    results.append(
                        dict(
                            identity=identity,
                            revision=revision,
                            digest=digest,
                            provider_attempts=attempts,
                            retained_revisions=len(observed),
                            duplicate_callback="unchanged",
                            conflict="quarantined",
                        )
                    )
                require("refinery" not in sys.modules)
            require(results[0] == results[1])
        finally:
            sys.path.remove(str(tether))
            sys.dont_write_bytecode = old_dont_write
    return dict(
        lane="H10.tether_only_signed_feedback",
        status="passed",
        repeat_runs=2,
        independently_observed=True,
        collection_authority="denied",
        training_authority="denied",
        refinery_imported=False,
        replay=results[0],
        sources={"tether": source["commit"]},
    )


@feedback_stage(FeedbackStage.FAMILY_SPLIT)
def verify_family_split(refinery: Path) -> dict[str, Any]:
    """Qualify deterministic family grouping in the pinned Refinery lineage API."""
    old_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(refinery))
    try:
        from refinery.lineage import (
            THUMBS_UP_GOLD_RULE,
            Feedback,
            OutputRevision,
            SourceRevision,
            build_dataset,
            digest,
            lock_split,
        )

        sources, outputs, feedback = [], [], []
        family_ids = (
            "family-0",
            "family-1",
            "family-7",
            "family-2",
            "family-3",
            "family-4",
        )
        for index in range(12):
            family = family_ids[index // 2]
            source_id = f"source-{index}"
            output_id = f"output-{index}"
            source_bytes = f"task {index}".encode()
            output_bytes = f"answer {index}".encode()
            sources.append(
                SourceRevision(
                    source_id,
                    "1",
                    family,
                    source_bytes,
                    digest(source_bytes),
                    complete=index != 0,
                )
            )
            outputs.append(
                OutputRevision(
                    output_id,
                    "1",
                    "summary",
                    source_id,
                    "1",
                    digest(source_bytes),
                    output_bytes,
                    digest(output_bytes),
                )
            )
            feedback.append(
                Feedback(
                    f"feedback-{index}",
                    ACTOR,
                    output_id,
                    "1",
                    digest(output_bytes),
                    THUMBS_UP_GOLD_RULE,
                    "thumbs_up",
                )
            )
        dataset = build_dataset(
            sources, outputs, feedback, (), verify_actor=lambda row: ACTOR
        )
        require(dataset.excluded_counts.get("incomplete_context") == 1)
        split = lock_split(dataset, seed=SEED)
        repeated = lock_split(
            build_dataset(
                reversed(sources),
                reversed(outputs),
                reversed(feedback),
                (),
                verify_actor=lambda row: ACTOR,
            ),
            seed=SEED,
        )
        require(split == repeated)
        assignments = dict(split.assignments)
        require(len(assignments) == 6)
        require(set(assignments.values()) == {"train", "heldout"})
        require(
            all(
                assignments[example.source.family_id] in {"train", "heldout"}
                for example in dataset.examples
            )
        )
        first_family = split.assignments[0][0]
        mutated = dict(split.assignments)
        mutated[first_family] = (
            "heldout" if mutated[first_family] == "train" else "train"
        )
        forged = type(split)(
            split.dataset_sha256,
            split.seed,
            tuple(sorted(mutated.items())),
            split.sha256,
        )
        try:
            forged.verify(dataset)
        except ValueError:
            mutation_detected = True
        else:
            mutation_detected = False
        require(mutation_detected)
        return {
            "status": "passed",
            "evidence_scope": "pinned_lineage_split_contract_before_materialization",
            "family_count": len(assignments),
            "train_families": sum(value == "train" for value in assignments.values()),
            "heldout_families": sum(
                value == "heldout" for value in assignments.values()
            ),
            "split_sha256": split.sha256,
            "dataset_sha256": split.dataset_sha256,
            "input_order_stable": True,
            "cross_family_leakage": "none",
            "missing_context": "quarantined",
            "mutation_detected": mutation_detected,
        }
    finally:
        sys.path.remove(str(refinery))
        sys.dont_write_bytecode = old_dont_write


BATCH_WORKER_STAGES = {
    "prepare": FeedbackStage.BATCH_PREPARE,
    "materialize": FeedbackStage.BATCH_MATERIALIZE,
    "crash": FeedbackStage.BATCH_CRASH,
    "duplicate_add": FeedbackStage.BATCH_DUPLICATE_ADD,
    "replay": FeedbackStage.BATCH_REPLAY,
    "wrong_purpose": FeedbackStage.BATCH_WRONG_PURPOSE,
    "denied_consent": FeedbackStage.BATCH_DENIED_CONSENT,
    "remove": FeedbackStage.BATCH_REMOVE,
    "duplicate_remove": FeedbackStage.BATCH_DUPLICATE_REMOVE,
    "delayed_add": FeedbackStage.BATCH_DELAYED_ADD,
    "source_revoked": FeedbackStage.BATCH_SOURCE_REVOKED,
    "withdraw": FeedbackStage.BATCH_WITHDRAW,
    "withdrawn": FeedbackStage.BATCH_WITHDRAWN,
    "mutant": FeedbackStage.BATCH_MUTANT,
}


@feedback_stage(FeedbackStage.BATCH_FOLLOWUP)
def run_joint(tether: Path, refinery: Path) -> dict[str, Any]:
    tether, refinery = tether.absolute(), refinery.absolute()
    sources = verify_sources(tether, refinery)["sources"]
    split_evidence = verify_family_split(refinery)
    results = []
    with tempfile.TemporaryDirectory(prefix="feedback-dataset-hero-") as directory:
        root = Path(directory).resolve()

        def invoke(case: Path, phase: str) -> None:
            case.mkdir(mode=0o700, exist_ok=True)
            command = [
                sys.executable,
                "-I",
                *(["-O"] if sys.flags.optimize else []),
                "-B",
                "-X",
                "pycache_prefix=" + str(root / "empty-cache"),
                str(Path(__file__).resolve()),
                "--worker",
                phase,
                "--directory",
                str(case),
                "--tether",
                str(tether),
                "--refinery",
                str(refinery),
            ]
            stage = BATCH_WORKER_STAGES[phase]
            with feedback_stage(stage):
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    timeout=20,
                )
                expected = 70 if phase == "crash" else 0
                if completed.returncode != expected:
                    note_feedback_failure(stage, FeedbackCode.WORKER_EXIT)
                    raise ValueError("feedback worker failed")

        for repeat in range(2):
            case = root / str(repeat)
            invoke(case, "prepare")
            effects = {
                sample["index"]: rows(
                    case / f"tether-{sample['index']}" / "journal.sqlite",
                    "SELECT * FROM provider_attempts",
                )
                for sample in SAMPLES
            }
            require(all(len(attempts) == 1 for attempts in effects.values()))
            if repeat == 0:
                invoke(case, "crash")
                require(
                    rows(case / "datasets.sqlite", "SELECT count(*) FROM items")
                    == [(0,)]
                )
                require(not (case / "batches.json").exists())
            invoke(case, "materialize")
            first = observe(case, refinery)
            receipt = (case / "materialize.json").read_bytes()
            require(len(json.loads(receipt)) == len(SAMPLES))
            retained_add = reaction_rows(case)
            invoke(case, "duplicate_add")
            require(reaction_rows(case) == retained_add)
            invoke(case, "materialize")
            invoke(case, "replay")
            require(observe(case, refinery) == first)
            require((case / "replay.json").read_bytes() == receipt)
            for phase in ("wrong_purpose", "denied_consent"):
                invoke(case, phase)
                require((case / (phase + ".json")).read_bytes() == b"[]")
            if repeat == 0:
                invoke(case, "remove")
                retained_removal = reaction_rows(case)
                require(len(retained_removal["feedback_invalidations"]) == len(SAMPLES))
                require(
                    len(retained_removal["feedback_invalidation_events"])
                    == len(SAMPLES)
                )
                require(
                    retained_removal["feedback_revisions"]
                    == retained_add["feedback_revisions"]
                )
                invoke(case, "duplicate_remove")
                require(reaction_rows(case) == retained_removal)
                invoke(case, "delayed_add")
                require(reaction_rows(case) == retained_removal)
                invoke(case, "source_revoked")
                require((case / "source_revoked.json").read_bytes() == b"[]")
            else:
                invoke(case, "withdraw")
                invoke(case, "withdrawn")
                require((case / "withdrawn.json").read_bytes() == b"[]")
                invoke(case, "mutant")
                require((case / "mutant.json").read_bytes() == receipt)
                require(
                    rows(case / "datasets.sqlite", "SELECT count(*) FROM withdrawals")
                    == [(len(SAMPLES),)]
                )
            require(
                rows(case / "datasets.sqlite", "SELECT count(*) FROM items")
                == [(len(SAMPLES),)]
            )
            require(
                {
                    sample["index"]: rows(
                        case / f"tether-{sample['index']}" / "journal.sqlite",
                        "SELECT * FROM provider_attempts",
                    )
                    for sample in SAMPLES
                }
                == effects
            )
            results.append(first)
        require(results[0] == results[1])
    return dict(
        lane="H10.materialized_feedback_batch",
        status="passed",
        repeat_runs=2,
        invalid_signature="denied",
        duplicate_callbacks="unchanged",
        delayed_add_after_removal="denied",
        wrong_purpose="denied",
        missing_dataset_consent="denied",
        source_revocation="denied",
        local_withdrawal="denied",
        mutation_detected=True,
        crash_before_commit="rolled_back",
        replay=results[0],
        sources={name: source["commit"] for name, source in sources.items()},
        family_split=split_evidence,
        materialized_dataset_items=len(SAMPLES),
        materialized_families=len(FAMILIES),
        materialized_cross_family_leakage="none",
        system_acceptance="blocked",
    )


def run(tether: Path, refinery: Path) -> dict[str, Any]:
    tether_result = run_tether_only(tether)
    result = run_joint(tether, refinery)
    result["tether_only"] = tether_result
    return result


@feedback_diagnostic_scope()
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tether", type=Path, default=ROOT / "components/tether")
    parser.add_argument("--refinery", type=Path, default=ROOT / "components/refinery")
    parser.add_argument("--worker", choices=PHASES)
    parser.add_argument(
        "--mode", choices=("tether-only", "joint", "all"), default="all"
    )
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    try:
        if args.worker:
            require(args.directory is not None)
            worker(args.directory, args.tether, args.refinery, args.worker)
        else:
            result = (
                run_tether_only(args.tether)
                if args.mode == "tether-only"
                else run_joint(args.tether, args.refinery)
                if args.mode == "joint"
                else run(args.tether, args.refinery)
            )
            print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as error:
        report_feedback_failure(error)
        print(
            json.dumps(
                {
                    "lane": "H10.materialized_feedback_batch",
                    "status": "failed",
                    "reason": "bounded_validation_error",
                }
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
