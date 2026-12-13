import itertools
import unittest
from dataclasses import replace

from forkrail import Case, Gate, Observation, Trace, compare
from forkrail.replay import InputError
from forkrail.score import Row, choose, diverged, pareto, stats, summarize, transition

C = Case("C", "Comparison", "tune", False, {}, "yes", ())


def trace(status, tokens=1, ms=1):
    return Trace(status, None, (), tokens, ms)


def row(a, b, **kwargs):
    left, right = trace(a), trace(b, **kwargs)
    return Row(C, left, right, transition(left, right), None)


class ScoreTests(unittest.TestCase):
    def test_all_missing_data_bounds_against_brute_force(self):
        scores = {"pass": [1], "fail": [0], "unknown": [0, 1]}
        for a, b, c, d in itertools.product(scores, repeat=4):
            rows = [row(a, b), row(c, d)]
            s = summarize(rows, Gate())
            outcomes = [
                v + y - u - x
                for u, v, x, y in itertools.product(scores[a], scores[b], scores[c], scores[d])
            ]
            self.assertEqual(s["delta_pass_count_bounds"], [min(outcomes), max(outcomes)])
            if "unknown" in (a, b, c, d):
                self.assertFalse(s["gate"]["passed"])
                self.assertFalse(s["comparable_resources"])
                self.assertIn("support", s["gate"]["reasons"])

    def test_no_offsetting_a_new_regression_with_a_recovery(self):
        rows = [row("fail", "pass"), row("pass", "fail")]
        result = summarize(rows, Gate())
        self.assertEqual(result["gate"]["reasons"], ["regressions"])
        self.assertTrue(summarize(rows, Gate(max_regressions=1))["gate"]["passed"])
        rows[1] = replace(rows[1], case=replace(C, critical=True))
        self.assertIn("critical", summarize(rows, Gate(max_regressions=1))["gate"]["reasons"])

    def test_quality_floor_and_critical_unresolved_are_independent(self):
        regression = summarize([row("pass", "fail")], Gate(max_regressions=10))
        self.assertEqual(regression["gate"]["reasons"], ["quality"])
        same = replace(row("fail", "fail"), case=replace(C, critical=True))
        self.assertEqual(summarize([same], Gate())["gate"]["reasons"], ["critical"])

    def test_zero_baseline_positive_saving_is_not_earned(self):
        fn = lambda req, env: "yes"  # noqa: E731
        self.assertTrue(compare([C], fn, fn).summary["gate"]["passed"])
        for threshold in [1, 50, 100]:
            result = compare([C], fn, fn, gate=Gate(min_token_saving_pct=threshold))
            self.assertEqual(result.summary["gate"]["reasons"], ["tokens"])

    def test_resource_boundaries_use_integer_math(self):
        left = trace("pass", 100, 100)
        for tokens, ms, reasons in [
            (90, 110, []),
            (91, 110, ["tokens"]),
            (90, 111, ["p95"]),
            (91, 111, ["tokens", "p95"]),
        ]:
            b = trace("pass", tokens, ms)
            evaluated = Row(C, left, b, "stable", None)
            self.assertEqual(summarize([evaluated], Gate(0, 10, 10))["gate"]["reasons"], reasons)

    def test_partial_cost_is_not_rewarded(self):
        case = replace(C, tape=(Observation("stock", {}, "yes", 250, 500),))
        s = compare(
            [case], lambda r, e: e.read("stock").value, lambda r, e: e.read("stock", limit=1).value
        ).summary
        self.assertFalse(s["comparable_resources"])
        self.assertEqual(s["candidate"]["tokens"], 0)
        self.assertIn("support", s["gate"]["reasons"])
        self.assertNotIn("tokens", s["gate"]["reasons"])

    def test_timing_does_not_change_semantic_divergence(self):
        event = {"kind": "read", "name": "tool", "args": {}, "ms": 5, "tokens": 9}
        before = replace(trace("pass"), events=(event,))
        after = replace(trace("pass"), events=({**event, "ms": 92, "tokens": 77},))
        self.assertIsNone(diverged(before, after))
        self.assertEqual(diverged(before, replace(after, events=after.events + (event,))), 1)
        self.assertEqual(diverged(before, replace(after, events=({**event, "args": {"x": 1}},))), 0)

    def test_nearest_rank_p95(self):
        self.assertEqual(stats([trace("pass", ms=i) for i in range(20, 0, -1)])["p95_ms"], 19)
        self.assertEqual(stats([trace("pass", ms=77)])["p95_ms"], 77)

    def test_competing_objectives_and_tie_break(self):
        def sample(tokens, ms, outcome="pass"):
            return summarize(
                [
                    Row(
                        C,
                        trace("pass", 10, 10),
                        trace(outcome, tokens, ms),
                        "stable" if outcome == "pass" else "unsupported",
                        None,
                    )
                ],
                Gate(),
            )

        summaries = {
            "c": sample(4, 3),
            "b": sample(3, 4),
            "a": sample(3, 4),
            "worse": sample(4, 5),
            "unknown": sample(1, 1, "unknown"),
        }
        self.assertEqual(choose(summaries), "a")
        self.assertEqual(pareto(summaries), ["a", "c"])
        self.assertIsNone(choose({"unknown": summaries["unknown"]}))

    def test_invalid_parameters_do_not_silently_change_policy(self):
        for bad in [(-1, 1, 1), (1, -1, 1), (1, 1, 101), (True, 1, 1)]:
            with self.assertRaises(InputError):
                Gate(*bad)
        with self.assertRaises(InputError):
            compare([], None, None)
        with self.assertRaises(InputError):
            compare([C, C], None, None)
