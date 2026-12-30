# ruff: noqa: E501 - table texts read better on one line
"""Builds docs/denial-assistant/phase-7-dashboard.html from the stored result files (Phase 7).
Run: python -m scripts.build_test_dashboard

Every number comes from a result file; the counts of the test suites are copied from their output into
data/evaluation/phase7-suites.json. There is no overall score on purpose: the rows measure different things."""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any

DATA = Path("data/evaluation")
OUT = Path("../docs/denial-assistant/phase-7-dashboard.html")
STYLE = """body{font:15px/1.5 system-ui,sans-serif;color:#1c2733;background:#fff;max-width:1120px;margin:32px auto;
padding:0 20px}h1{font-size:26px;margin:0}table{border-collapse:collapse;width:100%;margin:12px 0 28px}
th,td{text-align:left;vertical-align:top;padding:9px 12px;border-bottom:1px solid #d8dfe6}th{background:#eef3f7}
td:nth-child(3){font-weight:600}.k{white-space:nowrap}p{color:#475563}"""


def load(name: str) -> Any:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def table(head: list[str], rows: list[list[str]]) -> str:
    cells = "".join(f"<th scope='col'>{escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table>"


def main() -> None:
    suites = load("phase7-suites.json")
    first, fresh = (load(f"denials_{v}/test-first-run.json")["results"][0]["classification"] for v in ("v2", "v3"))
    search = load("retrieval_v2/first-run.json")
    used, dense = search["methods"]["dense + full text + exact (used)"], search["methods"]["dense only"]
    words, answers = load("explanations_v2/test-first-run.json"), load("explanations_v2/test-first-run.json")["answers"]
    checks = load("explanations_v2/rewordings-2-first-run.json")
    speed = load("performance_v1/run.json")
    steps = speed["steps"]
    langs = words["translations"]
    auto, model = "Automated", "Automated, new set, first run"
    rows = [
        ["Backend tests", auto, suites["backend"], suites["backend note"]],
        ["Frontend tests", auto, suites["frontend"], suites["frontend note"]],
        ["Browser tests", auto, suites["browser"], suites["browser note"]],
        ["Search for plan rules", model, f"Recall@5 {used['recall@5']}, MRR {used['mrr']}",
         f"Meaning only: {dense['recall@5']} and {dense['mrr']}. The difference is within chance"],
        ["Reasons for denial", model, f"{fresh['exact set of categories']} of {fresh['items']} exactly right",
         f"Before the rules were extended: {first['exact set of categories']} of {first['items']} on another new set. "
         "Misses are called unclear and go to a person"],
        ["Explanations", model, f"{words['notices without any problem']} of {words['notices']} without any problem",
         f"{words['citations found in the source file'][0]} of {words['citations found in the source file'][1]} "
         "citations found in the source"],
        ["Answers to questions", model, f"{answers['correct']} of {answers['of']} as expected",
         "The misses say that nothing was found, or answer another question"],
        ["Telugu and Hindi", model, f"Values unchanged in {langs['te']['same values']} and {langs['hi']['same values']} "
         f"of {words['notices']}", "Meaning not checked by a native speaker: 0 texts reviewed by a person"],
        ["Checks on reworded text", "Simulated model replies", f"{checks['faults caught']} of "
         f"{checks['sentences with a fault']} faults caught", "Not enough. Rewording by a model is therefore switched off"],
        ["Security", auto, suites["security"], "The project's own tests. No independent test"],
        ["Speed, one person", "Measured on one PC", f"Explanation {steps['explain in English']['median ms']:.0f} ms, "
         f"reading {steps['read the notice']['median ms']:.0f} ms (median)",
         f"A scan takes about {steps['read a scan (local OCR)']['median ms'] / 1000:.0f} s. "
         f"{sum(s['errors'] for s in steps.values())} errors in {sum(s['requests'] for s in steps.values())} requests"],
        ["Coverage", auto, suites["coverage"], "How much code the tests run, not how good they are"],
        ["Live language model", "Not verified", "Never called", "Only simulated replies were used"],
        ["Live translation service", "Not verified", "Never called", "Needs a privacy decision first"],
    ]
    html = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Phase 7 test results</title><style>{STYLE}"
            "</style></head><body><main><h1>Denial Explanation Assistant: test results</h1>"
            f"<p>{escape(suites['date'])}. Synthetic data, one development PC. The rows measure different things, so there is no "
            "overall score. This is not proof that the system is ready for real use.</p>"
            + table(["Area", "Kind of evidence", "Result", "What to know"], rows)
            + "<h2>Problems found</h2>" + table(["ID", "Problem", "Severity", "State"], suites["defects"])
            + "</main></body></html>\n")
    OUT.write_text(html, encoding="utf-8", newline="\n")
    print(f"{OUT}: {len(rows)} rows")


if __name__ == "__main__":
    main()
