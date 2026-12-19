"""IHSA 2.0 Phase 16: the checker for new evaluation sets (scripts/check_eval_set.py)."""

from __future__ import annotations

import json

import pytest

from scripts import check_eval_set

EVAL = check_eval_set.ROOT / "data" / "evaluation"


@pytest.mark.parametrize("name", ["final_v1", "final_v2", "final_v3", "final_v4", "final_v5", "final_v6"])
def test_every_earlier_set_passes_and_its_checklists_match_the_rules(name, capsys):
    assert check_eval_set.main([str(EVAL / name / "documents.json"), "--quiet"]) == 0
    assert " 0 error(s)" in capsys.readouterr().out


def _write(tmp_path, spec) -> str:
    path = tmp_path / "documents.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    return str(path)


def _spec(**packet_changes):
    pa = {"id": "X-01", "render": "text", "type": "PA_REQUEST_FORM",
          "pages": [["A New Title", "Member number: SYN-M-000001", "Procedure code: SYN-PROC-PT-EXTENDED",
                     "Request date: 2027-01-20"]],
          "fields": {"member_number": ["SYN-M-000001", 1], "procedure_code": ["SYN-PROC-PT-EXTENDED", 1],
                     "request_date": ["2027-01-20", 1]}}
    ref = {"id": "X-02", "render": "text", "type": "REFERRAL_LETTER",
           "pages": [["Another New Title", "Member number: SYN-M-000001", "Referral date: 2027-01-10"]],
           "fields": {"member_number": ["SYN-M-000001", 1], "referral_date": ["2027-01-10", 1]}}
    packet = {"id": "Y-01", "procedure": "SYN-PROC-PT-EXTENDED", "documents": ["X-01", "X-02"],
              "items": {"REQ-PT-01": ["SATISFIED"], "REQ-PT-02": ["SATISFIED"], "REQ-PT-03": ["MISSING"],
                        "REQ-PT-04": ["NEEDS_MANUAL_REVIEW"]},
              "overall": "DOCUMENTATION_INCOMPLETE", "contradictions": []}
    packet.update(packet_changes)
    return {"version": "final_test", "documents": [pa], "packet_documents": [ref], "packets": [packet]}


def test_a_correct_small_set_passes(tmp_path):
    assert check_eval_set.main([_write(tmp_path, _spec())]) == 0


def test_a_wrong_hand_answer_is_reported(tmp_path, capsys):
    bad = _spec(items={"REQ-PT-01": ["SATISFIED"], "REQ-PT-02": ["SATISFIED"], "REQ-PT-03": ["SATISFIED"],
                       "REQ-PT-04": ["NEEDS_MANUAL_REVIEW"]})
    assert check_eval_set.main([_write(tmp_path, bad)]) == 1
    out = capsys.readouterr().out
    assert "REQ-PT-03: the rules give MISSING" in out


def test_format_errors_are_reported(tmp_path, capsys):
    spec = _spec()
    spec["documents"][0]["fields"]["request_date"] = ["01/20/2027", 1]
    spec["documents"][0]["fields"]["referral_date"] = ["2027-01-10", 1]  # not a field of a request form
    spec["documents"][0]["type"] = "PA_REQUEST_FORM"
    assert check_eval_set.main([_write(tmp_path, spec)]) == 1
    out = capsys.readouterr().out
    assert "not in the normalised form for a date field" in out
    assert "'referral_date' is not a field of PA_REQUEST_FORM" in out


def test_quiet_mode_prints_counts_only(tmp_path, capsys):
    spec = _spec()
    spec["documents"][0]["fields"]["request_date"] = ["01/20/2027", 1]
    assert check_eval_set.main([_write(tmp_path, spec), "--quiet"]) == 1
    out = capsys.readouterr().out
    assert "error(s)" in out and "ERROR" not in out and "01/20/2027" not in out
