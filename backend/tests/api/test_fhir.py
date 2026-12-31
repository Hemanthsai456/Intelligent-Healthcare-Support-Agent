"""FHIR R4: what is sent out is valid and complete for the reader only, and what comes in is checked like the form."""

import copy
from importlib import import_module

import pytest
from sqlalchemy import func, select

from app.models import Claim, Organization, User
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
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, MEMBER_B, PROVIDER_A
from tests.helpers import latest_audit

pytestmark = pytest.mark.postgres
FHIR = "/api/v1/fhir"


def valid(resource):
    """Checked with the published FHIR models (R4B, whose definitions of these resources are those of R4)."""
    kind = resource["resourceType"]
    import_module(f"fhir.resources.R4B.{kind.lower()}").__getattribute__(kind).model_validate(resource)
    for entry in resource.get("entry", []) if kind == "Bundle" else []:
        valid(entry["resource"])
    return resource


def read(client, headers, path, status=200):
    response = client.get(f"{FHIR}/{path}", headers=headers)
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/fhir+json")
    return valid(response.json())


def kinds(bundle):
    return [e["resource"]["resourceType"] for e in bundle["entry"]]


@pytest.fixture
def clinic_id(db_session):
    return str(db_session.scalar(select(User.organization_id).where(User.email == PROVIDER_A)))


@pytest.fixture
def fhir_claim(payload, clinic_id):  # noqa: F811
    member = payload["member_number"]
    system = "http://terminology.hl7.org/CodeSystem"
    return {
        "resourceType": "Claim", "status": "active", "use": "claim", "created": payload["service_date"],
        "type": {"coding": [{"system": f"{system}/claim-type", "code": "professional"}]},
        "patient": {"reference": f"Patient/{member}"}, "provider": {"reference": f"Organization/{clinic_id}"},
        "priority": {"coding": [{"code": "normal"}]},
        "insurance": [{"sequence": 1, "focal": True, "coverage": {"reference": f"Coverage/{member}"}}],
        "item": [{"sequence": 1, "productOrService": {"text": payload["service_name"]},
                  "servicedDate": payload["service_date"], "net": {"value": 150.0, "currency": "USD"}}],
        "total": {"value": 150.0, "currency": "USD"}}


def _count(db_session):
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(Claim))


# --- reading ---

def test_the_server_says_what_it_can_do_and_needs_a_sign_in(client, app):
    response = client.get(f"{FHIR}/metadata")
    assert response.status_code == 200 and valid(response.json())["fhirVersion"] == "4.0.1"
    offered = {(r["type"], i["code"]) for r in response.json()["rest"][0]["resource"] for i in r["interaction"]}
    assert ("Claim", "create") in offered and ("ExplanationOfBenefit", "search-type") in offered
    refused = client.get(f"{FHIR}/Claim")
    assert refused.status_code == 401 and valid(refused.json())["issue"][0]["code"] == "login"


def test_a_paid_claim_is_the_same_in_all_three_resources(client, auth, people, submitted):  # noqa: F811
    number = submitted["claim_number"]
    _decide(client, auth, _started(client, auth, submitted), "PAY", allowed_amount="120.10",
            member_responsibility="20.05", message="Paid at the agreed rate.")
    me = auth(people["member"])
    claim = read(client, me, f"Claim/{number}")
    assert claim["total"] == {"value": 150.0, "currency": "USD"} and claim["use"] == "claim"
    assert claim["item"][0]["productOrService"] == {"text": "Office visit"}
    answer = read(client, me, f"ClaimResponse/{number}")
    assert answer["outcome"] == "complete" and answer["payment"]["amount"]["value"] == 100.05
    benefit = read(client, me, f"ExplanationOfBenefit/{number}")
    amounts = {t["category"]["coding"][0]["code"]: t["amount"]["value"] for t in benefit["total"]}
    assert amounts == {"submitted": 150.0, "eligible": 120.1, "benefit": 100.05, "memberliability": 20.05}
    assert latest_audit("FHIR_READ", number).actor_role == "MEMBER"


