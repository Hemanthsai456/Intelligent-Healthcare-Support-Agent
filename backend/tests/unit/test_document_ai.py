"""IHSA 2.0 Phase 3: document classification with confidence, quality checks, field provenance and
confidence, and which values go to the review queue. Pure functions; no database."""

from __future__ import annotations

import io
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from app.documents import classifier, fields, quality
from app.documents.extraction import OK, UNREADABLE, PageText
from app.documents.pipeline import review_items
from tests.doc_helpers import BANNER, PA_LINES, REFERRAL_LINES

ACTIVE = {"SYN-PROC-MRI-LUMBAR"}


def page(lines: list[str], number: int = 1, method: str = "TEXT_LAYER", status: str = OK) -> PageText:
    return PageText(number, "\n".join(lines), method, status)


# --- classification ---------------------------------------------------------------------------------

NEW_TYPES = [
    ("ITEMIZED_BILL", ["Itemized Bill (synthetic)", "Service date: 2026-11-02", "Amount due: $240.00"]),
    ("PRESCRIPTION", ["Prescription (synthetic)", "Prescriber name: Dr. Lee Example",
                      "Medication: Example-cillin 250 mg"]),
    ("LAB_REPORT", ["Laboratory Report (synthetic)", "Collection date: 2026-11-01", "Reference range: 4.0-5.6"]),
    ("DISCHARGE_SUMMARY", ["Discharge Summary (synthetic)", "Admission date: 2026-10-01",
                           "Discharge date: 2026-10-04"]),
    ("MEDICAL_REPORT", ["Radiology Report (synthetic)", "Findings: no acute change", "Impression: normal study"]),
    ("INSURANCE_FORM", ["Member Reimbursement Claim Form (synthetic)", "Policy number: SYN-POL-1",
                        "Group number: SYN-GRP-9"]),
]


@pytest.mark.parametrize(("expected", "lines"), NEW_TYPES)
def test_new_types_are_classified_with_confidence_and_signals(expected, lines):
    result = classifier.classify([page([BANNER, *lines])])
    assert result.document_type == expected
    assert result.confidence >= classifier.MIN_CONFIDENCE
    assert any(s.startswith("title:") for s in result.signals)
    assert not any(BANNER in s for s in result.signals)  # signal names only, never document text


@pytest.mark.parametrize("lines", [PA_LINES, REFERRAL_LINES])
def test_phase6_titles_keep_their_type_with_high_confidence(lines):
    result = classifier.classify([page(lines)])
    assert result.document_type in ("PA_REQUEST_FORM", "REFERRAL_LETTER") and result.confidence == 0.95


def test_labels_without_a_title_can_still_classify():
    result = classifier.classify([page([BANNER, "Statement", "Prescriber name: Dr. A", "Medication: X",
                                        "Dosage: 1 daily", "Refills: 2"])])
    assert result.document_type == "PRESCRIPTION"
    assert not any(s.startswith("title:") for s in result.signals)


def test_weak_evidence_stays_unrecognized_with_the_best_guess_recorded():
    result = classifier.classify([page([BANNER, "Notes", "Total: 12"])])
    assert result.document_type == "UNRECOGNIZED"
    assert result.runner_up == "ITEMIZED_BILL"
    assert result.confidence < classifier.MIN_CONFIDENCE
    assert "below" in result.signals[0]


def test_conflicting_titles_and_empty_pages_are_unrecognized():
    both = classifier.classify([page([BANNER, "Referral Letter and Prior Authorization Request"])])
    assert both.document_type == "UNRECOGNIZED" and both.signals[0].startswith("conflicting titles")
    empty = classifier.classify([page([], status=UNREADABLE)])
    assert empty.document_type == "UNRECOGNIZED" and empty.confidence == 0.0


def test_check_constraint_list_matches_the_classifier():
    from app.models.document import DOCUMENT_TYPES

    assert set(classifier.DOCUMENT_TYPES) == set(DOCUMENT_TYPES)
    assert set(fields.SCHEMAS) == set(DOCUMENT_TYPES)


# --- provenance and field confidence ----------------------------------------------------------------


def test_fields_carry_engine_offsets_and_confidence():
    pages = [page(PA_LINES)]
    results = {r.field_name: r for r in fields.extract_fields("PA_REQUEST_FORM", pages, ACTIVE, 0.7)}
    member = results["member_number"]
    assert member.engine == fields.LABEL_RULE and member.field_confidence == 0.95
    assert pages[0].text[member.span_start:member.span_end] == member.raw_value


def test_whole_text_patterns_and_amounts_are_normalized():
    lines = [BANNER, "Itemized Bill", "Member number: SYN-M-000001", "Billing provider: Clinic (fictional)",
             "Service date: 11/02/2026", "Refers to SYN-CLM-2026-000101", "Amount due: $1,240.50"]
    pages = [page(lines)]
    results = {r.field_name: r for r in fields.extract_fields("ITEMIZED_BILL", pages, ACTIVE, 0.7)}
    claim = results["claim_number"]
    assert claim.engine == fields.PATTERN_RULE and claim.field_confidence == 0.8
    assert pages[0].text[claim.span_start:claim.span_end] == "SYN-CLM-2026-000101"
    assert results["total_amount"].normalized_value == "1240.50"
    assert results["service_date"].normalized_value == "2026-11-02"


