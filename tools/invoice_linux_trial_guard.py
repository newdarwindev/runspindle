"""Linux no-egress process guard for the pinned local invoice model trial."""

from __future__ import annotations

import errno
import importlib.metadata
import json
import os
import platform
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from tools import invoice_cpu_trial as cpu

GIB = 1024**3
RSS_CAP = 9 * GIB // 4
ADMISSION = 7 * GIB // 2
OUTPUT_CAP = 1 << 20
SANDBOX = Path("/usr/bin/bwrap")
ASSET_ROOT = Path("/srv/builds/cargo/runspindle-invoice-170-20261207")


def configure(asset_root: Path) -> None:
    global ASSET_ROOT
    ASSET_ROOT = asset_root.resolve(strict=True)


def _pressure() -> dict[str, float]:
    values: dict[str, float] = {}
    for line in Path("/proc/pressure/memory").read_text().splitlines():
        parts = line.split()
        values[parts[0]] = float(
            next(v.split("=", 1)[1] for v in parts[1:] if v.startswith("avg10="))
        )
    if set(values) != {"some", "full"}:
        raise RuntimeError("memory PSI unavailable")
    return values


def headroom() -> dict[str, Any]:
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, raw = line.split(":", 1)
        values[key] = int(raw.strip().split()[0]) * 1024
    return {
        "available_bytes": values["MemAvailable"],
        "total_bytes": values["MemTotal"],
        "swap_free_bytes": values["SwapFree"],
        "pressure_avg10_percent": _pressure(),
    }


def require_headroom(admission: bool = True) -> dict[str, Any]:
    state = headroom()
    floor = ADMISSION if admission else GIB
    pressure = state["pressure_avg10_percent"]
    if (
        state["available_bytes"] < floor
        or pressure["some"] > (1.0 if admission else 5.0)
        or pressure["full"] > 0.0
    ):
        raise RuntimeError("host memory pressure or headroom limit")
    return state


def _sandbox_prefix() -> list[str]:
    if not SANDBOX.is_file() or not ASSET_ROOT.is_dir():
        raise RuntimeError("no-egress sandbox or staged assets unavailable")
    root = str(ASSET_ROOT)
    return [
        str(SANDBOX),
        "--unshare-net",
        "--die-with-parent",
        "--new-session",
        "--ro-bind",
        "/usr",
        "/usr",
        "--ro-bind",
        "/lib",
        "/lib",
        "--ro-bind",
        "/lib64",
        "/lib64",
        "--ro-bind",
        "/etc/ld.so.cache",
        "/etc/ld.so.cache",
        "--dir",
        "/srv",
        "--dir",
        "/srv/builds",
        "--dir",
        "/srv/builds/cargo",
        "--ro-bind",
        root,
        root,
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--chdir",
        "/tmp",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "TMPDIR",
        "/tmp",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "LC_ALL",
        "C",
        "--setenv",
        "HF_HUB_OFFLINE",
        "1",
        "--setenv",
        "HF_HUB_DISABLE_TELEMETRY",
        "1",
        "--setenv",
        "HF_HUB_DISABLE_IMPLICIT_TOKEN",
        "1",
        "--",
    ]


def require_network_namespace() -> dict[str, Any]:
    parent_namespace = os.stat("/proc/self/ns/net").st_ino
    probe = (
        "import errno,os,socket;"
        "print(os.stat('/proc/self/ns/net').st_ino);"
        "r=open('/proc/net/route').read().splitlines()[1:];"
        "print('routes='+str(len(r)));"
        "s=socket.socket();a=s.connect_ex(('203.0.113.1',9));s.close();"
        "print('ipv4='+str(a));"
        "s=socket.socket(socket.AF_INET6);b=s.connect_ex(('2001:db8::1',9));s.close();"
        "print('ipv6='+str(b))"
    )
    result = subprocess.run(
        _sandbox_prefix() + ["/usr/bin/python3", "-c", probe],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env={"PATH": "/usr/bin:/bin", "HOME": "/tmp", "LC_ALL": "C"},
    )
    if result.returncode != 0:
        raise RuntimeError("network namespace probe failed")
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines()[1:])
    namespace = int(result.stdout.splitlines()[0])
    if namespace == parent_namespace or fields != {
        "routes": "0",
        "ipv4": str(errno.ENETUNREACH),
        "ipv6": str(errno.ENETUNREACH),
    }:
        raise RuntimeError("network namespace does not deny external routing")
    return {
        "unshared_network_namespace": True,
        "route_count": 0,
        "ipv4": "unreachable",
        "ipv6": "unreachable",
    }