def test_an_open_claim_has_no_explanation_of_benefit(client, auth, people, submitted):  # noqa: F811
    me, number = auth(people["member"]), submitted["claim_number"]
    assert read(client, me, f"ClaimResponse/{number}")["outcome"] == "queued"
    assert read(client, me, f"ExplanationOfBenefit/{number}", 404)["issue"][0]["code"] == "not-found"


def test_everything_is_the_members_own_and_complete(client, auth, people, submitted, sent):  # noqa: F811
    me = auth(people["member"])
    bundle = read(client, me, f"Patient/{people['number']}/$everything")
    found = kinds(bundle)
    mine = client.get("/api/v1/claims", headers=me).json()["items"]
    assert found.count("Claim") == found.count("ClaimResponse") == len(mine) and bundle["total"] == len(found)
    assert found.count("Patient") == found.count("Coverage") == 1
    # Every reference inside the file leads to something in it.
    inside = {f"{e['resource']['resourceType']}/{e['resource']['id']}" for e in bundle["entry"]}

    def references(value):
        if isinstance(value, dict):
            yield from ([value["reference"]] if "reference" in value else [])
            value = list(value.values())
        if isinstance(value, list):
            for v in value:
                yield from references(v)
    assert set(references(bundle)) <= inside
    own = next(e["resource"] for e in bundle["entry"] if e["resource"]["id"] == sent["claim_number"]
               and e["resource"]["resourceType"] == "Claim")
    assert own["provider"] == {"display": "Dr. Example"} and own["payee"]["type"]["coding"][0]["code"] == "subscriber"


def test_nobody_reads_what_the_screens_hide(client, auth, people, submitted, sent):  # noqa: F811
    number, own_number, member = submitted["claim_number"], sent["claim_number"], people["number"]
    others = (MEMBER_A, MEMBER_B, people["other_provider"])
    for kind in ("Claim", "ClaimResponse"):
        for who in others:
            read(client, auth(who), f"{kind}/{number}", 404)
        read(client, auth(PROVIDER_A), f"{kind}/{own_number}", 404)  # the clinic never sees a member's own bill
        read(client, auth(PROCESSOR), f"{kind}/{own_number}")
    for who in others:
        for path in (f"Patient/{member}", f"Coverage/{member}"):
            read(client, auth(who), path, 404)
        assert read(client, auth(who), f"Claim?patient={member}")["total"] == 0
    assert read(client, auth(PROVIDER_A), f"Patient/{member}")["id"] == member  # it has sent a claim for them
    read(client, auth(MEMBER_A), f"Patient/{member}/$everything", 404)
    for who in (PROVIDER_A, PROCESSOR):
        read(client, auth(who), f"Patient/{member}/$everything", 403)
    for who in (AGENT_A, ADMIN_A):
        read(client, auth(who), f"Claim/{number}", 403)


def test_what_a_clinic_writes_to_the_insurer_is_left_out(client, auth, people, submitted):  # noqa: F811
    waiting = _decide(client, auth, _started(client, auth, submitted), "REQUEST_INFORMATION", reason_code="PI-01",
                      message="Please send the itemized bill.").json()
    client.post(f"/api/v1/provider/claims/{waiting['claim_number']}/information", headers=auth(PROVIDER_A),
                json={"version": waiting["version"], "message": "Private note to the insurer.", "document_ids": []})
    answer = read(client, auth(people["member"]), f"ClaimResponse/{waiting['claim_number']}")
    assert [n["text"] for n in answer["processNote"]] == ["Please send the itemized bill."]
    assert "Private note" not in str(answer)


def test_search_goes_through_pages_and_refuses_what_it_does_not_know(client, auth):
    headers = auth(PROCESSOR)
    seen, url, total = [], f"{FHIR}/Claim?_count=4&_revinclude=ClaimResponse:request", None
    while url:
        response = client.get(url, headers=headers)
        page = valid(response.json())
        total = page["total"]
        matches = [e for e in page["entry"] if e["search"]["mode"] == "match"]
        assert len(matches) <= 4 and len(page["entry"]) == 2 * len(matches)
        seen += [e["resource"]["id"] for e in matches]
        url = next((link["url"] for link in page["link"] if link["relation"] == "next"), None)
    assert len(seen) == len(set(seen)) == total
    for query in ("status=active", "patient=a&patient=b"):  # ignoring these would return too much
        assert client.get(f"{FHIR}/Claim?{query}", headers=headers).status_code == 400
    assert client.get(f"{FHIR}/Claim?_count=1000", headers=headers).status_code == 422


