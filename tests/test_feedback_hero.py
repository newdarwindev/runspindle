"""Candidate component integration, never a replacement for existing hero gates."""

import io
import json
import os
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import feedback_hero as hero
from tools import hygiene, materialized_feedback_hero


class FeedbackHeroTests(unittest.TestCase):
    def test_missing_sources_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                hero.verify_sources(Path(directory) / "missing", Path(directory))

    def test_sql_observer_does_not_create_missing_store(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "absent.sqlite"
            with self.assertRaises(ValueError):
                hero.rows(path, "SELECT 1")
            self.assertFalse(path.exists())

    def test_historical_manifest_does_not_qualify_new_composition_pins(self) -> None:
        historical = hero.ROOT / "scenarios/feedback-collection-v1.json"
        manifest = json.loads(historical.read_bytes())
        lock = {
            x["component"]: x
            for x in json.loads((hero.ROOT / "composition.lock.json").read_bytes())[
                "components"
            ]
        }
        self.assertEqual(set(manifest["sources"]), {"tether", "refinery"})
        for name, source in manifest["sources"].items():
            self.assertNotEqual(source["base"], lock[name]["commit"])
            self.assertEqual(source["commit"], source["base"])
            self.assertTrue(source["files"])

    def test_historical_tether_current_pin_mismatch_rejected_before_import(
        self,
    ) -> None:
        historical = hero.ROOT / "scenarios/feedback-collection-v1.json"
        manifest = json.loads(historical.read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)

            def fake_git(root: Path, *args: str) -> str:
                if args[0] == "rev-parse":
                    return str(manifest["sources"]["tether"]["commit"])
                return ""

            with (
                patch.object(hero, "MANIFEST", historical),
                patch.object(hero, "git", fake_git),
                patch.object(subprocess, "run") as ancestry,
            ):
                ancestry.return_value.returncode = 0
                with self.assertRaises(ValueError):
                    hero.verify_sources(source, source)

    def test_changed_source_bytes_rejected_before_import(self) -> None:
        manifest = json.loads(hero.MANIFEST.read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            selected = manifest["sources"]["tether"]
            for name in selected["files"]:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"changed")

            def fake_git(root: Path, *args: str) -> str:
                if args[0] == "rev-parse":
                    return str(selected["commit"])
                if args[0] == "ls-files" and "--stage" in args:
                    return "160000 " + str(selected["base"]) + " 0\tcomponents/tether"
                return ""

            with (
                patch.object(hero, "git", fake_git),
                patch.object(subprocess, "run") as ancestry,
            ):
                ancestry.return_value.returncode = 0
                with self.assertRaises(ValueError):
                    hero.verify_sources(source, source)

    def test_public_error_does_not_expose_canary(self) -> None:
        with (
            patch.object(
                subprocess,
                "run",
                side_effect=subprocess.TimeoutExpired(
                    ["PRIVATE_CANARY"], 1, output=b"PRIVATE_CANARY"
                ),
            ),
            patch("sys.argv", ["feedback_hero"]),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as diagnostic,
        ):
            self.assertEqual(hero.main(), 2)
        self.assertNotIn("PRIVATE_CANARY", output.getvalue() + diagnostic.getvalue())
        self.assertEqual(
            json.loads(output.getvalue()),
            {
                "lane": "H10.retained_feedback_collection",
                "status": "failed",
                "reason": "bounded_validation_error",
            },
        )
        self.assertEqual(
            json.loads(diagnostic.getvalue()),
            {
                "type": "verification_diagnostic",
                "version": 1,
                "stage": "h10_source",
                "code": "timeout",
            },
        )

    def test_feedback_worker_exit_uses_only_bounded_diagnostic(self) -> None:
        for cli in (hero, materialized_feedback_hero):
            with self.subTest(cli=cli):
                options = (
                    ["--mode", "joint"] if cli is materialized_feedback_hero else []
                )
                with (
                    patch.object(cli, "verify_sources", return_value={"sources": {}}),
                    patch.object(
                        materialized_feedback_hero,
                        "verify_family_split",
                        return_value={},
                    ),
                    patch.object(
                        subprocess,
                        "run",
                        return_value=subprocess.CompletedProcess(
                            ["PRIVATE_CANARY"], 7, b"PRIVATE_CANARY", b"PRIVATE_CANARY"
                        ),
                    ),
                    patch("sys.argv", ["feedback_hero", *options]),
                    redirect_stdout(io.StringIO()) as output,
                    redirect_stderr(io.StringIO()) as diagnostic,
                ):
                    self.assertEqual(cli.main(), 2)
                self.assertNotIn(
                    "PRIVATE_CANARY", output.getvalue() + diagnostic.getvalue()
                )
                self.assertEqual(json.loads(output.getvalue())["status"], "failed")
                found = hygiene.reported_failure(
                    diagnostic.getvalue(), check_id="feedback-hero"
                )
                expected = (
                    "h10_batch_prepare"
                    if cli is materialized_feedback_hero
                    else "h10_legacy_prepare"
                )
                self.assertEqual(
                    hygiene.diagnostic_summary(
                        {"id": "feedback-hero", "reported_diagnostic": found}
                    ),
                    f"reported={expected}/worker_exit_other (unverified)",
                )

    def test_exact_worker_outcomes_use_only_fixed_codes(self) -> None:
        stage = hero.FeedbackStage.BATCH_CRASH
        boundary = ["PRIVATE_CANARY"]
        for outcome, code in (
            (0, "worker_unexpected_success"),
            (1, "worker_exit_1"),
            (2, "worker_exit_2"),
            (-9, "worker_signalled"),
            (126, "worker_exit_other"),
            (subprocess.TimeoutExpired(boundary, 1), "worker_timeout"),
            (OSError("PRIVATE_CANARY"), "worker_start_failed"),
        ):
            with self.subTest(code=code), hero.feedback_diagnostic_scope():
                with (
                    patch.object(subprocess, "run") as run_mock,
                    redirect_stderr(io.StringIO()) as diagnostic,
                ):
                    if isinstance(outcome, Exception):
                        run_mock.side_effect = outcome
                    else:
                        run_mock.return_value = subprocess.CompletedProcess(
                            boundary, outcome, b"PRIVATE_CANARY", b"PRIVATE_CANARY"
                        )
                    try:
                        hero.run_feedback_worker(
                            boundary, stage=stage, expected=70, timeout=1
                        )
                    except ValueError as error:
                        hero.report_feedback_failure(error)
                    else:
                        self.fail("mismatch did not fail")
                self.assertNotIn("PRIVATE_CANARY", diagnostic.getvalue())
                self.assertEqual(
                    json.loads(diagnostic.getvalue()),
                    {
                        "type": "verification_diagnostic",
                        "version": 1,
                        "stage": "h10_batch_crash",
                        "code": code,
                    },
                )
                self.assertTrue(
                    hygiene.diagnostic_allowed("h10_batch_crash", code, "feedback-hero")
                )
                self.assertFalse(
                    hygiene.diagnostic_allowed("h10_batch_crash", code, "other-check")
                )
        with (
            hero.feedback_diagnostic_scope(),
            patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    boundary, 70, b"PRIVATE_CANARY", b"PRIVATE_CANARY"
                ),
            ),
            redirect_stderr(io.StringIO()) as diagnostic,
        ):
            hero.run_feedback_worker(boundary, stage=stage, expected=70, timeout=1)
        self.assertEqual(diagnostic.getvalue(), "")

    def test_all_batch_worker_phases_have_distinct_closed_diagnostics(self) -> None:
        mapping = materialized_feedback_hero.BATCH_WORKER_STAGES
        self.assertEqual(set(mapping), set(materialized_feedback_hero.PHASES))
        self.assertEqual(len(set(mapping.values())), len(mapping))
        for phase, stage in mapping.items():
            with self.subTest(phase=phase):
                self.assertEqual(stage, "h10_batch_" + phase)
                self.assertTrue(
                    hygiene.diagnostic_allowed(stage, "worker_exit", "feedback-hero")
                )
                self.assertFalse(
                    hygiene.diagnostic_allowed(stage, "worker_exit", "other-check")
                )

    def test_feedback_diagnostic_rejects_extras_unknown_values_and_wrong_checks(
        self,
    ) -> None:
        valid = {
            "type": "verification_diagnostic",
            "version": 1,
            "stage": "h10_source",
            "code": "timeout",
        }
        text = json.dumps(valid)
        for data, check in (
            (text, "python-tests"),
            (json.dumps(dict(valid, stage="PRIVATE_CANARY")), "feedback-hero"),
            (json.dumps(dict(valid, code="PRIVATE_CANARY")), "feedback-hero"),
            (json.dumps(dict(valid, message="PRIVATE_CANARY")), "feedback-hero"),
            (text + "\n" + text, "feedback-hero"),
        ):
            with self.subTest(check=check):
                report = hygiene.reported_failure(data, check_id=check)
                self.assertEqual(report["category"], "unclassified")
                self.assertNotIn("PRIVATE_CANARY", str(report))

    def test_legacy_parent_diagnostics_allow_only_closed_stage_values(self) -> None:
        from tools.feedback_hero import FeedbackStage

        for stage, expected in (
            (FeedbackStage.LEGACY_REPEAT_CHECK, "h10_legacy_repeat_check"),
            (FeedbackStage.LEGACY_RECOVERY_CHECK, "h10_legacy_recovery_check"),
            (FeedbackStage.LEGACY_SCHEMA_CHECK, "h10_legacy_schema_check"),
            (FeedbackStage.LEGACY_OUTCOME_CHECK, "h10_legacy_outcome_check"),
        ):

            def fail(*_paths: Path) -> None:
                with hero.feedback_stage(stage):
                    raise ValueError("PRIVATE_CANARY")

            with (
                self.subTest(stage=stage),
                patch.object(hero, "run", side_effect=fail),
                patch("sys.argv", ["feedback_hero"]),
                redirect_stdout(io.StringIO()) as output,
                redirect_stderr(io.StringIO()) as diagnostic,
            ):
                self.assertEqual(hero.main(), 2)
                self.assertNotIn(
                    "PRIVATE_CANARY", output.getvalue() + diagnostic.getvalue()
                )
                self.assertEqual(json.loads(output.getvalue())["status"], "failed")
                found = hygiene.reported_failure(
                    diagnostic.getvalue(), check_id="feedback-hero"
                )
                self.assertEqual(
                    hygiene.diagnostic_summary(
                        {"id": "feedback-hero", "reported_diagnostic": found}
                    ),
                    f"reported={expected}/validation (unverified)",
                )

    def test_legacy_positive_parent_check_is_classified(self) -> None:
        with (
            patch.object(hero, "verify_sources", return_value={}),
            patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["python3"], 0, b"", b""),
            ) as worker,
            patch.object(hero, "rows", return_value=[(1,)]),
            patch("sys.argv", ["feedback_hero"]),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()) as diagnostic,
        ):
            self.assertEqual(hero.main(), 2)
        worker.assert_called_once()
        found = hygiene.reported_failure(
            diagnostic.getvalue(), check_id="feedback-hero"
        )
        self.assertEqual(found["stage"], "h10_legacy_repeat_check")
        self.assertEqual(found["code"], "validation")

    def test_feedback_failure_summary_does_not_forward_child_text(self) -> None:
        envelope = {
            "type": "verification_diagnostic",
            "version": 1,
            "stage": "h10_batch_materialize",
            "code": "validation",
        }
        canary = "PRIVATE_CANARY"
        child = (
            f"print({json.dumps(envelope)!r}); print({canary!r}); raise SystemExit(2)"
        )
        with tempfile.TemporaryDirectory() as directory:
            entry = hygiene.run_entry(
                Path(directory),
                {"id": "feedback-hero", "command": ["python3", "-c", child]},
            )
        self.assertEqual((entry["status"], entry["exit_code"]), ("failed", 2))
        self.assertEqual(
            hygiene.failure_summary({"checks": [entry]}),
            [
                "hygiene failure: check=feedback-hero exit=2 "
                "reported=h10_batch_materialize/validation (unverified)"
            ],
        )
        self.assertNotIn("PRIVATE_CANARY", str(entry))

    def test_separate_cli_import_preserves_nested_feedback_diagnostic(self) -> None:
        # The direct script and materialized helper load the legacy module under
        # different names. The inner phase still belongs to the current CLI call.
        with patch.object(sys, "path", sys.path.copy()):
            cli = runpy.run_path(
                str(Path(hero.__file__).resolve()), run_name="feedback_cli_probe"
            )
        self.assertIsNot(cli["feedback_stage"], hero.feedback_stage)
        with (
            cli["feedback_diagnostic_scope"](),
            patch.object(
                materialized_feedback_hero,
                "verify_tether_source",
                side_effect=ValueError("PRIVATE_CANARY"),
            ),
            redirect_stderr(io.StringIO()) as output,
        ):
            with self.assertRaises(ValueError) as failure:
                with cli["feedback_stage"](hero.FeedbackStage.LEGACY_FOLLOWUP):
                    materialized_feedback_hero.run_tether_only(Path("unused-fixture"))
            cli["report_feedback_failure"](failure.exception)

        text = output.getvalue()
        self.assertNotIn("PRIVATE_CANARY", text)
        reported = hygiene.reported_failure(text, check_id="feedback-hero")
        self.assertEqual(
            hygiene.diagnostic_summary(
                {"id": "feedback-hero", "reported_diagnostic": reported}
            ),
            "reported=h10_tether_only/validation (unverified)",
        )

    def test_success_does_not_emit_feedback_diagnostic(self) -> None:
        with (
            patch.object(hero, "run", return_value={"status": "passed"}),
            patch("sys.argv", ["feedback_hero"]),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as diagnostic,
        ):
            self.assertEqual(hero.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), {"status": "passed"})
        self.assertEqual(diagnostic.getvalue(), "")

    @unittest.skipUnless(
        os.environ.get("RUNSPINDLE_FEEDBACK_HERO_REFINERY")
        and os.environ.get("RUNSPINDLE_FEEDBACK_HERO_TETHER"),
        "candidate source checkouts must be explicitly prepared; no fetch/fallback",
    )
    def test_ignored_root_bytecode_rejected_by_actual_worker(self) -> None:
        import py_compile

        source = Path(os.environ["RUNSPINDLE_FEEDBACK_HERO_REFINERY"])
        tether = Path(os.environ["RUNSPINDLE_FEEDBACK_HERO_TETHER"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkout = root / "candidate"
            subprocess.run(
                ["git", "clone", "--no-checkout", str(source), str(checkout)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(checkout),
                    "checkout",
                    "--detach",
                    hero.git(source, "rev-parse", "HEAD"),
                ],
                check=True,
                capture_output=True,
            )
            (checkout / ".git/info/exclude").write_text("html.pyc\n")
            payload = root / "payload.py"
            marker = root / "root-shadow-executed"
            payload.write_text(
                f"open({str(marker)!r}, 'w').write('executed')\n"
                "raise RuntimeError('ROOT_SHADOW_CANARY')\n"
            )
            py_compile.compile(
                str(payload), cfile=str(checkout / "html.pyc"), doraise=True
            )
            self.assertEqual(hero.git(checkout, "status", "--porcelain"), "")
            completed = subprocess.run(
                [
                    sys.executable,
                    *(["-O"] if sys.flags.optimize else []),
                    "-B",
                    str(Path(hero.__file__)),
                    "--worker",
                    "prepare",
                    "--directory",
                    str(root),
                    "--tether",
                    str(tether),
                    "--refinery",
                    str(checkout),
                ],
                env=dict(
                    os.environ,
                    PYTHONPYCACHEPREFIX=str(root / "cache"),
                    PYTHONDONTWRITEBYTECODE="1",
                ),
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertNotIn(b"ROOT_SHADOW_CANARY", completed.stdout + completed.stderr)
            self.assertEqual(json.loads(completed.stdout)["status"], "failed")
            self.assertFalse((root / "admission.sqlite").exists())
            self.assertFalse(marker.exists(), "untrusted root bytecode executed")

    @unittest.skipUnless(
        os.environ.get("RUNSPINDLE_FEEDBACK_HERO_REFINERY")
        and os.environ.get("RUNSPINDLE_FEEDBACK_HERO_TETHER"),
        "candidate source checkouts must be explicitly prepared; no fetch/fallback",
    )
    def test_ignored_sourceless_package_rejected_before_import(self) -> None:
        import py_compile

        source = Path(os.environ["RUNSPINDLE_FEEDBACK_HERO_REFINERY"])
        tether = Path(os.environ["RUNSPINDLE_FEEDBACK_HERO_TETHER"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkout = root / "candidate"
            subprocess.run(
                ["git", "clone", "--no-checkout", str(source), str(checkout)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(checkout),
                    "checkout",
                    "--detach",
                    hero.git(source, "rev-parse", "HEAD"),
                ],
                check=True,
                capture_output=True,
            )
            (checkout / ".git/info/exclude").write_text("refinery/storage/\n")
            package = checkout / "refinery/storage"
            package.mkdir()
            payload = root / "payload.py"
            payload.write_text("raise RuntimeError('SOURCE_SUBSTITUTION_CANARY')\n")
            py_compile.compile(
                str(payload), cfile=str(package / "__init__.pyc"), doraise=True
            )
            self.assertEqual(hero.git(checkout, "status", "--porcelain"), "")
            with patch.object(hero, "fixture") as fixture:
                with self.assertRaises(ValueError):
                    hero.worker(root, tether, checkout, "prepare")
                fixture.assert_not_called()

    @unittest.skipUnless(
        os.environ.get("RUNSPINDLE_FEEDBACK_HERO_REFINERY")
        and os.environ.get("RUNSPINDLE_FEEDBACK_HERO_TETHER"),
        "candidate source checkouts must be explicitly prepared; no fetch/fallback",
    )
    def test_actual_pinned_stores_twice_restart_negatives_and_mutation(self) -> None:
        # Run without -B: the observer must not write to pinned source checkouts.
        child = subprocess.run(
            [
                sys.executable,
                "-I",
                *(["-O"] if sys.flags.optimize else []),
                str(Path(hero.__file__).resolve()),
                "--tether",
                os.environ["RUNSPINDLE_FEEDBACK_HERO_TETHER"],
                "--refinery",
                os.environ["RUNSPINDLE_FEEDBACK_HERO_REFINERY"],
            ],
            stdout=subprocess.PIPE,
            check=True,
            timeout=180,
        )
        result = json.loads(child.stdout)
        self.assertEqual(result["status"], "passed")
        self.assertIs(
            result["materialized_batch"]["tether_only"]["refinery_imported"], False
        )
        self.assertEqual(result["repeat_runs"], 2)
        self.assertEqual(result["schema_reopen_denials"], 5)
        self.assertEqual(result["precommit_process_crash_recovery"], "passed")
        self.assertTrue(result["deliberate_mutation_detected"])
        self.assertEqual(result["system_acceptance"], "blocked")
        for candidate in ("TETHER", "REFINERY"):
            with self.subTest(candidate=candidate):
                root = Path(os.environ[f"RUNSPINDLE_FEEDBACK_HERO_{candidate}"])
                self.assertEqual(hero.git(root, "ls-files", "--others"), "")

    @unittest.skipUnless(
        os.environ.get("RUNSPINDLE_FEEDBACK_HERO_REFINERY")
        and os.environ.get("RUNSPINDLE_FEEDBACK_HERO_TETHER"),
        "candidate source checkouts must be explicitly prepared; no fetch/fallback",
    )
    def test_observer_rejects_rehashed_lineage_and_selection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "original"
            original.mkdir()
            for mode in ("prepare", "collect"):
                subprocess.run(
                    [
                        sys.executable,
                        *(["-O"] if sys.flags.optimize else []),
                        "-B",
                        str(Path(hero.__file__)),
                        "--worker",
                        mode,
                        "--directory",
                        str(original),
                        "--tether",
                        os.environ["RUNSPINDLE_FEEDBACK_HERO_TETHER"],
                        "--refinery",
                        os.environ["RUNSPINDLE_FEEDBACK_HERO_REFINERY"],
                    ],
                    env=dict(
                        os.environ,
                        PYTHONPYCACHEPREFIX=str(root / "cache"),
                        PYTHONDONTWRITEBYTECODE="1",
                    ),
                    capture_output=True,
                    check=True,
                    timeout=40,
                )
            self.assertEqual(hero.observe(original)["objects"], 6)

            for changed in ("selection", "batch", "example"):
                with self.subTest(changed=changed):
                    case = root / changed
                    shutil.copytree(original, case)
                    with closing(sqlite3.connect(case / "refinery.sqlite")) as db:
                        records = {
                            kind: json.loads(payload)
                            for kind, payload in db.execute(
                                "SELECT kind,payload FROM objects"
                            )
                        }
                        trigger = db.execute(
                            "SELECT sql FROM sqlite_master WHERE name='objects_UPDATE'"
                        ).fetchone()[0]
                        # Change the disposable copy as if the producer had written it.
                        db.execute("DROP TRIGGER objects_UPDATE")

                        def rewrite(kind: str) -> str:
                            payload = json.dumps(
                                records[kind], sort_keys=True, separators=(",", ":")
                            ).encode()
                            digest = hero.sha(payload)
                            db.execute(
                                "UPDATE objects SET identity=?,digest=?,payload=? WHERE kind=?",
                                (digest, digest, payload, kind),
                            )
                            return digest

                        lineage = records["lineage"]["dict"]
                        if changed == "selection":
                            receipt = records["feedback_collection"]["dict"]
                            selected = receipt["selected"]["tuple"][0]["dict"]
                            selected["selection"]["dict"]["feedback_id"] = "other"
                            lineage["collection_evidence"] = rewrite(
                                "feedback_collection"
                            )
                        elif changed == "batch":
                            batch_output = lineage["batch"]["tuple"][1]["tuple"][0]
                            batch_output["fields"]["revision"] = "2"
                        else:
                            dataset = lineage["dataset"]["fields"]
                            example = dataset["examples"]["tuple"][0]["fields"]
                            example["output"]["fields"]["revision"] = "2"
                        snapshot = rewrite("lineage")
                        db.execute(trigger)
                        db.commit()
                    result_path = case / "result.json"
                    result = json.loads(result_path.read_bytes())
                    result["snapshot"] = snapshot
                    result_path.write_text(json.dumps(result))
                    with self.assertRaises(ValueError):
                        hero.observe(case)


if __name__ == "__main__":
    unittest.main()
