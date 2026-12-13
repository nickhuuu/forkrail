"""Convert one synthetic OTLP export, attach an independent label and grade it."""

from pathlib import Path

from forkrail import Case, compare
from forkrail.otlp import observations_from_otlp
from forkrail.replay import parse_json

from .sqlite_replay import available, too_strict


def main() -> None:
    path = Path(__file__).with_name("otlp-tool.json")
    spans = parse_json(path.read_text(encoding="utf-8"))
    tape = observations_from_otlp(
        spans, trace_id="0123456789abcdef0123456789abcdef", read_tools={"inventory"}
    )
    case = Case(
        "OTEL-1", "Check inventory", "tune", True, {"cart": {"CABLE": 3}}, {"ready": True}, tape
    )
    pair = compare([case], available, too_strict)
    print(f"{len(tape)} recorded read(s), {tape[0].ms} ms, {pair.rows[0].change}")
    print("gate passed:", pair.summary["gate"]["passed"])


if __name__ == "__main__":
    main()
