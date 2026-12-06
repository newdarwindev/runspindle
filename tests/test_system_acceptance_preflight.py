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

    def test_h10_observation_never_promotes_system_or_joint_lane(self):
        reference = audit.ROOT / "docs/materialized-feedback-hero-evidence.json"
        fixture = json.loads(reference.read_bytes())["normal_and_optimized"]
        result = subprocess.CompletedProcess([], 0, json.dumps(fixture).encode())
        links = audit.gitlinks(audit.ROOT)
        with (
            patch.object(audit, "gitlinks", return_value=links),
            patch.object(audit.subprocess, "run", return_value=result),
        ):
            report = audit.observe_h10(audit.ROOT, audit.ROOT / "a", audit.ROOT / "b")
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(all(row["outcome"] == "not_run" for row in report["lanes"]))
        self.assertEqual(len(report["bounded_observations"]), 1)
        evidence = report["bounded_observations"][0]
        self.assertEqual(evidence["lane"], "H10")
        self.assertEqual(evidence["receipt_sha256"], hashlib.sha256(result.stdout).hexdigest())

    def test_wrong_h10_receipt_pins_are_rejected(self):
        reference = audit.ROOT / "docs/materialized-feedback-hero-evidence.json"
        fixture = json.loads(reference.read_bytes())["normal_and_optimized"]
        fixture["sources"]["tether"] = "0" * 40
        result = subprocess.CompletedProcess([], 0, json.dumps(fixture).encode())
        links = audit.gitlinks(audit.ROOT)
        with (
            patch.object(audit, "gitlinks", return_value=links),
            patch.object(audit.subprocess, "run", return_value=result),
        ):
            with self.assertRaisesRegex(ValueError, "receipt"):
                audit.observe_h10(audit.ROOT, audit.ROOT / "a", audit.ROOT / "b")

    def test_train_receipt_cannot_qualify_heldout_fixture(self):
        reference = audit.ROOT / "docs/materialized-feedback-hero-evidence.json"
        fixture = json.loads(reference.read_bytes())["normal_and_optimized"]
        result = subprocess.CompletedProcess([], 0, json.dumps(fixture).encode())
        links = audit.gitlinks(audit.ROOT)
        with (
            patch.object(audit, "gitlinks", return_value=links),
            patch.object(audit.subprocess, "run", return_value=result),
        ):
            with self.assertRaisesRegex(ValueError, "replay identity"):
                audit.observe_h10(audit.ROOT, audit.ROOT / "a", audit.ROOT / "b", "heldout")

    def test_public_gate_stays_blocked(self):
        gate = audit.ROOT / "tools/acceptance_gate.py"
        result = subprocess.run([sys.executable, str(gate), "system-test"],
                                text=True, capture_output=True, timeout=15, check=False)
        self.assertEqual(result.returncode, 78)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(len(report["lanes"]), 12)
