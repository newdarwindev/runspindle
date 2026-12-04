"""Disposable signed writer, read-only producer, or independent SQLite observer."""

import json
import os
import runpy
import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from typing import Any

# The runner selects a disposable checkout of the pinned adapter on PYTHONPATH.
slack = import_module("tests.test_slack_ingress")
changed = import_module("tests.test_slack_revisions").changed
admission = import_module("tether.admission")
producer = import_module("tether.revision_producer")
Sanitizer = import_module("tether.sanitization").Sanitizer
IntentReferences = import_module("tether.semantic_journal").IntentReferences
SignedRevisionIngress = import_module("tether.slack_revisions").SignedRevisionIngress
serialization = import_module("cryptography.hazmat.primitives.serialization")

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "fixtures/console-replay.json").read_bytes())
IDENTITY = FIXTURE["identity"]
SOURCE = FIXTURE["source"]
CODEC = runpy.run_path(str(ROOT / "conformance/envelope-v1/codec.py"))


def admit(
    path: Path, sign: Callable[[bytes], bytes], revisions: list[int]
) -> dict[str, Any]:
    create = slack.callback(text=FIXTURE["canary"])
    second = changed(create["event"])
    events = [create, second, changed(second["event"]["message"], 3)]
    for revision in revisions:
        row = FIXTURE["rows"][revision - 1]
        expected = dict(
            task_id=IDENTITY["task"],
            revision=revision,
            operation_id=f"op-{revision}",
            policy_revision="policy",
            host_id=IDENTITY["host"],
            workspace_id=IDENTITY["workspace"],
            lease_epoch=IDENTITY["leaseEpoch"],
        )

        def project(envelope: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
            message = CODEC["decode"](envelope)
            if message["message_type"] != "admission_request":
                raise admission.Rejected("expected admission request")
            request = CODEC["consume"](envelope, expected, lambda component: component)
            return IDENTITY, dict(
                revision=request["revision"],
                observedAt=row["observedAt"],
                connection="online",
                authority="denied",
                evidenceClass="synthetic_component",
                label=request["normalized_digest"],
                simulated=True,
                viewUrl=None,
            )

        grant = admission.Grant(
            slack.ROUTE.identity,
            row["normalizedDigest"],
            IDENTITY["task"],
            revision,
            expected["operation_id"],
            "policy",
            IDENTITY["host"],
            IDENTITY["leaseEpoch"],
            f"raw-{revision}",
            "slack-install",
        )
        with closing(
            SignedRevisionIngress(
                str(path),
                slack.SECRET,
                slack.ROUTE,
                lambda: slack.NOW,
                account_id="acct-synthetic",
                authorize=lambda identity, digest: grant
                if (identity, digest) == (grant.identity, grant.event_digest)
                else None,
                references=lambda env: IntentReferences(
                    f"scoped-{revision}", f"delivery-{revision}"
                ),
                sanitizer=Sanitizer((FIXTURE["canary"],)),
                projection_writer=producer.ProjectionWriter(SOURCE, project, sign),
            )
        ) as ingress:
            raw = slack.wire(events[revision - 1])
            if ingress.ingest(raw, slack.headers(raw)) != "admitted":
                raise AssertionError("expected new admission")
            if revision == 1 and ingress.ingest(raw, slack.headers(raw)) != "duplicate":
                raise AssertionError("expected exact retry")
    return dict(pid=os.getpid(), revisions=revisions)


def observe(path: Path) -> list[dict[str, Any]]:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = []
        for source, task, rev, payload, stored in db.execute(
            "SELECT source,task,revision,payload,sha256 FROM console_revisions ORDER BY revision"
        ):
            actual = sha256(payload).hexdigest()
            if stored != actual or FIXTURE["canary"].encode() in payload:
                raise AssertionError("payload digest or canary")
            rows.append(dict(source=source, task=task, revision=rev, digest=actual))
        if FIXTURE["canary"].encode() in path.read_bytes():
            raise AssertionError("canary retained in SQLite")
        return rows


def serve(path: Path, sign: Callable[[bytes], bytes]) -> None:
    with closing(producer.RevisionProducer(path, SOURCE, IDENTITY, sign)) as reader:
        methods = {
            "open": reader.open,
            "snapshot": reader.snapshot,
            "range": reader.range,
        }
        for line in sys.stdin:
            request = json.loads(line)
            result = methods[request["method"]](**request["args"])
            print(json.dumps(result), flush=True)


def main() -> None:
    mode, path_arg, key_arg = sys.argv[1:]
    path = Path(path_arg)
    result: object
    if mode == "observe":
        result = observe(path)
    elif mode == "omit-middle":
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
            if (
                db.execute(
                    "DELETE FROM console_revisions WHERE source=? AND task=? AND revision=2",
                    (SOURCE, IDENTITY["task"]),
                ).rowcount
                != 1
            ):
                raise AssertionError("expected one middle row")
        result = observe(path)
    else:
        key = serialization.load_der_private_key(
            Path(key_arg).read_bytes(), password=None
        )
        if mode == "serve":
            serve(path, key.sign)
            return
        result = admit(path, key.sign, {"create": [1], "edit": [2, 3]}[mode])
    print(json.dumps(result))


if __name__ == "__main__":
    main()
