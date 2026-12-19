#!/usr/bin/env python3
"""H10 retained-feedback seam: real pinned stores, synthetic external adapters."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import ExitStack, closing, contextmanager
from enum import StrEnum
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import feedback_diagnostics
from tools.feedback_diagnostic_context import FEEDBACK_FAILURE as _failure

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "scenarios/feedback-collection-current-v1.json"


class FeedbackStage(StrEnum):
    ENTRY = "h10_entry"
    SOURCE = "h10_source"
    LEGACY_PREPARE = "h10_legacy_prepare"
    LEGACY_COLLECT = "h10_legacy_collect"
    LEGACY_READBACK = "h10_legacy_readback"
    LEGACY_FOLLOWUP = "h10_legacy_followup"
    LEGACY_REPEAT_CHECK = "h10_legacy_repeat_check"
    LEGACY_RECOVERY_CHECK = "h10_legacy_recovery_check"
    LEGACY_SCHEMA_CHECK = "h10_legacy_schema_check"
    LEGACY_OUTCOME_CHECK = "h10_legacy_outcome_check"
    TETHER_ONLY = "h10_tether_only"
    FAMILY_SPLIT = "h10_family_split"
    BATCH_PREPARE = "h10_batch_prepare"
    BATCH_MATERIALIZE = "h10_batch_materialize"
    BATCH_CRASH = "h10_batch_crash"
    BATCH_DUPLICATE_ADD = "h10_batch_duplicate_add"
    BATCH_REPLAY = "h10_batch_replay"
    BATCH_WRONG_PURPOSE = "h10_batch_wrong_purpose"
    BATCH_DENIED_CONSENT = "h10_batch_denied_consent"
    BATCH_REMOVE = "h10_batch_remove"
    BATCH_DUPLICATE_REMOVE = "h10_batch_duplicate_remove"
    BATCH_DELAYED_ADD = "h10_batch_delayed_add"
    BATCH_SOURCE_REVOKED = "h10_batch_source_revoked"
    BATCH_WITHDRAW = "h10_batch_withdraw"
    BATCH_WITHDRAWN = "h10_batch_withdrawn"
    BATCH_MUTANT = "h10_batch_mutant"
    BATCH_READBACK = "h10_batch_readback"
    BATCH_FOLLOWUP = "h10_batch_followup"
    WORKER = "h10_worker"


class FeedbackCode(StrEnum):
    FAILED = "failed"
    VALIDATION = "validation"
    WORKER_UNEXPECTED_SUCCESS = "worker_unexpected_success"
    WORKER_EXIT_1 = "worker_exit_1"
    WORKER_EXIT_2 = "worker_exit_2"
    WORKER_SIGNALLED = "worker_signalled"
    WORKER_EXIT_OTHER = "worker_exit_other"
    WORKER_TIMEOUT = "worker_timeout"
    WORKER_START_FAILED = "worker_start_failed"
    TIMEOUT = "timeout"
    IO = "io"


def _code(error: Exception) -> FeedbackCode:
    if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
        return FeedbackCode.TIMEOUT
    if isinstance(error, OSError):
        return FeedbackCode.IO
    if isinstance(error, (AssertionError, ValueError)):
        return FeedbackCode.VALIDATION
    return FeedbackCode.FAILED


def note_feedback_failure(stage: FeedbackStage, code: FeedbackCode) -> None:
    if _failure.get() is None:
        _failure.set((stage, code))


@contextmanager
def feedback_diagnostic_scope() -> Iterator[None]:
    token = _failure.set(None)
    try:
        yield
    finally:
        _failure.reset(token)


@contextmanager
def feedback_stage(stage: FeedbackStage) -> Iterator[None]:
    try:
        yield
    except Exception as error:
        note_feedback_failure(stage, _code(error))
        raise


def run_feedback_worker(
    command: list[str],
    *,
    stage: FeedbackStage,
    expected: int,
    timeout: int,
    environment: dict[str, str] | None = None,
) -> None:
    """Retain the exact #175 phase and the fixed #195 worker exit category."""
    with feedback_stage(stage):
        try:
            feedback_diagnostics.run_feedback_worker(
                command,
                stage=stage,
                expected=expected,
                timeout=timeout,
                environment=environment,
            )
        except feedback_diagnostics.FeedbackDiagnostic as error:
            note_feedback_failure(stage, FeedbackCode(error.code))
            raise ValueError("feedback worker failed") from None


