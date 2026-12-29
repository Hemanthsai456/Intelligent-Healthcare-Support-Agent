"""Denial notices: detection, notice type, reasons, fields and comparison, without a database."""

import json
from pathlib import Path

import pymupdf
import pytest

from app.documents import denial
from app.documents.classifier import classify, denial_match
from app.documents.extraction import UNREADABLE, PageText, normalize
from app.documents.fields import extract_fields
from app.documents.pipeline import denial_statements

SAMPLES = Path("data/samples/denials")
EXPECTED = json.loads((SAMPLES / "expected.json").read_text(encoding="utf-8"))["documents"]
TEXT_SAMPLES = [n for n, e in EXPECTED.items() if not e.get("needs_ocr")]


def page(*lines: str, number: int = 1, status: str = "OK") -> PageText:
    return PageText(number, normalize("\n".join(lines)), "TEXT_LAYER", status)


def sample(name: str) -> list[PageText]:
    with pymupdf.open(SAMPLES / name) as doc:
        return [PageText(n, normalize(p.get_text("text")), "TEXT_LAYER", "OK") for n, p in enumerate(doc, 1)]


def fields_of(*pages: PageText) -> dict:
    return {r.field_name: r for r in extract_fields("DENIAL_NOTICE", list(pages), set(), 0.7)}


@pytest.mark.parametrize("name", TEXT_SAMPLES)
def test_sample_notices_give_the_expected_type_fields_and_reasons(name):
    pages, want = sample(name), EXPECTED[name]
    match = denial_match(pages)
    assert classify(pages, similarity=None).document_type == "DENIAL_NOTICE"
    assert (match.status, match.notice_type) == (denial.DETECTED, want["type"])
    got = fields_of(*pages)
    for field, expected in want["fields"].items():
        value = " ".join((got[field].normalized_value or "").split())
        assert (value, got[field].source_page) == (expected["value"], expected["page"]), field
    for field in want.get("conflicts", []):
        assert got[field].validation_status == "INCONSISTENT"
    for field in want.get("invalid", []):
        assert got[field].validation_status == "INVALID_FORMAT"
    found = denial.find_statements(pages)
    assert [[s.code, s.text] for s in found if s.kind == denial.REASON] == want["reasons"]
    if "missing_documents" in want:
        assert [s.text for s in found if s.kind == denial.MISSING_DOCUMENT] == want["missing_documents"]


@pytest.mark.parametrize("name", TEXT_SAMPLES)
def test_every_value_and_quote_is_found_at_its_stated_position(name):
    pages = {p.page_number: p for p in sample(name)}
    for r in extract_fields("DENIAL_NOTICE", list(pages.values()), set(), 0.7):
        if r.raw_value is not None:
            assert pages[r.source_page].text[r.span_start:r.span_end] == r.raw_value
    for s in denial.find_statements(list(pages.values())):
        assert s.page.text[s.start:s.end] == s.quote


@pytest.mark.parametrize("lines", [
    ("How to appeal", "If your claim is denied, you may appeal within 180 days.", "Claim number: SYN-CLM-2026-000101"),
    ("Benefit guide", "Claims that are denied may be reviewed.", "Member number: SYN-M-000001"),
    ("Claim update", "Your claim has not been denied. It is being processed.", "Claim number: SYN-CLM-2026-000101"),
    ("Explanation of Benefits", "Status: Paid", "Claim number: SYN-CLM-2026-000101", "denied: 0"),
    ("Letter of Appeal", "My claim was denied because of a missing code.", "Claim number: SYN-CLM-2026-000101"),
    ("Claim Support Letter", "The claim was denied because of a missing code.", "Claim number: SYN-CLM-2026-000101"),
    ("Prior Authorization Request", "An earlier request was denied.", "Member number: SYN-M-000001"),
])
def test_the_word_denied_does_not_make_a_denial_notice(lines):
    assert denial_match([page(*lines)]).status == denial.NOT_DENIAL
    assert classify([page(*lines)], similarity=None).document_type != "DENIAL_NOTICE"


def test_a_title_alone_needs_confirmation_and_an_empty_page_is_not_a_notice():
    assert denial_match([page("Denial Letter", "Please keep this page.")]).status == denial.NEEDS_CONFIRMATION
    assert denial_match([page("", status=UNREADABLE)]).status == denial.NOT_DENIAL


