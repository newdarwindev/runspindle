"""Run the pinned, standalone synthetic fixture in a prepared demo-suite checkout."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

SUITE = "39d81f429e7d009a48e53ac0638a31a786fe3a62"
FIXTURE = "da584ad25eadf6277b06dc5cfd241d8514ab1e2f"


def probe(directory: Path) -> dict[str, Any]:
    directory = directory.resolve()

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=directory, text=True).strip()

    if (
        git("rev-parse", "HEAD") != SUITE
        or git("status", "--porcelain")
        or any(
            line[0] != " "
            for line in subprocess.check_output(
                ["git", "submodule", "status", "--recursive"], cwd=directory, text=True
            ).splitlines()
        )
        or git("-C", "workflows/bookkeeper-deposit", "rev-parse", "HEAD") != FIXTURE
    ):
        raise ValueError("pinned clean demo suite and fixtures required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "HOME",
            "PATH",
            "TMPDIR",
            "BROWSER_CHANNEL",
            "CHROMIUM_PATH",
            "PLAYWRIGHT_BROWSERS_PATH",
        }
    }
    command = [sys.executable, "-B", "-u", "tools/demo.py"]
    with subprocess.Popen(
        command + ["up"], cwd=directory, env=env, stdout=subprocess.PIPE, text=True
    ) as server:
        try:
            assert server.stdout is not None
            if not server.stdout.readline().startswith("Fixture apps: "):
                raise RuntimeError("fixture services unavailable")
            data = json.loads(
                subprocess.check_output(
                    command + ["deposit-probe"], cwd=directory, env=env
                )
            )
        finally:
            server.terminate()
            server.wait(timeout=10)
    if (
        data["upstreamExecuted"] is not False
        or data["observer_revision"] != SUITE
        or data["fixture_revision"] != FIXTURE
    ):
        raise ValueError("unexpected fixture provenance")
    data["product_latency"] = None
    data["missing_reason"] = "fixture-only execution"
    return cast(dict[str, Any], data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    print(json.dumps(probe(parser.parse_args().directory)))
