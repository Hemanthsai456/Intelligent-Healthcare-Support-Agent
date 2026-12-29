"""IHSA 2.0 Phase 14 through the API and the database: a field found by elimination is stored with engine
VALUE_SHAPE (migration 0012 allows it) and a lower field confidence. The step needs no model, so it also works
with the test (hash) embedder."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.core.config import get_settings
from tests.conftest import PROVIDER_A
from tests.doc_helpers import BANNER, text_pdf

pytestmark = pytest.mark.postgres

PA_LINES = [BANNER, "Prior Authorization Request", "Member number: SYN-M-000001",
            "Procedure code: SYN-PROC-CARDIAC-CABG", "Requesting surgeon: Dr. Omar Haddad",
            "Surgeon identifier: 6620193847", "Request date: 2027-04-10"]


@pytest.fixture(autouse=True)
def no_upload_limits(client, app):  # after `client`, which sets up the overrides
    overrides = {"document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)


def test_value_found_by_elimination_is_stored_and_marked(client, auth):
    pdf = text_pdf([*PA_LINES, f"Reference: {uuid4()}"])
    r = client.post("/api/v1/documents", files={"file": ("pa.pdf", pdf, "application/pdf")},
                    headers=auth(PROVIDER_A))
    assert r.status_code == 201, r.text
    doc_id = r.json()["document_id"]
    assert client.post(f"/api/v1/documents/{doc_id}/analyze", headers=auth(PROVIDER_A)).status_code == 202
    job = client.get(f"/api/v1/documents/{doc_id}", headers=auth(PROVIDER_A)).json()["latest_job"]
    assert job["status"] in ("COMPLETED", "COMPLETED_WITH_WARNINGS"), job
    assert job["detected_document_type"] == "PA_REQUEST_FORM"
    fields = {f["field_name"]: f for f in job["fields"]}
    npi = fields["ordering_provider_npi"]
    assert npi["engine"] == "VALUE_SHAPE" and npi["normalized_value"] == "6620193847"
    assert npi["validation_status"] == "VALID"
    assert npi["field_confidence"] < fields["member_number"]["field_confidence"]
    assert job["pipeline_version"] == "10.0.0"