def guarded(
    command: list[str],
    stdin: Path,
    prefix: Path,
    timeout: float,
    measurements: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record = measurements if measurements is not None else {}
    start = time.monotonic()
    if timeout <= 0:
        raise TimeoutError("native deadline")
    admission = require_headroom()
    record.update(
        admission=admission,
        last_host_state=admission,
        last_rss_bytes=None,
        observed_rss_bytes=0,
        peak_rss_bytes=None,
        process_reaped=False,
        network_isolation="bubblewrap_unshare_net",
    )
    stdout, stderr = prefix.with_suffix(".out"), prefix.with_suffix(".err")
    env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "TMPDIR": "/tmp", "LC_ALL": "C"}
    with stdin.open("rb") as inp, stdout.open("xb") as out, stderr.open("xb") as err:
        process = subprocess.Popen(
            _sandbox_prefix() + command,
            stdin=inp,
            stdout=out,
            stderr=err,
            start_new_session=True,
            env=env,
        )
        reaped = False
        try:
            while True:
                pid, status, usage = os.wait4(process.pid, os.WNOHANG)
                if pid:
                    reaped = True
                    break
                if time.monotonic() - start >= timeout:
                    raise TimeoutError("native deadline")
                if stdout.stat().st_size + stderr.stat().st_size > OUTPUT_CAP:
                    raise RuntimeError("native output ceiling")
                state = require_headroom(admission=False)
                record["last_host_state"] = state
                try:
                    status_text = Path(f"/proc/{process.pid}/status").read_text()
                    rss_line = next(
                        line
                        for line in status_text.splitlines()
                        if line.startswith("VmRSS:")
                    )
                    rss = int(rss_line.split()[1]) * 1024
                except (FileNotFoundError, StopIteration):
                    rss = 0
                record["last_rss_bytes"] = rss or None
                record["observed_rss_bytes"] = max(record["observed_rss_bytes"], rss)
                if rss > RSS_CAP:
                    raise RuntimeError("native RSS ceiling")
                time.sleep(0.04)
        finally:
            if not reaped:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _, status, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
            record.update(
                process_reaped=True,
                exit_code=process.returncode,
                wall_seconds=time.monotonic() - start,
                peak_rss_bytes=usage.ru_maxrss * 1024,
                cpu_seconds=usage.ru_utime + usage.ru_stime,
            )
    if process.returncode != 0:
        raise RuntimeError("native process failed")
    return record


def runtime_manifest(binaries: Path, model: Path, tokenizer: Path) -> dict[str, Any]:
    packages = {
        name: importlib.metadata.version(name)
        for name in ("tokenizers", "Jinja2", "MarkupSafe")
    }
    executable = Path(os.path.realpath(sys.executable))
    wheels = ASSET_ROOT / "python-wheels"
    if not wheels.is_dir():
        raise RuntimeError("pinned Python wheels unavailable")
    return {
        "schema": "runspindle.invoice-linux-runtime.v1",
        "model_revision": "Qwen/Qwen2.5-1.5B-Instruct-GGUF@91cad51170dc346986eccefdc2dd33a9da36ead9",
        "tokenizer_revision": "Qwen/Qwen2.5-1.5B-Instruct@989aa7980e4cf806f80c7fef2b1adb7bc71aa306",
        "llama_cpp_source_commit": "ba16f3f8c9ba560657c211d507039c3856d38d05",
        "llama_cpp_release_archive_sha256": cpu.sha(
            ASSET_ROOT / "runtime/llama-b12894-bin-ubuntu-x64.tar.gz"
        ),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "python_executable_sha256": cpu.sha(executable),
        "python_environment_tree": cpu.tree(Path(sys.prefix)),
        "packages": packages,
        "python_wheels": {
            path.name: cpu.sha(path) for path in sorted(wheels.glob("*.whl"))
        },
        "bubblewrap_sha256": cpu.sha(SANDBOX),
        "network_isolation": require_network_namespace(),
        "native_runtime_tree": cpu.tree(binaries),
        "model_sha256": cpu.sha(model),
        "tokenizer_tree": cpu.tree(tokenizer),
        "guard_sha256": cpu.sha(Path(__file__)),
    }


def write(path: Path, value: Any) -> None:
    with path.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
