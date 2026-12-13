"""Paired outcomes, conservative missing-data bounds, and release conditions."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from .replay import Agent, Case, Grade, InputError, Trace, canonical, exact, run


@dataclass(frozen=True)
class Gate:
    max_regressions: int = 0
    max_p95_increase_pct: int = 10
    min_token_saving_pct: int = 0

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            limit = 100 if key == "min_token_saving_pct" else 10000
            if type(value) is not int or not 0 <= value <= limit:
                raise InputError(f"{key} must be an integer in 0..{limit}")


DEFAULT_GATE = Gate()


@dataclass(frozen=True)
class Row:
    case: Case
    base: Trace
    trial: Trace
    change: str
    divergence: int | None


def diverged(left: Trace, right: Trace) -> int | None:
    """Return the first semantic difference, zero-based; ignore timing and cost."""

    def key(event: dict[str, Any]) -> str:
        return canonical({k: v for k, v in event.items() if k not in ("ms", "tokens")})

    for index, (before, after) in enumerate(zip(left.events, right.events, strict=False)):
        if key(before) != key(after):
            return index
    if len(left.events) != len(right.events):
        return min(len(left.events), len(right.events))
    return None


def transition(left: Trace, right: Trace) -> str:
    if "unknown" in (left.status, right.status):
        return "unsupported"
    if left.status == right.status:
        return "stable" if left.status == "pass" else "unresolved"
    return "regression" if left.status == "pass" else "recovery"


def stats(traces: Sequence[Trace]) -> dict[str, int]:
    latencies = sorted(t.ms for t in traces)
    return {
        "pass": sum(t.status == "pass" for t in traces),
        "fail": sum(t.status == "fail" for t in traces),
        "unknown": sum(t.status == "unknown" for t in traces),
        "tokens": sum(t.tokens for t in traces),
        "p95_ms": latencies[(95 * len(traces) + 99) // 100 - 1],
    }


def summarize(rows: Sequence[Row], gate: Gate) -> dict[str, Any]:
    if not rows:
        raise InputError("a comparison needs at least one case")
    n = len(rows)
    base = stats([r.base for r in rows])
    trial = stats([r.trial for r in rows])
    counts = {
        group: sum(r.change == group for r in rows)
        for group in ("stable", "regression", "recovery", "unresolved", "unsupported")
    }
    critical = sum(r.case.critical and r.trial.status == "fail" for r in rows)
    lower = trial["pass"] - base["pass"] - base["unknown"]
    upper = trial["pass"] + trial["unknown"] - base["pass"]
    reasons = []
    if counts["unsupported"]:
        reasons.append("support")
    if critical:
        reasons.append("critical")
    if counts["regression"] > gate.max_regressions:
        reasons.append("regressions")
    if lower < 0:
        reasons.append("quality")
    if not counts["unsupported"]:
        no_denominator = not base["tokens"] and gate.min_token_saving_pct > 0
        if no_denominator or trial["tokens"] * 100 > base["tokens"] * (
            100 - gate.min_token_saving_pct
        ):
            reasons.append("tokens")
        if trial["p95_ms"] * 100 > base["p95_ms"] * (100 + gate.max_p95_increase_pct):
            reasons.append("p95")
    return {
        "n": n,
        "baseline": base,
        "candidate": trial,
        "changes": counts,
        "critical_failures": critical,
        "delta_pass_count_bounds": [lower, upper],
        "comparable_resources": not counts["unsupported"],
        "gate": {"passed": not reasons, "reasons": reasons, "limits": asdict(gate)},
    }


@dataclass(frozen=True)
class Comparison:
    rows: tuple[Row, ...]
    summary: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "cases": [
                {
                    "id": r.case.id,
                    "title": r.case.title,
                    "critical": r.case.critical,
                    "split": r.case.split,
                    "expected": r.case.expected,
                    "request": r.case.request,
                    "baseline": asdict(r.base),
                    "candidate": asdict(r.trial),
                    "change": r.change,
                    "first_divergence": r.divergence,
                }
                for r in self.rows
            ],
        }


@dataclass(frozen=True)
class Benchmark:
    """Evaluate a fixed baseline exactly once; reuse it across the search grid."""

    cases: tuple[Case, ...]
    baseline: tuple[Trace, ...]
    grader: Grade
    gate: Gate

    @classmethod
    def fit(
        cls, cases: Iterable[Case], baseline: Agent, grade: Grade = exact, gate: Gate = DEFAULT_GATE
    ) -> Benchmark:
        suite = tuple(cases)
        if not suite:
            raise InputError("empty split")
        if len({case.id for case in suite}) != len(suite):
            raise InputError("duplicate case id")
        return cls(suite, tuple(run(c, baseline, grade) for c in suite), grade, gate)

    def evaluate(self, candidate: Agent) -> Comparison:
        rows = []
        for case, base in zip(self.cases, self.baseline, strict=True):
            trial = run(case, candidate, self.grader)
            rows.append(Row(case, base, trial, transition(base, trial), diverged(base, trial)))
        return Comparison(tuple(rows), summarize(rows, self.gate))


def compare(
    cases: Iterable[Case],
    baseline: Agent,
    candidate: Agent,
    *,
    grade: Grade = exact,
    gate: Gate = DEFAULT_GATE,
) -> Comparison:
    return Benchmark.fit(cases, baseline, grade, gate).evaluate(candidate)


def choose(summaries: dict[str, dict[str, Any]]) -> str | None:
    """Among eligible candidates minimize tokens, then tail latency, then failures."""
    eligible = [name for name, summary in summaries.items() if summary["gate"]["passed"]]
    if not eligible:
        return None

    def objective(name: str) -> tuple[int, int, int, str]:
        candidate = summaries[name]["candidate"]
        return candidate["tokens"], candidate["p95_ms"], candidate["fail"], name

    return min(eligible, key=objective)


def pareto(summaries: dict[str, dict[str, Any]]) -> list[str]:
    """Complete policies only. Keep one canonical representative for tied points."""
    unique: dict[tuple[int, int, int], str] = {}
    for name in sorted(summaries):
        summary = summaries[name]
        if summary["comparable_resources"]:
            c = summary["candidate"]
            unique.setdefault((c["tokens"], c["fail"], c["p95_ms"]), name)
    return [
        unique[p]
        for p in sorted(unique)
        if not any(q != p and all(a <= b for a, b in zip(q, p, strict=True)) for q in unique)
    ]