def report_feedback_failure(error: Exception) -> None:
    stage, code = _failure.get() or (FeedbackStage.ENTRY, _code(error))
    print(
        json.dumps(
            {
                "type": "verification_diagnostic",
                "version": 1,
                "stage": stage,
                "code": code,
            }
        ),
        file=sys.stderr,
    )


def require(value: object) -> None:
    if not value:
        raise ValueError("feedback hero invariant failed")


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), *args], text=True, timeout=30
    ).strip()


@feedback_stage(FeedbackStage.SOURCE)
def verify_sources(tether: Path, refinery: Path) -> dict[str, Any]:
    manifest = json.loads(MANIFEST.read_bytes())
    require(manifest["version"] == "runspindle.feedback-hero.v1")
    require(set(manifest["sources"]) == {"tether", "refinery"})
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
        ).returncode
        == 0
    )
    lock = {
        x["component"]: x
        for x in json.loads((ROOT / "composition.lock.json").read_bytes())["components"]
    }
    for name, source in (("tether", tether), ("refinery", refinery)):
        item = manifest["sources"][name]
        require(source.is_dir() and not source.is_symlink())
        require(git(source, "rev-parse", "HEAD") == item["commit"])
        require(item["base"] == lock[name]["commit"])
        require(
            git(ROOT, "ls-files", "--stage", "--", "components/" + name).startswith(
                "160000 " + item["base"] + " 0\t"
            )
        )
        require(not git(source, "status", "--porcelain"))
        # The entire root is on sys.path, so ignored top-level files can also
        # shadow stdlib imports. Reject ALL untracked root bytes, not merely
        # package files or a suffix allowlist. Sources must be pristine/cache-free.
        require(not git(source, "ls-files", "--others"))
        require(
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(source),
                    "merge-base",
                    "--is-ancestor",
                    item["base"],
                    item["commit"],
                ],
                check=False,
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
        require(
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(source),
                    "merge-base",
                    "--is-ancestor",
                    item["commit"],
                    item["merged_ancestry"],
                ],
                check=False,
            ).returncode
            == 0
        )
    pin = json.loads((refinery / "dependencies/tether-feedback.json").read_bytes())
    require(pin["commit"] == manifest["sources"]["tether"]["commit"])
    return cast(dict[str, Any], manifest)


def rows(path: Path, query: str) -> list[Any]:
    require(path.is_file())
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(query).fetchall()


