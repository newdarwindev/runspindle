"""Preserve existing acceptance triggers and clean-checkout prerequisites."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class WorkflowPrerequisites(unittest.TestCase):
    def test_existing_acceptance_still_runs_on_main_push(self) -> None:
        workflow = (ROOT / ".github/workflows/system-test.yml").read_text()
        self.assertRegex(workflow, r"(?m)^  push:\n    branches: \[main\]$")
        self.assertIn("  workflow_dispatch:", workflow)
        self.assertIn("tools/acceptance_gate.py system-test", workflow)

    def test_validation_checkout_matches_each_job_role(self) -> None:
        workflow = (ROOT / ".github/workflows/validation.yml").read_text()
        jobs = dict(
            re.findall(
                r"(?ms)^  ([\w-]+):\n(.*?)(?=^  [\w-]+:|\Z)",
                workflow.split("\njobs:\n", 1)[1],
            )
        )
        partitions = {
            "quality",
            "component",
            "rust",
            "mutation_1",
        }
        aggregate = "strix-linux-x64"
        self.assertEqual(set(jobs), partitions | {aggregate})
        self.assertIn("tools/partition_validation.py aggregate-empty", jobs[aggregate])
        for name, job in jobs.items():
            with self.subTest(job=name):
                checkouts = re.findall(
                    r"(?ms)^      - uses: actions/checkout@[^\n]+\n(.*?)(?=^      -|\Z)",
                    job,
                )
                self.assertEqual(len(checkouts), 1)
                checkout = checkouts[0]
                self.assertNotRegex(checkout, r"(?m)^          (?:repository|path):")
                self.assertRegex(
                    checkout, r"(?m)^          persist-credentials: false$"
                )
                if name == aggregate:
                    self.assertRegex(checkout, r"(?m)^          fetch-depth: 1$")
                    self.assertRegex(checkout, r"(?m)^          submodules: false$")
                    self.assertIn(
                        "          ref: ${{ github.sha }}", checkout.splitlines()
                    )
                else:
                    self.assertRegex(checkout, r"(?m)^          submodules: recursive$")
