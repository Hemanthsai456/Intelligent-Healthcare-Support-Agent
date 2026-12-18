"""IHSA 2.0 Phase 10: short-lived signed download links, checked and audited on every use (PostgreSQL)."""

from uuid import uuid4

import boto3
import pytest
from moto import mock_aws

from app.core.config import get_settings
from app.documents import links
from app.documents.storage import S3FileStorage, get_storage
from tests.conftest import AGENT_A, MEMBER_A, MEMBER_B
from tests.doc_helpers import text_pdf
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres
UPLOADER = "jordan.provider@example.test"


@pytest.fixture
def upload(client, app, auth):
    overrides = {"document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)

    def _upload(email=MEMBER_A, name="referral note.pdf"):
        pdf = text_pdf(["Synthetic referral", f"Reference: {uuid4()}"])
        r = client.post("/api/v1/documents", files={"file": (name, pdf, "application/pdf")}, headers=auth(email))
        assert r.status_code == 201, r.text
        return r.json()["document_id"], pdf

    return _upload


def make_link(client, auth, document_id, email=MEMBER_A):
    return client.post(f"/api/v1/documents/{document_id}/download-link", headers=auth(email))


def test_the_owner_gets_a_short_lived_link_and_downloads_the_exact_file(client, auth, upload):
    doc_id, pdf = upload()
    r = make_link(client, auth, doc_id)
    assert r.status_code == 200, r.text
    link = r.json()
    assert link["url"].startswith("/api/v1/documents/download/") and link["expires_in_seconds"] == 300
    assert latest_audit("DOCUMENT_LINK_CREATED", doc_id).event_metadata == {"expires_in_seconds": 300}
    got = client.get(link["url"])  # no Authorization header: the signed link is enough, for minutes
    assert got.status_code == 200 and got.content == pdf
    assert got.headers["content-type"] == "application/pdf"
    assert got.headers["cache-control"] == "no-store, private"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-disposition"].startswith('attachment; filename="referral note.pdf"')
    audit = latest_audit("DOCUMENT_DOWNLOADED", doc_id)
    assert audit.outcome == "SUCCESS"
    assert audit.event_metadata == {"size_bytes": len(pdf), "mime_type": "application/pdf"}


def test_other_people_cannot_get_a_link(client, auth, upload):
    doc_id, _ = upload()
    assert_error(make_link(client, auth, doc_id, MEMBER_B), 404, "RESOURCE_NOT_FOUND")
    assert_error(make_link(client, auth, doc_id, AGENT_A), 404, "RESOURCE_NOT_FOUND")  # no case links it


def test_expired_and_tampered_links_are_refused_and_audited(client, auth, upload, app):
    doc_id, _ = upload()
    url = make_link(client, auth, doc_id).json()["url"]
    token = url.rsplit("/", 1)[1]
    tampered = token[:-3] + ("AAA" if not token.endswith("AAA") else "BBB")
    assert_error(client.get(f"/api/v1/documents/download/{tampered}"), 410, "DOWNLOAD_LINK_INVALID")
    assert latest_audit("DOCUMENT_DOWNLOAD_DENIED").reason_code == "LINK_BAD_SIGNATURE"
    claims = links.verify(get_settings().jwt_secret.get_secret_value(), token)
    expired, _ = links.sign(get_settings().jwt_secret.get_secret_value(), claims.document_id, claims.user_id,
                            claims.token_jti, -1)
    assert_error(client.get(f"/api/v1/documents/download/{expired}"), 410, "DOWNLOAD_LINK_INVALID")
    assert latest_audit("DOCUMENT_DOWNLOAD_DENIED").reason_code == "LINK_EXPIRED"
    assert client.get("/api/v1/documents/download/not-a-token").status_code == 422


def test_logging_out_ends_the_links_made_in_that_sign_in(client, token_for, upload):
    doc_id, _ = upload()
    headers = {"Authorization": f"Bearer {token_for(MEMBER_A, fresh=True)}"}
    url = client.post(f"/api/v1/documents/{doc_id}/download-link", headers=headers).json()["url"]
    assert client.get(url).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert_error(client.get(url), 410, "DOWNLOAD_LINK_INVALID")
    assert latest_audit("DOCUMENT_DOWNLOAD_DENIED", doc_id).reason_code == "LINK_SIGNED_OUT"
    token_for(MEMBER_A, fresh=True)  # refresh the shared cache for later tests


def test_a_deleted_document_cannot_be_downloaded_with_an_old_link(client, auth, upload, db_session):
    from datetime import UTC, datetime

    from app.models import UploadedDocument

    doc_id, _ = upload()
    url = make_link(client, auth, doc_id).json()["url"]
    db_session.get(UploadedDocument, doc_id).deleted_at = datetime.now(UTC)
    db_session.commit()
    assert_error(client.get(url), 410, "DOWNLOAD_LINK_INVALID")
    assert latest_audit("ACCESS_DENIED", doc_id) is not None


def test_downloads_work_the_same_from_a_private_s3_bucket(client, auth, app, upload):
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="ihsa-private")
        storage = S3FileStorage("ihsa-private", client=s3)
        app.dependency_overrides[get_storage] = lambda: storage
        try:
            doc_id, pdf = upload(name="scan.pdf")
            keys = [o["Key"] for o in s3.list_objects_v2(Bucket="ihsa-private").get("Contents", [])]
            assert len(keys) == 1 and keys[0].startswith("uploads/")
            url = make_link(client, auth, doc_id).json()["url"]
            assert "ihsa-private" not in url and "amazonaws" not in url  # a link to the API, never to the bucket
            got = client.get(url)
            assert got.status_code == 200 and got.content == pdf
        finally:
            app.dependency_overrides.pop(get_storage, None)
