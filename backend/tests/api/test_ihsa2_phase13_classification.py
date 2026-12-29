"""IHSA 2.0 Phase 13 through the API and the database: a document the rules don't know is typed by similarity,
and a field found by label meaning is stored with engine LABEL_MEANING (migration 0011 allows it).

The real embedding model is not loaded: the similarity layer is replaced by small fakes (see
tests/unit/test_phase13_similarity.py), so these tests check the wiring, storage and API output."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.documents import similarity
from tests.conftest import PROVIDER_A
from tests.doc_helpers import BANNER, text_pdf
from tests.unit.test_phase13_similarity import FakeMatcher

pytestmark = pytest.mark.postgres

LAB_LINES = [BANNER, "Blood Chemistry Panel", "Member number: SYN-M-000001", "Sample drawn: 2027-03-01",
             "Physician requesting test: Dr. Leah Stone (synthetic)", "Report issued: 2027-03-03"]


class FakeSimilarity:
    def classify(self, text):
        assert "Blood Chemistry Panel" in text
        return similarity.SimilarityResult("LAB_REPORT", 0.82, "CLINICAL_NOTE_SUMMARY", 0.74, "final_v3:F-08",
                                           "similar to final_v3:F-08 (0.82); next CLINICAL_NOTE_SUMMARY (0.74)")


@pytest.fixture
def semantic(monkeypatch):
    matcher = FakeMatcher({("Sample drawn", "collection_date"): 0.82, ("Report issued", "report_date"): 0.78,
                           ("Physician requesting test", "ordering_provider_name"): 0.80})
    monkeypatch.setattr(similarity, "get_similarity_classifier", lambda: FakeSimilarity())
    monkeypatch.setattr(similarity, "get_label_matcher", lambda: matcher)


@pytest.fixture(autouse=True)
def no_upload_limits(client, app):  # after `client`, which sets up the overrides
    overrides = {"document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)


def analyzed(client, auth, lines):
    pdf = text_pdf([*lines, f"Reference: {uuid4()}"])
    r = client.post("/api/v1/documents", files={"file": ("lab.pdf", pdf, "application/pdf")},
                    headers=auth(PROVIDER_A))
    assert r.status_code == 201, r.text
    doc = r.json()
    assert client.post(f"/api/v1/documents/{doc['document_id']}/analyze", headers=auth(PROVIDER_A)).status_code == 202
    return client.get(f"/api/v1/documents/{doc['document_id']}", headers=auth(PROVIDER_A)).json()["latest_job"]


def test_unknown_title_is_typed_by_similarity_and_label_meaning_fields_are_stored(client, auth, semantic):
    job = analyzed(client, auth, LAB_LINES)
    assert job["status"] in ("COMPLETED", "COMPLETED_WITH_WARNINGS"), job
    assert job["detected_document_type"] == "LAB_REPORT"
    assert 0.5 <= job["classification_confidence"] <= 0.85
    assert job["classification_signals"][0].startswith("similarity: similar to final_v3:F-08")
    fields = {f["field_name"]: f for f in job["fields"]}
    assert fields["member_number"]["engine"] == "LABEL_RULE"
    collected = fields["collection_date"]
    assert collected["engine"] == "LABEL_MEANING" and collected["normalized_value"] == "2027-03-01"
    assert collected["field_confidence"] < fields["member_number"]["field_confidence"]
    assert fields["report_date"]["normalized_value"] == "2027-03-03"
    assert job["pipeline_version"] == "10.0.0"


def test_without_the_model_the_same_document_stays_unrecognized(client, auth):
    job = analyzed(client, auth, LAB_LINES)  # tests run with the hash embedder: no similarity layer
    assert job["detected_document_type"] == "UNRECOGNIZED"
