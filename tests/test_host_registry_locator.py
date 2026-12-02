import json
import unittest
from pathlib import Path

from tools.maintained_lane_worker import (
    LEGACY_HOST_REGISTRY_CORE,
    PINNED_HOST_REGISTRY_CORES,
    host_registry_locator,
)


class HostRegistryLocatorTests(unittest.TestCase):
    def test_current_composition_pin_keeps_legacy_command_shape(self) -> None:
        lock = json.loads((Path(__file__).resolve().parents[1] / "composition.lock.json").read_bytes())
        core = next(item["commit"] for item in lock["components"] if item["component"] == "core")
        self.assertEqual(core, LEGACY_HOST_REGISTRY_CORE)
        self.assertEqual(
            host_registry_locator(core, "registry", "original-run"),
            {"registry_id": "registry"},
        )

    def test_run_pinned_core_commands_carry_original_run(self) -> None:
        for core in PINNED_HOST_REGISTRY_CORES:
            with self.subTest(core=core):
                locator = host_registry_locator(core, "registry", "original-run")
                self.assertEqual(
                    locator,
                    {"registry_id": "registry", "run_id": "original-run"},
                )
                command = {"command": "admit_host", **locator, "request": {}}
                self.assertEqual(command["run_id"], "original-run")
                with self.assertRaisesRegex(ValueError, "did not return"):
                    host_registry_locator(core, "registry", "")

    def test_unreviewed_core_pin_cannot_fall_back_to_legacy_shape(self) -> None:
        with self.assertRaisesRegex(ValueError, "unreviewed"):
            host_registry_locator("f" * 40, "registry", "original-run")


if __name__ == "__main__":
    unittest.main()
