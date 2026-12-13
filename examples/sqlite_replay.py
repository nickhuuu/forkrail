"""A real local read, explicit recording, and offline policy comparison.

The inventory is fictitious. The SQLite query actually executes; the connection
is closed before the comparison and the replay policy has no database handle.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from forkrail import Case, Recorder, Replay, compare, load_cases
from forkrail.replay import canonical


def capture(path: Path) -> int:
    reads = 0
    recorder = Recorder()
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE stock (sku TEXT PRIMARY KEY, units INTEGER)")
        db.executemany("INSERT INTO stock VALUES (?, ?)", [("CABLE", 3), ("HUB", 4)])
        db.execute("PRAGMA query_only=ON")
        for sku in ("CABLE", "HUB"):
            started = time.perf_counter_ns()
            row = db.execute("SELECT units FROM stock WHERE sku=?", (sku,)).fetchone()
            elapsed_ms = (time.perf_counter_ns() - started + 999_999) // 1_000_000
            reads += 1
            # There is no LLM in this example, so no token usage.
            recorder.add_read("inventory", {"sku": sku}, {"units": row[0]}, ms=elapsed_ms, tokens=0)
    case = Case(
        "STOCK-1",
        "Can the complete set ship?",
        "tune",
        True,
        {"cart": {"CABLE": 3, "HUB": 4}},
        {"ready": True},
        recorder.freeze(),
    )
    with path.open("x", encoding="utf-8") as fp:
        fp.write(canonical(case.to_dict()) + "\n")
    return reads


def available(req: dict, tools: Replay) -> dict:
    for sku, need in req["cart"].items():
        if tools.read("inventory", sku=sku).value["units"] < need:
            return {"ready": False}
    return {"ready": True}


def too_strict(req: dict, tools: Replay) -> dict:
    # A strict inequality wrongly rejects an exact inventory match.
    for sku, need in req["cart"].items():
        if tools.read("inventory", sku=sku).value["units"] <= need:
            return {"ready": False}
    return {"ready": True}


def unknown_sku(req: dict, tools: Replay) -> dict:
    tools.read("inventory", sku="ADAPTER")
    return available(req, tools)


def replay(path: Path) -> dict:
    cases = load_cases(path)
    rows = {}
    for label, policy in [("strict", too_strict), ("unknown", unknown_sku), ("fixed", available)]:
        outcome = compare(cases, available, policy)
        rows[label] = {
            "status": outcome.rows[0].trial.status,
            "change": outcome.rows[0].change,
            "gate": outcome.summary["gate"]["passed"],
        }
    return rows


def main() -> None:
    cli = argparse.ArgumentParser()
    commands = cli.add_mutually_exclusive_group()
    commands.add_argument("--record", type=Path, help="capture to a new file, then exit")
    commands.add_argument("--replay", type=Path, help="replay an existing STOCK-1 fixture")
    args = cli.parse_args()
    if args.record:
        output = {"captured_sql_reads": capture(args.record)}
    elif args.replay:
        output = replay(args.replay)
    else:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "inventory.jsonl"
            reads = capture(path)
            output = {"captured_sql_reads": reads, "offline_comparisons": replay(path)}
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
