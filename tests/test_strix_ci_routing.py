import json
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]


class StrixCIRoutingTests(TestCase):
    def test_quality_partition_owns_scaffold(self) -> None:
        self.assertFalse((ROOT / ".github/workflows/contracts.yml").exists())
        inventory = json.loads((ROOT / "hygiene.json").read_text())
        manifest = json.loads((ROOT / "validation-partitions.json").read_text())
        self.assertIn("scaffold", manifest["partitions"]["quality"])
        [scaffold] = [
            check for check in inventory["checks"] if check["id"] == "scaffold"
        ]
        self.assertEqual(scaffold["command"], ["python3", "tools/check_scaffold.py"])

    def test_system_test_remains_an_explicit_acceptance_block(self) -> None:
        workflow = (ROOT / ".github/workflows/system-test.yml").read_text()
        self.assertIn("acceptance-blocked:", workflow)
        self.assertIn("python3 tools/acceptance_gate.py system-test", workflow)
