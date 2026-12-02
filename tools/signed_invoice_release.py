"""Independent route and approval observations on the disposable signed invoice cohort."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from importlib import import_module
from pathlib import Path
from typing import Any

from tools.browser_effect_hero import rows, sha
from tools.invoice_correction import denied, qualified_approval
from tools.invoice_recovery import verify
from tools.serving_hero import deny_forged, program


@dataclass(frozen=True)
class Artifact:
    key: str
    content: bytes
    approval: Any
    approval_sha256: str


def route_observation(
    root: Path, stage: str, history: list[tuple[str, Artifact]]
) -> dict[str, Any]:
    """Read independently of registry responses, including actual loaded bytes and all effects."""
    database = root / "local.sqlite"
    route = rows(
        database, "SELECT environment,activation,generation,digest,content FROM active"
    )
    calls = rows(database, "SELECT action,activation,digest FROM calls ORDER BY id")
    activations = rows(
        root / "refinery.sqlite",
        "SELECT environment,identity,generation,candidate,predecessor,approval,state FROM activations ORDER BY generation",
    )
    environments = rows(
        root / "refinery.sqlite",
        "SELECT identity,generation,active,pending FROM environments",
    )
    expected_ids: list[tuple[str, str, int, str, str | None, str, str]] = []
    previous = None
    for generation, (name, artifact) in enumerate(history, start=1):
        expected_ids.append(
            (
                "local",
                name,
                generation,
                artifact.key,
                previous,
                artifact.approval_sha256,
                "active",
            )
        )
        previous = artifact.key
    current = []
    if history:
        name, artifact = history[-1]
        current = [
            ("local", name, len(history), sha(artifact.content), artifact.content)
        ]
    verify(route == current, "unexpected loaded route or program bytes at " + stage)
    verify(
        calls == [("load", name, sha(a.content)) for name, a in history],
        "unexpected serving effect at " + stage,
    )
    verify(
        activations == expected_ids,
        "unexpected approval or predecessor at " + stage,
    )
    verify(
        environments == ([("local", len(history), previous, None)] if history else []),
        "unexpected pending or active registry route at " + stage,
    )
    return dict(
        stage=stage,
        generation=len(history),
        loaded_sha256=route[0][3] if route else None,
        load_calls=len(calls),
    )


class SignedInvoiceRelease:
    def __init__(
        self,
        root: Path,
        store: Any,
        local: Any,
        spec: dict[str, Any],
        snapshot: str,
        split: str,
    ):
        self.root, self.store, self.local = root, store, local
        self.snapshot, self.split = snapshot, split
        self.storage = import_module("refinery.storage")
        self.serving = import_module("refinery.serving")
        self.grants: list[Any] = []
        self.registry = self.serving.Registry(
            store, verify_approval=lambda a: "operator" if a in self.grants else None
        )
        self.policy = self.serving.SamplePolicy(
            "local",
            spec["quality_floor_ppm"],
            0,
            200,
            200,
            min_heldout_cases=spec["min_heldout"],
        )
        self.history: list[tuple[str, Artifact]] = []
        self.trace: list[dict[str, Any]] = []
        self.observe("before_admission")

    def observe(self, stage: str) -> None:
        self.trace.append(route_observation(self.root, stage, self.history))

    def proposal(self, name: str, report: Any, content: bytes) -> Artifact:
        key, approval = qualified_approval(
            self.store, self.registry, self.storage.VERSION, name, self.policy
        )
        with closing(
            sqlite3.connect(f"file:{self.store.path}?mode=ro", uri=True)
        ) as observer:
            stored = observer.execute(
                "SELECT binding,report FROM experiments WHERE identity=?", (name,)
            ).fetchall()
        verify(len(stored) == 1, "missing durable evaluation")
        binding = self.storage.unpack(stored[0][0])
        report_sha = sha(self.storage.pack(report))
        verify(
            binding[1] == self.snapshot
            and binding[2].candidate == content
            and binding[2].split_sha256 == self.split
            and stored[0][1] == report_sha
            and report.split_sha256 == self.split,
            "evaluation not tied to expected signed cohort and program",
        )
        expected = self.serving.Approval(
            sha(content),
            report_sha,
            sha(self.storage.pack(self.policy)),
            "local",
            "operator",
            "fixture-approval",
        )
        verify(
            approval == expected,
            "proposed approval differs from independent exact grant",
        )
        return Artifact(key, content, expected, sha(self.storage.pack(expected)))

    def install(self, name: str, artifact: Artifact) -> None:
        self.registry.begin(
            self.storage.VERSION,
            name,
            artifact.key,
            artifact.approval,
            expected_generation=len(self.history),
        )
        verify(
            self.registry.load(self.storage.VERSION, name, self.local) == "active",
            "approved fixture install failed",
        )
        self.history.append((name, artifact))
        self.observe(name)

    def establish(self, report: Any) -> None:
        incumbent = self.proposal("incumbent", report, program("incumbent"))
        self.grants.append(incumbent.approval)
        self.install("incumbent", incumbent)

    def complete(self, report: Any) -> dict[str, Any]:
        incumbent = self.history[0][1]
        challenger = self.proposal("candidate", report, program("challenger"))
        self.observe("comparison_complete")
        reg, ver = self.registry, self.storage.VERSION
        approved = challenger.approval
        denied(
            lambda: reg.begin(
                ver, "unapproved", challenger.key, approved, expected_generation=1
            ),
            "approval denied",
        )
        self.observe("without_approval")
        self.grants.append(approved)
        deny_forged(reg, ver, challenger.key, approved)
        self.observe("forged_approval")
        denied(
            lambda: reg.begin(
                ver,
                "wrong-digest",
                challenger.key,
                replace(approved, candidate_sha256=sha(incumbent.content)),
                expected_generation=1,
            ),
            "approval binding conflict",
        )
        self.observe("mismatched_digest")
        denied(
            lambda: reg.begin(
                ver, "stale", challenger.key, approved, expected_generation=0
            ),
            "compare-and-swap conflict",
        )
        self.observe("stale_generation")
        self.install("candidate", challenger)
        verify(
            self.local.predict("local", "hello")
            == dict(output="challenger", candidate_sha256=sha(challenger.content)),
            "installed program does not serve the approved candidate",
        )
        # Inject one unsupported post-install request. A silently accepted request fails the oracle.
        denied(
            lambda: self.local.predict("local", "injected-unsupported-canary"),
            "unsupported synthetic input",
        )
        self.observe("post_install_fault")
        reg.rollback(ver, "rollback", "local", expected_generation=2)
        verify(
            reg.load(ver, "rollback", self.local) == "active",
            "approved predecessor rollback failed",
        )
        self.history.append(("rollback", incumbent))
        self.observe("rollback")
        verify(
            self.local.predict("local", "hello")
            == dict(output="incumbent", candidate_sha256=sha(incumbent.content)),
            "restored program does not serve the approved predecessor",
        )
        attempts = rows(
            self.store.path,
            "SELECT experiment,outcome,COUNT(*) FROM attempts GROUP BY experiment,outcome ORDER BY experiment,outcome",
        )
        verify(
            attempts == [("candidate", "settled", 5), ("incumbent", "settled", 4)],
            "release introduced an unexpected evaluation effect",
        )
        return dict(
            route_trace=self.trace,
            approval_sha256={
                "incumbent": incumbent.approval_sha256,
                "candidate": challenger.approval_sha256,
            },
            fault="unsupported synthetic input",
            route=sha(incumbent.content),
            incumbent_setup_attempts=attempts[1][2],
        )
