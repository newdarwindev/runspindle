"""Minimal Langfuse bridge for an independently configured, pinned local meter."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .accounting import BINDINGS, TOKENS, nanos, reconcile
from .execution import digest, usage_record
from .protocol import (
    BOUND,
    MAX_BYTES,
    MODEL,
    VERSION,
    Benchmark,
    encode,
    nonfinite,
    sha,
    unique,
)
from .scoring import Record, require


@dataclass(frozen=True)
class Meter:
    worker: int
    run: str
    day: str
    project_sha256: str
    executable: Path
    executable_sha256: str

    @property
    def session(self) -> str:
        return f"ND-API-{self.worker:02d}-{self.day}-{self.run}"

    def request(self, bench: Benchmark, local: Record) -> Record:
        """Send exactly the seven non-content fields permitted by the meter."""
        require(
            type(self.worker) is int
            and 1 <= self.worker <= 6
            and re.fullmatch("[a-z0-9-]{1,48}", self.run) is not None
            and re.fullmatch("[0-9]{8}", self.day) is not None
            and digest(self.project_sha256)
            and local["trace_project_sha256"] == self.project_sha256,
            "meter_identity",
        )
        require(
            local["test_id"] == VERSION
            and local["model"] == MODEL
            and local["benchmark_sha256"] == bench.identity
            and local["request_sha256"] == sha(bench.body)
            and local["service_tier"] == "default"
            and local["status"]
            in ("scored_pending_receipt", "unscorable_pending_receipt")
            and encode(
                [local["attempts"], local["retries"], local["reserved_usd_nanos"]]
            )
            == encode([1, 0, BOUND])
            and digest(local["provider_response_sha256"]),
            "wrong_workload",
        )
        usage = local["usage"]
        verified = usage_record(
            {
                **{name: usage[name] for name in TOKENS},
                "input_tokens_details": {"cached_tokens": usage["cached_input_tokens"]},
            }
        )
        require(encode(usage) == encode(verified), "local_usage")
        return {
            "worker": self.worker,
            "run": self.run,
            "receipt": local["provider_response_sha256"],
            "model": MODEL,
            "input": usage["input_tokens"],
            "cached": usage["cached_input_tokens"],
            "output": usage["output_tokens"],
        }

    def verify(self, bench: Benchmark, local: Record, raw: bytes) -> Record:
        """A readback must match the expected trace, generation, session and usage."""
        req = self.request(bench, local)
        require(len(raw) <= MAX_BYTES, "oversized")
        data = json.loads(
            raw.decode(),
            object_pairs_hook=unique,
            parse_float=Decimal,
            parse_constant=nonfinite,
        )
        require(
            isinstance(data, dict)
            and set(data)
            == {
                "trace",
                "observation",
                "environment",
                "session",
                "usage",
                "synthetic",
                "langfuse_usd",
            },
            "meter_result",
        )
        env = "nd-api-evaluation"
        trace = sha((env + req["receipt"]).encode())[:32]
        observation = sha(trace.encode())[:16]
        require(
            data["synthetic"] is False
            and data["environment"] == env
            and data["trace"] == trace
            and data["observation"] == observation
            and data["session"] == self.session,
            "meter_binding",
        )
        details = {"input": req["input"] - req["cached"], "output": req["output"]}
        if req["cached"]:
            details["input_cached_tokens"] = req["cached"]
        require(
            data["usage"] == details
            and all(type(n) is int for n in data["usage"].values()),
            "meter_usage",
        )
        amount = data["langfuse_usd"]
        require(type(amount) in (int, Decimal), "meter_amount")
        row = {
            **{name: local[name] for name in BINDINGS},
            **{name: local["usage"][name] for name in TOKENS},
            "trace_sha256": sha(trace.encode()),
            "generation_sha256": sha(observation.encode()),
            "metered_usd_nanos": nanos(str(amount)),
        }
        return {
            "meter_request": req,
            "readback": {**data, "langfuse_usd": str(amount)},
            "receipts": [row],
            "accounting": reconcile(bench, local, [row]),
        }

    def validate_executable(self) -> None:
        path = self.executable
        require(
            path.is_absolute()
            and path.resolve() == path
            and path.is_file()
            and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o022
            and os.access(path, os.X_OK)
            and sha(path.read_bytes()) == self.executable_sha256,
            "unverified_meter",
        )

    def submit(self, bench: Benchmark, local: Record) -> Record:
        """Never expose stderr or unverified readback. No automatic resubmission."""
        request = self.request(bench, local)
        self.validate_executable()
        environment = {
            k: os.environ[k] for k in ("HOME", "SSH_AUTH_SOCK") if k in os.environ
        }
        result = subprocess.run(
            [str(self.executable)],
            input=encode(request) + b"\n",
            capture_output=True,
            timeout=180,
            env={**environment, "PATH": "/usr/bin:/bin", "LANG": "C"},
            check=False,
        )
        require(result.returncode == 0, "meter_stopped_reconcile")
        return self.verify(bench, local, result.stdout)
