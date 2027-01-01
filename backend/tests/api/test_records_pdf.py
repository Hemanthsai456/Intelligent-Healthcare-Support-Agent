"""A member's records as a PDF: readable, complete for them, and nobody else's."""

from datetime import UTC, datetime, timedelta

import pymupdf
import pytest

from app.documents import denial
from app.documents.extraction import OK, PageText, normalize
from app.services.records_pdf_service import _BODY, _render
from tests.api.test_claim_changes import OWN, bill, sent  # noqa: F401 - fixtures
from tests.api.test_claim_operations import (  # noqa: F401 - fixtures
    PROCESSOR,
    _decide,
    _started,
    payload,
    people,
    submitted,
)
from tests.api.test_prior_authorizations import upload  # noqa: F401 - fixture
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres
URL = "/api/v1/claims/records.pdf"
_days = iter(range(1, 50))


@pytest.fixture
def requested(client, auth, people, upload):  # noqa: F811
    response = client.post("/api/v1/provider/authorizations", headers=auth(PROVIDER_A), json={
        "member_number": people["number"],
        "service_date": (datetime.now(UTC).date() + timedelta(next(_days))).isoformat(),
        "service_name": "MRI (outpatient)", "justification": "Six weeks of therapy without improvement.",
        "document_ids": [upload()]})
    assert response.status_code == 201, response.text
    return response.json()


def text_of(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    with pymupdf.open(stream=response.content, filetype="pdf") as doc:
        return " ".join(" ".join(page.get_text() for page in doc).split())


def test_it_holds_every_claim_with_its_amounts_and_messages(client, auth, people, submitted, sent):  # noqa: F811
    me = auth(people["member"])
    waiting = _decide(client, auth, _started(client, auth, submitted), "REQUEST_INFORMATION", reason_code="PI-01",
                      message="Please send the itemized bill.").json()
    answered = client.post(f"/api/v1/provider/claims/{waiting['claim_number']}/information", headers=auth(PROVIDER_A),
                           json={"version": waiting["version"], "message": "Private note to the insurer.",
                                 "document_ids": []}).json()
    paid = _decide(client, auth, answered, "PAY", allowed_amount="120.00", member_responsibility="20.00")
    assert paid.status_code == 200, paid.text
    response = client.get(URL, headers=me)
    text = text_of(response)
    assert f'filename="my-records-{people["number"]}.pdf"' in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]
    for claim in client.get("/api/v1/claims", headers=me).json()["items"]:
        assert f"Claim {claim['claim_number']}" in text
    for expected in ("The plan paid $100.00", "Your share $20.00", "Please send the itemized bill.",
                     "Insurer paid the claim", "You submitted the claim", "Dr. Example"):
        assert expected in text
    assert "Private note" not in text  # what the clinic writes to the insurer
    assert latest_audit("RECORDS_DOWNLOADED", people["number"]).actor_role == "MEMBER"


def test_an_appeal_is_included_with_the_members_reason(client, auth, people, submitted):  # noqa: F811
    _decide(client, auth, _started(client, auth, submitted), "DENY", reason_code="DN-01",
            message="Not covered by the plan.")
    me = auth(people["member"])
    filed = client.post("/api/v1/appeals", headers=me, json={
        "claim_number": submitted["claim_number"], "reason": "The plan lists this service.", "document_ids": []})
    assert filed.status_code == 201, filed.text
    text = text_of(client.get(URL, headers=me))
    assert f"Appeal {filed.json()['appeal_number']}" in text and "Your reason: The plan lists this service." in text


def test_typed_text_stays_text(client, auth, people, bill):  # noqa: F811
    name = "<h1>Dr. & Co</h1><img src='file:///etc/passwd'>"
    created = client.post(OWN, headers=auth(people["member"]), json={**bill, "care_provider_name": name})
    assert created.status_code == 201, created.text
    assert "<h1>Dr. & Co</h1><img" in text_of(client.get(URL, headers=auth(people["member"])))


