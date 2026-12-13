"""Command line contract: 0 allowed/success, 1 blocked, 2 input or I/O error."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import __version__
from .expense import BASELINE, GRID
from .export import junit, render
from .lab import DEMO, Suite, build_catalog, select, verify
from .replay import InputError, parse_json
from .score import Comparison, Gate, compare


def write(path: Path, content: str) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
    ) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def emit(path: Path | None, obj: Any) -> None:
    payload = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if path is None:
        sys.stdout.write(payload)
    else:
        write(path, payload)


def describe(report: Comparison, profile: str, split: str) -> None:
    result = report.summary
    gate = result["gate"]
    a, b = result["baseline"], result["candidate"]
    outcome = "PASS" if gate["passed"] else "BLOCK"
    print(
        f"{outcome} {profile} · {split} · exact {a['pass']} → {b['pass']}/{result['n']}"
        f" · unsupported {result['changes']['unsupported']}",
        file=sys.stderr,
    )
    if result["comparable_resources"]:
        print(
            f"Token weights {a['tokens']} → {b['tokens']} · recorded p95 ms "
            f"{a['p95_ms']} → {b['p95_ms']}",
            file=sys.stderr,
        )
    if gate["reasons"]:
        print(f"Reasons: {', '.join(gate['reasons'])}", file=sys.stderr)
        for row in report.rows:
            if row.change in ("regression", "unsupported") or (
                row.case.critical and row.trial.status == "fail"
            ):
                at = "none" if row.divergence is None else str(row.divergence + 1)
                print(f"  {row.case.id}: {row.change}; first differing step {at}", file=sys.stderr)


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="forkrail", description="Offline policy replay & release gate"
    )
    cli.add_argument("--version", action="version", version=__version__)
    commands = cli.add_subparsers(dest="command", required=True)
    for action, description in [
        ("build", "Build a single offline HTML report"),
        ("search", "Select the cheapest eligible tuning profile and emit a lock"),
        ("verify", "Reproduce a lock and run only its winner on holdout"),
        ("gate", "Evaluate one named policy on tune; no holdout scoring"),
        ("validate", "Validate the dataset and print its fingerprints"),
    ]:
        sub = commands.add_parser(action, help=description)
        sub.add_argument("--data", type=Path, default=DEMO, help="expense JSONL; defaults to demo")
        if action == "validate":
            continue
        sub.add_argument("--min-saving", type=int, default=0, metavar="PERCENT")
        sub.add_argument("--max-p95-growth", type=int, default=10, metavar="PERCENT")
        sub.add_argument("--max-regressions", type=int, default=0, metavar="N")
        sub.add_argument(
            "--out",
            type=Path,
            default=Path("dist/index.html") if action == "build" else None,
            help="output file; default: stdout, or dist/index.html for build",
        )
        if action == "gate":
            sub.add_argument("profile", help="for example k2-r1-s50-latest")
        if action == "verify":
            sub.add_argument("lock", type=Path, help="selection JSON emitted by search")
        if action in ("gate", "verify"):
            sub.add_argument("--junit", type=Path, help="optional JUnit XML")
    return cli


def _main(args: argparse.Namespace) -> int:
    suite = Suite.load(args.data)
    if args.command == "validate":
        emit(None, {**suite.identity, "tune": len(suite.tune), "holdout": len(suite.holdout)})
        return 0
    files = [getattr(args, k, None) for k in ("data", "out", "junit", "lock")]
    paths = [p.resolve() for p in files if p is not None]
    if len(set(paths)) != len(paths):
        raise InputError("input and output paths must be distinct")
    gate = Gate(args.max_regressions, args.max_p95_growth, args.min_saving)
    if args.command == "build":
        catalog = build_catalog(suite, gate)
        write(args.out, render(catalog))
        print(f"Built {args.out} · {len(GRID)} tuning profiles · open in any modern browser")
        return 0
    if args.command == "search":
        result = select(suite, gate)
        emit(args.out, result.lock)
        print(f"Tuning winner: {result.winner or 'none'} · {len(GRID)} profiles", file=sys.stderr)
        return 0 if result.winner else 1
    if args.command == "verify":
        if args.lock.stat().st_size > 65536:
            raise InputError("lock exceeds 64 KiB")
        lock = parse_json(args.lock.read_text(encoding="utf-8"))
        report = verify(suite, gate, lock)
        profile, split = lock["profile"], "holdout"
    else:
        profile, split = args.profile, "tune"
        if profile not in GRID:
            raise InputError(f"unknown profile: {profile}")
        report = compare(suite.tune, BASELINE, GRID[profile], gate=gate)
    emit(
        args.out,
        {"metadata": suite.identity, "profile": profile, "split": split, **report.as_dict()},
    )
    if args.junit:
        write(args.junit, junit(report, profile))
    describe(report, profile, split)
    return 0 if report.summary["gate"]["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return _main(args)
    except (ValueError, OSError) as exc:
        print(f"forkrail: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
