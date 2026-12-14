"""Composition report gates for the opt-in Core/Tether integration cases."""

import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from tools import tether_delivery_scenario as scenario
from tools.runtime_integration_scenario import Blocked


class DeliveryQualification(unittest.TestCase):
    def setUp(self) -> None:
        self.rust = "".join(f"test {case} ... ok\n" for case in scenario.CASES)
        self.python = (
            f"{scenario.MUTATION_CASE} (fixture.ExpectedBinding.test) ... ok\n"
        )

    def test_requires_every_exact_case_and_the_binding_mutations(self) -> None:
        result = scenario.observations(self.rust, self.python)
        self.assertEqual(result["durable_cases"], list(scenario.CASES))
        self.assertEqual(result["expected_binding_mutations"], scenario.MUTATION_CASE)

    def test_missing_ignored_and_duplicate_cases_fail(self) -> None:
        first = self.rust.splitlines(keepends=True)[0]
        for report in (
            "",
            self.rust.removeprefix(first),
            self.rust.replace(first, first.replace("ok", "ignored")),
            self.rust + first,
        ):
            with (
                self.subTest(report=report),
                self.assertRaisesRegex(RuntimeError, "missing, skipped or repeated"),
            ):
                scenario.observations(report, self.python)

    def test_skipped_mutation_gate_fails(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "mutations did not run"):
            scenario.observations(self.rust, self.python.replace("ok", "skipped"))

    def test_dirty_composition_is_blocked_before_component_load(self) -> None:
        with (
            patch.object(
                scenario, "git", return_value=" M composition.lock.json"
            ) as repository_git,
            self.assertRaisesRegex(Blocked, "committed tree"),
        ):
            scenario.source_inventory(pathlib.Path("."), pathlib.Path("../core"))
        repository_git.assert_called_once()

    def test_uninitialized_unrelated_components_are_bound_by_gitlinks(self) -> None:
        names = ("core", "host", "browser", "tether", "refinery", "console", "platform")
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            root = base / "composition"
            candidate = base / "core-candidate"
            core = root / "components/core"
            tether = root / "components/tether"
            root_commit = "b" * 40
            candidate_commit = "a" * 40
            pins = {name: f"{index:040x}" for index, name in enumerate(names, start=1)}
            host = pins["host"]
            for path in (root, candidate, core, tether):
                path.mkdir(parents=True, exist_ok=True)
            (candidate / ".git").mkdir()
            (core / "component.json").write_text("{}", encoding="utf-8")
            (tether / "component.json").write_text("{}", encoding="utf-8")
            (core / "Cargo.toml").write_text(
                f'runspindle-host = {{ git = "https://example.invalid/host", rev = "{host}" }}\n',
                encoding="utf-8",
            )
            (core / "Cargo.lock").write_text(
                f'source = "git+https://example.invalid/host?rev={host}#{host}"\n',
                encoding="utf-8",
            )
            (tether / "tests").mkdir()
            (tether / "tests/test_slack_upload.py").write_text(
                "# fixture\n", encoding="utf-8"
            )
            (root / "specs").mkdir()
            (root / "specs/tether-delivery-scenario-v1.json").write_text(
                json.dumps(
                    {
                        "version": scenario.VERSION,
                        "composition_tether": pins["tether"],
                        "core_candidate": {
                            "repository": "newdarwindev/runspindle-core",
                            "commit": candidate_commit,
                        },
                    }
                ),
                encoding="utf-8",
            )
            (root / "composition.lock.json").write_text(
                json.dumps(
                    {
                        "components": [
                            {
                                "component": name,
                                "path": f"components/{name}",
                                "commit": pins[name],
                            }
                            for name in names
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (root / "tools").mkdir()
            (root / "tools/tether_delivery_scenario.py").write_text(
                "# runner\n", encoding="utf-8"
            )
            (root / "tools/runtime_integration_scenario.py").write_text(
                "# shared\n", encoding="utf-8"
            )
            for relative in scenario.CORE_INPUTS:
                path = candidate / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# pinned input\n", encoding="utf-8")

            def fake_git(directory: pathlib.Path, *args: str) -> str:
                directory = pathlib.Path(directory)
                if directory == root and args == (
                    "status",
                    "--porcelain",
                    "--untracked-files=all",
                ):
                    return ""
                if directory == root and args == ("rev-parse", "HEAD"):
                    return root_commit
                if directory == root and args[:2] == ("ls-files", "--stage"):
                    relative = args[-1]
                    name = relative.removeprefix("components/")
                    return f"160000 {pins[name]} 0\t{relative}"
                if directory == candidate and args == ("rev-parse", "--show-toplevel"):
                    return str(candidate)
                if directory == candidate and args == ("rev-parse", "HEAD"):
                    return candidate_commit
                if directory in (candidate, core, tether) and args[0] == "status":
                    return ""
                if directory in (candidate, core, tether) and args[0] == "rev-parse":
                    return pins["core"] if directory == core else pins["tether"]
                if args[0] == "ls-files":
                    return ""
                raise AssertionError((directory, args))

            with patch.object(scenario, "git", side_effect=fake_git):
                result = scenario.source_inventory(root, candidate)

            self.assertEqual(set(result["components"]), set(names))
            self.assertEqual(result["components"]["browser"]["commit"], pins["browser"])
            self.assertEqual(result["core_candidate"]["commit"], candidate_commit)