def fixture(
    root: Path, tether: Path, refinery: Path, stack: ExitStack
) -> dict[str, Any]:
    # Each worker starts with an empty temporary pycache prefix and -B. No test
    # modules or fake collection implementations are imported.
    sys.path.insert(0, str(refinery))
    from refinery import storage
    from refinery.feedback_collection import Material, SelectedFeedback
    from refinery.lineage import (
        Feedback,
        GoldRule,
        OutputRevision,
        SourceRevision,
        digest,
    )

    legacy: Any = storage
    pack = legacy.pack
    from refinery.tether_dependency import TetherDependency

    dep = TetherDependency(tether)
    # The real constructors must resolve the verified new schema snapshot.
    for family in ("admission", "journal"):
        require(
            dep.modules["tether." + family].open_store
            is dep.modules["tether.schema"].open_store
        )
    require(
        dep.modules["tether.feedback"].open_feedback_store
        is dep.modules["tether.feedback_schema"].open_feedback_store
    )
    from refinery import schema

    require(
        Path(schema.__file__).resolve() == (refinery / "refinery/schema.py").resolve()
    )
    a, j, f, t = (
        dep.modules["tether." + n]
        for n in ("admission", "journal", "feedback", "testing")
    )
    identity = a.Identity("actor", "workspace", "channel", "thread")
    raw = a.canonical(
        dict(
            version="runspindle.tether.ingress.v1",
            event_id="event",
            message_id="input",
            actor_id="actor",
            workspace_id="workspace",
            channel_id="channel",
            thread_id="thread",
            revision=1,
            kind="create",
            text="Synthetic task",
            mirrored=False,
        )
    )
    grant = a.Grant(
        identity,
        digest(raw),
        "task",
        1,
        "operation",
        "policy",
        "host",
        1,
        "grant",
        "synthetic",
    )
    admission = a.Admission(
        str(root / "admission.sqlite"),
        lambda r, p: identity if p == digest(r) else None,
        lambda i, d: grant if i == identity and d == grant.event_digest else None,
    )
    stack.callback(admission.close)
    admission.ingest(raw, digest(raw))
    source = SourceRevision(
        "source", "1", "family", b"Synthetic task", digest(b"Synthetic task")
    )
    output = OutputRevision(
        "artifact",
        "1",
        "summary",
        "source",
        "1",
        source.sha256,
        b"Synthetic answer",
        digest(b"Synthetic answer"),
    )
    material = Material(source, output, "verified-material")
    payload = t.Payload(
        "Synthetic answer", (t.Attachment("artifact", "output.txt", output.content),)
    )
    delivery = a.canonical(
        dict(
            version="runspindle.envelope.v1",
            message_type="delivery_request",
            message_id="delivery-event",
            binding=dict(
                task_id="task",
                revision=1,
                operation_id="operation",
                policy_revision="policy",
                host_id="host",
                workspace_id="workspace",
                lease_epoch=1,
            ),
            payload=dict(
                artifact_id="artifact",
                artifact_revision=1,
                sha256=output.sha256,
                validator_revision="validator",
                account_id="account",
                destination_id="destination",
                delivery_operation_id="delivery",
            ),
        )
    )
    destination = t.Destination("workspace", "channel", "thread")
    journal = j.ProviderJournal(
        str(root / "journal.sqlite"),
        admission,
        lambda r, d: r == delivery and d == payload.digest(),
        lambda a, d: destination,
    )
    stack.callback(journal.close)
    provider = t.FakeSlack(destination, lambda: 100, lambda: "output-message")
    # Initial fixture preparation is the only simulated provider-send phase.
    if not (root / "prepared.json").exists():
        journal.send(delivery, payload, provider)
        journal.lookup(delivery, payload, provider)
    target = journal.retained_target(delivery, payload, "output-message")
    feedback = f.FeedbackStore(
        str(root / "feedback.sqlite"),
        journal,
        lambda r, p: identity if p == digest(r) else None,
        lambda i, e, t: f.FeedbackGrant(i, e, t, "retention-policy", "retention-grant"),
        lambda r, p, x: r == delivery and p == payload and x == target,
    )
    stack.callback(feedback.close)
    event = dict(
        version="runspindle.tether.feedback.v1",
        namespace="synthetic",
        event_id="feedback-event-1",
        feedback_id="feedback",
        revision=1,
        predecessor=None,
        actor_id="actor",
        workspace_id="workspace",
        channel_id="channel",
        thread_id="thread",
        kind="create",
        judgment="positive",
        correction=None,
        target=target,
    )
    raw_feedback = a.canonical(event)
    if not (root / "prepared.json").exists():
        feedback.ingest(raw_feedback, digest(raw_feedback), delivery, payload)
    selected = SelectedFeedback(
        "synthetic", "feedback", 1, digest(raw_feedback), "gold"
    )
    rules = (GoldRule("summary", "gold", ("positive", "correction")),)
    # Explicit synthetic grants are prepared from the selected immutable batch,
    # not accepted from whatever digest the collection callback proposes.
    judgment = Feedback(
        digest(pack(("synthetic", "feedback", 1, digest(raw_feedback)))),
        "actor",
        "artifact",
        "1",
        output.sha256,
        "gold",
        "positive",
        None,
    )
    batch = digest(pack(((source,), (output,), (judgment,), rules, "seed")))
    store = legacy.Store(root / "refinery.sqlite")
    stack.callback(store.close)
    return locals()


