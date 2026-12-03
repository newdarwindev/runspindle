"""Independent invoice refusal checks against corrupted aggregate scores."""

import json
import unittest

from tools.invoice_correction import SPEC
from tools.signed_invoice_bootstrap import check_floor


class BootstrapFloorTests(unittest.TestCase):
    def test_ambiguous_refusal_is_bound_to_its_own_heldout_case(self) -> None:
        spec = json.loads(SPEC.read_bytes())
        full = {"baseline": 2, "candidate": 2}
        degraded = {"baseline": 2, "candidate": 1}
        actual = {"baseline": True, "candidate": False}
        self.assertEqual(
            check_floor(degraded, actual, degraded, spec, "degraded"), actual
        )
        for scores, refusal, reported in (
            (degraded, actual, full),
            (degraded, {"baseline": True, "candidate": True}, degraded),
        ):
            with self.assertRaisesRegex(AssertionError, "independent invoice floor"):
                check_floor(scores, refusal, reported, spec, "degraded")