def test_an_authorization_request_is_a_preauthorization(client, auth, people, payload, upload):  # noqa: F811
    from datetime import UTC, datetime, timedelta

    from tests.api.test_prior_authorizations import REQUEST

    created = client.post(REQUEST, headers=auth(PROVIDER_A), json={
        "member_number": people["number"], "service_name": "MRI (outpatient)", "urgency": "URGENT",
        "service_date": (datetime.now(UTC).date() + timedelta(9)).isoformat(),
        "justification": "Knee pain for six weeks.", "document_ids": [upload()]})
    assert created.status_code == 201, created.text
    number = created.json()["auth_number"]
    request = read(client, auth(people["member"]), f"Claim/{number}")
    assert request["use"] == "preauthorization" and request["priority"]["coding"][0]["code"] == "stat"
    assert "Knee pain" not in str(request)  # the member's own page doesn't show it either
    assert read(client, auth(PROVIDER_A), "Claim?use=preauthorization")["total"] >= 1
    assert read(client, auth(people["other_provider"]), "Claim?use=preauthorization")["total"] == 0


# --- a clinic's own system sends a claim ---

def test_checking_a_file_saves_nothing_and_sending_it_makes_a_normal_claim(client, auth, people, fhir_claim,  # noqa: F811
                                                                           db_session):
    clinic, before = auth(PROVIDER_A), _count(db_session)
    checked = client.post(f"{FHIR}/Claim/$validate", headers=clinic, json=valid(fhir_claim))
    assert checked.status_code == 200
    assert [i["severity"] for i in valid(checked.json())["issue"]] == ["information"]
    assert _count(db_session) == before
    created = client.post(f"{FHIR}/Claim", headers=clinic, json=fhir_claim)
    assert created.status_code == 201, created.text
    number = valid(created.json())["id"]
    assert created.headers["Location"].endswith(f"/fhir/Claim/{number}")
    detail = client.get(f"/api/v1/provider/claims/{number}", headers=clinic).json()
    assert (detail["status"], detail["billed_amount"], detail["filed_by"]) == ("RECEIVED", "150.00", "PROVIDER")
    assert latest_audit("CLAIM_SUBMITTED", number).actor_role == "PROVIDER"
    again = client.post(f"{FHIR}/Claim", headers=clinic, json=fhir_claim)
    assert again.status_code == 409 and valid(again.json())["issue"][0]["code"] == "conflict"
    twice = client.post(f"{FHIR}/Claim/$validate", headers=clinic, json=fhir_claim).json()["issue"]
    assert [i["severity"] for i in twice if i["code"] == "business-rule"] == ["error"]


def test_what_goes_out_can_come_back_in(client, auth, people, fhir_claim):  # noqa: F811
    first = client.post(f"{FHIR}/Claim", headers=auth(PROVIDER_A), json=fhir_claim).json()
    first["item"][0]["servicedDate"] = "2026-01-15"
    del first["identifier"]
    second = client.post(f"{FHIR}/Claim", headers=auth(PROVIDER_A), json=first)
    assert second.status_code == 201 and second.json()["id"] != first["id"]


def _change(claim, path, value):
    changed = copy.deepcopy(claim)
    *parents, last = path
    target = changed
    for key in parents:
        target = target[key]
    if value is None:
        del target[last]
    else:
        target[last] = value
    return changed


