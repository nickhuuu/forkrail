"""Exhaustive search on the tuning split, followed by a single locked evaluation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .expense import BASELINE, FAST, GAP, GRID, validate
from .replay import Case, InputError, canonical, digest, load_cases
from .score import Benchmark, Comparison, Gate, choose, compare, pareto

DEMO = Path(__file__).with_name("data") / "expense-v1.jsonl"
SCHEMA = "forkrail.expense/v1"


# Labels on exported evidence must remain truthful if a bundled file is replaced.
DEMO_DIGESTS = (
    "5f6622c4094202e014a5b6fe563abfc52fdf1674452f831af59b29939b42d80c",
    "fad374bd563a4b342a190e70e1a25d4dd9a8f39815342f5b4bc3b88eab534c0b",
)


def engine_digest() -> str:
    """Identify the source snapshot relevant to selection, independent of paths."""
    modules = ("expense.py", "replay.py", "score.py", "lab.py")
    return digest({m: Path(__file__).with_name(m).read_text(encoding="utf-8") for m in modules})


def behavior_id(case: Case) -> str:
    """Group independent requests; ignore labels, metadata and resource noise."""
    groups = {}
    for call in case.tape:
        key = canonical([call.tool, call.args])
        groups.setdefault(key, []).append([call.error, call.value])
    return digest([case.request, groups])


@dataclass(frozen=True)
class Suite:
    tune: tuple[Case, ...]
    holdout: tuple[Case, ...]
    identity: dict[str, Any]

    @classmethod
    def load(cls, path: Path = DEMO) -> Suite:
        data = load_cases(path)
        for case in data:
            try:
                validate(case)
            except InputError as exc:
                raise InputError(f"case {case.id}: {exc}") from exc
        tune = tuple(c for c in data if c.split == "tune")
        holdout = tuple(c for c in data if c.split == "holdout")
        if not tune:
            raise InputError("missing tuning split")
        tune_ids = {behavior_id(c): c.id for c in tune}
        for c in holdout:
            original = tune_ids.get(behavior_id(c))
            if original:
                raise InputError(f"cross-split duplicate: {original} and {c.id}")
        tune_hash = digest([c.to_dict() for c in tune])
        held_hash = digest([c.to_dict() for c in holdout])
        demo = (tune_hash, held_hash) == DEMO_DIGESTS
        return cls(
            tune,
            holdout,
            {
                "data_origin": "synthetic_demo" if demo else "user_supplied",
                "schema": SCHEMA,
                "engine": __version__,
                "engine_sha256": engine_digest(),
                "baseline": BASELINE.name,
                "tune_sha256": tune_hash,
                "holdout_sha256": held_hash,
                "grid_sha256": digest(sorted(GRID)),
            },
        )


@dataclass(frozen=True)
class Search:
    lock: dict[str, Any]
    summaries: dict[str, dict[str, Any]]
    frontier: list[str]

    @property
    def winner(self) -> str | None:
        return self.lock["profile"]


def select(suite: Suite, gate: Gate, record=None) -> Search:
    """Do not run a policy on any holdout examples while selecting a winner."""
    lab = Benchmark.fit(suite.tune, BASELINE, gate=gate)
    summaries = {}
    for name, profile in GRID.items():
        report = lab.evaluate(profile)
        summaries[name] = report.summary
        if record is not None:
            record(name, report)
    winner = choose(summaries)
    lock = {
        **suite.identity,
        "profile": winner,
        "limits": asdict(gate),
        "tune_summary": summaries.get(winner),
    }
    return Search(lock, summaries, pareto(summaries))


def verify(suite: Suite, gate: Gate, lock: Any) -> Comparison:
    """A local reproducibility check, not a signature or a secrecy guarantee."""
    search = select(suite, gate)
    if canonical(lock) != canonical(search.lock):
        raise InputError("selection lock mismatch: dataset, limits, version or winner changed")
    if search.winner is None:
        raise InputError("no eligible profile was selected")
    return holdout(suite, gate, search)


def holdout(suite: Suite, gate: Gate, search: Search) -> Comparison:
    if not suite.holdout:
        raise InputError("missing holdout split")
    if not search.winner:
        raise InputError("no selected profile")
    return compare(suite.holdout, BASELINE, GRID[search.winner], gate=gate)


def repair(name: str, summaries: dict[str, dict[str, Any]]) -> str | None:
    """Closest passing configuration on tune. This is not a causal attribution."""
    feasible = {n: s for n, s in summaries.items() if s["gate"]["passed"]}
    if not feasible:
        return None
    distances = {n: GRID[name].distance(GRID[n]) for n in feasible}
    minimum = min(distances.values())
    return choose({n: s for n, s in feasible.items() if distances[n] == minimum})


def build_catalog(suite: Suite, gate: Gate) -> dict[str, Any]:
    """Intern equivalent traces instead of shipping 72 full copies of the suite."""
    if len(suite.tune) + len(suite.holdout) > 96:
        raise InputError(
            "interactive report supports at most 96 cases; use the CLI for larger sets"
        )
    traces: list[dict[str, Any]] = []
    indices: dict[str, int] = {}
    scenarios: dict[str, dict[str, Any]] = {}
    comparisons: dict[str, dict[str, Any]] = {}

    def intern(trace) -> int:
        record = asdict(trace)
        key = digest(record)
        if key not in indices:
            indices[key] = len(traces)
            traces.append(record)
        return indices[key]

    def compact(name: str, report: Comparison) -> dict[str, Any]:
        rows = []
        for row in report.rows:
            c = row.case
            if c.id not in scenarios:
                scenarios[c.id] = {
                    "id": c.id,
                    "title": c.title,
                    "critical": c.critical,
                    "request": c.request,
                    "expected": c.expected,
                    "split": c.split,
                    "base": intern(row.base),
                }
            rows.append(
                {
                    "id": c.id,
                    "trial": intern(row.trial),
                    "change": row.change,
                    "fork": row.divergence,
                }
            )
        return {"profile": name, "summary": report.summary, "rows": rows}

    def record(name: str, report: Comparison) -> None:
        comparisons[name] = compact(name, report)

    search = select(suite, gate, record)
    for name in comparisons:
        comparisons[name]["repair"] = repair(name, search.summaries)
    review = None
    if search.winner and suite.holdout:
        review = compact(search.winner, holdout(suite, gate, search))
    return {
        "metadata": suite.identity,
        "limits": asdict(gate),
        "lock": search.lock,
        "holdout": review,
        "tune": comparisons,
        "cases": scenarios,
        "traces": traces,
        "frontier": search.frontier,
        "fast": FAST.name,
        "gap": GAP.name,
        "profiles": {name: asdict(p) for name, p in GRID.items()},
        "synthetic": suite.identity["data_origin"] == "synthetic_demo",
    }