def test_only_the_member_gets_it_and_only_their_own(client, auth, people, submitted, sent):  # noqa: F811
    other = text_of(client.get(URL, headers=auth(MEMBER_A)))
    assert submitted["claim_number"] not in other and sent["claim_number"] not in other
    for who in (PROVIDER_A, PROCESSOR, AGENT_A, ADMIN_A):
        assert client.get(URL, headers=auth(who)).status_code == 403
    assert client.get(URL).status_code == 401
    assert_error(client.get(f"{URL}?utc_offset=9999", headers=auth(MEMBER_A)), 422, "VALIDATION_ERROR")


def test_one_claim_by_itself_with_its_appeal(client, auth, people, submitted, sent):  # noqa: F811
    _decide(client, auth, _started(client, auth, submitted), "DENY", reason_code="DN-02",
            message="Nobody approved this scan.")
    me, number = auth(people["member"]), submitted["claim_number"]
    filed = client.post("/api/v1/appeals", headers=me, json={
        "claim_number": number, "reason": "My doctor asked for it.", "document_ids": []})
    assert filed.status_code == 201, filed.text
    response = client.get(f"/api/v1/claims/{number}/record.pdf", headers=me)
    text = text_of(response)
    assert f'filename="denial-notice-{number}.pdf"' in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]
    for expected in (f"Claim {number}", "Denied", "Nobody approved this scan.", "Your reason: My doctor asked for it.",
                     f"Member number {people['number']}"):
        assert expected in text
    assert sent["claim_number"] not in text
    assert latest_audit("RECORDS_DOWNLOADED", number).actor_role == "MEMBER"


def test_a_denied_claims_pdf_is_a_notice_that_denial_help_can_read(client, auth, people, submitted):  # noqa: F811
    _decide(client, auth, _started(client, auth, submitted), "DENY", reason_code="DN-02",
            message="Nobody approved this scan.")
    me, number = auth(people["member"]), submitted["claim_number"]
    response = client.get(f"/api/v1/claims/{number}/record.pdf", headers=me)
    name, content = response.headers["content-disposition"], response.content
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        pages = [PageText(n, normalize(page.get_text("text")), "TEXT_LAYER", OK) for n, page in enumerate(doc, 1)]
    found = denial.detect(pages)
    assert (found.status, found.notice_type) == (denial.DETECTED, "CLAIM_DENIAL_NOTICE")
    statements = denial.find_statements(pages)
    assert name == f'attachment; filename="denial-notice-{number}.pdf"'
    assert [(s.text, s.code) for s in statements if s.kind == denial.REASON] == [
        ("Prior authorization was not on file.", "DN-02")]
    appeal = [s.text for s in statements if s.kind == denial.APPEAL_INSTRUCTION]
    assert len(appeal) == 1 and appeal[0].endswith("so ask the plan.")
    everything = text_of(client.get(URL, headers=me))  # all records together stay a record, not a notice
    assert "Notice of Claim Denial" not in everything and "The insurer's note" in everything


def test_one_prior_authorization_by_itself(client, auth, people, requested):  # noqa: F811
    number = requested["auth_number"]
    response = client.get(f"/api/v1/my-authorizations/{number}/record.pdf", headers=auth(people["member"]))
    text = text_of(response)
    assert f'filename="{number}.pdf"' in response.headers["content-disposition"]
    assert f"Prior authorization {number}" in text and requested["service_name"] in text
    assert requested["justification"] not in text  # what the clinic writes to the insurer


def test_one_record_is_only_for_its_own_member(client, auth, people, submitted, requested):  # noqa: F811
    for url, number in ((f"/api/v1/claims/{submitted['claim_number']}/record.pdf", submitted["claim_number"]),
                        (f"/api/v1/my-authorizations/{requested['auth_number']}/record.pdf", requested["auth_number"])):
        assert_error(client.get(url, headers=auth(MEMBER_A)), 404, "RESOURCE_NOT_FOUND")
        assert latest_audit("ACCESS_DENIED", number).actor_role == "MEMBER"
        for who in (PROVIDER_A, PROCESSOR, AGENT_A, ADMIN_A):
            assert client.get(url, headers=auth(who)).status_code == 403
        assert client.get(url).status_code == 401


