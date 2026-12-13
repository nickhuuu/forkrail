"""An exact, side-effect-free tape reader and a framework-neutral recording API.

The reader supports independent, read-only tools. It never guesses a response for
an unrecorded call. The caller, not this module, is responsible for sanitizing
data before recording it, and for supplying a trusted, offline policy.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

Json = Any
MAX_ACTIONS = 64
MAX_BYTES = 8 * 1024 * 1024
MAX_CASES = 512


class InputError(ValueError):
    """A dataset or a policy parameter violates the input contract."""


class NotRecorded(Exception):
    """No exact unused observation for this request."""


class ActionLimit(Exception):
    """The policy exhausted the maximum number of recorded events per run."""


def canonical(value: Json) -> str:
    """Deterministic for the supported Python JSON data model, not RFC 8785."""
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
    )


def digest(value: Json) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _json(value: Json, depth: int = 0) -> None:
    if depth > 24:
        raise InputError("JSON exceeds depth 24")
    if value is None or type(value) in (int, bool):
        return
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise InputError("invalid Unicode scalar") from exc
        return
    if isinstance(value, float) and math.isfinite(value):
        return
    if type(value) is dict:
        for key, child in value.items():
            if not isinstance(key, str):
                raise InputError("object keys must be strings")
            _json(key, depth + 1)
            _json(child, depth + 1)
        return
    if type(value) is list:
        for child in value:
            _json(child, depth + 1)
        return
    raise InputError(f"invalid JSON value: {type(value).__name__}")


def _id(value: object, field_name: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}", value):
        raise InputError(f"invalid {field_name}")


def _pairs(pairs: list[tuple[str, Json]]) -> dict[str, Json]:
    result: dict[str, Json] = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_json(text: str) -> Json:
    try:
        value = json.loads(text, object_pairs_hook=_pairs)
        _json(value)
        return value
    except (ValueError, RecursionError) as exc:
        raise InputError(f"invalid JSON: {exc}") from exc


@dataclass(frozen=True)
class Observation:
    """One completed read. Errors are explicit and still consume cost and time."""

    tool: str
    args: dict[str, Json]
    value: Json
    ms: int
    tokens: int
    error: str | None = None
    effect: str = "read"

    def __post_init__(self) -> None:
        _id(self.tool, "tool")
        if self.effect != "read":
            raise InputError("only explicitly read-only observations are supported")
        if type(self.args) is not dict:
            raise InputError("args must be an object")
        _json(self.args)
        _json(self.value)
        if self.error is not None:
            _id(self.error, "error")
            if self.value is not None:
                raise InputError("failed calls must have a null value")
        for unit in (self.ms, self.tokens):
            if type(unit) is not int or not 0 <= unit <= 10**8:
                raise InputError("ms and tokens must be bounded nonnegative integers")


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    split: str
    critical: bool
    request: dict[str, Json]
    expected: Json
    tape: tuple[Observation, ...]

    def __post_init__(self) -> None:
        _id(self.id, "case id")
        if not isinstance(self.title, str) or not 1 <= len(self.title.strip()) <= 240:
            raise InputError("title must be a nonempty string of at most 240 characters")
        _json(self.title)
        if self.split not in ("tune", "holdout"):
            raise InputError("split must be tune or holdout")
        if type(self.critical) is not bool or type(self.request) is not dict:
            raise InputError("critical must be a bool and request must be an object")
        _json(self.request)
        _json(self.expected)
        if (
            type(self.tape) is not tuple
            or len(self.tape) > MAX_ACTIONS
            or not all(isinstance(item, Observation) for item in self.tape)
        ):
            raise InputError(f"tape must have at most {MAX_ACTIONS} observations")

    @classmethod
    def from_dict(cls, item: Json) -> Case:
        if not isinstance(item, dict):
            raise InputError("each case must be a JSON object")
        raw = item.get("tape")
        if type(raw) is not list:
            raise InputError("case.tape must be an array")
        try:
            if not all(type(row) is dict and row.get("effect") == "read" for row in raw):
                raise InputError("all tape items require effect=read")
            tape = tuple(Observation(**row) for row in raw)
            return cls(**{**item, "tape": tape})
        except TypeError as exc:
            raise InputError(f"invalid case or observation fields: {exc}") from exc

    def to_dict(self) -> dict[str, Json]:
        obj = asdict(self)
        obj["tape"] = list(obj["tape"])
        return obj


def load_cases(path: str | Path) -> tuple[Case, ...]:
    """Read a bounded UTF-8 JSONL file and reject duplicate case identifiers."""
    with Path(path).open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InputError("input exceeds 8 MiB")
    cases: dict[str, Case] = {}
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            case = Case.from_dict(parse_json(line.decode("utf-8")))
            if case.id in cases:
                raise InputError(f"duplicate case id {case.id}")
            if len(cases) >= MAX_CASES:
                raise InputError(f"input exceeds {MAX_CASES} cases")
            cases[case.id] = case
        except ValueError as exc:
            raise InputError(f"{path}:{number}: {exc}") from exc
    if not cases:
        raise InputError("empty dataset")
    return tuple(cases.values())


@dataclass
class Recorder:
    """Capture supplied read results; this class does not invoke tools itself."""

    _items: list[Observation] = field(default_factory=list, init=False)

    def add_read(
        self,
        tool: str,
        args: dict[str, Json],
        value: Json,
        *,
        ms: int,
        tokens: int,
        error: str | None = None,
    ) -> None:
        if len(self._items) >= MAX_ACTIONS:
            raise InputError("too many observations for one case")
        item = Observation(tool, args, value, ms, tokens, error)
        self._items.append(deepcopy(item))

    def freeze(self) -> tuple[Observation, ...]:
        return tuple(deepcopy(self._items))


@dataclass(frozen=True)
class Trace:
    status: str  # pass | fail | unknown
    output: Json
    events: tuple[dict[str, Json], ...]
    tokens: int
    ms: int


class Replay:
    """A per-run, per-request FIFO; independent keys can be read in any order."""

    def __init__(self, items: Iterable[Observation]):
        self._items: dict[str, list[Observation]] = defaultdict(list)
        for item in items:
            self._items[canonical([item.tool, item.args])].append(deepcopy(item))
        self._positions: dict[str, int] = defaultdict(int)
        self.events: list[dict[str, Json]] = []
        self.tokens = 0
        self.ms = 0
        self._stopped: str | None = None

    def _check(self, *, more: bool = True) -> None:
        if self._stopped == "unknown":
            raise NotRecorded
        if self._stopped == "limit" or (more and len(self.events) >= MAX_ACTIONS):
            self._stopped = "limit"
            raise ActionLimit

    def note(self, stage: str, detail: Json) -> None:
        self._check()
        _id(stage, "stage")
        _json(detail)
        self.events.append({"kind": "note", "name": stage, "detail": deepcopy(detail)})

    def read(self, tool: str, /, **args: Json) -> Observation:
        self._check()
        _id(tool, "tool")
        _json(args)
        key = canonical([tool, args])
        index = self._positions[key]
        entry = {"kind": "read", "name": tool, "args": deepcopy(args), "occurrence": index + 1}
        if index >= len(self._items.get(key, [])):
            self.events.append({**entry, "kind": "missing"})
            self._stopped = "unknown"
            raise NotRecorded
        self._positions[key] += 1
        item = self._items[key][index]
        self.tokens += item.tokens
        self.ms += item.ms
        self.events.append(
            {
                **entry,
                "value": deepcopy(item.value),
                "error": item.error,
                "ms": item.ms,
                "tokens": item.tokens,
            }
        )
        return deepcopy(item)


Agent = Callable[[dict[str, Json], Replay], Json]
Grade = Callable[[Json, Json], bool]


def exact(expected: Json, actual: Json) -> bool:
    return canonical(expected) == canonical(actual)


def run(case: Case, agent: Agent, grade: Grade = exact) -> Trace:
    """Do not pass labels to the policy or silently turn code errors into scores."""
    env = Replay(case.tape)
    output: Json = None
    try:
        output = agent(deepcopy(case.request), env)
        # Check latched failures even if the agent caught the original exception.
        # Returning after exactly MAX_ACTIONS steps is allowed.
        env._check(more=False)
        _json(output)
        valid = grade(deepcopy(case.expected), deepcopy(output))
        if type(valid) is not bool:
            raise InputError("grader must return a bool")
        status = "pass" if valid else "fail"
        env.events.append({"kind": "return", "name": "result", "value": deepcopy(output)})
    except NotRecorded:
        output, status = None, "unknown"
    except ActionLimit:
        output, status = None, "fail"
        env.events.append({"kind": "limit", "name": "action_limit"})
    return Trace(status, deepcopy(output), tuple(env.events), env.tokens, env.ms)
