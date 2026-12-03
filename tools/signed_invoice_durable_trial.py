"""Disposable companion for the signed invoice cohort, using explicit component sources."""

from __future__ import annotations

import argparse
import io
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
from contextlib import ExitStack, closing
from dataclasses import asdict, replace
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import materialized_feedback_hero as h  # noqa: E402
from tools.browser_effect_hero import git  # noqa: E402
from tools.feedback_hero import sha  # noqa: E402
from tools.invoice_correction import SPEC, read_route  # noqa: E402
from tools.invoice_recovery import verify  # noqa: E402
from tools.serving_hero import program  # noqa: E402

EVENT = "d50e0e50a9aeb70ac3e5684fca6208bb8499fcc1ca3db17607813a0a5ddbe524"
EXPECTED_SPLIT = "92dc25dea66f539cab84dc867f0d3fcd6b5f9ed1090a26b24b80a62211556e27"


def worker(
    root: Path, tether: Path, refinery: Path, mode: str, *, bootstrap: bool = False
) -> dict[str, Any]:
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
    from refinery import durable_evaluation as de
    from refinery import evaluation as ev
    from refinery import feedback_collection as fc
    from refinery import lineage as lin
    from refinery import serving, storage
    from refinery.dataset_batch import Selection, capture, read
    from refinery.dataset_materialization import DatasetRegistry
    from refinery.durable_dspy import Session
    from refinery.feedback_contract import canonical
    from refinery.feedback_use import RetainedFeedbackUse, UseDenied, UseRequest
    from refinery.materialized_use import AuthorizedBatch
    from refinery.tether_dependency import TetherDependency

    from tools import invoice_signed_correction as signed
    from tools.signed_invoice_release import SignedInvoiceRelease

    spec = json.loads(SPEC.read_bytes())
    dep = TetherDependency(tether)
    records = spec["records"]
    dataset = "invoice-correction"
    # This API belongs to the explicitly staged candidate, ahead of the composition pin.
    projection = import_module("refinery.feedback_projection")
    with ExitStack() as stack:
        store = stack.enter_context(storage.Store(root / "refinery.sqlite"))
        db = DatasetRegistry(root / "dataset.sqlite")
        stack.callback(db.close)
        serving_path = root / "local.sqlite"
        local = stack.enter_context(closing(serving.LocalServing(serving_path)))
        verify(read_route(serving_path) is None, "nonempty initial route")
        picks, materials, targets, feedback, fb = [], [], [], [], None
        for i, r in enumerate(records):
            changed = i == 0
            outid = "artifact" if changed else r["id"]
            original = b"wrong:108" if changed else r["expected"].encode()
            targetdir = root / r["id"]
            targetdir.mkdir()
            msg = h.MESSAGE if changed else f"1900000000.00001{i}"
            t = dep.modules["tether.testing"]
            payload = t.Payload(
                original.decode(), (t.Attachment(outid, "answer.txt", original),)
            )
            app, target, a = h.open_tether(
                targetdir,
                dep,
                stack,
                payload,
                sha(original),
                True,
                task=r["input"],
                retain_reaction=False,
                artifact_id=outid,
                message_ts=msg,
                feedback_path=root / "feedback.sqlite",
            )
            fb = app.store if fb is None else fb
            if changed:
                fid = signed.MESSAGE_ID
                raw = h.wire(
                    "EvInvoiceCorrection",
                    dict(
                        type="message",
                        channel=h.CHANNEL,
                        user=h.ACTOR,
                        text="feedback correction " + r["expected"],
                        ts=fid,
                        thread_ts=h.THREAD,
                    ),
                )
                app.ingest(raw, h.signature(raw))
            else:
                fid = "reaction:" + sha(
                    a.canonical([app.namespace, h.ACTOR, msg, "thumbs_up"])
                )
                raw = h.wire(
                    "EvInvoiceReview" + r["id"],
                    dict(
                        type="reaction_added",
                        user=h.ACTOR,
                        reaction="thumbsup",
                        event_ts=f"1900000000.00002{i}",
                        item=dict(type="message", channel=h.CHANNEL, ts=msg),
                    ),
                )
                app.react(raw, h.signature(raw))
            row = fb.evidence(app.namespace, fid)["revisions"][0]
            pick = fc.SelectedFeedback(
                app.namespace,
                fid,
                1,
                row["event_sha256"],
                "exact-invoice" if changed else "automatic",
            )
            verify(
                not changed or pick.event_sha256 == EVENT,
                "signed correction does not match frozen event",
            )
            src = lin.SourceRevision(
                "input-" + r["id"],
                "1",
                r["family"],
                r["input"].encode(),
                sha(r["input"].encode()),
            )
            out = lin.OutputRevision(
                outid,
                "1",
                "invoice",
                src.source_id,
                "1",
                src.sha256,
                original,
                sha(original),
            )
            mat = fc.Material(
                src,
                out,
                "synthetic-invoice-correction" if changed else "reviewed-heldout",
            )
            f = lin.Feedback(
                sha(storage.pack((pick.namespace, fid, 1, pick.event_sha256))),
                h.ACTOR,
                outid,
                "1",
                out.sha256,
                "exact-invoice" if changed else lin.THUMBS_UP_GOLD_RULE,
                "correction" if changed else "thumbs_up",
                r["expected"].encode() if changed else None,
            )
            picks.append(pick)
            materials.append(mat)
            targets.append(target)
            feedback.append(f)
        rules = (lin.GoldRule("invoice", "exact-invoice", ("positive", "correction")),)
        expected = sha(
            storage.pack(
                (
                    tuple(m.source for m in materials),
                    tuple(m.output for m in materials),
                    tuple(feedback),
                    rules,
                    spec["seed"],
                )
            )
        )

        def exact(target: dict[str, Any], mat: fc.Material) -> bool:
            return (target, mat) in list(zip(targets, materials, strict=True))

        snap = fc.collect(
            store,
            dep,
            fb,
            tuple(picks),
            rules,
            seed=spec["seed"],
            collection_ref="reviewed-collection",
            training_ref="reviewed-use",
            resolve_material=lambda target: materials[targets.index(target)],
            verify_material=exact,
            approve_collection=lambda d, r: d == expected
            and r == "reviewed-collection",
            approve_training=lambda d, r: d == expected and r == "reviewed-use",
        )
        gold, split = store.lineage(snap)
        verify(
            {
                e.output.output_id: split.partition(e.source.family_id)
                for e in gold.examples
            }
            == {"artifact": "train", "exact": "heldout", "ambiguous": "heldout"},
            "wrong signed family partitions",
        )
        verify(
            all(
                e.gold
                == next(
                    r["expected"].encode()
                    for r in records
                    if r["family"] == e.source.family_id
                )
                for e in gold.examples
            ),
            "wrong signed labels",
        )
        verify(split.sha256 == EXPECTED_SPLIT, "joint signed split digest changed")
        receipt = store.get("lineage", snap)["collection_evidence"]
        allowed_use = True
        denied_use_checks = 0

        def grant(req: UseRequest) -> bool:
            nonlocal denied_use_checks
            if not allowed_use:
                denied_use_checks += 1
                return False
            return (
                req.snapshot_sha256 == snap
                and req.batch_sha256 == expected
                and req.collection_receipt_sha256 == receipt
                and req.purpose
                in {
                    "feedback_projection",
                    "optimization",
                    "evaluation",
                    "dataset_materialization",
                }
            )

        use = RetainedFeedbackUse(dep, fb, verify_material=exact, approve_use=grant)
        reviewed = projection.ReviewedCorrection(
            EVENT, sha(b"wrong:108"), sha(b"match:106"), "exact-invoice"
        )

        def permit(d: dict[str, Any], p: str, r: str) -> bool:
            if r != "reviewed-local-item" or d["dataset"] != dataset:
                return False
            for row in records:
                changed = row["id"] == "correction"
                if (
                    d["input_sha256"] == sha(canonical(row["input"]))
                    and d["output_sha256"] == sha(row["expected"].encode())
                    and d["split"] == row["partition"]
                    and d.get("reviewed_correction")
                    == (asdict(reviewed) if changed else None)
                ):
                    return p in (
                        ("materialize_correction", "optimization")
                        if changed
                        else ("materialize", "evaluation")
                    )
            return False

        sources = []
        sel = []
        for i, pick in enumerate(picks):
            source = projection.RetainedSource(
                store,
                snap,
                pick,
                use,
                lambda key, dest: dict(
                    revision="fixture-policy",
                    collection_allowed=dest == "local-dataset:" + dataset,
                    use_allowed=True,
                    export_allowed=False,
                    current_target=True,
                ),
                reviewed if i == 0 else None,
            )
            item = db.materialize(
                source, dataset, approve=permit, permission_ref="reviewed-local-item"
            )
            sources.append(source)
            sel.append(Selection(item["item_id"], source))
        batches = []
        for purpose, selections in (
            ("optimization", tuple(sel[:1])),
            ("evaluation", tuple(sel[1:])),
        ):
            m, _ = capture(
                db,
                selections,
                purpose=purpose,
                approve=permit,
                permission_ref="reviewed-local-item",
            )
            batches.append(
                AuthorizedBatch(m, db, selections, permit, "reviewed-local-item")
            )
        if mode == "withdraw":
            db.withdraw(
                sel[0].item_id,
                approve=lambda d, p, r: d["item_id"] == sel[0].item_id
                and p == "withdraw"
                and r == "withdraw-training",
                permission_ref="withdraw-training",
            )
        if mode == "denied":
            allowed_use = False

        # The durable fixed-program evaluator's current-use authority explicitly requires
        # both original materialized manifests on every admission/dispatch/final read.
        def admitted(req: UseRequest) -> bool:
            if not grant(req) or req.purpose != "evaluation":
                return False
            for purpose, b in zip(("optimization", "evaluation"), batches, strict=True):
                read(
                    b.manifest,
                    db,
                    b.selections,
                    purpose=purpose,
                    approve=permit,
                    permission_ref=b.permission_ref,
                )
            return True

        fixed = replace(use, approve_use=admitted)
        held = sorted(records[1:], key=lambda x: x["id"])
        decisions = [("optimization", records[0])] + [
            (stage, r) for stage in ("baseline", "candidate") for r in held
        ]

        def scripted(stage: str, r: dict[str, str]) -> ev.Completion:
            text = (
                "match:108"
                if mode == "degraded"
                and stage == "candidate"
                and r["id"] == "ambiguous"
                else r["expected"]
            )
            n, t = (
                (1, 1)
                if stage == "optimization"
                else (
                    spec["budget"][stage + "_tokens"],
                    spec["budget"][stage + "_ticks"],
                )
            )
            return ev.Completion(
                text.encode(), n, n * spec["units_per_scripted_token"], True, t
            )

        def transport() -> ev.ScriptedProvider:
            return ev.ScriptedProvider(
                tuple(scripted(s, r) for s, r in decisions), clock=ev.VirtualClock()
            )

        provider = transport()
        base, candidate = program("incumbent"), program("challenger")
        cfg = ev.Configuration(
            ev.Limits(20, 200, 200, 200),
            ev.Reservation(8, 16),
            provider.sha256,
            spec["quality_floor_ppm"],
            0,
            1,
            ("optimization",),
        )
        exp = ev.Experiment(
            split.dataset_sha256,
            split.sha256,
            base,
            sha(base),
            candidate,
            sha(candidate),
            cfg,
            cfg.sha256,
        )
        release = None
        if mode == "release":
            release = SignedInvoiceRelease(root, store, local, spec, snap, split.sha256)
            # Qualify the incumbent independently on both untouched invoice records
            # with the same signed cohort and its current materialized grants.
            previous = ev.ScriptedProvider(
                tuple(scripted("baseline", row) for _ in range(2) for row in held),
                clock=ev.VirtualClock(),
            )
            previous_cfg = replace(
                cfg, provider_script_sha256=previous.sha256, preparation=()
            )
            previous_exp = replace(
                exp,
                candidate=base,
                candidate_sha256=sha(base),
                configuration=previous_cfg,
                config_sha256=previous_cfg.sha256,
            )
            prior = de.run(
                store,
                storage.VERSION,
                "incumbent",
                snap,
                previous_exp,
                provider=previous,
                budget_id="incumbent",
                retained_use=fixed,
            )
            verify(
                prior.status == "passed" and len(previous.calls) == 4,
                "incumbent qualification failed",
            )
            release.establish(prior)
        if bootstrap or mode == "owner":

            def new_session() -> Session:
                return Session(
                    store,
                    storage.VERSION,
                    "bound-correction",
                    snap,
                    provider=transport(),
                    limits=cfg.limits,
                    per_call=cfg.per_call,
                    budget_id="local-owner",
                    retained_use=use,
                    materialized_batches=tuple(batches),
                )

            sess = new_session()
            if bootstrap:
                from tools.signed_invoice_bootstrap import compare

                observation = compare(
                    sess,
                    new_session,
                    decisions,
                    batches,
                    sel,
                    mode,
                    spec,
                    store,
                    serving_path,
                )
                if mode == "denied":
                    verify(
                        denied_use_checks > 0, "training grant denial was not observed"
                    )
                    observation["denied_use_checks"] = denied_use_checks
                return observation
            sys.path.insert(0, str(refinery / "tests"))
            fixture = import_module("test_durable_dspy")
            compiled = fixture.compile_fixture(sess)
            result = fixture.evaluate_fixture(sess)
            verify(
                result["scores"] == {"baseline": 2, "candidate": 2},
                "bound owner did not score exact cohort",
            )
            fresh = new_session()
            verify(
                fresh.recover_evaluated() == result and not fresh.provider.calls,
                "current owner replay dispatched",
            )
            with sqlite3.connect(f"file:{store.path}?mode=ro", uri=True) as observer:
                attempts = observer.execute(
                    "SELECT request,outcome,receipt FROM attempts ORDER BY ticket"
                ).fetchall()
                verify(
                    len(attempts) == 5
                    and observer.execute("SELECT COUNT(*) FROM activations").fetchone()
                    == (0,),
                    "owner effect count",
                )
            for (request, outcome, raw), (stage, row) in zip(
                attempts, decisions, strict=True
            ):
                req, rc = storage.unpack(request), storage.unpack(raw)
                verify(
                    req.stage == stage
                    and req.output_id
                    == ("artifact" if stage == "optimization" else row["id"])
                    and req.split_sha256 == EXPECTED_SPLIT
                    and outcome == "settled"
                    and rc.content_sha256 == sha(row["expected"].encode()),
                    "owner request/receipt",
                )
            verify(read_route(serving_path) is None, "owner changed route")
            return dict(
                result="committed_and_recovered",
                attempts=len(attempts),
                heldout_cases=2,
                scores=result["scores"],
                fixture_candidate=compiled.candidate_sha256,
                route=None,
                framework="not_run",
            )
        try:
            report = de.run(
                store,
                storage.VERSION,
                "candidate",
                snap,
                exp,
                provider=provider,
                budget_id="frozen-invoice",
                retained_use=fixed,
            )
        except UseDenied:
            verify(mode in {"withdraw", "denied"}, "unexpected refusal")
            verify(
                store.db.execute("SELECT count(*) FROM attempts").fetchone() == (0,)
                and not provider.calls
                and read_route(serving_path) is None,
                "denied run had effects",
            )
            return {"result": "excluded", "attempts": 0, "route": None}
        verify(mode in {"good", "degraded", "release"}, "unauthorized dispatch")
        with sqlite3.connect(f"file:{store.path}?mode=ro", uri=True) as observer:
            observed = observer.execute(
                "SELECT request,outcome,receipt FROM attempts WHERE experiment='candidate' ORDER BY ticket"
            ).fetchall()
            verify(
                observer.execute("SELECT count(*) FROM activations").fetchone()
                == (int(release is not None),),
                "activated without approval",
            )
        counts: dict[str, list[int]] = {}
        verify(len(observed) == 5, "incorrect dispatch count")
        for (req, outcome, receiptbytes), (stage, row) in zip(
            observed, decisions, strict=True
        ):
            req = storage.unpack(req)
            rc = storage.unpack(receiptbytes)
            expected_text = (
                "match:108"
                if mode == "degraded"
                and (stage, row["id"]) == ("candidate", "ambiguous")
                else row["expected"]
            )
            expected_usage = {
                "optimization": (1, 2, 1),
                "baseline": (6, 12, 10),
                "candidate": (3, 6, 5),
            }[stage]
            if stage != "optimization":
                verify(
                    req.artifact_sha256
                    == sha(base if stage == "baseline" else candidate),
                    "wrong frozen program",
                )
            verify(
                (req.stage, req.output_id, req.split_sha256)
                == (
                    stage,
                    "artifact" if stage == "optimization" else row["id"],
                    EXPECTED_SPLIT,
                )
                and outcome == "settled",
                "attempt identity",
            )
            verify(
                (rc.content_sha256, rc.tokens, rc.cost_microunits, rc.latency_ms)
                == (sha(expected_text.encode()), *expected_usage),
                "receipt drift",
            )
            x = counts.setdefault(stage, [0, 0, 0])
            for i, v in enumerate((rc.tokens, rc.cost_microunits, rc.latency_ms)):
                x[i] += v
        verify(
            counts
            == {
                "optimization": [1, 2, 1],
                "baseline": [12, 24, 20],
                "candidate": [6, 12, 10],
            },
            "frozen counters changed",
        )
        verify(
            report.baseline_score == 1
            and report.candidate_score == (0.5 if mode == "degraded" else 1)
            and report.status == ("blocked" if mode == "degraded" else "passed"),
            "threshold drift",
        )
        verify(
            read_route(serving_path) == (sha(base) if release is not None else None)
            and len(provider.calls) == 5,
            "unexpected route or call",
        )
        # The locked fixed-program evaluation exposed heldout. A later Session owner
        # must reject enrollment; its positive qualification uses a pristine store.
        session = Session(
            store,
            storage.VERSION,
            "late-owner",
            snap,
            provider=transport(),
            limits=cfg.limits,
            per_call=cfg.per_call,
            budget_id="late-budget",
            retained_use=use,
            materialized_batches=tuple(batches),
        )
        try:
            session.claim_compile()
        except ev.Halt as exc:
            verify(
                str(exc) == "prior_heldout_exposure", "unexpected late owner refusal"
            )
        else:
            raise ValueError("trained after heldout exposure")
        verify(
            session.row(store.db) is None and not session.provider.calls,
            "late owner effect",
        )
        result = dict(
            result=report.status,
            counters=counts,
            heldout=list(report.heldout_cases),
            split=split.sha256,
            candidate=sha(candidate),
            baseline=sha(base),
            route=None,
            attempts=5,
            signed_event=EVENT,
        )
        if release is not None:
            result.update(release.complete(report))
        return result


