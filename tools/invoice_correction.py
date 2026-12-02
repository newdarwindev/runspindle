"""Root #130: offline invoice scoring through Current's pinned Refinery."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "scenarios/invoice-correction-v1.json"
sys.path.insert(0, str(ROOT))
from tools import serving_hero as h  # noqa: E402
from tools.browser_effect_hero import deny_external  # noqa: E402
from tools.invoice_recovery import encode, verify  # noqa: E402


def read_route(local: Path) -> str | None:
    values = h.rows(local, "SELECT digest FROM active WHERE environment='local'")
    return str(values[0][0]) if values else None


def denied(call: Any, reason: str) -> None:
    try:
        call()
    except ValueError as exc:
        verify(reason in str(exc), "incorrect refusal reason")
    else:
        raise AssertionError("gate accepted invalid evidence")


def qualified_approval(
    store: Any, registry: Any, version: str, identity: str, policy: Any
) -> tuple[str, Any]:
    """Construct a proposed approval for this exact durable evaluation."""
    serving = import_module("refinery.serving")
    key = registry.qualify(version, identity, policy)
    candidate = store.get("candidate", key)
    approval = serving.Approval(
        candidate["candidate_sha256"],
        candidate["evaluation_sha256"],
        candidate["policy_sha256"],
        "local",
        "operator",
        "fixture-approval",
    )
    return key, approval


def invoice_fixture(store: Any, spec: dict[str, Any], mode: str) -> Any:
    lin = import_module("refinery.lineage")
    storage = import_module("refinery.storage")

    sources, outputs, feedback = [], [], []
    for row in spec["records"]:
        key = row["id"]
        heldout = row["partition"] == "heldout"
        text = row["input"].encode()
        family = (
            row["family"] if mode != "contamination" or heldout else "invoice-family-5"
        )
        source = lin.SourceRevision("input-" + key, "1", family, text, h.sha(text))
        original = row["expected"].encode() if heldout else b"wrong:108"
        output = lin.OutputRevision(
            key,
            "1",
            "invoice",
            source.source_id,
            "1",
            source.sha256,
            original,
            h.sha(original),
        )
        sources.append(source)
        outputs.append(output)
        feedback.append(
            lin.Feedback(
                "feedback-" + key,
                "operator",
                key,
                "1",
                output.sha256,
                "exact-invoice",
                "positive" if heldout else "correction",
                None if heldout else row["expected"].encode(),
            )
        )

    def authorize(item: Any) -> str | None:
        if item == feedback[0] and mode in {"withdrawn", "no-permission"}:
            return None
        return item.actor_id if item in feedback else None

    snapshot = store.commit_lineage(
        storage.VERSION,
        sources,
        outputs,
        feedback,
        [lin.GoldRule("invoice", "exact-invoice", ("positive", "correction"))],
        seed=spec["seed"],
        collection_evidence="synthetic-consent",
        verify_collection=lambda _digest, ref: ref == "synthetic-consent",
        verify_actor=authorize,
    )
    return snapshot, store.lineage(snapshot)


def observe_usage(
    store_path: Path, spec: dict[str, Any], total: int, mode: str, split_digest: str
) -> dict[str, Any]:
    from tools.maintained_scenarios import decode

    rows = h.rows(
        store_path,
        "SELECT request,outcome,receipt FROM attempts WHERE experiment='candidate' ORDER BY ticket",
    )
    expected_keys = sorted(
        r["id"] for r in spec["records"] if r["partition"] == "heldout"
    )
    expected = [("optimization", "correction")] + [
        (stage, key) for stage in ("baseline", "candidate") for key in expected_keys
    ]
    verify(len(rows) == len(expected), "same input count or untouched split violated")
    totals = {
        stage: dict(tokens=0, units=0, ticks=0)
        for stage in ("optimization", "baseline", "candidate")
    }
    for (raw, outcome, stored), (stage, key) in zip(rows, expected, strict=True):
        request, receipt = decode(json.loads(raw)), decode(json.loads(stored))
        verify(
            outcome == "settled"
            and (request["stage"], request["output_id"], request["split_sha256"])
            == (stage, key, split_digest),
            "recorded call crossed locked partition",
        )
        correct = next(x["expected"] for x in spec["records"] if x["id"] == key)
        if mode in {"degraded", "forged-pass"} and (stage, key) == (
            "candidate",
            "ambiguous",
        ):
            verify(
                receipt["content_sha256"] == h.sha(b"match:108"),
                "degradation not exercised",
            )
        else:
            verify(
                receipt["content_sha256"] == h.sha(correct.encode()),
                "wrong decision bytes",
            )
        tokens, ticks = (
            (1, 1)
            if stage == "optimization"
            else (spec["budget"][f"{stage}_tokens"], spec["budget"][f"{stage}_ticks"])
        )
        units = tokens * spec["units_per_scripted_token"]
        verify(
            (receipt["tokens"], receipt["cost_microunits"], receipt["latency_ms"])
            == (tokens, units, ticks),
            "scripted accounting drift",
        )
        for name, value in (("tokens", tokens), ("units", units), ("ticks", ticks)):
            totals[stage][name] += value
    verify(
        sum(part["units"] for part in totals.values()) == total,
        "retained totals disagree with independent counters",
    )
    return totals


def worker(stage: Path, root: Path, mode: str) -> dict[str, Any]:
    deny_external(root)
    sys.path.insert(0, str(stage))
    d = import_module("refinery.durable_evaluation")
    ev = import_module("refinery.evaluation")
    s = import_module("refinery.serving")
    storage = import_module("refinery.storage")

    spec = json.loads(SPEC.read_bytes())
    store_path, route_path = root / "refinery.sqlite", root / "serving.sqlite"
    version = storage.VERSION
    approvals: list[Any] = []
    incumbent = h.program("incumbent")
    challenger = h.program("challenger")
    with (
        storage.Store(store_path) as store,
        closing(s.LocalServing(route_path)) as local,
    ):
        registry = s.Registry(
            store, verify_approval=lambda app: "operator" if app in approvals else None
        )
        snapshot, (dataset, split) = invoice_fixture(store, spec, mode)
        heldout = sorted(
            [x for x in spec["records"] if x["partition"] == "heldout"],
            key=lambda x: x["id"],
        )
        actual = {
            e.output.output_id: split.partition(e.source.family_id)
            for e in dataset.examples
        }
        if mode in {"withdrawn", "no-permission"}:
            verify(
                actual == {"exact": "heldout", "ambiguous": "heldout"}
                and read_route(route_path) is None,
                "disallowed feedback made training eligible",
            )
            verify(
                h.rows(store_path, "SELECT count(*) FROM attempts") == [(0,)],
                "provider was called",
            )
            return {"case": "LEARN-03", "result": "excluded", "training_attempts": 0}
        expected = {x["id"]: x["partition"] for x in spec["records"]}
        if mode == "contamination":
            verify(
                actual != expected and actual["correction"] == "heldout",
                "contamination fixture was not detected",
            )
            verify(
                h.rows(store_path, "SELECT count(*) FROM attempts") == [(0,)],
                "provider was called",
            )
            return {
                "case": "LEARN-03",
                "result": "split_rejected",
                "training_attempts": 0,
            }
        verify(
            actual == expected and split.sha256 == spec["split_sha256"],
            "frozen split mismatch",
        )

        def entry(stage_name: str, row: dict[str, Any]) -> Any:
            text = row["expected"]
            if (
                mode in {"degraded", "forged-pass"}
                and stage_name == "candidate"
                and row["id"] == "ambiguous"
            ):
                text = "match:108"
            tokens, ticks = (
                (1, 1)
                if stage_name == "optimization"
                else (
                    spec["budget"][f"{stage_name}_tokens"],
                    spec["budget"][f"{stage_name}_ticks"],
                )
            )
            return ev.Completion(
                text.encode(),
                tokens,
                tokens * spec["units_per_scripted_token"],
                True,
                ticks,
            )

        def experiment(name: str, content: bytes, prep: bool) -> Any:
            # Establish the approved incumbent with the same exact cases.
            actual_mode = mode if prep else "good"
            script = ([entry("optimization", spec["records"][0])] if prep else []) + [
                entry(k, row)
                if actual_mode == mode
                else ev.Completion(row["expected"].encode(), 6, 12, True, 10)
                for k in ("baseline", "candidate")
                for row in heldout
            ]
            provider = ev.ScriptedProvider(tuple(script), clock=ev.VirtualClock())
            config = ev.Configuration(
                ev.Limits(20, 200, 200, 200),
                ev.Reservation(8, 16),
                provider.sha256,
                spec["quality_floor_ppm"],
                0,
                1,
                ("optimization",) if prep else (),
            )
            exp = ev.Experiment(
                split.dataset_sha256,
                split.sha256,
                incumbent,
                h.sha(incumbent),
                content,
                h.sha(content),
                config,
                config.sha256,
            )
            return d.run(
                store,
                version,
                name,
                snapshot,
                exp,
                provider=provider,
                budget_id=name,
                synthetic_fixture=True,
            )

        policy = s.SamplePolicy(
            "local",
            spec["quality_floor_ppm"],
            0,
            200,
            200,
            min_heldout_cases=spec["min_heldout"],
        )

        def qualified(identity: str) -> tuple[str, Any]:
            return qualified_approval(store, registry, version, identity, policy)

        def activate(identity: str, key: str, approval: Any, generation: int) -> None:
            approvals.append(approval)
            registry.begin(
                version, identity, key, approval, expected_generation=generation
            )
            verify(
                registry.load(version, identity, local) == "active", "activation failed"
            )

        verify(
            experiment("incumbent", incumbent, False).status == "passed",
            "baseline not qualified",
        )
        base_key, base_approval = qualified("incumbent")
        activate("incumbent", base_key, base_approval, 0)
        original_route = read_route(route_path)
        report = experiment("candidate", challenger, True)
        if mode == "forged-receipt":
            # Tamper with a persisted provider receipt after evaluation. The
            # independent observer must reject the changed decision bytes.
            with sqlite3.connect(store_path) as db:
                row = db.execute(
                    "SELECT ticket,receipt FROM attempts WHERE experiment='candidate' "
                    "AND outcome='settled' "
                    "AND json_extract(CAST(request AS TEXT), '$.fields.stage')='candidate' "
                    "AND json_extract(CAST(request AS TEXT), '$.fields.output_id')='ambiguous'"
                ).fetchone()
                verify(row is not None, "missing receipt to forge")
                forged = row[1].replace(
                    h.sha(b"refuse:ambiguous").encode(), h.sha(b"match:108").encode()
                )
                verify(forged != row[1], "receipt forgery was ineffective")
                db.execute(
                    "UPDATE attempts SET receipt=? WHERE experiment='candidate' AND ticket=?",
                    (forged, row[0]),
                )
        verify(
            read_route(route_path) == original_route == h.sha(incumbent),
            "evaluation alone changed route",
        )
        verify(
            report.heldout_cases == tuple((row["id"], "1") for row in heldout),
            "held-out identities changed",
        )
        counters = observe_usage(
            store_path,
            spec,
            dict(report.usage)["cost_microunits"] + (1 if mode == "forged-cost" else 0),
            mode,
            split.sha256,
        )
        verify(
            counters["candidate"]["units"] < counters["baseline"]["units"],
            "arms not cheaper",
        )
        if mode in {"degraded", "forged-pass"}:
            claimed = "passed" if mode == "forged-pass" else report.status
            verify(
                claimed == "blocked",
                "advertised pass contradicts independently observed refusal",
            )
            verify(
                report.status == "blocked" and report.candidate_score == 0.5,
                "quality loss missed",
            )
            denied(
                lambda: registry.qualify(version, "candidate", policy), "policy gate"
            )
            verify(
                read_route(route_path) == original_route,
                "blocked candidate changed route",
            )
            return {"case": "LEARN-02", "result": "blocked", "counters": counters}
        verify(
            report.status == "passed"
            and report.baseline_score == report.candidate_score == 1.0,
            "fixed quality floor missed",
        )
        key, approval = qualified("candidate")
        denied(
            lambda: registry.begin(
                version, "forged", key, base_approval, expected_generation=1
            ),
            "approval binding conflict",
        )
        approvals.append(approval)
        denied(
            lambda: registry.begin(
                version, "stale", key, approval, expected_generation=0
            ),
            "compare-and-swap conflict",
        )
        verify(
            read_route(route_path) == original_route,
            "forged or stale approval changed route",
        )
        activate("candidate", key, approval, 1)
        verify(
            read_route(route_path) == h.sha(challenger), "exact candidate not served"
        )
        # Scripted post-install failure: a monitor requests the actual paired rollback.
        registry.rollback(version, "rollback", "local", expected_generation=2)
        verify(registry.load(version, "rollback", local) == "active", "rollback failed")
        verify(read_route(route_path) == original_route, "wrong approved predecessor")
        verify(
            h.rows(route_path, "SELECT activation,digest FROM calls ORDER BY id")
            == [
                ("incumbent", h.sha(incumbent)),
                ("candidate", h.sha(challenger)),
                ("rollback", h.sha(incumbent)),
            ],
            "unexpected serving effect",
        )
        return {
            "case": "LEARN-01/04",
            "result": "quality_pass_and_exact_rollback",
            "counters": counters,
            "split_sha256": split.sha256,
            "heldout_cases": len(heldout),
        }


def run(mode: str) -> dict[str, Any]:
    verify(
        mode
        in {
            "good",
            "degraded",
            "contamination",
            "withdrawn",
            "no-permission",
            "forged-cost",
            "forged-pass",
            "forged-receipt",
        },
        "unsupported offline fixture",
    )
    with TemporaryDirectory(prefix="invoice-correction-") as folder:
        root = Path(folder).resolve()
        stage = root / "source"
        pins, source_sha = h.stage_source(stage, json.loads(h.MANIFEST.read_bytes()))
        data = root / "data"
        data.mkdir()
        out = subprocess.run(
            [
                sys.executable,
                "-I",
                *(["-O"] if sys.flags.optimize else []),
                "-B",
                __file__,
                "--worker",
                str(stage),
                str(data),
                mode,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        verify(not (data / "forbidden").exists(), "forbidden effect")
        result = json.loads(out.stdout)
    verify(not root.exists(), "teardown failed")
    return dict(
        result,
        teardown="verified",
        refinery_pin=pins["refinery"],
        source_sha256=source_sha,
        fixture_sha256=h.sha(SPEC.read_bytes()),
        provider="scripted",
        live_training="not_run",
        signed_invoice_materialization="not_run",
        real_spend=None,
        human_time=None,
    )


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--worker":
        print(encode(worker(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])))
    elif len(sys.argv) == 2:
        print(encode(run(sys.argv[1])))
    else:
        sys.exit("expected a synthetic case name")