def test_field_confidence_combines_engine_ocr_and_validation():
    assert fields.field_confidence(fields.LABEL_RULE, "VALID", None, "TEXT_LAYER") == 0.95
    assert fields.field_confidence(fields.LABEL_RULE, "VALID", 0.5, "OCR") == 0.475
    assert fields.field_confidence(fields.LLM_GROUNDED, "INCONSISTENT", None, "TEXT_LAYER") == 0.21


def _job(field_rows):
    return SimpleNamespace(id=uuid4(), uploaded_document_id=uuid4(), fields=field_rows)


def _field(name, status, raw="x", conf=0.95, page=1):
    return SimpleNamespace(field_name=name, validation_status=status, raw_value=raw, field_confidence=conf,
                           source_page=page)


def test_review_items_pick_uncertain_values_but_not_missing_ones():
    job = _job([
        _field("ok", "VALID"),
        _field("weak", "VALID", conf=0.4),
        _field("bad_format", "INVALID_FORMAT", conf=0.47),
        _field("conflict", "INCONSISTENT", raw=None, conf=None),
        _field("missing", "ABSENT", raw=None, conf=None),
    ])
    typed = classifier.Classification("PA_REQUEST_FORM", 0.95)
    items = {i.field_name: i for i in review_items(job, typed, "GOOD", 0.6)}
    assert set(items) == {"weak", "bad_format", "conflict"}
    assert items["weak"].reason == "LOW_FIELD_CONFIDENCE" and items["weak"].ai_confidence == 0.4
    assert items["bad_format"].reason == "INVALID_FORMAT"


def test_unclear_type_and_poor_quality_become_review_items():
    unclear = classifier.Classification("UNRECOGNIZED", 0.3, ["…"], runner_up="LAB_REPORT")
    items = review_items(_job([]), unclear, "POOR", 0.6)
    assert [(i.item_type, i.ai_value) for i in items] == [("DOCUMENT_TYPE", "LAB_REPORT"), ("QUALITY", "POOR")]
    # Nothing to suggest and a fine file: nothing to review.
    assert review_items(_job([]), classifier.Classification("UNRECOGNIZED", 0.0), "GOOD", 0.6) == []


# --- quality ----------------------------------------------------------------------------------------


def _codes(checks):
    return {c.code: c.status for c in checks}


def test_text_pdf_with_a_blank_page_needs_attention():
    pages = [page(PA_LINES), PageText(2, "", "TEXT_LAYER", OK)]
    overall, checks = quality.run(pages, b"", "application/pdf", None)
    assert overall == "NEEDS_ATTENTION" and _codes(checks)["BLANK_PAGES"] == "WARN"
    assert "LOW_RESOLUTION" not in _codes(checks)  # image checks are for photo/scan uploads only


def test_nothing_readable_is_poor_and_duplicates_are_flagged():
    overall, checks = quality.run([PageText(1, "", None, UNREADABLE, "OCR_FAILED")], b"", "application/pdf", None)
    assert overall == "POOR" and _codes(checks)["UNREADABLE_PAGES"] == "FAIL"
    overall, checks = quality.run([page(PA_LINES)], b"", "application/pdf", "first-copy.pdf")
    assert overall == "NEEDS_ATTENTION" and "first-copy.pdf" in next(c.detail for c in checks
                                                                       if c.code == "DUPLICATE_CONTENT")


def _image(width, height, draw_text=True, border=False) -> bytes:
    img = Image.new("L", (width, height), 255)
    d = ImageDraw.Draw(img)
    if draw_text:
        for y in range(40, height - 40, 24):
            d.text((60, y), "SYNTHETIC SAMPLE line of text 0123456789", fill=0)
    if border:
        d.rectangle((0, 0, width - 1, height - 1), outline=0, width=max(4, int(min(width, height) * 0.03)))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_image_checks_flag_small_blurry_and_cut_off_scans():
    _, sharp = quality.run([page(PA_LINES, method="OCR")], _image(1200, 1600), "image/png", None)
    assert {k: v for k, v in _codes(sharp).items() if k in ("LOW_RESOLUTION", "BLUR", "CROPPED")} == {
        "LOW_RESOLUTION": "PASS", "BLUR": "PASS", "CROPPED": "PASS"}
    _, small = quality.run([page(PA_LINES, method="OCR")], _image(300, 200, draw_text=False), "image/png", None)
    assert _codes(small)["LOW_RESOLUTION"] == "WARN" and _codes(small)["BLUR"] == "WARN"
    _, cropped = quality.run([page(PA_LINES, method="OCR")], _image(1200, 1600, border=True), "image/png", None)
    assert _codes(cropped)["CROPPED"] == "WARN"


def test_text_fingerprint_ignores_case_and_spacing_but_not_content():
    a = quality.text_fingerprint([page([*PA_LINES, "Reference: one"])])
    b = quality.text_fingerprint([page([line.upper() + "  " for line in PA_LINES] + ["REFERENCE:   one"])])
    assert a == b and a is not None
    assert quality.text_fingerprint([page([*PA_LINES, "Reference: two"])]) != a  # a real difference
    assert quality.text_fingerprint([page(["too short"])]) is None