@feedback_stage(FeedbackStage.WORKER)
def worker(root: Path, tether: Path, refinery: Path, mode: str) -> None:
    verify_sources(tether, refinery)
    with ExitStack() as stack:
        network = stack.enter_context(
            patch("socket.socket", side_effect=AssertionError("network forbidden"))
        )
        x = fixture(root, tether, refinery, stack)
        if mode == "prepare":
            (root / "prepared.json").write_text(
                json.dumps(
                    {
                        "batch": x["batch"],
                        "event": sha(x["raw_feedback"]),
                        "artifact": x["output"].sha256,
                    }
                )
            )
            require(len(x["provider"].requests) == 2)
        else:
            from refinery.feedback_collection import collect

            prepared = json.loads((root / "prepared.json").read_bytes())
            require(prepared["batch"] == x["batch"])
            calls: list[list[str]] = []

            def consent(digest: str, ref: str) -> bool:
                calls.append([digest, ref])
                return digest == prepared["batch"] and ref in (
                    "collection-grant",
                    "training-grant",
                )

            training_calls = 0

            def training(digest: str, ref: str) -> bool:
                nonlocal training_calls
                training_calls += 1
                if mode == "crash" and training_calls == 3:
                    os._exit(
                        70
                    )  # Deliberate pre-commit interruption; parent checks rollback.
                return (
                    consent(digest, ref)
                    and ref == "training-grant"
                    and (mode != "revoked" or training_calls < 3)
                )

            if mode == "stale":
                event = dict(
                    x["event"],
                    revision=2,
                    predecessor=1,
                    event_id="feedback-event-2",
                    kind="edit",
                    judgment="negative",
                )
                raw = x["a"].canonical(event)
                x["feedback"].ingest(raw, sha(raw), x["delivery"], x["payload"])
            selections = (x["selected"],) * (2 if mode == "duplicate" else 1)
            if mode == "mutant":
                import types

                text = (refinery / "refinery/feedback_collection.py").read_text()
                anchor = "            recheck()\n"
                require(text.count(anchor) == 1)
                module: Any = types.ModuleType("refinery.hero_mutant")
                module.__package__ = "refinery"
                sys.modules[module.__name__] = module
                stack.callback(sys.modules.pop, module.__name__, None)
                exec(
                    compile(
                        text.replace(anchor, "            pass\n"),
                        "<deliberate-mutant>",
                        "exec",
                    ),
                    module.__dict__,
                )
                module.SelectedFeedback = type(x["selected"])
                module.Material = type(x["material"])
                collect = module.collect
                mode = "revoked"
            denied = False
            try:
                snapshot = collect(
                    x["store"],
                    x["dep"],
                    x["feedback"],
                    selections,
                    x["rules"],
                    seed="seed",
                    collection_ref="collection-grant",
                    training_ref="training-grant",
                    resolve_material=lambda target: x["material"],
                    verify_material=lambda target, material: target == x["target"]
                    and material == x["material"],
                    approve_collection=lambda d, r: consent(d, r)
                    and r == "collection-grant",
                    approve_training=training,
                )
            except ValueError:
                denied = True
                snapshot = None
            require(not x["provider"].requests)
            (root / "result.json").write_text(
                json.dumps(
                    {
                        "snapshot": snapshot,
                        "denied": denied,
                        "approval_calls": calls,
                        "provider_calls": 0,
                    }
                )
            )
        network.assert_not_called()


def evidence_digest(value: object, *, ensure_ascii: bool = True) -> str:
    return sha(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=ensure_ascii,
            allow_nan=False,
        ).encode()
    )


def verify_retained_identity(
    objects: list[Any], retained: list[Any], snapshot: str
) -> dict[str, Any]:
    # Reuse the composition's independent codec, not Refinery's serializer.
    from tools.maintained_scenarios import decode as component_decode

    decode: Any = component_decode
    records = {
        kind: (identity, digest, json.loads(p)) for kind, identity, digest, p in objects
    }
    require(
        len(objects) == 6
        and records.keys()
        == {"source", "output", "feedback", "rule", "lineage", "feedback_collection"}
    )
    for kind in ("feedback", "lineage", "feedback_collection"):
        identity, digest, _ = records[kind]
        require(identity == digest)

    values = {kind: decode(wire) for kind, (_, _, wire) in records.items()}
    lineage = values["lineage"]
    receipt = values["feedback_collection"]
    require(snapshot == records["lineage"][0])
    require(lineage["collection_evidence"] == records["feedback_collection"][0])
    require(
        evidence_digest(records["lineage"][2]["dict"]["batch"])
        == lineage["batch_sha256"]
        == receipt["batch_sha256"]
    )

    require(len(retained) == 1 and len(receipt["selected"]) == 1)
    identity, revision, digest, body = retained[0]
    event = json.loads(body)
    entry = receipt["selected"][0]
    selection = entry["selection"]
    require(
        identity
        == evidence_digest(
            [event["namespace"], event["feedback_id"]], ensure_ascii=False
        )
        and revision == str(event["revision"])
        and entry["state"] == "active"
        and entry["head_revision"] == event["revision"]
        and entry["target"] == event["target"]
    )
    require(
        (
            selection["namespace"],
            selection["feedback_id"],
            selection["revision"],
            selection["event_sha256"],
        )
        == (event["namespace"], event["feedback_id"], event["revision"], digest)
    )

    source, output, feedback, rule = (
        values[kind] for kind in ("source", "output", "feedback", "rule")
    )
    require(lineage["batch"] == ((source,), (output,), (feedback,), (rule,), "seed"))
    target = event["target"]
    require(
        (output["output_id"], output["revision"], output["sha256"])
        == (
            target["artifact_id"],
            str(target["artifact_revision"]),
            target["artifact_sha256"],
        )
        and sha(output["content"]) == output["sha256"]
        and (output["source_id"], output["source_revision"], output["source_sha256"])
        == (source["source_id"], source["revision"], sha(source["content"]))
        and source["sha256"] == output["source_sha256"]
    )
    require(
        feedback["feedback_id"]
        == evidence_digest(
            {
                "tuple": [
                    event["namespace"],
                    event["feedback_id"],
                    event["revision"],
                    digest,
                ]
            }
        )
        and feedback["actor_id"] == event["actor_id"] == "actor"
        and feedback["kind"] == event["judgment"] == "positive"
        and feedback["rule_id"] == selection["rule_id"] == rule["rule_id"]
        and (
            feedback["output_id"],
            feedback["output_revision"],
            feedback["output_sha256"],
        )
        == (output["output_id"], output["revision"], output["sha256"])
    )
    examples = lineage["dataset"]["examples"]
    require(len(examples) == 1)
    example = examples[0]
    require(
        example["source"] == source
        and example["output"] == output
        and example["feedback"] == (feedback,)
        and example["rule_id"] == rule["rule_id"]
        and example["gold"] == output["content"]
    )
    return values


