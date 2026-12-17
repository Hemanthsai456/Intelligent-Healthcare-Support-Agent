"""IHSA 2.0 Phase 8: the rules behind the fixes for the failures the Phase 7 benchmark found.

Claims picked by status or visit date, a request for a person that also names a claim, decision predictions and
provider payment rates, procedure names in everyday words, conflicts about another kind of service, and a
therapy duration under an unfamiliar label. Each rule is also checked against questions it must leave alone."""

from datetime import date

import pytest

from app.documents.extraction import PageText
from app.documents.fields import extract_fields
from app.rag import claim_query
from app.rag.evidence import conflict_applies, qualifiers
from app.rag.intent import Route, is_claim_lookup, route, wants_person
from app.rag.wording import plain_words
from app.services.requirements_service import _alias_in, procedure_words

LABELS = {"PROCESSED_DENIED": "Processed – denied", "PROCESSED_PAID": "Processed – paid"}


def _route(question: str, history: bool = False) -> Route:
    return route(plain_words(question), has_history=history)[1]


# --- claims by status or date -----------------------------------------------------------------------------


@pytest.mark.parametrize(("question", "expected"), [
    ("Which of my claims got denied?", claim_query.ClaimFilter(statuses=frozenset({"PROCESSED_DENIED"}))),
    ("Do I have any claims that weren't paid?", claim_query.ClaimFilter(statuses=frozenset({"PROCESSED_DENIED"}))),
    ("Show my pending claims", claim_query.ClaimFilter(statuses=frozenset({"PENDING_INFORMATION"}))),
    ("Did the claim for my May 9 visit get paid?", claim_query.ClaimFilter(month=5, day=9)),
    ("the claim for my visit on 9th of May", claim_query.ClaimFilter(month=5, day=9)),
    ("claim for 2026-07-21", claim_query.ClaimFilter(month=7, day=21, year=2026)),
    ("claim for 03/18/2026", claim_query.ClaimFilter(month=3, day=18, year=2026)),
    ("Has my June claim been paid?", claim_query.ClaimFilter(month=6)),
    ("What about my claim from October?", claim_query.ClaimFilter(month=10)),
])
def test_claim_filter_is_read_from_the_question(question, expected):
    assert claim_query.parse(question) == expected


@pytest.mark.parametrize("question", [
    "Was my claim paid?",              # no date and not asking which claims: the ordinary claim route lists them
    "I may need to send a claim",       # "may" the verb is not a month
    "How long do I have to appeal?",
])
def test_no_claim_filter(question):
    assert claim_query.parse(question) is None


def test_a_date_selects_the_claim_and_status_words_do_not_filter():
    # "Did it get paid?" is what the caller wants to know about that claim, not a filter that hides a denial.
    wanted = claim_query.parse("Did the claim for my April 2 visit get paid?")
    assert wanted is not None and not wanted.statuses
    assert wanted.matches({"service_date": "2026-04-02", "status": "PROCESSED_DENIED"})
    assert not wanted.matches({"service_date": "2026-05-09", "status": "PROCESSED_PAID"})
    assert wanted.matches({"service_date": date(2026, 4, 2), "status": "RECEIVED"})


def test_filter_descriptions():
    assert claim_query.ClaimFilter(month=5, day=9).describe(LABELS) == "for a visit on May 9"
    assert claim_query.ClaimFilter(month=6).describe(LABELS) == "for a visit in June"
    assert (claim_query.ClaimFilter(statuses=frozenset({"PROCESSED_DENIED"})).describe(LABELS)
            == "with the status Processed – denied")


@pytest.mark.parametrize("question", [
    "Which of my claims got denied, and what was the reason?",
    "Did the claim for my May 9 visit get paid?",
    "Has my June claim been paid?",
    "Are any of my claims pending?",
])
def test_claim_questions_route_to_the_claim_tool(question):
    assert is_claim_lookup(plain_words(question))
    assert _route(question) is Route.CLAIM_TOOL


@pytest.mark.parametrize("question", [
    "What happens if my claim is denied?",
    "How long do I have to appeal my denied claim?",
    "Can I appeal my denied claim?",
    "What does pending information mean on my claim?",
])
def test_claim_process_questions_stay_knowledge_questions(question):
    assert _route(question) is not Route.CLAIM_TOOL


# --- asking for a person ----------------------------------------------------------------------------------


@pytest.mark.parametrize("question", [
    "I'd like a person to look at claim SYN-CLM-2026-000101 please.",
    "Please have a support agent contact me about my claim.",
    "Can a real person review my claim?",
    "I need someone from your team to check this.",
    "I want to talk to a human",
])
def test_requests_for_a_person(question):
    assert wants_person(question)
    assert _route(question) is Route.CASE_CREATE


