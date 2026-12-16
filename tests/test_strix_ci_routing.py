from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]


class StrixCIRoutingTests(TestCase):
    def test_contracts_job_uses_its_exact_attempt_label(self) -> None:
        workflow = (ROOT / ".github/workflows/contracts.yml").read_text()
        self.assertIn(
            "runs-on: [\"${{ format('runspindle-strix-direct-{0}-{1}-scaffold-structure', "
            'github.run_id, github.run_attempt) }}"]',
            workflow,
        )
        self.assertNotIn(
            "runs-on: [self-hosted, linux, x64, runspindle-isolated, strix]", workflow
        )

    def test_system_test_remains_an_explicit_acceptance_block(self) -> None:
        workflow = (ROOT / ".github/workflows/system-test.yml").read_text()
        self.assertIn("acceptance-blocked:", workflow)
        self.assertIn("python3 tools/acceptance_gate.py system-test", workflow)
