"""Validate the bounded KPI wire types against the checked-in schema without dependencies."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMAS = json.loads(Path(__file__).with_name("schema.json").read_text())["$defs"]
TYPES = {
    "integer": int,
    "string": str,
    "boolean": bool,
    "object": dict,
    "array": list,
    "null": type(None),
}


def validate(value: Any, spec: dict[str, Any]) -> None:
    kinds = spec.get("type")
    if kinds and type(value) not in [
        TYPES[k] for k in ([kinds] if isinstance(kinds, str) else kinds)
    ]:
        raise ValueError("invalid metric type")
    if "const" in spec and (
        type(value) is not type(spec["const"]) or value != spec["const"]
    ):
        raise ValueError("invalid constant")
    if "enum" in spec and value not in spec["enum"]:
        raise ValueError("invalid enum")
    if "pattern" in spec and not re.fullmatch(spec["pattern"], value):
        raise ValueError("invalid measurement identity")
    if type(value) is int and not spec.get("minimum", value) <= value <= spec.get(
        "maximum", value
    ):
        raise ValueError("measurement out of bounds")
    if isinstance(value, list):
        if len(value) > spec.get("maxItems", 200000):
            raise ValueError("too many items")
        for item in value:
            validate(item, spec["items"])
    if isinstance(value, dict):
        if set(spec.get("required", [])) - value.keys():
            raise ValueError("missing required measurement")
        for key, item in value.items():
            if "propertyNames" in spec:
                validate(key, spec["propertyNames"])
            child = spec.get("properties", {}).get(
                key, spec.get("additionalProperties")
            )
            if not isinstance(child, dict):
                raise ValueError("unexpected measurement")
            validate(item, child)
