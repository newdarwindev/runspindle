"""Measure a CPU runtime in a fresh no-network process with its files write-denied."""

from __future__ import annotations

import argparse
import errno
import importlib
import os
import sys
from pathlib import Path
from typing import Any

from tools.invoice_cpu_trial import check_isolation, runtime_identity, tree, write
from tools.invoice_trial_plan import digest


def snapshot(native: Path | None = None) -> dict[str, Any]:
    check_isolation()
    torch = importlib.import_module("torch")
    if not os.__file__ or not torch.__file__:
        raise RuntimeError("runtime paths unavailable")
    probes = {
        "interpreter": Path(sys.executable).resolve(),
        "standard_library": Path(os.__file__).resolve(),
        "installed_backend": Path(torch.__file__).resolve(),
    }
    if native:
        probes.update(
            native_completion=native / "llama-completion",
            native_library=(native / "libllama.dylib").resolve(),
        )
    for label, path in probes.items():
        # Opening without truncation checks permission without altering file bytes.
        try:
            handle = os.open(path, os.O_WRONLY)
        except OSError as exc:
            if exc.errno != errno.EPERM:
                raise RuntimeError("unverified sandbox write denial: " + label) from exc
        else:
            os.close(handle)
            raise RuntimeError("runtime is writable: " + label)
    runtime = runtime_identity("Qwen2ForCausalLM")
    return dict(
        native_runtime=tree(native) if native else None,
        runtime=runtime,
        runtime_sha256=digest(runtime),
        write_denied=list(probes),
        network_denied=["IPv4", "IPv6"],
        bytecode_writes_disabled=sys.dont_write_bytecode,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--native", type=Path)
    args = parser.parse_args()
    write(args.output, snapshot(args.native))
