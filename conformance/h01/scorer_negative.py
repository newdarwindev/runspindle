"""Synthetic scorer control only. No adapter, component run or receipt."""

import sqlite3
import sys
from contextlib import closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory


def control(d: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    audit = import_module("joint").audit
    d.mkdir()
    with closing(sqlite3.connect(d / "peer", isolation_level=None)) as peer:
        peer.execute("CREATE TABLE calls(action)")
        peer.execute("INSERT INTO calls VALUES ('send'),('read'),('read')")
        peer.execute("CREATE TABLE effects(w,c,t,op,msg,body,artifact,name,content)")
        body = (
            "<pre>{&quot;kind&quot;: &quot;result&quot;, "
            "&quot;message&quot;: &quot;synthetic exact accepted bytes&quot;, "
            "&quot;version&quot;: &quot;runspindle.projection.v1&quot;}</pre>"
        )
        peer.execute(
            "INSERT INTO effects VALUES ('Wtest','Ctest','1700000000.000000',"
            "'delivery-2','msg-2',?,'h01-artifact','result.txt',?)",
            (body, b"synthetic exact accepted bytes"),
        )
        with closing(sqlite3.connect(d / "journal", isolation_level=None)) as db:
            db.execute(
                "CREATE TABLE provider_attempts(operation,acknowledgement,observed,conflict)"
            )
            db.execute(
                "INSERT INTO provider_attempts VALUES ('delivery-2',NULL,'msg-2',0)"
            )
        with closing(sqlite3.connect(d / "app", isolation_level=None)) as db:
            db.execute("CREATE TABLE heads(task,revision)")
            db.execute(
                "INSERT INTO heads VALUES (?, '2')",
                (
                    "tether-task:4b459506fe1957a55986ad8aec8f85415b661060af9d562d70732d55d08cf386",
                ),
            )
        audit(d)
        peer.execute("INSERT INTO calls VALUES ('send')")
        try:
            audit(d)
        except ValueError as exc:
            if str(exc) != "joint fixture mismatch":
                raise
        else:
            raise AssertionError("scorer accepted a second send with one effect")


if __name__ == "__main__":
    with TemporaryDirectory(dir=Path(sys.argv[1]).resolve(strict=True)) as tmp:
        control(Path(tmp) / "restart")
