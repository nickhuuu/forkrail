"""A deterministic document-review agent used by the bundled benchmark.

Not legal or financial guidance. Every document and label in the demo is invented.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from .replay import Case, InputError, Observation, Replay

MAX_READS = (1, 2, 3, 4)
RETRIES = (0, 1, 2)
FLOORS = (0, 50, 75)
SELECTORS = ("latest", "first")


def _check(condition: bool, reason: str) -> None:
    if not condition:
        raise InputError(reason)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 240


def _date(value: Any) -> str:
    _check(
        _text(value) and bool(re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", value)),
        "expected an ISO calendar date",
    )
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise InputError("invalid calendar date") from exc
    return value


def validate(case: Case) -> None:
    """Validate all recorded branches, including observations not visited today."""
    req, label = case.request, case.expected
    _check(set(req) == {"topic", "region", "as_of", "amount"}, "invalid request fields")
    _check(_text(req["topic"]) and _text(req["region"]), "invalid topic or region")
    _date(req["as_of"])
    _check(type(req["amount"]) is int and 0 <= req["amount"] < 10**9, "invalid amount")
    _check(
        type(label) is dict and set(label) == {"verdict", "citations"}, "invalid reference fields"
    )
    _check(label["verdict"] in ("allow", "deny", "review"), "invalid verdict")
    ids = label["citations"]
    _check(
        type(ids) is list and all(_text(i) for i in ids) and sorted(set(ids)) == ids,
        "citations must be a sorted unique list",
    )
    _check(label["verdict"] == "review" or len(ids) == 1, "allow/deny labels require one source")
    for obs in case.tape:
        _check(obs.error in (None, "timeout", "unavailable", "not_found"), "invalid tool error")
        if obs.tool == "search_rules":
            _check(obs.args == {"topic": req["topic"]}, "wrong search query")
            if obs.error:
                continue
            _check(type(obs.value) is list and len(obs.value) <= 32, "invalid search result")
            seen = set()
            last = 100
            for hit in obs.value:
                _check(
                    type(hit) is dict
                    and set(hit) == {"id", "score"}
                    and _text(hit["id"])
                    and hit["id"] not in seen,
                    "invalid hit",
                )
                _check(
                    type(hit["score"]) is int and 0 <= hit["score"] <= last,
                    "scores must be between 0 and 100, in descending order",
                )
                seen.add(hit["id"])
                last = hit["score"]
        elif obs.tool == "read_rule":
            _check(set(obs.args) == {"id"} and _text(obs.args["id"]), "bad rule id")
            if obs.error:
                continue
            rule = obs.value
            _check(
                type(rule) is dict and set(rule) == {"region", "start", "end", "cap"},
                "invalid rule fields",
            )
            _check(_text(rule["region"]), "invalid region")
            _check(_date(rule["start"]) <= _date(rule["end"]), "inverted validity range")
            _check(type(rule["cap"]) is int and 0 <= rule["cap"] < 10**9, "invalid cap")
        else:
            raise InputError(f"unexpected tool {obs.tool}")


def decision(verdict: str, *citations: str) -> dict[str, Any]:
    return {"verdict": verdict, "citations": sorted(citations)}


@dataclass(frozen=True)
class Profile:
    reads: int
    retries: int
    floor: int
    selector: str

    def __post_init__(self) -> None:
        valid = ((self.reads, MAX_READS), (self.retries, RETRIES), (self.floor, FLOORS))
        _check(
            all(type(value) is int and value in allowed for value, allowed in valid)
            and self.selector in SELECTORS,
            "unknown expense profile",
        )

    @property
    def name(self) -> str:
        return f"k{self.reads}-r{self.retries}-s{self.floor}-{self.selector}"

    def distance(self, other: Profile) -> int:
        return sum(
            getattr(self, k) != getattr(other, k) for k in ("reads", "retries", "floor", "selector")
        )

    def _observe(self, env: Replay, name: str, **args: str) -> Observation:
        result = env.read(name, **args)
        for _ in range(self.retries):
            if result.error not in ("timeout", "unavailable"):
                break
            result = env.read(name, **args)
        return result

    def __call__(self, req: dict[str, Any], env: Replay) -> dict[str, Any]:
        search = self._observe(env, "search_rules", topic=req["topic"])
        if search.error:
            env.note("incomplete", search.error)
            return decision("review")
        eligible: list[tuple[tuple[bool, str], str, int]] = []
        for hit in search.value[: self.reads]:
            if hit["score"] < self.floor:
                break
            doc = self._observe(env, "read_rule", id=hit["id"])
            if doc.error:
                env.note("incomplete", doc.error)
                return decision("review")
            rule = doc.value
            if rule["region"] not in ("*", req["region"]):
                env.note("wrong_region", hit["id"])
                continue
            if not rule["start"] <= req["as_of"] <= rule["end"]:
                env.note("out_of_date", hit["id"])
                continue
            priority = (rule["region"] == req["region"], rule["start"])
            eligible.append((priority, hit["id"], rule["cap"]))
            if self.selector == "first":
                break
        if not eligible:
            env.note("no_match", None)
            return decision("review")
        best = max(key for key, _, _ in eligible)
        top = sorted((item, cap) for key, item, cap in eligible if key == best)
        if len({cap for _, cap in top}) > 1:
            env.note("conflict", [item for item, _ in top])
            return decision("review", *(item for item, _ in top))
        item, cap = top[0]
        env.note("apply_cap", {"id": item, "cap": cap})
        return decision("allow" if req["amount"] <= cap else "deny", item)


GRID = {
    p.name: p
    for p in (
        Profile(*params) for params in itertools.product(MAX_READS, RETRIES, FLOORS, SELECTORS)
    )
}
BASELINE = Profile(4, 1, 0, "latest")
FAST = Profile(1, 0, 75, "first")
GAP = Profile(4, 2, 0, "latest")
