"""Optional end-to-end bridge: instrument SQLite, export, replay offline.

Run after installing the 'otel' extra. No collector or network connection is used.
"""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing
from unittest.mock import patch

from google.protobuf.json_format import MessageToDict
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace.sampling import ALWAYS_ON

from forkrail import Case, compare
from forkrail.otlp import observations_from_otlp

from .sqlite_replay import available, too_strict, unknown_sku


def capture() -> tuple[dict, str]:
    provider = TracerProvider(sampler=ALWAYS_ON)
    sink = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(sink))
    tracer = provider.get_tracer("forkrail.inventory")
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE stock (sku TEXT PRIMARY KEY, units INTEGER)")
            db.executemany("INSERT INTO stock VALUES (?, ?)", [("CABLE", 3), ("HUB", 4)])
            db.execute("PRAGMA query_only=ON")
            with tracer.start_as_current_span("inventory check") as parent:
                trace_id = f"{parent.get_span_context().trace_id:032x}"
                for sku in ("HUB", "CABLE"):
                    with tracer.start_as_current_span("execute_tool inventory") as span:
                        result = db.execute(
                            "SELECT units FROM stock WHERE sku=?", (sku,)
                        ).fetchone()
                        span.set_attributes(
                            {
                                "gen_ai.operation.name": "execute_tool",
                                "gen_ai.tool.name": "inventory",
                                "gen_ai.tool.call.arguments": json.dumps({"sku": sku}),
                                "gen_ai.tool.call.result": json.dumps({"units": result[0]}),
                                "forkrail.context.tokens": 0,
                            }
                        )
        packet = encode_spans(sink.get_finished_spans())
    finally:
        provider.shutdown()

    # This conversion is scoped to this example (no links). OTLP JSON IDs are
    # hex; a generic protobuf mapping encodes bytes as base64 instead.
    doc = MessageToDict(packet, use_integers_for_enums=True)
    for resource in doc["resourceSpans"]:
        for scope in resource["scopeSpans"]:
            scope["spans"].reverse()  # export order is not execution order
            for span in scope["spans"]:
                for field in ("traceId", "spanId", "parentSpanId"):
                    if field in span:
                        span[field] = base64.b64decode(span[field], validate=True).hex()
    return doc, trace_id


def main() -> None:
    doc, trace_id = capture()
    tape = observations_from_otlp(
        doc, trace_id=trace_id, read_tools={"inventory"}, json_strings=True
    )
    if [item.args["sku"] for item in tape] != ["HUB", "CABLE"]:
        raise AssertionError("export order did not round-trip")
    case = Case(
        "REAL-1",
        "Exact stock match",
        "tune",
        True,
        {"cart": {"CABLE": 3, "HUB": 4}},
        {"ready": True},
        tape,
    )
    # Even an accidental sqlite3.connect during replay fails this integration check.
    with patch("sqlite3.connect", side_effect=AssertionError("unexpected database access")):
        for policy, expected in [
            (available, "stable"),
            (too_strict, "regression"),
            (unknown_sku, "unsupported"),
        ]:
            report = compare([case], available, policy)
            passed = report.summary["gate"]["passed"]
            if report.rows[0].change != expected or passed != (expected == "stable"):
                raise AssertionError(report.summary)
            print(f"{policy.__name__}: {expected} · {'PASS' if passed else 'BLOCK'}")
    print(f"{len(tape)} recorded SQLite reads · 0 database connections during replay")


if __name__ == "__main__":
    main()