@pytest.mark.parametrize("question", [
    "Does an agent review the supporting rationale?",
    "Who reviews a prior authorization request?",
    "What is the status of claim SYN-CLM-2026-000101?",
    "How soon will someone from support contact me after I open a case?",
])
def test_not_requests_for_a_person(question):
    assert not wants_person(question)


# --- predictions and data the documents don't have --------------------------------------------------------


@pytest.mark.parametrize("question", [
    "Will my MRI authorization be approved?",
    "Is it going to be denied?",
    "What are the chances my request gets approved?",
])
def test_decision_predictions_are_declined(question):
    assert _route(question) is Route.ACCOUNT_LOOKUP_UNAVAILABLE


def test_process_question_about_denial_is_not_a_prediction():
    assert _route("What happens if my claim will be denied?") is not Route.ACCOUNT_LOOKUP_UNAVAILABLE


@pytest.mark.parametrize("question", [
    "What is the payment rate for a lumbar MRI?",
    "Where can I find the fee schedule?",
    "How much does the plan pay the provider for an office visit?",
    "Does the plan reimburse our clinic for physical therapy?",
])
def test_provider_payment_rates_are_not_in_the_documents(question):
    assert _route(question) is Route.NOT_IN_DOCUMENTS


@pytest.mark.parametrize("question", [
    "How much do I pay for an MRI?",
    "Will my plan pay anything for an out-of-network MRI?",
])
def test_member_cost_questions_are_not_provider_rates(question):
    assert _route(question) is not Route.NOT_IN_DOCUMENTS


# --- wording -----------------------------------------------------------------------------------------------


def test_network_wording():
    assert "out-of-network" in plain_words("If I see a doctor outside the network, what's my share?")
    assert "coinsurance" in plain_words("If I see a doctor outside the network, what's my share?")
    assert "out-of-network" in plain_words("a doctor who is not in my network")
    assert "in-network" in plain_words("a doctor within my network")


# --- procedures in everyday words --------------------------------------------------------------------------

PT = [
    "extended physical therapy", "additional physical therapy", "extra pt visits", "physical therapy beyond the limit",
]
MRI = ["lumbar mri", "back mri", "spine mri"]
CABG = ["heart bypass", "bypass surgery", "cabg"]


def _matches(text: str) -> list[str]:
    words = procedure_words(text)
    return [name for name, aliases in (("PT", PT), ("MRI", MRI), ("CABG", CABG))
            if any(_alias_in(procedure_words(a), words) for a in aliases)]


@pytest.mark.parametrize(("text", "expected"), [
    ("What do I need to submit for extra physical therapy visits beyond the limit?", ["PT"]),
    ("more PT sessions", ["PT"]),
    ("MRI of the lumbar spine without contrast", ["MRI"]),
    ("lower back MRI", ["MRI"]),
    ("It's for the heart bypass surgery.", ["CABG"]),
    ("Coronary artery bypass graft", ["CABG"]),
    ("How much is a physical therapy visit?", []),
    ("What does the form need?", []),
])
def test_procedure_aliases_in_everyday_words(text, expected):
    assert _matches(text) == expected


# --- conflicts about another kind of service ---------------------------------------------------------------

VIRTUAL_A = "Virtual primary care visits through the synthetic telehealth service have a $0 copay."
VIRTUAL_B = "Virtual primary care visits through the synthetic telehealth service have a $15 copay."


def test_conflict_about_virtual_visits_does_not_apply_to_an_office_visit_question():
    assert qualifiers(VIRTUAL_A) == {"virtual"}
    assert not conflict_applies("How much is a primary care office visit?", VIRTUAL_A, VIRTUAL_B)
    assert conflict_applies("How much will a telehealth visit cost me?", VIRTUAL_A, VIRTUAL_B)
    # Sentences that name no kind of service still count as a conflict.
    assert conflict_applies("What is the copay?", "The copay is $20.", "The copay is $25.")


# --- therapy duration under an unfamiliar label -----------------------------------------------------------


def _duration(lines: list[str]):
    pages = [PageText(1, "\n".join(["Prior Authorization Request", "Member number: SYN-M-000001", *lines]),
                      "TEXT_LAYER", "OK")]
    fields = extract_fields("PA_REQUEST_FORM", pages, {"SYN-PROC-CARDIAC-CABG"}, 0.6)
    return next(f for f in fields if f.field_name == "conservative_therapy_duration")


def test_therapy_duration_found_by_keyword_label():
    f = _duration(["Medical therapy tried: 5 months of optimized medication"])
    assert f.normalized_value == "5 months" and f.validation_status == "VALID"
    assert f.engine == "PATTERN_RULE" and f.field_confidence is not None and f.field_confidence < 0.95


def test_listed_label_still_wins_and_non_durations_are_ignored():
    assert _duration(["Conservative therapy: 8 weeks"]).engine == "LABEL_RULE"
    assert _duration(["Physical therapy visits: 12"]).validation_status == "ABSENT"
    assert _duration(["Treatment plan: continue exercises"]).validation_status == "ABSENT"
