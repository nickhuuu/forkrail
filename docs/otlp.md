# OpenTelemetry bridge

This is a strict reader for one **serial, independent, read-only** subset of [OTLP JSON](https://opentelemetry.io/docs/specs/otlp/#json-protobuf-encoding). It is not a collector, an automatic importer for any trace, or a claim of OpenTelemetry certification.

## Two runnable paths

```sh
# No dependencies. Read a synthetic JSON export and grade a policy.
python -m examples.otlp_replay

# Install optional upstream libraries in a clean environment, then run offline.
python -m pip install -e '.[otel]'
python -m examples.otel_sdk
```

The second example uses the official Python SDK, an in-memory span exporter and the upstream OTLP encoder. It records two SQLite reads under a parent span, reverses the export order, converts the IDs to OTLP/JSON hexadecimal notation, reconstructs the observations, and switches the query order during replay. The database is closed first and the example rejects any attempt to open a database during the comparison. The data is synthetic; the reads are real.

## Integration

```python
from pathlib import Path
from forkrail.otlp import observations_from_otlp
from forkrail.replay import parse_json

document = parse_json(Path("examples/otlp-tool.json").read_text(encoding="utf-8"))
tape = observations_from_otlp(
    document,
    trace_id="0123456789abcdef0123456789abcdef",
    read_tools={"inventory"},
)
```

Attach `tape` to a `Case` with your request and an independent reference outcome. Raw traces alone do not supply labels. Use `json_strings=True` only for an exporter explicitly encoding arguments and results as serialized JSON strings. Otherwise strings remain strings.

## Required subset

- `resourceSpans[].scopeSpans[].spans[]` containing the chosen nonzero 32-hex-digit trace ID, unique nonzero 16-hex-digit span IDs and positive start/end nanosecond timestamps. Integer timestamps may be decimal strings. Spans are sorted by start time; overlapping reads are rejected. Duration rounds up to whole milliseconds.
- Only `gen_ai.operation.name=execute_tool` spans are extracted. All selected tool names must appear on the caller's explicit read-only allow-list. Untagged spans are not reconstructed from their titles. Inspect instrumentation coverage independently.
- `gen_ai.tool.name`, structured `gen_ai.tool.call.arguments`, and `gen_ai.tool.call.result` are required for successful calls. OTLP string, boolean, integer, finite double, array and key/value-list representations are supported. Bytes are not supported. Error spans require `status.code=2` and `error.type` with no result.
- **`forkrail.context.tokens` is a Forkrail-specific integer weight, not an OpenTelemetry attribute.** Set it explicitly, including zero for a tool that uses no model context. Missing weights, arguments or results cause a clear input error. No costs are guessed from text. A missing *subsequent request* at replay time is distinct from a malformed export at import time.
- The [GenAI tool conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/execute-tool.md) mark arguments and results as opt-in. Instrument only approved, sanitized fields. Never enable indiscriminate content logging to make an import pass.

The optional [SDK example](../examples/otel_sdk.py) converts only its own small packet with no links. A generic protobuf-to-JSON conversion yields base64 bytes by default, not the required hex IDs. Real systems should use their collector's OTLP JSON export.
