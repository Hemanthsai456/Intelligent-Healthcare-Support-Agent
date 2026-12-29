"""IHSA 2.0 Phase 14: fields found by elimination (value shape), labels with a bracketed note, and the
"no health content" gate on rule results.

Extraction runs with label_matcher=None (rules only) so only the rules and the new step decide."""

from __future__ import annotations

from app.documents import classifier
from app.documents.extraction import PageText
from app.documents.fields import PIPELINE_VERSION, VALUE_SHAPE, extract_fields, field_confidence

CODES = {"SYN-PROC-MRI-LUMBAR", "SYN-PROC-CARDIAC-CABG", "SYN-PROC-PT-EXTENDED"}


def _page(*lines: str) -> list[PageText]:
    return [PageText(1, "\n".join(lines), "TEXT_LAYER", "OK")]


def _fields(doc_type: str, *lines: str) -> dict:
    return {f.field_name: f for f in extract_fields(doc_type, _page(*lines), CODES, 0.6, label_matcher=None)}


def test_pipeline_version_is_bumped():
    assert PIPELINE_VERSION == "10.0.0"


def test_only_ten_digit_value_left_becomes_the_npi():
    got = _fields("PA_REQUEST_FORM", "Surgical Precertification", "Member number: SYN-M-000001",
                  "Requesting surgeon: Dr. Omar Haddad", "Surgeon identifier: 6620193847")
    npi = got["ordering_provider_npi"]
    assert (npi.validation_status, npi.normalized_value, npi.engine) == ("VALID", "6620193847", VALUE_SHAPE)
    assert npi.field_confidence == field_confidence(VALUE_SHAPE, "VALID", None, "TEXT_LAYER") == 0.6
    assert got["member_number"].engine == "LABEL_RULE"  # rule matches are unchanged


def test_bracketed_label_note_is_read_by_the_keyword_rule():
    got = _fields("PA_REQUEST_FORM", "Member number: SYN-M-000002", "Physician identifier (NPI): 4418820391")
    npi = got["ordering_provider_npi"]
    assert (npi.normalized_value, npi.engine) == ("4418820391", "PATTERN_RULE")


def test_two_candidates_of_one_shape_mean_nothing_is_taken():
    got = _fields("PA_REQUEST_FORM", "Member number: SYN-M-000001", "Surgeon identifier: 6620193847",
                  "Group identifier: 1234567890")
    assert got["ordering_provider_npi"].validation_status == "ABSENT"


def test_two_missing_fields_of_one_shape_mean_nothing_is_taken():
    # request_date and requested_service_date are both missing dates: one date line can't be assigned.
    got = _fields("PA_REQUEST_FORM", "Member number: SYN-M-000001", "Exam wanted on: 2027-08-02")
    assert got["requested_service_date"].validation_status == "ABSENT"
    assert got["request_date"].validation_status == "ABSENT"


def test_contact_and_account_labels_are_never_used():
    got = _fields("PA_REQUEST_FORM", "Member number: SYN-M-000001", "Office phone: 6175550123")
    assert got["ordering_provider_npi"].validation_status == "ABSENT"


def test_person_and_date_by_elimination_on_a_referral():
    got = _fields("REFERRAL_LETTER", "Therapy Referral", "Member number: SYN-M-000003", "Referred by: Dr. Hana Kim",
                  "Written: 2027-02-04", "Referred for: Continued physical therapy")
    assert got["referring_provider_name"].normalized_value == "Dr. Hana Kim"
    assert got["referring_provider_name"].engine == VALUE_SHAPE
    assert got["referral_date"].normalized_value == "2027-02-04"
    assert got["referral_date"].engine == VALUE_SHAPE


def test_a_line_that_is_only_a_date_is_a_letters_date():
    got = _fields("REFERRAL_LETTER", "Pinecrest Cardiology (synthetic)", "April 2, 2027", "Re: Member SYN-M-000001",
                  "Please evaluate this patient for coronary bypass surgery.")
    assert got["referral_date"].normalized_value == "2027-04-02"


def test_a_value_already_used_by_another_field_is_not_reused():
    # The only date line repeats the request date found by its label: it isn't also the service date.
    got = _fields("PA_REQUEST_FORM", "Member number: SYN-M-000001", "Request date: 2027-04-10",
                  "Signed: 2027-04-10")
    assert got["request_date"].normalized_value == "2027-04-10"
    assert got["requested_service_date"].validation_status == "ABSENT"


def test_free_text_fields_are_never_filled_by_elimination():
    got = _fields("PA_REQUEST_FORM", "Member number: SYN-M-000001", "Planned operation: Coronary artery bypass")
    assert got["procedure_description"].validation_status == "ABSENT"


def test_untitled_rule_result_without_health_content_is_unrecognized():
    pages = _page("Vehicle Service Invoice", "Quickline Auto Care (synthetic)", "Service date: 2026-11-18",
                  "Oil change ........ $49.00", "Total due: $79.00")
    result = classifier.classify(pages, similarity=None)
    assert result.document_type == "UNRECOGNIZED"
    assert result.signals[0].startswith("no health content")
    assert result.runner_up == "ITEMIZED_BILL"


def test_health_document_with_the_same_layout_keeps_its_rule_type():
    pages = _page("Invoice", "Member number: SYN-M-000002", "Service date: 2026-11-18",
                  "Office visit ........ $150.00", "Total due: $150.00")
    assert classifier.classify(pages, similarity=None).document_type == "ITEMIZED_BILL"


def test_classifier_version_is_bumped():
    assert classifier.CLASSIFIER_VERSION == "3.3"
