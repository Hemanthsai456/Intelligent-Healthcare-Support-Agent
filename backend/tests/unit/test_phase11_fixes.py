"""IHSA 2.0 Phase 11 (evaluation round 3): the rules behind the fixes for the failures found on final_v2.

Own claims asked about without "my", a doctor named by specialty, a service the documents do not cover, two
wording rules that rewrote the wrong questions, "how many" and deadline questions answered by the sentence that
states the number, follow-up questions, PDF line wraps, and document labels worded differently. Each rule is
also checked against inputs it must leave alone. The texts here are written for the tests; none is copied from
the held-out set final_v3."""

import pytest

from app.documents.classifier import classify
from app.documents.extraction import PageText
from app.documents.fields import extract_fields
from app.rag import services
from app.rag.generation import _HEADING, _WRAPPED_LINE, count_match, counts_asked
from app.rag.intent import Route, is_claim_lookup, route
from app.rag.wording import plain_words

CODES = {"SYN-PROC-MRI-LUMBAR", "SYN-PROC-PT-EXTENDED", "SYN-PROC-CARDIAC-CABG"}


def _route(question: str) -> Route:
    return route(plain_words(question), has_history=False)[1]


def _pages(*lines: str) -> list[PageText]:
    return [PageText(1, "\n".join(lines), "TEXT_LAYER", "OK")]


def _fields(doc_type: str, *lines: str) -> dict[str, str | None]:
    return {f.field_name: f.normalized_value for f in extract_fields(doc_type, _pages(*lines), CODES, 0.6)}


# --- own claims without "my" -------------------------------------------------------------------------------


@pytest.mark.parametrize("question", [
    "Do I have any claims that were turned down?",
    "Are there any claims still pending?",
    "Any claims waiting on information?",
    "Did I have any claims paid in June?",
])
def test_own_claims_without_my_are_claim_lookups(question):
    assert is_claim_lookup(question)
    assert _route(question) is Route.CLAIM_TOOL


@pytest.mark.parametrize("question", [
    "Are claims denied if they arrive after 90 days?",
    "Are there claims that usually get denied?",
    "Do I have to appeal a denied claim within a deadline?",
    "Are there any claims forms I need?",
])
def test_rule_questions_about_claims_stay_document_questions(question):
    assert not is_claim_lookup(question)


# --- a doctor named by specialty ---------------------------------------------------------------------------


@pytest.mark.parametrize("question", [
    "What's my copay to see a cardiologist or another specialist in network?",
    "How much does a neurologist visit cost?",
    "What do I pay for a podiatrist?",
])
def test_a_doctor_named_by_specialty_is_a_specialist_visit(question):
    assert _route(question) is Route.BENEFIT_COST


def test_a_conditional_cost_question_is_still_not_simple():
    assert _route("What's my copay to see a cardiologist out of network after I meet my deductible?") \
        is not Route.BENEFIT_COST


# --- a service the documents do not cover ------------------------------------------------------------------

ER = "An emergency room visit has a $150 copay, in or out of network. The copay is waived if the member is admitted."


def test_a_named_service_missing_from_the_passages_is_reported():
    assert services.uncovered_services("What's the copay at an urgent care center?", [ER]) == ["urgent care"]
    assert services.uncovered_services("Is a walk-in clinic covered?", [ER]) == ["urgent care"]
    assert services.uncovered_services("Does my plan pay for dental cleanings?", [ER]) == ["dental"]


def test_a_service_the_passages_mention_is_not_reported():
    assert services.uncovered_services("What's the emergency room copay?", [ER]) == []
    assert services.uncovered_services("Is urgent care covered?", ["Urgent care visits have a $50 copay."]) == []


@pytest.mark.parametrize("question", [
    "How many physical therapy visits do I get?",
    "What is my specialist copay?",
    "Does an MRI need prior authorization?",
])
def test_questions_naming_no_listed_service_are_left_alone(question):
    assert services.named_services(question) == []


# --- wording rules that rewrote the wrong questions --------------------------------------------------------


def test_calling_support_is_not_always_a_question_about_the_hours():
    assert plain_words("Can I get an interpreter when I call member support?") == \
        "Can I get an interpreter when I call member support?"
    assert "member support line hours" in plain_words("When can I call member support?")
    assert "member support line hours" in plain_words("What is the phone number for support?")


def test_a_provider_submitting_a_claim_is_not_a_member_reimbursement():
    question = "What's the deadline for an in-network provider to submit a claim?"
    assert "reimbursement" not in plain_words(question)
    assert "reimbursement" in plain_words("How do I file a claim?")


def test_video_visit_is_the_documents_virtual_visit():
    assert "virtual visit" in plain_words("How do I start a video visit?")


# --- "how many" and deadline questions ---------------------------------------------------------------------


def test_counted_words_and_time_questions():
    assert counts_asked("How many physical therapy visits do I get per plan year?") == \
        (["physical", "therapy", "visit"], False)
    assert counts_asked("How many business days before the service date?") == (["business", "day"], False)
    assert counts_asked("What is the deadline for a provider to submit a claim?") == ([], True)
    assert counts_asked("What is my copay?") == ([], False)


def test_the_sentence_with_more_of_the_counted_words_matches_better():
    counted, _ = counts_asked("How many business days before the service date should it be sent?")
    assert count_match("Requests should be submitted at least 7 business days before the date.", counted, False) == 2
    assert count_match("A referral dated within 30 days before the request date.", counted, False) == 1
    assert count_match("Requests can be marked as expedited.", counted, False) == 0