@feedback_stage(FeedbackStage.LEGACY_READBACK)
def observe(root: Path) -> dict[str, Any]:
    for table in ("budgets", "experiments", "attempts", "environments", "activations"):
        require(
            rows(root / "refinery.sqlite", "SELECT count(*) FROM " + table)[0][0] == 0
        )
    objects = rows(
        root / "refinery.sqlite",
        "SELECT kind,identity,digest,payload FROM objects ORDER BY kind,identity",
    )
    require(all(sha(payload) == digest for _, _, digest, payload in objects))
    result = json.loads((root / "result.json").read_bytes())
    retained = rows(
        root / "feedback.sqlite",
        "SELECT identity,revision,digest,body FROM feedback_revisions ORDER BY revision",
    )
    require(all(sha(body) == digest for _, _, digest, body in retained))
    require(result["provider_calls"] == 0)
    values = (
        verify_retained_identity(objects, retained, result["snapshot"])
        if objects
        else {}
    )

    return {
        "objects": len(objects),
        "lineage": values.get("lineage"),
        "receipt": values.get("feedback_collection"),
        "retained_revisions": len(retained),
        "result": result,
        "object_digest": sha(b"".join(p for _, _, _, p in objects)),
    }


@feedback_stage(FeedbackStage.LEGACY_FOLLOWUP)
def run(tether: Path, refinery: Path) -> dict[str, Any]:
    tether, refinery = tether.absolute(), refinery.absolute()
    manifest = verify_sources(tether, refinery)
    outcomes = []
    with tempfile.TemporaryDirectory(prefix="feedback-hero-") as directory:
        root = Path(directory)

        def invoke(case: Path, mode: str, expected_exit: int | None = None) -> None:
            case.mkdir(exist_ok=True)
            cache = root / "empty-cache"
            environment = dict(
                os.environ, PYTHONPYCACHEPREFIX=str(cache), PYTHONDONTWRITEBYTECODE="1"
            )
            command = [
                sys.executable,
                *(["-O"] if sys.flags.optimize else []),
                "-B",
                str(Path(__file__).resolve()),
                "--worker",
                mode,
                "--directory",
                str(case),
                "--tether",
                str(tether),
                "--refinery",
                str(refinery),
            ]
            stage = {
                "prepare": FeedbackStage.LEGACY_PREPARE,
                "collect": FeedbackStage.LEGACY_COLLECT,
            }.get(mode, FeedbackStage.LEGACY_FOLLOWUP)
            expected = (
                expected_exit
                if expected_exit is not None
                else (70 if mode == "crash" else 0)
            )
            run_feedback_worker(
                command,
                stage=stage,
                expected=expected,
                timeout=40,
                environment=environment,
            )

        for repeat in range(2):
            case = root / f"positive-{repeat}"
            invoke(case, "prepare")
            with feedback_stage(FeedbackStage.LEGACY_REPEAT_CHECK):
                require(
                    rows(case / "refinery.sqlite", "SELECT count(*) FROM objects")[0][0]
                    == 0
                )
            invoke(case, "collect")
            first = observe(case)
            with feedback_stage(FeedbackStage.LEGACY_REPEAT_CHECK):
                require(
                    not first["result"]["denied"]
                    and len(first["lineage"]["dataset"]["examples"]) == 1
                )
                require(
                    first["receipt"]["batch_sha256"]
                    == json.loads((case / "prepared.json").read_bytes())["batch"]
                )
                require(
                    first["receipt"]["dependency_commit"]
                    == manifest["sources"]["tether"]["commit"]
                )
                require(first["retained_revisions"] == 1)
            invoke(case, "collect")
            with feedback_stage(FeedbackStage.LEGACY_REPEAT_CHECK):
                require(first == observe(case))
            outcomes.append(first["object_digest"])
        with feedback_stage(FeedbackStage.LEGACY_REPEAT_CHECK):
            require(outcomes[0] == outcomes[1])
        crash = root / "crash"
        invoke(crash, "prepare")
        invoke(crash, "crash")
        with feedback_stage(FeedbackStage.LEGACY_RECOVERY_CHECK):
            require(
                rows(crash / "refinery.sqlite", "SELECT count(*) FROM objects")[0][0]
                == 0
            )
        invoke(crash, "collect")
        with feedback_stage(FeedbackStage.LEGACY_RECOVERY_CHECK):
            require(observe(crash)["object_digest"] == outcomes[0])
        for filename, table in (
            ("admission.sqlite", "mirrors"),
            ("journal.sqlite", "provider_attempts"),
            ("feedback.sqlite", "feedback_heads_v2"),
            ("feedback.sqlite", "feedback_invalidations"),
            ("refinery.sqlite", "families"),
        ):
            case = root / ("schema-" + table)
            invoke(case, "prepare")
            with closing(sqlite3.connect(case / filename)) as db:
                db.execute(f'DROP TABLE "{table}"')
                db.commit()
            invoke(case, "collect", expected_exit=2)
            with feedback_stage(FeedbackStage.LEGACY_SCHEMA_CHECK):
                require(
                    rows(case / "refinery.sqlite", "SELECT count(*) FROM objects")[0][0]
                    == 0
                )
                require(
                    rows(
                        case / filename,
                        f"SELECT count(*) FROM sqlite_master WHERE name='{table}'",
                    )[0][0]
                    == 0
                )
                require(not (case / "result.json").exists())
        for mode in ("duplicate", "revoked", "stale", "mutant"):
            case = root / mode
            invoke(case, "prepare")
            invoke(case, mode)
            found = observe(case)
            with feedback_stage(FeedbackStage.LEGACY_OUTCOME_CHECK):
                if mode == "mutant":
                    # Independent SQL catches an actual unauthorized commit when the
                    # exact final guard is deliberately removed in a throwaway module.
                    require(found["objects"] > 0 and not found["result"]["denied"])
                else:
                    require(found["objects"] == 0 and found["result"]["denied"])
    from tools import materialized_feedback_hero

    materialized = materialized_feedback_hero.run(tether, refinery)
    return {
        "lane": "H10.retained_feedback_collection",
        "status": "passed",
        "materialized_batch": materialized,
        "repeat_runs": 2,
        "fresh_process_replay": "passed",
        "precommit_process_crash_recovery": "passed",
        "negative_cases": 3,
        "schema_reopen_denials": 5,
        "deliberate_mutation_detected": True,
        "independent_object_digest": outcomes[0],
        "sources": {n: i["commit"] for n, i in manifest["sources"].items()},
        "system_acceptance": "blocked",
    }


@feedback_diagnostic_scope()
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tether", type=Path, default=ROOT / "components/tether")
    parser.add_argument("--refinery", type=Path, default=ROOT / "components/refinery")
    parser.add_argument(
        "--worker",
        choices=(
            "prepare",
            "collect",
            "duplicate",
            "revoked",
            "stale",
            "mutant",
            "crash",
        ),
    )
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    try:
        if args.worker:
            require(args.directory is not None)
            worker(args.directory, args.tether, args.refinery, args.worker)
        else:
            print(json.dumps(run(args.tether, args.refinery), sort_keys=True))
        return 0
    except Exception as error:
        report_feedback_failure(error)
        print(
            json.dumps(
                {
                    "lane": "H10.retained_feedback_collection",
                    "status": "failed",
                    "reason": "bounded_validation_error",
                }
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
