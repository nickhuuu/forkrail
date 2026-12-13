"""An optional, strict OTLP/JSON bridge for sequential read-only tool spans.

The semantic conventions and wire format belong to OpenTelemetry. This is an
independent implementation of a documented subset, not a collector or exporter.
See docs/otlp.md for wire examples, explicit costs, and assumptions.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Any

from .replay import InputError, Observation, Recorder, parse_json


def _obj(value: Any, label: str) -> dict:
    if type(value) is not dict:
        raise InputError(f"invalid {label} object")
    return value


def _array(obj: dict, key: str) -> list:
    if type(obj.get(key)) is not list:
        raise InputError(f"expected {key} array")
    return obj[key]


def _integer(value: Any) -> int:
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]{1,20}", value):
        return int(value)
    raise InputError("expected integer or decimal integer string")


def _hex_id(value: Any, size: int) -> str:
    if (
        not isinstance(value, str)
        or len(value) != size
        or not re.fullmatch("[a-fA-F0-9]+", value)
        or not int(value, 16)
    ):
        raise InputError(f"expected a nonzero {size}-digit hex identifier")
    return value.lower()


def _fields(items: list, depth: int, selected: set[str] | None = None) -> dict:
    out = {}
    for item in items:
        k = _obj(item, "KeyValue").get("key")
        if not isinstance(k, str) or not k:
            raise InputError("invalid attribute key")
        if selected is not None and k not in selected:
            continue
        if k in out:
            raise InputError(f"duplicate attribute {k}")
        out[k] = _value(item.get("value"), depth)
    return out


def _value(wire: Any, depth: int) -> Any:
    if depth > 12:
        raise InputError("nested OTLP value exceeds depth limit")
    if len(_obj(wire, "AnyValue")) != 1:
        raise InputError("expected one populated AnyValue field")
    field, v = next(iter(wire.items()))
    if field == "stringValue" and isinstance(v, str):
        return v
    if field == "intValue":
        return _integer(v)
    if field == "doubleValue" and type(v) in (int, float):
        return float(v)
    if field == "boolValue" and type(v) is bool:
        return v
    if field in ("kvlistValue", "arrayValue"):
        inner = _obj(v, field)
        items = _array(inner, "values") if inner else []
        if field == "kvlistValue":
            return _fields(items, depth + 1)
        return [_value(child, depth + 1) for child in items]
    raise InputError(f"unsupported or malformed AnyValue: {field}")


OPERATION = "gen_ai.operation.name"
TOOL = "gen_ai.tool.name"
ARGS = "gen_ai.tool.call.arguments"
RESULT = "gen_ai.tool.call.result"
TOKENS = "forkrail.context.tokens"
ERROR = "error.type"


def _span_rows(document: dict):
    for resource in _array(_obj(document, "trace export"), "resourceSpans"):
        for scope in _array(_obj(resource, "resource"), "scopeSpans"):
            for span in _array(_obj(scope, "scope"), "spans"):
                yield _obj(span, "span")


def observations_from_otlp(
    document: dict, *, trace_id: str, read_tools: Collection[str], json_strings: bool = False
) -> tuple[Observation, ...]:
    """Extract one trace with an explicit read-only allow-list. No model spans.

    Callers must know that these tools are read-only and independent. A tool name
    or a successful span cannot establish either property. Never infer argument or
    result values from tool log text.
    """
    if isinstance(read_tools, (str, bytes)) or not read_tools:
        raise InputError("provide an explicit collection of read-only tool names")
    trace_id = _hex_id(trace_id, 32)
    rows = []
    seen = set()
    for span in _span_rows(document):
        if _hex_id(span.get("traceId"), 32) != trace_id:
            continue
        attrs = _array(span, "attributes") if "attributes" in span else []
        if _fields(attrs, 0, {OPERATION}).get(OPERATION) != "execute_tool":
            continue
        values = _fields(attrs, 0, {TOOL, ARGS, RESULT, TOKENS, ERROR})
        name = values.get(TOOL)
        if not isinstance(name, str) or name not in read_tools:
            raise InputError("encountered a tool outside the read-only allow-list")
        sid = _hex_id(span.get("spanId"), 16)
        if sid in seen:
            raise InputError("duplicate tool span")
        seen.add(sid)
        start = _integer(span.get("startTimeUnixNano"))
        end = _integer(span.get("endTimeUnixNano"))
        if not 0 < start < end < 2**64:
            raise InputError("invalid tool timestamps")
        status = _obj(span.get("status", {}), "status").get("code", 0)
        if type(status) is not int or status not in (0, 1, 2):
            raise InputError("unknown OTLP status")
        if TOKENS not in values or type(values[TOKENS]) is not int:
            raise InputError(f"missing or invalid {TOKENS}; no cost estimates are inferred")
        args, result = values.get(ARGS), values.get(RESULT)
        if json_strings and isinstance(args, str):
            args = parse_json(args)
        if json_strings and isinstance(result, str):
            result = parse_json(result)
        if type(args) is not dict:
            raise InputError("structured tool arguments are required")
        error = values.get(ERROR)
        if status == 2:
            if not error or RESULT in values:
                raise InputError("error spans require error.type and no result")
        elif ERROR in values or RESULT not in values:
            raise InputError("successful tools require an observed result and no error")
        rows.append((start, end, name, args, result, values[TOKENS], error))
    if not rows:
        raise InputError("no matching execute_tool spans")
    rec = Recorder()
    previous_end = 0
    for start, end, name, args, value, tokens, error in sorted(rows, key=lambda r: r[0]):
        if start < previous_end:
            raise InputError("overlapping tool spans are not a serial execution")
        rec.add_read(
            name, args, value, ms=(end - start + 999_999) // 1_000_000, tokens=tokens, error=error
        )
        previous_end = end
    return rec.freeze()
