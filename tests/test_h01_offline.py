"""Reject incomplete H01 regressions without treating synthetic output as a receipt."""

from __future__ import annotations

import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import h01_offline as offline
from tools.runtime_integration_scenario import Blocked


class OfflineRegressionTests(unittest.TestCase):
    def test_six_targets_and_eight_top_level_tests(self) -> None:
        self.assertEqual(len(offline.CASES), 6)
        names = [name for group in offline.CASES.values() for name in group]
        self.assertEqual(len(names), 8)
        self.assertEqual(len(set(names)), 8)
        self.assertIn("signed_h01_import_and_replay", names)
        self.assertIn("synthetic_ev2_abrupt", names)

    def test_missing_duplicate_and_extra_cases_do_not_pass(self) -> None:
        group = offline.CASES["h01_joint"]
        lines = [f"{case}: test\n" for case in group]
        offline.check_list(group, "".join(reversed(lines)))
        for changed in ([], lines[1:], lines + lines[:1], lines + ["other: test\n"]):
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                offline.check_list(group, "".join(changed))

    def test_worker_success_cannot_replace_the_parent_result(self) -> None:
        # A worker's single passing test filters the other two. The parent runs all three.
        partial = "test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 2 filtered out; finished in 0.1s\n"
        final = "test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.0s\n"
        offline.check_result(3, partial + final)
        for changed in (
            "",
            partial,
            final + partial,
            final.replace("3 passed", "0 passed"),
            final.replace("0 ignored", "1 ignored"),
            final.replace("0 failed", "1 failed"),
            final.replace("ok.", "FAILED."),
        ):
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                offline.check_result(3, changed)

    def test_isolation_required_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / "new"
            with (
                patch.object(
                    socket,
                    "if_nameindex",
                    return_value=[(1, "lo"), (2, "eth0")],
                ),
                patch.object(offline, "inventory") as inventory,
                self.assertRaises(Blocked),
            ):
                offline.run(work)
            self.assertFalse(work.exists())
            inventory.assert_not_called()

    def test_reject_reused_or_in_tree_scratch(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            repo = base / "checkout"
            repo.mkdir()
            for path in (base, repo / "temp", Path("relative")):
                with self.subTest(path=path), self.assertRaises(Blocked):
                    offline.create_scratch(repo, path)
            self.assertFalse((repo / "temp").exists())

    def test_signing_case_cannot_be_substituted_for_ev2(self) -> None:
        self.assertNotEqual(offline.SIGNED, offline.EDIT)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for mode in offline.MODES:
                (path / mode).mkdir()
                (path / mode / "pending.json").write_bytes(b"same but wrong")
            with self.assertRaisesRegex(RuntimeError, "signed"):
                offline.compare_output(path, "pending.json", offline.SIGNED)
            (path / "optimized" / "pending.json").write_bytes(b"different")
            with self.assertRaisesRegex(RuntimeError, "modes"):
                offline.compare_output(path, "pending.json", offline.SIGNED)

    def test_durable_observations_reject_resend_and_wrong_thread(self) -> None:
        for case, calls, status, generation, observed in (
            ("original", ["send", "read"], "delivered", 2, "msg-2"),
            ("sibling", ["send", "read"], "unknown", 2, None),
            ("restart", ["send", "read", "read"], "delivered", 2, "msg-2"),
            (
                "abrupt",
                ["send", "outage", "wrong_thread", "read", "read"],
                "delivered",
                3,
                "msg-2",
            ),
        ):
            with self.subTest(case=case):
                offline.check_recovery(case, calls, status, generation, observed)
                for broken in (calls + ["send"], calls[1:], calls[::-1]):
                    with self.assertRaises(RuntimeError):
                        offline.check_recovery(
                            case, broken, status, generation, observed
                        )
                with self.assertRaises(RuntimeError):
                    offline.check_recovery(
                        case, calls, status, generation + 1, observed
                    )
                with self.assertRaises(RuntimeError):
                    offline.check_recovery(
                        case, calls, status, generation, None if observed else "msg-2"
                    )
        with self.assertRaises(RuntimeError):
            offline.check_recovery("sibling", ["send", "read"], "delivered", 2, "msg-2")
