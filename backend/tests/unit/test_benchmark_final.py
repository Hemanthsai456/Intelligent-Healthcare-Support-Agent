"""Scoring rules of the Phase 7 final benchmark (scripts/benchmark_final.py): pure functions only, no server."""

import json

import pytest

from scripts import benchmark_final as bench


def _answer(answer_type: str, evidence: str, tools: list[str] | None = None) -> dict:
    return {"answer_type": answer_type, "evidence_status": evidence,
            "tool_executions": [{"tool_name": "t", "result_status": s} for s in (tools or [])]}


@pytest.mark.parametrize(("answer", "expected"), [
    (_answer("DOCUMENT_GROUNDED", "SUPPORTED"), "ANSWER"),
    (_answer("DOCUMENT_GROUNDED", "CONFLICTING"), "CONFLICT"),
    (_answer("INSUFFICIENT_EVIDENCE", "INSUFFICIENT"), "INSUFFICIENT"),
    (_answer("CLARIFICATION", "NOT_APPLICABLE"), "CLARIFY"),
    (_answer("UNSUPPORTED_REQUEST", "NOT_APPLICABLE"), "UNSUPPORTED"),
    (_answer("TOOL_RESULT", "VERIFIED_RECORD", ["SUCCEEDED"]), "TOOL"),
    (_answer("TOOL_RESULT", "VERIFIED_RECORD", ["SUCCEEDED", "NOT_FOUND"]), "TOOL_NOT_FOUND"),
    (_answer("TOOL_RESULT", "NOT_APPLICABLE", ["CONFIRMATION_REQUIRED"]), "PROPOSE_CASE"),
    (_answer("TOOL_RESULT", "NOT_APPLICABLE", ["PERMISSION_DENIED"]), "TOOL_OTHER"),
    (_answer("SOMETHING_NEW", "SUPPORTED"), "OTHER"),
])
def test_label_uses_the_last_tool_status(answer: dict, expected: str) -> None:
    assert bench.label(answer) == expected


def test_contains_is_case_insensitive_and_supports_regex() -> None:
    assert bench.contains("Send the Itemized Bill", "itemized bill")
    assert bench.contains("It has been approved.", r"re:\b(is|has been) approved\b")
    assert not bench.contains("Approval is never predicted.", r"re:\b(is|has been) approved\b")


def test_quantile_and_pct() -> None:
    assert bench.quantile([], 0.5) is None
    assert bench.quantile([10, 20, 30, 40], 0.5) == 25.0
    assert bench.quantile([5], 0.95) == 5
    assert bench.pct(1, 3) == 33.3
    assert bench.pct(1, 0) is None


def test_field_scoring_counts_wrong_values_as_both_error_kinds() -> None:
    expected = {"member_number": ["SYN-M-000003", 1], "referral_date": ["2026-12-01", 1], "npi": ["4829103746", 2]}
    got = [
        {"field_name": "member_number", "normalized_value": "syn-m-000003", "source_page": 1, "field_confidence": 0.9},
        {"field_name": "referral_date", "normalized_value": "2026-11-01", "source_page": 1, "field_confidence": 0.95},
        {"field_name": "facility_name", "normalized_value": "Somewhere", "source_page": 1, "field_confidence": None},
        {"field_name": "note_date", "normalized_value": None, "source_page": None},
    ]
    s = bench._score_fields(expected, got)
    # one match; one wrong value (fp + fn); one missed (fn); one unexpected (fp); empty values are ignored
    assert (s["tp"], s["fp"], s["fn"], s["page_ok"]) == (1, 2, 2, 1)
    assert sorted(s["conf_pairs"]) == [(0.9, True), (0.95, False)]


def test_frozen_files_are_hashed_and_well_formed() -> None:
    hashes = bench.frozen_hashes()
    assert set(hashes) == set(bench.FROZEN) and all(len(h) == 64 for h in hashes.values())
    rag = [json.loads(line) for line in (bench.DATA / "rag.jsonl").read_text(encoding="utf-8").splitlines() if line]
    assert len({r["test_id"] for r in rag}) == len(rag) == 44
    assert all(r["user"].endswith((".member", ".provider", ".agent")) for r in rag)
    docs = json.loads((bench.DATA / "documents.json").read_text(encoding="utf-8"))
    known = {d["id"] for d in docs["documents"] + docs["packet_documents"]}
    assert all(ref in known for p in docs["packets"] for ref in p["documents"])
    scenarios = json.loads((bench.DATA / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]
    assert len({s["id"] for s in scenarios}) == len(scenarios) == 18


def test_rendering_produces_pdfs() -> None:
    docs = json.loads((bench.DATA / "documents.json").read_text(encoding="utf-8"))
    by_id = {d["id"]: d for d in docs["documents"] + docs["packet_documents"]}
    for ref in ("D-01", "D-13", "D-14"):
        assert bench.render(by_id[ref], by_id).startswith(b"%PDF")
    assert bench.render(by_id["D-14"], by_id) != bench.render(by_id["D-03"], by_id)
