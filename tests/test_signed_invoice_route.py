"""The read-only route oracle must detect altered bytes, calls and predecessor records."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tools import signed_invoice_durable_trial as trial
from tools.browser_effect_hero import sha
from tools.signed_invoice_release import Artifact, route_observation


class SignedInvoiceRouteTests(unittest.TestCase):
    def test_unreviewed_revision_and_changed_archive_stop_before_worker(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with (
                patch.object(trial, "git", return_value=b"changed archive") as archive,
                patch("tools.signed_invoice_durable_trial.subprocess.run") as launch,
            ):
                with self.assertRaisesRegex(
                    AssertionError, "unknown Refinery candidate"
                ):
                    trial.run(root, root, "release", candidate="unreviewed")
                archive.assert_not_called()
                for revision in trial.REFINERY_ARCHIVES:
                    with (
                        self.subTest(revision=revision),
                        self.assertRaisesRegex(
                            AssertionError, "Refinery archive mismatch"
                        ),
                    ):
                        trial.run(root, root, "release", candidate=revision)
                launch.assert_not_called()

    def test_unchanged_digest_cannot_hide_changed_effect_or_approval(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = b"the originally approved synthetic bytes"
            artifact = Artifact("candidate-key", content, None, "approval-hash")
            expected = [("incumbent", artifact)]
            with (
                closing(sqlite3.connect(root / "local.sqlite")) as local,
                closing(sqlite3.connect(root / "refinery.sqlite")) as registry,
            ):
                local.executescript("""
                    CREATE TABLE active(environment,activation,generation,digest,content);
                    CREATE TABLE calls(id,action,activation,digest);
                """)
                registry.executescript("""
                    CREATE TABLE activations(environment,identity,generation,candidate,predecessor,approval,state);
                    CREATE TABLE environments(identity,generation,active,pending);
                    INSERT INTO activations VALUES('local','incumbent',1,'candidate-key',NULL,'approval-hash','active');
                    INSERT INTO environments VALUES('local',1,'candidate-key',NULL);
                """)
                local.execute(
                    "INSERT INTO active VALUES('local','incumbent',1,?,?)",
                    (sha(content), content),
                )
                local.execute(
                    "INSERT INTO calls VALUES(1,'load','incumbent',?)", (sha(content),)
                )
                local.commit()
                self.assertEqual(
                    route_observation(root, "initial", expected)["load_calls"], 1
                )
                for db, mutation, undo, reason in (
                    (local, "UPDATE active SET content=x'00'", "", "program bytes"),
                    (
                        local,
                        "INSERT INTO calls SELECT 2,action,activation,digest FROM calls",
                        "DELETE FROM calls WHERE id=2",
                        "serving effect",
                    ),
                    (
                        registry,
                        "UPDATE activations SET predecessor='wrong'",
                        "UPDATE activations SET predecessor=NULL",
                        "approval or predecessor",
                    ),
                    (
                        registry,
                        "UPDATE activations SET approval='wrong'",
                        "UPDATE activations SET approval='approval-hash'",
                        "approval or predecessor",
                    ),
                    (
                        registry,
                        "UPDATE environments SET pending='forged'",
                        "UPDATE environments SET pending=NULL",
                        "pending or active",
                    ),
                ):
                    with self.subTest(mutation=mutation):
                        db.execute(mutation)
                        db.commit()
                        with self.assertRaisesRegex(AssertionError, reason):
                            route_observation(root, "after_fault", expected)
                        if undo:
                            db.execute(undo)
                        else:
                            db.execute("UPDATE active SET content=?", (content,))
                        db.commit()
