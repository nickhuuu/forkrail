import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from examples.sqlite_replay import capture, replay
from forkrail import Case, Observation, Recorder, Replay, load_cases, run
from forkrail.replay import MAX_ACTIONS, ActionLimit, InputError, NotRecorded, parse_json


def example(*items):
    return Case("C-1", "Read inventory", "tune", False, {"sku": "CABLE"}, 1, items)


class ReplayTests(unittest.TestCase):
    def test_argument_order_is_irrelevant_but_types_are_exact(self):
        obs = Observation("lookup", {"sku": "CABLE", "x": {"a": 1, "b": 2}}, 1, 20, 5)
        self.assertEqual(Replay([obs]).read("lookup", x={"b": 2, "a": 1}, sku="CABLE").value, 1)
        for arg in [1.0, "1", True, None, [1]]:
            with self.subTest(arg=arg), self.assertRaises(NotRecorded):
                Replay([obs]).read("lookup", sku="CABLE", x={"a": arg, "b": 2})

    def test_read_arguments_can_include_python_parameter_names(self):
        args = {"tool": "A", "self": 1}
        observation = Observation("inspect", args, 3, 2, 1)
        self.assertEqual(Replay([observation]).read("inspect", **args).value, 3)

    def test_read_only_contract_and_error_accounting(self):
        first = Observation("lookup", {"sku": "CABLE"}, None, 119, 7, "timeout")
        other = Observation("lookup", {"sku": "HUB"}, 2, 5, 1)
        second = Observation("lookup", {"sku": "CABLE"}, 1, 12, 6)
        for effect in (None, "write", "unknown", "READ"):
            data = example(first).to_dict()
            if effect is None:
                del data["tape"][0]["effect"]
            else:
                data["tape"][0]["effect"] = effect
            with self.subTest(effect=effect), self.assertRaises(InputError):
                Case.from_dict(data)
        deck = Replay([first, other, second])
        self.assertEqual(deck.read("lookup", sku="HUB").value, 2)
        self.assertEqual(deck.read("lookup", sku="CABLE").error, "timeout")
        self.assertEqual(deck.read("lookup", sku="CABLE").value, 1)
        self.assertEqual([e["occurrence"] for e in deck.events], [1, 1, 2])
        self.assertEqual((deck.ms, deck.tokens), (136, 14))
        with self.assertRaises(NotRecorded):
            deck.read("lookup", sku="CABLE")

    def test_unknown_is_latched_even_when_swallowed(self):
        def agent(req, env):
            try:
                env.read("unrecorded", **req)
            except NotRecorded:
                return 1

        trace = run(example(), agent)
        self.assertEqual((trace.status, trace.output), ("unknown", None))
        self.assertEqual(trace.events[-1]["kind"], "missing")

    def test_exact_action_budget_allows_final_return(self):
        items = [Observation("read", {}, 1, 1, 1)] * MAX_ACTIONS

        def agent(req, env):
            for _ in items:
                env.read("read")
            return 1

        trace = run(example(*items), agent)
        self.assertEqual((trace.tokens, trace.status), (MAX_ACTIONS, "pass"))
        self.assertEqual(trace.events[-1]["kind"], "return")

    def test_one_extra_event_cannot_be_swallowed(self):
        def agent(req, env):
            try:
                for _ in range(MAX_ACTIONS + 1):
                    env.note("stage", {})
            except ActionLimit:
                return 1

        trace = run(example(), agent)
        self.assertEqual(trace.status, "fail")
        self.assertEqual(trace.events[-1]["kind"], "limit")

    def test_policy_cannot_mutate_recording_or_the_next_run(self):
        rec = Recorder()
        value = {"x": [1]}
        rec.add_read("lookup", {"sku": "CABLE"}, value, ms=2, tokens=3)
        value["x"].clear()
        case = example(*rec.freeze())

        def mutate(req, env):
            result = env.read("lookup", **req).value
            req.clear()
            return result["x"].pop()

        first = run(case, mutate)
        self.assertEqual(first, run(case, mutate))
        self.assertEqual(first.events[0]["value"], {"x": [1]})
        self.assertEqual(case.request, {"sku": "CABLE"})
        self.assertEqual(case.expected, 1)

    def test_unexpected_errors_are_visible_and_graders_are_strict(self):
        def broken(req, env):
            raise RuntimeError("bad implementation")

        with self.assertRaisesRegex(RuntimeError, "bad implementation"):
            run(example(), broken)
        with self.assertRaisesRegex(InputError, "bool"):
            run(example(), lambda r, e: 1, lambda expected, actual: 1)
        self.assertEqual(run(example(), lambda r, e: True).status, "fail")
        self.assertEqual(run(example(), lambda r, e: 2, lambda x, y: x < y).status, "pass")

    def test_bad_json_and_values_are_rejected(self):
        for bad in ['{"x":1,"x":2}', '{"n":NaN}', "1e9999", '"\\ud800"', "[" * 100 + "]" * 100]:
            with self.subTest(bad=bad), self.assertRaises(InputError):
                parse_json(bad)
        for bad in [True, -1, 1.5, 10**9, None]:
            with self.subTest(bad=bad), self.assertRaises(InputError):
                Observation("tool", {}, {}, bad, 0)
        with self.assertRaises(InputError):
            Observation("tool", {}, {}, 0, 0, "timeout")
        with self.assertRaises(InputError):
            replace(example(), tape=tuple([Observation("x", {}, {}, 1, 1)] * (MAX_ACTIONS + 1)))

    def test_jsonl_roundtrip_and_duplicates(self):
        c = example(Observation("a", {}, 1, 1, 1))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cases.jsonl"
            raw = json.dumps(c.to_dict()) + "\n"
            path.write_text(raw, encoding="utf-8")
            self.assertEqual(load_cases(path), (c,))
            path.write_text(raw * 2, encoding="utf-8")
            with self.assertRaisesRegex(InputError, "duplicate case"):
                load_cases(path)
            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(InputError, ":1:"):
                load_cases(path)
            path.write_bytes(b"")
            with self.assertRaisesRegex(InputError, "empty"):
                load_cases(path)

    def test_sqlite_reads_only_during_recording(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "stock.jsonl"
            self.assertEqual(capture(path), 2)
            self.assertEqual(len(load_cases(path)[0].tape), 2)
            with patch("sqlite3.connect", side_effect=AssertionError("replay opened DB")) as opener:
                result = replay(path)
                opener.assert_not_called()
            self.assertEqual(result["strict"]["change"], "regression")
            self.assertEqual(result["unknown"]["status"], "unknown")
            self.assertTrue(result["fixed"]["gate"])
            with self.assertRaises(FileExistsError):
                capture(path)
