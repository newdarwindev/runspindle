"""Exercise the existing synthetic producers. No runtime observations are issued."""

from __future__ import annotations

import socket
import sys
from contextlib import redirect_stdout
from importlib import import_module
from pathlib import Path
from unittest.mock import patch


def generate(directory: Path) -> None:
    if socket.if_nameindex() != [(1, "lo")]:
        raise RuntimeError("run inside an isolated offline network namespace")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    pin = import_module("emit_test")
    directory.mkdir(mode=0o700)
    disk = directory / "thread"
    disk.mkdir()
    with patch("socket.socket", side_effect=AssertionError("offline fixture")):
        signed = directory / "signed"
        import_module("signed_ingress").run(signed)
        (directory / "ev2.sha256").write_text(pin.EDIT)
        thread = import_module("thread_case")
        thread.run(None)
        thread.run(disk)
        import_module("scorer_negative").control(directory / "restart")
        (directory / "h01_edit.rs").write_text(pin.generate())
        artifact = import_module("emit_artifact").generate()
        (directory / "h01_artifact.rs").write_text(artifact)
        with (directory / "h01_ingress.rs").open("x") as out, redirect_stdout(out):
            import_module("ingress_replay").emit(directory / "ingress.sqlite")
        for module in ("projection", "joint"):
            with (
                (directory / f"h01_{module}.rs").open("x") as out,
                redirect_stdout(out),
            ):
                import_module(module).emit()


if __name__ == "__main__":
    (output,) = sys.argv[1:]
    generate(Path(output))
