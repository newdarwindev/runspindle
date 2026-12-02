import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.maintained_lane_worker import (
    LEGACY_HOST_REGISTRY_CORE,
    PINNED_HOST_REGISTRY_CAPABILITIES,
    host_registry_locator,
    host_registry_protocol,
)


class HostRegistryLocatorTests(unittest.TestCase):
    def test_current_composition_pin_keeps_legacy_command_shape(self) -> None:
        lock = json.loads(
            (Path(__file__).resolve().parents[1] / "composition.lock.json").read_bytes()
        )
        core = next(
            item["commit"] for item in lock["components"] if item["component"] == "core"
        )
        self.assertEqual(core, LEGACY_HOST_REGISTRY_CORE)
        with patch.object(subprocess, "run") as probe:
            self.assertEqual(host_registry_protocol(core, "/binary", {}), "legacy")
            probe.assert_not_called()
        self.assertEqual(
            host_registry_locator("legacy", "registry", "original-run"),
            {"registry_id": "registry"},
        )

    def test_versioned_capability_allows_a_future_merge_sha(self) -> None:
        reply = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps(PINNED_HOST_REGISTRY_CAPABILITIES)
        )
        with patch.object(subprocess, "run", return_value=reply) as probe:
            protocol = host_registry_protocol("f" * 40, "/binary", {"TEST": "1"})
        probe.assert_called_once_with(
            ["/binary", "host-registry-capabilities"],
            capture_output=True,
            text=True,
            cwd="/tmp",
            env={"TEST": "1"},
            timeout=10,
        )
        locator = host_registry_locator(protocol, "registry", "original-run")
        self.assertEqual(locator, {"registry_id": "registry", "run_id": "original-run"})
        command = {"command": "admit_host", **locator, "request": {}}
        self.assertEqual(command["run_id"], "original-run")
        with self.assertRaisesRegex(ValueError, "did not return"):
            host_registry_locator(protocol, "registry", "")

    def test_probe_error_or_changed_capability_never_falls_back(self) -> None:
        for result in (
            subprocess.CompletedProcess(args=[], returncode=1, stdout=""),
            subprocess.CompletedProcess(args=[], returncode=0, stdout="not json"),
            subprocess.CompletedProcess(args=[], returncode=0, stdout="{}"),
        ):
            with (
                self.subTest(result=result),
                patch.object(subprocess, "run", return_value=result),
            ):
                with self.assertRaises(ValueError):
                    host_registry_protocol("f" * 40, "/binary", {})
        with self.assertRaisesRegex(ValueError, "unreviewed"):
            host_registry_locator("other", "registry", "original-run")


if __name__ == "__main__":
    unittest.main()
