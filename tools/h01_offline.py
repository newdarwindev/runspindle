"""Run the bounded H01 synthetic regression on a prepared, offline Linux host."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

from tools.runtime_integration_scenario import ROOT, Blocked, git, inventory, sha
from tools.tether_delivery_scenario import command

HERE = ROOT / "conformance/h01"
SIGNED = "8a224487af218b5e54732b5e8dd5c567fa988f4c739684142be75b76e7a23d27"
EDIT = "76880da25c11f4b7b74f7a16a3b4794bdcc46bc00e621defa46b28421ca55509"
MODES = {"normal": "-ISB", "optimized": "-ISBO"}
CASES = {
    "h01_edit": ("synthetic_h01_edit_retention_only",),
    "h01_artifact": ("synthetic_ev2_core_artifact_only",),
    "h01_ingress": ("h01_ingress_replay",),
    "h01_projection": ("h01_projection",),
    "h01_joint": (
        "synthetic_ev2_abrupt",
        "synthetic_ev2_joint_original_thread",
        "synthetic_ev2_restart",
    ),
    "signed_import": ("signed_h01_import_and_replay",),
}


def create_scratch(root: Path, work: Path) -> Path:
    if not work.is_absolute() or work.resolve().is_relative_to(root) or work.exists():
        raise Blocked("use a new absolute scratch directory outside the checkout")
    work.mkdir(mode=0o700)
    return work.resolve(strict=True)


def compare_output(work: Path, name: str, expected: str | None = None) -> bytes:
    data = (work / "normal" / name).read_bytes()
    if not data or data != (work / "optimized" / name).read_bytes():
        raise RuntimeError(f"empty or different output between modes: {name}")
    if expected is not None and sha(data) != expected:
        raise RuntimeError("signed batch differs from the reviewed input")
    return data


def check_list(cases: tuple[str, ...], text: str) -> None:
    names = [
        line.removesuffix(": test")
        for line in text.splitlines()
        if line.endswith(": test")
    ]
    if sorted(names) != sorted(cases):
        raise RuntimeError("missing, duplicated or unexpected Rust test")


def check_result(count: int, text: str) -> None:
    # The restart tests spawn the same binary. Workers emit their own summaries.
    lines = [s for s in text.splitlines() if s.startswith("test result:")]
    expected = f"test result: ok. {count} passed; 0 failed; 0 ignored; 0 measured; 0 filtered out;"
    if not lines or not lines[-1].startswith(expected):
        raise RuntimeError("the complete parent test suite did not pass")


def stage(work: Path, env: dict[str, str]) -> Path:
    for mode, flags in MODES.items():
        output = command(
            [sys.executable, flags, str(HERE / "assemble.py"), str(work / mode)],
            ROOT,
            env,
            90,
            mode,
        )
        (work / f"{mode}.log").write_text(output)
    compare_output(work, "signed/pending.json", SIGNED)
    if compare_output(work, "ev2.sha256").decode() != EDIT:
        raise RuntimeError("canonical Ev2 input changed")
    core = work / "core"
    core.mkdir()
    # Export the checked index into scratch. Never add tests to the pinned submodule.
    git(ROOT / "components/core", "checkout-index", "--all", f"--prefix={core}/")
    tests = core / "tests"
    signed = tests / "signed_h01"
    signed.mkdir()
    for mode in MODES:
        (signed / f"{mode}.json").write_bytes(
            (work / mode / "signed/pending.json").read_bytes()
        )
    for target in CASES:
        name = f"{target}.rs"
        data = (
            (HERE / name).read_bytes()
            if target == "signed_import"
            else compare_output(work, name)
        )
        with (tests / name).open("xb") as out:
            out.write(data)
    return core


def build(core: Path, work: Path, env: dict[str, str]) -> dict[str, Path]:
    args = [
        "cargo",
        "test",
        "--offline",
        "--locked",
        "--no-run",
        "--features",
        "verified-authority",
        "--message-format=json",
    ]
    for target in CASES:
        args.extend(["--test", target])
    output = command(args, core, env, 900, "build pinned Core tests")
    binaries: dict[str, Path] = {}
    for line in output.splitlines():
        if not line.startswith("{"):
            continue
        item = json.loads(line)
        if item.get("reason") != "compiler-artifact" or item["target"]["kind"] != [
            "test"
        ]:
            continue
        name = item["target"]["name"]
        path = Path(item["executable"]).resolve(strict=True)
        if (
            name not in CASES
            or name in binaries
            or "verified-authority" not in item["features"]
            or Path(item["target"]["src_path"]) != core / f"tests/{name}.rs"
            or not path.is_relative_to(work / "target")
        ):
            raise RuntimeError("unexpected Cargo test artifact")
        binaries[name] = path
    if binaries.keys() != CASES.keys():
        raise RuntimeError("incomplete Cargo test set")
    return binaries


def exercise(work: Path, binaries: dict[str, Path], env: dict[str, str]) -> None:
    scratch = work / "cases"
    scratch.mkdir()
    # Keep host sessions, IPC, credentials, and real destinations out of the tests.
    isolate = [
        "bwrap",
        "--die-with-parent",
        "--unshare-all",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/bin",
        "/bin",
        "--ro-bind",
        str(HERE),
        "/src/conformance/h01",
        "--ro-bind",
        str(ROOT / "components/tether"),
        "/src/components/tether",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--bind",
        str(scratch),
        "/work",
        "--chdir",
        "/work",
        "--setenv",
        "H01_SCRATCH",
        "/work",
        "--setenv",
        "H01_DRIVER",
        "/src/conformance/h01/joint.py",
        "--setenv",
        "H01_PROJECTION",
        "/src/conformance/h01/projection.py",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "HOME",
        "/tmp",
    ]
    for name, cases in CASES.items():
        run = isolate + ["--ro-bind", str(binaries[name]), "/suite", "/suite"]
        check_list(cases, command(run + ["--list"], work, env, 20, name))
        output = command(run + ["--test-threads=1"], work, env, 90, name)
        (work / f"{name}.log").write_text(output)
        check_result(len(cases), output)


def check_recovery(
    case: str, calls: list[str], state: str, generation: int, observed: str | None
) -> None:
    expected = {
        "original": (["send", "read"], "delivered", 2, "msg-2"),
        "sibling": (["send", "read"], "unknown", 2, None),
        "restart": (["send", "read", "read"], "delivered", 2, "msg-2"),
        "abrupt": (
            ["send", "outage", "wrong_thread", "read", "read"],
            "delivered",
            3,
            "msg-2",
        ),
    }
    if (calls, state, generation, observed) != expected[case]:
        raise RuntimeError(f"inconsistent recovery in {case}")


def observe(cases: Path) -> None:
    """Read all three stores again after every worker has exited."""

    def rows(path: Path, query: str) -> list[tuple[Any, ...]]:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(query).fetchall()

    for case in ("original", "sibling", "restart", "abrupt"):
        d = cases / case
        calls = [
            r[0] for r in rows(d / "peer", "SELECT action FROM calls ORDER BY rowid")
        ]
        (effect,) = rows(d / "peer", "SELECT op,msg,t,content FROM effects")
        thread = "1700000000.000009" if case == "sibling" else "1700000000.000000"
        if effect != ("delivery-2", "msg-2", thread, b"synthetic exact accepted bytes"):
            raise RuntimeError("wrong synthetic effect or destination")
        ((operation, observed),) = rows(
            d / "journal", "SELECT operation,observed FROM provider_attempts"
        )
        ((op, state, generation, request, receipt),) = rows(
            d / "core.sqlite",
            "SELECT operation,state,generation,request,receipt FROM outbox",
        )
        check_recovery(case, calls, state, generation, observed)
        expected = (
            {"request": json.loads(request), "receipt_id": observed}
            if observed
            else None
        )
        if (
            operation != "delivery-2"
            or op != operation
            or (json.loads(receipt) if receipt is not None else None) != expected
        ):
            raise RuntimeError("inconsistent synthetic delivery receipt")


def run(work: Path) -> dict[str, Any]:
    if sys.platform != "linux" or socket.if_nameindex() != [(1, "lo")]:
        raise Blocked("use a private Linux network namespace with only loopback")
    if any(shutil.which(t) is None for t in ("bwrap", "cargo", "git")):
        raise Blocked("need bubblewrap, Git and a prepared Cargo toolchain")
    if git(ROOT, "status", "--porcelain", "--untracked-files=all"):
        raise Blocked("composition checkout must match its committed tree")
    before = inventory(ROOT)
    work = create_scratch(ROOT, work)
    env = {
        k: os.environ[k]
        for k in (
            "HOME",
            "PATH",
            "CARGO_HOME",
            "RUSTUP_HOME",
            "PROTOC",
            "PROTOC_INCLUDE",
            "CARGO_BUILD_JOBS",
        )
        if k in os.environ
    }
    env.update(
        CARGO_TARGET_DIR=str(work / "target"),
        CARGO_NET_OFFLINE="true",
        CARGO_PROFILE_TEST_DEBUG="0",
        CARGO_INCREMENTAL="0",
        TMPDIR=str(work),
    )
    core = stage(work, env)
    exercise(work, build(core, work, env), env)
    observe(work / "cases")
    if inventory(ROOT) != before or git(
        ROOT, "status", "--porcelain", "--untracked-files=all"
    ):
        raise RuntimeError("source changed during the run")
    return dict(
        synthetic_tests="passed",
        cases=CASES,
        composition_head=before["composition_head"],
        signed_import_sha256=SIGNED,
        separate_ev2_sha256=EDIT,
        producer_modes=list(MODES),
        embedded_python="-ISB",
        joint_runtime="not_run",
        aggregate="blocked",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scratch", type=Path)
    try:
        result = run(parser.parse_args().scratch)
    except Blocked as exc:
        print(
            json.dumps(
                dict(synthetic_tests="blocked", reason=str(exc), aggregate="blocked")
            )
        )
        return 78
    except (
        OSError,
        ValueError,
        RuntimeError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print(
            json.dumps(
                dict(synthetic_tests="failed", reason=str(exc), aggregate="blocked")
            )
        )
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
