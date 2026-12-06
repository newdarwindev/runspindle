"""Preflight cannot promote bounded references into aggregate acceptance."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import system_acceptance_preflight as audit


class SystemAcceptancePreflightTests(unittest.TestCase):
    def test_exact_gitlinks_and_all_lane_references(self):
        report = audit.preflight(audit.ROOT)
        pins = audit.gitlinks(audit.ROOT)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual({row["lane"]: row["issue"] for row in report["lanes"]}, audit.ISSUES)
        for row in report["lanes"]:
            self.assertEqual(row["outcome"], "not_run")
            self.assertEqual(row["reference"]["classification"], "bounded_reference_not_joint_receipt")
            ref = audit.ROOT / row["reference"]["path"]
            self.assertEqual(row["reference"]["sha256"], hashlib.sha256(ref.read_bytes()).hexdigest())
            self.assertTrue(row["component_gitlinks"].items() <= pins.items())

    def test_mismatched_component_pin_blocks_before_packet(self):
        links = audit.gitlinks(audit.ROOT)
        with patch.object(audit, "gitlinks", return_value={**links, "core": "1" * 40}):
            with self.assertRaisesRegex(ValueError, "gitlinks"):
                audit.preflight(audit.ROOT)

    def test_omitted_lane_is_not_a_complete_matrix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            shutil.copy(audit.ROOT / audit.LOCK, root / audit.LOCK)
            (root / audit.MATRIX).parent.mkdir()
            matrix = json.loads((audit.ROOT / audit.MATRIX).read_bytes())
            matrix["lanes"].pop()
            (root / audit.MATRIX).write_text(json.dumps(matrix))
            with patch.object(audit, "gitlinks", return_value=audit.gitlinks(audit.ROOT)):
                with self.assertRaisesRegex(ValueError, "matrix"):
                    audit.preflight(root)

    def test_public_gate_stays_blocked(self):
        gate = audit.ROOT / "tools/acceptance_gate.py"
        result = subprocess.run([sys.executable, str(gate), "system-test"],
                                text=True, capture_output=True, timeout=15, check=False)
        self.assertEqual(result.returncode, 78)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(len(report["lanes"]), 12)