REFINERY_CANDIDATE = "52c733ea4062d5e6ebe63a740ea2cb3f3c1ad526"
REFINERY_ARCHIVES = {
    REFINERY_CANDIDATE: "54ab691c27a179ad52cdeefef1eff50b3ada3675509a4461f08e70270175609c",
    "dbb5190f587e9cad67f2c6a7748586d262624bb8": "7f7359ad270db94340a8cf5dafd9e2bb577965f524acacdf78b12a969f30812a",
}
SOURCE_PARTS = (
    "refinery",
    "dependencies/tether-feedback.json",
    "offline/dependencies.json",
    "tests/test_durable_dspy.py",
    "tests/test_durable.py",
    "tests/test_lineage.py",
)
MODES = {"owner", "good", "degraded", "withdraw", "denied", "release"}


def run(
    tether: Path, refinery: Path, mode: str, *, candidate: str = REFINERY_CANDIDATE
) -> dict[str, Any]:
    verify(mode in MODES, "unknown fixture case")
    verify(candidate in REFINERY_ARCHIVES, "unknown Refinery candidate")
    with TemporaryDirectory() as folder:
        path = Path(folder).resolve()
        stage = path / "refinery"
        stage.mkdir()
        archive = git(refinery, "archive", candidate, *SOURCE_PARTS)
        verify(
            sha(archive) == REFINERY_ARCHIVES[candidate], "Refinery archive mismatch"
        )
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
            source.extractall(stage, filter="data")
        data = path / "data"
        data.mkdir(mode=0o700)
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                *(["-O"] if sys.flags.optimize else []),
                __file__,
                "--worker",
                str(data),
                str(tether.resolve()),
                str(stage),
                mode,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=90,
            env={
                "PATH": os.defpath,
                "HOME": str(path),
                "TMPDIR": str(path),
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        if result.returncode:
            raise RuntimeError(result.stderr[-3000:])
        verify(not (data / "forbidden").exists(), "external operation attempted")
        receipt = json.loads(result.stdout)
    verify(not path.exists(), "teardown failed")
    return dict(
        receipt,
        refinery_candidate=candidate,
        archive_sha256=sha(archive),
        teardown="verified",
    )


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--worker":
        result = worker(
            Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5]
        )
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("tether", type=Path)
        parser.add_argument("refinery", type=Path)
        parser.add_argument("mode", choices=sorted(MODES))
        parser.add_argument(
            "--refinery-revision", choices=REFINERY_ARCHIVES, default=REFINERY_CANDIDATE
        )
        args = parser.parse_args()
        result = run(
            args.tether, args.refinery, args.mode, candidate=args.refinery_revision
        )
    print(json.dumps(result, sort_keys=True))
