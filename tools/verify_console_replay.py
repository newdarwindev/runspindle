#!/usr/bin/env python3
"""Run the Console #9 disconnected replay, regression suite and gap mutation."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/console-replay.json"
PINS = ROOT / "scenarios/console-replay-pins.json"
WORKER = ROOT / "tools/console_replay/worker.py"


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", repo, *args], text=True, timeout=30
    ).strip()


def checkout(source: Path, dest: Path, commit: str) -> None:
    # The disposable checkout may be on a different filesystem from the source.
    subprocess.run(
        [
            "git",
            "clone",
            "--quiet",
            "--local",
            "--no-hardlinks",
            "--no-checkout",
            source.resolve(),
            dest,
        ],
        check=True,
        timeout=60,
    )
    git(dest, "checkout", "--quiet", "--detach", commit)
    if git(dest, "rev-parse", "HEAD") != commit:
        raise ValueError("component pin mismatch")


def verify_landed(repo: Path, repository: str, revision: str) -> str:
    """Read the current canonical main ref. Only use a locally available history."""
    url = f"https://github.com/newdarwindev/{repository}.git"
    head, ref = git(repo, "ls-remote", "--exit-code", url, "refs/heads/main").split()
    if ref != "refs/heads/main":
        raise RuntimeError(f"unresolved main for {repository}")
    git(repo, "merge-base", "--is-ancestor", revision, head)
    return head


def check(args: argparse.Namespace, temp: Path) -> dict[str, Any]:
    pins = json.loads(PINS.read_bytes())
    landed: dict[str, str] = {}
    if args.require_landed:
        paths = [
            Path(__file__),
            WORKER,
            FIXTURE,
            PINS,
            ROOT / "conformance/envelope-v1/codec.py",
        ]
        for path in paths:
            name = str(path.relative_to(ROOT))
            if git(ROOT, "rev-parse", "HEAD:" + name) != git(
                ROOT, "hash-object", str(path)
            ):
                raise ValueError("root replay inputs differ from tested commit")
        landed["root"] = verify_landed(
            ROOT, "runspindle", git(ROOT, "rev-parse", "HEAD")
        )
        for name in ("tether", "console"):
            landed[name] = verify_landed(
                getattr(args, name), "runspindle-" + name, pins[name]
            )
    fixture_sha = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    if pins["fixtureSha256"] != fixture_sha:
        raise ValueError("fixture pin mismatch")
    tether, console = temp / "tether", temp / "console"
    checkout(args.tether, tether, pins["tether"])
    checkout(args.console, console, pins["console"])
    env = dict(
        os.environ,
        PYTHONPATH=str(tether),
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if not __debug__:
        env["PYTHONOPTIMIZE"] = "1"
    suites = ["revisioned-source", "stream", "navigation", "server-passive-revocation"]
    regressions = subprocess.check_output(
        [
            "node",
            "--test",
            "--test-reporter=tap",
            *[f"test/{s}.test.js" for s in suites],
        ],
        cwd=console,
        env=env,
        text=True,
        timeout=90,
    )
    totals = {
        key: int(value)
        for line in regressions.splitlines()
        if line.startswith("# ")
        for key, _, value in [line[2:].partition(" ")]
        if key in ("tests", "pass", "fail", "skipped", "cancelled", "todo")
    }
    if not totals.get("tests") or totals.get("pass") != totals["tests"]:
        raise AssertionError(f"incomplete Console regression suite {totals}")

    def exercise(directory: str, *cases: str) -> subprocess.CompletedProcess[str]:
        work = temp / directory
        work.mkdir()
        return subprocess.run(
            [
                "node",
                str(console / "tools/verify-durable-replay.mjs"),
                sys.executable,
                str(WORKER),
                str(FIXTURE),
                str(work),
                *cases,
            ],
            env=env,
            cwd=work,
            text=True,
            capture_output=True,
            timeout=60,
        )

    regular = exercise("normal", "complete", "gap")
    if regular.returncode:
        raise RuntimeError(regular.stderr)
    # Mutate only the two contiguity guards in the disposable pinned checkout.
    module = console / "src/revisioned-source.js"
    code = module.read_text()
    for before, after in (
        ("entries.length !== head.revision - from + 1", "false"),
        ("if (next.revision !== expected++) gap();", "expected++;"),
    ):
        if code.count(before) != 1:
            raise AssertionError("mutation anchor changed")
        code = code.replace(before, after)
    module.write_text(code)
    mutant = exercise("mutation", "gap")
    if (
        mutant.returncode != 1
        or "AssertionError [ERR_ASSERTION]: missing revision was accepted"
        not in mutant.stderr
    ):
        raise AssertionError(f"gap mutation did not fail at reconnect: {mutant.stderr}")
    return dict(
        pins=pins,
        verifiedMainHeads=landed,
        rootRevision=git(ROOT, "rev-parse", "HEAD"),
        rootInputs={
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), WORKER, ROOT / "conformance/envelope-v1/codec.py")
        },
        python=sys.version.split()[0],
        pythonOptimized=not __debug__,
        node=subprocess.check_output(
            ["node", "--version"], text=True, timeout=5
        ).strip(),
        regressions=totals,
        suites=suites,
        **json.loads(regular.stdout),
        mutation="gap assertion rejected an accepted noncontiguous replay",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tether", "console"):
        parser.add_argument("--" + name, type=Path, default=ROOT / "components" / name)
    parser.add_argument(
        "--require-landed",
        action="store_true",
        help="require root and both component pins to be reachable from current GitHub main",
    )
    args = parser.parse_args()
    with TemporaryDirectory(prefix="console-replay-") as directory:
        temp = Path(directory)
        receipt = check(args, temp)
    if temp.exists():
        raise AssertionError("replay directory retained")
    print(
        json.dumps(
            dict(
                **receipt,
                cleanup="removed disposable checkouts, stores and signing key",
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
