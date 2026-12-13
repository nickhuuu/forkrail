import copy
import json
import unittest
from pathlib import Path

from forkrail.otlp import ARGS, ERROR, OPERATION, RESULT, TOKENS, observations_from_otlp
from forkrail.replay import InputError

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "otlp-tool.json"


class OtlpTests(unittest.TestCase):
    def setUp(self):
        self.export = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.spans = self.export["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.span = self.spans[0]
        self.trace = self.span["traceId"]

    def read(self, **kwargs):
        return observations_from_otlp(
            self.export, trace_id=self.trace.upper(), read_tools={"inventory"}, **kwargs
        )

    def set_attr(self, key, value):
        attr = self.span["attributes"]
        attr[:] = [item for item in attr if item["key"] != key]
        if value is not None:
            attr.append({"key": key, "value": value})

    def second(self):
        another = copy.deepcopy(self.span)
        another["spanId"] = "1a" * 8
        another["startTimeUnixNano"] = int(self.span["endTimeUnixNano"])
        another["endTimeUnixNano"] = another["startTimeUnixNano"] + 1
        self.spans.insert(0, another)
        return another

    def test_structured_arguments_and_time_sorting(self):
        self.second()
        one, two = self.read()
        self.assertEqual(one.args, {"sku": "CABLE"})
        self.assertEqual(one.value, {"units": 3})
        self.assertEqual((one.ms, two.ms), (3, 1))

    def test_not_an_otel_cost_estimator(self):
        self.set_attr(TOKENS, None)
        with self.assertRaisesRegex(InputError, "cost estimates"):
            self.read()

    def test_missing_result_cannot_be_imputed(self):
        self.set_attr(RESULT, None)
        with self.assertRaisesRegex(InputError, "observed result"):
            self.read()
        self.span["status"] = {"code": 2}
        self.set_attr(ERROR, {"stringValue": "timeout"})
        self.assertEqual(self.read()[0].error, "timeout")

    def test_no_automatic_string_reinterpretation(self):
        self.set_attr(ARGS, {"stringValue": '{"sku":"BAG"}'})
        self.set_attr(RESULT, {"stringValue": '{"units":5}'})
        with self.assertRaisesRegex(InputError, "structured"):
            self.read()
        self.assertEqual(self.read(json_strings=True)[0].value, {"units": 5})

    def test_nested_types(self):
        self.set_attr(
            RESULT,
            {
                "arrayValue": {
                    "values": [
                        {"stringValue": "a"},
                        {"doubleValue": 1.25},
                        {"boolValue": False},
                        {"arrayValue": {}},
                        {"kvlistValue": {}},
                    ]
                }
            },
        )
        self.assertEqual(self.read()[0].value, ["a", 1.25, False, [], {}])

    def test_parallel_or_duplicated_spans_rejected(self):
        new = self.second()
        new["startTimeUnixNano"] -= 1
        with self.assertRaisesRegex(InputError, "overlapping"):
            self.read()
        new["spanId"] = self.span["spanId"]
        with self.assertRaisesRegex(InputError, "duplicate tool"):
            self.read()

    def test_allow_list_is_required(self):
        for tools in [[], "inventory", {"other"}]:
            with self.subTest(tools=tools), self.assertRaisesRegex(InputError, "read-only"):
                observations_from_otlp(self.export, trace_id=self.trace, read_tools=tools)

    def test_irrelevant_spans_ignored_not_reclassified(self):
        self.second()["traceId"] = "f" * 32
        self.assertEqual(len(self.read()), 1)
        self.set_attr(OPERATION, {"stringValue": "chat"})
        with self.assertRaisesRegex(InputError, "no matching"):
            self.read()

    def test_malformed_duplicate_or_unsupported_wire_type(self):
        self.span["attributes"].append(copy.deepcopy(self.span["attributes"][1]))
        with self.assertRaisesRegex(InputError, "duplicate attribute"):
            self.read()
        self.span["attributes"].pop()
        self.set_attr(RESULT, {"bytesValue": "AA=="})
        with self.assertRaisesRegex(InputError, "AnyValue"):
            self.read()