def test_a_count_of_something_else_does_not_match():
    counted, _ = counts_asked("How many visits are allowed?")
    assert count_match("Coverage is limited to 20 visits per plan year.", counted, False) == 1
    assert count_match("Visits beyond the 20-visit limit require prior authorization.", counted, False) == 1
    assert count_match("Physical therapy has a $25 copay per in-network visit.", counted, False) == 0


def test_a_time_question_matches_a_stated_duration():
    assert count_match("Claims must be submitted within 90 days of the service date.", [], True) == 1
    assert count_match("Claims are submitted through the portal.", [], True) == 0


def test_headings_and_wrapped_lines():
    assert _HEADING.fullmatch("Claim submission deadline")
    assert not _HEADING.fullmatch("Claims are denied after 90 days.")
    assert not _HEADING.fullmatch("Coverage is limited to 20 visits")
    assert _WRAPPED_LINE.sub(" ", "Claims received after\n90 days are denied.") == \
        "Claims received after 90 days are denied."
    assert _WRAPPED_LINE.sub(" ", "Deadline\nIn-network providers must") == "Deadline\nIn-network providers must"
    assert _WRAPPED_LINE.sub(" ", "First sentence.\nsecond") == "First sentence.\nsecond"


# --- document labels worded differently --------------------------------------------------------------------


def test_a_heading_that_is_just_referral_is_a_referral():
    pages = _pages("Referral", "Member number: SYN-M-000002", "Referring cardiologist: Dr. Ravi Shah",
                   "Referral date: 2026-11-02", "Reason for referral: Evaluation for valve surgery")
    assert classify(pages).document_type == "REFERRAL_LETTER"
    fields = _fields("REFERRAL_LETTER", *pages[0].text.splitlines())
    assert fields["referring_provider_name"] == "Dr. Ravi Shah"
    assert fields["referred_service"] == "Evaluation for valve surgery"


def test_referral_in_a_sentence_is_not_a_referral_title():
    pages = _pages("Prior Authorization Request", "Notes: a referral is attached",
                   "Procedure code: SYN-PROC-MRI-LUMBAR")
    assert classify(pages).document_type == "PA_REQUEST_FORM"


def test_a_clinical_summary_is_a_clinical_note():
    pages = _pages("Clinical Summary", "Member number: SYN-M-000001", "Visit date: 2026-10-30",
                   "Clinician: Dr. Mei Tan (synthetic)", "Summary: Stable (synthetic).")
    assert classify(pages).document_type == "CLINICAL_NOTE_SUMMARY"
    fields = _fields("CLINICAL_NOTE_SUMMARY", *pages[0].text.splitlines())
    assert fields["note_date"] == "2026-10-30"
    assert fields["author_name"] == "Dr. Mei Tan (synthetic)"


def test_request_form_fields_under_other_labels():
    fields = _fields(
        "PA_REQUEST_FORM", "Prior Authorization Request", "Member #: SYN-M-000003",
        "Procedure code: SYN-PROC-MRI-LUMBAR", "Exam requested: MRI of the lumbar spine",
        "Planned date of service: 2027-02-01", "Requesting physician: Dr. Ivan Cole", "Physician NPI: 1234567890",
        "Duration of medical management: 3 months", "Clinical justification: Ongoing pain (synthetic).",
        "Submitted on: 2026-12-01",
    )
    assert fields["procedure_description"] == "MRI of the lumbar spine"
    assert fields["requested_service_date"] == "2027-02-01"
    assert fields["ordering_provider_name"] == "Dr. Ivan Cole"
    assert fields["ordering_provider_npi"] == "1234567890"
    assert fields["conservative_therapy_duration"] == "3 months"
    assert fields["supporting_rationale"] == "Ongoing pain (synthetic)."
    assert fields["request_date"] == "2026-12-01"


def test_a_date_line_for_another_field_is_not_taken():
    fields = _fields("PA_REQUEST_FORM", "Prior Authorization Request", "Member number: SYN-M-000003",
                     "Requested service date: 2027-02-01")
    assert fields["requested_service_date"] == "2027-02-01"
    assert fields["request_date"] is None  # "Requested service date" is not the request date


def test_a_name_is_not_taken_as_a_service_and_a_service_not_as_a_name():
    fields = _fields("REFERRAL_LETTER", "Referral Letter", "Member number: SYN-M-000001",
                     "Referred by: Dr. Ana Wu", "Referring office: Lumbar Spine Clinic of the North")
    assert fields["referred_service"] is None
    # The office is never taken as a name. Since Phase 14 the only name on the page, "Referred by: Dr. Ana Wu",
    # is found by elimination (engine VALUE_SHAPE), which is the referring provider.
    assert fields["referring_provider_name"] == "Dr. Ana Wu"


def test_other_document_types_under_other_labels():
    lab = _fields("LAB_REPORT", "Lab Report", "Member number: SYN-M-000001", "Ordering physician: Dr. Lee Park")
    assert lab["ordering_provider_name"] == "Dr. Lee Park"
    rx = _fields("PRESCRIPTION", "Prescription", "Member number: SYN-M-000001", "Prescribing physician: Dr. Lee Park")
    assert rx["prescriber_name"] == "Dr. Lee Park"
    stay = _fields("DISCHARGE_SUMMARY", "Discharge Summary", "Member number: SYN-M-000001",
                   "Date admitted: 2026-09-20", "Date discharged: 2026-09-23")
    assert (stay["admission_date"], stay["discharge_date"]) == ("2026-09-20", "2026-09-23")
