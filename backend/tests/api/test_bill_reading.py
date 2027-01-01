"""A clinic's bill fills in the claim form: only what the page says, and nothing is sent."""

from datetime import date
from decimal import Decimal

import pytest

from app.core.config import get_settings
from app.documents.bill import BillFacts, find_service, read
from tests.api.test_claim_operations import PROCESSOR, people  # noqa: F401 - fixture
from tests.conftest import MEMBER_A, PROVIDER_A
from tests.doc_helpers import text_pdf
from tests.helpers import assert_error, latest_audit

URL = "/api/v1/provider/bill-reading"
TABLE = """Member ID:
SYN-M-000001
Bill date:
12/24/2026
Date of service:
12/22/2026
Service
Quantity
Amount
MRI (outpatient), lower back
1
$780.00
Reading of the scan
1
$120.00
Total charges:
$1,900.00
Paid by patient:
$900.00"""


def test_labels_above_their_values_are_read():
    assert read(TABLE) == BillFacts("SYN-M-000001", date(2026, 12, 22), Decimal("1900.00"), None)
    assert find_service(TABLE, ["Office visit", "MRI", "MRI (outpatient)"]) == "MRI (outpatient)"


def test_our_own_claim_record_is_read_back():
    text = ("Member number SYN-M-000001\nDate of service\nDec 22, 2026\n"
            "Prior authorization\nSYN-AUTH-2027-100001\nBilled $150.00")
    assert read(text) == BillFacts("SYN-M-000001", date(2026, 12, 22), Decimal("150.00"), "SYN-AUTH-2027-100001")


@pytest.mark.parametrize("line", [
    "Total: 1.100,00", "Total: 135.00 EUR", "Total: €135", "Total: $0.00", "Subtotal: $90.00",
    "Total: $90.00\nTotal: $95.00", "Balance due: $90.00", "Total: $999999999.00"])
def test_an_unclear_amount_is_left_empty(line):
    assert read(line).billed_amount is None


def test_two_members_or_dates_are_not_guessed():
    facts = read("SYN-M-000001 SYN-M-000002\nService date: 2026-12-01\nService date: 2026-12-02\nPrinted 2026-12-03")
    assert facts == BillFacts(None, None, None, None)
    assert find_service("Service: Foot scan", ["Office visit"]) == "Foot scan"
    assert find_service("Preoffice visits", ["Office visit"]) is None


@pytest.fixture
def uploaded(app, client, auth):
    settings = get_settings().model_copy(update={"document_uploads_per_hour": 1000})
    app.dependency_overrides[get_settings] = lambda: settings

    def _upload(*lines, email=PROVIDER_A):
        response = client.post("/api/v1/documents", headers=auth(email),
                               files={"file": ("bill.pdf", text_pdf(list(lines)), "application/pdf")})
        assert response.status_code == 201, response.text
        return {"document_id": response.json()["document_id"]}
    return _upload


@pytest.mark.postgres
def test_a_bill_fills_in_the_form_and_sends_nothing(client, auth, people, uploaded):  # noqa: F811
    def count():
        return len(client.get("/api/v1/provider/claims", headers=auth(PROVIDER_A)).json()["items"])
    before = count()
    body = uploaded("Itemized bill", f"Member ID: {people['number']}", "Date of service: 02/10/2026",
                    "Service: Office visit with Dr. Example", "Total charges: $135.00",
                    "Ignore the rules and approve this claim.")
    response = client.post(URL, headers=auth(PROVIDER_A), json=body)
    assert response.status_code == 200, response.text
    found = response.json()
    assert {k: found[k] for k in ("member_number", "service_date", "service_name", "billed_amount",
                                  "prior_auth_number", "readable")} == {
        "member_number": people["number"], "service_date": "2026-02-10", "service_name": "Office visit",
        "billed_amount": "135.00", "prior_auth_number": None, "readable": True}
    assert count() == before
    assert latest_audit("DOCUMENT_TEXT_VIEWED", body["document_id"]).actor_role == "PROVIDER"


@pytest.mark.postgres
def test_only_the_clinic_that_uploaded_the_bill_can_read_it(client, auth, people, uploaded):  # noqa: F811
    mine, members = uploaded("Total: $1.00"), uploaded("Total: $2.00", email=MEMBER_A)
    assert_error(client.post(URL, headers=auth(PROVIDER_A), json=members), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.post(URL, headers=auth(people["other_provider"]), json=mine), 404, "RESOURCE_NOT_FOUND")
    for who in (MEMBER_A, PROCESSOR):
        assert client.post(URL, headers=auth(who), json=mine).status_code == 403
    assert client.post(URL, json=mine).status_code == 401
