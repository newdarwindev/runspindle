import json
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]


class StrixCIRoutingTests(TestCase):
    def test_quality_partition_owns_scaffold(self) -> None:
        workflows = ROOT / ".github/workflows"
        for workflow in (*workflows.glob("*.yml"), *workflows.glob("*.yaml")):
            with self.subTest(workflow=workflow.name):
                self.assertNotIn(workflow.stem, {"contracts", "scaffold"})
                self.assertNotRegex(
                    workflow.read_text(), r"(?im)^name:\s*contracts\s*$"
                )
                self.assertNotIn("tools/check_scaffold.py", workflow.read_text())
        inventory = json.loads((ROOT / "hygiene.json").read_text())
        manifest = json.loads((ROOT / "validation-partitions.json").read_text())
        self.assertEqual(
            [
                (partition, check)
                for partition, checks in manifest["partitions"].items()
                for check in checks
                if check == "scaffold"
            ],
            [("quality", "scaffold")],
        )
        validation = (workflows / "validation.yml").read_text()
        self.assertIn("python3 tools/partition_validation.py quality", validation)
        self.assertIn("needs: [quality, component, rust, mutation_1]", validation)
        self.assertIn("tools/partition_validation.py aggregate-empty", validation)
        [scaffold] = [
            check for check in inventory["checks"] if check["id"] == "scaffold"
        ]
        self.assertEqual(scaffold["command"], ["python3", "tools/check_scaffold.py"])

    def test_system_test_remains_an_explicit_acceptance_block(self) -> None:
        workflow = (ROOT / ".github/workflows/system-test.yml").read_text()
        self.assertIn("acceptance-blocked:", workflow)
        self.assertIn("python3 tools/acceptance_gate.py system-test", workflow)
