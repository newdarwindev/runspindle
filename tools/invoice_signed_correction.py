"""Probe whether the signed invoice correction can reach the pinned dataset boundary."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import materialized_feedback_hero as h
from tools.feedback_hero import ROOT, rows, sha, verify_sources
from tools.invoice_recovery import verify
from tools.maintained_scenarios import decode

SPEC = ROOT / "scenarios/invoice-correction-v1.json"
MESSAGE_ID = "1900000000.000006"


def worker(root: Path, tether: Path, refinery: Path, mode: str) -> None:
    # Only TetherDependency's exact read-only Git identity check may launch a child.
    allowed = [
        "git",
        "--no-optional-locks",
        "-c",
        "core.fsmonitor=false",
        "-C",
        str(tether),
        "rev-parse",
        "HEAD",
    ]

    def audit(event: str, args: tuple[Any, ...]) -> None:
        if (
            event.startswith("socket.")
            or event
            in {"os.exec", "os.system", "os.fork", "os.forkpty", "os.posix_spawn"}
            or (event == "subprocess.Popen" and args[1] != allowed)
        ):
            (root / "forbidden").touch()
            raise RuntimeError("unexpected external operation")

    sys.addaudithook(audit)
    sys.path.insert(0, str(refinery))
    fc = import_module("refinery.feedback_collection")
    lin = import_module("refinery.lineage")
    st = import_module("refinery.storage")
    dep = import_module("refinery.tether_dependency").TetherDependency(tether)
    spec = json.loads(SPEC.read_bytes())
    record = next(r for r in spec["records"] if r["id"] == "correction")
    proposal = b"wrong:108"
    reply = record["expected"] if mode != "wrong-label" else "match:108"
    with ExitStack() as stack:
        t = dep.modules["tether.testing"]
        payload = t.Payload(
            proposal.decode(), (t.Attachment("artifact", "answer.txt", proposal),)
        )
        app, target, admission = h.open_tether(
            root,
            dep,
            stack,
            payload,
            sha(proposal),
            True,
            task=record["input"],
            retain_reaction=False,
        )
        raw = h.wire(
            "EvInvoiceCorrection",
            dict(
                type="message",
                channel=h.CHANNEL,
                user=h.ACTOR,
                text="feedback correction " + reply,
                ts=MESSAGE_ID,
                thread_ts=h.THREAD,
            ),
        )
        signature = h.signature(raw)
        try:
            app.ingest(raw, (*signature[:-1], ("X-Slack-Signature", "v0=" + "0" * 64)))
        except admission.Rejected:
            pass
        else:
            raise ValueError("invalid feedback signature admitted")
        verify(
            rows(root / "feedback.sqlite", "SELECT count(*) FROM feedback_revisions")
            == [(0,)],
            "invalid signature retained",
        )
        app.ingest(raw, signature)
        event = app.store.evidence(app.namespace, MESSAGE_ID)["revisions"][0]
        pick = fc.SelectedFeedback(
            app.namespace, MESSAGE_ID, 1, event["event_sha256"], "exact-invoice"
        )
        source = lin.SourceRevision(
            "input-correction",
            "1",
            record["family"],
            record["input"].encode(),
            sha(record["input"].encode()),
        )
        out = lin.OutputRevision(
            "artifact",
            "1",
            "invoice",
            source.source_id,
            "1",
            source.sha256,
            proposal,
            sha(proposal),
        )
        material = fc.Material(source, out, "synthetic-invoice-correction")
        feedback = lin.Feedback(
            sha(st.pack((pick.namespace, pick.feedback_id, 1, pick.event_sha256))),
            h.ACTOR,
            "artifact",
            "1",
            out.sha256,
            "exact-invoice",
            "correction",
            reply.encode(),
        )
        rules = (lin.GoldRule("invoice", "exact-invoice", ("positive", "correction")),)
        batch = sha(st.pack(((source,), (out,), (feedback,), rules, spec["seed"])))
        store = stack.enter_context(st.Store(root / "refinery.sqlite"))
        registry = import_module("refinery.dataset_materialization").DatasetRegistry(
            root / "dataset.sqlite"
        )
        stack.callback(registry.close)

        def exact(target_value: Any, value: Any) -> bool:
            return bool(target_value == target and material == value)

        try:
            snapshot = fc.collect(
                store,
                dep,
                app.store,
                (pick,),
                rules,
                seed=spec["seed"],
                collection_ref="reviewed-collection",
                training_ref="reviewed-use",
                resolve_material=lambda v: material if v == target else None,
                verify_material=exact,
                approve_collection=lambda d, r: d == batch
                and r == "reviewed-collection",
                approve_training=lambda d, r: d == batch
                and r == "reviewed-use"
                and mode != "no-permission",
            )
        except ValueError as exc:
            if mode != "no-permission" or "consent" not in str(exc):
                raise
            return
        verify(mode != "no-permission", "missing use permission accepted")
        data, split = store.lineage(snapshot)
        verify(
            len(data.examples) == 1
            and data.examples[0].gold == reply.encode()
            and split.partition(record["family"]) == "train",
            "refinery changed signed correction",
        )
        receipt = store.get("lineage", snapshot)["collection_evidence"]
        use = import_module("refinery.feedback_use").RetainedFeedbackUse(
            dep,
            app.store,
            verify_material=exact,
            approve_use=lambda req: req.snapshot_sha256 == snapshot
            and req.batch_sha256 == batch
            and req.collection_receipt_sha256 == receipt
            and req.purpose
            in {"feedback_projection", "dataset_materialization", "optimization"},
        )
        retained = import_module("refinery.feedback_projection").RetainedSource(
            store,
            snapshot,
            pick,
            use,
            lambda key, dest: dict(
                revision="invoice-synthetic",
                collection_allowed=True,
                use_allowed=True,
                export_allowed=False,
                current_target=True,
            )
            if len(key) == 64 and dest == "local-dataset:invoice-correction"
            else {},
        )
        try:
            registry.materialize(
                retained,
                "invoice-correction",
                approve=lambda d, p, r: r == "invoice-item"
                and p == "materialize"
                and d["output_sha256"] == sha(reply.encode()),
                permission_ref="invoice-item",
            )
        except ValueError as exc:
            if str(exc) != "attributable thumbs-up required":
                raise
        else:
            raise ValueError(
                "signed projection behavior changed; independently requalify correction mapping"
            )


def run(mode: str = "correct") -> dict[str, Any]:
    verify(mode in {"correct", "wrong-label", "no-permission"}, "unknown mode")
    tether = Path(
        os.environ.get("RUNSPINDLE_FEEDBACK_HERO_TETHER", ROOT / "components/tether")
    ).absolute()
    refinery = Path(
        os.environ.get(
            "RUNSPINDLE_FEEDBACK_HERO_REFINERY", ROOT / "components/refinery"
        )
    ).absolute()
    pins = verify_sources(tether, refinery)["sources"]
    with TemporaryDirectory(prefix="signed-invoice-") as directory:
        root = Path(directory).resolve()
        cmd = [
            sys.executable,
            "-I",
            "-B",
            *(["-O"] if sys.flags.optimize else []),
            str(Path(__file__)),
            "--worker",
            str(root),
            str(tether),
            str(refinery),
            "--mode",
            mode,
        ]
        subprocess.run(
            cmd,
            capture_output=True,
            check=True,
            timeout=20,
            env={
                "PATH": os.defpath,
                "HOME": str(root),
                "TMPDIR": str(root),
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        retained = rows(
            root / "feedback.sqlite", "SELECT digest,body FROM feedback_revisions"
        )
        verify(
            len(retained) == 1 and sha(retained[0][1]) == retained[0][0],
            "feedback bytes changed",
        )
        event = json.loads(retained[0][1])
        record = next(
            r
            for r in json.loads(SPEC.read_bytes())["records"]
            if r["id"] == "correction"
        )
        verify(
            event["actor_id"] == h.ACTOR
            and event["judgment"] == "correction"
            and event["target"]["artifact_sha256"] == sha(b"wrong:108"),
            "wrong retained actor, correction or target",
        )
        lineage = rows(
            root / "refinery.sqlite",
            "SELECT digest,payload FROM objects WHERE kind='lineage'",
        )
        verify(
            len(lineage) == int(mode != "no-permission")
            and all(sha(raw) == digest for digest, raw in lineage),
            "unexpected lineage commit",
        )
        counts = {
            table: rows(root / "refinery.sqlite", "SELECT count(*) FROM " + table)[0][0]
            for table in ("attempts", "experiments", "activations")
        }
        counts["items"] = rows(root / "dataset.sqlite", "SELECT count(*) FROM items")[
            0
        ][0]
        verify(
            not any(counts.values()) and not (root / "forbidden").exists(),
            "unexpected correction effect",
        )
        if lineage:
            snapshot = decode(json.loads(lineage[0][1]))
            examples = snapshot["dataset"]["examples"]
            verify(len(examples) == 1, "unexpected material in signed lineage")
            example = examples[0]
            verify(
                example["source"]["content"] == record["input"].encode()
                and example["source"]["family_id"] == record["family"]
                and dict(snapshot["split"]["assignments"])
                == {record["family"]: "train"}
                and example["output"]["content"] == b"wrong:108"
                and example["output"]["sha256"] == event["target"]["artifact_sha256"]
                and len(example["feedback"]) == 1
                and example["feedback"][0]["actor_id"] == event["actor_id"]
                and example["gold"]
                == example["feedback"][0]["correction"]
                == event["correction"].encode(),
                "stored correction, actor, input or partition mismatch",
            )
        verify(event["correction"] == record["expected"], "signed wrong invoice label")
        result = dict(
            status="blocked_correction_projection"
            if lineage
            else "denied_training_consent",
            fixture_sha256=sha(SPEC.read_bytes()),
            component_commits={k: v["commit"] for k, v in pins.items()},
            signed_event_sha256=retained[0][0],
            lineage_sha256=lineage[0][0] if lineage else None,
            counts=counts,
        )
    verify(not root.exists(), "temporary stores remain")
    return dict(result, teardown="verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("correct", "wrong-label", "no-permission"), default="correct"
    )
    parser.add_argument(
        "--worker", type=Path, nargs=3, metavar=("SCRATCH", "TETHER", "REFINERY")
    )
    args = parser.parse_args()
    if args.worker:
        scratch, tether_root, refinery_root = args.worker
        worker(scratch, tether_root, refinery_root, args.mode)
    else:
        print(json.dumps(run(args.mode), sort_keys=True))