@pytest.mark.parametrize(("path", "value", "where"), [
    (["resourceType"], "Patient", "resourceType"),
    (["status"], "draft", "Claim.status"),
    (["use"], "preauthorization", "Claim.use"),
    (["patient"], {"reference": "Patient/123"}, "Claim.patient"),
    (["provider"], {"reference": "Organization/00000000-0000-0000-0000-000000000000"}, "Claim.provider"),
    (["insurance"], None, "Claim.insurance"),
    (["insurance", 0, "coverage"], {"reference": "Coverage/SYN-M-000002"}, "Claim.insurance[0].coverage"),
    (["item"], [], "Claim.item"),
    (["item", 0, "servicedDate"], "2026-02", "Claim.item[0].servicedDate"),
    (["item", 0, "productOrService"], {"coding": [{"code": "99213"}]}, "Claim.item[0].productOrService"),
    (["item", 0, "net"], {"value": 20, "currency": "USD"}, "Claim.total"),
    (["total"], {"value": 150, "currency": "EUR"}, "Claim.total"),
    (["total"], {"value": "150", "currency": "USD"}, "Claim.total"),
    (["item", 0, "modifierExtension"], [{"url": "http://x.test/not", "valueBoolean": True}], "Claim"),
    (["implicitRules"], "http://x.test/rules", "Claim"),
    (["insurance"], "nonsense", "Claim.insurance"),
    (["item"], [[]], "Claim.item[0].servicedDate"),
])
def test_what_would_change_the_meaning_is_refused(client, auth, fhir_claim, db_session, path, value, where):  # noqa: F811
    before, body = _count(db_session), _change(fhir_claim, path, value)
    for address, status in (("Claim/$validate", 200), ("Claim", 422)):
        response = client.post(f"{FHIR}/{address}", headers=auth(PROVIDER_A), json=body)
        assert response.status_code == status, response.text
        errors = [i for i in valid(response.json())["issue"] if i["severity"] == "error"]
        assert where in {e for i in errors for e in i.get("expression", [])}
    assert _count(db_session) == before


def test_what_has_no_place_is_named(client, auth, fhir_claim):  # noqa: F811
    fhir_claim["diagnosis"] = [{"sequence": 1, "diagnosisCodeableConcept": {"text": "Synthetic"}}]
    fhir_claim["item"][0]["productOrService"]["coding"] = [{"code": "SYN-1", "display": "Office visit"}]
    issues = client.post(f"{FHIR}/Claim/$validate", headers=auth(PROVIDER_A), json=fhir_claim).json()["issue"]
    warnings = " ".join(i["details"]["text"] for i in issues if i["severity"] == "warning")
    assert '"diagnosis"' in warnings and "not its code" in warnings
    assert not [i for i in issues if i["severity"] == "error"]


def test_only_a_clinic_sends_and_big_files_stop_early(client, auth, people, fhir_claim):  # noqa: F811
    for who in (people["member"], PROCESSOR, ADMIN_A):
        assert client.post(f"{FHIR}/Claim", headers=auth(who), json=fhir_claim).status_code == 403
    fhir_claim["text"] = {"status": "generated", "div": "x" * 300_000}
    big = client.post(f"{FHIR}/Claim", headers=auth(PROVIDER_A), json=fhir_claim)
    assert big.status_code == 413 and valid(big.json())["issue"][0]["code"] == "too-long"
    unknown = {**fhir_claim, "text": None, "patient": {"reference": "Patient/SYN-M-999999"},
               "insurance": [{"sequence": 1, "focal": True, "coverage": {"display": "Unknown"}}]}
    issues = client.post(f"{FHIR}/Claim/$validate", headers=auth(PROVIDER_A), json=unknown).json()["issue"]
    assert "not-found" in [i["code"] for i in issues]
    del fhir_claim["text"]
    fhir_claim["item"][0]["servicedDate"] = "2999-01-01"  # the form's own rule, not the file's
    future = client.post(f"{FHIR}/Claim/$validate", headers=auth(PROVIDER_A), json=fhir_claim).json()["issue"]
    assert [i["code"] for i in future if i["severity"] == "error"] == ["business-rule"]
    assert client.post(f"{FHIR}/Claim", headers=auth(PROVIDER_A), json=fhir_claim).status_code == 422


def test_support_centers_are_not_listed(client, auth, db_session):
    centre = db_session.scalar(select(Organization.id).where(Organization.org_type == "SUPPORT_CENTER"))
    insurer = db_session.scalar(select(Organization.id).where(Organization.org_type == "INSURER"))
    assert read(client, auth(MEMBER_A), f"Organization/{insurer}")["type"][0]["coding"][0]["code"] == "pay"
    if centre:
        read(client, auth(MEMBER_A), f"Organization/{centre}", 404)
