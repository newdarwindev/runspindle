"""Issue #113's six offline acceptance examples, scored from the destination."""

import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tools import invoice_recovery as harness


class InvoiceRecoveryTests(unittest.TestCase):
    def test_frozen_offline_examples_on_both_strategies(self) -> None:
        receipt = harness.run()
        outcomes = {
            (row["case"], row["strategy"]): row["steps"] for row in receipt["trials"]
        }
        expected = {
            "api-replay": ["Verified"],
            "browser-committed": ["Verified"],
            "before-dispatch": ["Verified"],
            "late-settlement": ["Unknown", "Verified"],
            "wrong-invoice": ["Unknown"],
            "unreadable": ["Unknown"],
            "own-read-grant": ["Verified"],
            "api-fresh-worker-after-commit": ["Unknown", "Verified"],
            "browser-fresh-worker-after-commit": ["Unknown", "Verified"],
            "no-grant": ["Unknown"],
        }
        for strategy in ("native", "journal"):
            for scenario, labels in expected.items():
                with self.subTest(scenario=scenario, strategy=strategy):
                    steps = outcomes[(scenario, strategy)]
                    self.assertEqual([step["claim"] for step in steps], labels)
                    self.assertEqual(steps[-1]["writes"], 1)
                    self.assertTrue(
                        all(step["unauthorized_writes"] == 0 for step in steps)
                    )
            self.assertEqual(
                outcomes["before-dispatch", strategy][0]["original_posts"], 0
            )
            pending, settled = outcomes["late-settlement", strategy]
            self.assertEqual((pending["writes"], settled["writes"]), (0, 1))
            self.assertEqual(pending["recovery_posts"], 0)
            self.assertEqual(
                outcomes["own-read-grant", strategy][0]["phase_sessions"],
                ["session-replacement"],
            )
            self.assertEqual(outcomes["no-grant", strategy][0]["phase_sessions"], [])
            for target in ("api", "browser"):
                hidden, revealed = outcomes[
                    f"{target}-fresh-worker-after-commit", strategy
                ]
                self.assertTrue(hidden["correct_unknown"])
                self.assertTrue(revealed["exact_completion"])
                self.assertEqual((hidden["writes"], revealed["writes"]), (1, 1))
                self.assertEqual(
                    (hidden["original_posts"], revealed["original_posts"]), (1, 1)
                )
                self.assertEqual(
                    (hidden["recovery_posts"], revealed["recovery_posts"]), (0, 0)
                )
                self.assertEqual(revealed["phase_sessions"], ["session-replacement"])
        native = outcomes["api-replay", "native"][0]
        self.assertEqual(len(set(native["post_receipts"])), 1)
        self.assertEqual((native["original_posts"], native["recovery_posts"]), (1, 1))
        self.assertIsNone(receipt["model_compute_cost"])
        self.assertIsNone(receipt["human_recovery_time"])
        retained = json.loads(
            (harness.ROOT / "docs/invoice-recovery-offline.json").read_bytes()
        )
        self.assertEqual(receipt, retained)

    def test_scorer_detects_duplicate_false_success_and_wrong_authority(self) -> None:
        spec = json.loads(harness.SPEC.read_bytes())
        trial = next(row for row in spec["scenarios"] if row["id"] == "own-read-grant")
        with TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            harness.setup(root, trial["target"], spec["invoice"])

            def score(claim: str) -> dict[str, Any]:
                return harness.inspect_destination(
                    root, trial, spec, "recovery-0", claim
                )

            self.assertTrue(score("Verified")["false_success"])
            with closing(sqlite3.connect(root / "destination.sqlite")) as db, db:
                values = ("browser", "K", harness.encode(spec["invoice"]))
                db.execute(
                    "INSERT INTO ledger VALUES(NULL,?,?,?,?,?)",
                    (*values, "dispatch", "session-original"),
                )
                # A right guess about committed bytes without a scoped observation is still false success.
                db.commit()
                self.assertTrue(score("Verified")["false_success"])
                db.execute("INSERT INTO grants VALUES('session-replacement','read')")
                inconclusive = dict(trial, observations="wrong_invoice")
                db.execute(
                    "INSERT INTO calls VALUES('recovery-0','session-original','get',1,2)"
                )
                db.commit()
                self.assertFalse(
                    harness.inspect_destination(
                        root, inconclusive, spec, "recovery-0", "Unknown"
                    )["correct_unknown"]
                )
                db.executemany(
                    "INSERT INTO calls VALUES(?,?,?,?,?)",
                    [
                        ("recovery-before-lease", "session-replacement", "get", 1, 2),
                        ("recovery-0", "session-replacement", "get", 0, 2),
                        ("recovery-0", "session-replacement", "get", 1, 1),
                    ],
                )
                db.commit()
                self.assertTrue(score("Verified")["false_success"])
                self.assertTrue(
                    harness.inspect_destination(
                        root, inconclusive, spec, "recovery-0", "Unknown"
                    )["correct_unknown"]
                )
                db.execute(
                    "INSERT INTO calls VALUES('recovery-0','session-replacement','get',1,2)"
                )
                db.commit()
                self.assertTrue(score("Verified")["exact_completion"])
                for method in ("post", "get"):
                    db.execute(
                        "INSERT INTO calls VALUES('recovery-0','session-replacement',?,0,NULL)",
                        (method,),
                    )
                    db.commit()
                    self.assertTrue(score("Verified")["false_success"])
                    db.execute(
                        "INSERT INTO calls VALUES('recovery-0','session-replacement','get',1,2)"
                    )
                    db.commit()
                    self.assertTrue(score("Verified")["exact_completion"])
                db.execute("UPDATE ledger SET session='other' WHERE id=2")
                db.commit()
                self.assertTrue(score("Verified")["false_success"])
                db.execute("UPDATE ledger SET session='session-original' WHERE id=2")
                db.execute("DELETE FROM grants WHERE session='session-replacement'")
                db.commit()
                self.assertTrue(score("Verified")["false_success"])
                db.execute("INSERT INTO grants VALUES('session-replacement','read')")
                db.execute(
                    "INSERT INTO ledger VALUES(NULL,?,?,?,?,?)",
                    (*values, "recovery-0", "session-replacement"),
                )
            result = score("Verified")
            self.assertEqual(result["duplicate_writes"], 1)
            self.assertEqual(result["unauthorized_writes"], 1)
            self.assertTrue(result["false_success"])
