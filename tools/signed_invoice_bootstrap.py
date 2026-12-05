"""Score the signed invoice cohort inside the pinned offline Bootstrap container."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
import tarfile
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.feedback_hero import sha
from tools.invoice_correction import SPEC, read_route
from tools.invoice_recovery import verify
from tools.signed_invoice_durable_trial import EVENT, EXPECTED_SPLIT, worker

REVISION = "cd65e560950b1ba47be29d8bc0eec3a5cbb1a356"
ARCHIVE = "cd19295c2628d32ddff9c57216a77cc079c8d92fa138757cf6bee9640f092ddb"
SCENARIO = "ef8a12c7a18a98bad75d10e38e606d768a4311305a72f5d43e0b9f9b48dff04b"


def check_floor(
    scores: dict[str, int],
    refusal: dict[str, bool],
    reported: dict[str, int],
    spec: dict[str, Any],
    mode: str,
) -> dict[str, bool]:
    heldout = sum(r["partition"] == "heldout" for r in spec["records"])
    verify(heldout >= spec["min_heldout"], "incomplete held-out cohort")
    floor = {
        stage: refusal[stage]
        and score * 1_000_000 >= heldout * spec["quality_floor_ppm"]
        for stage, score in scores.items()
    }
    verify(
        scores == reported
        and refusal == {"baseline": True, "candidate": mode == "good"}
        and floor == {"baseline": True, "candidate": mode == "good"},
        "independent invoice floor",
    )
    return floor


def compare(
    owner: Any,
    reopen: Callable[[], Any],
    decisions: Any,
    batches: Any,
    selections: Any,
    mode: str,
    spec: Any,
    store: Any,
    route: Path,
) -> dict[str, Any]:
    UseDenied = import_module("refinery.feedback_use").UseDenied
    storage = import_module("refinery.storage")
    pack, unpack = storage.pack, storage.unpack

    try:
        with contextlib.redirect_stdout(sys.stderr):
            compiled = owner.compile()
    except (UseDenied, ValueError) as exc:
        verify(
            (mode == "withdraw" and "withdrawn" in str(exc))
            or (
                mode == "denied"
                and (
                    isinstance(exc, UseDenied)
                    or str(exc) == "current eligible gold required"
                )
            ),
            "unexpected denial",
        )
        with contextlib.closing(
            sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
        ) as obs:
            verify(
                obs.execute("SELECT count(*) FROM attempts").fetchone() == (0,),
                "denied dispatch",
            )
        verify(not owner.provider.calls and read_route(route) is None, "denied effect")
        return {"result": "excluded", "attempts": 0, "route": None}
    verify(
        mode in {"good", "degraded"} and compiled.status == "compiled",
        "missing compiled candidate",
    )
    candidate = sha(compiled.candidate)
    result = owner.evaluate()
    fresh = reopen()
    evidence = fresh.bootstrap_materialized_receipts()
    verify(
        result["status"] == "evaluated"
        and fresh.recover_evaluated() == result
        and not fresh.provider.calls
        and evidence["split_sha256"] == EXPECTED_SPLIT
        and evidence["candidate_sha256"] == candidate
        and evidence["training_manifest_sha256"] == sha(batches[0].manifest)
        and evidence["heldout_manifest_sha256"] == sha(batches[1].manifest),
        "frozen Bootstrap evidence changed",
    )
    with contextlib.closing(
        sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
    ) as obs:
        retained = obs.execute(
            "SELECT request,outcome,receipt FROM attempts ORDER BY ticket"
        ).fetchall()
        verify(
            obs.execute("SELECT count(*) FROM activations").fetchone() == (0,),
            "unexpected activation",
        )
    verify(
        len(retained) == len(owner.provider.calls) == 5 and read_route(route) is None,
        "unexpected effect",
    )
    items = {
        r["id"]: s.item_id for r, s in zip(spec["records"], selections, strict=True)
    }
    scores = {"baseline": 0, "candidate": 0}
    refusal = {}
    for (stage, r), record, (request, outcome, raw) in zip(
        decisions, evidence["attempts"], retained, strict=True
    ):
        req, rc = unpack(request), unpack(raw)
        output = "artifact" if stage == "optimization" else r["id"]
        gold = sha(r["expected"].encode())
        units = (
            (1, 2, 1)
            if stage == "optimization"
            else (
                spec["budget"][stage + "_tokens"],
                spec["budget"][stage + "_tokens"] * spec["units_per_scripted_token"],
                spec["budget"][stage + "_ticks"],
            )
        )
        verify(
            (req.stage, req.output_id, req.output_revision, req.split_sha256, outcome)
            == (stage, output, "1", EXPECTED_SPLIT, "settled")
            and (rc.tokens, rc.cost_microunits, rc.latency_ms) == units
            and record
            == dict(
                stage=stage,
                case=sha(pack((output, "1"))),
                item_id=items[r["id"]],
                artifact_sha256=req.artifact_sha256,
                answer_sha256=rc.content_sha256,
                gold_sha256=gold,
                tokens=rc.tokens,
                cost_microunits=rc.cost_microunits,
                latency_ms=rc.latency_ms,
            ),
            "retained invoice identity, answer or usage changed",
        )
        expected_answer = (
            sha(b"match:108")
            if (mode, stage, r["id"]) == ("degraded", "candidate", "ambiguous")
            else gold
        )
        verify(rc.content_sha256 == expected_answer, "scripted invoice answer changed")
        if stage == "optimization":
            continue
        if stage == "candidate":
            verify(req.artifact_sha256 == candidate, "wrong compiled program")
        correct = rc.content_sha256 == gold
        scores[stage] += int(correct)
        if r["id"] == "ambiguous":
            refusal[stage] = correct
    floor = check_floor(scores, refusal, result["scores"], spec, mode)
    return dict(
        result="passed" if floor["candidate"] else "rejected",
        signed_event=EVENT,
        correct=scores,
        refused_ambiguous=refusal,
        floor=floor,
        evidence=evidence,
        framework_calls=len(retained),
        replay_calls=0,
        route=None,
    )


def run(archive: Path, tether: Path, mode: str) -> dict[str, Any]:
    verify(mode in {"good", "degraded", "withdraw", "denied"}, "invalid workload")
    verify(
        sys.platform == "linux"
        and os.uname().machine == "aarch64"
        and sys.version_info[:3] == (3, 14, 0),
        "pinned container required",
    )
    verify(sha(SPEC.read_bytes()) == SCENARIO, "signed invoice scenario changed")
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        src = root / "refinery"
        src.mkdir()
        with archive.open("rb") as source:
            verify(
                hashlib.file_digest(source, "sha256").hexdigest() == ARCHIVE,
                "Refinery archive mismatch",
            )
            source.seek(0)
            with tarfile.open(fileobj=source, mode="r:") as stream:
                stream.extractall(src, filter="data")
        loader = importlib.util.spec_from_file_location(
            "offline_dspy", src / "tools/offline_dspy.py"
        )
        if loader is None or loader.loader is None:
            raise RuntimeError("dependency auditor unavailable")
        audit = importlib.util.module_from_spec(loader)
        loader.loader.exec_module(audit)
        deps = Path("/deps")
        declared, _ = audit.reviewed_closure()
        verify(audit.inventory(deps) == declared, "prepared dependency bytes changed")
        sys.path.insert(0, str(deps))
        sys.path.insert(0, str(src))
        # Framework imports may create local IPC sockets. Observe outbound attempts
        # independently, including attempts caught internally during import.
        forbidden: list[str] = []

        def observe(event: str, args: tuple[Any, ...]) -> None:
            if event in {
                "socket.connect",
                "socket.sendto",
                "socket.getaddrinfo",
                "socket.gethostbyname",
            }:
                forbidden.append(event)
                raise RuntimeError("external connection forbidden")

        sys.addaudithook(observe)
        import_module("refinery.dspy_optimizer").framework()
        data = root / "data"
        data.mkdir(mode=0o700)
        result = worker(data, tether.resolve(), src, mode, bootstrap=True)
        verify(not forbidden and not (data / "forbidden").exists(), "forbidden effect")
    verify(not root.exists(), "teardown incomplete")
    return dict(
        result,
        mode=mode,
        framework="DSPy 3.1.0 BootstrapFewShot",
        refinery=REVISION,
        archive_sha256=ARCHIVE,
        fixture_sha256=SCENARIO,
        network_attempts=0,
        real_provider_spend=None,
        human_active_time=None,
        teardown="verified",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("tether", type=Path)
    parser.add_argument("mode", choices=("good", "degraded", "withdraw", "denied"))
    args = parser.parse_args()
    print(json.dumps(run(args.archive, args.tether, args.mode), sort_keys=True))
