import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from examples.make_demo import cases
from forkrail import Case, Gate
from forkrail.__main__ import main
from forkrail.expense import BASELINE, FAST, GAP, GRID, Profile, validate
from forkrail.export import render
from forkrail.lab import DEMO, Suite, build_catalog, holdout, repair, select, verify
from forkrail.replay import InputError, canonical
from forkrail.score import Benchmark


class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite = Suite.load()
        cls.gate = Gate()
        cls.search = select(cls.suite, cls.gate)

    def test_fixture_is_generated_exactly_from_authored_labels(self):
        generated = "".join(canonical(c.to_dict()) + "\n" for c in cases())
        self.assertEqual(generated, DEMO.read_text(encoding="utf-8"))
        self.assertEqual(self.suite.identity["data_origin"], "synthetic_demo")
        self.assertEqual(len(self.suite.tune), 16)
        self.assertEqual(len(self.suite.holdout), 8)

    def test_invalid_and_inverted_scores_are_rejected(self):
        for score in [101, -1, 55.4, False]:
            row = self.suite.tune[0].to_dict()
            row["tape"][0]["value"][0]["score"] = score
            with self.subTest(score=score), self.assertRaises(InputError):
                validate(Case.from_dict(row))
        row = self.suite.tune[0].to_dict()
        row["tape"][0]["value"].reverse()
        with self.assertRaises(InputError):
            validate(Case.from_dict(row))

    def test_renaming_and_changing_timings_does_not_defeat_split_guard(self):
        row = self.suite.tune[0]
        second = replace(
            row,
            id="other",
            title="different",
            split="holdout",
            tape=tuple(replace(x, ms=1) for x in reversed(row.tape)),
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "repeat.jsonl"
            path.write_text(
                "\n".join(canonical(c.to_dict()) for c in (row, second)), encoding="utf-8"
            )
            with self.assertRaisesRegex(InputError, "cross-split duplicate"):
                Suite.load(path)

    def test_modified_data_and_engine_get_distinct_fingerprints(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "external.jsonl"
            path.write_text(canonical(self.suite.tune[0].to_dict()), encoding="utf-8")
            self.assertEqual(Suite.load(path).identity["data_origin"], "user_supplied")
        with patch("forkrail.lab.engine_digest", return_value="new source"):
            with self.assertRaisesRegex(InputError, "lock mismatch"):
                verify(Suite.load(), self.gate, self.search.lock)

    def test_unknown_profile_rejected(self):
        with self.assertRaises(InputError):
            Profile(1, 2, 50, "fast")
        with self.assertRaises(InputError):
            Profile(True, 2, 50, "first")

    def test_select_never_runs_holdout_examples(self):
        from forkrail import score

        original = score.run
        count = 0

        def checked(case, *args):
            nonlocal count
            self.assertEqual(case.split, "tune")
            count += 1
            return original(case, *args)

        with patch.object(score, "run", side_effect=checked):
            self.assertEqual(select(self.suite, self.gate), self.search)
        self.assertEqual(count, 16 * (len(GRID) + 1))

    def test_held_out_documents_do_not_drive_choice(self):
        empty = replace(self.suite, holdout=())
        self.assertEqual(select(empty, self.gate).winner, self.search.winner)
        with self.assertRaisesRegex(InputError, "missing holdout"):
            holdout(empty, self.gate, self.search)

    def test_locked_choice_has_an_intentional_holdout_regression(self):
        self.assertEqual(len(GRID), 72)
        self.assertEqual(self.search.winner, "k2-r1-s50-latest")
        stats = self.search.summaries
        self.assertEqual(sum(r["gate"]["passed"] for r in stats.values()), 6)
        self.assertEqual(stats[FAST.name]["changes"]["regression"], 9)
        self.assertEqual(stats[GAP.name]["delta_pass_count_bounds"], [-1, 0])
        self.assertEqual(stats[self.search.winner]["candidate"]["tokens"], 11878)
        self.assertEqual(stats[self.search.winner]["baseline"]["tokens"], 21539)
        self.assertEqual(len(self.search.frontier), 7)
        self.assertIn(self.search.winner, self.search.frontier)
        report = verify(self.suite, self.gate, self.search.lock)
        self.assertEqual(
            report.summary["candidate"],
            {"pass": 7, "fail": 1, "unknown": 0, "p95_ms": 633, "tokens": 5683},
        )
        self.assertEqual(report.summary["critical_failures"], 1)
        self.assertFalse(report.summary["gate"]["passed"])
        first = report.rows[0]
        self.assertEqual(first.case.id, "H01")
        self.assertEqual(first.divergence, 3)
        self.assertEqual(first.base.events[3]["args"], {"id": "H01.3"})
        self.assertEqual(first.trial.events[3]["name"], "apply_cap")

    def test_stale_lock_or_changed_limits_do_not_verify(self):
        for key, value in [
            ("profile", BASELINE.name),
            ("tune_sha256", "stale"),
            ("holdout_sha256", "different"),
            ("engine", "new"),
        ]:
            with self.subTest(key=key), self.assertRaisesRegex(InputError, "lock mismatch"):
                verify(self.suite, self.gate, {**self.search.lock, key: value})
        with self.assertRaisesRegex(InputError, "lock mismatch"):
            verify(self.suite, Gate(max_p95_increase_pct=20), self.search.lock)

    def test_minimal_repair_is_over_configuration_distance_not_cost_alone(self):
        closest = repair(GAP.name, self.search.summaries)
        self.assertEqual(closest, BASELINE.name)
        self.assertEqual(GRID[closest].distance(GAP), 1)
        self.assertNotEqual(closest, self.search.winner)
        no_match = select(self.suite, Gate(min_token_saving_pct=99))
        self.assertIsNone(no_match.winner)
        self.assertIsNone(repair(GAP.name, no_match.summaries))

    def test_render_is_deterministic_and_data_does_not_affect_document_structure(self):
        first = replace(self.suite.tune[0], title="A</script><p>text & more</p>")
        data = replace(self.suite, tune=(first,))
        payload = build_catalog(data, self.gate)
        page = render(payload)
        self.assertEqual(page, render(payload))
        self.assertNotIn(first.title, page)
        self.assertIn("A\\u003c/script\\u003e", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertNotIn("@@HASH@@", page)
        self.assertNotIn("@@DATA@@", page)

    def test_catalog_interning_preserves_all_candidate_traces(self):
        catalog = build_catalog(self.suite, self.gate)
        bench = Benchmark.fit(self.suite.tune, BASELINE)
        for name, profile in GRID.items():
            observed = catalog["tune"][name]
            oracle = bench.evaluate(profile)
            self.assertEqual(observed["summary"], oracle.summary)
            for record, row in zip(observed["rows"], oracle.rows, strict=True):
                view = catalog["traces"][record["trial"]]
                self.assertEqual(view["events"], row.trial.events)
                self.assertEqual(record["fork"], row.divergence)
                self.assertGreaterEqual(catalog["cases"][row.case.id]["base"], 0)


class CliTests(unittest.TestCase):
    def invoke(self, *argv):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            status = main(list(map(str, argv)))
        return status, out.getvalue(), err.getvalue()

    def test_success_and_block_and_error_are_distinct(self):
        ok, body, _ = self.invoke("gate", BASELINE.name)
        self.assertEqual(ok, 0)
        self.assertTrue(json.loads(body)["summary"]["gate"]["passed"])
        bad, body, _ = self.invoke("gate", GAP.name)
        self.assertEqual(bad, 1)
        self.assertFalse(json.loads(body)["summary"]["comparable_resources"])
        self.assertEqual(self.invoke("gate", "typo")[0], 2)
        self.assertEqual(self.invoke("search", "--min-saving", 101)[0], 2)
        self.assertEqual(self.invoke("search", "--min-saving", 99)[0], 1)

    def test_lock_and_verify_outputs_match_gate(self):
        with tempfile.TemporaryDirectory() as td:
            lock = Path(td) / "lock.json"
            report = Path(td) / "result.json"
            junit = Path(td) / "result.xml"
            self.assertEqual(self.invoke("search", "--out", lock)[0], 0)
            status, _, console = self.invoke("verify", lock, "--out", report, "--junit", junit)
            self.assertEqual(status, 1)
            self.assertIn("H01: regression; first differing step 4", console)
            self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["split"], "holdout")
            root = ET.parse(junit).getroot()
            self.assertEqual(root.attrib["tests"], "9")
            self.assertEqual(root.attrib["failures"], "2")
            self.assertIsNotNone(root.find('testcase[@name="H01"]/failure'))
            self.assertIsNotNone(root.find('testcase[@name="release_gate"]/failure'))
            self.assertEqual(self.invoke("verify", lock, "--out", lock)[0], 2)

    def test_invalid_data_does_not_overwrite_previous_report(self):
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "still-there"
            report.write_text("valid", encoding="utf-8")
            self.assertEqual(self.invoke("build", "--data", "missing.jsonl", "--out", report)[0], 2)
            self.assertEqual(report.read_text(encoding="utf-8"), "valid")