def test_several_reasons_are_kept_apart_with_their_own_codes():
    pages = [page("Notice of Claim Denial", "Reason 1: The referral was missing.", "Reason code: DN-10",
                  "Reason 2: The claim was sent twice.", "Reason code: DN-11")]
    reasons = [(s.code, s.text) for s in denial.find_statements(pages) if s.kind == denial.REASON]
    assert reasons == [("DN-10", "The referral was missing."), ("DN-11", "The claim was sent twice.")]


def test_one_code_with_two_meanings_is_a_conflict_but_two_reasons_are_not():
    clash = [page("Notice of Claim Denial", "Reasons for denial:", "- DN-04: Service not listed.",
                  "- DN-04: Referral missing.")]
    assert {s.validation_status for s in denial_statements(clash, [], 0.7)} == {"INCONSISTENT"}
    fine = [page("Notice of Claim Denial", "Reasons for denial:", "- DN-04: Service not listed.",
                 "- DN-05: Referral missing.")]
    assert {s.validation_status for s in denial_statements(fine, [], 0.7)} == {"VALID"}


def test_a_code_without_a_reason_is_kept_and_no_reason_is_invented():
    found = denial.find_statements([page("Notice of Claim Denial", "Decision: Denied", "Reason code: DN-77")])
    assert [(s.kind, s.quote) for s in found] == [(denial.REASON_CODE, "DN-77")]


def test_general_letter_text_after_a_list_is_not_a_reason():
    found = denial.find_statements([page(
        "Notice of Claim Denial", "Reasons for denial:", "1. The referral was missing.",
        "You may be billed by the provider.", "Sincerely, the synthetic plan")])
    assert [s.text for s in found if s.kind == denial.REASON] == ["The referral was missing."]


def test_an_appeal_period_is_quoted_and_never_turned_into_a_deadline_date():
    got = fields_of(page("Notice of Claim Denial", "Notice date: 2026-12-18",
                         "You may appeal within 180 days of the date of this notice."))
    assert got["appeal_deadline"].validation_status == "ABSENT"
    assert got["appeal_window"].raw_value == "within 180 days of the date of this notice"


def test_no_date_is_taken_as_a_deadline_by_elimination():
    got = fields_of(page("Notice of Claim Denial", "Notice date: 2026-12-18", "Date of service: 2026-12-02",
                         "Record printed: 2027-01-31"))
    assert got["appeal_deadline"].validation_status == "ABSENT"


def test_distinct_dates_and_names_are_not_conflicts():
    got = fields_of(page("Notice of Claim Denial", "Notice date: 2026-12-18", "Date of service: 2026-12-02",
                         "Appeal deadline: 2027-06-16", "Member name: Priya Synthetic", "Patient name: Ravi Synthetic",
                         "Provider name: Maplestone Clinic", "Insurer: Northfield Plan"))
    assert not [r.field_name for r in got.values() if r.validation_status == "INCONSISTENT"]
    assert got["patient_name"].raw_value == "Ravi Synthetic" and got["insurer_name"].raw_value == "Northfield Plan"


def test_a_shorter_wording_is_the_same_treatment_but_another_treatment_is_a_conflict():
    same = fields_of(page("Notice of Service Denial", "Service: Lumbar spine MRI",
                          "Procedure: Lumbar spine MRI without contrast"))
    assert same["requested_service"].validation_status == "VALID"
    other = fields_of(page("Notice of Service Denial", "Service: Lumbar spine MRI", "Treatment: Knee surgery"))
    assert other["requested_service"].validation_status == "INCONSISTENT"


def test_unreadable_pages_never_report_a_field_as_missing():
    got = fields_of(page("Notice of Claim Denial", "Decision: Denied"), page("", number=2, status=UNREADABLE))
    assert got["claim_number"].validation_status == "ILLEGIBLE"


def test_a_code_is_never_changed():
    got = fields_of(page("Notice of Prior Authorization Denial", "Authorization number: auth-7Q/0042"))
    assert got["authorization_number"].normalized_value == "auth-7Q/0042"