def test_the_clinic_and_the_insurer_get_a_claim_as_a_pdf(client, auth, people, submitted):  # noqa: F811
    number = submitted["claim_number"]
    waiting = _decide(client, auth, _started(client, auth, submitted), "REQUEST_INFORMATION", reason_code="PI-01",
                      message="Please send the itemized bill.").json()
    answered = client.post(f"/api/v1/provider/claims/{number}/information", headers=auth(PROVIDER_A), json={
        "version": waiting["version"], "message": "Here is the <b>bill</b>.", "document_ids": []}).json()
    paid = _decide(client, auth, answered, "PAY", allowed_amount="120.00", member_responsibility="20.00")
    assert paid.status_code == 200, paid.text
    for who, base in ((PROVIDER_A, "provider/claims"), (PROCESSOR, "claim-processing")):
        response = client.get(f"/api/v1/{base}/{number}/record.pdf", headers=auth(who))
        text = text_of(response)
        assert f'filename="{number}.pdf"' in response.headers["content-disposition"]
        for expected in (f"Claim {number}", people["number"], "Paid", "The plan paid $100.00", "Member's share $20.00",
                         "Provider submitted the claim", "Please send the itemized bill.", "Here is the <b>bill</b>."):
            assert expected in text, (who, expected)
        assert "Your clinic" not in text
        assert latest_audit("RECORDS_DOWNLOADED", number).actor_role == ("PROVIDER" if who == PROVIDER_A
                                                                         else "CLAIMS_PROCESSOR")


def test_the_clinic_and_the_insurer_get_a_request_as_a_pdf(client, auth, people, requested):  # noqa: F811
    number = requested["auth_number"]
    for who, base in ((PROVIDER_A, "provider/authorizations"), (PROCESSOR, "authorization-reviews")):
        text = text_of(client.get(f"/api/v1/{base}/{number}/record.pdf", headers=auth(who)))
        for expected in (f"Prior authorization {number}", people["number"], requested["justification"],
                         requested["documents"][0]["original_filename"], "Provider sent the request"):
            assert expected in text, (who, expected)


def test_a_staff_pdf_follows_the_rules_of_its_page(client, auth, people, submitted, requested):  # noqa: F811
    for clinic, insurer, number in (
            ("provider/claims", "claim-processing", submitted["claim_number"]),
            ("provider/authorizations", "authorization-reviews", requested["auth_number"])):
        own, queue = (f"/api/v1/{base}/{number}/record.pdf" for base in (clinic, insurer))
        assert_error(client.get(own, headers=auth(people["other_provider"])), 404, "RESOURCE_NOT_FOUND")
        for url, others in ((own, (PROCESSOR, people["member"], AGENT_A, ADMIN_A)),
                            (queue, (PROVIDER_A, people["member"], AGENT_A, ADMIN_A))):
            for who in others:
                assert client.get(url, headers=auth(who)).status_code == 403
            assert client.get(url).status_code == 401


@pytest.mark.parametrize("steps", [12, 70])
def test_nothing_is_lost_wherever_a_page_ends(steps):
    """Every line is on a page exactly once and inside it, for a claim that fits on a page and for a longer one."""
    table = "".join(f'<tr><td class="name">k{i}.</td><td>v{i}.</td></tr>' for i in range(11))
    block = [f"<h3>Claim</h3><table>{table}</table><p><b>What happened</b></p>",
             *(f'<p class="step">s{i}.<br/>Message: m{i}.</p>' for i in range(steps))]
    expected = sorted([f"{kind}{i}." for kind in "kv" for i in range(11)]
                      + [f"{kind}{i}." for kind in "sm" for i in range(steps)] + ["AFTER."])
    for lines in range(52):
        content = _render([[f"<p>{'x<br/>' * lines}</p>"], block, ["<p>AFTER.</p>"]], "Title", "Footer")
        with pymupdf.open(stream=content, filetype="pdf") as doc:
            found = [(page.number, w) for page in doc for w in page.get_text("words") if w[4] in expected]
        assert sorted(w[4] for _, w in found) == expected, lines
        assert max(w[3] for _, w in found) <= _BODY.y1 + 2, lines
        if steps == 12:  # kept together
            assert len({number for number, w in found if w[4] != "AFTER."}) == 1, lines
