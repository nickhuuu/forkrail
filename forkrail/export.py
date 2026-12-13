"""Offline one-file dashboard and JUnit output. No asset CDNs or telemetry."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .score import Comparison

WEB = Path(__file__).with_name("web")


def render(catalog: dict[str, Any]) -> str:
    template = (WEB / "index.html").read_text(encoding="utf-8")
    script = (WEB / "app.js").read_text(encoding="utf-8")
    styles = (WEB / "app.css").read_text(encoding="utf-8")
    # Escape script terminators even inside application/json in the HTML parser.
    payload = json.dumps(catalog, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    payload = payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    return (
        template.replace("@@HASH@@", sha)
        .replace("@@CSS@@", styles)
        .replace("@@JS@@", script)
        .replace("@@DATA@@", payload)
    )


def junit(report: Comparison, profile: str) -> str:
    """An unchanged, noncritical failed baseline is not a new regression."""
    root = ET.Element("testsuite", name="forkrail", tests=str(len(report.rows) + 1))
    failures = 0
    for row in report.rows:
        test = ET.SubElement(root, "testcase", classname=profile, name=row.case.id)
        if row.change == "unsupported":
            ET.SubElement(test, "failure", message="missing observation")
            failures += 1
        elif row.case.critical and row.trial.status == "fail":
            ET.SubElement(test, "failure", message="critical outcome failed")
            failures += 1
        elif row.change == "regression" and "regressions" in report.summary["gate"]["reasons"]:
            ET.SubElement(test, "failure", message="regression allowance exceeded")
            failures += 1
        else:
            ET.SubElement(test, "system-out").text = row.change
    gate = report.summary["gate"]
    rollup = ET.SubElement(root, "testcase", classname=profile, name="release_gate")
    if not gate["passed"]:
        ET.SubElement(rollup, "failure", message=", ".join(gate["reasons"]))
        failures += 1
    root.set("failures", str(failures))
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"
